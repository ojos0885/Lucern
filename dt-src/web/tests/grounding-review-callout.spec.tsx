import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ensureLanguage, initI18n } from "@/i18n/init";
import { ChatMessageList } from "@/features/chat/messages";
import { toCitations } from "@/lib/citation-sources";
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
});
