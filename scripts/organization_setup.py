#!/usr/bin/env python3
# SPDX-License-Identifier: Elastic-2.0
"""Prepare a new organization installation from an unpacked RunVerge bundle."""

import argparse
import base64
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import ssl
import stat
import subprocess
import sys
import tempfile
import unicodedata
from urllib.parse import urlsplit

from server_setup import initialize


ROOT = Path(__file__).resolve().parents[1]
COMPOSE_FILES = (
    "deploy/compose.yaml",
    "deploy/organization.compose.yaml",
    "deploy/prebuilt.compose.yaml",
)
LOCAL_MODEL = "deploy/organization-local-model.compose.yaml"


def compose_quote(value):
    return json.dumps(str(value).replace("$", "$$"), ensure_ascii=False)


def https_url(value, *, origin=False):
    error = "Use the exact HTTPS Workspace origin or identity provider issuer."
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError:
        raise ValueError(error) from None
    if (not value.startswith("https://") or not parts.hostname or parts.username is not None
            or len(value.encode("utf-8")) > 2048 or re.search(r"%(?![0-9a-fA-F]{2})", value)
            or "?" in value or "#" in value or any(character.isspace() or unicodedata.category(character) == "Cc" for character in value)
            or port == 0 or (origin and parts.path)):
        raise ValueError(error)
    return port or 443


def read_input(path, limit, *, private=False, trusted_root=False):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        owned = info.st_uid == os.geteuid() or (trusted_root and info.st_uid == 0)
        if (not stat.S_ISREG(info.st_mode) or not owned
                or info.st_mode & (0o077 if private else 0o022)):
            raise ValueError(f"Use a regular file you own with private permissions for {path.name}.")
        raw = stream.read(limit + 1)
    if not raw or len(raw) > limit:
        raise ValueError(f"{path.name} is empty or exceeds the configuration limit.")
    return raw


def stage_identity(args, directory):
    for name in ("client-secret", "tls.crt", "tls.key", "idp-ca.pem"):
        source = args.identity_files / name
        if name == "idp-ca.pem" and not os.path.lexists(source):
            continue
        private = name in {"client-secret", "tls.key"}
        raw = read_input(source, 16 << 10 if name == "client-secret" else 1 << 20, private=private)
        if name == "client-secret":
            value = raw.rstrip(b"\r\n")
            try:
                valid = value and len(value) <= 8192 and all(unicodedata.category(ch) != "Cc" for ch in value.decode("utf-8"))
            except UnicodeDecodeError:
                valid = False
            if not valid:
                raise ValueError("The OIDC client secret must be one UTF-8 value of up to 8192 bytes.")
        (directory / name).write_bytes(raw)
    try:
        ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(
            directory / "tls.crt", directory / "tls.key", password=lambda: ""
        )
        if (directory / "idp-ca.pem").exists():
            ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT).load_verify_locations(directory / "idp-ca.pem")
    except (OSError, ssl.SSLError):
        raise ValueError("Check the Workspace certificate chain, matching unencrypted key and optional IdP CA.") from None
    oidc = {
        "issuer": args.issuer,
        "client_id": args.client_id,
        "public_origin": args.public_origin,
        "redirect_uri": args.public_origin + "/auth/oidc/callback",
        "token_auth_method": "client_secret_basic",
        "client_secret_ref": {"file": "client-secret"},
        "deployment_seed_ref": {"file": "deployment-seed.b64"},
    }
    if (directory / "idp-ca.pem").exists():
        oidc["root_ca_file"] = "idp-ca.pem"
    if args.backchannel_logout:
        oidc["backchannel_logout"] = True
    (directory / "oidc.json").write_text(json.dumps(oidc, indent=2) + "\n", encoding="utf-8")
    (directory / "deployment-seed.b64").write_bytes(base64.b64encode(secrets.token_bytes(32)) + b"\n")


def install_staged_identity(staging, identity):
    install = ["sudo", "install"] if os.geteuid() != 0 else ["install"]
    subprocess.run([*install, "-d", "-o", "10001", "-g", "10001", "-m", "0700", "--", identity], check=True)
    subprocess.run([*install, "-o", "10001", "-g", "10001", "-m", "0600", "--",
                    *sorted(staging.iterdir()), identity], check=True)


def listener(args):
    origin_port = https_url(args.public_origin, origin=True)
    https_url(args.issuer)
    if (not args.client_id or not args.client_id.isprintable() or args.client_id != args.client_id.strip()
            or len(args.client_id.encode("utf-8")) > 512):
        raise ValueError("Enter the identity provider's client ID.")
    port = origin_port if args.https_port is None else args.https_port
    if not 1 <= port <= 65535:
        raise ValueError("Choose an HTTPS port between 1 and 65535.")
    address = ipaddress.ip_address(args.bind)
    bind = f"[{address}]" if address.version == 6 else str(address)
    return bind, port


def prepare(args, *, compose_directory=None):
    compose_files = COMPOSE_FILES + ((LOCAL_MODEL,) if args.local_model else ())
    if not all((ROOT / filename).is_file() for filename in compose_files):
        raise ValueError("Run this helper from the unpacked organization bundle.")
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", args.project_name):
        raise ValueError("Choose a Compose project name using lowercase letters, digits, hyphens or underscores.")
    bind, port = listener(args)
    settings = Path(os.path.abspath(args.directory))
    if any(ord(character) < 32 for character in str(settings)):
        raise ValueError("The private directory path cannot contain control characters.")
    if os.path.lexists(settings):
        raise ValueError("The private directory already exists. Use its saved configuration for an existing installation.")
    with tempfile.TemporaryDirectory(prefix="runverge-identity-") as scratch:
        staging = Path(scratch)
        stage_identity(args, staging)
        initialize(settings)
        install_staged_identity(staging, settings / "identity")
    environment = settings / "compose.env"
    # Quote the path for Compose's env-file parser and escape interpolation.
    private_path = compose_quote(compose_directory if compose_directory is not None else settings)
    with environment.open("x", encoding="utf-8") as stream:
        stream.write(f"COMPOSE_PROJECT_NAME={args.project_name}\n"
                     f"COMPOSE_FILE={':'.join(compose_files)}\n"
                     f"RUNVERGE_PRIVATE_DIR={private_path}\n"
                     f"RUNVERGE_HTTPS_BIND={bind}\n"
                     f"RUNVERGE_HTTPS_PORT={port}\n")
    return {"compose_env": str(environment), "workspace": args.public_origin,
            "local_model_profile": args.local_model}


def setup_arguments(parser, *, named_project=True):
    parser.add_argument("--directory", type=Path, default=ROOT / "deploy/private")
    parser.add_argument("--identity-files", type=Path, required=True,
                        help="directory containing client-secret, tls.crt, tls.key and optional idp-ca.pem")
    if named_project:
        parser.add_argument("--project-name", default="runverge-organization")
    parser.add_argument("--public-origin", required=True)
    parser.add_argument("--issuer", required=True)
    parser.add_argument("--client-id", default="runverge-workspace")
    parser.add_argument("--bind", default="127.0.0.1", help="Linux interface address for Workspace HTTPS")
    parser.add_argument("--https-port", type=int, help="override the port on the Linux host")
    parser.add_argument("--local-model", action="store_true")
    parser.add_argument("--backchannel-logout", action="store_true")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    setup_arguments(parser)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        print(json.dumps(prepare(args)))
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    except (OSError, subprocess.CalledProcessError):
        print("Setup could not finish. Check the input files, Linux install permissions and the selected private directory.",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
