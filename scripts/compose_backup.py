#!/usr/bin/env python3
# SPDX-License-Identifier: Elastic-2.0
"""Create and verify an encrypted backup of an installed RunVerge Compose project."""

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile


DOCKER_HOST = "unix:///var/run/docker.sock"
PLATFORM = "/app/bin/platform"
CONTAINER_FIELDS = (
    '{"id":{{json .Id}},"state":{{json .State}},'
    '"network_mode":{{json .HostConfig.NetworkMode}},"networks":{{json .NetworkSettings.Networks}}'
)
API_FIELDS = ',"image":{{json .Image}},"settings":{{json .Config}}'
IMAGE_ID = re.compile(r"sha256:[0-9a-f]{64}")
DIGEST = re.compile(r"[0-9a-f]{64}")
DATABASE_URL = re.compile(
    r"postgres://runverge:([A-Za-z0-9_-]+)@db:5432/runverge\?sslmode=disable"
)


class BackupError(Exception):
    pass


def private_path(path, directory):
    if not path.is_absolute():
        raise BackupError("Use absolute paths for recovery files and directories.")
    info = path.lstat()
    expected = stat.S_IFDIR | 0o700 if directory else stat.S_IFREG | 0o600
    if info.st_uid != os.geteuid() or info.st_mode != expected:
        raise BackupError("Use directories with mode 0700 and files with mode 0600, owned by you.")
    if not directory and info.st_nlink != 1:
        raise BackupError("Private recovery files must have a single hard link.")
    return path.resolve(strict=True)


def docker(config, label, *args, timeout=30):
    try:
        result = subprocess.run(
            ["docker", "--config", str(config), "--host", DOCKER_HOST, *args],
            env={"PATH": os.environ.get("PATH", os.defpath)},
            capture_output=True,
            encoding="utf-8",
            timeout=timeout,
            check=True,
        )
    except (OSError, subprocess.SubprocessError, UnicodeError):
        # Docker errors may contain installed configuration. Report the failed step.
        raise BackupError(label) from None
    return result.stdout


def compose_service(config, project, service):
    unavailable = f"Expected one installed {service} container in Compose project {project}."
    ids = docker(
        config, "Cannot list containers on the local Docker engine.",
        "container", "ls", "--all", "--quiet", "--no-trunc",
        "--filter", f"label=com.docker.compose.project={project}",
        "--filter", f"label=com.docker.compose.service={service}",
        "--filter", "label=com.docker.compose.oneoff=False",
    ).splitlines()
    if len(ids) != 1 or not DIGEST.fullmatch(ids[0]):
        raise BackupError(unavailable)
    fields = CONTAINER_FIELDS + (API_FIELDS if service == "api" else "") + "}"
    container = json.loads(docker(config, unavailable, "container", "inspect", "--format", fields, ids[0]))
    if container["id"] != ids[0]:
        raise BackupError(unavailable)
    return container


def installed_database(config, project, *, for_restore=False):
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", project):
        raise BackupError("Use the existing Compose project name.")
    api = compose_service(config, project, "api")
    db = compose_service(config, project, "db")
    api_state = api["state"]["Status"]
    if for_restore:
        workers = docker(
            config, "Cannot inspect the target project's running workers.",
            "container", "ls", "--quiet",
            "--filter", f"label=com.docker.compose.project={project}",
            "--filter", "label=com.docker.compose.service=worker",
        )
        if api_state not in {"created", "exited"} or workers.strip():
            raise BackupError("Keep the target project's API and workers stopped during recovery.")
    state = db["state"]
    if not state["Running"] or state["Paused"] or state.get("Health", {}).get("Status") != "healthy":
        raise BackupError("Start the selected Compose project's database and wait until it is healthy.")
    network_name = f"{project}_default"
    network_id = db["networks"].get(network_name, {}).get("NetworkID")
    api_network_id = api["networks"].get(network_name, {}).get("NetworkID")
    # An API prepared with Compose --no-start has no attached network endpoint yet.
    unstarted_api = for_restore and api_state == "created" and not api_network_id
    if (
        api["network_mode"] != network_name
        or db["network_mode"] != network_name
        or not network_id
        or (api_network_id != network_id and not unstarted_api)
    ):
        raise BackupError("The API and database must use the selected project's default Compose network.")
    network = json.loads(docker(
        config, "Cannot inspect the selected Compose network.", "network", "inspect", network_id,
    ))[0]
    if (
        network["Driver"] != "bridge"
        or network["Scope"] != "local"
        or network["Labels"].get("com.docker.compose.project") != project
        or network["Labels"].get("com.docker.compose.network") != "default"
    ):
        raise BackupError("The selected Compose project must use its own local bridge network.")

    image = api["image"]
    settings = api["settings"]
    if (
        not IMAGE_ID.fullmatch(image)
        or settings["Entrypoint"] != [PLATFORM]
        or settings["Cmd"][:1] != ["serve"]
    ):
        raise BackupError("The selected API must use the installed RunVerge runtime image.")
    urls = [value.partition("=")[2] for value in settings["Env"] if value.startswith("DATABASE_URL=")]
    database = DATABASE_URL.fullmatch(urls[0]) if len(urls) == 1 else None
    if not database:
        raise BackupError("Use the database configuration generated by RunVerge's Compose setup.")
    # Use the database container's own loopback so no DNS alias or host port can select another database.
    password = database.group(1)
    return image, db["id"], f"postgres://runverge:{password}@127.0.0.1:5432/runverge?sslmode=disable"


def bind(source, target, read_only=False):
    if any(character in str(source) for character in ',\"\r\n'):
        raise BackupError("Docker bind paths must be free of commas, quotes and line breaks.")
    mount = f"type=bind,source={source},target={target}"
    return mount + (",readonly" if read_only else "")


def archive_command(config, image, network, mounts, label, *args):
    mount_args = [argument for mount in mounts for argument in ("--mount", mount)]
    result = docker(
        config, label, "run", "--rm", "--pull", "never", "--network", network,
        "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true",
        "--pids-limit", "64", "--log-driver", "none", "--user", f"{os.geteuid()}:{os.getegid()}",
        "--entrypoint", PLATFORM, *mount_args, image, "recovery", *args,
        timeout=21 * 60,
    )
    return json.loads(result)


@contextmanager
def recovery_workspace():
    with tempfile.TemporaryDirectory(prefix="runverge-compose-recovery-") as temporary:
        scratch = Path(temporary)
        config = scratch / "docker"
        config.mkdir(mode=0o700)
        stage = scratch / "staging"
        stage.mkdir(mode=0o700)
        yield config, stage


def mount_file(stage, source, name):
    (stage / name).touch(mode=0o600)
    return bind(source, f"/work/{name}", read_only=True)


def write_database_config(stage, database_url):
    path = stage.parent / "database.json"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as stream:
        json.dump({"database_url": database_url}, stream)
    return path


def verify_archive(config, stage, image, output, mounts, digest, manifest):
    # Only the selected archive is visible to the verifier. It opens its lock for writing.
    (stage / "verify" / "archive").mkdir(parents=True, mode=0o700)
    (stage / "verify").chmod(0o700)
    verified = archive_command(
        config, image, "none", [*mounts, bind(output, "/work/verify/archive")],
        "The archive exists, but its verification failed. Keep the creation receipt and inspect the archive.",
        "archive-verify", "--backup-dir", "/work/verify/archive", "--expected-receipt-sha256", digest,
        "--keys-file", "/work/keys.json", "--staging-parent", "/work",
    )
    if verified["receipt_sha256"] != digest or verified["manifest"] != manifest:
        raise BackupError("The verification report differs from the creation receipt. Inspect the archive.")
    return verified["scope"]


def backup(args, report):
    if sys.platform != "linux":
        raise BackupError("Run this command on the Linux host of the Compose project.")
    keys = private_path(args.keys_file, directory=False)
    private_path(args.keys_file.parent, directory=True)
    parent = private_path(args.out_dir.parent, directory=True)
    output = parent / args.out_dir.name
    if os.path.lexists(output):
        raise BackupError("Choose a new backup directory. The selected output already exists.")
    if parent in keys.parents:
        raise BackupError("Keep the key file outside the backup output parent directory.")
    archive_dir = f"/backups/{output.name}"

    with recovery_workspace() as (config, stage):
        image, db, dsn = installed_database(config, args.project)
        database_file = write_database_config(stage, dsn)
        mounts = [bind(stage, "/work"), mount_file(stage, keys, "keys.json")]
        archive_options = ("--keys-file", "/work/keys.json", "--staging-parent", "/work")
        created = archive_command(
            config, image, f"container:{db}",
            [*mounts, bind(parent, "/backups"), mount_file(stage, database_file, "database.json")],
            "Backup creation failed. Inspect the selected output directory before retrying.",
            "backup-create", "--database-config", "/work/database.json", "--out-dir", archive_dir,
            *archive_options,
        )
        database_file.unlink()
        digest = created["receipt_sha256"]
        manifest = created["manifest"]
        if not isinstance(digest, str) or not DIGEST.fullmatch(digest) or not isinstance(manifest, dict):
            raise BackupError("The backup did not return a valid creation receipt. Inspect the selected output.")
        report.update(project=args.project, image=image, backup_dir=str(output),
                      receipt_sha256=digest, manifest=manifest, verified=False)
        report["verification_scope"] = verify_archive(config, stage, image, output, mounts, digest, manifest)
        report["verified"] = True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, help="existing Compose project name")
    parser.add_argument("--keys-file", required=True, type=Path, help="absolute path to the private archive key")
    parser.add_argument("--out-dir", required=True, type=Path, help="absolute path to a new backup directory")
    os.umask(0o077)
    report = {}
    try:
        backup(parser.parse_args(), report)
    except BackupError as error:
        print(error, file=sys.stderr)
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError):
        print("The backup could not be confirmed. Check the private paths and selected Compose project.", file=sys.stderr)
    if report:
        print(json.dumps(report))
    return 0 if report.get("verified") else 1


if __name__ == "__main__":
    raise SystemExit(main())
