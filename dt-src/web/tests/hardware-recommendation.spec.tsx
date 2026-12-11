import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { HardwareRecommendationPanel } from "../components/settings/HardwareRecommendationPanel";
import { officialModelUrl, validateHardwareReport } from "../features/settings/hardware-report";

const { requestJson } = vi.hoisted(() => ({ requestJson: vi.fn() }));
vi.mock("@/shared/api/client", () => ({ requestJson }));
vi.mock("react-i18next", () => ({ useTranslation: () => ({
  t: (key: string, values: Record<string, unknown> = {}) => key.replace(/\{\{(\w+)\}\}/g, (_, name: string) => String(values[name] ?? name)),
  i18n: { language: "en" },
}) }));

const profile = {
  profile_id: "candidate", tier: "H2", backend: "cuda", dtype: "float16",
  embedding: { model: "Qwen/Qwen3-Embedding-0.6B", dimensions: 1024, max_input_tokens: 1024, source: "https://huggingface.co/Qwen/Qwen3-Embedding-0.6B" },
  reranker: { model: "BAAI/bge-reranker-base", pair_max_input_tokens: 512 },
  readiness: "needs_validation", reasons: ["candidate_not_locally_validated"], verified: false,
};
const fixture = () => ({
  schema_version: 1, observed_at: "2026-11-01T00:00:00Z", status: "ok", warnings: [],
  hardware: { cpu: { name: "Test CPU" }, memory: { installed_bytes: 16 * 1024 ** 3, available_bytes: 7 * 1024 ** 3 },
    gpus: [{ name: "Test GPU", memory_kind: "dedicated", total_bytes: 8 * 1024 ** 3, available_bytes: null }], disk: { available_bytes: null } },
  capacity: { highest_tier: "H2", unit: "GiB" }, recommended: profile, alternatives: [],
  current_configuration: { status: "configured", embedding: { model: "existing-model", dimensions: 1024, batch_size: 16 } },
});

describe("hardware recommendations", () => {
  beforeEach(() => { requestJson.mockReset(); });
  it("detects only on request and displays current configuration separately from an unverified candidate", async () => {
    requestJson.mockResolvedValue(fixture());
    render(<HardwareRecommendationPanel />);
    expect(requestJson).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Detect hardware and recommend" }));
    await screen.findByText("existing-model");
    expect(screen.getByText("Current configuration: 1024 dimensions · batch 16")).toBeVisible();
    expect(screen.getByText(/Check the computer running (?:Lucern|TARN|DeepTutor)/)).toBeVisible();
    expect(screen.getByText("Qwen/Qwen3-Embedding-0.6B")).toBeVisible();
    expect(screen.getByText("Needs a local performance and quality test")).toBeVisible();
    expect(screen.getAllByText(/Not detected/).length).toBeGreaterThan(0);
    expect(requestJson).toHaveBeenCalledWith(expect.stringContaining("/api/system/model-recommendations?refresh=true"), expect.objectContaining({ signal: expect.any(AbortSignal) }));
    expect(requestJson.mock.calls[0][1].method).toBeUndefined();
    expect(screen.queryByRole("button", { name: /apply|download/i })).not.toBeInTheDocument();
  });
  it("retains the previous result with an explicit failure message when refresh fails", async () => {
    requestJson.mockResolvedValueOnce(fixture()).mockRejectedValueOnce(new Error("500"));
    render(<HardwareRecommendationPanel />);
    fireEvent.click(screen.getByRole("button", { name: "Detect hardware and recommend" }));
    await screen.findByText("existing-model");
    fireEvent.click(screen.getByRole("button", { name: "Refresh detection" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("previous detection");
    expect(screen.getByText("existing-model")).toBeVisible();
    expect(screen.queryByText(/No model candidate fits/)).not.toBeInTheDocument();
  });
  it("distinguishes no viable candidate from a failed hardware request", async () => {
    requestJson.mockResolvedValue({ ...fixture(), recommended: null, warnings: [{ code: "current_resources_limit_candidates" }] });
    render(<HardwareRecommendationPanel />);
    fireEvent.click(screen.getByRole("button", { name: "Detect hardware and recommend" }));
    await screen.findByText(/No model candidate fits/);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.getByText("existing-model")).toBeVisible();
  });
  it("uses a cached observation for preference changes and does not mutate configuration", async () => {
    requestJson.mockResolvedValue(fixture());
    render(<HardwareRecommendationPanel />);
    fireEvent.click(screen.getByRole("button", { name: "Detect hardware and recommend" }));
    await screen.findByText("existing-model");
    fireEvent.change(screen.getByLabelText("Recommendation preference"), { target: { value: "speed" } });
    await waitFor(() => expect(requestJson).toHaveBeenCalledTimes(2));
    expect(requestJson.mock.calls[1][0]).toContain("refresh=false&preference=speed");
    expect(requestJson.mock.calls.every(([, init]) => !init.method || init.method === "GET")).toBe(true);
  });
  it("aborts an outstanding read when the settings page is closed", () => {
    requestJson.mockImplementation(() => new Promise(() => {}));
    const view = render(<HardwareRecommendationPanel />);
    fireEvent.click(screen.getByRole("button", { name: "Detect hardware and recommend" }));
    const signal = requestJson.mock.calls[0][1].signal;
    view.unmount(); expect(signal.aborted).toBe(true);
  });
  it("rejects malformed reports and unsafe model links", () => {
    expect(() => validateHardwareReport({ schema_version: 1 })).toThrow();
    expect(officialModelUrl("https://huggingface.co.evil.test/a")).toBeUndefined();
    expect(officialModelUrl("javascript:alert(1)")).toBeUndefined();
    expect(officialModelUrl(profile.embedding.source)).toBe(profile.embedding.source);
  });
  it("explicitly distinguishes an unreadable current configuration from removing it", async () => {
    requestJson.mockResolvedValue({ ...fixture(), current_configuration: { status: "unknown", embedding: null } });
    render(<HardwareRecommendationPanel />);
    fireEvent.click(screen.getByRole("button", { name: "Detect hardware and recommend" }));
    expect(await screen.findByText("Current model configuration could not be read. Your saved configuration is unchanged.")).toBeVisible();
    expect(screen.getByText("Qwen/Qwen3-Embedding-0.6B")).toBeVisible();
    expect(screen.queryByText("existing-model")).not.toBeInTheDocument();
  });
});
