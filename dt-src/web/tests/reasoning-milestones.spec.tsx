import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import ModelThinkingCard from "@/components/common/ModelThinkingCard";
import {
  extractReasoningMilestones,
  extractTraceAndReasoningMilestones,
} from "@/lib/reasoning-milestones";
import { initI18n } from "@/i18n/init";

initI18n("en");
vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => <p>{content}</p>,
}));

describe("extractReasoningMilestones & ModelThinkingCard milestone rail", () => {
  it("extracts concise structured milestones with live in_progress -> done status transitions", () => {
    const raw = [
      "**分析题干与已知条件**：先确认目标函数是乘积形式。",
      "**拆分乘积法则与链式法则**：注意指数函数求导系数。",
      "**核对边界条件并组织引导问题**：不直接剧透最终结果。",
    ].join("\n");

    const streaming = extractReasoningMilestones(raw, { closed: false });
    expect(streaming).toHaveLength(3);
    expect(streaming[0]).toMatchObject({ label: "分析题干与已知条件", status: "done" });
    expect(streaming[1]).toMatchObject({ label: "拆分乘积法则与链式法则", status: "done" });
    expect(streaming[2]).toMatchObject({ label: "核对边界条件并组织引导问题", status: "in_progress" });

    const done = extractReasoningMilestones(raw, { closed: true });
    expect(done.every((m) => m.status === "done")).toBe(true);
  });

  it("distills multi-paragraph prose reasoning and filters meta-guardrail chatter", () => {
    const raw = [
      "我们需要回答中文。需要遵守护栏。",
      "首先检索 Apple FY2024 10-K 合并利润表与资产负债表数据。",
      "接下来核对净利润 93,736 million 与基本每股收益 6.11 的单位差异。",
      "最后用总资产减去总负债验算股东权益总额。",
    ].join("\n\n");

    const milestones = extractReasoningMilestones(raw, { closed: false });
    expect(milestones.length).toBe(3);
    expect(milestones.some((m) => m.label.includes("回答中文"))).toBe(false);
    expect(milestones[0].status).toBe("done");
    expect(milestones[2].status).toBe("in_progress");
  });

  it("renders minimalist milestone rail while folded and hides it when raw reasoning is opened", () => {
    const raw = [
      "1. Parse the SEC 10-K balance sheet tables",
      "2. Cross-check Net Income and Basic EPS units",
      "3. Reconcile total assets minus total liabilities",
    ].join("\n");

    const { container } = render(<ModelThinkingCard content={raw} closed={false} />);
    const rail = screen.getByTestId("reasoning-milestone-rail");
    expect(rail).toBeVisible();
    const rows = rail.querySelectorAll("li");
    expect(rows).toHaveLength(3);
    expect(rows[0]).toHaveAttribute("data-milestone-status", "done");
    expect(rows[1]).toHaveAttribute("data-milestone-status", "done");
    expect(rows[2]).toHaveAttribute("data-milestone-status", "in_progress");

    const details = container.querySelector("details")!;
    details.open = true;
    fireEvent(details, new Event("toggle"));
    expect(screen.queryByTestId("reasoning-milestone-rail")).toBeNull();
  });

  it("fuses tool trace events with <think> milestones and elapsed durations in v2", () => {
    const events = [
      { type: "tool_call", tool: "search_material", timestamp: 1000 },
      { type: "tool_result", tool: "search_material", timestamp: 1000.6 },
      { type: "tool_call", tool: "read_material", timestamp: 1000.7, metadata: { locator: 19 } },
      { type: "tool_result", tool: "read_material", timestamp: 1001.5, metadata: { locator: 19 } },
    ];
    const raw = [
      "**核对第 19 页原文定理条件**：验证假设是否完整。",
      "**组织直观解释与公式推导**：按结论先行结构输出。",
    ].join("\n");

    const fused = extractTraceAndReasoningMilestones(events, raw, {
      closed: false,
      language: "zh",
    });
    expect(fused.some((m) => m.kind === "tool" && m.label.includes("19") && m.durationLabel === "0.8s")).toBe(true);
    expect(fused.some((m) => m.kind === "think" && m.status === "in_progress")).toBe(true);
  });
});
