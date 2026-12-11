import { defineConfig, devices } from '@playwright/test'

const port = process.env.PLAYWRIGHT_PORT || '4173'
const baseURL = process.env.WEB_BASE_URL || `http://127.0.0.1:${port}`
const mobile = process.env.PW_MOBILE === '1'
const device = mobile ? devices['iPhone 13'] : devices['Desktop Chrome']
const smoke = ['**/e2e/ui-keyboard.audit.ts', '**/e2e/composer-tray.audit.ts']
const critical = '**/e2e/turn-lifecycle.audit.ts'
const epub = '**/epub-reader.audit.ts'
const workers = '**/e2e/multi-worker-turns.audit.ts'

export default defineConfig({
  testDir: './tests',
  fullyParallel: process.env.PW_SERIAL !== '1',
  workers: process.env.PW_SERIAL === '1' ? 1 : undefined,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 2 : 0,
  reporter: [['html', { open: 'never' }], ['list']],
  use: { baseURL, trace: 'on-first-retry' },
  webServer: process.env.WEB_BASE_URL
    ? undefined
    : {
        command: 'node .next/standalone/server.js',
        env: { PORT: port, HOSTNAME: '127.0.0.1' },
        url: `${baseURL}/login`,
        timeout: 90_000,
        reuseExistingServer: false,
      },
  projects: [
    { name: 'nightly-theme', testMatch: '**/nightly-theme.spec.ts', use: devices['Desktop Chrome'] },
    { name: 'smoke-chromium', testMatch: smoke, use: devices['Desktop Chrome'] },
    { name: 'critical-turns', testMatch: critical, use: devices['Desktop Chrome'] },
    {
      name: 'ui-matrix-nightly',
      testMatch: '**/*.audit.ts',
      testIgnore: [...smoke, critical, epub, workers],
      timeout: 240_000,
      expect: { timeout: 15_000 },
      use: devices['Desktop Chrome'],
    },
    { name: 'epub-reader', testMatch: epub, use: device },
    { name: 'multi-worker-turns', testMatch: workers, use: { ...device, reducedMotion: 'reduce' } },
    {
      name: 'wave3-p05',
      testMatch: '**/wave3-p05-acceptance.spec.ts',
      timeout: 240_000,
      expect: { timeout: 15_000 },
      use: devices['Desktop Chrome'],
    },
  ],
})
