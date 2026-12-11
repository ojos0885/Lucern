import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      opts
        ? Object.entries(opts).reduce(
            (acc, [k, v]) => acc.replaceAll(`{{${k}}}`, String(v)),
            key,
          )
        : key,
    i18n: { language: "zh" },
  }),
}));

import {
  extractVisualInspectedPages,
  hasRagNoMatch,
  type CitationEvent,
} from "@/lib/citation-sources";
import CitationSources from "@/components/chat/home/CitationSources";

describe("R83 Batch C trust micro-feedback", () => {
  it("extracts visual-on-hit pages and detects honest RAG 0-hit without flagging casual chat", () => {
    const visualEvents: CitationEvent[] = [
      {
        type: "tool_result",
        metadata: {
          tool: "rag",
          tool_metadata: {
            visual_on_hit_pages: [{ document_key: "calc.pdf", page: 42 }],
          },
        },
      },
    ];
    expect(extractVisualInspectedPages(visualEvents).has("calc.pdf:42")).toBe(true);
    expect(hasRagNoMatch(visualEvents)).toBe(false);

    // Casual chat with no RAG events never shows a 0-hit notice
    expect(hasRagNoMatch([{ type: "text", metadata: {} }])).toBe(false);

    // Explicit RAG no_match with no sources shows notice
    const noMatchEvents: CitationEvent[] = [
      {
        type: "tool_result",
        metadata: {
          tool: "rag",
          tool_metadata: { evidence_status: "no_match" },
        },
      },
    ];
    expect(hasRagNoMatch(noMatchEvents)).toBe(true);
  });

  it("renders honest 0-hit notice only for RAG no_match and visual badge for inspected pages", () => {
    const { rerender, container } = render(
      <CitationSources events={[{ type: "text", metadata: {} }]} answer="Hello!" />,
    );
    expect(container.firstChild).toBeNull();

    rerender(
      <CitationSources
        events={[
          {
            type: "tool_result",
            metadata: { tool: "rag", evidence_status: "no_match" },
          },
        ]}
        answer="General answer"
      />,
    );
    expect(screen.getByTestId("rag-no-match-notice")).toBeTruthy();

    rerender(
      <CitationSources
        events={[
          {
            type: "sources",
            metadata: {
              sources: [
                {
                  kb_name: "calc",
                  document_key: "calc.pdf",
                  title: "Calculus",
                  physical_page: 42,
                  source_digest: "d".repeat(64),
                  content: "Derivative curve diagram",
                },
              ],
            },
          },
          {
            type: "tool_result",
            metadata: {
              tool: "rag",
              visual_on_hit_pages: [{ document_key: "calc.pdf", page: 42 }],
            },
          },
        ]}
        answer="见 PDF 第42页 图示"
      />,
    );
    expect(screen.getByTestId("citation-visual-verified")).toBeTruthy();
  });
});
