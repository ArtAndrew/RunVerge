// SPDX-License-Identifier: Elastic-2.0
import assert from 'node:assert/strict'
import {test} from 'node:test'
import {handoffHash, initialHandoff, parseHandoff, parseAgentHandoff, reviewURL, publishedAgentURL, rememberLoginHandoff} from '../src/agentHandoff.ts'

const agent = {organization_id: 'org_a', id: 'agent_a', version: 3, published: true}
const link = {organization: 'org_a', agent: 'agent_a', version: 3}

test('only published references can be shared; URLs carry no credentials or page parameters', () => {
  const url = publishedAgentURL(agent, 'https://user:password@example.test/ui/?key=private#other')
  assert.equal(url.href, 'https://example.test/ui/#run-agent/org_a/agent_a/3')
  assert.deepEqual(parseAgentHandoff(url.hash), link)
  assert.equal(publishedAgentURL({...agent, published: false}, url.href), null)
  for (const suffix of ['0', '01', '1.5', '-1', '2147483648', '2?token=test', '3\n']) {
    assert.equal(parseAgentHandoff('#run-agent/org_a/agent_a/' + suffix), null)
  }
  assert.equal(parseAgentHandoff('#run-agent/org%2Fa/agent_a/3'), null)
})

test('review links select an immutable candidate in one organization and omit query credentials', () => {
  const review = {organization:'org_a', task:'task_b', candidate:'candidate_c'}
  const url = reviewURL(review,'https://u:pw@example.test/workspace/?token=sample#other')
  assert.equal(url.href,'https://example.test/workspace/#review/org_a/task_b/candidate_c')
  assert.deepEqual(parseHandoff(url.hash), review)
  for (const id of ['','foo/bar','foo?token=x','foo%2Fbar','foo\n']) {
    assert.equal(reviewURL({...review,candidate:id},url.href),null)
  }
})

test('only a recent OIDC handoff resumes in the same tab; a direct fragment takes precedence', t => {
  const storage = new Map()
  const location = {hash: ''}
  globalThis.window = {location}
  globalThis.sessionStorage = {getItem: key => storage.get(key), setItem: (key, value) => storage.set(key, value), removeItem: key => storage.delete(key)}
  t.after(() => { delete globalThis.window; delete globalThis.sessionStorage })
  t.mock.method(Date, 'now', () => 100_000)
  rememberLoginHandoff(link)
  assert.deepEqual(initialHandoff(), link)
  const draft = {organization:'org_b', task:'task_a', candidate:'candidate_b'}
  rememberLoginHandoff(draft)
  assert.deepEqual(initialHandoff(),draft)
  location.hash = handoffHash({...link, version: 4})
  assert.equal(initialHandoff().version, 4)
  location.hash = ''
  Date.now.mock.mockImplementation(() => 1_000_000)
  assert.equal(initialHandoff(), null)
  rememberLoginHandoff(null)
  assert.equal(storage.size, 0)
})

test('an authenticated exact-version read refuses a mismatched or unpublished response', async t => {
  const {ApiClient} = await import('../src/api.ts')
  const {Response} = await import('./wireFixture.mjs')
  const api = new ApiClient({baseUrl: '/api/v1', organizationId: 'org_a', token: 'fixture'})
  const saved = {...agent, name: 'Per-request reviewer', model: 'fixture:echo', budget_microusd: 10000}
  let response = saved
  t.mock.method(globalThis, 'fetch', async (path, init) => {
    assert.equal(path, '/api/v1/agents/agent_a/versions/3')
    assert.equal(init.headers['X-Organization-ID'], 'org_a')
    assert.equal(init.headers.Authorization, 'Bearer fixture')
    assert.equal(init.body, undefined)
    return Response.json({data: response})
  })
  assert.deepEqual(await api.publishedAgentVersion('agent_a', 3), saved)
  for (const change of [{organization_id: 'elsewhere'}, {id: 'other'}, {version: 4}, {published: false}, {budget_microusd: 0}, {budget_microusd: 1_000_000_000_001}]) {
    response = {...saved, ...change}
    await assert.rejects(api.publishedAgentVersion('agent_a', 3), {code: 'invalid_response'})
  }
})
