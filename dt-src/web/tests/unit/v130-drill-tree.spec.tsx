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
import {
  DRILL_FORMULA_STEP_EVENT,
  buildClientFallbackMarkdown,
  countUnclosedMathDelimiters,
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
    expect(screen.getByTestId("answer-selection-drill-branch").textContent).toContain("原地钻取");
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
    expect(alert429.textContent).toContain("429");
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
});
