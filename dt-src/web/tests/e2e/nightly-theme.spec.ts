import { test, expect } from '@playwright/test'
import { mockUiRuntime } from './fixtures/ui-runtime'

const theme = process.env.LUCERN_VISUAL_THEME === 'dark' ? 'dark' : 'light'
for (const width of [390, 1440]) {
  test('chat theme at ' + width, async ({ page, context }, info) => {
    await page.setViewportSize({ width, height: 900 })
    await mockUiRuntime(context, { theme })
    await page.goto('/chat', { waitUntil: 'domcontentloaded' })
    const composer = page.locator('textarea').first()
    await expect(composer).toBeVisible()
    await expect.poll(() => page.locator('html').evaluate(el => el.classList.contains('dark'))).toBe(theme === 'dark')
    const layout = await page.evaluate(() => ({
      width: document.documentElement.scrollWidth,
      foreground: getComputedStyle(document.body).color,
      background: getComputedStyle(document.body).backgroundColor,
    }))
    expect(layout.width).toBeLessThanOrEqual(width + 1)
    expect(layout.foreground).not.toEqual(layout.background)
    await composer.focus()
    await expect(composer).toBeFocused()
    await info.attach(theme + '-' + width, {
      body: await page.screenshot({ animations: 'disabled', caret: 'hide' }), contentType: 'image/png',
    })
  })
}
