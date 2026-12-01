// SPDX-License-Identifier: Elastic-2.0
import type {Artifact} from './api'
import {t} from './i18n'
import TaskSourceDetails from './TaskSourceDetails'
import {offerSourceLines, offerQuoteEvidence, readComparison} from './offerEvidence'

// A reviewer edits a separate plain-text revision; the original JSON stays attached.
export function editableDocument(artifact:Artifact):string {
  const report=artifact.provenance?.output_format === 'supplier_comparison_v1' && readComparison(artifact.content)
  if (!report) return artifact.content
  return [...report.offers.map(offer => [
    offer.supplier,
    t('Расчёт и условия')+' — '+offer.calculation,
    t('Цитата из предложения')+' — '+offer.evidence,
    t('Что уточнить')+' — '+offer.missing,
  ].join('\n')), t('Вывод по предложениям')+' — '+report.decision].join('\n\n')
}

type ReviewComment = {reason:string; append:(note:string)=>void}

export default function ReviewDocument({artifact, goal, className='prose-output', comment}: {
  artifact:Artifact; goal:string; className?:string; comment?:ReviewComment
}) {
  const raw = <pre className={className}>{artifact.content}</pre>
  if (artifact.provenance?.output_format !== 'supplier_comparison_v1') return raw
  const report = readComparison(artifact.content)
  if (!report) return <><p className="notice notice-warning">{t('Ответ не соответствует формату сравнения. Ниже сохранённый текст.')}</p>{raw}</>
  const lines=offerSourceLines(goal)
  return <section className="offer-report">
    <div className="offer-scroll"><table>
      <thead><tr>{[t('Поставщик'), t('Расчёт и условия'), t('Цитата из предложения'), t('Что уточнить')].map(label=><th key={label} scope="col">{label}</th>)}</tr></thead>
      <tbody>{report.offers.map((offer,i)=><tr key={i}><th scope="row">{offer.supplier}</th><td>{offer.calculation}</td><td>{offer.evidence}<QuoteSource result={offerQuoteEvidence(offer.evidence,offer.supplier,lines)} goal={goal} supplier={offer.supplier} evidence={offer.evidence} comment={comment}/></td><td>{offer.missing}</td></tr>)}</tbody>
    </table></div>
    <h4>{t('Вывод по предложениям')}</h4><p>{report.decision}</p>
    <details><summary>{t('Точный ответ модели')}</summary>{raw}</details>
  </section>
}

const quoteMessages = {
  cited:'Цитата найдена в указанной строке',
  wrongCitation:'Цитата не найдена в указанной строке',
  verbatim:'Текст цитаты найден в задании',
  absent:'В задании нет строки с такой дословной цитатой',
  manual:'Сверьте цитату с оригиналом',
} as const

function QuoteSource({result,goal,supplier,evidence,comment}: {
  result:ReturnType<typeof offerQuoteEvidence>; goal:string; supplier:string; evidence:string; comment?:ReviewComment
}) {
  const {status,citedLine,match,related,quote}=result
  const warning=status==='wrongCitation' || status==='absent'
  const source=match ?? related ?? citedLine
  const note=comment && warning ? [
    supplier+' — '+t(quoteMessages[status]),
    t('Цитата из предложения')+' — '+evidence,
    source && t('Строка {number}',{number:source.number})+' — '+source.text,
  ].filter(Boolean).join('\n') : ''
  const included=Boolean(note && comment?.reason.includes(note))
  return <div className="offer-source">
    <p className={warning ? 'notice notice-warning' : 'muted'}>{t(quoteMessages[status])}</p>
    {citedLine && <SourceExcerpt line={citedLine} caption="Указанная строка" quote={citedLine===match ? quote : ''}/>}
    {match && match!==citedLine && <SourceExcerpt line={match} caption="Дословное совпадение" quote={quote}/>}
    {related && <SourceExcerpt line={related} caption="Строка с названием поставщика" quote=""/>}
    {!citedLine && !match && !related && <TaskSourceDetails goal={goal}/>}
    {comment && note && <button type="button" className="button button-small button-secondary" disabled={included}
      onClick={()=>comment.append(note)}>{t(included ? 'Добавлено в замечание' : 'Добавить в замечание')}</button>}
  </div>
}

function SourceExcerpt({line,caption,quote}: {
  line:ReturnType<typeof offerSourceLines>[number]; caption:string; quote:string
}) {
  const start=quote ? line.body.indexOf(quote) : -1
  const offset=line.text.length-line.body.length+start
  return <figure>
    <figcaption>{t(caption)} · {t('Строка {number}',{number:line.number})}</figcaption>
    <blockquote>{start<0 ? line.text : <>{line.text.slice(0,offset)}<mark>{quote}</mark>{line.text.slice(offset+quote.length)}</>}</blockquote>
  </figure>
}
