import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";

const pushMock = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: pushMock, replace: vi.fn() }),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      opts
        ? Object.entries(opts).reduce(
            (acc, [k, v]) => acc.replaceAll(`{{${k}}}`, String(v)),
            key,
          )
        : key,
    i18n: { language: "zh" },
  }),
}));

const uploadMaterialMock = vi.fn();
const openOrReuseReadingWorkspaceMock = vi.fn();
const createKnowledgeBaseMock = vi.fn();
const getEngineModelOptionsMock = vi.fn();

vi.mock("@/lib/reading-api", () => ({
  uploadMaterial: (...args: unknown[]) => uploadMaterialMock(...args),
}));

vi.mock("@/lib/reading-workspace-reuse", () => ({
  openOrReuseReadingWorkspace: (...args: unknown[]) =>
    openOrReuseReadingWorkspaceMock(...args),
}));

vi.mock("@/lib/reading-workspace-api", () => ({
  createReadingWorkspace: vi.fn(),
  ensureReadingMaterial: vi.fn(),
}));

vi.mock("@/features/knowledge/api/client", async () => {
  const actual = await vi.importActual<
    typeof import("@/features/knowledge/api/client")
  >("@/features/knowledge/api/client");
  return {
    ...actual,
    createKnowledgeBase: (...args: unknown[]) => createKnowledgeBaseMock(...args),
    getEngineModelOptions: (...args: unknown[]) =>
      getEngineModelOptionsMock(...args),
  };
});

import {
  QUICK_PRESETS,
  resolveWizardRerankTarget,
} from "@/components/chat/home/onboarding/provider-presets";
import {
  consumeKbChatHandoff,
  isReadableKbDocument,
  promptForKbPresetAction,
  suggestKbNameFromFiles,
  writeKbChatHandoff,
} from "@/lib/kb-chat-handoff";
import { LargeFileHandoffBanner } from "@/components/chat/home/LargeFileHandoffBanner";

describe("R83 Batch A UX helpers & handoffs", () => {
  beforeEach(() => {
    pushMock.mockReset();
    uploadMaterialMock.mockReset();
    openOrReuseReadingWorkspaceMock.mockReset();
    createKnowledgeBaseMock.mockReset();
    getEngineModelOptionsMock.mockReset();
    window.sessionStorage.clear();
  });

  it("only auto-binds Cloud Rerank on SiliconFlow official hosts, never custom proxies", () => {
    const sf = QUICK_PRESETS.find((p) => p.id === "siliconflow")!;
    expect(resolveWizardRerankTarget(sf, "https://api.siliconflow.cn/v1")).toEqual({
      url: "https://api.siliconflow.cn/v1/rerank",
      model: "BAAI/bge-reranker-v2-m3",
    });
    expect(resolveWizardRerankTarget(sf, "https://my-proxy.example.com/v1")).toBeNull();
  });

  it("handles one-shot same-origin KB preset handoff and rejects mismatched KB", () => {
    writeKbChatHandoff("Signals-101", "study_guide");
    expect(consumeKbChatHandoff("Other-KB")).toBeNull();
    // Already consumed once on read
    expect(consumeKbChatHandoff("Signals-101")).toBeNull();

    writeKbChatHandoff("Signals-101", "diagnostic_quiz");
    const hit = consumeKbChatHandoff("Signals-101");
    expect(hit?.action).toBe("diagnostic_quiz");
    expect(
      promptForKbPresetAction("diagnostic_quiz", "Signals-101", (k, o) => `${k}:${o?.name}`),
    ).toContain("Signals-101");
    expect(isReadableKbDocument("chapter3.pdf")).toBe(true);
    expect(isReadableKbDocument("weights.bin")).toBe(false);
    expect(
      suggestKbNameFromFiles([new File(["x"], "Linear_Algebra_4th.pdf")]),
    ).toBe("Linear_Algebra_4th");
  });

  it("streams dropped large PDF directly into Immersive Reader or TOC KB without Base64", async () => {
    uploadMaterialMock.mockResolvedValue({
      material_id: "mat-99",
      title: "Calculus Textbook",
    });
    openOrReuseReadingWorkspaceMock.mockResolvedValue({
      workspace_id: "ws-77",
    });
    createKnowledgeBaseMock.mockResolvedValue({ status: "ok" });
    getEngineModelOptionsMock.mockResolvedValue({
      embedding: { active: {}, options: [] },
    });

    const onDismiss = vi.fn();
    const onKbCreated = vi.fn();
    const bigPdf = new File(["%PDF-1.7"], "Calculus.pdf", {
      type: "application/pdf",
    });

    const { rerender } = render(
      <LargeFileHandoffBanner
        files={[bigPdf]}
        hasEmbeddingModel={false}
        onDismiss={onDismiss}
        onKnowledgeBaseCreated={onKbCreated}
      />,
    );

    fireEvent.click(screen.getByTestId("large-file-open-reader-btn"));
    await waitFor(() => expect(uploadMaterialMock).toHaveBeenCalledWith(bigPdf, { reuse: true }));
    expect(openOrReuseReadingWorkspaceMock).toHaveBeenCalledWith({
      title: "Calculus Textbook",
      material_ids: ["mat-99"],
    });
    expect(pushMock).toHaveBeenCalledTimes(1);
    expect(String(pushMock.mock.calls[0]?.[0] || "")).toContain(
      "/learning/reading/ws-77?material=mat-99",
    );

    rerender(
      <LargeFileHandoffBanner
        files={[bigPdf]}
        hasEmbeddingModel={false}
        onDismiss={onDismiss}
        onKnowledgeBaseCreated={onKbCreated}
      />,
    );
    fireEvent.click(screen.getByTestId("large-file-create-kb-btn"));
    await waitFor(() =>
      expect(createKnowledgeBaseMock).toHaveBeenCalledWith({
        name: "Calculus",
        provider: "pageindex-oss",
        files: [bigPdf],
      }),
    );
    expect(onKbCreated).toHaveBeenCalledWith("Calculus");
  });
});
