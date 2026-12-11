import { test, expect } from '@playwright/test'
import { mockUiRuntime } from './fixtures/ui-runtime'
import { sourceModuleInventory } from './fixtures/modules'

test.beforeEach(async ({ context }) => {
  await mockUiRuntime(context)
})

test.beforeEach(async ({ page }) => {
  await page.route(url => url.pathname === "/api/modules", route => route.fulfill({ json: sourceModuleInventory }));
});

// Minimal compliance and UX checks without external deps (axe-core)
// Focus on semantic landmarks, headings, alt text, link names, and basic error messaging.

test.describe('Compliance :: Accessibility & Semantics', () => {
  test('home page exposes main landmark and H1', async ({ page }) => {
    await page.goto('/', { waitUntil: 'domcontentloaded' })
    await page.waitForSelector('main', { timeout: 5000 })
    const main = page.locator('main')
    await expect(main, 'Missing <main> landmark').toBeVisible()

    const h1 = page.locator('h1').first()
    await expect(h1, 'Missing top-level <h1>').toBeVisible()
  })

  test('images provide alt text', async ({ page }) => {
    await page.goto('/', { waitUntil: 'domcontentloaded' })
    const missingAltCount = await page.$$eval(
      'img',
      imgs =>
        imgs.filter(img => {
          const alt = img.getAttribute('alt')
          return !alt || alt.trim().length === 0
        }).length
    )
    expect(missingAltCount, `Found ${missingAltCount} <img> without alt`).toBe(0)
  })

  test('links have accessible names (text/aria-label/title)', async ({ page }) => {
    await page.goto('/', { waitUntil: 'domcontentloaded' })
    const namelessLinks = await page.$$eval(
      'a',
      anchors =>
        anchors.filter(a => {
          const text = (a.textContent || '').trim()
          const aria = (a.getAttribute('aria-label') || '').trim()
          const title = (a.getAttribute('title') || '').trim()
          const imageName = Array.from(a.querySelectorAll('img')).some(
            image => (image.getAttribute('alt') || '').trim().length > 0
          )
          return text.length === 0 && aria.length === 0 && title.length === 0 && !imageName
        }).length
    )
    expect(namelessLinks, `Found ${namelessLinks} <a> without accessible name`).toBe(0)
  })

  test('viewport meta present for responsive UX', async ({ page }) => {
    await page.goto('/', { waitUntil: 'domcontentloaded' })
    const hasViewport = await page.$('meta[name="viewport"]')
    expect(!!hasViewport, 'Missing viewport meta tag').toBe(true)
  })
})

test.describe('Compliance :: Error Handling & UX Signals', () => {
  test('api failure stays distinct from empty data and recovers through Retry', async ({
    page,
  }) => {
    let fail = true
    let requests = 0
    await page.addInitScript(() => localStorage.setItem('deeptutor-language', 'en'))
    await page.route('**/api/notebooks*', route => {
      requests += 1
      return route.fulfill({
        status: fail ? 500 : 200,
        contentType: 'application/json',
        body: JSON.stringify(fail ? { detail: 'Simulated Backend Failure' } : { notebooks: [] }),
      })
    })
    await page.goto('/notebooks?tab=notebooks', { waitUntil: 'domcontentloaded' })
    const error = page.getByRole('alert').filter({ hasText: 'Could not load your notebooks' })
    await expect(error).toBeVisible()
    await expect(page.locator('[data-test="notebooks-empty"]')).toHaveCount(0)
    const retry = error.getByRole('button', { name: 'Retry', exact: true })
    await expect(retry).toBeEnabled()
    fail = false
    const previousRequests = requests
    await retry.focus()
    await page.keyboard.press('Enter')
    await expect.poll(() => requests).toBeGreaterThan(previousRequests)
    await expect(error).toHaveCount(0)
    await expect(page.locator('[data-test="notebooks-empty"]')).toBeVisible()
  })
})
