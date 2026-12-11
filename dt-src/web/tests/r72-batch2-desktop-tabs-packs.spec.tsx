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

type DesktopWin = Window & {
  desktop?: {
    pickDirectory?: (title?: string) => Promise<string | null>;
    pickFile?: (opts?: unknown) => Promise<string | null>;
  };
};

describe("R72 Batch 2 · 2-Tab Export Modal, Native Pickers, Zotero Auto-Detect & Study Pack Mastery Link", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    delete (window as DesktopWin).desktop;
  });

  it("switches between Export/Print and Obsidian/Anki Sync tabs and invokes native pickDirectory when available", async () => {
    vi.spyOn(exportApi, "fetchPracticeExportFilters").mockResolvedValue({
      materials: [],
      kcs: [],
    });
    vi.spyOn(exportApi, "listObsidianVaults").mockResolvedValue({ vaults: [] });
    const pickDirectory = vi.fn().mockResolvedValue("D:\\MyObsidianVault");
    (window as DesktopWin).desktop = { pickDirectory };

    render(<PracticeExportModal open onClose={() => {}} />);

    // Default tab is Export & Print
    expect(screen.getByTestId("export-apkg-btn")).toBeTruthy();
    expect(screen.queryByTestId("export-obsidian-section")).toBeNull();

    // Switch to Sync tab
    fireEvent.click(screen.getByTestId("export-tab-sync"));
    expect(await screen.findByTestId("export-obsidian-section")).toBeTruthy();
    expect(screen.queryByTestId("export-apkg-btn")).toBeNull();

    const pickBtn = screen.getByTestId("obsidian-pick-dir-btn");
    fireEvent.click(pickBtn);
    await waitFor(() =>
      expect((screen.getByTestId("export-obsidian-vault-input") as HTMLInputElement).value).toBe(
        "D:\\MyObsidianVault",
      ),
    );
  });

  it("supports optional daily quota sync checkbox and renders Mastery Path link after Study Pack install", async () => {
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
          sprint_template: { new_cards_per_day: 15 },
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
      kc_registered_count: 5,
      mastery_path_id: "pack_stem_math_linalg",
      mastery_href: "/learning/mastery/pack_stem_math_linalg",
      seeded_questions: 4,
      daily_quota_applied: 15,
      target_pool: "bank_paced_new",
    });

    render(<StudyPackPanel />);
    const checkbox = (await screen.findByTestId(
      "study-pack-apply-quota-checkbox",
    )) as HTMLInputElement;
    expect(checkbox.checked).toBe(false);

    fireEvent.click(checkbox);
    expect(checkbox.checked).toBe(true);

    fireEvent.click(screen.getByTestId("study-pack-install-stem_math_linalg"));
    await waitFor(() =>
      expect(installSpy).toHaveBeenCalledWith({
        pack_id: "stem_math_linalg",
        apply_daily_quota: true,
      }),
    );

    const masteryLink = await screen.findByTestId("study-pack-mastery-link");
    expect(masteryLink.getAttribute("href")).toContain("/learning/mastery/pack_stem_math_linalg");
  });
});
