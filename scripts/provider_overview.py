# SPDX-License-Identifier: Elastic-2.0
"""The provider's scoped, read-only installation overview."""

from datetime import datetime
import sqlite3
from urllib.parse import parse_qs

import provider_billing as billing
import provider_capacity as capacity
import provider_provision as provider
import provider_reconciliation as reconciliation
from provider_journal import timestamp


PAGE_SIZE = 24
RECENT_SAMPLES = 6
LATEST = (1 << 63) - 1


def cursor(raw):
    if not raw:
        return ''
    query = parse_qs(raw, keep_blank_values=True, strict_parsing=True, max_num_fields=1)
    after = query.get('after', [''])[0]
    provider.require(set(query) == {'after'} and provider.TENANT.fullmatch(after), 'Invalid installation cursor')
    return after


def installation(root, journal, tenant, at, interval, permissions):
    plan = provider.tenant_plan(root, tenant)
    lifecycle = provider.lifecycle_state(plan) if plan['state'] == 'ready' else {'state': 'provisioning', 'generation': 0}
    organization = plan.get('organization_id')
    recent = journal.list_usage(tenant, LATEST, RECENT_SAMPLES)['samples'] if organization else []
    recent = [sample for sample in recent if sample['organization_id'] == organization]
    freshness = 'awaiting_sample'
    if recent:
        latest = recent[0]
        if latest['generation'] != lifecycle['generation'] or latest['lifecycle_state'] != lifecycle['state']:
            freshness = 'previous_generation'
        elif latest['observation']['status'] == 'unavailable':
            freshness = 'unavailable'
        else:
            age = (datetime.fromisoformat(at) - datetime.fromisoformat(latest['at'])).total_seconds()
            freshness = 'stale' if age < 0 or (interval and age > 2 * interval) else 'observed'
    row = {'tenant': tenant, 'name': plan['name'], 'organization_id': organization,
           'lifecycle': lifecycle, 'initial_budget_microusd': str(plan['budget_microusd']),
           'usage': {'state': freshness, 'recent': recent}}
    if organization and {'billing_read', 'reconciliation_read'}.intersection(permissions):
        with journal.connection() as db:
            db.execute('BEGIN')
            if 'billing_read' in permissions:
                row['estimate'] = billing.estimate_view(billing.current_entry(db, tenant, organization))
            if 'reconciliation_read' in permissions:
                row['reconciliation'] = reconciliation.latest_summary(db, tenant, organization)
    return row


def read(root, journal, entry, interval, after):
    at = timestamp()
    all_tenants = entry['tenants'] == ['*']
    tenants = provider.registry_tenants(root) if all_tenants else sorted(set(entry['tenants']))
    installations = []
    for tenant in tenants:
        if tenant <= after:
            continue
        try:
            row = installation(root, journal, tenant, at, interval, entry['permissions'])
        except FileNotFoundError:
            continue
        except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
            row = {'tenant': tenant, 'name': tenant, 'lifecycle': {'state': 'unavailable', 'generation': None},
                   'initial_budget_microusd': None, 'usage': {'state': 'unavailable', 'recent': []}}
        installations.append(row)
        if len(installations) > PAGE_SIZE:
            break
    result = {'at': at, 'usage_interval_seconds': interval or None, 'installations': installations[:PAGE_SIZE],
              'next_after': installations[PAGE_SIZE - 1]['tenant'] if len(installations) > PAGE_SIZE else None}
    if all_tenants and 'capacity_read' in entry['permissions']:
        try:
            result['capacity'] = {'status': 'available', **capacity.inspect(root, blocking=False)}
        except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
            result['capacity'] = {'status': 'unavailable'}
    return result
