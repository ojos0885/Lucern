import React from "react";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { LocalVoicePacksCard } from "@/features/settings/sections/models/LocalVoicePacksCard";

const mocks = vi.hoisted(() => ({
  apiRequest: vi.fn(),
  notify: vi.fn(),
}));

vi.mock("@/shared/api/typed-client", () => ({
  apiRequest: (...args: unknown[]) => mocks.apiRequest(...args),
}));

vi.mock("@/lib/notifications", () => ({
  notify: (...args: unknown[]) => mocks.notify(...args),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      typeof opts?.defaultValue === "string" ? opts.defaultValue : key,
    i18n: { language: "en" },
  }),
}));

function makePack(
  status: string,
  errorCode: string | null = null,
  downloadedBytes = 0,
  verifiedAt?: string | null,
) {
  return {
    packs: [
      {
        pack_id: "kokoro_v1_1_zh",
        display_name: { zh: "Kokoro 双语语音包", en: "Kokoro Bilingual Voice Pack" },
        license_spdx: "Apache-2.0",
        total_bytes: 100 * 1024 * 1024,
        sample_rate: 24000,
        languages: ["zh", "en"],
        runtime_state: {
          status,
          downloaded_bytes: downloadedBytes,
          ...(verifiedAt !== undefined ? { verified_at: verifiedAt } : {}),
          error_code: errorCode,
        },
      },
    ],
    onnx_runtime_available: true,
    os_native_available: true,
  };
}

describe("Item 6: LocalVoicePacksCard error surfacing & Retry", () => {
  beforeEach(() => {
    mocks.apiRequest.mockReset();
    mocks.notify.mockReset();
  });

  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });

  it("maps backend error_code to plain-language alert without leaking snake_case and renders Retry button", async () => {
    mocks.apiRequest.mockResolvedValue(makePack("not_installed", "insufficient_disk_space"));

    render(<LocalVoicePacksCard />);

    const alert = await screen.findByTestId("local-voice-pack-error-kokoro_v1_1_zh");
    expect(alert).toHaveAttribute("role", "alert");
    expect(alert.textContent).toContain("disk space");
    expect(alert.textContent).not.toContain("insufficient_disk_space");

    const retryBtn = screen.getByTestId("local-voice-pack-retry-kokoro_v1_1_zh");
    expect(retryBtn).toHaveTextContent("Retry");
    fireEvent.click(retryBtn);
    await waitFor(() =>
      expect(mocks.apiRequest).toHaveBeenCalledWith(
        "post",
        "/api/voice/local-packs/{pack_id}/install",
        { path: { pack_id: "kokoro_v1_1_zh" } },
      ),
    );
  });

  it("detects silent drop from downloading -> not_installed without user cancel and surfaces Retry", async () => {
    vi.useFakeTimers();
    mocks.apiRequest
      .mockResolvedValueOnce(makePack("downloading", null, 20 * 1024 * 1024))
      .mockResolvedValueOnce(makePack("not_installed", null, 0));

    render(<LocalVoicePacksCard />);
    await act(async () => {
      await Promise.resolve();
    });
    expect(screen.getByText(/voice.localPacks.downloading/)).toBeInTheDocument();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(1300);
    });

    const alert = screen.getByTestId("local-voice-pack-error-kokoro_v1_1_zh");
    expect(alert).toHaveAttribute("role", "alert");
    expect(alert.textContent).toContain("network or proxy");
    expect(screen.getByTestId("local-voice-pack-retry-kokoro_v1_1_zh")).toHaveTextContent("Retry");
  });

  it("surfaces loadPacks() error with Retry button instead of silently returning null", async () => {
    mocks.apiRequest
      .mockRejectedValueOnce(new Error("Local service unreachable"))
      .mockResolvedValueOnce(makePack("ready", null, 100 * 1024 * 1024));

    render(<LocalVoicePacksCard />);

    const alert = await screen.findByTestId("local-voice-packs-load-error");
    expect(alert).toHaveAttribute("role", "alert");
    expect(alert).toHaveTextContent("Local service unreachable");

    fireEvent.click(screen.getByTestId("local-voice-packs-retry-load"));
    expect(await screen.findByText("voice.localPacks.readyStatus")).toBeInTheDocument();
  });

  it("surfaces handleCancel() failures via notify()", async () => {
    mocks.apiRequest
      .mockResolvedValueOnce(makePack("downloading", null, 1024))
      .mockRejectedValueOnce(new Error("Cancel rejected"));

    render(<LocalVoicePacksCard />);

    const cancelBtn = await screen.findByRole("button", { name: "voice.localPacks.cancel" });
    fireEvent.click(cancelBtn);

    await waitFor(() =>
      expect(mocks.notify).toHaveBeenCalledWith("Cancel rejected", { tone: "error" }),
    );
  });

  it("sanitizes handleUninstall() errors containing /api/... or snake_case via toPlainVoiceError", async () => {
    mocks.apiRequest
      .mockResolvedValueOnce(makePack("ready", null, 100 * 1024 * 1024))
      .mockRejectedValueOnce(
        new Error("DELETE /api/voice/local-packs/kokoro_v1_1_zh failed: file_in_use"),
      );

    render(<LocalVoicePacksCard />);

    const removeBtn = await screen.findByRole("button", { name: "voice.localPacks.remove" });
    fireEvent.click(removeBtn);

    await waitFor(() =>
      expect(mocks.apiRequest).toHaveBeenCalledWith(
        "delete",
        "/api/voice/local-packs/{pack_id}",
        { path: { pack_id: "kokoro_v1_1_zh" } },
      ),
    );
    await waitFor(() =>
      expect(mocks.notify).toHaveBeenCalledWith("Could not remove offline voice pack.", {
        tone: "error",
      }),
    );
    const firstArg = String(mocks.notify.mock.calls[0]?.[0] ?? "");
    expect(firstArg).not.toMatch(/\/api\/|\b[a-z]+_[a-z0-9_]+\b/i);
  });

  it("surfaces error and Retry CTA when status is ready with verified_at === null and error_code, while keeping unverified null-error ready packs as ready", async () => {
    mocks.apiRequest
      .mockResolvedValueOnce(
        makePack("ready", "sha256_mismatch:kokoro.onnx", 100 * 1024 * 1024, null),
      )
      .mockResolvedValueOnce({ status: "downloading" })
      .mockResolvedValueOnce(
        makePack("ready", null, 100 * 1024 * 1024, "2026-12-02T00:00:00Z"),
      );

    render(<LocalVoicePacksCard />);

    const alert = await screen.findByTestId("local-voice-pack-error-kokoro_v1_1_zh");
    expect(alert).toHaveAttribute("role", "alert");
    expect(alert.textContent).toContain("failed verification");
    expect(alert.textContent).not.toContain("sha256_mismatch");
    expect(screen.queryByText("voice.localPacks.readyStatus")).toBeNull();

    const retryBtn = screen.getByTestId("local-voice-pack-retry-kokoro_v1_1_zh");
    expect(retryBtn).toHaveTextContent("Retry");
    fireEvent.click(retryBtn);
    await waitFor(() =>
      expect(mocks.apiRequest).toHaveBeenCalledWith(
        "post",
        "/api/voice/local-packs/{pack_id}/install",
        { path: { pack_id: "kokoro_v1_1_zh" } },
      ),
    );
    expect(await screen.findByText("voice.localPacks.readyStatus")).toBeInTheDocument();

    cleanup();
    mocks.apiRequest.mockReset();
    mocks.apiRequest.mockResolvedValueOnce(
      makePack("ready", null, 100 * 1024 * 1024, null),
    );
    render(<LocalVoicePacksCard />);
    expect(await screen.findByText("voice.localPacks.readyStatus")).toBeInTheDocument();
    expect(screen.queryByTestId("local-voice-pack-error-kokoro_v1_1_zh")).toBeNull();
    expect(screen.getByRole("button", { name: "voice.localPacks.remove" })).toBeInTheDocument();

    cleanup();
    mocks.apiRequest.mockReset();
    mocks.apiRequest.mockResolvedValueOnce(
      makePack("ready", "stale_error", 100 * 1024 * 1024, "2026-12-02T00:00:00Z"),
    );
    render(<LocalVoicePacksCard />);
    expect(await screen.findByText("voice.localPacks.readyStatus")).toBeInTheDocument();
    expect(screen.queryByTestId("local-voice-pack-error-kokoro_v1_1_zh")).toBeNull();
  });
});
