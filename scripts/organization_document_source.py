#!/usr/bin/env python3
# SPDX-License-Identifier: Elastic-2.0
"""Connect a bearer-authenticated MCP document source or rotate its service token."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from compose_backup import BackupError, DOCKER_HOST, PLATFORM, compose_service, docker
from compose_upgrade import environment_matches, installed_workers
from organization_github_ci import compose, compose_settings, private_directory
from organization_setup import read_input


def worker_volume(config, project, settings, deployment):
    api = compose_service(config, project, "api")
    workers = installed_workers(config, project)
    volume = project + "_document_keys"
    services = deployment["services"]
    if (api["state"]["Status"] != "running" or not workers
            or any(services[name]["image"] != api["image"] for name in ("api", "worker", "admin"))
            or services["admin"]["environment"]["DATABASE_URL"] != services["api"]["environment"]["DATABASE_URL"]):
        raise ValueError("Select the running organization and its installed worker and admin image.")
    environment_matches(config, api, deployment, settings, project, workers)
    driver, scope, options, labels = json.loads(docker(config, "The installed bundle needs a document key volume.", "volume",
                               "inspect", "--format", "[{{json .Driver}},{{json .Scope}},{{json .Options}},{{json .Labels}}]", volume))
    if (driver != "local" or scope != "local" or options or not labels or labels.get("com.docker.compose.project") != project
            or labels.get("com.docker.compose.volume") != "document_keys"):
        raise ValueError("The document key volume must belong to this organization.")
    readers = docker(config, "Cannot verify the document key volume users.", "container", "ls", "--all",
                     "--quiet", "--filter", "volume=" + volume).splitlines()
    if set(readers) != set(workers):
        raise ValueError("Only this organization's workers may mount its document keys.")
    for worker in workers:
        state, image, mounts = json.loads(docker(config, "Cannot verify the worker's read-only key mount.",
            "container", "inspect", "--format", "[{{json .State.Status}},{{json .Image}},{{json .Mounts}}]", worker))
        matches = [m for m in mounts if m.get("Destination") == "/state" or m.get("Name") == volume]
        if (state != "running" or image != api["image"] or len(matches) != 1
                or matches[0]["Destination"] != "/state" or matches[0].get("Type") != "volume" or matches[0].get("Name") != volume or matches[0].get("RW") is not False):
            raise ValueError("Upgrade the installed worker to the bundle with read-only document keys.")
    # Also reject a dormant service configured to expose this volume on its next start.
    volume_names = {key for key, spec in deployment["volumes"].items() if spec["name"] == volume}
    declared = []
    for name, service in services.items():
        for mount in service.get("volumes", []):
            if mount.get("type") == "volume" and mount.get("source") in volume_names:
                declared.append((name, mount["target"], mount.get("read_only")))
    if declared != [("worker", "/state", True)]:
        raise ValueError("The saved deployment must mount document keys only in the worker.")
    return volume, api["image"]


def configure(settings, profile_file, token_file):
    project, env, _, _, _ = compose_settings(settings, overlay_name=None)
    raw = read_input(profile_file, 128 * 1024, private=True)
    key = read_input(token_file, 4098, private=True)
    if not re.fullmatch(rb"(?=.{1,4096}(?:\r?\n)?\Z)[A-Za-z0-9._~+/-]+=*(?:\r?\n)?", key):
        raise ValueError("The token file must contain one bearer token of up to 4096 bytes.")
    admin = ("--profile", "admin", "run", "--rm", "-T", "--no-deps", "--pull", "never", "admin", "organization-mcp-read")
    with tempfile.TemporaryFile() as profile, tempfile.TemporaryDirectory() as scratch:
        profile.write(raw)
        profile.seek(0)
        config = Path(scratch)
        deployment = json.loads(compose(project, env, "--profile", "*", "config", "--format", "json", capture=True))
        volume, image = worker_volume(config, project, settings, deployment)
        binding = json.loads(compose(project, env, *admin, "binding", capture=True, stdin=profile))
        ref = binding.pop("credential_ref")
        if not re.fullmatch(r"document-key-v1:[0-9a-f]{64}", ref):
            raise ValueError("The installed admin returned an invalid document source binding.")
        profile.seek(0)
        installed = json.loads(compose(project, env, *admin, capture=True, stdin=profile))
        if installed != binding:
            raise ValueError("The installed source does not match the reviewed binding.")
        subprocess.run(["docker", "--config", str(config), "--host", DOCKER_HOST, "run", "--rm", "-i", "--pull", "never",
                        "--network", "none", "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
                        "--user", "10001:10001", "--mount", f"type=volume,source={volume},destination=/state",
                        "--entrypoint", PLATFORM, image, "document-key-put", ref],
                       input=key, env={"PATH": os.environ.get("PATH", os.defpath)}, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return installed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True, help="installed organization's private settings")
    parser.add_argument("--profile", type=Path, required=True, help="private source JSON with bearer authentication")
    parser.add_argument("--token-file", type=Path, required=True, help="private file containing the source service's bearer token")
    args = parser.parse_args()
    settings = args.directory.absolute()
    os.umask(0o077)
    try:
        private_directory(settings)
        fd = os.open(settings, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = configure(settings, args.profile, args.token_file)
        finally:
            os.close(fd)
    except BlockingIOError:
        parser.exit(1, "Another operation is using this organization. Retry after it completes.\n")
    except (OSError, KeyError, TypeError, UnicodeError, json.JSONDecodeError, subprocess.SubprocessError):
        parser.exit(1, "Could not connect the document source. Check the installed bundle, private files and profile version.\n")
    except (ValueError, BackupError) as error:
        parser.exit(1, str(error) + "\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
