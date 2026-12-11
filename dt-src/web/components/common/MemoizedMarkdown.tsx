"use client";

import { memo, useMemo } from "react";
import ReactMarkdown, { type Options } from "react-markdown";
import { fromMarkdown } from "mdast-util-from-markdown";
import { gfm } from "micromark-extension-gfm";
import { gfmFromMarkdown } from "mdast-util-gfm";
import { math } from "micromark-extension-math";
import { mathFromMarkdown } from "mdast-util-math";
import { hasAllowedHtmlTag } from "@/lib/markdown-display";

const EXTENSIONS = [gfm(), math()];
const MDAST_EXTENSIONS = [gfmFromMarkdown(), mathFromMarkdown()];
const MAX_PREFIX_CACHE = 32;

interface ParsedSlice {
  blocks: string[];
  nodeTypes: string[];
  endOffsets: number[];
}

const prefixCache = new Map<string, string[]>();

const MarkdownBlock = memo(function MarkdownBlock({
  isStreaming: _isStreaming,
  ...options
}: Options & { isStreaming?: boolean }) {
  return <ReactMarkdown {...options} />;
});

function parseMarkdownSlice(source: string): ParsedSlice | null {
  const tree = fromMarkdown(source, {
    extensions: EXTENSIONS,
    mdastExtensions: MDAST_EXTENSIONS,
  });
  if (tree.children.some((node) => node.type === "definition" || node.type === "html")) {
    return null;
  }
  const blocks: string[] = [];
  const nodeTypes: string[] = [];
  const endOffsets: number[] = [];
  for (const node of tree.children) {
    const start = node.position?.start.offset;
    const end = node.position?.end.offset;
    if (start === undefined || end === undefined) {
      throw new Error("Missing block position");
    }
    blocks.push(source.slice(start, end));
    nodeTypes.push(node.type);
    endOffsets.push(end);
  }
  return { blocks, nodeTypes, endOffsets };
}

function isSafeIncrementalTail(tail: string): boolean {
  if (!tail) return false;
  // Indented lines, blockquotes, list markers, or setext underlines could
  // interact with or continue a preceding block across a blank line.
  if (/^[ \t>]/.test(tail)) return false;
  if (/^(?:[-+*]|\d{1,9}[.)])(?:\s|$)/.test(tail)) return false;
  if (/^(?:={1,}|-{1,})[ \t]*(?:\r?\n|$)/.test(tail)) return false;
  return true;
}

function storePrefixCache(prefix: string, prefixBlocks: string[]): void {
  if (!prefix || prefixBlocks.length === 0) return;
  if (prefixCache.has(prefix)) {
    prefixCache.delete(prefix);
  } else if (prefixCache.size >= MAX_PREFIX_CACHE) {
    const oldest = prefixCache.keys().next().value;
    if (oldest !== undefined) prefixCache.delete(oldest);
  }
  prefixCache.set(prefix, prefixBlocks);
}

function cacheCompletedPrefix(
  slice: string,
  parsed: ParsedSlice,
  basePrefix = "",
  baseBlocks: string[] = [],
): void {
  if (parsed.blocks.length < 2) return;
  for (let i = parsed.blocks.length - 2; i >= 0; i -= 1) {
    const endOffset = parsed.endOffsets[i];
    const afterEnd = slice.slice(endOffset);
    const sepMatch = /^(?:\r?\n){2,}/.exec(afterEnd);
    if (!sepMatch) continue;
    const tail = afterEnd.slice(sepMatch[0].length);
    if (!isSafeIncrementalTail(tail)) continue;
    const fullPrefix = `${basePrefix}${slice.slice(0, endOffset)}`;
    const fullBlocks = [...baseBlocks, ...parsed.blocks.slice(0, i + 1)];
    storePrefixCache(fullPrefix, fullBlocks);
    return;
  }
}

/** Parse boundaries with GFM/math grammar, never split on blank lines. */
export function markdownBlocks(source: string, preserveSourceLines = false): string[] {
  // References and HTML can give meaning to another block. Source-line tracking
  // needs document-relative positions. Retain the established path for these.
  if (
    preserveSourceLines ||
    hasAllowedHtmlTag(source) ||
    /^ {0,3}\[[^\]\n]+\]:/m.test(source)
  ) {
    return [source];
  }
  try {
    // Check bounded prefix cache (MRU-first) to avoid O(N^2) re-parses during streaming.
    const cachedEntries = Array.from(prefixCache.entries()).reverse();
    for (const [prefix, prefixBlocks] of cachedEntries) {
      if (prefix.length >= source.length || !source.startsWith(prefix)) continue;
      const rest = source.slice(prefix.length);
      const sepMatch = /^(?:\r?\n){2,}/.exec(rest);
      if (!sepMatch) continue;
      const tail = rest.slice(sepMatch[0].length);
      if (!tail || !isSafeIncrementalTail(tail)) continue;
      const parsedTail = parseMarkdownSlice(tail);
      if (parsedTail === null) return [source];
      prefixCache.delete(prefix);
      prefixCache.set(prefix, prefixBlocks);
      cacheCompletedPrefix(
        tail,
        parsedTail,
        `${prefix}${sepMatch[0]}`,
        prefixBlocks,
      );
      return [...prefixBlocks, ...parsedTail.blocks];
    }

    const parsed = parseMarkdownSlice(source);
    if (parsed === null) return [source];
    cacheCompletedPrefix(source, parsed);
    return parsed.blocks;
  } catch {
    return [source];
  }
}

export default function MemoizedMarkdown({
  children = "",
  preserveSourceLines = false,
  isStreaming = false,
  ...options
}: Options & { preserveSourceLines?: boolean; isStreaming?: boolean }) {
  const blocks = useMemo(
    () => markdownBlocks(children ?? "", preserveSourceLines),
    [children, preserveSourceLines],
  );
  // Index preserves preceding DOM, selection, formulas and local state as the
  // last block grows. Only the active tail block observes isStreaming changes so
  // completed prefix blocks stay memoized when streaming finishes.
  const lastIndex = blocks.length - 1;
  return blocks.map((block, index) => (
    <MarkdownBlock
      key={index}
      isStreaming={index === lastIndex ? isStreaming : false}
      {...options}
    >
      {block}
    </MarkdownBlock>
  ));
}
