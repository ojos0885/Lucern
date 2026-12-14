import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const hoisted = vi.hoisted(() => ({
  mermaidRender: vi.fn(),
  mermaidInitialize: vi.fn(),
  startSocraticDrill: vi.fn(),
  submitDrillAnswer: vi.fn(),
  optInDrillMemory: vi.fn(),
  toggleStopLineCriterion: vi.fn(),
  verifyModuleStopLine: vi.fn(),
  getPocketCompanionStatus: vi.fn(),
  pollPocketScratchpads: vi.fn(),
}));

vi.mock("mermaid", () => ({
  default: {
    render: hoisted.mermaidRender,
    initialize: hoisted.mermaidInitialize,
  },
}));

vi.mock("@/features/pedagogy/transport/socratic-drill-api", () => ({
  startSocraticDrill: hoisted.startSocraticDrill,
  getSocraticDrill: vi.fn(),
  submitDrillAnswer: hoisted.submitDrillAnswer,
  optInDrillMemory: hoisted.optInDrillMemory,
}));

vi.mock("@/features/pedagogy/transport/stop-line-api", () => ({
  toggleStopLineCriterion: hoisted.toggleStopLineCriterion,
  verifyModuleStopLine: hoisted.verifyModuleStopLine,
}));

vi.mock("@/features/pedagogy/transport/pocket-scratchpad-api", () => ({
  getPocketCompanionStatus: hoisted.getPocketCompanionStatus,
  pollPocketScratchpads: hoisted.pollPocketScratchpads,
}));

vi.mock("@/hooks/useDevice", () => ({
  useDevice: () => ({ isMobile: false }),
}));

vi.mock("@/hooks/useVoiceRecorder", () => ({
  useVoiceRecorder: () => ({
    state: "idle",
    interimTranscript: "",
    error: null,
    prewarm: vi.fn(),
    handlePointerDown: vi.fn(),
    handlePointerUp: vi.fn(),
    handlePointerCancel: vi.fn(),
    handleClick: vi.fn(),
  }),
}));

vi.mock("@/components/voice/SpeechButton", () => ({
  PlayAudioButton: () => null,
}));

import { AnnotationPopover } from "@/components/reading/AnnotationPopover";
import { Mermaid } from "@/components/Mermaid";
import { GoalStep } from "@/components/space/learning/TopicWizardSteps";
import { StudyOutline } from "@/components/space/learning/StudyOutline";
import { matchingSlashCommands } from "@/components/chat/home/ComposerInput";
import { SocraticDrillDrawer } from "@/features/pedagogy/components/SocraticDrillDrawer";
import { TrustPostureRibbon } from "@/features/pedagogy/components/TrustPostureRibbon";
import { scratchpadShotToFile } from "@/features/pedagogy/components/usePocketScratchpadCapture";
import {
  getOrderedCognitiveLenses,
  slashCommandToLensId,
} from "@/features/pedagogy/model/lenses";
import { extractMermaidSteps } from "@/features/pedagogy/model/mermaid-fallback";
import { detectRiskyCommand } from "@/features/pedagogy/model/risky-commands";
import type { MasteryTopic } from "@/lib/learning-api";

afterEach(cleanup);

beforeEach(() => {
  vi.clearAllMocks();
});

describe("M2 Pedagogy UI & Contracts", () => {
  it("orders Steelman first for paper track and Analogy first for general reading", () => {
    const paperLenses = getOrderedCognitiveLenses("paper");
    const generalLenses = getOrderedCognitiveLenses("general");
    expect(paperLenses[0].id).toBe("steelman");
    expect(generalLenses[0].id).toBe("analogy");
    expect(slashCommandToLensId("diagram")).toBe("visual_sketch");
    expect(slashCommandToLensId("side")).toBeNull();
  });

  it("matches composer slash commands for lenses and /side", () => {
    expect(
      matchingSlashCommands("/st", 3, [
        "persona",
        "language",
        "analogy",
        "steelman",
        "stakes",
        "diagram",
        "side",
      ]),
    ).toEqual(["steelman", "stakes"]);

    expect(
      matchingSlashCommands("/si", 3, [
        "persona",
        "analogy",
        "side",
      ]),
    ).toEqual(["side"]);

    expect(matchingSlashCommands("explain /st", 11)).toEqual([]);
  });

  it("renders AnnotationPopover Flashcard and Lens menu on general reading track", () => {
    const onSelectLens = vi.fn();
    const onMakeFlashcard = vi.fn();

    render(
      <AnnotationPopover
        anchor={{ x: 200, y: 180 }}
        quote="Eigenvalue decomposition"
        materialKind="general"
        onHighlight={vi.fn()}
        onNote={vi.fn()}
        onCitation={vi.fn()}
        onMakeFlashcard={onMakeFlashcard}
        onSelectLens={onSelectLens}
        onAsk={vi.fn()}
        onDismiss={vi.fn()}
        aiActions={[
          { key: "explain", label: "Explain", title: "Explain", onClick: vi.fn() },
        ]}
      />,
    );

    expect(screen.getByTestId("popover-make-flashcard-btn")).toBeInTheDocument();
    expect(screen.queryByTestId("popover-paper-note-btn")).not.toBeInTheDocument();

    fireEvent.click(screen.getByTestId("popover-lens-trigger"));
    const menuItems = screen.getAllByRole("menuitem");
    expect(menuItems[0]).toHaveAttribute("data-testid", "popover-lens-item-analogy");
    fireEvent.click(menuItems[0]);
    expect(onSelectLens).toHaveBeenCalledWith("analogy");
  });

  it("renders structured plain-text step fallback when Mermaid fails to parse", async () => {
    const broken = "flowchart TD\nA[Input Token] --> B[Self Attention]\nB --> C[Output]";
    expect(extractMermaidSteps(broken)).toEqual([
      "Input Token → Self Attention",
      "Self Attention → Output",
    ]);

    hoisted.mermaidRender.mockRejectedValueOnce(new Error("Syntax error in text"));
    render(<Mermaid chart={broken} />);

    await screen.findByText("Diagram rendering error", {}, { timeout: 2500 });
    const list = screen.getByTestId("mermaid-fallback-steps");
    expect(list).toHaveTextContent("Input Token → Self Attention");
    expect(list).toHaveTextContent("Self Attention → Output");
  });

  it("runs SocraticDrillDrawer 3-stage flow with IME guard and paper opt-in review", async () => {
    hoisted.startSocraticDrill.mockResolvedValueOnce({
      drill_id: "drill-1",
      material_id: "mat-paper",
      track: "paper",
      page_from: 3,
      page_to: 4,
      total_items: 1,
      current_index: 0,
      status: "active",
      items: [
        {
          item_id: "item-1",
          index: 0,
          locator: 3,
          question: "Why does scaling by $\\sqrt{d_k}$ prevent softmax saturation?",
          resolved: false,
          followup_count: 0,
        },
      ],
    });

    hoisted.submitDrillAnswer
      .mockResolvedValueOnce({
        item_id: "item-1",
        verdict: "partial",
        what_is_solid: "Identified dot-product growth",
        misalignment: "Missing variance argument",
        missing_link: "Variance scales linearly with d_k",
        needs_followup: true,
        followup_prompt: "How does dot-product variance scale with dimension d_k?",
        unlocked_next: false,
        routed_destination: "none",
        routed_ref_id: "",
        session: {
          drill_id: "drill-1",
          material_id: "mat-paper",
          track: "paper",
          page_from: 3,
          page_to: 4,
          total_items: 1,
          current_index: 0,
          status: "active",
          items: [
            {
              item_id: "item-1",
              index: 0,
              locator: 3,
              question: "Why does scaling by $\\sqrt{d_k}$ prevent softmax saturation?",
              resolved: false,
              followup_count: 1,
              active_followup_prompt: "How does dot-product variance scale with dimension d_k?",
            },
          ],
        },
      })
      .mockResolvedValueOnce({
        item_id: "item-1",
        verdict: "misconception",
        what_is_solid: "Tried reasoning from gradient norms",
        misalignment: "Confused mean with variance",
        missing_link: "Std dev grows as sqrt(d_k)",
        needs_followup: false,
        followup_prompt: "",
        unlocked_next: true,
        routed_destination: "none",
        routed_ref_id: "",
        session: {
          drill_id: "drill-1",
          material_id: "mat-paper",
          track: "paper",
          page_from: 3,
          page_to: 4,
          total_items: 1,
          current_index: 1,
          status: "completed",
          items: [
            {
              item_id: "item-1",
              index: 0,
              locator: 3,
              question: "Why does scaling by $\\sqrt{d_k}$ prevent softmax saturation?",
              resolved: true,
              followup_count: 1,
              final_verdict: "misconception",
              blindspot_summary: "Variance grows linearly with d_k.",
              evidence_quote: "We suspect that for large values of d_k...",
              routed_destination: "none",
            },
          ],
        },
      });

    hoisted.optInDrillMemory.mockResolvedValueOnce({
      committed_count: 1,
      entry_ids: [42],
    });

    render(
      <SocraticDrillDrawer
        open
        materialId="mat-paper"
        materialTitle="Attention Paper"
        pageFrom={3}
        pageTo={4}
        onClose={vi.fn()}
      />,
    );

    const input = await screen.findByTestId("socratic-drill-answer-input");
    fireEvent.change(input, { target: { value: "Large dot products push softmax into tiny gradients." } });

    // CJK IME keyCode=229 must NOT submit on Ctrl+Enter
    fireEvent.keyDown(input, { key: "Enter", ctrlKey: true, keyCode: 229 });
    expect(hoisted.submitDrillAnswer).not.toHaveBeenCalled();

    fireEvent.click(screen.getByTestId("socratic-drill-submit-btn"));
    await screen.findByTestId("socratic-drill-followup");
    expect(screen.getByText(/How does dot-product variance scale/)).toBeInTheDocument();

    fireEvent.change(screen.getByTestId("socratic-drill-answer-input"), {
      target: { value: "Mean grows with d_k." },
    });
    fireEvent.click(screen.getByTestId("socratic-drill-submit-btn"));

    await screen.findByTestId("socratic-drill-summary");
    const optInCheckbox = screen.getByTestId("socratic-drill-optin-item-1") as HTMLInputElement;
    expect(optInCheckbox.checked).toBe(false);
    fireEvent.click(optInCheckbox);
    fireEvent.click(screen.getByTestId("socratic-drill-optin-submit"));

    await waitFor(() => {
      expect(hoisted.optInDrillMemory).toHaveBeenCalledWith(
        "drill-1",
        { item_ids: ["item-1"] },
        undefined,
      );
    });
  });

  it("renders Project Sprint segmented toggle in GoalStep and Stop-Line verify flow in StudyOutline", async () => {
    const onPathKind = vi.fn();
    const onSprintDeliverable = vi.fn();
    const { rerender } = render(
      <GoalStep
        goal="Build a tiny KV store"
        emoji="🧭"
        pathKind="curriculum"
        sprintDeliverable=""
        onGoal={vi.fn()}
        onEmoji={vi.fn()}
        onPathKind={onPathKind}
        onSprintDeliverable={onSprintDeliverable}
      />,
    );

    expect(screen.queryByTestId("wizard-sprint-deliverable-input")).not.toBeInTheDocument();
    fireEvent.click(screen.getByTestId("wizard-path-kind-project_sprint"));
    expect(onPathKind).toHaveBeenCalledWith("project_sprint");

    rerender(
      <GoalStep
        goal="Build a tiny KV store"
        emoji="🧭"
        pathKind="project_sprint"
        sprintDeliverable=""
        onGoal={vi.fn()}
        onEmoji={vi.fn()}
        onPathKind={onPathKind}
        onSprintDeliverable={onSprintDeliverable}
      />,
    );
    expect(screen.getByTestId("wizard-sprint-deliverable-input")).toBeInTheDocument();

    const topic: MasteryTopic = {
      path_id: "path-1",
      name: "KV Sprint",
      metadata: {
        path_id: "path-1",
        goal: "Build WAL",
        description: "",
        emoji: "🧭",
        path_kind: "project_sprint",
        sprint_deliverable: "WAL engine",
        map_seed: 1,
        status: "active",
        created_at: 1,
        updated_at: 1,
      },
      sources: [],
      path_revision: 1,
      next: {
        action: "learn",
        knowledge_point_id: "kp-1",
        knowledge_point_name: "Write-ahead log",
        knowledge_point_type: "procedure",
        status: "learning",
        gate: "open",
        mastery: 0.4,
        threshold: 0.8,
        reason: "",
        forgetting_risk: 0.1,
        pending_prompt: "",
        session_id: "",
      },
      map: {
        name: "KV Sprint",
        counts: { mastered: 0, learning: 1, new: 0, total: 1 },
        due_reviews: 0,
        complete: false,
        modules: [
          {
            id: "mod-1",
            name: "Durability",
            objective: "Implement crash-safe append log",
            order: 1,
            mastered: 0,
            total: 1,
            stop_line: {
              summary: "Crash recovery works",
              criteria: [
                { criterion_id: "c1", text: "WAL replays clean entries", checked: false },
              ],
              anti_rabbit_hole_note: "Skip lock-free B-trees for now.",
              verification_prompt: "Explain why fsync ordering matters.",
              verification_mode: "open_check",
              status: "in_progress",
              verified_at: null,
            },
            knowledge_points: [
              {
                id: "kp-1",
                name: "Write-ahead log",
                type: "procedure",
                prerequisite_ids: [],
                topic_source_ids: [],
                status: "learning",
                mastery: 0.4,
                mastery_source: "system",
                override_note: "",
              },
            ],
          },
        ],
      },
      reviews: [],
      learner_profile: null,
      session_count: 1,
      updated_at: 1,
    };

    hoisted.toggleStopLineCriterion.mockResolvedValueOnce({
      summary: "Crash recovery works",
      criteria: [{ criterion_id: "c1", text: "WAL replays clean entries", checked: true }],
      anti_rabbit_hole_note: "Skip lock-free B-trees for now.",
      verification_prompt: "Explain why fsync ordering matters.",
      verification_mode: "open_check",
      status: "self_checked",
      verified_at: null,
    });
    hoisted.verifyModuleStopLine.mockResolvedValueOnce({
      module_id: "mod-1",
      passed: true,
      feedback: "Clear explanation of fsync durability.",
      missing_criterion: "",
      suggest_advance: true,
      stop_line: {
        summary: "Crash recovery works",
        criteria: [{ criterion_id: "c1", text: "WAL replays clean entries", checked: true }],
        anti_rabbit_hole_note: "Skip lock-free B-trees for now.",
        verification_prompt: "Explain why fsync ordering matters.",
        verification_mode: "open_check",
        status: "verified",
        verified_at: 123,
      },
    });

    const onTopicRefresh = vi.fn();
    render(
      <StudyOutline
        topic={topic}
        bookId="path-1"
        currentPointId="kp-1"
        collapsed={false}
        onToggleCollapsed={vi.fn()}
        onTopicRefresh={onTopicRefresh}
      />,
    );

    expect(screen.getByText("Skip lock-free B-trees for now.")).toBeInTheDocument();
    const checkbox = screen.getByRole("checkbox", { name: "WAL replays clean entries" });
    fireEvent.click(checkbox);
    await waitFor(() => {
      expect(hoisted.toggleStopLineCriterion).toHaveBeenCalledWith("path-1", "mod-1", {
        criterion_id: "c1",
        checked: true,
      });
    });

    fireEvent.click(screen.getByTestId("stop-line-verify-btn-mod-1"));
    const verifyInput = await screen.findByTestId("stop-line-verify-input");
    fireEvent.change(verifyInput, {
      target: { value: "Flush WAL before overwriting page data." },
    });
    fireEvent.click(screen.getByTestId("stop-line-verify-submit"));

    await waitFor(() => {
      expect(hoisted.verifyModuleStopLine).toHaveBeenCalledWith("path-1", "mod-1", {
        answer_text: "Flush WAL before overwriting page data.",
        language: "en",
      });
    });
    expect(onTopicRefresh).toHaveBeenCalled();
  });

  it("renders TrustPostureRibbon without pills and hides verification_conflict", () => {
    const { rerender, container } = render(
      <TrustPostureRibbon
        posture={{
          posture: "grounded",
          locator_count: 2,
          epistemic_fallback_triggered: false,
          consistency_status: "ok",
        }}
      />,
    );
    expect(screen.getByTestId("trust-posture-ribbon")).toHaveTextContent(
      "Grounded in 2 source locator(s)",
    );

    rerender(
      <TrustPostureRibbon
        posture={{
          posture: "exploration",
          evidence_basis: "stage:feynman_invite",
          locator_count: 1,
          epistemic_fallback_triggered: false,
          consistency_status: "unchecked",
        }}
      />,
    );
    expect(screen.getByTestId("trust-posture-ribbon")).toHaveAttribute("data-posture", "grounded");
    expect(screen.getByTestId("trust-posture-ribbon")).toHaveTextContent(
      "Grounded in 1 source locator(s)",
    );

    rerender(
      <TrustPostureRibbon
        posture={{
          posture: "verification_conflict",
          locator_count: 1,
          epistemic_fallback_triggered: false,
          consistency_status: "mismatch",
        }}
      />,
    );
    expect(container.firstChild).toBeNull();
  });

  it("detects destructive shell/SQL commands while ignoring safe snippets", () => {
    expect(detectRiskyCommand("bash", "rm -rf /var/tmp/build")?.pattern).toBe("rm -rf");
    expect(detectRiskyCommand("bash", "sudo apt update")?.pattern).toBe("sudo");
    expect(detectRiskyCommand("sh", "iptables -F")?.pattern).toBe("iptables/ufw");
    expect(detectRiskyCommand("bash", "ufw allow 22")?.pattern).toBe("iptables/ufw");
    expect(detectRiskyCommand("bash", "echo pseudo-code")).toBeNull();
    expect(detectRiskyCommand("sql", "DROP TABLE students;")?.pattern).toBe("DROP");
    expect(detectRiskyCommand("sql", "DELETE FROM submissions;")?.pattern).toBe("DELETE without WHERE");
    expect(detectRiskyCommand("sql", "SELECT * FROM students WHERE id = 1;")).toBeNull();
    expect(detectRiskyCommand("python", "os.system('rm -rf /')")).toBeNull();
  });

  it("converts captured Pocket Scratchpad data URLs into File objects", () => {
    const valid = scratchpadShotToFile({
      name: "derivation.png",
      dataUrl: "data:image/png;base64,iVBORw0KGgo=",
    });
    expect(valid).toBeInstanceOf(File);
    expect(valid?.name).toBe("derivation.png");
    expect(valid?.type).toBe("image/png");

    expect(
      scratchpadShotToFile({ name: "bad.png", dataUrl: "https://example.com/x.png" }),
    ).toBeNull();
  });
});
