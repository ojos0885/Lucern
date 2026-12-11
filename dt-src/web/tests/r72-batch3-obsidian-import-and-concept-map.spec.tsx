import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { PracticeExportModal } from "@/components/learning/practice/PracticeExportModal";
import { ReadingConceptMapModal } from "@/components/reading/ReadingConceptMapModal";
import { READER_ASK_EVENT } from "@/components/reading/reading-actions-context";
import * as exportApi from "@/lib/practice-export-api";
import * as readingApi from "@/lib/reading-api";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      typeof opts?.defaultValue === "string" ? opts.defaultValue : key,
    i18n: { language: "zh" },
  }),
}));

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => <div data-testid="md-render">{content}</div>,
}));

describe("R72 Batch 3 · Obsidian Reverse Flashcard Import & Traceable Concept Map", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("imports flashcards from Obsidian Vault inside PracticeExportModal Sync tab", async () => {
    vi.spyOn(exportApi, "fetchPracticeExportFilters").mockResolvedValue({
      materials: [],
      kcs: [],
    });
    vi.spyOn(exportApi, "listObsidianVaults").mockResolvedValue({
      vaults: [{ name: "Notes", vault_path: "D:\\Obsidian\\Notes", exists: true }],
    });
    const importSpy = vi.spyOn(exportApi, "importFromObsidianVault").mockResolvedValue({
      vault_path: "D:\\Obsidian\\Notes",
      subfolder: "Math",
      files_scanned: 4,
      imported_count: 9,
      preview: [{question:"Previewed question",correct_answer:"Source answer"}],
      skipped_duplicates: 2,
      syntax_counts: { qa: 5, card_block: 2, cloze: 2 },
      target_pool: "bank_paced_new",
    });

    render(<PracticeExportModal open onClose={() => {}} workspaceId="ws3" />);

    fireEvent.click(screen.getByTestId("export-tab-sync"));
    await waitFor(() =>
      expect((screen.getByTestId("export-obsidian-vault-input") as HTMLInputElement).value).toBe(
        "D:\\Obsidian\\Notes",
      ),
    );

    fireEvent.change(screen.getByTestId("obsidian-import-subfolder-input"), {
      target: { value: "Math" },
    });
    expect((screen.getByTestId("export-obsidian-import-btn") as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByTestId("export-obsidian-preview-btn"));
    await screen.findByText("Previewed question");
    expect(importSpy).toHaveBeenCalledWith(expect.objectContaining({preview_only:true, include_highlights:false}), "ws3");
    fireEvent.click(screen.getByTestId("export-obsidian-import-btn"));

    await waitFor(() =>
      expect(importSpy).toHaveBeenCalledWith(
        {
          vault_path: "D:\\Obsidian\\Notes",
          subfolder: "Math",
          include_highlights: false,
          preview_only: false,
        },
        "ws3",
      ),
    );
    expect((await screen.findByRole("status")).textContent).toContain("9");
  });

  it("renders zero-token Reading Concept Map, jumps to page, dispatches ask/quiz, and runs optional AI synthesis", async () => {
    vi.spyOn(readingApi, "getMaterialConceptMap").mockResolvedValue({
      material_id: "mat_1",
      title: "Linear Algebra",
      unit: "page",
      unit_count: 30,
      mode: "outline",
      has_ai_cache: false,
      generated_at: 1000,
      nodes: [
        {
          id: "n_1",
          label: "Chapter 1 · Vector Spaces",
          locator: 3,
          level: 1,
          parent_id: "root",
          annotation_count: 2,
          mistake_count: 0,
          summary: "Axioms of vector spaces",
          kc_tags: [],
        },
        {
          id: "n_2",
          label: "1.2 Eigenvalues",
          locator: 14,
          level: 2,
          parent_id: "n_1",
          annotation_count: 1,
          mistake_count: 3,
          summary: "Characteristic polynomial",
          kc_tags: ["math.linalg.eigen"],
        },
      ],
      edges: [{ source: "n_1", target: "n_2", relation: "contains" }],
    });
    const aiSpy = vi.spyOn(readingApi, "generateAiConceptMap").mockResolvedValue({
      material_id: "mat_1",
      title: "Linear Algebra",
      unit: "page",
      unit_count: 30,
      mode: "ai",
      has_ai_cache: true,
      generated_at: 2000,
      nodes: [
        {
          id: "c_1",
          label: "谱定理核心链",
          locator: 14,
          level: 1,
          parent_id: "root",
          annotation_count: 1,
          mistake_count: 3,
          summary: "实对称矩阵必可正交对角化",
          kc_tags: ["math.linalg.eigen"],
        },
      ],
      edges: [],
    });

    const onJump = vi.fn();
    const onClose = vi.fn();
    const askEvents: CustomEvent[] = [];
    const listener = (ev: Event) => askEvents.push(ev as CustomEvent);
    window.addEventListener(READER_ASK_EVENT, listener);

    render(
      <ReadingConceptMapModal
        open={true}
        materialId="mat_1"
        materialTitle="Linear Algebra"
        currentLocator={3}
        onJumpToLocator={onJump}
        onClose={onClose}
      />,
    );

    expect(await screen.findByTestId("concept-node-n_2")).toBeTruthy();
    expect(screen.getByTestId("concept-map-mode-badge").textContent).toContain("零成本大纲图谱");

    // 1. Click jump on child node -> jumps directly to page 14
    fireEvent.click(screen.getByTestId("concept-node-jump-n_2"));
    expect(onJump).toHaveBeenCalledWith(14);
    expect(onClose).toHaveBeenCalled();

    // 2. Click "定向抽背" -> dispatches READER_ASK_EVENT with page 14
    fireEvent.click(screen.getByTestId("concept-node-quiz-n_2"));
    expect(askEvents).toHaveLength(1);
    expect(askEvents[0].detail.locator).toBe(14);

    // 3. Click optional 1-click AI synthesis
    fireEvent.click(screen.getByTestId("concept-map-ai-btn"));
    await waitFor(() => expect(aiSpy).toHaveBeenCalledWith("mat_1", "zh"));
    expect(await screen.findByTestId("concept-node-c_1")).toBeTruthy();
    expect(screen.getByTestId("concept-map-mode-badge").textContent).toContain("AI 深度概念图谱");

    window.removeEventListener(READER_ASK_EVENT, listener);
  });
});
