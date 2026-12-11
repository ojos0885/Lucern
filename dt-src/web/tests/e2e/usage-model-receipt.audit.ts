import { expect, test, type BrowserContext } from '@playwright/test'
import { readFileSync } from 'node:fs'
import path from 'node:path'
import { mockUiRuntime } from './fixtures/ui-runtime'

const sessionId = 's1-m0-synthetic-receipt'
const legacySessionId = 's1-m0-legacy-only'
const requestedModel = 'shared-request-model-' + 'long-identifier-'.repeat(8)
const usage = {
  total_tokens: 60,
  total_calls: 3,
  call_details: [
    { call_id: 'm0-first', model: requestedModel, provider: 'provider-a', status: 'failed', estimated: true, total_tokens: 5 },
    { call_id: 'm0-retry', model: requestedModel, provider: 'provider-b', status: 'completed', estimated: false, total_tokens: 20 },
    { call_id: 'm0-check', model: 'review-request-model', provider: 'provider-b', status: 'interrupted', total_tokens: 35 },
  ],
}

async function fixture(context: BrowserContext, theme: string, language: string, baseURL: string) {
  const acceptanceCookie = process.env.DEEPTUTOR_ACCEPTANCE_COOKIE
  if (!acceptanceCookie) throw new Error('A valid ephemeral DEEPTUTOR_ACCEPTANCE_COOKIE is required; server auth remains enabled')
  await context.addCookies(acceptanceCookie.split(';').map(part => {
    const [name, ...value] = part.trim().split('=')
    return { name, value: value.join('='), url: baseURL, httpOnly: true, sameSite: 'Lax' as const }
  }))
  // API fixtures below take precedence. Everything else may reach only this new build.
  await context.route('**/*', route => new URL(route.request().url()).origin === baseURL
    ? route.continue()
    : route.abort('blockedbyclient'))
  await mockUiRuntime(context, { theme, language })
  await context.routeWebSocket('**/ws*', socket => socket.close())
  const intercepted: { method: string; path: string }[] = []
  const messages = [
    { role: 'user', content: 'Synthetic model receipt fixture', events: [] },
    { role: 'assistant', content: 'Synthetic response with three recorded requests.', events: [{ type: 'done', source: 'chat', stage: 'responding', content: '', timestamp: 2, metadata: { usage_summary: usage } }] },
    { role: 'user', content: 'Synthetic legacy record', events: [] },
    { role: 'assistant', content: 'Synthetic response with aggregate usage only.', events: [{ type: 'done', source: 'chat', stage: 'responding', content: '', timestamp: 4, metadata: { usage_summary: { total_tokens: 80, total_calls: 2 } } }] },
  ].map((message, index) => ({
    ...message, id: index + 1, session_id: sessionId, capability: 'chat',
    attachments: [], metadata: {}, created_at: index + 1,
    parent_message_id: index === 0 ? null : index,
  }))
  const session = {
    id: sessionId, session_id: sessionId, title: 'S1 M0 synthetic receipt',
    created_at: 1, updated_at: 4, status: 'idle', preferences: {}, active_turns: [], messages,
  }
  const legacySession = {
    ...session, id: legacySessionId, session_id: legacySessionId, title: 'S1 M0 legacy-only',
    messages: messages.slice(2).map((message, index) => ({
      ...message, id: index + 1, session_id: legacySessionId, parent_message_id: index === 0 ? null : index,
    })),
  }
  await context.route('**/api/**', async route => {
    const request = route.request()
    const url = new URL(request.url())
    intercepted.push({ method: request.method(), path: url.pathname })
    if (request.method() !== 'GET') return route.fallback()
    if (url.pathname === '/api/auth/status') {
      return route.fulfill({ json: { enabled: true, authenticated: true, role: 'admin', is_admin: true, user_id: 's1-m0-fixture' } })
    }
    if (url.pathname === '/api/sessions') {
      return route.fulfill({ json: { sessions: [
        { ...session, messages: undefined, message_count: 4 },
        { ...legacySession, messages: undefined, message_count: 2 },
      ] } })
    }
    if (url.pathname === `/api/sessions/${sessionId}`) return route.fulfill({ json: session })
    if (url.pathname === `/api/sessions/${legacySessionId}`) return route.fulfill({ json: legacySession })
    return route.fallback()
  })
  return intercepted
}

for (const [themeIndex, theme] of ['snow', 'light', 'dark', 'glacier', 'study'].entries()) {
  for (const width of [1440, 390]) {
    const language = width === 390 ? 'zh' : 'en'
    const motion = themeIndex % 2 === 0 ? 'reduce' : 'no-preference'
    test(`M0 receipt ${theme}/${language}/${width}/${motion}`, async ({ browser }, info) => {
      const baseURL = process.env.S1_M0_TEST_URL
      if (!baseURL || !/^http:\/\/127\.0\.0\.1:\d+$/.test(baseURL)) {
        throw new Error('S1_M0_TEST_URL must name the isolated loopback build server')
      }
      const labels = JSON.parse(readFileSync(path.join(process.cwd(), 'locales', language, 'app.json'), 'utf8')) as Record<string, string>
      const t = (key: string) => labels[key] || key
      const context = await browser.newContext({ baseURL, viewport: { width, height: width === 390 ? 844 : 1000 }, reducedMotion: motion })
      try {
        const intercepted = await fixture(context, theme, language, baseURL)
        const page = await context.newPage()
        const errors: string[] = []
        page.on('pageerror', error => errors.push(error.message))
        await page.goto(`/chat/${sessionId}`, { waitUntil: 'domcontentloaded' })
        const rich = page.getByRole('button', { name: /^60\s/ })
        await rich.click()
        const panel = page.getByRole('dialog', { name: t('Token usage and performance') })
        await expect(panel).toBeVisible()
        const requests = panel.getByRole('listitem')
        await expect(requests).toHaveCount(3)
        await expect(requests.nth(0)).toContainText(requestedModel)
        await expect(requests.nth(0)).toContainText('provider-a')
        await expect(requests.nth(0)).toContainText(t('Failed'))
        await expect(requests.nth(0)).toContainText(t('Estimated tokens'))
        await expect(requests.nth(1)).toContainText(requestedModel)
        await expect(requests.nth(1)).toContainText('provider-b')
        await expect(requests.nth(1)).toContainText(t('Completed'))
        await expect(requests.nth(1)).toContainText(t('Reported tokens'))
        await expect(requests.nth(2)).toContainText(t('Interrupted'))
        await expect(requests.nth(2)).toContainText(t('Token measurement not recorded'))
        const geometry = await panel.evaluate(element => {
          const box = element.getBoundingClientRect()
          return { left: box.left, right: box.right, top: box.top, bottom: box.bottom, width: window.innerWidth, height: window.innerHeight, scrollWidth: element.scrollWidth, clientWidth: element.clientWidth }
        })
        expect(geometry.left).toBeGreaterThanOrEqual(0)
        expect(geometry.right).toBeLessThanOrEqual(geometry.width)
        expect(geometry.top).toBeGreaterThanOrEqual(0)
        expect(geometry.bottom).toBeLessThanOrEqual(geometry.height)
        expect(geometry.scrollWidth).toBeLessThanOrEqual(geometry.clientWidth + 1)
        await page.screenshot({ path: info.outputPath('model-receipt.png'), animations: 'disabled' })
        await panel.getByRole('button', { name: t('This session'), exact: true }).click()
        await expect(panel.getByRole('listitem')).toHaveCount(0)
        await expect(panel).not.toContainText(requestedModel)
        await panel.getByRole('button', { name: t('This turn'), exact: true }).click()
        await expect(panel.getByRole('listitem')).toHaveCount(3)
        await panel.getByRole('button', { name: t('Close'), exact: true }).click()
        await expect(panel).toHaveCount(0)
        await expect(rich).toBeFocused()
        const legacy = page.getByRole('button', { name: /^80\s/ })
        await legacy.click()
        await expect(panel.getByText(t('Request details were not recorded for this reply.'), { exact: true })).toBeVisible()
        await expect(panel.getByRole('listitem')).toHaveCount(0)
        await panel.getByRole('button', { name: t('This session'), exact: true }).click()
        await expect(panel.getByText('140', { exact: true })).toBeVisible()
        await page.keyboard.press('Escape')
        await expect(panel).toHaveCount(0)
        await expect(legacy).toBeFocused()
        if (width === 390) await page.getByRole('button', { name: t('Open navigation'), exact: true }).click()
        await page.getByText('S1 M0 legacy-only', { exact: true }).click()
        await expect(page).toHaveURL(`${baseURL}/chat/${legacySessionId}?dt_workspace=`)
        await expect(rich).toHaveCount(0)
        await legacy.click()
        await expect(panel.getByText(t('Request details were not recorded for this reply.'), { exact: true })).toBeVisible()
        await expect(panel.getByRole('listitem')).toHaveCount(0)
        await panel.getByRole('button', { name: t('This session'), exact: true }).click()
        await expect(panel.getByText('80', { exact: true })).toBeVisible()
        await expect(panel.getByText('140', { exact: true })).toHaveCount(0)
        await page.keyboard.press('Escape')
        await expect(legacy).toBeFocused()
        expect(errors).toEqual([])
        await info.attach('fixture-evidence', { body: JSON.stringify({ theme, language, width, motion, geometry, intercepted, pageErrors: errors, auth: 'Production server auth remains enabled with a valid ephemeral cookie for the initial route; browser API auth status is synthetic.', network: 'All API methods intercepted, unknown API denied by fixture, all WebSockets closed; all other traffic restricted to the new loopback build. No real user/model requests.' }, null, 2), contentType: 'application/json' })
      } finally {
        await context.close()
      }
    })
  }
}
