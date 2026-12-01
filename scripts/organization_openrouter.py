#!/usr/bin/env python3
# SPDX-License-Identifier: Elastic-2.0
"""Set up an OpenRouter text model in a running RunVerge organization."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile

from compose_backup import BackupError, compose_service, docker
from compose_upgrade import environment_matches, installed_workers

from model_key import load_key, prompt_key
from organization_github_ci import compose, compose_settings, private_directory, write_private
from organization_setup import read_input


KEY_NAME = b"PLATFORM_MODEL_KEY_OPENROUTER"
TOKEN = rb"[A-Za-z0-9._-]{32,512}"


def profile_flags(args):
    free = args.model.endswith(":free")
    rates = [args.input_usd_per_million, args.output_usd_per_million, args.max_call_usd]
    if not free and (None in rates or not args.price_version):
        raise ValueError("For a paid model specify both token rates, the per-call ceiling and a price version.")
    connection = args.id or "openrouter_" + hashlib.sha256(args.model.encode()).hexdigest()[:16]
    return ["--model", args.model, "--id", connection, "--version", str(args.version),
            "--provider-account", args.provider_account, "--price-version", args.price_version or "free-v1",
            "--data-collection", args.data_collection, "--max-input-tokens", str(args.max_input_tokens),
            "--max-output-tokens", str(args.max_output_tokens), "--fixed-usd-per-request", args.fixed_usd_per_request,
            "--input-usd-per-million", rates[0] or "0", "--output-usd-per-million", rates[1] or "0",
            "--max-call-usd", rates[2] or "0.000001"]


def worker_key(raw, key_file):
    entries = [line for line in raw.splitlines() if re.match(rb"^\s*(?:export\s+)?" + KEY_NAME + rb"(?:\s|=|$)", line)]
    key = load_key(key_file).encode("ascii") if key_file is not None else None
    if entries:
        found = re.fullmatch(KEY_NAME + rb"=(" + TOKEN + rb")", entries[0])
        if len(entries) != 1 or found is None:
            raise ValueError("Resolve the existing OpenRouter setting in the private worker file.")
        if key is not None and key != found[1]:
            raise ValueError("This worker already uses a different OpenRouter key. Use the existing key or rotate it separately.")
        return found[1], raw
    if key is None:
        key = prompt_key().encode("ascii")
    if not re.fullmatch(TOKEN, key):
        raise ValueError("Use a private file containing one OpenRouter key.")
    return key, raw + (b"" if raw.endswith(b"\n") else b"\n") + KEY_NAME + b"=" + key + b"\n"


def configure(settings, args):
    flags = profile_flags(args)
    project, env, _, _, _ = compose_settings(settings, overlay_name=None)
    def run(*command, capture=False):
        return compose(project, env, *command, capture=capture)

    def configuration(profile="admin"):
        return json.loads(run("--profile", profile, "config", "--format", "json", capture=True))

    key_path = settings / "model.env"
    with tempfile.TemporaryDirectory(prefix="runverge-docker-") as scratch:
        config = Path(scratch)
        api = compose_service(config, project, "api")
        workers = installed_workers(config, project)
        if api["state"]["Status"] != "running" or not workers:
            raise ValueError("Start this organization and its workers before connecting a model.")
        selected = configuration()
        resolved = selected["services"]
        if any(KEY_NAME.decode() in service.get("environment", {}) for name, service in resolved.items() if name != "worker"):
            raise ValueError("The provider key must be restricted to the worker.")
        if ("admin" not in resolved or
                any(resolved[name]["image"] != api["image"] for name in ("api", "worker", "admin")) or
                resolved["admin"]["environment"]["DATABASE_URL"] != resolved["api"]["environment"]["DATABASE_URL"]):
            raise ValueError("Use the active installation's image and database for the API, worker and admin.")
        environment_matches(config, api, selected, settings, project, workers, adding_worker_key=KEY_NAME.decode())
        needs_restart = False
        for worker in workers:
            state, image, env_entries = json.loads(docker(config, "Cannot verify the installed worker.", "container",
                "inspect", "--format", "[{{json .State.Status}},{{json .Image}},{{json .Config.Env}}]", worker))
            if state != "running" or image != api["image"]:
                raise ValueError("All workers must be running the installed image. Finish maintenance before setup.")
            live = dict(entry.split("=", 1) for entry in env_entries)
            if live.get("DATABASE_URL") != resolved["admin"]["environment"]["DATABASE_URL"]:
                raise ValueError("The installed admin and workers must use the same organization database.")
            needs_restart |= KEY_NAME.decode() not in live
    admin = ("--profile", "admin", "run", "--rm", "-T", "--no-deps", "--pull", "never", "admin", "organization-openrouter")
    try:
        run(*admin, "check", *flags)
    except subprocess.CalledProcessError:
        raise ValueError("The installed admin could not validate the model. Check the installed version, model ID, token rates and reservation.") from None
    raw = read_input(key_path, 65536, private=True)
    key, updated = worker_key(raw, args.key_file)
    if updated != raw:
        # Probe the actual saved path with a harmless unique variable. Some
        # Compose versions flatten env_file entries even with --no-env-resolution.
        marker = "RUNVERGE_FILE_CHECK_" + secrets.token_hex(12).upper()
        try:
            write_private(key_path, raw + b"\n" + marker.encode() + b"=1\n")
            readers = {name for name, service in configuration("*")["services"].items()
                       if service.get("environment", {}).get(marker) == "1"}
            if readers != {"worker"}:
                raise ValueError("The selected model.env must be used only by the installed worker.")
        finally:
            write_private(key_path, raw)
    try:
        if updated != raw:
            write_private(key_path, updated)
        projected = {name: service["environment"][KEY_NAME.decode()]
                     for name, service in configuration("*")["services"].items()
                     if KEY_NAME.decode() in service.get("environment", {})}
        if projected != {"worker": key.decode("ascii")}:
            raise ValueError("The saved deployment overrides or shares the OpenRouter setting.")
    except BaseException:
        if updated != raw:
            write_private(key_path, raw)
        raise
    try:
        if needs_restart:
            run("up", "-d", "--no-deps", "--no-build", "--pull", "never", "--force-recreate",
                "--wait", "--scale", f"worker={len(workers)}", "worker")
        return json.loads(run(*admin, "install", *flags, capture=True))
    except subprocess.CalledProcessError:
        raise ValueError("The worker or model registration could not finish. Check the active connection version and repeat the command using these settings.") from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True, help="installed organization's private settings directory")
    parser.add_argument("--model", required=True, help="exact OpenRouter model ID")
    parser.add_argument("--key-file", type=Path, help="private raw key, otherwise reuse the saved key or prompt")
    parser.add_argument("--id", help="connection ID; defaults to a stable ID for the selected model")
    parser.add_argument("--version", type=int, default=1)
    parser.add_argument("--provider-account", default="organization-openrouter")
    parser.add_argument("--price-version")
    parser.add_argument("--input-usd-per-million")
    parser.add_argument("--output-usd-per-million")
    parser.add_argument("--fixed-usd-per-request", default="0")
    parser.add_argument("--max-call-usd")
    parser.add_argument("--max-input-tokens", type=int, default=4096)
    parser.add_argument("--max-output-tokens", type=int, default=2048)
    parser.add_argument("--data-collection", choices=["deny", "allow"], default="deny")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        settings = args.directory.absolute()
        private_directory(settings)
        fd = os.open(settings, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = configure(settings, args)
        finally:
            os.close(fd)
        print(json.dumps(result, sort_keys=True))
    except BlockingIOError:
        parser.exit(1, "Another operation is using this organization. Retry after it completes.\n")
    except (UnicodeError, json.JSONDecodeError, KeyError, TypeError, OSError, subprocess.SubprocessError):
        parser.exit(1, "Check the selected organization, private settings and local Docker access.\n")
    except (ValueError, BackupError) as error:
        parser.exit(1, str(error) + "\n")


if __name__ == "__main__":
    main()
