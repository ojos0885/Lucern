import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { CloudFreeKeyStep } from "@/components/chat/home/onboarding/CloudFreeKeyStep";
import { consumeColdStartupDestination, setStartupViewMode } from "@/lib/startup-view";
import { TaskWaitStatus } from "@/components/activity/TaskWaitStatus";
import type { ChatState } from "@/features/chat/ChatStateAdapter";
import { reconnectDelay, shouldReconnect } from "@/features/chat/transport/reconnect-policy";
import { setFeedbackMode, setFeedbackSoundEnabled } from "@/lib/feedback-experience";
import {
  getFeedbackAudioStatsForTests,
  playFeedbackTone,
  resetFeedbackAudioForTests,
} from "@/lib/feedback-sound";

const mocks = vi.hoisted(() => ({
  apiFetch: vi.fn(),
  reportInternationalNetworkFailure: vi.fn(),
  notify: vi.fn(),
}));

vi.mock("@/lib/network-reachability", () => ({
  reportInternationalNetworkFailure: mocks.reportInternationalNetworkFailure,
}));

vi.mock("@/lib/api", () => ({
  apiFetch: (...args: unknown[]) => mocks.apiFetch(...args),
  apiUrl: (path: string) => path,
}));

vi.mock("@/lib/notifications", () => ({
  notify: (...args: unknown[]) => mocks.notify(...args),
}));

const stableT = (key: string, opts?: { defaultValue?: string }) => opts?.defaultValue || key;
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

describe("R73 Phase 0 Frontend Hardening (P0-1, P0-5, P0-6)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
    sessionStorage.clear();
  });

  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });

  it("P0-1: startup-view checks needsModelSetup BEFORE setting COLD_BOOT_ROUTED_KEY", () => {
    setStartupViewMode("learning");
    const first = consumeColdStartupDestination({ pathname: "/", needsModelSetup: true });
    expect(first).toBeNull();
    // Subsequent call after model setup completes must still be eligible to route
    const second = consumeColdStartupDestination({ pathname: "/", needsModelSetup: false });
    expect(second).toBe("/learning");
  });

  it("P0-1: FirstRunModelWizard rejects auth_error, offers secondary confirm on unavailable, and retries an apply conflict on explicit request", async () => {
    let probeReply: Record<string, unknown> = { status: "auth_error", message: "Invalid API key" };
    let applyStatus = 200;
    let applyBody: Record<string, unknown> = { catalog: {} };

    mocks.apiFetch.mockImplementation(async (url: string) => {
      if (url.includes("/model-onboarding")) {
        return new Response(JSON.stringify({ plans: [], revision: "r0", active: null }), { status: 200 });
      }
      if (url === "/api/settings/test-provider") {
        return new Response(JSON.stringify(probeReply), { status: 200 });
      }
      if (url === "/api/settings/apply/provider") {
        return new Response(JSON.stringify(applyBody), { status: applyStatus });
      }
      return new Response(JSON.stringify({}), { status: 200 });
    });

    const onReady = vi.fn();
    render(<CloudFreeKeyStep onSelectSample={vi.fn()} onSelectLocal={vi.fn()} onReady={onReady} />);
    fireEvent.click(screen.getByTestId("wizard-advanced-options").querySelector("summary")!);
    fireEvent.click(screen.getByTestId("wizard-preset-siliconflow"));
    fireEvent.change(screen.getByTestId("wizard-apikey-input"), { target: { value: "sk-bad-key" } });
    fireEvent.click(screen.getByTestId("wizard-apply-apikey-btn"));

    // 1. auth_error must hard-block and NOT call apply/provider
    expect(await screen.findByText(/Invalid API key/)).toBeVisible();
    expect(mocks.apiFetch.mock.calls.some(([u]) => u === "/api/settings/apply/provider")).toBe(false);

    // 2. unavailable relay offers explicit secondary confirmation button
    probeReply = { status: "unavailable", message: "Relay blocks /models probe" };
    fireEvent.click(screen.getByTestId("wizard-apply-apikey-btn"));
    const saveAnyway = await screen.findByTestId("wizard-save-anyway-btn");
    expect(saveAnyway).toBeVisible();

    applyStatus = 409;
    applyBody = { detail: { message: "Provider configuration changed" } };
    fireEvent.click(saveAnyway);
    expect(await screen.findByText("Provider configuration changed")).toBeVisible();
    expect(onReady).not.toHaveBeenCalled();
    expect(mocks.apiFetch.mock.calls.some(([url, init]) => url === "/api/settings" && init?.method === "PATCH")).toBe(false);

    applyStatus = 200;
    applyBody = { catalog: {} };
    probeReply = { status: "connected" };
    fireEvent.click(screen.getByTestId("wizard-apply-apikey-btn"));
    await waitFor(() => expect(onReady).toHaveBeenCalledOnce());
  });

  it.each([
    ["openai", "timeout", "", true],
    ["openai", "unreachable", "", true],
    ["openai", "auth_error", "", false],
    ["openai", "rate_limited", "", false],
    ["openai", "invalid_model", "", false],
    ["openai", "unreachable", "https://relay.example/v1", false],
    ["zhipu", "timeout", "", false],
  ] as const)("classifies %s probe %s at %s for network recovery", async (provider, status, relay, notify) => {
    mocks.apiFetch.mockImplementation(async (url: string) => Response.json(
      url === "/api/settings/test-provider" ? { status, message: "Probe finished" } : {}
    ));
    render(<CloudFreeKeyStep onReady={vi.fn()} onSelectSample={vi.fn()} onSelectLocal={vi.fn()} />);
    fireEvent.click(screen.getByTestId("wizard-advanced-options").querySelector("summary")!);
    fireEvent.click(screen.getByTestId(`wizard-preset-${provider}`));
    if (relay) fireEvent.change(screen.getByTestId("wizard-baseurl-input"), {target: {value: relay}});
    fireEvent.change(screen.getByTestId("wizard-apikey-input"), {target: {value: "fixture-key"}});
    fireEvent.click(screen.getByTestId("wizard-apply-apikey-btn"));
    await waitFor(() => expect(mocks.apiFetch.mock.calls.some(([url]) => url.includes("/translate-error")) ||
      !!screen.queryByRole("alert")).toBe(true));
    expect(mocks.reportInternationalNetworkFailure).toHaveBeenCalledTimes(notify ? 1 : 0);
    expect(mocks.apiFetch.mock.calls.some(([url]) => url === "/api/settings/apply/provider")).toBe(false);
  });

  it("P0-5: active-turn reconnect ladder backs off [1..30]s, pauses at 60s, and TaskWaitStatus shows recovery buttons at 12s", async () => {
    expect(reconnectDelay(0, () => 0.5, { activeTurn: true })).toBe(1000);
    expect(reconnectDelay(5, () => 0.5, { activeTurn: true })).toBe(30000);
    expect(shouldReconnect({ attempt: 5, activeTurnId: "t1", pageVisible: true, elapsedDisconnectedMs: 60_000 })).toBe(false);

    vi.useFakeTimers();
    const onReconnect = vi.fn();
    const onAbandon = vi.fn();
    const baseState = {
      sessionKey: "s1",
      isStreaming: true,
      connectionState: "recovering",
      messages: [],
    } as unknown as ChatState;

    render(
      <TaskWaitStatus
        state={baseState}
        onCancel={vi.fn()}
        onReconnect={onReconnect}
        onAbandonAndResend={onAbandon}
      />,
    );
    expect(screen.queryByTestId("task-wait-reconnect-btn")).toBeNull();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(12_100);
    });
    const reconnectBtn = screen.getByTestId("task-wait-reconnect-btn");
    const abandonBtn = screen.getByTestId("task-wait-abandon-resend-btn");
    fireEvent.click(reconnectBtn);
    fireEvent.click(abandonBtn);
    expect(onReconnect).toHaveBeenCalledOnce();
    expect(onAbandon).toHaveBeenCalledOnce();
  });

  it("P0-6: unmuting from silent pack restores crisp, and pure mode blocks automatic playFeedbackTone", () => {
    localStorage.setItem("dt_equipped_sound_pack", "silent");
    setFeedbackSoundEnabled(true);
    expect(localStorage.getItem("dt_equipped_sound_pack")).toBe("crisp");

    resetFeedbackAudioForTests();
    setFeedbackMode("pure");
    playFeedbackTone("hit");
    expect(getFeedbackAudioStatsForTests().sharedBusCreateCount).toBe(0);
  });
});
