import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { PracticeExportModal } from "@/components/learning/practice/PracticeExportModal";
import { StudyPackPanel } from "@/components/space/StudyPackPanel";
import * as exportApi from "@/lib/practice-export-api";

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

describe("R71 Batch C · Obsidian Sync, Bibliography Import & Declarative Study Packs", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("syncs scoped mistakes to Obsidian Vault safely from PracticeExportModal", async () => {
    vi.spyOn(exportApi, "fetchPracticeExportFilters").mockResolvedValue({
      materials: [],
      kcs: [],
    });
    vi.spyOn(exportApi, "listObsidianVaults").mockResolvedValue({
      vaults: [{ name: "StudyVault", vault_path: "D:\\Obsidian\\Study", exists: true }],
    });
    const syncSpy = vi.spyOn(exportApi, "syncToObsidianVault").mockResolvedValue({
      vault_path: "D:\\Obsidian\\Study",
      tarn_folder: "D:\\Obsidian\\Study\\TARN",
      written_files: ["TARN/Mistakes/calc.md"],
      mistakes_count: 5,
      materials_count: 1,
    });

    render(<PracticeExportModal open onClose={() => {}} workspaceId="ws1" />);

    fireEvent.click(screen.getByTestId("export-tab-sync"));
    expect(await screen.findByTestId("export-obsidian-section")).toBeTruthy();
    await waitFor(() =>
      expect((screen.getByTestId("export-obsidian-vault-input") as HTMLInputElement).value).toBe(
        "D:\\Obsidian\\Study",
      ),
    );

    fireEvent.click(screen.getByTestId("export-obsidian-sync-btn"));
    await waitFor(() =>
      expect(syncSpy).toHaveBeenCalledWith(
        expect.objectContaining({
          vault_path: "D:\\Obsidian\\Study",
          include_materials: true,
        }),
        "ws1",
      ),
    );
    expect(await screen.findByRole("status")).toBeTruthy();
  });

  it("lists 3 official starter Study Packs and installs stem_math_linalg in /space", async () => {
    vi.spyOn(exportApi, "listStudyPackBuiltins").mockResolvedValue({
      builtins: [
        {
          pack_id: "stem_math_linalg",
          schema_version: "tarn-study-pack/v1",
          title: "理工科高数 / 线代精研包",
          description: "STEM pack",
          domain: "stem",
          persona_name: "tarn-stem-coach",
          kc_count: 5,
          question_count: 4,
          recommended_skills: [],
          sprint_template: {},
          installed: false,
        },
        {
          pack_id: "grad_paper_review",
          schema_version: "tarn-study-pack/v1",
          title: "研究生论文精读与综述包",
          description: "Paper pack",
          domain: "research",
          persona_name: "tarn-paper-reviewer",
          kc_count: 5,
          question_count: 3,
          recommended_skills: [],
          sprint_template: {},
          installed: false,
        },
        {
          pack_id: "humanities_exam_prep",
          schema_version: "tarn-study-pack/v1",
          title: "人文 / 社科 / 备考综合精研包",
          description: "Humanities pack",
          domain: "humanities",
          persona_name: "tarn-humanities-mentor",
          kc_count: 5,
          question_count: 3,
          recommended_skills: [],
          sprint_template: {},
          installed: false,
        },
      ],
      installed: [],
    });
    const installSpy = vi.spyOn(exportApi, "importStudyPackBundle").mockResolvedValue({
      schema_version: "tarn-study-pack/v1",
      pack_id: "stem_math_linalg",
      title: "理工科高数 / 线代精研包",
      persona_applied: "tarn-stem-coach",
      kc_count: 5,
      seeded_questions: 4,
      target_pool: "bank_paced_new",
    });

    render(<StudyPackPanel />);

    expect(await screen.findByTestId("study-pack-panel")).toBeTruthy();
    expect(screen.getByTestId("study-pack-card-stem_math_linalg")).toBeTruthy();
    expect(screen.getByTestId("study-pack-card-grad_paper_review")).toBeTruthy();
    expect(screen.getByTestId("study-pack-card-humanities_exam_prep")).toBeTruthy();

    fireEvent.click(screen.getByTestId("study-pack-install-stem_math_linalg"));
    await waitFor(() =>
      expect(installSpy).toHaveBeenCalledWith({ pack_id: "stem_math_linalg" }),
    );
    expect(await screen.findByTestId("study-pack-notice")).toBeTruthy();
  });
});
