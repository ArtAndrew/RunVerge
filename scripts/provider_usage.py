# SPDX-License-Identifier: Elastic-2.0
"""Measure resource use for one pinned installation on the local provider host."""

from datetime import datetime, timezone
import hashlib
from http.client import HTTPConnection, HTTPException
import json
from pathlib import Path
import re
import socket
import sqlite3
import subprocess
import sys
import time

import provider_provision as provider
from provider_journal import Conflict, canonical, timestamp


READ_TIMEOUT = 3
STATS_LIMIT = 1 << 20
COUNTER_MAX = (1 << 64) - 1
BOOT_ID = Path('/proc/sys/kernel/random/boot_id')
CONTAINER = re.compile(r'[a-f0-9]{64}')
DOCKER_TIME = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,9})?Z')


class DockerConnection(HTTPConnection):
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect('/var/run/docker.sock')


def counter(value):
    provider.require(type(value) is int and 0 <= value <= COUNTER_MAX, 'Resource counter is unavailable')
    return str(value)


def time_key(value):
    return value[:19], value[20:-1].ljust(9, '0')


def stats(container, started_at):
    provider.require(CONTAINER.fullmatch(container), 'Container identity is unavailable')
    connection = DockerConnection('localhost', timeout=READ_TIMEOUT)
    try:
        connection.request('GET', f'/v1.44/containers/{container}/stats?stream=false&one-shot=true')
        with connection.getresponse() as response:
            provider.require(response.status == 200, 'Container stats are unavailable')
            raw = response.read(STATS_LIMIT + 1)
    finally:
        connection.close()
    provider.require(len(raw) <= STATS_LIMIT, 'Container stats exceed the observation limit')
    value = json.loads(raw)
    provider.require(value.get('id') == container and DOCKER_TIME.fullmatch(value['read'])
                     and time_key(value['read']) > time_key(started_at),
                     'Container stats do not identify the selected running container')
    return {'state': 'running', 'read_at': value['read'],
            'cpu_total_ns': counter(value['cpu_stats']['cpu_usage']['total_usage']),
            'memory_usage_bytes': counter(value['memory_stats']['usage'])}


def process_witness(plan, compose, env, phase):
    states = provider.observe(plan, compose, env, timeout=READ_TIMEOUT)
    provider.require(provider.state_matches(states, phase), 'Placement lifecycle differs')
    boot = BOOT_ID.read_text(encoding='ascii').strip()
    provider.require(re.fullmatch(r'[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}', boot),
                     'Linux boot identity is unavailable')
    processes = {}
    for role, container in plan['placement']['services'].items():
        state, started, restarts = provider.inspect('container', container, env,
            '.State.Status', '.State.StartedAt', '.RestartCount', timeout=READ_TIMEOUT)
        expected = 'running' if role == 'db' else states[role]['status']
        provider.require(state == expected and DOCKER_TIME.fullmatch(started)
                         and type(restarts) is int and restarts >= 0, 'Container incarnation is unavailable')
        processes[role] = {'state': state, 'started_at': started, 'restarts': restarts}
    return {'daemon': provider.daemon_id(env, timeout=READ_TIMEOUT), 'boot': boot,
            'processes': processes, 'placement': plan['placement']}


def database_bytes(plan, env):
    organization = plan['organization_id']
    # Capture uses the pinned database container. The only query output is an
    # integer when its organization matches the placement exactly.
    sql = ("SELECT CASE WHEN count(*)=1 AND min(id)='" + organization +
           "' THEN pg_database_size(current_database()) END FROM public.organizations;")
    psql = ('PGPASSWORD="$POSTGRES_PASSWORD" exec psql -h 127.0.0.1 '
            '-U "$POSTGRES_USER" -d "$POSTGRES_DB" -X -At -v ON_ERROR_STOP=1 -c "$1"')
    result = provider.command([*provider.DOCKER, 'exec', plan['placement']['services']['db'],
                               '/bin/sh', '-c', psql, 'usage', sql], env,
                              'Measure the selected organization database', READ_TIMEOUT)
    provider.require(re.fullmatch(r'[1-9][0-9]{0,19}', result), 'Organization database size is unavailable')
    return counter(int(result))


def observe(root, record, plan, phase):
    try:
        env = provider.deployment_environment(root, record, plan)
        compose = provider.plan_compose(plan)
        before = process_witness(plan, compose, env, phase)
        services = {}
        for role, process in before['processes'].items():
            state = process['state']
            if state == 'running':
                services[role] = stats(plan['placement']['services'][role], process['started_at'])
            else:
                services[role] = {'state': state}
        size = database_bytes(plan, env)
        provider.require(before == process_witness(plan, compose, env, phase), 'Placement changed during measurement')
    except (OSError, ValueError, KeyError, TypeError, AttributeError, HTTPException, subprocess.TimeoutExpired):
        return None, {'status': 'unavailable', 'reason': 'measurement_unavailable'}
    binding = hashlib.sha256(canonical(before).encode('ascii')).hexdigest()
    return binding, {'status': 'observed', 'source': 'docker_and_postgresql', 'database_bytes': size,
                     'services': services, 'cpu_interval': None}


def cpu_interval(previous, sample):
    if (previous is None or previous['binding'] != sample['binding'] or previous['at'] >= sample['at']
            or previous['generation'] != sample['generation'] or previous['organization_id'] != sample['organization_id']):
        return None
    before = json.loads(previous['observation'])['services']
    after = sample['observation']['services']
    deltas = {}
    for role, service in after.items():
        if service['state'] != 'running':
            continue
        initial = before[role]
        difference = int(service['cpu_total_ns']) - int(initial['cpu_total_ns'])
        if difference < 0 or time_key(service['read_at']) <= time_key(initial['read_at']):
            return None
        deltas[role] = str(difference)
    return {'from_sequence': str(previous['sequence']), 'from_at': previous['at'],
            'cpu_ns': str(sum(map(int, deltas.values()))), 'by_service_cpu_ns': deltas}


def schedule_metadata(journal, sample, interval, slot):
    previous = journal.latest_scheduled_usage(sample['tenant'])
    missed = 0
    continuous = False
    if (previous is not None and previous['organization_id'] == sample['organization_id']
            and previous['generation'] == sample['generation']):
        schedule = json.loads(previous['observation'])['schedule']
        if schedule['interval_seconds'] == interval:
            last_slot = int(schedule['slot'])
            if slot <= last_slot:
                raise Conflict('scheduled_slot_stale')
            missed = slot - last_slot - 1
            continuous = missed == 0
    sample['observation']['schedule'] = {
        'interval_seconds': interval, 'slot': str(slot), 'missed_slots_before': missed,
        'slot_start': datetime.fromtimestamp(slot * interval, timezone.utc).isoformat(timespec='seconds'),
    }
    return continuous


def collect(root, journal, tenant, actor, sample_id, generation, reauthorize, *, schedule=None):
    with provider.state_lock(root, blocking=False):
        prior = journal.usage_sample(tenant, sample_id)
        if prior is not None:
            if prior['actor'] != actor or prior['generation'] != generation:
                raise Conflict('idempotency_conflict')
            reauthorize()
            return journal.usage_view(prior)
        try:
            plan = provider.tenant_plan(root, tenant)
        except FileNotFoundError:
            raise Conflict('tenant_not_found') from None
        organization = plan.get('organization_id', '')
        phase = provider.lifecycle_state(plan)
        if phase['generation'] != generation:
            raise Conflict('generation_changed')
        if (plan['state'] != 'ready' or phase['state'] not in ('active', 'suspended')
                or not re.fullmatch(r'org_[a-f0-9]{32}', organization)):
            raise Conflict('usage_placement_unavailable')
        binding, observation = observe(root, root / tenant, plan, phase['state'])
        sample = {'tenant': tenant, 'actor': actor, 'sample_id': sample_id, 'generation': generation,
                  'organization_id': organization, 'lifecycle_state': phase['state'], 'at': timestamp(),
                  'binding': binding, 'observation': observation}
        continuous = schedule is None or schedule_metadata(journal, sample, *schedule)
        if binding is not None and continuous:
            observation['cpu_interval'] = cpu_interval(journal.latest_usage(tenant), sample)
        reauthorize()
        return journal.record_usage(sample)


def collect_scheduled(root, journal, interval, stopped):
    while not stopped.is_set():
        try:
            for tenant in provider.registry_tenants(root):
                if stopped.is_set():
                    break
                try:
                    plan = provider.tenant_plan(root, tenant)
                    phase = provider.lifecycle_state(plan)
                    if plan['state'] != 'ready' or phase['state'] not in ('active', 'suspended'):
                        continue
                    generation = phase['generation']
                    slot = int(time.time()) // interval

                    def current_slot():
                        if stopped.is_set() or int(time.time()) // interval != slot:
                            raise Conflict('scheduled_slot_elapsed')

                    collect(root, journal, tenant, 'system', f'@schedule:{interval}:{slot}:{generation}',
                            generation, current_slot, schedule=(interval, slot))
                except (OSError, Conflict, ValueError, KeyError, TypeError, sqlite3.Error):
                    # The next sweep sees the actual time and placement.
                    continue
        except OSError:
            print('Provider usage registry is temporarily unavailable.', file=sys.stderr)
        now = time.time()
        stopped.wait(max(0.05, (int(now) // interval + 1) * interval - now))
