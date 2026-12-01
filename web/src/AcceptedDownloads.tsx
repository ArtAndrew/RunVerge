// SPDX-License-Identifier: Elastic-2.0
import type {Artifact, TaskDecision} from './api'
import {downloadText} from './downloadText'
import {t} from './i18n'

export default function AcceptedDownloads({artifact, decision}: {artifact: Artifact; decision: TaskDecision}) {
  const mime = artifact.media_type.split(';')[0].trim().toLowerCase()
  const extension = mime === 'text/markdown' ? 'md' : mime === 'application/json' ? 'json' : 'txt'
  const stem = `runverge-${decision.task_id.replace(/[^a-zA-Z0-9_-]/g, '_')}-v${artifact.version}-${decision.content_digest.slice(0,12)}`
  const documentName = stem + '.' + extension
  function downloadReceipt() {
    const receipt = {
      format: 'runverge.accepted-document.v1',
      document: documentName,
      sha256: decision.content_digest,
      organization_id: decision.organization_id,
      task_id: decision.task_id,
      run_id: decision.run_id,
      candidate_id: decision.candidate_id,
      artifact_id: decision.artifact_id,
      artifact_version: decision.artifact_version,
      decision_id: decision.id,
      decision: decision.decision,
      method: decision.method,
      reviewer_principal_id: decision.principal_id,
      accepted_at: decision.created_at,
    }
    downloadText(stem + '.approval.json', JSON.stringify(receipt, null, 2) + '\n', 'application/json')
  }
  return <div className="review-actions">
    <button className="button button-primary" onClick={() => downloadText(documentName, artifact.content, extension === 'txt' ? 'text/plain' : mime)}>{t('Скачать принятый документ')}</button>
    <button className="button button-secondary" onClick={downloadReceipt}>{t('Скачать запись о принятии (JSON)')}</button>
  </div>
}
