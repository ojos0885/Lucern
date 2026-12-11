import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import QuestionBankSection from "@/components/space/question-bank/QuestionBankSection";
import * as notebookApi from "@/lib/notebook-api";
import * as practiceApi from "@/lib/practice-api";
import * as closedLoopApi from "@/lib/closed-loop-api";
import * as workbenchApi from "@/features/review/transport/review-workbench-api";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  useSearchParams: () => new URLSearchParams("tab=bank"),
}));

vi.mock("@/lib/courses-api", () => ({
  listCourses: vi.fn().mockResolvedValue([]),
}));

vi.mock("@/lib/notebook-api", () => ({
  listNotebookEntries: vi.fn(),
  listCategories: vi.fn().mockResolvedValue([]),
  getQuestionBankStats: vi.fn(),
  listQuestionBankMaterials: vi.fn().mockResolvedValue([]),
  getEntryLinks: vi.fn().mockResolvedValue({}),
  updateNotebookEntry: vi.fn().mockResolvedValue(undefined),
  deleteNotebookEntry: vi.fn().mockResolvedValue(undefined),
}));

const { mockGetEvidenceGroups, mockGetEvidenceBatch } = vi.hoisted(() => ({
  mockGetEvidenceGroups: vi.fn(),
  mockGetEvidenceBatch: vi.fn().mockResolvedValue({ items: [] }),
}));

vi.mock("@/lib/practice-api", async (original) => ({
  ...(await original<typeof practiceApi>()),
  getEvidenceGroups: mockGetEvidenceGroups,
  getEvidenceBatch: mockGetEvidenceBatch,
}));

vi.mock("@/lib/closed-loop-api", async (original) => ({
  ...(await original<typeof closedLoopApi>()),
  fetchKcRegistry: vi.fn().mockResolvedValue({
    kcs: [],
    coverage: { total_entries: 2, tagged_entries: 1, untagged_entries: 1, coverage_pct: 50 },
  }),
  retagEntryKc: vi.fn(),
  triggerKcBackfill: vi.fn(),
}));

vi.mock("@/features/review/transport/review-workbench-api", async (original) => ({
  ...(await original<typeof workbenchApi>()),
  listScopedNotebookEntries: vi.fn(),
  getScopedQuestionBankStats: vi.fn(),
  updateEntryKcAndTaxonomy: vi.fn(),
}));

initI18n("en");

function makeEntry(overrides: Partial<notebookApi.NotebookEntry>): notebookApi.NotebookEntry {
  return {
    id: 1,
    session_id: "",
    session_title: "",
    turn_id: "",
    question_id: "q1",
    question: "Default question",
    question_type: "short",
    options: {},
    correct_answer: "42",
    explanation: "Because.",
    difficulty: "easy",
    user_answer: "41",
    source: "import",
    material_id: "m1",
    material_title: "Junior Math",
    section_id: "s1",
    section_title: "Linear",
    score_trend: "new",
    is_correct: false,
    resolved: false,
    bookmarked: false,
    followup_session_id: "",
    created_at: 1700000000,
    updated_at: 1700000000,
    categories: [],
    ...overrides,
  };
}

beforeEach(() => {
  vi.clearAllMocks();
});

afterEach(() => {
  cleanup();
});

describe("QuestionBankSection Fix 12 regressions", () => {
  it("consolidates filters into BankToolbar, scopes BankMasteryPanel, filters by clicked chapter, and opens drawer on stem click", async () => {
    const entryA = makeEntry({
      id: 101,
      question: "Solve $2x + 1 = 5$",
      material_title: "Junior Math",
      section_title: "Linear",
    });
    const entryB = makeEntry({
      id: 102,
      question: "Factor $x^2 - 9$",
      material_title: "Junior Math",
      section_title: "Polynomials",
    });

    vi.mocked(workbenchApi.listScopedNotebookEntries).mockResolvedValue({
      items: [entryA, entryB],
      total: 2,
    });
    vi.mocked(workbenchApi.getScopedQuestionBankStats).mockResolvedValue({
      total: 2,
      wrong: 2,
      unresolved: 2,
      bookmarked: 0,
      uncategorized: 2,
    });
    vi.mocked(practiceApi.getEvidenceGroups).mockResolvedValue({
      group_by: "chapter",
      total: 3,
      denominator: 3,
      counts: { independent: 1, unmastered: 2 },
      rates: { independent: 0.33 },
      groups: [
        {
          key: "Calculus\u0000Integrals",
          label: "《Calculus》§Integrals",
          total: 1,
          denominator: 1,
          counts: { independent: 1 },
          rates: { independent: 1 },
        },
        {
          key: "Junior Math\u0000Linear",
          label: "《Junior Math》§Linear",
          total: 1,
          denominator: 1,
          counts: { unmastered: 1 },
          rates: { independent: 0 },
        },
        {
          key: "Junior Math\u0000Polynomials",
          label: "《Junior Math》§Polynomials",
          total: 1,
          denominator: 1,
          counts: { unmastered: 1 },
          rates: { independent: 0 },
        },
      ],
    });

    const onInspectEntry = vi.fn();
    render(
      <QuestionBankSection
        embedded
        taxonomyScope={{ gradeBand: "junior_high", subjectId: "j_math" }}
        onInspectEntry={onInspectEntry}
      />,
    );

    const stems = await screen.findAllByTestId("question-stem");
    expect(stems).toHaveLength(2);

    // Redundant second filter bar is consolidated into BankToolbar.
    expect(document.querySelector('[data-bank-controls="true"]')).toBeNull();
    expect(document.querySelector('[data-bank-state-filter="true"]')).not.toBeNull();
    expect(document.querySelector('[data-bank-evidence-sort="true"]')).not.toBeNull();
    expect(await screen.findByTestId("kc-backfill-trigger-btn")).toBeVisible();

    // BankMasteryPanel is collapsed by default when embedded, hides Calculus when expanded, and filters entries on click.
    const toggleBtn = await screen.findByTestId("bank-mastery-toggle-btn");
    expect(toggleBtn).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(toggleBtn);

    expect(screen.queryByText("《Calculus》§Integrals")).toBeNull();
    const linearBtn = screen.getByText("《Junior Math》§Linear").closest("button");
    expect(linearBtn).not.toBeNull();
    fireEvent.click(linearBtn!);

    await waitFor(() => {
      expect(screen.getAllByTestId("question-stem")).toHaveLength(1);
    });
    expect(screen.getByTestId("question-stem")).toHaveTextContent("2x + 1 = 5");

    // Clear active chapter filter chip restores both entries.
    fireEvent.click(screen.getByTestId("bank-clear-evidence-group-btn"));
    await waitFor(() => {
      expect(screen.getAllByTestId("question-stem")).toHaveLength(2);
    });

    // Clicking stem opens drawer; clicking Details/Answer toggle does not.
    fireEvent.click(screen.getAllByText("Answer and explanation")[0]);
    expect(onInspectEntry).not.toHaveBeenCalled();

    fireEvent.click(screen.getAllByTestId("question-stem")[0]);
    expect(onInspectEntry).toHaveBeenCalledWith(101);
  });

  it("scopes Practice this page and Select all to visibleItems after filtering by a chapter row", async () => {
    const entryA = makeEntry({
      id: 101,
      question: "Solve $2x + 1 = 5$",
      material_title: "Junior Math",
      section_title: "Linear",
    });
    const entryB = makeEntry({
      id: 102,
      question: "Factor $x^2 - 9$",
      material_title: "Junior Math",
      section_title: "Polynomials",
    });
    const entryC = makeEntry({
      id: 103,
      question: "Solve $3x - 2 = 7$",
      material_title: "Junior Math",
      section_title: "Linear",
    });

    vi.mocked(workbenchApi.listScopedNotebookEntries).mockResolvedValue({
      items: [entryA, entryB, entryC],
      total: 3,
    });
    vi.mocked(workbenchApi.getScopedQuestionBankStats).mockResolvedValue({
      total: 3,
      wrong: 3,
      unresolved: 3,
      bookmarked: 0,
      uncategorized: 3,
    });
    vi.mocked(practiceApi.getEvidenceGroups).mockResolvedValue({
      group_by: "chapter",
      total: 3,
      denominator: 3,
      counts: { unmastered: 3 },
      rates: { independent: 0 },
      groups: [
        {
          key: "Junior Math\u0000Linear",
          label: "《Junior Math》§Linear",
          total: 2,
          denominator: 2,
          counts: { unmastered: 2 },
          rates: { independent: 0 },
        },
        {
          key: "Junior Math\u0000Polynomials",
          label: "《Junior Math》§Polynomials",
          total: 1,
          denominator: 1,
          counts: { unmastered: 1 },
          rates: { independent: 0 },
        },
      ],
    });

    const onPractice = vi.fn();
    render(
      <QuestionBankSection
        embedded
        taxonomyScope={{ gradeBand: "junior_high", subjectId: "j_math" }}
        onPractice={onPractice}
      />,
    );

    await waitFor(() => {
      expect(screen.getAllByTestId("question-stem")).toHaveLength(3);
    });

    fireEvent.click(await screen.findByTestId("bank-mastery-toggle-btn"));
    fireEvent.click(screen.getByText("《Junior Math》§Linear").closest("button")!);

    await waitFor(() => {
      expect(screen.getAllByTestId("question-stem")).toHaveLength(2);
    });

    // "Practice this page" only passes visibleItems [101, 103], excluding hidden 102.
    fireEvent.click(screen.getByRole("button", { name: "Practice this page" }));
    expect(onPractice).toHaveBeenCalledWith([101, 103]);

    // Selecting one visible row shows "Select all" in BankSelectionBar; clicking it selects only [101, 103].
    const checkboxes = screen.getAllByRole("checkbox", { name: "Select" });
    expect(checkboxes).toHaveLength(2);
    fireEvent.click(checkboxes[0]);

    const selectAllBtn = await screen.findByRole("button", { name: "Select all" });
    fireEvent.click(selectAllBtn);

    const practiceSelectedBtn = await screen.findByRole("button", {
      name: /Practice selected \(2\)/,
    });
    fireEvent.click(practiceSelectedBtn);
    expect(onPractice).toHaveBeenLastCalledWith([101, 103]);
  });
});
