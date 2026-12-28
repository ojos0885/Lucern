import { expect, test, type BrowserContext, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { sourceModuleInventory } from "./fixtures/modules";

async function installTopFrameMockUiRuntime(
  context: BrowserContext,
  options: { theme?: string; language?: string } = {},
) {
  const theme = options.theme ?? "light";
  const language = options.language ?? "zh";
  // Guard initScript to top-level window only: sandboxed <iframe sandbox="allow-scripts">
  // intentionally lacks allow-same-origin, so accessing localStorage inside child frames throws SecurityError.
  await context.addInitScript(
    ({ themeVal, langVal }) => {
      try {
        if (window.self !== window.top) return;
        localStorage.setItem("deeptutor-theme", themeVal);
        localStorage.setItem("deeptutor-language", langVal);
        localStorage.setItem("deeptutor-response-language", langVal);
      } catch {
        /* ignore in sandboxed frames */
      }
    },
    { themeVal: theme, langVal: language },
  );
  await context.route("**/api/**", async (route) => {
    const pathname = new URL(route.request().url()).pathname;
    if (!["GET", "HEAD"].includes(route.request().method())) {
      return route.fulfill({
        status: 405,
        json: { detail: "UI fixture does not write data" },
      });
    }
    const ui = {
      theme,
      language,
      response_language: language,
      chat_response_timeout: 300,
    };
    const responses: Record<string, unknown> = {
      "/api/modules": sourceModuleInventory,
      "/api/auth/status": {
        enabled: false,
        authenticated: true,
        role: "admin",
        user_id: "ui-fixture",
      },
      "/api/settings/ui": ui,
      "/api/settings/page-customization": {
        chat: {
          hidden_modes: [],
          controls: {
            skills: true,
            mcp: true,
            partners: true,
            preferences: true,
            voice: true,
          },
          starters: {},
        },
        learning: { hidden_features: [] },
      },
      "/api/settings": {
        ui,
        catalog: {
          version: 1,
          connections: [],
          services: Object.fromEntries(
            [
              "llm",
              "task",
              "embedding",
              "search",
              "tts",
              "stt",
              "imagegen",
              "videogen",
            ].map((service) => [
              service,
              { active_profile_id: null, active_model_id: null, profiles: [] },
            ]),
          ),
        },
        providers: {},
        connection_targets: [],
      },
      "/api/settings/llm-options": {
        active: { profile_id: "fixture", model_id: "local" },
        options: [
          {
            profile_id: "fixture",
            model_id: "local",
            profile_name: "Local fixture",
            model_name: "Fixture model",
            model: "local",
            provider: "local",
            is_active_default: true,
          },
        ],
      },
      "/api/settings/workspace/registrations": { workspaces: [] },
      "/api/settings/workspace/resources": {
        skills: [],
        mcp: [],
        knowledge_bases: [],
      },
      "/api/settings/readiness": {
        schema_version: "deeptutor.settings-readiness/v2",
        ok: true,
        summary: {},
        rows: [],
        notices: [],
      },
      "/api/settings/chat-starters": {
        settings: { trace_count: 5 },
        bounds: { trace_count: { min: 1, max: 50 } },
      },
      "/api/system/status": { backend: { status: "online" } },
      "/api/system/runtime": {
        worker_id: "ui-fixture",
        worker_count: 1,
        coordination_mode: "memory",
        redis_configured: false,
        redis_status: "not_configured",
        leader_id: null,
        leader_healthy: true,
        lease_ttl_seconds: 30,
        renew_interval_seconds: 10,
        recovery_interval_seconds: 10,
      },
      "/api/sessions": { sessions: [] },
      "/api/sessions/capabilities": { supports_delete: true },
      "/api/notebooks": { notebooks: [] },
      "/api/mastery-paths/topics": { topics: [] },
      "/api/mastery-paths/topics/index": { topics: [] },
      "/api/reading/materials": [],
      "/api/reading/workspaces": { workspaces: [] },
      "/api/reading/library/materials": {
        materials: [],
        counts: { total: 0 },
      },
      "/api/knowledge-bases/rag-providers": { providers: [] },
      "/api/knowledge-bases/supported-file-types": { extensions: [] },
      "/api/reading/folders": [],
      "/api/documents": { documents: [] },
      "/api/dashboard/suggestions": {
        suggestions: [],
        stale: false,
        status: "no-material",
      },
      "/api/dashboard/continue-learning": { resume: null, session: null },
      "/api/courses": { courses: [] },
      "/api/knowledge": { knowledge_bases: [] },
      "/api/knowledge-bases": { knowledge_bases: [] },
      "/api/knowledge-bases/list": { knowledge_bases: [] },
    };
    if (pathname.startsWith("/api/dashboard/learning-library/")) {
      return route.fulfill({
        status: 200,
        json: { items: [], unavailable_workspaces: [], can_create: true },
      });
    }
    if (pathname in responses) {
      return route.fulfill({ status: 200, json: responses[pathname] });
    }
    return route.fulfill({
      status: 404,
      json: { detail: "Not configured in UI fixture" },
    });
  });
}

const EVIDENCE_DIR = path.resolve(
  process.cwd(),
  "test-results",
  "v12-boost-evidence",
);

const CHAT_SESSION_ID = "boost-v12-chat-1";
const SELF_HEAL_SESSION_ID = "boost-v12-self-heal-1";
const WB_PATH_ID = "path_boost_v12_newton";
const WB_SESSION_ID = "sess_boost_v12_wb";
const WB_KP_ID = "hs_phys_newton2_boost";

const BAYES_INTERACTIVE_HTML = `<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<style>
  body { margin: 0; padding: 14px 16px; font-family: system-ui, sans-serif; background: #faf9f6; color: #1f1e1b; }
  .row { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 10px; }
  input[type="range"] { width: 220px; accent-color: #c25e34; }
  .kpi { font-size: 22px; font-weight: 700; color: #b54f26; font-variant-numeric: tabular-nums; }
  .bar-wrap { height: 14px; border-radius: 999px; background: #e8e4dc; overflow: hidden; margin-top: 8px; }
  .bar-fill { height: 100%; background: #c25e34; transition: width 120ms ease-out; }
</style>
</head>
<body>
  <div class="row">
    <label for="prior">先验患病率 (%)</label>
    <input id="prior" name="prior_pct" type="range" min="0.1" max="2.0" step="0.1" value="0.1" aria-label="先验患病率" />
    <span id="priorVal">0.1%</span>
  </div>
  <div class="row">
    <label for="fpr">假阳性率 (%)</label>
    <input id="fpr" name="fpr_pct" type="range" min="0.5" max="5.0" step="0.5" value="1.0" aria-label="假阳性率" />
    <span id="fprVal">1.0%</span>
  </div>
  <div class="row">
    <span>首次阳性后真实患病概率</span>
    <span id="postVal" class="kpi">9.0%</span>
  </div>
  <div class="bar-wrap"><div id="barFill" class="bar-fill" style="width: 9%"></div></div>
  <script>
    const priorEl = document.getElementById("prior");
    const fprEl = document.getElementById("fpr");
    const priorVal = document.getElementById("priorVal");
    const fprVal = document.getElementById("fprVal");
    const postVal = document.getElementById("postVal");
    const barFill = document.getElementById("barFill");
    function recalc() {
      const p = Number(priorEl.value) / 100;
      const fpr = Number(fprEl.value) / 100;
      const sens = 0.98;
      const post = (p * sens) / (p * sens + (1 - p) * fpr);
      const pct = (post * 100).toFixed(1);
      priorVal.textContent = Number(priorEl.value).toFixed(1) + "%";
      fprVal.textContent = Number(fprEl.value).toFixed(1) + "%";
      postVal.textContent = pct + "%";
      barFill.style.width = Math.min(100, Number(pct)) + "%";
      window.__lucernState = {
        prior: Number(p.toFixed(4)),
        sensitivity: sens,
        fpr: Number(fpr.toFixed(4)),
        posterior_pct: Number(pct),
      };
    }
    priorEl.addEventListener("input", recalc);
    fprEl.addEventListener("input", recalc);
    recalc();
  </script>
</body>
</html>`;

const BROKEN_WIDGET_HTML = `<!doctype html>
<html lang="zh-CN">
<head><meta charset="utf-8" /></head>
<body style="margin:0;padding:16px;background:#faf9f6;color:#1f1e1b;">
  <div id="mount"></div>
  <script>
    throw new ReferenceError("demo_widget_runtime_crash");
  </script>
</body>
</html>`;

const REPAIRED_WIDGET_HTML = `<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<style>
  body { margin: 0; padding: 16px; font-family: system-ui, sans-serif; background: #faf9f6; color: #1f1e1b; }
  .pill { display: inline-block; padding: 4px 10px; border-radius: 999px; background: #eef6f0; color: #1d643b; font-size: 13px; font-weight: 600; }
</style>
</head>
<body>
  <div id="repaired-root">
    <div class="pill">简谐振子振幅控制器（自愈完成）</div>
    <div style="margin-top:10px;display:flex;align-items:center;gap:10px;">
      <label for="amp">振幅 A</label>
      <input id="amp" name="amplitude" type="range" min="1" max="5" step="0.5" value="2.5" aria-label="振幅" />
      <span id="ampOut">2.5</span>
    </div>
  </div>
  <script>
    const el = document.getElementById("amp");
    const out = document.getElementById("ampOut");
    el.addEventListener("input", () => { out.textContent = el.value; });
  </script>
</body>
</html>`;

const STILL_BROKEN_WIDGET_HTML = `<!doctype html>
<html lang="zh-CN">
<head><meta charset="utf-8" /></head>
<body style="margin:0;padding:16px;background:#faf9f6;">
  <div id="broken-2"></div>
  <script>
    throw new TypeError("persistent_widget_failure");
  </script>
</body>
</html>`;

const BLANK_CANVAS_WIDGET_HTML = `<!doctype html>
<html lang="zh-CN">
<head><meta charset="utf-8" /></head>
<body style="margin:0;padding:16px;background:#faf9f6;">
  <canvas id="blank-plot" width="400" height="220"></canvas>
  <script>
    /* demo_blank_canvas_bug: forgot to paint any strokes onto #blank-plot */
  </script>
</body>
</html>`;

const BLANK_KIT_WIDGET_HTML = `<!doctype html>
<html lang="zh-CN" data-lucern-kit>
<head><meta charset="utf-8" /></head>
<body style="margin:0;padding:0;background:#faf9f6;">
  <div id="kit-empty"></div>
  <script>
    /* demo_blank_kit_bug: lucern-kit widget with hidden data-lucern-defs SVG only */
  </script>
</body>
</html>`;

const MICROCARDS_ASSISTANT_MARKDOWN = [
  "拉格朗日中值定理要求函数在闭区间 $[a,b]$ 上连续、**并且在开区间 $(a,b)$ 内处处可导**。对 $f(x)=|x|$ 来说，虽然它在 $[-1,1]$ 上连续，但在 $x=0$ 处形成尖点，左导数 $-1 \\neq$ 右导数 $+1$，因此找不到切线斜率等于割线斜率 $0$ 的中值点。",
  "",
  "```lucern-card",
  JSON.stringify(
    {
      type: "misconception",
      title: "连续就一定可导吗？",
      trap: "只要图像在 $[-1, 1]$ 上一笔画不断开，就一定能套用拉格朗日中值定理。",
      truth: "连续只保证不断开；$f(x)=|x|$ 在 $x=0$ 处有尖点（$f'_-(0)=-1 \\neq f'_+(0)=1$），破坏了开区间可导前提。",
    },
    null,
    2,
  ),
  "```",
  "",
  "```lucern-card",
  JSON.stringify(
    {
      type: "stop_think",
      title: "换个区间试试",
      prompt: "把区间缩小成 $[0, 1]$ 后，$f(x)=|x|$ 还能用拉格朗日中值定理吗？为什么？",
      reveal: "可以！在开区间 $(0, 1)$ 内 $f(x)=x$ 处处可导且导数恒为 $1$，尖点 $x=0$ 只留在端点而不影响开区间可导性。",
    },
    null,
    2,
  ),
  "```",
  "",
  "```lucern-card",
  JSON.stringify(
    {
      type: "quick_check",
      title: "随堂辨析",
      question: "下面哪个函数在 $[-1, 1]$ 上不满足拉格朗日中值定理条件？",
      options: [
        {
          id: "A",
          label: "$f(x) = x^2$",
          correct: false,
          feedback: "多项式在 $(-1,1)$ 内处处光滑可导，完全满足条件。",
        },
        {
          id: "B",
          label: "$f(x) = |x|$",
          correct: true,
          feedback: "命中关键！$x=0$ 处左右导数不等（$-1 \\neq +1$），破坏了开区间可导前提。",
        },
        {
          id: "C",
          label: "$f(x) = \\sin x$",
          correct: false,
          feedback: "$\\sin x$ 在实数轴上处处连续且可导，满足条件。",
        },
      ],
    },
    null,
    2,
  ),
  "```",
].join("\n");

function ensureEvidenceDir() {
  fs.mkdirSync(EVIDENCE_DIR, { recursive: true });
}

function attachStrictErrorListeners(page: Page) {
  const consoleErrors: string[] = [];
  const pageErrors: string[] = [];
  page.on("console", (msg) => {
    if (msg.type() === "error") {
      const text = msg.text();
      if (
        !/WebSocket connection to .*\/ws\//.test(text) &&
        !/Failed to load resource: the server responded with a status of (404|405)/.test(text)
      ) {
        consoleErrors.push(text);
      }
    }
  });
  page.on("pageerror", (err) => {
    pageErrors.push(err.message);
  });
  return { consoleErrors, pageErrors };
}

function buildInlineVisualEvents(params: {
  callId: string;
  title: string;
  html: string;
  offset: number;
  timestamp: number;
}) {
  return [
    {
      type: "tool_call",
      content: "show_inline_visual",
      source: "chat",
      stage: "exploring",
      timestamp: params.timestamp,
      metadata: {
        call_id: params.callId,
        tool_name: "show_inline_visual",
        assistant_content_offset: params.offset,
      },
    },
    {
      type: "tool_result",
      content: "Inline visual rendered.",
      source: "chat",
      stage: "exploring",
      timestamp: params.timestamp + 0.1,
      metadata: {
        tool_call_id: params.callId,
        tool_name: "show_inline_visual",
        assistant_content_offset: params.offset,
        tool_metadata: {
          inline_visual: {
            schema_version: "deeptutor.visualization/v1",
            render_type: "html",
            renderer: {
              id: "html",
              version: "1.0.0",
              target: "native",
              native_renderer: "html",
              entry_url: "",
            },
            payload: {
              format: "html",
              data: params.html,
            },
            presentation: {
              title: params.title,
              description: params.title,
              alt_text: params.title,
              aspect_ratio: "",
            },
            interaction: { events: [] },
            fallback: {},
          },
        },
      },
    },
  ];
}

async function installChatE2eMocks(
  context: BrowserContext,
  opts: {
    sessionId: string;
    messages: Array<Record<string, unknown>>;
    onStartTurn?: (cmd: Record<string, unknown>) => void;
    onBtw?: (body: Record<string, unknown>) => { status?: number; json: unknown };
  },
) {
  await installTopFrameMockUiRuntime(context, { theme: "light", language: "zh" });

  await context.routeWebSocket(/\/ws(?:\/|\?|$)/, (ws) => {
    ws.onMessage((raw) => {
      try {
        const cmd = JSON.parse(String(raw)) as Record<string, unknown>;
        if (cmd.type === "start_turn") {
          opts.onStartTurn?.(cmd);
          const turnId = "turn_boost_v12_followup";
          const reply =
            "我已经读取到你刚才把滑块调到先验患病率 `0.2%`、假阳性率 `1.0%`：此时每 10 万人里约有 196 名真阳性，但同时有约 998 名假阳性，所以首次阳性后的真实患病概率约为 **16.4%**，不会重画图解，我们直接顺着这组参数继续分析。";
          ws.send(
            JSON.stringify({
              protocol_version: "2.0",
              type: "session",
              session_id: opts.sessionId,
              turn_id: turnId,
              seq: 1,
              metadata: { client_submission_id: cmd.client_submission_id },
            }),
          );
          ws.send(
            JSON.stringify({
              protocol_version: "2.0",
              type: "content",
              session_id: opts.sessionId,
              turn_id: turnId,
              seq: 2,
              source: "chat",
              stage: "responding",
              content: reply,
              metadata: { call_kind: "agent_loop_round" },
            }),
          );
          ws.send(
            JSON.stringify({
              protocol_version: "2.0",
              type: "result",
              session_id: opts.sessionId,
              turn_id: turnId,
              seq: 3,
              source: "chat",
              stage: "completed",
              content: reply,
              metadata: {},
            }),
          );
          ws.send(
            JSON.stringify({
              protocol_version: "2.0",
              type: "done",
              session_id: opts.sessionId,
              turn_id: turnId,
              seq: 4,
              source: "chat",
              stage: "completed",
              content: "",
              metadata: { status: "completed" },
            }),
          );
        }
      } catch {
        /* ignore non-JSON frames */
      }
    });
  });

  await context.route("**/api/**", async (route) => {
    const req = route.request();
    const pathname = new URL(req.url()).pathname;

    if (pathname === "/api/chat/btw" && req.method() === "POST") {
      const body = JSON.parse(req.postData() || "{}") as Record<string, unknown>;
      if (opts.onBtw) {
        const res = opts.onBtw(body);
        return route.fulfill({ status: res.status ?? 200, json: res.json });
      }
      return route.fulfill({ status: 200, json: { answer: "ok" } });
    }

    if (pathname === `/api/sessions/${opts.sessionId}` && req.method() === "GET") {
      const leafId = Number(opts.messages[opts.messages.length - 1]?.id ?? 1);
      return route.fulfill({
        status: 200,
        json: {
          id: opts.sessionId,
          session_id: opts.sessionId,
          title: "Lucern v1.2.0 Boost 实测会话",
          status: "idle",
          created_at: 1700000000,
          updated_at: 1700000010,
          preferences: { capability: "chat", language: "zh" },
          active_turns: [],
          leaf_message_id: leafId,
          selected_leaf_message_id: leafId,
          messages: opts.messages,
        },
      });
    }

    if (pathname === "/api/sessions" && req.method() === "GET") {
      return route.fulfill({
        status: 200,
        json: {
          sessions: [
            {
              id: opts.sessionId,
              session_id: opts.sessionId,
              title: "Lucern v1.2.0 Boost 实测会话",
              status: "idle",
              created_at: 1700000000,
              updated_at: 1700000010,
            },
          ],
        },
      });
    }

    if (pathname === "/api/capabilities/registered" && req.method() === "GET") {
      return route.fulfill({
        status: 200,
        json: { capabilities: ["chat", "deep_solve", "visualize"] },
      });
    }

    return route.fallback();
  });
}

test.describe("Lucern v1.2.0 Boost Real Chromium E2E Proof", () => {
  test("Flow 1 & 2: Microcards interactive flip/distractor + Passive Slider State Observation in real /chat", async ({
    browser,
    baseURL,
  }) => {
    ensureEvidenceDir();
    const context = await browser.newContext({
      baseURL,
      viewport: { width: 1360, height: 920 },
    });
    const capturedTurns: Array<Record<string, unknown>> = [];

    await installChatE2eMocks(context, {
      sessionId: CHAT_SESSION_ID,
      onStartTurn: (cmd) => capturedTurns.push(cmd),
      messages: [
        {
          id: 1,
          session_id: CHAT_SESSION_ID,
          role: "user",
          content: "拉格朗日中值定理说函数连续就一定能找到中值点，那 f(x)=|x| 在 [-1, 1] 上也连续，为什么不能用？",
          capability: "chat",
          events: [],
          attachments: [],
          metadata: {},
          created_at: 1700000001,
          parent_message_id: null,
        },
        {
          id: 2,
          session_id: CHAT_SESSION_ID,
          role: "assistant",
          content: MICROCARDS_ASSISTANT_MARKDOWN,
          capability: "chat",
          events: [],
          attachments: [],
          metadata: {},
          created_at: 1700000002,
          parent_message_id: 1,
        },
        {
          id: 3,
          session_id: CHAT_SESSION_ID,
          role: "user",
          content: "帮我画一个贝叶斯检测交互滑块图解，让我调调看先验患病率。",
          capability: "chat",
          events: [],
          attachments: [],
          metadata: {},
          created_at: 1700000003,
          parent_message_id: 2,
        },
        {
          id: 4,
          session_id: CHAT_SESSION_ID,
          role: "assistant",
          content: "拖动下面滑块试试改变先验患病率，不需要点图内按钮，直接在下方主输入框问我就好。",
          capability: "chat",
          events: buildInlineVisualEvents({
            callId: "call_bayes_slider",
            title: "贝叶斯检测交互滑块",
            html: BAYES_INTERACTIVE_HTML,
            offset: 0,
            timestamp: 1700000004,
          }),
          attachments: [],
          metadata: {},
          created_at: 1700000004,
          parent_message_id: 3,
        },
      ],
    });

    const page = await context.newPage();
    const { consoleErrors, pageErrors } = attachStrictErrorListeners(page);

    await page.goto(`/chat/${CHAT_SESSION_ID}`, { waitUntil: "domcontentloaded" });

    // --- Flow 1: Microcards render, flip, custom distractor feedback, zero raw $ leaks ---
    const misconception = page.getByTestId("microcard-misconception");
    const stopThink = page.getByTestId("microcard-stop-think");
    const quickCheck = page.getByTestId("microcard-quick-check");

    await expect(misconception).toBeVisible({ timeout: 15_000 });
    await expect(stopThink).toBeVisible();
    await expect(quickCheck).toBeVisible();

    // Verify KaTeX rendered inside microcards with zero raw $ source leaked
    await expect(misconception.locator(".katex").first()).toBeVisible();
    expect(await misconception.textContent()).not.toContain("$");

    // Stop & Think: hidden before click, revealed after click
    await expect(page.getByTestId("microcard-stop-think-answer")).toHaveCount(0);
    await page.getByTestId("microcard-stop-think-reveal").click();
    await expect(page.getByTestId("microcard-stop-think-answer")).toBeVisible();

    // Quick Check: click WRONG option A -> custom distractor feedback shown, zero raw $
    await page.getByTestId("microcard-quick-check-opt-A").click();
    const feedback = page.getByTestId("microcard-quick-check-feedback");
    await expect(feedback).toBeVisible();
    await expect(feedback).toContainText("多项式");
    expect(await quickCheck.textContent()).not.toContain("$");

    await misconception.scrollIntoViewIfNeeded();
    await page.screenshot({
      path: path.join(EVIDENCE_DIR, "01-microcards-interactions.png"),
    });

    // --- Flow 2: Passive Slider State Observation -> Main Composer Chip -> Follow-up ---
    const inlineCard = page.getByTestId("inline-visual-card").first();
    await inlineCard.scrollIntoViewIfNeeded();
    await expect(inlineCard).toBeVisible({ timeout: 15_000 });

    const iframe = inlineCard.locator("iframe");
    await expect(iframe).toHaveAttribute("sandbox", "allow-scripts");

    const frame = inlineCard.frameLocator("iframe");
    const priorSlider = frame.locator("#prior");
    await expect(priorSlider).toBeVisible({ timeout: 10_000 });

    // Drag slider inside sandboxed iframe without clicking any in-widget button
    await priorSlider.fill("0.2");
    await priorSlider.dispatchEvent("input");
    await priorSlider.dispatchEvent("change");
    await expect(frame.locator("#postVal")).toHaveText("16.4%");

    // ObservedVisualStateChip appears above main composer automatically
    const stateChip = page.getByTestId("observed-visual-state-chip");
    await expect(stateChip).toBeVisible({ timeout: 8_000 });
    await expect(stateChip).toContainText("贝叶斯检测交互滑块");
    await expect(stateChip).toContainText("0.002");

    // Type directly into main chat composer and submit
    const composerTextarea = page.locator(".dt-composer-surface textarea").first();
    await composerTextarea.fill("为什么把先验调到这里后还是约 16.4%？");

    await page.screenshot({
      path: path.join(EVIDENCE_DIR, "02-passive-slider-followup.png"),
    });

    await composerTextarea.press("Enter");

    await expect.poll(() => capturedTurns.length, { timeout: 8_000 }).toBeGreaterThanOrEqual(1);
    const sentContent = String(capturedTurns[0]?.content ?? "");
    expect(sentContent).toContain("为什么把先验调到这里后还是约 16.4%？");
    expect(sentContent).toContain("[当前图解参数");
    expect(sentContent).toContain("prior=0.002");

    // Chip auto-clears after send
    await expect(stateChip).toHaveCount(0);

    expect(consoleErrors).toEqual([]);
    expect(pageErrors).toEqual([]);
    await context.close();
  });

  test("Flow 3: Sandbox runtime error -> single silent self-heal (maxAutoRepairs=1) + honest degradation", async ({
    browser,
    baseURL,
  }) => {
    ensureEvidenceDir();
    const context = await browser.newContext({
      baseURL,
      viewport: { width: 1360, height: 920 },
    });

    const repairRequests: Array<Record<string, unknown>> = [];

    await installChatE2eMocks(context, {
      sessionId: SELF_HEAL_SESSION_ID,
      onBtw: (body) => {
        repairRequests.push(body);
        const excerpt = String(body.context_excerpt ?? "");
        if (
          excerpt.includes("demo_widget_runtime_crash") ||
          excerpt.includes("demo_blank_canvas_bug") ||
          excerpt.includes("demo_blank_kit_bug")
        ) {
          return {
            status: 200,
            json: {
              status: "ok",
              answer: REPAIRED_WIDGET_HTML,
            },
          };
        }
        // Second widget's single repair attempt returns HTML that still crashes -> must NOT retry a 2nd time!
        return {
          status: 200,
          json: {
            status: "ok",
            answer: STILL_BROKEN_WIDGET_HTML,
          },
        };
      },
      messages: [
        {
          id: 10,
          session_id: SELF_HEAL_SESSION_ID,
          role: "user",
          content: "帮我生成两个交互微件测试运行时自愈与诚实降级。",
          capability: "chat",
          events: [],
          attachments: [],
          metadata: {},
          created_at: 1700000010,
          parent_message_id: null,
        },
        {
          id: 11,
          session_id: SELF_HEAL_SESSION_ID,
          role: "assistant",
          content: "下面展示沙箱运行时单次静默自愈与二次故障诚实降级护栏：",
          capability: "chat",
          events: [
            ...buildInlineVisualEvents({
              callId: "call_self_heal_ok",
              title: "简谐振子（触发单次静默自愈）",
              html: BROKEN_WIDGET_HTML,
              offset: 0,
              timestamp: 1700000011,
            }),
            ...buildInlineVisualEvents({
              callId: "call_self_heal_degrade",
              title: "持续异常微件（达上限后诚实降级）",
              html: STILL_BROKEN_WIDGET_HTML,
              offset: 25,
              timestamp: 1700000012,
            }),
            ...buildInlineVisualEvents({
              callId: "call_self_heal_blank_canvas",
              title: "空画布微件（触发 blank_render 单次自愈）",
              html: BLANK_CANVAS_WIDGET_HTML,
              offset: 32,
              timestamp: 1700000013,
            }),
            ...buildInlineVisualEvents({
              callId: "call_self_heal_blank_kit",
              title: "空 Kit 微件（忽略隐藏 defs SVG 并触发单次自愈）",
              html: BLANK_KIT_WIDGET_HTML,
              offset: 36,
              timestamp: 1700000014,
            }),
          ],
          attachments: [],
          metadata: {},
          created_at: 1700000012,
          parent_message_id: 10,
        },
      ],
    });

    const page = await context.newPage();
    const { consoleErrors, pageErrors } = attachStrictErrorListeners(page);

    await page.goto(`/chat/${SELF_HEAL_SESSION_ID}`, { waitUntil: "domcontentloaded" });

    const cards = page.getByTestId("inline-visual-card");
    await expect(cards).toHaveCount(4, { timeout: 15_000 });

    // Card 1: self-healed cleanly on attempt 1 -> renders repaired interactive widget + badge
    const firstCard = cards.nth(0);
    await expect(firstCard.getByTestId("viz-self-healed-badge")).toBeVisible({
      timeout: 12_000,
    });
    await expect(
      firstCard.frameLocator("iframe").locator("#repaired-root"),
    ).toBeVisible({ timeout: 10_000 });
    await expect(firstCard.locator("iframe")).toHaveAttribute(
      "sandbox",
      "allow-scripts",
    );

    // Card 2: repaired HTML still crashes -> hits maxAutoRepairs=1 ceiling & shows honest degradation card
    const secondCard = cards.nth(1);
    const degraded = secondCard.getByTestId("viz-honest-degradation");
    await expect(degraded).toBeVisible({ timeout: 12_000 });

    // Card 3: untouched blank <canvas> triggers blank_render -> single silent self-heal!
    const thirdCard = cards.nth(2);
    await expect(thirdCard.getByTestId("viz-self-healed-badge")).toBeVisible({
      timeout: 12_000,
    });
    await expect(
      thirdCard.frameLocator("iframe").locator("#repaired-root"),
    ).toBeVisible({ timeout: 10_000 });

    // Card 4: empty lucern-kit widget (with injected hidden data-lucern-defs <svg>) triggers blank_render -> single silent self-heal!
    const fourthCard = cards.nth(3);
    await expect(fourthCard.getByTestId("viz-self-healed-badge")).toBeVisible({
      timeout: 12_000,
    });
    await expect(
      fourthCard.frameLocator("iframe").locator("#repaired-root"),
    ).toBeVisible({ timeout: 10_000 });

    // Give a brief settle window to prove NO retry loop fires
    await page.waitForTimeout(800);
    const card2Repairs = repairRequests.filter((r) =>
      String(r.context_excerpt ?? "").includes("persistent_widget_failure"),
    );
    const card3Repairs = repairRequests.filter((r) =>
      String(r.context_excerpt ?? "").includes("demo_blank_canvas_bug"),
    );
    const card4Repairs = repairRequests.filter((r) =>
      String(r.context_excerpt ?? "").includes("demo_blank_kit_bug"),
    );
    expect(card2Repairs.length).toBe(1);
    expect(card3Repairs.length).toBe(1);
    expect(card4Repairs.length).toBe(1);
    expect(String(card3Repairs[0]?.question ?? "")).toContain("blank_render");
    expect(String(card4Repairs[0]?.question ?? "")).toContain("blank_render");
    expect(repairRequests.every((r) => r.frame_id === "__lucern_visual_repair__")).toBe(true);

    await firstCard.scrollIntoViewIfNeeded();
    await page.screenshot({
      path: path.join(EVIDENCE_DIR, "03-sandbox-self-heal-and-degrade.png"),
    });

    await secondCard.scrollIntoViewIfNeeded();
    await page.screenshot({
      path: path.join(EVIDENCE_DIR, "03b-sandbox-honest-degrade.png"),
    });

    expect(consoleErrors).toEqual([]);
    expect(pageErrors).toEqual([]);
    await context.close();
  });

  test("Flow 4: Whiteboard mid-lecture interrupt -> pause narration + in-place Q&A card + collapse/resume", async ({
    browser,
    baseURL,
  }) => {
    ensureEvidenceDir();
    const context = await browser.newContext({
      baseURL,
      viewport: { width: 1360, height: 900 },
    });

    await installTopFrameMockUiRuntime(context, { theme: "light", language: "zh" });
    await context.routeWebSocket(/\/ws(?:\/|\?|$)/, (ws) => {
      ws.onMessage(() => {});
    });

    const topicDetail = {
      path_id: WB_PATH_ID,
      name: "高中物理 · 力学与牛顿定律",
      atlas_subject_id: "hs_physics",
      grade_band: "senior_high",
      placement_completed: true,
      session_count: 1,
      path_revision: 1,
      updated_at: 1700000000,
      metadata: {
        path_id: WB_PATH_ID,
        goal: "掌握牛顿第二定律与斜面正交分解",
        description: "",
        emoji: "⚡",
        map_seed: 1,
        status: "active",
        created_at: 1700000000,
        updated_at: 1700000000,
      },
      sources: [],
      reviews: [],
      learner_profile: null,
      next: {
        action: "study",
        knowledge_point_id: WB_KP_ID,
        knowledge_point_name: "牛顿第二定律与正交分解",
        knowledge_point_type: "concept",
        status: "learning",
        gate: "quantitative",
        mastery: 0.42,
        threshold: 0.85,
        reason: "",
        forgetting_risk: 0.2,
        pending_prompt: "",
        session_id: WB_SESSION_ID,
      },
      map: {
        name: "高中物理 · 力学与牛顿定律",
        counts: { mastered: 0, learning: 1, new: 0, total: 1 },
        due_reviews: 0,
        complete: false,
        modules: [
          {
            id: "unit_dyn",
            name: "牛顿运动定律",
            objective: "熟练应用牛顿第二定律完成正交分解列方程",
            order: 1,
            mastered: 0,
            total: 1,
            knowledge_points: [
              {
                id: WB_KP_ID,
                name: "牛顿第二定律与正交分解",
                type: "concept",
                prerequisite_ids: [],
                topic_source_ids: [],
                status: "learning",
                mastery: 0.42,
                mastery_source: "system",
                override_note: "",
              },
            ],
          },
        ],
      },
    };

    const whiteboardDeck = {
      schema_version: 1,
      deck_id: "deck_boost_v12_newton",
      path_id: WB_PATH_ID,
      kp_id: WB_KP_ID,
      topic_id: "topic_newton",
      subject_id: "hs_physics",
      source_mode: "offline_s2d_a3",
      total_frames: 2,
      estimated_minutes: 6,
      familiar_progress: 0.4,
      frames: [
        {
          frame_id: "frame_1",
          frame_index: 0,
          lesson_phase: "p1_hook",
          keypoint_zh: "合外力决定加速度的瞬时方向：F_合 = m·a",
          blocks: [
            {
              id: "blk_heading_1",
              kind: "concept_heading",
              title: "合外力与加速度的因果解剖",
              subtitle: "为什么先画受力图，再沿着运动方向正交分解？",
            },
            {
              id: "blk_anatomy_1",
              kind: "micro_chart",
              chart_type: "formula_anatomy_card",
              title_zh: "牛顿第二定律公式结构卡",
              downloadable: true,
              pinnable: true,
              normalized_spec: {
                kind: "formula_anatomy_card",
                title_zh: "牛顿第二定律公式结构卡",
                intuition_one_liner_zh: "矢量合外力决定瞬时加速度，质量代表改变状态的惯性阻力。",
                hero_formula_latex: "\\vec{F}_{\\text{合}} = m\\vec{a}",
                symbol_breakdowns: [
                  {
                    symbol_latex: "\\vec{F}_{\\text{合}}",
                    role_label_zh: "驱动源 · 合外力",
                    explanation_zh: "所有外力在研究方向上的矢量代数和",
                    semantic_tone: "focal",
                  },
                  {
                    symbol_latex: "m",
                    role_label_zh: "惯性尺度 · 质量",
                    explanation_zh: "比例系数，仅取决于物体本身",
                    semantic_tone: "info",
                  },
                  {
                    symbol_latex: "\\vec{a}",
                    role_label_zh: "响应结果 · 加速度",
                    explanation_zh: "与合外力严格同向且瞬时同步",
                    semantic_tone: "ok",
                  },
                ],
                top_trap: {
                  misconception_code: "MISS_NORMAL_COMPONENT",
                  trap_zh: "斜面分解时常把重力分力误写为 mg cos θ。",
                  counterexample_zh: "沿斜面下滑分力应为 mg sin θ。",
                },
                prev_next_bridge_zh: "前置受力合成 → 后续动能定理积分",
              },
            },
          ],
          narration: {
            tts_fallback_mode: "silent_timer",
            spoken_narration_zh:
              "牛顿第二定律说明合外力决定加速度的方向与大小，沿斜面分解时要分清正弦和余弦分力。",
            duration_ms: 25000,
            captions: [
              {
                cue_id: "cue_1",
                block_id: "blk_anatomy_1",
                start_ms: 0,
                end_ms: 25000,
                text: "斜面倾角为 $\\theta$ 时，重力沿斜面的分力大小是 $mg\\sin\\theta$，垂直于斜面的分力大小是 $mg\\cos\\theta$。",
              },
            ],
          },
          quick_check: null,
        },
        {
          frame_id: "frame_2",
          frame_index: 1,
          lesson_phase: "p3_check",
          keypoint_zh: "光滑斜面下滑加速度 a = g sin θ",
          blocks: [
            {
              id: "blk_heading_2",
              kind: "concept_heading",
              title: "斜面下滑分力验算",
              subtitle: "利用 30° 斜面快速校验",
            },
          ],
          narration: {
            tts_fallback_mode: "silent_timer",
            spoken_narration_zh: "现在验算 30 度光滑斜面的下滑加速度。",
            duration_ms: 15000,
            captions: [
              {
                cue_id: "cue_2",
                block_id: "blk_heading_2",
                start_ms: 0,
                end_ms: 15000,
                text: "沿斜面方向仅有 mg sin 30°。",
              },
            ],
          },
          quick_check: null,
        },
      ],
    };

    const btwCalls: Array<Record<string, unknown>> = [];

    await context.route("**/api/**", async (route) => {
      const req = route.request();
      const pathname = new URL(req.url()).pathname;
      const method = req.method();
      const jsonOk = (data: unknown) => route.fulfill({ status: 200, json: data });

      if (pathname === "/api/chat/btw" && method === "POST") {
        const body = JSON.parse(req.postData() || "{}") as Record<string, unknown>;
        btwCalls.push(body);
        return jsonOk({
          answer:
            "因为斜面倾角 $\\theta$ 与重力同法线夹角相等，沿斜面方向是 $\\theta$ 的**对边**，所以沿斜面下滑分力是 $mg\\sin\\theta$，垂直斜面才是 $mg\\cos\\theta$。",
          jump_anchor_id: "blk_anatomy_1",
        });
      }
      if (pathname === `/api/mastery-paths/topics/${WB_PATH_ID}` && method === "GET") {
        return jsonOk(topicDetail);
      }
      if (pathname === "/api/mastery-paths/topics" || pathname === "/api/mastery-paths/topics/index") {
        return jsonOk({ topics: [topicDetail] });
      }
      if (pathname === `/api/mastery-paths/topics/${WB_PATH_ID}/sessions` && method === "GET") {
        return jsonOk({
          path_id: WB_PATH_ID,
          sessions: [
            {
              session_id: WB_SESSION_ID,
              title: "牛顿第二定律精讲",
              created_at: 1700000000,
              updated_at: 1700000000,
              status: "active",
              active_turn_id: "",
              message_count: 0,
              last_message: "",
              pinned: false,
              archived: false,
              has_pending_question: false,
            },
          ],
        });
      }
      if (pathname === `/api/sessions/${WB_SESSION_ID}` && method === "GET") {
        return jsonOk({ id: WB_SESSION_ID, session_id: WB_SESSION_ID, messages: [] });
      }
      if (
        pathname === `/api/mastery-paths/topics/${WB_PATH_ID}/whiteboard-frames/${WB_KP_ID}` &&
        method === "GET"
      ) {
        return jsonOk(whiteboardDeck);
      }
      if (pathname === "/api/reading/outcomes" && method === "GET") {
        return jsonOk([]);
      }
      if (pathname === "/api/voice/capabilities" && method === "GET") {
        return jsonOk({
          tts_configured: false,
          local_pack_ready: false,
          active_voice_quality: "none",
        });
      }
      if (pathname === "/api/memory/core-card" && method === "GET") {
        return jsonOk({
          schema_version: 1,
          language: "zh",
          subject_id: "hs_physics",
          path_id: WB_PATH_ID,
          weak_spots: [],
          recent_breakthrough: "",
          pace_preference: "45 分钟/天",
          rendered_text: "",
          char_count: 0,
          token_estimate: 0,
          user_overridden: false,
          updated_at: new Date().toISOString(),
        });
      }
      return route.fallback();
    });

    const page = await context.newPage();
    const { consoleErrors, pageErrors } = attachStrictErrorListeners(page);

    await page.goto(
      `/learning/mastery/${WB_PATH_ID}/sessions/${WB_SESSION_ID}?kc=${WB_KP_ID}&stage=learn`,
      { waitUntil: "domcontentloaded" },
    );

    await expect(page.getByTestId("whiteboard-lecture-stage")).toBeVisible({
      timeout: 15_000,
    });
    await expect(page.getByTestId("wb-subtitle-frame-counter")).toHaveText("1 / 2");

    // A formula must not push the second condition out of the subtitle row.
    const caption = page.getByTestId("wb-subtitle-caption");
    await expect(caption).toContainText("垂直于斜面");
    for (const width of [1280, 1440]) {
      await page.setViewportSize({ width, height: width === 1280 ? 800 : 900 });
      await expect.poll(() => caption.evaluate(async (el) => {
        await document.fonts.ready;
        const region = el.parentElement!;
        return [el, region].every((node) =>
          node.clientWidth > 0 && node.scrollWidth <= node.clientWidth + 1 &&
          node.scrollHeight <= node.clientHeight + 1,
        );
      })).toBe(true);
    }
    await page.setViewportSize({ width: 1360, height: 900 });

    // 1. Start playing narration
    const playBtn = page.getByTestId("wb-subtitle-play-btn");
    await playBtn.click();
    await expect(playBtn).toHaveAttribute("aria-label", /暂停|Pause/);

    // 2. Interrupt mid-lecture -> narration pauses automatically, composer opens in-place
    await page.getByTestId("wb-interrupt-ask-btn").click();
    await expect(page.getByTestId("wb-inline-qa-composer")).toBeVisible();
    await expect(playBtn).toHaveAttribute("aria-label", /播放|朗读|Play/);

    // 3. Ask question -> collapsible Q&A card inserted directly below frame 1 without resetting frame/progress
    await page
      .getByTestId("wb-inline-qa-input")
      .fill("为什么沿斜面下滑分力是 mg sin θ 而不是 mg cos θ？");
    await page.getByTestId("wb-inline-qa-submit").click();

    const qaCard = page.getByTestId("wb-inline-qa-card").first();
    await expect(qaCard).toBeVisible({ timeout: 8_000 });
    await expect(qaCard).toContainText("对边");
    await expect(qaCard.locator(".katex").first()).toBeVisible();
    expect(btwCalls).toHaveLength(1);
    expect(btwCalls[0]?.frame_id).toBe("frame_1");

    // Frame 1 content & progress counter remain untouched!
    await expect(page.getByTestId("wb-subtitle-frame-counter")).toHaveText("1 / 2");
    await expect(page.getByTestId("wb-chart-formula_anatomy_card")).toBeVisible();

    await qaCard.scrollIntoViewIfNeeded();
    await page.screenshot({
      path: path.join(EVIDENCE_DIR, "04-whiteboard-interrupt-qa.png"),
      fullPage: true,
    });

    // 4. Collapse & expand card, then resume narration
    await page.getByTestId("wb-inline-qa-toggle").first().click();
    await expect(page.getByTestId("wb-inline-qa-body")).toHaveCount(0);
    await page.getByTestId("wb-inline-qa-toggle").first().click();
    await expect(page.getByTestId("wb-inline-qa-body").first()).toBeVisible();

    await page.getByTestId("wb-inline-qa-resume-audio").first().click();
    await expect(playBtn).toHaveAttribute("aria-label", /暂停|Pause/);

    expect(consoleErrors).toEqual([]);
    expect(pageErrors).toEqual([]);
    await context.close();
  });
});
