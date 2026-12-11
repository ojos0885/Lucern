import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { BetaHealthExportCard } from "@/features/settings/sections/BetaHealthExportCard";

const mocks = vi.hoisted(() => ({
  apiFetch: vi.fn(),
}));

vi.mock("@/lib/api", () => ({
  apiFetch: (...args: unknown[]) => mocks.apiFetch(...args),
  apiUrl: (path: string) => path,
}));

vi.mock("@/shared/api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/shared/api/client")>();
  return {
    ...actual,
    apiFetch: (...args: unknown[]) => mocks.apiFetch(...args),
    requestJson: async (url: string, init?: RequestInit) => {
      const res = await mocks.apiFetch(url, init);
      if (!res.ok) throw new Error(String(res.status));
      return res.json();
    },
  };
});

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      opts && typeof opts.count !== "undefined" ? `${key}:${opts.count}` : key,
    i18n: { language: "zh" },
  }),
}));

const SAMPLE_REPORT = {
  filename: "lucern-diagnostics-20261127.zip",
  environment: { os: "Windows", python: "3.12" },
  redaction_gate: { passed: true, pass1_scrubs: 1, pass2_findings: 0, zero_leak_verified: true },
  members: [{ name: "manifest.json", size: 2, sha256: "a".repeat(64), content: "{}" }],
};

describe("BetaHealthExportCard (R75 Phase 2)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.apiFetch.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url.startsWith("/api/settings/diagnostics/bundle/preview?")) {
        return new Response(JSON.stringify(SAMPLE_REPORT), { status: 200 });
      }
      if (url === "/api/settings/diagnostics/bundle/export") {
        return new Response(new Uint8Array([80, 75]), {
          headers: { "content-type": "application/zip" },
        });
      }
      if (url === "/api/settings/beta-telemetry" && init?.method === "DELETE") {
        return new Response(JSON.stringify({ ok: true, deleted: 9 }), { status: 200 });
      }
      return new Response(JSON.stringify({ ok: true }), { status: 200 });
    });
  });

  afterEach(() => {
    cleanup();
  });

  it("shows parser availability without offering shell commands", async () => {
    mocks.apiFetch.mockResolvedValueOnce(new Response(JSON.stringify({
      plugins: [
        { id: "pdf_backend", name: "Built-in PDF reader", installed: true },
        { id: "docling", name: "Docling", installed: false },
      ],
    }), { status: 200 }));
    render(<BetaHealthExportCard />);

    fireEvent.click(screen.getByTestId("parser-plugins-probe-btn"));
    expect(await screen.findByText("synergy.parsers.installedBadge")).toBeVisible();
    expect(screen.getByText("Not installed")).toBeVisible();
    expect(screen.queryByRole("button", { name: /copy/i })).toBeNull();
    expect(screen.getByTestId("parser-plugins-panel").querySelector("code")).toBeNull();
  });

  it("previews members, saves a ZIP with the selected scope, and clears telemetry", async () => {
    const createUrl = vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:beta-health");
    const revokeUrl = vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    render(<BetaHealthExportCard />);

    expect(screen.getByTestId("beta-health-download-btn")).toBeDisabled();
    fireEvent.click(screen.getByLabelText("diagnostics.logs"));
    fireEvent.click(screen.getByTestId("beta-health-preview-btn"));
    expect(await screen.findByText("manifest.json", { exact: false })).toBeInTheDocument();
    expect(mocks.apiFetch).toHaveBeenCalledWith(
      "/api/settings/diagnostics/bundle/preview?include_beta_telemetry=true&include_logs=false",
      expect.anything(),
    );
    fireEvent.click(screen.getByTestId("beta-health-download-btn"));
    await waitFor(() => expect(clickSpy).toHaveBeenCalledOnce());
    expect(await screen.findByText("betaTelemetry.downloadDone")).toBeVisible();
    expect(mocks.apiFetch).toHaveBeenCalledWith("/api/settings/diagnostics/bundle/export",
      expect.objectContaining({ method: "POST", body: JSON.stringify({ include_beta_telemetry: true, include_logs: false }) }));

    fireEvent.click(screen.getByTestId("beta-health-clear-btn"));
    await waitFor(() => expect(screen.queryByText("manifest.json", { exact: false })).toBeNull());
    expect(await screen.findByText("betaTelemetry.clearedNotice")).toBeVisible();

    createUrl.mockRestore();
    revokeUrl.mockRestore();
    clickSpy.mockRestore();
  });
});
