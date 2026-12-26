import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { writePrincipalLocal } from "@/lib/principal-storage";
import { updateRecoveryPrincipal } from "@/lib/recovery-principal";

afterEach(() => {
  cleanup();
  updateRecoveryPrincipal(null);
});

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (k: string, opts?: Record<string, unknown>) =>
      (typeof opts?.defaultValue === "string" ? opts.defaultValue : null) || k,
    i18n: { language: "en" },
  }),
}));

vi.mock("@/lib/notifications", () => ({ notify: vi.fn() }));
vi.mock("@/lib/workspace-scope", () => ({ scopedUrl: (u: string) => u, activeWorkspaceId: () => "exam" }));
vi.mock("@/lib/desktop-picker", () => ({
  hasDesktopFilePicker: () => false,
  pickDesktopFile: vi.fn(),
}));
vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => <div>{content}</div>,
}));

const analyzeExamTriageMock = vi.fn();
const applyExamBleedingStopMock = vi.fn();
const buildExamCramQueueMock = vi.fn();
const fetchCardInboxOverviewMock = vi.fn();
const suspendLeechCardMock = vi.fn();

vi.mock("@/lib/r82-batch1-api", () => ({
  analyzeExamTriage: (p: unknown) => analyzeExamTriageMock(p),
  applyExamBleedingStop: (p: unknown) => applyExamBleedingStopMock(p),
  buildExamCramQueue: (p: unknown) => buildExamCramQueueMock(p),
  fetchCardInboxOverview: () => fetchCardInboxOverviewMock(),
  suspendLeechCard: (id: number) => suspendLeechCardMock(id),
  splitLeechCard: vi.fn(),
}));

import { ExamTriageAndLeechPanel } from "@/components/learning/practice/ExamTriageAndLeechPanel";
import { CockpitSmartNextAction } from "@/components/learning/CockpitSmartNextAction";

describe("R84.1 Exam Rescue & Cockpit Smart Next Action", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    window.localStorage.clear();
  });

  it("ExamTriageAndLeechPanel auto-surfaces 1-Click Rescue Strip on exam overload and supports batch leech suspend", async () => {
    fetchCardInboxOverviewMock.mockResolvedValue({
      pending_count: 0,
      today_active_count: 5,
      daily_soft_cap: 25,
      over_daily_soft_cap: false,
      advisory: "",
      leech_count: 2,
      leeches: [
        { entry_id: 101, question: "Leech 1", lapses: 5, review_count: 8, material_title: "ML" },
        { entry_id: 102, question: "Leech 2", lapses: 6, review_count: 9, material_title: "ML" },
      ],
    });
    analyzeExamTriageMock.mockResolvedValue({
      exam_date: "2026-12-01",
      days_left: 5,
      avg_exam_readiness_pct: 52,
      counts: { critical: 8, at_risk: 6, safe: 10, high_risk_total: 14 },
      workload: { required_daily_minutes: 60, overload_ratio: 2.0, focus_cram_limit: 20 },
      actions: [],
      zero_token: true,
    });
    applyExamBleedingStopMock.mockResolvedValue({ recommended_desired_retention: 0.8 });
    buildExamCramQueueMock.mockResolvedValue({ entry_ids: [1, 2, 3] });
    suspendLeechCardMock.mockResolvedValue({ ok: true });

    const onStartCram = vi.fn();
    render(
      <ExamTriageAndLeechPanel
        initialExamDate="2026-12-01"
        onStartCramSession={onStartCram}
      />,
    );

    expect(await screen.findByTestId("exam-triage-auto-rescue-banner")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("exam-triage-oneclick-rescue-btn"));
    await waitFor(() => {
      expect(applyExamBleedingStopMock).toHaveBeenCalledTimes(1);
      expect(buildExamCramQueueMock).toHaveBeenCalledTimes(1);
      expect(onStartCram).toHaveBeenCalledWith([1, 2, 3]);
    });

    fireEvent.click(screen.getByTestId("leech-batch-suspend-btn"));
    await waitFor(() => {
      expect(suspendLeechCardMock).toHaveBeenCalledTimes(2);
    });
  });

  it("reloads once after pausing new cards without starting a drill", async () => {
    const onChanged = vi.fn();
    const plan = {
      exam_date: "2026-12-01",
      total_active_cards: 12,
      counts: { critical: 12, at_risk: 0, safe: 0, high_risk_total: 12 },
      workload: { required_daily_minutes: 35, overload_ratio: 1.16, overloaded: true, focus_cram_limit: 12 },
      actions: [],
    };
    fetchCardInboxOverviewMock.mockResolvedValue({ leech_count: 0, leeches: [] });
    analyzeExamTriageMock.mockResolvedValueOnce(plan).mockResolvedValueOnce({
      ...plan,
      workload: { ...plan.workload, overloaded: false },
    });
    applyExamBleedingStopMock.mockResolvedValue({ recommended_desired_retention: 0.85 });
    render(<ExamTriageAndLeechPanel initialExamDate={plan.exam_date} onChanged={onChanged} />);
    fireEvent.click(screen.getByTestId("exam-triage-toggle"));
    fireEvent.click(await screen.findByTestId("exam-triage-stop-bleeding-btn"));
    await waitFor(() => expect(analyzeExamTriageMock).toHaveBeenCalledTimes(2));
    expect(applyExamBleedingStopMock).toHaveBeenCalledTimes(1);
    expect(buildExamCramQueueMock).not.toHaveBeenCalled();
    expect(onChanged).toHaveBeenCalledTimes(1);
    expect(await screen.findByTestId("exam-triage-launch-cram-btn")).toBeVisible();
    expect(screen.queryByTestId("exam-triage-stop-bleeding-btn")).toBeNull();
  });

  it("CockpitSmartNextAction prioritizes imminent exam rescue over due reviews and reading resume", () => {
    const soon = new Date(Date.now() + 4 * 86_400_000).toISOString().slice(0, 10);
    updateRecoveryPrincipal({ enabled: true, authenticated: true, user_id: "learner-a" });
    writePrincipalLocal("dt.examTriage.prefs", JSON.stringify({ examDate: soon, dailyMinutes: 30 }));
    render(
      <CockpitSmartNextAction
        attentionCount={12}
        dueMistakesCount={8}
        estimatedMinutes={20}
        resumeCard={{ title: "Textbook Ch.4", href: "/learning/reading/rw1", subtitle: "p.4" }}
      />,
    );
    const bar = screen.getByTestId("cockpit-smart-next-action");
    expect(bar).toHaveAttribute("data-recommendation-kind", "exam");
  });
});
