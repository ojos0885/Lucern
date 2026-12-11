import { mkdir, writeFile } from 'node:fs/promises'
import { expect, test, type Locator } from '@playwright/test'
import { mockUiRuntime } from './fixtures/ui-runtime'

async function reachable(control: Locator) {
  await control.scrollIntoViewIfNeeded()
  await expect.poll(() => control.evaluate(node => { const r = node.getBoundingClientRect(); return node.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2)) })).toBe(true)
}
for (const theme of ['glacier', 'study', 'light', 'dark', 'snow']) for (const language of ['zh', 'en']) for (const width of [390, 1280, 1440]) for (const motion of ['reduce', 'no-preference'] as const) {
  test(`${theme}-${language}-${width}-${motion}: stable startup, resources and history`, async ({ page, context }) => {
    const root = process.env.R59_FIXTURE_DIR!, zh = language === 'zh'
    const label = (cn: string, en: string) => zh ? cn : en
    await page.setViewportSize({ width, height: width === 390 ? 844 : 1000 })
    await page.emulateMedia({ reducedMotion: motion })
    await mockUiRuntime(context, { theme, language })
    let studyRequests = 0, reviewRequests = 0, resumeRequests = 0
    let releaseResume!: () => void
    const resumeGate = new Promise<void>(resolve => { releaseResume = resolve })
    const material = { material_id: 'probability', title: label('概率统计 · 连续型随机变量与正态分布', 'Probability · continuous random variables and the normal distribution'), status: 'ready' }
    const workspaces = [{ workspace_id: 'retained', title: label('保留的教材', 'Retained textbook'), created_at: 1700000000, updated_at: 1700000000, last_studied_at: 0, tabs: [{ material }], active_material_id: material.material_id }, { workspace_id: 'studied', title: label('已保存的学习', 'Saved study'), created_at: 1700000000, updated_at: 1700000000, last_studied_at: 1700000100, tabs: [{ material }], active_material_id: material.material_id }]
    await context.route('**/api/dashboard/learning-index*', route => route.fulfill({json: {sources: {books: [], mastery: [], practice: [], watching: [], reading: workspaces}, failed: []}}))
    await context.route('**/api/dashboard/continue-learning*', async route => {
      resumeRequests++; await resumeGate
      await route.fulfill({json: {resume: {material: {...material, page: 58, total_pages: 424}, workspace_id: 'studied', saved_at: 1700000100}, session: null}})
    })
    await context.route('**/api/reading/studies*', async route => { studyRequests++; await route.fulfill({json: {studies: [], unavailable_workspaces: []}}) })
    await context.route('**/api/question-notebook/practice/today*', async route => { reviewRequests++; await route.fulfill({status: 503, json: {detail: 'Synthetic outage'}}) })
    const errors: string[] = []; page.on('pageerror', error => errors.push(error.message))
    await page.goto('/chat')
    const home = page.locator('.dt-learning-start')
    await expect(home.getByRole('heading', {name: label('从教材开始学习', 'Start with a book')})).toBeVisible()
    const before = await home.boundingBox(); releaseResume()
    await expect(home).toContainText(label('第 58 / 424 页', 'Page 58 of 424'))
    const after = await home.boundingBox()
    expect(Math.abs(after!.height - before!.height)).toBeLessThanOrEqual(1)
    const textbook = home.getByRole('link', {name: label('选择教材', 'Choose a textbook'), exact: true})
    await reachable(textbook)
    await mkdir(root + '/captures', {recursive: true})
    await page.screenshot({path: `${root}/captures/${theme}-${language}-${width}-${motion}-home.png`, animations: 'disabled'})
    await page.goto('/learning')
    const libraryButton = page.getByRole('button', {name: label('教材与资料', 'Textbooks and materials'), exact: true})
    await expect(libraryButton).toHaveAttribute('aria-pressed', 'true')
    const region = page.locator('section[aria-labelledby="learning-recent"]')
    await expect(region.getByRole('link')).toHaveCount(2)
    await expect(region.locator('time')).toHaveCount(0)
    const search = page.getByRole('textbox', {name: label('搜索学习项目', 'Search your learning'), exact: true})
    // Measure the theme placeholder against its composed opaque field ancestor.
    const contrast = await search.evaluate(node => {
      const canvas = document.createElement('canvas'), ctx = canvas.getContext('2d')!
      const rgba = (color: string) => { ctx.clearRect(0, 0, 1, 1); ctx.fillStyle = color; ctx.fillRect(0, 0, 1, 1); return Array.from(ctx.getImageData(0, 0, 1, 1).data) }
      const text = rgba(getComputedStyle(node, '::placeholder').color)
      const layers: number[][] = []
      for (let current: Element | null = node; current; current = current.parentElement) {
        const style = getComputedStyle(current), color = rgba(style.backgroundColor)
        layers.push(color)
        if (color[3] === 255) break
      }
      let bg = [255, 255, 255]
      for (const color of layers.reverse()) bg = bg.map((value, i) => color[i] * color[3] / 255 + value * (1 - color[3] / 255))
      const luminance = (rgb: number[]) => rgb.slice(0, 3).map(value => { const c = value / 255; return c <= .04045 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4 }).reduce((sum, v, i) => sum + v * [.2126, .7152, .0722][i], 0)
      const ink = luminance(text), paper = luminance(bg)
      return { ratio: (Math.max(ink, paper) + .05) / (Math.min(ink, paper) + .05), text, bg }
    })
    expect(contrast.ratio).toBeGreaterThanOrEqual(4.5)
    expect(studyRequests).toBe(0); expect(reviewRequests).toBe(0)
    const sprint = page.getByRole('link', {name: label('期末冲刺', 'Exam sprint'), exact: true}).last()
    await reachable(sprint)
    await page.screenshot({path: `${root}/captures/${theme}-${language}-${width}-${motion}-library.png`, animations: 'disabled'})
    const history = page.getByRole('button', {name: label('学习历史', 'Learning history'), exact: true})
    await reachable(history); await history.click()
    await expect(region.getByRole('link')).toHaveCount(1)
    await expect(region).toContainText(label('已保存的学习', 'Saved study'))
    await expect(region.locator('time')).toHaveCount(1)
    const chapterSummary = page.locator('summary').filter({hasText: label('章节学习', 'Chapter learning')})
    await reachable(chapterSummary); await chapterSummary.click()
    await expect(page.getByText(label('还没有保存的章节任务。', 'No saved chapter task yet.'), {exact: true})).toBeVisible()
    const reviewSummary = page.locator('summary').filter({hasText: label('今天要复习的', "Today's review")})
    await reachable(reviewSummary); await reviewSummary.click()
    const panel = page.getByRole('region', {name: label('今天要复习的', "Today's review"), exact: true})
    await expect(panel.getByRole('alert')).toBeVisible()
    const retry = panel.getByRole('button', {name: label('重试', 'Retry'), exact: true})
    await reachable(retry); await retry.click()
    await expect.poll(() => reviewRequests).toBe(2)
    expect(studyRequests).toBe(1)
    await page.screenshot({path: `${root}/captures/${theme}-${language}-${width}-${motion}-history.png`, animations: 'disabled'})
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true)
    expect(errors).toEqual([])
    await writeFile(`${root}/captures/${theme}-${language}-${width}-${motion}.json`, JSON.stringify({resumeRequests, studyRequests, reviewRequests, home_height_before: before!.height, home_height_after: after!.height, placeholder_contrast: contrast, errors}))
  })
}
