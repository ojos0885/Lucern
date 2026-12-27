import fs from "node:fs";
import path from "node:path";
import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

import Button from "@/shared/ui/Button";
import ContinueLearning from "@/components/chat/home/ContinueLearning";
import { QuickstartSamplePackCard } from "@/components/learning/QuickstartSamplePackCard";
import { OnboardingLaunchpad } from "@/components/chat/home/onboarding/OnboardingLaunchpad";
import { CloudFreeKeyStep } from "@/components/chat/home/onboarding/CloudFreeKeyStep";
import { ChatWelcomeStage } from "@/features/chat/components/ChatWelcomeStage";
import { CompanionGuideEmptyState } from "@/components/reading/workspace/WorkspaceChrome";
import { ReadingWorkspacePage } from "@/components/reading/workspace/ReadingWorkspace";
import { PdfPage } from "@/components/reading/PdfPage";
import HelpPage from "@/app/(utility)/help/page";
import FeatureGuideArticle from "@/components/help/FeatureGuideArticle";
import { FEATURE_GUIDES } from "@/lib/feature-help-content";
import enGuide from "@/locales/en/guide.json";
import zhGuide from "@/locales/zh/guide.json";
import { initI18n } from "@/i18n/init";
import { invalidateClientCache } from "@/lib/client-cache";
import { updateRecoveryPrincipal } from "@/lib/recovery-principal";
import { createReadingLocator } from "@/components/reading/workspace/reading-locator";
import { resetReadingTurnState, setReadingMaterial, setReadingWorkspace } from "@/lib/reading-turn-state";
import type { PdfDocument } from "@/lib/pdfjs-loader";

initI18n("zh");

const mocks = vi.hoisted(() => ({
  routerPush: vi.fn(),
  apiFetch: vi.fn(),
  apiRequest: vi.fn(),
  getSamplePacksStatus: vi.fn(),
  installSamplePack: vi.fn(),
  pathname: "/learning/reading/ws-track-b",
  search: "",
}));

vi.mock("next/navigation", () => ({
  useParams: () => ({ workspaceId: "ws-track-b" }),
  usePathname: () => mocks.pathname,
  useRouter: () => ({ push: mocks.routerPush, replace: vi.fn(), prefetch: vi.fn() }),
  useSearchParams: () => new URLSearchParams(mocks.search),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) => {
      if (opts && typeof opts.defaultValue === "string") {
        let out = opts.defaultValue;
        for (const [k, v] of Object.entries(opts)) {
          if (k !== "defaultValue") out = out.replaceAll(`{{${k}}}`, String(v));
        }
        return out;
      }
      return key;
    },
    i18n: { language: "zh" },
  }),
}));

vi.mock("@/lib/api", () => ({
  apiFetch: (...args: unknown[]) => mocks.apiFetch(...args),
  apiUrl: (p: string) => p,
}));

vi.mock("@/shared/api/typed-client", () => ({
  apiRequest: (...args: unknown[]) => mocks.apiRequest(...args),
}));

vi.mock("@/lib/practice-export-api", () => ({
  getSamplePacksStatus: (...args: unknown[]) => mocks.getSamplePacksStatus(...args),
  installSamplePack: (...args: unknown[]) => mocks.installSamplePack(...args),
  removeSamplePacks: vi.fn(async () => undefined),
}));

vi.mock("@/lib/practice-retests", () => ({
  fetchClosedBookRetests: vi.fn(async () => ({ retests: [] })),
  submitClosedBookRetest: vi.fn(async () => ({ mastery_unlocked: true, reason: "" })),
}));

vi.mock("@/hooks/useModelSetupAccess", () => ({
  useModelSetupAccess: () => ({ owner: "single-user", admin: true }),
}));

vi.mock("@/components/access/CapabilityAccessContext", () => ({
  useCapabilityAccess: () => ({ refresh: vi.fn(async () => undefined), has: () => true }),
}));

vi.mock("@/features/pedagogy/components/CognitiveBandOnboardingStrip", () => ({
  CognitiveBandOnboardingStrip: ({ hideSkip }: { hideSkip?: boolean }) => (
    <div data-testid="cognitive-band-onboarding-strip" data-hide-skip={String(Boolean(hideSkip))}>
      3-band cards
    </div>
  ),
}));

vi.mock("@/features/chat/ChatStateAdapter", () => ({
  useChatStateAdapter: () => ({
    state: { isStreaming: false, sessionId: null, messages: [], selectedBranches: {}, activeCapability: "", language: "zh", lastTurnFailed: false },
    sendMessage: vi.fn(),
  }),
}));

vi.mock("@/components/reading/workspace/useReadingWorkspace", () => ({
  useReadingWorkspace: () => ({
    workspace: {
      workspace_id: "ws-track-b",
      title: "Sample Math",
      tabs: [
        {
          material: {
            material_id: "sample-stem-math",
            title: "Sample STEM Math",
            filename: "sample-stem-math.pdf",
            source_kind: "pdf",
            render_mode: "pdf",
            status: "ready",
            unit: "page",
            unit_count: 3,
          },
        },
      ],
      active_material_id: "sample-stem-math",
    },
    setWorkspace: vi.fn(),
    conversations: [],
    setConversations: vi.fn(),
    loading: false,
    error: null,
    notice: "",
    setNotice: vi.fn(),
    material: {
      material_id: "sample-stem-math",
      title: "Sample STEM Math",
      filename: "sample-stem-math.pdf",
      render_mode: "pdf",
      unit: "page",
      unit_count: 3,
      outline: [],
      unit_refs: [],
    },
    annotations: [],
    activeTab: {
      material: {
        material_id: "sample-stem-math",
        title: "Sample STEM Math",
        filename: "sample-stem-math.pdf",
        source_kind: "pdf",
        render_mode: "pdf",
        status: "ready",
        unit: "page",
        unit_count: 3,
      },
    },
    activeConversation: null,
    linkedSessionIds: [],
    locator: createReadingLocator("ws-track-b", "sample-stem-math"),
    setActiveLocator: vi.fn(),
    transcript: [],
    organizedNotes: null,
    setOrganizedNotes: vi.fn(),
    refresh: vi.fn(async () => undefined),
    switchMaterial: vi.fn(),
    removeMaterial: vi.fn(),
    newConversation: vi.fn(),
    organizeNotes: vi.fn(),
    buildMasteryPath: vi.fn(),
    renameWorkspace: vi.fn(),
    saveConversationLinks: vi.fn(),
    reportViewport: vi.fn(),
    bookmarks: [],
    toggleBookmark: vi.fn(),
    removeBookmark: vi.fn(),
  }),
}));

vi.mock("@/components/reading/workspace/ReadingWorkspaceStage", () => ({
  ReadingWorkspaceStage: () => <div data-testid="reading-pdf-stage" />,
}));

vi.mock("@/components/reading/workspace/ReadingCompanion", () => ({
  ReadingCompanion: () => <div data-testid="reading-companion-drawer" />,
}));

vi.mock("@/components/reading/workspace/SourceNavigator", () => ({
  SourceNavigator: ({ open }: { open: boolean }) => (
    <div data-testid="reading-source-navigator" data-open={String(open)} />
  ),
}));

vi.mock("@/components/reading/ReadingActionsProvider", () => ({
  ReadingActionsProvider: ({ children }: { children: React.ReactNode }) => <>{children}</>,
}));

vi.mock("@/components/reading/workspace/ReadingLocatorRegion", () => ({
  LocatedReadingActions: ({ children }: { children: React.ReactNode }) => <>{children}</>,
  ReadingLocatorRegion: ({ children }: { children: (loc: number) => React.ReactNode }) => <>{children(1)}</>,
  ReadingRangeRegion: ({ children }: { children: (loc: number) => React.ReactNode }) => <>{children(1)}</>,
}));

vi.mock("@/lib/pdfjs-loader", () => ({
  outputScale: () => 1,
  pdfjsWasmUrl: () => "/pdfjs/wasm/",
  pdfjsCMapUrl: () => "/pdfjs/cmaps/",
  loadPdfjs: async () => ({
    TextLayer: class {
      async render() {}
      cancel() {}
    },
  }),
}));

function mockViewportWidth(width: number) {
  Object.defineProperty(window, "matchMedia", {
    configurable: true,
    writable: true,
    value: vi.fn().mockImplementation((query: string) => {
      const min = query.match(/min-width:\s*(\d+)px/);
      const max = query.match(/max-width:\s*(\d+)px/);
      const matches = min
        ? width >= Number(min[1])
        : max
          ? width <= Number(max[1])
          : false;
      return {
        matches,
        media: query,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
      };
    }),
  });
}

describe("Track B: Home / First-Run Wizard / PDF Reading / Help", () => {
  it("lets the surrounding dialog provide the title and close control in embedded setup", async () => {
    await act(async () => {
      render(<OnboardingLaunchpad embedded onReady={vi.fn()} onDismiss={vi.fn()} initialTab="apikey" />);
    });
    expect(screen.getByTestId("first-run-model-wizard")).toBeInTheDocument();
    expect(screen.queryByTestId("wizard-close-btn")).toBeNull();
    expect(screen.queryByRole("heading", { level: 1 })).toBeNull();
    cleanup();
  });

  let continueLearningPayload: Record<string, unknown>;

  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
    sessionStorage.clear();
    invalidateClientCache("navigation:");
    updateRecoveryPrincipal({ enabled: false, authenticated: false });
    mocks.search = "";
    mocks.pathname = "/learning/reading/ws-track-b";
    resetReadingTurnState();
    setReadingWorkspace("ws-track-b");
    setReadingMaterial("sample-stem-math");
    mocks.getSamplePacksStatus.mockResolvedValue({
      packs: [
        { pack_id: "kuttler-linalg-ch1-3", title: "线性代数（第 1–3 章）", featured: true, page_count: 48, question_count: 1 },
        { pack_id: "arxiv-ccby-dppo-2409-00588", title: "DPPO 论文导读", featured: true, page_count: 46, question_count: 1 },
      ],
      installed: [],
    });

    const readinessPayload = {
      llm_configured: false,
      zero_key_ready: true,
      beginner_cloud_providers: [
        { id: "zhipu", binding: "zhipu", name_zh: "智谱", name_en: "Zhipu", region: "domestic", base_url: "https://open.bigmodel.cn/api/paas/v4", portal_url: "https://open.bigmodel.cn/keys", recommended_model: "glm-4.7-flash", tier_kind: "permanent_free_model", cost_hint_zh: "指定模型永久免费", cost_hint_en: "Free on listed model" },
        { id: "siliconflow", binding: "openai", name_zh: "硅基流动", name_en: "SiliconFlow", region: "domestic", base_url: "https://api.siliconflow.cn/v1", portal_url: "https://cloud.siliconflow.cn/keys", recommended_model: "Qwen/Qwen2.5-7B-Instruct", tier_kind: "permanent_free_model", cost_hint_zh: "免费模型可用", cost_hint_en: "Free models available" },
        { id: "groq", binding: "openai", name_zh: "Groq", name_en: "Groq", region: "international", base_url: "https://api.groq.com/openai/v1", portal_url: "https://console.groq.com/keys", recommended_model: "llama-3.1-8b-instant", tier_kind: "starter_credits", cost_hint_zh: "免费开发者额度", cost_hint_en: "Free developer quota" },
        { id: "openrouter", binding: "openrouter", name_zh: "OpenRouter", name_en: "OpenRouter", region: "international", base_url: "https://openrouter.ai/api/v1", portal_url: "https://openrouter.ai/settings/keys", recommended_model: "openrouter/auto", tier_kind: "permanent_free_model", cost_hint_zh: "每日免费额度", cost_hint_en: "Daily free quota" },
        { id: "deepseek", binding: "deepseek", name_zh: "DeepSeek", name_en: "DeepSeek", region: "domestic", base_url: "https://api.deepseek.com", portal_url: "https://platform.deepseek.com/api_keys", recommended_model: "deepseek-chat", tier_kind: "starter_credits", cost_hint_zh: "新用户体验额度", cost_hint_en: "Starter credits" },
        { id: "dashscope", binding: "openai", name_zh: "通义百炼", name_en: "DashScope", region: "domestic", base_url: "https://dashscope.aliyuncs.com/compatible-mode/v1", portal_url: "https://bailian.console.aliyun.com", recommended_model: "qwen-plus", tier_kind: "starter_credits", cost_hint_zh: "新用户免费额度", cost_hint_en: "Starter quota" },
      ],
      sample_packs: ["exam_cert", "stem_math", "humanities_reading"],
    };

    continueLearningPayload = {
      resume: null,
      session: null,
      cognitive_profile: { initialized: false },
    };

    mocks.apiFetch.mockImplementation(async (input: unknown) => {
      const url = typeof input === "string" ? input : input instanceof Request ? input.url : String(input);
      if (url.includes("/api/settings/onboarding/readiness")) {
        return new Response(JSON.stringify(readinessPayload), { status: 200 });
      }
      if (url.includes("/api/settings/live-provider-catalog")) {
        return new Response(JSON.stringify({ providers: {}, updated_at: 0 }), { status: 200 });
      }
      if (url.includes("/api/settings/local-runtimes/probe")) {
        return new Response(JSON.stringify({ detected_any: false, runtimes: [] }), { status: 200 });
      }
      return new Response(JSON.stringify(continueLearningPayload), { status: 200 });
    });

    mocks.apiRequest.mockImplementation(async (_m: string, route: string) => {
      if (route.includes("/api/settings/onboarding/readiness")) {
        return readinessPayload;
      }
      return { detected_any: false, runtimes: [] };
    });
  });

  afterEach(() => {
    cleanup();
    updateRecoveryPrincipal(null);
    vi.restoreAllMocks();
  });

  it("waits for a confirmed owner before fetching any reading position", async () => {
    render(<ContinueLearning hideNetworkWelcome compact />);
    expect(mocks.apiFetch).not.toHaveBeenCalled();
    expect(screen.queryByRole("link", { name: "Continue learning" })).toBeNull();
    act(() => updateRecoveryPrincipal({ enabled: true, authenticated: true, user_id: "reader" }));
    await waitFor(() => expect(mocks.apiFetch).toHaveBeenCalledTimes(1));
  });

  it("1) Home dismissed onboarding hides 3 cognitive cards, compresses config reminder & shows <= 3 sample pills with no extra primary CTA", async () => {
    updateRecoveryPrincipal({ enabled: false, authenticated: true, user_id: "reader" });
    render(<ContinueLearning hideNetworkWelcome compact />);
    await waitFor(() => expect(mocks.apiFetch).toHaveBeenCalled());
    expect(screen.queryByTestId("cognitive-band-onboarding-strip")).toBeNull();
    cleanup();

    render(<QuickstartSamplePackCard variant="chat" />);
    const pillsWrap = await screen.findByTestId("quickstart-chat-sample-pills");
    const pillButtons = pillsWrap.querySelectorAll("button");
    expect(pillButtons.length).toBeGreaterThan(0);
    expect(pillButtons.length).toBeLessThanOrEqual(3);
    for (const btn of pillButtons) {
      expect(btn.className).not.toContain("bg-[var(--primary)]");
    }
    cleanup();

    await act(async () => {
      render(<ChatWelcomeStage needsModelSetup wizardDismissed />);
      await Promise.resolve();
      await new Promise((resolve) => setTimeout(resolve, 40));
    });
    const strip = screen.getByTestId("dismissed-model-setup-strip");
    expect(strip.querySelector("button")?.className).not.toContain("bg-[var(--primary)]");
  });

  it("1b) ContinueLearning compact mode with active resume renders secondary outline CTA without bg-[var(--primary)]", async () => {
    continueLearningPayload = {
      resume: {
        material: { material_id: "prob", title: "概率论讲义", page: 12, total_pages: 100 },
        workspace_id: "ws_prob",
        saved_at: 123,
      },
      session: null,
      cognitive_profile: { initialized: false },
    };
    updateRecoveryPrincipal({ enabled: false, authenticated: true, user_id: "reader" });
    const { container } = render(<ContinueLearning hideNetworkWelcome compact />);
    const resumeLink = await screen.findByRole("link", { name: "Continue learning" });
    expect(resumeLink).toHaveAttribute("href", "/learning/reading/ws_prob?material=prob&unit=12");
    expect(resumeLink.className).toContain("border-[var(--border)]");
    expect(resumeLink.className).toContain("bg-[var(--card)]");
    expect(container.innerHTML).not.toContain("bg-[var(--primary)]");
    expect(screen.queryByTestId("cognitive-band-onboarding-strip")).toBeNull();
  });

  it("2) First-run wizard keeps single close button, shows <= 4 provider cards collapsed by default with no truncate, and uses accessible disabled contrast", async () => {
    render(<Button disabled>Disabled Primary</Button>);
    const disabledBtn = screen.getByRole("button", { name: "Disabled Primary" });
    expect(disabledBtn.className).toContain("disabled:opacity-100");
    expect(disabledBtn.className).toContain("disabled:bg-[var(--muted)]");
    expect(disabledBtn.className).toContain("disabled:text-[var(--muted-foreground)]");
    expect(disabledBtn.className).not.toContain("disabled:opacity-50");
    cleanup();

    await act(async () => {
      render(<OnboardingLaunchpad onReady={vi.fn()} onDismiss={vi.fn()} initialTab="sample" />);
      await Promise.resolve();
      await new Promise((resolve) => setTimeout(resolve, 30));
    });
    expect(screen.getAllByTestId("wizard-close-btn")).toHaveLength(1);
    // Wave 1 Minimal Desk omits first-screen cognitive band form & background prefetch strip
    expect(screen.queryByTestId("cognitive-band-onboarding-strip")).toBeNull();
    cleanup();

    render(
      <CloudFreeKeyStep
        onReady={vi.fn()}
        onSelectLocal={vi.fn()}
        onSelectSample={vi.fn()}
      />,
    );
    const toggle = await screen.findByTestId("wizard-claim-grid-toggle");
    const grid = screen.getByTestId("wizard-claim-grid-section");
    expect(grid.querySelector("ul")?.className).toContain("sm:grid-cols-4");
    expect(grid.querySelectorAll("a[data-testid^='wizard-claim-key-']")).toHaveLength(4);
    for (const span of grid.querySelectorAll("span")) {
      expect(span.className).not.toContain("truncate");
    }
    expect(screen.getByTestId("wizard-claim-grid-footnote").className).not.toContain("truncate");

    fireEvent.click(toggle);
    expect(grid.querySelectorAll("a[data-testid^='wizard-claim-key-']")).toHaveLength(6);
  });

  it("3) PDF reading collapses companion below 1200px (1024x768), shows guide empty guidance, and removes bg-white dark flash", async () => {
    mockViewportWidth(1024);
    await act(async () => {
      render(<ReadingWorkspacePage />);
    });
    expect(screen.queryByTestId("reading-companion-drawer")).toBeNull();

    render(<CompanionGuideEmptyState onQuickAsk={vi.fn()} />);
    expect(screen.getByTestId("reading-guide-empty-guidance")).toBeInTheDocument();
    expect(screen.getByTestId("reading-guide-quick-chips").querySelectorAll("button").length).toBeGreaterThanOrEqual(3);

    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
      clearRect: vi.fn(),
    } as unknown as CanvasRenderingContext2D);
    const mockDoc = {
      getPage: async () => ({
        getViewport: ({ scale }: { scale: number }) => ({ width: 600 * scale, height: 800 * scale }),
        render: () => ({ promise: Promise.resolve(), cancel: () => undefined }),
        getTextContent: async () => ({ items: [] }),
        cleanup: () => undefined,
      }),
    } as unknown as PdfDocument;
    let container!: HTMLElement;
    await act(async () => {
      ({ container } = render(
        <PdfPage
          doc={mockDoc}
          materialId="sample-stem-math"
          locator={1}
          width={600}
          fallbackRatio={1.33}
          active
          readerTheme="auto"
          annotations={[]}
        />,
      ));
      await new Promise((resolve) => setTimeout(resolve, 30));
    });
    const pdfPageEl = container.querySelector(".dt-pdf-page");
    expect(pdfPageEl?.className).toContain("bg-[var(--card)]");
    expect(pdfPageEl?.className).not.toContain("bg-white");

    const studioCss = fs.readFileSync(path.join(process.cwd(), "app", "studio-shell.css"), "utf8");
    const globalsCss = fs.readFileSync(path.join(process.cwd(), "app", "globals.css"), "utf8");
    expect(studioCss).toContain("brightness(0.8");
    expect(globalsCss).toContain("brightness(0.8");
  });

  it("4) Help deduplicates quickstart steps and turns all bare route references into clickable links", () => {
    const bareRouteRe = /[（(]\/[a-z0-9/_-]+[)）]/;
    for (const val of Object.values(enGuide)) expect(val).not.toMatch(bareRouteRe);
    for (const val of Object.values(zhGuide)) expect(val).not.toMatch(bareRouteRe);

    render(<HelpPage />);
    expect(screen.getByText("新手推荐 3 步快速路径")).toBeInTheDocument();
    expect(screen.queryByTestId("feature-guide-steps")).toBeNull();
    cleanup();

    const rendered = render(<FeatureGuideArticle topic="models" showAction />);
    expect(rendered.container.textContent).not.toMatch(/\/settings\/llm|\/settings\/network/);
    expect(rendered.container.querySelector('a[href="/settings/llm"]')).toBeTruthy();
    expect(rendered.container.querySelector('a[href="/settings/network"]')).toBeTruthy();

    for (const guide of FEATURE_GUIDES) {
      expect(guide.steps.length).toBeGreaterThanOrEqual(3);
    }
  });
});
