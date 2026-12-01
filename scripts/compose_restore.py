#!/usr/bin/env python3
# SPDX-License-Identifier: Elastic-2.0
"""Inspect or import into a fresh RunVerge Compose project with execution held."""

import argparse
import json
import os
from pathlib import Path
import re
import sys

from compose_backup import (
    BackupError,
    DIGEST,
    archive_command,
    bind,
    installed_database,
    mount_file,
    private_path,
    recovery_workspace,
    write_database_config,
)


ARCHIVE_OPTIONS = (
    "--backup-dir", "/work/archive", "--keys-file", "/work/keys.json", "--staging-parent", "/work",
)


def archive_bindings(stage, args):
    archive = private_path(args.backup_dir, directory=True)
    keys = private_path(args.keys_file, directory=False)
    private_path(args.keys_file.parent, directory=True)
    if archive in keys.parents:
        raise BackupError("Keep the archive key file outside the backup directory.")
    (stage / "archive").mkdir(mode=0o700)
    return archive, keys, [bind(archive, "/work/archive"), mount_file(stage, keys, "keys.json")]


def mount_intent(stage, path, database_url):
    path = private_path(path, directory=False)
    private_path(path.parent, directory=True)
    with path.open(encoding="utf-8") as stream:
        intent = json.load(stream)
    if intent.get("database_url") != database_url:
        raise BackupError("The saved intent uses different database settings than this Compose project.")
    return mount_file(stage, path, "target.json")


def inspect(args, run, stage, database_url):
    failed = "Cannot inspect the selected target. Check its installed image, database and private intent."
    if args.intent_file is None:
        config = write_database_config(stage, database_url)
        return run(
            failed, "target-inspect", "--database-config", "/work/database.json",
            mounts=[mount_file(stage, config, "database.json")],
        )
    mounts = [mount_intent(stage, args.intent_file, database_url)]
    options = ("--target-config", "/work/target.json")
    target = run(failed, "target-inspect", *options, mounts=mounts)
    if target["state"] == "held":
        if args.backup_dir is not None:
            archive, _, archive_mounts = archive_bindings(stage, args)
            if archive in args.intent_file.resolve().parents:
                raise BackupError("Keep the target intent outside the backup directory.")
            return run(failed, "import-inspect", *options, *ARCHIVE_OPTIONS, mounts=[*mounts, *archive_mounts])
        return run(failed, "import-inspect", *options, mounts=mounts)
    return target


def import_archive(args, run, stage, database_url):
    if not re.fullmatch(r"inst_[0-9a-f]{32}", args.expected_installation_id):
        raise BackupError("Use the installation ID returned by inspecting the new target.")
    if not DIGEST.fullmatch(args.expected_receipt_sha256):
        raise BackupError("Use the SHA-256 receipt digest saved when creating the backup.")
    archive, keys, archive_mounts = archive_bindings(stage, args)
    parent = private_path(args.intent_out.parent, directory=True)
    intent = parent / args.intent_out.name
    if os.path.lexists(intent):
        raise BackupError("The target intent already exists. Use inspect with that saved intent.")
    if parent == archive or parent in archive.parents or archive in parent.parents or parent in keys.parents:
        raise BackupError("Keep the writable intent directory separate from the backup and archive key.")

    intent_path = f"/intent/{intent.name}"
    config = write_database_config(stage, database_url)
    prepared = run(
        "Target preparation was not confirmed. Inspect the selected target and any saved intent.",
        "target-prepare", *ARCHIVE_OPTIONS,
        "--database-config", "/work/database.json",
        "--expected-receipt-sha256", args.expected_receipt_sha256,
        "--expected-installation-id", args.expected_installation_id,
        "--intent-out", intent_path, "--confirm-new-target",
        mounts=[*archive_mounts, bind(parent, "/intent"), mount_file(stage, config, "database.json")],
    )
    config.unlink()
    if prepared["state"] != "empty_held" or prepared["target_id"] != args.expected_installation_id:
        raise BackupError("The preparation receipt differs from the selected target. Inspect the saved intent.")
    target = run(
        "Import was not confirmed. Use inspect with the saved target intent.",
        "archive-import", *ARCHIVE_OPTIONS, "--target-config", "/work/target.json",
        mounts=[*archive_mounts, mount_intent(stage, intent, database_url)],
    )
    if target["state"] != "committed_held" or any(
        target[field] != prepared[field] for field in ("target_id", "restore_id", "snapshot_sha256")
    ):
        raise BackupError("The import receipt differs from the saved target intent. Inspect the target.")
    return target


def execute(args, *, expected_runtime=None):
    if sys.platform != "linux":
        raise BackupError("Run this command on the Linux host of the Compose project.")
    with recovery_workspace() as (config, stage):
        image, db, database_url = installed_database(config, args.project, for_restore=True)

        if expected_runtime is not None and (image, db) != expected_runtime:
            raise BackupError("Recovery API image or database container differs from the reserved placement.")

        def run(label, *options, mounts=()):
            return archive_command(
                config, image, f"container:{db}", [bind(stage, "/work"), *mounts], label, *options,
            )

        if args.command == "inspect":
            return inspect(args, run, stage, database_url)
        return import_archive(args, run, stage, database_url)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    inspect_parser = commands.add_parser("inspect", help="inspect the new target or a saved import intent")
    inspect_parser.add_argument("--project", required=True, help="existing target Compose project name")
    inspect_parser.add_argument("--intent-file", type=Path, help="absolute path to the saved target intent")
    inspect_parser.add_argument("--backup-dir", type=Path, help="selected backup for inspecting retained recovery history")
    inspect_parser.add_argument("--keys-file", type=Path, help="private archive key for inspecting retained recovery history")
    import_parser = commands.add_parser("import", help="import a verified archive and keep execution held")
    import_parser.add_argument("--project", required=True, help="existing target Compose project name")
    import_parser.add_argument("--backup-dir", required=True, type=Path, help="absolute path to the backup directory")
    import_parser.add_argument("--keys-file", required=True, type=Path, help="absolute path to the private archive key")
    import_parser.add_argument("--expected-receipt-sha256", required=True, help="digest recorded at backup creation")
    import_parser.add_argument("--expected-installation-id", required=True, help="ID from inspecting the new target")
    import_parser.add_argument("--intent-out", required=True, type=Path, help="absolute path for the new private intent")
    import_parser.add_argument("--confirm-new-target", required=True, action="store_true",
                               help="confirm a separate fresh target isolated from the source")
    args = parser.parse_args()
    if args.command == "inspect" and (
        (args.backup_dir is None) != (args.keys_file is None) or (args.backup_dir is not None and args.intent_file is None)
    ):
        inspect_parser.error("Archive inspection requires --intent-file, --backup-dir and --keys-file.")
    os.umask(0o077)
    try:
        result = execute(args)
    except BackupError as error:
        print(error, file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError):
        print("Recovery could not be confirmed. Inspect the selected target and any saved intent.", file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
