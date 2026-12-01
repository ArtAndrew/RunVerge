// SPDX-License-Identifier: Elastic-2.0
import type {Agent} from './api'

export interface AgentHandoff {organization: string; agent: string; version: number}

export interface DraftHandoff {organization: string; task: string; candidate: string}
type WorkspaceHandoff = AgentHandoff | DraftHandoff
const reviewRoute = /^#review\/([A-Za-z0-9_-]{1,128})\/([A-Za-z0-9_-]{1,128})\/([A-Za-z0-9_-]{1,128})$/
const route = /^#run-agent\/([A-Za-z0-9_-]{1,128})\/([A-Za-z0-9_-]{1,128})\/([1-9]\d{0,9})$/
const returnKey = 'runverge.agent-handoff.oidc'
const returnWindowMs = 15 * 60 * 1000

export function parseAgentHandoff(hash: string): AgentHandoff | null {
  const match = route.exec(hash)
  if (!match || match[0] !== hash || Number(match[3]) > 2147483647) return null
  return {organization: match[1], agent: match[2], version: Number(match[3])}
}

export function parseHandoff(hash: string): WorkspaceHandoff | null {
  const match = reviewRoute.exec(hash)
  if (match && match[0] === hash) return {organization:match[1], task:match[2], candidate:match[3]}
  return parseAgentHandoff(hash)
}

export function handoffHash(link: WorkspaceHandoff) {
  if ('task' in link) return `#review/${link.organization}/${link.task}/${link.candidate}`
  return `#run-agent/${link.organization}/${link.agent}/${link.version}`
}

export function publishedAgentURL(agent: Agent, pageURL: string): URL | null {
  if (!agent.published) return null
  const hash = handoffHash({organization: agent.organization_id, agent: agent.id, version: agent.version})
  return workspaceURL(hash, pageURL)
}

export function reviewURL(link: DraftHandoff, pageURL: string): URL | null {
  return workspaceURL(handoffHash(link), pageURL)
}

function workspaceURL(hash: string, pageURL: string): URL | null {
  if (!parseHandoff(hash)) return null
  const url = new URL(pageURL)
  url.username = ''; url.password = ''; url.search = ''; url.hash = hash
  return url
}

export function initialHandoff(): WorkspaceHandoff | null {
  if (window.location.hash) return parseHandoff(window.location.hash)
  try {
    const saved = JSON.parse(sessionStorage.getItem(returnKey) ?? 'null')
    const age = Date.now() - saved?.time
    return typeof saved?.hash === 'string' && age >= 0 && age < returnWindowMs ? parseHandoff(saved.hash) : null
  } catch { return null }
}

export function rememberLoginHandoff(link: WorkspaceHandoff | null) {
  try {
    if (link) sessionStorage.setItem(returnKey, JSON.stringify({hash: handoffHash(link), time: Date.now()}))
    else sessionStorage.removeItem(returnKey)
  } catch { /* Login can proceed when storage is unavailable. */ }
}
