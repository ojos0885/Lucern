import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import zhApp from "@/locales/zh/app.json";
import enApp from "@/locales/en/app.json";
import { ImageOcclusionModal } from "@/components/reading/ImageOcclusionModal";
import { extractImageOcclusion, ImageOcclusionReviewCard } from "@/components/learning/practice/ImageOcclusionReviewCard";
import { ExamTriageAndLeechPanel } from "@/components/learning/practice/ExamTriageAndLeechPanel";
import * as r82Api from "@/lib/r82-batch1-api";

vi.mock("@/lib/r82-batch1-api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/r82-batch1-api")>(
    "@/lib/r82-batch1-api",
  );
  return {
    ...actual,
    detectPdfAutoMaskBoxes: vi.fn(),
    stageImageOcclusionCards: vi.fn(),
    fetchCardInboxOverview: vi.fn(),
    splitLeechCard: vi.fn(),
    suspendLeechCard: vi.fn(),
    analyzeExamTriage: vi.fn(),
    applyExamBleedingStop: vi.fn(),
    buildExamCramQueue: vi.fn(),
  };
});

vi.mock("@/lib/notifications", () => ({
  notify: vi.fn(),
}));

function sampleExamPlan(): r82Api.ExamTriageResponse {
  return {
    exam_date: "2026-12-01",
    days_left: 5,
    daily_minutes: 30,
    total_active_cards: 25,
    avg_exam_readiness_pct: 61.5,
    current_study_target: {
      active_goal_plan_id: null, active_goal_tier: null, active_verification_gate: null,
      base_retention: 0.9, desired_retention: 0.9, days_to_exam: 5, exam_source: "manual",
      extra_new_today: 0, overview_only_no_debt: false, require_closed_book_verification: false,
      require_step_audit: false, tier_governed_retention: false, triage_dr_lock: false,
    },
    counts: { critical: 8, at_risk: 7, safe: 10, high_risk_total: 15 },
    workload: {
      required_daily_minutes: 42,
      overload_ratio: 1.4,
      overloaded: true,
      recommended_desired_retention: 0.85,
      recommended_new_cards_per_day: 0,
      focus_cram_limit: 15,
    },
    actions: [{ id: "pause_new_cards", label: "Pause new cards", detail: "Stop overload" }],
    top_risk_cards: [],
    zero_token: true,
  };
}

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("R82-B1 UI Naming & Core Loop", () => {
  it("renames user-facing Partners nav labels to 好友 / Friends with zero uncanny labels", () => {
    expect((zhApp as Record<string, string>)["Partners"]).toBe("好友");
    expect((zhApp as Record<string, string>)["navigation.partners"]).toBe("好友");
    expect((enApp as Record<string, string>)["Partners"]).toBe("Friends");
    expect((enApp as Record<string, string>)["navigation.partners"]).toBe("Friends");
    const zhAll = Object.values(zhApp as Record<string, string>).join("\n");
    expect(zhAll).not.toContain("活人伙伴");
    expect(zhAll).not.toContain("活人感");
  });

  it("renders ImageOcclusionModal with 0-Token vector boxes and stages Hide-All-Guess-One cards", async () => {
    vi.mocked(r82Api.detectPdfAutoMaskBoxes).mockResolvedValue({
      boxes: [
        { id: "vec_1", x0: 0.1, y0: 0.1, x1: 0.4, y1: 0.25, label: "Multi-Head Attention" },
        { id: "vec_2", x0: 0.5, y0: 0.5, x1: 0.8, y1: 0.65, label: "Add & Norm" },
      ],
      tier: "vector_pdf",
      is_raster_fallback: false,
      zero_token: true,
      box_count: 2,
    });
    vi.mocked(r82Api.stageImageOcclusionCards).mockResolvedValue({
      created_count: 2,
      total_cards: 2,
    });
    const onClose = vi.fn();
    const onCommitted = vi.fn();

    render(
      <ImageOcclusionModal
        open
        materialId="mat_paper"
        materialTitle="Transformer"
        locator={3}
        normRect={[0.1, 0.1, 0.9, 0.7]}
        bbox={[100, 100, 900, 700]}
        imageDataUrl="data:image/png;base64,AAAA"
        onClose={onClose}
        onCommitted={onCommitted}
      />,
    );

    expect(await screen.findByDisplayValue("Multi-Head Attention")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("occlusion-stage-submit"));

    await waitFor(() => {
      expect(r82Api.stageImageOcclusionCards).toHaveBeenCalledTimes(1);
      expect(onCommitted).toHaveBeenCalledWith(2);
      expect(onClose).toHaveBeenCalled();
    });
  });

  it("shows opt-in VLM assist button honestly when figure is raster_fallback", async () => {
    vi.mocked(r82Api.detectPdfAutoMaskBoxes).mockResolvedValue({
      boxes: [],
      tier: "raster_fallback",
      is_raster_fallback: true,
      zero_token: true,
      box_count: 0,
    });

    render(
      <ImageOcclusionModal
        open
        materialId="mat_raster"
        locator={2}
        normRect={[0.1, 0.1, 0.9, 0.7]}
        bbox={[100, 100, 900, 700]}
        imageDataUrl="data:image/png;base64,AAAA"
        onClose={vi.fn()}
      />,
    );

    expect(await screen.findByTestId("occlusion-vlm-assist-btn")).toBeInTheDocument();
  });

  it.each(["", "   "])("rejects a blank occlusion image source %j", (source) => {
    const payload = { image_data_url: source, boxes: [{ id: "b1" }] };
    expect(extractImageOcclusion({ __lucern_image_occlusion__: payload })).toBeNull();
    expect(extractImageOcclusion({ __tarn_image_occlusion__: payload })).toBeNull();
  });

  it("renders interactive ImageOcclusionReviewCard with click-to-peek mask and PDF jump link", () => {
    render(
      <ImageOcclusionReviewCard
        revealed={false}
        occlusion={{
          image_data_url: "data:image/png;base64,AAAA",
          mode: "hide_all_guess_one",
          active_box_id: "b1",
          material_id: "paper_1",
          locator: 4,
          boxes: [
            { id: "b1", x0: 0.1, y0: 0.1, x1: 0.4, y1: 0.3, label: "Softmax" },
            { id: "b2", x0: 0.5, y0: 0.5, x1: 0.8, y1: 0.7, label: "Linear" },
          ],
        }}
      />,
    );

    const targetMask = screen.getByTestId("occlusion-mask-b1");
    expect(targetMask).toHaveTextContent("?");
    fireEvent.click(targetMask);
    expect(targetMask).toHaveTextContent("");
    expect(screen.getByRole("link", { name: /p\.4/i })).toBeInTheDocument();
  });

  it("renders Leech Sweeper, Soft Daily Cap advisory & 0-Token Exam Triage with Cram Deck launch", async () => {
    vi.mocked(r82Api.fetchCardInboxOverview).mockResolvedValue({
      items: [],
      pending_count: 1,
      accepted_today_count: 16,
      daily_soft_cap: 15,
      over_daily_soft_cap: true,
      advisory: "Less is more — 16 cards accepted today.",
      leech_count: 1,
      leeches: [
        {
          entry_id: 42,
          question: "Heavy multi-part derivation card",
          correct_answer: "Ans",
          explanation: "Step 1. Step 2.",
          material_id: "m1",
          material_title: "Calc",
          knowledge_point_id: "calc",
          lapses: 5,
          review_count: 7,
          stability: 0.7,
        },
      ],
    });
    vi.mocked(r82Api.analyzeExamTriage).mockResolvedValue(sampleExamPlan());
    vi.mocked(r82Api.buildExamCramQueue).mockResolvedValue({
      exam_date: "2026-12-01",
      days_left: 5,
      cram_only: true,
      mutates_fsrs: false,
      threshold: 0.78,
      total_high_risk: 15,
      entry_ids: [101, 102, 103],
      items: [],
    });

    const onStartCram = vi.fn();
    render(<ExamTriageAndLeechPanel initialExamDate="2026-12-01" onStartCramSession={onStartCram} />);

    expect(await screen.findByTestId("inbox-soft-cap-advisory")).toBeInTheDocument();
    expect(screen.getByTestId("leech-sweeper-section")).toBeInTheDocument();

    expect(screen.queryByTestId("leech-split-42")).toBeNull();
    expect(screen.queryByTestId("leech-ladder-42")).toBeNull();
    fireEvent.click(screen.getByTestId("leech-suspend-42"));
    await waitFor(() => expect(r82Api.suspendLeechCard).toHaveBeenCalledWith(42));

    fireEvent.click(screen.getByTestId("exam-triage-toggle"));
    fireEvent.click(screen.getByTestId("exam-triage-run-btn"));
    expect(await screen.findByTestId("exam-triage-result")).toBeInTheDocument();

    fireEvent.click(screen.getByTestId("exam-triage-launch-cram-btn"));
    await waitFor(() => expect(onStartCram).toHaveBeenCalledWith([101, 102, 103]));
  });

  it.each([
    { total: 0, reviewed: 0, estimate: null, focus: 0, section: "empty" },
    { total: 1, reviewed: 0, estimate: null, focus: 1, section: "first-study" },
    { total: 2, reviewed: 1, estimate: 86.5, focus: 1, section: "forecast" },
    { total: 1, reviewed: 1, estimate: 91.2, focus: 0, section: "forecast" },
  ])("separates $section from practice priority ($total cards)", async ({
    total, reviewed, estimate, focus, section,
  }) => {
    const sample = sampleExamPlan();
    const plan: r82Api.ExamTriageResponse = {
      ...sample,
      total_active_cards: total,
      reviewed_card_count: reviewed,
      reviewed_exam_recall_pct: estimate,
      avg_exam_readiness_pct: total ? 45 : 100,
      counts: { critical: focus, at_risk: 0, safe: total - focus, high_risk_total: focus },
      workload: {
        ...sample.workload,
        overloaded: false,
        overload_ratio: 0,
        focus_cram_limit: focus,
      },
      actions: [],
    };
    vi.mocked(r82Api.analyzeExamTriage).mockResolvedValue(plan);
    render(<ExamTriageAndLeechPanel initialExamDate={plan.exam_date} />);
    fireEvent.click(screen.getByTestId("exam-triage-toggle"));
    const result = await screen.findByTestId("exam-triage-result");
    expect(result).not.toHaveTextContent(/45%|100%|高危|Critical/);
    expect(screen.getByTestId("exam-triage-" + section)).toBeInTheDocument();
    expect(!!screen.queryByTestId("exam-triage-launch-cram-btn")).toBe(Boolean(focus));
    expect(screen.queryByTestId("exam-triage-stop-bleeding-btn")).toBeNull();
  });

  it("removes the previous estimate if the next exam plan cannot load", async () => {
    const plan = sampleExamPlan();
    const analyze = vi.mocked(r82Api.analyzeExamTriage);
    analyze.mockResolvedValueOnce(plan).mockRejectedValueOnce(new Error("offline"));
    const { rerender } = render(<ExamTriageAndLeechPanel initialExamDate={plan.exam_date} />);
    fireEvent.click(screen.getByTestId("exam-triage-toggle"));
    expect(await screen.findByTestId("exam-triage-result")).toBeVisible();
    rerender(<ExamTriageAndLeechPanel initialExamDate="2026-12-05" />);
    await waitFor(() => expect(analyze).toHaveBeenCalledTimes(2));
    expect(screen.queryByTestId("exam-triage-result")).toBeNull();
    expect(screen.queryByTestId("exam-triage-auto-rescue-banner")).toBeNull();
    expect(await screen.findByTestId("exam-triage-error")).toBeVisible();
  });
});
