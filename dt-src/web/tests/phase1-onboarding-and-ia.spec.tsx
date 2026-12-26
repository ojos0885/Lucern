import React, { useRef, useState } from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MessageSquare, Sparkles } from "lucide-react";
import FirstRunModelWizard, {
  normalizeWizardBaseUrl,
} from "@/components/chat/home/FirstRunModelWizard";
import ChatComposer from "@/components/chat/home/ChatComposer";
import { MaterialLibraryPage } from "@/components/reading/library/MaterialLibrary";
import { STUDIO_DOMAINS } from "@/lib/studio-domains";
import { DASHBOARD_GROUPS, UNIFIED_SPACE_GROUPS } from "@/components/space/dashboard-groups";
import type { CapabilityDef } from "@/features/capabilities/presentation";

const mocks = vi.hoisted(() => ({
  apiFetch: vi.fn(),
  installSamplePack: vi.fn(),
  getSamplePacksStatus: vi.fn(),
  router: { push: vi.fn(), replace: vi.fn() },
  reloadSettings: vi.fn(),
  refreshCap: vi.fn(),
  translate: (key: string) => key,
  notify: vi.fn(),
  pedagogyMode: "auto" as "auto" | "direct" | "coach",
  setPedagogyMode: vi.fn(),
}));

vi.mock("@/lib/api", () => ({
  apiFetch: (...a: unknown[]) => mocks.apiFetch(...a),
  apiUrl: (p: string) => p,
}));

vi.mock("@/lib/practice-export-api", async (original) => ({
  ...(await original<object>()),
  installSamplePack: (...a: unknown[]) => mocks.installSamplePack(...a),
  getSamplePacksStatus: (...a: unknown[]) => mocks.getSamplePacksStatus(...a),
}));

vi.mock("@/hooks/useModelSetupAccess", () => ({
  useModelSetupAccess: () => ({ owner: "user:admin", admin: true }),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => mocks.router,
  usePathname: () => "/learning/reading/materials",
  useSearchParams: () => new URLSearchParams(),
}));

vi.mock("@/lib/notifications", async (original) => ({
  ...(await original<object>()),
  notify: mocks.notify,
}));

vi.mock("@/features/settings/store/SettingsStore", () => ({
  useSettings: () => ({
    catalogEditable: true,
    hasUnsavedChanges: false,
    reloadSettings: mocks.reloadSettings,
  }),
}));

vi.mock("@/components/access/CapabilityAccessContext", () => ({
  useCapabilityAccess: () => ({ refresh: mocks.refreshCap }),
}));

vi.mock("@/lib/closed-loop-api", async (original) => ({
  ...(await original<object>()),
  usePedagogyMode: () => [mocks.pedagogyMode, mocks.setPedagogyMode],
}));

vi.mock("@/lib/closed-loop-events", async (original) => ({
  ...(await original<object>()),
  usePedagogyMode: () => [mocks.pedagogyMode, mocks.setPedagogyMode],
}));

vi.mock("@/lib/workspace-drafts", () => ({
  currentWorkspaceDraftLocation: () => ({ workspaceId: "", pathname: "/chat" }),
  readWorkspaceDraft: vi.fn().mockResolvedValue(null),
  saveWorkspaceDraft: vi.fn().mockResolvedValue(undefined),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: mocks.translate,
    i18n: { language: "zh" },
  }),
}));

const plainCap: CapabilityDef = {
  value: "",
  label: "Chat",
  description: "Plain chat",
  icon: MessageSquare,
  allowedTools: [],
};

const quizCap: CapabilityDef = {
  value: "quiz",
  label: "Quiz",
  description: "Interactive quiz",
  icon: Sparkles,
  allowedTools: [],
};

function ComposerHarness({
  activeCap = plainCap,
  courseId = "",
}: {
  activeCap?: CapabilityDef;
  courseId?: string;
}) {
  const [spaceOpen, setSpaceOpen] = useState(false);
  const [capOpen, setCapOpen] = useState(false);
  const composerRef = useRef<HTMLDivElement>(null);
  const capMenuRef = useRef<HTMLDivElement>(null);
  const capBtnRef = useRef<HTMLButtonElement>(null);
  const spaceMenuRef = useRef<HTMLDivElement>(null);
  const spaceBtnRef = useRef<HTMLButtonElement>(null);
  const dragCounter = useRef(0);

  return (
    <ChatComposer
      composerRef={composerRef}
      capMenuRef={capMenuRef}
      capBtnRef={capBtnRef}
      spaceMenuRef={spaceMenuRef}
      spaceBtnRef={spaceBtnRef}
      dragCounter={dragCounter}
      dragging={false}
      capMenuOpen={capOpen}
      spaceMenuOpen={spaceOpen}
      hasMessages={false}
      attachments={[]}
      attachmentError={null}
      activeCap={activeCap}
      capabilities={[plainCap, quizCap]}
      courses={[{ id: "c1", name: "Calculus I" } as never]}
      courseId={courseId}
      onSelectCourse={vi.fn()}
      knowledgeBases={[]}
      llmOptions={[]}
      activeLLMDefault={null}
      llmSelection={null}
      llmOptionsLoading={false}
      llmOptionsError={false}
      selectedNotebookRecords={[]}
      selectedBookReferences={[]}
      selectedHistorySessions={[]}
      selectedAgentSessions={[]}
      selectedQuestionEntries={[]}
      notebookReferenceGroups={[]}
      selectedPersona={null}
      selectedMemoryFiles={[]}
      selectedKnowledgeBases={[]}
      isStreaming={false}
      isVisualizeMode={false}
      capabilityNeedsConfig={false}
      capabilityConfigConfirmed={false}
      onRequestConfigConfirm={() => {}}
      onSetCapMenuOpen={setCapOpen}
      onSetSpaceMenuOpen={setSpaceOpen}
      onToggleKB={() => {}}
      onSelectLLM={() => {}}
      onSelectNotebookPicker={() => {}}
      onSelectBookPicker={() => {}}
      onSelectHistoryPicker={() => {}}
      onSelectQuestionBankPicker={() => {}}
      onSelectPersonaPicker={() => {}}
      onSelectMemoryPicker={() => {}}
      onClearPersona={() => {}}
      onToggleMemoryFile={() => {}}
      onSend={() => {}}
      onRemoveAttachment={() => {}}
      onRemoveHistory={() => {}}
      onRemoveAgent={() => {}}
      onRemoveBookReference={() => {}}
      onRemoveNotebook={() => {}}
      onRemoveQuestion={() => {}}
      onDragEnter={() => {}}
      onDragLeave={() => {}}
      onDragOver={() => {}}
      onDrop={() => {}}
      onPaste={() => {}}
      onAddFiles={() => {}}
      onSelectCapability={() => {}}
      onCancelStreaming={() => {}}
    />
  );
}

describe("Phase 1 — IA De-duplication, 60s First-Run Wizard, and Minimalist Composer", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.pedagogyMode = "auto";
  });

  afterEach(() => {
    cleanup();
  });

  it("converges Domain 3 Write & Cite core entries while keeping geek tools in Labs and removing duplicate Notebooks tile from /space", () => {
    const domain3 = STUDIO_DOMAINS.find((d) => d.id === "knowledge");
    expect(domain3?.labsOnly).toBeFalsy();
    expect(domain3?.entries.map((e) => e.href)).toEqual([
      "/notebooks",
      "/learning/outcomes",
      "/learning/lab",
      "/space",
    ]);
    expect(domain3?.entries.find((e) => e.href === "/notebooks")?.labsOnly).toBeFalsy();
    expect(domain3?.entries.find((e) => e.href === "/space")?.labsOnly).toBe(true);
    const spaceHrefs = DASHBOARD_GROUPS.flatMap((g) => g.items.map((i) => i.href));
    expect(spaceHrefs).not.toContain("/notebooks");
    const unifiedKeys = UNIFIED_SPACE_GROUPS.flatMap((g) => g.items.map((i) => i.key));
    expect(unifiedKeys).toContain("knowledge");
    expect(unifiedKeys).toContain("question_bank");
    expect(unifiedKeys).not.toContain("mcp");
    expect(unifiedKeys).not.toContain("agents");
  });

  it.each(["siliconflow", "zhipu"])("shows %s service scope before Apply and lets chat connect without any companion request", async provider => {
    const onReady = vi.fn();
    mocks.apiFetch.mockImplementation(async (url: string) =>
      Response.json(url === "/api/settings/test-provider" ? { status: "connected" } : { ok: true }),
    );
    render(<FirstRunModelWizard onReady={onReady} initialTab="apikey" />);
    await screen.findByTestId("wizard-apikey-input");
    fireEvent.click(screen.getByTestId("wizard-preset-" + provider));
    fireEvent.change(screen.getByTestId("wizard-apikey-input"), { target: { value: "fixture-key" } });
    const include = screen.getByTestId("wizard-bind-extras");
    expect(include.closest("details")).toBeNull();
    expect(include).toBeChecked();
    fireEvent.click(include);
    fireEvent.click(screen.getByTestId("wizard-apply-apikey-btn"));
    await waitFor(() => expect(onReady).toHaveBeenCalledOnce());
    const writes = mocks.apiFetch.mock.calls.filter(([url]) => url === "/api/settings/apply/provider");
    expect(writes).toHaveLength(1);
    expect(JSON.parse(writes[0][1].body)).toMatchObject({
      service: "llm", profile: { models: [{ id: "wizard-default-model" }] },
    });
    expect(mocks.apiFetch.mock.calls.some(([url]) =>
      /document-parsing|rag-pipelines/.test(url))).toBe(false);
  });

  it.each(["http", "network", "rerank"])("keeps chat usable and surfaces an incomplete optional setup (%s)", async failure => {
    const onReady = vi.fn();
    mocks.apiFetch.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url === "/api/settings/test-provider") return Response.json({ status: "connected" });
      if (url.endsWith("/test-rerank")) return Response.json({ ok: failure !== "rerank" });
      if (url === "/api/settings/apply/provider" && JSON.parse(String(init?.body)).service === "embedding") {
        if (failure === "http") return new Response(null, { status: 503 });
        if (failure === "network") throw new Error("offline");
      }
      return Response.json({ ok: true });
    });
    render(<FirstRunModelWizard onReady={onReady} initialTab="apikey" />);
    await screen.findByTestId("wizard-apikey-input");
    fireEvent.click(screen.getByTestId("wizard-preset-siliconflow"));
    fireEvent.change(screen.getByTestId("wizard-apikey-input"), { target: { value: "fixture-key" } });
    fireEvent.click(screen.getByTestId("wizard-apply-apikey-btn"));
    await waitFor(() => expect(onReady).toHaveBeenCalledOnce());
    expect(mocks.notify).toHaveBeenCalledWith("wizard.extrasIncomplete", expect.objectContaining({ tone: "info" }));
  });

  it("opens explicit cloud setup without a trial request, binds Chat+Vision+Embedding in one click, and supports Zhipu 1-Key + DeepSeek /v1 normalization", async () => {
    expect(normalizeWizardBaseUrl("deepseek", "https://api.deepseek.com/v1/")).toBe(
      "https://api.deepseek.com",
    );

    const onReady = vi.fn();
    mocks.apiFetch.mockImplementation(async (url: string) => {
      if (url === "/api/settings/auto-detect-key") {
        return { ok: true, json: async () => ({
          detected: true, provider_id: "siliconflow", verified: false,
        }) };
      }
      if (url === "/api/settings/test-provider") {
        return { ok: true, json: async () => ({ status: "connected" }) };
      }
      if (url === "/api/settings/apply/provider" || url === "/api/settings/document-parsing") {
        return { ok: true, json: async () => ({ catalog: {} }) };
      }
      return { ok: true, json: async () => ({ ok: true }) };
    });

    const { unmount } = render(<FirstRunModelWizard onReady={onReady} initialTab="apikey" />);
    await screen.findByTestId("wizard-apikey-input");
    expect(screen.queryByTestId("wizard-tab-free")).toBeNull();
    expect(screen.getByTestId("wizard-baseurl-input")).toHaveValue(
      "https://api.siliconflow.cn/v1",
    );
    expect(
      mocks.apiFetch.mock.calls.some(([url]) => String(url).includes("/model-onboarding")),
    ).toBe(false);

    fireEvent.change(screen.getByTestId("wizard-apikey-input"), {
      target: { value: "sk-test-silicon-key" },
    });
    fireEvent.click(screen.getByTestId("wizard-apply-apikey-btn"));

    await waitFor(() => expect(onReady).toHaveBeenCalledOnce());
    const applyCalls = mocks.apiFetch.mock.calls.filter(
      ([url]) => url === "/api/settings/apply/provider",
    );
    expect(applyCalls).toHaveLength(3);
    const llmBody = JSON.parse(applyCalls[0][1].body as string);
    expect(llmBody.service).toBe("llm");
    expect(llmBody.profile.models.map((m: { id: string }) => m.id)).toEqual([
      "wizard-default-model",
      "wizard-vision-model",
    ]);
    const embedBody = JSON.parse(applyCalls[1][1].body as string);
    expect(embedBody.service).toBe("embedding");
    expect(embedBody.profile.models[0].model).toBe("BAAI/bge-m3");
    expect(embedBody.profile.models[0].dimension).toBe(1024);
    const sttBody = JSON.parse(applyCalls[2][1].body as string);
    expect(sttBody.service).toBe("stt");
    expect(sttBody.profile.models[0].model).toBe("FunAudioLLM/SenseVoiceSmall");

    const visionCalls = mocks.apiFetch.mock.calls.filter(
      ([url]) => url === "/api/settings/document-parsing",
    );
    expect(visionCalls).toHaveLength(1);
    expect(JSON.parse(visionCalls[0][1].body as string)).toEqual({
      image_description_model: {
        profile_id: "wizard-siliconflow",
        model_id: "wizard-vision-model",
      },
    });

    // Verify Zhipu 1-Key all-in-one (glm-4-flash + glm-4v-flash + embedding-3 1024d)
    unmount();
    mocks.apiFetch.mockClear();
    onReady.mockClear();
    render(<FirstRunModelWizard onReady={onReady} initialTab="apikey" />);
    await screen.findByTestId("wizard-apikey-input");
    fireEvent.click(screen.getByTestId("wizard-preset-zhipu"));
    expect(screen.getByTestId("wizard-baseurl-input")).toHaveValue(
      "https://open.bigmodel.cn/api/paas/v4",
    );
    fireEvent.change(screen.getByTestId("wizard-apikey-input"), {
      target: { value: "zhipu-key-123" },
    });
    fireEvent.click(screen.getByTestId("wizard-apply-apikey-btn"));
    await waitFor(() => expect(onReady).toHaveBeenCalledOnce());
    const zhipuApplyCalls = mocks.apiFetch.mock.calls.filter(
      ([url]) => url === "/api/settings/apply/provider",
    );
    expect(zhipuApplyCalls).toHaveLength(2);
    expect(JSON.parse(String(zhipuApplyCalls[0][1].body)).profile.models[0].model).toBe("glm-4.7-flash");
    const zhipuEmbed = JSON.parse(zhipuApplyCalls[1][1].body as string);
    expect(zhipuEmbed.profile.models[0].model).toBe("embedding-3");
    expect(zhipuEmbed.profile.models[0].dimension).toBe(1024);
  });

  it.each([
    { materialId: "mat-sample-1", readerAvailable: true },
    { materialId: "", readerAvailable: false },
  ])("recovers a sample without a direct URL (reader available: $readerAvailable)", async ({ materialId, readerAvailable }) => {
    mocks.installSamplePack.mockResolvedValueOnce({
      pack_id: "humanities_reading",
      title: "Critical Reading Pack",
      material_id: materialId,
      workspace_id: "ws-sample-1",
      question_count: 3,
      read_href: "",
      practice_href: "/learning/practice",
    });
    mocks.apiFetch.mockResolvedValue(new Response(JSON.stringify({ ok: true }), { status: 200 }));

    render(<FirstRunModelWizard onReady={vi.fn()} />);
    fireEvent.click(screen.getByTestId("onboarding-try-sample-btn"));
    expect(screen.getByTestId("wizard-sample-panel")).toBeVisible();
    fireEvent.click(screen.getByTestId("wizard-sample-install-humanities"));

    expect(await screen.findByTestId("wizard-sample-ready-bar")).toBeVisible();
    expect(mocks.installSamplePack).toHaveBeenCalledWith("humanities_reading", "zh", expect.any(String));
    if (readerAvailable) {
      expect(screen.getByTestId("wizard-sample-open-reader")).toHaveAttribute(
        "href",
        expect.stringContaining("/learning/reading/ws-sample-1?material=mat-sample-1&unit=1"),
      );
    } else {
      expect(screen.queryByTestId("wizard-sample-open-reader")).toBeNull();
    }
    expect(screen.getByTestId("wizard-sample-open-practice")).toHaveAttribute(
      "href",
      expect.stringContaining("/learning/practice"),
    );
  });

  it("keeps the saved default textbook when setting a new one fails", async () => {
    mocks.apiFetch.mockImplementation(async (url: string) => {
      if (url === "/api/settings") {
        return new Response(JSON.stringify({ ui: { default_knowledge_base: "material:original" } }));
      }
      if (url === "/api/settings/default-knowledge-base") {
        return new Response("Unavailable", { status: 400 });
      }
      const items = url.endsWith("/materials")
        ? [
            { material_id: "original", filename: "original.pdf", title: "Original textbook", source_kind: "file", status: "ready" },
            { material_id: "next", filename: "next.pdf", title: "New textbook", source_kind: "file", status: "ready" },
          ]
        : [];
      return new Response(JSON.stringify({ items, unavailable_workspaces: [], can_create: true }));
    });

    render(<MaterialLibraryPage />);
    const menus = await screen.findAllByRole("button", { name: "Material menu" });
    fireEvent.click(menus[1]);
    fireEvent.click(screen.getByTestId("set-default-textbook-next"));
    await waitFor(() => expect(mocks.notify).toHaveBeenCalledWith("Failed to save.", { tone: "error" }));
    fireEvent.click(menus[0]);
    expect(screen.getByTestId("set-default-textbook-original")).toHaveTextContent("Clear default textbook");
    fireEvent.click(menus[1]);
    expect(screen.getByTestId("set-default-textbook-next")).toHaveTextContent("Set as default textbook");
  });

  it("keeps ChatComposer quiet by default and surfaces removable pills only when non-default", async () => {
    const { rerender } = render(<ComposerHarness />);
    expect(screen.queryByTestId("composer-active-pedagogy-pill")).toBeNull();
    expect(screen.queryByLabelText("Quiz")).toBeNull();
    expect(screen.queryByLabelText("Clear course")).toBeNull();

    // Open tuning popover to verify PedagogyModeSwitch remains reachable (mode switcher intentionally removed)
    fireEvent.click(screen.getByTestId("composer-tuning-trigger"));
    expect(screen.getByTestId("composer-tuning-popover")).toBeVisible();
    expect(await screen.findByTestId("pedagogy-mode-switch")).toBeVisible();
    expect(screen.queryByText("Quiz")).toBeNull();

    // Switch to non-default pedagogy + bound course -> pedagogy & course pills appear; chat stays mode-free
    mocks.pedagogyMode = "coach";
    rerender(<ComposerHarness activeCap={quizCap} courseId="c1" />);
    expect(screen.getByTestId("composer-active-pedagogy-pill")).toBeVisible();
    expect(screen.queryByLabelText("Quiz")).toBeNull();
    expect(screen.getByLabelText("Clear course")).toBeVisible();
  });
  it("opens an unassigned PDF in an ordinary collection in its own content workspace", async () => {
    window.history.replaceState(null, "", "/learning/reading/materials?material=textbook&unit=2");
    mocks.getSamplePacksStatus.mockResolvedValue({ installed: [{ workspace_id: "renamed-sample" }] });
    const collection = (workspace_id: string, content_workspace_id: string) =>
      ({ workspace_id, content_workspace_id, tabs: [], title: workspace_id });
    mocks.apiFetch.mockImplementation(async (path: string) => {
      if (path.includes("/learning-library/materials")) return Response.json({ items: [{
        material_id: "textbook", content_workspace_id: "course", title: "Textbook",
        filename: "textbook.pdf", source_kind: "file", status: "ready", collections: [],
      }] });
      if (path.includes("/learning-library/reading")) return Response.json({ items: [
        collection("other", "another-course"), collection("renamed-sample", "course"), collection("personal", "course"),
      ] });
      return Response.json({ workspace: collection("personal", "course") });
    });
    try {
      render(<MaterialLibraryPage />);
      await waitFor(() => expect(mocks.router.replace).toHaveBeenCalled());
      const writes = mocks.apiFetch.mock.calls.filter(([, options]) => options?.method === "POST");
      expect(mocks.getSamplePacksStatus).toHaveBeenCalledWith(undefined, "course");
      expect(writes).toHaveLength(1);
      const url = new URL(writes[0][0], window.location.origin);
      expect(url.pathname).toBe("/api/reading/workspaces/personal/materials");
      expect(url.searchParams.get("dt_workspace")).toBe("course");
    } finally {
      window.history.replaceState(null, "", "/");
    }
  });

});
