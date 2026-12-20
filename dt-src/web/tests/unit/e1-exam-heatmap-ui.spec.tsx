import fs from "node:fs";
import path from "node:path";
import React from "react";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import enApp from "@/locales/en/app.json";
import zhApp from "@/locales/zh/app.json";
import { takeReaderTarget } from "@/lib/reader-target";
import {
  buildExamEvidenceReaderUrl,
  examEvidenceAnchorToPdfPreciseAnchor,
  openExamEvidenceInReader,
  type ExamEvidencePdfAnchor,
  type ExamInboxResponse,
  type ExamOverlayResponse,
  type ExamPaperSetSummary,
  type ExamParseJobSummary,
  type M0MicroPatchPackResponse,
} from "@/features/exam-heatmap/transport/exam-heatmap-api";
import { ExamProvenancePopover } from "@/features/exam-heatmap/components/ExamProvenancePopover";
import { ExamSetManagerDrawer } from "@/features/exam-heatmap/components/ExamSetManagerDrawer";
import { ExamHeatmapToggle } from "@/features/exam-heatmap/components/ExamHeatmapToggle";
import { MappingInboxModal } from "@/features/exam-heatmap/components/MappingInboxModal";
import { M0MicroPatchDrawer } from "@/features/exam-heatmap/components/M0MicroPatchDrawer";
import { QuadrantRoiMatrix } from "@/features/exam-heatmap/components/QuadrantRoiMatrix";
import { QuadrantScatterChart } from "@/features/exam-heatmap/components/QuadrantScatterChart";
import { MaterialLibraryPage } from "@/components/reading/library/MaterialLibrary";
import { ThreeColPrerequisiteTree } from "@/features/pedagogy/components/ThreeColPrerequisiteTree";
import { MasteryStarMap } from "@/features/pedagogy/components/MasteryStarMap";
import type { KnowledgeMapResponse } from "@/features/pedagogy/transport/knowledge-map-api";

const mocks = vi.hoisted(() => ({
  routerPush: vi.fn(),
  routerReplace: vi.fn(),
  learningLibrary: vi.fn(),
  listExamPaperSets: vi.fn(),
  createExamPaperSet: vi.fn(),
  startExamSetParse: vi.fn(),
  getExamParseJob: vi.fn(),
  resumeExamParseJob: vi.fn(),
  cancelExamParseJob: vi.fn(),
  fetchExamSetInbox: vi.fn(),
  patchExamEvidence: vi.fn(),
  fetchExamHeatmapOverlay: vi.fn(),
  fetchM0MicroPack: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mocks.routerPush, replace: mocks.routerReplace }),
  usePathname: () => "/learning/mastery/path_calc_01",
  useSearchParams: () => new URLSearchParams(),
}));

vi.mock("@/lib/learning-library", () => ({
  learningLibrary: (...args: unknown[]) => mocks.learningLibrary(...args),
  libraryItemKey: (row: { material_id?: string }, fallback?: string) =>
    row.material_id || fallback || "k",
  readCachedLearningLibrary: () => undefined,
  invalidateLearningLibraryCache: vi.fn(),
}));

vi.mock("@/lib/api", () => ({
  apiFetch: vi.fn(async (path: string) => ({
    ok: true,
    json: async () => path.includes("/reading/materials/rm_a1b2c3d4e5f6")
      ? { material_id: "rm_a1b2c3d4e5f6", has_raw_view: true, unit_count: 3 }
      : { ui: { default_knowledge_base: "" } },
  })),
  apiUrl: (p: string) => p,
}));

vi.mock("@/lib/reading-workspace-api", () => ({
  addReadingWorkspaceMaterial: vi.fn(),
  createReadingWorkspace: vi.fn(),
  retryReadingMaterial: vi.fn(),
}));

vi.mock("@/lib/practice-export-api", () => ({
  getSamplePacksStatus: vi.fn().mockResolvedValue({ installed: [] }),
}));

vi.mock("@/components/chat/home/onboarding/QuickPdfDropEntry", () => ({
  QuickPdfDropEntry: () => null,
}));

vi.mock("@/components/reading/library/LibraryShell", () => ({
  LibraryShell: ({ children }: { children: React.ReactNode }) => (
    <div>{children}</div>
  ),
}));

vi.mock("@/components/reading/library/AddMaterialsDialog", () => ({
  AddMaterialsDialog: () => null,
}));

vi.mock("@/components/reading/library/AssignDialog", () => ({
  AssignDialog: () => null,
}));

vi.mock("@/components/reading/library/LibraryDeleteDialogs", () => ({
  DeleteMaterialDialog: () => null,
}));

vi.mock("@/features/whiteboard/transport/enrichment-api", () => ({
  fetchUnitEnrichment: vi.fn().mockResolvedValue(null),
  fetchBridgeEnrichment: vi.fn().mockResolvedValue(null),
}));

vi.mock("@/features/exam-heatmap/transport/exam-heatmap-api", async (orig) => {
  const actual = await orig<
    typeof import("@/features/exam-heatmap/transport/exam-heatmap-api")
  >();
  return {
    ...actual,
    listExamPaperSets: (...args: unknown[]) => mocks.listExamPaperSets(...args),
    createExamPaperSet: (...args: unknown[]) => mocks.createExamPaperSet(...args),
    startExamSetParse: (...args: unknown[]) => mocks.startExamSetParse(...args),
    getExamParseJob: (...args: unknown[]) => mocks.getExamParseJob(...args),
    resumeExamParseJob: (...args: unknown[]) => mocks.resumeExamParseJob(...args),
    cancelExamParseJob: (...args: unknown[]) => mocks.cancelExamParseJob(...args),
    fetchExamSetInbox: (...args: unknown[]) => mocks.fetchExamSetInbox(...args),
    patchExamEvidence: (...args: unknown[]) => mocks.patchExamEvidence(...args),
    fetchExamHeatmapOverlay: (...args: unknown[]) =>
      mocks.fetchExamHeatmapOverlay(...args),
    fetchM0MicroPack: (...args: unknown[]) => mocks.fetchM0MicroPack(...args),
  };
});

const SAMPLE_ANCHOR: ExamEvidencePdfAnchor = {
  anchor_version: "1.0",
  material_id: "rm_a1b2c3d4e5f6",
  content_workspace_id: "default",
  reading_workspace_id: "rw_calc_finals",
  page_1based: 3,
  bbox_norm: [0.09, 0.31, 0.88, 0.42],
  bbox_grid_1000: [90, 310, 880, 420],
  bbox_space: "normalised",
  quote: "x".repeat(260),
  source_kind: "exam_evidence",
  source_ref_id: "ev_01j9k999xyz1",
  highlight_tone: "citation",
};

const SAMPLE_OVERLAY: ExamOverlayResponse = {
  scope_kind: "atlas_subject",
  scope_id: "u_calc",
  track: "M1",
  mode: "blended",
  weights: { alpha_official: 0.65, alpha_user: 0.35 },
  official_pack_meta: {
    pack_id: "kaoyan_exam_freq_5yr_2021_2025",
    year_window: [2021, 2025],
    paper_count: 5,
  },
  user_set_meta: {
    set_id: "eps_01j9k8m7n6p5",
    name: "2024 Calculus Finals",
    inferred_default_points_notice: true,
    unmapped_inbox_count: 2,
  },
  quadrant_summary: {
    Q1_goldmine: 18,
    Q2_guard: 7,
    Q3_defer: 112,
    Q4_ballast: 36,
    weighted_readiness: 0.42,
  },
  unit_heat: {
    "u_calc.u03": {
      unit_name_zh: "第 3 章 微分中值定理与导数的应用",
      exam_weight: 0.94,
      heat_level: 4,
      total_score_5yr: 72,
      q1_count: 4,
    },
    "u_calc.u01": {
      unit_name_zh: "第 1 章 函数、极限与连续",
      exam_weight: 0.88,
      heat_level: 4,
      total_score_5yr: 45,
      q1_count: 2,
    },
  },
  kc_heat: {
    "u_calc.u03.t08.s2": {
      kc_id: "u_calc.u03.t08.s2",
      kc_name: "Taylor Expansion for $\\frac{\\tan x - \\sin x}{x^3}$",
      unit_id: "u_calc.u03",
      exam_weight: 0.91,
      heat_level: 4,
      honest_mastery: 0.45,
      honest_mastery_source_tier: "self_claimed",
      fsrs_retrievability: 0.68,
      is_overconfident_cbm: true,
      roi: 0.72,
      quadrant: "Q1_goldmine",
      official_evidence: [
        {
          pack_id: "kaoyan_exam_freq_5yr_2021_2025",
          evidence_id: "ky2024_m1_q01",
          exam_year: 2024,
          question_no: "1",
          question_type: "choice",
          points: 5,
          mapping_confidence: 1,
        },
      ],
      user_evidence: [
        {
          evidence_id: "ev_01j9k999xyz1",
          source_doc_id: "rm_a1b2c3d4e5f6",
          filename: "2024高数A卷.pdf",
          exam_year: 2024,
          question_no: "3",
          question_type: "fill",
          page_1based: 3,
          points: 5,
          points_source: "inferred_default",
          mapping_confidence: 0.93,
          confidence_tier: "high",
          verified_by_user: false,
          pdf_anchor: SAMPLE_ANCHOR,
        },
      ],
    },
    "u_calc.u01.t05.s1": {
      kc_id: "u_calc.u01.t05.s1",
      kc_name: "Equivalent Infinitesimal Substitution",
      unit_id: "u_calc.u01",
      exam_weight: 0.82,
      heat_level: 3,
      honest_mastery: 0.3,
      honest_mastery_source_tier: "learning",
      fsrs_retrievability: 0.75,
      is_overconfident_cbm: false,
      roi: 0.61,
      quadrant: "Q1_goldmine",
      official_evidence: [
        {
          pack_id: "kaoyan_exam_freq_5yr_2021_2025",
          evidence_id: "ky2022_m1_q02",
          exam_year: 2022,
          question_no: "2",
          question_type: "choice",
          points: 15,
          mapping_confidence: 1,
        },
      ],
      user_evidence: [],
    },
  },
};

const SAMPLE_SET: ExamPaperSetSummary = {
  set_id: "eps_01j9k8m7n6p5",
  name: "2024 Calculus Finals",
  target_scope_kind: "atlas_subject",
  target_scope_id: "u_calc",
  kaoyan_track: "M1",
  member_count: 1,
  member_material_ids: ["rm_a1b2c3d4e5f6"],
  parsed_evidence_count: 14,
  unmapped_inbox_count: 2,
  latest_job_id: "epj_01",
  created_at: 1765000000,
  updated_at: 1765000100,
};

const SAMPLE_PAUSED_JOB: ExamParseJobSummary = {
  job_id: "epj_01",
  set_id: "eps_01j9k8m7n6p5",
  status: "paused_memory",
  resource_guard_level: "CRITICAL",
  total_pages: 24,
  processed_pages: 16,
  ocr_needed_pages: 3,
  extracted_questions: 31,
  confidence_breakdown: { high: 22, medium: 6, low: 3 },
  can_resume: true,
};

const SAMPLE_INBOX: ExamInboxResponse = {
  set_id: "eps_01j9k8m7n6p5",
  total_pending: 1,
  ocr_needed_pages: [
    {
      material_id: "rm_scan_01",
      filename: "2023_scan.pdf",
      page_1based: 4,
      reason: "full_page_image_flag",
    },
  ],
  items: [
    {
      evidence_id: "ev_inbox_1",
      source_doc_id: "rm_a1b2c3d4e5f6",
      filename: "2024高数A卷.pdf",
      exam_year: 2024,
      question_no: "18",
      question_type: "essay",
      page_1based: 3,
      continuation_pages: [4],
      quote_snippet: "Prove Rolle theorem on $[0,1]$",
      points: 10,
      points_source: "explicit",
      mapped_kc_id: "u_calc.u03.t02.s1",
      mapping_confidence: 0.52,
      confidence_tier: "low",
      top_candidates: [
        {
          kc_id: "u_calc.u03.t02.s1",
          name_zh: "Rolle Auxiliary Function",
          score: 0.52,
        },
        {
          kc_id: "u_calc.u03.t03.s2",
          name_zh: "Lagrange Inequality",
          score: 0.48,
        },
      ],
      pdf_anchor: SAMPLE_ANCHOR,
    },
  ],
};

const SAMPLE_M0_PACK: M0MicroPatchPackResponse = {
  schema_version: "1.0.0",
  subject_id: "u_calc",
  max_items: 6,
  total_est_minutes: 28,
  items: [1, 2, 3, 4, 5, 6].map((order) => ({
    m0_pack_id: `m0.u_calc.0${order}`,
    order,
    title_zh: `M0 Item #${order}: $\\sin^2 x = \\frac{1-\\cos 2x}{2}$`,
    est_minutes: 5,
    anchor_atlas_kc_id: order <= 2 ? null : "h_math.u04.t07.s2",
    in_u_calc_external_prereqs: order > 2,
    related_atlas_kc_ids: ["h_math.u04.t06.s2"],
    consumer_u_calc_kc_ids: ["u_calc.u01.t07.s1"],
    detour_strategy: order <= 2 ? "inline_supplement" : "atlas_detour_plus_inline_supplement",
    formula_sheet_latex: ["\\lim_{x\\to 0}\\frac{\\sin x}{x}=1"],
    pitfall_zh: "Watch domain constraints for $\\arcsin x$.",
    micro_drill_level_no: order === 3 ? 137 : null,
  })),
};

const SAMPLE_MAP: KnowledgeMapResponse = {
  path_id: "path_calc_01",
  source_kind: "stem_atlas_v2",
  subject_id: "u_calc",
  title_zh: "University Calculus",
  overall_mastery_pct: 32,
  state_summary: { verified: 1, learning: 1, review_due: 0, unseen: 1 },
  current_focus: {
    unit_id: "u03",
    topic_id: "u03.t08",
    sub_kc_id: "u_calc.u03.t08.s2",
    reason_zh: "High exam yield",
  },
  units: [
    {
      unit_id: "u03",
      order: 3,
      layer: 0,
      column_hint: 0,
      name_zh: "Differential Calculus",
      core_literacy_goals_zh: ["Master Taylor expansion"],
      mandatory_experiments: [],
      prereq_units: [],
      successor_units: [],
      segment_counts: { verified: 0, learning: 1, review_due: 0, unseen: 1 },
      topics: [
        {
          topic_id: "u03.t08",
          unit_id: "u03",
          title_zh: "Taylor Formula",
          textbook_section: "3.8",
          est_minutes: 25,
          prereq_topic_ids: [],
          prereq_badge: "current_focus",
          sub_kcs: [
            {
              sub_kc_id: "u_calc.u03.t08.s2",
              name_zh: "Taylor Limit Cancellation",
              kp_type: "procedure",
              tier: "A",
              est_minutes: 15,
              raw_state: "practicing",
              ui_state: "learning",
              familiar_progress: 0.5,
              prerequisite_ids: [],
              priority_consolidate: false,
              fire_implicitly_refreshed: false,
              whiteboard_ready: true,
              cross_subject_bridges: [],
            },
          ],
        },
      ],
    },
  ],
  star_map_edges: [],
  cross_subject_bridges: [],
};

beforeAll(() => {
  const i18n = initI18n("en");
  i18n.addResourceBundle("en", "app", enApp, true, true);
  i18n.addResourceBundle("zh", "app", zhApp, true, true);
});

beforeEach(() => {
  vi.clearAllMocks();
  sessionStorage.clear();
  window.history.replaceState({}, "", "/");
  mocks.listExamPaperSets.mockResolvedValue({ sets: [SAMPLE_SET] });
  mocks.getExamParseJob.mockResolvedValue(SAMPLE_PAUSED_JOB);
  mocks.fetchExamHeatmapOverlay.mockResolvedValue(SAMPLE_OVERLAY);
  mocks.fetchExamSetInbox.mockResolvedValue(SAMPLE_INBOX);
  mocks.fetchM0MicroPack.mockResolvedValue(SAMPLE_M0_PACK);
  mocks.patchExamEvidence.mockResolvedValue({
    evidence_id: "ev_inbox_1",
    mapped_kc_id: "u_calc.u03.t03.s2",
    secondary_kc_ids: [],
    points: 10,
    points_source: "explicit",
    mapping_confidence: 1,
    confidence_tier: "high",
    mapping_source: "user_verified",
    verified_by_user: true,
    updated_at: 1765000310,
  });
});

afterEach(() => {
  cleanup();
});

describe("E1 T2 Exam Heatmap UI & Contracts", () => {
  it("converts ExamEvidencePdfAnchor cleanly to 0-1000 bboxSpace=normalised without leaking content_workspace_id", () => {
    const canonical = examEvidenceAnchorToPdfPreciseAnchor(SAMPLE_ANCHOR);
    expect(canonical.content_workspace_id).toBe("");
    expect(canonical.reading_collection_id).toBe("rw_calc_finals");
    expect(canonical.fallback_quote.length).toBe(200);
    expect(canonical.bbox_norm).toEqual([0.09, 0.31, 0.88, 0.42]);

    const url = buildExamEvidenceReaderUrl(SAMPLE_ANCHOR);
    expect(url).toContain("/learning/reading/rw_calc_finals");
    expect(url).toContain("unit=3");
    expect(url).toContain("page=3");
    expect(url).toContain("bbox=90%2C310%2C880%2C420");
    expect(url).toContain("bboxSpace=normalised");
    expect(url).toContain("anchor_src=exam_evidence");
    expect(url).toContain("anchor_id=ev_01j9k999xyz1");

    const push = vi.fn();
    openExamEvidenceInReader(SAMPLE_ANCHOR, push);
    expect(push).toHaveBeenCalledTimes(1);

    const parked = takeReaderTarget(Date.now(), "rw_calc_finals");
    expect(parked).not.toBeNull();
    expect(parked?.workspaceId).toBe("rw_calc_finals");
    expect(parked?.contentWorkspaceId).toBe("");
    expect(parked?.bbox).toEqual([90, 310, 880, 420]);
    expect(parked?.bboxSpace).toBe("normalised");
    expect(parked?.quote?.length).toBe(200);
  });

  it("omits ReaderTarget.workspaceId when reading_workspace_id is null even if content_workspace_id is default", () => {
    const anchorNoCol: ExamEvidencePdfAnchor = {
      ...SAMPLE_ANCHOR,
      reading_workspace_id: null,
      content_workspace_id: "default",
    };
    const push = vi.fn();
    const url = openExamEvidenceInReader(anchorNoCol, push);
    expect(url).toContain("/learning/reading/materials?material=rm_a1b2c3d4e5f6");
    const parked = takeReaderTarget(Date.now());
    expect(parked?.workspaceId).toBeUndefined();
    expect(parked?.contentWorkspaceId).toBe("");
  });

  it("MaterialLibrary forwards unit/page/bbox/bboxSpace/quote/anchor_src/anchor_id and exposes exam_set filter", async () => {
    window.history.replaceState(
      {},
      "",
      "/learning/reading/materials?material=rm_a1b2c3d4e5f6&unit=3&page=3&bbox=90,310,880,420&bboxSpace=normalised&quote=hello&anchor_src=exam_evidence&anchor_id=ev_1",
    );
    mocks.learningLibrary.mockImplementation(async (kind: string) => {
      if (kind === "materials") {
        return {
          items: [
            {
              material_id: "rm_a1b2c3d4e5f6",
              content_id: "c1",
              filename: "2024_final.pdf",
              title: "2024 Final Exam",
              source_kind: "file",
              source_url: "",
              mime: "application/pdf",
              render_mode: "pdf",
              cover_url: "",
              duration_seconds: 0,
              status: "ready",
              progress: 100,
              error_code: "",
              error_detail: "",
              created_at: 1,
              updated_at: 1,
              last_opened_at: 0,
              content_workspace_id: "default",
              collections: [{ workspace_id: "rw_calc_finals", title: "Calc" }],
            },
          ],
        };
      }
      return { items: [{ workspace_id: "rw_calc_finals", title: "Calc" }] };
    });

    render(<MaterialLibraryPage />);

    await waitFor(() => {
      expect(mocks.routerReplace).toHaveBeenCalled();
    });
    const dest = String(mocks.routerReplace.mock.calls[0][0]);
    expect(dest).toContain("/learning/reading/rw_calc_finals");
    expect(dest).toContain("material=rm_a1b2c3d4e5f6");
    expect(dest).toContain("unit=3");
    expect(dest).toContain("page=3");
    expect(dest).toContain("bbox=90%2C310%2C880%2C420");
    expect(dest).toContain("bboxSpace=normalised");
    expect(dest).toContain("quote=hello");
    expect(dest).toContain("anchor_src=exam_evidence");
    expect(dest).toContain("anchor_id=ev_1");

    expect(screen.getByTestId("manage-exam-sets-btn")).toBeTruthy();
  });

  it("MaterialLibrary Exam Sets filter chip filters materials by member_material_ids", async () => {
    mocks.learningLibrary.mockImplementation(async (kind: string) => {
      if (kind === "materials") {
        return {
          items: [
            {
              material_id: "rm_a1b2c3d4e5f6",
              content_id: "c1",
              filename: "2024_final.pdf",
              title: "2024 Final Exam",
              source_kind: "file",
              source_url: "",
              mime: "application/pdf",
              render_mode: "pdf",
              cover_url: "",
              duration_seconds: 0,
              status: "ready",
              progress: 100,
              error_code: "",
              error_detail: "",
              created_at: 1,
              updated_at: 1,
              last_opened_at: 0,
              content_workspace_id: "",
              collections: [],
            },
            {
              material_id: "rm_other_doc",
              content_id: "c2",
              filename: "general_notes.pdf",
              title: "General Notes",
              source_kind: "file",
              source_url: "",
              mime: "application/pdf",
              render_mode: "pdf",
              cover_url: "",
              duration_seconds: 0,
              status: "ready",
              progress: 100,
              error_code: "",
              error_detail: "",
              created_at: 2,
              updated_at: 2,
              last_opened_at: 0,
              content_workspace_id: "",
              collections: [],
            },
          ],
        };
      }
      return { items: [] };
    });

    render(<MaterialLibraryPage />);

    await waitFor(() => {
      expect(screen.getByText("2024 Final Exam")).toBeTruthy();
      expect(screen.getByText("General Notes")).toBeTruthy();
    });

    fireEvent.click(screen.getByTestId("material-filter-exam-set"));

    await waitFor(() => {
      expect(mocks.listExamPaperSets).toHaveBeenCalled();
      expect(screen.getByText("2024 Final Exam")).toBeTruthy();
      expect(screen.queryByText("General Notes")).toBeNull();
    });
  });

  it("ExamSetManagerDrawer displays paused_memory badge and resumes parse job", async () => {
    mocks.resumeExamParseJob.mockResolvedValue({
      ...SAMPLE_PAUSED_JOB,
      status: "running",
    });

    render(
      <ExamSetManagerDrawer
        open
        availableMaterials={[
          {
            material_id: "rm_a1b2c3d4e5f6",
            title: "2024 Final",
            filename: "2024_final.pdf",
            render_mode: "pdf",
            status: "ready",
          },
        ]}
        onClose={vi.fn()}
      />,
    );

    await waitFor(() => {
      expect(screen.getByTestId("parse-job-paused-memory-epj_01")).toBeTruthy();
    });
    fireEvent.click(screen.getByTestId("exam-set-resume-btn-eps_01j9k8m7n6p5"));
    await waitFor(() => {
      expect(mocks.resumeExamParseJob).toHaveBeenCalledWith("epj_01", undefined);
    });
  });

  it("ExamProvenancePopover shows inferred_default notice and jumps to PDF", async () => {
    const onJump = vi.fn();
    render(
      <ExamProvenancePopover
        kcName="Taylor Expansion"
        kcHeat={SAMPLE_OVERLAY.kc_heat!["u_calc.u03.t08.s2"]}
        onClose={vi.fn()}
        onJumpToPdf={onJump}
      />,
    );

    expect(screen.getByTestId("exam-provenance-inferred-notice")).toBeTruthy();
    fireEvent.click(await screen.findByTestId("exam-provenance-jump-ev_01j9k999xyz1"));
    expect(onJump).toHaveBeenCalledWith(SAMPLE_ANCHOR);
  });

  it("ExamHeatmapToggle switches modes and tracks and renders 0..4 heat legend", async () => {
    const onModeChange = vi.fn();
    const onTrackChange = vi.fn();
    render(
      <ExamHeatmapToggle
        enabled
        onToggle={vi.fn()}
        mode="blended"
        onModeChange={onModeChange}
        track="M1"
        onTrackChange={onTrackChange}
        subjectId="u_calc"
        selectedSetId="eps_01j9k8m7n6p5"
        onSetChange={vi.fn()}
        overlay={SAMPLE_OVERLAY}
        onOpenM0Drawer={vi.fn()}
      />,
    );

    await waitFor(() => {
      expect(mocks.listExamPaperSets).toHaveBeenCalled();
    });
    for (const lvl of [0, 1, 2, 3, 4]) {
      expect(screen.getByTestId(`heat-legend-chip-${lvl}`)).toBeTruthy();
    }
    fireEvent.click(screen.getByTestId("exam-heatmap-mode-official_only"));
    expect(onModeChange).toHaveBeenCalledWith("official_only");
    fireEvent.click(screen.getByTestId("exam-heatmap-track-M2"));
    expect(onTrackChange).toHaveBeenCalledWith("M2");
  });

  it("ThreeColPrerequisiteTree and MasteryStarMap render exam heatmap toggles and unit/KC heat chips", async () => {
    const { unmount } = render(
      <ThreeColPrerequisiteTree data={SAMPLE_MAP} pathId="path_calc_01" />,
    );

    const toggleBtn = await screen.findByTestId("exam-heatmap-toggle-btn");
    fireEvent.click(toggleBtn);

    await waitFor(() => {
      expect(screen.getByTestId("tree-unit-heat-u03")).toBeTruthy();
      expect(
        screen.getByTestId("tree-kc-provenance-u_calc.u03.t08.s2"),
      ).toBeTruthy();
    });
    unmount();

    render(<MasteryStarMap data={SAMPLE_MAP} />);
    const starToggle = await screen.findByTestId("exam-heatmap-toggle-btn");
    fireEvent.click(starToggle);
    await waitFor(() => {
      expect(screen.getByTestId("starmap-unit-heat-u03")).toBeTruthy();
    });
  });

  it("QuadrantRoiMatrix renders chapter-by-year heatmap, 2D SVG scatter plot, cross-filtering, and editorial Top-1 CTA", async () => {
    const onStartTargeted = vi.fn();
    render(
      <QuadrantRoiMatrix
        subjectId="u_calc"
        onStartTargeted={onStartTargeted}
      />,
    );

    await waitFor(() => {
      expect(screen.getByTestId("quadrant-card-Q1_goldmine")).toBeTruthy();
      expect(screen.getByTestId("quadrant-card-Q2_guard")).toBeTruthy();
      expect(screen.getByTestId("quadrant-card-Q3_defer")).toBeTruthy();
      expect(screen.getByTestId("quadrant-card-Q4_ballast")).toBeTruthy();
    });

    // Chapter-year heatmap matrix with 2021-2025 columns and readable chapter names
    const matrix = screen.getByTestId("chapter-year-heatmap-matrix");
    expect(matrix).toBeTruthy();
    for (const yr of ["2021", "2022", "2023", "2024", "2025"]) {
      expect(matrix.textContent).toContain(yr);
    }
    expect(matrix.textContent).toContain("第 1 章 函数、极限与连续");
    expect(matrix.textContent).toContain("第 3 章 微分中值定理与导数的应用");

    // Heat buckets & readable cell click filtering
    const cell2022 = screen.getByTestId("heatmap-cell-u_calc.u01-2022");
    expect(cell2022.getAttribute("data-heat-bucket")).toBe("3");
    fireEvent.click(cell2022);
    expect(screen.queryByTestId("roi-kc-row-u_calc.u03.t08.s2")).toBeNull();
    expect(screen.getByTestId("roi-kc-row-u_calc.u01.t05.s1")).toBeTruthy();

    fireEvent.click(screen.getByTestId("heatmap-clear-filters-btn"));
    expect(screen.getByTestId("roi-kc-row-u_calc.u03.t08.s2")).toBeTruthy();

    // 2D SVG scatter plot with 4 quadrants and clickable dot -> provenance popover
    const scatter = screen.getByTestId("quadrant-scatter-chart");
    expect(scatter.querySelector("svg")).not.toBeNull();
    const dot = screen.getByTestId("scatter-dot-u_calc.u03.t08.s2");
    fireEvent.click(dot);
    await waitFor(() => {
      expect(
        screen.getByTestId("exam-provenance-popover-u_calc.u03.t08.s2"),
      ).toBeTruthy();
    });
    const dialog = screen.getByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: /close/i }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());

    // Only Top-1 row uses solid primary CTA; row 2 uses outline secondary
    const topBtn = screen.getByTestId("roi-practice-btn-u_calc.u03.t08.s2");
    const secondBtn = screen.getByTestId("roi-practice-btn-u_calc.u01.t05.s1");
    expect(topBtn.className).toContain("bg-[var(--primary)]");
    expect(secondBtn.className).not.toContain("bg-[var(--primary)]");
    expect(secondBtn.className).toContain("border-[var(--border)]");

    // Student-readable metrics line
    const topRow = screen.getByTestId("roi-kc-row-u_calc.u03.t08.s2");
    expect(topRow.textContent).toContain("5-yr 10 pts · Tested 2024 · Mastery 45%");

    fireEvent.click(screen.getByTestId("quadrant-card-Q3_defer"));
    expect(screen.queryByTestId("roi-kc-row-u_calc.u03.t08.s2")).toBeNull();

    fireEvent.click(screen.getByTestId("quadrant-card-Q1_goldmine"));
    expect(screen.getByTestId("roi-kc-row-u_calc.u03.t08.s2")).toBeTruthy();
  });

  it("QuadrantScatterChart reflects boundary jitter inward so KCs at M=0, W=1.0 receive distinct coordinates", () => {
    render(
      <QuadrantScatterChart
        kcs={[
          {
            kc_id: "u_calc.u01.t01.s1",
            kc_name: "Boundary KC A",
            unit_id: "u_calc.u01",
            exam_weight: 1.0,
            heat_level: 4,
            honest_mastery: 0,
            honest_mastery_source_tier: "unseen",
            fsrs_retrievability: 1,
            roi: 1,
            quadrant: "Q1_goldmine",
            official_evidence: [],
            user_evidence: [],
          },
          {
            kc_id: "u_calc.u03.t02.s1",
            kc_name: "Boundary KC B",
            unit_id: "u_calc.u03",
            exam_weight: 1.0,
            heat_level: 4,
            honest_mastery: 0,
            honest_mastery_source_tier: "unseen",
            fsrs_retrievability: 1,
            roi: 1,
            quadrant: "Q1_goldmine",
            official_evidence: [],
            user_evidence: [],
          },
        ]}
        quadrantSummary={{
          Q1_goldmine: 2,
          Q2_guard: 0,
          Q3_defer: 0,
          Q4_ballast: 0,
          weighted_readiness: 0,
        }}
        activeQuadrant={null}
        selectedUnitId={null}
        onToggleQuadrant={vi.fn()}
        onSelectKc={vi.fn()}
      />,
    );

    const dotA = screen.getByTestId("scatter-dot-u_calc.u01.t01.s1");
    const dotB = screen.getByTestId("scatter-dot-u_calc.u03.t02.s1");
    const cxA = Number(dotA.getAttribute("cx"));
    const cyA = Number(dotA.getAttribute("cy"));
    const cxB = Number(dotB.getAttribute("cx"));
    const cyB = Number(dotB.getAttribute("cy"));

    expect(cxA).toBeGreaterThan(46);
    expect(cyA).toBeGreaterThan(20);
    expect(cxB).toBeGreaterThan(46);
    expect(cyB).toBeGreaterThan(20);
    expect(cxA === cxB && cyA === cyB).toBe(false);
  });

  it("MappingInboxModal displays OCR-needed pages and confirms KC rebinding", async () => {
    render(
      <MappingInboxModal
        open
        setId="eps_01j9k8m7n6p5"
        setName="2024 Calculus Finals"
        onClose={vi.fn()}
      />,
    );

    await waitFor(() => {
      expect(screen.getByTestId("inbox-ocr-needed-section")).toBeTruthy();
      expect(screen.getByTestId("inbox-item-ev_inbox_1")).toBeTruthy();
    });

    fireEvent.click(screen.getByText("Lagrange Inequality"));
    fireEvent.click(screen.getByTestId("inbox-confirm-ev_inbox_1"));

    await waitFor(() => {
      expect(mocks.patchExamEvidence).toHaveBeenCalledWith(
        "ev_inbox_1",
        { mapped_kc_id: "u_calc.u03.t03.s2", points: 10 },
        undefined,
      );
    });
  });

  it("M0MicroPatchDrawer loads 6 cards and renders KaTeX math via InlineMathText", async () => {
    render(<M0MicroPatchDrawer open subjectId="u_calc" onClose={vi.fn()} />);

    await waitFor(() => {
      expect(screen.getByTestId("m0-card-m0.u_calc.01")).toBeTruthy();
      expect(screen.getByTestId("m0-card-m0.u_calc.06")).toBeTruthy();
    });
    expect(document.querySelector(".katex")).not.toBeNull();
  });

  it("enforces design hygiene and i18n parity across all T2/T4 files", () => {
    const webRoot = path.resolve(__dirname, "../..");
    const t2Files = [
      "features/exam-heatmap/transport/exam-heatmap-api.ts",
      "features/exam-heatmap/components/ExamSetManagerDrawer.tsx",
      "features/exam-heatmap/components/ExamHeatmapToggle.tsx",
      "features/exam-heatmap/components/ExamProvenancePopover.tsx",
      "features/exam-heatmap/components/ChapterYearHeatmapMatrix.tsx",
      "features/exam-heatmap/components/QuadrantScatterChart.tsx",
      "features/exam-heatmap/components/QuadrantRoiMatrix.tsx",
      "features/exam-heatmap/components/MappingInboxModal.tsx",
      "features/exam-heatmap/components/M0MicroPatchDrawer.tsx",
    ];
    for (const rel of t2Files) {
      const content = fs.readFileSync(path.join(webRoot, rel), "utf8");
      expect(content, `${rel} dark:`).not.toMatch(/\bdark:/);
      expect(content, `${rel} transition-all`).not.toMatch(/\btransition-all\b/);
      expect(content, `${rel} #FFDD00`).not.toMatch(/#FFDD00/i);
      expect(content, `${rel} as any`).not.toMatch(/\bas\s+any\b/);
      expect(content, `${rel} ts-ignore`).not.toMatch(/@ts-ignore|@ts-expect-error/);
      expect(content, `${rel} role="tooltip"`).not.toMatch(/role\s*=\s*["']tooltip["']/);
      expect(content, `${rel} tiny font`).not.toMatch(/\btext-\[(?:9|10|11)(?:\.\d+)?px\]/);
      expect(content, `${rel} var()/alpha`).not.toMatch(/var\([^)]+\)\//);
    }
  });
});
