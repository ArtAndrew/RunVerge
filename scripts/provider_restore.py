#!/usr/bin/env python3
# SPDX-License-Identifier: Elastic-2.0
"""Recover a provider export in a new private Compose project for historical reads."""

import argparse
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile

import compose_restore
from compose_backup import BackupError, DIGEST, bind, mount_file, private_path, recovery_workspace, verify_archive
from compose_upgrade import load_candidate
import provider_provision as host


def compose(env, project, *args):
    return host.command([*host.compose_command(project), '--file', str(host.REPO / 'deploy/provider-restore.compose.yaml'),
                         *args], env, 'Prepare isolated recovery services', timeout=180)


def inspect_target(project, runtime, intent=None, archive=None, keys=None):
    return compose_restore.execute(argparse.Namespace(command='inspect', project=project, intent_file=intent,
                                                     backup_dir=archive, keys_file=keys), expected_runtime=runtime)


def verify_input(image, archive, keys, digest):
    raw = host.read_private_file(archive / 'receipt.json', 1 << 20, 'Cannot read the archive receipt')
    manifest = json.loads(raw)
    with recovery_workspace() as (config, work):
        verify_archive(config, work, image, archive, [bind(work, '/work'), mount_file(work, keys, 'keys.json')],
                       digest, manifest)
    return manifest['plaintext_sha256']


def reserve(directory, binding, env):
    registry = directory / 'restore.json'
    if registry.exists() or registry.is_symlink():
        plan = json.loads(host.read_private_file(registry, 16384, 'Invalid saved recovery project'))
        host.require(plan['input'] == binding and re.fullmatch(r'runverge-restore-[a-f0-9]{24}', plan['project']),
                     'Retry with the original archive, receipt, image and key')
        return plan
    host.require(not any(directory.iterdir()), 'Select a new empty private recovery directory')
    project = 'runverge-restore-' + secrets.token_hex(12)
    for command in (['ps', '-aq'], ['volume', 'ls', '-q'], ['network', 'ls', '-q']):
        host.require(not host.command([*host.DOCKER, *command, '--filter', 'label=com.docker.compose.project=' + project],
                                      env, 'Reserve isolated project'), 'Recovery project already exists')
    plan = {'input': binding, 'project': project}
    host.save_plan(registry, plan)
    return plan


def database_binding(project, env):
    db = compose(env, project, 'ps', '--quiet', 'db')
    host.require(re.fullmatch(r'[0-9a-f]{64}', db), 'Expected one running recovery database')
    network = project + '_default'
    network_id, internal, members = host.inspect('network', network, env, '.Id', '.Internal', '.Containers')
    mounts, networks, port_bindings, labels = host.inspect('container', db, env, '.Mounts', '.NetworkSettings.Networks',
                                                           '.HostConfig.PortBindings', '.Config.Labels')
    host.require(internal and set(members or {}) == {db} and set(networks) == {network}
                 and networks[network]['NetworkID'] == network_id and not port_bindings
                 and labels.get('com.docker.compose.project') == project and labels.get('com.docker.compose.service') == 'db',
                 'Only the private recovery database may run on its internal network')
    data = [m for m in mounts if m['Destination'] == '/var/lib/postgresql']
    volume = project + '_postgres'
    host.require(len(data) == 1 and data[0].get('Type') == 'volume' and data[0].get('Name') == volume,
                 'Recovery database must use its dedicated volume')
    holders = host.command([*host.DOCKER, 'ps', '--all', '--quiet', '--no-trunc', '--filter', 'volume=' + volume],
                           env, 'Check recovery volume usage').splitlines()
    host.require(holders == [db], 'Another container can access the recovery database volume')
    driver, scope, options, volume_labels = host.inspect('volume', volume, env, '.Driver', '.Scope', '.Options', '.Labels')
    host.require(driver == 'local' and scope == 'local' and not options and volume_labels.get('com.docker.compose.project') == project
                 and volume_labels.get('com.docker.compose.volume') == 'postgres',
                 'Unexpected recovery volume owner or backing storage')
    return {'container': db, 'network': network_id, 'volume': volume}


def run(args):
    directory = args.directory
    host.require(sys.platform == 'linux' and directory.is_absolute() and directory.name not in ('', '.', '..') and DIGEST.fullmatch(args.expected_receipt_sha256),
                 'Use the Linux Docker host, an absolute recovery directory and the saved receipt SHA-256')
    parent = private_path(directory.parent, directory=True)
    directory = parent / directory.name
    archive = private_path(args.backup_dir, directory=True)
    keys = private_path(args.keys_file, directory=False)
    private_path(keys.parent, directory=True)
    for path in (keys.parent, archive, host.REPO):
        host.require(not (directory.is_relative_to(path) or path.is_relative_to(directory)),
                     'Keep recovery settings separate from the archive, keys and bundle')
    host.require(not keys.is_relative_to(archive), 'Keep the key outside the archive')
    with tempfile.TemporaryDirectory(prefix='runverge-recovery-docker-') as scratch:
        image, _ = load_candidate(Path(scratch))
        snapshot_digest = verify_input(image, archive, keys, args.expected_receipt_sha256)
        binding = dict(archive=str(archive), keys_file=str(keys), receipt_sha256=args.expected_receipt_sha256, image=image)
        directory.mkdir(mode=0o700, exist_ok=True)
        env = {'PATH': '/usr/local/bin:/usr/bin:/bin', 'DOCKER_CONFIG': scratch,
               'RUNVERGE_IMAGE': image, 'RUNVERGE_PRIVATE_DIR': str(directory / 'settings')}
        with host.state_lock(directory):
            plan = reserve(directory, binding, env)
            project = plan['project']
            intents = directory / 'intents'
            intents.mkdir(mode=0o700, exist_ok=True)
            host.private_directory(intents)
            intent = intents / 'target.json'
            if 'database' not in plan:
                host.owned_settings(directory / 'settings')
                # A crash before recording the database ID leaves a target to inspect, never adopt.
                for inventory in (['ps', '--all', '--quiet'], ['volume', 'ls', '--quiet'], ['network', 'ls', '--quiet']):
                    host.require(not host.command([*host.DOCKER, *inventory, '--filter',
                                 'label=com.docker.compose.project=' + project], env, 'Check fresh recovery allocation'),
                                 'An unrecorded recovery allocation exists. Inspect it before continuing')
                for kind, name in (('volume', project+'_postgres'), ('network', project+'_default')):
                    names = host.command([*host.DOCKER, kind, 'ls', '--format', '{{.Name}}'], env, 'Check reserved recovery name')
                    host.require(name not in names.splitlines(), 'Recovery storage or network name already exists')
                compose(env, project, 'up', '--no-build', '--no-recreate', '--pull', 'never', '--wait', 'db')
                plan['database'] = database_binding(project, env)
                host.save_plan(directory / 'restore.json', plan)
            host.require(database_binding(project, env) == plan['database'], 'Recovery database differs from its saved placement')
            runtime = (image, plan['database']['container'])
            if 'installation_id' not in plan:
                compose(env, project, 'run', '--rm', '--no-deps', '--pull', 'never', '-T', 'migrate')
                compose(env, project, 'up', '--no-start', '--no-deps', '--no-build', '--no-recreate', '--pull', 'never', 'api')
                plan['api'] = compose(env, project, 'ps', '--all', '--quiet', 'api')
                initial = inspect_target(project, runtime)
                host.require(initial['state'] == 'normal', 'Expected an empty new target')
                plan['installation_id'] = initial['installation_id']
                host.save_plan(directory / 'restore.json', plan)
            host.require(database_binding(project, env) == plan['database'], 'Recovery placement changed before import')
            host.require(compose(env, project, 'ps', '--all', '--quiet', 'api') == plan['api'],
                         'Prepared API container changed before recovery')
            if intent.exists() or intent.is_symlink():
                selected = json.loads(host.read_private_file(intent, 1 << 20, 'Invalid saved import intent'))
                host.require(selected['receipt_sha256'] == binding['receipt_sha256']
                             and selected['snapshot_sha256'] == snapshot_digest,
                             'Saved import intent belongs to a different archive')
                try:
                    result = inspect_target(project, runtime, intent)
                except BackupError:
                    # An archive taken from an already-held installation needs its retained history.
                    result = inspect_target(project, runtime, intent, archive, keys)
            else:
                result = compose_restore.execute(argparse.Namespace(command='import', project=project,
                    backup_dir=archive, keys_file=keys, expected_receipt_sha256=args.expected_receipt_sha256,
                    expected_installation_id=plan['installation_id'], intent_out=intent), expected_runtime=runtime)
            host.require(result['state'] == 'committed_held' and result['target_id'] == plan['installation_id']
                         and result['snapshot_sha256'] == snapshot_digest,
                         f'Inspect the incomplete import with compose_restore.py inspect --project {project} and its saved intent')
            return {'state': result['state'], 'project': project, 'installation_id': result['target_id'],
                    'restore_id': result['restore_id'], 'receipt_sha256': binding['receipt_sha256'], 'intent_file': str(intent)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, required=True, help='new private destination, or same directory on retry')
    parser.add_argument('--backup-dir', type=Path, required=True)
    parser.add_argument('--keys-file', type=Path, required=True)
    parser.add_argument('--expected-receipt-sha256', required=True)
    os.umask(0o077)
    try:
        print(json.dumps(run(parser.parse_args())))
    except (ValueError, BackupError) as error:
        print(error, file=sys.stderr)
        return 1
    except (OSError, KeyError, TypeError, subprocess.TimeoutExpired):
        print('Inspect the recovery directory, its saved intent and the selected project.', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
