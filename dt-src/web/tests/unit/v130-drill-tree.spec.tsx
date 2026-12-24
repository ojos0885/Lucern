import React, { useRef } from "react";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import zhApp from "@/locales/zh/app.json";
import type { FastAskTurn } from "@/lib/reading-fast-ask";
import { FastAskThread } from "@/components/reading/workspace/FastAskThread";
import { AnswerSelectionFollowUpPopover } from "@/components/reading/workspace/AnswerSelectionFollowUpPopover";
import { dispatchDrillFormulaStep } from "@/features/formula-anatomy/model/events";
import {
  DRILL_FORMULA_STEP_EVENT,
  buildClientFallbackMarkdown,
  countUnclosedMathDelimiters,
  formatBreadcrumbMathPreview,
  normalizeConceptCapsuleMath,
  resolveNodePrereqConcepts,
  sanitizeStreamingMathDisplay,
  type DrillTreeNode,
} from "@/features/drill-tree";

function makeSseResponse(frames: Array<{ event: string; data: unknown }>): Response {
  const encoder = new TextEncoder();
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const frame of frames) {
        controller.enqueue(
          encoder.encode(`event: ${frame.event}\ndata: ${JSON.stringify(frame.data)}\n\n`),
        );
      }
      controller.close();
    },
  });
  return new Response(stream, {
    status: 200,
    headers: { "Content-Type": "text/event-stream" },
  });
}

function makeRootTurn(overrides: Partial<FastAskTurn> = {}): FastAskTurn {
  return {
    id: "turn-root-1",
    question: "为什么拉格朗日中值定理要求闭区间连续、开区间可导？",
    contextExcerpt: "在闭区间 [a, b] 上连续，在开区间 (a, b) 内可导",
    locator: 2,
    answer:
      "闭区间 $[a,b]$ 连续锁死两端不跳变，开区间 $(a,b)$ 可导保证内部切线斜率 $f'(\\xi)$ 处处平滑存在 [p.2]。",
    streaming: false,
    prereqConcepts: [
      { id: "p1", label: "罗尔定理", question: "请讲清前置概念「罗尔定理」" },
      { id: "p2", label: "切线斜率 $f'(\\xi)$", question: "请讲清前置概念「切线斜率」" },
      { id: "p3", label: "闭区间最值定理", question: "请讲清前置概念「闭区间最值定理」" },
    ],
    status: "ok",
    source: "llm",
    selfRating: null,
    ...overrides,
  };
}

function makePersistedNode(overrides: Partial<DrillTreeNode>): DrillTreeNode {
  const now = "2026-12-15T21:30:00.000Z";
  return {
    node_id: "dn_child_1",
    parent_id: "turn-root-1",
    session_id: "sess-drill-1",
    workspace_id: "ws-drill-1",
    material_id: "mat-calc",
    anchor_quote: "罗尔定理",
    page_number: 2,
    question: "请讲清前置概念「罗尔定理」",
    answer_markdown: "当 $f(a)=f(b)$ 时，内部必有水平切点 $f'(\\xi)=0$ [p.2]。",
    depth: 1,
    action_kind: "prereq",
    prereq_concepts: [
      { id: "c1", label: "费马引理", question: "讲讲费马引理" },
      { id: "c2", label: "极值点", question: "讲讲极值点" },
    ],
    status: "ok",
    source: "llm",
    created_at: now,
    updated_at: now,
    ...overrides,
  };
}

describe("v1.3.0 Boost #2: In-Place Drill-Down Tree & Bidirectional Export", () => {
  beforeEach(async () => {
    const i18n = initI18n("en");
    if (!i18n.hasResourceBundle("zh", "app")) {
      i18n.addResourceBundle("zh", "app", zhApp, true, true);
    }
    await i18n.changeLanguage("zh");
    window.localStorage.clear();
    window.sessionStorage.clear();
  });

  afterEach(async () => {
    cleanup();
    await initI18n("en").changeLanguage("en");
    vi.restoreAllMocks();
  });

  it("1. Prerequisite pill clicks drill in-place as a child node under the current node with zero bare '$' flicker", async () => {
    const childNode = makePersistedNode({
      node_id: "dn_rolle_1",
      parent_id: "turn-root-1",
      anchor_quote: "罗尔定理",
      question: "请讲清前置概念「罗尔定理」",
      answer_markdown: "当 $f(a)=f(b)$ 时，曲线必在极值点出现水平切线 $f'(\\xi)=0$ [p.2]。",
    });

    vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = String(input);
      if (url.includes("/api/chat/btw/drill-tree/stream")) {
        const body = JSON.parse(String(init?.body || "{}"));
        expect(body.parent_id).toBe("turn-root-1");
        expect(body.action_kind).toBe("prereq");
        expect(body.anchor_quote).toBe("罗尔定理");
        return Promise.resolve(
          makeSseResponse([
            {
              event: "meta",
              data: {
                node_id: childNode.node_id,
                parent_id: "turn-root-1",
                depth: 1,
                session_id: "sess-drill-1",
                workspace_id: "ws-drill-1",
                page_number: 2,
                anchor_quote: "罗尔定理",
                action_kind: "prereq",
                question: childNode.question,
                reused: false,
                budget: {
                  depth: 1,
                  ancestor_count: 1,
                  omitted_ancestors: 0,
                  total_chars: 120,
                  max_total_chars: 1400,
                  depth_advisory_triggered: false,
                  depth_advisory_note: "",
                  max_depth: 6,
                },
              },
            },
            { event: "delta", data: { node_id: childNode.node_id, text: "当 $f(a)=f(b)$ 时，" } },
            {
              event: "delta",
              data: {
                node_id: childNode.node_id,
                text: "曲线必在极值点出现水平切线 $f'(\\xi)=0$ [p.2]。",
              },
            },
            {
              event: "done",
              data: {
                node: childNode,
                prereq_concepts: childNode.prereq_concepts,
                latency_ms: 42,
                ttft_ms: 15,
                status: "ok",
                source: "llm",
                copyable_prompt: "",
              },
            },
          ]),
        );
      }
      if (url.includes("/api/chat/btw/drill-tree/nodes")) {
        return Promise.resolve(
          new Response(JSON.stringify({ node: childNode, created: true }), { status: 200 }),
        );
      }
      return Promise.resolve(
        new Response(
          JSON.stringify({
            session_id: "sess-drill-1",
            workspace_id: "ws-drill-1",
            nodes: [],
            roots: [],
            total_count: 0,
            max_depth: 0,
          }),
          { status: 200 },
        ),
      );
    });

    const onAskPrereq = vi.fn();
    render(
      <FastAskThread
        turns={[makeRootTurn()]}
        sessionId="sess-drill-1"
        workspaceId="ws-drill-1"
        enableDrillTree={true}
        onAskPrereq={onAskPrereq}
        onUpgrade={vi.fn()}
        onRate={vi.fn()}
        onRephrase={vi.fn()}
        onCancel={vi.fn()}
        onClear={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByTestId("fast-ask-prereq-p1"));

    // Child node renders IN-PLACE nested under turn-root-1 without polluting flat onAskPrereq
    expect(onAskPrereq).not.toHaveBeenCalled();
    const childCard = await screen.findByTestId("drill-node-dn_rolle_1");
    expect(childCard).toBeTruthy();
    expect(screen.getByTestId("drill-children-turn-root-1").contains(childCard)).toBe(true);
    expect(screen.getByTestId("drill-answer-text-dn_rolle_1").textContent).toContain("曲线必在极值点");
    expect(screen.getByTestId("drill-answer-text-dn_rolle_1").textContent).not.toContain("$");
    expect(screen.getByTestId("drill-node-breadcrumb-dn_rolle_1")).toBeTruthy();
  });

  it("2. AnswerSelectionFollowUpPopover creates in-place child branches (drill / counterexample / plain) preserving anchor_quote", async () => {
    const receivedBodies: Array<Record<string, unknown>> = [];
    const branchChild = makePersistedNode({
      node_id: "dn_ce_1",
      parent_id: "turn-root-1",
      anchor_quote: "内部切线斜率",
      action_kind: "counterexample",
      question: "请针对「内部切线斜率」举一个具体反例，说明哪条条件失效以及为什么失效。",
      answer_markdown: "反例：$f(x)=|x|$ 在 $[-1,1]$ 的尖点 $x=0$ 不可导。",
    });

    vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = String(input);
      if (url.includes("/api/chat/btw/drill-tree/stream")) {
        receivedBodies.push(JSON.parse(String(init?.body || "{}")));
        return Promise.resolve(
          makeSseResponse([
            {
              event: "meta",
              data: {
                node_id: branchChild.node_id,
                parent_id: "turn-root-1",
                depth: 1,
                session_id: "sess-sel",
                workspace_id: "ws-sel",
                page_number: 2,
                anchor_quote: "内部切线斜率",
                action_kind: "counterexample",
                question: branchChild.question,
                reused: false,
              },
            },
            { event: "delta", data: { node_id: branchChild.node_id, text: branchChild.answer_markdown } },
            {
              event: "done",
              data: {
                node: branchChild,
                prereq_concepts: branchChild.prereq_concepts,
                latency_ms: 25,
                ttft_ms: 10,
                status: "ok",
                source: "llm",
                copyable_prompt: "",
              },
            },
          ]),
        );
      }
      if (url.includes("/api/chat/btw/drill-tree/nodes")) {
        return Promise.resolve(new Response(JSON.stringify({ node: branchChild, created: true }), { status: 200 }));
      }
      return Promise.resolve(
        new Response(
          JSON.stringify({ session_id: "sess-sel", workspace_id: "ws-sel", nodes: [], roots: [], total_count: 0, max_depth: 0 }),
          { status: 200 },
        ),
      );
    });

    function SelectionBranchHarness() {
      const ref = useRef<HTMLDivElement | null>(null);
      return (
        <div>
          <div ref={ref} data-chat-scroll-root="true">
            <FastAskThread
              turns={[
                makeRootTurn({
                  answer: "闭区间连续锁死两端，内部切线斜率处处平滑存在。",
                }),
              ]}
              sessionId="sess-sel"
              workspaceId="ws-sel"
              enableDrillTree={true}
              onAskPrereq={vi.fn()}
              onUpgrade={vi.fn()}
              onRate={vi.fn()}
              onRephrase={vi.fn()}
              onCancel={vi.fn()}
              onClear={vi.fn()}
            />
          </div>
          <AnswerSelectionFollowUpPopover containerRef={ref} onSubmitFollowUp={vi.fn()} />
        </div>
      );
    }

    render(<SelectionBranchHarness />);
    const answerEl = screen.getByTestId("fast-ask-answer-text");
    const walker = document.createTreeWalker(answerEl, NodeFilter.SHOW_TEXT);
    const textNode = walker.nextNode()!;
    const quoteText = "内部切线斜率";
    const startOffset = (textNode.textContent || "").indexOf(quoteText);
    expect(startOffset).toBeGreaterThanOrEqual(0);
    const range = document.createRange();
    range.setStart(textNode, startOffset);
    range.setEnd(textNode, startOffset + quoteText.length);
    range.getBoundingClientRect = () => ({
      left: 260,
      top: 220,
      right: 360,
      bottom: 240,
      width: 100,
      height: 20,
      x: 260,
      y: 220,
      toJSON: () => ({}),
    });
    const sel = window.getSelection();
    sel?.removeAllRanges();
    sel?.addRange(range);
    fireEvent.mouseUp(answerEl);

    // Verify all 3 selection-to-branch actions appear cleanly in the popover
    expect(screen.getByTestId("answer-selection-drill-branch").textContent).toContain("展开追问");
    expect(screen.getByTestId("answer-selection-drill-counterexample").textContent).toContain("举个反例");
    expect(screen.getByTestId("answer-selection-drill-plain").textContent).toContain("用更白话讲");

    fireEvent.click(screen.getByTestId("answer-selection-drill-counterexample"));

    const childCard = await screen.findByTestId("drill-node-dn_ce_1");
    expect(childCard).toBeTruthy();
    expect(screen.getByTestId("drill-anchor-quote-dn_ce_1").textContent).toContain("内部切线斜率");
    expect(receivedBodies).toHaveLength(1);
    expect(receivedBodies[0].parent_id).toBe("turn-root-1");
    expect(receivedBodies[0].action_kind).toBe("counterexample");
    expect(receivedBodies[0].anchor_quote).toBe("内部切线斜率");
  });

  it("3. Supports Tree <-> Timeline dual-view toggle, branch collapse/expand, and horizontal sibling branch switching", async () => {
    const childA = makePersistedNode({
      node_id: "dn_sib_a",
      parent_id: "turn-root-1",
      question: "分支 A：罗尔定理直觉",
      answer_markdown: "分支 A 的回答内容。",
    });
    const childB = makePersistedNode({
      node_id: "dn_sib_b",
      parent_id: "turn-root-1",
      question: "分支 B：尖点反例",
      answer_markdown: "分支 B 的回答内容。",
      action_kind: "counterexample",
    });

    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          session_id: "sess-nav",
          workspace_id: "ws-nav",
          nodes: [childA, childB],
          roots: [],
          total_count: 2,
          max_depth: 1,
        }),
        { status: 200 },
      ),
    );

    render(
      <FastAskThread
        turns={[makeRootTurn()]}
        sessionId="sess-nav"
        workspaceId="ws-nav"
        enableDrillTree={true}
        onAskPrereq={vi.fn()}
        onUpgrade={vi.fn()}
        onRate={vi.fn()}
        onRephrase={vi.fn()}
        onCancel={vi.fn()}
        onClear={vi.fn()}
      />,
    );

    // Default view is Tree view with sibling switcher 1/2 showing Branch A
    await screen.findByTestId("drill-sibling-bar-turn-root-1");
    expect(screen.getByTestId("drill-tree-view")).toBeTruthy();
    expect(screen.getByTestId("drill-sibling-counter-turn-root-1").textContent).toContain("1/2");
    expect(screen.getByTestId("drill-node-dn_sib_a")).toBeTruthy();
    expect(screen.queryByTestId("drill-node-dn_sib_b")).toBeNull();

    // Switch horizontally to next sibling (Branch B -> 2/2)
    fireEvent.click(screen.getByTestId("drill-sibling-next-turn-root-1"));
    expect(screen.getByTestId("drill-sibling-counter-turn-root-1").textContent).toContain("2/2");
    expect(screen.getByTestId("drill-node-dn_sib_b")).toBeTruthy();
    expect(screen.queryByTestId("drill-node-dn_sib_a")).toBeNull();

    // Switch back to previous sibling (Branch A -> 1/2)
    fireEvent.click(screen.getByTestId("drill-sibling-prev-turn-root-1"));
    expect(screen.getByTestId("drill-node-dn_sib_a")).toBeTruthy();

    // Collapse & expand branch
    const collapseBtn = screen.getByTestId("drill-node-toggle-turn-root-1");
    fireEvent.click(collapseBtn);
    expect(screen.queryByTestId("drill-children-turn-root-1")).toBeNull();
    fireEvent.click(collapseBtn);
    expect(screen.getByTestId("drill-children-turn-root-1")).toBeTruthy();

    // Single-button switch to Timeline view shows all 3 nodes chronologically
    fireEvent.click(screen.getByTestId("drill-tree-view-toggle"));
    expect(screen.getByTestId("drill-timeline-view")).toBeTruthy();
    expect(screen.getByTestId("fast-ask-turn-turn-root-1")).toBeTruthy();
    expect(screen.getByTestId("drill-node-dn_sib_a")).toBeTruthy();
    expect(screen.getByTestId("drill-node-dn_sib_b")).toBeTruthy();

    // Switch back to Tree view cleanly
    fireEvent.click(screen.getByTestId("drill-tree-view-toggle"));
    expect(screen.getByTestId("drill-tree-view")).toBeTruthy();
  });

  it("4. Network drop and HTTP 429 protect the canvas: all previously generated nodes remain intact with inline Retry", async () => {
    const existingChild = makePersistedNode({
      node_id: "dn_existing_safe",
      parent_id: "turn-root-1",
      question: "已生成的安全子节点",
      answer_markdown: "这段已生成的讲解绝不能因为后续 429 或断网而丢失。",
    });
    const recoveredChild = makePersistedNode({
      node_id: "dn_recovered_2",
      parent_id: "dn_existing_safe",
      depth: 2,
      question: "讲讲费马引理",
      answer_markdown: "重试成功：极值点若可导则导数必为零。",
    });

    let streamAttempt = 0;
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/api/chat/btw/drill-tree/stream")) {
        streamAttempt += 1;
        if (streamAttempt === 1) {
          return Promise.resolve(new Response("Too Many Requests", { status: 429 }));
        }
        if (streamAttempt === 2) {
          return Promise.reject(new TypeError("Failed to fetch"));
        }
        return Promise.resolve(
          makeSseResponse([
            {
              event: "meta",
              data: {
                node_id: recoveredChild.node_id,
                parent_id: "dn_existing_safe",
                depth: 2,
                session_id: "sess-guard",
                workspace_id: "ws-guard",
                page_number: 2,
                anchor_quote: "费马引理",
                action_kind: "prereq",
                question: recoveredChild.question,
                reused: false,
              },
            },
            { event: "delta", data: { node_id: recoveredChild.node_id, text: recoveredChild.answer_markdown } },
            {
              event: "done",
              data: {
                node: recoveredChild,
                prereq_concepts: [],
                latency_ms: 20,
                ttft_ms: 8,
                status: "ok",
                source: "llm",
                copyable_prompt: "",
              },
            },
          ]),
        );
      }
      if (url.includes("/api/chat/btw/drill-tree/nodes")) {
        return Promise.resolve(new Response(JSON.stringify({ node: existingChild, created: true }), { status: 200 }));
      }
      return Promise.resolve(
        new Response(
          JSON.stringify({
            session_id: "sess-guard",
            workspace_id: "ws-guard",
            nodes: [existingChild],
            roots: [],
            total_count: 1,
            max_depth: 1,
          }),
          { status: 200 },
        ),
      );
    });

    render(
      <FastAskThread
        turns={[makeRootTurn()]}
        sessionId="sess-guard"
        workspaceId="ws-guard"
        enableDrillTree={true}
        onAskPrereq={vi.fn()}
        onUpgrade={vi.fn()}
        onRate={vi.fn()}
        onRephrase={vi.fn()}
        onCancel={vi.fn()}
        onClear={vi.fn()}
      />,
    );

    await screen.findByTestId("drill-node-dn_existing_safe");

    // Attempt 1 -> HTTP 429
    fireEvent.click(screen.getByTestId("drill-prereq-dn_existing_safe-c1"));
    const alert429 = await screen.findByRole("alert");
    expect(alert429.textContent).toMatch(/频繁|429/);
    // Root and previously generated child MUST remain completely intact
    expect(screen.getByTestId("fast-ask-turn-turn-root-1")).toBeTruthy();
    expect(screen.getByTestId("drill-answer-text-dn_existing_safe").textContent).toContain("绝不能因为后续");

    // Attempt 2 (Retry) -> Network offline drop
    const retryBtn1 = screen.getByRole("button", { name: "重试" });
    fireEvent.click(retryBtn1);
    await waitFor(() => {
      expect(screen.getByRole("alert").textContent).toContain("网络");
    });
    expect(screen.getByTestId("drill-answer-text-dn_existing_safe").textContent).toContain("绝不能因为后续");

    // Attempt 3 (Retry) -> Recovers cleanly into L2 child node
    fireEvent.click(screen.getByRole("button", { name: "重试" }));
    const recoveredEl = await screen.findByTestId("drill-node-dn_recovered_2");
    expect(recoveredEl.textContent).toContain("重试成功");
  });

  it("5. Listens to Boost #1 `lucern:drill-formula-step` custom event and creates the corresponding drill node", async () => {
    const formulaChild = makePersistedNode({
      node_id: "dn_formula_step_1",
      parent_id: "turn-root-1",
      anchor_quote: "h(x) = f(x) - g(x)",
      action_kind: "formula_step",
      page_number: 3,
      question: "为什么这一步要构造辅助函数 $h(x)=f(x)-g(x)$？",
      answer_markdown: "构造差值函数后满足 $h(a)=h(b)=0$，即可直接套用罗尔定理 [p.3]。",
    });

    const streamCalls: Array<Record<string, unknown>> = [];
    vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = String(input);
      if (url.includes("/api/chat/btw/drill-tree/stream")) {
        streamCalls.push(JSON.parse(String(init?.body || "{}")));
        return Promise.resolve(
          makeSseResponse([
            {
              event: "meta",
              data: {
                node_id: formulaChild.node_id,
                parent_id: "turn-root-1",
                depth: 1,
                session_id: "sess-f1",
                workspace_id: "ws-f1",
                page_number: 3,
                anchor_quote: formulaChild.anchor_quote,
                action_kind: "formula_step",
                question: formulaChild.question,
                reused: false,
              },
            },
            { event: "delta", data: { node_id: formulaChild.node_id, text: formulaChild.answer_markdown } },
            {
              event: "done",
              data: {
                node: formulaChild,
                prereq_concepts: formulaChild.prereq_concepts,
                latency_ms: 18,
                ttft_ms: 7,
                status: "ok",
                source: "llm",
                copyable_prompt: "",
              },
            },
          ]),
        );
      }
      if (url.includes("/api/chat/btw/drill-tree/nodes")) {
        return Promise.resolve(new Response(JSON.stringify({ node: formulaChild, created: true }), { status: 200 }));
      }
      return Promise.resolve(
        new Response(
          JSON.stringify({ session_id: "sess-f1", workspace_id: "ws-f1", nodes: [], roots: [], total_count: 0, max_depth: 0 }),
          { status: 200 },
        ),
      );
    });

    render(
      <FastAskThread
        turns={[makeRootTurn()]}
        sessionId="sess-f1"
        workspaceId="ws-f1"
        enableDrillTree={true}
        onAskPrereq={vi.fn()}
        onUpgrade={vi.fn()}
        onRate={vi.fn()}
        onRephrase={vi.fn()}
        onCancel={vi.fn()}
        onClear={vi.fn()}
      />,
    );

    act(() => {
      window.dispatchEvent(
        new CustomEvent(DRILL_FORMULA_STEP_EVENT, {
          detail: {
            stepIndex: 2,
            stepLabel: "构造辅助函数",
            formula: "h(x) = f(x) - g(x)",
            pageNumber: 3,
            question: "为什么这一步要构造辅助函数 $h(x)=f(x)-g(x)$？",
          },
        }),
      );
    });

    const stepNode = await screen.findByTestId("drill-node-dn_formula_step_1");
    expect(stepNode).toBeTruthy();
    expect(screen.getByTestId("drill-anchor-quote-dn_formula_step_1").textContent).toContain("h(x) = f(x) - g(x)");
    expect(streamCalls).toHaveLength(1);
    expect(streamCalls[0].action_kind).toBe("formula_step");
    expect(streamCalls[0].parent_id).toBe("turn-root-1");
    expect(streamCalls[0].page_number).toBe(3);
  });

  it("6. Streaming math guard prevents bare '$' flicker mid-stream and 0-LLM extractor produces 2-4 clean pills", () => {
    // Mid-stream unclosed $ is held back cleanly
    const mid = sanitizeStreamingMathDisplay("切线斜率 $f'(\\xi", true);
    expect(mid.hasPendingMath).toBe(true);
    expect(mid.displayText).toBe("切线斜率");
    expect(countUnclosedMathDelimiters(mid.displayText)).toBe(0);

    // Complete formula emits cleanly
    const done = sanitizeStreamingMathDisplay("切线斜率 $f'(\\xi)$ 与割线平行", true);
    expect(done.hasPendingMath).toBe(false);
    expect(done.displayText).toContain("$f'(\\xi)$");
    expect(countUnclosedMathDelimiters(done.displayText)).toBe(0);

    // Unclosed delimiter at stream end is safely repaired
    const rescued = sanitizeStreamingMathDisplay("公式为 $$\\det(A-\\lambda I)=0", false);
    expect(countUnclosedMathDelimiters(rescued.displayText)).toBe(0);

    // Regression: numeric inline math like `$0$` is never mistaken for currency `$0`
    const numericMath = "斜率为 $0$，左右导数分别是 $-1$ 和 $+1$，票价 $100 元。";
    expect(countUnclosedMathDelimiters(numericMath)).toBe(0);
    expect(sanitizeStreamingMathDisplay(numericMath, false).displayText).toBe(numericMath);

    // 0-LLM prerequisite extractor yields 2-4 deduplicated pills
    const pills = resolveNodePrereqConcepts({
      question: "为什么注意力机制要除以根号 dk？",
      answerMarkdown: "因为点积方差随维度增大，经过 **Softmax** 后梯度会消失。",
      language: "zh",
    });
    expect(pills.length).toBeGreaterThanOrEqual(2);
    expect(pills.length).toBeLessThanOrEqual(4);
    for (const pill of pills) {
      expect(countUnclosedMathDelimiters(pill.label)).toBe(0);
    }
  });

  it("7. Supports breadcrumb jump-back, bidirectional .md export, one-click Notebook save, and cold-start formula-step events when turns=[]", async () => {
    const l1 = makePersistedNode({
      node_id: "dn_l1_bread",
      parent_id: "turn-root-1",
      depth: 1,
      question: "L1：罗尔定理的前提",
      answer_markdown: "端点函数值相等 $f(a)=f(b)$。",
    });
    const l2 = makePersistedNode({
      node_id: "dn_l2_bread",
      parent_id: "dn_l1_bread",
      depth: 2,
      question: "L2：为什么不能有尖点？",
      answer_markdown: "尖点处左右导数不等。",
    });

    const exportBodies: Array<Record<string, unknown>> = [];
    const createObjectUrlSpy = vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:mock-md");
    const revokeObjectUrlSpy = vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});

    vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = String(input);
      if (url.includes("/api/chat/btw/drill-tree/export-markdown")) {
        const body = JSON.parse(String(init?.body || "{}"));
        exportBodies.push(body);
        return Promise.resolve(
          new Response(
            JSON.stringify({
              filename: "lagrange-drill.md",
              markdown: "---\ntitle: \"Lagrange\"\n---\n\n> [p.2] 罗尔定理\n[[罗尔定理]]\n",
              node_count: 3,
              max_depth: 2,
              concepts: ["罗尔定理"],
              notebook_save: body.save_to_notebook
                ? {
                    notebook_id: "nb-1",
                    notebook_name: "阅读钻取笔记",
                    record_id: "rec-1",
                    title: "Lagrange",
                    node_count: 3,
                  }
                : null,
            }),
            { status: 200 },
          ),
        );
      }
      return Promise.resolve(
        new Response(
          JSON.stringify({
            session_id: "sess-exp",
            workspace_id: "ws-exp",
            nodes: [l1, l2],
            roots: [],
            total_count: 2,
            max_depth: 2,
          }),
          { status: 200 },
        ),
      );
    });

    render(
      <FastAskThread
        turns={[makeRootTurn()]}
        sessionId="sess-exp"
        workspaceId="ws-exp"
        enableDrillTree={true}
        onAskPrereq={vi.fn()}
        onUpgrade={vi.fn()}
        onRate={vi.fn()}
        onRephrase={vi.fn()}
        onCancel={vi.fn()}
        onClear={vi.fn()}
      />,
    );

    await screen.findByTestId("drill-node-dn_l2_bread");

    // Breadcrumb jump back to L0 root highlights root card
    const jumpBtns = screen.getAllByTestId("drill-breadcrumb-jump-turn-root-1");
    fireEvent.click(jumpBtns[0]);
    expect(screen.getByTestId("fast-ask-turn-turn-root-1").className).toContain("border-[var(--primary)]");

    // Export .md downloads bidirectional note
    fireEvent.click(screen.getByTestId("drill-tree-export-md-btn"));
    await waitFor(() => expect(exportBodies).toHaveLength(1));
    expect(exportBodies[0].save_to_notebook).toBe(false);
    expect(createObjectUrlSpy).toHaveBeenCalledTimes(1);

    // One-click Save to Notebook calls save_to_notebook=true and renders confirmation banner
    fireEvent.click(screen.getByTestId("drill-tree-save-notebook-btn"));
    const statusBanner = await screen.findByTestId("drill-tree-export-status");
    await waitFor(() => expect(statusBanner.textContent).toContain("阅读钻取笔记"));
    expect(exportBodies[1].save_to_notebook).toBe(true);

    createObjectUrlSpy.mockRestore();
    revokeObjectUrlSpy.mockRestore();

    cleanup();

    // Cold-start `lucern:drill-formula-step` works even when FastAskThread starts with turns=[]
    const coldStepNode = makePersistedNode({
      node_id: "dn_cold_step",
      parent_id: null,
      depth: 0,
      anchor_quote: "\\det(A - \\lambda I) = 0",
      action_kind: "formula_step",
      question: "拆解特征方程步骤",
      answer_markdown: "矩阵降维的精确条件是行列式为零。",
    });
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/api/chat/btw/drill-tree/stream")) {
        return Promise.resolve(
          makeSseResponse([
            {
              event: "meta",
              data: {
                node_id: coldStepNode.node_id,
                parent_id: null,
                depth: 0,
                session_id: "sess-cold",
                workspace_id: "ws-cold",
                page_number: 2,
                anchor_quote: coldStepNode.anchor_quote,
                action_kind: "formula_step",
                question: coldStepNode.question,
                reused: false,
              },
            },
            { event: "delta", data: { node_id: coldStepNode.node_id, text: coldStepNode.answer_markdown } },
            {
              event: "done",
              data: {
                node: coldStepNode,
                prereq_concepts: coldStepNode.prereq_concepts,
                latency_ms: 14,
                ttft_ms: 6,
                status: "ok",
                source: "llm",
                copyable_prompt: "",
              },
            },
          ]),
        );
      }
      return Promise.resolve(
        new Response(
          JSON.stringify({ session_id: "sess-cold", workspace_id: "ws-cold", nodes: [], roots: [], total_count: 0, max_depth: 0 }),
          { status: 200 },
        ),
      );
    });

    render(
      <FastAskThread
        turns={[]}
        sessionId="sess-cold"
        workspaceId="ws-cold"
        enableDrillTree={true}
        onAskPrereq={vi.fn()}
        onUpgrade={vi.fn()}
        onRate={vi.fn()}
        onRephrase={vi.fn()}
        onCancel={vi.fn()}
        onClear={vi.fn()}
      />,
    );

    act(() => {
      window.dispatchEvent(
        new CustomEvent(DRILL_FORMULA_STEP_EVENT, {
          detail: {
            formula: "\\det(A - \\lambda I) = 0",
            question: "拆解特征方程步骤",
            pageNumber: 2,
          },
        }),
      );
    });

    expect(await screen.findByTestId("drill-node-dn_cold_step")).toBeTruthy();
  });

  it("8. Regression: mid-stream numeric $0$, multi-line orphan $, mixed prose+KaTeX selection, self-loop prereq suppression, and hardened fallback export", () => {
    // Mid-stream `$0` is held back as pending math so zero bare `$` leaks before closing `$`
    const midNumeric = sanitizeStreamingMathDisplay("斜率为 $0", true);
    expect(midNumeric.hasPendingMath).toBe(true);
    expect(midNumeric.displayText).toBe("斜率为");
    expect(countUnclosedMathDelimiters(midNumeric.displayText)).toBe(0);

    // Multi-line orphan `$` before newline is stripped cleanly so countUnclosedMathDelimiters === 0
    const multiOrphan = sanitizeStreamingMathDisplay("第一行 $x\n第二行正常", false);
    expect(countUnclosedMathDelimiters(multiOrphan.displayText)).toBe(0);
    expect(multiOrphan.displayText).toContain("第二行正常");

    // 0-LLM prereq extractor suppresses the node's own concept (no infinite self-loop)
    const pillsRolle = resolveNodePrereqConcepts({
      question: "请用大白话快速讲清前置概念「罗尔定理」，以及它和当前节点的直接联系。",
      anchorQuote: "罗尔定理",
      answerMarkdown: "当 $f(a)=f(b)$ 时，罗尔定理保证内部存在水平切线 $f'(\\xi)=0$。",
      language: "zh",
    });
    expect(pillsRolle.length).toBeGreaterThanOrEqual(2);
    expect(pillsRolle.every((p) => !p.label.includes("罗尔定理"))).toBe(true);

    // Mixed prose + KaTeX selection extracts clean TeX without MathML/HTML glyph duplication,
    // and controlled `onDrillBranch` does NOT also fire duplicate window events
    const onDrillBranch = vi.fn();
    const windowSpy = vi.fn();
    window.addEventListener("lucern:drill-selection-branch", windowSpy);

    function MixedKatexHarness() {
      const ref = useRef<HTMLDivElement | null>(null);
      return (
        <div>
          <div ref={ref}>
            <div data-ai-answer-body="true" data-drill-node-id="dn_mix_1" data-drill-page-number="3">
              <p data-testid="mixed-katex-p">
                {"当 "}
                <span
                  className="katex"
                  dangerouslySetInnerHTML={{
                    __html:
                      '<span class="katex-mathml"><math><semantics><annotation encoding="application/x-tex">f\'(\\xi)=0</annotation></semantics></math></span><span class="katex-html">f′(ξ)=0</span>',
                  }}
                />
                {" 时切线水平"}
              </p>
            </div>
          </div>
          <AnswerSelectionFollowUpPopover
            containerRef={ref}
            onSubmitFollowUp={vi.fn()}
            onDrillBranch={onDrillBranch}
          />
        </div>
      );
    }

    render(<MixedKatexHarness />);
    const pEl = screen.getByTestId("mixed-katex-p");
    const range = document.createRange();
    range.selectNodeContents(pEl);
    range.getBoundingClientRect = () => ({
      left: 200,
      top: 180,
      right: 340,
      bottom: 200,
      width: 140,
      height: 20,
      x: 200,
      y: 180,
      toJSON: () => ({}),
    });
    const sel = window.getSelection();
    sel?.removeAllRanges();
    sel?.addRange(range);
    fireEvent.mouseUp(pEl);
    fireEvent.click(screen.getByTestId("answer-selection-drill-branch"));

    expect(onDrillBranch).toHaveBeenCalledTimes(1);
    expect(windowSpy).not.toHaveBeenCalled();
    expect(onDrillBranch.mock.calls[0][0].anchorQuote).toBe("当 $f'(\\xi)=0$ 时切线水平");
    window.removeEventListener("lucern:drill-selection-branch", windowSpy);

    // Client fallback Markdown exporter redacts file:// & spaced Windows paths and indents multiline bullets
    const rootNode = makePersistedNode({
      node_id: "r0",
      parent_id: null,
      depth: 0,
      question: "主问题",
      answer_markdown: "参考 file:///Users/alice/secret/doc.pdf 与 C:\\Users\\John Doe\\Documents\\note.pdf",
    });
    const childNode = makePersistedNode({
      node_id: "c1",
      parent_id: "r0",
      depth: 1,
      question: "子问题",
      answer_markdown: "第一行\n- 子项 A\n- 子项 B",
    });
    const fb = buildClientFallbackMarkdown({
      nodes: [rootNode, childNode],
      sessionId: "sess-fb",
      workspaceId: "ws-fb",
      language: "zh",
    });
    expect(fb.markdown).not.toContain("/Users/alice");
    expect(fb.markdown).not.toContain("John Doe");
    expect(fb.markdown).toContain("      - 子项 A");
    expect(fb.markdown).toContain("      - 子项 B");
  });

  it("9. Regression: reused node never doubles answer text, SPA provisional rebinding preserves nodes, and dismiss deletes server error node", async () => {
    const originalUrl = window.location.href;
    window.history.replaceState({}, "", "/learning/reading/ws-spa?material=mat-spa");

    const existingRolle = makePersistedNode({
      node_id: "dn_rolle_reuse",
      parent_id: "turn-root-1",
      session_id: "reading-drill:mat-spa",
      workspace_id: "ws-spa",
      material_id: "mat-spa",
      anchor_quote: "罗尔定理",
      question: "请讲清前置概念「罗尔定理」",
      answer_markdown: "唯一不重复的罗尔定理答案。",
    });
    const serverErrorNode = makePersistedNode({
      node_id: "dn_server_err_1",
      parent_id: "turn-root-1",
      session_id: "reading-drill:mat-spa",
      workspace_id: "ws-spa",
      material_id: "mat-spa",
      question: "失败的服务器节点",
      answer_markdown: "",
      status: "error",
      error_message: "上游临时错误",
    });

    const deletedUrls: string[] = [];
    const upsertSessions: string[] = [];

    vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = String(input);
      const method = (init?.method || "GET").toUpperCase();
      if (method === "DELETE" && url.includes("/api/chat/btw/drill-tree/nodes/")) {
        deletedUrls.push(url);
        return Promise.resolve(new Response(JSON.stringify({ deleted_count: 1 }), { status: 200 }));
      }
      if (url.includes("/api/chat/btw/drill-tree/nodes") && method === "POST") {
        const body = JSON.parse(String(init?.body || "{}"));
        upsertSessions.push(String(body.session_id || ""));
        return Promise.resolve(
          new Response(JSON.stringify({ node: existingRolle, created: false }), { status: 200 }),
        );
      }
      if (url.includes("/api/chat/btw/drill-tree/stream")) {
        // Reused complete node replays delta before done — UI must NOT double answer text
        return Promise.resolve(
          makeSseResponse([
            {
              event: "meta",
              data: {
                node_id: existingRolle.node_id,
                parent_id: "turn-root-1",
                depth: 1,
                session_id: "reading-drill:mat-spa",
                workspace_id: "ws-spa",
                page_number: 2,
                anchor_quote: "罗尔定理",
                action_kind: "prereq",
                question: existingRolle.question,
                reused: true,
              },
            },
            { event: "delta", data: { node_id: existingRolle.node_id, text: existingRolle.answer_markdown } },
            {
              event: "done",
              data: {
                node: existingRolle,
                prereq_concepts: existingRolle.prereq_concepts,
                latency_ms: 5,
                ttft_ms: 2,
                status: "ok",
                source: "llm",
                copyable_prompt: "",
              },
            },
          ]),
        );
      }
      if (url.includes("session_id=reading-drill%3Amat-spa")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              session_id: "reading-drill:mat-spa",
              workspace_id: "ws-spa",
              nodes: [existingRolle, serverErrorNode],
              roots: [],
              total_count: 2,
              max_depth: 1,
            }),
            { status: 200 },
          ),
        );
      }
      return Promise.resolve(
        new Response(
          JSON.stringify({
            session_id: "sess-bound-9",
            workspace_id: "ws-spa",
            nodes: [],
            roots: [],
            total_count: 0,
            max_depth: 0,
          }),
          { status: 200 },
        ),
      );
    });

    try {
      render(
        <FastAskThread
          turns={[makeRootTurn()]}
          onAskPrereq={vi.fn()}
          onUpgrade={vi.fn()}
          onRate={vi.fn()}
          onRephrase={vi.fn()}
          onCancel={vi.fn()}
          onClear={vi.fn()}
        />,
      );

      await screen.findByTestId("drill-node-dn_rolle_reuse");

      // Click the same prereq again -> reused=true replay MUST NOT double the answer text
      fireEvent.click(screen.getByTestId("fast-ask-prereq-p1"));
      await waitFor(() => {
        const text = screen.getByTestId("drill-answer-text-dn_rolle_reuse").textContent || "";
        expect(text.split("唯一不重复的罗尔定理答案").length - 1).toBe(1);
      });

      // Switch sibling to the server-persisted error node and dismiss it -> MUST call DELETE on backend
      fireEvent.click(screen.getByTestId("drill-sibling-next-turn-root-1"));
      const dismissBtn = await screen.findByTestId("drill-dismiss-btn-dn_server_err_1");
      fireEvent.click(dismissBtn);
      await waitFor(() => {
        expect(deletedUrls.some((u) => u.includes("dn_server_err_1"))).toBe(true);
      });

      // Simulate ReadingCompanion binding a concrete session ID via native history.replaceState
      act(() => {
        window.history.replaceState({}, "", "/learning/reading/ws-spa/sessions/sess-bound-9?material=mat-spa");
      });

      // Existing provisional drill node MUST remain intact AND trigger rebind upsert under sess-bound-9
      await waitFor(() => {
        expect(upsertSessions).toContain("sess-bound-9");
      });
      expect(screen.getByTestId("drill-node-dn_rolle_reuse")).toBeTruthy();
    } finally {
      cleanup();
      window.history.replaceState({}, "", originalUrl);
    }
  });

  it("10. Regression: depth advisory hydrates on reload & clears on L3 delete, rapid double-click coalesces, partial KaTeX selection & math-safe slice, currency vs math, and single bullets", async () => {
    // 1. Numeric-started inline math ($30 mph$, $1, 2$) vs currency ($10 to $20)
    expect(countUnclosedMathDelimiters("平均速度是 $30 mph$。")).toBe(0);
    expect(countUnclosedMathDelimiters("区间端点为 $1, 2$ 两点。")).toBe(0);
    expect(countUnclosedMathDelimiters("花费 $10 到 $20 元。")).toBe(0);
    expect(sanitizeStreamingMathDisplay("平均速度是 $30 mph$。", false).displayText).toBe("平均速度是 $30 mph$。");
    expect(sanitizeStreamingMathDisplay("区间端点为 $1, 2$ 两点。", false).displayText).toBe("区间端点为 $1, 2$ 两点。");
    expect(sanitizeStreamingMathDisplay("平均速度是 $30 mph", true).hasPendingMath).toBe(true);

    // 2. Fallback markdown exporter avoids double "- - " for bullet-started child answers
    const r0 = makePersistedNode({ node_id: "r_b0", parent_id: null, depth: 0, question: "主问题 $f'(c)=0$", answer_markdown: "根回答" });
    const c1 = makePersistedNode({ node_id: "c_b1", parent_id: "r_b0", depth: 1, question: "子问题", answer_markdown: "- 要点一\n- 要点二" });
    const fb = buildClientFallbackMarkdown({ nodes: [r0, c1], sessionId: "s-b", workspaceId: "w-b", language: "zh" });
    expect(fb.markdown).not.toContain("- - ");
    expect(fb.markdown).toContain("    - 要点一");
    expect(fb.markdown).toContain("    - 要点二");

    // 3. Partial drag starting INSIDE a .katex span expands cleanly without MathML duplication,
    //    and >120-char quote with inline math crossing index 120 never creates bare '$' in question
    const onDrillBranch = vi.fn();
    function PartialKatexHarness() {
      const ref = useRef<HTMLDivElement | null>(null);
      return (
        <div>
          <div ref={ref}>
            <div data-ai-answer-body="true" data-drill-node-id="dn_pk_1" data-drill-page-number="3">
              <p data-testid="partial-katex-p">
                <span
                  className="katex"
                  data-testid="partial-katex-span"
                  dangerouslySetInnerHTML={{
                    __html:
                      '<span class="katex-mathml"><math><semantics><annotation encoding="application/x-tex">f(a)=f(b)</annotation></semantics></math></span><span class="katex-html"><span class="mord">f(a)=f(b)</span></span>',
                  }}
                />
                {" 是一段刻意拉长用来跨越一百二十字符边界的严谨微积分证明说明文本以便验证公式安全截断不会把结尾的斜率公式 "}
                <span
                  className="katex"
                  dangerouslySetInnerHTML={{
                    __html:
                      '<span class="katex-mathml"><math><semantics><annotation encoding="application/x-tex">\\frac{f(b)-f(a)}{b-a}</annotation></semantics></math></span><span class="katex-html">frac</span>',
                  }}
                />
                {" 从中间劈开"}
              </p>
            </div>
          </div>
          <AnswerSelectionFollowUpPopover
            containerRef={ref}
            onSubmitFollowUp={vi.fn()}
            onDrillBranch={onDrillBranch}
          />
        </div>
      );
    }

    render(<PartialKatexHarness />);
    const pEl = screen.getByTestId("partial-katex-p");
    const katexSpan = screen.getByTestId("partial-katex-span");
    const innerTextNode = katexSpan.querySelector(".mord")!.firstChild!;
    const range = document.createRange();
    range.setStart(innerTextNode, 2); // Start INSIDE .katex!
    range.setEnd(pEl.lastChild!, (pEl.lastChild!.textContent || "").length);
    range.getBoundingClientRect = () => ({
      left: 200,
      top: 180,
      right: 340,
      bottom: 200,
      width: 140,
      height: 20,
      x: 200,
      y: 180,
      toJSON: () => ({}),
    });
    const sel = window.getSelection();
    sel?.removeAllRanges();
    sel?.addRange(range);
    fireEvent.mouseUp(pEl);
    fireEvent.click(screen.getByTestId("answer-selection-drill-branch"));
    expect(onDrillBranch).toHaveBeenCalledTimes(1);
    const branchDetail = onDrillBranch.mock.calls[0][0];
    expect(branchDetail.anchorQuote.startsWith("$f(a)=f(b)$")).toBe(true);
    expect(countUnclosedMathDelimiters(branchDetail.question)).toBe(0);
    cleanup();

    // 4. Reload hydration of depth-3 tree restores depth advisory banner AND deleting L3 clears it;
    //    rapid double-click on a prereq pill coalesces to 1 stream request while awaiting root upsert
    const d0 = makePersistedNode({ node_id: "h_d0", parent_id: null, depth: 0, action_kind: "root", question: "Q0", answer_markdown: "A0" });
    const d1 = makePersistedNode({ node_id: "h_d1", parent_id: "h_d0", depth: 1, question: "Q1", answer_markdown: "A1" });
    const d2 = makePersistedNode({ node_id: "h_d2", parent_id: "h_d1", depth: 2, question: "Q2", answer_markdown: "A2" });
    const d3 = makePersistedNode({ node_id: "h_d3", parent_id: "h_d2", depth: 3, question: "Q3", answer_markdown: "A3" });
    let streamCalls = 0;
    let releaseStream!: () => void;
    const streamGate = new Promise<void>((res) => {
      releaseStream = res;
    });

    vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = String(input);
      const method = (init?.method || "GET").toUpperCase();
      if (method === "DELETE" && url.includes("/api/chat/btw/drill-tree/nodes/")) {
        return Promise.resolve(new Response(JSON.stringify({ deleted_count: 1 }), { status: 200 }));
      }
      if (url.includes("/api/chat/btw/drill-tree/stream")) {
        streamCalls += 1;
        const encoder = new TextEncoder();
        const stream = new ReadableStream<Uint8Array>({
          async start(controller) {
            controller.enqueue(
              encoder.encode(
                `event: meta\ndata: ${JSON.stringify({
                  node_id: "dn_coalesced",
                  parent_id: "h_d2",
                  depth: 3,
                  session_id: "sess-r2",
                  workspace_id: "ws-r2",
                  page_number: 2,
                  anchor_quote: "费马引理",
                  action_kind: "prereq",
                  question: "讲讲费马引理",
                  reused: false,
                })}\n\n`,
              ),
            );
            await streamGate;
            controller.enqueue(encoder.encode(`event: delta\ndata: ${JSON.stringify({ node_id: "dn_coalesced", text: "唯一回答" })}\n\n`));
            controller.enqueue(
              encoder.encode(
                `event: done\ndata: ${JSON.stringify({
                  node: makePersistedNode({ node_id: "dn_coalesced", parent_id: "h_d2", depth: 3, question: "讲讲费马引理", answer_markdown: "唯一回答" }),
                  prereq_concepts: d2.prereq_concepts,
                  latency_ms: 10,
                  ttft_ms: 5,
                  status: "ok",
                  source: "llm",
                  copyable_prompt: "",
                })}\n\n`,
              ),
            );
            controller.close();
          },
        });
        return Promise.resolve(new Response(stream, { status: 200, headers: { "Content-Type": "text/event-stream" } }));
      }
      return Promise.resolve(
        new Response(
          JSON.stringify({ session_id: "sess-r2", workspace_id: "ws-r2", nodes: [d0, d1, d2, d3], roots: [], total_count: 4, max_depth: 3 }),
          { status: 200 },
        ),
      );
    });

    const onHasNodesChange = vi.fn();
    render(
      <FastAskThread
        turns={[]}
        sessionId="sess-r2"
        workspaceId="ws-r2"
        enableDrillTree={true}
        onHasNodesChange={onHasNodesChange}
        onAskPrereq={vi.fn()}
        onUpgrade={vi.fn()}
        onRate={vi.fn()}
        onRephrase={vi.fn()}
        onCancel={vi.fn()}
        onClear={vi.fn()}
      />,
    );

    // Hydrated L3 tree MUST display depth advisory banner AND notify onHasNodesChange(true)
    const advisory = await screen.findByTestId("drill-tree-depth-advisory");
    expect(advisory.textContent).toContain("3");
    expect(onHasNodesChange).toHaveBeenCalledWith(true);

    // Deleting L3 MUST clear the depth advisory banner cleanly
    fireEvent.click(screen.getByTestId("drill-delete-node-h_d3"));
    await waitFor(() => {
      expect(screen.queryByTestId("drill-tree-depth-advisory")).toBeNull();
    });

    // Rapid double-click on the same prereq pill fires ONLY 1 stream request
    const pill = screen.getByTestId("drill-prereq-h_d2-c1");
    fireEvent.click(pill);
    fireEvent.click(pill);
    releaseStream();
    const coalescedCard = await screen.findByTestId("drill-node-dn_coalesced");
    expect(coalescedCard).toBeTruthy();
    expect(streamCalls).toBe(1);
    await waitFor(() => {
      expect(screen.getByTestId("drill-answer-text-dn_coalesced").textContent).toBe("唯一回答");
    });
  });

  it("11. Breadcrumb math previews flatten tall \\dfrac/\\frac/matrices cleanly without vertical clipping in Tree and Timeline views", async () => {
    // Pure formatter edge cases
    expect(
      formatBreadcrumbMathPreview("请围绕「$\\dfrac{f(b)-f(a)}{b-a} = f'(\\xi)$」展开"),
    ).toBe("请围绕「$(f(b)-f(a))/(b-a) = f'(\\xi)$」展开");
    expect(formatBreadcrumbMathPreview("连分式 $\\frac{1}{1+\\frac{1}{x}}$")).toBe(
      "连分式 $1/(1+1/x)$",
    );
    expect(formatBreadcrumbMathPreview("三角 $\\sin\\frac{x}{2}$ 与 $\\frac{1}{\\pi}x$")).toBe(
      "三角 $\\sin x/2$ 与 $1/\\pi x$",
    );
    expect(
      formatBreadcrumbMathPreview("$\\left\\lvert \\dfrac{f(b)-f(a)}{b-a} \\right\\rvert$"),
    ).toBe("$\\lvert (f(b)-f(a))/(b-a) \\rvert$");
    expect(
      formatBreadcrumbMathPreview("矩阵 $\\begin{pmatrix}1 & 1 \\\\ 0 & 1\\end{pmatrix}$"),
    ).toBe("矩阵 $(1, 1; 0, 1)$");
    expect(
      formatBreadcrumbMathPreview("$\\displaystyle \\lim\\limits_{x\\to 0} \\frac{\\sin x}{x}$"),
    ).toBe("$\\lim\\nolimits_{x\\to 0} (\\sin x)/x$");
    expect(formatBreadcrumbMathPreview("命令 `echo $HOME` 与 $\\tfrac{1}{2}$")).toBe(
      "命令 `echo $HOME` 与 $1/2$",
    );
    expect(
      countUnclosedMathDelimiters(
        formatBreadcrumbMathPreview("未闭合 $\\dfrac{f(b)-f(a)}{b-a}"),
      ),
    ).toBe(0);

    // DOM verification across Tree & Timeline breadcrumbs
    const l0Turn = makeRootTurn({
      id: "turn-frac-root",
      question: "为什么 $\\dfrac{f(b)-f(a)}{b-a} = f'(\\xi)$ 成立？",
    });
    const l1 = makePersistedNode({
      node_id: "dn_frac_l1",
      parent_id: "turn-frac-root",
      depth: 1,
      question: "请解释差商 $$\\frac{f(x)-f(c)}{x-c}$$ 的几何含义",
      answer_markdown: "割线斜率。",
    });
    const l2 = makePersistedNode({
      node_id: "dn_frac_l2",
      parent_id: "dn_frac_l1",
      depth: 2,
      question: "举个尖点反例",
      answer_markdown: "函数 $f(x)=|x|$ 在 $x=0$ 不可导。",
    });

    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          session_id: "sess-frac-bc",
          workspace_id: "ws-frac-bc",
          nodes: [l1, l2],
          roots: [],
          total_count: 2,
          max_depth: 2,
        }),
        { status: 200 },
      ),
    );

    render(
      <FastAskThread
        turns={[l0Turn]}
        sessionId="sess-frac-bc"
        workspaceId="ws-frac-bc"
        enableDrillTree={true}
        onAskPrereq={vi.fn()}
        onUpgrade={vi.fn()}
        onRate={vi.fn()}
        onRephrase={vi.fn()}
        onCancel={vi.fn()}
        onClear={vi.fn()}
      />,
    );

    await screen.findByTestId("drill-node-dn_frac_l2");

    const l2Breadcrumb = screen.getByTestId("drill-node-breadcrumb-dn_frac_l2");
    const jumpBtns = l2Breadcrumb.querySelectorAll("button");
    expect(jumpBtns.length).toBe(2);
    for (const btn of Array.from(jumpBtns)) {
      // KaTeX renders cleanly with zero stacked .mfrac fractions and zero errors / bare '$'
      expect(btn.querySelector(".katex")).toBeTruthy();
      expect(btn.querySelector(".mfrac")).toBeNull();
      expect(btn.querySelector(".katex-error")).toBeNull();
      expect(btn.textContent || "").not.toContain("$");
      // Vertical breathing room lives inside the truncated inner label span (not outer button truncate)
      expect(btn.className).not.toContain("truncate");
      const labelSpan = btn.querySelector("span.truncate");
      expect(labelSpan).toBeTruthy();
      expect(labelSpan?.className).toContain("leading-5");
      expect(labelSpan?.className).toContain("py-0.5");
    }

    // Switch to Timeline view and verify parent link also flattens \frac without .mfrac clipping
    fireEvent.click(screen.getByTestId("drill-tree-view-toggle"));
    const timelineParentBtn = await screen.findByTestId("drill-timeline-parent-dn_frac_l2");
    expect(timelineParentBtn.querySelector(".katex")).toBeTruthy();
    expect(timelineParentBtn.querySelector(".mfrac")).toBeNull();
    expect(timelineParentBtn.querySelector(".katex-error")).toBeNull();
    expect(timelineParentBtn.textContent || "").not.toContain("$");
  });

  it("12. Regression: currency+math in breadcrumbs/capsules/streams, malformed braces, dcases/align*/choose/underbrace/substack, LaTeX path preservation, root-only rebind, and safe formula-step parent", async () => {
    // 1. Breadcrumb & capsule math with mixed currency, unclosed $, malformed braces, and tall TeX constructs
    expect(
      formatBreadcrumbMathPreview("票价 $100 时斜率是 $\\dfrac{f(b)-f(a)}{b-a}$"),
    ).toBe("票价 $100 时斜率是 $(f(b)-f(a))/(b-a)$");
    expect(formatBreadcrumbMathPreview("价格从 $10 到 $20 时 $\\dfrac{1}{2}$")).toBe(
      "价格从 $10 到 $20 时 $1/2$",
    );
    expect(formatBreadcrumbMathPreview("Budget ($100) with $\\frac{1}{2x}$")).toBe(
      "Budget ($100) with $1/(2x)$",
    );
    expect(formatBreadcrumbMathPreview("未闭合 $\\dfrac{f(b)-f(a)}{b-a}")).toBe(
      "未闭合 $(f(b)-f(a))/(b-a)$",
    );
    expect(formatBreadcrumbMathPreview("坏括号 $\\dfrac{a}{b$")).toBe("坏括号 $a/b$");
    expect(
      formatBreadcrumbMathPreview("分段 $\\begin{dcases} x & x>0 \\\\ -x & x\\le 0 \\end{dcases}$"),
    ).toBe("分段 $\\{x, x>0; -x, x\\le 0\\}$");
    expect(
      formatBreadcrumbMathPreview("对齐 $\\begin{align*} a &= \\dfrac{1}{2} \\\\ b &= 3 \\end{align*}$"),
    ).toBe("对齐 $a = 1/2; b = 3$");
    expect(formatBreadcrumbMathPreview("二项 ${n \\choose k}$ 与 $\\underbrace{a+b}_{n}$")).toBe(
      "二项 $\\mathrm{C}(n,k)$ 与 $(a+b)_{n}$",
    );
    expect(formatBreadcrumbMathPreview("堆叠 $\\sum_{\\substack{i=1\\\\j=2}}^n a_{ij}$")).toBe(
      "堆叠 $\\sum_{{i=1, j=2}}^n a_{ij}$",
    );
    expect(normalizeConceptCapsuleMath("票价 $100 与 $x^2$")).toBe("票价 $100 与 $x^2$");
    expect(normalizeConceptCapsuleMath("Budget ($100) and $x=1$")).toBe("Budget ($100) and $x=1$");

    // 2. Streaming math guard preserves parenthesized/range/slash/plus/magnitude/spaced currency
    for (const sample of [
      "Budget ($100) is fixed.",
      "门票($100)且 $x=1$",
      "Cost is $10-$20 and $x=1$.",
      "Subscription is $50/month for $n$ users.",
      "Cost is $100 and $ x+1 $.",
      "Price $50+ for $n$ items.",
      "Revenue $50k and profit $x^2$.",
    ]) {
      expect(countUnclosedMathDelimiters(sample)).toBe(0);
      const fin = sanitizeStreamingMathDisplay(sample, false).displayText;
      expect(countUnclosedMathDelimiters(fin)).toBe(0);
    }

    // 3. Client fallback Markdown preserves LaTeX colon signatures ($f:\mathbb{R}$),
    //    redacts spaced POSIX/file:// paths, and formats \dfrac wikilinks cleanly
    const sigNode = makePersistedNode({
      node_id: "r_sig",
      parent_id: null,
      depth: 0,
      action_kind: "root",
      question: "映射 $f:\\mathbb{R} \\to \\mathbb{R}$ 为什么连续？",
      answer_markdown:
        "算子 $T:\\mathcal{H} \\to \\mathcal{H}$ 与概率 $p:\\Omega \\to [0,1]$；" +
        "勿泄 /Users/John Doe/My Documents/notes.md 与 file:///Users/alice/My Notes/doc.pdf。",
      prereq_concepts: [
        { id: "p1", label: "$\\dfrac{f(b)-f(a)}{b-a}$", question: "讲讲差商" },
      ],
    });
    const fb = buildClientFallbackMarkdown({
      nodes: [sigNode],
      sessionId: "sess-sig",
      workspaceId: "ws-sig",
      language: "zh",
    });
    expect(fb.markdown).toContain("$f:\\mathbb{R} \\to \\mathbb{R}$");
    expect(fb.markdown).toContain("$T:\\mathcal{H} \\to \\mathcal{H}$");
    expect(fb.markdown).toContain("$p:\\Omega \\to [0,1]$");
    expect(fb.markdown).not.toContain("John");
    expect(fb.markdown).not.toContain("Documents");
    expect(fb.markdown).not.toContain("alice");
    expect(fb.markdown).not.toContain("Notes");
    expect(fb.markdown).toContain("[[(f(b)-f(a))÷(b-a)]]");
    expect(fb.markdown).not.toContain("[[dfrac");

    // 4. Root-only provisional session rebind on replaceState + lucern:drill-formula-step
    //    never attaches to an optimistic dn_tmp_ failed node + re-drilling an error node clears stale text
    const originalUrl = window.location.pathname + window.location.search;
    window.history.replaceState({}, "", "/learning/reading/ws-rebind?material=mat-rebind");
    const upsertSessions: string[] = [];
    const formulaParentIds: Array<string | null> = [];
    let streamCount = 0;

    vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = String(input);
      const method = (init?.method || "GET").toUpperCase();
      if (url.includes("/api/chat/btw/drill-tree/nodes") && method === "POST") {
        const body = JSON.parse(String(init?.body || "{}")) as { session_id?: string; node_id?: string };
        if (body.session_id) upsertSessions.push(body.session_id);
        return Promise.resolve(
          new Response(
            JSON.stringify({
              node: makePersistedNode({
                node_id: body.node_id || "turn-root-only",
                parent_id: null,
                depth: 0,
                session_id: body.session_id || "reading-drill:mat-rebind",
              }),
              created: false,
            }),
            { status: 200 },
          ),
        );
      }
      if (url.includes("/api/chat/btw/drill-tree/stream")) {
        streamCount += 1;
        const body = JSON.parse(String(init?.body || "{}")) as {
          action_kind?: string;
          parent_id?: string | null;
        };
        if (body.action_kind === "formula_step") {
          formulaParentIds.push(body.parent_id ?? null);
          return Promise.resolve(
            makeSseResponse([
              {
                event: "meta",
                data: {
                  node_id: "dn_formula_safe",
                  parent_id: body.parent_id,
                  depth: 1,
                  session_id: "sess-bound-root",
                  workspace_id: "ws-rebind",
                  page_number: 2,
                  anchor_quote: "x^2",
                  action_kind: "formula_step",
                  question: "解释推导步骤",
                  reused: false,
                },
              },
              { event: "delta", data: { node_id: "dn_formula_safe", text: "安全挂载到已持久化节点。" } },
              {
                event: "done",
                data: {
                  node: makePersistedNode({
                    node_id: "dn_formula_safe",
                    parent_id: body.parent_id ?? null,
                    depth: 1,
                    question: "解释推导步骤",
                    answer_markdown: "安全挂载到已持久化节点。",
                  }),
                  prereq_concepts: [],
                  latency_ms: 8,
                  ttft_ms: 4,
                  status: "ok",
                  source: "llm",
                  copyable_prompt: "",
                },
              },
            ]),
          );
        }
        if (streamCount === 1) {
          // Simulate offline failure creating an optimistic dn_tmp_ failed node
          return Promise.reject(new TypeError("Failed to fetch"));
        }
        // Re-drilling existing persisted error node `dn_err_partial` must clear stale text cleanly
        return Promise.resolve(
          makeSseResponse([
            {
              event: "meta",
              data: {
                node_id: "dn_err_partial",
                parent_id: "turn-root-only",
                depth: 1,
                session_id: "sess-bound-root",
                workspace_id: "ws-rebind",
                page_number: 2,
                anchor_quote: "罗尔定理",
                action_kind: "prereq",
                question: "请讲清罗尔定理",
                reused: true,
              },
            },
            { event: "delta", data: { node_id: "dn_err_partial", text: "全新完整答案" } },
            {
              event: "done",
              data: {
                node: makePersistedNode({
                  node_id: "dn_err_partial",
                  parent_id: "turn-root-only",
                  depth: 1,
                  question: "请讲清罗尔定理",
                  answer_markdown: "全新完整答案",
                }),
                prereq_concepts: [],
                latency_ms: 8,
                ttft_ms: 4,
                status: "ok",
                source: "llm",
                copyable_prompt: "",
              },
            },
          ]),
        );
      }
      // Initial hydration returns empty for provisional session, then a persisted partial error node for bound session
      if (url.includes("session_id=sess-bound-root")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              session_id: "sess-bound-root",
              workspace_id: "ws-rebind",
              nodes: [
                makePersistedNode({
                  node_id: "dn_err_partial",
                  parent_id: "turn-root-only",
                  depth: 1,
                  action_kind: "prereq",
                  anchor_quote: "罗尔定理",
                  question: "请讲清罗尔定理",
                  answer_markdown: "陈旧半截残留",
                  status: "error",
                }),
              ],
              roots: [],
              total_count: 1,
              max_depth: 1,
            }),
            { status: 200 },
          ),
        );
      }
      return Promise.resolve(
        new Response(
          JSON.stringify({
            session_id: "reading-drill:mat-rebind",
            workspace_id: "ws-rebind",
            nodes: [],
            roots: [],
            total_count: 0,
            max_depth: 0,
          }),
          { status: 200 },
        ),
      );
    });

    try {
      const rootOnlyTurn = makeRootTurn({
        id: "turn-root-only",
        prereqConcepts: [
          { id: "c1", label: "罗尔定理", question: "请讲清罗尔定理" },
          { id: "c2", label: "导数斜率", question: "请讲清导数斜率" },
        ],
      });

      render(
        <FastAskThread
          turns={[rootOnlyTurn]}
          onAskPrereq={vi.fn()}
          onUpgrade={vi.fn()}
          onRate={vi.fn()}
          onRephrase={vi.fn()}
          onCancel={vi.fn()}
          onClear={vi.fn()}
        />,
      );

      await waitFor(() => {
        expect(upsertSessions).toContain("reading-drill:mat-rebind");
      });

      // Bind concrete session on a root-only tree (no drill children yet) -> MUST still rebind root in SQLite!
      act(() => {
        window.history.replaceState(
          {},
          "",
          "/learning/reading/ws-rebind/sessions/sess-bound-root?material=mat-rebind",
        );
      });
      await waitFor(() => {
        expect(upsertSessions).toContain("sess-bound-root");
      });

      // Wait for hydrated persisted error node to appear, then create an optimistic dn_tmp_ error via offline click
      await screen.findByTestId("drill-node-dn_err_partial");
      fireEvent.click(screen.getByTestId("fast-ask-prereq-c2"));
      await waitFor(() => {
        expect(screen.getAllByRole("alert").length).toBeGreaterThanOrEqual(1);
      });

      // Dispatch lucern:drill-formula-step -> defaultParent MUST NOT be an optimistic `dn_tmp_` node!
      act(() => {
        window.dispatchEvent(
          new CustomEvent(DRILL_FORMULA_STEP_EVENT, {
            detail: { question: "解释推导步骤", formula: "x^2", pageNumber: 2 },
          }),
        );
      });
      await screen.findByTestId("drill-node-dn_formula_safe");
      expect(formulaParentIds.length).toBe(1);
      expect(formulaParentIds[0]).not.toMatch(/^dn_tmp_/);

      // Re-clicking prereq c1 reuses persisted error node `dn_err_partial` and replaces stale partial text cleanly
      fireEvent.click(screen.getByTestId("fast-ask-prereq-c1"));
      await waitFor(() => {
        const ans = screen.getByTestId("drill-answer-text-dn_err_partial").textContent || "";
        expect(ans).toBe("全新完整答案");
        expect(ans).not.toContain("陈旧半截残留");
      });
    } finally {
      cleanup();
      window.history.replaceState({}, "", originalUrl);
    }
  });

  it("13. Live-API OOD & Boost #1 handoff regressions: preserves LaTeX matrices in fallback .md, guards $15/month streaming & '先验证', and prevents double-dispatch on lucern:drill-formula-step", async () => {
    // 1. Client fallback .md preserves LaTeX row breaks (`\\y\end{pmatrix}`) while still redacting real UNC paths.
    const matrixNode = makePersistedNode({
      node_id: "dn_matrix_unc",
      parent_id: null,
      depth: 0,
      question: "剪切矩阵列向量计算",
      answer_markdown:
        "代回：$(A-I)v=\\begin{pmatrix}0&1\\\\0&0\\end{pmatrix}\\begin{pmatrix}x\\\\y\\end{pmatrix}=\\begin{pmatrix}y\\\\0\\end{pmatrix}=0$，与 \\\\fileserver\\share\\secret.txt 无关。",
    });
    const exported = buildClientFallbackMarkdown({
      nodes: [matrixNode],
      sessionId: "sess-matrix",
      workspaceId: "ws-matrix",
      language: "zh",
    });
    expect(exported.markdown).toContain("\\begin{pmatrix}x\\\\y\\end{pmatrix}");
    expect(exported.markdown).toContain("\\begin{pmatrix}y\\\\0\\end{pmatrix}");
    expect(exported.markdown).not.toContain("fileserver");
    expect(exported.markdown).toContain("[local-path]");

    // 2. Streaming math guard holds `$15/month` at chunk end so closing `$` does not desync subsequent `$|E_d|>1$`.
    const midStream = sanitizeStreamingMathDisplay("订阅制 $15/month", true);
    expect(midStream.hasPendingMath).toBe(true);
    expect(midStream.displayText).toBe("订阅制");
    const completedStream = sanitizeStreamingMathDisplay(
      "订阅制 $15/month$ 又提供替代锚点，需先验证 $|E_d|>1$ 再降。",
      false,
    );
    expect(countUnclosedMathDelimiters(completedStream.displayText)).toBe(0);
    expect(completedStream.displayText).toContain("$|E_d|>1$");

    // 3. CJK substring guard: "先验证" does not false-trigger Bayesian prior concept.
    const cdtPrereqs = resolveNodePrereqConcepts({
      question: "降价促销如何判断弹性？",
      answerMarkdown: "实际弹性可能被压低，需先验证 $|E_d|>1$ 再降价。",
      language: "zh",
    });
    expect(cdtPrereqs.some((p) => p.label.includes("先验概率"))).toBe(false);

    // 4. Boost #1 -> Boost #2 handoff: dispatchDrillFormulaStep returns true (cancelled),
    // skips fallback dt:reader-ask, and forwards stepLatex + formula + context cleanly.
    const streamPayloads: Array<Record<string, unknown>> = [];
    const fallbackAskSpy = vi.fn();
    window.addEventListener("dt:reader-ask", fallbackAskSpy);

    const b1Node = makePersistedNode({
      node_id: "dn_b1_step_2",
      parent_id: "turn-root-1",
      depth: 1,
      action_kind: "formula_step",
      anchor_quote: "$(A - \\lambda I)v = 0$",
      question: "请拆解第 2 步的推导直觉与依据：$(A - \\lambda I)v = 0$",
      answer_markdown: "引入单位矩阵 $I$ 才能做同型矩阵减法。",
    });
    vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = String(input);
      if (url.includes("/api/chat/btw/drill-tree/stream")) {
        streamPayloads.push(JSON.parse(String(init?.body || "{}")));
        return Promise.resolve(
          makeSseResponse([
            {
              event: "meta",
              data: {
                node_id: b1Node.node_id,
                parent_id: b1Node.parent_id,
                depth: 1,
                session_id: "sess-b1-bridge",
                workspace_id: "ws-b1-bridge",
                page_number: 3,
                anchor_quote: b1Node.anchor_quote,
                action_kind: "formula_step",
                question: b1Node.question,
                reused: false,
              },
            },
            { event: "delta", data: { node_id: b1Node.node_id, text: b1Node.answer_markdown } },
            {
              event: "done",
              data: {
                node: b1Node,
                prereq_concepts: b1Node.prereq_concepts,
                latency_ms: 15,
                ttft_ms: 6,
                status: "ok",
                source: "llm",
                copyable_prompt: "",
              },
            },
          ]),
        );
      }
      if (url.includes("/api/chat/btw/drill-tree/nodes")) {
        return Promise.resolve(new Response(JSON.stringify({ node: b1Node, created: true }), { status: 200 }));
      }
      return Promise.resolve(
        new Response(
          JSON.stringify({ session_id: "sess-b1-bridge", workspace_id: "ws-b1-bridge", nodes: [], roots: [], total_count: 0, max_depth: 0 }),
          { status: 200 },
        ),
      );
    });

    try {
      render(
        <FastAskThread
          turns={[makeRootTurn()]}
          sessionId="sess-b1-bridge"
          workspaceId="ws-b1-bridge"
          enableDrillTree={true}
          onAskPrereq={vi.fn()}
          onUpgrade={vi.fn()}
          onRate={vi.fn()}
          onRephrase={vi.fn()}
          onCancel={vi.fn()}
          onClear={vi.fn()}
        />,
      );

      let handled = false;
      act(() => {
        handled = dispatchDrillFormulaStep({
          formula: "Av = \\lambda v",
          stepIndex: 2,
          stepLatex: "(A - \\lambda I)v = 0",
          context: "Eigenvalue derivation step",
        });
      });

      expect(handled).toBe(true);
      expect(fallbackAskSpy).not.toHaveBeenCalled();

      await screen.findByTestId("drill-node-dn_b1_step_2");
      expect(streamPayloads).toHaveLength(1);
      expect(streamPayloads[0].anchor_quote).toBe("$(A - \\lambda I)v = 0$");
      expect(String(streamPayloads[0].context_excerpt)).toContain("$Av = \\lambda v$");
      expect(String(streamPayloads[0].context_excerpt)).toContain("Eigenvalue derivation step");
      expect(String(streamPayloads[0].question)).toContain("第 2 步");
    } finally {
      window.removeEventListener("dt:reader-ask", fallbackAskSpy);
    }
  });
});
