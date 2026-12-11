import { test, expect } from '@playwright/test'
import { mkdir } from 'node:fs/promises'
import path from 'node:path'
import { mockUiRuntime } from './fixtures/ui-runtime'

for (const width of [390, 1440]) {
  test(`command palette keyboard contract at ${width}px`, async ({ page, context }) => {
    await page.setViewportSize({ width, height: 900 })
    await mockUiRuntime(context)
    await page.goto('/chat', { waitUntil: 'domcontentloaded' })
    await page.addStyleTag({ content: 'nextjs-portal { display: none !important; }' })
    const composer = page.locator('textarea').first()
    await expect(composer).toBeVisible()
    await composer.focus()
    await page.keyboard.press('Control+k')
    const dialog = page.getByRole('dialog', { name: 'Search or jump to…', exact: true })
    const search = dialog.getByRole('combobox')
    await expect(search).toBeFocused()
    await page.keyboard.press('Tab')
    await expect(dialog.getByRole('button', { name: 'Close', exact: true })).toBeFocused()
    await page.keyboard.press('Tab')
    await expect(search).toBeFocused()
    await page.keyboard.press('Shift+Tab')
    await expect(dialog.getByRole('button', { name: 'Close', exact: true })).toBeFocused()
    await search.focus()
    const options = dialog.getByRole('option')
    for (let index = 1; index < (await options.count()); index += 1) await search.press('ArrowDown')
    const last = options.last()
    await expect(last).toHaveAttribute('aria-selected', 'true')
    await expect(last).toBeInViewport()
    await expect(search).toHaveAttribute(
      'aria-activedescendant',
      (await last.getAttribute('id')) ?? ''
    )
    const output = process.env.UI_UPGRADE_SCREENSHOTS
    if (output) {
      await mkdir(output, { recursive: true })
      await page.screenshot({ path: path.join(output, `command-palette-${width}.png`) })
    }
    await search.press('Escape')
    await expect(dialog).toHaveCount(0)
    await expect(composer).toBeFocused()
    await page.keyboard.press('Control+k')
    await search.fill('Settings')
    const settings = dialog.getByRole('option', { name: 'Settings', exact: true })
    await expect(settings).toBeVisible()
    const results = await options.count()
    for (let index = 0; index < results && await settings.getAttribute('aria-selected') !== 'true'; index += 1) {
      await search.press('ArrowDown')
    }
    await expect(settings).toHaveAttribute('aria-selected', 'true')
    await search.press('Enter')
    await expect(page).toHaveURL(/\/settings(?:\/|$)/)
  })
}
