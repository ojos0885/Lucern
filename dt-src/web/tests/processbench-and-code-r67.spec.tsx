import React from "react";
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { SubjectiveRubricGradeCard } from "@/components/learning/practice/SubjectiveRubricGradeCard";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) => {
      if (key === "closedLoop.rubricScoreBadge") return `${opts?.earned}/${opts?.max}`;
      if (key === "closedLoop.rubricEarliestError") return `Step ${opts?.step} broken`;
      return key;
    },
    i18n: { language: "zh" },
  }),
}));

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => <span>{content}</span>,
}));

describe("Round 67 P1.1: ProcessBench step verdicts & Python sandbox counterexample UI", () => {
  it("renders green valid prefix steps, red earliest error step, and muted unverified downstream steps", () => {
    render(
      <SubjectiveRubricGradeCard
        result={{
          entry_id: 12,
          passed: false,
          grading_mode: "symbolic_partial",
          score_earned: 5,
          score_max: 10,
          score_ratio: 0.5,
          transcribed_steps: ["2x + 5 = 17", "2x = 22", "x = 11"],
          step_verdicts: [
            { index: 1, text: "2x + 5 = 17", status: "valid", hint: "" },
            { index: 2, text: "2x = 22", status: "error", hint: "核对移项正负号" },
            { index: 3, text: "x = 11", status: "unverified", hint: "待先修正第 2 步" },
          ],
          rubric_items: [
            { criterion: "前序推导", points: 6, earned: 5, hit: true, comment: "第 1 步正确" },
            { criterion: "第 2 步跃迁", points: 4, earned: 0, hit: false, comment: "移项符号错误" },
          ],
          earliest_error_step: 2,
          earliest_error_text: "2x = 22",
          error_category: "algebra_slip",
          bug_tag: "第 2 步等价变形失误",
          feedback_summary: "前 1 步正确，请检查第 2 步移项符号。",
        }}
      />
    );

    expect(screen.getByTestId("process-bench-step-card")).toBeTruthy();
    expect(screen.getByTestId("process-step-1-valid")).toBeTruthy();
    expect(screen.getByTestId("process-step-2-error")).toBeTruthy();
    expect(screen.getByTestId("process-step-3-unverified")).toBeTruthy();
  });

  it("renders Python sandbox failing counterexample and rubric key-point checklist pills", () => {
    render(
      <SubjectiveRubricGradeCard
        result={{
          entry_id: 19,
          passed: false,
          grading_mode: "code_unit_test",
          score_earned: 3,
          score_max: 10,
          score_ratio: 0.3,
          transcribed_steps: [],
          code_counterexample: {
            input: "max_subarray_sum([-3, -1, -2])",
            expected: "-1",
            actual: "0",
          },
          key_point_checklist: ["处理全负数边界", "状态转移方程正确"],
          rubric_items: [
            { criterion: "AST 安全", points: 3, earned: 3, hit: true, comment: "OK" },
            { criterion: "边界单测", points: 7, earned: 0, hit: false, comment: "全负数失败" },
          ],
          earliest_error_step: 1,
          earliest_error_text: "max_subarray_sum([-3, -1, -2])",
          error_category: "premise_misuse",
          bug_tag: "边界单测未通过",
          feedback_summary: "全负数用例失败",
        }}
      />
    );

    expect(screen.getByTestId("code-unit-test-badge")).toBeTruthy();
    const ceBox = screen.getByTestId("code-counterexample-box");
    expect(ceBox.textContent).toContain("max_subarray_sum([-3, -1, -2])");
    expect(ceBox.textContent).toContain("-1");
    expect(ceBox.textContent).toContain("0");
    expect(screen.getByTestId("rubric-checklist-pills")).toBeTruthy();
  });
});
