import { expect, test } from '@playwright/test'
import fsPath from 'node:path'
import { mkdir } from 'node:fs/promises'
import { mockUiRuntime } from './fixtures/ui-runtime'

const surfaces = [
  ['Chat', '/chat'],
  ['Reading', '/learning/reading'],
  ['Mastery', '/learning/mastery'],
  ['Settings', '/settings/appearance'],
  ['Knowledge', '/knowledge-bases'],
  ['Co-Writer', '/co-writer'],
] as const

const themes = ['light', 'dark'] as const
const languages = ['en', 'zh'] as const
const viewports = [
  ['mobile', { width: 390, height: 844 }],
  // A 1440 px desktop at 200% browser zoom exposes roughly 720 CSS pixels.
  ['desktop-200pct', { width: 720, height: 500 }],
  ['laptop', { width: 1280, height: 800 }],
  ['desktop', { width: 1440, height: 1000 }],
] as const

for (const theme of themes) {
  for (const language of languages) {
    for (const [viewportName, viewport] of viewports) {
      for (const environment of ['standard', 'reduced', 'contrast', 'touch'] as const) {
        const reducedMotion = environment === 'reduced' ? 'reduce' : 'no-preference'
        test(`${theme}/${language}/${viewportName}/${environment} keeps all primary surfaces usable`, async ({
          browser, baseURL,
        }, testInfo) => {
          const context = await browser.newContext({
            baseURL, viewport, reducedMotion,
            forcedColors: environment === 'contrast' ? 'active' : 'none',
            hasTouch: environment === 'touch',
          })
          await mockUiRuntime(context, { theme, language })
          await context.addInitScript(
            ({ selectedTheme, selectedLanguage }) => {
              localStorage.setItem('deeptutor-theme', selectedTheme)
              localStorage.setItem('deeptutor-language', selectedLanguage)
            },
            { selectedTheme: theme, selectedLanguage: language }
          )
          const page = await context.newPage()
          if (environment === 'reduced') {
            const session = await context.newCDPSession(page)
            await session.send('Emulation.setEmulatedMedia', { features: [
              {name:'prefers-reduced-motion', value:'reduce'},
              {name:'prefers-reduced-transparency', value:'reduce'},
            ] })
          }
          const pageErrors: string[] = []
          page.on('pageerror', error => pageErrors.push(error.message))

          for (const [surface, path] of surfaces) {
            await test.step(surface, async () => {
              const response = await page.goto(path, {
                waitUntil: 'domcontentloaded',
              })
              expect(response?.ok(), `${surface} page must compile and load`).toBe(true)
              // Development tooling is not part of the product's keyboard order.
              await page.addStyleTag({ content: 'nextjs-portal { display: none !important; }' })
              await expect(page.locator('body')).toBeVisible()
              if (surface === 'Settings') {
                await expect(page.locator('[data-settings-page="appearance"]')).toBeVisible()
              } else {
                await expect(page.locator('h1').first()).toBeVisible()
              }
              await page.waitForTimeout(250)
              expect(
                pageErrors,
                `${surface} must render without uncaught application errors`
              ).toEqual([])

              await expect(page.locator('html')).toHaveAttribute('data-theme', theme)

              const environmentSample = await page.evaluate(() => {
                const rgba = (color: string) => {
                  const pixels = document.createElement('canvas').getContext('2d')!
                  pixels.fillStyle = color; pixels.fillRect(0, 0, 1, 1)
                  return Array.from(pixels.getImageData(0, 0, 1, 1).data)
                }
                const lum = (rgb: number[]) => rgb.slice(0, 3).map(value => value / 255)
                  .map(v => v <= 0.04045 ? v/12.92 : ((v + 0.055) / 1.055) ** 2.4)
                  .reduce((sum, v, i) => sum + v * [0.2126, 0.7152, 0.0722][i], 0)
                const body = getComputedStyle(document.body)
                const values = [lum(rgba(body.color)), lum(rgba(body.backgroundColor))].sort((a,b)=>b-a)
                const controls = [...document.querySelectorAll<HTMLElement>('button[data-liquid-control], button[role="combobox"]')]
                  .filter(el => el.getClientRects().length > 0 && !el.closest('[inert]')).slice(0, 8)
                return {
                  contrast: (values[0]+0.05)/(values[1]+0.05),
                  forced: matchMedia('(forced-colors: active)').matches,
                  reduced: matchMedia('(prefers-reduced-transparency: reduce)').matches,
                  touch: navigator.maxTouchPoints,
                  targets: controls.map(el => Math.min(el.offsetWidth, el.offsetHeight)),
                }
              })
              expect(environmentSample.contrast).toBeGreaterThanOrEqual(4.5)
              if (environment === 'contrast') {
                expect(environmentSample.forced).toBe(true)
                const button = page.locator('button[data-liquid-control]:visible:enabled, button[role="combobox"]:visible:enabled').first()
                if (await button.count()) {
                  await page.keyboard.press('Tab')
                  await button.focus()
                  const outline = await button.evaluate(element => {
                    const style = getComputedStyle(element)
                    return { visible: element.matches(':focus-visible'), width: parseFloat(style.outlineWidth), style: style.outlineStyle }
                  })
                  expect(outline.visible).toBe(true)
                  expect(outline.width).toBeGreaterThanOrEqual(2)
                  expect(outline.style).toBe('solid')
                }
              }
              if (environment === 'reduced') expect(environmentSample.reduced).toBe(true)
              if (environment === 'touch') {
                expect(environmentSample.touch).toBeGreaterThan(0)
                for (const size of environmentSample.targets) expect(size).toBeGreaterThanOrEqual(44)
              }

              const layout = await page.evaluate(() => ({
                viewport: window.innerWidth,
                documentWidth: document.documentElement.scrollWidth,
                populatedPasswords: Array.from(
                  document.querySelectorAll<HTMLInputElement>('input[type="password"]')
                ).filter(input => input.value.length > 0).length,
                text: document.body.innerText,
              }))
              expect(
                layout.documentWidth,
                `${surface} overflows at ${theme}/${language}/${viewportName}`
              ).toBeLessThanOrEqual(layout.viewport + 1)
              expect(layout.populatedPasswords).toBe(0)
              expect(layout.text).not.toMatch(
                /\bsk-[A-Za-z0-9_-]{20,}\b|\bBearer\s+[A-Za-z0-9._-]{20,}/
              )

              const focusables = page.locator(
                'a[href], button:not([disabled]), input:not([disabled]), textarea:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])'
              )
              const focusableCount = await focusables.evaluateAll(elements => {
                const visible = elements.filter(
                  (element): element is HTMLElement =>
                    element instanceof HTMLElement &&
                    !element.closest('[inert]') &&
                    element.getClientRects().length > 0 &&
                    getComputedStyle(element).visibility !== 'hidden'
                )
                visible[0]?.focus()
                return visible.length
              })
              for (let step = 0; step < Math.min(6, focusableCount); step += 1) {
                if (step > 0) await page.keyboard.press('Tab')
                const focused = page.locator(':focus')
                await expect(focused).toBeVisible()
                await expect(focused).toBeInViewport()
                expect(await focused.evaluate(element => element.tagName)).not.toBe('BODY')
              }
              // Representative screenshots are attached for human comparison;
              // these are review artifacts, not self-approved visual baselines.
              if (language === 'en' && (viewportName === 'mobile' || viewportName === 'desktop')) {
                const output = process.env.UI_UPGRADE_SCREENSHOTS
                if (output) {
                  await mkdir(output, { recursive: true })
                  await page.screenshot({
                    path: fsPath.join(
                      output,
                      `${theme}-${surface}-${viewportName}-${environment}.png`
                    ),
                  })
                }
                await testInfo.attach(`${surface}-${viewportName}-${environment}`, {
                  body: await page.screenshot({ fullPage: false }),
                  contentType: 'image/png',
                })
              }
            })
          }

          await context.close()
        })
      }
    }
  }
}
