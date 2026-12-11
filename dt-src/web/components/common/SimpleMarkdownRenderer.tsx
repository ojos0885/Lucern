"use client";

import React, { useMemo } from "react";
import MemoizedMarkdown from "./MemoizedMarkdown";
import remarkGfm from "remark-gfm";
import { rehypeDirAuto } from "@/lib/rehype-dir-auto";
import { escapeUnknownHtmlTagsForDisplay, markdownUrlTransform, normalizeMarkdownForDisplay } from "@/lib/markdown-display";
import { makeFileLinkRemarkPlugin, useInlineFileCardContext } from "./InlineFileCard";
import { markdownRootClasses } from "./MarkdownTypography";
import { createMarkdownComponents, isSafeLocalImage } from "./markdown-components";
import type { MarkdownRendererProps } from "./markdown-renderer-types";

const REHYPE_PLUGINS = [rehypeDirAuto];

export default function SimpleMarkdownRenderer({
  content,
  learningTextSize,
  className = "",
  variant = "default",
  enableImages = true,
  trackSourceLines = false,
  isStreaming = false,
}: MarkdownRendererProps) {
  const normalizedContent = useMemo(
    () => trackSourceLines ? escapeUnknownHtmlTagsForDisplay(content) : normalizeMarkdownForDisplay(content),
    [content, trackSourceLines],
  );
  const isTrace = variant === "trace";
  const components = useMemo(
    () => createMarkdownComponents({ variant, imagePolicy: enableImages && isSafeLocalImage, trackSourceLines, isStreaming }),
    [variant, enableImages, trackSourceLines, isStreaming],
  );

  // Linkify exact generated-filename mentions in the assistant's prose into
  // clickable file links (no-op outside a chat message — fileCtx is null).
  const fileCtx = useInlineFileCardContext();
  const fileLinkPlugin = useMemo(
    () =>
      makeFileLinkRemarkPlugin(
        fileCtx?.files ?? [],
        fileCtx?.unresolvedRelativeLinksAsText,
      ),
    [fileCtx?.files, fileCtx?.unresolvedRelativeLinksAsText],
  );
  const remarkPlugins = useMemo(
    () => (fileLinkPlugin ? [remarkGfm, fileLinkPlugin] : [remarkGfm]),
    [fileLinkPlugin],
  );

  const rootClasses = markdownRootClasses(variant);

  return (
    <div data-md-variant={variant}
      className={`${rootClasses} ${className} ${typeof learningTextSize === "number" && !isTrace ? "learning-text" : ""}`}
      style={
        typeof learningTextSize === "number" && !isTrace
          ? ({
              "--learning-text-base": `${learningTextSize}px`,
            } as React.CSSProperties)
          : undefined
      }
    >
      <MemoizedMarkdown
        preserveSourceLines={trackSourceLines}
        remarkPlugins={remarkPlugins}
        rehypePlugins={REHYPE_PLUGINS}
        components={components}
        urlTransform={markdownUrlTransform}
      >
        {normalizedContent}
      </MemoizedMarkdown>
    </div>
  );
}
