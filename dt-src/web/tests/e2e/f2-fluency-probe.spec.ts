import { expect, test, type BrowserContext, type Page, type Route } from "@playwright/test";
import { sourceModuleInventory } from "./fixtures/modules";

const WEB_BASE = process.env.WEB_BASE_URL || "http://127.0.0.1:13782";
const API_BASE = process.env.F2_API_BASE_URL || "http://127.0.0.1:18001";

function assertIsolatedPort(urlStr: string, label: string): void {
  const parsed = new URL(urlStr);
  const port = parsed.port || (parsed.protocol === "https:" ? "443" : "80");
  if (port === "8001" || port === "3782") {
    throw new Error(`Refusing to run ${label} against protected live desktop port ${port}`);
  }
}

assertIsolatedPort(WEB_BASE, "WEB_BASE_URL");
assertIsolatedPort(API_BASE, "F2_API_BASE_URL");

const CHAT_SESSION_ID = "f2-probe-chat";
const MATERIAL_ID = "mat_calc_14";
const BOOK_ROOT_KEY = `books/thomas-calculus_11223344/_book`;
const BOOK_SEC1_KEY = `books/thomas-calculus_11223344/sec_1_1`;
const BOOK_SEC2_KEY = `books/thomas-calculus_11223344/sec_1_2`;

interface ProbeGuards {
  assertClean: (label: string, opts?: { assertTotalCls?: boolean }) => Promise<{ totalCls: number; surfaceCls: number }>;
  readCls: () => Promise<number>;
  readSurfaceCls: () => Promise<number>;
  resetSurfaceCls: () => Promise<void>;
  capturePageCls: () => Promise<void>;
  assertZeroBareDollar: (label: string) => Promise<void>;
  notFoundUrls: string[];
}

async function installClsObserver(page: Page): Promise<void> {
  await page.addInitScript(() => {
    const win = window as unknown as {
      __f2ClsTotal?: number;
      __f2ClsSurface?: number;
    };
    win.__f2ClsTotal = 0;
    win.__f2ClsSurface = 0;
    try {
      const po = new PerformanceObserver((list) => {
        for (const entry of list.getEntries()) {
          const shift = entry as PerformanceEntry & {
            value?: number;
            hadRecentInput?: boolean;
          };
          if (!shift.hadRecentInput && typeof shift.value === "number") {
            win.__f2ClsTotal = (win.__f2ClsTotal ?? 0) + shift.value;
            win.__f2ClsSurface = (win.__f2ClsSurface ?? 0) + shift.value;
          }
        }
      });
      po.observe({ type: "layout-shift", buffered: true });
    } catch {
      /* layout-shift unsupported */
    }
  });
}

function attachGuards(page: Page): ProbeGuards {
  const consoleErrors: string[] = [];
  const pageErrors: string[] = [];
  const notFoundUrls: string[] = [];
  let accumulatedSurfaceCls = 0;

  page.on("console", (msg) => {
    if (msg.type() === "error") {
      consoleErrors.push(msg.text());
    }
  });
  page.on("pageerror", (err) => {
    pageErrors.push(err.message);
  });
  page.on("response", (res) => {
    if (res.status() === 404) {
      notFoundUrls.push(`${res.request().method()} ${res.url()}`);
    }
  });

  const readTotalRaw = () =>
    page.evaluate(() => {
      const win = window as unknown as { __f2ClsTotal?: number };
      return typeof win.__f2ClsTotal === "number" ? win.__f2ClsTotal : 0;
    });

  const readSurfaceRaw = () =>
    page.evaluate(() => {
      const win = window as unknown as { __f2ClsSurface?: number };
      return typeof win.__f2ClsSurface === "number" ? win.__f2ClsSurface : 0;
    });

  return {
    notFoundUrls,
    async readCls() {
      return readTotalRaw();
    },
    async readSurfaceCls() {
      const current = await readSurfaceRaw();
      return accumulatedSurfaceCls + current;
    },
    async resetSurfaceCls() {
      await page.waitForLoadState("networkidle").catch(() => {});
      await expect(page.locator("[data-context-guide]")).toBeAttached({ timeout: 5000 });
      await page.evaluate(
        () =>
          new Promise<void>((resolve) => {
            requestAnimationFrame(() =>
              requestAnimationFrame(() => {
                const win = window as unknown as { __f2ClsSurface?: number };
                win.__f2ClsSurface = 0;
                resolve();
              }),
            );
          }),
      );
    },
    async capturePageCls() {
      accumulatedSurfaceCls += await readSurfaceRaw();
    },
    async assertZeroBareDollar(label: string) {
      const leaks = await page.evaluate(() => {
        const hits: string[] = [];
        const containers = document.querySelectorAll<HTMLElement>(
          ".md-renderer, [data-testid='wiki-page-viewer'], [data-testid='question-stem']",
        );
        for (const container of containers) {
          const walker = document.createTreeWalker(container, NodeFilter.SHOW_TEXT);
          let node = walker.nextNode();
          while (node) {
            const parent = node.parentElement;
            if (
              parent &&
              !parent.closest(".katex, .katex-display, code, pre, script, style, textarea, input")
            ) {
              const text = node.textContent ?? "";
              if (/\$[^$\n]+\$|\$\$[\s\S]*?\$\$/.test(text)) {
                hits.push(text.slice(0, 80));
                if (hits.length >= 5) break;
              }
            }
            node = walker.nextNode();
          }
          if (hits.length >= 5) break;
        }
        return hits;
      });
      expect(leaks, `${label}: bare $ KaTeX delimiter leaks`).toEqual([]);
    },
    async assertClean(label: string, opts?: { assertTotalCls?: boolean }) {
      expect(pageErrors, `${label}: pageerror`).toEqual([]);
      expect(consoleErrors, `${label}: console.error`).toEqual([]);
      expect(notFoundUrls, `${label}: unexpected 404 responses`).toEqual([]);
      const totalCls = await this.readCls();
      const surfaceCls = await this.readSurfaceCls();
      if (opts?.assertTotalCls ?? true) {
        expect(totalCls, `${label}: totalCls (${totalCls}) must stay < 0.02`).toBeLessThan(0.02);
      }
      expect(surfaceCls, `${label}: surfaceCls (${surfaceCls}) must stay < 0.02`).toBeLessThan(0.02);
      return { totalCls, surfaceCls };
    },
  };
}

interface ProbeOptions {
  theme: "light" | "dark";
  delayDiagnosisMs?: number;
  onApiHit?: (method: string, pathname: string, searchParams: URLSearchParams) => void;
}

async function installF2ProbeRoutes(context: BrowserContext, options: ProbeOptions): Promise<void> {
  const { theme, delayDiagnosisMs = 0, onApiHit } = options;

  await context.routeWebSocket("**/ws*", (socket) => socket.close());
  await context.addInitScript(
    ({ activeTheme }) => {
      localStorage.setItem("deeptutor-theme", activeTheme);
      localStorage.setItem("deeptutor-language", "en");
      localStorage.setItem("deeptutor-response-language", "en");
      localStorage.setItem("lucern-composer-pet", "on");
    },
    { activeTheme: theme },
  );

  const json = (route: Route, payload: unknown, status = 200) =>
    route.fulfill({ status, json: payload });

  const bookSections = [
    {
      page_key: BOOK_SEC1_KEY,
      title: "Chapter 1 Limits and Continuity",
      level: 1,
      locator_from: 1,
      locator_to: 1,
    },
    {
      page_key: BOOK_SEC2_KEY,
      title: "1.1 Rates of Change and Tangents",
      level: 2,
      locator_from: 2,
      locator_to: 6,
    },
  ];

  const baseSubjects = [
    {
      subject_id: "h_math",
      title: "High School Math",
      grade_band: "high_school",
      kc_count: 30,
      compiled_count: 0,
      stale_count: 0,
      pages: [],
    },
    {
      subject_id: "h_phys",
      title: "High School Physics",
      grade_band: "high_school",
      kc_count: 24,
      compiled_count: 1,
      stale_count: 0,
      pages: [
        {
          page_key: "subjects/h_phys/h_phys.m1.k1",
          title: "Newton's Second Law",
          page_kind: "subject_kc",
          subject_id: "h_phys",
          atlas_kc_id: "h_phys.m1.k1",
          section_key: "Mechanics",
          compiled_rev: 1,
          lint_status: "clean",
          open_lint_count: 0,
          has_user_edits: false,
          source_count: 1,
        },
      ],
    },
  ];

  const reviewOverview = {
    timezone: "UTC",
    total_cards: 6,
    total_due: 2,
    total_overdue: 1,
    uncategorized_count: 0,
    backfill_pending: false,
    unavailable_workspaces: [],
    stem_groups: {
      junior_high: [],
      high_school: [
        {
          subject_id: "h_phys",
          grade_band: "high_school",
          track: "stem",
          name: "High School Physics",
          activated: true,
          linked_path_id: "path_h_phys",
          content_workspace_id: "",
          total_kcs: 24,
          covered_kcs: 6,
          total_cards: 6,
          due_count: 2,
          overdue_count: 1,
          unresolved_mistakes: 1,
          leech_count: 0,
          avg_mastery_pct: 64,
          avg_retrievability_pct: 82,
          modules: [],
        },
      ],
      university: [],
    },
    custom_subjects: [],
  };

  const reviewSummary = {
    total: 6,
    mistakes: 1,
    due: 2,
    overdue: 1,
    reviewed_today: 1,
    next_due_at: null,
    day_end: 2000,
    timezone: "UTC",
    daily_budget: 20,
    avg_retrievability: 0.82,
    projected_retrievability: 0.89,
  };

  const makeQuestion = (id: number) => ({
    entry: {
      id,
      session_id: "s1",
      session_title: "Mechanics",
      turn_id: "",
      question_id: `q_${id}`,
      question:
        id === 101
          ? "Card 101: Compute net force for $m = 2\\,\\mathrm{kg}$ and $a = 3\\,\\mathrm{m/s^2}$."
          : "Card 102: Evaluate kinetic energy $E_k = \\frac{1}{2}mv^2$ when $m = 2, v = 4$.",
      question_type: "short_answer",
      options: {},
      difficulty: "medium",
      user_answer: "",
      source: "deep_question",
      material_id: "",
      material_title: "",
      section_id: "",
      section_title: "",
      score_trend: "new",
      is_correct: false,
      resolved: false,
      bookmarked: false,
      followup_session_id: "",
      created_at: 100,
      updated_at: 100,
    },
    state: {
      version: 1,
      review_count: 0,
      is_mistake: false,
      due_at: 100,
    },
  });

  await context.route("**/api/**", async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    const pathname = url.pathname;
    onApiHit?.(req.method(), pathname, url.searchParams);

    const ui = { theme, language: "en", response_language: "en", chat_response_timeout: 300 };

    if (pathname === "/api/modules") return json(route, sourceModuleInventory);
    if (pathname === "/api/auth/status") {
      return json(route, { enabled: false, authenticated: true, role: "admin", user_id: "f2-probe" });
    }
    if (pathname === "/api/settings/ui") return json(route, ui);
    if (pathname === "/api/settings/page-customization") {
      return json(route, {
        chat: {
          hidden_modes: [],
          controls: { skills: true, mcp: true, partners: true, preferences: true, voice: true },
          starters: {},
        },
        learning: { hidden_features: [] },
      });
    }
    if (pathname === "/api/settings") {
      return json(route, {
        ui,
        catalog: { version: 1, connections: [], services: {} },
        providers: {},
        connection_targets: [],
      });
    }
    if (pathname === "/api/settings/llm-options") {
      return json(route, {
        active: { profile_id: "probe", model_id: "local" },
        options: [
          {
            profile_id: "probe",
            model_id: "local",
            profile_name: "Local",
            model_name: "Local Model",
            model: "local",
            provider: "local",
            is_active_default: true,
          },
        ],
      });
    }
    if (pathname === "/api/settings/workspace/registrations") return json(route, { workspaces: [] });
    if (pathname === "/api/settings/workspace/resources") {
      return json(route, { skills: [], mcp: [], knowledge_bases: [] });
    }
    if (pathname === "/api/settings/readiness") {
      return json(route, { schema_version: "deeptutor.settings-readiness/v2", ok: true, summary: {}, rows: [], notices: [] });
    }
    if (pathname === "/api/settings/chat-starters") {
      return json(route, { settings: { trace_count: 5 }, bounds: { trace_count: { min: 1, max: 50 } } });
    }
    if (pathname === "/api/system/status") return json(route, { backend: { status: "online" } });
    if (pathname === "/api/system/runtime") {
      return json(route, { worker_id: "f2-probe", worker_count: 1, coordination_mode: "memory" });
    }

    if (pathname === "/api/sessions") {
      return json(route, {
        sessions: [
          {
            id: CHAT_SESSION_ID,
            session_id: CHAT_SESSION_ID,
            title: "F2 Callout & KaTeX Probe",
            status: "idle",
            created_at: 100,
            updated_at: 200,
          },
        ],
      });
    }
    if (pathname === "/api/sessions/capabilities") return json(route, { supports_delete: true });
    if (pathname === `/api/sessions/${CHAT_SESSION_ID}`) {
      return json(route, {
        id: CHAT_SESSION_ID,
        session_id: CHAT_SESSION_ID,
        title: "F2 Callout & KaTeX Probe",
        status: "idle",
        created_at: 100,
        updated_at: 200,
        preferences: { capability: "chat", language: "en" },
        active_turns: [],
        leaf_message_id: 2,
        selected_leaf_message_id: 2,
        messages: [
          {
            id: 1,
            session_id: CHAT_SESSION_ID,
            role: "user",
            content: "Explain energy conservation and common pitfalls.",
            capability: "chat",
            events: [],
            attachments: [],
            metadata: {},
            created_at: 100,
            parent_message_id: null,
          },
          {
            id: 2,
            session_id: CHAT_SESSION_ID,
            role: "assistant",
            content: [
              "[!KEY] Energy conservation holds for isolated systems with $E = mc^2$.",
              "",
              "[!WARN] Do not forget friction losses when evaluating $\\int_0^1 x^2\\,dx = \\frac{1}{3}$.",
            ].join("\n"),
            capability: "chat",
            events: [],
            attachments: [],
            metadata: {},
            created_at: 105,
            parent_message_id: 1,
          },
        ],
      });
    }

    if (pathname === "/api/question-notebook/practice/workbench-bootstrap") {
      return json(route, {
        subjects_overview: reviewOverview,
        practice_summary: reviewSummary,
        staged_cards: {
          items: [],
          auto_enqueued_items: [],
          auto_enqueued_count: 0,
          pending_count: 0,
          accepted_count: 0,
          discarded_count: 0,
          acceptance_rate_pct: null,
        },
        today_queue: {
          total_due: 2,
          daily_budget: 20,
          estimated_minutes: 5,
          breakdown: { practice: 2, mastery: 0, sprint: 0 },
          items: [
            {
              kind: "practice",
              id: "101",
              kc_id: "h_phys.m1.k1",
              kc_label: "Newton's 2nd Law",
              title: "Net force",
              subtitle: "Mechanics",
              retrievability: 0.78,
              p_mastery: 0.65,
              href: "/learning/practice?question=101",
            },
            {
              kind: "practice",
              id: "102",
              kc_id: "h_phys.m1.k2",
              kc_label: "Kinetic Energy",
              title: "Energy evaluation",
              subtitle: "Mechanics",
              retrievability: 0.72,
              p_mastery: 0.58,
              href: "/learning/practice?question=102",
            },
          ],
          kc_mastery_summary: [],
        },
        reminder_prefs: {
          enabled: false,
          reminder_time: "20:00",
          asked_once: true,
          timezone: "UTC",
          calendar_event_id: "",
          updated_at: 1,
        },
      });
    }
    if (pathname === "/api/question-notebook/practice/daily-session/prepare") {
      return json(route, {
        entry_ids: [101, 102],
        questions: [makeQuestion(101), makeQuestion(102)],
        counts: { practice: 2, mastery: 0, sprint: 0 },
        total_due: 2,
        daily_budget: 20,
        phase2_new_lesson: null,
      });
    }
    if (pathname === "/api/question-notebook/practice/questions/101") return json(route, makeQuestion(101));
    if (pathname === "/api/question-notebook/practice/questions/102") return json(route, makeQuestion(102));
    if (pathname.endsWith("/appeals")) return json(route, []);
    if (pathname === "/api/question-notebook/practice/momentum") {
      return json(route, { comboCount: 0, shieldAvailable: false, momentumTotal: 0, redeemedBounties: 0 });
    }
    if (pathname.startsWith("/api/question-notebook/practice/subjects/") && pathname.endsWith("/diagnosis")) {
      if (delayDiagnosisMs > 0) {
        await new Promise((resolve) => setTimeout(resolve, delayDiagnosisMs));
      }
      return json(route, {
        subject_id: "h_phys",
        subject_name: "High School Physics",
        grade_band: "high_school",
        days: 30,
        kpis: {
          covered_kcs: 6,
          total_kcs: 24,
          avg_mastery_pct: 64,
          avg_r_pct: 82,
          independent_accuracy_pct: 75,
          independent_graded: 8,
          due_count: 2,
          unresolved_mistakes: 1,
          leech_count: 0,
        },
        modules: [],
        top_misconceptions: [],
        prereq_root_causes: [],
        daily_trend: [],
      });
    }
    if (pathname === "/api/question-notebook/practice/closed-book-retests") {
      return json(route, { count: 0, retests: [] });
    }
    if (pathname === "/api/practice/closed-book/retests") {
      return json(route, { synergy_id: "f2-probe", count: 0, retests: [] });
    }
    if (pathname === "/api/question-notebook/practice/closed-loop/stats") {
      return json(route, {
        pedagogy_mode: "direct",
        mastered_kcs: 0,
        total_kcs: 0,
        active_days: 0,
        current_streak: 0,
      });
    }
    if (pathname === "/api/question-notebook/practice/inbox") {
      return json(route, {
        leech_count: 0,
        leeches: [],
        over_daily_soft_cap: false,
        advisory: "",
      });
    }
    if (pathname === "/api/question-notebook/practice/study-target") {
      return json(route, { daily_target: 20, completed_today: 1, remaining_today: 19 });
    }
    if (pathname === "/api/question-notebook/practice/reminder-prefs") {
      return json(route, {
        enabled: false,
        reminder_time: "20:00",
        asked_once: true,
        timezone: "UTC",
        calendar_event_id: "",
        updated_at: 1,
      });
    }
    if (pathname === "/api/question-notebook/practice/kc/registry") {
      return json(route, { items: [], total: 0 });
    }
    if (pathname === "/api/question-notebook/practice/history") {
      return json(route, { items: [], total: 0 });
    }
    if (pathname === "/api/question-notebook/stats") {
      return json(route, { total: 6, due: 2, overdue: 1, reviewed_today: 1 });
    }
    if (pathname === "/api/question-notebook/practice/evidence/summary") {
      return json(route, { total_items: 0, mastered_items: 0, items: [] });
    }
    if (pathname === "/api/question-notebook/practice/evidence/batch") {
      return json(route, { items: {} });
    }
    if (pathname.endsWith("/evidence")) {
      return json(route, { entry_id: 101, events: [], summary: null });
    }
    if (pathname.endsWith("/hint-state")) {
      return json(route, { revealed_level: 0, max_level: 3, answer_revealed: false });
    }

    if (pathname === "/api/wiki/tree") {
      const requestedSubject = url.searchParams.get("subject_id");
      const subjects =
        requestedSubject === "h_math"
          ? [
              {
                subject_id: "h_math",
                title: "High School Math",
                grade_band: "high_school",
                kc_count: 30,
                compiled_count: 0,
                stale_count: 0,
                pages: [
                  {
                    page_key: "subjects/h_math/h_math.m1.k1",
                    title: "Sets and Functions",
                    page_kind: "subject_kc",
                    subject_id: "h_math",
                    atlas_kc_id: "h_math.m1.k1",
                    section_key: "Unit 1",
                    compiled_rev: 0,
                    lint_status: "clean",
                    open_lint_count: 0,
                    has_user_edits: false,
                    source_count: 0,
                  },
                ],
              },
            ]
          : baseSubjects;
      return json(route, {
        special_pages: [
          {
            page_key: "index",
            title: "Wiki Overview",
            page_kind: "index",
            subject_id: "",
            atlas_kc_id: "",
            section_key: "",
            compiled_rev: 1,
            lint_status: "clean",
            open_lint_count: 0,
            has_user_edits: false,
            source_count: 1,
          },
          {
            page_key: "errors/index",
            title: "Mistake Index",
            page_kind: "errors_index",
            subject_id: "",
            atlas_kc_id: "",
            section_key: "",
            compiled_rev: 1,
            lint_status: "clean",
            open_lint_count: 0,
            has_user_edits: false,
            source_count: 1,
          },
        ],
        subjects,
        books: [
          {
            material_id: MATERIAL_ID,
            title: "Thomas Calculus",
            book_root_key: BOOK_ROOT_KEY,
            section_count: 2,
            sections: bookSections,
          },
        ],
        total_pages: 4,
        open_lint_count: 0,
      });
    }

    if (pathname.startsWith("/api/wiki/pages/")) {
      const pageKey = decodeURIComponent(pathname.slice("/api/wiki/pages/".length));
      const pageBase = {
        user_section_md: "",
        user_section_hash: "h0",
        anchors: [],
        pending_revisions: [],
        recent_revisions: [],
        lint_findings: [],
        honest_mastery: {
          epistemic_tier: "learning",
          retrievability: 0.8,
          readonly_notice: "Read-only view.",
        },
      };
      if (pageKey === "errors/index") {
        return json(route, {
          ...pageBase,
          page_meta: {
            page_key: "errors/index",
            title: "Mistake Index",
            page_kind: "errors_index",
            subject_id: "",
            atlas_kc_id: "",
            material_id: "",
            compiled_rev: 1,
            lint_status: "clean",
          },
          compiled_md:
            "## Mistake Index\n\n- [[books/thomas-calculus_11223344/_book|Thomas Calculus]] — Find $\\lim_{x \\to 0} \\frac{\\sin x}{x}$.\n",
          blocks: [
            {
              block_id: "errors",
              title: "Mistakes",
              markdown:
                "- [[books/thomas-calculus_11223344/_book|Thomas Calculus]] — Find $\\lim_{x \\to 0} \\frac{\\sin x}{x}$.",
              readonly: true,
            },
          ],
        });
      }
      if (pageKey === BOOK_ROOT_KEY) {
        return json(route, {
          ...pageBase,
          page_meta: {
            page_key: BOOK_ROOT_KEY,
            title: "Thomas Calculus",
            page_kind: "book_root",
            subject_id: "",
            atlas_kc_id: "",
            material_id: MATERIAL_ID,
            compiled_rev: 1,
            lint_status: "clean",
          },
          compiled_md: [
            `- [[${BOOK_SEC1_KEY}|Chapter 1 Limits and Continuity]] \`p.1\``,
            `- [[${BOOK_SEC2_KEY}|1.1 Rates of Change and Tangents]] \`p.2-6\``,
          ].join("\n"),
          blocks: [],
        });
      }
      if (pageKey === BOOK_SEC1_KEY || pageKey === BOOK_SEC2_KEY) {
        const title =
          pageKey === BOOK_SEC1_KEY
            ? "Chapter 1 Limits and Continuity"
            : "1.1 Rates of Change and Tangents";
        return json(route, {
          ...pageBase,
          page_meta: {
            page_key: pageKey,
            title,
            page_kind: "book_section",
            subject_id: "",
            atlas_kc_id: "",
            material_id: MATERIAL_ID,
            compiled_rev: 1,
            lint_status: "clean",
          },
          compiled_md: `## ${title}\n\nAverage velocity over $[t_0, t_0 + h]$ satisfies $\\frac{\\Delta s}{\\Delta t}$.`,
          blocks: [
            {
              block_id: "sec",
              title,
              markdown: `Average velocity over $[t_0, t_0 + h]$ satisfies $\\frac{\\Delta s}{\\Delta t}$.`,
              readonly: true,
            },
          ],
        });
      }
      return json(route, {
        ...pageBase,
        page_meta: {
          page_key: pageKey,
          title: pageKey.split("/").pop() || "Wiki Overview",
          page_kind: pageKey === "index" ? "index" : "subject_kc",
          subject_id: pageKey.startsWith("subjects/h_math/") ? "h_math" : "h_phys",
          atlas_kc_id: "",
          material_id: "",
          compiled_rev: 1,
          lint_status: "clean",
        },
        compiled_md: "Structured overview ready.",
        blocks: [{ block_id: "main", title: "Overview", markdown: "Structured overview ready.", readonly: true }],
      });
    }

    if (pathname === "/api/notebooks") return json(route, { notebooks: [] });
    if (pathname === "/api/mastery-paths/topics" || pathname === "/api/mastery-paths/topics/index") {
      return json(route, { topics: [] });
    }
    if (pathname === "/api/reading/materials" || pathname === "/api/reading/folders") return json(route, []);
    if (pathname === "/api/reading/workspaces") return json(route, { workspaces: [] });
    if (pathname === "/api/reading/library/materials") return json(route, { materials: [], counts: { total: 0 } });
    if (pathname === "/api/courses") return json(route, { courses: [] });
    if (pathname === "/api/documents") return json(route, { documents: [] });
    if (pathname === "/api/dashboard/suggestions") {
      return json(route, { suggestions: [], stale: false, status: "no-material" });
    }
    if (pathname === "/api/dashboard/continue-learning") return json(route, { resume: null, session: null });
    if (pathname === "/api/dashboard/learning-index") {
      return json(route, {
        sources: { books: [], mastery: [], reading: [], watching: [], practice: [] },
        failed: [],
      });
    }
    if (pathname.startsWith("/api/dashboard/learning-library/")) {
      return json(route, { items: [], unavailable_workspaces: [], can_create: true });
    }
    if (pathname.startsWith("/api/knowledge")) return json(route, { knowledge_bases: [] });
    if (pathname === "/api/closed-loop/study-streaks" || pathname.includes("streak")) {
      return json(route, { current_streak: 0, longest_streak: 0 });
    }

    return json(route, {});
  });
}

for (const theme of ["light", "dark"] as const) {
  for (const viewport of [
    { width: 1440, height: 900 },
    { width: 390, height: 844 },
  ] as const) {
    const label = `${theme}-${viewport.width}x${viewport.height}`;

    test(`F2 fluency & visual probe (${label})`, async ({ page, context }) => {
      await page.setViewportSize(viewport);
      await installClsObserver(page);
      const guards = attachGuards(page);

      const apiHits: Array<{ method: string; pathname: string; params: string }> = [];
      await installF2ProbeRoutes(context, {
        theme,
        delayDiagnosisMs: 320,
        onApiHit: (method, pathname, params) => {
          apiHits.push({ method, pathname, params: params.toString() });
        },
      });

      // 1. /chat: ComposerPet (澄鸮), single-workspace WorkspacePill hidden (new + readOnly), bare [!WARN]/[!KEY] callouts, 0 bare $
      await page.goto(`${WEB_BASE}/chat`, { waitUntil: "domcontentloaded" });
      await expect(page.locator("textarea").first()).toBeVisible();
      await expect.poll(() => page.locator("html").evaluate((el) => el.classList.contains("dark"))).toBe(
        theme === "dark",
      );

      // Single-workspace WorkspacePill hidden on fresh composer; ComposerPet visible on both desktop and mobile home
      await expect(page.locator('[data-composer-pet="on"]')).toBeVisible();
      await expect(page.locator("[data-composer-pet-perch]")).toBeVisible();
      await guards.resetSurfaceCls();
      await expect(page.getByRole("button", { name: "Workspace" })).toHaveCount(0);
      await expect(page.getByText("Default workspace")).toHaveCount(0);

      let measuredSwitchMs: number | null = null;
      let measuredInPageSwitchMs: number | null = null;

      // Desktop 1440: 2-row header + <= 16ms subject switch without WorkspaceRuntimeBoundary unmount + Ctrl+K pills
      if (viewport.width >= 1024) {
        const header = page.locator('nav.dt-studio-header[data-header-layers="2"]');
        await expect(header).toBeVisible();
        await expect(header.locator('[data-header-layer="context"]')).toBeVisible();
        await expect(header.locator('[data-header-layer="actions"]')).toBeVisible();

        // Mark main content container inside WorkspaceRuntimeBoundary to prove no full unmount on subject switch
        await page.evaluate(() => {
          const boundaryNode = document.querySelector(".dt-app-main > *") as
            | (HTMLElement & { __f2MountToken?: string })
            | null;
          if (boundaryNode) boundaryNode.__f2MountToken = "alive";
        });

        const trigger = page.getByTestId("header-subject-focus-trigger");
        await expect(trigger).toBeVisible();
        await trigger.click();
        const menu = page.getByTestId("header-subject-focus-menu");
        await expect(menu).toBeVisible();
        const firstSubjectOption = menu.locator('[role="menuitemradio"]').nth(1);
        await expect(firstSubjectOption).toBeVisible();

        const switchMs = await page.evaluate(async () => {
          const menuEl = document.querySelector('[data-testid="header-subject-focus-menu"]');
          const opt = menuEl?.querySelectorAll<HTMLButtonElement>('[role="menuitemradio"]')[1];
          if (!opt) return -1;
          const t0 = performance.now();
          opt.click();
          await new Promise<void>((resolve) => {
            const check = () => {
              if (!document.querySelector('[data-testid="header-subject-focus-menu"]')) {
                resolve();
                return;
              }
              requestAnimationFrame(check);
            };
            check();
          });
          return performance.now() - t0;
        });
        expect(switchMs).toBeGreaterThanOrEqual(0);
        measuredSwitchMs = switchMs;
        // Dispatching synchronous subject focus change itself must be <= 16ms (browser click includes IPC overhead; measure in-page event dispatch too)
        const inPageSwitchMs = await page.evaluate(() => {
          const t0 = performance.now();
          window.dispatchEvent(
            new CustomEvent("dt:subject-focus-change", {
              detail: { workspaceId: "general", subjectId: "h_phys" },
            }),
          );
          return performance.now() - t0;
        });
        measuredInPageSwitchMs = inPageSwitchMs;
        expect(inPageSwitchMs).toBeLessThanOrEqual(16);
        expect(switchMs).toBeLessThan(250);

        const stillMounted = await page.evaluate(() => {
          const boundaryNode = document.querySelector(".dt-app-main > *") as
            | (HTMLElement & { __f2MountToken?: string })
            | null;
          return boundaryNode?.__f2MountToken === "alive";
        });
        expect(stillMounted).toBe(true);

        // Ctrl+K CommandPalette empty & no-results quick filter pills
        await page.keyboard.press("Control+k");
        const dialog = page.getByRole("dialog");
        await expect(dialog).toBeVisible();
        await expect(page.getByTestId("palette-quick-filters")).toBeVisible();
        await expect(page.getByTestId("palette-filter-wiki")).toBeVisible();

        const paletteInput = dialog.locator("input").first();
        await paletteInput.fill("zzzz-no-results-f2");
        await expect(page.getByTestId("palette-quick-filters")).toBeVisible();
        await page.keyboard.press("Escape");
        await expect(dialog).toHaveCount(0);
      }

      await guards.capturePageCls();

      // Conversation with existing messages: readOnly WorkspacePill stays hidden, ComposerPet intact (perch hidden on <640px mobile per globals.css), bare [!WARN]/[!KEY] rendered as .dt-callout
      await page.goto(`${WEB_BASE}/chat/${CHAT_SESSION_ID}`, { waitUntil: "domcontentloaded" });
      await expect(page.locator('[data-composer-pet="on"]')).toBeVisible();
      if (viewport.width >= 640) {
        await expect(page.locator("[data-composer-pet-perch]")).toBeVisible();
      } else {
        await expect(page.locator("[data-composer-pet-perch]")).toBeHidden();
      }
      await expect(page.getByText("Default workspace")).toHaveCount(0);

      const keyCallout = page.locator('.dt-callout[data-callout="key"]').first();
      const warnCallout = page.locator('.dt-callout[data-callout="warn"]').first();
      await expect(keyCallout).toBeVisible();
      await expect(warnCallout).toBeVisible();
      await expect(page.locator(".md-renderer")).not.toContainText("[!KEY]");
      await expect(page.locator(".md-renderer")).not.toContainText("[!WARN]");
      await expect(page.locator(".md-renderer .katex").first()).toBeVisible();
      await guards.resetSurfaceCls();
      await guards.assertZeroBareDollar(`${label}-chat`);
      await guards.capturePageCls();

      // 2. /learning/practice: 1-RTT workbench-bootstrap, 2x2 diagnosis skeleton, < 30ms review card switch
      apiHits.length = 0;
      await page.goto(`${WEB_BASE}/learning/practice`, { waitUntil: "domcontentloaded" });
      await expect(page.getByTestId("start-daily-learning-btn")).toBeEnabled();
      await guards.resetSurfaceCls();

      expect(
        apiHits.some((h) => h.pathname === "/api/question-notebook/practice/workbench-bootstrap"),
      ).toBe(true);
      expect(
        apiHits.some((h) => h.pathname === "/api/question-notebook/practice/subjects/overview"),
      ).toBe(false);

      // Diagnosis tab 2x2 warm-paper skeleton while /diagnosis is delayed:
      // /learning/practice starts in All Subjects Overview, so select High School Physics to trigger /diagnosis.
      await page.getByTestId("review-tab-diagnosis").click();
      await page.getByRole("button", { name: /High School Physics/i }).first().click();
      await expect(page.getByTestId("subject-diagnosis-skeleton")).toBeVisible();
      await expect(page.getByTestId("diagnosis-skeleton-2x2-grid")).toBeVisible();
      expect(await page.getByTestId("diagnosis-skeleton-2x2-grid").locator("> div").count()).toBe(4);
      await expect(page.getByTestId("subject-diagnosis-panel")).toBeVisible();

      // Today tab: start 2-card round, wait for prefetch of card 102, measure card switch < 30ms
      await page.getByTestId("review-tab-today").click();
      await page.getByTestId("start-daily-learning-btn").click();
      await expect(page.getByText(/Card 101:/)).toBeVisible();

      await expect
        .poll(() => apiHits.some((h) => h.pathname === "/api/question-notebook/practice/questions/102"))
        .toBe(true);

      const skipBtn = page.getByRole("button", { name: "Skip for now" });
      await expect(skipBtn).toBeVisible();
      const cardSwitchMs = await page.evaluate(async () => {
        const btn = Array.from(document.querySelectorAll("button")).find((el) =>
          el.textContent?.includes("Skip for now"),
        );
        if (!btn) return -1;
        const t0 = performance.now();
        btn.click();
        await new Promise<void>((resolve) => {
          const check = () => {
            if (document.body.textContent?.includes("Card 102:")) {
              resolve();
              return;
            }
            requestAnimationFrame(check);
          };
          check();
        });
        return performance.now() - t0;
      });
      expect(cardSwitchMs).toBeGreaterThanOrEqual(0);
      expect(cardSwitchMs).toBeLessThan(30);
      await guards.assertZeroBareDollar(`${label}-review`);
      await guards.capturePageCls();

      // 3. /notebooks?tab=wiki: Book overview structured TOC, chapter nav 0 404s, errors/index 0 sample errors, 0-compiled subject expand
      // Note: WikiConsoleView defaults sectionOpen = { subjects: true, books: true }, so do not toggle group headers closed.
      await page.goto(`${WEB_BASE}/notebooks?tab=wiki`, { waitUntil: "domcontentloaded" });
      await expect(page.getByTestId("wiki-tree-sidebar")).toBeVisible();
      await guards.resetSurfaceCls();

      // Expand 0-compiled subject (h_math 0/30)
      await page.getByTestId("wiki-tree-subject-h_math").click();
      await expect(page.getByTestId("wiki-tree-node-subjects/h_math/h_math.m1.k1")).toBeVisible();

      // Open errors/index -> 0 sample.* links
      await page.getByTestId("wiki-tree-node-errors/index").click();
      await expect(page.getByTestId("wiki-page-viewer")).toBeVisible();
      const bodyText = await page.getByTestId("wiki-page-viewer").innerText();
      expect(bodyText).not.toContain("sample.");

      // Expand textbook & open Book Overview -> structured WikiBookOverview, navigate to chapter -> 0 404s
      await page.getByTestId(`wiki-tree-book-${MATERIAL_ID}`).click();
      await page.getByRole("button", { name: "Book Overview" }).click();
      await expect(page.getByTestId("wiki-book-overview")).toBeVisible();
      expect(await page.getByTestId("wiki-page-viewer").innerText()).not.toContain("](books/");
      await page.getByTestId(`wiki-book-section-${BOOK_SEC2_KEY}`).click();
      await expect(page.getByTestId("wiki-page-viewer")).toContainText("1.1 Rates of Change and Tangents");
      await guards.assertZeroBareDollar(`${label}-wiki`);

      const { totalCls, surfaceCls } = await guards.assertClean(label, {
        assertTotalCls: viewport.width >= 1024,
      });
      console.log(
        `[F2-PROBE] ${label} metrics:`,
        JSON.stringify({
          totalCls,
          surfaceCls,
          inPageSwitchMs: measuredInPageSwitchMs,
          switchMs: measuredSwitchMs,
          cardSwitchMs,
        }),
      );
    });
  }
}

test("F2 isolated backend 18001 contract probe (when running)", async ({ request }) => {
  let backendUp = false;
  try {
    const statusRes = await request.get(`${API_BASE}/api/system/status`, { timeout: 2500 });
    backendUp = statusRes.ok();
  } catch {
    backendUp = false;
  }
  test.skip(!backendUp, `Isolated backend ${API_BASE} is not running in this environment`);

  const bootRes = await request.get(`${API_BASE}/api/question-notebook/practice/workbench-bootstrap`);
  expect(bootRes.status()).toBe(200);
  const boot = (await bootRes.json()) as Record<string, unknown>;
  expect(boot).toHaveProperty("subjects_overview");
  expect(boot).toHaveProperty("practice_summary");

  const treeRes = await request.get(`${API_BASE}/api/wiki/tree?subject_id=h_math`);
  expect(treeRes.status()).toBe(200);
  const tree = (await treeRes.json()) as { subjects: Array<{ subject_id: string }> };
  expect(tree.subjects.some((s) => s.subject_id === "h_math")).toBe(true);

  const errRes = await request.get(`${API_BASE}/api/wiki/pages/errors/index`);
  expect(errRes.status()).toBe(200);
  const errPage = (await errRes.json()) as { compiled_md?: string };
  expect(errPage.compiled_md ?? "").not.toMatch(/\[\[sample\./);
});
