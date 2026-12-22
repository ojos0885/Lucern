import { expect, test, type Page } from '@playwright/test'
import { sourceModuleInventory } from './fixtures/modules'

const SESSION = 'tray-overlap'

async function openConversation(page: Page, layout = 'modern', theme = 'light', language = 'en', entry = '/chat/' + SESSION) {
  await page.addInitScript(({ layout, theme, language }) => {
    localStorage.setItem('deeptutor.ui-layout', layout)
    localStorage.setItem('deeptutor-language', language)
    localStorage.setItem('deeptutor-theme', theme)
  }, { layout, theme, language })
  await page.route('**/api/**', route => {
    const path = new URL(route.request().url()).pathname
    const json = (payload: unknown) => route.fulfill({ json: payload })
    if (path === '/api/modules') return json(sourceModuleInventory)
    if (path === '/api/auth/status') return json({ enabled: false, authenticated: true })
    if (path === `/api/sessions/${SESSION}`)
      return json({
        id: SESSION,
        session_id: SESSION,
        title: 'Tray layout',
        status: 'idle',
        created_at: 1,
        updated_at: 2,
        preferences: { capability: 'chat', language: 'en' },
        active_turns: [],
        leaf_message_id: 1,
        selected_leaf_message_id: 1,
        messages: [
          {
            id: 1,
            session_id: SESSION,
            role: 'user',
            content: 'Hello',
            capability: 'chat',
            events: [],
            attachments: [],
            metadata: {},
            created_at: 1,
            parent_message_id: null,
          },
        ],
      })
    if (path === '/api/sessions') return json({ sessions: [] })
    if (path === '/api/settings/workspace/resources')
      return json({
        skills: Array.from({ length: 12 }, (_, i) => ({
          id: `skill-${i}`,
          name: `Study skill ${i}`,
          description: 'Study aid',
        })),
        mcp: [],
        knowledge_bases: [],
      })
    if (path === '/api/settings/workspace/registrations') return json({ workspaces: [] })
    if (path === '/api/settings/page-customization')
      return json({
        chat: {
          hidden_modes: [],
          controls: {
            skills: true,
            mcp: true,
            partners: true,
            preferences: true,
            voice: true,
          },
          starters: {},
        },
        learning: { hidden_features: [] },
      })
    if (path === '/api/settings' || path === '/api/settings/ui')
      return json({
        ui: { theme, language, response_language: language },
        providers: { llm: [] },
        catalog: { version: 1, connections: [], services: {} },
      })
    if (path === '/api/settings/llm-options') return json({ options: [], active: null })
    if (path.includes('partners') || path.includes('personas')) return json([])
    if (path.includes('tools')) return json({ tools: [] })
    if (path === '/api/capabilities/registered')
      return json({
        capabilities: [
          'chat',
          'deep_solve',
          'ask_questions',
          'deep_question',
          'deep_research',
          'visualize',
          'video_lesson',
        ],
      })
    if (path.includes('knowledge')) return json({ knowledge_bases: [] })
    if (path.includes('folders')) return json({ folders: [] })
    if (path.includes('tags')) return json({ tags: [] })
    if (path.includes('activities')) return json({ activities: [] })
    if (path.includes('settings')) return json({})
    return route.fulfill({ status: 404, json: {} })
  })
  await page.goto(entry, { waitUntil: 'domcontentloaded' })
}

// A centre click succeeds even when the tray covers the lower third of Send.
// Sample the actual pointer targets above and below the centre of the button.
for (const layout of ['classic', 'modern']) {
  for (const width of [390, 1440]) {
    test(`Send stays reachable when the tray folds • ${layout} • ${width}`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 })
      await page.emulateMedia({ reducedMotion: 'reduce' })
      await openConversation(page, layout, 'dark', 'zh')
      const surface = page.locator('.dt-composer-surface')
      const send = surface.locator('[data-composer-send]')
      const grip = page.locator('.dt-tray-grip')
      await surface.locator('textarea').fill('条件概率怎么理解')
      await expect(send).toBeEnabled()
      for (const [index, expanded] of [true, false, true].entries()) {
        await expect(grip).toHaveAttribute('aria-expanded', String(expanded))
        await expect.poll(() => send.evaluate(button => {
          const box = button.getBoundingClientRect()
          return [0.15, 0.5, 0.85].every(fraction => button.contains(
            document.elementFromPoint(box.x + box.width / 2, box.y + box.height * fraction),
          ))
        })).toBe(true)
        await send.click({ trial: true })
        if (expanded) await expect(surface.locator('textarea')).toHaveValue('条件概率怎么理解')
        if (index < 2) {
          await grip.focus()
          await page.keyboard.press(expanded ? 'ArrowUp' : 'ArrowDown')
        }
      }
    })
  }
}

test('upward tray menus keep their final option reachable above the composer', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await openConversation(page)
  // Older container-query implementations impose layout containment, which
  // creates a stacking context. Exercise it on current CI browsers too.
  await page.locator('.dt-composer-tray').evaluate(tray => {
    ;(tray as HTMLElement).style.contain = 'layout'
  })
  const trigger = page.getByRole('button', { name: 'Study & mode options' })
  await trigger.click()
  const panel = page.getByRole('dialog', { name: 'Study & mode options' })
  await expect(panel.getByText('Teaching style', { exact: true })).toBeVisible()
  await expect(panel.getByTestId('pedagogy-mode-switch').getByRole('button')).toHaveCount(3)
  await expect(trigger).toHaveAttribute('aria-expanded', 'true')
  const composer = page.locator('.dt-composer-surface').first()
  await expect.poll(async () => {
    const [popup, surface] = await Promise.all([panel.boundingBox(), composer.boundingBox()])
    return !!popup && !!surface && popup.y >= 0 && popup.y + popup.height <= surface.y
  }, { message: 'Keep the open study menu above the draft' }).toBe(true)
  const last = panel.getByRole('button').last()
  await last.scrollIntoViewIfNeeded()
  // A visible box alone does not prove it is above the composer: hit testing does.
  await expect(last).toBeInViewport()
  await last.click({ trial: true, timeout: 3000 })
  await page.screenshot({ path: test.info().outputPath('tray-mode.png') })
  await page.keyboard.press('Escape')
  await expect(panel).not.toBeVisible()
  await expect(trigger).toHaveAttribute('aria-expanded', 'false')
  await expect(trigger).toBeFocused()
})

for (const theme of ['light', 'dark']) {
  test('Send keeps its bounds during pointer approach and press • ' + theme, async ({ page }) => {
    await openConversation(page, 'modern', theme, 'zh')
    await expect(page.getByText('Hello', { exact: true }).first()).toBeVisible()
    const send = page.locator('button[data-composer-send]')
    await page.locator('.dt-composer-surface textarea').fill('条件概率怎么理解')
    await expect(send).toBeEnabled()
    await page.evaluate(() => document.fonts.ready)
    // Measure pointer motion after the conversation's own entrance has settled.
    await send.evaluate(async button => {
      let previous = '', stable = 0
      while (stable < 20) {
        await new Promise(requestAnimationFrame)
        const rect = button.getBoundingClientRect()
        const position = [rect.x, rect.y, rect.width, rect.height].join(',')
        stable = position === previous ? stable + 1 : 0
        previous = position
      }
    })
    const box = (await send.boundingBox())!
    const positions = [[-9, 0.5], [2, 0.25], [box.width - 3, 0.7], [box.width / 2, 0.5]]
    for (const [dx, y] of positions) {
      await page.mouse.move(box.x + dx, box.y + box.height * y)
      const frames = await send.evaluate(async button => {
        const results: number[][] = []
        for (let i = 0; i < 16; i++) {
          await new Promise(requestAnimationFrame)
          const r = button.getBoundingClientRect()
          results.push([r.x, r.y, r.width, r.height])
        }
        return results
      })
      for (const frame of frames) expect(frame).toEqual([box.x, box.y, box.width, box.height])
    }
    await page.mouse.down()
    expect(await send.boundingBox()).toEqual(box)
    await page.mouse.move(box.x - 20, box.y)
    await page.mouse.up()
    await send.focus()
    await expect(send).toBeFocused()
  })
}
