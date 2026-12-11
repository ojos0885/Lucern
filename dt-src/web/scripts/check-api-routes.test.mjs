import assert from 'node:assert/strict'
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'
import test from 'node:test'
import { checkFiles } from './check-api-routes.mjs'

test('checks locally declared and imported request helpers at their concrete call sites', t => {
  const dir = mkdtempSync(path.join(tmpdir(), 'lucern-route-fixture-'))
  t.after(() => rmSync(dir, { recursive: true, force: true }))
  const helper = path.join(dir, 'client.ts')
  const caller = path.join(dir, 'view.ts')
  writeFileSync(
    helper,
    [
      "const BASE = '/api/notes'",
      'export async function send(suffix: string, init?: RequestInit) {',
      '  const endpoint = BASE + suffix',
      "  return apiFetch(apiUrl(endpoint), { cache: 'no-store', ...init })",
      '}',
      "send('/removed')",
    ].join('\n')
  )
  writeFileSync(
    caller,
    [
      "import { send as note } from './client'",
      "note('/inbox')",
      "note('/inbox', { method: 'DELETE' })",
      "fetch(apiUrl('/api/legacy'), { cache: 'no-store' })",
      "fetch(apiUrl('/api/notes/' + encodeURIComponent(id) + '/summary'))",
    ].join('\n')
  )
  const result = checkFiles([helper, caller], {
    '/api/notes/inbox': { get: {} },
    '/api/notes/{id}/summary': { get: {} },
  })
  assert.deepEqual(result.issues.map(issue => issue.substring(issue.indexOf(' '))).sort(), [
    ' DELETE /api/notes/inbox',
    ' GET /api/legacy',
    ' GET /api/notes/removed',
  ])
})
