# SPDX-License-Identifier: Elastic-2.0
"""Compare a signed CPU statement with an immutable provider ledger balance."""

import base64
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile

import provider_billing as billing
import provider_provision as provider
from provider_journal import Conflict, canonical, timestamp, unique_fields


DOMAIN = b'runverge-provider-statement-v1\n'
ED25519_SPKI = bytes.fromhex('302a300506032b6570032100')
SOURCE_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,79}')
ENTRY_ID = re.compile(r'(?:chg|adj)_[a-f0-9]{32}')
SIGNER_FIELDS = ('tenant', 'organization_id', 'issuer', 'key_id')


class UntrustedStatement(Exception):
    pass


def base64_bytes(value, size):
    provider.require(isinstance(value, str) and value.isascii() and len(value) == ((size + 2) // 3) * 4,
                     'Invalid statement key or signature encoding')
    decoded = base64.b64decode(value, validate=True)
    provider.require(len(decoded) == size and base64.b64encode(decoded).decode('ascii') == value,
                     'Invalid statement key or signature encoding')
    return decoded


def signer_scope(data):
    for field, pattern in zip(SIGNER_FIELDS, (provider.TENANT, billing.ORG, SOURCE_ID, SOURCE_ID)):
        provider.require(isinstance(data[field], str) and pattern.fullmatch(data[field]),
                         'Invalid statement signer scope')
    return tuple(data[field] for field in SIGNER_FIELDS)


def load_policy(path):
    provider.private_directory(path.parent)
    raw = provider.read_private_file(path, 65536, 'Invalid private statement policy')
    policy = json.loads(raw, object_pairs_hook=unique_fields)
    provider.require(isinstance(policy, dict) and set(policy) == {'version', 'signers'}
                     and type(policy['version']) is int and policy['version'] == 1
                     and isinstance(policy['signers'], list) and len(policy['signers']) <= 128,
                     'Invalid private statement policy')
    signers = {}
    for signer in policy['signers']:
        provider.require(isinstance(signer, dict) and set(signer) == set(SIGNER_FIELDS) | {'public_key'},
                         'Invalid statement signer')
        scope = signer_scope(signer)
        provider.require(scope not in signers, 'Duplicate statement signer')
        signers[scope] = base64_bytes(signer['public_key'], 32)
    return signers


def signing_key(policy, scope):
    try:
        key = load_policy(policy).get(scope)
    except (ValueError, RecursionError):
        raise OSError('Invalid private statement policy') from None
    if key is None:
        raise UntrustedStatement
    return key


def verify_signature(key, message, signature):
    with tempfile.TemporaryDirectory(prefix='runverge-statement-') as directory:
        root = Path(directory)
        (root / 'key.der').write_bytes(ED25519_SPKI + key)
        (root / 'statement').write_bytes(message)
        (root / 'signature').write_bytes(signature)
        try:
            result = subprocess.run(['openssl', 'pkeyutl', '-verify', '-pubin', '-keyform', 'DER',
                                     '-inkey', str(root / 'key.der'), '-rawin', '-in', str(root / 'statement'),
                                     '-sigfile', str(root / 'signature')],
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, timeout=5, check=False)
        except subprocess.TimeoutExpired:
            raise OSError('Statement verification timed out') from None
    if result.returncode != 0:
        raise UntrustedStatement


def normalize(data):
    provider.require(isinstance(data, dict) and set(data) == {'statement', 'signature'},
                     'Provide a signed statement')
    statement = data['statement']
    provider.require(isinstance(statement, dict) and set(statement) == set(SIGNER_FIELDS) | {
        'version', 'statement_id', 'through_sequence', 'ledger_entry_id', 'currency', 'amount_microusd'},
        'Invalid statement fields')
    provider.require(type(statement['version']) is int and statement['version'] == 1
                     and statement['currency'] == 'USD'
                     and isinstance(statement['statement_id'], str) and SOURCE_ID.fullmatch(statement['statement_id'])
                     and isinstance(statement['ledger_entry_id'], str) and ENTRY_ID.fullmatch(statement['ledger_entry_id'])
                     and billing.decimal_integer(statement['through_sequence']) > 0,
                     'Invalid statement version, reference, currency or cutoff')
    billing.decimal_integer(statement['amount_microusd'])
    return statement, signer_scope(statement), base64_bytes(data['signature'], 64)


def list_receipts(journal, tenant, organization, before):
    with journal.connection() as db:
        rows = db.execute('''SELECT sequence,receipt FROM provider_reconciliations
            WHERE tenant=? AND organization_id=? AND sequence<? ORDER BY sequence DESC LIMIT 51''',
                          (tenant, organization, before)).fetchall()
    return {'reconciliations': [json.loads(row['receipt']) for row in rows[:50]],
            'next_before': str(rows[49]['sequence']) if len(rows) > 50 else None}


def latest_summary(db, tenant, organization):
    row = db.execute('''SELECT receipt FROM provider_reconciliations WHERE tenant=? AND organization_id=?
        ORDER BY sequence DESC LIMIT 1''', (tenant, organization)).fetchone()
    if row is None:
        return None
    receipt = json.loads(row['receipt'])
    statement = receipt['source']['statement']
    return dict({field: receipt[field] for field in (
        'status', 'estimate_microusd', 'external_microusd', 'difference_microusd', 'at')},
        through_sequence=statement['through_sequence'], issuer=statement['issuer'], statement_id=statement['statement_id'])


def record(journal, policy, tenant, organization, actor, data, reauthorize):
    statement, scope, signature = normalize(data)
    if scope[:2] != (tenant, organization):
        raise Conflict('reconciliation_cutoff_not_found')
    key = signing_key(policy, scope)
    message = DOMAIN + canonical(statement).encode('ascii')
    verify_signature(key, message, signature)
    source = {'statement': statement, 'signature': data['signature'], 'public_key': base64.b64encode(key).decode('ascii'),
              'statement_sha256': hashlib.sha256(message).hexdigest(), 'key_sha256': hashlib.sha256(key).hexdigest()}
    issuer, statement_id = statement['issuer'], statement['statement_id']
    cutoff = int(statement['through_sequence'])
    with journal.connection(write=True) as db:
        reauthorize()
        if signing_key(policy, scope) != key:
            raise UntrustedStatement
        prior = db.execute('''SELECT receipt FROM provider_reconciliations
            WHERE tenant=? AND organization_id=? AND issuer=? AND statement_id=?''',
                           (tenant, organization, issuer, statement_id)).fetchone()
        if prior is not None:
            receipt = json.loads(prior['receipt'])
            if receipt['source'] != source:
                raise Conflict('statement_replay_conflict')
            return receipt
        balance = db.execute('''SELECT * FROM provider_billing_entries
            WHERE tenant=? AND organization_id=? AND sequence=? AND entry_id=?''',
                             (tenant, organization, cutoff, statement['ledger_entry_id'])).fetchone()
        if balance is None:
            raise Conflict('reconciliation_cutoff_not_found')
        estimate = billing.estimate_view(balance)
        difference = int(statement['amount_microusd']) - int(estimate['total_microusd'])
        last, = db.execute('SELECT COALESCE(MAX(sequence),0) FROM provider_reconciliations WHERE tenant=?',
                           (tenant,)).fetchone()
        if last >= billing.MAX_AMOUNT - 1:
            raise Conflict('reconciliation_sequence_exhausted')
        sequence = last + 1
        receipt = {'tenant': tenant, 'organization_id': organization, 'sequence': str(sequence), 'at': timestamp(),
                   'actor': actor, 'source': source, 'estimate': dict(estimate, entry_id=balance['entry_id']),
                   'estimate_microusd': estimate['total_microusd'], 'external_microusd': statement['amount_microusd'],
                   'difference_microusd': str(difference), 'status': 'matched' if difference == 0 else 'discrepancy'}
        db.execute('''INSERT INTO provider_reconciliations
            (tenant,sequence,organization_id,cutoff_sequence,issuer,statement_id,receipt) VALUES(?,?,?,?,?,?,?)''',
                   (tenant, sequence, organization, cutoff, issuer, statement_id, canonical(receipt)))
        return receipt
