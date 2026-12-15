"use client";

import { Fragment, memo, useCallback, useMemo } from "react";

import MarkdownRenderer from "@/components/common/MarkdownRenderer";
import ModelThinkingCard from "@/components/common/ModelThinkingCard";
import {
  TeachingMicrocard,
  TeachingMicrocardSkeleton,
} from "@/components/chat/home/TeachingMicrocard";
import { parseTeachingMicrocards } from "@/lib/teaching-microcards";
import { useReading } from "@/context/ReadingContext";
import type { StreamEvent } from "@/features/chat/model/protocol";
import {
  hasVisibleMarkdownContent,
  repairChineseEmphasis,
  repairCompletedEmphasis,
  repairMalformedStrongEmphasis,
  stabilizeStreamingMarkdown,
  stripArtifactAnnotations,
} from "@/lib/markdown-display";
import {
  linkifyLocatorCitations,
  verifiedReadingLocators,
} from "@/lib/reading-citations";
import { linkifyMediaTimestamps, videoEvidenceLinks } from "@/lib/reading-media-citations";
import { parseModelThinkingSegments } from "@/lib/think-segments";
import { healStreamingTailMarkdown } from "@/lib/stream-markdown-healer";
import { useSmoothStreamText } from "@/hooks/useSmoothStreamText";

interface AssistantResponseProps {
  content: string;
  className?: string;
  density?: "prose" | "compact";
  learningTextSize?: number;
  /** Batch incoming deltas; completed answers display immediately. */
  isStreaming?: boolean;
  readingMaterialId?: string;
  readingMaterialRevision?: number;
  events?: StreamEvent[];
  language?: string;
  /** Final prose only; intermediate tool commentary must not be a scroll target. */
  answerAnchor?: boolean;
}

function AssistantResponseImpl({
  content,
  className = "",
  density = "prose",
  learningTextSize,
  isStreaming = false,
  readingMaterialId,
  readingMaterialRevision,
  events,
  answerAnchor = false,
}: AssistantResponseProps) {
  const displayContent = useSmoothStreamText(content, isStreaming);
  const boundary = isStreaming ? displayContent.lastIndexOf("\n") + 1 : 0;
  const completedLines = displayContent.slice(0, boundary);
  const settledLines = useMemo(() => repairCompletedEmphasis(completedLines), [completedLines]);
  const visibleText = settledLines + displayContent.slice(boundary);
  // In dual-pane reading, when the turn's bound material is actively open on
  // the adjacent reader pane, in-range `[p.N]` / `[第N页]` citations link
  // directly into the reader's internal `#dt-material-...` jump callback even
  // if `search_material` missed a bilingual heading. Historical answers from
  // non-open materials stay gated by persisted tool/source evidence.
  const { material } = useReading();
  const openMaterialMatches = Boolean(
    readingMaterialId &&
      material?.material_id === readingMaterialId &&
      (!readingMaterialRevision || material.revision === readingMaterialRevision),
  );
  const verifiedLocators = useMemo(
    () =>
      verifiedReadingLocators(
        events,
        readingMaterialId,
        readingMaterialRevision,
        openMaterialMatches ? material?.title : undefined,
      ),
    [events, readingMaterialId, readingMaterialRevision, openMaterialMatches, material?.title],
  );
  const evidenceLinks = useMemo(() => videoEvidenceLinks(events, readingMaterialId), [events, readingMaterialId]);
  const linkifyText = useCallback(
    (raw: string) => {
      if (evidenceLinks.size) {
        return linkifyMediaTimestamps(raw, (seconds) => evidenceLinks.get(seconds) ?? null);
      }
      if (material?.unit === "segment" && openMaterialMatches) {
        return linkifyMediaTimestamps(raw, (seconds) => {
          const refs = material.unit_refs ?? [];
          const exact = refs.find(
            (item) => Math.floor(Number(item.source_href?.replace(/^#t=/, ""))) === seconds,
          );
          const ref =
            exact ??
            refs.find((item) => {
              const ts = Math.floor(Number(item.source_href?.replace(/^#t=/, "")));
              return Number.isFinite(ts) && Math.abs(ts - seconds) <= 2;
            });
          return ref && verifiedLocators.has(ref.locator)
            ? "#dt-media-time-" + seconds
            : null;
        });
      }
      if (readingMaterialId && openMaterialMatches && material && material.unit_count > 0) {
        return linkifyLocatorCitations(raw, {
          materialId: readingMaterialId,
          materialRevision: readingMaterialRevision,
          maxLocator: material.unit_count,
        });
      }
      return readingMaterialId && verifiedLocators.size > 0
        ? linkifyLocatorCitations(raw, {
            materialId: readingMaterialId,
            materialRevision: readingMaterialRevision,
            allowedLocators: verifiedLocators,
          })
        : raw;
    },
    [
      evidenceLinks,
      material,
      openMaterialMatches,
      readingMaterialId,
      readingMaterialRevision,
      verifiedLocators,
    ],
  );
  const citedContent = useMemo(
    () => linkifyText(visibleText),
    [linkifyText, visibleText],
  );
  const segments = useMemo(
    () => parseModelThinkingSegments(stripArtifactAnnotations(citedContent)),
    [citedContent],
  );

  // Decide whether the message has anything worth rendering. We consider both
  // ordinary markdown segments and model-thinking blocks: a turn that only
  // ever produced a <think> scratchpad should still render the collapsed card
  // instead of dropping the assistant bubble entirely.
  const hasRenderableSegment = useMemo(() => {
    return segments.some((segment) => {
      if (segment.kind === "think") return segment.content.trim().length > 0;
      return hasVisibleMarkdownContent(segment.content);
    });
  }, [segments]);

  if (!hasRenderableSegment) return null;

  // role="article" lets screen-reader users locate each assistant turn as a
  // structured landmark. aria-live="polite" + aria-atomic="false" announces
  // streamed-in content as the user pauses, without re-reading the whole
  // bubble each token. Together this is the minimal pattern that turns a
  // silent stream into an audible one.
  return (
    <div
      role="article"
      aria-live="polite"
      aria-atomic="false"
      data-chat-final-answer={answerAnchor || undefined}
      className={`dt-assistant-response dt-chat-surface ${className}`}
    >
      {segments.map((segment, index) => {
        if (segment.kind === "think") {
          return (
            <ModelThinkingCard
              key={`think-${index}`}
              content={segment.content}
              closed={segment.closed}
            />
          );
        }
        const cardSegments = parseTeachingMicrocards(segment.content, { isStreaming });
        const renderedChildren = cardSegments
          .map((cardSeg) => {
            if (cardSeg.kind === "microcard") {
              return (
                <TeachingMicrocard
                  key={`${index}-${cardSeg.key}`}
                  card={cardSeg.card}
                  linkifyText={linkifyText}
                />
              );
            }
            if (cardSeg.kind === "microcard_loading") {
              return <TeachingMicrocardSkeleton key={`${index}-${cardSeg.key}`} />;
            }
            const streamingSafe = isStreaming
              ? healStreamingTailMarkdown(stabilizeStreamingMarkdown(cardSeg.content))
              : cardSeg.content;
            const repairedContent = isStreaming
              ? repairMalformedStrongEmphasis(streamingSafe)
              : repairChineseEmphasis(repairMalformedStrongEmphasis(streamingSafe));

            if (!hasVisibleMarkdownContent(repairedContent)) {
              return null;
            }

            return (
              <MarkdownRenderer
                key={`${index}-${cardSeg.key}`}
                content={repairedContent}
                variant={density}
                learningTextSize={learningTextSize}
                isStreaming={isStreaming}
                className="learning-text text-[var(--foreground)]"
              />
            );
          })
          .filter(Boolean);

        if (renderedChildren.length === 0) {
          return <Fragment key={`text-${index}`} />;
        }

        return (
          <div key={`text-${index}`} data-chat-answer-text={answerAnchor || undefined}>
            {renderedChildren}
          </div>
        );
      })}
    </div>
  );
}

// Memoize so completed messages don't re-parse markdown when an
// unrelated streaming sibling updates the parent — the streaming
// message gets a fresh ``msg.content`` per delta and re-renders
// naturally, but every other bubble keeps its previous render output.
const AssistantResponse = memo(AssistantResponseImpl);
AssistantResponse.displayName = "AssistantResponse";
export default AssistantResponse;
