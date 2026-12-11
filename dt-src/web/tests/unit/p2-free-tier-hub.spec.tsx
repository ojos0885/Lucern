import fs from "node:fs";
import path from "node:path";
import React from "react";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { QUICK_PRESETS } from "@/components/chat/home/onboarding/provider-options";
import { CloudFreeKeyStep } from "@/components/chat/home/onboarding/CloudFreeKeyStep";
import { FreeTierHubPanel } from "@/features/free-tier-hub/components/FreeTierHubPanel";
import { ParentSetupModal } from "@/features/free-tier-hub/components/ParentSetupModal";
import { ProvidersWorkspace } from "@/components/settings/ProvidersWorkspace";
import {
  applySetupShortcode,
  completeOpenRouterOAuth,
  createFamilyProxySession,
  encodeSetupShortcode,
  fetchFreeTierReadiness,
  fetchSilentLocalDiscovery,
  getOpenRouterOAuthStatus,
  listLanDevices,
  previewSetupShortcode,
  revokeLanDevice,
  setFreeFailoverEnabled,
  startOpenRouterOAuth,
} from "@/features/free-tier-hub/transport/free-tier-client";
import { defaultCatalog } from "@/features/settings/store/settings-model";
import type { Catalog } from "@/lib/model-catalog-types";

const testMocks = vi.hoisted(() => ({
  apiRequest: vi.fn(),
  apiFetch: vi.fn(),
  requestJson: vi.fn(),
  reloadSettings: vi.fn(),
  mutateCatalog: vi.fn(),
  registerExtension: vi.fn(() => () => {}),
  catalog: null as unknown as Catalog,
  draft: null as unknown as Catalog,
  handoffListeners: new Set<(uri: string) => void>(),
  consumePendingSetupLink: vi.fn<() => Promise<string | null>>(),
}));

vi.mock("@/shared/api/typed-client", () => ({
  apiRequest: testMocks.apiRequest,
}));

vi.mock("@/shared/api/client", () => ({
  requestJson: (...args: unknown[]) => testMocks.requestJson(...args),
}));

vi.mock("@/lib/api", () => ({
  apiFetch: (...args: unknown[]) => testMocks.apiFetch(...args),
  apiUrl: (p: string) => p,
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) => {
      if (opts && typeof opts.defaultValue === "string") {
        let out = opts.defaultValue;
        for (const [k, v] of Object.entries(opts)) {
          if (k !== "defaultValue") {
            out = out.replaceAll(`{{${k}}}`, String(v));
          }
        }
        return out;
      }
      return key;
    },
    i18n: { language: "zh", resolvedLanguage: "zh" },
  }),
}));

vi.mock("@/hooks/useModelSetupAccess", () => ({
  useModelSetupAccess: () => ({ owner: "single-user", admin: true }),
}));

vi.mock("@/features/settings/store/SettingsStore", async (load) => {
  const actual = await load<
    typeof import("@/features/settings/store/SettingsStore")
  >();
  return {
    ...actual,
    useSettings: () => ({
      catalog: testMocks.catalog,
      draft: testMocks.draft,
      catalogEditable: true,
      settingsLoading: false,
      applying: false,
      saving: false,
      providers: {
        llm: [
          {
            value: "zhipu",
            label: "Zhipu",
            base_url: "https://open.bigmodel.cn/api/paas/v4",
            requires_api_key: true,
          },
        ],
        task: [],
        embedding: [],
        search: [],
        tts: [],
        stt: [],
        imagegen: [],
        videogen: [],
      },
      connectionTargets: [],
      taskKinds: [],
      modelTests: {},
      testRunning: null,
      reloadSettings: testMocks.reloadSettings,
      mutateCatalog: testMocks.mutateCatalog,
      registerExtension: testMocks.registerExtension,
      pendingExtensionPayload: () => undefined,
      draftRevision: 0,
      runDetailedTest: vi.fn(),
    }),
  };
});

function setupDefaultApiRequestMocks() {
  testMocks.apiRequest.mockImplementation(
    async (
      method: string,
      route: string,
      opts?: { query?: Record<string, unknown>; body?: Record<string, unknown> },
    ) => {
      if (route === "/api/settings/onboarding/readiness") {
        return {
          llm_configured: false,
          zero_key_ready: true,
          beginner_cloud_providers: [
            {
              id: "zhipu",
              name_zh: "智谱清言",
              name_en: "Zhipu",
              region: "domestic",
              tier_kind: "permanent_free_model",
              binding: "zhipu",
              base_url: "https://open.bigmodel.cn/api/paas/v4",
              recommended_model: "glm-4.7-flash",
              portal_url: "https://open.bigmodel.cn/usercenter/proj-mgmt/apikeys",
              pricing_url: "https://open.bigmodel.cn/pricing",
              model_url: "https://open.bigmodel.cn/model",
              cost_hint_zh: "GLM-4.7-Flash 免费",
              cost_hint_en: "GLM-4.7-Flash free",
              requires_credit_card: false,
              oauth_pkce_supported: false,
              quota_summary_zh: "官方指定模型免费额度",
              quota_summary_en: "Official free tier quota",
              setup_minutes: 2,
              channel_priority: 1,
            },
            {
              id: "openrouter",
              name_zh: "OpenRouter",
              name_en: "OpenRouter",
              region: "international",
              tier_kind: "permanent_free_model",
              binding: "openrouter",
              base_url: "https://openrouter.ai/api/v1",
              recommended_model: "nvidia/nemotron-3-ultra-550b-a55b:free",
              portal_url: "https://openrouter.ai/settings/keys",
              pricing_url: "https://openrouter.ai/models",
              cost_hint_zh: ":free 模型每日免费额度",
              cost_hint_en: ":free daily quota",
              requires_credit_card: false,
              oauth_pkce_supported: true,
              quota_summary_zh: "免费模型每日限额，无需信用卡",
              quota_summary_en: "Free models daily limit, no card needed",
              setup_minutes: 1,
              channel_priority: 10,
            },
          ],
        };
      }
      if (route === "/api/settings/local-runtimes/silent-discovery") {
        return {
          probed: true,
          cached: !opts?.query?.refresh,
          detected_any: true,
          probed_at_ms: 1700000000000,
          runtimes: [
            {
              id: "ollama",
              label: "Ollama",
              base_url: "http://127.0.0.1:11434/v1",
              binding: "ollama",
              reachable: true,
              models: ["qwen2.5:7b"],
            },
          ],
          recommended_runtime: "ollama",
          recommended_model: "qwen2.5:7b",
          recommended_base_url: "http://127.0.0.1:11434/v1",
          recommended_binding: "ollama",
        };
      }
      if (route === "/api/routing/policy" && method === "get") {
        return { version: 3, strategy: "single", tasks: {}, models: [] };
      }
      if (route === "/api/routing/policy" && method === "put") {
        return {
          version: 4,
          strategy: opts?.body?.strategy ?? "free_failover",
          tasks: opts?.body?.tasks ?? {},
          models: opts?.body?.models ?? [],
        };
      }
      if (route === "/api/settings/oauth/openrouter/start") {
        return {
          authorize_url: "https://openrouter.ai/auth?code_challenge=TEST",
          state: "oauth_state_fixture_1",
          callback_url:
            "http://127.0.0.1:8001/api/settings/oauth/openrouter/callback?state=oauth_state_fixture_1",
          expires_in_seconds: 300,
        };
      }
      if (route === "/api/settings/oauth/openrouter/status") {
        return {
          status: "completed",
          provider_id: "openrouter",
          model_id: "nvidia/nemotron-3-ultra-550b-a55b:free",
          error_code: null,
        };
      }
      if (route === "/api/settings/oauth/openrouter/complete") {
        return {
          ok: true,
          provider_id: "openrouter",
          model_id: "nvidia/nemotron-3-ultra-550b-a55b:free",
        };
      }
      if (route === "/api/setup-shortcode/encode") {
        return {
          uri: "lucern://setup?v=1&d=TEST_ENCODED_FIXTURE",
          shortcode: "LUCERN-SETUP-1:TEST_ENCODED_FIXTURE",
          key_hint: "test-...1234",
          warnings: ["master_key_detected"],
          expires_at: "2026-12-31T00:00:00Z",
        };
      }
      if (route === "/api/setup-shortcode/preview") {
        return {
          valid: true,
          mode: "key",
          provider: "zhipu",
          model: "glm-4.7-flash",
          base_url: "https://open.bigmodel.cn/api/paas/v4",
          is_official_host: true,
          key_hint: "test-...1234",
          daily_soft_cap: 120,
          expires_at: "2026-12-31T00:00:00Z",
          expired: false,
          allowed_models: [],
          warnings: ["master_key_detected"],
        };
      }
      if (route === "/api/setup-shortcode/apply") {
        return {
          ok: true,
          mode: "key",
          provider: "zhipu",
          model: "glm-4.7-flash",
          profile_id: "shortcode-zhipu",
          key_hint: "test-...1234",
        };
      }
      if (route === "/api/lan-pairing/sessions") {
        return {
          session_id: "sess_family_1",
          pairing_code: "PAIR-123",
          pin: "482910",
          expires_at: "2026-12-08T00:00:00Z",
          ttl_seconds: 300,
          lan_addresses: ["192.168.1.88"],
          backend_port: 8001,
          frontend_port: 3782,
          scope: "family_proxy",
          proxy_port: 9012,
        };
      }
      if (route === "/api/lan-pairing/devices") {
        return {
          devices: [
            {
              device_id: "dev_child_1",
              device_name: "Child Tablet",
              scope: "family_proxy",
              active: true,
              created_at: "2026-12-07T00:00:00Z",
              last_seen_at: "2026-12-07T01:00:00Z",
              revoked_at: null,
              allowed_models: ["glm-4.7-flash"],
              daily_req_limit: 120,
              daily_token_limit: 200000,
              daily_req_used: 5,
              daily_token_used: 1200,
              expires_at: "2026-12-31T00:00:00Z",
            },
            {
              device_id: "dev_companion_1",
              device_name: "Companion Phone",
              scope: "companion",
              active: true,
              created_at: "2026-12-07T00:00:00Z",
              last_seen_at: "2026-12-07T01:00:00Z",
              revoked_at: null,
            },
            {
              device_id: "dev_revoked_1",
              device_name: "Old Tablet",
              scope: "family_proxy",
              active: false,
              created_at: "2026-12-07T00:00:00Z",
              last_seen_at: "2026-12-07T01:00:00Z",
              revoked_at: "2026-12-07T02:00:00Z",
            },
          ],
        };
      }
      if (route === "/api/lan-pairing/devices/{device_id}") {
        return { device_id: "dev_child_1", revoked: true };
      }
      return {};
    },
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  testMocks.handoffListeners.clear();
  testMocks.consumePendingSetupLink.mockResolvedValue(null);
  testMocks.catalog = defaultCatalog();
  testMocks.draft = structuredClone(testMocks.catalog);
  testMocks.requestJson.mockResolvedValue({});
  testMocks.apiFetch.mockResolvedValue(
    new Response(JSON.stringify({}), { status: 200 }),
  );
  setupDefaultApiRequestMocks();

  Object.defineProperty(window, "deeptutorDesktop", {
    configurable: true,
    writable: true,
    value: {
      consumePendingSetupLink: testMocks.consumePendingSetupLink,
      onSetupHandoff: (cb: (uri: string) => void) => {
        testMocks.handoffListeners.add(cb);
        return () => {
          testMocks.handoffListeners.delete(cb);
        };
      },
    },
  });
  vi.stubGlobal("open", vi.fn());
});

afterEach(() => {
  cleanup();
});

describe("Batch P2 Track T3 — Free-Tier Hub, Onboarding Presets & Parent Setup", () => {
  it("1) provider-options.ts includes modelscope, groq, openrouter nemotron default & gemini-3.1-flash-lite", () => {
    const modelscope = QUICK_PRESETS.find((p) => p.id === "modelscope");
    expect(modelscope?.baseUrl).toBe("https://api-inference.modelscope.cn/v1");
    expect(modelscope?.defaultModel).toBe("Qwen/Qwen3-8B");

    const groq = QUICK_PRESETS.find((p) => p.id === "groq");
    expect(groq?.baseUrl).toBe("https://api.groq.com/openai/v1");
    expect(groq?.defaultModel).toBe("llama-3.1-8b-instant");

    const openrouter = QUICK_PRESETS.find((p) => p.id === "openrouter");
    expect(openrouter?.defaultModel).toBe(
      "nvidia/nemotron-3-ultra-550b-a55b:free",
    );
    expect(openrouter?.models.some((m) => m.id === "openrouter/auto")).toBe(
      true,
    );

    const gemini = QUICK_PRESETS.find((p) => p.id === "gemini");
    expect(
      gemini?.models.some((m) => m.id === "gemini-3.1-flash-lite"),
    ).toBe(true);
  });

  it("2) free-tier-client.ts calls apiRequest against exact §3.1/§3.2 routes", async () => {
    const readiness = await fetchFreeTierReadiness(false);
    expect(readiness.beginner_cloud_providers).toHaveLength(2);
    expect(readiness.beginner_cloud_providers[0].requires_credit_card).toBe(
      false,
    );
    expect(readiness.beginner_cloud_providers[1].oauth_pkce_supported).toBe(
      true,
    );

    await startOpenRouterOAuth();
    await getOpenRouterOAuthStatus("oauth_state_fixture_1");
    await completeOpenRouterOAuth({
      state: "oauth_state_fixture_1",
      code: "abc",
    });
    await fetchSilentLocalDiscovery(true);
    await setFreeFailoverEnabled(true);
    await encodeSetupShortcode({
      mode: "key",
      pin: "1234",
      provider: "zhipu",
      model: "glm-4.7-flash",
      base_url: "https://open.bigmodel.cn/api/paas/v4",
      api_key: "fixture-key-value",
    });
    await previewSetupShortcode({
      raw_code: "LUCERN-SETUP-1:FIXTURE",
      pin: "1234",
    });
    await applySetupShortcode({
      raw_code: "LUCERN-SETUP-1:FIXTURE",
      pin: "1234",
    });
    await createFamilyProxySession({ allowed_models: ["glm-4.7-flash"] });
    await listLanDevices();
    await revokeLanDevice("dev_child_1");

    const calledRoutes = testMocks.apiRequest.mock.calls.map(
      ([m, r]) => `${String(m).toUpperCase()} ${String(r)}`,
    );
    expect(calledRoutes).toContain("GET /api/settings/onboarding/readiness");
    expect(calledRoutes).toContain("POST /api/settings/oauth/openrouter/start");
    expect(calledRoutes).toContain("GET /api/settings/oauth/openrouter/status");
    expect(calledRoutes).toContain(
      "POST /api/settings/oauth/openrouter/complete",
    );
    expect(calledRoutes).toContain(
      "GET /api/settings/local-runtimes/silent-discovery",
    );
    expect(calledRoutes).toContain("PUT /api/routing/policy");
    expect(calledRoutes).toContain("POST /api/setup-shortcode/encode");
    expect(calledRoutes).toContain("POST /api/setup-shortcode/preview");
    expect(calledRoutes).toContain("POST /api/setup-shortcode/apply");
    expect(calledRoutes).toContain("POST /api/lan-pairing/sessions");
    expect(calledRoutes).toContain("GET /api/lan-pairing/devices");
    expect(calledRoutes).toContain(
      "DELETE /api/lan-pairing/devices/{device_id}",
    );
  });

  it("3) CloudFreeKeyStep renders silent local discovery banner, OpenRouter OAuth & lazy ParentSetupModal trigger", async () => {
    const onReady = vi.fn();
    render(
      <CloudFreeKeyStep
        onReady={onReady}
        onSelectLocal={vi.fn()}
        onSelectSample={vi.fn()}
      />,
    );

    const banner = await screen.findByTestId("wizard-silent-local-banner");
    expect(banner).toHaveTextContent("Ollama");
    expect(banner).toHaveTextContent("qwen2.5:7b");

    expect(screen.getByTestId("wizard-openrouter-oauth-btn")).toHaveTextContent(
      "OpenRouter 一键登录（免费层）",
    );
    expect(screen.getByTestId("wizard-parent-setup-btn")).toHaveTextContent(
      "使用家长/老师代配口令",
    );

    fireEvent.click(screen.getByTestId("wizard-parent-setup-btn"));
    expect(
      await screen.findByTestId("parent-setup-modal-body"),
    ).toBeInTheDocument();
  });

  it("4) FreeTierHubPanel renders domestic/international cards, OpenRouter PKCE + manual fallback, FREE_FAILOVER toggle & local rescan", async () => {
    const onProviderConfigured = vi.fn();
    render(
      <FreeTierHubPanel
        onProviderConfigured={onProviderConfigured}
        onOpenParentSetup={vi.fn()}
      />,
    );

    expect(await screen.findByTestId("free-hub-card-zhipu")).toBeInTheDocument();
    expect(screen.getByTestId("free-hub-card-openrouter")).toBeInTheDocument();
    expect(screen.getByTestId("free-hub-domestic-group")).toBeInTheDocument();
    expect(
      screen.getByTestId("free-hub-international-group"),
    ).toBeInTheDocument();

    // Toggle FREE_FAILOVER
    const failoverToggle = screen.getByTestId("free-hub-failover-toggle");
    expect(failoverToggle).toHaveAttribute("aria-checked", "false");
    fireEvent.click(failoverToggle);
    await waitFor(() => {
      expect(failoverToggle).toHaveAttribute("aria-checked", "true");
    });

    // Rescan local silent discovery
    fireEvent.click(screen.getByTestId("free-hub-rescan-btn"));
    await waitFor(() => {
      expect(testMocks.apiRequest).toHaveBeenCalledWith(
        "get",
        "/api/settings/local-runtimes/silent-discovery",
        expect.objectContaining({ query: { refresh: true } }),
      );
    });

    // Manual OpenRouter callback fallback
    const manualInput = screen.getByTestId("free-hub-openrouter-manual-input");
    fireEvent.change(manualInput, {
      target: {
        value:
          "http://127.0.0.1:8001/api/settings/oauth/openrouter/callback?code=CODE123&state=oauth_state_fixture_1",
      },
    });
    fireEvent.click(screen.getByTestId("free-hub-openrouter-manual-submit"));
    await waitFor(() => {
      expect(screen.getByTestId("free-hub-openrouter-success")).toBeInTheDocument();
    });
    expect(onProviderConfigured).toHaveBeenCalled();
  });

  it("5) ParentSetupModal handles Tab 1 (encode master_key_detected warning + preview masked key + apply) & Tab 2 (family_proxy + revoke)", async () => {
    const onApplied = vi.fn();
    render(
      <ParentSetupModal
        open
        onClose={vi.fn()}
        initialTab="shortcode"
        onApplied={onApplied}
      />,
    );

    // Parent encode with master_key_detected warning
    fireEvent.change(screen.getByTestId("parent-setup-encode-apikey"), {
      target: { value: "fixture-parent-key" },
    });
    fireEvent.change(screen.getByTestId("parent-setup-encode-pin"), {
      target: { value: "5678" },
    });
    fireEvent.click(screen.getByTestId("parent-setup-generate-btn"));
    expect(
      await screen.findByTestId("parent-setup-master-key-warning"),
    ).toBeInTheDocument();

    // Switching encode mode to lan_proxy clears base_url to "" for backend ephemeral port auto-discovery
    fireEvent.change(screen.getByTestId("parent-setup-encode-mode"), {
      target: { value: "lan_proxy" },
    });
    const baseUrlInput = screen.getByTestId(
      "parent-setup-encode-baseurl",
    ) as HTMLInputElement;
    expect(baseUrlInput.value).toBe("");
    fireEvent.click(screen.getByTestId("parent-setup-generate-btn"));
    await waitFor(() => {
      expect(testMocks.apiRequest).toHaveBeenCalledWith(
        "post",
        "/api/setup-shortcode/encode",
        expect.objectContaining({
          body: expect.objectContaining({
            mode: "lan_proxy",
            base_url: "",
          }),
        }),
      );
    });

    // Student preview + apply
    fireEvent.change(screen.getByTestId("parent-setup-import-input"), {
      target: { value: "LUCERN-SETUP-1:FIXTURE" },
    });
    fireEvent.change(screen.getByTestId("parent-setup-import-pin"), {
      target: { value: "5678" },
    });
    fireEvent.click(screen.getByTestId("parent-setup-preview-btn"));
    const previewCard = await screen.findByTestId("parent-setup-preview-card");
    expect(previewCard).toHaveTextContent("test-...1234");
    expect(previewCard).not.toHaveTextContent("fixture-parent-key");

    fireEvent.click(screen.getByTestId("parent-setup-apply-btn"));
    await waitFor(() => {
      expect(onApplied).toHaveBeenCalled();
    });

    // Tab 2: Family Proxy (only active family_proxy devices appear; companion & revoked devices are excluded)
    fireEvent.click(screen.getByTestId("parent-setup-tab-btn-family-proxy"));
    expect(
      await screen.findByTestId("family-proxy-device-dev_child_1"),
    ).toBeInTheDocument();
    expect(screen.queryByTestId("family-proxy-device-dev_companion_1")).toBeNull();
    expect(screen.queryByTestId("family-proxy-device-dev_revoked_1")).toBeNull();

    fireEvent.click(screen.getByTestId("family-proxy-create-btn"));
    expect(await screen.findByTestId("family-proxy-pin")).toHaveTextContent(
      "482910",
    );
    expect(screen.getByTestId("family-proxy-lan-address")).toHaveTextContent(
      "http://192.168.1.88:9012/api/family-proxy/v1",
    );

    fireEvent.click(screen.getByTestId("family-proxy-revoke-dev_child_1"));
    await waitFor(() => {
      expect(testMocks.apiRequest).toHaveBeenCalledWith(
        "delete",
        "/api/lan-pairing/devices/{device_id}",
        expect.objectContaining({ path: { device_id: "dev_child_1" } }),
      );
    });
  });

  it("6) ProvidersWorkspace auto-opens ParentSetupModal Tab 1 when Electron setup handoff arrives via consumePendingSetupLink or onSetupHandoff", async () => {
    const fixtureUri = "lucern://setup?v=1&d=TEST_DEEP_LINK_FIXTURE";
    testMocks.consumePendingSetupLink.mockResolvedValueOnce(fixtureUri);

    render(<ProvidersWorkspace />);

    const importInput = (await screen.findByTestId(
      "parent-setup-import-input",
    )) as HTMLInputElement;
    expect(importInput.value).toBe(fixtureUri);
    expect(screen.getByTestId("parent-setup-tab-shortcode")).toBeInTheDocument();

    // Also verify push listener onSetupHandoff updates URI when invoked
    const pushedUri = "lucern://setup?v=1&d=TEST_PUSHED_FIXTURE";
    await act(async () => {
      for (const listener of testMocks.handoffListeners) {
        listener(pushedUri);
      }
    });
    await waitFor(() => {
      expect(
        (
          screen.getByTestId(
            "parent-setup-import-input",
          ) as HTMLInputElement
        ).value,
      ).toBe(pushedUri);
    });
    const modalBody = screen.getByTestId("parent-setup-modal-body");
    expect(
      within(modalBody).getByTestId("parent-setup-tab-btn-shortcode"),
    ).toHaveAttribute("aria-selected", "true");
  });

  it("7) Static hygiene assertions: 0 dark:, 0 transition-all, 0 #FFDD00, 0 as any / @ts-ignore / raw fetch, and 0 lib/*-api.ts", () => {
    const webRoot = path.resolve(__dirname, "../..");
    const t3Files = [
      "features/free-tier-hub/transport/free-tier-client.ts",
      "features/free-tier-hub/components/FreeTierHubPanel.tsx",
      "features/free-tier-hub/components/ParentSetupModal.tsx",
      "components/chat/home/onboarding/CloudFreeKeyStep.tsx",
      "components/chat/home/onboarding/provider-options.ts",
    ];

    for (const rel of t3Files) {
      const content = fs.readFileSync(path.join(webRoot, rel), "utf8");
      expect(content).not.toMatch(/\bdark:/);
      expect(content).not.toMatch(/\btransition-all\b/);
      expect(content).not.toContain("#FFDD00");
      expect(content).not.toMatch(/\bas\s+any\b/);
      expect(content).not.toContain("@ts-expect-error");
      expect(content).not.toContain("@ts-ignore");
    }

    const clientSrc = fs.readFileSync(
      path.join(webRoot, "features/free-tier-hub/transport/free-tier-client.ts"),
      "utf8",
    );
    expect(clientSrc).toContain("@/shared/api/typed-client");
    expect(clientSrc).not.toMatch(/\bfetch\s*\(/);
    expect(clientSrc).not.toContain("@/contracts/generated/");
    expect(clientSrc).not.toContain("as unknown as");
    expect(
      fs.existsSync(path.join(webRoot, "lib/free-tier-api.ts")),
    ).toBe(false);
  });
});
