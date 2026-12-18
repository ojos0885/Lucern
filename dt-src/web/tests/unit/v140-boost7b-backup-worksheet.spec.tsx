import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import LearningBackupSection from "@/features/settings/sections/LearningBackupSection";
import {
  WorksheetPreview,
  estimateA4WorksheetPages,
} from "@/components/learning/practice/export/WorksheetPreview";
import type { PracticeExportRow } from "@/lib/practice-export-api";

const apiMocks = vi.hoisted(() => ({
  apiFetch: vi.fn(),
  desktopBackup: vi.fn(() => null),
  translations: null as Record<string, string> | null,
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) => {
      const fromMap = apiMocks.translations?.[key];
      let value =
        typeof fromMap === "string"
          ? fromMap
          : typeof opts?.defaultValue === "string"
            ? opts.defaultValue
            : key;
      if (opts) {
        for (const [k, v] of Object.entries(opts)) {
          if (k === "defaultValue") continue;
          value = value.replaceAll(`{{${k}}}`, String(v));
        }
      }
      return value;
    },
    i18n: {
      language: "zh-CN",
      exists: (key: string) => Boolean(apiMocks.translations && key in apiMocks.translations),
    },
  }),
}));

vi.mock("@/lib/api", () => ({
  apiUrl: (path: string) => path,
  apiFetch: (...args: unknown[]) => apiMocks.apiFetch(...args),
}));

vi.mock("@/lib/desktop-picker", () => ({
  desktopBackup: () => apiMocks.desktopBackup(),
}));

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => <div data-testid="md-content">{content}</div>,
}));

vi.mock("@/shared/ui/InlineMathText", () => ({
  InlineMathText: ({ text }: { text: string }) => <span>{text}</span>,
}));

function makeJsonResponse(body: unknown, ok = true, status = 200) {
  return {
    ok,
    status,
    json: async () => body,
  };
}

function buildRows(count: number, questionType = "short_answer"): PracticeExportRow[] {
  return Array.from({ length: count }, (_, idx) => {
    const options: Record<string, string> =
      questionType === "single_choice"
        ? { A: "叶绿体", B: "线粒体", C: "液泡", D: "细胞壁" }
        : {};
    return {
      id: idx + 1,
      question: `第 ${idx + 1} 题：请写出光合作用反应方程并说明叶绿体与线粒体的区别。`,
      question_type: questionType,
      options,
      correct_answer: "A",
      explanation: "光合作用在叶绿体中进行，呼吸作用主要在线粒体中进行。",
      user_answer: "B",
      kc_tag: "j_bio.u02.t02.s2",
      citation: `初中生物 · p.${idx + 10}`,
      lapses: 2,
      is_mistake: true,
    };
  });
}

describe("v1.4.0 Boost #7B: LearningBackupSection 7-Snapshot Rolling Time Machine", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    apiMocks.desktopBackup.mockReturnValue(null);
    apiMocks.translations = null;
  });

  afterEach(() => {
    cleanup();
  });

  it("renders up to 7 rolling snapshots with protection timestamp, record summary, and inline restore confirmation", async () => {
    const baseEpoch = 1_765_000_000;
    const snapshots = Array.from({ length: 9 }, (_, i) => ({
      snapshot_id: `snap-20261218-000${9 - i}`,
      filename: `snap-20261218-000${9 - i}.sqlite3`,
      created_at: baseEpoch - i * 3600,
      size_bytes: 2 * 1024 * 1024 + i * 1024,
      total_records: 420 - i * 10,
      record_counts: { notes: 120, reviews: 300 - i * 10 },
      integrity_ok: i !== 6,
    }));

    const backups = snapshots.map((s, idx) => ({
      file: s.filename,
      size_bytes: s.size_bytes,
      modified_at: s.created_at,
      state: idx === 6 ? "unreadable" : "ready",
      entries: 42,
    }));

    apiMocks.apiFetch.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url.endsWith("/list")) {
        return makeJsonResponse({
          backups,
          time_machine: {
            max_snapshots: 7,
            last_protected_at: baseEpoch,
            snapshots,
          },
        });
      }
      if (url.endsWith("/restore")) {
        const parsed = JSON.parse(String(init?.body || "{}"));
        const targetId = parsed.snapshot_id ?? parsed.file;
        return makeJsonResponse({
          ok: true,
          file: targetId,
          problems: [],
          lines: [],
          restored_to: `/tmp/restore-drill/${targetId}`,
          verification: {
            verified_files: 12,
            verified_databases: 3,
            source_version: "1.4.0",
          },
        });
      }
      return makeJsonResponse({});
    });

    render(<LearningBackupSection />);

    await waitFor(() => {
      expect(screen.getByTestId("time-machine-snapshot-list")).toBeTruthy();
    });

    // Strictly caps display to 7 rolling snapshots
    expect(screen.getByTestId("time-machine-count").textContent).toContain("7 / 7");
    expect(screen.getAllByTestId(/^time-machine-row-/)).toHaveLength(7);
    expect(screen.getByTestId("time-machine-last-protected").textContent).toContain("上次自动保护");
    expect(screen.getByTestId("time-machine-summary").textContent).toContain("420");

    // Unreadable snapshot (#6) has its restore button disabled
    const brokenBtn = screen.getByTestId("time-machine-restore-btn-6") as HTMLButtonElement;
    expect(brokenBtn.disabled).toBe(true);

    // Click restore on snapshot #1 -> opens inline confirmation dialog (no API call yet)
    const restoreBtn1 = screen.getByTestId("time-machine-restore-btn-1") as HTMLButtonElement;
    expect(restoreBtn1.disabled).toBe(false);
    fireEvent.click(restoreBtn1);

    const confirmBox = screen.getByTestId("time-machine-restore-confirm");
    expect(confirmBox.textContent).toContain("snap-20261218-0008.sqlite3");
    expect(confirmBox.textContent).toContain("pre-restore");

    // Cancel dismisses dialog without triggering restore POST
    fireEvent.click(screen.getByTestId("time-machine-cancel-restore-btn"));
    expect(screen.queryByTestId("time-machine-restore-confirm")).toBeNull();
    expect(apiMocks.apiFetch).toHaveBeenCalledTimes(1);

    // Open again and Confirm -> posts target snapshot_id to /time-machine/restore
    fireEvent.click(restoreBtn1);
    fireEvent.click(screen.getByTestId("time-machine-confirm-restore-btn"));

    await waitFor(() => {
      const postCalls = apiMocks.apiFetch.mock.calls.filter(([u]) =>
        String(u).endsWith("/time-machine/restore"),
      );
      expect(postCalls).toHaveLength(1);
      expect(JSON.parse(String(postCalls[0][1]?.body))).toEqual({
        snapshot_id: "snap-20261218-0008",
      });
    });

    await waitFor(() => {
      expect(screen.getByRole("status").textContent).toContain("恢复演练通过");
    });
  });

  it("handles non-JSON restore errors gracefully without SyntaxError and uses distinct row vs summary i18n keys", async () => {
    apiMocks.translations = {
      "learningBackup.timeMachine.recordSummary": "已守护 {{count}} 条学习记录",
      "learningBackup.timeMachine.rowRecords": "{{count}} 条记录",
    };
    apiMocks.apiFetch.mockImplementation(async (url: string) => {
      if (url.endsWith("/list")) {
        return makeJsonResponse({
          backups: [],
          time_machine: {
            max_snapshots: 7,
            last_protected_at: 1_765_000_000,
            snapshots: [
              {
                snapshot_id: "snap-1",
                filename: "snap-1.sqlite3",
                created_at: 1_765_000_000,
                size_bytes: 1024 * 64,
                total_records: 88,
                integrity_ok: true,
              },
            ],
          },
        });
      }
      if (url.endsWith("/restore")) {
        return {
          ok: false,
          status: 502,
          json: async () => {
            throw new SyntaxError("Unexpected token <");
          },
        };
      }
      return makeJsonResponse({});
    });

    render(<LearningBackupSection />);
    await waitFor(() => {
      expect(screen.getByTestId("time-machine-row-0")).toBeTruthy();
    });
    expect(screen.getByTestId("time-machine-summary").textContent).toBe("已守护 88 条学习记录");
    expect(screen.getByTestId("time-machine-row-0").textContent).toContain("88 条记录");
    expect(screen.getByTestId("time-machine-row-0").textContent).not.toContain("已守护 88 条学习记录");

    fireEvent.click(screen.getByTestId("time-machine-restore-btn-0"));
    fireEvent.click(screen.getByTestId("time-machine-confirm-restore-btn"));

    await waitFor(() => {
      expect(screen.getByRole("alert").textContent).toContain("Request failed (502)");
    });
  });
});

describe("v1.4.0 Boost #7B: WorksheetPreview A4 Visual Pagination Dashed Guides", () => {
  beforeEach(() => {
    apiMocks.translations = null;
  });

  afterEach(() => {
    cleanup();
  });

  it("estimates multiple A4 pages cleanly and tracks boundary shifts and oversized warnings", () => {
    const rows = buildRows(7, "short_answer");
    const plan = estimateA4WorksheetPages(rows);
    expect(plan.blankPages.length).toBeGreaterThanOrEqual(2);
    expect(plan.answerPages.length).toBeGreaterThanOrEqual(1);
    expect(plan.totalPages).toBe(plan.blankPages.length + plan.answerPages.length);
    expect(plan.protectedSplitsCount).toBeGreaterThanOrEqual(1);
    expect(plan.oversizedQuestionIds).toEqual([]);

    // Oversized single question triggers cross-page overflow warning
    const hugeRow: PracticeExportRow = {
      ...rows[0],
      id: 999,
      question: "超长综合解答题\n".repeat(45),
    };
    const hugePlan = estimateA4WorksheetPages([hugeRow]);
    expect(hugePlan.oversizedQuestionIds).toEqual([999]);

    // Multi-paragraph question with long wrapped paragraphs accounts for per-paragraph wrapping
    const multiParaRow: PracticeExportRow = {
      ...rows[0],
      id: 998,
      question: `${"甲".repeat(140)}\n${"乙".repeat(10)}\n${"丙".repeat(10)}`,
    };
    const multiParaPlan = estimateA4WorksheetPages([multiParaRow]);
    expect(multiParaPlan.blankPages[0].rows[0].estimatedHeightMm).toBeGreaterThanOrEqual(90);
  });

  it("renders A4 dashed frames, page numbers, break lines, and toggles them cleanly while keeping print:hidden", () => {
    const rows = buildRows(6, "short_answer");
    const onPrint = vi.fn();

    render(
      <WorksheetPreview
        deckName="初中生物错题 A4 卷"
        worksheetRows={rows}
        triggerIsolatedPrint={onPrint}
      />,
    );

    const preview = screen.getByTestId("worksheet-print-preview");
    expect(preview.getAttribute("data-a4-guides")).toBe("on");

    // Summary bar, anti-split badge, page indicators, and dashed page break lines visible
    expect(screen.getByTestId("worksheet-a4-summary").textContent).toContain("210×297mm");
    expect(screen.getByTestId("worksheet-page-split-guard-badge").textContent).toContain(
      "break-inside: avoid",
    );

    const indicators = screen.getAllByTestId("worksheet-a4-page-indicator");
    expect(indicators.length).toBeGreaterThanOrEqual(3);
    expect(indicators[0].textContent).toMatch(/第\s*1\s*\/\s*\d+\s*页/);
    expect(indicators[0].className).toContain("print:hidden");

    const breakLines = screen.getAllByTestId("worksheet-a4-page-break-line");
    expect(breakLines.length).toBeGreaterThanOrEqual(1);
    expect(breakLines[0].className).toContain("print:hidden");

    // Toggle A4 dashed guides OFF
    const toggleBtn = screen.getByTestId("worksheet-a4-guides-toggle");
    expect(toggleBtn.getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(toggleBtn);

    expect(toggleBtn.getAttribute("aria-pressed")).toBe("false");
    expect(preview.getAttribute("data-a4-guides")).toBe("off");
    expect(screen.queryAllByTestId("worksheet-a4-page-indicator")).toHaveLength(0);
    expect(screen.queryAllByTestId("worksheet-a4-page-break-line")).toHaveLength(0);

    // Toggle back ON restores guides
    fireEvent.click(toggleBtn);
    expect(screen.getAllByTestId("worksheet-a4-page-indicator").length).toBeGreaterThanOrEqual(3);

    // Print action still fires cleanly
    fireEvent.click(screen.getByTestId("worksheet-print-now-btn"));
    expect(onPrint).toHaveBeenCalledTimes(1);
  });

  it("renders oversized question warning badge when an item exceeds one A4 sheet", () => {
    const hugeRow: PracticeExportRow = {
      ...buildRows(1, "short_answer")[0],
      id: 777,
      question: "这是一道超长推导与材料阅读题，需要多段分析。\n".repeat(42),
    };

    render(
      <WorksheetPreview
        deckName="超长题测试卷"
        worksheetRows={[hugeRow]}
        triggerIsolatedPrint={() => {}}
      />,
    );

    expect(screen.getByTestId("worksheet-oversized-warning-777")).toBeTruthy();
    expect(screen.getByTestId("worksheet-page-split-guard-badge").textContent).toContain("预警");
  });

  it("uses distinct i18n keys for per-item vs summary oversized warnings and detects oversized answer explanations", () => {
    apiMocks.translations = {
      "worksheet.a4Preview.oversizedWarning": "预警：{{count}} 道超长题可能跨页溢出",
      "worksheet.a4Preview.oversizedItemWarning": "单题较长，可能超出单页 A4",
    };
    const hugeRow: PracticeExportRow = {
      ...buildRows(1, "short_answer")[0],
      id: 888,
      question: "超长综合题干。\n".repeat(42),
      explanation: "超长标准解析推导步骤，含多阶段分析。".repeat(120),
    };

    const plan = estimateA4WorksheetPages([hugeRow]);
    expect(plan.oversizedQuestionIds).toEqual([888]);

    render(
      <WorksheetPreview
        deckName="i18n 键分离测试卷"
        worksheetRows={[hugeRow]}
        triggerIsolatedPrint={() => {}}
      />,
    );

    const itemBadge = screen.getByTestId("worksheet-oversized-warning-888");
    expect(itemBadge.textContent).toContain("单题较长，可能超出单页 A4");
    expect(itemBadge.textContent).not.toContain("{{count}}");
    expect(screen.getByTestId("worksheet-answer-oversized-warning-888")).toBeTruthy();
    expect(screen.getByTestId("worksheet-page-split-guard-badge").textContent).toContain("预警：1 道超长题可能跨页溢出");
  });
});
