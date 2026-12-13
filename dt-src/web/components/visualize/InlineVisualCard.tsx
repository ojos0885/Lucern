"use client";

import dynamic from "next/dynamic";
import { Loader2, PanelRightOpen, Sparkles } from "lucide-react";
import { useTranslation } from "react-i18next";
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

  if (data.streaming || !data.result) {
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
            <Loader2
              size={14}
              strokeWidth={1.8}
              className="shrink-0 animate-spin text-[var(--primary)] motion-reduce:animate-none"
            />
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
    (!isManimResult(data.result) && data.result.presentation.title) ||
    t("inlineVisual.visualCanvasTab");

  const handlePinToCanvas = () => {
    if (!data.result) return;
    requestOpenVisualArtifactTab({
      id: segmentKey,
      title: resolvedTitle,
      result: data.result,
    });
  };

  return (
    <div
      data-testid="inline-visual-card"
      className="my-3 rounded-xl border border-[var(--border)] bg-[var(--card)] p-3"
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
      <VisualizationViewer
        result={data.result}
        visualId={segmentKey}
        sessionKey={sessionKey}
        onRequestRepair={onRequestRepair}
        maxAutoRepairs={maxAutoRepairs}
        onPinToCanvas={handlePinToCanvas}
        hidePinAction
      />
    </div>
  );
}

export default InlineVisualCard;
