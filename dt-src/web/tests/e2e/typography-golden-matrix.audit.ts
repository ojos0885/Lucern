import { readFileSync } from "node:fs";
import { expect, test, type Locator, type Page, type WebSocketRoute } from "@playwright/test";
import { mockUiRuntime } from "./fixtures/ui-runtime";
import { markdownBlocks } from "../../components/common/MemoizedMarkdown";

const sessionId = "typography-golden";
const workspaceId = "typography-workspace";
const materialId = "abcdef0123456789";
const material = {
  material_id: materialId, content_id: materialId, filename: "Probability.md", title: "Probability",
  source_kind: "file", source_url: "", mime: "text/markdown", unit: "section", render_mode: "text",
  revision: 1, unit_count: 20, status: "ready", has_raw_view: false, outline: [], unit_refs: [],
  annotation_count: 0, created_at: 1, updated_at: 1, size_bytes: 500, collections: [],
};
const workspace = {
  workspace_id: workspaceId, title: "Probability", active_material_id: materialId,
  tabs: [{ material, opened: true, pinned: false, tab_order: 0 }], created_at: 1, updated_at: 1,
};

async function openSample(
  page: Page, content: string,
  options: { language?: string; theme?: string; reading?: boolean; onSocket?: (s: WebSocketRoute) => void } = {},
) {
  const { language = "en", theme = "light", reading = false } = options;
  const context = page.context();
  const capability = reading ? "immersive_reading" : "chat";
  const session = {
    id: sessionId, session_id: sessionId, title: "Golden specimen", created_at: 1, updated_at: 2,
    status: "idle", preferences: { capability, language }, active_turns: [],
    leaf_message_id: 2, selected_leaf_message_id: 2,
    messages: [
      { id: 1, role: "user", content: "How does this result follow?", parent_message_id: null,
        metadata: { request_snapshot: { capability, readingMaterialId: materialId, readingMaterialRevision: 1 } } },
      { id: 2, role: "assistant", content, parent_message_id: 1, metadata: {} },
    ].map(m => ({ ...m, capability, session_id: sessionId, events: [], attachments: [], created_at: m.id })),
  };
  // Only documents and static assets are served locally. The fixture owns all model/API traffic.
  const origin = new URL(process.env.WEB_BASE_URL ?? ("http://127.0.0.1:" + (process.env.PLAYWRIGHT_PORT ?? "4173"))).origin;
  await context.route("**/*", route => {
    return new URL(route.request().url()).origin === origin
      ? route.continue() : route.abort("blockedbyclient");
  });
  await mockUiRuntime(context, { theme, language });
  if (options.onSocket) await context.routeWebSocket("**/ws*", options.onSocket);
  await context.route("**/api/**", route => {
    const uri = new URL(route.request().url()).pathname;
    const json = (value: unknown) => route.fulfill({ json: value });
    if (uri === "/api/sessions") return json({ sessions: [{ ...session, messages: undefined }] });
    if (uri === "/api/sessions/" + sessionId) return json(session);
    if (uri === "/api/reading/materials") return json([material]);
    if (uri === "/api/reading/materials/" + materialId) return json(material);
    if (uri === "/api/reading/workspaces/" + workspaceId) return json({ workspace, sessions: [{ session_id: sessionId }] });
    if (uri.endsWith("/" + workspaceId + "/sessions")) return json({ sessions: [{ session_id: sessionId }] });
    if (uri.endsWith("/units/1")) return json({ locator: 1, unit: "section", text: "# Probability\n\nAn outcome belongs to an event." });
    if (uri.endsWith("/annotations") || uri.endsWith("/bookmarks") || uri === "/api/reading/extensions") return json([]);
    if (uri.endsWith("/position")) return json({ locator: 1, progress: 0, updated_at: 1 });
    if (uri.endsWith("/ask-hint")) return json({ hint: "Ask about the chapter." });
    if (uri === "/api/reading/supported-formats") return json({ extensions: [".md"], max_bytes: 1024, raw_view_extensions: [] });
    return route.fallback();
  });
  const target = reading ? "/learning/reading/" + workspaceId + "/sessions/" + sessionId : "/chat/" + sessionId;
  await page.goto(target, { waitUntil: "domcontentloaded" });
  const prose = page.locator(".dt-assistant-response .md-renderer").last();
  await expect(prose).toBeVisible({ timeout: 30_000 });
  await page.evaluate(() => document.fonts.ready);
  return prose;
}

function documentFits(page: Page) {
  return page.evaluate(() => document.documentElement.scrollWidth === document.documentElement.clientWidth);
}

async function visibleTextContrasts(locator: Locator) {
  return locator.evaluateAll(roots => {
    const ctx = document.createElement("canvas").getContext("2d", { willReadFrequently: true })!;
    function lum() {
      const [r, g, b] = Array.from(ctx.getImageData(0, 0, 1, 1).data).map(v => {
        const s = v / 255;
        return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
      });
      return .2126 * r + .7152 * g + .0722 * b;
    }
    const readings: Array<{ text: string; ratio: number }> = [];
    for (const root of roots) {
      for (const node of [root, ...root.querySelectorAll("*")]) {
        const text = Array.from(node.childNodes).filter(n => n.nodeType === Node.TEXT_NODE).map(n => n.textContent).join("").trim();
        if (!text || node.closest(".sr-only, .katex-mathml, [role=tooltip], [hidden], svg")) continue;
        const rect = node.getBoundingClientRect();
        if (rect.width <= 1 || rect.height <= 1) continue;
        const ancestors: Element[] = [];
        for (let p: Element | null = node; p; p = p.parentElement) ancestors.unshift(p);
        ctx.fillStyle = "white"; ctx.fillRect(0, 0, 1, 1);
        for (const el of ancestors) {
          ctx.fillStyle = getComputedStyle(el).backgroundColor;
          ctx.fillRect(0, 0, 1, 1);
        }
        const bg = lum();
        ctx.fillStyle = getComputedStyle(node).color;
        ctx.fillRect(0, 0, 1, 1);
        const fg = lum();
        readings.push({ text, ratio: (Math.max(bg, fg) + .05) / (Math.min(bg, fg) + .05) });
      }
    }
    return readings;
  });
}

test("G1 · Chinese explanation fits the reading measure", async ({ page }) => {
  const prose = await openSample(page, [
    "条件概率描述已知条件下的机会。先缩小观察范围，再计算所求比例。", "", "## 缩小样本空间", "",
    "- **条件事件**：只关注条件成立的结果。", "- **目标事件**：统计其中满足要求的结果。",
    "", "### 边界", "", "> [!KEY] 分母必须大于零。", "", "> [!TIP] 可以把条件看作一扇窗。", "", "> [!WARN] 交换条件会改变问题。",
  ].join("\n"), { language: "zh" });
  await expect(prose.locator("blockquote[data-callout]")).toHaveCount(3);
  await expect(prose.locator("li strong")).toHaveCount(2);
  expect((await prose.boundingBox())!.width).toBeLessThanOrEqual(740);
  const first = prose.locator("p").first();
  await expect(first).toHaveCSS("border-top-width", "0px");
  expect(await prose.locator("p").evaluateAll(ps => Math.max(...ps.map(p => p.getBoundingClientRect().height)))).toBeLessThanOrEqual(160);
  expect(await prose.innerText()).not.toMatch(/\p{Extended_Pictographic}/u);
  expect(await page.evaluate(() => [...document.fonts].map(f => f.family).join(" "))).not.toMatch(/SimSun|Microsoft YaHei/i);
});

test("G2 · Serif theorem retains sans-serif labels and cells", async ({ page }) => {
  const prose = await openSample(page, "The sum is even.\n\n## Theorem\n\n### Proof\n\n> [!DEF] An even integer is divisible by two.\n\n| Input | Sum |\n|---|---|\n| 4, 6 | 10 |\n\n###### Further reading");
  await page.locator("html").evaluate(el => el.dataset.proseFont = "serif");
  for (const selector of ["p", "h2", "h3"]) await expect(prose.locator(selector).first()).toHaveCSS("font-family", /Lora/i);
  for (const selector of ["td", ".dt-callout__label"]) await expect(prose.locator(selector).first()).toHaveCSS("font-family", /Geist/i);
  await expect(prose.locator("h6")).not.toHaveCSS("text-transform", "uppercase");
  await expect(prose.locator("blockquote")).toHaveAttribute("data-callout", "def");
});

test("G3 · Mixed-language inline math preserves independent Markdown blocks and line height", async ({ page }) => {
  const source = "第一步观察条件。 Compare the intervals.\n\n限制为 $x<a$，**“条件概率”**定义成立，容器为 `Array<T>`。";
  expect(markdownBlocks(source).length).toBeGreaterThan(1);
  const prose = await openSample(page, source, { language: "en" });
  await expect(prose.locator(".katex")).toHaveCount(1);
  await expect(prose.locator("strong")).toContainText("条件概率");
  await expect(prose.locator("code")).toHaveText("Array<T>");
  expect(await prose.innerText()).not.toContain("**");
  const height = await prose.locator("p").evaluateAll(ps => ps.map(p => p.getBoundingClientRect().height));
  expect(Math.abs(height[1] - height[0])).toBeLessThanOrEqual(3);
});

test("Desktop formula cards fit short sums and still scroll long matrices", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  const row = Array.from({ length: 22 }, (_, i) => "a_{" + i + "}").join(" & ");
  const prose = await openSample(page, [
    "$$", "U_g=I_gR_g", "$$", "",
    "$$", "(AB)_{ij}=\\sum_{r=1}^{k}a_{ir}b_{rj}", "$$", "",
    "$$", "\\begin{bmatrix}" + row + "\\end{bmatrix}", "$$",
  ].join("\n"));
  const displays = prose.locator(".katex-display");
  await expect(displays).toHaveCount(3);
  const overflow = await displays.evaluateAll(async nodes => {
    await document.fonts.ready;
    // The two small equations use the whiteboard's centered FitFormulaBox,
    // outside prose typography. Keep the long matrix in its reading column.
    const widths: number[][] = [];
    for (const node of nodes.slice(0, 2)) {
      const view = document.createElement("div");
      view.style.cssText = "display:flex;justify-content:center;overflow:hidden;width:320px;font-size:16.5px;text-align:center";
      const content = document.createElement("div");
      content.className = "inline-block shrink-0";
      const math = document.createElement("span");
      const card = document.createElement("span");
      card.className = "dt-math-display group relative block max-w-full";
      card.append(node.cloneNode(true));
      math.append(card);
      content.append(math);
      view.append(content);
      document.body.append(view);
      const display = view.querySelector<HTMLElement>(".katex-display")!;
      for (const scale of [1, 1.25, 1.5]) {
        view.style.zoom = String(scale);
        widths.push([scale, display.clientWidth, display.scrollWidth - display.clientWidth]);
      }
      view.remove();
    }
    return widths;
  });
  expect(overflow.filter(([, width, excess]) => width === 0 || excess > 0)).toEqual([]);
  await displays.last().evaluate(el => {
    el.closest<HTMLElement>(".dt-math-display")!.style.maxInlineSize = "320px";
  });
  expect(await displays.last().evaluate(el => {
    el.scrollLeft = el.scrollWidth;
    return el.scrollLeft > 0 && getComputedStyle(el).overflowX === "auto";
  })).toBe(true);
  expect(await documentFits(page)).toBe(true);
});

test.describe("G4 · Formulae on touch screens", () => {
  test.use({ hasTouch: true, viewport: { width: 700, height: 950 } });
  test("keeps the first painted formula clean, scrolls a wide matrix locally and preserves the equation target", async ({ page }) => {
    // Hold the actual lazy chunk in transit so even a fast cacheless localhost run paints the fallback.
    const manifest: Record<string, { id: number; files: string[] }> =
      JSON.parse(readFileSync(".next/react-loadable-manifest.json", "utf8"));
    const rich = Object.entries(manifest).find(([key]) => key.replaceAll("\\", "/").endsWith("preload-rich-markdown.ts -> ./RichMarkdownRenderer"))?.[1];
    const chunk = rich?.files.find(f => f.includes("/" + rich.id + ".") && f.endsWith(".js"));
    expect(chunk, "production Rich renderer chunk").toBeTruthy();
    let delayed = false;
    await page.route("**/_next/" + chunk, async route => {
      delayed = true;
      const response = await route.fetch();
      await new Promise(resolve => setTimeout(resolve, 450));
      await route.fulfill({ response });
    });
    await page.addInitScript(() => {
      const w = window as typeof window & { rawFormulaFrames: string[] };
      w.rawFormulaFrames = [];
      function capture() {
        for (const p of document.querySelectorAll(".dt-assistant-response .md-renderer")) {
          const walker = document.createTreeWalker(p, NodeFilter.SHOW_TEXT);
          for (let n = walker.nextNode(); n; n = walker.nextNode()) {
            if (n.parentElement?.closest(".katex, .sr-only, [hidden]")) continue;
            const s = n.textContent ?? "";
            if (s.includes("$$") || s.includes("\\frac")) w.rawFormulaFrames.push(s);
          }
        }
        requestAnimationFrame(capture);
      }
      requestAnimationFrame(capture);
    });
    const row = Array.from({ length: 22 }, (_, i) => "a_{" + i + "}").join(" & ");
    const prose = await openSample(page, [
      "Follow the elimination.", "", "$$", "\\begin{aligned}a&=\\frac{1}{2}\\\\b&=2a\\end{aligned}\\label{eq:result}\\tag{5.2}", "$$", "",
      "Use equation \\eqref{eq:result} to check the wide matrix.", "", "$$", "\\begin{bmatrix}" + row + "\\end{bmatrix}", "$$",
    ].join("\n"));
    await expect(prose.locator(".katex-display")).toHaveCount(2);
    expect(delayed).toBe(true);
    const wide = prose.locator(".katex-display").last();
    expect(await wide.evaluate(el => el.scrollWidth > el.clientWidth)).toBe(true);
    await expect(wide).toHaveCSS("overflow-x", /auto|scroll/);
    expect(await documentFits(page)).toBe(true);
    const ref = prose.getByRole("link", { name: "(5.2)" });
    const href = await ref.getAttribute("href");
    expect(href).toMatch(/^#dt-eq-/);
    await expect(prose.locator('[id="' + href!.slice(1) + '"]')).toHaveCount(1);
    await ref.click();
    const copy = prose.locator(".dt-math-copy-control").first();
    await expect(copy).toHaveCSS("opacity", "1");
    const target = (await copy.locator("[data-math-copy]").boundingBox())!;
    expect(Math.min(target.width, target.height)).toBeGreaterThanOrEqual(44);
    expect(await page.evaluate(() => (window as typeof window & { rawFormulaFrames: string[] }).rawFormulaFrames)).toEqual([]);
  });
});

test("G5 · Four-column comparison is keyboard-scrollable and readable", async ({ page }) => {
  const prose = await openSample(page, "| 概念 | 定义 | 例子 | 限制 |\n|---|---|---|---|\n| 条件概率 | 给定事件已经发生时观察另一个事件的概率 | $P(A \\\\mid B)$ | 条件事件概率必须为正 |", { language: "zh" });
  const region = prose.getByRole("region");
  await expect(region).toHaveAttribute("tabindex", "0");
  await region.focus(); await expect(region).toBeFocused();
  await expect(region.locator("th")).toHaveCount(4);
  await expect(region).not.toHaveCSS("background-color", "rgb(255, 255, 255)");
  const borders = await region.locator("td, th").evaluateAll(cells => cells.flatMap(cell => [
    getComputedStyle(cell).borderLeftWidth, getComputedStyle(cell).borderRightWidth,
  ]));
  expect(new Set(borders)).toEqual(new Set(["0px"]));
  await expect(region.locator(".katex")).toHaveCSS("white-space", "nowrap");
});

test("G6 · Nested citations retain accessible jump targets and AA contrast", async ({ page }) => {
  const cite = "（教材，PDF物理页 19）";
  const prose = await openSample(page, [
    "在段落中" + cite + "。", "", "- 在列表中" + cite, "", "| **表头" + cite + "** | 数据 |", "|---|---|", "| 单元格" + cite + " | 19 |",
    "", "[p.12](#dt-locator-12) [同书](#dt-material-abcdef-locator-12) [01:05](#dt-media-time-65)",
  ].join("\n"), { language: "zh" });
  const pills = prose.locator(".dt-cite-pill");
  await expect(pills).toHaveCount(4);
  expect(await prose.innerText()).not.toContain("PDF物理页");
  await expect(prose.locator("a[href^='#dt-']")).toHaveCount(3);
  await page.evaluate(() => window.addEventListener("dt:citation-jump", event => {
    document.documentElement.dataset.jump = JSON.stringify((event as CustomEvent).detail);
  }, { once: true }));
  await pills.first().click();
  await expect(page.locator("html")).toHaveAttribute("data-jump", /"page":19/);
  for (const dark of [false, true]) {
    await page.evaluate(dark => { document.documentElement.classList.toggle("dark", dark); document.documentElement.dataset.theme = dark ? "dark" : "light"; }, dark);
    const references = prose.locator("button.dt-cite-pill, a[href^='#dt-']");
    await page.mouse.move(0, 0);
    const resting = await visibleTextContrasts(references);
    expect(resting.length).toBeGreaterThanOrEqual(7);
    expect(resting.filter(r => r.ratio < 4.5), "resting references, dark=" + dark).toEqual([]);
    for (const ref of await references.all()) {
      await ref.hover();
      const hovered = await visibleTextContrasts(ref);
      expect(hovered.filter(r => r.ratio < 4.5), "hovered reference, dark=" + dark).toEqual([]);
    }
  }
});

test("G7 · A 380px companion stays stable during 80ms streamed deltas", async ({ page }) => {
  await page.setViewportSize({ width: 1512, height: 1000 });
  await page.addInitScript(() => localStorage.setItem("dt.reader.companionWidth", "380"));
  let activeSocket: WebSocketRoute | undefined;
  let seq = 0;
  const event = (type: string, content: string, metadata = {}) => {
    if (!activeSocket) throw new Error("Reading composer did not dispatch start_turn");
    activeSocket.send(JSON.stringify({
      type, content, metadata, session_id: sessionId, turn_id: "golden-stream", source: "chat",
      stage: "responding", protocol_version: "2.0", seq: ++seq, timestamp: 1000 + seq * .08,
    }));
  };
  await openSample(page, "The first answer is ready.", {
    reading: true,
    onSocket: socket => socket.onMessage(raw => {
      const command = JSON.parse(String(raw));
      if (command.type === "ping") socket.send(JSON.stringify({ type: "pong", protocol_version: "2.0" }));
      if (command.type === "start_turn") {
        activeSocket = socket;
        socket.send(JSON.stringify({ type: "command_ack", command_type: "start_turn", command_id: command.command_id, turn_id: "golden-stream", accepted: true, protocol_version: "2.0" }));
        event("session", "", { session_id: sessionId, turn_id: "golden-stream" });
      }
    }),
  });
  const compose = page.locator("[data-reading-composer]");
  const companion = page.locator("[data-companion-mode]").filter({ has: compose });
  await expect(companion).toHaveCSS("width", "380px");
  const editor = compose.getByRole("textbox");
  await editor.fill("比较这两个条件概率。");
  await editor.dispatchEvent("compositionstart", { data: "率" });
  await editor.dispatchEvent("keydown", { key: "Enter", code: "Enter", keyCode: 229, isComposing: true });
  await editor.dispatchEvent("compositionend", { data: "率" });
  expect(await editor.evaluate(el => el instanceof HTMLTextAreaElement ? el.value : el.textContent)).toBe("比较这两个条件概率。");
  expect(activeSocket).toBeUndefined();
  await compose.locator("[data-composer-send]").click();
  await expect.poll(() => Boolean(activeSocket)).toBe(true);
  const transcript = companion.locator(".dt-assistant-response .md-renderer").last();
  // User-triggered layout changes are exempt from CLS for 500ms. Exercise streamed growth
  // after that exemption, starting with a substantive first line that remains above the tail.
  await page.waitForTimeout(550);
  await page.evaluate(() => {
    const data = { shifts: [] as number[], heights: [] as number[], frames: 0, chunked: false, active: true };
    Object.assign(window, { goldenStream: data });
    if (!PerformanceObserver.supportedEntryTypes.includes("layout-shift")) throw new Error("Browser lacks LayoutShift API");
    const observer = new PerformanceObserver(list => {
      for (const e of list.getEntries() as (PerformanceEntry & { value: number; hadRecentInput: boolean })[]) {
        if (!e.hadRecentInput) data.shifts.push(e.value);
      }
    });
    observer.observe({ type: "layout-shift" });
    const frame = () => {
      if (!data.active) { observer.disconnect(); return; }
      const nodes = document.querySelectorAll("[data-companion-mode] .dt-assistant-response .md-renderer");
      const current = nodes[nodes.length - 1];
      data.frames++;
      if (current) {
        data.heights.push(current.getBoundingClientRect().height);
        if (current.querySelector(".dt-reading-chunk")) data.chunked = true;
      }
      requestAnimationFrame(frame);
    };
    requestAnimationFrame(frame);
  });
  event("content", "观察条件概率时，先界定正在讨论的样本空间。\n\n");
  await expect(transcript).toContainText("观察条件概率");
  await expect(transcript).toHaveCSS("font-size", "14px");
  expect(await transcript.evaluate(el => parseFloat(getComputedStyle(el).lineHeight) / 14)).toBeCloseTo(1.68, 2);
  const chunks = [
    "第一条 **比较", "规则** 从定义出发。", "\n\n",
    ...Array.from({ length: 14 }, () => "已知条件成立时，所有观察都限制在同一个范围内，并保留每个结果。"),
    "\n\n$$\n\\frac{", "a}{b}\n$$", "\n\n| 条件 | 机会", " |\n|---|---|", "\n| A |", " B |\n\n", "流式样本结束。",
  ];
  for (const chunk of chunks) {
    event("content", chunk);
    await page.waitForTimeout(80);
  }
  await expect(transcript).toContainText("流式样本结束。");
  await expect(transcript.locator(".katex-display")).toHaveCount(1);
  await expect(transcript.locator("td")).toHaveCount(2);
  const stats = await page.evaluate(() => {
    const w = window as typeof window & { goldenStream: { active: boolean; shifts: number[]; heights: number[]; frames: number; chunked: boolean } };
    w.goldenStream.active = false;
    return w.goldenStream;
  });
  expect(stats.frames).toBeGreaterThan(chunks.length);
  expect(stats.chunked).toBe(false);
  // Check for a content-to-loading-bar collapse between any two painted frames.
  expect(stats.heights.some((h, i) => i > 0 && h <= 24 && stats.heights[i - 1] > 36)).toBe(false);
  const cls = stats.shifts.reduce((a, v) => a + v, 0);
  console.log("G7 browser metrics", JSON.stringify({ cls, frames: stats.frames, deltas: chunks.length + 1 }));
  expect(cls).toBeLessThanOrEqual(.01);
  expect(await documentFits(page)).toBe(true);
  event("done", "", { status: "completed", user_message_id: 3, assistant_message_id: 4 });
  await expect(transcript.locator(".dt-reading-chunk").first()).toBeVisible();
});

test("G8 · Dark code and mathematical choices stay accessible", async ({ page }) => {
  const source = [
    "A **square** has equal factors.", "", "```python", "square = lambda x: x * x", "```", "",
    "Which expression is a square?", "A. $x^2$", "B. $2x$",
  ].join("\n");
  const prose = await openSample(page, source, { theme: "dark" });
  await expect(prose.locator("p").first()).toHaveCSS("color", "rgb(229, 224, 216)");
  await expect(prose.locator("strong").first()).toHaveCSS("color", "rgb(244, 240, 234)");
  const code = prose.locator(".md-code-block");
  await expect(code).toHaveCSS("background-color", "rgb(29, 26, 23)");
  await expect(code.getByRole("button", { name: "Copy code" })).toBeVisible();
  const choices = page.getByTestId("chat-interactive-choices");
  await expect(choices.locator("button .katex")).toHaveCount(2);
  const readable = page.locator(".dt-assistant-response p, .md-code-block, [data-testid=chat-interactive-choices]");
  const readings = await visibleTextContrasts(readable);
  expect(readings.length).toBeGreaterThan(6);
  expect(readings.filter(r => r.ratio < 4.5)).toEqual([]);
  await page.emulateMedia({ forcedColors: "active", reducedMotion: "reduce" });
  await expect(code.getByRole("button", { name: "Copy code" })).toBeVisible();
  const option = choices.locator("button").filter({ has: page.locator(".katex") }).first();
  await option.focus();
  await page.keyboard.press("Tab"); await page.keyboard.press("Shift+Tab");
  await expect(option).toBeFocused();
  const focus = await option.evaluate(el => {
    const css = getComputedStyle(el);
    return { style: css.outlineStyle, width: parseFloat(css.outlineWidth), visible: el.matches(":focus-visible") };
  });
  expect(focus.visible).toBe(true);
  expect(focus.style).not.toBe("none");
  expect(focus.width).toBeGreaterThanOrEqual(1);
  await page.emulateMedia({ forcedColors: "none", reducedMotion: "reduce" });
  await openSample(page, "An event is a subset of possible outcomes. Its probability depends on which outcomes are still available. When new information arrives, count the compatible outcomes again before comparing the two events.", { theme: "dark" });
  const footer = page.getByTestId("turn-post-action-bar");
  await expect(footer).toBeVisible();
  const actions = await footer.locator("button:visible").all();
  expect(actions.length).toBeGreaterThan(1);
  const boxes = await Promise.all(actions.map(action => action.boundingBox()));
  const midpoints = boxes.map(box => box!.y + box!.height / 2);
  expect(Math.max(...midpoints) - Math.min(...midpoints)).toBeLessThanOrEqual(2);
  const footerContrast = await visibleTextContrasts(footer);
  expect(footerContrast.length).toBeGreaterThan(0);
  expect(footerContrast.filter(r => r.ratio < 4.5)).toEqual([]);
  const more = footer.getByTestId("turn-pedagogy-more-btn");
  await more.focus(); await page.keyboard.press("Enter");
  const menu = page.getByTestId("turn-pedagogy-more-menu");
  await expect(menu).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(menu).toBeHidden();
  await expect(more).toBeFocused();
  expect(await documentFits(page)).toBe(true);
});
