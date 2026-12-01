#!/usr/bin/env python3
# SPDX-License-Identifier: Elastic-2.0
"""Package locally built RunVerge images and the organization deployment files."""

import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import sys
import tarfile

from verify_foundation import source_manifest


ROOT = Path(__file__).resolve().parents[1]
ARCHITECTURES = ("amd64", "arm64")
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9][A-Za-z0-9.-]{0,63})?")
DIGEST = re.compile(r"[0-9a-f]{64}")
OCI_DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
SYSTEM_FILES = {
    "etc/ssl/certs/ca-certificates.crt": 0o644,
    "usr/local/bin/runverge-healthcheck": 0o755,
}
INSTALLATION_METADATA = {"app/bundle.json", "app/installation.json", "app/source-files.json"}
ELF_MACHINES = {"amd64": 62, "arm64": 183}
DEPLOYMENT_FILES = (
    "LICENSE",
    "contracts/PROTOCOL-LICENSE",
    "examples/supplier-offers/LICENSE",
    "examples/supplier-offers/README.md",
    "examples/supplier-offers/01-delivery-window.txt",
    "examples/supplier-offers/02-missing-freight.txt",
    "examples/supplier-offers/03-conflicting-terms.txt",
    "deploy/compose.yaml",
    "deploy/organization.compose.yaml",
    "deploy/provider-restore.compose.yaml",
    "deploy/mcp-document.example.json",
    "deploy/organization-install.example.json",
    "deploy/organization-local-model.compose.yaml",
    "deploy/organization-github-ci.compose.yaml",
    "deploy/organization-github-ci-sources.compose.yaml",
    "deploy/organization-recovered.compose.yaml",
    "deploy/pilot.compose.yaml",
    "deploy/supplier-pilot.compose.yaml",
    "deploy/pilot-model.sh",
    "deploy/pilot-postgres.sh",
    "deploy/keycloak/runverge-client.json",
    "deploy/postgres/10-runtime.sql",
    "deploy/postgres/20-profile.sh",
    "deploy/postgres/healthcheck.sh",
    "deploy/provider-local-model.compose.yaml",
    "scripts/provider_local_model.py",
    "deploy/provider-oidc.compose.yaml",
    "scripts/provider_identity.py",
    "scripts/provider_api.py",
    "scripts/provider_billing.py",
    "scripts/provider_capacity.py",
    "scripts/provider_journal.py",
    "scripts/provider_overview.py",
    "scripts/provider_panel.py",
    "scripts/provider_panel.css",
    "scripts/provider_provision.py",
    "scripts/provider_reconciliation.py",
    "scripts/provider_usage.py",
    "scripts/provider_upgrade.py",
    "scripts/provider_restore.py",
    "scripts/pilot_start.py",
    "docs/PROVIDER-API.md",
    "docs/LINUX-SERVER.md",
    "scripts/server_setup.py",
    "scripts/organization_setup.py",
    "scripts/organization_install.py",
    "scripts/organization_openrouter.py",
    "scripts/organization_document_source.py",
    "scripts/model_key.py",
    "scripts/organization_github_ci.py",
    "scripts/compose_backup.py",
    "scripts/compose_restore.py",
    "scripts/compose_handoff.py",
    "scripts/compose_upgrade.py",
    "docs/ORGANIZATION-BUNDLE.md",
    "docs/TEAM-REVIEW.md",
    "docs/TWO-PERSON-PILOT.md",
    "docs/SUPPLIER-PILOT.md",
    "docs/MCP-READ.md",
    "docs/ORGANIZATION-COMPOSE.md",
    "docs/GITHUB-CI.md",
    "docs/KEYCLOAK.md",
    "docs/LICENSING.md",
    "docs/LOCAL-MODELS.md",
    "docs/OPENROUTER.md",
    "docs/RECOVERY-ACCOUNTING.md",
    "docs/RECOVERY-ACCOUNTING-REVIEW.md",
    "docs/RECOVERY-ARCHIVES.md",
    "docs/RECOVERY-CONTAINER-STOP.md",
    "docs/RECOVERY-DATABASE-FENCE.md",
    "docs/RECOVERY-EVIDENCE.md",
    "docs/RECOVERY-PROVISIONING.md",
    "docs/RECOVERY-READING.md",
    "docs/RECOVERY-RECONCILIATION.md",
    "docs/RECOVERY-USAGE.md",
)


class BundleError(Exception):
    pass


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def read_member(archive, member):
    if isinstance(member, str):
        member = archive.getmember(member)
    if not member.isfile() or member.size > 1024 * 1024:
        raise BundleError("Invalid image metadata member.")
    with archive.extractfile(member) as stream:
        return stream.read()


def application_inputs(inventory):
    # Deployment scripts can be updated alongside an unchanged runtime. Bind
    # the compiled application, web sources and the database settings generator.
    return {
        name: digest for name, digest in inventory.items()
        if name.startswith(("cmd/", "internal/", "web/"))
        or name in {"go.mod", "go.sum", "scripts/server_setup.py", "examples/supplier-offers/02-missing-freight.txt"}
    }


def read_filesystem(archive, layers, architecture):
    metadata, files, directories = {}, {}, set()
    for layer in layers:
        digest = layer["digest"]
        path = f"blobs/{digest.replace(':', '/')}"
        with archive.extractfile(path) as data:
            raw = data.read()
        if len(raw) != layer["size"] or f"sha256:{sha256(raw)}" != digest:
            raise BundleError("An image layer differs from its manifest digest.")
        with tarfile.open(fileobj=io.BytesIO(raw), mode="r|*") as filesystem:
            for member in filesystem:
                name = member.name.removeprefix("./")
                path = PurePosixPath(name)
                if not name or path.is_absolute() or ".." in path.parts or path.as_posix() != name:
                    raise BundleError("An image layer contains an invalid filesystem path.")
                if member.isdir():
                    if name in ("app", "app/bin") and member.mode != 0o755:
                        raise BundleError("The backup operator cannot traverse the runtime executable path.")
                    directories.add(name)
                    continue
                if not member.isfile() or name in files:
                    raise BundleError("An image layer contains an unsupported or repeated file.")
                with filesystem.extractfile(member) as data:
                    head = data.read(20)
                    if name in ("app/bin/platform", "usr/local/bin/runverge-healthcheck"):
                        if head[:6] != b"\x7fELF\x02\x01" or int.from_bytes(head[18:20], "little") != ELF_MACHINES[architecture]:
                            raise BundleError("A runtime binary differs from the selected architecture.")
                    if name in INSTALLATION_METADATA:
                        if member.size > 1024 * 1024:
                            raise BundleError("Invalid installed bundle metadata size.")
                        payload = head + data.read()
                        metadata[name] = payload
                        file_hash = sha256(payload)
                    else:
                        digest = hashlib.sha256(head)
                        for chunk in iter(lambda: data.read(1024 * 1024), b""):
                            digest.update(chunk)
                        file_hash = digest.hexdigest()
                files[name] = {"sha256": file_hash, "size": member.size, "mode": member.mode}

    system = {name: attrs["mode"] for name, attrs in files.items() if not name.startswith("app/")}
    app = {name.removeprefix("app/"): attrs for name, attrs in files.items()
           if name.startswith("app/") and name not in {"app/bundle.json", "app/installation.json"}}
    expected_dirs = {
        str(parent) for name in files for parent in PurePosixPath(name).parents if str(parent) != "."
    } | {"state", "pilot-db", "pilot-runtime"}
    if system != SYSTEM_FILES or directories != expected_dirs or directories & files.keys():
        raise BundleError("Unexpected filesystem contents in the RunVerge runtime image.")
    return metadata, app


def inspect_image(image, version, architecture, current_application):
    tag = f"runverge:{version}-linux-{architecture}"
    with tarfile.open(fileobj=io.BytesIO(image), mode="r:gz") as archive:
        manifest, = json.loads(read_member(archive, "manifest.json"))
        if manifest["RepoTags"] != [tag]:
            raise BundleError(f"Expected one Docker image tagged {tag}.")
        config_bytes = read_member(archive, manifest["Config"])
        config_digest = sha256(config_bytes)
        config = json.loads(config_bytes)
        runtime = config["config"]
        allowed_environment = {
            "HOME=/tmp", "TZ=UTC",
            "PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
        }
        if (
            (config["os"], config["architecture"]) != ("linux", architecture)
            or runtime["Entrypoint"] != ["/app/bin/platform"]
            or runtime["User"] != "10001:10001"
            or runtime["WorkingDir"] != "/app"
            or set(runtime["Env"]) - allowed_environment
        ):
            raise BundleError(f"{tag} is outside the expected RunVerge image profile.")

        descriptor, = json.loads(read_member(archive, "index.json"))["manifests"]
        if not OCI_DIGEST.fullmatch(descriptor["digest"]):
            raise BundleError("Invalid image manifest digest.")
        image_digest = descriptor["digest"].split(":", 1)[1]
        if descriptor["annotations"]["org.opencontainers.image.ref.name"] != tag.split(":", 1)[1]:
            raise BundleError("The OCI tag differs from the Docker tag.")
        image_manifest = read_member(archive, f"blobs/sha256/{image_digest}")
        image_metadata = json.loads(image_manifest)
        layers = image_metadata["layers"]
        if not all(OCI_DIGEST.fullmatch(layer["digest"]) for layer in layers):
            raise BundleError("Invalid image layer reference.")
        layer_names = [f"blobs/{layer['digest'].replace(':', '/')}" for layer in layers]
        if (
            sha256(image_manifest) != image_digest
            or len(image_manifest) != descriptor["size"]
            or image_metadata["config"]["digest"] != f"sha256:{config_digest}"
            or image_metadata["config"]["size"] != len(config_bytes)
            or manifest["Config"] != f"blobs/sha256/{config_digest}"
            or manifest["Layers"] != layer_names
        ):
            raise BundleError("The image manifest does not bind its selected configuration and layers.")

        expected_members = {
            "blobs", "blobs/sha256", "manifest.json", "index.json", "oci-layout",
            f"blobs/sha256/{image_digest}", manifest["Config"], *layer_names,
        }
        members = archive.getmembers()
        if (
            {member.name for member in members} != expected_members
            or len(members) != len(expected_members)
            or any(not member.isfile() and not member.isdir() for member in members)
        ):
            raise BundleError("The Docker archive contains unsupported or repeated entries.")
        installed, app_files = read_filesystem(archive, layers, architecture)
        bundle_bytes = installed["app/bundle.json"]
        bundle = json.loads(bundle_bytes)
        identity = bundle["identity"]
        installation = json.loads(installed["app/installation.json"])
        if (
            bundle["format"] != "runverge-native-bundle-v1"
            or bundle["product"] != "RunVerge"
            or bundle["version"] != version
            or (identity["os"], identity["arch"]) != ("linux", architecture)
            or not DIGEST.fullmatch(identity["source_sha256"])
            or installation["manifest_sha256"] != sha256(bundle_bytes)
        ):
            raise BundleError("The installed RunVerge bundle does not match the requested release.")
        expected_files = {item["path"]: {key: item[key] for key in ("sha256", "size", "mode")}
                          for item in bundle["files"]}
        if len(expected_files) != len(bundle["files"]) or app_files != expected_files or "bin/platform" not in app_files:
            raise BundleError("The installed application files differ from the native bundle manifest.")
        source_inventory = installed["app/source-files.json"]
        if (
            sha256(source_inventory) != identity["source_sha256"]
            or application_inputs(json.loads(source_inventory)) != current_application
        ):
            raise BundleError("The installed runtime does not match the current application sources.")
    return {
        "format": "runverge-organization-bundle-v1",
        "version": version,
        "architecture": architecture,
        "image": tag,
        "image_manifest_sha256": image_digest,
        "image_config_sha256": config_digest,
        "runtime_bundle_sha256": sha256(bundle_bytes),
        "operator_binary_sha256": expected_files["bin/platform"]["sha256"],
        "runtime_identity": identity,
    }


def prebuilt_profile(tag):
    services = "".join(
        f"  {name}:\n    <<: *prebuilt\n    build: !reset null\n"
        for name in ("api", "worker", "migrate", "admin")
    )
    return (
        "# SPDX-License-Identifier: Elastic-2.0\n"
        "# Load after the organization Compose profile.\n"
        "x-prebuilt: &prebuilt\n"
        f"  image: ${{RUNVERGE_IMAGE:-{tag}}}\n"
        "  pull_policy: never\n"
        "services:\n"
        + services
    ).encode()


def write_bundle(output, image, identity, files):
    prefix = f"runverge-{identity['version']}-organization-linux-{identity['architecture']}"
    archive_path = output / f"{prefix}.tar.gz"
    entries = dict(files)
    entries["README.md"] = (
        f"# RunVerge {identity['version']} for Linux {identity['architecture']}\n\n"
        "Run one task with a colleague using your organization's sign-in and a local CPU model. Use fictional material for this development build.\n\n"
        "## Try a supplier comparison locally\n\n"
        "On Linux with Docker Engine, Compose and Python 3, run `python3 scripts/pilot_start.py` from this unpacked directory. "
        "It starts Workspace on loopback with a local CPU model, a published comparison agent and three private sign-in files. "
        "The first start downloads about 986 MB of model weights. [Sign in and compare offers with a colleague](docs/SUPPLIER-PILOT.md).\n\n"
        "## Set up corporate sign-in\n\n"
        "On the Linux server, prepare a Workspace HTTPS certificate and key, an OIDC client secret, and the first owner's stable subject. "
        "The [setup guide](docs/ORGANIZATION-BUNDLE.md#install-and-sign-in) lists filenames, callback settings and Docker requirements.\n\n"
        "Copy the setup template once and replace its angle-bracket fields with your own values. "
        "Relative paths in the JSON start in the directory containing your copy.\n\n"
        "```sh\ncp -i deploy/organization-install.example.json \"$HOME/runverge-setup.json\"\n```\n\n"
        "After editing the file, check the inputs and start the installation from this directory.\n\n"
        "```sh\npython3 scripts/organization_install.py --config \"$HOME/runverge-setup.json\" --check &&\n"
        "python3 scripts/organization_install.py --config \"$HOME/runverge-setup.json\"\n```\n\n"
        "Open the returned `workspace` address, sign in, and add your colleague under **Members**. "
        "Follow the [supplier comparison](examples/supplier-offers/README.md) to publish the agent, submit the two offers "
        "and record a decision on the draft. To have one agent draft and another check the work, follow the "
        "[two-agent review guide](docs/TEAM-REVIEW.md#create-the-team).\n"
        "\nFor a provider trial, [start the local controller and provision two separate Workspaces](docs/PROVIDER-API.md#start-the-controller).\n"
    ).encode()
    entries["deploy/prebuilt.compose.yaml"] = prebuilt_profile(identity["image"])
    entries["bundle.json"] = (json.dumps(identity, indent=2, sort_keys=True) + "\n").encode()
    entries["image.tar.gz"] = image
    entries["SHA256SUMS"] = "".join(f"{sha256(data)}  {name}\n" for name, data in sorted(entries.items())).encode()
    parents = {parent for name in entries for parent in PurePosixPath(name).parents}
    temporary = archive_path.with_suffix(".partial")
    with temporary.open("xb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
        with tarfile.open(fileobj=compressed, mode="w|") as archive:
            for parent in sorted(parents, key=lambda path: (len(path.parts), str(path))):
                entry = tarfile.TarInfo(str(PurePosixPath(prefix) / parent))
                entry.type = tarfile.DIRTYPE
                entry.mode = 0o755
                archive.addfile(entry)
            for name, data in sorted(entries.items()):
                entry = tarfile.TarInfo(f"{prefix}/{name}")
                entry.size = len(data)
                entry.mode = 0o755 if name.endswith(".sh") else 0o644
                archive.addfile(entry, io.BytesIO(data))
    temporary.rename(archive_path)
    return archive_path


def build(version, output, images):
    if not VERSION.fullmatch(version):
        raise BundleError("Use an explicit RunVerge version.")
    payloads = {arch: images[arch].read_bytes() for arch in ARCHITECTURES}
    current_application = application_inputs(source_manifest())
    identities = {arch: inspect_image(payloads[arch], version, arch, current_application) for arch in ARCHITECTURES}
    shared = [{key: value for key, value in metadata["runtime_identity"].items() if key != "arch"}
              for metadata in identities.values()]
    if shared[0] != shared[1]:
        raise BundleError("The two runtime images have different source or migration identities.")
    files = {}
    for name in DEPLOYMENT_FILES:
        path = ROOT / name
        if not path.is_file() or path.resolve() != path:
            raise BundleError(f"Expected a regular deployment file at {name}.")
        files[name] = path.read_bytes()
    output.mkdir(mode=0o700)
    bundles = [write_bundle(output, payloads[arch], identities[arch], files) for arch in ARCHITECTURES]
    with (output / "SHA256SUMS").open("x", encoding="utf-8") as sums:
        for path in bundles:
            sums.write(f"{sha256(path.read_bytes())}  {path.name}\n")
    return bundles


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True)
    parser.add_argument("--amd64-image", required=True, type=Path, help="gzip-compressed Docker save archive")
    parser.add_argument("--arm64-image", required=True, type=Path, help="gzip-compressed Docker save archive")
    parser.add_argument("--output", required=True, type=Path, help="new output directory")
    args = parser.parse_args()
    try:
        bundles = build(args.version, args.output, {"amd64": args.amd64_image, "arm64": args.arm64_image})
    except BundleError as error:
        print(error, file=sys.stderr)
        return 1
    except (OSError, tarfile.TarError, ValueError, KeyError, TypeError, AttributeError, IndexError):
        print("Organization packaging failed. Check the image archives, deployment files and output path.", file=sys.stderr)
        return 1
    for path in bundles:
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
