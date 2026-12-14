import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { ReviewHome } from "@/components/learning/practice/ReviewHome";
import { createBriefSession } from "@/components/reading/workspace/brief-session";
import { ReadingActiveBriefCard } from "@/components/reading/workspace/ReadingActiveBriefCard";
import { initI18n } from "@/i18n/init";
import * as practiceApi from "@/lib/practice-api";
import * as closedLoopApi from "@/lib/closed-loop-api";
import * as workbenchApi from "@/features/review/transport/review-workbench-api";

let mockSearch = "autostart=daily&limit=5";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  useSearchParams: () => new URLSearchParams(mockSearch),
  usePathname: () => "/learning/practice",
}));

vi.mock("@/hooks/useChatWorkspaces", () => ({
  useChatWorkspaces: () => ({ workspaces: [] }),
}));


vi.mock("@/components/learning/LibraryWorkspace", () => ({
  useLearningCreation: () => ({ begin: vi.fn(), dialog: null }),
}));

vi.mock("@/components/learning/create-request", () => ({
  useCreateRequest: () => {},
}));

vi.mock("@/components/learning/practice/PracticeSession", () => ({
  PracticeSession: ({
    questions,
    phase2NewLesson,
  }: {
    questions: Array<{ id: number }>;
    phase2NewLesson?: { kp_name?: string } | null;
  }) => (
    <div data-testid="mock-inline-daily-session">
      <span>count:{questions.length}</span>
      <span>phase2:{phase2NewLesson?.kp_name || "none"}</span>
    </div>
  ),
}));

vi.mock("@/lib/practice-api", async (original) => ({
  ...(await original<typeof practiceApi>()),
  getPracticeSummary: vi.fn().mockResolvedValue({
    total: 5,
    mistakes: 2,
    due: 2,
    reviewed_today: 0,
    daily_budget: 20,
    exam_date: "",
  }),
  getUnifiedTodayQueue: vi.fn().mockResolvedValue({
    total_due: 2, items: [], breakdown: { practice: 2, mastery: 0, sprint: 0 }, kc_mastery_summary: [],
  }),
  getPracticeMomentum: vi.fn().mockResolvedValue({
    comboCount: 0,
    shieldAvailable: false,
    momentumTotal: 0,
    redeemedBounties: 0,
  }),
  prepareDailySession: vi.fn().mockResolvedValue({
    entry_ids: [11, 12],
    questions: [
      { entry: { id: 11 }, state: {} },
      { entry: { id: 12 }, state: {} },
    ],
    counts: { practice: 1, mastery: 1, sprint: 0 },
    total_due: 2,
    daily_budget: 5,
    phase2_new_lesson: {
      path_id: "mat_b2c3d4e5f6a12345",
      path_name: "线性代数精讲讲义",
      module_name: "核心章节主线",
      kp_id: "kc_1",
      kp_name: "第一章 矩阵乘法与线性变换",
      href: "/learning/mastery/mat_b2c3d4e5f6a12345",
    },
  }),
}));

vi.mock("@/lib/closed-loop-api", async (original) => ({
  ...(await original<typeof closedLoopApi>()),
  fetchReviewReminderPrefs: vi.fn().mockResolvedValue({
    enabled: true, reminder_time: "19:30", asked_once: true, timezone: "UTC", calendar_event_id: "", updated_at: 1,
  }),
  fetchStagedCards: vi.fn().mockResolvedValue({
    items: [],
    pending_count: 0,
    accepted_count: 0,
    discarded_count: 0,
    acceptance_rate_pct: null,
  }),
  getColdStartDiagnosticStatus: vi.fn().mockResolvedValue({
    material_id: "b2c3d4e5f6a12345",
    material_title: "线性代数",
    status: "skipped",
    questions: [],
    results: [],
    kc_mastery_map: [],
    linked_path_id: "mat_b2c3d4e5f6a12345",
  }),
  generateReadingActiveBrief: vi.fn().mockResolvedValue({
    material_id: "b2c3d4e5f6a12345",
    material_title: "线性代数",
    locator: 1,
    vision_used: false,
    is_offline_fallback: false,
    skeleton: ["矩阵乘积一般不可交换"],
    core_formula_and_boundary: "$AB \\neq BA$",
    killer_counterexample: "取 $A = \\begin{pmatrix}0 & 1\\\\ 0 & 0\\end{pmatrix}, B = \\begin{pmatrix}0 & 0\\\\ 1 & 0\\end{pmatrix}$，则 $AB \\neq BA$。",
    gate_question: {
      check_id: "reading_check_page_1",
      question_mode: "choice",
      question: "方阵 A 可逆的充要条件是什么？",
      options: { A: "det(A) != 0", B: "det(A) = 0" },
      correct_answer: "A",
      expected_answer: "A",
      explanation: "行列式非零时矩阵可逆。",
    },
  }),
  commitMicroCheck: vi.fn().mockResolvedValue({
    check_id: "reading_check_page_1",
    is_correct: true,
    correct_answer: "A",
    explanation: "行列式非零时矩阵可逆。",
    blindspot_tag: "",
    entry_id: 23,
    scheduled_in_days: 3,
  }),
  completeReadingUnitCheckpoint: vi.fn().mockResolvedValue({
    path_id: "mat_b2c3d4e5f6a12345",
    kp_id: "kc_1",
    kp_name: "第一章 矩阵乘法",
    mastered: true,
    next_kp_id: "kc_2",
    next_kp_name: "第二章 行列式与可逆判据",
    complete: false,
  }),
}));

vi.mock("@/features/review/transport/review-workbench-api", async (original) => ({
  ...(await original<typeof workbenchApi>()),
  getWorkbenchBootstrap: vi.fn(),
}));

initI18n("zh");

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(workbenchApi.getWorkbenchBootstrap).mockRejectedValue({ status: 404 });
  mockSearch = "autostart=daily&limit=5";
});

it("auto-starts the Two-Phase Daily Session with limit=5 and linked PDF Phase-2 target when autostart=daily", async () => {
  render(<ReviewHome />);
  const sessionEl = await screen.findByTestId("mock-inline-daily-session");
  expect(sessionEl.textContent).toContain("count:2");
  expect(sessionEl.textContent).toContain("第一章 矩阵乘法与线性变换");
  expect(practiceApi.prepareDailySession).toHaveBeenCalledWith("*", 5, expect.any(String));
});

it("renders 1-question unit checkpoint CTA in Reading and syncs passed unit to Mastery Spine", async () => {
  render(<ReadingActiveBriefCard materialId="b2c3d4e5f6a12345" materialTitle="线性代数" locator={1} />);
  const cpBtn = await screen.findByTestId("reading-unit-checkpoint-btn");
  expect(cpBtn).toBeVisible();
  expect(closedLoopApi.getColdStartDiagnosticStatus).not.toHaveBeenCalled();
  expect(closedLoopApi.generateReadingActiveBrief).not.toHaveBeenCalled();
  fireEvent.click(cpBtn);

  const optA = await screen.findByText(/det\(A\) != 0/);
  fireEvent.click(optA);

  await waitFor(() => {
    expect(screen.getByTestId("reading-unit-checkpoint-synced").textContent).toContain(
      "第二章 行列式与可逆判据",
    );
  });
  expect(closedLoopApi.completeReadingUnitCheckpoint).toHaveBeenCalledWith({
    check_id: "reading_check_page_1",
    material_id: "b2c3d4e5f6a12345",
    locator: 1,
    language: expect.any(String),
  }, expect.any(String));
});

it("keeps a pending reading checkpoint attached to the page that was answered", async () => {
  let finishSync!: () => void;
  vi.mocked(closedLoopApi.completeReadingUnitCheckpoint).mockImplementationOnce(
    () => new Promise((resolve) => {
      finishSync = () => resolve({
        path_id: "mat_b2c3d4e5f6a12345",
        kp_id: "kc_1",
        kp_name: "第一章 矩阵乘法",
        mastered: true,
        next_kp_id: "kc_2",
        next_kp_name: "第二章 行列式与可逆判据",
        complete: false,
      });
    }),
  );
  const { rerender } = render(<ReadingActiveBriefCard materialId="b2c3d4e5f6a12345" locator={1} />);
  fireEvent.click(screen.getByTestId("reading-unit-checkpoint-btn"));
  fireEvent.click(await screen.findByText(/det\(A\) != 0/));
  await waitFor(() => expect(closedLoopApi.completeReadingUnitCheckpoint).toHaveBeenCalledTimes(1));

  rerender(<ReadingActiveBriefCard materialId="b2c3d4e5f6a12345" locator={2} />);
  await act(async () => finishSync());
  expect(closedLoopApi.completeReadingUnitCheckpoint).toHaveBeenCalledTimes(1);
  expect(screen.queryByTestId("reading-unit-checkpoint-synced")).toBeNull();
});

it("keeps a single margin and guide during PDF restoration and backtracking", () => {
  const session = createBriefSession();
  const view = (locator: number) => (
    <ReadingActiveBriefCard materialId="slides" locator={locator} revision={1} session={session} />
  );
  const { rerender } = render(view(1));
  for (const page of [33, 34, 33]) {
    rerender(view(page));
    expect(screen.getAllByTestId("reading-active-brief-trigger")).toHaveLength(1);
  }
});

it("retains a late brief and its answer only in the source revision and page that requested them", async () => {
  const api = vi.mocked(closedLoopApi.generateReadingActiveBrief);
  const fixture = await api({ material_id: "b2c3d4e5f6a12345" });
  api.mockClear();
  let finish!: (result: typeof fixture) => void;
  api.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
  const card = (page: number, revision = 1) => (
    <ReadingActiveBriefCard materialId={fixture.material_id} locator={page} revision={revision} />
  );
  const { rerender } = render(card(33));
  fireEvent.click(screen.getByTestId("reading-active-brief-trigger"));
  rerender(card(34));
  await act(async () => finish({ ...fixture, locator: 33 }));
  expect(screen.queryByText(/det\(A\) != 0/)).toBeNull();
  rerender(card(33));
  fireEvent.click(await screen.findByTestId("reading-brief-option-A"));
  await screen.findByTestId("reading-unit-checkpoint-synced");
  rerender(card(33, 2));
  expect(screen.queryByTestId("reading-brief-gate-verdict")).toBeNull();
  rerender(card(33));
  expect(screen.getByTestId("reading-brief-gate-verdict")).toBeVisible();
  expect(api).toHaveBeenCalledTimes(1);
  expect(closedLoopApi.commitMicroCheck).toHaveBeenCalledTimes(1);
});

it("rejects a successfully returned brief with a different page identity", async () => {
  render(<ReadingActiveBriefCard materialId="b2c3d4e5f6a12345" locator={34} />);
  fireEvent.click(screen.getByTestId("reading-active-brief-trigger"));
  await screen.findByRole("alert");
  expect(screen.queryByTestId("reading-brief-gate")).toBeNull();
});

it("does not sync local feedback when a reading gate answer could not be saved", async () => {
  vi.mocked(closedLoopApi.commitMicroCheck).mockRejectedValueOnce(new Error("temporarily unavailable"));
  render(<ReadingActiveBriefCard materialId="b2c3d4e5f6a12345" locator={1} />);
  fireEvent.click(screen.getByTestId("reading-unit-checkpoint-btn"));
  fireEvent.click(await screen.findByText(/det\(A\) != 0/));
  await screen.findByTestId("reading-brief-gate-verdict");

  expect(closedLoopApi.commitMicroCheck).toHaveBeenCalledTimes(1);
  expect(closedLoopApi.completeReadingUnitCheckpoint).not.toHaveBeenCalled();
});

it("auto-starts daily study in the workspace selected by the link", async () => {
  mockSearch = "autostart=daily&dt_workspace=finance";
  render(<ReviewHome />);
  await screen.findByTestId("mock-inline-daily-session");
  expect(practiceApi.prepareDailySession).toHaveBeenCalledWith("finance", undefined, expect.any(String));
});

it("closes reminder drafts and loads the selected workspace's preferences when switching review scope", async () => {
  mockSearch = "";
  window.history.replaceState(null, "", "/learning/practice?dt_workspace=finance");
  try {
    render(<ReviewHome />);
    await waitFor(() => expect(closedLoopApi.fetchReviewReminderPrefs).toHaveBeenCalledWith("finance"));
    fireEvent.click(await screen.findByTestId("review-reminder-pill"));
    expect(screen.getByTestId("review-reminder-editor")).toBeTruthy();
    fireEvent.click(screen.getByRole("combobox", { name: /Review scope|复习范围/ }));
    fireEvent.click(await screen.findByRole("option", { name: /Default workspace|默认工作区/ }));
    await waitFor(() => expect(closedLoopApi.fetchReviewReminderPrefs).toHaveBeenLastCalledWith(""));
    expect(screen.queryByTestId("review-reminder-editor")).toBeNull();
  } finally {
    window.history.replaceState(null, "", "/");
  }
});
