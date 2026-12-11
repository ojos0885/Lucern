import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { mkdirSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import path from "node:path";
import { AnnotationActions } from "@/components/reading/AnnotationActions";
import { initI18n } from "@/i18n/init";
import zh from "@/locales/zh/app.json";
import type { AnnotationItem } from "@/lib/reading-api";

const i18n = initI18n("en");
const annotation: AnnotationItem = {
  annotation_id: "a1", locator: 347, kind: "highlight", color: "yellow",
  quote: "按照预期有权收取的金额确认收入", note: "", rects: [], source_anchor: "", author: "user", created_at: 1, updated_at: 1,
};

it("exposes removal, undo and a disabled in-flight action without requiring the annotations sidebar", () => {
  const onRemove = vi.fn();
  const onDismiss = vi.fn();
  const props = {annotation, onRemove, onDismiss, deleting: false, justSaved: false};
  const {rerender} = render(<AnnotationActions {...props} />);
  fireEvent.click(screen.getByRole("button", {name: "Delete annotation"}));
  expect(onRemove).toHaveBeenCalledOnce();
  rerender(<AnnotationActions {...props} justSaved deleting />);
  expect(screen.getByRole("button", {name: "Undo mark"})).toBeDisabled();
  fireEvent.click(screen.getByRole("button", {name: "Dismiss"}));
  expect(onDismiss).toHaveBeenCalledOnce();
});

it("can export rendered action states for offline visual inspection", async () => {
  const destination = process.env.DEEPTUTOR_VISUAL_QA_DIR;
  if (!destination) return;
  const cssRoot = path.resolve(".next-b53-validation/static/css");
  const css = readdirSync(cssRoot).filter(name => name.endsWith(".css")).map(name => readFileSync(path.join(cssRoot, name), "utf8")).join("\n");
  mkdirSync(destination, {recursive: true});
  i18n.addResourceBundle("zh", "app", zh, true, true);
  await i18n.changeLanguage("zh");
  for (const saved of [false, true]) {
    const {container, unmount} = render(<AnnotationActions annotation={annotation} justSaved={saved} deleting={false} onRemove={() => {}} onDismiss={() => {}} />);
    for (const theme of ["dark", "theme-light"]) {
      const html = `<!doctype html><html class="${theme}" lang="zh"><head><meta charset="utf-8"><style>${css}</style></head><body style="margin:0;background:var(--background);color:var(--foreground);font-family:Arial,sans-serif"><main style="margin:24px auto;max-width:740px;border:1px solid var(--border);border-radius:12px;overflow:hidden"><div style="padding:18px;font-size:16px;border-bottom:1px solid var(--border)">概率统计 · 教材阅读</div><div style="height:320px;padding:24px;line-height:2"><p>设 A、B 是两个事件，且 P(A) &gt; 0。</p><p>条件概率：<mark style="background:#f8dc69;color:#28251b">P(B | A) = P(AB) / P(A)</mark></p><p style="color:var(--muted-foreground);font-size:13px">合成标记操作样例</p></div>${container.innerHTML}</main></body></html>`;
      writeFileSync(path.join(destination, `${theme}-${saved ? "undo" : "delete"}.html`), html);
    }
    unmount();
  }
  await i18n.changeLanguage("en");
});
