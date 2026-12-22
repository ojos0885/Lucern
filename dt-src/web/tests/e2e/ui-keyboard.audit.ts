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
    const close = dialog.getByRole('button', { name: 'Close', exact: true })
    await expect(dialog.getByRole('listbox')).toHaveAttribute('tabindex', '-1')
    const toolbar = dialog.getByRole('toolbar')
    const filters = toolbar.getByRole('button')
    await expect(filters).toHaveCount(6)
    await page.keyboard.press('Tab')
    await expect(filters.first()).toBeFocused()
    await page.keyboard.press('ArrowLeft')
    await expect(filters.last()).toBeFocused()
    await page.keyboard.press('ArrowRight')
    await expect(filters.first()).toBeFocused()
    await page.keyboard.press('End')
    await expect(filters.last()).toBeFocused()
    await page.keyboard.press('Home')
    await expect(filters.first()).toBeFocused()
    await page.keyboard.press('ArrowRight')
    const courses = toolbar.getByTestId('palette-filter-courses')
    await expect(courses).toBeFocused()
    await expect(courses).toHaveAttribute('aria-pressed', 'false')
    await page.keyboard.press('Enter')
    await expect(search).toBeFocused()
    await expect(courses).toHaveAttribute('aria-pressed', 'true')
    await page.keyboard.press('Tab')
    await expect(courses).toBeFocused()
    await page.keyboard.press('Tab')
    await expect(close).toBeFocused()
    await page.keyboard.press('Tab')
    await expect(search).toBeFocused()
    await page.keyboard.press('Shift+Tab')
    await expect(close).toBeFocused()
    await page.keyboard.press('Shift+Tab')
    await expect(courses).toBeFocused()
    await page.keyboard.press('Space')
    await expect(search).toBeFocused()
    await expect(filters.first()).toHaveAttribute('aria-pressed', 'true')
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
    // No filter toolbar is shown for a matched search. Keep the two-stop loop.
    await expect(dialog.getByRole('toolbar')).toHaveCount(0)
    await page.keyboard.press('Tab')
    await expect(dialog.getByRole('button', { name: 'Close', exact: true })).toBeFocused()
    await page.keyboard.press('Tab')
    await expect(search).toBeFocused()
    const results = await options.count()
    for (let index = 0; index < results && await settings.getAttribute('aria-selected') !== 'true'; index += 1) {
      await search.press('ArrowDown')
    }
    await expect(settings).toHaveAttribute('aria-selected', 'true')
    await search.press('Enter')
    await expect(page).toHaveURL(/\/settings(?:\/|$)/)
  })
}
