import { expect, test } from '@playwright/test'
import { readdir, readFile } from 'node:fs/promises'
import path from 'node:path'
import { mockUiRuntime } from './fixtures/ui-runtime'

test.beforeAll(async () => {
  const directory = path.join(process.cwd(), process.env.DEEPTUTOR_NEXT_DIST_DIR || '.next', 'static/chunks')
  const engineFiles: string[] = []
  for (const file of await readdir(directory, { recursive: true })) {
    if (file.endsWith('.js') && (await readFile(path.join(directory, file), 'utf8')).includes('Missing plugin? gsap.registerPlugin()')) {
      engineFiles.push(file)
    }
  }
  expect(engineFiles, 'The production build must be free of the GSAP engine').toEqual([])
})

const points = ['Distance', 'Velocity'].map((name, i) => ({
  id: name, name, status: 'new', type: 'concept', mastery_source: '', mastery: 0,
  override_note: '', topic_source_ids: [], prerequisite_ids: i ? ['Distance'] : [],
}))
const topic = {
  path_id: 'mechanics', name: 'Mechanics', path_revision: 1,
  metadata: { description: '', goal: 'Understand motion', status: 'active', emoji: '', map_seed: 1 },
  map: { name: 'Mechanics', counts: { total: 2, new: 2, learning: 0, mastered: 0 }, due_reviews: 0, complete: false,
    modules: [{ id: 'module', name: 'Motion', objective: '', order: 0, mastered: 0, total: 2, knowledge_points: points }] },
  next: { action: 'explain', knowledge_point_id: 'Distance', knowledge_point_name: 'Distance', reason: '' },
  sources: [], sessions: [], reviews: [], session_count: 0, created_at: 1, updated_at: 1,
}

for (const domain of ['mastery', 'math lab'] as const) {
  for (const reduced of [false, true]) {
    test(`${domain} plays a native teaching timeline from the keyboard, reduced motion ${reduced}`, async ({ page, context }) => {
      await mockUiRuntime(context)
      await context.routeWebSocket(/\/ws(?:\/|\?|$)/, socket => socket.close())
      await page.emulateMedia({ reducedMotion: reduced ? 'reduce' : 'no-preference' })
      if (domain === 'mastery') {
        await page.route(/\/api\/mastery-paths\/topics\/mechanics(?:\?|$)/, route => route.fulfill({ json: topic }))
        await page.goto('/learning/mastery/mechanics')
        await page.getByRole('button', { name: /Velocity/ }).first().click()
      } else {
        await page.goto('/learning/lab')
      }
      const start = page.getByRole('button', { name: domain === 'mastery' ? 'Trace prerequisites' : 'Sweep a', exact: true })
      await expect(start).toBeVisible()
      await start.focus()
      const target = domain === 'mastery' ? page.locator('[data-prerequisite-edge]').first() : page.locator('svg:has([data-mathlab-plot-clip])').first()
      expect(await target.evaluate(el => el.getAnimations().length)).toBe(0)
      // At the window's bubbling listener React has handled the keyboard click.
      await target.evaluate(el => {
        window.addEventListener('click', () => {
          el.setAttribute('data-test-active-animations', String(el.getAnimations().length))
        }, { once: true })
      })
      await start.press('Enter')
      await expect(target).toHaveAttribute('data-test-active-animations', reduced ? '0' : '1')
      if (domain === 'mastery') {
        await expect(page.getByRole('list', { name: 'Prerequisites' }).locator('svg path').first()).toHaveAttribute('stroke-width', '2')
      } else {
        await expect(page.getByRole('slider', { name: 'a', exact: true })).toHaveValue('2')
      }
      expect(await target.evaluate(el => el.getAnimations().length)).toBe(0)
    })
  }
}
