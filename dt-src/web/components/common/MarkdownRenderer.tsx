"use client";

import dynamic from "next/dynamic";
import { createContext, lazy, memo, Suspense, useContext, useMemo, type CSSProperties } from "react";
import { normalizeMathMarkup } from "@/lib/latex-normalize";
import { hasMarkdownMath } from "@/lib/latex";
import { hasAllowedHtmlTag, STREAMING_MATH_PLACEHOLDER } from "@/lib/markdown-display";
import { markdownRootClasses } from "./MarkdownTypography";
import type { MarkdownRendererProps } from "./markdown-renderer-types";
import { preloadRichMarkdownRenderer } from "./preload-rich-markdown";
import { MarkdownFormulaTriggerBridge } from "@/features/formula-anatomy/components/MarkdownFormulaTriggerBridge";

export type { MarkdownRendererProps } from "./markdown-renderer-types";
export { preloadRichMarkdownRenderer };

const SimpleMarkdownRenderer = lazy(() => import("./SimpleMarkdownRenderer"));
const MATH_PLACEHOLDERS = { inline: "…", display: "\n\n" + STREAMING_MATH_PLACEHOLDER + "\n\n" };
const FallbackProps = createContext<MarkdownRendererProps | null>(null);

function SimpleFallback(props: MarkdownRendererProps) {
  const { content: rawContent, className = "", learningTextSize, variant = "default" } = props;
  const content = rawContent ?? "";
  // The same parser that recognizes formulas for KaTeX masks them until the
  // rich chunk is ready. Currency, code fences, and surrounding prose survive.
  const preview = useMemo(
    () => props.enableMath ? normalizeMathMarkup(content, MATH_PLACEHOLDERS) : content,
    [content, props.enableMath],
  );
  const scaled = typeof learningTextSize === "number" && variant !== "trace";
  const raw = (
    <div aria-busy="true" data-md-variant={variant}
      className={`${markdownRootClasses(variant)} ${className} ${scaled ? "learning-text" : ""} whitespace-pre-wrap break-words`}
      style={scaled ? ({ "--learning-text-base": `${learningTextSize}px` } as CSSProperties) : undefined}>
      {preview.split(STREAMING_MATH_PLACEHOLDER).map((part, index) => (
        <span key={index}>{index > 0 && <span className="dt-math-streaming" />}{part}</span>
      ))}
    </div>
  );
  return <Suspense fallback={raw}><SimpleMarkdownRenderer {...props} content={preview} /></Suspense>;
}

function LoadingRichMarkdown() {
  const props = useContext(FallbackProps);
  return props && <SimpleFallback {...props} />;
}

const RichMarkdownRenderer = dynamic(preloadRichMarkdownRenderer, {
  ssr: false,
  loading: LoadingRichMarkdown,
});

function detectCodeContent(content: string): boolean {
  // Match any opening triple-backtick, even before the language identifier
  // arrives. Otherwise streaming flips Simple→Rich the moment the language
  // tag lands a few tokens after the fence.
  return /```/.test(content);
}

function detectMermaidContent(content: string): boolean {
  // editor.md style ```flow / ```seq / ```sequence fences are converted to
  // mermaid by processMarkdownContent, so they need to enable the mermaid path
  // as well. Otherwise the converted blocks fall through to the code renderer.
  return /```(?:mermaid|flow|seq|sequence)\b/i.test(content);
}

function MarkdownRenderer({
  content: rawContent,
  learningTextSize,
  className = "",
  variant = "default",
  enableMath,
  enableCode,
  enableMermaid,
  enableImages,
  allowHtml,
  trackSourceLines,
  isStreaming,
}: MarkdownRendererProps) {
  const content = rawContent ?? "";
  const resolvedEnableMath = enableMath ?? hasMarkdownMath(content);
  const resolvedEnableCode = enableCode ?? detectCodeContent(content);
  const resolvedEnableMermaid = enableMermaid ?? detectMermaidContent(content);
  const resolvedAllowHtml = allowHtml ?? hasAllowedHtmlTag(content);
  // Detection above is intentionally monotonic — once any of the rich
  // triggers fire, more tokens never un-fire them. Combined with the
  // append-only nature of streaming content this gives us a stable
  // Simple→Rich one-way transition (the Rich subtree mounts once and
  // stays). No additional lock state is needed.
  //
  // `trace` is not excluded. It used to be, which pinned every trace bubble to
  // the Simple renderer and left `RichMarkdownRenderer`'s whole `trace` branch
  // unreachable — so a tutoring round that reasoned in formulas printed raw
  // `$y'' + 2y' + 5y = 0$` at the reader. The trigger is the content, not the
  // surface: a trace bubble with no math still takes the cheap path.
  const shouldUseRich =
    trackSourceLines ||
    resolvedEnableMath ||
    resolvedEnableCode ||
    resolvedEnableMermaid ||
    resolvedAllowHtml;

  const baseProps = { content, learningTextSize, className, variant, isStreaming, enableImages, trackSourceLines, enableMath: resolvedEnableMath };
  if (!shouldUseRich) return <SimpleFallback {...baseProps} />;

  return (
    <FallbackProps.Provider value={baseProps}>
      <RichMarkdownRenderer
        {...baseProps}
        enableCode={resolvedEnableCode}
        enableMermaid={resolvedEnableMermaid}
        allowHtml={resolvedAllowHtml}
      />
      {resolvedEnableMath ? (
        <MarkdownFormulaTriggerBridge
          enabled={resolvedEnableMath}
          isStreaming={Boolean(isStreaming)}
          contextText={content}
        />
      ) : null}
    </FallbackProps.Provider>
  );
}

export default memo(MarkdownRenderer);
