// SPDX-License-Identifier: Elastic-2.0
export function offerSourceLines(goal: string) {
  return goal.split(/\r\n|[\r\n]/u).map((text,index) => {
    const label = text.trimStart().match(/^\[([A-Za-z]+\d+)\]/u)
    return {number:index+1, text, label:label?.[1], body:label ? text.trimStart().slice(label[0].length) : text}
  }).filter(line=>line.body.trim().length > 0)
}
type SourceLine = ReturnType<typeof offerSourceLines>[number]
type QuoteStatus = 'cited'|'wrongCitation'|'verbatim'|'absent'|'manual'

export function offerQuoteEvidence(evidence: string, supplier: string, lines: SourceLine[]) {
  const cited=evidence.trim().match(/^(?:\[([A-Za-z]+\d+)\]\s*:?|([A-Za-z]+\d+)\s*:)\s*([\s\S]*)$/u)
  const label=cited?.[1] || cited?.[2]
  let quote=(cited ? cited[3] : evidence).trim()
  for (const [open,close] of [['“','”'],['«','»'],['"','"'],["'","'"]]) {
    if (quote.startsWith(open) && quote.endsWith(close)) { quote=quote.slice(1,-1).trim(); break }
  }
  const citedLines=label ? lines.filter(line=>line.label===label) : []
  const singleQuote=Boolean(quote) && !/\[[A-Za-z]+\d+\]|[\r\n]/u.test(quote)
  const citedMatch=citedLines.length===1 && singleQuote && citedLines[0].body.includes(quote)
  const match=citedMatch ? citedLines[0] : singleQuote ? lines.find(line=>line.body.includes(quote)) : undefined
  let status:QuoteStatus='manual'
  if (singleQuote && lines.length) {
    if (!label) status=match ? 'verbatim' : 'absent'
    else if (citedLines.length <= 1) status=citedMatch ? 'cited' : 'wrongCitation'
  }
  const name=supplier.trim().toLowerCase()
  const related=!match && name ? lines.find(line=>line.body.toLowerCase().includes(name) && !citedLines.includes(line)) : undefined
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
