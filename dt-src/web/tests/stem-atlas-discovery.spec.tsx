import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { StemAtlasCatalogPanel } from "@/features/pedagogy/components/StemAtlasCatalogPanel";
import {
  STEM_ATLAS_SUBJECTS,
  STEM_ATLAS_TOTAL_KCS,
  STEM_ATLAS_TOTAL_MODULES,
} from "@/features/pedagogy/data/stem-atlas-catalog";
import { LearningShell } from "@/components/learning/LearningShell";

const mocks = vi.hoisted(() => ({
  pathname: "/learning/practice",
  push: vi.fn(),
  commitStemPlacement: vi.fn(),
  startStemPlacement: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  usePathname: () => mocks.pathname,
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
  commitStemPlacement: (...args: unknown[]) => mocks.commitStemPlacement(...args),
  startStemPlacement: (...args: unknown[]) => mocks.startStemPlacement(...args),
  answerStemPlacement: vi.fn(),
  popDetourFrame: vi.fn(),
}));

vi.mock("@/features/pedagogy/components/AdaptivePlacementDialog", () => ({
  AdaptivePlacementDialog: ({
    open,
    subjectId,
    onApplied,
    onClose,
  }: {
    open: boolean;
    subjectId?: string;
    onApplied: (summary: { path_id: string }) => void;
    onClose: () => void;
  }) =>
    open ? (
      <div role="dialog" data-testid="mock-adaptive-placement-dialog">
        <span>{subjectId}</span>
        <button
          type="button"
          onClick={() => {
            onApplied({ path_id: `stem_${subjectId}_applied` });
            onClose();
          }}
        >
          Finish Placement
        </button>
      </div>
    ) : null,
}));

beforeEach(() => {
  mocks.pathname = "/learning/practice";
  mocks.push.mockReset();
  mocks.commitStemPlacement.mockReset();
  mocks.startStemPlacement.mockReset();
});

afterEach(() => {
  cleanup();
});

describe("10-subject STEM Atlas discovery & inline Learning sub-bar", () => {
  it("renders all 10 subjects grouped by junior high, high school, and university with exact module/KC totals", () => {
    expect(STEM_ATLAS_SUBJECTS).toHaveLength(10);
    expect(STEM_ATLAS_TOTAL_MODULES).toBe(121);
    expect(STEM_ATLAS_TOTAL_KCS).toBe(3992);

    render(<StemAtlasCatalogPanel />);

    expect(screen.getByTestId("stem-band-group-junior_high")).toBeInTheDocument();
    expect(screen.getByTestId("stem-band-group-high_school")).toBeInTheDocument();
    expect(screen.getByTestId("stem-band-group-university")).toBeInTheDocument();

    for (const subj of STEM_ATLAS_SUBJECTS) {
      expect(
        screen.getByTestId(`stem-subject-card-${subj.subjectId}`),
      ).toHaveTextContent(subj.nameZh);
    }

    const hMathCard = screen.getByTestId("stem-subject-card-h_math");
    expect(hMathCard).toHaveTextContent("14 modules · 454 concepts");
    const hPhysCard = screen.getByTestId("stem-subject-card-h_phys");
    expect(hPhysCard).toHaveTextContent("13 modules · 435 concepts");
    const hChemCard = screen.getByTestId("stem-subject-card-h_chem");
    expect(hChemCard).toHaveTextContent("13 modules · 424 concepts");
    const hBioCard = screen.getByTestId("stem-subject-card-h_bio");
    expect(hBioCard).toHaveTextContent("12 modules · 379 concepts");

    fireEvent.click(screen.getByTestId("stem-band-tab-university"));
    expect(screen.queryByTestId("stem-band-group-junior_high")).toBeNull();
    expect(screen.queryByTestId("stem-band-group-high_school")).toBeNull();
    expect(screen.getByTestId("stem-band-group-university")).toBeInTheDocument();
    expect(screen.getByTestId("stem-subject-card-u_calc")).toHaveTextContent(
      "12 modules · 469 concepts",
    );
    expect(screen.getByTestId("stem-subject-card-u_linalg")).toHaveTextContent(
      "10 modules · 356 concepts",
    );
    expect(screen.getByTestId("stem-subject-card-u_prob")).toHaveTextContent(
      "11 modules · 375 concepts",
    );
  });

  it("supports 1-click zero-base fast start and adaptive placement dialog launch", async () => {
    mocks.commitStemPlacement.mockResolvedValueOnce({
      path_id: "stem_h_math_fast_1",
      subject_id: "h_math",
      placement_completed: true,
      zero_base_fast_start: true,
      exempted_count: 0,
      m0_prereqs: [],
    });

    render(<StemAtlasCatalogPanel />);

    fireEvent.click(screen.getByTestId("stem-subject-faststart-h_math"));
    await waitFor(() =>
      expect(mocks.commitStemPlacement).toHaveBeenCalledWith(
        {
          path_id: "",
          subject_id: "h_math",
          zero_base_fast_start: true,
          language: "zh",
        },
        undefined,
      ),
    );
    expect(mocks.push).toHaveBeenCalledWith(
      "/learning/mastery/stem_h_math_fast_1?dt_workspace=",
    );

    fireEvent.click(screen.getByTestId("stem-subject-launch-u_linalg"));
    const dialog = await screen.findByTestId("mock-adaptive-placement-dialog");
    expect(dialog).toHaveTextContent("u_linalg");
    fireEvent.click(screen.getByRole("button", { name: "Finish Placement" }));
    expect(mocks.push).toHaveBeenCalledWith(
      "/learning/mastery/stem_u_linalg_applied?dt_workspace=",
    );
  });

  it("shows Continue link when an active MasteryTopic already exists for a STEM subject", () => {
    render(
      <StemAtlasCatalogPanel
        existingTopics={[
          {
            path_id: "stem_u_calc_existing",
            name: "大学高数",
            metadata: { status: "active", goal: "大学高数" },
            atlas_subject_id: "u_calc",
            map: {
              name: "大学高数",
              counts: { mastered: 2, learning: 1, new: 58, total: 61 },
              due_reviews: 0,
              complete: false,
              modules: [],
            },
            reviews: [],
            sources: [],
            updated_at: 100,
          } as never,
        ]}
      />,
    );

    expect(
      screen.getByTestId("stem-subject-continue-u_calc"),
    ).toHaveAttribute("href", "/learning/mastery/stem_u_calc_existing?dt_workspace=");
  });

  it("renders visible inline workspace sub-bar inside LearningShell instead of hidden dropdown", () => {
    render(
      <LearningShell title="Practice" subtitle="Daily review">
        <div>Content</div>
      </LearningShell>,
    );

    const subbar = screen.getByTestId("learning-workspace-subbar");
    expect(subbar).toBeInTheDocument();
    expect(screen.getByTestId("learning-subbar-overview")).toHaveAttribute(
      "href",
      "/learning?dt_workspace=",
    );
    expect(screen.getByTestId("learning-subbar-reading")).toHaveAttribute(
      "href",
      "/learning/reading/materials?dt_workspace=",
    );
    expect(screen.getByTestId("learning-subbar-mastery")).toHaveAttribute(
      "href",
      "/learning/mastery?dt_workspace=",
    );
    expect(screen.getByTestId("learning-subbar-practice")).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(screen.getByTestId("learning-subbar-watching")).toHaveAttribute(
      "href",
      "/learning/watching?dt_workspace=",
    );
    expect(screen.getByTestId("learning-subbar-lab")).toHaveAttribute(
      "href",
      "/learning/lab?dt_workspace=",
    );
    expect(screen.getByTestId("learning-subbar-new")).toHaveAttribute(
      "href",
      "/learning/new?dt_workspace=",
    );
  });
});
