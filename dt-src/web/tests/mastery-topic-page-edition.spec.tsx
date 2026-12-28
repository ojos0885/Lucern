import React from "react";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import MasteryTopicPage from "@/app/(workspace)/learning/mastery/[pathId]/page";
import {
  readTextbookEditionPreference,
  writeTextbookEditionPreference,
} from "@/features/pedagogy/model/edition-preference";
import type {
  AtlasEditionOutlineResponse,
  AtlasEditionSummary,
  AtlasSubjectOutlineResponse,
} from "@/features/pedagogy/transport/stem-atlas-api";
import type { MasteryTopic } from "@/lib/learning-api";
import { updateRecoveryPrincipal } from "@/lib/recovery-principal";
import { rememberWorkspaceId } from "@/lib/workspace-scope";

const mocks = vi.hoisted(() => ({
  pathId: "stem_h_math_1",
  search: "",
  push: vi.fn(),
  replace: vi.fn(),
  fetchMasteryTopic: vi.fn(),
  fetchMasteryTopicSessions: vi.fn(),
  fetchMasteryReviewStrategies: vi.fn(),
  fetchTopicKnowledgeMap: vi.fn(),
  fetchStemSubjectOutline: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useParams: () => ({ pathId: mocks.pathId }),
  useRouter: () => ({ push: mocks.push, replace: mocks.replace }),
  useSearchParams: () => new URLSearchParams(mocks.search),
  usePathname: () => `/learning/mastery/${mocks.pathId}`,
}));

vi.mock("next/dynamic", () => ({
  default: (loader: () => Promise<unknown>) => {
    const LazyStub = (props: Record<string, unknown>) => {
      const [Comp, setComp] = React.useState<React.ComponentType<
        Record<string, unknown>
      > | null>(null);
      React.useEffect(() => {
        let alive = true;
        void loader().then((mod) => {
          if (!alive) return;
          const resolved =
            typeof mod === "function"
              ? (mod as React.ComponentType<Record<string, unknown>>)
              : ((mod as { default?: React.ComponentType<Record<string, unknown>> })
                  ?.default ?? null);
          setComp(() => resolved);
        });
        return () => {
          alive = false;
        };
      }, []);
      return Comp ? <Comp {...props} /> : null;
    };
    return LazyStub;
  },
}));

const stableT = (key: string, opts?: Record<string, unknown>) => {
  const base =
    typeof opts?.defaultValue === "string" ? opts.defaultValue : key;
  if (!opts) return base;
  return base.replace(/\{\{(\w+)\}\}/g, (_, k: string) =>
    opts[k] !== undefined ? String(opts[k]) : `{{${k}}}`,
  );
};
const stableI18n = { language: "zh" };

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: stableT,
    i18n: stableI18n,
  }),
}));

vi.mock("@/components/layout/PageChrome", () => ({
  PageBarSlot: ({ children }: { children?: React.ReactNode }) => (
    <div>{children}</div>
  ),
}));

vi.mock("@/components/layout/instance-crumbs", () => ({
  MasteryPathCrumb: () => null,
}));

vi.mock("@/hooks/useMasteryPathActivity", () => ({
  useMasteryPathActivity: () => ({
    revision: 0,
    signal: null,
    refresh: vi.fn(),
  }),
}));

vi.mock("@/lib/learning-api", () => ({
  deleteProgress: vi.fn(),
  fetchMasteryTopic: (...args: unknown[]) => mocks.fetchMasteryTopic(...args),
  fetchMasteryTopicSessions: (...args: unknown[]) =>
    mocks.fetchMasteryTopicSessions(...args),
  fetchLearningBoard: vi.fn().mockResolvedValue({ modules: [] }),
  fetchMasteryReviewStrategies: (...args: unknown[]) =>
    mocks.fetchMasteryReviewStrategies(...args),
  redoProgress: vi.fn(),
  renameProgress: vi.fn(),
  setMasteryObjectiveOverride: vi.fn(),
  updateMasteryLearnerProfile: vi.fn(),
  updateMasteryReviewSettings: vi.fn(),
  bindMasteryReviewStrategy: vi.fn(),
  createMasteryReviewStrategy: vi.fn(),
  deleteMasteryReviewStrategy: vi.fn(),
  duplicateMasteryReviewStrategy: vi.fn(),
  updateMasteryReviewStrategy: vi.fn(),
}));

vi.mock("@/features/pedagogy/transport/knowledge-map-api", () => ({
  fetchTopicKnowledgeMap: (...args: unknown[]) =>
    mocks.fetchTopicKnowledgeMap(...args),
  fetchWeeklyPacingPlanV2: vi.fn().mockResolvedValue(null),
}));

vi.mock("@/features/pedagogy/transport/stem-atlas-api", () => ({
  fetchStemSubjectOutline: (...args: unknown[]) =>
    mocks.fetchStemSubjectOutline(...args),
}));

vi.mock("@/features/pedagogy/components/ThreeColPrerequisiteTree", () => ({
  ThreeColPrerequisiteTree: (props: { heatmapEnabled?: boolean; heatmapTrack?: string }) => (
    <div data-testid="mock-prereq-tree" data-overlay={props.heatmapEnabled ? props.heatmapTrack : "off"}>Tree</div>
  ),
}));

vi.mock("@/components/space/learning/ModuleOutline", () => ({
  ModuleOutline: () => <div data-testid="mock-module-outline">ModuleOutline</div>,
}));

vi.mock("@/components/space/learning/ReviewTrail", () => ({
  ReviewTrail: () => <div data-testid="mock-review-trail" />,
}));

vi.mock("@/components/space/learning/SessionCamp", () => ({
  SessionCamp: () => <div data-testid="mock-session-camp" />,
}));

vi.mock("@/components/space/learning/FastTrackPlacementModal", () => ({
  FastTrackPlacementModal: () => null,
}));

vi.mock("@/components/space/learning/EditTopicRouteDialog", () => ({
  EditTopicRouteDialog: () => null,
}));

vi.mock("@/components/space/learning/LearnerProfileCard", () => ({
  LearnerProfileCard: () => null,
}));

vi.mock("@/components/learning/practice/WorkedExampleLadderCard", () => ({
  WorkedExampleLadderCard: () => null,
}));

const EDITIONS: AtlasEditionSummary[] = [
  {
    subject_id: "h_math",
    edition_id: "pep_a_2019",
    edition_name_zh: "人教A版（2019）",
    edition_name_en: "PEP Edition A (2019)",
    publisher_zh: "人民教育出版社",
    is_default: true,
    aliases: ["人教A版"],
    volume_count: 5,
    chapter_count: 18,
    section_count: 72,
    sub_kc_count: 454,
  },
  {
    subject_id: "h_math",
    edition_id: "bnu_2019",
    edition_name_zh: "北师大版（2019）",
    edition_name_en: "BNU Edition (2019)",
    publisher_zh: "北京师范大学出版社",
    is_default: false,
    aliases: ["北师大版"],
    volume_count: 4,
    chapter_count: 20,
    section_count: 70,
    sub_kc_count: 454,
  },
];

function makeEditionOutline(editionId: string): AtlasEditionOutlineResponse {
  return {
    schema_version: "lucern.edition_view.v1",
    subject_id: "h_math",
    edition_id: editionId,
    edition_name_zh:
      editionId === "bnu_2019" ? "北师大版（2019）" : "人教A版（2019）",
    edition_name_en: editionId,
    publisher_zh:
      editionId === "bnu_2019" ? "北京师范大学出版社" : "人民教育出版社",
    is_default: editionId === "pep_a_2019",
    total_sub_kcs: 1,
    completed_sub_kcs: 0,
    progress_pct: 0,
    state_summary: { verified: 0, learning: 0, review_due: 0, unseen: 1 },
    next_sub_kc_id: "h_math.u01.t01.s1",
    volumes: [
      {
        volume_id: "compulsory_1",
        title_zh: editionId === "bnu_2019" ? "必修第一册（北师大）" : "必修第一册（人教A）",
        total_sub_kcs: 1,
        completed_sub_kcs: 0,
        progress_pct: 0,
        chapters: [
          {
            chapter_id: "ch01",
            title_zh: editionId === "bnu_2019" ? "北师大第一章" : "人教A第一章",
            total_sub_kcs: 1,
            completed_sub_kcs: 0,
            progress_pct: 0,
            sections: [
              {
                section_id: "s01",
                title_zh: "1.1 集合",
                topic_ids: ["h_math.u01.t01"],
                sub_kc_ids: ["h_math.u01.t01.s1"],
                total_sub_kcs: 1,
                completed_sub_kcs: 0,
                progress_pct: 0,
                sub_kcs: [
                  {
                    sub_kc_id: "h_math.u01.t01.s1",
                    name_zh: "集合元素的三性",
                    kp_type: "concept",
                    tier: "A",
                    est_minutes: 6,
                    mastery_tier: "unseen",
                    raw_state: "unseen",
                    ui_state: "unseen",
                  },
                ],
              },
            ],
          },
        ],
      },
    ],
  };
}

function makeOutlineResponse(editionId: string): AtlasSubjectOutlineResponse {
  const resolved = editionId === "default" ? "pep_a_2019" : editionId;
  return {
    subject_id: "h_math",
    name_zh: "高中数学",
    name_en: "High School Math",
    grade_band: "high_school",
    discipline_family: "math",
    schema_version: "stem_atlas_v2",
    curriculum_spine_zh: "新课标",
    total_units: 14,
    total_topics: 72,
    total_sub_kcs: 454,
    total_hours: 120,
    units: [],
    default_edition_id: "pep_a_2019",
    editions: EDITIONS,
    active_edition: makeEditionOutline(resolved),
  };
}

function makeTopic(): MasteryTopic {
  return {
    path_id: "stem_h_math_1",
    name: "高中数学",
    content_workspace_id: "ws_h_math",
    content_workspace_name: "高中数学",
    atlas_subject_id: "h_math",
    grade_band: "high_school",
    placement_completed: true,
    placement_exempted_count: 0,
    weak_prereq_count: 0,
    metadata: {
      path_id: "stem_h_math_1",
      goal: "高中数学",
      description: "",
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
      knowledge_point_id: "h_math.u01.t01.s1",
      knowledge_point_name: "集合元素的三性",
      knowledge_point_type: "concept",
      status: "new",
      gate: "concept",
      mastery: 0,
      threshold: 0.85,
      reason: "Next objective",
      forgetting_risk: 0,
      pending_prompt: "",
      session_id: "",
    },
    map: {
      name: "高中数学",
      counts: { total: 454, mastered: 0, learning: 0, new: 454 },
      due_reviews: 0,
      complete: false,
      modules: [
        {
          id: "u01",
          name: "集合",
          objective: "集合基础",
          order: 1,
          knowledge_points: [
            {
              id: "h_math.u01.t01.s1",
              name: "集合元素的三性",
              type: "concept",
              prerequisite_ids: [],
              topic_source_ids: [],
              status: "new",
              mastery: 0,
              mastery_source: "",
              override_note: "",
            },
          ],
          total: 1,
          mastered: 0,
        },
      ],
    },
    reviews: [],
    learner_profile: null,
    session_count: 0,
    updated_at: 1,
  };
}

beforeEach(() => {
  mocks.pathId = "stem_h_math_1";
  mocks.search = "";
  mocks.push.mockReset();
  mocks.replace.mockReset();
  mocks.fetchMasteryTopic.mockReset().mockResolvedValue(makeTopic());
  mocks.fetchMasteryTopicSessions.mockReset().mockResolvedValue([]);
  mocks.fetchMasteryReviewStrategies
    .mockReset()
    .mockResolvedValue({ strategies: [] });
  mocks.fetchTopicKnowledgeMap.mockReset().mockResolvedValue({
    path_id: "stem_h_math_1",
    source_kind: "stem_atlas_v2",
    subject_id: "h_math",
    title_zh: "高中数学",
    overall_mastery_pct: 0,
    state_summary: { verified: 0, learning: 0, review_due: 0, unseen: 454 },
    current_focus: null,
    units: [
      {
        unit_id: "u01",
        order: 1,
        layer: 0,
        column_hint: 0,
        name_zh: "集合",
        core_literacy_goals_zh: [],
        mandatory_experiments: [],
        prereq_units: [],
        successor_units: [],
        segment_counts: { verified: 0, learning: 0, review_due: 0, unseen: 1 },
        topics: [],
      },
    ],
    star_map_edges: [],
    cross_subject_bridges: [],
  });
  mocks.fetchStemSubjectOutline
    .mockReset()
    .mockImplementation((_sid: string, opts?: { editionId?: string }) =>
      Promise.resolve(makeOutlineResponse(opts?.editionId || "default")),
    );
  window.localStorage.clear();
  window.sessionStorage.clear();
  rememberWorkspaceId("ws_h_math");
  updateRecoveryPrincipal(null);
});

afterEach(() => {
  cleanup();
});

describe("MasteryTopicPage textbook edition integration & race hardening", () => {
  it("exposes the active calculus track, manual and drills without opening the tools menu", async () => {
    mocks.fetchMasteryTopic.mockResolvedValue({
      ...makeTopic(), atlas_subject_id: "u_calc", content_workspace_id: "calc-ws",
    });
    render(<MasteryTopicPage />);
    const sheet = await screen.findByTestId("calculus-cheatsheet");
    expect(sheet).toBeVisible();
    const link = screen.getByTestId("calculus-drill");
    expect(link.getAttribute("href")).toContain("tab=calc300");
    expect(link.getAttribute("href")).toContain("dt_workspace=calc-ws");
    expect(link.getAttribute("href")).toContain("track=M1");
    const tree = await screen.findByTestId("mock-prereq-tree");
    expect(tree).toHaveAttribute("data-overlay", "off");
    fireEvent.click(screen.getByTestId("calculus-track-M3"));
    expect(tree).toHaveAttribute("data-overlay", "M3");
    expect(link.getAttribute("href")).toContain("track=M3");
    fireEvent.click(screen.getByTestId("calculus-heatmap"));
    expect(tree).toHaveAttribute("data-overlay", "off");
    expect(link.getAttribute("href")).toContain("track=M3");
    const selector = await screen.findByTestId("calculus-edition");
    fireEvent.change(selector, { target: { value: "bnu_2019" } });
    await waitFor(() => expect(selector).toHaveValue("bnu_2019"));
    expect(screen.getByTestId("calculus-edition")).toBe(selector);
    expect(screen.queryByTestId("mastery-edition-switcher")).not.toBeInTheDocument();
    expect(link.getAttribute("href")).toContain("track=M3");
  });

  it("keeps graduate calculus controls off unrelated subjects", async () => {
    render(<MasteryTopicPage />);
    await screen.findByTestId("mastery-more-tools-btn");
    expect(screen.queryByTestId("calculus-drill")).toBeNull();
  });

  it("restores saved textbook edition after cold-boot principal hydration and isolates family profile switches", async () => {
    // Pre-seed learner-a's saved edition in ws_h_math, then simulate cold boot (principal === null)
    updateRecoveryPrincipal({
      enabled: true,
      authenticated: true,
      user_id: "learner-a",
    });
    writeTextbookEditionPreference({
      pathId: "stem_h_math_1",
      subjectId: "h_math",
      editionId: "bnu_2019",
    });
    updateRecoveryPrincipal(null);

    render(<MasteryTopicPage />);

    // Open More Tools menu to inspect textbook edition switcher while on default Knowledge Map tab
    await waitFor(() => {
      expect(screen.getByTestId("mastery-more-tools-btn")).toBeInTheDocument();
    });
    fireEvent.click(screen.getByTestId("mastery-more-tools-btn"));

    // Topic finishes BEFORE auth status resolves -> initially fetches default (pep_a_2019)
    await waitFor(() => {
      expect(
        screen.getByTestId("mastery-edition-switcher"),
      ).toHaveValue("pep_a_2019");
    });

    // Now /api/auth/status resolves for learner-a -> saved bnu_2019 must restore automatically!
    act(() => {
      updateRecoveryPrincipal({
        enabled: true,
        authenticated: true,
        user_id: "learner-a",
      });
    });

    await waitFor(() => {
      expect(
        screen.getByTestId("mastery-edition-switcher"),
      ).toHaveValue("bnu_2019");
    });

    // Switching family profile to learner-b (who has no saved edition) must revert to default cleanly
    act(() => {
      updateRecoveryPrincipal({
        enabled: true,
        authenticated: true,
        user_id: "learner-b",
      });
    });

    await waitFor(() => {
      expect(
        screen.getByTestId("mastery-edition-switcher"),
      ).toHaveValue("pep_a_2019");
    });
  });

  it("handles ?edition=default without breaking select/pills and supports ?edition=bnu_2019 persistence + open button", async () => {
    updateRecoveryPrincipal({
      enabled: false,
      authenticated: true,
      user_id: "local-user",
    });
    mocks.search = "edition=default";

    render(<MasteryTopicPage />);

    // ?edition=default must resolve to concrete pep_a_2019 and highlight the pill
    await waitFor(() => {
      expect(
        screen.getByTestId("mastery-edition-switcher"),
      ).toHaveValue("pep_a_2019");
    });
    await waitFor(() => {
      expect(screen.getByTestId("edition-pill-pep_a_2019")).toHaveAttribute(
        "aria-pressed",
        "true",
      );
    });

    const toolbar = screen.getByTestId("mastery-edition-switcher").closest('[role="group"]');
    expect(toolbar).toContainElement(screen.getByTestId("mastery-outline-mode-outline"));

    cleanup();

    // Now test ?edition=bnu_2019 deep link -> opens Textbook outline & persists into target workspace
    mocks.search = "edition=bnu_2019";
    render(<MasteryTopicPage />);
    await waitFor(() => {
      expect(screen.getByTestId("edition-pill-bnu_2019")).toHaveAttribute(
        "aria-pressed",
        "true",
      );
    });
    expect(
      readTextbookEditionPreference({
        pathId: "stem_h_math_1",
        subjectId: "h_math",
      }),
    ).toBe("bnu_2019");

    // Switching back to Knowledge Map and opening More Tools -> clicking mastery-edition-open-btn re-opens Textbook view directly
    fireEvent.click(screen.getByTestId("path-tab-map"));
    expect(screen.getByTestId("mock-prereq-tree")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("mastery-more-tools-btn"));
    fireEvent.click(screen.getByTestId("mastery-edition-open-btn"));
    await waitFor(() => {
      expect(
        screen.getByTestId("textbook-edition-outline-panel"),
      ).toBeInTheDocument();
    });
  });

  it("does not deadlock loading spinner on A -> B (in-flight) -> A and shows recoverable toolbar retry on initial 503", async () => {
    updateRecoveryPrincipal({
      enabled: false,
      authenticated: true,
      user_id: "local-user",
    });

    // 1. Initial 503 failure must surface recoverable toolbar retry button
    let failInitial = true;
    const pendingBnu: {
      resolve?: (res: AtlasSubjectOutlineResponse) => void;
    } = {};
    mocks.fetchStemSubjectOutline.mockImplementation(
      (_sid: string, opts?: { editionId?: string; includeUnits?: boolean }) => {
        expect(opts?.includeUnits).toBe(false);
        if (failInitial) {
          failInitial = false;
          return Promise.reject(
            Object.assign(new Error("Service unavailable"), { status: 503 }),
          );
        }
        if (opts?.editionId === "bnu_2019") {
          return new Promise<AtlasSubjectOutlineResponse>((resolve) => {
            pendingBnu.resolve = resolve;
          });
        }
        return Promise.resolve(makeOutlineResponse(opts?.editionId || "default"));
      },
    );

    render(<MasteryTopicPage />);

    await waitFor(() => {
      expect(
        screen.getByTestId("mastery-edition-toolbar-retry"),
      ).toBeInTheDocument();
    });

    // Clicking retry recovers and shows the switcher inside More Tools
    fireEvent.click(screen.getByTestId("mastery-edition-toolbar-retry"));
    await waitFor(() => {
      expect(screen.queryByTestId("mastery-edition-toolbar-retry")).toBeNull();
    });
    fireEvent.click(screen.getByTestId("mastery-more-tools-btn"));
    await waitFor(() => {
      expect(
        screen.getByTestId("mastery-edition-switcher"),
      ).toHaveValue("pep_a_2019");
    });

    // Open Textbook outline
    fireEvent.click(screen.getByTestId("mastery-edition-open-btn"));
    await waitFor(() => {
      expect(screen.getByTestId("edition-chapter-ch01")).toHaveTextContent(
        "人教A第一章",
      );
    });

    // 2. Click BNU (in-flight -> loading), then immediately click back to PEP-A (cache hit!)
    fireEvent.click(screen.getByTestId("edition-pill-bnu_2019"));
    await waitFor(() => {
      expect(screen.getByTestId("edition-outline-loading")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByTestId("edition-pill-pep_a_2019"));

    // Spinner MUST clear cleanly instead of deadlocking forever
    await waitFor(() => {
      expect(screen.queryByTestId("edition-outline-loading")).toBeNull();
    });
    expect(screen.getByTestId("edition-chapter-ch01")).toHaveTextContent(
      "人教A第一章",
    );
  });
});
