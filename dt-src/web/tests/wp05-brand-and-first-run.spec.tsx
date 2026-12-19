import fs from "node:fs";
import path from "node:path";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { domAnimation, LazyMotion } from "framer-motion";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import FirstRunModelWizard, {
  resolveLocalEmbeddingDimension,
} from "@/components/chat/home/FirstRunModelWizard";
import { LucernLogoMark } from "@/components/common/LucernLogoMark";

const mocks = vi.hoisted(() => ({
  apiFetch: vi.fn(),
  refreshCapabilities: vi.fn().mockResolvedValue(undefined),
}));

vi.mock("@/lib/api", () => ({
  apiFetch: (...args: unknown[]) => mocks.apiFetch(...args),
  apiUrl: (p: string) => p,
}));

vi.mock("@/hooks/useModelSetupAccess", () => ({
  useModelSetupAccess: () => ({ admin: true, authEnabled: false, role: "admin" }),
}));

vi.mock("@/components/access/CapabilityAccessContext", () => ({
  useCapabilityAccess: () => ({ refresh: mocks.refreshCapabilities }),
}));

vi.mock("@/lib/beta-telemetry", () => ({
  recordBetaEvent: vi.fn(),
}));

beforeEach(() => {
  localStorage.clear();
  mocks.apiFetch.mockReset();
});

afterEach(() => {
  cleanup();
});

describe("WP-05 Brand Unification & First-Run Zero-Crash UX", () => {
  it("resolves dynamic local embedding dimensions instead of hardcoding 1024", () => {
    expect(resolveLocalEmbeddingDimension("nomic-embed-text:latest", null)).toBe(768);
    expect(resolveLocalEmbeddingDimension("all-minilm:l6-v2", null)).toBe(384);
    expect(resolveLocalEmbeddingDimension("bge-m3:latest", null)).toBe(1024);
    expect(resolveLocalEmbeddingDimension("qwen3-embedding:8b", null)).toBe(4096);
    expect(resolveLocalEmbeddingDimension("custom-unknown-embed:v1", null)).toBeUndefined();
  });

  it("auto-probes Ollama on mount, binds 768d nomic-embed-text, and recovers from a local apply conflict on explicit retry", async () => {
    let localApplyStatus = 409;
    let visionReady = false;
    let localApplyBody: Record<string, unknown> = {
      detail: "Provider configuration changed",
    };

    mocks.apiFetch.mockImplementation(async (url: string, init?: RequestInit) => {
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
                  { name: "vision-fixture:latest", runtime: "ollama", slots: ["vision"] },
                  {
                    name: "qwen2.5:7b",
                    runtime: "ollama",
                    slots: ["chat"],
                    size_bytes: 4_000_000_000,
                    parameter_size: "7B",
                    quantization: "Q4_K_M",
                    effective_num_ctx: 8192,
                    model_max_ctx: 32768,
                    loaded_in_vram: true,
                    low_context_warning: false,
                    ctx_upgrade_hint: "",
                  },
                  {
                    name: "nomic-embed-text:latest",
                    runtime: "ollama",
                    slots: ["embedding"],
                    size_bytes: 300_000_000,
                    parameter_size: "137M",
                    quantization: "F16",
                    effective_num_ctx: 2048,
                    model_max_ctx: 2048,
                    embedding_dimension: 768,
                    loaded_in_vram: false,
                    low_context_warning: false,
                    ctx_upgrade_hint: "",
                  },
                ],
              },
            ],
            recommended: {
              runtime: "ollama",
              label: "Ollama",
              base_url: "http://127.0.0.1:11434/v1",
              binding: "ollama",
              chat_model: "qwen2.5:7b",
              embed_model: "nomic-embed-text:latest",
              embed_dimension: 768,
              vision_model: "vision-fixture:latest",
              effective_num_ctx: 8192,
              low_context_warning: false,
              ctx_upgrade_hint: "",
            },
            steps: [],
          }),
        };
      }
      if (url === "/api/settings/document-parsing") return { ok: visionReady, status: visionReady ? 200 : 503 };
      if (url === "/api/settings/apply/provider") {
        return {
          ok: localApplyStatus === 200,
          status: localApplyStatus,
          json: async () => localApplyBody,
        };
      }
      return { ok: true, status: 200, json: async () => ({ ok: true }) };
    });

    const onReady = vi.fn();
    render(<FirstRunModelWizard onReady={onReady} />);

    // Step 1 renders the minimal desk; clicking "Configure AI model" enters Step 2 where local runtime banner lives.
    fireEvent.click(await screen.findByTestId("wizard-tab-apikey"));
    expect(await screen.findByTestId("wizard-oneclick-local-banner")).toBeVisible();
    fireEvent.click(screen.getByTestId("wizard-tab-local"));
    fireEvent.click(await screen.findByTestId("wizard-apply-local-btn"));
    expect(await screen.findByText("Provider configuration changed")).toBeVisible();
    expect(onReady).not.toHaveBeenCalled();
    expect(mocks.apiFetch.mock.calls.some(([url, init]) => url === "/api/settings" && init?.method === "PATCH")).toBe(false);
    localApplyStatus = 200;
    localApplyBody = { catalog: {} };
    fireEvent.click(screen.getByTestId("wizard-apply-local-btn"));
    await screen.findByText(/Your chat model was saved|对话模型已保存|wizard.localVisionSaveFailed/);
    expect(onReady).not.toHaveBeenCalled();
    visionReady = true;
    fireEvent.click(screen.getByTestId("wizard-apply-local-btn"));

    await waitFor(() => expect(onReady).toHaveBeenCalledOnce());
    const embedCall = mocks.apiFetch.mock.calls.find(
      ([u, init]) =>
        u === "/api/settings/apply/provider" &&
        String((init as RequestInit)?.body || "").includes('"service":"embedding"'),
    );
    expect(embedCall).toBeTruthy();
    const embedBody = JSON.parse((embedCall![1] as RequestInit).body as string);
    expect(embedBody.profile.models[0].model).toBe("nomic-embed-text:latest");
    expect(embedBody.profile.models[0].dimension).toBe(768);
    const visionCall = mocks.apiFetch.mock.calls.find(([url, init]) =>
      url === "/api/settings/document-parsing" && init?.method === "PUT");
    expect(JSON.parse(String(visionCall?.[1]?.body))).toEqual({
      image_description_model: { profile_id: "wizard-local-ollama", model_id: "wizard-local-vision" },
    });
  });

  it("removes cold-start StudyStyle modal auto-prompt from AppShell, dead ?tab= growth links, and stale TARN Pocket branding", async () => {
    const webRoot = path.resolve(__dirname, "..");
    const appShellSrc = fs.readFileSync(path.join(webRoot, "components/layout/AppShell.tsx"), "utf8");
    expect(appShellSrc).not.toContain("autoPromptStudyStyle");

    const pocketModalSrc = fs.readFileSync(
      path.join(webRoot, "components/learning/practice/PocketCompanionModal.tsx"),
      "utf8",
    );
    expect(pocketModalSrc).not.toContain('href="/settings/data"');
    expect(pocketModalSrc).toContain('href="/settings/sync"');

    expect(fs.existsSync(path.resolve(webRoot, "../apps/pocket-pwa/public/app.js"))).toBe(false);

    // GrowthToastHost & gamified growth routes have been cleanly stripped to side/exam-rails-and-gamification.
  });

  it("renders the Lucern emblem and the native desktop startup screen", () => {
    const { container: logoContainer } = render(<LucernLogoMark size={64} />);
    const logoSvg = logoContainer.querySelector("svg");
    expect(logoSvg).toBeTruthy();
    // Ensure canonical white Lucern open-folio + luminous diamond emblem is rendered and legacy paths are gone
    expect(logoSvg?.innerHTML).toContain("M40.3 36.8");
    expect(logoSvg?.innerHTML).not.toContain("M32 11.5");
    expect(logoSvg?.innerHTML).not.toContain("M16 44C16 30");
    cleanup();

    // Desktop shell and local launcher splashes use the frameless white editorial design
    const repoRoot = path.resolve(__dirname, "../../..");
    const desktopIndex = fs.readFileSync(
      path.join(repoRoot, "dt-src/apps/desktop/src/index.html"),
      "utf8",
    );
    expect(desktopIndex).not.toContain("LOCAL-FIRST");
    expect(desktopIndex).toContain("M40.3 36.8");
    expect(desktopIndex).toContain("brand-lockup");

    const desktopShellCss = fs.readFileSync(
      path.join(repoRoot, "dt-src/apps/desktop/src/shell.css"),
      "utf8",
    );
    expect(desktopShellCss).not.toContain(".monolith");
    expect(desktopShellCss).toContain(".splash-canvas");
    expect(desktopShellCss).toContain("#f7f5f0");

    const localSplash = fs.readFileSync(
      path.join(repoRoot, "dt-src/apps/desktop/platforms/windows-x64/local-launcher/splash.html"),
      "utf8",
    );
    expect(localSplash).not.toContain("<h1>");
    expect(localSplash).not.toContain("案头一盏灯");
    expect(localSplash).toContain("#FFFFFF");
    expect(localSplash).toContain("M40.3 36.8");
    expect(localSplash).toContain("-webkit-app-region: drag");

    const attachedSrc = fs.readFileSync(
      path.join(repoRoot, "dt-src/apps/desktop/src/attached.mjs"),
      "utf8",
    );
    expect(attachedSrc).toContain("loadWindowBounds");
    expect(attachedSrc).toContain("attachWindowBoundsPersistence");
    expect(attachedSrc).toContain("frame: false");
    expect(attachedSrc).toContain("backgroundColor: '#FDFBF7'");
  });
});
