# SPDX-License-Identifier: Elastic-2.0
"""Durable local provider requests and their append-only transition history."""

from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
import sqlite3
import stat


class Conflict(Exception):
    pass


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds')


def canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(',', ':'))


def unique_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError('Duplicate JSON field')
    return result


class Journal:
    def __init__(self, path):
        self.path = path
        try:
            descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        except FileExistsError:
            info = path.lstat()
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                    or info.st_mode & 0o077 or info.st_nlink != 1):
                raise ValueError('Use the original private provider journal')
        else:
            os.close(descriptor)
        with self.connection() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.executescript('''
                CREATE TABLE IF NOT EXISTS operations (
                    sequence INTEGER PRIMARY KEY,
                    tenant TEXT NOT NULL,
                    operation_id TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    executor TEXT NOT NULL,
                    grant_fingerprint TEXT NOT NULL,
                    backend_fingerprint TEXT NOT NULL,
                    request TEXT NOT NULL,
                    state TEXT NOT NULL CHECK(state IN
                        ('queued','running','succeeded','rejected','needs_review','reviewed')),
                    result TEXT,
                    code TEXT,
                    UNIQUE(tenant, operation_id)
                );
                CREATE INDEX IF NOT EXISTS operations_work ON operations(state, sequence);
                CREATE INDEX IF NOT EXISTS operations_tenant ON operations(tenant, sequence);
                CREATE TABLE IF NOT EXISTS operation_history (
                    sequence INTEGER PRIMARY KEY,
                    operation_sequence INTEGER NOT NULL REFERENCES operations(sequence),
                    state TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    at TEXT NOT NULL,
                    code TEXT
                );
                CREATE INDEX IF NOT EXISTS operation_history_lookup ON operation_history(operation_sequence, sequence);
                CREATE TRIGGER IF NOT EXISTS history_no_update BEFORE UPDATE ON operation_history
                BEGIN SELECT RAISE(ABORT, 'provider history is append-only'); END;
                CREATE TRIGGER IF NOT EXISTS history_no_delete BEFORE DELETE ON operation_history
                BEGIN SELECT RAISE(ABORT, 'provider history is append-only'); END;
                CREATE TABLE IF NOT EXISTS capacity_limits (
                    revision INTEGER PRIMARY KEY,
                    actor TEXT NOT NULL,
                    operation_id TEXT NOT NULL,
                    request TEXT NOT NULL,
                    at TEXT NOT NULL,
                    UNIQUE(actor, operation_id)
                );
                CREATE TRIGGER IF NOT EXISTS capacity_no_update BEFORE UPDATE ON capacity_limits
                BEGIN SELECT RAISE(ABORT, 'capacity history is append-only'); END;
                CREATE TRIGGER IF NOT EXISTS capacity_no_delete BEFORE DELETE ON capacity_limits
                BEGIN SELECT RAISE(ABORT, 'capacity history is append-only'); END;
                CREATE TABLE IF NOT EXISTS usage_samples (
                    tenant TEXT NOT NULL,
                    sequence INTEGER NOT NULL,
                    sample_id TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    organization_id TEXT NOT NULL,
                    generation INTEGER NOT NULL,
                    lifecycle_state TEXT NOT NULL CHECK(lifecycle_state IN ('active','suspended')),
                    at TEXT NOT NULL,
                    binding TEXT,
                    observation TEXT NOT NULL,
                    PRIMARY KEY(tenant, sequence),
                    UNIQUE(tenant, sample_id)
                );
                CREATE TRIGGER IF NOT EXISTS usage_samples_no_update BEFORE UPDATE ON usage_samples
                BEGIN SELECT RAISE(ABORT, 'usage history is append-only'); END;
                CREATE TRIGGER IF NOT EXISTS usage_samples_no_delete BEFORE DELETE ON usage_samples
                BEGIN SELECT RAISE(ABORT, 'usage history is append-only'); END;
                CREATE INDEX IF NOT EXISTS usage_schedule_latest
                    ON usage_samples(tenant, sequence) WHERE actor='system';
                CREATE TABLE IF NOT EXISTS provider_tariffs (
                    version INTEGER PRIMARY KEY,
                    actor TEXT NOT NULL,
                    operation_id TEXT NOT NULL,
                    expected_version INTEGER NOT NULL,
                    cpu_microusd_per_hour TEXT NOT NULL,
                    currency TEXT NOT NULL CHECK(currency='USD'),
                    unit TEXT NOT NULL CHECK(unit='cpu_hour'),
                    rounding TEXT NOT NULL CHECK(rounding='half_up_total_microusd_v1'),
                    at TEXT NOT NULL,
                    UNIQUE(actor, operation_id)
                );
                CREATE TRIGGER IF NOT EXISTS provider_tariffs_no_update BEFORE UPDATE ON provider_tariffs
                BEGIN SELECT RAISE(ABORT, 'tariff history is append-only'); END;
                CREATE TRIGGER IF NOT EXISTS provider_tariffs_no_delete BEFORE DELETE ON provider_tariffs
                BEGIN SELECT RAISE(ABORT, 'tariff history is append-only'); END;
                CREATE TABLE IF NOT EXISTS provider_usage_tariffs (
                    tenant TEXT NOT NULL,
                    sample_sequence INTEGER NOT NULL,
                    tariff_version INTEGER NOT NULL REFERENCES provider_tariffs(version),
                    PRIMARY KEY(tenant, sample_sequence),
                    FOREIGN KEY(tenant, sample_sequence) REFERENCES usage_samples(tenant, sequence)
                );
                CREATE TRIGGER IF NOT EXISTS provider_usage_tariffs_no_update BEFORE UPDATE ON provider_usage_tariffs
                BEGIN SELECT RAISE(ABORT, 'sample tariff bindings are immutable'); END;
                CREATE TRIGGER IF NOT EXISTS provider_usage_tariffs_no_delete BEFORE DELETE ON provider_usage_tariffs
                BEGIN SELECT RAISE(ABORT, 'sample tariff bindings are immutable'); END;
                CREATE TABLE IF NOT EXISTS provider_billing_entries (
                    tenant TEXT NOT NULL,
                    sequence INTEGER NOT NULL,
                    entry_id TEXT NOT NULL UNIQUE,
                    organization_id TEXT NOT NULL,
                    kind TEXT NOT NULL CHECK(kind IN ('usage','adjustment')),
                    sample_sequence INTEGER,
                    charge_sequence INTEGER,
                    tariff_version INTEGER NOT NULL REFERENCES provider_tariffs(version),
                    actor TEXT NOT NULL,
                    at TEXT NOT NULL,
                    amount_numerator TEXT NOT NULL,
                    balance_numerator TEXT NOT NULL,
                    details TEXT NOT NULL,
                    PRIMARY KEY(tenant, sequence),
                    UNIQUE(tenant, sample_sequence),
                    FOREIGN KEY(tenant, sample_sequence) REFERENCES usage_samples(tenant, sequence),
                    FOREIGN KEY(tenant, charge_sequence) REFERENCES provider_billing_entries(tenant, sequence),
                    CHECK((kind='usage' AND sample_sequence IS NOT NULL AND charge_sequence IS NULL)
                       OR (kind='adjustment' AND sample_sequence IS NULL AND charge_sequence IS NOT NULL))
                );
                CREATE INDEX IF NOT EXISTS provider_billing_charge_adjustments
                    ON provider_billing_entries(tenant, charge_sequence, sequence);
                CREATE TRIGGER IF NOT EXISTS provider_billing_entries_no_update BEFORE UPDATE ON provider_billing_entries
                BEGIN SELECT RAISE(ABORT, 'billing history is append-only'); END;
                CREATE TRIGGER IF NOT EXISTS provider_billing_entries_no_delete BEFORE DELETE ON provider_billing_entries
                BEGIN SELECT RAISE(ABORT, 'billing history is append-only'); END;
                CREATE TABLE IF NOT EXISTS provider_billing_requests (
                    tenant TEXT NOT NULL,
                    operation_id TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    request TEXT NOT NULL,
                    entry_sequence INTEGER NOT NULL,
                    PRIMARY KEY(tenant, operation_id),
                    FOREIGN KEY(tenant, entry_sequence) REFERENCES provider_billing_entries(tenant, sequence)
                );
                CREATE TRIGGER IF NOT EXISTS provider_billing_requests_no_update BEFORE UPDATE ON provider_billing_requests
                BEGIN SELECT RAISE(ABORT, 'billing requests are immutable'); END;
                CREATE TRIGGER IF NOT EXISTS provider_billing_requests_no_delete BEFORE DELETE ON provider_billing_requests
                BEGIN SELECT RAISE(ABORT, 'billing requests are immutable'); END;
                CREATE TABLE IF NOT EXISTS provider_reconciliations (
                    tenant TEXT NOT NULL,
                    sequence INTEGER NOT NULL,
                    organization_id TEXT NOT NULL,
                    cutoff_sequence INTEGER NOT NULL,
                    issuer TEXT NOT NULL,
                    statement_id TEXT NOT NULL,
                    receipt TEXT NOT NULL,
                    PRIMARY KEY(tenant, sequence),
                    UNIQUE(tenant, organization_id, issuer, statement_id),
                    FOREIGN KEY(tenant, cutoff_sequence) REFERENCES provider_billing_entries(tenant, sequence)
                );
                CREATE INDEX IF NOT EXISTS provider_reconciliations_by_organization
                    ON provider_reconciliations(tenant, organization_id, sequence);
                CREATE TRIGGER IF NOT EXISTS provider_reconciliations_no_update BEFORE UPDATE ON provider_reconciliations
                BEGIN SELECT RAISE(ABORT, 'statement comparisons are append-only'); END;
                CREATE TRIGGER IF NOT EXISTS provider_reconciliations_no_delete BEFORE DELETE ON provider_reconciliations
                BEGIN SELECT RAISE(ABORT, 'statement comparisons are append-only'); END;
            ''')

    @contextmanager
    def connection(self, *, write=False):
        db = sqlite3.connect(self.path, timeout=5, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            db.execute('PRAGMA foreign_keys=ON')
            db.execute('PRAGMA synchronous=FULL')
            if write:
                db.execute('BEGIN IMMEDIATE')
            yield db
            if write:
                db.commit()
        finally:
            db.close()

    @staticmethod
    def row(db, tenant, operation_id):
        return db.execute('SELECT * FROM operations WHERE tenant=? AND operation_id=?',
                          (tenant, operation_id)).fetchone()

    @staticmethod
    def event(db, sequence, state, actor, code=None):
        db.execute('INSERT INTO operation_history(operation_sequence,state,actor,at,code) VALUES(?,?,?,?,?)',
                   (sequence, state, actor, timestamp(), code))

    def transition(self, db, row, state, actor, code=None, result=None):
        db.execute('UPDATE operations SET state=?,code=?,result=? WHERE sequence=?',
                   (state, code, None if result is None else canonical(result), row['sequence']))
        self.event(db, row['sequence'], state, actor, code)

    @staticmethod
    def view(db, row, *, history=True):
        result = {'tenant': row['tenant'], 'operation_id': row['operation_id'], 'actor': row['actor'],
                  'operation': json.loads(row['request'])['operation'], 'state': row['state']}
        if row['result'] is not None:
            result['result'] = json.loads(row['result'])
        if row['code'] is not None:
            result['code'] = row['code']
        if history:
            events = db.execute('''SELECT state,actor,at,code FROM operation_history
                WHERE operation_sequence=? ORDER BY sequence DESC LIMIT 100''', (row['sequence'],)).fetchall()
            result['history'] = [dict(event) for event in reversed(events)]
        return result

    def recover(self):
        with self.connection(write=True) as db:
            for row in db.execute("SELECT * FROM operations WHERE state='running'").fetchall():
                self.transition(db, row, 'needs_review', 'system', 'process_interrupted')

    @staticmethod
    def capacity_view(row):
        if row is None:
            return {'revision': 0, 'max_installations': 16,
                    'max_initial_budget_microusd': '1600000000', 'actor': 'system', 'at': None}
        request = json.loads(row['request'])
        return {'revision': row['revision'], 'max_installations': request['max_installations'],
                'max_initial_budget_microusd': request['max_initial_budget_microusd'],
                'actor': row['actor'], 'at': row['at']}

    def capacity(self):
        with self.connection() as db:
            return self.capacity_view(db.execute('SELECT * FROM capacity_limits ORDER BY revision DESC LIMIT 1').fetchone())

    def set_capacity(self, actor, operation_id, request):
        serialized = canonical(request)
        with self.connection(write=True) as db:
            row = db.execute('SELECT * FROM capacity_limits WHERE actor=? AND operation_id=?',
                             (actor, operation_id)).fetchone()
            if row is not None:
                if row['request'] != serialized:
                    raise Conflict('idempotency_conflict')
                return self.capacity_view(row)
            current = db.execute('SELECT * FROM capacity_limits ORDER BY revision DESC LIMIT 1').fetchone()
            revision = self.capacity_view(current)['revision']
            if request['expected_revision'] != revision:
                raise Conflict('capacity_revision_changed')
            db.execute('INSERT INTO capacity_limits(revision,actor,operation_id,request,at) VALUES(?,?,?,?,?)',
                       (revision + 1, actor, operation_id, serialized, timestamp()))
            return self.capacity_view(db.execute('SELECT * FROM capacity_limits WHERE revision=?', (revision + 1,)).fetchone())

    @staticmethod
    def usage_view(row):
        result = {key: row[key] for key in (
            'tenant', 'sample_id', 'actor', 'organization_id', 'generation', 'lifecycle_state', 'at')}
        return dict(result, sequence=str(row['sequence']), observation=json.loads(row['observation']))

    def usage_sample(self, tenant, sample_id):
        with self.connection() as db:
            return db.execute('SELECT * FROM usage_samples WHERE tenant=? AND sample_id=?',
                              (tenant, sample_id)).fetchone()

    def latest_usage(self, tenant):
        with self.connection() as db:
            return db.execute('SELECT * FROM usage_samples WHERE tenant=? ORDER BY sequence DESC LIMIT 1',
                              (tenant,)).fetchone()

    def latest_scheduled_usage(self, tenant):
        with self.connection() as db:
            return db.execute("""SELECT * FROM usage_samples WHERE tenant=? AND actor='system'
                ORDER BY sequence DESC LIMIT 1""", (tenant,)).fetchone()

    def record_usage(self, record):
        with self.connection(write=True) as db:
            db.execute('''INSERT INTO usage_samples
                (tenant,sequence,sample_id,actor,organization_id,generation,lifecycle_state,at,binding,observation)
                VALUES(:tenant,(SELECT COALESCE(MAX(sequence),0)+1 FROM usage_samples WHERE tenant=:tenant),
                       :sample_id,:actor,:organization_id,:generation,:lifecycle_state,:at,:binding,:observation)''',
                       dict(record, observation=canonical(record['observation'])))
            row = db.execute('SELECT * FROM usage_samples WHERE tenant=? AND sample_id=?',
                             (record['tenant'], record['sample_id'])).fetchone()
            db.execute('''INSERT INTO provider_usage_tariffs(tenant,sample_sequence,tariff_version)
                SELECT ?,?,version FROM provider_tariffs ORDER BY version DESC LIMIT 1''',
                       (row['tenant'], row['sequence']))
            return self.usage_view(row)

    def list_usage(self, tenant, before, limit=50):
        with self.connection() as db:
            rows = db.execute('''SELECT * FROM usage_samples WHERE tenant=? AND sequence<?
                ORDER BY sequence DESC LIMIT ?''', (tenant, before, limit + 1)).fetchall()
            return {'samples': [self.usage_view(row) for row in rows[:limit]],
                    'next_before': str(rows[limit - 1]['sequence']) if len(rows) > limit else None}

    def submit(self, tenant, operation_id, actor, grant, backend, request):
        serialized = canonical(request)
        with self.connection(write=True) as db:
            row = self.row(db, tenant, operation_id)
            if row is not None:
                if row['actor'] != actor or row['request'] != serialized:
                    raise Conflict('idempotency_conflict')
                return self.view(db, row), False
            if db.execute("""SELECT 1 FROM operations WHERE tenant=?
                    AND state IN ('queued','running','needs_review') LIMIT 1""", (tenant,)).fetchone():
                raise Conflict('tenant_operation_pending')
            count, = db.execute("SELECT count(*) FROM operations WHERE state IN ('queued','running')").fetchone()
            if count >= 128:
                raise Conflict('queue_full')
            cursor = db.execute("""INSERT INTO operations
                (tenant,operation_id,actor,executor,grant_fingerprint,backend_fingerprint,request,state)
                VALUES(?,?,?,?,?,?,?,'queued')""", (tenant, operation_id, actor, actor, grant, backend, serialized))
            self.event(db, cursor.lastrowid, 'queued', actor)
            return self.view(db, self.row(db, tenant, operation_id)), True

    def claim(self):
        with self.connection(write=True) as db:
            row = db.execute("SELECT * FROM operations WHERE state='queued' ORDER BY sequence LIMIT 1").fetchone()
            if row is not None:
                self.transition(db, row, 'running', row['executor'])
            return row

    def finish(self, row, state, code=None, result=None):
        with self.connection(write=True) as db:
            current = self.row(db, row['tenant'], row['operation_id'])
            if current is None or current['sequence'] != row['sequence'] or current['state'] != 'running':
                raise Conflict('operation_changed')
            self.transition(db, current, state, row['executor'], code, result)

    def inspect(self, tenant, operation_id):
        with self.connection() as db:
            db.execute('BEGIN')
            row = self.row(db, tenant, operation_id)
            return None if row is None else self.view(db, row)

    def list(self, tenant, before):
        with self.connection() as db:
            rows = db.execute("""SELECT * FROM operations WHERE tenant=? AND sequence<?
                ORDER BY sequence DESC LIMIT 51""", (tenant, before)).fetchall()
            return {'operations': [self.view(db, row, history=False) for row in rows[:50]],
                    'next_before': rows[49]['sequence'] if len(rows) > 50 else None}

    def resolve(self, tenant, operation_id, actor, grant, backend, *, retry, may_review):
        with self.connection(write=True) as db:
            row = self.row(db, tenant, operation_id)
            if row is None or (row['actor'] != actor and not may_review):
                raise Conflict('operation_not_found')
            if row['state'] != 'needs_review':
                raise Conflict('operation_not_awaiting_review')
            if retry and json.loads(row['request'])['operation'] == 'export':
                raise Conflict('export_requires_external_inspection')
            if retry and row['backend_fingerprint'] != backend:
                raise Conflict('execution_profile_changed')
            if retry:
                db.execute('UPDATE operations SET executor=?,grant_fingerprint=? WHERE sequence=?',
                           (actor, grant, row['sequence']))
            self.transition(db, row, 'queued' if retry else 'reviewed', actor,
                            None if retry else 'acknowledged_without_outcome')
            return self.view(db, self.row(db, tenant, operation_id))
