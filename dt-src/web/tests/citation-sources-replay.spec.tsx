import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ensureLanguage, initI18n } from "@/i18n/init";
import CitationSources from "@/components/chat/home/CitationSources";
import { takeReaderTarget } from "@/lib/reader-target";
import { activateReadingMaterial } from "@/lib/reading-workspace-api";

const push = vi.fn();
const apiFetch = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push }),
}));

vi.mock("@/lib/api", () => ({
  apiFetch: (...args: unknown[]) => apiFetch(...args),
  apiUrl: (path: string) => path,
}));

vi.mock("@/lib/reading-workspace-api", () => ({
  activateReadingMaterial: vi.fn(),
  createReadingWorkspace: vi.fn(),
  ensureReadingMaterial: vi.fn(),
}));

vi.mock("@/components/chat/preview/previewers/useBinarySource", () => ({
  useBinarySource: () => ({ status: "idle", url: null }),
}));

const DIGEST = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
const MATERIAL_ID = DIGEST.slice(0, 16);
const SAMPLE_EVENT = {
  type: "sources",
  metadata: {
    sources: [
      {
        source_digest: DIGEST,
        page_index: 26,
        page: "7",
        page_label: "7",
        title: "教材 A",
      },
      {
        source_digest: DIGEST,
        page_index: 46,
        page: "27",
        page_label: "27",
        title: "教材 A",
      },
    ],
  },
};

function installWorkspaceMock(includeTrace: boolean) {
  apiFetch.mockImplementation(async (url: string) => {
    if (includeTrace && url.includes("/api/sessions/sess-1/messages/42/events")) {
      return new Response(
        JSON.stringify({ events: [SAMPLE_EVENT], complete: true }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }
    if (url === "/api/reading/workspaces") {
      return new Response(
        JSON.stringify({
          workspaces: [
            {
              workspace_id: "ws-b18",
              active_material_id: MATERIAL_ID,
              tabs: [{ material: { material_id: MATERIAL_ID } }],
            },
          ],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }
    return new Response("{}", { status: 404 });
  });
}

describe("CitationSources B18 live & replayed history", () => {
  beforeEach(async () => {
    initI18n("zh");
    await ensureLanguage("zh");
    push.mockReset();
    apiFetch.mockReset();
  });

  it("promotes PDF物理页 27 in live events and navigates to physical unit=27", async () => {
    installWorkspaceMock(false);
    render(
      <CitationSources
        events={[SAMPLE_EVENT]}
        answer="定义见 PDF物理页 27。"
        sessionId="sess-1"
        messageId={42}
      />,
    );

    const card = screen.getByRole("button", { name: /教材 A.*第 7 页/ });
    expect(card).toBeInTheDocument();
    expect(screen.queryByText(/回答未标注页码/)).not.toBeInTheDocument();
    const extraToggle = screen.getByRole("button", { name: /另有 1 条检索来源/ });
    expect(extraToggle).toBeInTheDocument();

    fireEvent.click(card);
    await waitFor(() => expect(push).toHaveBeenCalledTimes(1));
    expect(push.mock.calls[0][0]).toContain("/learning/reading/ws-b18?");
    expect(push.mock.calls[0][0]).toContain("unit=27");
    expect(push.mock.calls[0][0]).toContain("material=" + MATERIAL_ID);
    expect(takeReaderTarget(Date.now(), "other-workspace")).toBeNull();
    expect(takeReaderTarget(Date.now(), "ws-b18")).toMatchObject({ page: 27, materialId: MATERIAL_ID });

    fireEvent.click(extraToggle);
    expect(screen.getByRole("button", { name: /教材 A.*第 27 页/ })).toBeInTheDocument();
  });

  it("offers one comparison entry and can open any source, including a collapsed one", async () => {
    initI18n("en");
    await ensureLanguage("en");
    installWorkspaceMock(false);
    render(<CitationSources events={[SAMPLE_EVENT]} answer="PDF physical page 27" />);
    const compare = screen.getAllByRole("button", { name: "Compare" });
    expect(compare).toHaveLength(1);
    fireEvent.click(compare[0]);
    fireEvent.click(screen.getByRole("menuitem", { name: "Page 27 of 教材 A" }));
    await waitFor(() => expect(push).toHaveBeenCalledTimes(1));
    expect(takeReaderTarget(Date.now(), "ws-b18")).toMatchObject({ page: 47, compare: true });
  });

  it("promotes PDF 物理页 27 identically when replaying stored turn trace", async () => {
    installWorkspaceMock(true);
    render(
      <CitationSources
        events={[]}
        answer="见 PDF 物理页 27 的说明。"
        sessionId="sess-1"
        messageId={42}
      />,
    );

    const card = await screen.findByRole("button", { name: /教材 A.*第 7 页/ });
    expect(screen.queryByText(/回答未标注页码/)).not.toBeInTheDocument();
    fireEvent.click(card);
    await waitFor(() => expect(push).toHaveBeenCalledTimes(1));
    expect(push.mock.calls[0][0]).toContain("unit=27");
  });
  it("keeps the learner in chat when a different active textbook cannot be switched", async () => {
    const activate = vi.mocked(activateReadingMaterial);
    activate.mockRejectedValueOnce(new Error("Book switch failed"));
    apiFetch.mockResolvedValue(new Response(JSON.stringify({ workspaces: [{
      workspace_id: "multi-book", active_material_id: "another-book",
      tabs: [{ material: { material_id: MATERIAL_ID } }, { material: { material_id: "another-book" } }],
    }] }), { status: 200 }));
    render(<CitationSources events={[SAMPLE_EVENT]} answer="PDF 第27页" />);
    fireEvent.click(screen.getByRole("button", { name: /教材 A.*第 7 页/ }));
    await waitFor(() => expect(activate).toHaveBeenCalledWith("multi-book", MATERIAL_ID));
    await waitFor(() => expect(screen.getByRole("button", { name: /教材 A.*第 7 页/ })).toBeEnabled());
    expect(push).not.toHaveBeenCalled();
  });

  it("P1-3: never displays contradictory '回答未标注页码' when answer cites p.55 / [p.55] / [第55页] even if retrieved chunks are on other pages", () => {
    installWorkspaceMock(false);
    const { rerender } = render(
      <CitationSources
        events={[SAMPLE_EVENT]}
        answer="拉格朗日中值定理的几何直觉见教材 [p.55]。"
        sessionId="sess-1"
        messageId={42}
      />,
    );
    expect(screen.queryByText(/回答未标注页码/)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /另有 2 条检索来源/ })).toBeInTheDocument();

    rerender(
      <CitationSources
        events={[SAMPLE_EVENT]}
        answer="拉格朗日中值定理的几何直觉见教材 p.55 与 [第56页]。"
        sessionId="sess-1"
        messageId={42}
      />,
    );
    expect(screen.queryByText(/回答未标注页码/)).not.toBeInTheDocument();

    // When the answer truly cites NO page at all, the notice remains accurate
    rerender(
      <CitationSources
        events={[SAMPLE_EVENT]}
        answer="这是一段未提及任何页码的通识讲解。"
        sessionId="sess-1"
        messageId={42}
      />,
    );
    expect(screen.getByRole("button", { name: /回答未标注页码/ })).toBeInTheDocument();
  });
});
