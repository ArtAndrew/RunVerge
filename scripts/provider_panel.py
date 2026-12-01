# SPDX-License-Identifier: Elastic-2.0
"""Local, read-only browser view of the provider overview."""

from base64 import b64decode
from binascii import Error as Base64Error
from decimal import Decimal
from html import escape
from http.server import BaseHTTPRequestHandler
import sqlite3
from urllib.parse import urlencode, urlsplit

import provider_overview as overview


RU = {
    'Provider overview': 'Панель провайдера', 'Refresh': 'Обновить', 'Updated': 'Обновлено',
    'Installations allocated': 'Выделено установок', 'Initial budgets allocated': 'Выделено начальных бюджетов',
    'Capacity temporarily unavailable': 'Сведения о лимитах временно недоступны',
    'Collection': 'Сбор замеров', 'On request': 'По запросу', 'Every {seconds} s': 'Раз в {seconds} с',
    'Installations': 'Установки', 'No installations in this view.': 'В этом списке пока нет установок.',
    'First page': 'Первая страница', 'Next page': 'Следующая страница',
    'Initial budget': 'Начальный бюджет', 'CPU in interval': 'CPU за интервал',
    'Memory': 'Память', 'PostgreSQL size': 'Размер PostgreSQL', 'Recent samples': 'Последние замеры',
    'Generation': 'Поколение', 'Missed intervals': 'Пропущено интервалов',
    'Active': 'Работает', 'Suspended': 'Приостановлена', 'Provisioning': 'Создаётся',
    'Suspending': 'Приостанавливается', 'Resuming': 'Возобновляется',
    'Upgrading': 'Обновляется', 'Deleting': 'Удаляется', 'Deleted': 'Удалена', 'Unavailable': 'Недоступно',
    'Awaiting sample': 'Ожидается замер', 'Previous generation': 'Прошлое поколение',
    'Stale sample': 'Замер устарел', 'Measured': 'Измерено', 'Gap': 'Пропуск',
    'Baseline': 'Начало отсчёта',
    'Current CPU estimate': 'Текущая оценка CPU',
    'Last statement': 'Последняя выписка', 'Matched': 'Совпадение', 'Discrepancy': 'Расхождение',
    'Estimate at ledger entry {sequence}': 'Оценка на записи № {sequence}',
    'Statement amount': 'Сумма по выписке', 'Difference': 'Разница', 'Statement reference': 'Номер выписки',
}

LIFECYCLE = {
    'active': 'Active', 'suspended': 'Suspended', 'provisioning': 'Provisioning',
    'suspending': 'Suspending', 'resuming': 'Resuming', 'deleting': 'Deleting', 'upgrading': 'Upgrading',
    'deleted': 'Deleted', 'unavailable': 'Unavailable',
}
FRESHNESS = {
    'awaiting_sample': 'Awaiting sample', 'previous_generation': 'Previous generation',
    'stale': 'Stale sample', 'observed': 'Measured', 'unavailable': 'Gap',
}
PANEL_PERMISSIONS = {'overview_read', 'capacity_read', 'read', 'usage_read', 'billing_read', 'reconciliation_read'}


def local_time(value):
    return escape(value[:19].replace('T', ' ') + ' UTC')


def amount(value, unit, divisor, digits):
    return '—' if value is None else format(Decimal(value) / divisor, f',.{digits}f') + unit


def page_url(after):
    return '/?' + urlencode({'after': after}) if after else '/'


def metrics(label, value):
    return f'<div><dt>{label}</dt><dd>{value}</dd></div>'


def render_statement(statement, text):
    if statement is None:
        return ''
    matched = statement['status'] == 'matched'
    status = text('Matched' if matched else 'Discrepancy')
    cutoff = text('Estimate at ledger entry {sequence}').format(sequence=escape(statement['through_sequence']))
    difference = int(statement['difference_microusd'])
    sign = '+' if difference > 0 else ''
    reference = escape(f'{statement["issuer"]} / {statement["statement_id"]}')
    return (f'<details class="reconciliation"><summary>{text("Last statement")} · '
            f'<span class="badge {"ok" if matched else "gap"}">{status}</span></summary><dl class="metrics">'
            + metrics(cutoff, amount(statement['estimate_microusd'], ' USD', 1_000_000, 6))
            + metrics(text('Statement amount'), amount(statement['external_microusd'], ' USD', 1_000_000, 6))
            + metrics(text('Difference'), sign + amount(difference, ' USD', 1_000_000, 6))
            + metrics(text('Statement reference'), reference) + '</dl></details>')


def render_installation(row, text):
    state = row['lifecycle']['state']
    usage = row['usage']
    freshness = usage['state']
    latest = usage['recent'][0] if usage['recent'] else None
    observation = latest['observation'] if latest and freshness in ('observed', 'stale') else {}
    interval = observation.get('cpu_interval')
    running = [int(service['memory_usage_bytes']) for service in observation.get('services', {}).values()
               if service['state'] == 'running']
    budget = amount(row['initial_budget_microusd'], ' USD', 1_000_000, 2)
    cpu = amount(interval['cpu_ns'] if interval else None, ' s', 1_000_000_000, 3)
    memory = amount(sum(running) if running else None, ' MiB', 1 << 20, 1)
    database = amount(observation.get('database_bytes'), ' MiB', 1 << 20, 1)
    readings = []
    for sample in usage['recent']:
        result = sample['observation']
        delta = result.get('cpu_interval')
        missed = result.get('schedule', {}).get('missed_slots_before', 0)
        value = (text('Gap') if result['status'] == 'unavailable' else
                 amount(delta['cpu_ns'], ' s CPU', 1_000_000_000, 3) if delta else text('Baseline'))
        gap = f'<strong class="gap">{text("Missed intervals")} · {missed}</strong>' if missed else ''
        readings.append(f'<li><time>{local_time(sample["at"])}</time><span>{text("Generation")} '
                        f'{sample["generation"]}</span><span>{value}</span>{gap}</li>')
    recent = (f'<details><summary>{text("Recent samples")}</summary><ul>{"".join(readings)}</ul></details>'
              if readings else '')
    time = f'<time>{local_time(latest["at"])}</time>' if latest else ''
    tone = 'ok' if state == 'active' else 'warn' if state == 'suspended' else 'neutral'
    health = 'gap' if freshness == 'unavailable' else 'warn' if freshness == 'stale' else 'neutral'
    estimate = row.get('estimate')
    estimate_metric = (metrics(text('Current CPU estimate'), amount(estimate['total_microusd'], ' USD', 1_000_000, 6))
                       if estimate is not None else '')
    return (f'<article class="installation"><div class="identity"><div><h3>{escape(row["name"])}</h3>'
            f'<p class="tenant">{escape(row["tenant"])}</p></div><span class="badge {tone}">'
            f'{text(LIFECYCLE.get(state, "Unavailable"))}</span></div><dl class="metrics">'
            + metrics(text('Initial budget'), budget) + metrics(text('CPU in interval'), cpu)
            + metrics(text('Memory'), memory) + metrics(text('PostgreSQL size'), database) + estimate_metric
            + f'</dl><div class="sample"><span class="badge {health}">{text(FRESHNESS[freshness])}</span>'
            + time + '</div>' + recent + render_statement(row.get('reconciliation'), text) + '</article>')


def render(data, after, language):
    labels = RU if language == 'ru' else {}

    def text(label):
        return labels.get(label, label)

    interval = data['usage_interval_seconds']
    collection = text('Every {seconds} s').format(seconds=interval) if interval else text('On request')
    capacity = data.get('capacity')
    summary = metrics(text('Collection'), collection)
    if capacity and capacity['status'] == 'available':
        used, limits = capacity['allocated'], capacity['limits']
        summary = (metrics(text('Installations allocated'), f'{used["installations"]} / {limits["max_installations"]}')
                   + metrics(text('Initial budgets allocated'),
                             amount(used['initial_budget_microusd'], '', 1_000_000, 2) + ' / ' +
                             amount(limits['max_initial_budget_microusd'], ' USD', 1_000_000, 2))
                   + summary)
    elif capacity:
        summary = metrics(text('Installations allocated'), text('Capacity temporarily unavailable')) + summary
    rows = ''.join(render_installation(row, text) for row in data['installations'])
    if not rows:
        rows = f'<p class="empty">{text("No installations in this view.")}</p>'
    first = f'<a href="/">{text("First page")}</a>' if after else ''
    next_page = (f'<a href="{escape(page_url(data["next_after"]), quote=True)}">{text("Next page")} →</a>'
                 if data['next_after'] else '')
    title = text('Provider overview')
    return (f'<!doctype html><html lang="{language}"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>{title} · RunVerge</title><link rel="stylesheet" href="/panel.css"></head><body>'
            f'<header><div class="frame bar"><span class="brand">RunVerge</span><a class="refresh" '
            f'href="{escape(page_url(after), quote=True)}">{text("Refresh")}</a></div></header>'
            f'<main class="frame"><div class="heading"><h1>{title}</h1>'
            f'<p>{text("Updated")} <time>{local_time(data["at"])}</time></p></div>'
            f'<dl class="summary">{summary}</dl><section><h2>{text("Installations")}</h2>'
            f'{rows}</section><nav>{first}{next_page}</nav></main></body></html>').encode('utf-8')


class Handler(BaseHTTPRequestHandler):
    server_version = 'RunVergePanel/1'
    sys_version = ''

    def setup(self):
        self.request.settimeout(5)
        super().setup()

    def log_message(self, *_):
        pass

    def respond(self, status, body, content='text/plain; charset=utf-8', *, challenge=False):
        self.send_response(status)
        self.send_header('Content-Type', content)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Cross-Origin-Resource-Policy', 'same-origin')
        self.send_header('Content-Security-Policy',
                         "default-src 'none'; style-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        if challenge:
            self.send_header('WWW-Authenticate', 'Basic realm="RunVerge Provider", charset="UTF-8"')
        self.send_header('Connection', 'close')
        self.end_headers()
        try:
            self.wfile.write(body)
        except OSError:
            pass

    def credential(self):
        headers = self.headers.get_all('Authorization') or []
        if len(headers) != 1 or len(headers[0]) > 256 or not headers[0].startswith('Basic '):
            return None
        try:
            user, separator, token = b64decode(headers[0][6:], validate=True).decode('ascii').partition(':')
        except (Base64Error, UnicodeError, ValueError):
            return None
        entry = self.server.control.credential(token) if separator else None
        return entry if entry is not None and entry['principal'] == user else None

    def do_GET(self):
        try:
            host = self.server.panel_host
            origins = self.headers.get_all('Origin') or []
            if (self.headers.get_all('Host') != [host] or origins not in ([], ['http://' + host])
                    or self.headers.get('Sec-Fetch-Site', 'none') not in ('none', 'same-origin')):
                return self.respond(403, b'Open the local panel directly.')
            url = urlsplit(self.path)
            if url.scheme or url.netloc or url.fragment:
                return self.respond(404, b'Not found.')
            if url.path == '/panel.css' and not url.query:
                return self.respond(200, self.server.stylesheet, 'text/css; charset=utf-8')
            if url.path != '/':
                return self.respond(404, b'Not found.')
            entry = self.credential()
            if entry is None:
                return self.respond(401, b'Provider credentials required.', challenge=True)
            if 'overview_read' not in entry['permissions'] or set(entry['permissions']) - PANEL_PERMISSIONS:
                return self.respond(403, b'This credential cannot read the provider overview.')
            after = overview.cursor(url.query)
            data = self.server.control.overview(entry, after)
            primary = self.headers.get('Accept-Language', '').split(',', 1)[0].split(';', 1)[0].strip().lower()
            language = 'ru' if primary.split('-', 1)[0] == 'ru' else 'en'
            return self.respond(200, render(data, after, language), 'text/html; charset=utf-8')
        except ValueError:
            self.respond(400, b'The panel request or provider settings are invalid.')
        except (sqlite3.Error, OSError, KeyError, TypeError):
            self.respond(503, b'The provider overview is temporarily unavailable.')
