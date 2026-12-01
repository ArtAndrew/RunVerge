#!/usr/bin/env python3
# SPDX-License-Identifier: Elastic-2.0
"""Plan or apply an in-place update of a dedicated RunVerge organization."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

import provider_provision as provider
from compose_backup import bind, mount_file, private_path, recovery_workspace, verify_archive
from compose_upgrade import BackupError, candidate_archive

# Only compare numbered builds within the same organization preview series.
SERIES = re.compile(r'([0-9]+\.[0-9]+\.[0-9]+-dev\.beta[0-9]+-organization)\.([1-9][0-9]*)')


def runtime(env, image):
    provider.require(provider.IMAGE.fullmatch(image), 'Select an immutable local image')
    raw = provider.command([*provider.DOCKER, 'run', '--rm', '--pull', 'never', '--network', 'none',
                            '--read-only', '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges:true',
                            '--entrypoint', '/app/bin/platform', image, 'version'], env, 'Read runtime identity')
    value = json.loads(raw)
    provider.require(value['product'] == 'RunVerge', 'Expected a RunVerge runtime')
    return value


def check_release(source, target, bundle):
    old = SERIES.fullmatch(source['version'])
    new = SERIES.fullmatch(target['version'])
    provider.require(old and new and old[1] == new[1] and int(old[2]) < int(new[2]),
                     'Select a later release in the installed organization preview series')
    left, right = source['identity'], target['identity']
    provider.require(target['version'] == bundle['version'] and right == bundle['runtime_identity']
                     and left['arch'] == right['arch'] == bundle['architecture']
                     and left['os'] == right['os'] == 'linux' and left['api_version'] == right['api_version'],
                     'Installed and candidate runtimes have incompatible identities')
    history = left['migrations']
    provider.require(history and right['migrations'][:len(history)] == history,
                     'The candidate changes an applied migration')


def inspect_upgrade(root, tenant, expected, directory):
    bundle, _ = candidate_archive(directory)
    with provider.state_lock(root):
        return inspect_locked(root, tenant, expected, bundle, directory)


def inspect_locked(root, tenant, expected, bundle, directory):
    plan = provider.tenant_plan(root, tenant)
    phase = provider.lifecycle_state(plan)
    provider.require(plan['state'] == 'ready' and phase['state'] in ('active', 'suspended')
                     and phase['generation'] == expected, 'Inspect the current tenant generation')
    env = provider.deployment_environment(root, root / tenant, plan)
    observed = provider.observe(plan, provider.plan_compose(plan, directory), env)
    provider.require(provider.state_matches(observed, phase['state']), 'Tenant processes differ from the registry')
    db = plan['placement']['services']['db']
    provider.assert_database_scope(plan, db, env)
    image = provider.command([*provider.DOCKER, 'image', 'inspect', '--format', '{{.Id}}', bundle['image']],
                             env, 'Locate candidate loaded by bundle-image')
    provider.require(image in {'sha256:' + bundle[k] for k in ('image_manifest_sha256','image_config_sha256')},
                     'Loaded candidate image differs from the verified bundle')
    configuration_digest(root, plan, provider.plan_compose(plan, directory), env, image, compare_installed=True)
    source = runtime(env, plan['image_id'])
    target = runtime(env, image)
    check_release(source, target, bundle)
    sql = "SELECT json_agg(json_build_object('name',name,'sha256',sha256) ORDER BY name) FROM public.schema_migrations"
    applied = provider.database_query(db, env, sql, 'Read applied database migrations')
    history = source['identity']['migrations']
    provider.require(json.loads(applied) == history, 'Applied database migrations differ from the installed image')
    return dict(tenant=tenant, organization_id=plan['organization_id'], generation=expected,
                state=phase['state'], source_version=source['version'], target_version=target['version'],
                source_image=plan['image_id'], target_image=image, applied_migrations=len(history),
                pending_migrations=len(target['identity']['migrations']) - len(history))


def configuration_digest(root, plan, compose, env, image, *, compare_installed):
    # Compose resolves both env files, including effective worker overrides. Never print this data.
    record = root / plan['tenant']
    settings = provider.settings_identity(record)
    provider.require(settings and set(settings['files']) == set(provider.SETTING_FILES), 'Dedicated settings are incomplete')
    dsn = provider.export_database_url(record)
    config = json.loads(provider.command([*compose, 'config', '--format', 'json'], dict(env, RUNVERGE_IMAGE=image),
                                         'Resolve dedicated candidate configuration'))
    services = config['services']
    if compare_installed:
        values, = provider.inspect('image', plan['image_id'], env, '.Config.Env')
        defaults = dict(item.split('=', 1) for item in (values or []))
    for role in ('migrate', 'api', 'worker'):
        requested = services[role]
        environment = requested['environment']
        provider.require(requested['image'] == image and environment.get('DATABASE_URL') == dsn,
                         'The candidate must use the dedicated database for every application service')
        if compare_installed and role in ('api', 'worker'):
            values, = provider.inspect('container', plan['placement']['services'][role], env, '.Config.Env')
            actual = dict(item.split('=', 1) for item in values)
            provider.require(actual == {**defaults, **environment},
                             'Dedicated settings differ from the installed application')
    return hashlib.sha256(json.dumps(config, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def check_resources(plan, env, step):
    physical = plan['placement']
    members = physical['services']
    resources = provider.project_resources(plan, env)
    project = plan['project']
    provider.require(resources['networks'] == {physical['network_id']}
                     and resources['volumes'] == {project + '_' + role for role in provider.managed_volumes(plan)},
                     'Dedicated network or volumes changed during the upgrade')
    attached, = provider.inspect('network', physical['network_id'], env, '.Containers')
    provider.require(set(attached or {}) <= resources['containers'], 'An unexpected container joined the tenant network')
    seen = set()
    for container in resources['containers']:
        labels, image, status = provider.inspect('container', container, env, '.Config.Labels', '.Image', '.State.Status')
        service = labels.get('com.docker.compose.service')
        provider.require(service in {'db', 'api', 'worker', 'model', 'migrate'} and service not in seen
                         and labels.get('com.docker.compose.oneoff') == 'False', 'Unexpected dedicated service')
        seen.add(service)
        if service in ('db', 'model'):
            provider.require(container == members.get(service), 'Dedicated database or model was replaced')
        elif image == plan['image_id']:
            provider.require(status == 'exited' and (service == 'migrate' or container == members[service]),
                             'The earlier application must remain stopped')
        else:
            provider.require(image == plan['upgrade']['target_image'] and (service == 'migrate' or step == 'start'),
                             'Unexpected replacement application')
    provider.require('db' in seen and ('model' in seen) == bool(plan.get('local_model')), 'Dedicated service is missing')
    provider.assert_database_scope(plan, members['db'], env)


def verify_saved_export(saved, plan, keys):
    directory = private_path(Path(saved['directory']), directory=True)
    keys = private_path(keys, directory=False)
    private_path(keys.parent, directory=True)
    manifest = json.loads(provider.read_private_file(directory / 'receipt.json', 1 << 20, 'Invalid archive receipt'))
    with recovery_workspace() as (config, work):
        mounts = [bind(work, '/work'), mount_file(work, keys, 'keys.json')]
        verify_archive(config, work, plan['image_id'], directory, mounts, saved['digest'], manifest)


def apply(root, tenant, expected, organization, keys, directory):
    bundle, _ = candidate_archive(directory)
    with provider.state_lock(root):
        plan = provider.tenant_plan(root, tenant)
        path = root / tenant / 'provision.json'
        phase = provider.lifecycle_state(plan)
        provider.require(plan['organization_id'] == organization, 'Confirm the selected organization ID')
        generation = expected + 1
        upgrade = plan.get('upgrade', {})
        env = provider.deployment_environment(root, root / tenant, plan)
        compose = provider.plan_compose(plan, directory)
        target_ids = {'sha256:' + bundle[k] for k in ('image_manifest_sha256', 'image_config_sha256')}
        if phase == {'state': 'active', 'generation': generation} and upgrade.get('step') == 'complete':
            provider.require(upgrade['generation'] == expected and upgrade['organization_id'] == organization
                             and plan['image_id'] == upgrade['target_image'] and plan['image_id'] in target_ids,
                             'Completed upgrade selected a different image')
            provider.require(provider.state_matches(provider.observe(plan, compose, env), 'active'), 'Check the active placement')
            return provider.receipt(plan)
        if phase == {'state': 'suspended', 'generation': expected}:
            preview = inspect_locked(root, tenant, expected, bundle, directory)
            saved = plan.get('verified_export', {})
            provider.require(saved.get('generation') == expected and saved.get('image') == plan['image_id'],
                             'Export and verify the current suspension before applying the upgrade')
            verify_saved_export(saved, plan, keys)
            upgrade = dict(preview, step='migrate', daemon=provider.daemon_id(env), backup_sha256=saved['digest'])
            upgrade['configuration_sha256'] = configuration_digest(root, plan, compose, env, upgrade['target_image'],
                                                                  compare_installed=True)
            check_resources(dict(plan, upgrade=upgrade), env, 'migrate')
            plan['upgrade'] = upgrade
            plan['lifecycle'] = {'state': 'upgrading', 'generation': generation}
            provider.save_plan(path, plan)
        else:
            provider.require(phase == {'state': 'upgrading', 'generation': generation}
                             and upgrade['target_image'] in target_ids and upgrade['target_version'] == bundle['version'],
                             'Retry the same candidate and suspended generation')
            saved = plan['verified_export']
            provider.require(saved['generation'] == upgrade['generation'] == expected
                             and saved['image'] == upgrade['source_image'] == plan['image_id']
                             and saved['digest'] == upgrade['backup_sha256'],
                             'Backup registration differs from the original upgrade')
            verify_saved_export(saved, plan, keys)
        provider.require(provider.daemon_id(env) == upgrade['daemon'], 'Docker daemon changed during the upgrade')
        env['RUNVERGE_IMAGE'] = upgrade['target_image']
        provider.require(configuration_digest(root, plan, compose, env, upgrade['target_image'], compare_installed=False)
                         == upgrade['configuration_sha256'], 'Dedicated configuration changed after the upgrade began')
        check_resources(plan, env, upgrade['step'])
        if upgrade['step'] == 'migrate':
            provider.command([*compose, 'up', '--no-deps', '--no-build', '--pull', 'never', '--exit-code-from',
                              'migrate', 'migrate'], env, 'Apply compatible database migrations', timeout=1260)
            upgrade['step'] = 'start'
            provider.save_plan(path, plan)
        provider.require(upgrade['step'] == 'start', 'Unknown upgrade phase')
        model = plan['placement']['services'].get('model')
        if model:
            provider.local_model.verify(provider.local_model.cache_path(root), cached=True)
            provider.command([*provider.DOCKER, 'start', model], env, 'Resume original local model')
            provider.command([*provider.DOCKER, 'update', '--restart', 'unless-stopped', model], env, 'Restore model restart')
        for service in ('api', 'worker'):
            provider.command([*compose, 'up', '--detach', '--wait', '--wait-timeout', '120', '--no-deps',
                              '--no-build', '--pull', 'never', service], env, 'Start upgraded ' + service, timeout=150)
        target = dict(plan, image_id=upgrade['target_image'])
        placement, states = provider.placement(target, compose, env)
        provider.require(placement['network_id'] == plan['placement']['network_id']
                         and placement['volume'] == plan['placement']['volume']
                         and placement['services']['db'] == plan['placement']['services']['db']
                         and placement['services'].get('model') == model and provider.state_matches(states, 'active'),
                         'Updated services do not match the dedicated installation')
        provider.wait_ready(target, compose, env)
        if model:
            provider.command([*compose, 'exec', '-T', 'worker', '/app/bin/platform', 'install-model',
                              '--compose-local-organization', organization], env, 'Enroll local model settings')
        plan.setdefault('provisioned_image', plan['image_id'])
        plan.update(image_id=target['image_id'], placement=placement, lifecycle={'state': 'active', 'generation': generation})
        upgrade['step'] = 'complete'
        provider.save_plan(path, plan)
        return provider.receipt(plan)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state-dir', type=Path, required=True)
    parser.add_argument('--tenant', required=True)
    parser.add_argument('--expected-generation', type=int, required=True)
    parser.add_argument('--bundle', type=Path, default=provider.REPO, help='unpacked verified candidate bundle directory')
    parser.add_argument('--apply', action='store_true', help='upgrade and resume the selected suspended installation')
    parser.add_argument('--confirm-organization-id')
    parser.add_argument('--keys-file', type=Path, help='key for the verified export of this suspension')
    args = parser.parse_args()
    try:
        provider.require(sys.platform == 'linux' and args.state_dir.is_absolute(),
                         'Use the Linux operator host and an absolute provider state directory')
        provider.require(args.expected_generation >= 0, 'Use the current lifecycle generation')
        if args.apply:
            provider.require(args.confirm_organization_id and args.keys_file, 'Confirm the organization and select its archive key')
            receipt = apply(args.state_dir, args.tenant, args.expected_generation, args.confirm_organization_id, args.keys_file, args.bundle.resolve(strict=True))
        else:
            provider.require(not args.confirm_organization_id and not args.keys_file, 'Archive and confirmation apply only to an upgrade')
            receipt = inspect_upgrade(args.state_dir, args.tenant, args.expected_generation, args.bundle.resolve(strict=True))
        print(json.dumps(receipt))
    except (ValueError, BackupError) as error:
        print(str(error), file=sys.stderr)
        return 1
    except (OSError, KeyError, TypeError, subprocess.TimeoutExpired):
        print('Inspect the registry, the loaded candidate and the tenant before retrying.', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
