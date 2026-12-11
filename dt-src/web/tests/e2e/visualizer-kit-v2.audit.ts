import { expect, test } from '@playwright/test'
import { prepareIframeHtml, readHostIframeTheme } from '../../lib/iframe-html'

const SAMPLE_KIT_HTML = `<!doctype html>
<html lang="zh-CN" data-register="paper">
<head><title>Slope &amp; Stepper Demo</title></head>
<body>
  <main>
    <header><h1>导数几何意义：$0 &lt; t &lt; T$</h1></header>
    <p>关注 <span class="ve-ref" data-ref="slope">斜率 $k$</span> 在各步的变化，参见 <a href="#fig-1"></a>。</p>
    <figure id="fig-1" class="ve-steps" data-start="1">
      <div class="frame">
        <svg class="ve-svg" viewBox="0 0 640 240" xmlns="http://www.w3.org/2000/svg">
          <g data-s="0" class="ve-n">
            <rect class="sh" x="40" y="60" width="120" height="48" rx="8"/>
            <text x="100" y="84">起点 $A$</text>
          </g>
          <path data-s="2" class="ve-e" pathLength="1" d="M160 84H360"/>
          <path id="aux-dashed" data-s="2" stroke-dasharray="6 4" stroke="var(--text-dim)" fill="none" d="M160 120H360"/>
          <circle class="ve-tok" data-s="2" r="5" style="offset-path:path('M160 84H360')"/>
          <line data-s="1 2" data-ref="slope" x1="160" y1="84" x2="360" y2="44" stroke="var(--accent)" stroke-width="2"/>
          <g class="ve-vals">
            <text class="t" data-s="2" x="480" y="48">k = 2.0</text>
            <text class="t" data-s="1" x="480" y="48">k = 1.0</text>
          </g>
          <g class="ve-dim">
            <path class="ext" d="M160 150V176M360 150V176"/>
            <path class="ln" d="M160 166H360"/>
            <text x="260" y="158">Δx = 2</text>
          </g>
        </svg>
      </div>
      <ol class="ve-cap">
        <li>第一步：初始割线</li>
        <li>第二步：逼近切线</li>
      </ol>
      <figcaption><span class="fig-n"></span><span class="ve-ref" data-ref="slope">切线斜率</span> 随步进收敛。</figcaption>
    </figure>
    <button type="button" id="ask-btn" onclick="window.sendPrompt('explain slope convergence')">追问详情</button>
  </main>
</body>
</html>`

const SPOILER_VALS_HTML = `<!doctype html>
<html lang="en" data-register="instrument">
<body>
  <main>
    <figure class="ve-steps" data-start="1">
      <div class="frame">
        <svg class="ve-svg" viewBox="0 0 400 120" xmlns="http://www.w3.org/2000/svg">
          <g data-s="1" class="ve-n"><rect class="sh" x="20" y="20" width="80" height="40" rx="6"/><text x="60" y="40">Step 1</text></g>
          <g data-s="2" class="ve-n"><rect class="sh" x="140" y="20" width="80" height="40" rx="6"/><text x="180" y="40">Step 2</text></g>
          <g class="ve-vals">
            <text class="t" data-s="2" x="300" y="40">ans=42</text>
          </g>
        </svg>
      </div>
      <ol class="ve-cap"><li>Observe setup</li><li>Reveal answer</li></ol>
    </figure>
  </main>
</body>
</html>`

async function mountHost(page: import('@playwright/test').Page, rawHtml: string, mode: 'light' | 'dark') {
  await page.route('**/qa-viz-kit-host', route => route.fulfill({
    contentType: 'text/html',
    body: `<!doctype html><html><body>
      <iframe id="viz" title="kit" sandbox="allow-scripts" style="width:100%;height:420px;border:0"></iframe>
      <script>
        window.__vizHeights = [];
        window.__vizPrompts = [];
        window.addEventListener('message', function (e) {
          if (e.data && e.data.type === 'dt:visualize-height') window.__vizHeights.push(e.data.height);
          if (e.data && e.data.type === 'dt:visualize-prompt') window.__vizPrompts.push(e.data.text);
        });
      </script>
    </body></html>`,
  }))
  await page.goto('/qa-viz-kit-host')
  const localHead = await page.evaluate(async () => {
    const res = await fetch('/katex/iframe-head.html')
    return res.ok ? res.text() : ''
  })
  const theme = {
    ...readHostIframeTheme(mode),
    mode,
    theme: mode,
  }
  const markup = prepareIframeHtml(rawHtml, theme, localHead)
  await page.locator('#viz').evaluate((el, html) => el.setAttribute('srcdoc', html), markup)
}

for (const viewport of [
  { name: 'desktop', width: 1280, height: 800 },
  { name: 'mobile', width: 390, height: 844 },
] as const) {
  for (const mode of ['light', 'dark'] as const) {
    test(`Kit v2 renders cleanly at ${viewport.name} (${mode}) with zero network requests and zero horizontal overflow`, async ({ page }) => {
      await page.setViewportSize({ width: viewport.width, height: viewport.height })
      const frameRequests: string[] = []
      page.on('request', req => {
        if (req.frame().parentFrame() && /^https?:/.test(req.url())) frameRequests.push(req.url())
      })

      await mountHost(page, SAMPLE_KIT_HTML, mode)
      const frame = page.frameLocator('#viz')
      await expect(frame.locator('html')).toHaveAttribute('data-dt-theme-mode', mode)
      await expect(frame.locator('.ve-steps')).toHaveClass(/lk-ready/)
      await expect(frame.locator('.fig-n')).toHaveText('图 1')
      await expect(frame.locator('a[href="#fig-1"]')).toHaveText('图 1')
      await expect(frame.locator('.katex').first()).toBeVisible()

      // Zero horizontal overflow inside iframe
      const overflow = await frame.locator('html').evaluate(el => el.scrollWidth > window.innerWidth)
      expect(overflow).toBe(false)

      // Patch #7: dashed auxiliary line keeps its stroke-dasharray
      const dash = await frame.locator('#aux-dashed').getAttribute('stroke-dasharray')
      expect(dash).toBe('6 4')

      // Patch #8: data-start="1" starts on step 1
      await expect(frame.locator('.ve-vals text[data-s="1"]')).toHaveClass(/lk-val-active/)
      await expect(frame.locator('.ve-vals text[data-s="2"]')).not.toHaveClass(/lk-val-active/)

      // Patch #6: lock data-ref, then click .ve-player next button -> highlight remains locked
      await frame.locator('.ve-ref[data-ref="slope"]').first().click()
      await expect(frame.locator('svg[data-ref], svg [data-ref="slope"]')).toHaveClass(/is-lit/)
      await frame.locator('.ve-player [data-go="next"]').click()
      await expect(frame.locator('.ve-vals text[data-s="2"]')).toHaveClass(/lk-val-active/)
      await expect(frame.locator('svg [data-ref="slope"]')).toHaveClass(/is-lit/)

      // sendPrompt bridge & height report (cross-frame postMessage arrives asynchronously)
      await frame.locator('#ask-btn').click()
      await expect
        .poll(async () => page.evaluate(() => (window as unknown as { __vizPrompts: string[] }).__vizPrompts))
        .toContain('explain slope convergence')
      await expect
        .poll(async () => page.evaluate(() => (window as unknown as { __vizHeights: number[] }).__vizHeights.length))
        .toBeGreaterThan(0)
      expect(frameRequests).toEqual([])
    })
  }
}

test('Patch #5 hides future .ve-vals on step 1 and reveals on step 2', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 })
  await mountHost(page, SPOILER_VALS_HTML, 'light')
  const frame = page.frameLocator('#viz')
  await expect(frame.locator('.ve-steps')).toHaveClass(/lk-ready/)
  await expect(frame.locator('.ve-vals text[data-s="2"]')).not.toHaveClass(/lk-val-active/)
  await frame.locator('.ve-player [data-go="next"]').click()
  await expect(frame.locator('.ve-vals text[data-s="2"]')).toHaveClass(/lk-val-active/)
})

test('Reduced motion opens at terminal step and hides .ve-tok; keyboard navigation works', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce', forcedColors: 'active' })
  await page.setViewportSize({ width: 1280, height: 800 })
  await mountHost(page, SAMPLE_KIT_HTML, 'light')
  const frame = page.frameLocator('#viz')
  await expect(frame.locator('.ve-steps')).toHaveClass(/is-full/)
  await expect(frame.locator('.ve-tok')).toBeHidden()
  await frame.locator('.ve-player [data-go="prev"]').focus()
  await page.keyboard.press('ArrowLeft')
  await expect(frame.locator('.ve-steps')).not.toHaveClass(/is-full/)
  await expect(frame.locator('.ve-player input[type="range"]')).toHaveValue('1')
})
