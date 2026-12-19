import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import FirstRunModelWizard from "@/components/chat/home/FirstRunModelWizard";

const stableAccess = { owner: "single-user", admin: true };
const stableCapAccess = { refresh: vi.fn().mockResolvedValue(undefined) };
const stableI18n = { language: "en" };

vi.mock("@/lib/api", () => ({
  apiFetch: vi.fn(async () => ({
    ok: true,
    json: async () => ({ detected_any: false, runtimes: [], recommended: { chat_model: "" }, steps: [] }),
  })),
  apiUrl: (path: string) => path,
}));

vi.mock("@/hooks/useModelSetupAccess", () => ({
  useModelSetupAccess: () => stableAccess,
}));

vi.mock("@/components/access/CapabilityAccessContext", () => ({
  useCapabilityAccess: () => stableCapAccess,
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      opts && Object.keys(opts).length > 0 ? `${key}:${JSON.stringify(opts)}` : key,
    i18n: stableI18n,
  }),
}));

vi.mock("@/lib/onboarding-api", () => ({
  fetchZeroKeyReadiness: vi.fn(async () => ({
    llm_configured: false,
    zero_key_ready: true,
    sample_packs: ["stem_math"],
    local_ai: { detected: false, ready_for_one_click: false },
    hardware_recommendation: null,
    zero_key_capabilities: [],
  })),
  detectSmartPaste: vi.fn(),
  translateConnectionError: vi.fn(),
}));

vi.mock("@/lib/practice-export-api", () => ({
  installSamplePack: vi.fn(),
  getSamplePacksStatus: vi.fn(async () => ({ installed: [] })),
}));

vi.mock("@/lib/beta-telemetry", () => ({
  recordBetaEvent: vi.fn(async () => undefined),
}));

describe("first-run cloud, local, and sample setup paths", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    cleanup();
  });

  it("offers minimal desk first, reveals all three workbooks on sample entry, and keeps cloud setup reachable", async () => {
    const user = userEvent.setup();
    render(<FirstRunModelWizard onReady={vi.fn()} />);
    expect(await screen.findByTestId("onboarding-minimal-desk")).toBeVisible();
    await user.click(screen.getByTestId("onboarding-try-sample-btn"));
    expect(await screen.findByTestId("wizard-sample-panel")).toBeVisible();
    expect(screen.getAllByTestId(/^wizard-sample-install-/)).toHaveLength(3);
    expect(screen.queryByTestId("wizard-apikey-input")).toBeNull();
    await user.click(screen.getByTestId("wizard-tab-apikey"));
    expect(await screen.findByTestId("wizard-apikey-input")).toBeVisible();
    expect(screen.getByTestId("wizard-tab-local")).toBeVisible();
    expect(screen.queryByTestId("wizard-tab-web-bridge")).toBeNull();
    expect(screen.queryByTestId("wizard-banner-bridge-btn")).toBeNull();

    await user.click(screen.getByTestId("wizard-tab-sample"));
    expect(screen.getByTestId("onboarding-minimal-desk")).toBeVisible();
    expect(screen.queryByTestId("wizard-apikey-input")).toBeNull();
    await user.click(screen.getByTestId("wizard-tab-apikey"));
    expect(await screen.findByTestId("wizard-apikey-input")).toBeVisible();
  });

  it("keeps embedded setup focused on cloud and local models without invoking PIN sharing", async () => {
    const user = userEvent.setup();
    render(<FirstRunModelWizard onReady={vi.fn()} embedded />);
    expect(await screen.findByTestId("wizard-apikey-input")).toBeVisible();
    expect(screen.getByTestId("wizard-tab-apikey")).toHaveAttribute("aria-pressed", "true");
    expect(screen.queryByTestId("wizard-tab-web-bridge")).toBeNull();
    expect(screen.queryByTestId("wizard-pin-import-btn")).toBeNull();
    expect(screen.queryByTestId("wizard-pin-export-btn")).toBeNull();

    await user.click(screen.getByTestId("wizard-tab-local"));
    expect(await screen.findByTestId("wizard-local-panel")).toBeVisible();
    await user.click(screen.getByTestId("wizard-tab-apikey"));
    expect(await screen.findByTestId("wizard-apikey-input")).toBeVisible();
  });
});
