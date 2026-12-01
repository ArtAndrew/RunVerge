#!/usr/bin/env python3
# SPDX-License-Identifier: Elastic-2.0
"""Connect an installed RunVerge organization to a GitHub Actions workflow."""

import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
from http.client import HTTPSConnection, HTTPException
import json
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import sys
import tempfile
from urllib.parse import quote

from organization_setup import COMPOSE_FILES, ROOT, compose_quote, read_input


OVERLAY = "deploy/organization-github-ci.compose.yaml"
SOURCES_OVERLAY = "deploy/organization-github-ci-sources.compose.yaml"
COMMENT_KEY = "PLATFORM_TOOL_KEY_GITHUB_CI_COMMENT"
SOURCE_NAME = r"[a-z][a-z0-9-]{0,31}"
MAX_NAMED_SOURCES = 16
RUNTIME_UID = 10001
REPOSITORY = r"[A-Za-z0-9][A-Za-z0-9-]{0,98}/[A-Za-z0-9_.-]{1,100}"
ACTIONS_READ_TOKEN = rb"(?:github_pat_|ghs_)[A-Za-z0-9_-]{20,200}"
PROFILE_FIELDS = {
    "organization_id", "service_principal_id", "repository", "repository_id", "workflow_id", "branch",
    "agent_id", "agent_version", "budget_microusd", "max_per_hour",
}


def private_directory(path):
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise ValueError("Use the private settings directory owned by the deployment operator.")


def unique_mapping(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Each JSON field must appear once.")
    return result


def profile(path):
    value = json.loads(read_input(path, 16384), object_pairs_hook=unique_mapping)
    return validate_profile(value)


def validate_profile(value):
    if not isinstance(value, dict) or set(value) != PROFILE_FIELDS:
        raise ValueError("Use the GitHub CI profile fields from the bundle guide.")
    patterns = {
        "organization_id": r"org_[a-f0-9]{32}",
        "service_principal_id": r"svc_[a-f0-9]{32}",
        "agent_id": r"agt_[a-f0-9]{32}",
        "repository": REPOSITORY,
        "branch": r"[A-Za-z0-9][A-Za-z0-9_./-]{0,127}",
    }
    limits = {"repository_id": (1 << 63) - 1, "workflow_id": (1 << 63) - 1,
              "agent_version": (1 << 31) - 1, "budget_microusd": 1_000_000_000_000, "max_per_hour": 60}
    if (any(not isinstance(value[key], str) or not re.fullmatch(pattern, value[key])
            for key, pattern in patterns.items()) or value["repository"].endswith(("/.", "/.."))
            or any(type(value[key]) is not int or not 1 <= value[key] <= limit for key, limit in limits.items())):
        raise ValueError("Check the exact organization, service account, repository, workflow, agent and limits.")
    return value


def github_object(path, token, label):
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2026-03-10",
               "User-Agent": "RunVerge-CI-Setup"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    # Keep the token on the fixed HTTPS endpoint. HTTPSConnection does not
    # follow redirects or read proxy settings from the environment.
    connection = HTTPSConnection("api.github.com", timeout=10)
    try:
        connection.request("GET", path, headers=headers)
        with connection.getresponse() as response:
            if response.status != 200:
                raise ValueError(f"GitHub {label} lookup returned HTTP {response.status}. Check the name and read access.")
            limit = 256 << 10
            raw = response.read(limit + 1)
    except (OSError, HTTPException):
        raise ValueError(f"Could not reach GitHub for {label} lookup. Check this host's HTTPS access.") from None
    finally:
        connection.close()
    if len(raw) > limit:
        raise ValueError("GitHub returned a response larger than the lookup limit.")
    result = json.loads(raw, object_pairs_hook=unique_mapping)
    if not isinstance(result, dict):
        raise ValueError("GitHub returned an unexpected lookup response.")
    return result


def resolve_profile(path, token_file):
    selection = json.loads(read_input(path, 16384), object_pairs_hook=unique_mapping)
    required = PROFILE_FIELDS - {"repository_id", "workflow_id"} | {"workflow"}
    if not isinstance(selection, dict) or set(selection) != required:
        raise ValueError("Use the GitHub CI profile fields with workflow set to the filename in .github/workflows.")
    filename = selection.pop("workflow")
    if (not isinstance(filename, str) or not re.fullmatch(r"[^/\\\x00-\x1f\x7f]+\.ya?ml", filename)
            or len(filename.encode("utf-8")) > 255):
        raise ValueError("Enter a workflow filename ending in .yml or .yaml.")
    # Validate the local fields before contacting GitHub. The IDs from the two
    # responses replace these temporary values and are validated again.
    profile_data = validate_profile(dict(selection, repository_id=1, workflow_id=1))
    token = read_token(token_file, ACTIONS_READ_TOKEN)
    repo = profile_data["repository"]
    base = f"/repos/{repo}"
    repository = github_object(base, token, "repository")
    full_name = repository.get("full_name")
    if not isinstance(full_name, str) or full_name.lower() != repo.lower():
        raise ValueError("GitHub did not confirm the requested repository.")
    workflow = github_object(f"{base}/actions/workflows/{quote(filename, safe='')}", token, "workflow")
    if workflow.get("path") != f".github/workflows/{filename}" or workflow.get("state") != "active":
        raise ValueError("Select an active workflow with the exact filename in this repository.")
    return validate_profile(dict(profile_data, repository=full_name, repository_id=repository.get("id"),
                                 workflow_id=workflow.get("id")))


def read_token(path, pattern):
    if path is None:
        return ""
    raw = read_input(path, 1024, private=True).rstrip(b"\r\n")
    if not re.fullmatch(pattern, raw):
        raise ValueError("Use a private file containing a single supported GitHub token.")
    return raw.decode("ascii")


def write_private(path, raw, *, runtime=False, staging_directory=None):
    descriptor, temporary = tempfile.mkstemp(prefix=".github-ci-", dir=staging_directory or path.parent)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        if runtime:
            privileged("chown", f"{RUNTIME_UID}:{RUNTIME_UID}", "--", temporary)
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        Path(temporary).unlink(missing_ok=True)


def write_json(path, value, *, runtime=False, staging_directory=None):
    write_private(path, json_bytes(value), runtime=runtime, staging_directory=staging_directory)


def json_bytes(value):
    return (json.dumps(value, indent=2, sort_keys=True) + "\n").encode()


def privileged(*args, check=True, **kwargs):
    command = args if os.geteuid() == 0 else ("sudo", *args)
    return subprocess.run(command, check=check, **kwargs)


def compose_settings(settings, overlay_name=OVERLAY):
    path = settings / "compose.env"
    original = read_input(path, 65536, private=True)
    lines = original.decode("utf-8").splitlines(keepends=True)

    def value(name):
        matches = [(index, line.rstrip("\r\n").partition("=")[2]) for index, line in enumerate(lines)
                   if re.match(rf"^[ \t]*(?:export[ \t]+)?{name}[ \t]*=", line)]
        if len(matches) != 1 or not lines[matches[0][0]].startswith(name + "="):
            raise ValueError("Use an unambiguous compose.env from the organization setup helper.")
        return matches[0]

    def decode(raw):
        return json.loads(raw).replace("$$", "$") if raw.startswith('"') else raw

    _, project = value("COMPOSE_PROJECT_NAME")
    _, private_path = value("RUNVERGE_PRIVATE_DIR")
    index, file_list = value("COMPOSE_FILE")
    project = decode(project)
    files = decode(file_list).split(":")
    paths = [ROOT / item for item in files]
    base_names = [Path(item).name for item in COMPOSE_FILES[:2]]
    if (not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", project) or decode(private_path) != str(settings)
            or [path.name for path in paths[:2]] != base_names
            or any(not item or not path.is_file() for item, path in zip(files, paths))):
        raise ValueError("Select the installed organization and run this command from its unpacked bundle.")
    if overlay_name is None:
        return project, path, original, original, False
    overlays = sum(path.name == Path(overlay_name).name for path in paths)
    if overlays > 1:
        raise ValueError("The GitHub CI profile must appear once in the selected installation.")
    enabled = bool(overlays)
    if not enabled:
        line = lines[index]
        overlay = str(ROOT / overlay_name) if Path(files[0]).is_absolute() else overlay_name
        updated = ":".join([*files, overlay])
        if file_list.startswith('"') or Path(overlay).is_absolute():
            updated = compose_quote(updated)
        lines[index] = "COMPOSE_FILE=" + updated + line[len(line.rstrip("\r\n")):]
    return project, path, original, "".join(lines).encode(), enabled


def compose(project, path, *args, capture=False, stdin=None):
    env = os.environ.copy()
    for name in ("COMPOSE_FILE", "COMPOSE_PROJECT_NAME", "COMPOSE_PATH_SEPARATOR", "COMPOSE_ENV_FILES",
                 "DOCKER_HOST", "DOCKER_CONTEXT", "RUNVERGE_PRIVATE_DIR", "RUNVERGE_IMAGE", "RUNVERGE_MODEL_ENV_FILE",
                 "RUNVERGE_HTTPS_BIND", "RUNVERGE_HTTPS_PORT", "RUNVERGE_WORKER_REPLICAS", "RUNVERGE_EVENT_STREAM_LIMIT"):
        env.pop(name, None)
    command = ["docker", "--host", "unix:///var/run/docker.sock", "compose", "--project-name", project,
               "--env-file", str(path), *args]
    result = subprocess.run(command, cwd=ROOT, env=env, check=True, stdin=stdin,
                            stdout=subprocess.PIPE if capture else subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return result.stdout


def runtime_file(path, limit=16384):
    metadata = privileged("stat", "-c", "%u:%g:%f:%h:%s", "--", path, stdout=subprocess.PIPE).stdout
    uid, gid, mode, links, size = metadata.decode().strip().split(":")
    mode = int(mode, 16)
    if (int(uid) != RUNTIME_UID or int(gid) != RUNTIME_UID or not stat.S_ISREG(mode)
            or stat.S_IMODE(mode) != 0o600 or links != "1" or not 0 < int(size) <= limit):
        raise ValueError("Check the owner and permissions of the private intake file.")
    return privileged("cat", "--", path, stdout=subprocess.PIPE).stdout


def read_issued_key(keyfile, desired):
    issued = json.loads(runtime_file(keyfile), object_pairs_hook=unique_mapping)
    if (issued["organization_id"] != desired["organization_id"]
            or issued["principal_id"] != desired["service_principal_id"]
            or not re.fullmatch(r"aps_[A-Za-z0-9_-]{43}", issued["token"])
            or issued["key"]["role_ceiling"] != "member"):
        raise ValueError("The saved service key does not match the selected intake account.")
    return issued


def expired(key):
    expires = datetime.fromisoformat(key["expires_at"].replace("Z", "+00:00"))
    return expires <= datetime.now(timezone.utc)


def issue_key(staging, project, environment, desired, ttl):
    privileged("install", "-d", "-o", str(RUNTIME_UID), "-g", str(RUNTIME_UID), "-m", "0700", "--", staging)
    keyfile = staging / "key.json"
    if privileged("test", "-e", keyfile, check=False).returncode == 0:
        issued = read_issued_key(keyfile, desired)
        if not expired(issued["key"]):
            return issued
        privileged("rm", "--", keyfile)
    compose(project, environment, "--profile", "admin", "run", "--rm", "-T",
            "-v", str(staging) + ":/run/runverge/ci-issue", "admin", "issue-service-token",
            "--organization", desired["organization_id"], "--principal", desired["service_principal_id"],
            "--role-ceiling", "member", "--ttl", f"{ttl}s", "--reason", "GitHub Actions intake",
            "--out", "/run/runverge/ci-issue/key.json")
    issued = read_issued_key(keyfile, desired)
    if expired(issued["key"]):
        raise ValueError("The new intake key expired during setup. Check the organization key lifetime.")
    return issued


def clear_staging(staging):
    if staging.exists():
        privileged("rm", "-f", "--", staging / "key.json")
        privileged("rmdir", "--", staging)


def key_receipt(issued):
    return {name: issued["key"][name] for name in ("id", "expires_at")}


def connection_paths(settings, source, *, create=False):
    if source is None:
        directory = settings / "github-ci"
        if create:
            directory.mkdir(mode=0o700, exist_ok=True)
        private_directory(directory)
        return directory, directory / "receiver.json", directory / "comment.env"

    base = settings / "github-ci-sources"
    directory = base / "connections" / source
    for parent in (base, directory.parent, directory):
        if create:
            parent.mkdir(mode=0o700, exist_ok=True)
        private_directory(parent)
    receivers = base / "receivers"
    if create and not os.path.lexists(receivers):
        receivers.mkdir(mode=0o700)
        # Only this directory is mounted in the API. Its files stay mode 0600
        # and owned by the API user, while the host operator can add profiles.
        receivers.chmod(0o755)
    info = receivers.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o755:
        raise ValueError("Use the receiver directory created by the GitHub CI setup helper.")
    return directory, receivers / (source + ".json"), base / "comment.env"


def check_receiver_scope(settings, receiver, desired):
    legacy = settings / "github-ci" / "receiver.json"
    base = settings / "github-ci-sources"
    named = base / "receivers"
    candidates = [legacy] if os.path.lexists(legacy) else []
    if os.path.lexists(named):
        private_directory(base)
        info = named.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o755:
            raise ValueError("Check the saved GitHub CI receiver directory.")
        entries = list(named.iterdir())
        if (len(entries) > MAX_NAMED_SOURCES or
                (receiver.parent == named and receiver not in entries and len(entries) == MAX_NAMED_SOURCES)):
            raise ValueError("This installation supports up to 16 named GitHub CI connections.")
        if any(not re.fullmatch(SOURCE_NAME + r"\.json", path.name) for path in entries):
            raise ValueError("Check the saved GitHub CI receiver filenames.")
        candidates.extend(entries)
    scope = ("repository_id", "workflow_id", "branch")
    for candidate in candidates:
        if candidate == receiver:
            continue
        if candidate == legacy:
            private_directory(legacy.parent)
        existing = json.loads(runtime_file(candidate), object_pairs_hook=unique_mapping)
        if existing["organization_id"] == desired["organization_id"]:
            if existing["max_per_hour"] != desired["max_per_hour"]:
                raise ValueError("Use the same hourly CI task limit for each connection in this organization.")
            if all(existing[name] == desired[name] for name in scope):
                raise ValueError("This repository, workflow and branch are already connected to the organization.")


def write_comment_credential(path, key, token):
    line = f"{key}={token}\n".encode()
    original = read_input(path, 16384, private=True) if os.path.lexists(path) else b""
    if original and not original.endswith(b"\n"):
        raise ValueError("Check the saved GitHub CI comment credentials.")
    entries = original.splitlines(keepends=True)
    selected = [entry for entry in entries if entry.startswith(key.encode() + b"=")]
    if selected:
        if selected != [line]:
            raise ValueError("This GitHub CI connection already has a different comment credential.")
    else:
        write_private(path, original + line)


def configure(args, settings):
    desired = profile(args.profile)
    actions = read_token(args.actions_read_token_file, ACTIONS_READ_TOKEN)
    comment = read_token(args.comment_token_file, rb"[A-Za-z0-9_-]{20,512}")
    request = hashlib.sha256(json.dumps([desired, args.ttl_seconds, actions, comment], sort_keys=True).encode()).hexdigest()
    source = args.source
    overlay = SOURCES_OVERLAY if source else OVERLAY
    project, environment, original, activated, enabled = compose_settings(settings, overlay)
    if not (ROOT / overlay).is_file():
        raise ValueError("Use the organization bundle containing the GitHub CI profile.")
    directory, receiver, comment_path = connection_paths(settings, source, create=True)
    plan_path, secret_path = directory / "activation.json", directory / "webhook-secret"
    check_receiver_scope(settings, receiver, desired)
    if os.path.lexists(plan_path):
        plan = json.loads(read_input(plan_path, 16384, private=True), object_pairs_hook=unique_mapping)
        if not isinstance(plan, dict) or plan.get("version") != 1 or plan.get("request") != request:
            raise ValueError("This connection already has different settings. Use the existing-connection instructions.")
    else:
        if ((not source and (enabled or os.path.lexists(comment_path))) or
                any(os.path.lexists(path) for path in (receiver, secret_path, directory / "issue"))):
            raise ValueError("This installation already has a GitHub CI connection. Use its existing settings.")
        compose(project, environment, "config", "--quiet")
        plan = {"version": 1, "request": request}
        write_json(plan_path, plan)

    if "service_key" not in plan:
        if not secret_path.exists():
            write_private(secret_path, (secrets.token_hex(32) + "\n").encode())
        secret = read_token(secret_path, rb"[a-f0-9]{64}")
        issued = issue_key(directory / "issue", project, environment, desired, args.ttl_seconds)
        config = {key: value for key, value in desired.items() if key != "service_principal_id"}
        config.update(service_token=issued["token"], webhook_secret=secret)
        if actions:
            config["actions_read_token"] = actions
        if comment:
            credential = COMMENT_KEY if not source else COMMENT_KEY + "_" + source.upper().replace("-", "_")
            tool_id = "github-ci-comment" if not source else "github-ci-comment-" + source
            compose(project, environment, "--profile", "admin", "run", "--rm", "-T", "admin", "install-github-ci-comment",
                    "--organization", desired["organization_id"], "--repository", desired["repository"],
                    "--tool-id", tool_id, "--credential-environment", credential)
            write_comment_credential(comment_path, credential, comment)
        write_json(receiver, config, runtime=True, staging_directory=directory)
        plan["service_key"] = key_receipt(issued)
        write_json(plan_path, plan)
    clear_staging(directory / "issue")

    if not enabled:
        with tempfile.TemporaryDirectory(prefix=".compose-check-", dir=settings) as scratch:
            candidate = Path(scratch) / "compose.env"
            write_private(candidate, activated)
            compose(project, candidate, "config", "--quiet")
            if source:
                check_intake_key(project, candidate, desired["service_principal_id"], plan["service_key"]["id"],
                                 hashlib.sha256(runtime_file(receiver)).hexdigest(), source=source)
        if read_input(environment, 65536, private=True) != original:
            raise ValueError("The project settings changed during setup. Run the command again with the saved settings.")
        write_private(environment, activated)
    elif source and not plan.get("ready"):
        check_intake_key(project, environment, desired["service_principal_id"], plan["service_key"]["id"],
                         hashlib.sha256(runtime_file(receiver)).hexdigest(), source=source)
        compose(project, environment, "up", "--no-build", "--pull", "never", "--wait", "--wait-timeout", "90",
                "--no-deps", "--force-recreate", "api")
    compose(project, environment, "up", "--no-build", "--pull", "never", "--wait", "--wait-timeout", "90", "api", "worker")
    if source and not plan.get("ready"):
        plan["ready"] = True
        write_json(plan_path, plan)
    webhook_path = "/hooks/github/ci" if not source else "/hooks/github/ci/" + source
    return {"project": project, "webhook_path": webhook_path, "webhook_secret_file": str(secret_path),
            "initial_service_key": plan["service_key"], "reads_logs": bool(actions), "can_prepare_comment": bool(comment)}


def rotation_record(path, request):
    if not path.exists():
        return None
    saved = json.loads(read_input(path, 16384, private=True), object_pairs_hook=unique_mapping)
    if not isinstance(saved, dict) or saved.get("version") != 1:
        raise ValueError("Check the saved intake-key rotation record.")
    if saved["request"] == request:
        return saved
    if not saved.get("complete"):
        raise ValueError("An intake-key replacement is in progress. Repeat that command with its original inputs.")
    return None


def check_intake_key(project, environment, principal, key, digest, *, retire=None, source=None):
    if retire is None:
        invocation = ["run", "--rm", "--no-deps", "-T", "api"]
    else:
        invocation = ["exec", "-T", "api", "/app/bin/platform"]
    command = ["github-ci-intake-key", "--principal", principal, "--key", key, "--config-sha256", digest]
    if source:
        command += ["--source", source]
    if retire is not None:
        command += ["--retire", retire]
    compose(project, environment, *invocation, *command)


def rotate_intake(args, settings):
    previous = args.rotate_intake_key
    if not re.fullmatch(r"key_[a-f0-9]{32}", previous):
        raise ValueError("Select the current intake key ID from Service accounts.")
    if args.actions_read_token_file or args.comment_token_file:
        raise ValueError("Use the profile, current key ID and optional lifetime to rotate only the intake key.")
    desired = profile(args.profile)
    source = args.source
    project, environment, _, _, enabled = compose_settings(settings, SOURCES_OVERLAY if source else OVERLAY)
    if not enabled:
        raise ValueError("Enable the GitHub CI profile for this organization before replacing its key.")
    directory, receiver, _ = connection_paths(settings, source)
    journal, staging = directory / "rotation.json", directory / "rotation-issue"
    raw = runtime_file(receiver)
    digest = hashlib.sha256(raw).hexdigest()
    config = json.loads(raw, object_pairs_hook=unique_mapping)
    scope = {name: value for name, value in desired.items() if name != "service_principal_id"}
    if any(config.get(name) != value for name, value in scope.items()):
        raise ValueError("The profile must match the configured receiver's organization, workflow, agent and limits.")
    principal = desired["service_principal_id"]
    request = {"organization_id": desired["organization_id"], "principal_id": principal,
               "previous": previous, "ttl_seconds": args.ttl_seconds}
    state = rotation_record(journal, request)
    if state is None:
        check_intake_key(project, environment, principal, previous, digest, source=source)
        state = {"version": 1, "request": request, "previous_sha256": digest}
        write_json(journal, state)
    if state.get("complete"):
        if digest != state["replacement_sha256"]:
            raise ValueError("The receiver has changed since the saved rotation.")
    else:
        if digest not in (state["previous_sha256"], state.get("replacement_sha256")):
            raise ValueError("The receiver file changed during key replacement. Inspect the saved rotation before retrying.")
        if state.get("replacement") and expired(state["replacement"]):
            state = {"version": 1, "request": request, "previous_sha256": digest}
            write_json(journal, state)
        if digest != state.get("replacement_sha256"):
            issued = issue_key(staging, project, environment, desired, args.ttl_seconds)
            updated = json_bytes(dict(config, service_token=issued["token"]))
            replacement_digest = hashlib.sha256(updated).hexdigest()
            if "replacement_sha256" in state and state["replacement_sha256"] != replacement_digest:
                raise ValueError("The staged key changed during replacement. Inspect the saved rotation.")
            state.update(replacement=key_receipt(issued), replacement_sha256=replacement_digest)
            write_json(journal, state)
            if hashlib.sha256(runtime_file(receiver)).hexdigest() != digest:
                raise ValueError("The receiver file changed during key replacement. Inspect the saved rotation before retrying.")
            write_private(receiver, updated, runtime=True, staging_directory=directory)
        if not state.get("ready"):
            compose(project, environment, "up", "--no-build", "--pull", "never", "--wait", "--wait-timeout", "90",
                    "--no-deps", "--force-recreate", "api")
            state["ready"] = True
            write_json(journal, state)
        else:
            compose(project, environment, "up", "--no-build", "--pull", "never", "--wait", "--wait-timeout", "90",
                    "--no-deps", "api")
        check_intake_key(project, environment, principal, state["replacement"]["id"],
                         state["replacement_sha256"], retire=previous, source=source)
        state["complete"] = True
        write_json(journal, state)
    clear_staging(staging)
    return {"project": project, "retired_service_key_id": previous, "service_key": state["replacement"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, help="private directory from organization setup")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--profile", type=Path, help="GitHub CI profile JSON without tokens")
    mode.add_argument("--resolve-profile", type=Path, help="look up repository and workflow IDs by filename")
    parser.add_argument("--source", help="name for an additional GitHub Actions connection")
    parser.add_argument("--actions-read-token-file", type=Path)
    parser.add_argument("--comment-token-file", type=Path)
    parser.add_argument("--ttl-seconds", default=3600, type=int, help="intake service key lifetime within organization policy")
    parser.add_argument("--rotate-intake-key", metavar="CURRENT_KEY_ID", help="replace the current key and revoke it after API readiness")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        if args.resolve_profile is not None:
            if (args.directory is not None or args.rotate_intake_key is not None or args.comment_token_file is not None
                    or args.source is not None):
                raise ValueError("Use only --resolve-profile and an optional --actions-read-token-file for the GitHub lookup.")
            print(json.dumps(resolve_profile(args.resolve_profile, args.actions_read_token_file), indent=2, sort_keys=True))
            return 0
        if args.directory is None:
            parser.error("--directory is required with --profile")
        if args.source is not None and not re.fullmatch(SOURCE_NAME, args.source):
            raise ValueError("Use a lowercase source name beginning with a letter and containing up to 32 letters, digits and hyphens.")
        settings = Path(os.path.abspath(args.directory))
        if not 1 <= args.ttl_seconds <= 86400:
            raise ValueError("Choose a service-key lifetime of 1 to 86400 seconds within the organization's policy.")
        private_directory(settings)
        directory = os.open(settings, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fcntl.flock(directory, fcntl.LOCK_EX | fcntl.LOCK_NB)
            operation = rotate_intake if args.rotate_intake_key is not None else configure
            print(json.dumps(operation(args, settings), sort_keys=True))
        finally:
            os.close(directory)
    except BlockingIOError:
        print("Another setup is using this private directory. Try again when it finishes.", file=sys.stderr)
        return 1
    except (UnicodeError, json.JSONDecodeError, KeyError, TypeError):
        print("Check the GitHub CI profile and saved activation files.", file=sys.stderr)
        return 1
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    except (OSError, subprocess.CalledProcessError):
        print("GitHub CI setup stopped. Check the saved installation, service account and Compose status, then repeat the same command.",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
