// SPDX-License-Identifier: Elastic-2.0
import type {Artifact} from './api'
import {t} from './i18n'

export function teamOutputLimited(artifact: Artifact, id: string): boolean {
  const ids = artifact.provenance?.output_limited_artifacts
  return Array.isArray(ids) && ids.includes(id)
}

export function OutputLimitNotice({role}: {role?: string}) {
  return <p className="notice notice-warning">{role && <strong>{role} · </strong>}{t("Модель достигла лимита ответа. Проверьте, все ли части документа на месте.")}</p>
}

export default function ModelOutputWarning({artifact}: {artifact: Artifact}) {
  if (artifact.provenance?.adapter !== 'model' || artifact.provenance.finish_reason !== 'length') return null
  return <OutputLimitNotice/>
}
