import { sourceModuleInventory } from './fixtures/modules'
import { expect, test, type Page } from '@playwright/test'

const SESSION_ID = 'chat-header-overlap'
const THAI_TITLE = 'ทดสอบการแสดงผลภาษาไทย'
const ENGLISH_TITLE = 'A Long English Chat Title That Must Stay Readable'

function session(title: string) {
  return {
    id: SESSION_ID,
    session_id: SESSION_ID,
    title,
    created_at: 1,
    updated_at: 2,
    status: 'idle',
    preferences: { capability: 'chat', language: 'en' },
    active_turns: [],
    messages: [
      {
        id: 1,
        session_id: SESSION_ID,
        role: 'user',
        content: 'A mocked conversation for the header layout audit.',
        capability: 'chat',
        events: [],
        attachments: [],
        metadata: {},
        created_at: 1,
        parent_message_id: null,
      },
    ],
    leaf_message_id: 1,
    selected_leaf_message_id: 1,
  }
}

async function mockChat(page: Page, title: string, theme: string, language: string, layout: string) {
  const writes: { path: string; method: string; body: unknown }[] = []
  await page.addInitScript(({ theme, language, layout }) => {
    localStorage.setItem('deeptutor-theme', theme)
    localStorage.setItem('deeptutor-language', language)
    localStorage.setItem('deeptutor-response-language', language)
    localStorage.setItem('deeptutor.ui-layout', layout)
  }, { theme, language, layout })
  await page.route('**/api/**', async route => {
    const request = route.request()
    const path = new URL(request.url()).pathname
    const method = request.method()
    const body = method === 'GET' ? undefined : request.postDataJSON()
    if (method !== 'GET') writes.push({ path, method, body })
    const json = (payload: unknown) => route.fulfill({ status: 200, json: payload })

    if (path === '/api/modules') return json(sourceModuleInventory)
    if (path === '/api/auth/status')
      return json({ enabled: false, authenticated: true, is_admin: true })
    if (path === '/api/settings/page-customization') {
      return json({
        chat: {
          hidden_modes: [],
          controls: { skills: true, mcp: true, partners: true, preferences: true, voice: true },
          starters: {},
        },
        learning: { hidden_features: [] },
      })
    }
    if (path === '/api/settings/ui') return json({ theme, language, response_language: language })
    if (path === '/api/settings') {
      return json({
        ui: { theme, language, response_language: language },
        providers: { llm: [] },
        catalog: { version: 1, connections: [], services: {} },
      })
    }
    if (path === `/api/sessions/${SESSION_ID}`) {
      if (method === 'PATCH')
        return json({
          session: {
            ...session(title),
            title: (body as { title?: string } | undefined)?.title ?? title,
          },
        })
      return json(session(title))
    }
    if (path === '/api/sessions')
      return json({ sessions: [{ ...session(title), messages: undefined, message_count: 1 }] })
    if (path === '/api/settings/llm-options') return json({ options: [], active: null })
    if (path === '/api/system/status') return json({ backend: { status: 'online' } })
    if (path === '/api/task-board')
      return json({
        cards: [],
        session_links: [],
        colors: { todo: '#2563eb', doing: '#a16207', done: '#15803d' },
        revision: 0,
      })
    if (path === '/api/workspaces' || path.includes('workspaces'))
      return json({ workspaces: [], active_workspace_id: '' })
    if (path.includes('organization'))
      return json({ workspace_id: '', folder_id: null, tags: [], pinned: false })
    if (path.includes('capabilities')) return json({ capabilities: [] })
    if (path.includes('tools')) return json({ tools: [] })
    if (path.includes('knowledge')) return json({ knowledge_bases: [] })
    if (path.includes('folders')) return json({ folders: [] })
    if (path.includes('tags')) return json({ tags: [] })
    if (path.includes('partners') || path.includes('partner-groups')) return json([])
    if (path.includes('activities')) return json({ activities: [] })
    if (path.includes('learning-index')) return json({ sources: {}, failed: [] })
    if (path.includes('health')) return json({ status: 'ok' })
    if (path.includes('settings')) return json({})
    return route.fulfill({ status: 404, json: {} })
  })
  return writes
}

for (const [theme, layout, language, width, height] of [
  ['glacier', 'classic', 'zh', 1440, 850],
  ['glacier', 'modern', 'zh', 390, 600],
  ['study', 'classic', 'zh', 980, 385],
  ['snow', 'modern', 'en', 1440, 900],
  ['dark', 'classic', 'en', 320, 500],
  ['light', 'modern', 'en', 720, 600],
] as const) {
  test([theme, layout, language, width].join('-'), async ({ page }, info) => {
    await mockChat(page, language === 'zh' ? THAI_TITLE : ENGLISH_TITLE, theme, language, layout)
    await page.setViewportSize({ width, height })
    await page.emulateMedia({ reducedMotion: layout === 'classic' ? 'reduce' : 'no-preference' })
    for (const route of ['/chat', '/chat/' + SESSION_ID]) {
      await page.goto(route, { waitUntil: 'domcontentloaded' })
      const shell = page.locator('.chat-preview-shell')
      const editor = shell.locator('textarea:visible, [contenteditable=true]:visible').first()
      await editor.fill('P(X ≤ 1)')
      await expect(shell.locator('.dt-chat-head, .dt-chat-title')).toHaveCount(0)
      await expect(page.locator('.dt-page-bar')).toHaveCount(0)
      const content = shell.locator(route === '/chat' ? '[data-chat-home=true]' : '[data-chat-scroll-root=true]')
      await expect(content).toBeVisible()
      expect(await content.evaluate(n => Math.abs(n.getBoundingClientRect().top - n.closest('.chat-preview-shell')!.getBoundingClientRect().top))).toBeLessThan(3)
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true)
      const tools = shell.locator('[data-tools-trigger]')
      await tools.click()
      const commands = page.getByRole('menuitem', { name: /Command palette|命令面板|指令面板/i })
      await expect(commands).toBeInViewport()
      await commands.click()
      const palette = page.getByRole('dialog')
      await expect(palette.getByRole('combobox')).toBeFocused()
      await page.keyboard.press('Escape')
      await expect(tools).toBeFocused()
      await tools.press('Control+k')
      await expect(palette).toBeVisible()
      const customize = palette.getByRole('option', { name: /Customize page|自定义页面|自定义此页/i })
      await customize.click()
      await expect(page.getByRole('dialog')).toBeVisible()
      await page.keyboard.press('Escape')
      await expect(page.getByRole('dialog')).toHaveCount(0)
      if (route !== '/chat') await expect(shell.getByRole('heading', { name: language === 'zh' ? THAI_TITLE : ENGLISH_TITLE })).toHaveCount(1)
      await page.screenshot({ path: info.outputPath(route === '/chat' ? 'new.png' : 'conversation.png') })
    }
  })
}
