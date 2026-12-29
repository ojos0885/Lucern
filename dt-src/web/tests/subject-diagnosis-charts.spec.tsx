import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import { ReviewSubjectDiagnosisPanel } from "@/features/review/components/ReviewSubjectDiagnosisPanel";
import {
  deriveKcConfidence,
  selectPrimaryNextAction,
} from "@/features/review/model/diagnosis-confidence";
import * as workbenchApi from "@/features/review/transport/review-workbench-api";

const mockPush = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mockPush, replace: vi.fn() }),
  usePathname: () => "/learning/practice",
  useSearchParams: () => new URLSearchParams("tab=diagnosis&subject=j_math"),
}));

vi.mock("@/features/review/transport/review-workbench-api", async (original) => ({
  ...(await original<typeof workbenchApi>()),
  getSubjectDiagnosis: vi.fn(),
  getPracticeHistory: vi.fn(),
  launchPrereqDetour: vi.fn(),
}));

function makeKc(
  kcId: string,
  moduleId: string,
  name: string,
  overrides: Partial<workbenchApi.DiagnosisKcItem> = {},
): workbenchApi.DiagnosisKcItem {
  return {
    kc_id: kcId,
    name,
    module_id: moduleId,
    bkt_p_known: 0.72,
    retrievability: 0.85,
    epistemic_tier: "learning",
    card_count: 2,
    due_count: 1,
    unresolved_mistakes: 0,
    verified_attempts: 2,
    roi_score: 0.6,
    fire_implicit_credited: false,
    fire_last_credited_at: null,
    fire_consecutive_implicit: 0,
    ...overrides,
  };
}

function makePopulatedDiagnosis(days: 7 | 30 = 30): workbenchApi.SubjectDiagnosisResponse {
  return {
    subject_id: "j_math",
    subject_name: "Junior High Math",
    grade_band: "junior_high",
    days,
    kpis: {
      covered_kcs: 6,
      total_kcs: 10,
      avg_mastery_pct: 68,
      avg_r_pct: 84,
      independent_accuracy_pct: 75,
      independent_graded: 16,
      due_count: 4,
      unresolved_mistakes: 2,
      leech_count: 1,
    },
    modules: [
      {
        module_id: "j_math.m1",
        name: "Rational Numbers",
        order: 1,
        total_kcs: 3,
        covered_kcs: 3,
        avg_mastery_pct: 86,
        due_count: 0,
        unresolved_mistakes: 0,
        evidence_counts: { independent: 5, pending: 0, hinted: 0, revealed: 0, unmastered: 0 },
        kcs: [
          makeKc("j_math.m1.k1", "j_math.m1", "Signed Addition", {
            epistemic_tier: "mastered_fresh",
            bkt_p_known: 0.92,
            due_count: 0,
          }),
          makeKc("j_math.m1.k2", "j_math.m1", "Absolute Value", {
            epistemic_tier: "provisional_mastered",
            bkt_p_known: 0.85,
            due_count: 0,
          }),
          makeKc("j_math.m1.k3", "j_math.m1", "Powers & Roots", {
            epistemic_tier: "learning",
            bkt_p_known: 0.72,
          }),
        ],
      },
      {
        module_id: "j_math.m2",
        name: "Linear Equations",
        order: 2,
        total_kcs: 3,
        covered_kcs: 2,
        avg_mastery_pct: 64,
        due_count: 2,
        unresolved_mistakes: 1,
        evidence_counts: { independent: 2, pending: 1, hinted: 1, revealed: 0, unmastered: 1 },
        kcs: [
          makeKc("j_math.m2.k1", "j_math.m2", "One-Variable Equations", {
            epistemic_tier: "learning",
            bkt_p_known: 0.68,
          }),
          makeKc("j_math.m2.k2", "j_math.m2", "Word Problems", {
            epistemic_tier: "misconception_active",
            bkt_p_known: 0.35,
            unresolved_mistakes: 1,
          }),
          makeKc("j_math.m2.k3", "j_math.m2", "Inequalities", {
            epistemic_tier: "unseen",
            bkt_p_known: 0.25,
            retrievability: null,
            card_count: 0,
            due_count: 0,
            verified_attempts: 0,
          }),
        ],
      },
      {
        module_id: "j_math.m3",
        name: "Triangle Geometry",
        order: 3,
        total_kcs: 2,
        covered_kcs: 1,
        avg_mastery_pct: 44,
        due_count: 2,
        unresolved_mistakes: 1,
        evidence_counts: { independent: 1, pending: 0, hinted: 1, revealed: 1, unmastered: 1 },
        kcs: [
          makeKc("j_math.m3.k1", "j_math.m3", "Congruence SAS", {
            epistemic_tier: "misconception_active",
            bkt_p_known: 0.42,
            unresolved_mistakes: 1,
          }),
          makeKc("j_math.m3.k2", "j_math.m3", "Angle Bisectors", {
            epistemic_tier: "unseen",
            bkt_p_known: 0.25,
            retrievability: null,
            card_count: 0,
            due_count: 0,
            verified_attempts: 0,
          }),
        ],
      },
      {
        module_id: "j_math.m4",
        name: "Linear Functions",
        order: 4,
        total_kcs: 2,
        covered_kcs: 0,
        avg_mastery_pct: null,
        due_count: 0,
        unresolved_mistakes: 0,
        evidence_counts: { independent: 0, pending: 0, hinted: 0, revealed: 0, unmastered: 0 },
        kcs: [
          makeKc("j_math.m4.k1", "j_math.m4", "Slope & Intercept", {
            epistemic_tier: "unseen",
            bkt_p_known: 0.25,
            retrievability: null,
            card_count: 0,
            due_count: 0,
            verified_attempts: 0,
          }),
          makeKc("j_math.m4.k2", "j_math.m4", "Graph Intersection", {
            epistemic_tier: "unseen",
            bkt_p_known: 0.25,
            retrievability: null,
            card_count: 0,
            due_count: 0,
            verified_attempts: 0,
          }),
        ],
      },
    ],
    top_misconceptions: [
      {
        code: "jm_sign_flip",
        tag: "Sign error when transposing terms",
        bridge: "Keep balance: $ax + b = c \\Rightarrow ax = c - b$",
        hit_count: 5,
        last_hit_at: 1700000000,
        prerequisite_atlas_id: "j_math.m1.k1",
        sample_entry_ids: [11, 14],
      },
    ],
    prereq_root_causes: [
      {
        weak_kc_id: "j_math.m3.k1",
        weak_kc_name: "Congruence SAS",
        weak_module_id: "j_math.m3",
        prereq_kc_id: "j_math.m1.k1",
        prereq_kc_name: "Signed Addition",
        prereq_subject_id: "j_math",
        prereq_subject_name: "Junior High Math",
        hop_depth: 1,
        prereq_mastery_pct: 48,
        trigger_misconception_code: "jm_sign_flip",
        recommended_detour_path_id: "path_j_math",
      },
    ],
  };
}

function makeColdStartDiagnosis(): workbenchApi.SubjectDiagnosisResponse {
  const coldModules = [
    { id: "j_math.m1", name: "Rational Numbers" },
    { id: "j_math.m2", name: "Linear Equations" },
    { id: "j_math.m3", name: "Triangle Geometry" },
    { id: "j_math.m4", name: "Linear Functions" },
  ];
  return {
    subject_id: "j_math",
    subject_name: "Junior High Math",
    grade_band: "junior_high",
    days: 30,
    kpis: {
      covered_kcs: 0,
      total_kcs: 8,
      avg_mastery_pct: null,
      avg_r_pct: null,
      independent_accuracy_pct: null,
      independent_graded: 0,
      due_count: 0,
      unresolved_mistakes: 0,
      leech_count: 0,
    },
    modules: coldModules.map((m, idx) => ({
      module_id: m.id,
      name: m.name,
      order: idx + 1,
      total_kcs: 2,
      covered_kcs: 0,
      avg_mastery_pct: null,
      due_count: 0,
      unresolved_mistakes: 0,
      evidence_counts: { independent: 0, pending: 0, hinted: 0, revealed: 0, unmastered: 0 },
      kcs: [
        makeKc(`${m.id}.k1`, m.id, `${m.name} Concept 1`, {
          epistemic_tier: "unseen",
          bkt_p_known: 0.25,
          retrievability: null,
          card_count: 0,
          due_count: 0,
          verified_attempts: 0,
        }),
        makeKc(`${m.id}.k2`, m.id, `${m.name} Concept 2`, {
          epistemic_tier: "unseen",
          bkt_p_known: 0.25,
          retrievability: null,
          card_count: 0,
          due_count: 0,
          verified_attempts: 0,
        }),
      ],
    })),
    top_misconceptions: [],
    prereq_root_causes: [],
  };
}

function makeHistoryResponse(): workbenchApi.PracticeHistoryPageResponse {
  const nowSec = Math.floor(Date.now() / 1000);
  const items: workbenchApi.PracticeHistoryAttemptItem[] = [
    {
      attempt_key: "att_1",
      entry_id: 11,
      request_id: "req_1",
      session_run_id: "run_1",
      occurred_at: nowSec - 3 * 86400,
      subject_id: "j_math",
      subject_name: "Junior High Math",
      module_id: "j_math.m1",
      module_name: "Rational Numbers",
      kc_id: "j_math.m1.k1",
      kc_label: "Signed Addition",
      question_preview: "Compute $-3 + 5$",
      user_answer_preview: "2",
      verdict_badge: "independent",
      rating: "good",
      is_correct: true,
      hint_level_used: 0,
      answer_revealed: false,
      is_cram: false,
      has_open_appeal: false,
      misconception_code: "",
      misconception_tag: "",
      response_time_ms: 4200,
      source: "practice",
      has_handwriting: false,
      has_step_audit: false,
      content_workspace_id: "",
      content_workspace_name: "",
    },
    {
      attempt_key: "att_2",
      entry_id: 14,
      request_id: "req_2",
      session_run_id: "run_1",
      occurred_at: nowSec - 86400,
      subject_id: "j_math",
      subject_name: "Junior High Math",
      module_id: "j_math.m2",
      module_name: "Linear Equations",
      kc_id: "j_math.m2.k2",
      kc_label: "Word Problems",
      question_preview: "Solve $2x - 4 = 8$",
      user_answer_preview: "2",
      verdict_badge: "Wrong",
      rating: "again",
      is_correct: false,
      hint_level_used: 0,
      answer_revealed: false,
      is_cram: false,
      has_open_appeal: false,
      misconception_code: "jm_sign_flip",
      misconception_tag: "Sign error when transposing terms",
      response_time_ms: 9100,
      source: "practice",
      has_handwriting: false,
      has_step_audit: false,
      content_workspace_id: "",
      content_workspace_name: "",
    },
    {
      attempt_key: "att_3",
      entry_id: 15,
      request_id: "req_3",
      session_run_id: "run_2",
      occurred_at: nowSec - 1800,
      subject_id: "j_math",
      subject_name: "Junior High Math",
      module_id: "j_math.m1",
      module_name: "Rational Numbers",
      kc_id: "j_math.m1.k2",
      kc_label: "Absolute Value",
      question_preview: "Evaluate $|-7|$",
      user_answer_preview: "7",
      verdict_badge: "Correct",
      rating: "easy",
      is_correct: true,
      hint_level_used: 0,
      answer_revealed: false,
      is_cram: false,
      has_open_appeal: false,
      misconception_code: "",
      misconception_tag: "",
      response_time_ms: 2100,
      source: "practice",
      has_handwriting: false,
      has_step_audit: false,
      content_workspace_id: "",
      content_workspace_name: "",
    },
  ];

  return {
    items,
    session_runs: [],
    next_cursor: null,
    has_more: false,
    unavailable_workspaces: [],
  };
}

initI18n("en");

beforeEach(() => {
  vi.clearAllMocks();
});

afterEach(() => {
  vi.useRealTimers();
  cleanup();
});

describe("ReviewSubjectDiagnosisPanel Visual Charts (Track Fix 11)", () => {
  it("renders populated radar, 4-tier distribution bar, trend SVG, proportion bars, and module KC strips", async () => {
    vi.mocked(workbenchApi.getSubjectDiagnosis).mockResolvedValue(
      makePopulatedDiagnosis(30),
    );
    vi.mocked(workbenchApi.getPracticeHistory).mockResolvedValue(
      makeHistoryResponse(),
    );

    render(
      <ReviewSubjectDiagnosisPanel
        subjectId="j_math"
        workspaceId="*"
        overview={null}
        onStartTargeted={vi.fn()}
        onInspectEntry={vi.fn()}
        onOpenExport={vi.fn()}
      />,
    );

    expect(await screen.findByTestId("module-mastery-radar-svg")).toBeVisible();
    expect(screen.getByTestId("radar-mastery-polygon")).toBeVisible();
    expect(screen.getByTestId("radar-vertex-j_math.m1")).toBeInTheDocument();
    expect(screen.getByTestId("radar-vertex-j_math.m4")).toBeInTheDocument();

    // Distribution stacked bar (2 mastered, 2 consolidating, 2 weak, 4 unstarted = 10 total)
    expect(screen.getByTestId("kc-distribution-bar")).toBeVisible();
    expect(screen.getByTestId("kc-dist-legend-mastered")).toHaveTextContent("2 (20%)");
    expect(screen.getByTestId("kc-dist-legend-consolidating")).toHaveTextContent("2 (20%)");
    expect(screen.getByTestId("kc-dist-legend-weak")).toHaveTextContent("2 (20%)");
    expect(screen.getByTestId("kc-dist-legend-unstarted")).toHaveTextContent("4 (40%)");

    // Trend chart line
    expect(screen.getByTestId("diagnosis-trend-svg")).toBeVisible();
    expect(screen.getByTestId("diagnosis-trend-line")).toBeInTheDocument();

    // Misconception & Prereq horizontal bars + KaTeX
    expect(screen.getByTestId("misconception-proportion-bar-jm_sign_flip")).toBeVisible();
    expect(screen.getByTestId("prereq-mastery-bar-0")).toBeVisible();
    expect(
      screen.getByTestId("misconception-rank-item-jm_sign_flip").querySelector(".katex"),
    ).not.toBeNull();

    // Segmented KC strip on each module row
    const stripM1 = screen.getByTestId("module-kc-strip-j_math.m1");
    expect(stripM1.querySelectorAll("span")).toHaveLength(3);
  });

  it("renders graceful cold-start radar skeleton, 100% unstarted distribution, dashed trend baseline, and unstarted KC strips", async () => {
    vi.mocked(workbenchApi.getSubjectDiagnosis).mockResolvedValue(
      makeColdStartDiagnosis(),
    );
    vi.mocked(workbenchApi.getPracticeHistory).mockResolvedValue({
      items: [],
      session_runs: [],
      next_cursor: null,
      has_more: false,
      unavailable_workspaces: [],
    });

    render(
      <ReviewSubjectDiagnosisPanel
        subjectId="j_math"
        workspaceId="*"
        overview={null}
        onStartTargeted={vi.fn()}
        onInspectEntry={vi.fn()}
        onOpenExport={vi.fn()}
      />,
    );

    expect(await screen.findByTestId("module-mastery-radar-svg")).toBeVisible();
    expect(screen.getByTestId("radar-cold-start-ring")).toBeInTheDocument();
    expect(screen.getByTestId("radar-cold-start-prompt")).toBeVisible();
    expect(screen.queryByTestId("radar-mastery-polygon")).toBeNull();

    // Module labels still appear around the radar skeleton
    expect(screen.getByTestId("radar-vertex-j_math.m1")).toBeInTheDocument();
    expect(screen.getByTestId("radar-vertex-j_math.m3")).toBeInTheDocument();

    // 100% unstarted distribution & dashed trend baseline
    expect(screen.getByTestId("kc-dist-legend-unstarted")).toHaveTextContent("8 (100%)");
    expect(screen.getByTestId("diagnosis-trend-cold-baseline")).toBeInTheDocument();
    expect(screen.getByTestId("diagnosis-trend-cold-prompt")).toBeVisible();

    // Cold-start module row still renders segmented KC strip
    const coldStrip = screen.getByTestId("module-kc-strip-j_math.m1");
    expect(coldStrip.querySelectorAll("span")).toHaveLength(2);
  });

  it("falls back to horizontal module mastery bars when fewer than 3 modules exist", async () => {
    const twoModuleDiag = makePopulatedDiagnosis(30);
    twoModuleDiag.modules = twoModuleDiag.modules.slice(0, 2);

    vi.mocked(workbenchApi.getSubjectDiagnosis).mockResolvedValue(twoModuleDiag);
    vi.mocked(workbenchApi.getPracticeHistory).mockResolvedValue(
      makeHistoryResponse(),
    );

    render(
      <ReviewSubjectDiagnosisPanel
        subjectId="j_math"
        workspaceId="*"
        overview={null}
        onStartTargeted={vi.fn()}
        onInspectEntry={vi.fn()}
        onOpenExport={vi.fn()}
      />,
    );

    expect(await screen.findByTestId("module-bar-fallback")).toBeVisible();
    expect(screen.queryByTestId("module-mastery-radar-svg")).toBeNull();

    fireEvent.click(screen.getByTestId("bar-fallback-item-j_math.m2"));
    const row2 = screen.getByTestId("module-mastery-row-j_math.m2");
    expect(row2.querySelector("button[aria-expanded='true']")).not.toBeNull();
    expect(screen.getByTestId("kc-mastery-bar-j_math.m2.k1")).toBeVisible();
  });

  it("expands & highlights target module on radar vertex click and re-queries diagnosis & history on 7d/30d toggle", async () => {
    vi.mocked(workbenchApi.getSubjectDiagnosis).mockImplementation(
      async (_subj, opts) => makePopulatedDiagnosis(opts?.days ?? 30),
    );
    vi.mocked(workbenchApi.getPracticeHistory).mockResolvedValue(
      makeHistoryResponse(),
    );

    render(
      <ReviewSubjectDiagnosisPanel
        subjectId="j_math"
        workspaceId="*"
        overview={null}
        onStartTargeted={vi.fn()}
        onInspectEntry={vi.fn()}
        onOpenExport={vi.fn()}
      />,
    );

    const vertex = await screen.findByTestId("radar-vertex-j_math.m3");
    fireEvent.click(vertex);

    expect(vertex).toHaveAttribute("aria-pressed", "true");
    const row3 = screen.getByTestId("module-mastery-row-j_math.m3");
    expect(row3.querySelector("button[aria-expanded='true']")).not.toBeNull();
    expect(screen.getByTestId("kc-mastery-bar-j_math.m3.k1")).toBeVisible();

    // Switch window from 30d to 7d
    fireEvent.click(screen.getByRole("button", { name: "Last 7d" }));
    await waitFor(() => {
      expect(workbenchApi.getSubjectDiagnosis).toHaveBeenLastCalledWith(
        "j_math",
        expect.objectContaining({ days: 7, workspaceId: "*" }),
      );
      expect(workbenchApi.getPracticeHistory).toHaveBeenCalledTimes(2);
    });
  });

  it("degrades gracefully to cold-start trend baseline if getPracticeHistory fails", async () => {
    vi.mocked(workbenchApi.getSubjectDiagnosis).mockResolvedValue(
      makePopulatedDiagnosis(30),
    );
    vi.mocked(workbenchApi.getPracticeHistory).mockRejectedValue(
      new Error("network offline"),
    );

    render(
      <ReviewSubjectDiagnosisPanel
        subjectId="j_math"
        workspaceId="*"
        overview={null}
        onStartTargeted={vi.fn()}
        onInspectEntry={vi.fn()}
        onOpenExport={vi.fn()}
      />,
    );

    expect(await screen.findByTestId("module-mastery-radar-svg")).toBeVisible();
    expect(screen.getByTestId("diagnosis-trend-cold-baseline")).toBeInTheDocument();
  });

  it("keeps 9-char CJK radar labels inside viewBox='0 0 440 296' with >= 100 horizontal margin for 8- and 10-module subjects", async () => {
    const eightNames = [
      "有理数与数轴运算",
      "整式的加减与化简",
      "一次方程与不等式",
      "相交线与平行线证",
      "平面直角坐标系基",
      "三角形全等与判定",
      "电功电功率与安全",
      "解析几何与圆锥曲",
    ];
    const eightDiag = makePopulatedDiagnosis(30);
    eightDiag.modules = eightNames.map((name, idx) => ({
      module_id: `mod_${idx}`,
      name,
      order: idx + 1,
      total_kcs: 2,
      covered_kcs: 1,
      avg_mastery_pct: 55 + idx * 4,
      due_count: 1,
      unresolved_mistakes: 0,
      evidence_counts: { independent: 1, pending: 0, hinted: 0, revealed: 0, unmastered: 1 },
      kcs: [],
    }));

    vi.mocked(workbenchApi.getSubjectDiagnosis).mockResolvedValue(eightDiag);
    vi.mocked(workbenchApi.getPracticeHistory).mockResolvedValue(makeHistoryResponse());

    const { rerender } = render(
      <ReviewSubjectDiagnosisPanel
        subjectId="j_math"
        workspaceId="*"
        overview={null}
        onStartTargeted={vi.fn()}
        onInspectEntry={vi.fn()}
        onOpenExport={vi.fn()}
      />,
    );

    const svg = await screen.findByTestId("module-mastery-radar-svg");
    expect(svg).toHaveAttribute("viewBox", "0 0 440 296");

    const axisLabels = Array.from(svg.querySelectorAll("text[text-anchor]"));
    expect(axisLabels).toHaveLength(8);
    // idx = 2 (3 o'clock, text-anchor="start") and idx = 6 (9 o'clock, text-anchor="end")
    const rightLabel = axisLabels[2];
    const leftLabel = axisLabels[6];
    expect(rightLabel).toHaveAttribute("text-anchor", "start");
    expect(leftLabel).toHaveAttribute("text-anchor", "end");
    expect(440 - Number(rightLabel.getAttribute("x"))).toBeGreaterThanOrEqual(100);
    expect(Number(leftLabel.getAttribute("x"))).toBeGreaterThanOrEqual(100);

    for (const label of axisLabels) {
      const lx = Number(label.getAttribute("x"));
      const ly = Number(label.getAttribute("y"));
      const anchor = label.getAttribute("text-anchor");
      if (anchor === "end") expect(lx).toBeGreaterThanOrEqual(100);
      if (anchor === "start") expect(440 - lx).toBeGreaterThanOrEqual(100);
      expect(ly).toBeGreaterThanOrEqual(24);
      expect(296 - ly).toBeGreaterThanOrEqual(24);
    }

    // Also check 10-module subject switches automatically to horizontal bar matrix (> 8 axes)
    const tenDiag = makePopulatedDiagnosis(30);
    tenDiag.modules = Array.from({ length: 10 }, (_, idx) => ({
      module_id: `ten_${idx}`,
      name: `第九章微积分应用${idx}`,
      order: idx + 1,
      total_kcs: 2,
      covered_kcs: 1,
      avg_mastery_pct: 60,
      due_count: 0,
      unresolved_mistakes: 0,
      evidence_counts: { independent: 1, pending: 0, hinted: 0, revealed: 0, unmastered: 1 },
      kcs: [],
    }));
    vi.mocked(workbenchApi.getSubjectDiagnosis).mockResolvedValue(tenDiag);
    rerender(
      <ReviewSubjectDiagnosisPanel
        subjectId="h_math"
        workspaceId=""
        overview={null}
        onStartTargeted={vi.fn()}
        onInspectEntry={vi.fn()}
        onOpenExport={vi.fn()}
      />,
    );

    const barFallback = await screen.findByTestId("module-bar-fallback");
    expect(barFallback).toBeInTheDocument();
    expect(screen.queryByTestId("module-mastery-radar-svg")).toBeNull();
    expect(barFallback.querySelectorAll("button[data-testid^='bar-fallback-item-']")).toHaveLength(10);
  });

  it("never emits NaN into radar polygon points, circle cx/cy, or panel text when mastery is NaN", async () => {
    const nanDiag = makePopulatedDiagnosis(30);
    nanDiag.kpis.avg_mastery_pct = Number.NaN;
    nanDiag.modules[0].avg_mastery_pct = Number.NaN;
    nanDiag.modules[0].kcs[0].bkt_p_known = Number.NaN;
    nanDiag.modules[0].kcs[0].retrievability = Number.NaN;
    nanDiag.prereq_root_causes[0].prereq_mastery_pct = Number.NaN;

    vi.mocked(workbenchApi.getSubjectDiagnosis).mockResolvedValue(nanDiag);
    vi.mocked(workbenchApi.getPracticeHistory).mockResolvedValue(makeHistoryResponse());

    render(
      <ReviewSubjectDiagnosisPanel
        subjectId="j_math"
        workspaceId="*"
        overview={null}
        onStartTargeted={vi.fn()}
        onInspectEntry={vi.fn()}
        onOpenExport={vi.fn()}
      />,
    );

    const polygon = await screen.findByTestId("radar-mastery-polygon");
    const pointsAttr = polygon.getAttribute("points") ?? "";
    expect(pointsAttr).not.toContain("NaN");
    for (const pair of pointsAttr.trim().split(/\s+/)) {
      const [x, y] = pair.split(",").map(Number);
      expect(Number.isFinite(x)).toBe(true);
      expect(Number.isFinite(y)).toBe(true);
    }

    const svg = screen.getByTestId("module-mastery-radar-svg");
    for (const circle of Array.from(svg.querySelectorAll("circle"))) {
      const cx = circle.getAttribute("cx") ?? "";
      const cy = circle.getAttribute("cy") ?? "";
      expect(cx).not.toContain("NaN");
      expect(cy).not.toContain("NaN");
      expect(Number.isFinite(Number(cx))).toBe(true);
      expect(Number.isFinite(Number(cy))).toBe(true);
    }

    expect(screen.getByTestId("subject-diagnosis-panel").textContent).not.toContain("NaN");
  });

  it("accounts for unpopulated module total_kcs as unstarted when mod.kcs is partially omitted", async () => {
    const partialDiag = makePopulatedDiagnosis(30);
    partialDiag.kpis.total_kcs = 7;
    partialDiag.modules = [
      {
        ...partialDiag.modules[0],
        module_id: "partial.m1",
        total_kcs: 5,
        covered_kcs: 0,
        avg_mastery_pct: null,
        kcs: [],
      },
      {
        ...partialDiag.modules[1],
        module_id: "partial.m2",
        total_kcs: 2,
        covered_kcs: 2,
        avg_mastery_pct: 80,
        kcs: [
          makeKc("partial.m2.k1", "partial.m2", "KC 1", {
            epistemic_tier: "mastered_fresh",
            bkt_p_known: 0.9,
          }),
          makeKc("partial.m2.k2", "partial.m2", "KC 2", {
            epistemic_tier: "learning",
            bkt_p_known: 0.7,
          }),
        ],
      },
      partialDiag.modules[2],
    ];
    partialDiag.modules[2] = {
      ...partialDiag.modules[2],
      total_kcs: 0,
      covered_kcs: 0,
      kcs: [],
    };

    vi.mocked(workbenchApi.getSubjectDiagnosis).mockResolvedValue(partialDiag);
    vi.mocked(workbenchApi.getPracticeHistory).mockResolvedValue(makeHistoryResponse());

    render(
      <ReviewSubjectDiagnosisPanel
        subjectId="j_math"
        workspaceId="*"
        overview={null}
        onStartTargeted={vi.fn()}
        onInspectEntry={vi.fn()}
        onOpenExport={vi.fn()}
      />,
    );

    expect(await screen.findByTestId("diagnosis-distribution-trend-card")).toHaveTextContent(
      "7 concepts total",
    );
    expect(screen.getByTestId("kc-dist-legend-mastered")).toHaveTextContent("1 (14%)");
    expect(screen.getByTestId("kc-dist-legend-consolidating")).toHaveTextContent("1 (14%)");
    expect(screen.getByTestId("kc-dist-legend-unstarted")).toHaveTextContent("5 (71%)");
  });

  it("includes attempts from 6d 23h ago inside the 7d trend window without dropping to cold-start", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    const fakeNow = new Date(2026, 10, 30, 23, 0, 0);
    vi.setSystemTime(fakeNow);
    const nowSec = Math.floor(fakeNow.getTime() / 1000);
    const boundaryOccurredAt = nowSec - (6 * 86400 + 23 * 3600);

    const historyRes = makeHistoryResponse();
    historyRes.items = [
      {
        ...historyRes.items[0],
        attempt_key: "att_boundary_6d23h",
        occurred_at: boundaryOccurredAt,
        is_correct: true,
      },
    ];

    vi.mocked(workbenchApi.getSubjectDiagnosis).mockImplementation(
      async (_subj, opts) => makePopulatedDiagnosis(opts?.days ?? 30),
    );
    vi.mocked(workbenchApi.getPracticeHistory).mockResolvedValue(historyRes);

    render(
      <ReviewSubjectDiagnosisPanel
        subjectId="j_math"
        workspaceId="*"
        overview={null}
        onStartTargeted={vi.fn()}
        onInspectEntry={vi.fn()}
        onOpenExport={vi.fn()}
      />,
    );

    await screen.findByTestId("diagnosis-trend-svg");
    fireEvent.click(screen.getByRole("button", { name: "Last 7d" }));

    await waitFor(() => {
      expect(workbenchApi.getPracticeHistory).toHaveBeenLastCalledWith(
        expect.objectContaining({
          subject_id: "j_math",
          date_from: expect.any(Number),
        }),
        "*",
      );
    });

    const lastCallParams = vi.mocked(workbenchApi.getPracticeHistory).mock.calls.at(-1)?.[0];
    expect(lastCallParams?.date_from).toBeLessThanOrEqual(boundaryOccurredAt);

    expect(screen.queryByTestId("diagnosis-trend-cold-baseline")).toBeNull();
    expect(screen.getByTestId("diagnosis-trend-line")).toBeInTheDocument();
  });
});

describe("ReviewSubjectDiagnosisPanel Confidence & Primary CTA (P1-6 & P1-8)", () => {
  it("derives KC confidence badges, renders single-question mastered summary, and opens clickable evidence chain", async () => {
    const diag = makePopulatedDiagnosis(30);
    diag.modules[0].kcs[0] = makeKc("j_math.m1.k1", "j_math.m1", "Signed Addition", {
      epistemic_tier: "mastered_fresh",
      bkt_p_known: 0.94,
      verified_attempts: 4,
      card_count: 3,
      retrievability: 0.88,
      due_count: 0,
    });
    diag.modules[0].kcs[1] = makeKc("j_math.m1.k2", "j_math.m1", "Absolute Value", {
      epistemic_tier: "provisional_mastered",
      bkt_p_known: 0.85,
      verified_attempts: 1,
      card_count: 1,
      retrievability: 0.82,
      due_count: 0,
    });
    diag.modules[0].kcs[2] = makeKc("j_math.m1.k3", "j_math.m1", "Powers & Roots", {
      epistemic_tier: "learning",
      bkt_p_known: 0.72,
      verified_attempts: 2,
      card_count: 2,
      retrievability: 0.85,
    });

    const historyRes = makeHistoryResponse();
    // Uppercase kc_id verifies case-insensitive matching against diagnosis kc_id
    historyRes.items[0].kc_id = "J_MATH.M1.K1";

    vi.mocked(workbenchApi.getSubjectDiagnosis).mockResolvedValue(diag);
    vi.mocked(workbenchApi.getPracticeHistory).mockResolvedValue(historyRes);

    const onInspectEntry = vi.fn();
    render(
      <ReviewSubjectDiagnosisPanel
        subjectId="j_math"
        workspaceId="*"
        overview={null}
        onStartTargeted={vi.fn()}
        onInspectEntry={onInspectEntry}
        onOpenExport={vi.fn()}
      />,
    );

    const summary = await screen.findByTestId("diagnosis-confidence-summary");
    expect(summary).toHaveTextContent(
      "2 mastered, 1 with <=1 evidence item (low confidence)",
    );

    // Expand Rational Numbers module
    const m1Row = screen.getByTestId("module-mastery-row-j_math.m1");
    const expandBtn = m1Row.querySelector("button[aria-expanded]");
    expect(expandBtn).not.toBeNull();
    fireEvent.click(expandBtn!);

    const badgeHigh = screen.getByTestId("kc-confidence-badge-j_math.m1.k1");
    const badgeLow = screen.getByTestId("kc-confidence-badge-j_math.m1.k2");
    const badgeMedium = screen.getByTestId("kc-confidence-badge-j_math.m1.k3");

    expect(badgeHigh).toHaveTextContent("High confidence");
    expect(badgeLow).toHaveTextContent("Low confidence");
    expect(badgeMedium).toHaveTextContent("Medium confidence");
    expect(badgeHigh).toHaveAttribute("aria-expanded", "false");

    fireEvent.click(badgeHigh);
    expect(badgeHigh).toHaveAttribute("aria-expanded", "true");

    const chain = screen.getByTestId("kc-evidence-chain-j_math.m1.k1");
    expect(chain).toBeVisible();
    expect(chain).toHaveTextContent("4 independent verified");
    expect(chain).toHaveTextContent("3 cards");
    expect(chain).toHaveTextContent(">=3 recent independent attempts");

    const entryBtn = chain.querySelector("button");
    expect(entryBtn).not.toBeNull();
    expect(entryBtn).toHaveTextContent("#11");
    expect(entryBtn).toHaveTextContent("Independent");
    fireEvent.click(entryBtn!);
    expect(onInspectEntry).toHaveBeenCalledWith(11);
  });

  it("degrades gracefully with sparse metadata (no history, no FIRe timestamp, null retrievability, self_claimed)", async () => {
    const diag = makePopulatedDiagnosis(30);
    diag.modules[0].kcs[0] = makeKc("j_math.m1.k1", "j_math.m1", "Signed Addition", {
      epistemic_tier: "self_claimed",
      verified_attempts: 0,
      card_count: 1,
      retrievability: null,
      fire_last_credited_at: null,
      bkt_p_known: 0.8,
      due_count: 0,
    });

    vi.mocked(workbenchApi.getSubjectDiagnosis).mockResolvedValue(diag);
    vi.mocked(workbenchApi.getPracticeHistory).mockResolvedValue({
      items: [],
      session_runs: [],
      next_cursor: null,
      has_more: false,
      unavailable_workspaces: [],
    });

    render(
      <ReviewSubjectDiagnosisPanel
        subjectId="j_math"
        workspaceId="*"
        overview={null}
        onStartTargeted={vi.fn()}
        onInspectEntry={vi.fn()}
        onOpenExport={vi.fn()}
      />,
    );

    await screen.findByTestId("diagnosis-confidence-summary");
    const m1Row = screen.getByTestId("module-mastery-row-j_math.m1");
    fireEvent.click(m1Row.querySelector("button[aria-expanded]")!);

    const badge = screen.getByTestId("kc-confidence-badge-j_math.m1.k1");
    expect(badge).toHaveTextContent("Low confidence");
    fireEvent.click(badge);

    const chain = screen.getByTestId("kc-evidence-chain-j_math.m1.k1");
    expect(chain).toHaveTextContent("No recency timestamp");
    expect(screen.getByTestId("subject-diagnosis-panel").textContent).not.toContain("NaN");
  });

  it("renders single primary CTA above KPI strip prioritizing prereq root cause", async () => {
    vi.mocked(workbenchApi.getSubjectDiagnosis).mockResolvedValue(
      makePopulatedDiagnosis(30),
    );
    vi.mocked(workbenchApi.getPracticeHistory).mockResolvedValue(
      makeHistoryResponse(),
    );

    const onStartTargeted = vi.fn();
    render(
      <ReviewSubjectDiagnosisPanel
        subjectId="j_math"
        workspaceId="*"
        overview={null}
        onStartTargeted={onStartTargeted}
        onInspectEntry={vi.fn()}
        onOpenExport={vi.fn()}
      />,
    );

    const ctaCard = await screen.findByTestId("diagnosis-primary-cta-card");
    const kpiStrip = screen.getByTestId("diagnosis-kpi-strip");
    expect(
      Boolean(
        ctaCard.compareDocumentPosition(kpiStrip) &
          Node.DOCUMENT_POSITION_FOLLOWING,
      ),
    ).toBe(true);

    expect(ctaCard).toHaveTextContent("Signed Addition");
    expect(ctaCard).toHaveTextContent("Congruence SAS");

    const ctaBtn = screen.getByTestId("diagnosis-primary-cta-btn");
    fireEvent.click(ctaBtn);
    expect(onStartTargeted).toHaveBeenCalledWith({
      subjectId: "j_math",
      moduleId: "j_math.m3",
      misconceptionCode: "jm_sign_flip",
    });
  });

  it("falls back to highest-ROI weak KC in primary CTA when prereq_root_causes and top_misconceptions are empty", async () => {
    const diag = makePopulatedDiagnosis(30);
    diag.prereq_root_causes = [];
    diag.top_misconceptions = [];

    vi.mocked(workbenchApi.getSubjectDiagnosis).mockResolvedValue(diag);
    vi.mocked(workbenchApi.getPracticeHistory).mockResolvedValue(
      makeHistoryResponse(),
    );

    const onStartTargeted = vi.fn();
    render(
      <ReviewSubjectDiagnosisPanel
        subjectId="j_math"
        workspaceId="*"
        overview={null}
        onStartTargeted={onStartTargeted}
        onInspectEntry={vi.fn()}
        onOpenExport={vi.fn()}
      />,
    );

    const ctaCard = await screen.findByTestId("diagnosis-primary-cta-card");
    expect(ctaCard).toHaveTextContent("Word Problems");
    expect(ctaCard).toHaveTextContent("Linear Equations");

    fireEvent.click(screen.getByTestId("diagnosis-primary-cta-btn"));
    expect(onStartTargeted).toHaveBeenCalledWith({
      subjectId: "j_math",
      moduleId: "j_math.m2",
    });
  });

  it("renders 'Start 3-min placement' on cold start and wires to onLaunchPlacement with onStartTargeted fallback", async () => {
    vi.mocked(workbenchApi.getSubjectDiagnosis).mockResolvedValue(
      makeColdStartDiagnosis(),
    );
    vi.mocked(workbenchApi.getPracticeHistory).mockResolvedValue({
      items: [],
      session_runs: [],
      next_cursor: null,
      has_more: false,
      unavailable_workspaces: [],
    });

    const jMathNode: workbenchApi.SubjectOverviewNode = {
      subject_id: "j_math",
      grade_band: "junior_high",
      track: "stem",
      name: "Junior High Math",
      activated: false,
      linked_path_id: "stem_j_math",
      content_workspace_id: "ws_1",
      total_kcs: 8,
      covered_kcs: 0,
      total_cards: 0,
      due_count: 0,
      overdue_count: 0,
      unresolved_mistakes: 0,
      leech_count: 0,
      avg_mastery_pct: null,
      avg_retrievability_pct: null,
      modules: [],
    };
    const mockOverview: workbenchApi.SubjectsOverviewResponse = {
      timezone: "UTC",
      total_cards: 0,
      total_due: 0,
      total_overdue: 0,
      uncategorized_count: 0,
      backfill_pending: false,
      unavailable_workspaces: [],
      stem_groups: { junior_high: [jMathNode] },
      custom_subjects: [],
    };

    const onLaunchPlacement = vi.fn();
    const onStartTargeted = vi.fn();
    const { rerender } = render(
      <ReviewSubjectDiagnosisPanel
        subjectId="j_math"
        workspaceId="*"
        overview={mockOverview}
        onStartTargeted={onStartTargeted}
        onInspectEntry={vi.fn()}
        onOpenExport={vi.fn()}
        onLaunchPlacement={onLaunchPlacement}
      />,
    );

    const ctaBtn = await screen.findByTestId("diagnosis-primary-cta-btn");
    expect(ctaBtn).toHaveTextContent("Start 3-min placement");
    fireEvent.click(ctaBtn);
    expect(onLaunchPlacement).toHaveBeenCalledWith(jMathNode);
    expect(onStartTargeted).not.toHaveBeenCalled();

    // Case B: fallback when overview is null and onLaunchPlacement is omitted
    rerender(
      <ReviewSubjectDiagnosisPanel
        subjectId="j_math"
        workspaceId="*"
        overview={null}
        onStartTargeted={onStartTargeted}
        onInspectEntry={vi.fn()}
        onOpenExport={vi.fn()}
      />,
    );

    const fallbackBtn = await screen.findByTestId("diagnosis-primary-cta-btn");
    expect(fallbackBtn).toHaveTextContent("Start 3-min placement");
    fireEvent.click(fallbackBtn);
    expect(onStartTargeted).toHaveBeenCalledWith({ subjectId: "j_math" });
  });

  it("enforces a single solid bg-[var(--primary)] CTA button inside subject-diagnosis-panel", async () => {
    vi.mocked(workbenchApi.getSubjectDiagnosis).mockResolvedValue(
      makePopulatedDiagnosis(30),
    );
    vi.mocked(workbenchApi.getPracticeHistory).mockResolvedValue(
      makeHistoryResponse(),
    );

    render(
      <ReviewSubjectDiagnosisPanel
        subjectId="j_math"
        workspaceId="*"
        overview={null}
        onStartTargeted={vi.fn()}
        onInspectEntry={vi.fn()}
        onOpenExport={vi.fn()}
      />,
    );

    const panel = await screen.findByTestId("subject-diagnosis-panel");
    const solidPrimaryButtons = Array.from(
      panel.querySelectorAll("button"),
    ).filter((btn) =>
      btn.className.split(/\s+/).includes("bg-[var(--primary)]"),
    );

    expect(solidPrimaryButtons).toHaveLength(1);
    expect(solidPrimaryButtons[0]).toHaveAttribute(
      "data-testid",
      "diagnosis-primary-cta-btn",
    );
    expect(screen.getByTestId("diagnosis-launch-detour-0").className).not.toContain(
      "bg-[var(--primary)]",
    );
  });

  it("reports total low-confidence mastered KCs when single-evidence and decayed mastered KCs coexist", async () => {
    const diag = makePopulatedDiagnosis(30);
    diag.modules[0].kcs[0] = makeKc("j_math.m1.k1", "j_math.m1", "Signed Addition", {
      epistemic_tier: "provisional_mastered",
      bkt_p_known: 0.86,
      verified_attempts: 1,
      card_count: 1,
      retrievability: 0.85,
      due_count: 0,
    });
    diag.modules[0].kcs[1] = makeKc("j_math.m1.k2", "j_math.m1", "Absolute Value", {
      epistemic_tier: "mastered_fresh",
      bkt_p_known: 0.91,
      verified_attempts: 4,
      card_count: 3,
      retrievability: 0.45,
      due_count: 0,
    });
    diag.modules[0].kcs[2] = makeKc("j_math.m1.k3", "j_math.m1", "Powers & Roots", {
      epistemic_tier: "learning",
      bkt_p_known: 0.72,
      verified_attempts: 2,
      card_count: 2,
      retrievability: 0.85,
    });

    vi.mocked(workbenchApi.getSubjectDiagnosis).mockResolvedValue(diag);
    vi.mocked(workbenchApi.getPracticeHistory).mockResolvedValue({
      items: [],
      session_runs: [],
      next_cursor: null,
      has_more: false,
      unavailable_workspaces: [],
    });

    render(
      <ReviewSubjectDiagnosisPanel
        subjectId="j_math"
        workspaceId="*"
        overview={null}
        onStartTargeted={vi.fn()}
        onInspectEntry={vi.fn()}
        onOpenExport={vi.fn()}
      />,
    );

    const summary = await screen.findByTestId("diagnosis-confidence-summary");
    expect(summary).toHaveTextContent(
      "2 mastered, 2 with low confidence (1 with <=1 evidence item)",
    );
  });

  it("does not force unrelated topWeak moduleId on subject-wide misconception primary CTA", async () => {
    const diag = makePopulatedDiagnosis(30);
    diag.prereq_root_causes = [];
    // topWeak is Word Problems in j_math.m2 (learning, higher ROI, no moduleFilter)
    diag.modules[1].kcs[1] = makeKc("j_math.m2.k2", "j_math.m2", "Word Problems", {
      epistemic_tier: "learning",
      bkt_p_known: 0.45,
      roi_score: 0.9,
      unresolved_mistakes: 0,
    });
    diag.modules[2].kcs[0] = makeKc("j_math.m3.k1", "j_math.m3", "Congruence SAS", {
      epistemic_tier: "learning",
      bkt_p_known: 0.65,
      roi_score: 0.3,
      unresolved_mistakes: 0,
    });
    diag.top_misconceptions = [
      {
        code: "jm_sign_flip",
        tag: "Sign error when transposing terms",
        bridge: "",
        hit_count: 4,
        last_hit_at: 1700000000,
        prerequisite_atlas_id: "j_math.m1.k1",
        sample_entry_ids: [11],
      },
    ];

    vi.mocked(workbenchApi.getSubjectDiagnosis).mockResolvedValue(diag);
    vi.mocked(workbenchApi.getPracticeHistory).mockResolvedValue(
      makeHistoryResponse(),
    );

    const onStartTargeted = vi.fn();
    render(
      <ReviewSubjectDiagnosisPanel
        subjectId="j_math"
        workspaceId="*"
        overview={null}
        onStartTargeted={onStartTargeted}
        onInspectEntry={vi.fn()}
        onOpenExport={vi.fn()}
      />,
    );

    const ctaCard = await screen.findByTestId("diagnosis-primary-cta-card");
    expect(ctaCard).toHaveTextContent("Sign error when transposing terms");
    fireEvent.click(screen.getByTestId("diagnosis-primary-cta-btn"));
    expect(onStartTargeted).toHaveBeenCalledWith({
      subjectId: "j_math",
      misconceptionCode: "jm_sign_flip",
    });
  });

  it("covers selectPrimaryNextAction advance_module and maintain branches", () => {
    const advanceDiag = makePopulatedDiagnosis(30);
    advanceDiag.prereq_root_causes = [];
    advanceDiag.top_misconceptions = [];
    advanceDiag.modules = [
      {
        module_id: "j_math.m1",
        name: "Rational Numbers",
        order: 1,
        total_kcs: 1,
        covered_kcs: 1,
        avg_mastery_pct: 92,
        due_count: 0,
        unresolved_mistakes: 0,
        evidence_counts: { independent: 4, pending: 0, hinted: 0, revealed: 0, unmastered: 0 },
        kcs: [
          makeKc("j_math.m1.k1", "j_math.m1", "Signed Addition", {
            epistemic_tier: "mastered_fresh",
            bkt_p_known: 0.92,
            due_count: 0,
            unresolved_mistakes: 0,
            verified_attempts: 4,
          }),
        ],
      },
      {
        module_id: "j_math.m4",
        name: "Linear Functions",
        order: 2,
        total_kcs: 2,
        covered_kcs: 0,
        avg_mastery_pct: null,
        due_count: 0,
        unresolved_mistakes: 0,
        evidence_counts: { independent: 0, pending: 0, hinted: 0, revealed: 0, unmastered: 0 },
        kcs: [
          makeKc("j_math.m4.k1", "j_math.m4", "Slope & Intercept", {
            epistemic_tier: "unseen",
            bkt_p_known: 0.25,
            retrievability: null,
            card_count: 0,
            due_count: 0,
            verified_attempts: 0,
          }),
        ],
      },
    ];

    expect(selectPrimaryNextAction(advanceDiag)).toEqual({
      kind: "advance_module",
      moduleName: "Linear Functions",
      moduleId: "j_math.m4",
    });

    const maintainDiag = makePopulatedDiagnosis(30);
    maintainDiag.prereq_root_causes = [];
    maintainDiag.top_misconceptions = [];
    maintainDiag.modules = [];
    expect(selectPrimaryNextAction(maintainDiag)).toEqual({
      kind: "maintain",
      subjectName: "Junior High Math",
      moduleId: undefined,
    });
  });

  it("covers deriveKcConfidence stale_or_decaying, guided_only, and active_misconception branches", () => {
    const nowSec = 1_750_000_000;
    const baseHistoryItem = makeHistoryResponse().items[0];

    const staleByAge = deriveKcConfidence(
      makeKc("j_math.m1.k1", "j_math.m1", "Signed Addition", {
        epistemic_tier: "mastered_fresh",
        verified_attempts: 4,
        card_count: 3,
        retrievability: 0.85,
      }),
      [{ ...baseHistoryItem, occurred_at: nowSec - 35 * 86400 }],
      undefined,
      nowSec,
    );
    expect(staleByAge.level).toBe("low");
    expect(staleByAge.reasonCode).toBe("stale_or_decaying");

    const staleByRecall = deriveKcConfidence(
      makeKc("j_math.m1.k1", "j_math.m1", "Signed Addition", {
        epistemic_tier: "mastered_fresh",
        verified_attempts: 4,
        card_count: 3,
        retrievability: 0.55,
      }),
      [{ ...baseHistoryItem, occurred_at: nowSec - 2 * 86400 }],
      undefined,
      nowSec,
    );
    expect(staleByRecall.level).toBe("low");
    expect(staleByRecall.reasonCode).toBe("stale_or_decaying");

    const guidedOnly = deriveKcConfidence(
      makeKc("j_math.m1.k2", "j_math.m1", "Absolute Value", {
        epistemic_tier: "learning",
        verified_attempts: 0,
        card_count: 2,
      }),
      [
        {
          ...baseHistoryItem,
          kc_id: "j_math.m1.k2",
          hint_level_used: 1,
          answer_revealed: false,
          occurred_at: nowSec - 86400,
        },
      ],
      undefined,
      nowSec,
    );
    expect(guidedOnly.level).toBe("low");
    expect(guidedOnly.reasonCode).toBe("guided_only");

    const activeMisconception = deriveKcConfidence(
      makeKc("j_math.m2.k2", "j_math.m2", "Word Problems", {
        epistemic_tier: "misconception_active",
        verified_attempts: 3,
        card_count: 3,
        unresolved_mistakes: 1,
        retrievability: 0.85,
      }),
      [{ ...baseHistoryItem, kc_id: "j_math.m2.k2", occurred_at: nowSec - 86400 }],
      undefined,
      nowSec,
    );
    expect(activeMisconception.level).toBe("low");
    expect(activeMisconception.reasonCode).toBe("active_misconception");
  });

  it("B4a: displays honest avg_mastery_pct + covered_avg_mastery_pct annotation, consumes daily_trend directly, and renders KaTeX without SVG raw LaTeX", async () => {
    const honestDiag = makePopulatedDiagnosis(30);
    honestDiag.kpis = {
      ...honestDiag.kpis,
      covered_kcs: 3,
      total_kcs: 448,
      avg_mastery_pct: 1,
      covered_avg_mastery_pct: 81,
      independent_graded: 7,
      window_independent_graded: 7,
    };
    honestDiag.modules[0] = {
      ...honestDiag.modules[0],
      name: "温度计 $0^\\circ\\text{C}$ 与热学",
      covered_kcs: 2,
      total_kcs: 30,
      avg_mastery_pct: 5,
      covered_avg_mastery_pct: 78,
      kcs: [
        makeKc("j_math.m1.k1", "j_math.m1", "比热容 $c$ 与 $(-a)^n$", {
          epistemic_tier: "learning",
          bkt_p_known: 0.78,
        }),
      ],
    };
    honestDiag.daily_trend = [
      { date: "2026-11-28", attempts: 3, graded: 3, correct: 2, accuracy_pct: 66.7 },
      { date: "2026-11-29", attempts: 4, graded: 4, correct: 4, accuracy_pct: 100 },
    ];

    vi.mocked(workbenchApi.getSubjectDiagnosis).mockResolvedValue(honestDiag);
    vi.mocked(workbenchApi.getPracticeHistory).mockResolvedValue({
      items: [],
      session_runs: [],
      next_cursor: null,
      has_more: false,
      unavailable_workspaces: [],
    });

    const { container } = render(
      <ReviewSubjectDiagnosisPanel
        subjectId="j_math"
        workspaceId="*"
        overview={null}
        onStartTargeted={vi.fn()}
        onInspectEntry={vi.fn()}
        onOpenExport={vi.fn()}
      />,
    );

    expect(await screen.findByTestId("diagnosis-kpi-mastery-value")).toHaveTextContent("1%");
    expect(screen.getByTestId("diagnosis-covered-avg-annotation")).toHaveTextContent(
      "Practiced 3 avg 81%",
    );

    // Trend line renders from daily_trend even when practice history is empty
    expect(screen.getByTestId("diagnosis-trend-line")).toBeInTheDocument();
    expect(screen.queryByTestId("diagnosis-trend-cold-prompt")).toBeNull();

    // SVG radar labels stay plain text (zero raw '$' or '\\text' in SVG)
    const radarSvg = screen.getByTestId("module-mastery-radar-svg");
    expect(radarSvg.textContent).not.toContain("$");
    expect(radarSvg.textContent).not.toContain("\\text");
    expect(radarSvg.textContent).toContain("0°C");

    // Module header renders KaTeX and zero katex-error
    const modRow = screen.getByTestId("module-mastery-row-j_math.m1");
    expect(modRow.querySelector(".katex")).not.toBeNull();
    expect(container.querySelectorAll(".katex-error")).toHaveLength(0);
  });
});
