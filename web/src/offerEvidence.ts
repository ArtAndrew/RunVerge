// SPDX-License-Identifier: Elastic-2.0
const fileHeading = /^\[([^\[\]\r\n]+\.(?:txt|csv|tsv|md))\]$/iu

export function offerSourceLines(goal: string) {
  let file: string | undefined
  return goal.split(/\r\n|[\r\n]/u).map((text,index) => {
    const heading = fileHeading.exec(text.trim())
    if (heading) file = heading[1]
    const label = text.trimStart().match(/^\[([A-Za-z]+\d+)\]/u)
    const body = heading ? '' : label ? text.trimStart().slice(label[0].length) : text
    return {number:index+1, text, file, label:label?.[1], body}
  }).filter(line=>line.body.trim().length > 0)
}
type SourceLine = ReturnType<typeof offerSourceLines>[number]
type QuoteStatus = 'cited'|'wrongCitation'|'verbatim'|'absent'|'ambiguous'|'manual'

export function offerQuoteEvidence(evidence: string, supplier: string, lines: SourceLine[]) {
  const cited=evidence.trim().match(/^(?:\[([A-Za-z]+\d+|[^\[\]\r\n]+\.(?:txt|csv|tsv|md))\]\s*:?|([A-Za-z]+\d+)\s*:)\s*([\s\S]*)$/iu)
  const label=cited?.[1] || cited?.[2]
  let quote=(cited ? cited[3] : evidence).trim()
  for (const [open,close] of [['“','”'],['«','»'],['"','"'],["'","'"]]) {
    if (quote.startsWith(open) && quote.endsWith(close)) { quote=quote.slice(1,-1).trim(); break }
  }
  const isCited=(line:SourceLine) => Boolean(label && (line.label===label || line.file===label))
  const citedLines=label ? lines.filter(isCited) : []
  const singleQuote=Boolean(quote) && !/\[[A-Za-z]+\d+\]|[\r\n]/u.test(quote)
  const matches=singleQuote ? lines.filter(line=>line.body.includes(quote)) : []
  const citedMatches=label ? matches.filter(isCited) : []
  const candidates=citedMatches.length ? citedMatches : matches
  const match=candidates.length===1 ? candidates[0] : undefined
  let status:QuoteStatus='manual'
  if (singleQuote && lines.length) {
    if (label && !citedMatches.length) status='wrongCitation'
    else if (candidates.length>1) status='ambiguous'
    else if (label) status='cited'
    else status=match ? 'verbatim' : 'absent'
  }
  const name=supplier.trim().toLowerCase()
  const related=!candidates.length && name ? lines.find(line=>line.body.toLowerCase().includes(name) && !isCited(line)) : undefined
  return {status,quote,citedLine:citedLines.length===1 ? citedLines[0] : undefined,match,related}
}

type Offer = {supplier:string; calculation:string; evidence:string; missing:string}
type Comparison = {offers:Offer[]; decision:string}

export function readComparison(content: string): Comparison | null {
  try {
    const value = JSON.parse(content)
    if (!value || typeof value.decision !== 'string' || !value.decision.trim() || !Array.isArray(value.offers) ||
        Object.keys(value).length !== 2 || !value.offers.length) return null
    const keys = ['supplier','calculation','evidence','missing']
    if (!value.offers.every((offer:Record<string,unknown>) => offer &&
        Object.keys(offer).length === keys.length && keys.every(key => typeof offer[key] === 'string') &&
        ['supplier','calculation','evidence'].every(key => (offer[key] as string).trim().length > 0))) return null
    return value
  } catch {
    return null
  }
}
