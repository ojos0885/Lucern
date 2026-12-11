"use client";

import React from "react";
import { useTranslation } from "react-i18next";
import Tooltip from "@/shared/ui/Tooltip";
import { STREAMING_MATH_PLACEHOLDER } from "@/lib/markdown-display";
import type { MarkdownRendererProps } from "./markdown-renderer-types";

export function markdownRootClasses(variant: MarkdownRendererProps["variant"]) {
  if (variant === "trace") return "md-renderer max-w-none font-sans text-[length:var(--dt-text-caption)] leading-[var(--dt-leading-caption)] text-[var(--muted-foreground)]";
  if (variant === "compact") return "md-renderer prose prose-sm dt-learning-prose max-w-none font-sans";
  return "md-renderer prose dt-learning-prose font-sans";
}

const BAND_MARK = /^[\[【]\s*(原文|推导|补充|source|derivation|background)\s*[\]】]\s*[:：]?\s*/i;
const BAND_LABEL = { source: "Textbook excerpt", derive: "Derivation", extra: "Background" } as const;

const INLINE_BOOK_CITATION_RE =
  /([（(])([^（）()\n]{2,110}?)[,，]\s*(?:PDF\s*物理页|物理页|PDF\s+physical\s+pages?|physical\s+pages?|pages?|第|p\.?|pp\.?)\s*(\d+(?:\s*[-–—]\s*\d+)?)\s*页?([）)])/gi;

function dispatchCitationJump(source: string, rawPage: string) {
  if (typeof window === "undefined") return;
  const pageNum = Number.parseInt(rawPage, 10);
  window.dispatchEvent(
    new CustomEvent("dt:citation-jump", {
      detail: { source, page: Number.isFinite(pageNum) && pageNum >= 1 ? pageNum : 1, rawPage },
    }),
  );
}

/** Only adjacent references to the same work share a jump target. */
function citedText(text: string): React.ReactNode {
  const matches = Array.from(text.matchAll(INLINE_BOOK_CITATION_RE));
  if (!matches.length) return text;
  const nodes: React.ReactNode[] = [];
  let cursor = 0;
  for (let i = 0; i < matches.length; i++) {
    const first = matches[i];
    const source = first[2].trim();
    const pages = [first[3].replace(/\s+/g, "")];
    nodes.push(text.slice(cursor, first.index), "\u2060");
    cursor = first.index + first[0].length;
    while (i + 1 < matches.length) {
      const next = matches[i + 1];
      if (next[2].trim() !== source || !/^[\s,，;；、]*$/.test(text.slice(cursor, next.index))) break;
      pages.push(next[3].replace(/\s+/g, ""));
      cursor = next.index + next[0].length;
      i++;
    }
    const label = "p." + pages.join(", ");
    const tooltip = source + " · " + label;
    nodes.push(
      <Tooltip key={first.index} label={tooltip} side="top" className="dt-cite-reference">
        <button
          type="button"
          className="dt-cite-pill cursor-pointer"
          data-citation-source={source}
          data-citation-page={pages[0]}
          aria-label={tooltip}
          onClick={() => dispatchCitationJump(source, pages[0])}
        >
          {label}
        </button>
      </Tooltip>,
    );
  }
  nodes.push(text.slice(cursor));
  return nodes;
}

const CITATION_CONTAINERS = new Set(["p", "li", "td", "th", "strong", "em"]);

type MarkdownChild = { children?: React.ReactNode; className?: string; node?: { tagName?: string } };

function elementTag(child: React.ReactElement<MarkdownChild>) {
  return typeof child.type === "string" ? child.type : child.props.node?.tagName;
}

export function transformInlineCitations(nodes: React.ReactNode): React.ReactNode {
  return React.Children.map(nodes, (child) => {
    if (typeof child === "string") return citedText(child);
    if (!React.isValidElement<MarkdownChild>(child)) return child;
    if (!CITATION_CONTAINERS.has(elementTag(child) ?? "") || /\bkatex\b/.test(child.props.className ?? "")) return child;
    return React.cloneElement(child, { children: transformInlineCitations(child.props.children) });
  });
}

function readingChunks(parts: React.ReactNode[]) {
  const length = parts.reduce<number>((sum, part) => sum + (typeof part === "string" ? part.length : 0), 0);
  const isCjk = parts.some((part) => typeof part === "string" && /[\u3400-\u9fff]/u.test(part));
  // Only softly breathe genuinely dense multi-sentence walls of text; keep normal paragraphs intact.
  const minWallLength = isCjk ? 360 : 620;
  if (length < minWallLength) return transformInlineCitations(parts);
  const groups: React.ReactNode[][] = [[]];
  let size = 0;
  let sentenceCount = 0;
  for (const part of parts) {
    if (typeof part !== "string") { groups.at(-1)!.push(part); continue; }
    const pieces = part.split(/(?<=[。！？][”’」』）)]{0,2})(?=[^（(《【\s])|(?<=[.!?])(?=\s+[A-Z])/u);
    for (let index = 0; index < pieces.length; index++) {
      const piece = pieces[index];
      groups.at(-1)!.push(piece);
      size += piece.length;
      sentenceCount += 1;
      const threshold = /[\u3400-\u9fff]/u.test(piece) ? 280 : 480;
      if (sentenceCount >= 3 && size >= threshold && index < pieces.length - 1) {
        groups.push([]);
        size = 0;
        sentenceCount = 0;
      }
    }
  }
  if (groups.length === 1) return transformInlineCitations(parts);
  return groups.map((group, index) => (
    <span className="dt-reading-chunk" key={index}>
      {transformInlineCitations(group)}
    </span>
  ));
}

/** Presentation only: preserve text, inline formulae, links and source markers. */
export function MarkdownParagraph({
  children, isStreaming = false, ...props
}: React.HTMLAttributes<HTMLParagraphElement> & { isStreaming?: boolean }) {
  const { t } = useTranslation();
  const parts = React.Children.toArray(children);
  if (parts.length === 1 && parts[0] === STREAMING_MATH_PLACEHOLDER) {
    return <p {...props}><span className="dt-math-streaming" aria-busy="true" /></p>;
  }
  const renderParts = isStreaming ? transformInlineCitations : readingChunks;
  const first = parts[0];
  const bold = React.isValidElement<MarkdownChild>(first) && elementTag(first) === "strong" ? first : null;
  const leading = bold ? React.Children.toArray(bold.props.children) : parts;
  const lead = leading[0];
  const match = typeof lead === "string" ? BAND_MARK.exec(lead) : null;
  if (!match) {
    const calloutMatch = typeof lead === "string" ? CALLOUT_RE.exec(lead) : null;
    if (calloutMatch) {
      const remainder = [(lead as string).slice(calloutMatch[0].length), ...leading.slice(1)];
      const rest = bold ? [
        ...(remainder.some(child => typeof child !== "string" || child.length > 0)
          ? [React.cloneElement(bold, { children: remainder })] : []),
        ...parts.slice(1),
      ] : remainder;
      if (rest.some(part => typeof part !== "string" || part.trim())) {
        const meta = calloutMeta(calloutMatch[1]);
        return (
          <div data-callout={meta.kind} className="dt-callout">
            <span className="dt-callout__label">{t(meta.labelKey)}</span>
            <p {...props}>{renderParts(rest)}</p>
          </div>
        );
      }
    }
    return <p {...props}>{renderParts(parts)}</p>;
  }
  const remainder = [(lead as string).slice(match[0].length), ...leading.slice(1)];
  const rest = bold ? [
    ...(remainder.some(child => typeof child !== "string" || child.length > 0)
      ? [React.cloneElement(bold, { children: remainder })] : []),
    ...parts.slice(1),
  ] : remainder;
  if (!rest.some(part => typeof part !== "string" || part.trim())) return <p {...props}>{children}</p>;
  const marker = match[1].toLowerCase();
  const kind = marker === "推导" || marker === "derivation" ? "derive" : marker === "补充" || marker === "background" ? "extra" : "source";
  return <div data-answer-band={kind} className="dt-answer-band">
    <span className="dt-answer-band__label">{t(BAND_LABEL[kind])}</span>
    <p {...props}>{renderParts(rest)}</p>
  </div>;
}

/** Native horizontal scrolling also works with keyboard focus at narrow widths. */
export function MarkdownTable({ children, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  const { t } = useTranslation();
  return <div {...props} className="dt-markdown-table" tabIndex={0} role="region" aria-label={t("Scrollable table")}>
    {children}
  </div>;
}

const CALLOUT_RE = /^\s*\[!(KEY|IMPORTANT|TIP|DEF|定义|WARN|WARNING|NOTE|PITFALL|关键结论|直觉|易错|提示)\]\s*/i;
type CalloutKind = "key" | "tip" | "def" | "warn" | "note";

function calloutMeta(rawTag: string): { kind: CalloutKind; labelKey: string } {
  const tag = rawTag.toLowerCase();
  if (tag === "key" || tag === "important" || tag === "关键结论") {
    return { kind: "key", labelKey: "Key takeaway" };
  }
  if (tag === "tip" || tag === "直觉") {
    return { kind: "tip", labelKey: "Intuition" };
  }
  if (tag === "def" || tag === "定义") {
    return { kind: "def", labelKey: "Definition" };
  }
  if (tag === "warn" || tag === "warning" || tag === "pitfall" || tag === "易错") {
    return { kind: "warn", labelKey: "Common pitfall" };
  }
  return { kind: "note", labelKey: "Note" };
}

function stripCalloutPrefix(children: React.ReactNode): {
  meta: { kind: CalloutKind; labelKey: string };
  body: React.ReactNode[];
} | null {
  const nodes = React.Children.toArray(children);
  for (let i = 0; i < nodes.length; i++) {
    const node = nodes[i];
    if (typeof node === "string" && !node.trim()) continue;
    if (typeof node === "string") {
      const match = CALLOUT_RE.exec(node);
      if (!match) return null;
      const trimmed = node.slice(match[0].length);
      const next = [...nodes];
      if (trimmed) next[i] = trimmed;
      else next.splice(i, 1);
      return { meta: calloutMeta(match[1]), body: next };
    }
    if (React.isValidElement<{ children?: React.ReactNode }>(node)) {
      const pChildren = React.Children.toArray(node.props.children);
      const firstTextIdx = pChildren.findIndex(
        (child) => typeof child === "string" && child.trim().length > 0,
      );
      if (firstTextIdx === -1) return null;
      const firstText = pChildren[firstTextIdx] as string;
      const match = CALLOUT_RE.exec(firstText);
      if (!match) return null;
      const trimmed = firstText.slice(match[0].length);
      const nextPChildren = [...pChildren];
      if (trimmed) nextPChildren[firstTextIdx] = trimmed;
      else nextPChildren.splice(firstTextIdx, 1);
      const next = [...nodes];
      if (nextPChildren.length > 0) {
        next[i] = React.cloneElement(node, { children: nextPChildren });
      } else {
        next.splice(i, 1);
      }
      return { meta: calloutMeta(match[1]), body: next };
    }
    return null;
  }
  return null;
}

/** Semantic callout or readable non-italic blockquote shared across Simple/Rich renderers. */
export function MarkdownBlockquote({
  children,
  className = "",
  ...props
}: React.BlockquoteHTMLAttributes<HTMLQuoteElement>) {
  const { t } = useTranslation();
  const parsed = stripCalloutPrefix(children);
  if (parsed) {
    return (
      <blockquote
        data-callout={parsed.meta.kind}
        className={`dt-callout ${className}`}
        {...props}
      >
        <span className="dt-callout__label">{t(parsed.meta.labelKey)}</span>
        {parsed.body}
      </blockquote>
    );
  }
  return (
    <blockquote
      className={`dt-quote border-s-[3px] border-primary/40 ps-4 not-italic text-[var(--foreground)] [&>p]:mb-1 ${className}`}
      {...props}
    >
      {children}
    </blockquote>
  );
}
