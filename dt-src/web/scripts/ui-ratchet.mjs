import { spawnSync } from 'node:child_process'

export function compareRatchet(current, previous) {
  const findings = []
  for (const [name, cap] of Object.entries(previous.limits)) {
    if (!Number.isInteger(current.limits[name]) || current.limits[name] > cap)
      findings.push('Raised or removed UI debt limit: ' + name)
  }
  for (const [directory, names] of Object.entries(current.legacyFiles)) {
    const old = new Set(previous.legacyFiles[directory] ?? [])
    for (const name of names)
      if (!old.has(name)) findings.push('New files use strict UI lint: ' + directory + '/' + name)
  }
  return findings
}

export function ratchetAgainstGit(web, current, base = process.env.UI_BASE_SHA) {
  const run = (...args) => spawnSync('git', args, { cwd: web, encoding: 'utf8', windowsHide: true })
  const prefix = run('rev-parse', '--show-prefix')
  if (prefix.status !== 0 && !base) return []
  const revision = base || 'HEAD'
  if (run('rev-parse', '--verify', revision + '^{commit}').status !== 0)
    throw Error('Unavailable UI comparison revision: ' + revision)
  const file = prefix.stdout.trim() + 'scripts/ui-debt-ratchet.json'
  const old = run('ls-tree', '--name-only', revision, '--', ':(top)' + file)
  if (old.status !== 0) throw Error('Could not inspect UI debt baseline for ' + revision)
  if (!old.stdout.trim()) return []
  const content = run('show', revision + ':' + file)
  if (content.status !== 0) throw Error('Could not read previous UI debt limits')
  return compareRatchet(current, JSON.parse(content.stdout))
}
