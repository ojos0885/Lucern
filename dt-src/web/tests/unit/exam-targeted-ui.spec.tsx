import React from "react";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import enApp from "@/locales/en/app.json";
import zhApp from "@/locales/zh/app.json";
import KbDocumentList from "@/components/knowledge/KbDocumentList";
import { ExamHeatmapToggle } from "@/features/exam-heatmap/components/ExamHeatmapToggle";
import { ExamProvenancePopover } from "@/features/exam-heatmap/components/ExamProvenancePopover";
import { summarizeKbFilePools } from "@/features/knowledge/api/files";
import type {
  ExamKcHeatSummary,
  ExamOverlayResponse,
} from "@/features/exam-heatmap/transport/exam-heatmap-api";

const mocks = vi.hoisted(() => ({
  routerPush: vi.fn(),
  listKnowledgeBaseFiles: vi.fn(),
  updateKbFileRole: vi.fn(),
  listExamPaperSets: vi.fn(),
  downloadExamSetCsv: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mocks.routerPush, replace: vi.fn() }),
  usePathname: () => "/knowledge-bases",
  useSearchParams: () => new URLSearchParams(),
}));

vi.mock("@/features/knowledge/api/files", async (orig) => {
  const actual = await orig<typeof import("@/features/knowledge/api/files")>();
  return {
    ...actual,
    listKnowledgeBaseFiles: (...args: unknown[]) =>
      mocks.listKnowledgeBaseFiles(...args),
    updateKbFileRole: (...args: unknown[]) => mocks.updateKbFileRole(...args),
  };
});

vi.mock("@/features/exam-heatmap/transport/exam-heatmap-api", async (orig) => {
  const actual = await orig<
    typeof import("@/features/exam-heatmap/transport/exam-heatmap-api")
  >();
  return {
    ...actual,
    listExamPaperSets: (...args: unknown[]) => mocks.listExamPaperSets(...args),
    downloadExamSetCsv: (...args: unknown[]) =>
      mocks.downloadExamSetCsv(...args),
  };
});

describe("Exam targeted retrieval & heatmap UI enhancements", () => {
  beforeAll(async () => {
    const instance = await initI18n("zh");
    await instance.changeLanguage("zh");
  });

  beforeEach(() => {
    vi.clearAllMocks();
    mocks.listExamPaperSets.mockResolvedValue({
      sets: [
        {
          set_id: "eps_small",
          name: "高数2套小样本",
          target_scope_kind: "atlas_subject",
          target_scope_id: "u_calc",
          member_count: 2,
          unmapped_inbox_count: 1,
          created_at: 1,
          updated_at: 2,
        },
      ],
    });
    mocks.downloadExamSetCsv.mockResolvedValue(undefined);
  });

  afterEach(() => {
    cleanup();
  });

  it("summarizes dual-pool isolation status accurately from KB file roles", () => {
    const dual = summarizeKbFilePools([
      { name: "syllabus.pdf", type: "file", doc_role: "syllabus" },
      { name: "2023.pdf", type: "file", doc_role: "past_exam" },
      { name: "2024.pdf", type: "file", doc_role: "past_exam" },
      { name: "book.pdf", type: "file", doc_role: "textbook" },
      { name: "lec1.pptx", type: "file", doc_role: "slides" },
      { name: "folder", type: "folder" },
    ]);
    expect(dual.dual_pool_active).toBe(true);
    expect(dual.exam_target_count).toBe(3);
    expect(dual.reference_count).toBe(2);

    const single = summarizeKbFilePools([
      { name: "book1.pdf", type: "file", doc_role: "textbook" },
      { name: "book2.pdf", type: "file", doc_role: "slides" },
    ]);
    expect(single.dual_pool_active).toBe(false);
    expect(single.exam_target_count).toBe(0);
    expect(single.reference_count).toBe(2);
  });

  it("labels the file region in both expanded and collapsed document lists", async () => {
    mocks.listKnowledgeBaseFiles.mockResolvedValue([]);
    const onFilesLoaded = vi.fn();
    const props = { kbName: "kb", selectedFile: null, onSelect: vi.fn(), onToggleCollapsed: vi.fn(), onFilesLoaded };
    const { rerender } = render(<KbDocumentList {...props} collapsed={false} />);
    await waitFor(() => expect(onFilesLoaded).toHaveBeenCalledWith([]));
    const name = initI18n().t("Files");
    expect(screen.getByRole("region", { name })).toBeTruthy();
    rerender(<KbDocumentList {...props} collapsed />);
    expect(screen.getByRole("region", { name })).toBeTruthy();
    expect(await screen.findByRole("button", { name: /展开|Expand/ })).toBeTruthy();
  });

  it("renders inline role badges in KbDocumentList and updates role with one click", async () => {
    mocks.listKnowledgeBaseFiles.mockResolvedValue([
      { name: "数据结构考纲.pdf", type: "file", size: 2048, doc_role: "syllabus" },
      { name: "教材.pdf", type: "file", size: 8192, doc_role: "textbook" },
    ]);
    mocks.updateKbFileRole.mockResolvedValue({
      status: "ok",
      filename: "教材.pdf",
      doc_role: "past_exam",
      doc_role_source: "manual",
      pool_summary: {
        counts: { syllabus: 1, past_exam: 1, slides: 0, textbook: 0 },
        exam_target_count: 2,
        reference_count: 0,
        dual_pool_active: false,
        total_files: 2,
      },
    });
    const onRoleChanged = vi.fn();

    render(
      <KbDocumentList
        kbName="ds-kb"
        selectedFile={null}
        onSelect={vi.fn()}
        collapsed={false}
        onToggleCollapsed={vi.fn()}
        onFileRoleChanged={onRoleChanged}
      />,
    );

    const badge = await screen.findByTestId("kb-file-role-badge-教材.pdf");
    expect(badge.textContent).toMatch(/教材|Textbook/);

    fireEvent.click(badge);
    const menu = await screen.findByTestId("kb-file-role-menu-教材.pdf");
    expect(menu).toBeTruthy();

    fireEvent.click(screen.getByTestId("kb-file-role-option-past_exam"));

    await waitFor(() => {
      expect(mocks.updateKbFileRole).toHaveBeenCalledWith(
        "ds-kb",
        "教材.pdf",
        "past_exam",
      );
      expect(onRoleChanged).toHaveBeenCalledWith("教材.pdf", "past_exam");
    });
    expect(
      screen.getByTestId("kb-file-role-badge-教材.pdf").textContent,
    ).toMatch(/真题|Past exam/);

    // Verify symmetric zh/en locale entries exist with accurate copy
    const zh = zhApp as Record<string, string>;
    const en = enApp as Record<string, string>;
    for (const key of [
      "knowledge.docRole.syllabus",
      "knowledge.docRole.past_exam",
      "knowledge.docRole.slides",
      "knowledge.docRole.textbook",
      "knowledge.dualPoolCapsule",
      "examHeatmap.exportCsvBtn",
      "examHeatmap.exportCsvError",
      "examHeatmap.guardrail.smallSample",
      "examHeatmap.guardrail.smallSampleYears",
      "examHeatmap.guardrail.ocrReview",
      "examHeatmap.guardrail.preserveDerivations",
      "examHeatmap.provenance.ocrReviewBadge",
      "examHeatmap.provenance.ocrReviewNotice",
    ]) {
      expect(zh[key]).toBeTruthy();
      expect(en[key]).toBeTruthy();
    }
    expect(zh["knowledge.docRole.past_exam"]).toBe("真题");
    expect(zh["examHeatmap.exportCsvBtn"]).toBe("导出真题 CSV");
    expect(zh["examHeatmap.provenance.ocrReviewBadge"]).toBe("OCR 需复核");
  });

  it("renders Export Exam CSV button, small-sample warning, and OCR review banner in ExamHeatmapToggle", async () => {
    const overlay: ExamOverlayResponse = {
      scope_kind: "atlas_subject",
      scope_id: "u_calc",
      track: "M1",
      mode: "user_set_only",
      user_set_meta: {
        set_id: "eps_small",
        name: "高数2套小样本",
        inferred_default_points_notice: false,
        unmapped_inbox_count: 1,
      },
      guardrails: {
        paper_count: 2,
        distinct_years: [2023, 2024],
        year_count: 2,
        small_sample_warning: true,
        small_sample_message: "仅 2 套真题",
        ocr_review_required: true,
        ocr_question_count: 3,
        ocr_needed_pages: 2,
        ocr_review_message: "含扫描页",
        study_mode: "kaoyan_competition",
        preserve_derivations: true,
      },
      quadrant_summary: {
        Q1_goldmine: 2,
        Q2_guard: 1,
        Q3_defer: 0,
        Q4_ballast: 1,
        weighted_readiness: 0.5,
      },
    };

    render(
      <ExamHeatmapToggle
        enabled
        onToggle={vi.fn()}
        mode="user_set_only"
        onModeChange={vi.fn()}
        track="M1"
        onTrackChange={vi.fn()}
        subjectId="u_calc"
        selectedSetId="eps_small"
        onSetChange={vi.fn()}
        overlay={overlay}
      />,
    );

    const exportBtn = await screen.findByTestId("exam-heatmap-export-csv-btn");
    fireEvent.click(exportBtn);
    await waitFor(() => {
      expect(mocks.downloadExamSetCsv).toHaveBeenCalledWith(
        "eps_small",
        undefined,
        "高数2套小样本",
      );
    });

    const smallBanner = screen.getByTestId("exam-heatmap-small-sample-banner");
    expect(smallBanner.textContent).toContain("2");
    const ocrBanner = screen.getByTestId("exam-heatmap-ocr-review-banner");
    expect(ocrBanner.textContent).toContain("3");
    const derivationBanner = screen.getByTestId(
      "exam-heatmap-derivation-guardrail-banner",
    );
    expect(derivationBanner.textContent).toMatch(/推导|derivation/i);
  });

  it("renders OCR review alert and per-question OCR badge in ExamProvenancePopover", () => {
    const kcHeat: ExamKcHeatSummary = {
      kc_id: "u_calc.u01.t01.s1",
      kc_name: "极限与无穷小",
      unit_id: "u_calc.u01",
      exam_weight: 0.85,
      heat_level: 4,
      honest_mastery: 0.4,
      honest_mastery_source_tier: "learning",
      fsrs_retrievability: 0.9,
      roi: 0.55,
      quadrant: "Q1_goldmine",
      user_evidence: [
        {
          evidence_id: "ev_clean",
          source_doc_id: "mat_1",
          filename: "2023真题.pdf",
          exam_year: 2023,
          question_no: "1",
          question_type: "essay",
          page_1based: 1,
          points: 10,
          points_source: "explicit",
          mapping_confidence: 0.92,
          confidence_tier: "high",
          verified_by_user: false,
          ocr_review_required: false,
          pdf_anchor: {
            material_id: "mat_1",
            page_1based: 1,
            source_ref_id: "ev_clean",
          },
        },
        {
          evidence_id: "ev_ocr",
          source_doc_id: "mat_2",
          filename: "2024扫描真题.pdf",
          exam_year: 2024,
          question_no: "2",
          question_type: "essay",
          page_1based: 2,
          points: 12,
          points_source: "explicit",
          mapping_confidence: 0.86,
          confidence_tier: "high",
          verified_by_user: false,
          ocr_review_required: true,
          pdf_anchor: {
            material_id: "mat_2",
            page_1based: 2,
            source_ref_id: "ev_ocr",
          },
        },
      ],
    };

    render(
      <ExamProvenancePopover
        kcName="极限与无穷小"
        kcHeat={kcHeat}
        onClose={vi.fn()}
      />,
    );

    expect(screen.getByTestId("exam-provenance-ocr-notice")).toBeTruthy();
    expect(screen.getByTestId("exam-provenance-ocr-badge-ev_ocr")).toBeTruthy();
    expect(screen.queryByTestId("exam-provenance-ocr-badge-ev_clean")).toBeNull();
  });

  it("shows distinct-years warning for 3 same-year papers and displays CSV export error alert", async () => {
    mocks.downloadExamSetCsv.mockRejectedValueOnce(new Error("500"));
    const overlay: ExamOverlayResponse = {
      scope_kind: "atlas_subject",
      scope_id: "u_calc",
      track: "M1",
      mode: "user_set_only",
      user_set_meta: {
        set_id: "eps_small",
        name: "同年份3套卷",
        inferred_default_points_notice: false,
        unmapped_inbox_count: 0,
      },
      guardrails: {
        paper_count: 3,
        distinct_years: [2024],
        year_count: 1,
        small_sample_warning: true,
        ocr_review_required: false,
        preserve_derivations: false,
      },
      quadrant_summary: {
        Q1_goldmine: 1,
        Q2_guard: 0,
        Q3_defer: 0,
        Q4_ballast: 0,
        weighted_readiness: 0.5,
      },
    };

    render(
      <ExamHeatmapToggle
        enabled
        onToggle={vi.fn()}
        mode="user_set_only"
        onModeChange={vi.fn()}
        track="M1"
        onTrackChange={vi.fn()}
        subjectId="u_calc"
        selectedSetId="eps_small"
        onSetChange={vi.fn()}
        overlay={overlay}
      />,
    );

    const banner = await screen.findByTestId("exam-heatmap-small-sample-banner");
    expect(banner.textContent).toContain("3");
    expect(banner.textContent).toContain("1");
    expect(banner.textContent).toMatch(/年份|year/);
    expect(
      screen.queryByTestId("exam-heatmap-derivation-guardrail-banner"),
    ).toBeNull();

    fireEvent.click(screen.getByTestId("exam-heatmap-export-csv-btn"));
    const errAlert = await screen.findByTestId("exam-heatmap-export-csv-error");
    expect(errAlert.textContent).toMatch(/失败|Failed/);
  });

  it("propagates loaded files via onFilesLoaded and closes role popover on Escape", async () => {
    const initialFiles = [
      { name: "考纲.pdf", type: "file" as const, size: 1024, doc_role: "syllabus" as const },
      { name: "教材.pdf", type: "file" as const, size: 4096, doc_role: "textbook" as const },
    ];
    mocks.listKnowledgeBaseFiles.mockResolvedValue(initialFiles);
    const onFilesLoaded = vi.fn();

    render(
      <KbDocumentList
        kbName="sync-kb"
        selectedFile={null}
        onSelect={vi.fn()}
        collapsed={false}
        onToggleCollapsed={vi.fn()}
        onFilesLoaded={onFilesLoaded}
      />,
    );

    const badge = await screen.findByTestId("kb-file-role-badge-教材.pdf");
    expect(onFilesLoaded).toHaveBeenCalledWith(initialFiles);

    fireEvent.click(badge);
    expect(await screen.findByTestId("kb-file-role-menu-教材.pdf")).toBeTruthy();

    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => {
      expect(screen.queryByTestId("kb-file-role-menu-教材.pdf")).toBeNull();
    });
  });
});
