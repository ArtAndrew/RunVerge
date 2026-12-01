// SPDX-License-Identifier: Elastic-2.0
import {useEffect, useState} from 'react'
import type {Artifact, Task, TaskCandidate} from './api'
import {verifiedCandidateArtifact} from './review'
import ReviewDocument from './ReviewDocument'
import {t} from './i18n'
import {ErrorNotice, Loading} from './ui'

export default function SharedDraft({task, candidate, artifacts}: {
  task:Task; candidate:TaskCandidate; artifacts:Artifact[]
}) {
  const [document,setDocument] = useState<Artifact|null>(null)
  const [error,setError] = useState<unknown>(null)
  useEffect(() => {
    let active = true
    void verifiedCandidateArtifact(task,candidate,artifacts).then(value => {
      if (active) { setDocument(value); setError(null) }
    }).catch(cause => {
      if (active) { setDocument(null); setError(cause) }
    })
    return () => {active = false}
  }, [task, candidate, artifacts])
  return <section className="panel review-candidate">
    <h1>{t('Предыдущая версия черновика')}</h1>
    <p>{t('Эта ссылка ведёт к сохранённой версии. Текущий черновик можно открыть из списка задач.')}</p>
    <ErrorNotice error={error}/>
    {document ? <><h2>{document.name} · v{document.version}</h2><ReviewDocument artifact={document} goal={task.goal}/></> : !error && <Loading/>}
  </section>
}
