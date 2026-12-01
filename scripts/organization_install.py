#!/usr/bin/env python3
# SPDX-License-Identifier: Elastic-2.0
"""Install a new RunVerge organization and enroll its first SSO owner."""

import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import sys
import tempfile
import unicodedata

from compose_backup import BackupError, PLATFORM, docker, private_path
from compose_upgrade import candidate_archive, image_pin, load_candidate, sha
from organization_github_ci import compose, compose_settings, unique_mapping, privileged, write_json, write_private
from organization_setup import ROOT, listener, prepare, read_input, setup_arguments, stage_identity


def check_settings_parent(settings):
    parent = settings.parent.lstat()
    if not stat.S_ISDIR(parent.st_mode) or parent.st_uid != os.geteuid() or parent.st_mode & 0o022:
        raise ValueError("Choose an existing settings parent that you own and others cannot write to.")


def create_settings(args, settings, config, image, request):
    check_settings_parent(settings)
    project = "runverge-" + secrets.token_hex(8)
    label = f"label=com.docker.compose.project={project}"
    for resource in ("container", "volume", "network"):
        flags = ["--all"] if resource == "container" else []
        if docker(config, "Cannot check the new Compose project on this Linux host.",
                  resource, "ls", *flags, "--quiet", "--filter", label).strip():
            raise ValueError("The selected Compose project already exists. Retry with new settings.")
    with tempfile.TemporaryDirectory(prefix=".runverge-install-", dir=settings.parent) as scratch:
        stage = Path(scratch) / "settings"
        try:
            staged_args = argparse.Namespace(**vars(args))
            staged_args.project_name = project
            staged_args.directory = stage
            prepare(staged_args, compose_directory=settings)
            env = stage / "compose.env"
            pinned = image_pin(read_input(env, 65536, private=True), image)
            write_private(env, pinned)
            write_json(stage / "install.json", {"request": request, "project": project, "environment_sha256": sha(pinned)})
            subprocess.run(["mv", "-nT", "--", str(stage), str(settings)], check=True)
            if stage.exists():
                raise ValueError("Settings appeared during installation. Repeat the command to use the saved request.")
        finally:
            if os.path.lexists(stage / "identity"):
                privileged("rm", "-rf", "--", stage / "identity")


def clear_disconnected_api(config, project, image):
    ids = docker(config, "Cannot check the API container from the interrupted installation.",
                 "container", "ls", "--all", "--quiet", "--no-trunc",
                 "--filter", f"label=com.docker.compose.project={project}",
                 "--filter", "label=com.docker.compose.service=api",
                 "--filter", "label=com.docker.compose.oneoff=False").splitlines()
    if not ids:
        return
    if len(ids) != 1 or not re.fullmatch(r"[a-f0-9]{64}", ids[0]):
        raise BackupError("Inspect the API containers in the saved Compose project before retrying.")
    state, installed, network_mode, networks = json.loads(docker(
        config, "Cannot inspect the API container from the interrupted installation.",
        "container", "inspect", "--format",
        "[{{json .State.Status}},{{json .Image}},{{json .HostConfig.NetworkMode}},{{json .NetworkSettings.Networks}}]",
        ids[0]))
    # A failed port bind can leave a container with no Compose network. Compose
    # will reuse it on retry, so replace just that unusable API container.
    if state in {"created", "exited", "restarting"} and not networks:
        if installed != image or network_mode != project + "_default":
            raise BackupError("The disconnected API container does not match the saved installation.")
        docker(config, "Cannot remove the disconnected API container from the interrupted installation.",
               "container", "rm", "--force", ids[0])


def saved_installation(settings, request, config):
    saved = json.loads(read_input(settings / "install.json", 16384, private=True))
    project, environment, raw, _, _ = compose_settings(settings, overlay_name=None)
    if (not isinstance(saved, dict) or saved.get("request") != request or saved.get("environment_sha256") != sha(raw)
            or not re.fullmatch(r"runverge-[a-f0-9]{16}", project) or saved.get("project") != project):
        raise ValueError("Use the original installation settings and bundle, or choose a fresh directory.")
    if saved.get("complete") or "owner" in saved:
        # A recorded installation can be stopped. Its data and owner volumes
        # must still exist before Compose is allowed to create containers.
        for volume in ("postgres", "admin"):
            name = project + "_" + volume
            labels = json.loads(docker(config, "The original database or owner volume is missing. Use the recovery guide.",
                                       "volume", "inspect", "--format", "{{json .Labels}}", name))
            if (not isinstance(labels, dict) or labels.get("com.docker.compose.project") != project
                    or labels.get("com.docker.compose.volume") != volume):
                raise ValueError("The saved project no longer owns its original database and owner volumes.")
    return saved, project, environment, raw


def install(args, settings, config, image, request):
    journal = settings / "install.json"
    saved, project, environment, raw = saved_installation(settings, request, config)
    if image_pin(raw, image) != raw:
        raise ValueError("Use the verified image from the original installation.")
    # The install uses the saved profile and pinned image, regardless of the
    # profile selected in the operator's shell.
    for variable in ("COMPOSE_PROFILES", "COMPOSE_DISABLE_ENV_FILE", "RUNVERGE_PORT", "RUNVERGE_PILOT_PORT"):
        os.environ.pop(variable, None)
    if args.local_model_file and not saved.get("complete"):
        source = args.local_model_file
        if not source.is_file() or source.stat().st_size != 986048512:
            raise ValueError("The cached file must be the bundled Qwen2.5 1.5B GGUF (986048512 bytes).")
        with source.open("rb") as stream:
            try:
                compose(project, environment, "run", "--rm", "-T", "--no-deps", "model-fetch",
                        "ollama-qwen-stdin", stdin=stream)
            except subprocess.CalledProcessError:
                raise ValueError("Could not stage the local weights. Check the GGUF checksum and Docker access.") from None
    phase = "start PostgreSQL and enroll the first owner"
    try:
        owner = json.loads(compose(project, environment, "--profile", "admin", "run", "--rm", "-T", "--pull", "never",
                                  "admin", "bootstrap-dedicated", "--state-dir", "/state", "--name", args.name,
                                  "--budget-microusd", str(args.budget_microusd),
                                  "--owner-issuer", args.issuer, "--owner-subject", args.owner_subject,
                                  *(["--require-existing"] if saved.get("complete") or "owner" in saved else []), capture=True))
        organization = owner["organization_id"]
        principal = owner["owner_principal_id"]
        if not re.fullmatch(r"org_[a-f0-9]{32}", organization) or not re.fullmatch(r"usr_[a-f0-9]{32}", principal):
            raise ValueError("The installation did not confirm the owner.")
        identity = {"organization_id": organization, "owner_principal_id": principal}
        if "owner" in saved and saved["owner"] != identity:
            raise ValueError("The original organization or owner no longer matches.")
        if "owner" not in saved:
            saved["owner"] = identity
            write_json(journal, saved)
        phase = "start the API and worker"
        if not saved.get("complete"):
            clear_disconnected_api(config, project, image)
        compose(project, environment, "up", "--no-build", "--wait", "--wait-timeout", "3900")
        if args.local_model and not saved.get("complete"):
            phase = "register the bundled CPU model"
            compose(project, environment, "exec", "-T", "worker", PLATFORM, "install-model",
                    "--compose-local-organization", organization)
        if not saved.get("complete"):
            write_json(journal, dict(saved, complete=True))
    except (KeyError, TypeError, ValueError, subprocess.SubprocessError):
        raise BackupError(f"Could not {phase}. Inspect the Compose project using its saved compose.env and repeat the same command.") from None
    return {"workspace": args.public_origin, "compose_env": str(environment), "project": project,
            "organization_id": organization, "owner_principal_id": principal, "local_model": args.local_model}


# The config file supplies the same CLI options as a direct unattended install.
def config_arguments(path):
    if not path.is_file():
        raise ValueError("The setup JSON file is missing.")
    try:
        values = json.loads(read_input(path, 16384), object_pairs_hook=unique_mapping)
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        raise ValueError("Enter one JSON object in the setup file.") from None
    paths = {"directory", "identity_files", "local_model_file"}
    flags = {"local_model", "backchannel_logout"}
    numbers = {"https_port", "budget_microusd"}
    names = {"name", "issuer", "public_origin", "bind", "client_id", "owner_subject"}
    if not isinstance(values, dict) or values.keys() - (paths | flags | numbers | names):
        raise ValueError("Use the fields in deploy/organization-install.example.json. Keep secrets in the identity files.")
    if not {"directory", "identity_files", "name", "issuer", "public_origin", "owner_subject"} <= values.keys():
        raise ValueError("Include directory, identity_files, name, issuer, public_origin and owner_subject in setup JSON.")
    argv = []
    for key, value in values.items():
        flag = "--" + key.replace("_", "-")
        if key in flags:
            if type(value) is not bool:
                raise ValueError(f"{key} must be true or false.")
            if value:
                argv.append(flag)
            continue
        if key in numbers:
            if type(value) is not int:
                raise ValueError(f"{key} must be an integer.")
        elif not isinstance(value, str) or not value.strip() or "<" in value or ">" in value:
            raise ValueError(f"Enter a value for {key} in the setup JSON.")
        if key in paths:
            value = path.absolute().parent / Path(value).expanduser()
        argv.append(f"{flag}={value}")
    return argv


def check_docker(config):
    version = docker(config, "Install the Docker Compose plugin.", "compose", "version", "--short").strip()
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)(?:[-+].*)?", version)
    if not match or tuple(map(int, match.groups())) < (2, 24, 4):
        raise ValueError("Install Docker Compose 2.24.4 or newer.")
    if docker(config, "Check access to the local Docker engine.", "info", "--format", "{{.OSType}}").strip() != "linux":
        raise ValueError("Select the local Linux Docker engine.")
    return version


def check_inputs(args, settings, config, request, version):
    bind, port = listener(args)
    bundle, _ = candidate_archive()
    if os.path.lexists(settings):
        private_path(settings, directory=True)
        record, _, _, _ = saved_installation(settings, request, config)
        state = "previously_installed" if record.get("complete") else "interrupted"
    else:
        check_settings_parent(settings)
        for name in ("client-secret", "tls.crt", "tls.key"):
            if not (args.identity_files / name).is_file():
                raise ValueError(f"Missing identity file {name}. See docs/KEYCLOAK.md and docs/ORGANIZATION-BUNDLE.md.")
        with tempfile.TemporaryDirectory(prefix="runverge-identity-check-") as scratch:
            stage_identity(args, Path(scratch))
        state = "new"
    if args.local_model_file and state != "previously_installed":
        if not args.local_model_file.is_file() or args.local_model_file.stat().st_size != 986048512:
            raise ValueError("Select the bundled Qwen GGUF (986048512 bytes), or omit local_model_file to download it during setup.")
    return {"check": "passed", "installation": state, "architecture": bundle["architecture"],
            "workspace": args.public_origin, "oidc_callback": args.public_origin + "/auth/oidc/callback",
            "listen": f"{bind}:{port}", "compose_version": version, "local_model": args.local_model}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    setup_arguments(parser, named_project=False)
    parser.add_argument("--name", required=True, help="organization name")
    parser.add_argument("--owner-subject", required=True, help="stable subject from the selected identity provider")
    parser.add_argument("--budget-microusd", type=int, default=100_000_000)
    parser.add_argument("--local-model-file", type=Path, help="already downloaded GGUF for --local-model")
    parser.add_argument("--check", action="store_true", help="check the bundle, local Docker and installation inputs before starting services")
    parser.add_argument("--config", type=Path, help="use deployment values from a JSON file instead of individual options")
    selector = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    selector.add_argument("--config", type=Path, action="append")
    selector.add_argument("--check", action="store_true")
    selected, remaining = selector.parse_known_args()
    if selected.config and len(selected.config) != 1:
        parser.error("Choose one setup JSON file.")
    if selected.config and remaining and "--help" not in remaining and "-h" not in remaining:
        parser.error("Use --config with only --check, or supply deployment options individually.")
    if selected.config and not remaining:
        try:
            values = config_arguments(selected.config[0])
        except (OSError, ValueError) as error:
            parser.exit(2, f"Setup file: {error}\n")
        args = parser.parse_args(values + (["--check"] if selected.check else []))
    else:
        args = parser.parse_args()
    if args.local_model_file and not args.local_model:
        parser.error("--local-model-file requires --local-model")
    os.umask(0o077)
    try:
        if sys.platform != "linux":
            raise ValueError("Install the matching organization bundle on a Linux host.")
        if (not args.name.strip() or "\0" in args.name or len(args.name.encode()) > 120
                or not args.owner_subject.strip() or len(args.owner_subject.encode()) > 255
                or any(unicodedata.category(ch) == "Cc" for ch in args.owner_subject)
                or not 1 <= args.budget_microusd <= 1_000_000_000_000):
            raise ValueError("Check the organization name, stable owner subject and initial budget.")
        settings = Path(os.path.abspath(args.directory))
        settings = settings.parent.resolve(strict=True) / settings.name
        request = {name: getattr(args, name) for name in ("name", "owner_subject", "budget_microusd", "issuer", "client_id",
                   "public_origin", "bind", "https_port", "backchannel_logout", "local_model")}
        request.update(bundle=str(ROOT), bundle_sha256=sha((ROOT / "bundle.json").read_bytes()))
        with tempfile.TemporaryDirectory(prefix="runverge-docker-") as temp:
            config = Path(temp)
            version = check_docker(config)
            if args.check:
                print(json.dumps(check_inputs(args, settings, config, request, version), sort_keys=True))
                return 0
            image, _ = load_candidate(config)
            if not os.path.lexists(settings):
                create_settings(args, settings, config, image, request)
            settings = private_path(settings, directory=True)
            directory = os.open(settings, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                fcntl.flock(directory, fcntl.LOCK_EX | fcntl.LOCK_NB)
                result = install(args, settings, config, image, request)
            finally:
                os.close(directory)
        print(json.dumps(result, sort_keys=True))
    except (BackupError, ValueError) as error:
        message = "The saved installation request could not be read." if isinstance(error, (json.JSONDecodeError, UnicodeError)) else error
        print(message, file=sys.stderr)
        return 1
    except (OSError, KeyError, TypeError, subprocess.SubprocessError):
        print("Installation could not finish. Check the unpacked bundle, private settings and local Docker access.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
