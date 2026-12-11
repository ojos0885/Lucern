import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { CloudFreeKeyStep } from "@/components/chat/home/onboarding/CloudFreeKeyStep";

const mocks = vi.hoisted(() => ({
  apiFetch: vi.fn(),
  installSamplePack: vi.fn(),
}));

vi.mock("@/lib/api", () => ({
  apiFetch: (...args: unknown[]) => mocks.apiFetch(...args),
  apiUrl: (path: string) => path,
}));

vi.mock("@/lib/practice-export-api", () => ({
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

describe("v19 Codex M02 & M05 real interaction regressions", () => {
  const writeTextMock = vi.fn().mockResolvedValue(undefined);

  beforeEach(() => {
    vi.clearAllMocks();
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText: writeTextMock },
      configurable: true,
    });
    mocks.apiFetch.mockImplementation(async (url: string) => {
      if (url.includes("/api/settings/onboarding/readiness")) {
        return new Response(
          JSON.stringify({
            llm_configured: false,
            zero_key_ready: true,
            zero_key_capabilities: [],
            sample_packs: [],
            local_ai: {
              hardware: {
                ram_gb: 16,
                cpu_cores: 8,
                tier: "balanced",
                recommended_model: "qwen2.5:7b",
                pull_command: "ollama pull qwen2.5:7b",
                ollama_download_url: "https://ollama.com/download",
                summary_zh: "16GB",
                summary_en: "16GB",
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
        return new Response(JSON.stringify({ detected_any: false, runtimes: [], recommended: {}, steps: [] }), {
          status: 200,
        });
      }
      if (url.includes("/api/settings/onboarding/smart-paste")) {
        return new Response(
          JSON.stringify({
            detected: false,
            url_only_detected: true,
            provider_id: "custom",
            confidence: "url_only",
            extracted_key: "",
            masked_key: "",
            base_url: "http://localhost:11434/v1",
            recommended_model: "",
            hint_zh: "已识别本机接口地址（http://localhost:11434/v1），未检测到 API Key",
            hint_en: "Detected local endpoint URL without an API key",
          }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({}), { status: 200 });
    });
  });

  afterEach(() => {
    cleanup();
  });

  it("Codex M02: bare URL pasted into API key box clears key, fills baseUrl, and displays URL-only note", async () => {
    render(<CloudFreeKeyStep onSelectSample={vi.fn()} onSelectLocal={vi.fn()} onReady={vi.fn()} />);

    const keyInput = screen.getByTestId("wizard-apikey-input") as HTMLInputElement;
    fireEvent.change(keyInput, { target: { value: "http://localhost:11434/v1" } });

    expect(await screen.findByTestId("wizard-smart-paste-note")).toHaveTextContent("http://localhost:11434/v1");
    await waitFor(() => {
      expect(keyInput.value).toBe("");
    });
  });

  it("Codex v19 #03: bracketed IPv6 loopback bare URL clears API key and fills baseUrl cleanly", async () => {
    const baseImpl = mocks.apiFetch.getMockImplementation();
    mocks.apiFetch.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url.includes("/api/settings/onboarding/smart-paste") && String(init?.body || "").includes("[::1]")) {
        return new Response(
          JSON.stringify({
            detected: false,
            url_only_detected: true,
            provider_id: "custom",
            confidence: "url_only",
            extracted_key: "",
            masked_key: "",
            base_url: "http://[::1]:11434/v1",
            recommended_model: "",
            hint_zh: "已识别本机接口地址（http://[::1]:11434/v1），未检测到 API Key",
            hint_en: "Detected local endpoint URL without an API key",
          }),
          { status: 200 },
        );
      }
      return baseImpl ? baseImpl(url, init) : new Response(JSON.stringify({}), { status: 200 });
    });

    render(<CloudFreeKeyStep onSelectSample={vi.fn()} onSelectLocal={vi.fn()} onReady={vi.fn()} />);
    const keyInput = screen.getByTestId("wizard-apikey-input") as HTMLInputElement;
    fireEvent.change(keyInput, { target: { value: "http://[::1]:11434/v1" } });
    expect(await screen.findByTestId("wizard-smart-paste-note")).toHaveTextContent("http://[::1]:11434/v1");
    await waitFor(() => {
      expect(keyInput.value).toBe("");
    });
  });
});
