# SPDX-License-Identifier: Elastic-2.0
"""Versioned CPU pricing and an append-only estimate ledger for the provider host."""

import json
import re
import secrets

import provider_provision as provider
import provider_usage as usage
from provider_journal import Conflict, canonical, timestamp


CPU_HOUR_NS = 3_600_000_000_000
MAX_AMOUNT = (1 << 63) - 1
ROUNDING = 'half_up_total_microusd_v1'
ORG = re.compile(r'org_[a-f0-9]{32}')
CHARGE_ID = re.compile(r'chg_[a-f0-9]{32}')


def decimal_integer(value, *, signed=False):
    pattern = r'0|-?[1-9][0-9]{0,18}' if signed else r'0|[1-9][0-9]{0,18}'
    provider.require(isinstance(value, str) and re.fullmatch(pattern, value)
                     and abs(int(value)) <= MAX_AMOUNT, 'Use an exact decimal string within the supported range')
    return int(value)


def revision(value):
    provider.require(type(value) is int and 0 <= value < MAX_AMOUNT, 'Invalid expected revision')
    return value


def normalize_tariff(data):
    provider.require(isinstance(data, dict) and set(data) == {'expected_version', 'cpu_microusd_per_hour'},
                     'Invalid tariff fields')
    revision(data['expected_version'])
    decimal_integer(data['cpu_microusd_per_hour'])
    return data


def normalize_entry(data):
    provider.require(isinstance(data, dict) and isinstance(data.get('organization_id'), str)
                     and ORG.fullmatch(data['organization_id']), 'Select an organization')
    operation = data.get('operation')
    common = {'operation', 'organization_id'}
    if operation == 'rate_sample':
        provider.require(set(data) == common | {'sample_sequence'} and decimal_integer(data['sample_sequence']) > 0,
                         'Select an exact usage sample')
    elif operation == 'adjust_charge':
        provider.require(set(data) == common | {'charge_id', 'expected_revision', 'delta_microusd', 'reason'}
                         and isinstance(data['charge_id'], str) and CHARGE_ID.fullmatch(data['charge_id'])
                         and isinstance(data['reason'], str) and data['reason'].strip()
                         and '\0' not in data['reason'] and len(data['reason'].encode('utf-8')) <= 512,
                         'Select an exact charge and provide a reason')
        revision(data['expected_revision'])
        provider.require(decimal_integer(data['delta_microusd'], signed=True) != 0, 'Enter a nonzero adjustment')
    else:
        raise ValueError('Unknown billing operation')
    return data


def tariff_view(row):
    return {field: row[field] for field in ('version', 'actor', 'at', 'cpu_microusd_per_hour',
                                            'currency', 'unit', 'rounding')}


def list_tariffs(journal, before):
    with journal.connection() as db:
        rows = db.execute('SELECT * FROM provider_tariffs WHERE version<? ORDER BY version DESC LIMIT 51',
                          (before,)).fetchall()
        return {'tariffs': [tariff_view(row) for row in rows[:50]],
                'next_before': str(rows[49]['version']) if len(rows) > 50 else None}


def publish_tariff(root, journal, actor, key, data, reauthorize):
    data = normalize_tariff(data)
    with provider.state_lock(root, blocking=False), journal.connection(write=True) as db:
        prior = db.execute('SELECT * FROM provider_tariffs WHERE actor=? AND operation_id=?',
                           (actor, key)).fetchone()
        if prior is not None:
            if any(prior[field] != data[field] for field in data):
                raise Conflict('idempotency_conflict')
            reauthorize()
            return tariff_view(prior)
        current, = db.execute('SELECT COALESCE(MAX(version),0) FROM provider_tariffs').fetchone()
        if data['expected_version'] != current:
            raise Conflict('tariff_version_changed')
        reauthorize()
        db.execute('''INSERT INTO provider_tariffs(version,actor,operation_id,expected_version,
            cpu_microusd_per_hour,currency,unit,rounding,at) VALUES(?,?,?,?,?,'USD','cpu_hour',?,?)''',
                   (current + 1, actor, key, current, data['cpu_microusd_per_hour'], ROUNDING, timestamp()))
        return tariff_view(db.execute('SELECT * FROM provider_tariffs WHERE version=?', (current + 1,)).fetchone())


def rounded(numerator):
    return str((int(numerator) + CPU_HOUR_NS // 2) // CPU_HOUR_NS)


def entry_view(row):
    value = {field: row[field] for field in ('tenant', 'entry_id', 'organization_id', 'kind', 'tariff_version',
                                            'actor', 'at', 'amount_numerator', 'balance_numerator')}
    return dict(value, sequence=str(row['sequence']), currency='USD', amount_denominator=str(CPU_HOUR_NS),
                balance_microusd=rounded(row['balance_numerator']), details=json.loads(row['details']))


def current_entry(db, tenant, organization):
    return db.execute('''SELECT * FROM provider_billing_entries WHERE tenant=? AND organization_id=?
        ORDER BY sequence DESC LIMIT 1''', (tenant, organization)).fetchone()


def estimate_view(entry):
    numerator = entry['balance_numerator'] if entry is not None else '0'
    return {'currency': 'USD', 'rounding': ROUNDING, 'amount_numerator': numerator,
            'amount_denominator': str(CPU_HOUR_NS), 'total_microusd': rounded(numerator),
            'through_sequence': str(entry['sequence']) if entry is not None else '0'}


def list_entries(journal, tenant, organization, before):
    with journal.connection() as db:
        db.execute('BEGIN')
        latest = current_entry(db, tenant, organization)
        rows = db.execute('''SELECT * FROM provider_billing_entries WHERE tenant=? AND organization_id=?
            AND sequence<? ORDER BY sequence DESC LIMIT 51''', (tenant, organization, before)).fetchall()
        return {'entries': [entry_view(row) for row in rows[:50]],
                'next_before': str(rows[49]['sequence']) if len(rows) > 50 else None,
                'estimate': estimate_view(latest)}


def usage_row(db, tenant, sequence):
    return db.execute('''SELECT sample.*, binding.tariff_version FROM usage_samples sample
        LEFT JOIN provider_usage_tariffs binding
          ON binding.tenant=sample.tenant AND binding.sample_sequence=sample.sequence
        WHERE sample.tenant=? AND sample.sequence=?''', (tenant, sequence)).fetchone()


def measured_interval(db, tenant, organization, sequence):
    sample = usage_row(db, tenant, sequence)
    if sample is None or sample['organization_id'] != organization:
        raise Conflict('billing_source_not_found')
    previous = usage_row(db, tenant, sequence - 1)
    try:
        observation = json.loads(sample['observation'])
        recorded = observation['cpu_interval']
        if (observation['status'] != 'observed' or not sample['binding'] or not recorded
                or previous is None or json.loads(previous['observation'])['status'] != 'observed'
                or sample['lifecycle_state'] != previous['lifecycle_state']):
            raise Conflict('usage_interval_unavailable')
        calculated = usage.cpu_interval(previous, dict(sample, observation=observation))
        if calculated is None or calculated != recorded:
            raise Conflict('usage_interval_unavailable')
    except (ValueError, TypeError, KeyError):
        raise Conflict('usage_interval_unavailable') from None
    if sample['tariff_version'] is None or previous['tariff_version'] is None:
        raise Conflict('usage_tariff_missing')
    if sample['tariff_version'] != previous['tariff_version']:
        raise Conflict('tariff_boundary')
    tariff = db.execute('SELECT * FROM provider_tariffs WHERE version=?',
                        (sample['tariff_version'],)).fetchone()
    amount = int(calculated['cpu_ns']) * int(tariff['cpu_microusd_per_hour'])
    details = {'from_sample_sequence': str(previous['sequence']), 'sample_sequence': str(sequence),
               'from_at': previous['at'], 'observed_at': sample['at'], 'generation': sample['generation'],
               'cpu_ns': calculated['cpu_ns'], 'by_service_cpu_ns': calculated['by_service_cpu_ns'],
               'cpu_microusd_per_hour': tariff['cpu_microusd_per_hour'], 'revision': 0, 'net_charge_numerator': str(amount)}
    return amount, tariff['version'], details


def adjustment(db, tenant, organization, data):
    charge = db.execute('''SELECT * FROM provider_billing_entries WHERE tenant=? AND organization_id=?
        AND entry_id=? AND kind='usage' ''', (tenant, organization, data['charge_id'])).fetchone()
    if charge is None:
        raise Conflict('billing_source_not_found')
    latest = db.execute('''SELECT details FROM provider_billing_entries
        WHERE tenant=? AND organization_id=? AND charge_sequence=? ORDER BY sequence DESC LIMIT 1''',
                        (tenant, organization, charge['sequence'])).fetchone()
    previous = json.loads((latest if latest is not None else charge)['details'])
    if previous['revision'] != data['expected_revision']:
        raise Conflict('charge_revision_changed')
    amount = int(data['delta_microusd']) * CPU_HOUR_NS
    net = int(previous['net_charge_numerator']) + amount
    if not 0 <= net <= MAX_AMOUNT * CPU_HOUR_NS:
        raise Conflict('adjustment_exceeds_charge')
    details = {'charge_id': charge['entry_id'], 'delta_microusd': data['delta_microusd'], 'reason': data['reason'],
               'revision': previous['revision'] + 1, 'net_charge_numerator': str(net)}
    return charge, amount, details


def append_entry(db, tenant, organization, actor, amount, tariff, details, *, sample=None, charge=None):
    latest = current_entry(db, tenant, organization)
    balance = (int(latest['balance_numerator']) if latest is not None else 0) + amount
    if not 0 <= balance <= MAX_AMOUNT * CPU_HOUR_NS:
        raise Conflict('billing_total_out_of_range')
    sequence, = db.execute('SELECT COALESCE(MAX(sequence),0)+1 FROM provider_billing_entries WHERE tenant=?',
                           (tenant,)).fetchone()
    if type(sequence) is not int:
        raise Conflict('billing_sequence_exhausted')
    kind, prefix = ('usage', 'chg_') if sample is not None else ('adjustment', 'adj_')
    db.execute('''INSERT INTO provider_billing_entries(tenant,sequence,entry_id,organization_id,kind,
        sample_sequence,charge_sequence,tariff_version,actor,at,amount_numerator,balance_numerator,details)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)''', (tenant, sequence, prefix + secrets.token_hex(16), organization, kind,
        sample, charge, tariff, actor, timestamp(), str(amount), str(balance), canonical(details)))
    return db.execute('SELECT * FROM provider_billing_entries WHERE tenant=? AND sequence=?',
                      (tenant, sequence)).fetchone()


def post(journal, tenant, organization, actor, key, data, reauthorize):
    if data['organization_id'] != organization:
        raise Conflict('billing_source_not_found')
    serialized = canonical(data)
    with journal.connection(write=True) as db:
        prior = db.execute('''SELECT request.actor AS request_actor,request.request,entry.*
            FROM provider_billing_requests request JOIN provider_billing_entries entry
            ON entry.tenant=request.tenant AND entry.sequence=request.entry_sequence
            WHERE request.tenant=? AND request.operation_id=?''', (tenant, key)).fetchone()
        if prior is not None:
            if (prior['request_actor'] != actor or prior['request'] != serialized
                    or prior['organization_id'] != organization):
                raise Conflict('idempotency_conflict')
            reauthorize()
            return entry_view(prior)
        reauthorize()
        if data['operation'] == 'rate_sample':
            sequence = int(data['sample_sequence'])
            entry = db.execute('''SELECT * FROM provider_billing_entries WHERE tenant=? AND organization_id=?
                AND sample_sequence=?''', (tenant, organization, sequence)).fetchone()
            if entry is None:
                amount, tariff, details = measured_interval(db, tenant, organization, sequence)
                entry = append_entry(db, tenant, organization, actor, amount, tariff, details, sample=sequence)
        else:
            charge, amount, details = adjustment(db, tenant, organization, data)
            entry = append_entry(db, tenant, organization, actor, amount, charge['tariff_version'], details,
                                 charge=charge['sequence'])
        db.execute('''INSERT INTO provider_billing_requests(tenant,operation_id,actor,request,entry_sequence)
            VALUES(?,?,?,?,?)''', (tenant, key, actor, serialized, entry['sequence']))
        return entry_view(entry)
