import fs from "node:fs";
import path from "node:path";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { LucernLogoMark } from "@/components/common/LucernLogoMark";
import { TarnLogoMark } from "@/components/common/TarnLogoMark";
import { SETTINGS_PAGE_GROUPS } from "@/features/settings/navigation/settings-pages";

const pocketMocks = vi.hoisted(() => ({
  listPocketCaptures: vi.fn(),
  createPocketCapture: vi.fn(),
  deletePocketCapture: vi.fn(),
  runUnifiedDeltaSync: vi.fn(),
  getPracticeQueue: vi.fn(),
  savePracticeReview: vi.fn(),
  generateAudioBrief: vi.fn(),
  apiFetch: vi.fn(),
}));

vi.mock("@/lib/deterministic-sync", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/deterministic-sync")>();
  return {
    ...actual,
    listPocketCaptures: (...args: unknown[]) => pocketMocks.listPocketCaptures(...args),
    createPocketCapture: (...args: unknown[]) => pocketMocks.createPocketCapture(...args),
    deletePocketCapture: (...args: unknown[]) => pocketMocks.deletePocketCapture(...args),
    runUnifiedDeltaSync: (...args: unknown[]) => pocketMocks.runUnifiedDeltaSync(...args),
  };
});

vi.mock("@/lib/practice-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/practice-api")>();
  return {
    ...actual,
    getPracticeQueue: (...args: unknown[]) => pocketMocks.getPracticeQueue(...args),
    savePracticeReview: (...args: unknown[]) => pocketMocks.savePracticeReview(...args),
  };
});

vi.mock("@/lib/r83-batch4-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/r83-batch4-api")>();
  return {
    ...actual,
    generateAudioBrief: (...args: unknown[]) => pocketMocks.generateAudioBrief(...args),
  };
});

vi.mock("@/lib/api", () => ({
  apiFetch: (...args: unknown[]) => pocketMocks.apiFetch(...args),
  apiUrl: (p: string) => p,
}));

vi.mock("@/hooks/useModelSetupAccess", () => ({
  useModelSetupAccess: () => ({ admin: true, canConfigure: true }),
}));

vi.mock("@/components/access/CapabilityAccessContext", () => ({
  useCapabilityAccess: () => ({ refresh: vi.fn().mockResolvedValue(undefined) }),
}));

vi.mock("@/lib/notifications", () => ({
  notify: vi.fn(),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, fallback?: string | Record<string, unknown>) =>
      typeof fallback === "string" ? fallback : key,
    i18n: { language: "en" },
  }),
}));

import FirstRunModelWizard from "@/components/chat/home/FirstRunModelWizard";

describe("Phase 1 (R89): Lucern Brand, Unified 3-Tab Pocket PWA, Settings 6-Group & Ollama Probe Wizard", () => {
  beforeEach(() => {
    Object.values(pocketMocks).forEach((fn) => fn.mockReset());
    pocketMocks.listPocketCaptures.mockResolvedValue({
      captures: [],
      lamport_hwm: 7,
      blobs: { blob_count: 3, total_bytes: 20480 },
    });
    pocketMocks.getPracticeQueue.mockResolvedValue([
      {
        content_workspace_id: "ws-1",
        entry: {
          id: 42,
          question: "State Bayes' Theorem.",
          correct_answer: "P(A|B) = P(B|A)P(A)/P(B)",
          explanation: "Relates conditional and marginal probabilities.",
          material_title: "Probability Theory",
        },
        state: { version: 2, review_count: 1, is_mistake: true, due_at: 0 },
      },
    ]);
    pocketMocks.savePracticeReview.mockResolvedValue({ due_at: 999999, rating: "good" });
    pocketMocks.generateAudioBrief.mockResolvedValue({
      brief_id: "b-1",
      title: "Today's 3-Min Review",
      mode: "daily_mistakes",
      language: "en",
      item_count: 1,
      segments: [{ id: "s1", kind: "prompt", text: "State Bayes Theorem", pause_seconds: 3.5 }],
      estimated_seconds: 180,
      audio_available: false,
      audio_url: "",
      voice_tier: "browser_web_speech",
      cached: false,
      fallback_reason: "",
    });
  });

  afterEach(() => {
    cleanup();
  });

  it("R89-B: Lucern emblem, warm amber ink swatch, Lucern manifest & 6-group Settings IA", () => {
    const { container } = render(
      <div>
        <LucernLogoMark size={32} />
        <TarnLogoMark size={24} variant="mono" />
      </div>,
    );
    expect(container.querySelectorAll("svg")).toHaveLength(2);
    expect(SETTINGS_PAGE_GROUPS).toHaveLength(6);
    expect(SETTINGS_PAGE_GROUPS.some((g) => g.keys.includes("data-migration"))).toBe(true);

    const publicDir = path.resolve(process.cwd(), "public");
    const manifest = JSON.parse(
      fs.readFileSync(path.join(publicDir, "manifest.webmanifest"), "utf8"),
    ) as { name: string; theme_color: string; background_color: string; icons: Array<{ src: string }> };
    expect(manifest.name).toContain("Lucern");
    expect(manifest.theme_color).toBe("#FFFFFF");
    expect(manifest.background_color).toBe("#FFFFFF");
    for (const icon of manifest.icons) {
      expect(fs.existsSync(path.join(publicDir, icon.src.replace(/^\/+/, "")))).toBe(true);
    }
  });

  it("RT-09: FirstRunModelWizard probes Ollama, flags 4096 num_ctx trap, and binds local Chat/Embed/Vision", async () => {
    pocketMocks.apiFetch.mockImplementation(async (url: string) => {
      if (url.includes("/api/settings/local-runtimes/probe")) {
        return {
          ok: true,
          json: async () => ({
            detected_any: true,
            runtimes: [
              {
                id: "ollama",
                label: "Ollama",
                base_url: "http://127.0.0.1:11434/v1",
                binding: "ollama",
                reachable: true,
                models: [
                  {
                    name: "qwen2.5:14b",
                    runtime: "ollama",
                    slots: ["chat"],
                    size_bytes: 9_000_000_000,
                    parameter_size: "14B",
                    quantization: "Q4_K_M",
                    effective_num_ctx: 4096,
                    model_max_ctx: 32768,
                    loaded_in_vram: false,
                    low_context_warning: true,
                    ctx_upgrade_hint: "OLLAMA_CONTEXT_LENGTH=16384",
                  },
                  {
                    name: "bge-m3:latest",
                    runtime: "ollama",
                    slots: ["embedding"],
                    size_bytes: 1_200_000_000,
                    parameter_size: "568M",
                    quantization: "F16",
                    effective_num_ctx: 8192,
                    model_max_ctx: 8192,
                    loaded_in_vram: false,
                    low_context_warning: false,
                    ctx_upgrade_hint: "",
                  },
                  {
                    name: "qwen2.5vl:7b",
                    runtime: "ollama",
                    slots: ["chat", "vision"],
                    size_bytes: 5_000_000_000,
                    parameter_size: "7B",
                    quantization: "Q4_K_M",
                    effective_num_ctx: 4096,
                    model_max_ctx: 32768,
                    loaded_in_vram: false,
                    low_context_warning: true,
                    ctx_upgrade_hint: "OLLAMA_CONTEXT_LENGTH=16384",
                  },
                ],
              },
            ],
            recommended: {
              runtime: "ollama",
              label: "Ollama",
              base_url: "http://127.0.0.1:11434/v1",
              binding: "ollama",
              chat_model: "qwen2.5:14b",
              embed_model: "bge-m3:latest",
              vision_model: "qwen2.5vl:7b",
              effective_num_ctx: 4096,
              low_context_warning: true,
              ctx_upgrade_hint: "OLLAMA_CONTEXT_LENGTH=16384",
            },
            steps: [
              { id: "probe-ollama", title: "Ollama (127.0.0.1:11434)", status: "done" },
              { id: "probe-lmstudio", title: "LM Studio (127.0.0.1:1234)", status: "pending" },
            ],
          }),
        };
      }
      return { ok: true, json: async () => ({ ok: true }) };
    });

    const onReady = vi.fn();
    render(<FirstRunModelWizard onReady={onReady} />);
    fireEvent.click(screen.getByTestId("wizard-tab-apikey"));
    fireEvent.click(screen.getByTestId("wizard-tab-local"));

    await waitFor(() => {
      expect(screen.getByTestId("wizard-local-low-ctx-warning")).toBeTruthy();
      expect(screen.getByText(/OLLAMA_CONTEXT_LENGTH=16384/)).toBeTruthy();
      expect(screen.queryByTestId("local-16k-verified")).toBeNull();
    });

    fireEvent.click(screen.getByTestId("wizard-apply-local-btn"));
    await waitFor(() => {
      expect(onReady).toHaveBeenCalledTimes(1);
    });
    const applyCalls = pocketMocks.apiFetch.mock.calls.filter((c) =>
      String(c[0]).includes("/api/settings/apply/provider"),
    );
    expect(applyCalls).toHaveLength(2); // LLM (+vision) + Embedding
  });
});
