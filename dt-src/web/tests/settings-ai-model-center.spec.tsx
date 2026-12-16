import React from "react";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import LlmSettingsPage from "@/features/settings/sections/models/LlmSettingsSection";
import { ProvidersWorkspace } from "@/components/settings/ProvidersWorkspace";
import RoutingSettingsSection from "@/features/settings/sections/RoutingSettingsSection";
import CapabilitiesSettingsPage from "@/features/settings/sections/CapabilitiesSettingsSection";
import FirstRunModelWizard from "@/components/chat/home/FirstRunModelWizard";
import { defaultCatalog } from "@/features/settings/store/settings-model";
import type { Catalog } from "@/lib/model-catalog-types";
import { SETTINGS_PAGE_FAMILIES } from "@/features/settings/navigation/settings-pages";
import { resolveSettingsKey } from "@/features/settings/navigation/settings-nav";

const mocks = vi.hoisted(() => ({
  settingsLoading: false,
  catalogEditable: true,
  catalog: null as unknown as Catalog,
  draft: null as unknown as Catalog,
  reloadSettings: vi.fn(),
  mutateCatalog: vi.fn(),
  registerExtension: vi.fn(() => () => {}),
  apiFetch: vi.fn(),
  requestJson: vi.fn(),
  routerReplace: vi.fn(),
  routerPush: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mocks.routerPush, replace: mocks.routerReplace }),
  usePathname: () => "/settings/llm",
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      opts && Object.keys(opts).length > 0 ? `${key}:${JSON.stringify(opts)}` : key,
    i18n: { language: "zh", resolvedLanguage: "zh" },
  }),
}));

vi.mock("@/lib/api", () => ({
  apiFetch: (...args: unknown[]) => mocks.apiFetch(...args),
  apiUrl: (pathStr: string) => pathStr,
}));

vi.mock("@/shared/api/client", () => ({
  requestJson: (...args: unknown[]) => mocks.requestJson(...args),
}));

vi.mock("@/hooks/useModelSetupAccess", () => ({
  useModelSetupAccess: () => ({ owner: "single-user", admin: true }),
}));

vi.mock("@/components/access/CapabilityAccessContext", () => ({
  useCapabilityAccess: () => ({ refresh: vi.fn().mockResolvedValue(undefined) }),
}));

vi.mock("@/lib/practice-export-api", () => ({
  getSamplePacksStatus: vi.fn(async () => ({ installed: [] })),
  installSamplePack: vi.fn(),
}));

vi.mock("@/features/pedagogy/store/cognitive-profile-store", () => ({
  useCognitiveProfile: () => ({
    effectiveBand: "balanced",
    hydrateFromSummary: vi.fn(),
  }),
}));

vi.mock("@/lib/onboarding-api", async (load) => ({
  ...(await load<typeof import("@/lib/onboarding-api")>()),
  fetchZeroKeyReadiness: vi.fn(async () => ({
    llm_configured: false,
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
    zero_key_ready: true,
    zero_key_capabilities: [],
    sample_packs: [],
    local_ai: { hardware: null, ready_for_one_click: false },
  })),
}));

vi.mock("@/features/settings/store/SettingsStore", async (load) => {
  const actual = await load<typeof import("@/features/settings/store/SettingsStore")>();
  return {
    ...actual,
    useSettings: () => ({
      catalog: mocks.catalog,
      draft: mocks.draft,
      catalogEditable: mocks.catalogEditable,
      settingsLoading: mocks.settingsLoading,
      applying: false,
      saving: false,
      providers: {
        llm: [{ value: "deepseek", label: "DeepSeek", base_url: "https://api.deepseek.com", requires_api_key: true }],
        task: [],
        embedding: [{ value: "deepseek", label: "DeepSeek", base_url: "https://api.deepseek.com" }],
        search: [],
        tts: [],
        stt: [],
        imagegen: [],
        videogen: [],
      },
      connectionTargets: [],
      taskKinds: [
        { id: "chat_ask_hint", group: "chat" },
        { id: "document_tree_plan", group: "research" },
        { id: "grounded_fast_check", group: "chat" },
        { id: "practice_closed_loop_helper", group: "practice" },
      ],
      modelTests: {},
      testRunning: null,
      reloadSettings: mocks.reloadSettings,
      mutateCatalog: mocks.mutateCatalog,
      registerExtension: mocks.registerExtension,
      pendingExtensionPayload: () => undefined,
      draftRevision: 0,
      runDetailedTest: vi.fn(),
    }),
  };
});

function buildConfiguredCatalog(): Catalog {
  const cat = defaultCatalog();
  cat.services.llm = {
    active_profile_id: "p1",
    active_model_id: "m1",
    profiles: [
      {
        id: "p1",
        name: "DeepSeek",
        binding: "deepseek",
        api_key: "sk-configured",
        base_url: "",
        api_version: "",
        models: [{ id: "m1", name: "DeepSeek Chat", model: "deepseek-chat" }],
      },
    ],
  };
  return cat;
}

describe("Item ④ — 7-in-1 AI Model Center, Routing, Capabilities & Wizard Fixes", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.settingsLoading = false;
    mocks.catalogEditable = true;
    mocks.catalog = buildConfiguredCatalog();
    mocks.draft = structuredClone(mocks.catalog);
    mocks.requestJson.mockResolvedValue({});
    mocks.apiFetch.mockImplementation(
      async () =>
        new Response(
          JSON.stringify({ status: "connected", models: [{ id: "deepseek-chat" }] }),
          { status: 200 },
        ),
    );
    window.history.replaceState(null, "", "/settings/llm");
  });

  afterEach(() => {
    cleanup();
  });

  it("fixes LlmSettingsSection:16 loading race so returning users and loading states never auto-open the wizard", async () => {
    // Case 1: settingsLoading === true with empty catalog -> MUST NOT auto-open wizard
    mocks.settingsLoading = true;
    mocks.catalog = defaultCatalog();
    mocks.draft = defaultCatalog();
    const view = render(<LlmSettingsPage />);
    expect(screen.queryByTestId("llm-quick-connect-panel")).toBeNull();

    // Case 2: catalog hydrates with configured LLM -> MUST STAY closed
    mocks.settingsLoading = false;
    mocks.catalog = buildConfiguredCatalog();
    mocks.draft = structuredClone(mocks.catalog);
    view.rerender(<LlmSettingsPage />);
    expect(screen.queryByTestId("llm-quick-connect-panel")).toBeNull();
    expect(screen.queryByRole("link", { name: "Providers" })).toBeNull();

    // Case 3: fresh user (!settingsLoading && !hasAnyLlm) -> opens automatically
    view.unmount();
    mocks.settingsLoading = false;
    mocks.catalog = defaultCatalog();
    mocks.draft = defaultCatalog();
    render(<LlmSettingsPage />);
    expect(screen.getByTestId("llm-quick-connect-panel")).toBeInTheDocument();
  });

  it("hides wizard-tab-sample when embedded and pins Paste API Key above equal-width 8-provider grid", async () => {
    render(<FirstRunModelWizard embedded onReady={vi.fn()} />);

    const keyInput = await screen.findByTestId("wizard-apikey-input");
    const claimSection = await screen.findByTestId("wizard-claim-grid-section");
    expect(screen.queryByTestId("wizard-tab-sample")).toBeNull();
    expect(screen.getByTestId("wizard-claim-grid-footnote")).toBeVisible();

    const list = claimSection.querySelector("ul");
    expect(list?.className).toContain("grid-cols-2");
    expect(list?.className).toContain("sm:grid-cols-4");

    // Key input must precede the claim grid in DOM order
    expect(
      Boolean(keyInput.compareDocumentPosition(claimSection) & Node.DOCUMENT_POSITION_FOLLOWING),
    ).toBe(true);
  });

  it("renders Cherry Studio master-detail with collapsed relay drawer, latency probe, and zero ProviderFunds", async () => {
    render(<ProvidersWorkspace />);

    // Auto-selects active provider without requiring a click
    const editor = await screen.findByRole("region", { name: "Provider settings" });
    expect(within(editor).getByLabelText("API key")).toBeVisible();
    expect(within(editor).getByTestId("provider-advanced-connection")).not.toHaveAttribute("open");
    expect(screen.queryByText("Provider status and funds")).toBeNull();
    expect(screen.queryByText("Automatic balance: unknown")).toBeNull();

    // Compact Test connection reports client latency (已连通 · XXXms key)
    fireEvent.click(within(editor).getByTestId("provider-test-connection-btn"));
    const status = await screen.findByTestId("provider-test-connection-status");
    expect(status.textContent).toContain("settings.aiModelCenter.connectedMs");
    expect(status.textContent).toMatch(/"ms":\d+/);

    // Failure shows exact error without capability wall
    mocks.apiFetch.mockResolvedValueOnce(
      new Response(JSON.stringify({ status: "auth_error", detail: "Invalid API key" }), {
        status: 200,
      }),
    );
    fireEvent.click(within(editor).getByTestId("provider-test-connection-btn"));
    await waitFor(() =>
      expect(screen.getByTestId("provider-test-connection-status").textContent).toContain(
        "Invalid API key",
      ),
    );
  });

  it("consolidates 7 AI Model pages into 1 segmented family and soft-redirects legacy routes", () => {
    expect(SETTINGS_PAGE_FAMILIES[0]).toEqual(expect.arrayContaining(["llm", "routing", "usage"]));
    expect(resolveSettingsKey("connections")).toBe("llm");
    expect(resolveSettingsKey("embedding")).toBe("llm");
    expect(resolveSettingsKey("models")).toBe("llm");
    expect(resolveSettingsKey("task-models")).toBe("routing");
    expect(resolveSettingsKey("billing")).toBe("usage");
    expect(resolveSettingsKey("media-search")).toBe("voice");
    expect(resolveSettingsKey("sound")).toBe("general");
  });

  it("renders 3 routing strategy cards, collapses tables on single, groups into 4 scenarios, and leaks zero raw IDs/prefixes", async () => {
    mocks.requestJson.mockImplementation(async (url: string) => {
      if (url === "/api/routing/health") return { providers: [] };
      return { version: 2, strategy: "single", tasks: {}, models: [] };
    });

    const { container } = render(<RoutingSettingsSection />);
    expect(await screen.findByTestId("routing-strategy-radiogroup")).toBeVisible();
    expect(screen.getByTestId("routing-strategy-card-single")).toBeVisible();
    expect(screen.getByTestId("routing-strategy-card-smart_saver")).toBeVisible();
    expect(screen.getByTestId("routing-strategy-card-custom")).toBeVisible();
    expect(screen.getByTestId("routing-single-summary")).toBeVisible();
    expect(screen.queryByTestId("routing-scenarios-grid")).toBeNull();
    expect(screen.queryByTestId("routing-advanced-drawer")).toBeNull();

    // Switch to smart_saver -> 4 study scenarios appear, advanced drawer stays collapsed
    fireEvent.click(screen.getByTestId("routing-strategy-card-smart_saver"));
    expect(screen.getByTestId("routing-scenarios-grid")).toBeVisible();
    expect(screen.getByTestId("routing-scenario-chatExplain")).toBeVisible();
    expect(screen.getByTestId("routing-scenario-readingNotes")).toBeVisible();
    expect(screen.getByTestId("routing-scenario-retrievalRerank")).toBeVisible();
    expect(screen.getByTestId("routing-scenario-practiceDiagnosis")).toBeVisible();

    const drawer = screen.getByTestId("routing-advanced-drawer");
    expect(drawer).not.toHaveAttribute("open");
    fireEvent.click(drawer.querySelector("summary")!);

    // Zero raw snake_case IDs or enum prefixes in visible DOM text
    const visibleText = container.textContent ?? "";
    for (const forbidden of [
      "T0_LOCAL",
      "T2_BALANCED",
      "M_RERANK",
      "chat_ask_hint",
      "document_tree_plan",
      "grounded_fast_check",
      "practice_closed_loop_helper",
    ]) {
      expect(visibleText).not.toContain(forbidden);
    }
  });

  it("omits Co-writer accordion from CapabilitiesSettingsSection UI", async () => {
    mocks.apiFetch.mockResolvedValue(
      new Response(
        JSON.stringify({
          chat: { temperature: 0.7, max_rounds: 8, stage_budgets: { exploring: 5, responding: 3 } },
          solve: { temperature: 0.2, max_tokens: 4096, max_rounds: 6, max_replans: 2 },
          research: {
            temperature: 0.4,
            max_tokens: 4096,
            researching: { note_agent_mode: "auto", tool_timeout: 30, tool_max_retries: 2, paper_search_years_limit: 5 },
          },
          question: {
            temperature: 0.3,
            max_tokens: 4096,
            exploring: { max_iterations: 4, tool_summarizer: { enabled: true, max_tokens: 512 } },
          },
          co_writer: { temperature: 0.5, max_tokens: 2048 },
          vision_solver: { temperature: 0.2, max_tokens: 4096 },
          visualize: { temperature: 0.3, max_tokens: 4096 },
        }),
        { status: 200 },
      ),
    );

    render(<CapabilitiesSettingsPage />);
    expect(await screen.findByText("Chat")).toBeVisible();
    expect(screen.queryByText("Co-writer")).toBeNull();
  });

  it("deep-links ?service=embedding to the embedding provider while keeping ?provider= precedence", async () => {
    const cat = buildConfiguredCatalog();
    cat.services.embedding = {
      active_profile_id: "p2",
      active_model_id: "em1",
      profiles: [
        {
          id: "p2",
          name: "OpenAI Embed",
          binding: "openai",
          api_key: "sk-embed",
          base_url: "",
          api_version: "",
          models: [
            {
              id: "em1",
              name: "text-embedding-3-small",
              model: "text-embedding-3-small",
            },
          ],
        },
      ],
    };
    mocks.catalog = cat;
    mocks.draft = structuredClone(cat);

    // ?service=embedding selects OpenAI Embed (embedding:p2), NOT active LLM DeepSeek
    window.history.replaceState(null, "", "/settings/llm?service=embedding");
    const view = render(<ProvidersWorkspace />);
    const editor = await screen.findByRole("region", { name: "Provider settings" });
    expect(
      within(editor).getByRole("heading", { level: 3, name: "OpenAI Embed" }),
    ).toBeVisible();

    // Explicit ?provider=llm:p1 overrides ?service=embedding
    view.unmount();
    window.history.replaceState(
      null,
      "",
      "/settings/llm?provider=llm%3Ap1&service=embedding",
    );
    render(<ProvidersWorkspace />);
    const editorOverride = await screen.findByRole("region", {
      name: "Provider settings",
    });
    expect(
      within(editorOverride).getByRole("heading", { level: 3, name: "DeepSeek" }),
    ).toBeVisible();
  });

  it("renders human-readable fallback without raw snake_case IDs when draft.models references an orphaned profile", async () => {
    mocks.requestJson.mockImplementation(async (url: string) => {
      if (url === "/api/routing/health") return { providers: [] };
      return {
        version: 2,
        strategy: "custom",
        tasks: {},
        models: [
          {
            profile_id: "orphaned_local_profile",
            model_id: "orphaned_model_id",
            tier: "T1_FAST",
          },
        ],
      };
    });

    const { container } = render(<RoutingSettingsSection />);
    const drawer = await screen.findByTestId("routing-advanced-drawer");
    fireEvent.click(drawer.querySelector("summary")!);

    const visibleText = container.textContent ?? "";
    expect(visibleText).not.toContain("orphaned_local_profile");
    expect(visibleText).not.toContain("orphaned_model_id");
    expect(visibleText).toContain("routing.unknownModel");
  });
});
