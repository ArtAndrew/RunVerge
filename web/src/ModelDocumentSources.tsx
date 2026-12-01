// SPDX-License-Identifier: Elastic-2.0
import {useEffect, useState} from 'react'
import type {ApiClient, TaskCandidate} from './api'
import {comparisonArtifact} from './comparison'
import {t} from './i18n'
import {textDigest} from './toolIntent'

type Source = {tool_name: string; receipt_id: string; execution_id: string; artifact_id: string; content_digest: string}
function isSource(row: unknown): row is Source {
  if (!row || typeof row !== 'object') return false
  const fields = row as Record<string, unknown>
  return ['tool_name','receipt_id','execution_id','artifact_id','content_digest'].every(key => typeof fields[key] === 'string' && fields[key] !== '') &&
    /^[a-f0-9]{64}$/.test(String(fields.content_digest))
}

function SourceText({api, candidate, source}: {api: ApiClient; candidate: TaskCandidate; source: Source}) {
  const [open, setOpen] = useState(false)
  const [blocks, setBlocks] = useState<string[] | null>(null)
  const [failed, setFailed] = useState(false)
  const {task_id: task, organization_id: org} = candidate
  useEffect(() => {
    if (!open) return
    const controller = new AbortController()
    setFailed(false)
    setBlocks(null)
    async function read() {
      const artifact = await api.artifact(task, source.artifact_id, 1, controller.signal)
      if (artifact.organization_id !== org || artifact.task_id !== task || artifact.id !== source.artifact_id ||
          artifact.version !== 1 || artifact.provenance.execution_id !== source.execution_id ||
          artifact.provenance.observation_method !== 'registered_tool_response' ||
          await textDigest(artifact.content) !== source.content_digest) throw Error()
      const value: unknown = JSON.parse(artifact.content)
      if (!Array.isArray(value) || !value.length || !value.every(block => typeof block === 'string')) throw Error()
      if (!controller.signal.aborted) setBlocks(value)
    }
    void read().catch(() => { if (!controller.signal.aborted) setFailed(true) })
    return () => controller.abort()
  }, [api, task, org, source, open])
  return <details onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>{source.tool_name}</summary>
    {open && (failed ? <p role="status">{t('Не удалось проверить сохранённый источник.')}</p> :
      blocks ? blocks.map((block, i) => <pre className="artifact-preview prose-output" key={i}>{block}</pre>) :
      <p role="status">{t('Загрузка…')}</p>)}
  </details>
}

export default function ModelDocumentSources({api, candidate}: {api: ApiClient; candidate: TaskCandidate}) {
  const [sources, setSources] = useState<Source[]>([])
  const [failed, setFailed] = useState(false)
  const {organization_id, task_id, artifact_id, artifact_version, content_digest, operation_id} = candidate
  useEffect(() => {
    const controller = new AbortController()
    async function read() {
      const artifact = await api.artifact(task_id, artifact_id, artifact_version, controller.signal)
      await comparisonArtifact(organization_id, task_id, candidate, artifact)
      const list = artifact.provenance.model_document_sources
      if (artifact.provenance.operation_id !== operation_id || !Array.isArray(list) || !list.every(isSource)) throw Error()
      if (!controller.signal.aborted) { setFailed(false); setSources(list) }
    }
    void read().catch(() => { if (!controller.signal.aborted) { setSources([]); setFailed(true) } })
    return () => controller.abort()
    // The parent remounts this view when the immutable candidate changes.
  }, [api, organization_id, task_id, artifact_id, artifact_version, content_digest, operation_id])
  if (failed) return <p role="status">{t('Не удалось проверить сохранённый источник.')}</p>
  if (!sources.length) return null
  return <section className="model-document-sources"><h3>{t('Документы, переданные модели')}</h3>
    {sources.map(source => <SourceText key={source.receipt_id} api={api} candidate={candidate} source={source}/>)}
  </section>
}
