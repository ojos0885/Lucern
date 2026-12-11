import { expect, test } from '@playwright/test'
import { readFileSync } from 'node:fs'
import path from 'node:path'
import { mockUiRuntime } from './fixtures/ui-runtime'

for (const width of [1440, 390]) {
  test(`partial quiz survives failed/cancelled reload glacier ${width}`, async ({ browser }, info) => {
    const baseURL = process.env.S1_M0_TEST_URL
    if (!baseURL || !/^http:\/\/127\.0\.0\.1:\d+$/.test(baseURL)) throw new Error('Use the isolated loopback build only')
    const cookie = process.env.DEEPTUTOR_ACCEPTANCE_COOKIE
    if (!cookie) throw new Error('An ephemeral authenticated cookie is required')
    const language = width === 390 ? 'zh' : 'en'
    const dictionary = JSON.parse(readFileSync(path.join(process.cwd(), 'locales', language, 'app.json'), 'utf8'))
    const t = (key: string) => dictionary[key] ?? key
    const context = await browser.newContext({ viewport: { width, height: 900 }, reducedMotion: 'reduce' })
    try {
      await context.addCookies(cookie.split(';').map(part => {
        const [name, ...value] = part.trim().split('=')
        return { name, value: value.join('='), url: baseURL, httpOnly: true, sameSite: 'Lax' as const }
      }))
      await context.route('**/*', route => new URL(route.request().url()).origin === baseURL ? route.continue() : route.abort('blockedbyclient'))
      await mockUiRuntime(context, { theme: 'glacier', language })
      await context.routeWebSocket('**/ws*', socket => socket.close())
      let outcome = 'failed'
      const sessionId = 's1-partial-quiz'
      const cards = [1, 2, 3].map(index => ({ question_id: `q_${index}`, question: `Accepted synthetic question ${index}`, question_type: 'choice', options: { A: 'Synthetic A', B: 'Synthetic B' }, correct_answer: 'A', explanation: 'Synthetic fixture only.' }))
      await context.route('**/api/**', async route => {
        const url = new URL(route.request().url())
        if (route.request().method() !== 'GET') return route.fallback()
        if (url.pathname === '/api/auth/status') return route.fulfill({ json: { enabled: true, authenticated: true, role: 'admin', is_admin: true, user_id: 'partial-quiz-fixture' } })
        const events = [
          ...cards.slice(0, 2).map((qa_pair, index) => ({ type: 'content', content: '', timestamp: index + 1, turn_id: 'partial-turn', metadata: { call_kind: 'quiz_question_emitted', question_index: index, qa_pair } })),
          ...(outcome === 'completed' ? [] : [{ type: 'error', content: 'The third question was not accepted.', turn_id: 'partial-turn', metadata: { turn_terminal: true, status: outcome } }]),
          { type: 'result', content: '', turn_id: 'partial-turn', metadata: { summary: { success: outcome === 'completed', requested: 3, completed: outcome === 'completed' ? 3 : 2, failed: outcome === 'completed' ? 0 : 1, results: outcome === 'completed' ? cards.map(qa_pair => ({ qa_pair })) : [] } } },
          { type: 'done', content: '', timestamp: 5, turn_id: 'partial-turn', metadata: { status: outcome } },
        ]
        const messages = [
          { id: 1, role: 'user', content: 'Synthetic partial quiz request', events: [], parent_message_id: null },
          { id: 2, role: 'assistant', content: outcome === 'completed' ? 'All three synthetic questions are ready.' : 'The third question was not accepted; the first two remain available.', events, parent_message_id: 1 },
        ].map(message => ({ ...message, session_id: sessionId, capability: 'deep_question', attachments: [], metadata: {}, created_at: message.id }))
        const session = { id: sessionId, session_id: sessionId, title: 'Partial quiz fixture', status: outcome, preferences: {}, active_turns: [], created_at: 1, updated_at: 5, messages }
        if (url.pathname === '/api/sessions') return route.fulfill({ json: { sessions: [{ ...session, messages: undefined, message_count: 2 }] } })
        if (url.pathname === `/api/sessions/${sessionId}`) return route.fulfill({ json: session })
        return route.fallback()
      })
      const page = await context.newPage()
      const errors: string[] = []
      page.on('pageerror', error => errors.push(error.message))
      await page.goto(`${baseURL}/chat/${sessionId}?dt_workspace=`, { waitUntil: 'domcontentloaded' })
      const quiz = page.locator('[data-chat-grow="quiz"]')
      const assertPartial = async (label: string) => {
        await expect(page.locator('span[role="status"][aria-live="polite"][aria-atomic="true"]')).toHaveText(t(label))
        await expect(page.getByText(t(label), { exact: true }).locator('xpath=self::*[not(@role="status")]')).toBeVisible()
        await expect(page.getByText(t('Lucern responded.'), { exact: true })).toHaveCount(0)
        await expect(quiz).toHaveCount(1)
        await expect(quiz.getByText('0/2', { exact: true })).toBeVisible()
        await expect(quiz.getByText('Accepted synthetic question 1', { exact: true })).toBeVisible()
        await quiz.getByRole('button', { name: t('Next'), exact: true }).click()
        await expect(quiz.getByText('Accepted synthetic question 2', { exact: true })).toBeVisible()
      }
      await assertPartial('Generation failed')
      await page.screenshot({ path: info.outputPath('partial-failed.png'), fullPage: false })
      await page.reload({ waitUntil: 'domcontentloaded' })
      await assertPartial('Generation failed')
      outcome = 'cancelled'
      await page.reload({ waitUntil: 'domcontentloaded' })
      await assertPartial('Cancelled')
      outcome = 'completed'
      await page.reload({ waitUntil: 'domcontentloaded' })
      await expect(page.locator('span[role="status"][aria-live="polite"][aria-atomic="true"]')).toHaveText(t('Lucern responded.'))
      await expect(page.getByText(t('Lucern responded.'), { exact: true }).locator('xpath=self::*[not(@role="status")]')).toBeVisible()
      await expect(page.getByText(t('Generation failed'), { exact: true })).toHaveCount(0)
      await expect(quiz).toHaveCount(1)
      await expect(quiz.getByText('0/3', { exact: true })).toBeVisible()
      await quiz.getByRole('button', { name: t('Next'), exact: true }).click()
      await quiz.getByRole('button', { name: t('Next'), exact: true }).click()
      await expect(quiz.getByText('Accepted synthetic question 3', { exact: true })).toBeVisible()
      expect(errors).toEqual([])
      await info.attach('partial-quiz-evidence', { body: JSON.stringify({ width, language, theme: 'glacier', states: ['failed', 'failed after reload', 'cancelled after reload', 'completed with three canonical cards'], source: 'Synthetic API fixture; no real textbook, model or learner data', answer_submissions: 0, pageErrors: errors }), contentType: 'application/json' })
    } finally { await context.close() }
  })
}
