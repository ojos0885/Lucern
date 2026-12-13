import React from "react";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  readTextbookEditionPreference,
  sanitizeEditionSlug,
  writeTextbookEditionPreference,
} from "@/features/pedagogy/model/edition-preference";
import { TextbookEditionOutlinePanel } from "@/features/pedagogy/components/TextbookEditionOutlinePanel";
import { StemAtlasCatalogPanel } from "@/features/pedagogy/components/StemAtlasCatalogPanel";
import type {
  AtlasEditionOutlineResponse,
  AtlasEditionSummary,
  AtlasSubjectOutlineResponse,
} from "@/features/pedagogy/transport/stem-atlas-api";
import * as workspaceScope from "@/lib/workspace-scope";
import { rememberWorkspaceId } from "@/lib/workspace-scope";
import { updateRecoveryPrincipal } from "@/lib/recovery-principal";

const mocks = vi.hoisted(() => ({
  push: vi.fn(),
  fetchStemSubjectOutline: vi.fn(),
  commitStemPlacement: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  usePathname: () => "/learning/mastery",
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
  fetchStemSubjectOutline: (...args: unknown[]) =>
    mocks.fetchStemSubjectOutline(...args),
  startStemPlacement: vi.fn(),
  answerStemPlacement: vi.fn(),
  popDetourFrame: vi.fn(),
}));

const H_MATH_EDITIONS: AtlasEditionSummary[] = [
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

const PEP_OUTLINE: AtlasEditionOutlineResponse = {
  schema_version: "lucern.edition_view.v1",
  subject_id: "h_math",
  edition_id: "pep_a_2019",
  edition_name_zh: "人教A版（2019）",
  edition_name_en: "PEP Edition A (2019)",
  publisher_zh: "人民教育出版社",
  is_default: true,
  total_sub_kcs: 3,
  completed_sub_kcs: 1,
  progress_pct: 33.3,
  state_summary: { verified: 1, learning: 0, review_due: 1, unseen: 1 },
  next_sub_kc_id: "h_math.u01.t01.s2",
  volumes: [
    {
      volume_id: "compulsory_1",
      title_zh: "必修第一册",
      total_sub_kcs: 2,
      completed_sub_kcs: 1,
      progress_pct: 50.0,
      chapters: [
        {
          chapter_id: "ch01",
          title_zh: "第一章 集合与常用逻辑用语",
          total_sub_kcs: 2,
          completed_sub_kcs: 1,
          progress_pct: 50.0,
          sections: [
            {
              section_id: "s01",
              title_zh: "1.1 集合的概念",
              topic_ids: ["h_math.u01.t01"],
              sub_kc_ids: ["h_math.u01.t01.s1", "h_math.u01.t01.s2"],
              total_sub_kcs: 2,
              completed_sub_kcs: 1,
              progress_pct: 50.0,
              sub_kcs: [
                {
                  sub_kc_id: "h_math.u01.t01.s1",
                  name_zh: "集合元素的三性",
                  kp_type: "concept",
                  tier: "A",
                  est_minutes: 6,
                  mastery_tier: "verified_mastered",
                  raw_state: "verified",
                  ui_state: "verified",
                },
                {
                  sub_kc_id: "h_math.u01.t01.s2",
                  name_zh: "含参集合与空集讨论",
                  kp_type: "procedure",
                  tier: "A",
                  est_minutes: 10,
                  mastery_tier: "practiced_assisted",
                  raw_state: "decaying",
                  ui_state: "review_due",
                },
              ],
            },
          ],
        },
      ],
    },
    {
      volume_id: "compulsory_2",
      title_zh: "必修第二册",
      total_sub_kcs: 1,
      completed_sub_kcs: 0,
      progress_pct: 0.0,
      chapters: [
        {
          chapter_id: "ch06",
          title_zh: "第六章 平面向量及其应用",
          total_sub_kcs: 1,
          completed_sub_kcs: 0,
          progress_pct: 0.0,
          sections: [
            {
              section_id: "s01",
              title_zh: "6.1 平面向量的概念",
              topic_ids: ["h_math.u06.t01"],
              sub_kc_ids: ["h_math.u06.t01.s1"],
              total_sub_kcs: 1,
              completed_sub_kcs: 0,
              progress_pct: 0.0,
              sub_kcs: [
                {
                  sub_kc_id: "h_math.u06.t01.s1",
                  name_zh: "向量的线性运算",
                  kp_type: "concept",
                  tier: "A",
                  est_minutes: 8,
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

const BNU_OUTLINE: AtlasEditionOutlineResponse = {
  ...PEP_OUTLINE,
  edition_id: "bnu_2019",
  edition_name_zh: "北师大版（2019）",
  edition_name_en: "BNU Edition (2019)",
  publisher_zh: "北京师范大学出版社",
  is_default: false,
  next_sub_kc_id: "h_math.u08.t01.s1",
  volumes: [
    {
      volume_id: "compulsory_1",
      title_zh: "必修第一册（北师大）",
      total_sub_kcs: 1,
      completed_sub_kcs: 0,
      progress_pct: 0.0,
      chapters: [
        {
          chapter_id: "ch06",
          title_zh: "第六章 统计",
          total_sub_kcs: 1,
          completed_sub_kcs: 0,
          progress_pct: 0.0,
          sections: [
            {
              section_id: "s01",
              title_zh: "6.1 获取数据的途径",
              topic_ids: ["h_math.u08.t01"],
              sub_kc_ids: ["h_math.u08.t01.s1"],
              total_sub_kcs: 1,
              completed_sub_kcs: 0,
              progress_pct: 0.0,
              sub_kcs: [
                {
                  sub_kc_id: "h_math.u08.t01.s1",
                  name_zh: "分层随机抽样",
                  kp_type: "concept",
                  tier: "A",
                  est_minutes: 7,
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

beforeEach(() => {
  mocks.push.mockReset();
  mocks.fetchStemSubjectOutline.mockReset();
  mocks.commitStemPlacement.mockReset();
  window.localStorage.clear();
  updateRecoveryPrincipal({
    enabled: false,
    authenticated: true,
    user_id: "learner-a",
  });
});

afterEach(() => {
  cleanup();
});

describe("Mastery Path textbook edition preference & switcher", () => {
  it("sanitizes edition slugs and scopes persistence by principal, path, and subject", () => {
    expect(sanitizeEditionSlug("  BNU_2019 ")).toBe("bnu_2019");
    expect(sanitizeEditionSlug("default")).toBe("");
    expect(sanitizeEditionSlug("DEFAULT")).toBe("");
    expect(sanitizeEditionSlug("../secret")).toBe("");
    expect(sanitizeEditionSlug("bad:slug!")).toBe("");

    writeTextbookEditionPreference({
      pathId: "path_h_math_1",
      subjectId: "h_math",
      editionId: "bnu_2019",
    });
    expect(
      readTextbookEditionPreference({
        pathId: "path_h_math_1",
        subjectId: "h_math",
      }),
    ).toBe("bnu_2019");
    // A second path of the same subject inherits the subject-level preference.
    expect(
      readTextbookEditionPreference({
        pathId: "path_h_math_2",
        subjectId: "h_math",
      }),
    ).toBe("bnu_2019");

    // Switching principal isolates preferences cleanly.
    updateRecoveryPrincipal({
      enabled: true,
      authenticated: true,
      user_id: "learner-b",
    });
    expect(
      readTextbookEditionPreference({
        pathId: "path_h_math_1",
        subjectId: "h_math",
      }),
    ).toBe("");

    // Clearing the per-path override on learner-a falls back to subject default cleanly.
    updateRecoveryPrincipal({
      enabled: false,
      authenticated: true,
      user_id: "learner-a",
    });
    writeTextbookEditionPreference({
      pathId: "path_h_math_1",
      subjectId: "h_math",
      editionId: "sujiao_2019",
    });
    expect(
      readTextbookEditionPreference({
        pathId: "path_h_math_1",
        subjectId: "h_math",
      }),
    ).toBe("sujiao_2019");
  });

  it("renders volumes, chapters, honest mastery badges, session links, and switches editions without losing manual expansion on refresh", () => {
    const onSelectEdition = vi.fn();
    const onRetry = vi.fn();

    const { rerender } = render(
      <TextbookEditionOutlinePanel
        pathId="stem_h_math"
        sessionId="sess-1"
        editions={H_MATH_EDITIONS}
        selectedEditionId="pep_a_2019"
        onSelectEdition={onSelectEdition}
        editionOutline={PEP_OUTLINE}
        onRetry={onRetry}
      />,
    );

    expect(screen.getByTestId("edition-pill-pep_a_2019")).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(screen.getByTestId("edition-pill-bnu_2019")).toHaveAttribute(
      "aria-pressed",
      "false",
    );
    // Auto-expanded to next_sub_kc_id ("h_math.u01.t01.s2")
    expect(screen.getByTestId("edition-subkc-h_math.u01.t01.s2")).toHaveTextContent(
      "含参集合与空集讨论",
    );
    expect(screen.getByTestId("edition-next-up-link")).toHaveAttribute(
      "href",
      expect.stringContaining("kc=h_math.u01.t01.s2&stage=learn"),
    );
    expect(
      screen.getByTestId("edition-practice-btn-h_math.u01.t01.s2"),
    ).toHaveAttribute(
      "href",
      expect.stringContaining("kc=h_math.u01.t01.s2&stage=practice"),
    );

    // Switch to Volume 2 and open Chapter 6
    fireEvent.click(screen.getByTestId("edition-volume-tab-compulsory_2"));
    expect(screen.getByTestId("edition-chapter-ch06")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("edition-chapter-toggle-ch06"));
    expect(screen.getByTestId("edition-section-ch06-s01")).toBeInTheDocument();

    // Background refresh for the SAME edition must preserve user's Volume 2 & Chapter 6 expansion
    rerender(
      <TextbookEditionOutlinePanel
        pathId="stem_h_math"
        sessionId="sess-1"
        editions={H_MATH_EDITIONS}
        selectedEditionId="pep_a_2019"
        onSelectEdition={onSelectEdition}
        editionOutline={{ ...PEP_OUTLINE }}
        onRetry={onRetry}
      />,
    );
    expect(screen.getByTestId("edition-section-ch06-s01")).toBeInTheDocument();

    // Clicking an alternate edition triggers onSelectEdition
    fireEvent.click(screen.getByTestId("edition-pill-bnu_2019"));
    expect(onSelectEdition).toHaveBeenCalledWith("bnu_2019");

    // Re-rendering with BNU outline re-syncs cleanly to BNU's Volume 1 / Chapter 6
    rerender(
      <TextbookEditionOutlinePanel
        pathId="stem_h_math"
        sessionId="sess-1"
        editions={H_MATH_EDITIONS}
        selectedEditionId="bnu_2019"
        onSelectEdition={onSelectEdition}
        editionOutline={BNU_OUTLINE}
        error="Temporary network issue"
        onRetry={onRetry}
      />,
    );
    expect(screen.getByTestId("edition-subkc-h_math.u08.t01.s1")).toHaveTextContent(
      "分层随机抽样",
    );
    fireEvent.click(screen.getByTestId("edition-outline-retry"));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  it("lets learners switch textbook editions inside StemAtlasCatalogPanel Preview Units and ignores stale responses", async () => {
    const baseOutline: AtlasSubjectOutlineResponse = {
      subject_id: "h_math",
      name_zh: "高中数学",
      name_en: "High School Math",
      grade_band: "high_school",
      discipline_family: "math",
      schema_version: "stem_atlas_v2",
      curriculum_spine_zh: "新课标",
      total_units: 1,
      total_topics: 1,
      total_sub_kcs: 454,
      total_hours: 120,
      units: [
        {
          unit_id: "h_math.u01",
          module_id: "h_math.u01",
          semester_id: "compulsory_1",
          semester_order: 1,
          order: 1,
          name_zh: "集合与常用逻辑用语",
          core_literacy_goals_zh: [],
          recommended_hours: 8,
          mandatory_experiments: [],
          prereq_units: [],
          successor_units: [],
          topics: [
            {
              topic_id: "h_math.u01.t01",
              unit_id: "h_math.u01",
              title_zh: "集合的概念",
              textbook_section: "1.1",
              est_minutes: 30,
              tier: "A",
              sub_kcs: [],
            },
          ],
        },
      ],
      default_edition_id: "pep_a_2019",
      editions: H_MATH_EDITIONS,
      active_edition: null,
    };

    const pendingPep: {
      resolve?: (val: AtlasSubjectOutlineResponse) => void;
    } = {};
    mocks.fetchStemSubjectOutline.mockImplementation(
      (_subjectId: string, opts?: { editionId?: string }) => {
        if (!opts?.editionId) {
          return Promise.resolve(baseOutline);
        }
        if (opts.editionId === "pep_a_2019") {
          return new Promise<AtlasSubjectOutlineResponse>((resolve) => {
            pendingPep.resolve = resolve;
          });
        }
        return Promise.resolve({
          ...baseOutline,
          active_edition: BNU_OUTLINE,
        });
      },
    );

    render(<StemAtlasCatalogPanel />);

    fireEvent.click(screen.getByTestId("stem-subject-outline-toggle-h_math"));
    await waitFor(() => {
      expect(
        screen.getByTestId("stem-catalog-editions-h_math"),
      ).toBeInTheDocument();
    });

    // Click PEP-A (slow), then rapidly click BNU (fast) — stale PEP-A resolution must NOT overwrite BNU
    fireEvent.click(
      screen.getByTestId("stem-catalog-edition-pill-h_math-pep_a_2019"),
    );
    fireEvent.click(
      screen.getByTestId("stem-catalog-edition-pill-h_math-bnu_2019"),
    );

    await waitFor(() => {
      expect(
        screen.getByTestId("stem-catalog-edition-volumes-h_math"),
      ).toHaveTextContent("必修第一册（北师大）");
    });

    // Now resolve the earlier slow PEP-A request; displayed BNU volumes must remain intact
    pendingPep.resolve?.({
      ...baseOutline,
      active_edition: PEP_OUTLINE,
    });
    await waitFor(() => {
      expect(
        screen.getByTestId("stem-catalog-edition-volumes-h_math"),
      ).toHaveTextContent("必修第一册（北师大）");
    });

    // Switching back to Default order restores canonical units
    fireEvent.click(
      screen.getByTestId("stem-catalog-edition-pill-h_math-canonical"),
    );
    expect(
      screen.queryByTestId("stem-catalog-edition-volumes-h_math"),
    ).toBeNull();
    expect(
      screen.getByTestId("stem-subject-outline-preview-h_math"),
    ).toHaveTextContent("集合与常用逻辑用语");
  });

  it("hides Next up when 100% mastered and renders inline retry without lying pill on catalog error", async () => {
    render(
      <TextbookEditionOutlinePanel
        pathId="stem_h_math"
        sessionId="sess-1"
        editions={H_MATH_EDITIONS}
        selectedEditionId="pep_a_2019"
        onSelectEdition={vi.fn()}
        editionOutline={{
          ...PEP_OUTLINE,
          completed_sub_kcs: 3,
          progress_pct: 100,
          next_sub_kc_id: null,
        }}
      />,
    );
    expect(screen.queryByTestId("edition-next-up-link")).toBeNull();
    cleanup();

    const baseOutline: AtlasSubjectOutlineResponse = {
      subject_id: "h_math",
      name_zh: "高中数学",
      name_en: "High School Math",
      grade_band: "high_school",
      discipline_family: "math",
      schema_version: "stem_atlas_v2",
      curriculum_spine_zh: "新课标",
      total_units: 1,
      total_topics: 1,
      total_sub_kcs: 454,
      total_hours: 120,
      units: [
        {
          unit_id: "h_math.u01",
          module_id: "h_math.u01",
          semester_id: "compulsory_1",
          semester_order: 1,
          order: 1,
          name_zh: "集合与常用逻辑用语",
          core_literacy_goals_zh: [],
          recommended_hours: 8,
          mandatory_experiments: [],
          prereq_units: [],
          successor_units: [],
          topics: [],
        },
      ],
      default_edition_id: "pep_a_2019",
      editions: H_MATH_EDITIONS,
      active_edition: null,
    };

    let failNext = true;
    mocks.fetchStemSubjectOutline.mockImplementation(
      (_subjectId: string, opts?: { editionId?: string }) => {
        if (!opts?.editionId) return Promise.resolve(baseOutline);
        if (failNext) {
          failNext = false;
          return Promise.reject(new Error("Network down"));
        }
        return Promise.resolve({ ...baseOutline, active_edition: BNU_OUTLINE });
      },
    );

    render(<StemAtlasCatalogPanel />);
    fireEvent.click(screen.getByTestId("stem-subject-outline-toggle-h_math"));
    await waitFor(() => {
      expect(
        screen.getByTestId("stem-catalog-edition-pill-h_math-bnu_2019"),
      ).toBeInTheDocument();
    });

    fireEvent.click(
      screen.getByTestId("stem-catalog-edition-pill-h_math-bnu_2019"),
    );
    await waitFor(() => {
      expect(
        screen.getByTestId("stem-catalog-edition-error-h_math"),
      ).toBeInTheDocument();
    });
    // Canonical unit list must NOT be shown while BNU pill is active in error state
    expect(
      screen.getByTestId("stem-subject-outline-preview-h_math"),
    ).not.toHaveTextContent("集合与常用逻辑用语");

    fireEvent.click(screen.getByTestId("stem-catalog-edition-retry-h_math"));
    await waitFor(() => {
      expect(
        screen.getByTestId("stem-catalog-edition-volumes-h_math"),
      ).toHaveTextContent("必修第一册（北师大）");
    });
  });

  it("never renders stale Edition A chapters under failed/loading Edition B pill, supports volume keyboard nav, and isolates expansion by pathId", () => {
    const onRetry = vi.fn();
    const { rerender } = render(
      <TextbookEditionOutlinePanel
        pathId="path_1"
        sessionId="sess-1"
        editions={H_MATH_EDITIONS}
        selectedEditionId="bnu_2019"
        onSelectEdition={vi.fn()}
        editionOutline={PEP_OUTLINE}
        error="Server 500"
        onRetry={onRetry}
      />,
    );

    // Publisher metadata must match the selected pill (BNU), not stale PEP_OUTLINE
    expect(
      screen.getByTestId("textbook-edition-outline-panel"),
    ).toHaveTextContent("北京师范大学出版社");
    // Stale PEP chapters must NOT render below the error banner under BNU pill
    expect(screen.queryByTestId("edition-chapter-ch01")).toBeNull();
    expect(screen.getByTestId("edition-outline-error")).toHaveTextContent(
      "Server 500",
    );

    // When loading BNU while stale PEP_OUTLINE is still held, render loading panel instead of PEP chapters
    rerender(
      <TextbookEditionOutlinePanel
        pathId="path_1"
        sessionId="sess-1"
        editions={H_MATH_EDITIONS}
        selectedEditionId="bnu_2019"
        onSelectEdition={vi.fn()}
        editionOutline={PEP_OUTLINE}
        loading={true}
      />,
    );
    expect(
      screen.getByTestId("edition-outline-loading-panel"),
    ).toBeInTheDocument();
    expect(screen.queryByTestId("edition-chapter-ch01")).toBeNull();

    // Volume keyboard ArrowRight navigation + pathId expansion isolation
    rerender(
      <TextbookEditionOutlinePanel
        pathId="path_1"
        sessionId="sess-1"
        editions={H_MATH_EDITIONS}
        selectedEditionId="pep_a_2019"
        onSelectEdition={vi.fn()}
        editionOutline={PEP_OUTLINE}
      />,
    );
    const vol1Tab = screen.getByTestId("edition-volume-tab-compulsory_1");
    fireEvent.keyDown(vol1Tab, { key: "ArrowRight" });
    expect(screen.getByTestId("edition-chapter-ch06")).toBeInTheDocument();

    // Switching to a different pathId of the same subject resets manual volume selection
    rerender(
      <TextbookEditionOutlinePanel
        pathId="path_2"
        sessionId="sess-2"
        editions={H_MATH_EDITIONS}
        selectedEditionId="pep_a_2019"
        onSelectEdition={vi.fn()}
        editionOutline={PEP_OUTLINE}
      />,
    );
    expect(screen.getByTestId("edition-chapter-ch01")).toBeInTheDocument();
  });

  it("carries chosen edition across workspaces via ?edition= and keeps per-subject loading isolated in StemAtlasCatalogPanel", async () => {
    rememberWorkspaceId("ws_root");
    const selectSpy = vi
      .spyOn(workspaceScope, "selectWorkspace")
      .mockResolvedValue(undefined);

    const makeBaseOutline = (subjectId: string): AtlasSubjectOutlineResponse => ({
      subject_id: subjectId,
      name_zh: subjectId === "h_math" ? "高中数学" : "初中数学",
      name_en: subjectId,
      grade_band: subjectId === "h_math" ? "high_school" : "junior_high",
      discipline_family: "math",
      schema_version: "stem_atlas_v2",
      curriculum_spine_zh: "新课标",
      total_units: 1,
      total_topics: 1,
      total_sub_kcs: 100,
      total_hours: 40,
      units: [
        {
          unit_id: `${subjectId}.u01`,
          module_id: `${subjectId}.u01`,
          semester_id: "compulsory_1",
          semester_order: 1,
          order: 1,
          name_zh: `${subjectId}-通用单元`,
          core_literacy_goals_zh: [],
          recommended_hours: 8,
          mandatory_experiments: [],
          prereq_units: [],
          successor_units: [],
          topics: [],
        },
      ],
      default_edition_id: subjectId === "h_math" ? "pep_a_2019" : "pep_2024",
      editions:
        subjectId === "h_math"
          ? H_MATH_EDITIONS
          : [
              {
                ...H_MATH_EDITIONS[0],
                subject_id: "j_math",
                edition_id: "pep_2024",
                edition_name_zh: "人教版（2024）",
              },
            ],
      active_edition: null,
    });

    const pendingHm: {
      resolve?: (val: AtlasSubjectOutlineResponse) => void;
    } = {};
    mocks.fetchStemSubjectOutline.mockImplementation(
      (subjectId: string, opts?: { editionId?: string; includeUnits?: boolean }) => {
        if (!opts?.editionId) {
          return Promise.resolve(makeBaseOutline(subjectId));
        }
        if (subjectId === "h_math" && opts.editionId === "bnu_2019") {
          expect(opts.includeUnits).toBe(false);
          return new Promise<AtlasSubjectOutlineResponse>((resolve) => {
            pendingHm.resolve = resolve;
          });
        }
        return Promise.resolve({
          ...makeBaseOutline(subjectId),
          active_edition: {
            ...BNU_OUTLINE,
            subject_id: subjectId,
            edition_id: opts.editionId,
          },
        });
      },
    );
    mocks.commitStemPlacement.mockResolvedValue({
      path_id: "stem_h_math_new",
      content_workspace_id: "ws_subj_h_math",
      placement_completed: true,
      exempted_count: 0,
      m0_prereqs: [],
    });

    render(<StemAtlasCatalogPanel />);

    // Expand h_math and click bnu_2019 (stays in-flight)
    fireEvent.click(screen.getByTestId("stem-subject-outline-toggle-h_math"));
    await waitFor(() => {
      expect(
        screen.getByTestId("stem-catalog-edition-pill-h_math-bnu_2019"),
      ).toBeInTheDocument();
    });
    fireEvent.click(
      screen.getByTestId("stem-catalog-edition-pill-h_math-bnu_2019"),
    );

    // Switch to j_math and load pep_2024 while h_math:bnu_2019 is still pending
    fireEvent.click(screen.getByTestId("stem-subject-outline-toggle-j_math"));
    await waitFor(() => {
      expect(
        screen.getByTestId("stem-catalog-edition-pill-j_math-pep_2024"),
      ).toBeInTheDocument();
    });
    fireEvent.click(
      screen.getByTestId("stem-catalog-edition-pill-j_math-pep_2024"),
    );
    await waitFor(() => {
      expect(
        screen.getByTestId("stem-catalog-edition-volumes-j_math"),
      ).toBeInTheDocument();
    });

    // Return to h_math: MUST show loading (NEVER lie by rendering canonical h_math-通用单元!)
    fireEvent.click(screen.getByTestId("stem-subject-outline-toggle-h_math"));
    expect(
      screen.getByTestId("stem-catalog-edition-loading-h_math"),
    ).toBeInTheDocument();
    expect(
      screen.getByTestId("stem-subject-outline-preview-h_math"),
    ).not.toHaveTextContent("h_math-通用单元");

    // Resolve h_math:bnu_2019 and click Zero-base -> must carry ?edition=bnu_2019 across workspaces!
    pendingHm.resolve?.({
      ...makeBaseOutline("h_math"),
      active_edition: BNU_OUTLINE,
    });
    await waitFor(() => {
      expect(
        screen.getByTestId("stem-catalog-edition-volumes-h_math"),
      ).toHaveTextContent("必修第一册（北师大）");
    });

    fireEvent.click(screen.getByTestId("stem-subject-faststart-h_math"));
    await waitFor(() => {
      expect(selectSpy).toHaveBeenCalledWith(
        "ws_subj_h_math",
        "/learning/mastery/stem_h_math_new?edition=bnu_2019",
      );
    });
    selectSpy.mockRestore();
  });
});
