import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ensureLanguage, initI18n } from "@/i18n/init";
import { ChatMessageList } from "@/features/chat/messages";
import { hasRagNoMatch, toCitations } from "@/lib/citation-sources";
import type { StreamEvent } from "@/features/chat/model/protocol";

function observationEvent(metadata: Record<string, unknown>): StreamEvent {
  return {
    type: "observation",
    content: "",
    source: "chat",
    stage: "grounding_review",
    timestamp: 1,
    metadata,
  };
}

describe("groundingReview callout sanitization and reading sources projection", () => {
  beforeEach(async () => {
    initI18n("zh");
    await ensureLanguage("zh");
  });

  it("rewrites Chinese internal auditor jargon and raw [p.61] into friendly copy with allowed pages", () => {
    const onRegenerate = vi.fn();
    render(
      <ChatMessageList
        messages={[
          { id: 1, role: "user", content: "解释当前页特征值分解" },
          {
            id: 2,
            role: "assistant",
            content: "特征值分解定理见第 61 页。",
            parentMessageId: 1,
            events: [
              observationEvent({
                trace_kind: "grounding_correction",
                severity: "danger",
                summary: "存在未获允许的页码引用[p.61]，应判为不通过。",
                invalid_pages: [61],
                allowed_pages: [66],
                can_strict_retry: true,
              }),
            ],
          },
        ]}
        isStreaming={false}
        onCopyAssistantMessage={async () => undefined}
        onRegenerateMessage={onRegenerate}
      />,
    );

    expect(screen.getByText("依据核验提示")).toBeInTheDocument();
    const calloutBody = screen.getByText(/第 61 页.*第 66 页/);
    expect(calloutBody).toBeInTheDocument();
    expect(calloutBody.textContent).not.toContain("[p.61]");
    expect(calloutBody.textContent).not.toContain("应判为不通过");
    expect(calloutBody.textContent).not.toContain("未获允许");

    fireEvent.click(screen.getByRole("button", { name: "严格重审" }));
    expect(onRegenerate).toHaveBeenCalledWith({ strictAnswerReview: true });
  });

  it("sanitizes legacy persisted observations even without invalid_pages metadata", () => {
    render(
      <ChatMessageList
        messages={[
          { id: 1, role: "user", content: "核对页码" },
          {
            id: 2,
            role: "assistant",
            content: "正文。",
            parentMessageId: 1,
            events: [
              observationEvent({
                trace_kind: "grounding_correction",
                severity: "warning",
                summary: "存在未获允许的页码引用[p.61]，应判为不通过。",
              }),
            ],
          },
        ]}
        isStreaming={false}
        onCopyAssistantMessage={async () => undefined}
        onRegenerateMessage={() => undefined}
      />,
    );

    const calloutBody = screen.getByText(/第 61 页/);
    expect(calloutBody.textContent).not.toContain("[p.");
    expect(calloutBody.textContent).not.toContain("应判为不通过");
    expect(calloutBody.textContent).not.toContain("未获允许");
  });

  it("replaces raw [p.12-13] and [S2] brackets in non-jargon summaries", () => {
    render(
      <ChatMessageList
        messages={[
          { id: 1, role: "user", content: "核对出处" },
          {
            id: 2,
            role: "assistant",
            content: "推导如下。",
            parentMessageId: 1,
            events: [
              observationEvent({
                trace_kind: "grounding_correction",
                severity: "warning",
                summary: "请对照原书 [p.12-13] 与 `[S2]` 再次确认符号定义。",
              }),
            ],
          },
        ]}
        isStreaming={false}
        onCopyAssistantMessage={async () => undefined}
        onRegenerateMessage={() => undefined}
      />,
    );

    const calloutBody = screen.getByText(/第 12-13 页.*来源 2/);
    expect(calloutBody).toBeInTheDocument();
    expect(calloutBody.textContent).not.toContain("[p.");
    expect(calloutBody.textContent).not.toContain("[S2]");
  });

  it("formats English auditor jargon and raw [p.99] into friendly English copy", async () => {
    initI18n("en");
    await ensureLanguage("en");
    render(
      <ChatMessageList
        messages={[
          { id: 1, role: "user", content: "Explain eigenvalue decomposition" },
          {
            id: 2,
            role: "assistant",
            content: "See theorem statement.",
            parentMessageId: 1,
            events: [
              observationEvent({
                trace_kind: "grounding_correction",
                severity: "danger",
                summary: "Unpermitted citation [p.99], should fail verification.",
                invalid_pages: [99],
                allowed_pages: [61],
              }),
            ],
          },
        ]}
        isStreaming={false}
        onCopyAssistantMessage={async () => undefined}
        onRegenerateMessage={() => undefined}
      />,
    );

    expect(screen.getByText("Grounding verification notice")).toBeInTheDocument();
    const calloutBody = screen.getByText(/page 99.*page 61/i);
    expect(calloutBody).toBeInTheDocument();
    expect(calloutBody.textContent).not.toContain("[p.99]");
    expect(calloutBody.textContent?.toLowerCase()).not.toContain("should fail");
    expect(calloutBody.textContent?.toLowerCase()).not.toContain("unpermitted");
  });

  it("projects synchronous reading capability sources (without KB) into clickable citations", () => {
    const materialId = "ab12cd34ef567890";
    const citations = toCitations([
      {
        type: "sources",
        metadata: {
          sources: [
            {
              type: "reading",
              material_id: materialId,
              doc_id: materialId,
              source_document_id: materialId,
              source_digest: materialId,
              document_key: "pumpkin_book.pdf",
              title: "机器学习公式详解（南瓜书）",
              locator: 62,
              physical_page: 62,
              page: 62,
              content: "第 62 页（公式 6.6）：拉格朗日函数 L(w,b,alpha) 与支持向量机约束条件。",
            },
            {
              type: "reading",
              material_id: materialId,
              doc_id: materialId,
              source_document_id: materialId,
              source_digest: materialId,
              document_key: "pumpkin_book.pdf",
              title: "机器学习公式详解（南瓜书）",
              locator: 65,
              physical_page: 65,
              page: 65,
              content: "第 65 页强对偶与 KKT 互补松弛条件：alpha_i (y_i f(x_i) - 1) = 0。",
            },
          ],
        },
      },
    ]);

    expect(citations).toHaveLength(2);
    expect(citations.map((c) => c.readerPage)).toEqual([62, 65]);
    expect(citations[0].materialId).toBe(materialId);
    expect(citations[0].title).toBe("机器学习公式详解（南瓜书）");
    expect(citations[0].quote).toContain("公式 6.6");
  });

  it("does not misreport a formula mismatch mentioning valid [p.61] as an unverified page", () => {
    render(
      <ChatMessageList
        messages={[
          { id: 1, role: "user", content: "核对公式符号" },
          {
            id: 2,
            role: "assistant",
            content: "公式推导见第 61 页。",
            parentMessageId: 1,
            events: [
              observationEvent({
                trace_kind: "grounding_correction",
                severity: "warning",
                summary: "正文 [p.61] 处的公式负号与原文不一致。",
                invalid_pages: [],
                allowed_pages: [61],
                violations: [{ code: "formula_sign_or_value_mismatch", severity: "hard" }],
              }),
            ],
          },
        ]}
        isStreaming={false}
        onCopyAssistantMessage={async () => undefined}
        onRegenerateMessage={() => undefined}
      />,
    );

    const calloutBody = screen.getByText(/正文 第 61 页 处的公式负号与原文不一致/);
    expect(calloutBody).toBeInTheDocument();
    expect(calloutBody.textContent).not.toContain("[p.61]");
    expect(calloutBody.textContent).not.toContain("未在本次已读取的原文页");
  });

  it("sanitizes extended bracket forms and Tier-1 schema jargon while excluding allowed pages", () => {
    render(
      <ChatMessageList
        messages={[
          { id: 1, role: "user", content: "核对页码" },
          {
            id: 2,
            role: "assistant",
            content: "正文。",
            parentMessageId: 1,
            events: [
              observationEvent({
                trace_kind: "grounding_correction",
                severity: "danger",
                summary: "核验失败：引用了不在白名单 allowed_pages 的 [p.99, p.100]（仅允许 [p.61]）。",
                allowed_pages: [61],
              }),
            ],
          },
        ]}
        isStreaming={false}
        onCopyAssistantMessage={async () => undefined}
        onRegenerateMessage={() => undefined}
      />,
    );

    const calloutBody = screen.getByText(/第 99 页、第 100 页.*第 61 页/);
    expect(calloutBody).toBeInTheDocument();
    expect(calloutBody.textContent).not.toContain("[p.");
    expect(calloutBody.textContent).not.toContain("allowed_pages");
    expect(calloutBody.textContent).not.toContain("白名单");
    expect(calloutBody.textContent).not.toContain("核验失败");
  });

  it("rewrites 未获授权 jargon, sanitizes semicolon [p.61; p.62], and appends ellipsis when >6 pages", () => {
    render(
      <ChatMessageList
        messages={[
          { id: 1, role: "user", content: "核对多页引用" },
          {
            id: 2,
            role: "assistant",
            content: "正文。",
            parentMessageId: 1,
            events: [
              observationEvent({
                trace_kind: "grounding_correction",
                severity: "danger",
                summary: "存在未获授权的页码引用 [p.71; p.72]。",
                invalid_pages: [71, 72, 73, 74, 75, 76, 77],
                allowed_pages: [61],
              }),
            ],
          },
        ]}
        isStreaming={false}
        onCopyAssistantMessage={async () => undefined}
        onRegenerateMessage={() => undefined}
      />,
    );

    const calloutBody = screen.getByText(/第 71 页.*第 76 页等.*第 61 页/);
    expect(calloutBody).toBeInTheDocument();
    expect(calloutBody.textContent).not.toContain("[p.");
    expect(calloutBody.textContent).not.toContain("未获授权");
  });

  it("suppresses rag no_match and renders clickable citation pills with revision when reading sources arrive in the same turn", () => {
    const materialId = "abcd9876ef543210";
    const turnEvents: StreamEvent[] = [
      {
        type: "sources",
        content: "",
        source: "immersive_reading",
        stage: "exploring",
        timestamp: 1,
        metadata: {
          trace_kind: "sources",
          sources: [
            {
              type: "reading",
              material_id: materialId,
              material_revision: 4,
              revision: 4,
              doc_id: materialId,
              source_document_id: materialId,
              source_digest: materialId,
              document_key: "pumpkin_mid_index.pdf",
              title: "南瓜书",
              locator: 62,
              physical_page: 62,
              page: 62,
              content: "第 62 页：拉格朗日对偶函数定义与支持向量机原问题约束。",
            },
          ],
        },
      },
      {
        type: "tool_result",
        content: "",
        source: "chat",
        stage: "retrieval",
        timestamp: 2,
        metadata: {
          tool: "rag",
          evidence_status: "no_match",
          tool_metadata: { evidence_status: "no_match" },
        },
      },
    ];

    expect(hasRagNoMatch(turnEvents)).toBe(false);
    const citations = toCitations(turnEvents);
    expect(citations).toHaveLength(1);
    expect(citations[0].revision).toBe(4);
    expect(citations[0].readerPage).toBe(62);

    render(
      <ChatMessageList
        messages={[
          { id: 1, role: "user", content: "讲解拉格朗日对偶" },
          {
            id: 2,
            role: "assistant",
            content: "见第 62 页 [p.62]，拉格朗日对偶将约束引入目标函数。",
            parentMessageId: 1,
            events: turnEvents,
          },
        ]}
        isStreaming={false}
        onCopyAssistantMessage={async () => undefined}
        onRegenerateMessage={() => undefined}
      />,
    );

    expect(screen.getByText("南瓜书")).toBeInTheDocument();
    expect(screen.queryByText(/未命中原文逐字片段/)).not.toBeInTheDocument();
  });
});
