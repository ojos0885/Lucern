"use client";

import { SourceImage } from "@/shared/ui/SourceImage";
import React from "react";
import type { Components, ExtraProps } from "react-markdown";
import { useTranslation } from "react-i18next";
import { findCitationAnchor } from "@/lib/markdown-anchors";
import { citationAnchorIdFor, safeDecodeURIComponent, STREAMING_MATH_PLACEHOLDER } from "@/lib/markdown-display";
import { InlineFileCard, InlineWorkspaceImage, parseAttachmentHref } from "./InlineFileCard";
import { MarkdownBlockquote, MarkdownParagraph, MarkdownTable, transformInlineCitations } from "./MarkdownTypography";
import type { MarkdownRendererProps } from "./markdown-renderer-types";
import {
  extractMarkdownText as extractText,
  findMarkdownHeading,
  hasRenderableDetailsBody,
  hasRenderableMarkdownChildren as hasRenderableChildren,
  markdownHeadingId as headingId,
  stripLeadingMarkdownHashes as stripLeadingHashes,
} from "./markdown-renderer-core";

export function sourceLineAttr(node: ExtraProps["node"]): { "data-source-line"?: number } {
  const line = node?.position?.start?.line;
  if (typeof line === "number" && Number.isFinite(line)) {
    return { "data-source-line": line };
  }
  return {};
}

// Scrolls only the nearest scrollable ancestor instead of every scrollable
// ancestor up to the viewport. Using `Element.scrollIntoView` here walks the
// ancestor chain and can shift outer panes that happen to be scrollable
// (e.g. when the preview container sits inside a flex layout that briefly
// gains scroll height), which manifests as the whole page jumping after a
// citation click.
function scrollAnchorIntoView(target: HTMLElement): void {
  let container: HTMLElement | null = target.parentElement;
  while (container) {
    const style = window.getComputedStyle(container);
    const overflowY = style.overflowY;
    if (
      (overflowY === "auto" || overflowY === "scroll") &&
      container.scrollHeight > container.clientHeight
    ) {
      break;
    }
    container = container.parentElement;
  }
  if (!container) {
    target.scrollIntoView({ block: "start", behavior: "smooth" });
    return;
  }
  const containerRect = container.getBoundingClientRect();
  const targetRect = target.getBoundingClientRect();
  const top = targetRect.top - containerRect.top + container.scrollTop;
  container.scrollTo({ top, behavior: "smooth" });
}

const traceComponents: Components = {
  p: ({ node, children, ...props }) => (
    <p className="mb-1.5 last:mb-0" {...props}>
      {children === STREAMING_MATH_PLACEHOLDER
        ? <span className="dt-math-streaming" aria-busy="true" />
        : children}
    </p>
  ),
  h1: ({ node, children }) => (
    <p className="mb-1.5 font-semibold">{children}</p>
  ),
  h2: ({ node, children }) => (
    <p className="mb-1.5 font-semibold">{children}</p>
  ),
  h3: ({ node, children }) => (
    <p className="mb-1.5 font-semibold">{children}</p>
  ),
  h4: ({ node, children }) => (
    <p className="mb-1.5 font-semibold">{children}</p>
  ),
  h5: ({ node, children }) => (
    <p className="mb-1.5 font-semibold">{children}</p>
  ),
  h6: ({ node, children }) => (
    <p className="mb-1.5 font-semibold">{children}</p>
  ),
  strong: ({ node, children }) => (
    <strong className="font-semibold text-[var(--foreground)]">
      {children}
    </strong>
  ),
  em: ({ node, children }) => <em className="italic">{children}</em>,
  a: ({ node, children }) => (
    <span className="underline underline-offset-2">{children}</span>
  ),
  blockquote: ({ node, children }) => (
    <div className="border-l border-current/20 pl-3 opacity-80">
      {children}
    </div>
  ),
  pre: ({ children }) => <div dir="ltr">{children}</div>,
  code: ({ node, children }) => (
    <code className="rounded bg-[var(--muted)] px-1 py-0.5 font-mono text-[0.95em] text-foreground/90">
      {String(children).replace(/\n$/, "")}
    </code>
  ),
  img: () => null,
  hr: () => <div className="my-1 h-px bg-current opacity-10" />,
  ul: ({ node, ...props }) => (
    <ul className="my-1 ml-4 list-disc" {...props} />
  ),
  ol: ({ node, ...props }) => (
    <ol className="my-1 ml-4 list-decimal" {...props} />
  ),
  li: ({ node, ...props }) => <li className="my-0.5 pl-0" {...props} />,
  table: ({ node, children, ...props }) =>
    hasRenderableChildren(children) ? (
      <div className="my-1 overflow-x-auto rounded border border-border/50">
        <table className="min-w-full text-[inherit]" {...props}>
          {children}
        </table>
      </div>
    ) : null,
  thead: ({ node, ...props }) => (
    <thead className="bg-muted/50" {...props} />
  ),
  th: ({ node, ...props }) => (
    <th
      className="border-b border-border/50 px-1.5 py-0.5 text-left font-medium"
      {...props}
    />
  ),
  tbody: ({ node, ...props }) => <tbody {...props} />,
  td: ({ node, ...props }) => (
    <td
      className="border-b border-border/30 px-1.5 py-0.5"
      {...props}
    />
  ),
  tr: ({ node, ...props }) => <tr {...props} />,
  input: ({ node, type, ...props }) =>
    type === "checkbox" ? (
      <input
        type="checkbox"
        readOnly
        className="mr-1 align-middle"
        {...props}
      />
    ) : null,
  progress: () => null,
  meter: () => null,
  button: () => null,
  select: () => null,
  option: () => null,
  textarea: () => null,
  details: ({ node, children }) =>
    hasRenderableDetailsBody(children) ? <div>{children}</div> : null,
  summary: ({ node, children }) =>
    hasRenderableChildren(children) ? <span>{children}</span> : null,
};

export function MarkdownCodeFallback({ raw, className = "", ...props }: React.HTMLAttributes<HTMLDivElement> & { raw: string }) {
  return (
    <div className={`md-code-block ${className} overflow-hidden rounded-xl border border-[var(--border)]`} {...props}>
      <pre className="overflow-x-auto p-4 text-sm leading-relaxed"><code dir="ltr" className="md-code-block__code">{raw}</code></pre>
    </div>
  );
}

export function MarkdownInlineCode({ children, ...props }: React.HTMLAttributes<HTMLElement>) {
  return <code dir="ltr" className="md-inline-code rounded bg-[var(--muted)] px-1.5 py-0.5 font-mono text-[0.875em] text-[var(--foreground)]" {...props}>{children}</code>;
}

function BlockedImage({ alt, src }: { alt?: string; src: string }) {
  const { t } = useTranslation();
  return (
    <span className="inline-flex items-center gap-1 rounded border border-[var(--border)] bg-muted/40 px-2 py-0.5 text-xs text-[var(--muted-foreground)]" title={src || undefined}>
      {alt || t("External image blocked")}
    </span>
  );
}

/** React Markdown has already validated data URI content in markdownUrlTransform. */
export function isSafeLocalImage(src: string): boolean {
  if (src.startsWith("data:image/") || src.startsWith("blob:")) return true;
  if (!src.startsWith("/") || src.startsWith("//") || src.includes("\\")) return false;
  // Browsers strip these characters while resolving the URL, including before its authority.
  return !/[\t\n\r]/u.test(src);
}

type ComponentOptions = Pick<MarkdownRendererProps, "variant" | "trackSourceLines" | "isStreaming"> & {
  imagePolicy: false | typeof isSafeLocalImage;
};

export function createMarkdownComponents({
  variant, imagePolicy, trackSourceLines, isStreaming,
}: ComponentOptions, richComponents: Pick<Components, "code" | "span"> = {}): Components {
  if (variant === "trace") return traceComponents;
  const gap = variant === "compact" ? "my-2" : "my-4";
  const lineAttr = (node: ExtraProps["node"]) => trackSourceLines ? sourceLineAttr(node) : {};

  function heading(Tag: "h1" | "h2" | "h3" | "h4" | "h5" | "h6") {
    return function Heading({ node, children, ...props }: React.HTMLAttributes<HTMLHeadingElement> & ExtraProps) {
      const label = stripLeadingHashes(children);
      return <Tag id={headingId(label)} {...lineAttr(node)} {...props}>{label}</Tag>;
    };
  }

  return {
    h1: heading("h1"),
    h2: heading("h2"),
    h3: heading("h3"),
    h4: heading("h4"),
    h5: heading("h5"),
    h6: heading("h6"),
    p: ({ node, ...props }) => <MarkdownParagraph isStreaming={isStreaming} {...lineAttr(node)} {...props} />,
    ul: ({ node, ...props }) => <ul {...lineAttr(node)} {...props} />,
    ol: ({ node, ...props }) => <ol {...lineAttr(node)} {...props} />,
    li: ({ node, children, ...props }) => <li {...lineAttr(node)} {...props}>{transformInlineCitations(children)}</li>,
    table: ({ node, children, ...props }) => hasRenderableChildren(children) ? (
      <MarkdownTable {...lineAttr(node)}><table {...props}>{children}</table></MarkdownTable>
    ) : null,
    th: ({ node, children, ...props }) => <th scope="col" {...props}>{transformInlineCitations(children)}</th>,
    td: ({ node, children, ...props }) => <td {...props}>{transformInlineCitations(children)}</td>,
    pre: ({ children }) => <div dir="ltr">{children}</div>,
    code: ({ node, children, className, ...props }) => {
      const text = String(children);
      return text.endsWith("\n") || className?.includes("language-")
        ? <MarkdownCodeFallback raw={text.replace(/\n$/, "")} className={gap} {...lineAttr(node)} />
        : <MarkdownInlineCode {...props}>{children}</MarkdownInlineCode>;
    },
    a: ({ node, href, children, title, ...props }) => {
      const attachmentName = parseAttachmentHref(href);
      if (attachmentName) {
        return <InlineFileCard name={attachmentName} fallback={children} />;
      }
      const isCitation = title === "citation";
      const isHashLink = href?.startsWith("#");
      const external =
        href?.startsWith("http://") || href?.startsWith("https://");

      if (isCitation) {
        const label = extractText(children);
        const ids = label.split(/\s*,\s*/);
        const scrollToRef = (event: React.MouseEvent, id?: string) => {
          event.preventDefault();
          const target = findCitationAnchor(href, id);
          if (target) scrollAnchorIntoView(target);
        };
        return (
          <span
            className="citation-group mx-0.5 text-[0.78em] leading-snug text-[var(--muted-foreground)]"
            {...props}
          >
            [
            {ids.map((id, idx) => {
              const prefixMatch = id.match(/^(web|rag|code|src)-/);
              const prefix = prefixMatch?.[1] ?? "";
              const num =
                prefix && prefixMatch ? id.slice(prefixMatch[0].length) : id;
              const citationAnchor = citationAnchorIdFor(id);
              return (
                <React.Fragment key={`${id}-${idx}`}>
                  {idx > 0 && ", "}
                  <a
                    href={citationAnchor ? `#${citationAnchor}` : href}
                    onClick={(event) => scrollToRef(event, id)}
                    className="cursor-pointer text-[var(--primary)] no-underline hover:underline"
                  >
                    {prefix ? (
                      <>
                        <span className="text-[0.85em] font-semibold">
                          {prefix}
                        </span>
                        {num}
                      </>
                    ) : (
                      num
                    )}
                  </a>
                </React.Fragment>
              );
            })}
            ]
          </span>
        );
      }

      return (
        <a
          href={href}
          {...(external
            ? { target: "_blank", rel: "noopener noreferrer" }
            : {})}
          onClick={(event) => {
            if (!isHashLink || !href) return;

            event.preventDefault();
            const targetId = safeDecodeURIComponent(href.slice(1));
            if (targetId.startsWith("dt-eq-")) {
              const scopeRoot = event.currentTarget.closest(".md-renderer");
              const anchor =
                (scopeRoot?.querySelector(`[id="${CSS.escape(targetId)}"]`) as HTMLElement | null) ??
                document.getElementById(targetId);
              if (anchor) {
                const equationEl = (anchor.nextElementSibling as HTMLElement | null) ?? anchor;
                scrollAnchorIntoView(equationEl);
                equationEl.classList.remove("dt-eq-flash");
                void equationEl.offsetWidth;
                equationEl.classList.add("dt-eq-flash");
                window.setTimeout(() => equationEl.classList.remove("dt-eq-flash"), 1500);
                return;
              }
            }
            const target = findMarkdownHeading(event.currentTarget, targetId);
            if (target) scrollAnchorIntoView(target);
          }}
          className="text-[var(--primary)] underline decoration-primary/40 underline-offset-2 hover:decoration-[var(--primary)]"
          {...props}
        >
          {children}
        </a>
      );
    },
    img: ({ node, src, alt, ...props }) => {
      if (!imagePolicy) return null;
      const attachmentName = parseAttachmentHref(typeof src === "string" ? src : undefined);
      const className = `${gap} inline-block max-w-full rounded-lg border border-[var(--border)]`;
      if (attachmentName) {
        return (
          <InlineWorkspaceImage
            name={attachmentName}
            alt={alt || ""}
            className={className}
          />
        );
      }
      const rawSrc = typeof src === "string" ? src.trim() : "";
      if (!rawSrc || !imagePolicy(rawSrc)) {
        return <BlockedImage src={rawSrc} alt={alt} />;
      }
      return (
        <SourceImage
          src={rawSrc}
          alt={alt || ""}
          loading="lazy"
          className={[className, !props.width && "w-auto", !props.height && "h-auto"].filter(Boolean).join(" ")}
          {...lineAttr(node)}
          {...props}
        />
      );
    },
    blockquote: ({ node, ...props }) => (
      <MarkdownBlockquote className={gap} {...lineAttr(node)} {...props} />
    ),
    hr: ({ node, ...props }) => (
      <hr
        {...lineAttr(node)}
        {...props}
      />
    ),
    input: ({ node, type, checked, ...props }) =>
      type === "checkbox" ? (
        <input
          type="checkbox"
          checked={checked ?? false}
          readOnly
          className="mr-2 h-4 w-4 rounded border-[var(--border)] align-middle accent-[var(--primary)]"
          {...props}
        />
      ) : null,
    progress: () => null,
    meter: () => null,
    button: () => null,
    select: () => null,
    option: () => null,
    textarea: () => null,
    details: ({ node, children, ...props }) =>
      hasRenderableDetailsBody(children) ? (
        <details
          className={`${gap} rounded-lg border border-[var(--border)] bg-[var(--card)] px-4 py-2`}
          {...props}
        >
          {children}
        </details>
      ) : null,
    summary: ({ node, children, ...props }) =>
      hasRenderableChildren(children) ? (
        <summary
          className="cursor-pointer select-none font-medium text-[var(--foreground)]"
          {...props}
        >
          {children}
        </summary>
      ) : null,
    ...richComponents,
  };
}
