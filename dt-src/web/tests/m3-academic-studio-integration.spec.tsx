import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      opts && typeof opts.count !== "undefined" ? `${key}:${opts.count}` : key,
    i18n: { language: "en" },
  }),
}));

vi.mock("next/link", () => ({
  default: ({
    href,
    children,
    ...props
  }: {
    href: string;
    children: React.ReactNode;
  }) => (
    <a href={href} {...props}>
      {children}
    </a>
  ),
}));

vi.mock("@/lib/notifications", () => ({
  notify: vi.fn(),
}));

vi.mock("@/lib/workspace-scope", () => ({
  activeWorkspaceId: () => "ws-1",
  scopedUrl: (u: string) => u,
}));

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => <div>{content}</div>,
}));

vi.mock("@/shared/ui/InlineMathText", () => ({
  InlineMathText: ({ text }: { text: string }) => <span>{text}</span>,
}));

vi.mock("@/lib/svg-sanitize", () => ({
  sanitizeSvg: (raw: string) => raw,
}));

vi.mock("@/lib/practice-export-api", () => ({
  listObsidianVaults: vi.fn(async () => ({ vaults: [] })),
}));

vi.mock("@/lib/closed-loop-api", () => ({
  smartExtractQuestions: vi.fn(),
  smartCommitQuestions: vi.fn(),
}));

import { PdfSnipActions } from "@/components/reading/PdfSnipActions";
import { quoteTarget } from "@/components/reading/PdfDocumentView";

describe("M3-04 Reading Snip & Quote Target Integration", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("PdfSnipActions unfolds high-frequency actions directly in a single row on textbook track", async () => {
    const capture = {
      locator: 4,
      screenRect: { left: 100, top: 100, width: 200, height: 80 },
      normRect: [0.1, 0.2, 0.5, 0.6] as [number, number, number, number],
      bbox: [100, 200, 500, 600] as [number, number, number, number],
      dataUrl: "data:image/png;base64,AAAA",
    };

    render(
      <PdfSnipActions
        initialCapture={capture}
        materialId="book-1"
        materialTitle="Calculus"
        materialKind="general"
        onSaveExcerpt={vi.fn(async () => true)}
        onDismiss={vi.fn()}
      />,
    );

    const bar = screen.getByTestId("pdf-area-snip-bar");
    expect(screen.queryByTestId("snip-more-btn")).toBeNull();
    expect(screen.queryByTestId("snip-more-menu")).toBeNull();
    expect(screen.getByTestId("snip-ask-companion")).toBeInTheDocument();
    expect(screen.getByTestId("snip-save-excerpt")).toBeInTheDocument();
    expect(screen.getByTestId("snip-harvest-fsrs")).toBeInTheDocument();
    expect(screen.getByTestId("snip-make-occlusion")).toBeInTheDocument();

    const buttons = bar.querySelectorAll("button");
    expect(buttons[buttons.length - 1]).toHaveAttribute("data-testid", "snip-dismiss-btn");
    expect(screen.queryByTestId("snip-to-studio-btn")).toBeNull();
  });

  it("PdfDocumentView quoteTarget matches 中文图/表, Tab., and Eq./Equation labels", () => {
    expect(quoteTarget("[source figure] 图 1 系统总览").needles).toEqual([
      "图 1 系统总览",
      "图 1",
    ]);
    expect(quoteTarget("[source table] 表 2.1 对比实验").needles).toEqual([
      "表 2.1 对比实验",
      "表 2.1",
    ]);
    expect(quoteTarget("[source table] Tab. 3 Ablations").needles).toEqual([
      "Tab. 3 Ablations",
      "Tab. 3",
    ]);
    expect(quoteTarget("[source figure] Eq. (1) Attention weight").needles).toEqual([
      "Eq. (1) Attention weight",
      "Eq. (1)",
    ]);
    expect(quoteTarget("[source figure] Equation 4.2 Loss bound").needles).toEqual([
      "Equation 4.2 Loss bound",
      "Equation 4.2",
    ]);
  });
});
