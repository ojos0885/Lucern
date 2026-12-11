import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import SimpleMarkdownRenderer from "@/components/common/SimpleMarkdownRenderer";
import RichMarkdownRenderer from "@/components/common/RichMarkdownRenderer";
import { initI18n } from "@/i18n/init";
import { STREAMING_MATH_PLACEHOLDER } from "@/lib/markdown-display";

beforeEach(() => { initI18n("en"); });

describe.each([SimpleMarkdownRenderer, RichMarkdownRenderer])("%s shared Markdown", Renderer => {
  it("clusters adjacent pages of one book inside emphasis and keeps each other book's destination", () => {
    render(<Renderer content="**结论（线性代数，PDF物理页 12）（线性代数，PDF物理页 15）（概率论，PDF物理页 4）**" />);
    const first = screen.getByRole("button", { name: "线性代数 · p.12, 15" });
    expect(first).toHaveTextContent("p.12, 15");
    expect(first.closest("strong")).toBeInTheDocument();
    expect(first.parentElement!.previousSibling!.textContent).toContain("\u2060");
    expect(screen.getAllByRole("button")).toHaveLength(2);
    const jump = vi.fn();
    window.addEventListener("dt:citation-jump", jump);
    try {
      fireEvent.click(first);
      expect(jump.mock.calls[0][0].detail).toMatchObject({ source: "线性代数", page: 12 });
      fireEvent.click(screen.getByRole("button", { name: "概率论 · p.4" }));
      expect(jump.mock.calls[1][0].detail).toMatchObject({ source: "概率论", page: 4 });
    } finally {
      window.removeEventListener("dt:citation-jump", jump);
    }
  });

  it("renders citations in lists and cells, preserving literal code and link labels", () => {
    const cite = "(Algebra, physical page 8)";
    const { container } = render(<Renderer content={[
      "- *See " + cite + "*",
      "",
      "| **Header " + cite + "** | Evidence |",
      "| --- | --- |",
      "| " + cite + " | sample |",
      "",
      "[" + cite + "](#source) and " + "`" + cite + "`",
      "",
      "```txt\n" + cite + "\n```",
    ].join("\n")} />);
    for (const selector of ["li em", "th strong", "td"]) {
      expect(container.querySelector(selector + " .dt-cite-pill")).toHaveTextContent("p.8");
    }
    expect(screen.getByRole("link", { name: cite })).toHaveTextContent(cite);
    expect(container.querySelectorAll("code")).toHaveLength(2);
    for (const code of container.querySelectorAll("code")) expect(code.textContent).toBe(cite);
    expect(container.querySelector("a button, code button, pre button")).toBeNull();
  });

  it("unwraps only a bold source marker and recognizes definition callouts", () => {
    const { container } = render(<Renderer content={"**[原文]** A definition.\n\n**[推导] Bold words** are preserved.\n\n> [!DEF] A set of outcomes."} />);
    expect(container.querySelector('[data-answer-band="source"] p')).toHaveTextContent("A definition.");
    expect(container.querySelector('[data-answer-band="derive"] strong')).toHaveTextContent("Bold words");
    const block = container.querySelector('blockquote[data-callout="def"]');
    expect(block).toHaveTextContent("Definition");
    expect(block).toHaveTextContent("A set of outcomes.");
    expect(block).not.toHaveTextContent("[!DEF]");
  });

  it("defers sentence chunking until the stream completes", () => {
    const text = "在给定范围内，所有比较都需要保持同样的假设条件，才能复核推导。".repeat(18);
    const { container, rerender } = render(<Renderer content={text} isStreaming />);
    expect(container.querySelector(".dt-reading-chunk")).toBeNull();
    expect(container.textContent).toBe(text);
    rerender(<Renderer content={text} isStreaming={false} />);
    expect(container.querySelectorAll(".dt-reading-chunk").length).toBeGreaterThan(1);
    expect(container.textContent).toBe(text);
  });

  it("mounts a stable formula box for the live display math placeholder", () => {
    const { container } = render(<Renderer content={"Proof.\n\n" + STREAMING_MATH_PLACEHOLDER} isStreaming />);
    expect(container.querySelector(".dt-math-streaming")).toHaveAttribute("aria-busy", "true");
    expect(container.textContent).toBe("Proof.");
  });

  it("loads only local images and passive raster data, honors enableImages", () => {
    const content = [
      "![remote](https://images.example.org/pixel.png)",
      "![network-path](//images.example.org/pixel.png)",
      "![figure](/media/chart.png)",
      "![inline](data:image/png;base64,AAAA)",
    ].join("\n\n");
    const { container, rerender } = render(<Renderer content={content} />);
    expect(screen.getByText("remote")).toBeInTheDocument();
    expect(screen.getByText("network-path")).toBeInTheDocument();
    expect(screen.getAllByRole("img").map(img => img.getAttribute("src"))).toEqual([
      "/media/chart.png", "data:image/png;base64,AAAA",
    ]);
    rerender(<Renderer content={content} enableImages={false} />);
    expect(container.querySelector("img")).toBeNull();
  });
});
