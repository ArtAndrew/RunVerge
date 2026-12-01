#!/usr/bin/env python3
# SPDX-License-Identifier: Elastic-2.0
"""Prepare a customer's corporate sign-in on the trusted provider host."""

import argparse
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

import organization_setup
import provider_provision as provider

PROFILE = re.compile(r'sso_[0-9a-f]{32}')


def profile_dir(root, tenant):
    provider.require(provider.TENANT.fullmatch(tenant), 'Invalid tenant reference')
    return root / '.sso' / tenant


def load_profile(root, tenant):
    directory = profile_dir(root, tenant)
    provider.private_directory(directory.parent)
    provider.private_directory(directory)
    raw = provider.read_private_file(directory / 'profile.json', 16384, 'Invalid tenant sign-in profile')
    profile = json.loads(raw)
    provider.require(profile['tenant'] == tenant and PROFILE.fullmatch(profile['id']), 'Invalid tenant sign-in profile')
    return profile


DNS_LABEL = r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?'


def dns_hostname(value):
    return (len(value) <= 253 and re.fullmatch(DNS_LABEL + r'(?:\.' + DNS_LABEL + r')+', value)
            and not re.fullmatch(r'(?:[0-9]+|0x[0-9a-f]*)', value.split('.')[-1]))


def issuer_hostname(url):
    value = urlsplit(url).hostname.rstrip('.').lower()
    if dns_hostname(value):
        return value
    provider.require('%' not in value, 'Use an ASCII issuer hostname or a canonical IP address')
    return str(ipaddress.ip_address(value))


def remove_identity(directory):
    command = ['rm'] if os.geteuid() == 0 else ['sudo', 'rm']
    subprocess.run([*command, '-rf', '--', directory], check=True)


def prepare(root, tenant, args):
    origin = urlsplit(args.public_origin)
    _, port = organization_setup.listener(args)
    hostname = origin.hostname or ''
    issuer_host = issuer_hostname(args.issuer)
    provider.require(dns_hostname(hostname)
                     and issuer_host != hostname
                     and origin.netloc == hostname + (f':{origin.port}' if origin.port else '')
                     and 1024 <= port <= 65535, 'Use a distinct lowercase HTTPS hostname and a loopback port of at least 1024')
    provider.require(args.owner_subject.strip() and args.owner_subject.isprintable()
                     and len(args.owner_subject.encode()) <= 255, 'Select the stable subject of the initial owner')
    directory = profile_dir(root, tenant)
    with provider.state_lock(root):
        directory.parent.mkdir(mode=0o700, exist_ok=True)
        provider.private_directory(directory.parent)
        provider.require(not os.path.lexists(root / tenant / 'provision.json') and not os.path.lexists(directory),
                         'This tenant already has an installation or sign-in profile; inspect its existing profile')
        for existing in provider.registry_tenants(root):
            saved = root / existing / 'provision.json'
            if os.path.lexists(saved):
                plan = provider.tenant_plan(root, existing)
                provider.require(provider.lifecycle_state(plan)['state'] == 'deleted' or plan['port'] != port,
                                 'The loopback port belongs to another installation')
        for sibling in directory.parent.iterdir():
            if provider.TENANT.fullmatch(sibling.name):
                other = load_profile(root, sibling.name)
                provider.require(other.get('retired') or other['port'] != port, 'The port belongs to another sign-in profile')
                provider.require(urlsplit(other['origin']).hostname not in (hostname, issuer_host)
                                 and issuer_hostname(other['issuer']) != hostname,
                                 'Allocate a separate Workspace hostname for each tenant')
        profile = {'tenant': tenant, 'id': 'sso_' + secrets.token_hex(16), 'origin': args.public_origin,
                   'issuer': args.issuer, 'owner_subject': args.owner_subject, 'port': port}
        if args.local_model or args.local_model_file:
            import provider_local_model
            provider_local_model.cache(root, args.local_model_file)
            profile['local_model'] = provider_local_model.MODEL_SHA256
        with tempfile.TemporaryDirectory(prefix='.enroll-', dir=directory.parent) as temp:
            stage = Path(temp) / 'profile'
            stage.mkdir(mode=0o700)
            try:
                with tempfile.TemporaryDirectory(prefix='runverge-identity-') as scratch:
                    organization_setup.stage_identity(args, Path(scratch))
                    organization_setup.install_staged_identity(Path(scratch), stage / 'identity')
                provider.save_plan(stage / 'profile.json', profile)
                stage.rename(directory)
                provider.sync_directory(directory.parent)
            finally:
                if os.path.lexists(stage / 'identity'):
                    remove_identity(stage / 'identity')
    return profile


def retire(root, tenant):
    directory = profile_dir(root, tenant)
    with provider.state_lock(root):
        profile = load_profile(root, tenant)
        saved = root / tenant / 'provision.json'
        if os.path.lexists(saved):
            plan = provider.tenant_plan(root, tenant)
            provider.require(provider.lifecycle_state(plan)['state'] == 'deleted', 'Delete the installation first')
        # Keep the hostname and opaque ID reserved. No queued request can later
        # consume this profile, including when removal is interrupted.
        profile['retired'] = True
        provider.save_plan(directory / 'profile.json', profile)
        if os.path.lexists(directory / 'identity'):
            remove_identity(directory / 'identity')
        return profile


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--state-dir', type=Path, required=True)
    parser.add_argument('--tenant', required=True)
    modes = parser.add_subparsers(dest='operation', required=True)
    enroll = modes.add_parser('prepare')
    enroll.add_argument('--local-model', action='store_true', help='enable a dedicated CPU model using the verified host cache')
    enroll.add_argument('--local-model-file', type=Path, help='enable one dedicated Qwen CPU model using the pinned GGUF')
    enroll.add_argument('--identity-files', type=Path, required=True)
    enroll.add_argument('--issuer', required=True)
    enroll.add_argument('--client-id', required=True)
    enroll.add_argument('--public-origin', required=True)
    enroll.add_argument('--owner-subject', required=True)
    enroll.add_argument('--https-port', type=int)
    enroll.add_argument('--backchannel-logout', action='store_true')
    enroll.set_defaults(bind='127.0.0.1')
    modes.add_parser('show')
    modes.add_parser('retire', help='erase staged credentials for a cancelled enrollment or deleted tenant')
    args = parser.parse_args()
    os.umask(0o077)
    try:
        provider.require(sys.platform == 'linux' and args.state_dir.is_absolute(), 'Use a private registry on a Linux host')
        provider.private_directory(args.state_dir)
        root = args.state_dir.resolve()
        if args.operation == 'prepare':
            profile = prepare(root, args.tenant, args)
        elif args.operation == 'retire':
            profile = retire(root, args.tenant)
        else:
            profile = load_profile(root, args.tenant)
        print(json.dumps({**{key: profile[key] for key in ('id', 'tenant', 'origin', 'port')},
                          'retired': profile.get('retired', False)}))
    except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError):
        print('Could not read or prepare this tenant sign-in. Check the tenant, private inputs and unique Workspace hostname.', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
