// SPDX-License-Identifier: Elastic-2.0
import type {CostReport, Task, TaskCandidate, TaskDecision} from './api'
import {acceptedDecision, comparisonDecisions} from './comparison'
import {money, number} from './format'
import {getIntlLocale, t} from './i18n'

function Elapsed({start, end}: {start: number; end: number}) {
  const ms = end - start
  if (!Number.isFinite(ms) || ms < 0) return <>{t('Нет данных')}</>
  const [unit, divisor] = ms >= 86_400_000 ? ['day', 86_400_000] as const
    : ms >= 3_600_000 ? ['hour', 3_600_000] as const
    : ms >= 60_000 ? ['minute', 60_000] as const : ['second', 1000] as const
  const value = new Intl.NumberFormat(getIntlLocale(), {
    style: 'unit', unit, unitDisplay: 'short', maximumFractionDigits: unit === 'second' ? 3 : 1,
  }).format(ms / divisor)
  return <time dateTime={`PT${ms / 1000}S`}>{value}</time>
}

type Props = {task: Task; candidates: TaskCandidate[]; decisions: TaskDecision[]; costs: CostReport | null; synthetic: boolean}

export default function AcceptedTaskSummary({task, candidates, decisions, costs, synthetic}: Props) {
  if (task.status !== 'succeeded' || !task.accepted_decision_id) return null
  const scoped = new Map(candidates.filter(c => c.task_id === task.id && c.organization_id === task.organization_id).map(c => [c.id, c]))
  const current = scoped.get(task.candidate_id ?? '')
  const accepted = acceptedDecision(task, current, decisions)
  if (!accepted) return null

  const created = Date.parse(task.created_at)
  const end = Date.parse(accepted.created_at)
  const drafts = [...scoped.values()].filter(c => c.source !== 'model_tools')
  const first = drafts.reduce((earliest, draft) => Math.min(earliest, Date.parse(draft.created_at)), Infinity)
  const returns = new Set(decisions.filter(d => {
    if (d.decision !== 'request_changes' || d.method !== 'authorized_user_decision' || d.task_version_after > accepted.task_version_before) return false
    const candidate = scoped.get(d.candidate_id)
    return candidate && comparisonDecisions(candidate, [d]).length > 0
  }).map(d => d.id)).size
  const manual = drafts.filter(c => c.source === 'material' && c.published_by).length
  return <section className="accepted-summary" aria-labelledby="accepted-summary-title">
    <h3 id="accepted-summary-title">{t('Итог принятой задачи')}</h3>
    <dl>
      <div><dt>{t('От создания до первого черновика')}</dt><dd><Elapsed start={created} end={first <= end ? first : NaN}/></dd></div>
      <div><dt>{t('От создания до принятия')}</dt><dd><Elapsed start={created} end={end}/></dd></div>
      <div><dt>{t('Попытки выполнения задачи')}</dt><dd>{task.attempt_count === undefined ? t('Нет данных') : number(task.attempt_count)}</dd></div>
      <div><dt>{t('Возвраты на доработку')}</dt><dd>{number(returns)}</dd></div>
      <div><dt>{t('Версии, отправленные вручную')}</dt><dd>{number(manual)}</dd></div>
    </dl>
    {costs ? <><h4>{t('Расходы задачи и подзадач')}</h4><dl>
      <div><dt>{t('Потрачено')}</dt><dd>{money(costs.spent_microusd)}</dd></div>
      <div><dt>{t('В резерве')}</dt><dd>{money(costs.reserved_microusd)}</dd></div>
      <div><dt>{t('Операции в ожидании сверки')}</dt><dd>{number(BigInt(costs.unknown_reservation_count))}</dd></div>
    </dl>
    {(costs.financial_hold || costs.incomplete) && <p>{t('Финансовый отчёт требует проверки.')}</p>}
    {synthetic && <p>{t('Тестовый учёт расходов. Это синтетические суммы, не реальные списания.')}</p>}
    </> : <p>{t('Сведения о сверке пока не получены.')}</p>}
  </section>
}
