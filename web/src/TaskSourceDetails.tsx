// SPDX-License-Identifier: Elastic-2.0
import {t} from './i18n'

export default function TaskSourceDetails({goal}: {goal: string}) {
  return <details className="task-source-details">
    <summary>{t("Исходное задание и материалы")}</summary>
    <pre className="prose-output">{goal}</pre>
  </details>
}
