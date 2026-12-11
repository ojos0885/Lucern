import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import phase1En from "@/locales/en/app.json";
import { CbmConfidenceBar } from "@/components/learning/practice/session/CbmConfidenceBar";
import { PracticeTurn } from "@/components/learning/practice/session/PracticeTurn";
import { AdaptivePlacementDialog } from "@/features/pedagogy/components/AdaptivePlacementDialog";
import { ChapterBossCheckpointModal } from "@/components/space/learning/ChapterBossCheckpointModal";
import { StepScaffoldCard } from "@/components/space/learning/StepScaffoldCard";
import { OverconfidentBlindSpotsCard } from "@/features/review/components/OverconfidentBlindSpotsCard";
import * as practiceApi from "@/lib/practice-api";
import * as stemAtlasApi from "@/features/pedagogy/transport/stem-atlas-api";
import * as closedLoopApi from "@/lib/closed-loop-api";
import type { StepScaffoldSessionResponse } from "@/lib/learning-api";

vi.mock("@/hooks/useVoiceRecorder", () => ({
  useVoiceRecorder: () => ({
    supported: false,
    recording: false,
    busy: false,
    error: "",
    toggle: vi.fn(),
    stop: vi.fn(),
  }),
}));

vi.mock("@/hooks/useAnswerDraft", () => ({
  useAnswerDraft: () => ({
    status: "idle",
    savedAt: null,
    controller: null,
  }),
}));

beforeAll(() => {
  const i18n = initI18n("en");
  i18n.addResourceBundle("en", "app", phase1En, true, true);
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("4-Entry CBM Confidence Bar & OverconfidentBlindSpotsCard", () => {
  it("maps Alt+1 -> certain, Alt+2 -> unsure, Alt+3 -> guess with >=44px touch targets", () => {
    const onChange = vi.fn();
    render(
      <CbmConfidenceBar
        value={null}
        onChange={onChange}
        enableHotkeys
        testIdPrefix="unit-cbm"
      />,
    );

    const radios = screen.getAllByRole("radio");
    expect(radios).toHaveLength(3);
    for (const radio of radios) {
      expect(radio.className).toContain("min-h-[44px]");
    }

    fireEvent.keyDown(window, { key: "1", code: "Digit1", altKey: true });
    expect(onChange).toHaveBeenNthCalledWith(1, "certain");

    fireEvent.keyDown(window, { key: "2", code: "Digit2", altKey: true });
    expect(onChange).toHaveBeenNthCalledWith(2, "unsure");

    fireEvent.keyDown(window, { key: "3", code: "Digit3", altKey: true });
    expect(onChange).toHaveBeenNthCalledWith(3, "guess");
  });

  it("mounts CBM in PracticeTurn and fixes Alt+1 -> certain even from text inputs", async () => {
    vi.spyOn(practiceApi, "getPracticeQuestion").mockResolvedValue({
      entry: {
        id: 101,
        question: "What is the formula of water?",
        question_type: "short",
        choices: {},
        course_id: "",
        source_type: "practice",
        tags: [],
        created_at: 1,
      },
      state: {
        entry_id: 101,
        version: 1,
        due_at: null,
        interval_days: 1,
        stability: 1,
        difficulty: 5,
        reps: 0,
        lapses: 0,
        last_rating: null,
        last_reviewed_at: null,
        suspended: false,
      },
    } as never);
    vi.spyOn(practiceApi, "checkPracticeAnswer").mockResolvedValue({
      correct: true,
      correct_answer: "H2O",
      explanation: "Two hydrogen atoms and one oxygen atom.",
      grading_tier: "exact",
    } as never);
    const saveSpy = vi.spyOn(practiceApi, "savePracticeReview").mockResolvedValue({
      entry_id: 101,
      rating: "good",
      due_at: null,
      interval_days: 3,
      correct: true,
    } as never);

    const pocket = {
      open: false,
      setOpen: vi.fn(),
      listening: false,
      setListening: vi.fn(),
      register: vi.fn(),
    } as never;

    render(
      <PracticeTurn
        id={101}
        pocket={pocket}
        onSaved={vi.fn()}
        onSkip={vi.fn()}
        onBusy={vi.fn()}
      />,
    );

    expect(await screen.findByTestId("practice-cbm-confidence")).toBeInTheDocument();
    const textarea = screen.getByRole("textbox");
    fireEvent.change(textarea, { target: { value: "H2O" } });
    // Dispatch Alt+1 directly from the textarea input to verify !inInput no longer blocks Alt+1
    fireEvent.keyDown(textarea, { key: "1", code: "Digit1", altKey: true });
    expect(screen.getByTestId("practice-cbm-confidence-certain")).toHaveAttribute(
      "aria-checked",
      "true",
    );

    fireEvent.click(screen.getByRole("button", { name: "Check answer" }));
    fireEvent.click(
      await screen.findByRole("button", { name: "Mastered · Next question" }),
    );
    await waitFor(() =>
      expect(saveSpy).toHaveBeenCalledWith(
        101,
        expect.objectContaining({ confidence: "certain" }),
        undefined,
      ),
    );
  });

  it("mounts CBM in AdaptivePlacementDialog quiz phase and attaches confidence only when chosen", async () => {
    vi.spyOn(stemAtlasApi, "startStemPlacement").mockResolvedValue({
      session_token: "tok_1",
      path_id: "path_1",
      subject_id: "j_chem",
      completed: false,
      question_index: 1,
      min_questions: 10,
      max_questions: 15,
      current_item: {
        item_id: "item_1",
        template_id: "tpl_1",
        atlas_kc_id: "j_chem.u01.t01.s01",
        kc_name: "Physical vs Chemical Change",
        question_type: "choice",
        prompt: "Which is a chemical change?",
        options: { A: "Ice melting", B: "Iron rusting" },
      },
    });
    const answerSpy = vi
      .spyOn(stemAtlasApi, "answerStemPlacement")
      .mockResolvedValue({
        session_token: "tok_1",
        completed: true,
        question_index: 2,
        min_questions: 10,
        max_questions: 15,
        consecutive_skips: 0,
        next_item: null,
      });
    vi.spyOn(stemAtlasApi, "commitStemPlacement").mockResolvedValue({
      path_id: "path_1",
      subject_id: "j_chem",
      placement_completed: true,
      exempted_count: 1,
      m0_prereqs: [],
    });

    render(
      <AdaptivePlacementDialog
        open
        pathId="path_1"
        subjectId="j_chem"
        onClose={vi.fn()}
        onApplied={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByTestId("stem-placement-start-btn"));
    expect(await screen.findByTestId("placement-cbm-confidence")).toBeInTheDocument();

    fireEvent.click(screen.getByTestId("stem-placement-option-B"));
    fireEvent.keyDown(window, { key: "2", code: "Digit2", altKey: true });
    fireEvent.click(screen.getByTestId("stem-placement-submit-item-btn"));

    await waitFor(() =>
      expect(answerSpy).toHaveBeenCalledWith(
        expect.objectContaining({
          answer: "B",
          confidence: "unsure",
        }),
        undefined,
      ),
    );
  });

  it("mounts compact CBM per item in ChapterBossCheckpointModal and submits confidences", async () => {
    vi.spyOn(closedLoopApi, "startChapterCheckpoint").mockResolvedValue({
      checkpoint_id: "chk_1",
      path_id: "path_1",
      module_id: "u01",
      module_name: "Unit 1",
      mode: "boss",
      time_limit_sec: 300,
      verifiable: true,
      questions: [
        {
          item_id: "q1",
          kc_id: "kc1",
          kc_name: "KC 1",
          question: "Question 1",
          question_type: "choice",
          options: { A: "1", B: "2" },
          is_unseen_transfer: false,
        },
        {
          item_id: "q2",
          kc_id: "kc2",
          kc_name: "KC 2",
          question: "Question 2",
          question_type: "short",
          options: {},
          is_unseen_transfer: true,
        },
      ],
    } as never);
    const submitSpy = vi
      .spyOn(closedLoopApi, "submitChapterCheckpoint")
      .mockResolvedValue({
        checkpoint_id: "chk_1",
        passed: true,
        verified_chapter_mastery: true,
        score_earned: 2,
        score_total: 2,
        score_pct: 100,
        queued_phase1_count: 0,
        feedback_summary: "Great work",
        results: [],
      } as never);

    render(
      <ChapterBossCheckpointModal
        pathId="path_1"
        moduleId="u01"
        moduleName="Unit 1"
        onClose={vi.fn()}
      />,
    );

    expect(await screen.findByTestId("boss-cbm-1")).toBeInTheDocument();
    expect(screen.queryByTestId("boss-cbm-2")).toBeNull();

    fireEvent.click(screen.getByTestId("boss-cbm-1-certain"));
    fireEvent.click(screen.getByTestId("chapter-boss-next-btn"));

    expect(screen.getByTestId("boss-cbm-2")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("boss-cbm-2-guess"));
    fireEvent.click(screen.getByTestId("chapter-boss-submit-btn"));

    await waitFor(() =>
      expect(submitSpy).toHaveBeenCalledWith(
        "chk_1",
        expect.objectContaining({
          confidences: { q1: "certain", q2: "guess" },
        }),
      ),
    );
  });

  it("mounts CBM in StepScaffoldCard L2 and renders OverconfidentBlindSpotsCard cleanly", () => {
    const l2Session: StepScaffoldSessionResponse = {
      session_id: "sess_l2",
      path_id: "path_j_chem",
      problem_id: "p_l2",
      atlas_kc_id: "j_chem.u05.t01.s01",
      subject_id: "j_chem",
      unit_id: "u05",
      kc_name_zh: "质量守恒定律",
      mode: "L2",
      phase: "p5_l2_transfer",
      discipline_family: "chemistry",
      mastery_tier: "provisional_mastered",
      stem_zh: "加热高锰酸钾反应前后总质量减少的原因是？",
      stem_en: "",
      angle: "transfer",
      unseen: true,
      explicit_worked_example_mode: false,
      can_use_hints: false,
      cbm_required: true,
      current_step_index: 0,
      total_steps: 1,
      completed_step_ids: [],
      hint_levels_used: {},
      steps: [
        {
          step_id: "s1",
          step_index: 1,
          kc_id: "j_chem.u05.t01.s01",
          prompt_zh: "选择正确解释",
          prompt_en: "Select explanation",
          answer_type: "choice",
          options: { A: "生成氧气逸出", B: "原子消失" },
          quantity_kind: "default",
          enforce_target_unit: false,
          unit_suffix: null,
          completed: false,
          hint_level_used: 0,
          max_hints: 0,
          action_zh: "",
          why_zh: "",
          worked_answer: null,
        },
      ],
      concept_rubric: [],
      completed: false,
      independent_pass: false,
      visualizer_engine: "",
      visualizer_template_id: "",
    };

    const onInspectEntry = vi.fn();
    const onStartTargeted = vi.fn();

    const { container } = render(
      <>
        <StepScaffoldCard pathId="path_j_chem" session={l2Session} />
        <OverconfidentBlindSpotsCard
          subjectId="j_chem"
          onInspectEntry={onInspectEntry}
          onStartTargeted={onStartTargeted}
          items={[
            {
              kc_id: "j_chem.u05.t01.s01",
              kc_name: "Law of Conservation of Mass",
              module_id: "u05",
              trap_count: 3,
              cbm_samples: 4,
              overconfident_rate: 0.75,
              last_trap_at: 1700000000,
              sample_entry_id: 42,
              content_workspace_id: "ws_1",
            },
          ]}
        />
      </>,
    );

    expect(screen.getByTestId("step-l2-cbm")).toBeInTheDocument();
    expect(screen.getByTestId("overconfident-blind-spots-card")).toBeInTheDocument();
    expect(screen.getByTestId("blind-spot-row-0")).toHaveTextContent("75%");
    expect(container.textContent ?? "").not.toMatch(/\b(CBM|overconfident)\b/i);

    fireEvent.click(screen.getByTestId("blind-spot-inspect-0"));
    expect(onInspectEntry).toHaveBeenCalledWith(42, "ws_1");

    fireEvent.click(screen.getByTestId("blind-spot-practice-0"));
    expect(onStartTargeted).toHaveBeenCalledWith({
      subjectId: "j_chem",
      moduleId: "u05",
    });
  });
});
