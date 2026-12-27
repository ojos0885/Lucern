import { readFile, mkdir } from 'node:fs/promises';
import { expect, test, type Locator } from '@playwright/test';
import { mockUiRuntime } from './fixtures/ui-runtime';

const mid = 'a'.repeat(16); const ws = 'r56-reading'; const session = 'r56-session';
const original = '设 P(B)>0。\n条件概率 P(A|B)=P(A)/P(B)。\n此页为合成界面验收材料。';
const corrected = '设 P(B)>0。\n条件概率 P(A|B)=P(AB)/P(B)。\n此页为合成界面验收材料。';
async function reachable(control: Locator) {
  await control.scrollIntoViewIfNeeded();
  await expect.poll(() => control.evaluate(node => { const r = node.getBoundingClientRect(); return node.contains(document.elementFromPoint(r.x + r.width/2, r.y + r.height/2)); })).toBe(true);
}
async function settledImage(panel: Locator) {
  const img = panel.locator('img');
  await expect(img).toBeVisible();
  await expect.poll(() => img.evaluate((node: HTMLImageElement) => node.complete && node.naturalWidth > 0)).toBe(true);
  await img.evaluate(async (node: HTMLImageElement) => {
    await node.decode();
    await new Promise<void>(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve())));
  });
}
for (const theme of ['glacier', 'study', 'light', 'dark', 'snow']) {
  for (const language of ['zh', 'en']) for (const width of [390, 1440]) for (const motion of ['reduce', 'no-preference'] as const) {
    test(`${theme}-${language}-${width}-${motion}: correct, review, confirm and return`, async ({ page, context }, info) => {
      const root = process.env.R56_FIXTURE_DIR!;
      const [pdf, png] = await Promise.all([readFile(root + '/synthetic.pdf'), readFile(root + '/synthetic.png')]);
      await page.setViewportSize({ width, height: width === 390 ? 740 : 960 });
      await page.emulateMedia({ reducedMotion: motion });
      await mockUiRuntime(context, { theme, language });
      await context.addInitScript(() => sessionStorage.setItem('dt:reader-target', JSON.stringify({ page: 1, compare: true, ts: Date.now() })));
      let revision = 1; let task: Record<string, unknown> | null = null; let mutations = 0;
      const material = () => ({ material_id: mid, content_id: mid, filename: 'synthetic.pdf', title: language === 'zh' ? '概率统计 · 合成界面验收' : 'Probability · synthetic UI fixture', unit: 'page', unit_count: 2,
        mime: 'application/pdf', render_mode: 'pdf', has_raw_view: true, byte_size: pdf.length, char_count: original.length, created_at: 1,
        revision, annotation_count: 0, outline: [], outline_text: '', unit_refs: [], source_kind: 'file', status: 'ready', size_bytes: pdf.length, collections: [] });
      await context.route('**/api/reading/**', async route => {
        const path = new URL(route.request().url()).pathname;
        const json = (value: unknown) => route.fulfill({ json: value });
        if (path === '/api/reading/extensions' || path.endsWith('/annotations')) return json([]);
        if (path === '/api/reading/materials') return json([material()]);
        if (path === `/api/reading/materials/${mid}`) return json(material());
        if (path.endsWith('/render')) return route.fulfill({ contentType: 'application/pdf', body: pdf });
        if (path.includes('/page-image/')) return route.fulfill({ contentType: 'image/png', body: png });
        if (path.includes('/page-repair-context/')) return json({ revision, text: revision === 1 ? original : corrected, view: { rotation: 0, crop: [0, 0, 1, 1] }, revisions: revision > 1 ? [1] : [], tasks: task ? [task] : [] });
        if (path.endsWith('/page-repairs') && route.request().method() === 'POST') {
          const plan = route.request().postDataJSON(); mutations++;
          task = { ...plan, id: 'b'.repeat(32), material_id: mid, state: 'ready', before_text: original, view: { rotation: plan.rotation, crop: plan.crop }, index: { scope: 'reading_and_index', reused_vectors: 800, embedded_nodes: 1 } };
          return json(task);
        }
        if (path.endsWith('/apply')) { mutations++; revision = 2; task = { ...task, state: 'applied', applied_revision: 2 }; return json(task); }
        if (path.includes('/page-repairs/')) return json(task);
        if (path.includes('/units/')) return json({ locator: 1, unit: 'page', text: revision === 1 ? original : corrected });
        if (path === `/api/reading/workspaces/${ws}`) return json({ workspace: { workspace_id: ws, title: 'Reading', active_material_id: mid, created_at: 1, updated_at: 2,
          tabs: [{ material: material(), tab_order: 0, pinned: false, opened: true, added_at: 1 }] }, sessions: [] });
        if (path.endsWith('/sessions')) return json({ sessions: [] });
        return json({});
      });
      await context.route(`**/api/sessions/${session}*`, route => route.fulfill({ json: { id: session, session_id: session, title: 'Synthetic reading', created_at: 1, updated_at: 2, status: 'idle', preferences: { capability: 'immersive_reading' }, active_turns: [], messages: [] } }));
      const errors: string[] = []; page.on('pageerror', error => errors.push(error.message));
      await page.goto(`/learning/reading/${ws}/sessions/${session}`);
      const panel = page.locator('[data-page-correction="true"]');
      await expect(panel).toBeVisible();
      await expect(panel.locator('img')).toBeVisible();
      await expect(panel.locator('textarea')).toHaveValue(original);
      await mkdir(root + '/named-layouts', { recursive: true });
      await settledImage(panel);
      await page.screenshot({ path: `${root}/named-layouts/${theme}-${language}-${width}-${motion}-initial.png`, animations: 'disabled' });
      await panel.locator('textarea').fill(corrected);
      const prepare = panel.getByRole('button', { name: language === 'zh' ? '准备修正' : 'Prepare correction', exact: true });
      await reachable(prepare); await prepare.click();
      const confirm = panel.getByRole('button', { name: language === 'zh' ? '确认并生效' : 'Confirm and apply', exact: true });
      await expect(confirm).toBeEnabled(); expect(mutations).toBe(1);
      await reachable(confirm);
      expect(await panel.evaluate(node => node.scrollWidth <= node.clientWidth + 1)).toBe(true);
      const body = panel.locator('textarea'); await reachable(body);
      await settledImage(panel);
      await page.screenshot({ path: info.outputPath('review.png'), animations: 'disabled' });
      await page.screenshot({ path: `${root}/named-layouts/${theme}-${language}-${width}-${motion}-review.png`, animations: 'disabled' });
      await reachable(confirm); await confirm.click();
      await expect(panel).toContainText(language === 'zh' ? '修正已生效' : 'Correction applied');
      expect(mutations).toBe(2);
      const history = panel.getByText(language === 'zh' ? '历史文本版本' : 'Earlier text versions', { exact: true });
      await reachable(history); await history.click();
      const select = panel.locator('select').last(); await reachable(select); await select.selectOption('1');
      await settledImage(panel);
      await page.screenshot({ path: info.outputPath('history.png'), animations: 'disabled' });
      await panel.getByRole('button', { name: language === 'zh' ? '关闭' : 'Close', exact: true }).click();
      await expect(panel).toHaveCount(0);
      expect(errors).toEqual([]);
    });
  }
}
