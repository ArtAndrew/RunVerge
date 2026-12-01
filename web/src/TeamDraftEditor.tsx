// SPDX-License-Identifier: Elastic-2.0
import {useEffect, useState} from 'react'
import {t} from './i18n'
import {textDigest} from './materials'
import type {ReviewSnapshot} from './review'
import {isTeamResultArtifact} from './TeamResult'
import {OutputLimitNotice, teamOutputLimited} from './ModelOutputWarning'
import {parseTeamResult} from './teamManifest'

type DraftAndReview = {draft: string; review: string; draftID: string; reviewID: string}

// The editor receives the digest-checked root snapshot. Use only the two
// ordered sources of a complete delegate/verify run, with their own digests.
export default function TeamDraftEditor({origin, canInsert, onInsert}: {
  origin: ReviewSnapshot
  canInsert: boolean
  onInsert: (content: string) => void
}) {
  const [sources, setSources] = useState<DraftAndReview | null>(null)
  useEffect(() => {
    let current = true
    setSources(null)
    async function read() {
      if (origin.candidate.source !== 'team' || !isTeamResultArtifact(origin.artifact)) return
      const result = parseTeamResult(origin.artifact.content)
      if (!result.ok || !result.manifest.complete || result.manifest.pattern !== 'delegate_verify') return
      const [writer, reviewer] = result.manifest.members.map(member => member.result)
      if (!writer || !reviewer) return
      const [draftHash, reviewHash] = await Promise.all([textDigest(writer.content), textDigest(reviewer.content)])
      if (current && draftHash === writer.content_digest && reviewHash === reviewer.content_digest) {
        setSources({draft: writer.content, review: reviewer.content, draftID: writer.artifact_id, reviewID: reviewer.artifact_id})
      }
    }
    void read().catch(() => { /* The full original remains available for inspection. */ })
    return () => { current = false }
  }, [origin])
  if (!sources) return null
  return <section className="team-draft-edit">
    {teamOutputLimited(origin.artifact, sources.draftID) && <OutputLimitNotice role={t("Исполнитель")}/>}
    {teamOutputLimited(origin.artifact, sources.reviewID) && <OutputLimitNotice role={t("Проверяющий")}/>}
    <details><summary>{t('Замечания второго агента')}</summary><pre className="prose-output material-exact">{sources.review}</pre></details>
    {canInsert && sources.draft && <button className="button button-small button-secondary" type="button"
      onClick={() => onInsert(sources.draft)}>{t('Вставить черновик первого агента')}</button>}
  </section>
}
