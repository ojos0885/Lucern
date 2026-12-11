import { expect, test } from '@playwright/test'
import { prepareIframeHtml } from '../../lib/iframe-html'

test('a sandboxed visualization renders local formula glyphs without a frame network request', async ({ page }) => {
  await page.route('**/qa-math-host', route => route.fulfill({
    contentType: 'text/html', body: '<iframe title="formula" sandbox="allow-scripts"></iframe>',
  }))
  await page.goto('/qa-math-host')
  const localHead = await page.evaluate(async () => {
    const result = await fetch('/katex/iframe-head.html')
    if (!result.ok) throw new Error('Missing local KaTeX bundle')
    return result.text()
  })
  const frameRequests: string[] = []
  page.on('request', request => {
    if (request.frame().parentFrame() && /^https?:/.test(request.url())) frameRequests.push(request.url())
  })
  const markup = prepareIframeHtml(
    '<html><head><script src="/older/katex.min.js"></script></head><body><p>$x^2$</p></body></html>',
    undefined, localHead
  )
  await page.locator('iframe').evaluate((frame, html) => frame.setAttribute('srcdoc', html), markup)
  const result = page.frameLocator('iframe').locator('.katex')
  await expect(result).toBeVisible()
  await expect(result.locator('math')).toHaveCount(1)
  const glyphs = await result.evaluate(async () => {
    const faces = await document.fonts.load('16px KaTeX_Main')
    return faces.map(face => face.status)
  })
  expect(glyphs.length).toBeGreaterThan(0)
  expect(glyphs.every(status => status === 'loaded')).toBe(true)
  expect(frameRequests).toEqual([])
  await expect(page.locator('iframe')).toHaveAttribute('sandbox', 'allow-scripts')
})
