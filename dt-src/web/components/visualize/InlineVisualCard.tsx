"use client";

import { useRef, useState } from "react";
import dynamic from "next/dynamic";
import { ExternalLink, PanelRightOpen, Sparkles } from "lucide-react";
import { useTranslation } from "react-i18next";
import Tooltip from "@/shared/ui/Tooltip";
import type { VisualizeResult } from "@/lib/visualize-types";
import { isManimResult } from "@/lib/visualize-types";
import { requestOpenVisualArtifactTab } from "@/lib/visual-artifact-bridge";
import type { VisualRepairRequestInput, VisualRepairResult } from "@/lib/visual-self-heal";

const VisualizationViewer = dynamic(
  () => import("@/components/visualize/VisualizationViewer"),
  { ssr: false },
);

export interface InlineVisualSegmentData {
  result: VisualizeResult | null;
  title: string;
  visualizer: string;
  description: string;
  loadingMessages: string[];
  streaming: boolean;
}

export function InlineVisualCard({
  segmentKey,
  data,
  sessionKey,
  onRequestRepair,
  maxAutoRepairs,
}: {
  segmentKey: string;
  data: InlineVisualSegmentData;
  sessionKey?: string | null;
  onRequestRepair?: (input: VisualRepairRequestInput) => Promise<VisualRepairResult>;
  maxAutoRepairs?: number;
}) {
  const { t } = useTranslation();
  const openInNewTabRef = useRef<(() => void) | null>(null);
  const [lastValid, setLastValid] = useState(() => ({ segmentKey, result: data.result }));
  if (lastValid.segmentKey !== segmentKey || (data.result && lastValid.result !== data.result)) {
    setLastValid({ segmentKey, result: data.result });
  }
  const effectiveResult = data.result ??
    (!data.streaming && lastValid.segmentKey === segmentKey ? lastValid.result : null);

  if (data.streaming || !effectiveResult) {
    const activeStatus =
      data.loadingMessages[data.loadingMessages.length - 1] ||
      t("inlineVisual.buildingVisual");
    return (
      <div
        data-testid="inline-visual-skeleton"
        className="my-3 rounded-xl border border-[var(--border)] bg-[var(--card)] p-4"
        aria-live="polite"
      >
        <div className="flex items-center justify-between gap-2">
          <div className="flex min-w-0 items-center gap-2">
            <span className="dt-step-pulse shrink-0" aria-hidden="true">
              <span className="dt-step-pulse__halo" />
              <span className="dt-step-pulse__core" />
            </span>
            <span className="truncate text-xs font-medium text-[var(--foreground)]">
              {data.title || t("inlineVisual.buildingTitle")}
            </span>
          </div>
          {data.visualizer ? (
            <span className="shrink-0 rounded-full border border-[var(--border)] bg-[var(--background)] px-2 py-0.5 text-xs text-[var(--muted-foreground)]">
              {data.visualizer}
            </span>
          ) : null}
        </div>
        <p className="mt-2 text-xs text-[var(--muted-foreground)]">
          {activeStatus}
        </p>
        <p className="mt-1 text-xs leading-[1.45] text-[var(--muted-foreground)] opacity-85">
          {t("inlineVisual.keepReadingHint")}
        </p>
        {data.loadingMessages.length > 1 ? (
          <ul className="mt-2 space-y-1 text-xs text-[var(--muted-foreground)]">
            {data.loadingMessages.slice(0, -1).map((msg, idx) => (
              <li key={`${segmentKey}-lm-${idx}`} className="truncate opacity-75">
                {msg}
              </li>
            ))}
          </ul>
        ) : null}
        <div className="mt-3 h-36 w-full rounded-lg border border-[var(--border)] bg-[var(--secondary)] animate-pulse motion-reduce:animate-none" />
      </div>
    );
  }

  const resolvedTitle =
    data.title ||
    (!isManimResult(effectiveResult) && effectiveResult.presentation.title) ||
    t("inlineVisual.visualCanvasTab");

  const handlePinToCanvas = () => {
    if (!effectiveResult) return;
    requestOpenVisualArtifactTab({
      id: segmentKey,
      title: resolvedTitle,
      result: effectiveResult,
    });
  };

  const resolvedRenderer = !isManimResult(effectiveResult)
    ? effectiveResult.renderer.native_renderer || effectiveResult.render_type
    : "manim";
  const isHtmlVisual = resolvedRenderer === "html";
  const isFramelessSvg = resolvedRenderer === "svg";

  if (isFramelessSvg) {
    return (
      <figure
        data-testid="inline-visual-card"
        data-frameless-svg="true"
        className="group relative mt-3 mb-6 scroll-mb-32 bg-transparent"
      >
        <div className="pointer-events-none absolute right-2 top-2 z-10 flex items-center gap-1 opacity-0 transition-opacity duration-150 group-focus-within:opacity-100 group-hover:opacity-100">
          <button
            type="button"
            data-testid="inline-visual-pin-btn"
            onClick={handlePinToCanvas}
            className="pointer-events-auto inline-flex shrink-0 items-center gap-1 rounded-md border border-[var(--border)] bg-background/90 px-2 py-1 text-xs font-medium text-[var(--muted-foreground)] backdrop-blur-sm transition-colors hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
          >
            <PanelRightOpen size={12} strokeWidth={1.8} aria-hidden="true" />
            {t("inlineVisual.pinToCanvas")}
          </button>
        </div>
        <div className="bg-transparent">
          <VisualizationViewer
            result={effectiveResult}
            visualId={segmentKey}
            sessionKey={sessionKey}
            onRequestRepair={onRequestRepair}
            maxAutoRepairs={maxAutoRepairs}
            onPinToCanvas={handlePinToCanvas}
            hidePinAction
            hideOpenInNewTab
            frameless
            openInNewTabRef={openInNewTabRef}
          />
        </div>
        {resolvedTitle ? (
          <figcaption className="mt-1.5 text-center text-xs text-[var(--muted-foreground)]">
            {resolvedTitle}
          </figcaption>
        ) : null}
      </figure>
    );
  }

  return (
    <div
      data-testid="inline-visual-card"
      className="mt-3 mb-6 scroll-mb-32 rounded-xl border border-[var(--border)] bg-[var(--card)] px-3 pt-3 pb-4"
    >
      <div className="mb-2 flex items-center justify-between gap-2 px-1">
        <div className="flex min-w-0 items-center gap-2">
          <Sparkles
            size={14}
            strokeWidth={1.8}
            className="shrink-0 text-[var(--primary)]"
          />
          <span className="truncate text-xs font-semibold text-[var(--foreground)]">
            {resolvedTitle}
          </span>
        </div>
        <div className="flex shrink-0 items-center gap-1.5">
          {isHtmlVisual ? (
            <Tooltip label={t("Open in new tab")}>
              <button
                type="button"
                data-testid="inline-visual-open-tab-btn"
                aria-label={t("Open in new tab")}
                onClick={() => openInNewTabRef.current?.()}
                className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md border border-[var(--border)] bg-[var(--background)] text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
              >
                <ExternalLink size={13} strokeWidth={1.8} aria-hidden="true" />
              </button>
            </Tooltip>
          ) : null}
          <button
            type="button"
            data-testid="inline-visual-pin-btn"
            onClick={handlePinToCanvas}
            className="inline-flex shrink-0 items-center gap-1.5 rounded-md border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-xs font-medium text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)]"
          >
            <PanelRightOpen size={13} strokeWidth={1.8} />
            {t("inlineVisual.pinToCanvas")}
          </button>
        </div>
      </div>
      <VisualizationViewer
        result={effectiveResult}
        visualId={segmentKey}
        sessionKey={sessionKey}
        onRequestRepair={onRequestRepair}
        maxAutoRepairs={maxAutoRepairs}
        onPinToCanvas={handlePinToCanvas}
        hidePinAction
        hideOpenInNewTab={isHtmlVisual}
        openInNewTabRef={openInNewTabRef}
      />
    </div>
  );
}

export default InlineVisualCard;
