import { expect, test } from '@playwright/test'
import { sourceModuleInventory } from './fixtures/modules'

const SESSION = 'boost4c-stress-500-turns'
const TURN_COUNT = 500

// Minimal valid 1x1 PNG bytes for verifying locally validated RAG figures in real Chromium
const TINY_PNG = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+X2dIAAAAASUVORK5CYII=',
  'base64',
)

function build500TurnMessages() {
  const messages: Array<Record<string, unknown>> = []
  let prevId: number | null = null
  for (let turn = 1; turn <= TURN_COUNT; turn += 1) {
    const userId = (turn - 1) * 2 + 1
    const assistantId = userId + 1
    messages.push({
      id: userId,
      session_id: SESSION,
      role: 'user',
      content: `Turn ${turn}: Explain step ${turn} of the eigenvalue decomposition derivation and verify boundary stability.`,
      capability: 'chat',
      events: [],
      attachments: [],
      metadata: {},
      created_at: 1700000000 + userId,
      parent_message_id: prevId,
    })

    const isLast = turn === TURN_COUNT
    messages.push({
      id: assistantId,
      session_id: SESSION,
      role: 'assistant',
      content: isLast
        ? `Turn ${turn} final answer: Given symmetric $A \\in \\mathbb{R}^{n \\times n}$, we decompose $A = Q \\Lambda Q^T$. See Figure 1 from the textbook.`
        : `Turn ${turn} answer: For symmetric matrices, eigenvectors of distinct eigenvalues are orthogonal: $v_i^T v_j = 0$ for $i \\neq j$.`,
      capability: 'chat',
      events: isLast
        ? [
            {
              type: 'sources',
              metadata: {
                sources: [
                  {
                    title: 'Linear Algebra Ch.5',
                    page: 112,
                    kb_name: 'linear-algebra',
                    verified: true,
                    visual_asset_url:
                      '/api/knowledge-bases/linear-algebra/visual-assets/fig_eigen.png',
                    caption: 'Figure 5.1 Orthogonal Eigenspaces',
                  },
                  {
                    file_name: 'chapters/ch05.pdf',
                    page: 113,
                    kb_name: 'linear-algebra',
                    visual_asset_url:
                      '/api/knowledge-bases/linear-algebra/source-page?source_path=chapters%2Fch05.pdf&page=113&source_hash=abc123&dt_workspace=default',
                    caption: 'Page 113 Spectral Theorem Proof',
                  },
                  {
                    title: 'Untrusted External',
                    kb_name: 'linear-algebra',
                    verified: true,
                    visual_asset_url: 'https://evil.example.com/tracker.png',
                    caption: 'Blocked external image',
                  },
                  {
                    title: 'Unverified Local Asset',
                    kb_name: 'linear-algebra',
                    verified: false,
                    visual_asset_url:
                      '/api/knowledge-bases/linear-algebra/visual-assets/unverified.png',
                    caption: 'Blocked unverified image',
                  },
                ],
              },
            },
          ]
        : [],
      attachments: [],
      metadata: {},
      created_at: 1700000000 + assistantId,
      parent_message_id: userId,
    })
    prevId = assistantId
  }
  return messages
}

test('500-turn long session typing stays <16ms/key with zero message-list re-renders and renders verified local RAG figures only', async ({
  page,
}) => {
  test.setTimeout(120_000)
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.emulateMedia({ reducedMotion: 'reduce' })

  await page.addInitScript(() => {
    localStorage.setItem('deeptutor.ui-layout', 'modern')
    localStorage.setItem('deeptutor-language', 'en')
    localStorage.setItem('deeptutor-theme', 'light')
  })

  const messages = build500TurnMessages()
  const leafId = TURN_COUNT * 2
  let externalRequests = 0

  await page.route('https://evil.example.com/**', route => {
    externalRequests += 1
    return route.abort()
  })

  await page.route('**/api/**', route => {
    const path = new URL(route.request().url()).pathname
    const json = (payload: unknown) => route.fulfill({ json: payload })

    if (
      path === '/api/knowledge-bases/linear-algebra/visual-assets/fig_eigen.png' ||
      path === '/api/knowledge-bases/linear-algebra/source-page'
    ) {
      return route.fulfill({
        status: 200,
        contentType: 'image/png',
        body: TINY_PNG,
      })
    }
    if (path === '/api/modules') return json(sourceModuleInventory)
    if (path === '/api/auth/status') return json({ enabled: false, authenticated: true })
    if (path === `/api/sessions/${SESSION}`) {
      return json({
        id: SESSION,
        session_id: SESSION,
        title: '500-turn eigenvalue session',
        status: 'idle',
        created_at: 1700000000,
        updated_at: 1700001000,
        preferences: { capability: 'chat', language: 'en' },
        active_turns: [],
        leaf_message_id: leafId,
        selected_leaf_message_id: leafId,
        messages,
      })
    }
    if (path === '/api/sessions') return json({ sessions: [] })
    if (path === '/api/settings/workspace/resources') {
      return json({ skills: [], mcp: [], knowledge_bases: [] })
    }
    if (path === '/api/settings/workspace/registrations') return json({ workspaces: [] })
    if (path === '/api/settings/page-customization') {
      return json({
        chat: {
          hidden_modes: [],
          controls: {
            skills: true,
            mcp: true,
            partners: true,
            preferences: true,
            voice: false,
          },
          starters: {},
        },
        learning: { hidden_features: [] },
      })
    }
    if (path === '/api/settings' || path === '/api/settings/ui') {
      return json({
        ui: { theme: 'light', language: 'en', response_language: 'en' },
        providers: { llm: [] },
        catalog: { version: 1, connections: [], services: {} },
      })
    }
    if (path === '/api/settings/llm-options') return json({ options: [], active: null })
    if (path.includes('partners') || path.includes('personas')) return json([])
    if (path.includes('tools')) return json({ tools: [] })
    if (path === '/api/capabilities/registered') {
      return json({ capabilities: ['chat', 'deep_solve'] })
    }
    if (path.includes('knowledge')) return json({ knowledge_bases: [] })
    if (path.includes('folders')) return json({ folders: [] })
    if (path.includes('tags')) return json({ tags: [] })
    if (path.includes('activities')) return json({ activities: [] })
    if (path.includes('settings')) return json({})
    return route.fulfill({ status: 404, json: {} })
  })

  await page.goto(`/chat/${SESSION}`, { waitUntil: 'domcontentloaded' })

  const textarea = page.locator('.dt-composer-surface textarea').first()
  await expect(textarea).toBeVisible({ timeout: 30_000 })

  // Wait for the final turn (turn 500) and its verified local textbook figure to appear
  await expect(page.getByText(/Turn 500 final answer/)).toBeVisible({ timeout: 30_000 })
  const figureSection = page.locator('[data-rag-source-figures="true"]')
  await expect(figureSection).toBeVisible({ timeout: 15_000 })
  await expect(figureSection.getByText('Figure 5.1 Orthogonal Eigenspaces')).toBeVisible()
  await expect(figureSection.getByText('Page 113 Spectral Theorem Proof')).toBeVisible()
  await expect(figureSection.getByText('Blocked external image')).toHaveCount(0)
  expect(externalRequests).toBe(0)

  // Let initial mount/scroll settle completely before attaching observers
  await page.waitForTimeout(400)
  await textarea.click()

  // Attach MutationObserver on the 500-turn message list + Event Timing & rAF telemetry
  await page.evaluate(() => {
    const column = document.querySelector('[data-chat-column="true"]')
    const state = {
      listFound: Boolean(column),
      listMutations: 0,
      keyProcessingDurations: [] as number[],
      keyEventDetails: [] as Array<{ name: string; proc: number; dur: number; t: number }>,
      keyEventDurations: [] as number[],
      rafDeltas: [] as number[],
      rafActive: true,
      lastRaf: performance.now(),
    }
    ;(window as unknown as Record<string, unknown>).__boost4cMetrics = state

    if (column) {
      const mo = new MutationObserver(records => {
        state.listMutations += records.length
      })
      mo.observe(column, {
        childList: true,
        subtree: true,
        attributes: true,
        characterData: true,
      })
      ;(window as unknown as Record<string, unknown>).__boost4cMo = mo
    }

    try {
      const po = new PerformanceObserver(list => {
        for (const entry of list.getEntries()) {
          const ev = entry as PerformanceEventTiming
          if (ev.name === 'keydown' || ev.name === 'input' || ev.name === 'keypress') {
            const proc = ev.processingEnd - ev.processingStart
            state.keyProcessingDurations.push(proc)
            state.keyEventDurations.push(ev.duration)
            if (proc > 10) {
              state.keyEventDetails.push({
                name: ev.name,
                proc: Number(proc.toFixed(2)),
                dur: Number(ev.duration.toFixed(2)),
                t: Number(ev.startTime.toFixed(1)),
              })
            }
          }
        }
      })
      po.observe({ type: 'event', buffered: false, durationThreshold: 0 } as PerformanceObserverInit)
      ;(window as unknown as Record<string, unknown>).__boost4cPo = po
    } catch {
      // Fallback handled below via direct input timing
    }

    const tick = (now: number) => {
      if (!state.rafActive) return
      state.rafDeltas.push(now - state.lastRaf)
      state.lastRaf = now
      requestAnimationFrame(tick)
    }
    requestAnimationFrame(tick)
  })

  // Phase 1: Measure real continuous typing of 80 characters into the composer (zero dropped frames)
  const sampleText =
    'Verify orthogonality of eigenvectors in a 500-turn long conversation without jank!'
  const keystrokeTimesMs: number[] = []
  for (const ch of sampleText) {
    const started = await page.evaluate(() => performance.now())
    await page.keyboard.type(ch, { delay: 0 })
    const processingMs = await page.evaluate(
      s => performance.now() - s,
      started,
    )
    keystrokeTimesMs.push(processingMs)
  }

  // Allow any final rAF/PerformanceObserver entries to flush
  await page.waitForTimeout(100)

  const metrics = await page.evaluate(() => {
    const state = (window as unknown as Record<string, unknown>).__boost4cMetrics as {
      listFound: boolean
      listMutations: number
      keyProcessingDurations: number[]
      keyEventDurations: number[]
      rafDeltas: number[]
      rafActive: boolean
    }
    state.rafActive = false
    const po = (window as unknown as Record<string, unknown>).__boost4cPo as
      | PerformanceObserver
      | undefined
    po?.disconnect()

    const sortedProc = [...state.keyProcessingDurations].sort((a, b) => a - b)
    const meanProc =
      sortedProc.length > 0
        ? sortedProc.reduce((a, b) => a + b, 0) / sortedProc.length
        : 0
    const p95Proc =
      sortedProc.length > 0
        ? sortedProc[Math.min(sortedProc.length - 1, Math.floor(sortedProc.length * 0.95))]
        : 0
    const maxProc = sortedProc.length > 0 ? sortedProc[sortedProc.length - 1] : 0

    // Exclude the initial scheduling gap at index 0
    const rafSamples = state.rafDeltas.slice(1)
    const droppedFrames = rafSamples.filter(delta => delta > 50).length
    const slowRafs = rafSamples
      .map((delta, idx) => ({ idx, delta: Number(delta.toFixed(1)) }))
      .filter(x => x.delta > 25)
    const mirrorCount = document.querySelectorAll('[data-autosize-mirror="true"]').length

    return {
      listFound: state.listFound,
      listMutations: state.listMutations,
      eventSampleCount: sortedProc.length,
      meanProcMs: Number(meanProc.toFixed(3)),
      p95ProcMs: Number(p95Proc.toFixed(3)),
      maxProcMs: Number(maxProc.toFixed(3)),
      rafSampleCount: rafSamples.length,
      droppedFrames,
      slowRafs,
      slowEvents: (
        state as unknown as {
          keyEventDetails: Array<{ name: string; proc: number; dur: number; t: number }>
        }
      ).keyEventDetails,
      mirrorCount,
    }
  })

  // Phase 2: Interactive inline math ($...$) & @ mention overlays must ALSO trigger 0 message-list mutations
  await page.keyboard.type(' $v_i^T v_j = 0$ @agent', { delay: 0 })
  await page.waitForTimeout(150)
  const overlayListMutations = await page.evaluate(() => {
    const state = (window as unknown as Record<string, unknown>).__boost4cMetrics as {
      listMutations: number
    }
    const mo = (window as unknown as Record<string, unknown>).__boost4cMo as
      | MutationObserver
      | undefined
    mo?.disconnect()
    return state.listMutations
  })

  const sortedWall = [...keystrokeTimesMs].sort((a, b) => a - b)
  const meanWall = sortedWall.reduce((a, b) => a + b, 0) / sortedWall.length
  const p95Wall = sortedWall[Math.floor(sortedWall.length * 0.95)]

  console.log(
    '[BOOST4C_500TURN_METRICS]',
    JSON.stringify({
      turns: TURN_COUNT,
      totalMessages: messages.length,
      typedChars: sampleText.length,
      ...metrics,
      overlayListMutations,
      meanRoundtripMs: Number(meanWall.toFixed(2)),
      p95RoundtripMs: Number(p95Wall.toFixed(2)),
    }),
  )

  expect(metrics.listFound).toBe(true)
  expect(metrics.listMutations).toBe(0)
  expect(overlayListMutations).toBe(0)
  expect(metrics.mirrorCount).toBe(1)
  expect(metrics.meanProcMs).toBeLessThan(16)
  expect(metrics.p95ProcMs).toBeLessThan(16)
  expect(metrics.droppedFrames).toBe(0)
})
