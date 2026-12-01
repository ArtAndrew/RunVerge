#!/usr/bin/env python3
# SPDX-License-Identifier: Elastic-2.0
"""Upgrade an installed organization in place after a verified encrypted backup."""

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import sys
import tempfile

from compose_backup import (
    BackupError, PLATFORM, backup, bind, compose_service, docker, installed_database, mount_file,
    private_path, recovery_workspace, verify_archive,
)
from organization_setup import ROOT, compose_quote, read_input
from organization_github_ci import write_json, write_private


def sha(data):
    return hashlib.sha256(data).hexdigest()


def candidate_archive(directory=ROOT):
    bundle = json.loads((directory / "bundle.json").read_bytes())
    architecture = {"aarch64": "arm64", "x86_64": "amd64"}.get(platform.machine())
    if bundle["format"] != "runverge-organization-bundle-v1" or bundle["architecture"] != architecture:
        raise BackupError("Choose the unpacked organization bundle for this Linux host.")
    image = directory / "image.tar.gz"
    checksums = (directory / "SHA256SUMS").read_text().splitlines()
    hashes = [line.partition("  ")[0] for line in checksums if line.partition("  ")[2] == image.name]
    digest = hashlib.sha256()
    with image.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    if hashes != [digest.hexdigest()]:
        raise BackupError("The image archive does not match the unpacked bundle checksum.")
    return bundle, image


def load_candidate(config):
    bundle, image = candidate_archive()
    docker(config, "Cannot load the selected bundle image.", "image", "load", "--input", str(image), timeout=180)
    image_id = docker(config, "Cannot inspect the loaded image.", "image", "inspect", "--format", "{{.Id}}",
                      bundle["image"]).strip()
    allowed = {"sha256:" + bundle[name] for name in ("image_manifest_sha256", "image_config_sha256")}
    if image_id not in allowed:
        raise BackupError("The loaded image differs from the selected bundle.")
    return image_id, bundle["runtime_identity"]["migrations"]


def source_history(config, image, target_migrations):
    raw = docker(config, "Cannot inspect the installed runtime's migration history.", "run", "--rm", "--pull", "never",
                 "--network", "none", "--read-only", "--entrypoint", PLATFORM, image, "version")
    migrations = json.loads(raw)["identity"]["migrations"]
    if not migrations or target_migrations[:len(migrations)] != migrations:
        raise BackupError("Use a candidate that preserves the installed runtime's migration history.")


def compose_files(api):
    labels = api["settings"]["Labels"]
    directory = Path(labels["com.docker.compose.project.working_dir"])
    files = [Path(value) for value in labels["com.docker.compose.project.config_files"].split(",")]
    if not directory.is_absolute() or not directory.is_dir() or not files or any(
        not path.is_absolute() or not path.is_file() for path in files
    ):
        raise BackupError("Keep the installed project's original Compose files available for the update.")
    return directory, files


def image_pin(raw, image_id):
    lines = raw.decode().splitlines(keepends=True)
    matches = [index for index, line in enumerate(lines) if re.match(r"^\s*(?:export\s+)?RUNVERGE_IMAGE\s*=", line)]
    if len(matches) > 1:
        raise BackupError("Use one RUNVERGE_IMAGE value in the saved Compose settings.")
    pin = f"RUNVERGE_IMAGE={image_id}\n"
    if matches:
        lines[matches[0]] = pin
        return "".join(lines).encode()
    return raw + (b"\n" if not raw.endswith(b"\n") else b"") + pin.encode()


def installed_binding(config, api):
    bindings = json.loads(docker(config, "Cannot read the installed HTTPS binding.", "container", "inspect",
                                 "--format", "{{json .HostConfig.PortBindings}}", api["id"]))
    port, = bindings["8443/tcp"]
    return port["HostIp"], port["HostPort"]


def legacy_settings(config, api, settings, project, files, replicas):
    host, port = installed_binding(config, api)
    if ":" in host:
        host = f"[{host}]"
    values = {"COMPOSE_PROJECT_NAME": project, "COMPOSE_FILE": ":".join(map(str, files)),
              "RUNVERGE_PRIVATE_DIR": str(settings), "RUNVERGE_HTTPS_BIND": host,
              "RUNVERGE_HTTPS_PORT": port, "RUNVERGE_WORKER_REPLICAS": str(replicas)}
    for entry in api["settings"]["Env"]:
        if entry.startswith("RUNVERGE_EVENT_STREAM_LIMIT="):
            values["RUNVERGE_EVENT_STREAM_LIMIT"] = entry.partition("=")[2]
    if "RUNVERGE_MODEL_ENV_FILE" in os.environ:
        values["RUNVERGE_MODEL_ENV_FILE"] = os.environ["RUNVERGE_MODEL_ENV_FILE"]
    return "".join(f"{name}={compose_quote(value)}\n" for name, value in values.items()).encode()


def installed_workers(config, project):
    return docker(config, "Cannot list the installed workers.", "container", "ls", "--all", "--quiet",
                  "--filter", f"label=com.docker.compose.project={project}", "--filter",
                  "label=com.docker.compose.service=worker", "--filter", "label=com.docker.compose.oneoff=False").splitlines()


def environment_matches(config, api, selected, settings, project, workers, *, adding_worker_key=None):
    services = selected["services"]
    new_api = services["api"]
    expected = str(settings / "identity")
    mounts = json.loads(docker(config, "Cannot inspect the installed identity mount.", "container", "inspect",
                               "--format", "{{json .Mounts}}", api["id"]))
    port, = new_api["ports"]
    published = (port.get("host_ip", ""), str(port["published"]))
    if (new_api["command"] != api["settings"]["Cmd"] or not any(
            volume.get("source") == expected and volume.get("target") == "/run/runverge/identity"
            and volume.get("read_only") is True for volume in new_api["volumes"]) or not any(
            volume["Source"] == expected and volume["Destination"] == "/run/runverge/identity" and volume["RW"] is False
            for volume in mounts) or port["target"] != 8443 or published != installed_binding(config, api)):
        raise BackupError("The selected files must preserve the installed HTTPS and identity settings.")
    new = new_api["environment"]
    old = dict(value.split("=", 1) for value in api["settings"]["Env"] if "=" in value)
    if any(new.get(name) != old.get(name) for name in (
        "DATABASE_URL", "RUNVERGE_RECOVERY_CONTROL", "RUNVERGE_GITHUB_CI_CONFIG", "RUNVERGE_EVENT_STREAM_LIMIT",
    )):
        raise BackupError("The saved Compose settings differ from the installed API.")
    migrate = services["migrate"]
    network = selected["networks"]["default"]
    if (
        migrate["command"] != ["migrate"]
        or migrate.get("entrypoint") not in (None, [PLATFORM])
        or migrate["environment"].get("DATABASE_URL") != old["DATABASE_URL"]
        or set(migrate.get("networks", {})) != {"default"}
        or any(migrate.get(name) for name in ("network_mode", "extra_hosts", "links", "external_links", "dns"))
        or network["name"] != f"{project}_default"
        or network.get("external")
    ):
        raise BackupError("The migration service must use the verified RunVerge database on the project's default network.")
    for worker in workers:
        environment = json.loads(docker(config, "Cannot inspect the installed worker settings.", "container", "inspect",
                                       "--format", "{{json .Config.Env}}", worker))
        old = dict(value.split("=", 1) for value in environment if "=" in value)
        new = services["worker"]["environment"]
        if adding_worker_key and adding_worker_key not in old:
            old[adding_worker_key] = new.get(adding_worker_key)
        if any(old.get(name) != new.get(name) for name in set(old) | set(new) if name.startswith(("PLATFORM_", "DATABASE_URL"))):
            raise BackupError("Use the saved environment or the original model settings for the installed workers.")


def application_running(config, project):
    running = docker(config, "Cannot confirm the installed application state.", "container", "ls", "--format",
                     '{{.Label "com.docker.compose.service"}}', "--filter", f"label=com.docker.compose.project={project}",
                     "--filter", "label=com.docker.compose.oneoff=False")
    return bool({"api", "worker"}.intersection(running.splitlines()))


def execute(args, config, settings, operation):
    environment = settings / "compose.env"
    api = compose_service(config, args.project, "api")
    working, files = compose_files(api)
    current_image, db, _ = installed_database(config, args.project, for_restore=api["state"]["Status"] == "created")
    image_id, target_migrations = load_candidate(config)
    keys = private_path(args.keys_file, directory=False)
    private_path(keys.parent, directory=True)
    if operation in keys.parents:
        raise BackupError("Keep the archive key outside the update directory.")
    raw = read_input(environment, 65536, private=True) if environment.exists() else None
    workers = installed_workers(config, args.project)
    base = raw if raw is not None else legacy_settings(config, api, settings, args.project, files, len(workers))
    pinned = image_pin(base, image_id)
    journal = operation / "upgrade.json"
    request = {"project": args.project, "settings": str(settings), "db": db, "target_image": image_id,
               "keys_file": str(keys), "files": [str(path) for path in files], "working": str(working)}
    if journal.exists():
        state = json.loads(read_input(journal, 65536, private=True))
        if (state["request"] != request or (sha(raw) if raw is not None else None) not in
                (state["original_env_sha256"], state["pinned_env_sha256"])):
            raise BackupError("The installed project, image or private settings differ from this update.")
    else:
        if any(operation.iterdir()):
            raise BackupError("Choose a new update directory or one containing the saved update record.")
        if current_image == image_id:
            raise BackupError("The selected image is already installed. Use its original update directory to inspect the receipt.")
        if not workers:
            raise BackupError("The selected installation must have an existing worker service.")
        source_history(config, current_image, target_migrations)
        state = {"request": request, "source_image": current_image, "original_env_sha256": sha(raw) if raw is not None else None,
                 "pinned_env_sha256": sha(pinned), "worker_replicas": len(workers)}
        write_json(journal, state)
    if state.get("complete"):
        if current_image != image_id or api["state"].get("Health", {}).get("Status") != "healthy":
            raise BackupError("The project has changed since the completed update.")
        return state["receipt"]
    if current_image not in (state["source_image"], image_id) or sha(pinned) != state["pinned_env_sha256"]:
        raise BackupError("The current image or pinned Compose settings changed during the update.")

    def compose(path, label, *options, timeout=90):
        file_args = [argument for file in files for argument in ("-f", str(file))]
        return docker(config, label, "compose", "--project-name", args.project, "--project-directory", str(working),
                      *file_args, "--env-file", str(path), *options, timeout=timeout)

    with tempfile.TemporaryDirectory(prefix=".upgrade-", dir=settings) as temp:
        candidate = Path(temp) / "compose.env"
        write_private(candidate, pinned)
        model = json.loads(compose(candidate, "Cannot resolve the saved Compose configuration.", "config", "--format", "json"))
        if any(model["services"][service]["image"] != image_id for service in ("api", "migrate", "worker")):
            raise BackupError("The selected Compose files must use RUNVERGE_IMAGE for all RunVerge services.")
        environment_matches(config, api, model, settings, args.project, workers)
        if "backup" not in state:
            if current_image != state["source_image"]:
                raise BackupError("The old image must remain selected until its backup is verified.")
            compose(candidate, "Cannot stop the API and workers for backup.", "stop", "api", "worker")
            if application_running(config, args.project):
                raise BackupError("Wait until the installed API and workers have stopped before backup.")
            attempt = Path(tempfile.mkdtemp(prefix="backup-", dir=operation))
            report = {}
            try:
                backup(argparse.Namespace(project=args.project, keys_file=keys, out_dir=attempt / "archive"), report)
            finally:
                if report:
                    write_json(attempt / "receipt.json", report)
            if not report.get("verified") or report["image"] != state["source_image"]:
                raise BackupError("A verified backup from the original image is required.")
            state["backup"] = {"path": report["backup_dir"], "receipt_file": str(attempt / "receipt.json"), "verified": True,
                               "receipt_sha256": report["receipt_sha256"]}
            write_json(journal, state)
        else:
            if (not state.get("migrated") or current_image == state["source_image"]) and application_running(config, args.project):
                raise BackupError("The application started outside this update. Inspect the saved state and backup before resuming.")
            archive = private_path(Path(state["backup"]["path"]), directory=True)
            saved = json.loads(read_input(Path(state["backup"]["receipt_file"]), 1 << 20, private=True))
            if (not saved["verified"] or saved["receipt_sha256"] != state["backup"]["receipt_sha256"]
                    or saved["image"] != state["source_image"] or saved["backup_dir"] != str(archive)):
                raise BackupError("Check the previously verified backup receipt before resuming.")
            with recovery_workspace() as (verify_config, stage):
                mounts = [bind(stage, "/work"), mount_file(stage, keys, "keys.json")]
                verify_archive(verify_config, stage, state["source_image"], archive, mounts,
                               saved["receipt_sha256"], saved["manifest"])
        latest = read_input(environment, 65536, private=True) if environment.exists() else None
        if latest != raw:
            raise BackupError("The Compose settings changed during this update. Restore the selected settings before retrying.")
        if latest != pinned:
            write_private(environment, pinned)
        if not state.get("migrated"):
            compose(environment, "Migration failed. Inspect the migrate service and resume with the same update directory.",
                    "up", "--no-deps", "--no-build", "--pull", "never", "--exit-code-from", "migrate", "migrate", timeout=21 * 60)
            state["migrated"] = True
            write_json(journal, state)
        start = ("up", "--no-deps", "--no-build", "--pull", "never", "--wait", "--wait-timeout", "120")
        compose(environment, "The new API did not become ready. Check it and resume the same update.",
                *start, "api", timeout=180)
        compose(environment, "The workers did not become ready. Check them and resume the same update.",
                *start, "--scale", f"worker={state['worker_replicas']}", "worker", timeout=180)
    installed, final_db, _ = installed_database(config, args.project)
    if installed != image_id or final_db != db or len(installed_workers(config, args.project)) != state["worker_replicas"]:
        raise BackupError("The updated installation does not match the selected image and database.")
    state["receipt"] = {"project": args.project, "source_image": state["source_image"], "image": image_id, "database_preserved": True,
                        "worker_replicas": state["worker_replicas"], "backup": state["backup"], "compose_env": str(environment)}
    state["complete"] = True
    write_json(journal, state)
    return state["receipt"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, help="existing Compose project")
    parser.add_argument("--directory", required=True, type=Path, help="existing private settings directory")
    parser.add_argument("--keys-file", required=True, type=Path, help="archive key from the installed organization")
    parser.add_argument("--out-dir", required=True, type=Path, help="new private update directory or the same one on retry")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        if sys.platform != "linux" or not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", args.project):
            raise BackupError("Run on the Linux host and select the installed Compose project by name.")
        settings = private_path(args.directory, directory=True)
        parent = private_path(args.out_dir.parent, directory=True)
        operation = parent / args.out_dir.name
        with tempfile.TemporaryDirectory(prefix="runverge-upgrade-") as scratch:
            config = Path(scratch)
            descriptor = os.open(settings, os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                operation.mkdir(mode=0o700, exist_ok=True)
                operation = private_path(operation, directory=True)
                print(json.dumps(execute(args, config, settings, operation)))
            finally:
                os.close(descriptor)
    except BackupError as error:
        print(error, file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        print("The update could not be confirmed. Inspect its saved state and the selected Compose project.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
