import { mkdir } from 'node:fs/promises';
import { expect, test, type Locator } from '@playwright/test';
import { mockUiRuntime } from './fixtures/ui-runtime';

async function reachable(control: Locator) {
  await control.scrollIntoViewIfNeeded();
  await expect.poll(() => control.evaluate(node => { const r = node.getBoundingClientRect(); return node.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2)); })).toBe(true);
}
for (const theme of ['glacier', 'study', 'light', 'dark', 'snow']) for (const language of ['zh', 'en']) for (const width of [390, 1440]) for (const motion of ['reduce', 'no-preference'] as const) {
  test(`${theme}-${language}-${width}-${motion}: save, compare, restore and export`, async ({ page, context }, info) => {
    const root = process.env.R57_FIXTURE_DIR!; const zh = language === 'zh';
    const label = (cn: string, en: string) => zh ? cn : en;
    await page.setViewportSize({ width, height: width === 390 ? 844 : 1000 });
    await page.emulateMedia({ reducedMotion: motion });
    await mockUiRuntime(context, { theme, language });
    const source = (id: string, title: string) => ({ material_id: id, title, filename: 'fixture.pdf', unit: 'page', unit_count: 10, revision: 1, render_mode: 'pdf', has_raw_view: true, created_at: 1, annotation_count: 0 });
    const books = [source('source-a', label('概率统计 · 合成资料 A', 'Probability · synthetic source A')), source('source-b', label('统计复习 · 合成资料 B', 'Statistics · synthetic source B'))];
    const sources = books.map(book => ({ ...book, locator: 1, text: '设 P(B)>0。条件概率 P(A|B)=P(A∩B)/P(B)。', text_sha256: 'fixture' }));
    const output = { id: 'output-a', revision: 1, kind: 'note', title: label('条件概率：先确认分母非零', 'Conditional probability: check the denominator'), body: '设 $P(B)>0$。\n\n$$P(A\\mid B)=\\frac{P(A\\cap B)}{P(B)}$$\n\n| 条件 / Condition | 检查 / Check |\n|---|---|\n| $P(B)>0$ | 分母非零 / Nonzero denominator |', prompt: '', sources, updated_at: 1 };
    let rows: typeof output[] = []; let job: Record<string, any> | null = null; let modelRequests = 0;
    const version1 = { ...output };
    await context.route('**/api/reading/**', async route => {
      const path = new URL(route.request().url()).pathname; const method = route.request().method();
      const json = (value: unknown) => route.fulfill({ json: value });
      if (path === '/api/reading/materials') return json(books);
      if (path === '/api/reading/outcomes' && method === 'GET') return json(rows);
      if (path === '/api/reading/outcomes' && method === 'POST') { const data = route.request().postDataJSON(); const saved = { ...output, ...data, sources }; rows = [saved]; return json(saved); }
      if (path.endsWith('/comparisons') && method === 'GET') return json(job ? [job] : []);
      if (path.endsWith('/comparisons') && method === 'POST') { modelRequests++; const data = route.request().postDataJSON(); job = { ...data, id: 'job-a', sources, state: 'queued' }; return json(job); }
      if (path.endsWith('/comparisons/job-a')) { job = { ...job, state: 'completed', result: { points: [{ aspect: label('使用条件', 'Conditions'), a: { explanation: '需要 $P(B)>0$，才能使用条件概率公式。', quote: sources[0].text }, b: { explanation: '同样要求 $P(B)>0$。', quote: sources[1].text } }], gaps: label('所选页没有给出独立性的判断条件，不据此推断全书内容。', 'The selected pages do not establish independence; no conclusion about the whole book follows.') } }; return json(job); }
      if (path.endsWith('/versions')) return json([{ revision: 2, title: output.title }, { revision: 1, title: version1.title }]);
      if (path.endsWith('/restore/1')) { const copy = { ...version1, id: 'restored-a' }; rows = [copy, ...rows]; return json(copy); }
      if (path.endsWith('/export')) return route.fulfill({ contentType: 'text/markdown; charset=utf-8', body: '# 条件概率\n\n$P(B)>0$\n\n来源：第 1 页，版本 1。', headers: { 'Content-Disposition': 'attachment; filename="output.md"' } });
      if (method === 'PUT') { const data = route.request().postDataJSON(); const updated = { ...rows[0], ...data, revision: 2 }; rows = [updated]; return json(updated); }
      if (path.includes('/outcomes/')) return json(rows.find(row => path.endsWith(row.id)) ?? output);
      return json([]);
    });
    const errors: string[] = []; page.on('pageerror', e => errors.push(e.message));
    await page.goto('/learning/outcomes');
    await expect(page.getByLabel(label('标题', 'Title'), { exact: true })).toBeVisible();
    await page.getByLabel(label('标题', 'Title'), { exact: true }).fill(output.title);
    await page.getByLabel(label('已复核的讲解（支持 Markdown 与公式）', 'Reviewed explanation (Markdown and math supported)')).fill(output.body);
    const save = page.getByRole('button', { name: label('保存学习成果', 'Save learning output'), exact: true });
    await expect(save).toBeDisabled(); await page.getByRole('checkbox').check(); await reachable(save); await save.click();
    await expect(page.locator('[data-learning-output] .katex').first()).toBeVisible();
    expect(modelRequests).toBe(0);
    await page.getByRole('button', { name: label('编辑内容', 'Edit content'), exact: true }).click();
    await page.getByLabel(label('已复核的讲解（支持 Markdown 与公式）', 'Reviewed explanation (Markdown and math supported)')).fill(output.body + '\n\n这是经过再次复核的记录。');
    await save.click();
    await page.getByRole('button', { name: label('编辑历史', 'Edit history'), exact: true }).click();
    const restore = page.getByRole('button', { name: label('恢复为副本', 'Restore as a copy'), exact: true }).last();
    await reachable(restore); await restore.click();
    await expect(page.getByText(label('已恢复为副本，原记录保持不变。', 'Restored as a copy. The original is unchanged.'), { exact: true })).toBeVisible();
    const download = page.waitForEvent('download'); await page.getByRole('button', { name: label('下载 Markdown', 'Download Markdown'), exact: true }).click(); await (await download).saveAs(info.outputPath('output.md'));
    await mkdir(root + '/named-layouts', { recursive: true });
    await page.locator('[data-learning-output]').scrollIntoViewIfNeeded();
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
    await page.screenshot({ path: `${root}/named-layouts/${theme}-${language}-${width}-${motion}-output.png`, animations: 'disabled' });
    if (theme === 'glacier' && zh && width === 1440 && motion === 'reduce') {
      await page.emulateMedia({ media: 'print' }); await page.pdf({ path: root + '/synthetic-output.pdf', printBackground: true, preferCSSPageSize: true }); await page.emulateMedia({ media: 'screen' });
    }
    await page.getByRole('button', { name: label('比较资料', 'Compare sources'), exact: true }).click();
    await page.getByLabel(label('要比较的概念或问题', 'Concept or question to compare')).fill(label('条件概率的适用条件', 'Conditions for conditional probability'));
    const selects = page.getByRole('combobox', { name: label('教材或资料', 'Material'), exact: true });
    await selects.nth(0).selectOption('source-a'); await selects.nth(1).selectOption('source-b');
    const generate = page.getByRole('button', { name: label('生成比较', 'Generate comparison'), exact: true }); await reachable(generate); await generate.click();
    const confirm = page.getByRole('button', { name: label('确认并保存比较', 'Confirm and save comparison'), exact: true });
    await expect(confirm).toBeVisible(); await expect(confirm).toBeDisabled(); expect(modelRequests).toBe(1);
    await page.getByRole('checkbox').check(); await reachable(confirm);
    await page.screenshot({ path: `${root}/named-layouts/${theme}-${language}-${width}-${motion}-comparison.png`, animations: 'disabled' });
    await confirm.click(); expect(modelRequests).toBe(1);
    expect(errors).toEqual([]);
  });
}
