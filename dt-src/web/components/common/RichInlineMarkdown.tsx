"use client";

import "katex/dist/katex.min.css";
import React from "react";
import ReactMarkdown, { type Options } from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import rehypeTaggedMath from "@/lib/rehype-tagged-math";
import rehypeTexSource from "@/lib/rehype-tex-source";
import { protectMathDollarsForRemark } from "@/lib/latex-normalize";
import { createKatexOptions } from "@/lib/katex-config";
import { processLatexContent } from "@/lib/latex";
import { MathErrorRescueCard } from "@/shared/ui/MathErrorRescueCard";

// This entire component is lazy. Load its parser in the same dependency graph
// so the first question does not flash raw formulas while a second effect runs.
const REMARK_PLUGINS = [remarkGfm, remarkMath];
const REHYPE_PLUGINS: Options["rehypePlugins"] = [
  rehypeTaggedMath,
  [rehypeKatex, createKatexOptions()],
  rehypeTexSource as never,
];

/**
 * Phrasing-only components.
 *
 * The host is frequently a `<button>` or a `<span>`, whose content model is
 * phrasing content — a `<p>` there is invalid markup and drags the block
 * spacing of the surrounding renderer in with it. Paragraphs and headings
 * therefore collapse to their children, and the block constructs a one-line
 * question cannot contain are simply not overridden: react-markdown will not
 * produce them from the inline grammar these strings use.
 */
const COMPONENTS = {
  img: ({ alt }: { alt?: string }) => <>{alt}</>,
  p: ({ children }: { children?: React.ReactNode }) => <>{children}</>,
  h1: ({ children }: { children?: React.ReactNode }) => (
    <strong>{children}</strong>
  ),
  h2: ({ children }: { children?: React.ReactNode }) => (
    <strong>{children}</strong>
  ),
  h3: ({ children }: { children?: React.ReactNode }) => (
    <strong>{children}</strong>
  ),
  code: ({ children }: { children?: React.ReactNode }) => (
    <code className="rounded bg-[color-mix(in_srgb,var(--foreground)_8%,transparent)] px-1 py-px font-mono text-[0.92em]">
      {children}
    </code>
  ),
  a: ({ children }: { children?: React.ReactNode }) => (
    <span className="underline underline-offset-2">{children}</span>
  ),
  // A question stem is one line; a hard break inside it should not open a
  // block box the card then has to lay out around.
  br: () => <span> </span>,
  // Parity with RichMarkdownRenderer: intercept Layer 3/4 `.dt-math-error` nodes
  // so broken LaTeX shows MathErrorRescueCard instead of raw red `#cc0000`, and
  // keep promoted `.katex-display` inline inside phrasing hosts (<button>/<legend>).
  span: ({
    node,
    className,
    children,
    ...props
  }: {
    node?: { properties?: Record<string, unknown> };
    className?: string;
    children?: React.ReactNode;
    [key: string]: unknown;
  }) => {
    const classes = String(className || "");
    if (classes.includes("dt-math-error")) {
      const fallbackTex = String(node?.properties?.dataFallbackTex ?? "").trim();
      if (fallbackTex) {
        return <MathErrorRescueCard tex={fallbackTex} display={false} />;
      }
    }
    if (classes.includes("katex-display")) {
      return (
        <span
          className={`${classes} !my-0 inline-block align-baseline`}
          {...props}
        >
          {children}
        </span>
      );
    }
    return (
      <span className={className} {...props}>
        {children}
      </span>
    );
  },
} as const;

export default function RichInlineMarkdown({ content }: { content: string }) {
  return (
    <ReactMarkdown
      remarkPlugins={REMARK_PLUGINS}
      rehypePlugins={REHYPE_PLUGINS}
      components={COMPONENTS as any}
    >
      {protectMathDollarsForRemark(processLatexContent(content))}
    </ReactMarkdown>
  );
}
