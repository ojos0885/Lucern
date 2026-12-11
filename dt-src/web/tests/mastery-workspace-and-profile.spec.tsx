import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { LearnerProfileCard } from "@/components/space/learning/LearnerProfileCard";
import { SessionCamp } from "@/components/space/learning/SessionCamp";
import { TopicMapCard } from "@/components/space/learning/TopicMapCard";
import { StemAtlasCatalogPanel } from "@/features/pedagogy/components/StemAtlasCatalogPanel";
import type { MasteryTopic } from "@/lib/learning-api";
import * as workspaceScope from "@/lib/workspace-scope";
import { rememberWorkspaceId } from "@/lib/workspace-scope";

const mocks = vi.hoisted(() => ({
  push: vi.fn(),
  commitStemPlacement: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mocks.push, replace: vi.fn() }),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) => {
      const base =
        typeof opts?.defaultValue === "string" ? opts.defaultValue : key;
      if (!opts) return base;
      return base.replace(/\{\{(\w+)\}\}/g, (_, k: string) =>
        opts[k] !== undefined ? String(opts[k]) : `{{${k}}}`,
      );
    },
    i18n: { language: "zh" },
  }),
}));

vi.mock("@/features/pedagogy/transport/stem-atlas-api", () => ({
  commitStemPlacement: (...args: unknown[]) =>
    mocks.commitStemPlacement(...args),
}));

vi.mock("@/features/pedagogy/components/AdaptivePlacementDialog", () => ({
  AdaptivePlacementDialog: ({
    open,
    onApplied,
    onClose,
  }: {
    open: boolean;
    onApplied: (s: {
      path_id: string;
      content_workspace_id?: string;
    }) => void;
    onClose: () => void;
  }) =>
    open ? (
      <div role="dialog">
        <button
          type="button"
          onClick={() => {
            onApplied({
              path_id: "stem_j_math_1",
              content_workspace_id: "ws_subj_j_math",
            });
            onClose();
          }}
        >
          Finish Placement
        </button>
      </div>
    ) : null,
}));

function makeTopic(overrides: Partial<MasteryTopic> = {}): MasteryTopic {
  return {
    path_id: "stem_j_math_1",
    name: "初中数学",
    content_workspace_id: "ws_subj_j_math",
    content_workspace_name: "初中数学",
    atlas_subject_id: "j_math",
    grade_band: "junior_high",
    placement_completed: true,
    placement_exempted_count: 2,
    weak_prereq_count: 1,
    metadata: {
      path_id: "stem_j_math_1",
      goal: "打牢代数与几何",
      description: "Junior High Math",
      emoji: "📐",
      map_seed: 1,
      status: "active",
      created_at: 1,
      updated_at: 1,
    },
    sources: [],
    path_revision: 1,
    next: {
      action: "teach",
      knowledge_point_id: "kp1",
      knowledge_point_name: "有理数",
      knowledge_point_type: "concept",
      status: "new",
      gate: "concept",
      mastery: 0,
      threshold: 0.7,
      reason: "Next objective",
      forgetting_risk: 0,
      pending_prompt: "",
      session_id: "",
    },
    map: {
      name: "初中数学",
      counts: { total: 10, mastered: 2, learning: 1, new: 7 },
      due_reviews: 0,
      complete: false,
      modules: [
        {
          id: "M1",
          name: "代数基础",
          objective: "掌握基础运算",
          order: 1,
          knowledge_points: [],
          total: 10,
          mastered: 2,
        },
      ],
    },
    reviews: [],
    learner_profile: null,
    session_count: 1,
    updated_at: 1,
    ...overrides,
  };
}

beforeEach(() => {
  mocks.push.mockReset();
  mocks.commitStemPlacement.mockReset();
  rememberWorkspaceId("ws_unrelated_global");
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("Fix 8: dedicated subject workspace routing", () => {
  it("routes zero-base fast start and placement completion to content_workspace_id", async () => {
    const selectSpy = vi
      .spyOn(workspaceScope, "selectWorkspace")
      .mockResolvedValue(undefined);
    mocks.commitStemPlacement.mockResolvedValue({
      path_id: "stem_u_calc_abc",
      content_workspace_id: "ws_subj_u_calc",
      placement_completed: true,
      exempted_count: 0,
      m0_prereqs: [],
    });

    render(<StemAtlasCatalogPanel />);
    fireEvent.click(screen.getByTestId("stem-subject-faststart-u_calc"));

    await waitFor(() =>
      expect(selectSpy).toHaveBeenCalledWith(
        "ws_subj_u_calc",
        "/learning/mastery/stem_u_calc_abc",
      ),
    );
  });

  it("threads topic.content_workspace_id through TopicMapCard and SessionCamp", () => {
    const topic = makeTopic();
    render(
      <>
        <TopicMapCard topic={topic} />
        <SessionCamp
          pathId="stem_j_math_1"
          workspaceId="ws_subj_j_math"
          sessions={[
            {
              session_id: "sess_123",
              title: "初中数学 · 有理数",
              created_at: 100.5,
              updated_at: 200.5,
              status: "idle",
              active_turn_id: "",
              message_count: 2,
              last_message: "Hi",
              pinned: false,
              archived: false,
              has_pending_question: false,
            },
          ]}
          loading={false}
          zh={true}
        />
      </>,
    );

    const cardLink = screen.getByRole("link", { name: /初中数学/ });
    expect(cardLink).toHaveAttribute(
      "href",
      "/learning/mastery/stem_j_math_1?dt_workspace=ws_subj_j_math",
    );

    fireEvent.click(screen.getByText("初中数学 · 有理数"));
    expect(mocks.push).toHaveBeenCalledWith(
      "/learning/mastery/stem_j_math_1/sessions/sess_123?dt_workspace=ws_subj_j_math",
    );
  });
});

describe("Fix 9A: LearnerProfileCard grade band & persisted preferences", () => {
  it("displays grade-band pace from topic instead of global research_pro and removes dead intake placeholder", () => {
    render(
      <LearnerProfileCard
        profile={null}
        atlasSubjectId="j_math"
        gradeBand="junior_high"
        placementCompleted={true}
        placementExemptedCount={3}
        weakPrereqCount={2}
      />,
    );

    expect(screen.getByTestId("learner-profile-band-badge")).toHaveTextContent(
      "初中夯实",
    );
    expect(screen.queryByText(/硕博与科研专业|researchPro/)).not.toBeInTheDocument();
    expect(
      screen.queryByText(/has not asked about you yet|导师还没问过你的情况/),
    ).not.toBeInTheDocument();
    expect(screen.getByText("已完成摸底")).toBeInTheDocument();
    expect(screen.getByText("免修 3 项")).toBeInTheDocument();
    expect(screen.getByText("前置待补 2 项")).toBeInTheDocument();
  });

  it("persists goal and explanation preference clicks via onSaveProfile", async () => {
    const onSaveProfile = vi.fn().mockResolvedValue(undefined);
    render(
      <LearnerProfileCard
        profile={null}
        atlasSubjectId="u_calc"
        gradeBand="university"
        placementCompleted={false}
        onSaveProfile={onSaveProfile}
        onOpenPlacement={vi.fn()}
      />,
    );

    expect(screen.getByTestId("learner-profile-band-badge")).toHaveTextContent(
      "大学精研",
    );
    fireEvent.click(screen.getByTestId("profile-goal-exam_sprint"));
    await waitFor(() =>
      expect(onSaveProfile).toHaveBeenCalledWith({
        prior_knowledge: "考前提分",
      }),
    );

    fireEvent.click(screen.getByTestId("profile-style-intuitive"));
    await waitFor(() =>
      expect(onSaveProfile).toHaveBeenCalledWith({
        preferences: "直觉生活举例",
      }),
    );
  });
});
