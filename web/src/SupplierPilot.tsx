// SPDX-License-Identifier: Elastic-2.0
import {useEffect, useState} from 'react'
import {type Agent, type ApiClient} from './api'
import {AgentForm, TaskForm} from './forms'
import {t} from './i18n'
import {ErrorNotice, Loading, Modal} from './ui'

function isComparisonAgent(agent: Agent) {
  return agent.published && agent.output_format === 'supplier_comparison_v1'
}

export default function SupplierPilot({api, agents, cursor, mayCreate, onClose, onCreated, onSaved}: {
  api:ApiClient; agents:Agent[]; cursor?:string; mayCreate:boolean; onClose:()=>void
  onCreated:(id:string)=>void; onSaved:(agent:Agent)=>void
}) {
  const [page] = useState(() => ({agents, cursor}))
  const [choice, setChoice] = useState<Agent|null|undefined>(() => page.agents.find(isComparisonAgent) ?? (page.cursor ? undefined : null))
  const [error,setError] = useState<unknown>(null)
  const [retry,setRetry] = useState(0)
  useEffect(() => {
    if (choice !== undefined) return
    const controller = new AbortController()
    async function findAgent() {
      const seen = new Set<string>()
      let next = page.cursor
      while (next && !controller.signal.aborted) {
        if (seen.has(next)) throw new Error('Не удалось загрузить список агентов.')
        seen.add(next)
        const result = await api.agents(next,controller.signal)
        const found = result.data.find(isComparisonAgent)
        if (controller.signal.aborted) return
        if (found) {setChoice(found); return}
        next = result.next_cursor
      }
      if (!controller.signal.aborted) setChoice(null)
    }
    void findAgent().catch(cause => {if (!controller.signal.aborted) setError(cause)})
    return () => controller.abort()
  }, [api,page,choice,retry])
  if (choice) return <TaskForm api={api} agents={[choice]} pinnedVersion={choice.version} onCreated={onCreated} onClose={onClose}/>
  if (choice === null && mayCreate) return <AgentForm api={api} firstAgent supplierPreset onClose={onClose} onSaved={agent => {
    onSaved(agent)
    if (isComparisonAgent(agent)) setChoice(agent)
  }}/>
  return <Modal title={t('Сравнение предложений поставщиков')} onClose={onClose}>
    {error ? <ErrorNotice error={error} onRetry={() => {setError(null);setRetry(value => value + 1)}}/>
      : choice === null ? <p>{t('Попросите администратора опубликовать агента с форматом сравнения предложений.')}</p> : <Loading/>}
  </Modal>
}
