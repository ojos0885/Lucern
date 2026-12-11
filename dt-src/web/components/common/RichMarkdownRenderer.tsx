"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import dynamic from "next/dynamic";
import type { ExtraProps } from "react-markdown";
import MemoizedMarkdown from "./MemoizedMarkdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import { useTranslation } from "react-i18next";
import "katex/dist/katex.min.css";
import { rehypeSafeHtml } from "@/lib/rehype-safe-html";
import rehypeTaggedMath from "@/lib/rehype-tagged-math";
import {
  convertFlowFenceToMermaid,
  convertSequenceFenceToMermaid,
  processMarkdownContent,
} from "@/lib/latex";
import { escapeUnknownHtmlTagsForDisplay, markdownUrlTransform, normalizeMarkdownForDisplay } from "@/lib/markdown-display";
import { makeFileLinkRemarkPlugin, useInlineFileCardContext } from "./InlineFileCard";
import { createMarkdownComponents, isSafeLocalImage, MarkdownCodeFallback, MarkdownInlineCode, sourceLineAttr } from "./markdown-components";
import { MathCopyButton } from "@/shared/ui/MathCopyButton";
import {
  buildMathPayloadFromFormula,
  openLabIntent,
} from "@/features/lab/model/lab-intent-bridge";
import { MathErrorRescueCard } from "@/shared/ui/MathErrorRescueCard";
import {
  createKatexOptions,
  ensureMhchemLoaded,
  hasChemistryMacro,
  isMhchemLoaded,
  subscribeMhchemLoaded,
} from "@/lib/katex-config";
import { resolveDocumentEquationRefs } from "@/lib/math-equation-refs";
import rehypeTexSource from "@/lib/rehype-tex-source";
import { markdownRootClasses, MarkdownParagraph } from "./MarkdownTypography";
import type { MarkdownRendererProps } from "./markdown-renderer-types";
import { rehypeDirAuto } from "@/lib/rehype-dir-auto";

function MermaidLoading() {
  const { t } = useTranslation();
  return (
    <div className="my-4 rounded-xl border border-[var(--border)] bg-muted/50 px-4 py-3 text-sm text-[var(--muted-foreground)]">
      {t("Rendering diagram...")}
    </div>
  );
}

const LazyMermaid = dynamic(() => import("@/components/Mermaid"), {
  ssr: false,
  loading: () => <MermaidLoading />,
});

const LazyCodeBlock = React.lazy(() => import("./RichCodeBlock"));

const GeogebraOpenCTA = dynamic(
  () => import("@/components/common/GeogebraOpenCTA"),
  { ssr: false, loading: () => null },
);

type RawHtmlPlugin = typeof import("rehype-raw")["default"];
let cachedRawPlugin: RawHtmlPlugin | undefined;

export default function RichMarkdownRenderer({
  content,
  learningTextSize,
  className = "",
  variant = "default",
  enableMath = false,
  enableCode = false,
  enableMermaid = false,
  enableImages = true,
  allowHtml = false,
  trackSourceLines = false,
  isStreaming = false,
}: MarkdownRendererProps) {
  // Band labels are UI copy, so they go through i18n like everything else.
  const { t } = useTranslation();
  // When `trackSourceLines` is on the consumer wants `data-source-line`
  // attributes that map back to the *original* markdown lines (e.g. for
  // editor/preview scroll sync). `normalizeMarkdownForDisplay` strips empty
  // blocks, collapses runs of blank lines, etc, all of which shift line
  // numbers and break that contract. In that mode we only escape unknown
  // pseudo-HTML tags (preserving line count) so AST positions stay faithful.
  const normalizedContent = useMemo(
    () =>
      trackSourceLines
        ? escapeUnknownHtmlTagsForDisplay(content)
        : normalizeMarkdownForDisplay(content),
    [content, trackSourceLines],
  );
  const [rawPlugin, setRawPlugin] = useState<RawHtmlPlugin | undefined>(() => cachedRawPlugin);
  const [mhchemReady, setMhchemReady] = useState(() => isMhchemLoaded());
  const isTrace = variant === "trace";
  const gap = variant === "compact" ? "my-2" : "my-4";

  useEffect(() => {
    if (!allowHtml || rawPlugin) return;
    let active = true;
    import("rehype-raw").then(({ default: plugin }) => {
      cachedRawPlugin = plugin;
      if (active) setRawPlugin(() => plugin);
    }).catch(() => {
      // An unavailable HTML chunk leaves the safe Markdown text fallback in place.
    });
    return () => { active = false; };
  }, [allowHtml, rawPlugin]);

  const processedContent = useMemo(() => {
    // `processMarkdownContent` aggressively rewrites the source: it expands
    // `[TOC]`, converts `flow`/`seq` fences into multi-line mermaid blocks,
    // turns `\(...\)` / `\[...\]` into multi-line `$$...$$`, and collapses
    // runs of blank lines. Every one of those transformations changes line
    // numbers, which would invalidate the source line attributes we expose
    // for scroll sync. So when `trackSourceLines` is on we render the raw
    // markdown verbatim and rely on standard fences (` ```mermaid `, `$$`).
    if (trackSourceLines) {
      return enableMath ? resolveDocumentEquationRefs(normalizedContent) : normalizedContent;
    }
    return enableMath || enableMermaid
      ? processMarkdownContent(normalizedContent)
      : normalizedContent;
  }, [enableMath, enableMermaid, normalizedContent, trackSourceLines]);

  const needsChem = enableMath && hasChemistryMacro(processedContent);
  useEffect(() => {
    if (!needsChem || mhchemReady) return;
    let active = true;
    const unsub = subscribeMhchemLoaded(() => {
      if (active) setMhchemReady(true);
    });
    void ensureMhchemLoaded();
    return () => {
      active = false;
      unsub();
    };
  }, [needsChem, mhchemReady]);

  const isStreamingRef = useRef(isStreaming);
  isStreamingRef.current = isStreaming;

  const components = useMemo(() => {
    const lineAttr = (node: Parameters<typeof sourceLineAttr>[0]) => trackSourceLines ? sourceLineAttr(node) : {};
    const base = createMarkdownComponents({ variant, imagePolicy: enableImages && isSafeLocalImage, trackSourceLines }, {
      // Display maths gets a copy affordance. `rehype-tex-source` attached the
      // original TeX to the `.katex-display` node, so the button is a plain DOM
      // neighbour: KaTeX's own HTML stays byte-for-byte what it produced, and the
      // overflow shell below (globals.css `.katex-display`) is what keeps a long
      // integral inside the message column at 150% zoom instead of widening the
      // page.
      span: ({ node, className, children, ...props }) => {
        const classes = String(className || "");
        if (classes.includes("dt-math-error")) {
          const fallbackTex = String(node?.properties?.dataFallbackTex ?? "").trim();
          const fallbackDisplay = String(node?.properties?.dataFallbackDisplay ?? "") === "true";
          if (fallbackTex) {
            if (enableMath && !mhchemReady && hasChemistryMacro(fallbackTex)) {
              return <span>{fallbackTex}</span>;
            }
            return <MathErrorRescueCard tex={fallbackTex} display={fallbackDisplay} />;
          }
        }
        if (classes.includes("katex-display")) {
          const tex = node?.properties?.dataTex as string | undefined;
          return (
            <span className="dt-math-display group relative block max-w-full">
              <span className={classes} tabIndex={0} role="group" aria-label={t("Scrollable formula")} {...props}>
                {children}
              </span>
              {tex ? (
                <MathCopyButton
                  tex={tex}
                  onExploreInLab={async (formula) => {
                    const inReading =
                      typeof window !== "undefined" &&
                      window.location.pathname.startsWith("/learning/reading");
                    const mathPayload = await buildMathPayloadFromFormula(formula);
                    openLabIntent({
                      version: 1,
                      mode: "math",
                      displayTarget: inReading ? "drawer" : "page",
                      origin: { source: inReading ? "reading_formula" : "chat_formula" },
                      rawLatexExpr: formula,
                      mathPayload,
                    });
                  }}
                />
              ) : null}
            </span>
          );
        }
        return (
          <span className={className} {...props}>
            {children}
          </span>
        );
      },
      code: ({ node, className: blockClassName, children, ...props }) => {
        const raw = String(children).replace(/\n$/, "");
        const langMatch = /language-([A-Za-z0-9_+#.-]+)/.exec(
          blockClassName || "",
        );
        const lang = langMatch?.[1]?.toLowerCase() || "";
        const isBlock = String(children).endsWith("\n") || Boolean(lang);
        const lineProps = isBlock ? lineAttr(node) : {};

        if (lang === "mermaid" && enableMermaid) {
          return (
            <div className="learning-text-excluded" {...lineProps}>
              <LazyMermaid chart={raw} className={gap} />
            </div>
          );
        }

        // editor.md style fences. With `trackSourceLines` the preprocess
        // pipeline is bypassed (it would shift line numbers), so the raw
        // fence reaches us here and we convert at render time instead.
        if (
          (lang === "flow" || lang === "seq" || lang === "sequence") &&
          enableMermaid
        ) {
          const converted =
            lang === "flow"
              ? convertFlowFenceToMermaid(raw)
              : convertSequenceFenceToMermaid(raw);
          if (converted) {
            return (
              <div className="learning-text-excluded" {...lineProps}>
                <LazyMermaid chart={converted} className={gap} />
              </div>
            );
          }
        }

        if (lang === "ggbscript" && enableCode) {
          // Backend emits ```ggbscript[page_id;title]. We don't render the
          // applet inline anymore — the chat answer stays text-only and we
          // surface a CTA card. Clicking it opens (or focuses) a GeoGebra
          // tab inside the right-hand SessionViewerPanel where the user can
          // interact with the figure without the chat scroll fighting it.
          const metaMatch = /language-ggbscript\[([^;\]]*)(?:;([^\]]*))?\]/.exec(
            blockClassName || "",
          );
          const ggbPayloadId = metaMatch?.[1]?.trim() || undefined;
          const ggbTitle = metaMatch?.[2]?.trim() || undefined;
          return (
            <div className="learning-text-excluded" {...lineProps}>
              <GeogebraOpenCTA
                script={raw}
                payloadId={ggbPayloadId}
                title={ggbTitle}
                className={gap}
              />
            </div>
          );
        }

        if (isBlock) {
          const fallback = <MarkdownCodeFallback raw={raw} className={gap} {...lineProps} />;
          if (!enableCode) return fallback;
          return (
            <div className="learning-text-excluded" {...lineProps}>
              <React.Suspense fallback={fallback}>
                <LazyCodeBlock raw={raw} lang={lang || "text"} className={gap} />
              </React.Suspense>
            </div>
          );
        }
        return <MarkdownInlineCode {...props}>{children}</MarkdownInlineCode>;
      },
    });
    if (variant === "trace") return base;
    return {
      ...base,
      p: ({ node, ...props }: React.HTMLAttributes<HTMLParagraphElement> & ExtraProps) => (
        <MarkdownParagraph
          isStreaming={isStreamingRef.current}
          {...lineAttr(node)}
          {...props}
        />
      ),
    };
  }, [variant, enableImages, enableMath, mhchemReady, trackSourceLines, gap, enableCode, enableMermaid, t]);

  const rootClasses = markdownRootClasses(variant);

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
  const remarkPlugins = useMemo(() => {
    const p: Array<any> = [remarkGfm];
    if (enableMath) p.push(remarkMath);
    if (fileLinkPlugin) p.push(fileLinkPlugin as never);
    return p;
  }, [enableMath, fileLinkPlugin]);

  const rehypePlugins = useMemo(() => {
    const p: Array<any> = [];
    if (allowHtml && rawPlugin) {
      p.push(rawPlugin, rehypeSafeHtml);
    }
    if (enableMath) {
      void mhchemReady;
      p.push(rehypeTaggedMath, [rehypeKatex, createKatexOptions()]);
    }
    // After katex: it is the only point where `.katex` / `.katex-error` nodes
    // exist, and the plugin needs their MathML annotation to recover the TeX.
    if (enableMath) p.push(rehypeTexSource as never);
    p.push(rehypeDirAuto);
    return p;
  }, [allowHtml, enableMath, mhchemReady, rawPlugin]);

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
        isStreaming={isStreaming}
        remarkPlugins={remarkPlugins}
        rehypePlugins={rehypePlugins}
        components={components}
        urlTransform={markdownUrlTransform}
      >
        {processedContent}
      </MemoizedMarkdown>
    </div>
  );
}
