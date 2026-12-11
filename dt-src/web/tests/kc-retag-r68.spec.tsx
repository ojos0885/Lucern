import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import QuestionCard from "@/components/space/question-bank/QuestionCard";
import type { NotebookEntry } from "@/lib/notebook-api";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      opts && "label" in opts ? `${key}:${String(opts.label)}` : key,
  }),
}));

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => <div>{content}</div>,
}));

const BASE_ENTRY: NotebookEntry = {
  id: 42,
  session_id: "",
  session_title: "",
  turn_id: "",
  question_id: "gk_def_1",
  question: "生态补偿是指通过对损害资源环境的行为进行收费或补偿。",
  question_type: "single_choice",
  options: { A: "上游水库获得生态补偿", B: "商场打折" },
  correct_answer: "A",
  explanation: "定义判断核心要件",
  difficulty: "medium",
  user_answer: "",
  source: "import",
  material_id: "import:tok1",
  material_title: "GongkaoNaoku.json",
  section_id: "",
  section_title: "",
  score_trend: "new",
  knowledge_point_id: "kc_def001",
  kc_label: "定义判断",
  is_correct: null,
  resolved: false,
  bookmarked: false,
  followup_session_id: "",
  created_at: 1700000000,
  updated_at: 1700000000,
  categories: [],
};

describe("Round 68 P0.1: QuestionCard KC badge & 1-click re-tag/merge", () => {
  it("renders canonical kc_label badge and supports 1-click merge into an existing KC", async () => {
    const onRetagKc = vi.fn().mockResolvedValue(undefined);
    render(
      <ul>
        <QuestionCard
          entry={BASE_ENTRY}
          categories={[]}
          selected={false}
          disabled={false}
          onToggleSelected={vi.fn()}
          onToggleBookmark={vi.fn()}
          onToggleResolved={vi.fn()}
          onDelete={vi.fn()}
          onFile={vi.fn().mockResolvedValue(true)}
          onUnfile={vi.fn().mockResolvedValue(true)}
          onCreateAndFile={vi.fn().mockResolvedValue(true)}
          canonicalKcs={[
            {
              kc_id: "kc_logic002",
              label: "逻辑判断与削弱加强",
              source_path_id: "",
              refinement_tier: "rule",
              entry_count: 14,
            },
          ]}
          onRetagKc={onRetagKc}
        />
      </ul>,
    );

    const badge = screen.getByTestId("question-card-kc-badge");
    expect(badge.textContent).toContain("定义判断");

    fireEvent.click(badge);
    expect(screen.getByTestId("kc-retag-popover")).toBeTruthy();

    fireEvent.click(screen.getByRole("checkbox", { name: "kcRetag.mergeOldAlias" }));
    fireEvent.click(screen.getByTestId("kc-retag-option-kc_logic002"));
    await waitFor(() => {
      expect(onRetagKc).toHaveBeenCalledWith(42, {
        kc_label: "逻辑判断与削弱加强",
        kc_id: "kc_logic002",
        merge_old_alias: true,
      });
    });
  });

  it("keeps a failed custom label and allows a retry", async () => {
    const onRetagKc = vi.fn().mockRejectedValueOnce(new Error("Unavailable")).mockResolvedValue(undefined);
    render(
      <ul>
        <QuestionCard
          entry={BASE_ENTRY}
          categories={[]}
          selected={false}
          disabled={false}
          onToggleSelected={vi.fn()}
          onToggleBookmark={vi.fn()}
          onToggleResolved={vi.fn()}
          onDelete={vi.fn()}
          onFile={vi.fn().mockResolvedValue(true)}
          onUnfile={vi.fn().mockResolvedValue(true)}
          onCreateAndFile={vi.fn().mockResolvedValue(true)}
          canonicalKcs={[]}
          onRetagKc={onRetagKc}
        />
      </ul>,
    );

    fireEvent.click(screen.getByTestId("question-card-kc-badge"));
    const input = screen.getByTestId("kc-retag-input");
    fireEvent.change(input, { target: { value: "生态补偿定义辨析" } });
    fireEvent.click(screen.getByTestId("kc-retag-save-btn"));

    expect(await screen.findByRole("alert")).toBeTruthy();
    expect((input as HTMLInputElement).value).toBe("生态补偿定义辨析");
    fireEvent.click(screen.getByTestId("kc-retag-save-btn"));

    await waitFor(() => {
      expect(onRetagKc).toHaveBeenNthCalledWith(2, 42, {
        kc_label: "生态补偿定义辨析",
        merge_old_alias: false,
      });
    });
  });
});
