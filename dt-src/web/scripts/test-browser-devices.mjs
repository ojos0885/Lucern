import { spawnSync } from 'node:child_process'
import { createRequire } from 'node:module'

const require = createRequire(import.meta.url)
const project = process.argv[2]
if (!['epub-reader', 'multi-worker-turns'].includes(project)) {
  throw new Error('Choose the epub-reader or multi-worker-turns project.')
}
for (const mobile of ['0', '1']) {
  const result = spawnSync(
    process.execPath,
    [
      require.resolve('@playwright/test/cli'),
      'test',
      '--project',
      project,
      ...process.argv.slice(3),
    ],
    {
      env: { ...process.env, PW_MOBILE: mobile },
      stdio: 'inherit',
    }
  )
  if (result.error) throw result.error
  if (result.status !== 0) process.exit(result.status ?? 1)
}
