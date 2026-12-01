// SPDX-License-Identifier: Elastic-2.0
import type {Artifact} from './api'
import {t} from './i18n'
import TaskSourceDetails from './TaskSourceDetails'
import OfferCalculationPanel from './OfferCalculationPanel'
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
  if (!report) return <section className="offer-report">
    <p className="notice notice-warning">{t('Ответ не соответствует формату сравнения. Ниже сохранённый текст.')}</p>
    {raw}
    <TaskSourceDetails goal={goal}/>
    <OfferCalculationPanel key={artifact.id+':'+artifact.version} suppliers={[]} comment={comment}/>
  </section>
  const lines=offerSourceLines(goal)
  const evidence=report.offers.map(offer=>offerQuoteEvidence(offer.evidence,offer.supplier,lines))
  const matchedFiles=new Set(evidence.filter(item=>item.status==='cited' || item.status==='verbatim').map(item=>item.match?.file))
  const uncheckedFiles=[...new Set(lines.map(line=>line.file))].filter(file=>file && !matchedFiles.has(file))
  return <section className="offer-report">
    {uncheckedFiles.length>0 && <div className="notice notice-warning">
      {t('Для этих файлов не найдено точного совпадения с цитатами в таблице: {files}',{files:uncheckedFiles.join(', ')})}
      <TaskSourceDetails goal={goal}/>
    </div>}
    <div className="offer-scroll"><table>
      <thead><tr>{[t('Поставщик'), t('Расчёт и условия'), t('Цитата из предложения'), t('Что уточнить')].map(label=><th key={label} scope="col">{label}</th>)}</tr></thead>
      <tbody>{report.offers.map((offer,i)=><tr key={i}><th scope="row">{offer.supplier}</th><td>{offer.calculation}</td><td>{offer.evidence}<QuoteSource result={evidence[i]} goal={goal} supplier={offer.supplier} evidence={offer.evidence} comment={comment}/></td><td>{offer.missing}</td></tr>)}</tbody>
    </table></div>
    <h4>{t('Вывод по предложениям')}</h4><p>{report.decision}</p>
    <OfferCalculationPanel key={artifact.id+':'+artifact.version} suppliers={report.offers.map(offer=>offer.supplier)} comment={comment}/>
    <details><summary>{t('Точный ответ модели')}</summary>{raw}</details>
  </section>
}

const quoteMessages = {
  cited:'Цитата найдена в указанной строке',
  wrongCitation:'Цитата не найдена в указанной строке',
  verbatim:'Текст цитаты найден в задании',
  absent:'В задании нет строки с такой дословной цитатой',
  ambiguous:'Такая цитата встречается несколько раз. Уточните источник.',
  manual:'Сверьте цитату с оригиналом',
} as const

function QuoteSource({result,goal,supplier,evidence,comment}: {
  result:ReturnType<typeof offerQuoteEvidence>; goal:string; supplier:string; evidence:string; comment?:ReviewComment
}) {
  const {status,citedLine,match,related,quote}=result
  const warning=status==='wrongCitation' || status==='absent' || status==='ambiguous'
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
    <figcaption>{t(caption)} · {line.file && <>{line.file} · </>} {t('Строка {number}',{number:line.number})}</figcaption>
    <blockquote>{start<0 ? line.text : <>{line.text.slice(0,offset)}<mark>{quote}</mark>{line.text.slice(offset+quote.length)}</>}</blockquote>
  </figure>
}
