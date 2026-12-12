import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { extractClipboardApiKeyCandidate, readClipboardApiKeyCandidate, confirmClipboardKey } from "@/lib/desktop-bridge";
import FirstRunModelWizard from "@/components/chat/home/FirstRunModelWizard";

const mocks = vi.hoisted(() => ({
  apiFetch: vi.fn(),
  installSamplePack: vi.fn(),
  push: vi.fn(),
}));

vi.mock("next/navigation", async (original) => ({
  ...(await original<object>()),
  useRouter: () => ({ push: mocks.push }),
}));

vi.mock("@/lib/api", () => ({
  apiFetch: (...args: unknown[]) => mocks.apiFetch(...args),
  apiUrl: (path: string) => path,
}));

vi.mock("@/lib/practice-export-api", () => ({
  getSamplePacksStatus: vi.fn(async () => ({installed: []})),
  installSamplePack: (...args: unknown[]) => mocks.installSamplePack(...args),
}));

const stableT = (key: string, opts?: Record<string, unknown>) => {
  if (opts?.defaultValue) return String(opts.defaultValue);
  if (opts && Object.keys(opts).length > 0) {
    return `${key}:${JSON.stringify(opts)}`;
  }
  return key;
};
const stableI18n = { language: "zh" };
const stableAccess = { owner: "single-user", admin: true };
const stableCapAccess = { refresh: vi.fn().mockResolvedValue(undefined) };

vi.mock("@/hooks/useModelSetupAccess", () => ({
  useModelSetupAccess: () => stableAccess,
}));

vi.mock("@/components/access/CapabilityAccessContext", () => ({
  useCapabilityAccess: () => stableCapAccess,
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: stableT,
    i18n: stableI18n,
  }),
}));

describe("4-Lane Zero-Threshold First-Run Onboarding", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.apiFetch.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url === "/api/settings/auto-detect-key") {
        const body = JSON.parse(String(init?.body || "{}"));
        return Response.json(body.hint_provider_id
          ? { detected: true, verified: true, provider_id: body.hint_provider_id }
          : { detected: false, verified: false, needs_provider_choice: true, models: [] });
      }
      if (url.includes("/api/settings/onboarding/readiness")) {
        return new Response(
          JSON.stringify({
            llm_configured: false,
            beginner_cloud_providers: [
              { id: "zhipu", binding: "openai", name_zh: "智谱", name_en: "Zhipu", region: "domestic",
                base_url: "https://open.bigmodel.cn/api/paas/v4", portal_url: "https://open.bigmodel.cn/usercenter/apikeys",
                recommended_model: "glm-4.7-flash", tier_kind: "permanent_free_model", cost_hint_zh: "指定模型免费", cost_hint_en: "Free on the listed model" },
              { id: "groq", binding: "openai", name_zh: "Groq", name_en: "Groq", region: "international",
                base_url: "https://api.groq.com/openai/v1", portal_url: "https://console.groq.com/keys",
                recommended_model: "sample-chat", tier_kind: "starter_credits", cost_hint_zh: "体验额度有上限", cost_hint_en: "Limited introductory credits" },
            ],
            zero_key_ready: true,
            zero_key_capabilities: [
              { id: "pdf_reader", title_zh: "PDF 阅读与高亮", title_en: "PDF Reader", href: "/reading" },
              { id: "fsrs_review", title_zh: "FSRS-6 复习", title_en: "FSRS-6 Review", href: "/practice" },
            ],
            sample_packs: ["exam_cert", "stem_math", "humanities_reading"],
            local_ai: {
              hardware: {
                ram_gb: 16,
                cpu_cores: 8,
                tier: "balanced",
                recommended_model: "qwen2.5:7b",
                pull_command: "ollama pull qwen2.5:7b",
                ollama_download_url: "https://ollama.com/download",
                summary_zh: "16GB 内存推荐 qwen2.5:7b，零费用离线运行",
                summary_en: "16GB RAM fits qwen2.5:7b locally for free",
              },
              ready_for_one_click: false,
              ready_runtime: "",
              ready_model: "",
              ready_base_url: "",
            },
          }),
          { status: 200 },
        );
      }
      if (url.includes("/api/settings/local-runtimes/probe")) {
        return new Response(
          JSON.stringify({
            runtime_state: "not_installed",
            detected_any: false,
            runtimes: [],
            recommended: {
              runtime: "",
              label: "",
              base_url: "",
              binding: "",
              chat_model: "",
              embed_model: "",
              vision_model: "",
              effective_num_ctx: 0,
              low_context_warning: false,
              ctx_upgrade_hint: "",
            },
            steps: [],
          }),
          { status: 200 },
        );
      }
      if (url.includes("/api/settings/onboarding/smart-paste")) {
        return new Response(
          JSON.stringify({
            detected: true,
            provider_id: "deepseek",
            confidence: "high",
            extracted_key: "sk-deepseek-clean-key-1234567890",
            masked_key: "sk-d...7890",
            base_url: "https://api.deepseek.com",
            recommended_model: "deepseek-chat",
            hint_zh: "已从 .env 自动提取 DeepSeek API Key",
            hint_en: "Extracted DeepSeek API key from .env snippet",
          }),
          { status: 200 },
        );
      }
      if (url.includes("/api/settings/onboarding/web-ai-bridge/stage-reply")) {
        return new Response(
          JSON.stringify({
            staged_count: 2,
            cards: [{ draft_id: "inbox_1" }, { draft_id: "inbox_2" }],
          }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({}), { status: 200 });
    });
    mocks.installSamplePack.mockResolvedValue({
      pack_id: "exam_cert",
      title: "在职考证 · CPA/法考速览包",
      question_count: 3,
      read_href: "/learning/reading/sample?material=sample-exam-cert",
      practice_href: "/learning/practice",
    });
  });

  afterEach(() => {
    cleanup();
  });

  it("opens an exam workbook without a key, then shows local hardware advice and the download link", async () => {
    render(<FirstRunModelWizard onReady={vi.fn()} />);

    expect(await screen.findByTestId("wizard-sample-panel")).toBeVisible();
    expect(screen.getAllByTestId(/^wizard-sample-install-/)).toHaveLength(3);
    fireEvent.click(screen.getByTestId("wizard-sample-install-exam-cert"));
    await waitFor(() => expect(mocks.installSamplePack).toHaveBeenCalledWith("exam_cert", "zh", expect.any(String)));
    expect(mocks.push).not.toHaveBeenCalled();
    fireEvent.click(await screen.findByTestId("wizard-sample-open-reader"));
    await waitFor(() => expect(mocks.push).toHaveBeenCalledWith(
      expect.stringContaining("/learning/reading/sample?material=sample-exam-cert"),
    ));

    fireEvent.click(screen.getByTestId("wizard-tab-local"));
    expect(await screen.findByText("16GB 内存推荐 qwen2.5:7b，零费用离线运行")).toBeVisible();
    expect(screen.getByRole("link", { name: "onboarding.zeroKey.downloadOllama" })).toHaveAttribute(
      "href", "https://ollama.com/download",
    );
  });

  it("extracts the API key when a learner pastes an .env snippet into the wizard", async () => {
    render(<FirstRunModelWizard onReady={vi.fn()} initialTab="apikey" />);
    await screen.findByTestId("wizard-apikey-input");

    expect(screen.queryByTestId("wizard-tab-web-bridge")).toBeNull();

    fireEvent.paste(screen.getByTestId("wizard-apikey-input"), {
      clipboardData: { getData: () => "DEEPSEEK_API_KEY=sk-deepseek-clean-key-1234567890" },
    });
    expect(await screen.findByTestId("wizard-smart-paste-note")).toHaveTextContent(
      "已从 .env 自动提取 DeepSeek API Key",
    );
    expect((screen.getByTestId("wizard-apikey-input") as HTMLInputElement).value).toBe(
      "sk-deepseek-clean-key-1234567890",
    );
  });


  it("asks once for the issuer of an ambiguous key and verifies only the selected provider", async () => {
    render(<FirstRunModelWizard onReady={vi.fn()} initialTab="apikey" />);
    await screen.findByTestId("wizard-apikey-input");
    const key = "sk-fixture-shared-prefix";
    fireEvent.change(screen.getByTestId("wizard-apikey-input"), { target: { value: key } });
    await waitFor(() => expect(screen.getByTestId("wizard-autodetect-unmatched")).toBeVisible());
    const probes = () => mocks.apiFetch.mock.calls
      .filter(([url]) => url === "/api/settings/auto-detect-key")
      .map(([, init]) => JSON.parse(init.body));
    expect(probes()).toEqual([{ api_key: key }]);
    fireEvent.click(screen.getByTestId("wizard-preset-dashscope"));
    await waitFor(() => expect(probes()).toEqual([
      { api_key: key }, { api_key: key, hint_provider_id: "dashscope" },
    ]));
    expect(mocks.apiFetch.mock.calls.some(([url]) => url === "/api/settings/fetch-models")).toBe(false);
  });

  it("keeps a provider identified in a pasted environment assignment through verification", async () => {
    render(<FirstRunModelWizard onReady={vi.fn()} initialTab="apikey" />);
    await screen.findByTestId("wizard-apikey-input");
    fireEvent.change(screen.getByTestId("wizard-apikey-input"), {
      target: { value: "DEEPSEEK_API_KEY=fixture-key-for-smart-paste" },
    });
    await waitFor(() => expect(mocks.apiFetch.mock.calls
      .filter(([url]) => url === "/api/settings/auto-detect-key")
      .map(([, init]) => JSON.parse(init.body))).toEqual([
        { api_key: "sk-deepseek-clean-key-1234567890", hint_provider_id: "deepseek" },
      ]));
  });

  it("retains the issuer of a public claim link for a key with a shared prefix", async () => {
    render(<FirstRunModelWizard onReady={vi.fn()} initialTab="apikey" />);
    const claim = await screen.findByTestId("wizard-claim-key-zhipu");
    expect(claim).toHaveAttribute("target", "_blank");
    expect(await screen.findByText("指定模型免费")).toBeVisible();
    expect(await screen.findByText("体验额度有上限")).toBeVisible();
    expect(screen.getByTestId("wizard-claim-key-groq")).toHaveAttribute("href", "https://console.groq.com/keys");
    fireEvent.click(claim);
    fireEvent.change(screen.getByTestId("wizard-apikey-input"), {target: {value: "sk-fixture-issued-shared-prefix"}});
    const attempts = () => mocks.apiFetch.mock.calls
      .filter(([url]) => url === "/api/settings/auto-detect-key")
      .map(([, init]) => JSON.parse(init.body));
    await waitFor(() => expect(attempts()).toEqual([
      {api_key: "sk-fixture-issued-shared-prefix", hint_provider_id: "zhipu"},
    ]));
    expect(mocks.apiFetch.mock.calls.some(([url]) => url === "/api/settings/fetch-models")).toBe(false);
  });

  it("keeps manual UUID paste available without automatic clipboard discovery", async () => {
    render(<FirstRunModelWizard onReady={vi.fn()} initialTab="apikey" />);
    const input = await screen.findByTestId("wizard-apikey-input") as HTMLInputElement;
    const uuid = "12345678-1234-4234-9234-1234567890ab";
    fireEvent.change(input, {target: {value: uuid}});
    expect(input.value).toBe(uuid);
    expect(screen.queryByTestId("clipboard-confirm")).toBeNull();
  });

  it("filters bare UUIDs and binds browser consent to one .env entry and fingerprint", async () => {
    expect(extractClipboardApiKeyCandidate("12345678-1234-4234-9234-1234567890ab")).toBe("");
    const raw = "TOKEN=other\nDEEPSEEK_API_KEY=sk-test-only-1234567890\nDB=unrelated";
    const readText = vi.fn().mockResolvedValue(raw);
    vi.stubGlobal("navigator", {clipboard: {readText}});
    try {
      const hint = await readClipboardApiKeyCandidate();
      expect(hint?.providerHint).toBe("DEEPSEEK");
      expect(JSON.stringify(hint)).not.toMatch(/test-only|unrelated/);
      expect(await confirmClipboardKey(hint!)).toBe("DEEPSEEK_API_KEY=sk-test-only-1234567890");
      readText.mockResolvedValue(raw + "\n");
      const second = await readClipboardApiKeyCandidate();
      readText.mockResolvedValue(raw);
      expect(await confirmClipboardKey(second!)).toBe("");
    } finally { vi.unstubAllGlobals(); }
  });

  it.each(["ignore", "cancel"])("keeps %s local and suppresses repeated discovery", async action => {
    const release = vi.fn();
    const desktop = {confirmClipboardKey: release, readClipboardKeyCandidate: vi.fn().mockResolvedValue({
      detected: true, providerHint: "GEMINI", maskedPreview: "…1234", fingerprint: action,
    })};
    vi.stubGlobal("deeptutorDesktop", desktop);
    try {
      const close = vi.fn();
      render(<FirstRunModelWizard onReady={vi.fn()} onDismiss={close} />);
      await screen.findByTestId("clipboard-ignore");
      fireEvent.click(screen.getByTestId(action === "ignore" ? "clipboard-ignore" : "wizard-close-btn"));
      fireEvent.focus(window);
      await waitFor(() => expect(desktop.readClipboardKeyCandidate.mock.calls.length).toBeGreaterThan(1));
      expect(screen.queryByTestId("clipboard-confirm")).toBeNull();
      expect(release).not.toHaveBeenCalled();
      expect(mocks.apiFetch.mock.calls.filter(([url]) => /auto-detect-key|smart-paste|catalog\/apply|fetch-models/.test(url))).toHaveLength(0);
    } finally { vi.unstubAllGlobals(); }
  });

  it("releases a clipboard key on confirmation and enters automatically once verified", async () => {
    const onReady = vi.fn();
    const prevDesktop = (window as unknown as { deeptutorDesktop?: unknown }).deeptutorDesktop;
    (window as unknown as { deeptutorDesktop?: unknown }).deeptutorDesktop = {
      readClipboardKeyCandidate: vi.fn().mockResolvedValue({ detected: true, providerHint: "GEMINI", maskedPreview: "…7890", fingerprint: "confirmed" }),
      confirmClipboardKey: vi.fn().mockResolvedValue({key: "AIzaSyClipboardAutoFillKey1234567890"}),
    };
    const baseImpl = mocks.apiFetch.getMockImplementation();
    mocks.apiFetch.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url.includes("/api/settings/auto-detect-key")) {
        return new Response(
          JSON.stringify({
            detected: true,
            verified: true,
            provider_id: "gemini",
            base_url: "https://generativelanguage.googleapis.com/v1beta/openai/",
            models: ["gemini-2.5-flash"],
          }),
          { status: 200 },
        );
      }
      if (url.includes("/api/settings/catalog/apply")) {
        return new Response(JSON.stringify({ ok: true }), { status: 200 });
      }
      if (url.includes("/api/settings/catalog")) {
        return new Response(
          JSON.stringify({
            profiles: [],
            active: { llm: null, embedding: null, tts: null },
          }),
          { status: 200 },
        );
      }
      return baseImpl ? baseImpl(url, init) : new Response(JSON.stringify({}), { status: 200 });
    });
    try {
      render(<FirstRunModelWizard onReady={onReady} />);
      const confirm = await screen.findByTestId("clipboard-confirm");
      expect(mocks.apiFetch.mock.calls.some(([url]) => url.includes("auto-detect-key"))).toBe(false);
      fireEvent.click(confirm);
      const input = (await screen.findByTestId("wizard-apikey-input")) as HTMLInputElement;
      await waitFor(() => expect(input.value).toBe("AIzaSyClipboardAutoFillKey1234567890"));
      await waitFor(() => expect(onReady).toHaveBeenCalledTimes(1), { timeout: 3000 });
    } finally {
      (window as unknown as { deeptutorDesktop?: unknown }).deeptutorDesktop = prevDesktop;
    }
  });
});
