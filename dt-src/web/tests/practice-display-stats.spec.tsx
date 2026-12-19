import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import QuestionCard from "@/components/space/question-bank/QuestionCard";
import { PracticeInsights } from "@/components/learning/practice/PracticeInsights";
import { initI18n } from "@/i18n/init";
import type { NotebookEntry } from "@/lib/notebook-api";
import * as api from "@/lib/practice-api";
import { practiceMarkdown } from "@/lib/practice-content";

let query = "view=mistakes";
const replace = vi.fn();
vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(query),
  useRouter: () => ({ replace }),
}));
vi.mock("@/lib/practice-api", async original => ({
  ...(await original<typeof api>()),
  getPracticeAnalytics: vi.fn(),
  getPersonalizedFsrsProfile: vi.fn().mockResolvedValue({
    active: false,
    valid_reviews: 42,
    min_reviews_required: 400,
    weights: [],
    default_holdout_log_loss: null,
    personalized_holdout_log_loss: null,
    fitted_at: null,
  }),
  refitPersonalizedFsrsProfile: vi.fn(),
  resetPersonalizedFsrsProfile: vi.fn(),
  updateLocalExperiment: vi.fn().mockResolvedValue({}),
}));
vi.mock("next/dynamic", () => ({
  default:
    () =>
    ({ content }: { content: string }) => <div>{content}</div>,
}));
initI18n("en");
const report: api.PracticeAnalytics = {
  timezone: "UTC",
  days: 7,
  start_date: "2026-09-18",
  end_date: "2026-09-19",
  updated_at: 100,
  totals: { questions: 3, mistakes: 1, reviews: 2 },
  daily: [
    { date: "2026-09-18", questions: 3, mistakes: 0, reviews: 0 },
    { date: "2026-09-19", questions: 0, mistakes: 1, reviews: 2 },
  ],
  sources: [
    { source: "mastery_path", questions: 2, mistakes: 1, reviews: 2 },
    { source: "book", questions: 1, mistakes: 0, reviews: 0 },
  ],
};
beforeEach(() => {
  vi.clearAllMocks();
  query = "view=mistakes";
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    }
  );
  vi.mocked(api.getPracticeAnalytics).mockResolvedValue(report);
});

it("separates legacy code fences without changing code or inline literals", () => {
  expect(practiceMarkdown("题干？```python\nx = '<State>'\n```")).toBe(
    "题干？\n\n```python\nx = '<State>'\n```"
  );
  expect(practiceMarkdown("Read `state['messages']`.\n\n```python\nx=1\n```")).toBe(
    "Read `state['messages']`.\n\n```python\nx=1\n```"
  );
});

it("keeps the complete stem and choices visible while hiding answer evidence", async () => {
  const entry = {
    id: 1,
    question: "What does node_2 read?",
    question_type: "choice",
    options: { A: "The previous messages", B: "An empty list" },
    correct_answer: "A",
    user_answer: "B",
    result: "incorrect",
    source: "mastery_path",
    explanation: "Fields are merged.",
    categories: [],
    session_id: "session-a",
    material_id: "path-a",
    created_at: 100,
    updated_at: 100,
  } as unknown as NotebookEntry;
  render(
    <ul>
      <QuestionCard
        entry={entry}
        collapseAnswers
        categories={[]}
        selected={false}
        disabled={false}
        onToggleSelected={vi.fn()}
        onToggleBookmark={vi.fn()}
        onToggleResolved={vi.fn()}
        onDelete={vi.fn()}
        onFile={vi.fn()}
        onUnfile={vi.fn()}
        onCreateAndFile={vi.fn()}
      />
    </ul>
  );
  expect(screen.getByTestId("question-stem")).toHaveTextContent("What does node_2 read?");
  expect(screen.getByText("The previous messages").closest("details")).toBeNull();
  expect(screen.queryByText(/Your pick/)).not.toBeInTheDocument();
  expect(screen.getByText("Fields are merged.")).not.toBeVisible();
  expect(screen.getByRole("link", { name: "Original Session" })).toHaveAttribute(
    "href",
    "/learning/mastery/path-a/sessions/session-a"
  );
  await userEvent.click(screen.getByText("Answer and explanation"));
  await waitFor(() => expect(screen.getByText(/Your pick/)).toBeVisible());
  expect(screen.getByText("Fields are merged.")).toBeVisible();
});

it("shows independent provenance without inventing an original-session link", () => {
  const entry = {
    id: 2,
    question: "Imported question",
    question_type: "short",
    options: {},
    correct_answer: "A",
    user_answer: "B",
    result: "incorrect",
    source: "import",
    origin_type: "external_import",
    origin_ref: "practice-import:receipt-1",
    session_id: "",
    session_title: "",
    material_title: "lesson.csv",
    categories: [],
    created_at: 100,
    updated_at: 100,
  } as unknown as NotebookEntry;
  render(
    <ul>
      <QuestionCard
        entry={entry}
        categories={[]}
        selected={false}
        disabled={false}
        onToggleSelected={vi.fn()}
        onToggleBookmark={vi.fn()}
        onToggleResolved={vi.fn()}
        onDelete={vi.fn()}
        onFile={vi.fn()}
        onUnfile={vi.fn()}
        onCreateAndFile={vi.fn()}
      />
    </ul>
  );

  expect(screen.queryByRole("link", { name: "Original Session" })).not.toBeInTheDocument();
  expect(screen.getByText("lesson.csv")).toBeVisible();
});

it("keeps legacy Partner notebook entries readable without a synthetic chat link", () => {
  const entry = {
    id: 3,
    question: "A Partner question",
    question_type: "short",
    options: {},
    correct_answer: "A",
    user_answer: "B",
    result: "incorrect",
    source: "partner_chat",
    origin_type: "conversation",
    origin_ref: "partner-notebook:p1:admin",
    session_id: "partner-notebook:p1:admin",
    session_title: "Tutor (Partner)",
    categories: [],
    created_at: 100,
    updated_at: 100,
  } as unknown as NotebookEntry;
  render(
    <ul>
      <QuestionCard
        entry={entry}
        categories={[]}
        selected={false}
        disabled={false}
        onToggleSelected={vi.fn()}
        onToggleBookmark={vi.fn()}
        onToggleResolved={vi.fn()}
        onDelete={vi.fn()}
        onFile={vi.fn()}
        onUnfile={vi.fn()}
        onCreateAndFile={vi.fn()}
      />
    </ul>
  );

  expect(screen.queryByRole("link", { name: "Tutor (Partner)" })).not.toBeInTheDocument();
  expect(screen.getByText("Tutor (Partner)")).toBeVisible();
});

it("switches metrics and charts without losing the selected view and exposes exact daily values", async () => {
  const { rerender } = render(<PracticeInsights revision={0} />);
  await screen.findByText("Mastery Path");
  fireEvent.click(screen.getByRole("button", { name: /New mistakes/ }));
  expect(replace.mock.calls.at(-1)?.[0]).toContain(
    "view=mistakes&stats_metric=mistakes"
  );
  query += "&stats_metric=mistakes";
  rerender(<PracticeInsights revision={0} />);
  expect(screen.queryByText("Book")).not.toBeInTheDocument();
  expect(screen.getByText("100%")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Bar chart" }));
  expect(replace.mock.calls.at(-1)?.[0]).toContain("stats_chart=bars");
  await userEvent.click(screen.getByText("View daily data"));
  expect(within(screen.getByRole("table")).getByText("2026-09-18")).toBeVisible();
  expect(api.getPracticeAnalytics).toHaveBeenCalledWith("", 30, undefined);
});

it("shows an error and permits retry instead of presenting failed data as zero", async () => {
  vi.mocked(api.getPracticeAnalytics).mockRejectedValueOnce(new Error("Offline"));
  render(<PracticeInsights revision={0} />);
  expect(await screen.findByRole("alert")).toHaveTextContent("Offline");
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  await screen.findByText("Mastery Path");
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});

it("renders North Star delayed retention, transfer pass rate, FSRS calibration & local A/B controls (R65 P0.2)", async () => {
  vi.mocked(api.getPracticeAnalytics).mockResolvedValueOnce({
    ...report,
    north_star: {
      delayed_retention: {
        samples: 8,
        hits: 7,
        rate_pct: 87.5,
        sufficient_samples: true,
        buckets: [
          { key: "1_3d", label: "1–3d", samples: 3, hits: 3, rate_pct: 100 },
          { key: "4_14d", label: "4–14d", samples: 3, hits: 2, rate_pct: 66.7 },
          { key: "gt_14d", label: ">14d", samples: 2, hits: 2, rate_pct: 100 },
        ],
      },
      transfer_mastery: { samples: 4, passed: 3, rate_pct: 75, sufficient_samples: true },
      scheduler_calibration: {
        samples: 8,
        log_loss: 0.342,
        expected_calibration_error: 0.06,
        sufficient_samples: true,
        bins: [
          { label: "<50%", samples: 1, predicted_avg_pct: 40, actual_avg_pct: 0 },
          { label: "50–70%", samples: 2, predicted_avg_pct: 62, actual_avg_pct: 50 },
          { label: "70–85%", samples: 2, predicted_avg_pct: 79, actual_avg_pct: 100 },
          { label: "85–100%", samples: 3, predicted_avg_pct: 91, actual_avg_pct: 100 },
        ],
      },
      experiments: [
        {
          experiment_id: "exp_fire_credit",
          title_zh: "FIRe 先修隐式复习对照",
          title_en: "FIRe Implicit Prerequisite Credit",
          treatment_label_zh: "开启 FIRe",
          treatment_label_en: "FIRe On",
          control_label_zh: "对照",
          control_label_en: "Control",
          enabled: true,
          override: "auto",
          treatment: { kcs: 2, delayed_samples: 4, delayed_rate_pct: 75, transfer_samples: 2, transfer_rate_pct: 100 },
          control: { kcs: 2, delayed_samples: 4, delayed_rate_pct: 50, transfer_samples: 2, transfer_rate_pct: 50 },
          sufficient_samples: false,
        },
      ],
    },
  });
  render(<PracticeInsights revision={0} />);
  expect(await screen.findByTestId("practice-north-star-panel")).toBeInTheDocument();
  expect(screen.getByTestId("north-star-delayed-retention")).toHaveTextContent("88%");
  expect(screen.getByTestId("north-star-transfer-mastery")).toHaveTextContent("75%");
  expect(screen.getByTestId("north-star-scheduler-calibration")).toHaveTextContent("Prediction error 0.342");
  expect(screen.getByTestId("fsrs-calibration-chart")).toBeInTheDocument();
  fireEvent.change(screen.getByTestId("local-ab-override-exp_fire_credit"), {
    target: { value: "treatment" },
  });
  await waitFor(() =>
    expect(api.updateLocalExperiment).toHaveBeenCalledWith(
      "exp_fire_credit",
      { override: "treatment", enabled: false },
      undefined
    )
  );
});

it("renders Personalized FSRS-5 Log-Loss strip + 1-click reset & statistically honest Bayesian A/B (R66 P1.1)", async () => {
  vi.mocked(api.getPersonalizedFsrsProfile).mockResolvedValueOnce({
    active: true,
    valid_reviews: 425,
    min_reviews_required: 400,
    weights: Array.from({ length: 19 }, (_, i) => i * 0.1),
    default_holdout_log_loss: 0.5812,
    personalized_holdout_log_loss: 0.4491,
    fitted_at: 1770000100,
    easy_days: null,
    hard_misuse_drift: null,
  });
  vi.mocked(api.resetPersonalizedFsrsProfile).mockResolvedValueOnce({
    active: false,
    valid_reviews: 425,
    min_reviews_required: 400,
    weights: Array.from({ length: 19 }, (_, i) => i * 0.1),
    default_holdout_log_loss: 0.5812,
    personalized_holdout_log_loss: 0.4491,
    fitted_at: 1770000100,
    easy_days: null,
    hard_misuse_drift: null,
  });
  vi.mocked(api.getPracticeAnalytics).mockResolvedValueOnce({
    ...report,
    north_star: {
      delayed_retention: {
        samples: 70,
        hits: 55,
        rate_pct: 78.6,
        sufficient_samples: true,
        buckets: [],
      },
      transfer_mastery: { samples: 12, passed: 9, rate_pct: 75, sufficient_samples: true },
      scheduler_calibration: {
        samples: 70,
        log_loss: 0.449,
        expected_calibration_error: 0.04,
        sufficient_samples: true,
        bins: [],
      },
      experiments: [
        {
          experiment_id: "exp_fire_credit",
          title_zh: "FIRe 先修隐式复习对照",
          title_en: "FIRe Implicit Prerequisite Credit",
          treatment_label_zh: "开启 FIRe",
          treatment_label_en: "FIRe On",
          control_label_zh: "对照",
          control_label_en: "Control",
          enabled: true,
          override: "auto",
          treatment: { kcs: 6, delayed_samples: 36, delayed_hits: 31, delayed_rate_pct: null, transfer_samples: 0, transfer_rate_pct: null },
          control: { kcs: 6, delayed_samples: 34, delayed_hits: 18, delayed_rate_pct: null, transfer_samples: 0, transfer_rate_pct: null },
          min_samples_per_arm: 30,
          posterior_prob_treatment_better_pct: 99.4,
          sufficient_samples: true,
        },
        {
          experiment_id: "exp_try_first_coach",
          title_zh: "先试后教微引导对照",
          title_en: "Try-First Coaching",
          treatment_label_zh: "开启",
          treatment_label_en: "On",
          control_label_zh: "对照",
          control_label_en: "Control",
          enabled: true,
          override: "auto",
          treatment: { kcs: 2, delayed_samples: 14, delayed_hits: 12, delayed_rate_pct: null, transfer_samples: 0, transfer_rate_pct: null },
          control: { kcs: 2, delayed_samples: 11, delayed_hits: 4, delayed_rate_pct: null, transfer_samples: 0, transfer_rate_pct: null },
          min_samples_per_arm: 30,
          posterior_prob_treatment_better_pct: null,
          sufficient_samples: false,
        },
      ],
    },
  });

  render(<PracticeInsights revision={0} />);
  const strip = await screen.findByTestId("personalized-fsrs-strip");
  expect(strip).toHaveTextContent("Review pace tailored to your memory");
  expect(strip).toHaveTextContent("425");
  expect(strip.textContent ?? "").not.toMatch(/log[- ]?loss/i);

  const bayesian = screen.getByTestId("ab-bayesian-verdict-exp_fire_credit");
  expect(bayesian).toHaveTextContent("99%");

  const insuff = screen.getByTestId("ab-insufficient-evidence-exp_try_first_coach");
  expect(insuff).toHaveTextContent("30");
  expect(insuff.textContent ?? "").not.toContain("%");

  fireEvent.click(screen.getByTestId("personalized-fsrs-reset-btn"));
  await waitFor(() => expect(api.resetPersonalizedFsrsProfile).toHaveBeenCalledTimes(1));
});
