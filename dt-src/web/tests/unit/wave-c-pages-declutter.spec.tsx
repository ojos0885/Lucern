import fs from "node:fs";
import path from "node:path";
import React from "react";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import CoursesShelf from "@/components/courses/CoursesShelf";
import { TodayReviewTab } from "@/features/review/components/TodayReviewTab";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/learning/practice",
  useSearchParams: () => new URLSearchParams(),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      typeof opts?.defaultValue === "string" ? opts.defaultValue : key,
    i18n: { language: "zh" },
  }),
}));

vi.mock("@/lib/courses-api", () => ({
  listCourses: vi.fn(async () => []),
  createCourse: vi.fn(),
  deleteCourse: vi.fn(),
  updateCourse: vi.fn(),
  getCourse: vi.fn(),
}));

vi.mock("@/lib/session-api", () => ({
  listAllSessions: vi.fn(async () => []),
  listSessionsAcrossWorkspaces: vi.fn(async () => []),
}));

vi.mock("@/lib/workspace-scope", () => ({
  activeWorkspaceId: () => "",
  workspaceIdOf: () => null,
  scopedUrl: (href: string) => href,
}));

const WEB_ROOT = process.cwd();

describe("Wave C: Core pages declutter, single H1, progressive disclosure, and no nested main", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("CoursesShelf embedded mode renders an h2 inline section header instead of a duplicate level-1 PageHeader", async () => {
    render(<CoursesShelf embedded />);
    expect(await screen.findByRole("button", { name: /Create your first course/i })).toBeInTheDocument();
    expect(screen.getByTestId("courses-shelf-embedded-header")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { level: 1 })).toBeNull();
    expect(screen.getByRole("heading", { level: 2 })).toBeInTheDocument();
  });

  it("TodayReviewTab hides queue-tuning clutter and export CTA when the question bank is truly empty", () => {
    render(
      <TodayReviewTab
        summary={{
          due: 0,
          overdue: 0,
          total: 0,
          reviewed_today: 0,
          new_available: 0,
          daily_budget: 20,
          desired_retention: 0.9,
        } as never}
        unifiedQueue={null}
        stagedInbox={null}
        visibleStagedItems={[]}
        visibleAutoEnqueuedItems={[]}
        stagedBusy={null}
        onDecideStaged={vi.fn()}
        onBatchStaged={vi.fn()}
        onUndoAutoEnqueued={vi.fn()}
        isFocusedStudySurface={false}
        isResearchStudioSurface={false}
        hasNarrowTaxonomyScope={false}
        scope="*"
        workspaces={[]}
        starting={false}
        revision={0}
        reminderPrefs={null}
        reminderOpen={false}
        setReminderOpen={vi.fn()}
        reminderTimeDraft="20:00"
        setReminderTimeDraft={vi.fn()}
        reminderBusy={false}
        onSaveReminder={vi.fn()}
        onSyncReminderCalendar={vi.fn()}
        targetOpen={false}
        onToggleTarget={vi.fn()}
        examDateDraft=""
        setExamDateDraft={vi.fn()}
        budgetDraft={20}
        setBudgetDraft={vi.fn()}
        newPerDayDraft={15}
        setNewPerDayDraft={vi.fn()}
        savingTarget={false}
        onSaveStudyTarget={vi.fn()}
        boostingNew={false}
        onBoostExtraNew={vi.fn()}
        practiceMode="interleaved"
        onChangePracticeMode={vi.fn()}
        onChangeWorkspaceScope={vi.fn()}
        onStart={vi.fn()}
        onStartIds={vi.fn()}
        onOpenImport={vi.fn()}
        onOpenExport={vi.fn()}
        onRefresh={vi.fn()}
        onSetNotice={vi.fn()}
        roundLimit={undefined}
      />,
    );

    expect(screen.getByTestId("start-daily-learning-btn")).toBeInTheDocument();
    expect(screen.queryByTestId("start-quick-5min-btn")).toBeNull();
    expect(screen.queryByTestId("vacation-mode-toggle")).toBeNull();
    expect(screen.queryByTestId("review-customize-group")).toBeNull();
    expect(screen.queryByTestId("today-free-apkg-export-btn")).toBeNull();
    // Single-workspace account with scope='*' should not render redundant Review scope select
    expect(screen.queryByText("Review scope")).toBeNull();
  });

  it("removes nested <main> from WikiConsoleView and collapses Notes 3rd toolbar into header menu", () => {
    const wikiSrc = fs.readFileSync(
      path.join(WEB_ROOT, "features", "wiki", "components", "WikiConsoleView.tsx"),
      "utf8",
    );
    const notesSrc = fs.readFileSync(
      path.join(WEB_ROOT, "components", "notebook", "NotebookConsole.tsx"),
      "utf8",
    );

    expect(wikiSrc).not.toMatch(/<main\b/);
    expect(notesSrc).toContain('data-testid="notebooks-export-sync-menu"');
    expect(notesSrc).toContain('params.set("tab", next)');
  });

  it("places AI model readiness first in SettingsOverview and folds secondary Appearance/Pedagogy blocks", () => {
    const overviewSrc = fs.readFileSync(
      path.join(WEB_ROOT, "components", "settings", "SettingsOverview.tsx"),
      "utf8",
    );
    const appearanceSrc = fs.readFileSync(
      path.join(WEB_ROOT, "features", "settings", "sections", "AppearanceSettingsSection.tsx"),
      "utf8",
    );
    const profileSrc = fs.readFileSync(
      path.join(WEB_ROOT, "features", "pedagogy", "components", "LearningProfileSettingsSection.tsx"),
      "utf8",
    );
    const toolbarSrc = fs.readFileSync(
      path.join(WEB_ROOT, "components", "settings", "SettingsToolbar.tsx"),
      "utf8",
    );
    const sharedSrc = fs.readFileSync(
      path.join(WEB_ROOT, "components", "settings", "shared.tsx"),
      "utf8",
    );

    expect(overviewSrc.indexOf("general-model-status-card")).toBeLessThan(
      overviewSrc.indexOf("general-inline-theme-shelf"),
    );
    expect(overviewSrc).toContain("<LearningProfileSettingsSection compact />");
    expect(appearanceSrc).toContain('testId="appearance-code-blocks-drawer"');
    expect(appearanceSrc).toContain('testId="appearance-study-companion-drawer"');
    expect(profileSrc).toContain('data-testid="settings-pedagogy-advanced-drawer"');
    expect(toolbarSrc).not.toContain("text-[11px]");
    expect(sharedSrc).not.toContain("text-[11px]");
  });
});
