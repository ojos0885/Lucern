import { render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import InlineMarkdown from "@/components/common/InlineMarkdown";
import MarkdownRenderer from "@/components/common/MarkdownRenderer";
import { markdownBlocks } from "@/components/common/MemoizedMarkdown";
import { hasAllowedHtmlTag } from "@/lib/markdown-display";

// Hold the rich chunk in flight; its actual loading component must receive
// fresh props throughout the stream, including on successive renders.
vi.mock("next/dynamic", () => ({
  default: (_load: unknown, options: { loading: () => React.ReactNode }) => options.loading,
}));

it("conceals formula source in both cold frames while preserving prose, currency and code", async () => {
  const content = [
    "## Worked example", "",
    "First compute $x^2$; the fees are $5 and $10.", "",
    "$$", "\\frac{1}{2}", "$$", "",
    "~~~text", "$fixture$", "~~~", "",
    "Resume here.",
  ].join("\n");
  const view = render(<MarkdownRenderer content={content} />);
  function checkPreview() {
    expect(view.container).toHaveTextContent("Resume here.");
    expect(view.container).not.toHaveTextContent("$x^2$");
    expect(view.container).not.toHaveTextContent("\\frac");
    expect(view.container.querySelector(".dt-math-streaming")).toBeInTheDocument();
  }
  // The first render can still be waiting for the lightweight Markdown parser.
  checkPreview();
  await screen.findByRole("heading", { name: "Worked example" });
  checkPreview();
  expect(view.container).toHaveTextContent("the fees are $5 and $10.");
  expect(view.container.querySelector("pre code")?.textContent).toBe("$fixture$");
});

it("keeps a cold inline choice readable until its formula renders", async () => {
  const text = "Compare $5 and $10 using $\\frac{1}{2}$.";
  const view = render(<InlineMarkdown content={text} />);
  expect(view.container.textContent).toBe("Compare $5 and $10 using ….");
  await waitFor(() => expect(view.container.querySelector(".katex")).toBeInTheDocument());
  expect(view.container).toHaveTextContent("Compare $5 and $10 using");
});

it("keeps the last visible document live while the rich chunk is pending", async () => {
  const view = render(<MarkdownRenderer content={"## Prior heading\n\nFirst paragraph."} isStreaming />);
  await screen.findByRole("heading", { name: "Prior heading" });
  view.rerender(<MarkdownRenderer content={"## Prior heading\n\nFirst paragraph. $x$"} isStreaming />);
  expect(screen.getByRole("heading", { name: "Prior heading" })).toBeInTheDocument();
  view.rerender(<MarkdownRenderer content={"## Prior heading\n\nFirst paragraph. $x$\n\nNext paragraph."} isStreaming />);
  expect(screen.getByText("Next paragraph.")).toBeInTheDocument();
});

it("keeps independent blocks memoizable around inequalities and literal tags", () => {
  const source = "First.\n\n$x<a$ and Array<T>.\n\n`<details>`";
  expect(hasAllowedHtmlTag(source)).toBe(false);
  expect(markdownBlocks(source)).toHaveLength(3);
  expect(hasAllowedHtmlTag("```html\n<details>\n```")).toBe(false);
  expect(hasAllowedHtmlTag("$x <sub> y$")).toBe(false);
  expect(markdownBlocks("First.\n\n<details>\ntext\n</details>")).toHaveLength(1);
});
