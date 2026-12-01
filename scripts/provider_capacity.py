#!/usr/bin/env python3
# SPDX-License-Identifier: Elastic-2.0
"""Inspect or configure admission limits on a trusted local provider registry."""

import argparse
import json
import os
from pathlib import Path
import re
import sqlite3
import sys

import provider_provision as provider
from provider_journal import Conflict, Journal

OPERATION_ID = r'[A-Za-z0-9][A-Za-z0-9._-]{7,79}'


class QuotaExceeded(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def journal(root):
    directory = root / '.control'
    directory.mkdir(mode=0o700, exist_ok=True)
    provider.private_directory(directory)
    return Journal(directory / 'operations.sqlite3')


def normalize(value):
    provider.require(isinstance(value, dict) and set(value) == {
        'expected_revision', 'max_installations', 'max_initial_budget_microusd'}, 'Invalid capacity fields')
    revision, count, budget = (value[key] for key in (
        'expected_revision', 'max_installations', 'max_initial_budget_microusd'))
    provider.require(type(revision) is int and 0 <= revision < (1 << 53) - 1
                     and type(count) is int and 0 <= count <= 10000
                     and isinstance(budget, str) and re.fullmatch(r'0|[1-9][0-9]{0,16}', budget)
                     and int(budget) <= 10000 * provider.MAX_BUDGET_MICROUSD,
                     'Invalid capacity limits. Money must be an exact nonnegative decimal string')
    return value


def inventory(root):
    """Caller holds the registry lock shared by provision, lifecycle and configuration."""
    states = {}
    budget = count = 0
    for directory in root.iterdir():
        if not provider.TENANT.fullmatch(directory.name):
            continue
        provider.private_directory(directory)
        path = directory / 'provision.json'
        if not path.exists() and not path.is_symlink():
            continue  # No placement can be created before its durable plan.
        plan = provider.read_plan(path)
        provider.require(plan.get('tenant') == directory.name
                         and type(plan.get('budget_microusd')) is int
                         and 0 < plan['budget_microusd'] <= provider.MAX_BUDGET_MICROUSD,
                         'Invalid capacity reservation in the provider registry')
        state = 'provisioning' if plan['state'] == 'pending' else provider.lifecycle_state(plan)['state']
        states[state] = states.get(state, 0) + 1
        if state != 'deleted':
            count += 1
            budget += plan['budget_microusd']
    return {'installations': count, 'initial_budget_microusd': str(budget), 'states': states}


def snapshot_locked(root):
    limits, used = journal(root).capacity(), inventory(root)
    remaining_count = limits['max_installations'] - used['installations']
    remaining_budget = int(limits['max_initial_budget_microusd']) - int(used['initial_budget_microusd'])
    return {'source': 'provider_registry', 'limits': limits, 'allocated': used,
            'available': {'installations': max(0, remaining_count),
                          'initial_budget_microusd': str(max(0, remaining_budget))},
            'over_limit': remaining_count < 0 or remaining_budget < 0}


def inspect(root, *, blocking=True):
    with provider.state_lock(root, blocking=blocking):
        return snapshot_locked(root)


def configure(root, actor, operation_id, request, *, blocking=True):
    request = normalize(request)
    provider.require(isinstance(operation_id, str) and re.fullmatch(OPERATION_ID, operation_id),
                     'Choose a stable capacity operation ID with 8 to 80 characters')
    with provider.state_lock(root, blocking=blocking):
        return journal(root).set_capacity(actor, operation_id, request)


def check_new(root, spec):
    """Called inside provision's lock before any durable plan or external mutation."""
    snapshot = snapshot_locked(root)
    if snapshot['available']['installations'] < 1:
        raise QuotaExceeded('installation_quota_exceeded')
    if spec['budget_microusd'] > int(snapshot['available']['initial_budget_microusd']):
        raise QuotaExceeded('initial_budget_quota_exceeded')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state-dir', required=True, type=Path)
    modes = parser.add_subparsers(dest='operation', required=True)
    modes.add_parser('show')
    change = modes.add_parser('configure')
    change.add_argument('--expected-revision', type=int, required=True)
    change.add_argument('--idempotency-key', required=True)
    change.add_argument('--max-installations', type=int, required=True)
    change.add_argument('--max-initial-budget-microusd', required=True)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        provider.require(sys.platform == 'linux' and args.state_dir.is_absolute(),
                         'Use a Linux operator host and an absolute registry path')
        if args.operation == 'show':
            value = inspect(args.state_dir)
        else:
            value = configure(args.state_dir, 'host:' + str(os.geteuid()), args.idempotency_key,
                              {key: getattr(args, key) for key in (
                                  'expected_revision', 'max_installations', 'max_initial_budget_microusd')})
        print(json.dumps(value, sort_keys=True))
        return 0
    except (OSError, ValueError, sqlite3.Error, Conflict, TypeError, KeyError) as error:
        print(str(error) if isinstance(error, (ValueError, Conflict)) else 'Provider capacity is unavailable', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
