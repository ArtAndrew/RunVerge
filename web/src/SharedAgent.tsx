// SPDX-License-Identifier: Elastic-2.0
import {useEffect, useState} from 'react'
import {t} from './i18n'
import {ApiClient, ApiError, type Agent} from './api'
import {publishedAgentURL, type AgentHandoff} from './agentHandoff'
import {sameIdentity, type DraftScope} from './draftVault'
import {TaskForm} from './forms'
import {ErrorNotice, Loading, Modal} from './ui'
import CopyText from './CopyText'

export function AgentShare({agent}: {agent: Agent}) {
  const url = publishedAgentURL(agent, window.location.href)
  if (!url) return null
  return <div className="heading-actions">
    <a className="button button-small button-secondary" href={url.href} onClick={event => {
      if (event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
      event.preventDefault()
      window.location.hash = url.hash
    }}>{t('Поручить задачу')}</a>
    <CopyText text={url.href} label={t('Скопировать ссылку для коллеги')} copied={t('Ссылка скопирована.')} failed={t('Скопируйте адрес ссылки «Поручить задачу» через меню браузера.')} />
  </div>
}

export function SharedAgentTask({api, scope, link, onClose, onCreated}: {
  api: ApiClient; scope: DraftScope; link: AgentHandoff; onClose: () => void; onCreated: (id: string) => void
}) {
  const [agent, setAgent] = useState<Agent | null>(null)
  const [error, setError] = useState<unknown>(null)
  const [retry, setRetry] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    const {signal} = controller
    async function load() {
      const identity = await api.currentIdentity(signal)
      if (!sameIdentity(scope, identity) || identity.organization_id !== link.organization) {
        throw new ApiError(t('Учётная запись изменилась. Подключите пространство заново.'), 'unauthenticated')
      }
      if (!identity.permissions.includes('tasks.create')) throw new ApiError(t('Нет прав на создание задач.'), 'forbidden')
      const found = await api.publishedAgentVersion(link.agent, link.version, signal)
      if (!signal.aborted) setAgent(found)
    }
    void load().catch(cause => {
      if (signal.aborted) return
      setError(cause instanceof ApiError && cause.code === 'not_found'
        ? new Error('Эта версия агента недоступна. Попросите коллегу прислать актуальную ссылку.') : cause)
    })
    return () => controller.abort()
  }, [api, scope, link, retry])
  if (agent) return <TaskForm api={api} agents={[agent]} pinnedVersion={link.version} onClose={onClose} onCreated={onCreated} />
  return <Modal title={t('Новая задача')} onClose={onClose}>
    {error ? <ErrorNotice error={error} onRetry={() => { setError(null); setRetry(value => value + 1) }} /> : <Loading />}
  </Modal>
}
