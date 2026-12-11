import { deflateSync } from "node:zlib";
import { expect, test, type BrowserContext, type Page } from "@playwright/test";
import { jsPDF } from "jspdf";
import { mockUiRuntime } from "./fixtures/ui-runtime";

const COMBOS = [
  {
    name: "desktop-1440-light",
    viewport: { width: 1440, height: 900 },
    theme: "light" as const,
  },
  {
    name: "desktop-1440-dark",
    viewport: { width: 1440, height: 900 },
    theme: "dark" as const,
  },
  {
    name: "mobile-390-light",
    viewport: { width: 390, height: 844 },
    theme: "light" as const,
  },
  {
    name: "mobile-390-dark",
    viewport: { width: 390, height: 844 },
    theme: "dark" as const,
  },
] as const;

const READING_WS_ID = "p2-reading-ws-1";
const READING_SESSION_ID = "p2-reading-sess-1";
const READING_MAT_ID = "p2-reading-mat-1";
const USAGE_SESSION_ID = "p2-usage-sess-1";
const BG_CHAT_SESSION_ID = "p2-bg-chat-1";
const MASTERY_PATH_ID = "p2-mastery-path-m3";

const FORBIDDEN_JARGON_RE =
  /\b(?:T0_LOCAL|T1_FAST|T2_BALANCED|T3_REASONING|T4_VISION|M_EMBED|M_RERANK|M_MEDIA|KST|BKT|FSRS|univ_stem)\b|\.lucern-sync/;
const RAW_MATH_DOLLAR_RE = /\$\$[^$]+\$\$|\$[^$\n]{1,120}\$/;
const RAW_ROUTING_SNAKE_RE =
  /\b(?:chat_starters|chat_ask_hint|reading_ask_hint|query_rewrite|document_tree_plan|smart_saver|grounded_fast_check|mastery_goal_name|reading_vocabulary|reading_translation|reading_guidance|reading_quiz|question_tool_summarizer|quiz_content_repair|quiz_format_repair|research_note_summarizer|explore_context|memory_consolidation|notebook_analysis|notebook_summary|visualize_analysis|practice_closed_loop_helper)\b/;

function crc32(bytes: Uint8Array): number {
  let crc = 0xffffffff;
  for (let i = 0; i < bytes.length; i += 1) {
    crc ^= bytes[i];
    for (let bit = 0; bit < 8; bit += 1) {
      crc = (crc >>> 1) ^ (crc & 1 ? 0xedb88320 : 0);
    }
  }
  return (crc ^ 0xffffffff) >>> 0;
}

function pngChunk(type: string, data: Uint8Array): Buffer {
  const typeBytes = Buffer.from(type, "ascii");
  const len = Buffer.alloc(4);
  len.writeUInt32BE(data.length, 0);
  const body = Buffer.concat([typeBytes, Buffer.from(data)]);
  const crc = Buffer.alloc(4);
  crc.writeUInt32BE(crc32(body), 0);
  return Buffer.concat([len, body, crc]);
}

function makePngBytes(width: number, height: number): Buffer {
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(width, 0);
  ihdr.writeUInt32BE(height, 4);
  ihdr[8] = 8;
  ihdr[9] = 6;
  const raw = Buffer.alloc((width * 4 + 1) * height);
  for (let y = 0; y < height; y += 1) {
    const rowStart = y * (width * 4 + 1);
    raw[rowStart] = 0;
    for (let x = 0; x < width; x += 1) {
      const px = rowStart + 1 + x * 4;
      raw[px] = 168;
      raw[px + 1] = 75;
      raw[px + 2] = 24;
      raw[px + 3] = 255;
    }
  }
  const idat = deflateSync(raw);
  return Buffer.concat([
    Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]),
    pngChunk("IHDR", ihdr),
    pngChunk("IDAT", idat),
    pngChunk("IEND", Buffer.alloc(0)),
  ]);
}

function makePdfFixture(): Buffer {
  const doc = new jsPDF({ format: "a4" });
  doc.text("Theorem 1: Chain Rule and Velocity Formula", 40, 40);
  doc.addImage(makePngBytes(48, 48), "PNG", 40, 56, 120, 90);
  return Buffer.from(doc.output("arraybuffer"));
}

const PDF_BYTES = makePdfFixture();

interface ErrorCollectors {
  pageErrors: string[];
  consoleErrors: string[];
}

function attachErrorCollectors(page: Page): ErrorCollectors {
  const collectors: ErrorCollectors = { pageErrors: [], consoleErrors: [] };
  page.on("pageerror", (err) => collectors.pageErrors.push(err.message));
  page.on("console", (msg) => {
    if (msg.type() === "error") {
      collectors.consoleErrors.push(msg.text());
    }
  });
  return collectors;
}

async function assertSurfaceHealth(
  page: Page,
  surfaceName: string,
  expectedTheme: "light" | "dark",
  errors: ErrorCollectors,
  options: { checkRawMath?: boolean } = {},
) {
  await expect(page.locator("html"), `${surfaceName}: theme attribute`).toHaveAttribute(
    "data-theme",
    expectedTheme,
  );

  const overflow = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    innerWidth: window.innerWidth,
  }));
  expect(
    overflow.scrollWidth,
    `${surfaceName}: horizontal overflow (${overflow.scrollWidth} > ${overflow.innerWidth})`,
  ).toBeLessThanOrEqual(overflow.innerWidth + 1);

  expect(
    await page.locator(".katex-error").count(),
    `${surfaceName}: .katex-error count`,
  ).toBe(0);

  const visibleText = await page.evaluate(() => {
    const clone = document.body.cloneNode(true) as HTMLElement;
    clone
      .querySelectorAll("script, style, .katex-mathml, input, textarea")
      .forEach((el) => el.remove());
    return clone.innerText || "";
  });

  expect(
    visibleText,
    `${surfaceName}: forbidden developer jargon leaked`,
  ).not.toMatch(FORBIDDEN_JARGON_RE);

  if (options.checkRawMath) {
    expect(
      visibleText,
      `${surfaceName}: raw $...$ math delimiter leaked`,
    ).not.toMatch(RAW_MATH_DOLLAR_RE);
  }

  expect(errors.pageErrors, `${surfaceName}: pageerror`).toEqual([]);
  expect(errors.consoleErrors, `${surfaceName}: console.error`).toEqual([]);
}

interface MockState {
  bgSessionDone: boolean;
  delaySettingsOnce: boolean;
  voicePackRetried: Set<string>;
}

async function installPhase2Routes(
  context: BrowserContext,
  theme: "light" | "dark",
  state: MockState,
) {
  await mockUiRuntime(context, { theme, language: "en" });
  // Keep chat & mastery WebSockets open silently so TurnRuntimeClient (`subscribe_turn`
  // on BG_CHAT_SESSION_ID) never hits its 12s connect-retry console.error ceiling
  // under slow CI, and MasteryTopicSocket stays quiet until unmount.
  await context.routeWebSocket(/\/ws(?:\/|\?|$)/, (_ws) => {});

  const nowSec = Math.floor(Date.now() / 1000);
  const currentYear = new Date().getFullYear();
  const currentMonth = new Date().toISOString().slice(0, 7);

  const pdfMaterial = {
    material_id: READING_MAT_ID,
    content_id: READING_MAT_ID,
    filename: "Calculus_Mechanics_Ch1.pdf",
    title: "Calculus & Mechanics Ch1",
    source_kind: "file",
    material_kind: "textbook",
    source_url: "",
    unit: "page",
    unit_count: 1,
    mime: "application/pdf",
    render_mode: "pdf",
    has_raw_view: true,
    status: "ready",
    progress: 100,
    cover_url: "",
    error_code: "",
    error_detail: "",
    byte_size: PDF_BYTES.length,
    size_bytes: PDF_BYTES.length,
    char_count: 320,
    created_at: 1,
    updated_at: 2,
    last_opened_at: 2,
    collections: [],
    annotation_count: 0,
    outline: [{ title: "1. Derivatives", locator: 1 }],
    outline_text: "1. Derivatives",
    unit_refs: [],
  };

  const configuredSettings = {
    ui: {
      theme,
      language: "en",
      response_language: "en",
      chat_response_timeout: 300,
      sound_feedback_enabled: true,
      sound_feedback_volume: 0.4,
    },
    catalog: {
      version: 1,
      connections: [
        {
          id: "conn-gemini",
          name: "Gemini",
          provider: "gemini",
          api_key: "***",
          base_url: "https://generativelanguage.googleapis.com/v1beta/openai",
          api_version: "",
        },
      ],
      services: {
        llm: {
          active_profile_id: "prof-gemini",
          active_model_id: "gemini-2.5-pro",
          profiles: [
            {
              id: "prof-gemini",
              name: "Gemini Studio",
              binding: "gemini",
              base_url: "https://generativelanguage.googleapis.com/v1beta/openai",
              api_key: "***",
              api_format: "openai_chat",
              models: [
                {
                  id: "gemini-2.5-pro",
                  name: "gemini-2.5-pro",
                  model: "gemini-2.5-pro",
                  context_window: "1000000",
                },
              ],
            },
          ],
        },
        task: { active_profile_id: null, active_model_id: null, profiles: [] },
        embedding: { active_profile_id: null, active_model_id: null, profiles: [] },
        search: { active_profile_id: null, active_model_id: null, profiles: [] },
        tts: { active_profile_id: null, active_model_id: null, profiles: [] },
        stt: { active_profile_id: null, active_model_id: null, profiles: [] },
        imagegen: { active_profile_id: null, active_model_id: null, profiles: [] },
        videogen: { active_profile_id: null, active_model_id: null, profiles: [] },
      },
    },
    providers: {
      llm: [
        {
          value: "gemini",
          label: "Gemini",
          base_url: "https://generativelanguage.googleapis.com/v1beta/openai",
          api_formats: ["auto", "openai_chat"],
          default_api_format: "auto",
        },
        {
          value: "openai",
          label: "OpenAI",
          base_url: "https://api.openai.com/v1",
          api_formats: ["auto", "openai_chat"],
          default_api_format: "auto",
        },
      ],
    },
    connection_targets: [
      {
        id: "gemini",
        label: "Gemini",
        base_url: "https://generativelanguage.googleapis.com/v1beta/openai",
        default_model: "gemini-2.5-pro",
      },
    ],
  };

  let routingPolicy = {
    version: 1,
    strategy: "single",
    tasks: {} as Record<string, string>,
    models: [] as Array<{ id: string; tier: string }>,
  };

  await context.route("**/api/**", async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    const pathname = url.pathname;
    const method = req.method();
    const okJson = (payload: unknown) => route.fulfill({ status: 200, json: payload });

    // 1. Settings & AI Model Center
    if (pathname === "/api/settings" && method === "GET") {
      if (state.delaySettingsOnce) {
        state.delaySettingsOnce = false;
        await new Promise((r) => setTimeout(r, 250));
      }
      return okJson(configuredSettings);
    }
    if (pathname === "/api/settings/test-provider" && method === "POST") {
      return okJson({ status: "connected", models: ["gemini-2.5-pro"] });
    }
    if (pathname === "/api/settings/display" && method === "GET") {
      return okJson({
        content_font_scale: 100,
        content_line_spacing: "normal",
        prose_font: "sans",
        system_light_theme: "light",
        system_dark_theme: "dark",
      });
    }
    if (pathname === "/api/settings/guidance-policy") {
      const defaultPolicy = {
        chat_default_mode: "direct_walkthrough",
        practice_default_mode: "guided_flexible",
        strict_lock_enabled: false,
        strict_lock_has_pin: false,
        pin_locked_until: null,
        updated_at: 0,
      };
      if (method === "POST") {
        return okJson({
          policy: defaultPolicy,
          updated_at: new Date().toISOString(),
          active_guardrails: {
            spoiler_firewall_v2: false,
            anti_offloading_v2: false,
            worked_example_button_visible: true,
          },
        });
      }
      return okJson(defaultPolicy);
    }
    if (pathname === "/api/settings/live-provider-catalog" && method === "GET") {
      return okJson({
        providers: {},
        updated_at: nowSec,
        source: "cache",
      });
    }
    if (pathname === "/api/settings/learning-profile") {
      return okJson({
        effective: {
          initialized: true,
          cognitive_band: "high_school",
          sub_band: "default",
          worldview: "balanced",
          feynman_rhythm: "every_3",
          one_bite_rhythm: "standard",
        },
        account: {},
        workspace: {},
      });
    }
    if (pathname === "/api/settings/onboarding/readiness") {
      return okJson({
        llm_configured: true,
        zero_key_ready: false,
        zero_key_capabilities: [],
        sample_packs: [],
        beginner_cloud_providers: [
          {
            id: "zhipu",
            binding: "openai",
            name_zh: "智谱",
            name_en: "Zhipu",
            region: "domestic",
            base_url: "https://open.bigmodel.cn/api/paas/v4",
            portal_url: "https://open.bigmodel.cn/usercenter/apikeys",
            recommended_model: "glm-4.7-flash",
            tier_kind: "permanent_free_model",
            cost_hint_zh: "指定模型免费",
            cost_hint_en: "Free tier",
          },
          {
            id: "deepseek",
            binding: "openai",
            name_zh: "DeepSeek",
            name_en: "DeepSeek",
            region: "domestic",
            base_url: "https://api.deepseek.com",
            portal_url: "https://platform.deepseek.com/api_keys",
            recommended_model: "deepseek-chat",
            tier_kind: "starter_credits",
            cost_hint_zh: "新用户赠金",
            cost_hint_en: "Starter credits",
          },
        ],
        local_ai: {
          hardware: {
            ram_gb: 16,
            cpu_cores: 8,
            tier: "balanced",
            recommended_model: "qwen2.5:7b",
            pull_command: "ollama pull qwen2.5:7b",
            ollama_download_url: "https://ollama.com",
            summary_zh: "16GB 内存",
            summary_en: "16GB RAM",
          },
          ready_for_one_click: false,
          ready_runtime: "",
          ready_model: "",
          ready_base_url: "",
        },
      });
    }
    if (pathname === "/api/settings/local-runtimes/probe") {
      return okJson({ runtimes: [], recommended: null });
    }
    if (pathname === "/api/routing/policy") {
      if (method === "PUT" || method === "PATCH" || method === "POST") {
        const body = req.postDataJSON() as typeof routingPolicy | null;
        if (body) routingPolicy = { ...routingPolicy, ...body };
      }
      return okJson(routingPolicy);
    }
    if (pathname === "/api/routing/health") {
      return okJson({ providers: [] });
    }
    if (pathname === "/api/settings/usage") {
      return okJson({
        year: currentYear,
        sessions: 3,
        turns: 5,
        tracked_turns: 5,
        active_days: 2,
        days: [],
        totals: {
          total_tokens: 2000,
          prompt_tokens: 1300,
          completion_tokens: 400,
          reasoning_tokens: 300,
          total_calls: 2,
          cache_hit_rate: 0,
          cache_status: "cold_start",
          implicit_cache_supported: true,
          ttft_seconds: 0.45,
          tokens_per_second: 42.5,
        },
        models: [
          {
            provider: "gemini",
            model: "gemini-2.5-pro",
            total_tokens: 1500,
            prompt_tokens: 1000,
            completion_tokens: 200,
            reasoning_tokens: 300,
            total_calls: 1,
            cache_hit_rate: 0,
            cache_status: "cold_start",
            implicit_cache_supported: true,
            ttft_seconds: 0.45,
            tokens_per_second: 42.5,
          },
          {
            provider: "openai",
            model: "gpt-4o-mini",
            total_tokens: 500,
            prompt_tokens: 300,
            completion_tokens: 200,
            reasoning_tokens: null,
            total_calls: 1,
            cache_hit_rate: null,
            cache_status: "unsupported",
            implicit_cache_supported: false,
            ttft_seconds: 0.3,
            tokens_per_second: 50.0,
          },
        ],
      });
    }
    if (pathname === "/api/question-notebook/practice/sync/webdav/config") {
      return okJson({
        enabled: false,
        preset: "jianguoyun",
        base_url: "https://dav.jianguoyun.com/dav/",
        remote_folder: "Lucern",
        username: "",
        password: "",
        has_password: false,
        last_push_at: null,
        last_pull_at: null,
        last_status: "",
        rolling_backups: [],
      });
    }
    if (pathname === "/api/settings/document-parsing") {
      return okJson({
        engine: "text_only",
        available_engines: [
          {
            id: "text_only",
            name: "Built-in Text",
            available: true,
            description: "Fast text extraction",
          },
        ],
        engines: {},
        readiness: {},
        installable: [],
      });
    }
    if (pathname === "/api/question-notebook/practice/today-queue") {
      return okJson({
        breakdown: { mastery: 0, practice: 0, sprint: 0 },
        daily_budget: 10,
        estimated_minutes: 0,
        items: [],
        kc_mastery_summary: [],
        new_available: 0,
        total_due: 0,
        unseen_bank_total: 0,
      });
    }
    if (
      /^\/api\/question-notebook\/practice\/session-guards\/[^/]+$/.test(
        pathname,
      ) &&
      method === "GET"
    ) {
      return okJson({ guards: {} });
    }
    if (pathname === "/api/question-notebook/practice/reminder-prefs") {
      return okJson({
        enabled: false,
        reminder_time: "20:00",
        asked_once: false,
        timezone: "UTC",
        calendar_event_id: "",
        updated_at: 0,
      });
    }
    if (pathname === "/api/settings/vault/status") {
      return okJson({
        status: "unlocked",
        kid: null,
        reason: null,
        slots: ["passphrase"],
        issues: [],
      });
    }
    if (pathname === "/api/settings/study-duration") {
      return okJson({
        schema_version: 1,
        generated_at: nowSec,
        valid_until: nowSec + 3600,
        context_revision: "rev-1",
        status: "needs_evidence",
        reasons: [],
        policy: { version: 1, plan: null },
        default_target: null,
        targets: [],
        capabilities: ["chat", "immersive_reading", "deep_solve"],
        estimate: null,
        balance: null,
        remaining_funds: null,
        current_price: null,
        sample: null,
        lookback_days: 30,
        minimum_samples: 3,
        legacy_calls_excluded: 0,
      });
    }
    if (pathname === "/api/settings/billing") {
      return okJson({
        schema_version: 1,
        month: currentMonth,
        timezone: "UTC",
        summary: {
          cache_read_savings: [],
          total_calls: 0,
          total_tokens: 0,
          unknown_cost_calls: 0,
          pending_calls: 0,
          estimated_usage_calls: 0,
          currencies: [],
        },
        groups: [],
        rows: [],
        offset: 0,
        limit: 50,
        has_more: false,
        filters: {},
      });
    }
    if (pathname === "/api/settings/billing/policy") {
      return okJson({
        version: 1,
        prices: [],
        budget: null,
        builtin_prices: [],
      });
    }
    if (pathname === "/api/settings/billing/budget-status") {
      return okJson({
        status: "not_configured",
        version: 1,
        budget: null,
      });
    }
    if (pathname === "/api/system/update") {
      return okJson({
        current_version: "0.9.0",
        check_enabled: false,
        checked_at: "2026-12-02T00:00:00Z",
        cached: true,
        check_error: "",
        update_available: false,
        release: null,
        installation: {
          mode: "source",
          automatic_update: false,
          command: "",
          reason: "",
        },
        launcher_managed: false,
        is_admin: true,
        job: null,
      });
    }
    if (pathname === "/api/settings/chat-attachments") {
      return okJson({
        effective: {
          max_file_bytes: 20 * 1024 * 1024,
          max_total_bytes: 25 * 1024 * 1024,
        },
      });
    }
    if (pathname === "/api/tools") {
      return okJson({ enabled_optional_tools: [] });
    }

    // 2. Voice Packs (Item 6)
    if (pathname === "/api/voice/local-packs" && method === "GET") {
      return okJson({
        packs: [
          {
            pack_id: "kokoro_v1_1_zh",
            display_name: {
              zh: "Kokoro 双语离线语音包",
              en: "Kokoro Bilingual Voice Pack",
            },
            license_spdx: "Apache-2.0",
            total_bytes: 100 * 1024 * 1024,
            sample_rate: 24000,
            languages: ["zh", "en"],
            runtime_state: state.voicePackRetried.has("kokoro_v1_1_zh")
              ? {
                  status: "ready",
                  downloaded_bytes: 100 * 1024 * 1024,
                  verified_at: "2026-12-02T12:00:00Z",
                  error_code: null,
                }
              : {
                  status: "not_installed",
                  downloaded_bytes: 0,
                  verified_at: null,
                  error_code: "offline_mode",
                },
          },
          {
            pack_id: "kokoro_v1_1_en",
            display_name: {
              zh: "Kokoro 英语语音包",
              en: "Kokoro English Voice Pack",
            },
            license_spdx: "Apache-2.0",
            total_bytes: 82 * 1024 * 1024,
            sample_rate: 24000,
            languages: ["en"],
            runtime_state: state.voicePackRetried.has("kokoro_v1_1_en")
              ? {
                  status: "ready",
                  downloaded_bytes: 82 * 1024 * 1024,
                  verified_at: "2026-12-02T12:00:00Z",
                  error_code: null,
                }
              : {
                  status: "ready",
                  downloaded_bytes: 82 * 1024 * 1024,
                  verified_at: null,
                  error_code: "sha256_mismatch:kokoro.onnx",
                },
          },
        ],
        onnx_runtime_available: true,
        os_native_available: true,
      });
    }
    const voiceInstallMatch = pathname.match(
      /^\/api\/voice\/local-packs\/([^/]+)\/install$/,
    );
    if (voiceInstallMatch && method === "POST") {
      state.voicePackRetried.add(decodeURIComponent(voiceInstallMatch[1]));
      return okJson({ status: "downloading" });
    }

    // 3. Chat & Background Tasks (Items 2, 3, 5)
    if (pathname === "/api/capabilities/registered") {
      return okJson({
        capabilities: [
          "chat",
          "deep_solve",
          "ask_questions",
          "deep_research",
          "visualize",
        ],
      });
    }
    if (pathname === "/api/sessions") {
      return okJson({
        sessions: [
          {
            id: BG_CHAT_SESSION_ID,
            session_id: BG_CHAT_SESSION_ID,
            title: "Active Math Session",
            status: state.bgSessionDone ? "idle" : "running",
            active_turn_id: state.bgSessionDone ? "" : "turn-bg-1",
            created_at: nowSec,
            updated_at: nowSec,
            preferences: { capability: "chat" },
          },
          {
            id: READING_SESSION_ID,
            session_id: READING_SESSION_ID,
            title: "Calculus Reading Session",
            status: "idle",
            active_turn_id: "",
            created_at: nowSec - 120,
            updated_at: nowSec - 60,
            preferences: {
              workspace_mode: "immersive_reading",
              reading_workspace_id: READING_WS_ID,
              reading_material_id: READING_MAT_ID,
            },
          },
        ],
      });
    }
    if (pathname === "/api/reading/workspaces/index") {
      return okJson({
        collections: [{ workspace_id: READING_WS_ID, title: pdfMaterial.title }],
      });
    }
    if (/^\/api\/sessions\/[^/]+\/threads$/.test(pathname)) {
      return okJson({ threads: [] });
    }
    if (/^\/api\/sessions\/[^/]+\/ask-hint$/.test(pathname) && method === "GET") {
      return okJson({ hint: "" });
    }
    if (pathname === `/api/sessions/${BG_CHAT_SESSION_ID}`) {
      return okJson({
        id: BG_CHAT_SESSION_ID,
        session_id: BG_CHAT_SESSION_ID,
        title: "Active Math Session",
        status: state.bgSessionDone ? "idle" : "running",
        active_turn_id: state.bgSessionDone ? "" : "turn-bg-1",
        active_turns: state.bgSessionDone
          ? []
          : [
              {
                id: "turn-bg-1",
                turn_id: "turn-bg-1",
                session_id: BG_CHAT_SESSION_ID,
                capability: "chat",
                status: "running",
                error: "",
                created_at: nowSec,
                updated_at: nowSec,
                last_seq: 1,
              },
            ],
        created_at: nowSec,
        updated_at: nowSec,
        preferences: { capability: "chat" },
        messages: [
          {
            id: 1,
            session_id: BG_CHAT_SESSION_ID,
            role: "user",
            content: "Derive the chain rule.",
            capability: "chat",
            events: [],
            attachments: [],
            metadata: {},
            created_at: nowSec,
            parent_message_id: null,
          },
        ],
      });
    }
    if (pathname === `/api/sessions/${USAGE_SESSION_ID}`) {
      return okJson({
        id: USAGE_SESSION_ID,
        session_id: USAGE_SESSION_ID,
        title: "Usage Telemetry Check",
        status: "idle",
        active_turns: [],
        created_at: nowSec - 60,
        updated_at: nowSec - 10,
        leaf_message_id: 4,
        selected_leaf_message_id: 4,
        preferences: { capability: "chat" },
        messages: [
          {
            id: 1,
            session_id: USAGE_SESSION_ID,
            role: "user",
            content: "Question 1",
            capability: "chat",
            events: [],
            attachments: [],
            metadata: {},
            created_at: nowSec - 60,
            parent_message_id: null,
          },
          {
            id: 2,
            session_id: USAGE_SESSION_ID,
            role: "assistant",
            content: "Cold-start reasoning reply.",
            capability: "chat",
            events: [
              {
                type: "done",
                source: "chat",
                stage: "responding",
                content: "",
                timestamp: 2,
                metadata: {
                  usage_summary: {
                    total_tokens: 1500,
                    prompt_tokens: 1000,
                    completion_tokens: 200,
                    reasoning_tokens: 300,
                    cache_hit_rate: 0,
                    cache_status: "cold_start",
                    implicit_cache_supported: true,
                    total_calls: 1,
                  },
                },
              },
            ],
            attachments: [],
            metadata: {},
            created_at: nowSec - 50,
            parent_message_id: 1,
          },
          {
            id: 3,
            session_id: USAGE_SESSION_ID,
            role: "user",
            content: "Question 2",
            capability: "chat",
            events: [],
            attachments: [],
            metadata: {},
            created_at: nowSec - 40,
            parent_message_id: 2,
          },
          {
            id: 4,
            session_id: USAGE_SESSION_ID,
            role: "assistant",
            content: "Unsupported channel reply.",
            capability: "chat",
            events: [
              {
                type: "done",
                source: "chat",
                stage: "responding",
                content: "",
                timestamp: 4,
                metadata: {
                  usage_summary: {
                    total_tokens: 500,
                    prompt_tokens: 300,
                    completion_tokens: 200,
                    cache_status: "unsupported",
                    implicit_cache_supported: false,
                    total_calls: 1,
                  },
                },
              },
            ],
            attachments: [],
            metadata: {},
            created_at: nowSec - 30,
            parent_message_id: 3,
          },
        ],
      });
    }

    // 4. Reading Workspace (Item 1 & Item 2)
    if (pathname === `/api/sessions/${READING_SESSION_ID}`) {
      return okJson({
        id: READING_SESSION_ID,
        session_id: READING_SESSION_ID,
        title: "Calculus Reading Session",
        created_at: 1,
        updated_at: 2,
        status: "idle",
        preferences: {
          capability: "immersive_reading",
          workspace_mode: "immersive_reading",
          reading_workspace_id: READING_WS_ID,
          reading_material_id: READING_MAT_ID,
        },
        active_turns: [],
        messages: [],
      });
    }
    if (pathname === `/api/reading/workspaces/${READING_WS_ID}`) {
      return okJson({
        workspace: {
          workspace_id: READING_WS_ID,
          title: pdfMaterial.title,
          description: "",
          active_material_id: READING_MAT_ID,
          created_at: 1,
          updated_at: 2,
          tabs: [
            {
              material: pdfMaterial,
              tab_order: 0,
              pinned: false,
              opened: true,
              added_at: 1,
            },
          ],
        },
        sessions: [],
      });
    }
    if (pathname === `/api/reading/workspaces/${READING_WS_ID}/sessions`) {
      return okJson({ sessions: [] });
    }
    if (pathname === "/api/reading/materials") return okJson([pdfMaterial]);
    if (pathname === `/api/reading/materials/${READING_MAT_ID}`) {
      return okJson(pdfMaterial);
    }
    if (pathname === `/api/reading/materials/${READING_MAT_ID}/raw`) {
      return route.fulfill({ contentType: "application/pdf", body: PDF_BYTES });
    }
    if (pathname === `/api/reading/materials/${READING_MAT_ID}/units/1`) {
      return okJson({
        locator: 1,
        unit: "page",
        text: "Theorem 1: Chain Rule and Velocity Formula",
      });
    }
    if (
      pathname.endsWith("/annotations") ||
      pathname === "/api/reading/extensions"
    ) {
      return okJson([]);
    }
    if (pathname.endsWith("/bookmarks") && method === "GET") {
      return okJson({ bookmarks: [] });
    }
    if (pathname.endsWith("/symbol-glossary")) {
      return okJson({ entries: [] });
    }
    if (pathname.endsWith("/section-span") && method === "GET") {
      return okJson({
        span: {
          start: 1,
          end: 1,
          label: "1. Derivatives",
          method: "running_header",
        },
      });
    }
    if (pathname.endsWith("/position")) {
      return okJson({
        locator: 1,
        source_anchor: "page:1",
        percentage: 0,
        updated_at: 2,
      });
    }

    // 5. Materials Library (Item 7)
    if (pathname === "/api/knowledge-bases/list") {
      return okJson({
        knowledge_bases: [
          {
            id: "account:kb:Calculus Textbook",
            name: "Calculus Textbook",
            is_default: true,
            status: "ready",
            metadata: { provider: "llamaindex" },
            statistics: { document_count: 1, raw_documents: 1, rag_provider: "llamaindex" },
          },
          {
            id: "account:kb:Mechanics Notes",
            name: "Mechanics Notes",
            status: "error",
            metadata: { provider: "llamaindex" },
            progress: { stage: "error", error_code: "auth_failed" },
            statistics: { document_count: 1, raw_documents: 1, rag_provider: "llamaindex" },
          },
        ],
      });
    }
    if (pathname === "/api/knowledge-bases/account%3Akb%3ACalculus%20Textbook/files" ||
        pathname === "/api/knowledge-bases/Calculus%20Textbook/files") {
      return okJson({
        files: [{ name: "Calculus_Vol1.pdf", size: 2048000, type: "file" }],
      });
    }
    if (pathname === "/api/knowledge-bases/account%3Akb%3AMechanics%20Notes/files" ||
        pathname === "/api/knowledge-bases/Mechanics%20Notes/files") {
      return okJson({
        files: [{ name: "Mechanics_Notes.pdf", size: 1024000, type: "file" }],
      });
    }
    if (pathname === "/api/reading/library/materials") {
      return okJson({
        materials: [
          {
            material_id: "mat-calc-1",
            filename: "Calculus_Vol1.pdf",
            title: "Calculus Vol 1",
            unit_count: 312,
            knowledge_base: "account:kb:Calculus Textbook",
            status: "ready",
          },
        ],
        counts: { total: 1 },
      });
    }
    if (pathname === "/api/knowledge-bases/rag-providers") {
      return okJson({
        providers: [
          { id: "llamaindex", name: "LlamaIndex", status: "ready", mode: "local" },
          { id: "lightrag", name: "LightRAG", status: "needs_setup", mode: "local" },
          { id: "graphrag", name: "GraphRAG", status: "not_installed", mode: "local" },
        ],
      });
    }

    // 6. Mastery Outline & Profile Progress (Items 5 & 8)
    if (pathname === "/api/mastery-paths/progress") {
      return okJson({
        summaries: [
          {
            book_id: MASTERY_PATH_ID,
            name: "Kinematics",
            modules_count: 1,
            kp_count: 2,
            current_stage: "learning",
            avg_mastery_pct: 75,
            updated_at: nowSec,
          },
        ],
        errors: [],
      });
    }
    if (pathname === `/api/mastery-paths/topics/${MASTERY_PATH_ID}`) {
      return okJson({
        path_id: MASTERY_PATH_ID,
        name: "高中物理运动学 $v = s / t$",
        metadata: { status: "active", goal: "掌握 $v = s / t$" },
        sources: [],
        path_revision: 1,
        learner_profile: null,
        session_count: 0,
        atlas_subject_id: "h_phys",
        placement_completed: true,
        reviews: [],
        updated_at: 100,
        next: {
          action: "detour_patch",
          knowledge_point_id: "kp_2",
          knowledge_point_name: "幂运算 $(-a)^n$",
          reason: "Continue",
          detour_depth: 1,
        },
        map: {
          name: "运动学基础 $v = s / t$",
          counts: { mastered: 1, learning: 1, new: 0, total: 2 },
          due_reviews: 0,
          complete: false,
          modules: [
            {
              id: "mod_1",
              name: "质点运动学 $v = s / t$ 与能量 $$E = mc^2$$",
              objective: "掌握速度公式 $v = s / t$ 与幂运算 $(-a)^n$。",
              order: 1,
              mastered: 1,
              total: 2,
              knowledge_points: [
                {
                  id: "kp_1",
                  name: "平均速度 $v = s / t$",
                  type: "concept",
                  module_name: "质点运动学 $v = s / t$",
                  status: "mastered",
                  gate: "quantitative",
                  mastered: true,
                  assessed_mastered: true,
                  mastery_source: "",
                  override_note: "",
                  mastery: 1,
                  threshold: 0.8,
                  attempts: [],
                  correct_count: 1,
                  explanation: "",
                  review: null,
                  evidence: [],
                  errors: [],
                },
                {
                  id: "kp_2",
                  name: "负底数幂 $(-a)^n$",
                  type: "concept",
                  module_name: "质点运动学 $v = s / t$",
                  prerequisite_ids: ["kp_1"],
                  status: "learning",
                  gate: "quantitative",
                  mastered: false,
                  assessed_mastered: false,
                  mastery_source: "",
                  override_note: "",
                  mastery: 0.5,
                  threshold: 0.8,
                  attempts: [],
                  correct_count: 0,
                  explanation: "",
                  review: null,
                  evidence: [],
                  errors: [],
                },
              ],
            },
          ],
        },
      });
    }
    if (pathname === `/api/mastery-paths/topics/${MASTERY_PATH_ID}/sessions`) {
      return okJson({ path_id: MASTERY_PATH_ID, sessions: [] });
    }
    if (pathname === "/api/mastery-paths/review-strategies") {
      return okJson({ strategies: [] });
    }
    const objMatch = pathname.match(
      new RegExp(`^/api/mastery-paths/progress/${MASTERY_PATH_ID}/objectives/([^/]+)$`),
    );
    if (objMatch) {
      const objectiveId = decodeURIComponent(objMatch[1]);
      return okJson({
        objective: {
          id: objectiveId,
          name: objectiveId === "kp_1" ? "平均速度" : "负底数幂",
          type: "concept",
          module_name: "质点运动学",
          status: "learning",
          gate: "quantitative",
          mastered: false,
          assessed_mastered: false,
          mastery_source: "",
          override_note: "",
          mastery: 0.5,
          threshold: 0.8,
          attempts: [],
          correct_count: 0,
          explanation: "",
          review: null,
          evidence: [],
          errors: [],
        },
      });
    }
    if (pathname === `/api/mastery-paths/progress/${MASTERY_PATH_ID}/board`) {
      return okJson({ modules: [] });
    }
    if (/^\/api\/mastery-paths\/progress\/[^/]+\/events$/.test(pathname)) {
      return okJson({ events: [] });
    }
    if (pathname === "/api/voice/capabilities") {
      return okJson({
        stt_configured: false,
        tts_configured: true,
        tts_free_fallback: true,
        active_tier: "os_native",
        local_pack_ready: false,
        offline_mode: false,
        os_native_available: true,
        stt_is_local: false,
        stt_provider_label: "",
        stt_tier: "browser_fallback",
      });
    }
    if (pathname === "/api/question-notebook/practice/pedagogy-mode") {
      if (method === "PUT") {
        return okJson({ mode: "auto" });
      }
      return okJson({ mode: "auto" });
    }
    if (/^\/api\/sessions\/[^/]+\/messages\/[^/]+\/events$/.test(pathname)) {
      return okJson({ events: [], total: 0, next_seq: null, complete: true });
    }
    const regionPatchesMatch = pathname.match(
      /^\/api\/reading\/materials\/([^/]+)\/pages\/([^/]+)\/region-patches$/,
    );
    if (regionPatchesMatch) {
      return okJson({
        material_id: decodeURIComponent(regionPatchesMatch[1]),
        locator: Number(regionPatchesMatch[2]) || 1,
        revision: 0,
        base_revision: 0,
        patches: [],
      });
    }

    // Fallback for any other non-GET/HEAD writes used during interactive assertions
    if (!["GET", "HEAD"].includes(method)) {
      return okJson({ ok: true });
    }

    return route.fallback();
  });
}

test.describe("Phase 2 UX Overhaul 4-Combo Acceptance Matrix", () => {
  for (const combo of COMBOS) {
    test(`Items 1-8 acceptance & layout health (${combo.name})`, async ({
      browser,
      baseURL,
    }) => {
      const context = await browser.newContext({
        baseURL,
        viewport: combo.viewport,
      });
      const state: MockState = {
        bgSessionDone: false,
        delaySettingsOnce: false,
        voicePackRetried: new Set<string>(),
      };
      await installPhase2Routes(context, combo.theme, state);

      const page = await context.newPage();
      const errors = attachErrorCollectors(page);

      await test.step("Items 3 & 5a: Chat UsageFooter & unclipped StudioAccountMenu portal", async () => {
        await page.goto(`/chat/${USAGE_SESSION_ID}`, { waitUntil: "domcontentloaded" });

        // Cold-start Gemini turn
        const coldTrigger = page
          .getByRole("button", { name: /1\.5K tokens/i })
          .first();
        await expect(coldTrigger).toBeVisible();
        await coldTrigger.click();
        const dialog = page.getByRole("dialog", { name: /Token usage/i });
        await expect(dialog).toContainText("300");
        await expect(dialog).toContainText(/0%/);
        await expect(page.getByTestId("usage-cold-cache-hint")).toBeVisible();
        await page.keyboard.press("Escape");

        // Unsupported channel turn
        const unsupportedTrigger = page
          .getByRole("button", { name: /500 tokens/i })
          .first();
        await unsupportedTrigger.click();
        const unsupportedDialog = page.getByRole("dialog", { name: /Token usage/i });
        await expect(unsupportedDialog).toContainText("—");
        await expect(page.getByTestId("usage-cold-cache-hint")).toHaveCount(0);
        await page.keyboard.press("Escape");

        // StudioAccountMenu portal unclipped check
        if (combo.viewport.width < 768) {
          await page
            .getByRole("button", { name: /Open navigation|打开导航/i })
            .click();
        }
        await page.getByTestId("studio-account-menu-trigger").click();
        const menu = page.getByTestId("studio-account-menu");
        await expect(menu).toBeVisible();
        const isBodyPortal = await menu.evaluate(
          (el) => el.parentElement === document.body,
        );
        expect(isBodyPortal).toBe(true);
        const menuBox = (await menu.boundingBox())!;
        expect(menuBox.x).toBeGreaterThanOrEqual(0);
        expect(menuBox.y).toBeGreaterThanOrEqual(0);
        expect(menuBox.x + menuBox.width).toBeLessThanOrEqual(
          combo.viewport.width,
        );
        expect(menuBox.y + menuBox.height).toBeLessThanOrEqual(
          combo.viewport.height,
        );
        await expect(
          page.getByTestId("studio-account-menu-profile-link"),
        ).toHaveAttribute("href", "/profile");
        await expect(menu.locator('a[href="/settings"]')).toHaveCount(0);
        await page.keyboard.press("Escape");

        await assertSurfaceHealth(page, `${combo.name}/chat-usage`, combo.theme, errors);
      });

      await test.step("Items 1a & 2a: Background task capsule & Reading PDF snip bar without asset-studio", async () => {
        // Register running task via Chat workspace
        await page.goto(`/chat/${BG_CHAT_SESSION_ID}`, {
          waitUntil: "domcontentloaded",
        });
        await expect(page.getByText("Derive the chain rule.")).toBeVisible();

        // Navigate client-side via WorkspaceSidebar session row so in-memory activeTasks survives
        if (combo.viewport.width < 768) {
          await page
            .getByRole("button", { name: /Open navigation|打开导航/i })
            .click();
        }
        await page
          .getByRole("button", { name: /Calculus Reading Session/i })
          .first()
          .click();
        await expect(page).toHaveURL(
          new RegExp(`/learning/reading/${READING_WS_ID}/sessions/${READING_SESSION_ID}`),
        );
        await expect(
          page.getByTestId("reading-background-tasks-capsule"),
        ).toBeVisible();

        const pdfPage = page.locator('[data-reader-unit="1"]');
        await expect(pdfPage).toBeVisible();
        await expect(
          pdfPage.locator("canvas[data-reader-pdf-painted]"),
        ).toBeVisible();

        const desktopSnipBtn = page.getByTestId("pdf-area-snip-toggle");
        const pageBox = (await pdfPage.boundingBox())!;
        const x1 = pageBox.x + pageBox.width * 0.2;
        const y1 = pageBox.y + pageBox.height * 0.15;
        const x2 = pageBox.x + pageBox.width * 0.7;
        const y2 = pageBox.y + pageBox.height * 0.45;

        if (await desktopSnipBtn.isVisible()) {
          await desktopSnipBtn.click();
          await page.mouse.move(x1, y1);
          await page.mouse.down();
          await page.mouse.move(x2, y2, { steps: 6 });
          await page.mouse.up();
        } else {
          await page.keyboard.down("Alt");
          await page.mouse.move(x1, y1);
          await page.mouse.down();
          await page.mouse.move(x2, y2, { steps: 6 });
          await page.mouse.up();
          await page.keyboard.up("Alt");
        }

        await expect(page.getByTestId("pdf-area-snip-bar")).toBeVisible();
        await expect(page.getByTestId("snip-to-studio-btn")).toHaveCount(0);
        await expect(page.getByTestId("snip-ask-companion")).toBeVisible();
        await page.getByTestId("snip-dismiss-btn").click();

        await assertSurfaceHealth(page, `${combo.name}/reading`, combo.theme, errors);
      });

      await test.step("Items 1b, 2b & 4: Settings General, Cross-Workspace Toast, AI Model Center, Routing, Usage, Sync & Redirects", async () => {
        // Navigate client-side via <Link href="/settings"> so BackgroundTaskMonitor
        // preserves in-memory activeTasks across (workspace) -> (settings)
        state.bgSessionDone = true;
        if (combo.viewport.width < 768) {
          await page
            .getByRole("button", { name: /Open navigation|打开导航/i })
            .click();
        }
        await expect(
          page.locator('.dt-studio-rail nav[aria-label] a'),
        ).toHaveCount(5);
        await page.locator('.dt-studio-rail a[href="/settings"]').first().click();
        await expect(page).toHaveURL(/\/settings\/general/);

        // Cross-workspace completion toast & one-click return
        const toastCard = page.locator(
          '[data-toast-viewport="true"] [data-toast-tone="success"]',
        );
        await expect(toastCard).toBeVisible({ timeout: 10_000 });
        await expect(toastCard.locator('[data-toast-action="true"]')).toBeVisible();

        // Item 1b: No showAllProTools / Zotero
        const learningProfile = page.getByTestId(
          "settings-learning-profile-section",
        );
        await expect(learningProfile).toBeVisible();
        await expect(learningProfile).not.toContainText(
          /Zotero|Paper Studio|科研工坊|显示全部专业与科研工具/i,
        );
        await expect(page.getByTestId("settings-cognitive-band-select")).toBeVisible();

        // Item 4: Minimal sound toggle & clean SettingsNav
        await expect(page.getByTestId("general-sound-section")).toBeVisible();
        await expect(page.getByTestId("general-sound-toggle")).toBeVisible();
        await expect(
          page.getByTestId("general-sound-volume-slider"),
        ).toBeVisible();

        if (combo.viewport.width >= 768) {
          await expect(
            page.getByTestId("settings-core-nav").locator("a"),
          ).toHaveCount(7);
          await expect(
            page.getByTestId("settings-advanced-drawer"),
          ).not.toHaveAttribute("open", "");
        }

        await assertSurfaceHealth(
          page,
          `${combo.name}/settings-general`,
          combo.theme,
          errors,
        );

        // Click toast return button -> navigates back to /chat/p2-bg-chat-1
        await toastCard.locator('[data-toast-action="true"]').click();
        await expect(page).toHaveURL(new RegExp(`/chat/${BG_CHAT_SESSION_ID}`));

        // /settings/llm with delayed /api/settings to prove no wizard flash
        state.delaySettingsOnce = true;
        await page.goto("/settings/llm", { waitUntil: "domcontentloaded" });
        await expect(page.getByTestId("settings-llm-page")).toBeVisible();
        await expect(page.getByTestId("llm-quick-connect-panel")).toHaveCount(0);
        await expect(page.locator('[data-testid*="funds"]')).toHaveCount(0);
        await expect(page.locator("body")).not.toContainText(
          /Funds and status|Provider status and funds/i,
        );
        await expect(page.getByRole("tablist").getByRole("tab")).toHaveCount(3);
        await expect(
          page.getByTestId("provider-advanced-connection"),
        ).not.toHaveAttribute("open", "");
        await expect(page.getByTestId("provider-models-panel")).toBeVisible();

        await page.getByTestId("provider-test-connection-btn").click();
        await expect(
          page.getByTestId("provider-test-connection-status"),
        ).toContainText(/Connected · \d+ms|已连通 · \d+ms/);

        // Open embedded wizard and verify no sample tab & smart paste pinned
        await page.getByTestId("llm-quick-connect-toggle").click();
        await expect(page.getByTestId("first-run-model-wizard")).toBeVisible();
        await expect(page.getByTestId("llm-quick-connect-toggle")).toHaveCount(0);
        await expect(page.getByTestId("wizard-tab-sample")).toHaveCount(0);
        await expect(page.getByTestId("wizard-apikey-input")).toBeVisible();
        await expect(page.getByTestId("wizard-claim-grid-section")).toBeVisible();
        await expect(page.getByTestId("wizard-claim-grid-footnote")).toBeVisible();
        await page
          .getByTestId("first-run-model-wizard")
          .getByRole("button", { name: /^(Close|关闭)$/i })
          .click();
        await expect(page.getByTestId("llm-quick-connect-panel")).toHaveCount(0);
        await expect(page.getByTestId("llm-quick-connect-toggle")).toBeVisible();

        await page.screenshot({
          path: test.info().outputPath(`${combo.name}-settings-llm.png`),
        });
        await assertSurfaceHealth(
          page,
          `${combo.name}/settings-llm`,
          combo.theme,
          errors,
        );

        // /settings/routing
        await page.goto("/settings/routing", { waitUntil: "domcontentloaded" });
        await expect(page.getByTestId("routing-strategy-radiogroup")).toBeVisible();
        await expect(page.getByTestId("routing-single-summary")).toBeVisible();
        await expect(page.getByTestId("routing-scenarios-grid")).toHaveCount(0);
        await page.getByTestId("routing-strategy-card-custom").click();
        await expect(page.getByTestId("routing-scenarios-grid")).toBeVisible();
        await expect(
          page.getByTestId("routing-advanced-drawer"),
        ).not.toHaveAttribute("open", "");
        const routingText = await page
          .getByTestId("routing-settings-section")
          .innerText();
        expect(routingText).not.toMatch(RAW_ROUTING_SNAKE_RE);
        await assertSurfaceHealth(
          page,
          `${combo.name}/settings-routing`,
          combo.theme,
          errors,
        );

        // /settings/usage
        await page.goto("/settings/usage", { waitUntil: "domcontentloaded" });
        await expect(page.getByTestId("usage-summary-reasoning")).toContainText(
          "300",
        );
        await expect(page.getByTestId("usage-summary-cache-rate")).toHaveText(
          "0%",
        );
        await expect(page.getByTestId("usage-summary-cold-cache")).toBeVisible();
        const gptRow = page.locator("tr", { hasText: "gpt-4o-mini" });
        await expect(gptRow).toContainText("—");
        await assertSurfaceHealth(
          page,
          `${combo.name}/settings-usage`,
          combo.theme,
          errors,
        );

        // /settings/sync (WebDAV only)
        await page.goto("/settings/sync", { waitUntil: "domcontentloaded" });
        await expect(page.getByTestId("settings-sync-page")).toBeVisible();
        await expect(page.locator("body")).not.toContainText(
          /Bark|Feishu|飞书|WeChat|微信/i,
        );
        await assertSurfaceHealth(
          page,
          `${combo.name}/settings-sync`,
          combo.theme,
          errors,
        );

        // Legacy redirects
        await page.goto("/settings/connections", { waitUntil: "domcontentloaded" });
        await expect(page).toHaveURL(/\/settings\/llm(?:\?|$)/);
        await page.waitForLoadState("networkidle");
        await page.goto("/settings/embedding", { waitUntil: "domcontentloaded" });
        await expect(page).toHaveURL(/\/settings\/llm\?(?:.*&)?service=embedding/);
        await page.waitForLoadState("networkidle");
        await page.goto("/settings/task-models", { waitUntil: "domcontentloaded" });
        await expect(page).toHaveURL(/\/settings\/routing(?:\?|$)/);
        await page.waitForLoadState("networkidle");
        await page.goto("/settings/sound", { waitUntil: "domcontentloaded" });
        await expect(page).toHaveURL(/\/settings\/general(?:\?|$)/);
        await page.waitForLoadState("networkidle");
      });

      await test.step("Item 5b: Standalone Scholar Profile (/profile)", async () => {
        await page.goto("/profile", { waitUntil: "domcontentloaded" });
        await expect(page).toHaveURL(/\/profile(?:\?|$)/);
        await expect(page.getByTestId("profile-identity-hero")).toBeVisible();
        await expect(page.getByTestId("profile-display-name")).toBeVisible();
        await expect(page.getByTestId("profile-avatar-studio")).toBeVisible();
        await expect(page.getByTestId("profile-mastery-overview")).toBeVisible();
        await expect(page.getByTestId("profile-data-sovereignty")).toBeVisible();
        await expect(page.getByTestId("profile-local-switcher-slot")).toBeVisible();
        await expect(page.getByTestId("profile-auth-session-card")).toHaveCount(
          0,
        );
        await expect(page.locator('input[type="password"]')).toHaveCount(0);
        await assertSurfaceHealth(page, `${combo.name}/profile`, combo.theme, errors);
      });

      await test.step("Item 6: /settings/voice LocalVoicePacksCard error surfacing & Retry", async () => {
        await page.goto("/settings/voice", { waitUntil: "domcontentloaded" });
        await expect(page.getByTestId("local-voice-packs-card")).toBeVisible();

        const alert1 = page.getByTestId("local-voice-pack-error-kokoro_v1_1_zh");
        await expect(alert1).toHaveAttribute("role", "alert");
        await expect(alert1).not.toContainText("offline_mode");

        const alert2 = page.getByTestId("local-voice-pack-error-kokoro_v1_1_en");
        await expect(alert2).toHaveAttribute("role", "alert");
        await expect(alert2).not.toContainText("sha256_mismatch");

        const retryBtn2 = page.getByTestId("local-voice-pack-retry-kokoro_v1_1_en");
        await expect(retryBtn2).toBeVisible();
        await retryBtn2.click();
        await expect(alert2).toHaveCount(0);

        await assertSurfaceHealth(
          page,
          `${combo.name}/settings-voice`,
          combo.theme,
          errors,
        );
      });

      await test.step("Item 7: Materials Library (/knowledge-bases) & Knowledge Engines Fold", async () => {
        await page.goto("/knowledge-bases", { waitUntil: "domcontentloaded" });
        await expect(
          page.locator(
            'img[src*="llamaindex.png"], img[src*="lightrag.jpg"], img[src*="graphrag.png"]',
          ),
        ).toHaveCount(0);
        await expect(page.getByTestId("materials-import-btn")).toBeVisible();
        await expect(page.getByTestId("materials-drop-banner")).toBeVisible();
        await expect(page.getByTestId("materials-filter-all")).toBeVisible();
        await expect(page.getByTestId("materials-filter-u_calc")).toBeVisible();
        await expect(page.getByTestId("materials-search-input")).toBeVisible();

        const mathCard = page.getByTestId(
          "textbook-work-card-account:kb:Calculus Textbook",
        );
        await expect(mathCard).toContainText("Calculus_Vol1.pdf");
        await expect(mathCard).toContainText(/312/);
        await expect(
          page.getByTestId("work-card-read-account:kb:Calculus Textbook"),
        ).toBeVisible();
        await expect(
          page.getByTestId("work-card-ask-account:kb:Calculus Textbook"),
        ).toBeVisible();
        await expect(
          page.getByTestId("work-card-manage-account:kb:Calculus Textbook"),
        ).toBeVisible();

        if (combo.viewport.width >= 768) {
          await expect(page.locator('nav.dt-page-bar[data-exact="true"]')).toBeVisible();
          await expect(
            page.locator('nav.dt-page-bar .dt-page-bar-actions [data-testid="materials-import-btn"]'),
          ).toBeVisible();
        }

        await page.screenshot({
          path: test.info().outputPath(`${combo.name}-materials-library.png`),
        });
        await assertSurfaceHealth(
          page,
          `${combo.name}/knowledge-bases`,
          combo.theme,
          errors,
        );

        await page.goto("/knowledge-bases?section=engines", {
          waitUntil: "domcontentloaded",
        });
        await expect(page).toHaveURL(/\/settings\/knowledge\?(?:.*&)?advanced=engines/);
        await expect(
          page.getByTestId("settings-knowledge-engines-fold"),
        ).toHaveAttribute("open", "");
        await expect(page.getByTestId("retrieval-engines-panel")).toBeVisible();

        await page.goto("/settings/knowledge", { waitUntil: "domcontentloaded" });
        await expect(
          page.getByTestId("settings-knowledge-engines-fold"),
        ).not.toHaveAttribute("open", "");
        await assertSurfaceHealth(
          page,
          `${combo.name}/settings-knowledge`,
          combo.theme,
          errors,
        );
      });

      await test.step("Item 8: ModuleOutline 0-leak 4x toggle, KaTeX rendering & HS h_math/h_phys catalog", async () => {
        await page.goto(`/learning/mastery/${MASTERY_PATH_ID}`, {
          waitUntil: "domcontentloaded",
        });
        const outline = page.locator("#mastery-outline-start");
        await expect(outline).toBeVisible();
        expect(await outline.locator(".katex").count()).toBeGreaterThanOrEqual(4);

        const kp2Row = outline
          .locator("button.dt-panel-row", { hasText: "负底数幂" })
          .first();
        for (let cycle = 0; cycle < 4; cycle += 1) {
          await kp2Row.click();
          await expect(kp2Row).toHaveAttribute("aria-pressed", "true");
          await expect(outline.locator("figure")).toHaveCount(1);
          await expect(outline.locator("aside.dt-outline-drawer")).toHaveCount(1);

          await kp2Row.click();
          await expect(kp2Row).toHaveAttribute("aria-pressed", "false");
          await expect(outline.locator("figure")).toHaveCount(0);
          await expect(outline.locator("aside.dt-outline-drawer")).toHaveCount(0);
        }

        if (combo.viewport.width >= 768) {
          await expect(page.locator("nav.dt-page-bar")).toBeVisible();
        } else {
          await expect(page.locator(".dt-crumb-sep")).toHaveCount(0);
        }

        const layoutChecks = await page.evaluate(() => {
          const head = document.querySelector(".dt-outline-module-head");
          const headRect = head?.getBoundingClientRect();
          const clippedChildren = head && headRect
            ? Array.from(head.children).filter((el) => {
                const r = el.getBoundingClientRect();
                return r.width > 0 && (r.right > headRect.right + 1 || r.right > window.innerWidth + 1);
              }).length
            : 0;
          const nextUp = document.querySelector(".dt-next-up")?.getBoundingClientRect();
          const panels = Array.from(document.querySelectorAll(".dt-panel")).map((p) =>
            p.getBoundingClientRect(),
          );
          const overlapsPanel = nextUp
            ? panels.some(
                (p) =>
                  nextUp.bottom > p.top + 1 &&
                  nextUp.top < p.bottom - 1 &&
                  nextUp.right > p.left + 1 &&
                  nextUp.left < p.right - 1,
              )
            : false;
          return { clippedChildren, overlapsPanel };
        });
        expect(
          layoutChecks.clippedChildren,
          `${combo.name}/mastery-outline: clipped module header children`,
        ).toBe(0);
        expect(
          layoutChecks.overlapsPanel,
          `${combo.name}/mastery-outline: .dt-next-up overlaps .dt-panel`,
        ).toBe(false);

        await page.screenshot({
          path: test.info().outputPath(`${combo.name}-mastery-outline.png`),
        });
        await assertSurfaceHealth(
          page,
          `${combo.name}/mastery-outline`,
          combo.theme,
          errors,
          { checkRawMath: true },
        );

        await page.goto("/learning/new", { waitUntil: "domcontentloaded" });
        await expect(page.getByTestId("stem-band-group-high_school")).toBeVisible();
        const hMath = page.getByTestId("stem-subject-card-h_math");
        await expect(hMath).toContainText("14");
        await expect(hMath).toContainText("454");
        const hPhys = page.getByTestId("stem-subject-card-h_phys");
        await expect(hPhys).toContainText("13");
        await expect(hPhys).toContainText("435");

        await assertSurfaceHealth(
          page,
          `${combo.name}/learning-new`,
          combo.theme,
          errors,
          { checkRawMath: true },
        );
      });

      await context.close();
    });
  }
});
