#!/usr/bin/env python3
# SPDX-License-Identifier: Elastic-2.0
"""Use the installed recovery operator and start an admitted organization."""

import argparse
import fcntl
import ipaddress
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from compose_backup import BackupError, DIGEST, PLATFORM, docker, private_path
from compose_upgrade import image_pin, load_candidate, sha
from organization_github_ci import compose, compose_settings, runtime_file, write_json, write_private
from organization_setup import ROOT, compose_quote, read_input


OVERLAY = "deploy/organization-recovered.compose.yaml"
CA_MOUNT = "/run/runverge/recovery/ca.pem"


def expected_operator():
    digest = json.loads((ROOT / "bundle.json").read_bytes())["operator_binary_sha256"]
    if not isinstance(digest, str) or not DIGEST.fullmatch(digest):
        raise BackupError("Use the matching organization bundle with an operator checksum.")
    return digest


def check_operator(path, digest):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
            or stat.S_IMODE(info.st_mode) != 0o700 or sha(path.read_bytes()) != digest):
        raise BackupError("Select the private operator extracted from this exact bundle.")


def operator(config, destination):
    parent = private_path(destination.parent, directory=True)
    destination = parent / destination.name
    digest = expected_operator()
    if not os.path.lexists(destination):
        image, _ = load_candidate(config)
        container = docker(config, "Cannot open the verified image for operator extraction.", "create", "--pull", "never",
                           "--network", "none", image, "version").strip()
        if not DIGEST.fullmatch(container):
            raise BackupError("Cannot identify the temporary operator extraction container.")
        try:
            with tempfile.TemporaryDirectory(prefix=".operator-", dir=parent) as temporary:
                path = Path(temporary) / "platform"
                docker(config, "Cannot extract the operator from the image.", "cp", f"{container}:{PLATFORM}", str(path))
                path.chmod(0o700)
                check_operator(path, digest)
                try:
                    os.link(path, destination)
                except FileExistsError:
                    pass
        finally:
            docker(config, "Cannot remove the temporary operator extraction container.", "rm", container)
    check_operator(destination, digest)
    return {"operator": str(destination), "sha256": digest}


def admitted_runtime(operator_path, admission_path):
    private_path(operator_path.parent, directory=True)
    check_operator(operator_path, expected_operator())
    path = private_path(admission_path, directory=False)
    before = read_input(path, 1 << 20, private=True)
    try:
        result = subprocess.run([str(operator_path), "recovery", "handoff-runtime-prepare", "--private-output", str(path)],
                                check=True, capture_output=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
        raise BackupError("Cannot confirm the recorded recovery admission. Inspect the saved private output.") from None
    inspection = json.loads(result.stdout)
    if inspection["state"] != "recorded" or read_input(path, 1 << 20, private=True) != before:
        raise BackupError("Use an unchanged admission file with a recorded recovery outcome.")
    return json.loads(before), sha(before)


def runtime_env(admission, settings):
    oidc = json.loads(runtime_file(settings / "identity/oidc.json"))
    scopes = admission["request"]["owners"] + (admission["request"].get("members") or [])
    issuers = {scope["oidc_issuer"] for scope in scopes if scope.get("oidc_issuer")}
    if issuers and issuers != {oidc["issuer"]}:
        raise BackupError("Configure the exact issuer approved in the recovery admission.")
    url = urlsplit(admission["runtime_database_url"])
    if (url.scheme not in ("postgres", "postgresql") or not re.fullmatch(r"rvg_runtime_[a-f0-9]{32}", url.username or "")
            or not url.password):
        raise BackupError("Use the restricted runtime URL from the recorded admission.")
    options = parse_qsl(url.query, keep_blank_values=True, strict_parsing=True)
    parameters = dict(options)
    root_cert = Path(parameters.get("sslrootcert", ""))
    host = url.hostname
    try:
        loopback = ipaddress.ip_address(host).is_loopback
    except ValueError:
        loopback = host in (None, "localhost")
    if (len(parameters) != len(options) or parameters.get("sslmode") != "verify-full" or not root_cert.is_absolute()
            or loopback):
        raise BackupError("Use the admitted TLS database endpoint reachable by both the host and Compose services.")
    ca = read_input(root_cert, 1 << 20, trusted_root=True)
    options = [(name, CA_MOUNT if name == "sslrootcert" else value) for name, value in options]
    database_url = urlunsplit(url._replace(query=urlencode(options)))
    return database_url, ca


def install_file(path, raw, *, runtime=False):
    if os.path.lexists(path):
        before = runtime_file(path, 1 << 20) if runtime else read_input(path, 1 << 20, private=True)
        if before != raw:
            raise BackupError("A saved recovery file differs from the selected admission.")
    else:
        write_private(path, raw, runtime=runtime)


def start(config, args, settings):
    admission, admission_digest = admitted_runtime(args.operator, args.private_output)
    database_url, ca = runtime_env(admission, settings)
    project, environment, original, activated, enabled = compose_settings(settings, OVERLAY)
    image, _ = load_candidate(config)
    pinned = image_pin(activated, image)
    journal = settings / "recovery-start.json"
    request = {"project": project, "image": image, "admission_sha256": admission_digest,
               "env_sha256": sha(pinned), "ca_sha256": sha(ca)}
    if os.path.lexists(journal):
        if json.loads(read_input(journal, 16384, private=True)) != request:
            raise BackupError("This Compose project is already bound to a different recovery start.")
    else:
        containers = docker(config, "Cannot inspect the selected Compose project.", "container", "ls", "--all", "--quiet",
                            "--filter", f"label=com.docker.compose.project={project}")
        if enabled or containers.strip():
            raise BackupError("Select the fresh Compose project and settings prepared for the recovered application.")
        write_json(journal, request)
    install_file(settings / "recovery-runtime.env", ("DATABASE_URL=" + compose_quote(database_url) + "\n").encode())
    install_file(settings / "recovery-ca.pem", ca, runtime=True)
    with tempfile.TemporaryDirectory(prefix=".recovery-compose-", dir=settings) as temporary:
        candidate = Path(temporary) / "compose.env"
        write_private(candidate, pinned)
        model = json.loads(compose(project, candidate, "config", "--format", "json", capture=True))
        maintenance = {"db", "migrate", "admin"}
        for service, command in (("api", "serve"), ("worker", "worker")):
            spec = model["services"][service]
            if (spec["image"] != image or spec["command"][0] != command
                    or spec["environment"].get("DATABASE_URL") != database_url
                    or not any(mount["source"] == str(settings / "recovery-ca.pem")
                               and mount["target"] == CA_MOUNT and mount.get("read_only") is True
                               for mount in spec["volumes"])):
                raise BackupError("The recovery profile must use the admitted runtime, TLS CA and external database.")
        for name, spec in model["services"].items():
            if name in maintenance and spec.get("profiles") != ["local-database"]:
                raise BackupError("The recovery profile must keep database administration outside application startup.")
            if name not in maintenance and (set(spec.get("depends_on", {})).intersection(maintenance)
                    or spec.get("network_mode", "").removeprefix("service:") in maintenance):
                raise BackupError("Application startup must use the admitted database without creating a local database.")
        if read_input(environment, 65536, private=True) != original:
            raise BackupError("The Compose environment changed during recovery startup. Inspect it before retrying.")
        if original != pinned:
            write_private(environment, pinned)
    compose(project, environment, "up", "--no-build", "--pull", "never", "--wait", "--wait-timeout", "120", "api", "worker")
    return {"project": project, "image": image, "activation_id": admission["request"]["activation_id"],
            "compose_env": str(environment)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    extract = commands.add_parser("operator", help="extract the verified native recovery operator")
    extract.add_argument("--out", type=Path, required=True)
    launch = commands.add_parser("start", help="start a fresh Compose project on an admitted database")
    launch.add_argument("--directory", type=Path, required=True)
    launch.add_argument("--operator", type=Path, required=True)
    launch.add_argument("--private-output", type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        if sys.platform != "linux":
            raise BackupError("Run the organization recovery helper on the selected Linux host.")
        with tempfile.TemporaryDirectory(prefix="runverge-handoff-") as temporary:
            config = Path(temporary)
            if args.command == "operator":
                result = operator(config, args.out)
            else:
                settings = private_path(args.directory, directory=True)
                directory = os.open(settings, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                try:
                    fcntl.flock(directory, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    result = start(config, args, settings)
                finally:
                    os.close(directory)
        print(json.dumps(result, sort_keys=True))
    except BackupError as error:
        print(error, file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, subprocess.SubprocessError):
        print("The recovery helper could not finish. Check the selected private files and Compose project.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
