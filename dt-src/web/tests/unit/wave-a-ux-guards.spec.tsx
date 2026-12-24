import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import zhApp from "@/locales/zh/app.json";
import { DrillTreeHeader } from "@/features/drill-tree/components/DrillTreeHeader";
import { AnnotationList } from "@/components/reading/AnnotationList";
import { WikiPageViewer } from "@/features/wiki/components/WikiPageViewer";
import { ReviewRatings } from "@/components/learning/practice/session/ReviewRatings";
import type { AnnotationItem } from "@/lib/reading-api";
import type { WikiPageDetailResponse } from "@/features/wiki/model/types";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

function makeWikiDetail(pageKey: string, userMd: string): WikiPageDetailResponse {
  return {
    page_meta: {
      page_key: pageKey,
      page_kind: "subject_kc",
      title: `Page ${pageKey}`,
      subject_id: "math",
      atlas_kc_id: `kc-${pageKey}`,
      material_id: "",
      section_key: "",
      rel_path: `${pageKey}.md`,
      compiled_rev: 1,
      compiled_hash: `compiled-${pageKey}`,
      user_section_hash: `hash-${pageKey}`,
      lint_status: "clean",
      is_dirty: false,
      aliases: [],
      tags: [],
      last_compiled_at: 1700000000,
      updated_at: 1700000000,
    },
    compiled_md: "# Overview",
    user_section_md: userMd,
    user_section_hash: `hash-${pageKey}`,
    blocks: [],
    honest_mastery: {
      epistemic_tier: "practicing",
      m_live: 0.72,
      retrievability: 0.72,
      verified_attempts: 3,
      fsrs_consecutive_lapses: 0,
      readonly_notice: "",
    },
    anchors: [],
    pending_revisions: [],
    recent_revisions: [],
    lint_findings: [],
  };
}

describe("Wave A UX safety guards & review ergonomics", () => {
  beforeEach(async () => {
    const i18n = initI18n("en");
    if (!i18n.hasResourceBundle("zh", "app")) {
      i18n.addResourceBundle("zh", "app", zhApp, true, true);
    }
    await i18n.changeLanguage("zh");
  });

  afterEach(async () => {
    cleanup();
    await initI18n("en").changeLanguage("en");
    vi.restoreAllMocks();
  });

  it("DrillTreeHeader uses truthful '清空记录' copy and requires 2-step confirmation before clearing", () => {
    const onClear = vi.fn();
    render(
      <DrillTreeHeader
        nodeCount={3}
        viewMode="tree"
        showTreeControls={true}
        exportStatus={{ kind: "idle" }}
        onToggleViewMode={vi.fn()}
        onExportMarkdown={vi.fn()}
        onSaveNotebook={vi.fn()}
        onClear={onClear}
      />,
    );

    const clearBtn = screen.getByTestId("reading-fast-ask-clear-btn");
    expect(clearBtn.textContent).toContain("清空记录");
    expect(clearBtn.textContent).not.toContain("收起");

    // First click only arms inline confirmation
    fireEvent.click(clearBtn);
    expect(onClear).not.toHaveBeenCalled();

    const confirmBtn = screen.getByTestId("reading-fast-ask-clear-confirm-btn");
    fireEvent.click(confirmBtn);
    expect(onClear).toHaveBeenCalledTimes(1);
  });

  it("AnnotationList requires 2-step inline confirmation before deleting an annotation", () => {
    const onDelete = vi.fn();
    const anno: AnnotationItem = {
      annotation_id: "ann-1",
      locator: 4,
      quote: "Mean Value Theorem",
      note: "Check open interval differentiability",
      color: "yellow",
      kind: "highlight",
      rects: [],
      source_anchor: "",
      author: "user",
      created_at: 1,
      updated_at: 1,
    };

    render(
      <AnnotationList
        annotations={[anno]}
        unit="page"
        activeId={null}
        onSelect={vi.fn()}
        onDelete={onDelete}
      />,
    );

    fireEvent.click(screen.getByLabelText(/Delete annotation|删除标注|删除批注/i));
    expect(onDelete).not.toHaveBeenCalled();

    const confirmDeleteBtn = screen.getByText(/Confirm delete|确认删除/i).closest("button")!;
    fireEvent.click(confirmDeleteBtn);
    expect(onDelete).toHaveBeenCalledWith(anno);
  });

  it("WikiPageViewer preserves unsaved personal-note drafts across page switches and saves on Ctrl+S", async () => {
    const onSaveUserSection = vi.fn().mockResolvedValue(true);
    const detailA = makeWikiDetail("subjects/math/mvt", "Initial note A");
    const detailB = makeWikiDetail("subjects/math/rolle", "Initial note B");

    const commonProps = {
      tree: null,
      savingUserSection: false,
      userSaveError: null,
      onSaveUserSection,
      onOpenDiffReview: vi.fn(),
      onOpenObsidianSync: vi.fn(),
      onNavigateWikilink: vi.fn(),
      onSelectSubject: vi.fn(),
      onOpenMistakeArchive: vi.fn(),
      onUpdateLintFinding: vi.fn(),
      onRunLint: vi.fn(),
      onCompileDeterministic: vi.fn(),
      onRefineWithModel: vi.fn(),
    };

    const { rerender } = render(<WikiPageViewer detail={detailA} {...commonProps} />);

    // Start editing Page A
    fireEvent.click(screen.getByTestId("wiki-edit-user-btn"));
    const editorA = screen.getByTestId("wiki-user-editor") as HTMLTextAreaElement;
    fireEvent.change(editorA, { target: { value: "Unsaved Feynman proof idea" } });

    // Switch to Page B, then return to Page A
    rerender(<WikiPageViewer detail={detailB} {...commonProps} />);
    rerender(<WikiPageViewer detail={detailA} {...commonProps} />);

    const restoredEditor = screen.getByTestId("wiki-user-editor") as HTMLTextAreaElement;
    expect(restoredEditor.value).toBe("Unsaved Feynman proof idea");

    // Ctrl+S saves immediately and exits editing state once resolved
    fireEvent.keyDown(restoredEditor, { key: "s", ctrlKey: true });
    await waitFor(() => {
      expect(onSaveUserSection).toHaveBeenCalledWith(
        "Unsaved Feynman proof idea",
        detailA.user_section_hash,
      );
      expect(screen.queryByTestId("wiki-user-editor")).toBeNull();
    });
  });

  it("ReviewRatings shows keycap 3 on Mastered CTA and avoids duplicate primary fill on bottom bar when reference is open", () => {
    render(
      <ReviewRatings
        answer="A"
        busy={false}
        conflict={false}
        correct={true}
        pending={{ current: false }}
        question={{ entry: { id: 10 } } as never}
        rate={vi.fn().mockResolvedValue(undefined)}
        reference={{ correct_answer: "A", explanation: "Exact match" }}
        rubricGrade={null}
        showReference={vi.fn().mockResolvedValue(undefined)}
        submission={{ current: null }}
        t={
          ((k: string, opts?: Record<string, unknown>) =>
            typeof opts?.defaultValue === "string" ? opts.defaultValue : k) as unknown as Parameters<
            typeof ReviewRatings
          >[0]["t"]
        }
        transferVerdict={null}
        canGoPrev={true}
        onPrevCard={vi.fn()}
        onDeferCard={vi.fn()}
        sessionCorrectCount={4}
        sessionIncorrectCount={1}
      />,
    );

    const masteredBtn = screen.getByText("Mastered · Next question").closest("button")!;
    expect(masteredBtn.textContent).toContain("3");
    const barPrimary = screen.getByTestId("review-bar-primary-btn");
    expect(barPrimary.className).not.toContain("bg-primary");
    expect(screen.getByTestId("review-bar-prev-btn")).not.toBeDisabled();
    expect(screen.getByTestId("review-score-slot").textContent).toContain("✓ 4");
  });
});
