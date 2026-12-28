"use client";

import type { ReactNode } from "react";
import { BookmarkPlus, Download, Image as ImageIcon } from "lucide-react";
import { useTranslation } from "react-i18next";
import { normalizeChemProseAndMath, parseSvgMathSegments } from "@/lib/katex-config";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import Tooltip from "@/shared/ui/Tooltip";
import { braceSvgCjkSubscripts } from "../lib/exportSvgAsset";

export function SvgMathTspans({ text }: { text: string }) {
  const segs = parseSvgMathSegments(braceSvgCjkSubscripts(text));
  if (segs.length <= 1 && segs[0]?.kind === "normal") {
    return <>{segs[0]?.text ?? ""}</>;
  }
  const offsetOf = (kind: "normal" | "sub" | "sup") =>
    kind === "sub" ? 0.25 : kind === "sup" ? -0.32 : 0;

  return (
    <>
      {segs.map((seg, i) => {
        const prevOffset = i > 0 ? offsetOf(segs[i - 1].kind) : 0;
        const nextOffset = offsetOf(seg.kind);
        const delta = Number((nextOffset - prevOffset).toFixed(2));
        if (seg.kind === "sub" || seg.kind === "sup") {
          return (
            <tspan key={i} dy={delta !== 0 ? `${delta}em` : undefined} fontSize="0.72em">
              {seg.text}
            </tspan>
          );
        }
        return (
          <tspan key={i} dy={delta !== 0 ? `${delta}em` : undefined}>
            {seg.text}
          </tspan>
        );
      })}
    </>
  );
}

export interface WbChartHeaderProps {
  title: string;
  subtitle?: string;
  onExportSvg: () => void;
  onExportPng: () => void;
  exporting?: boolean;
  onPinHighlight?: () => void;
  extraAction?: ReactNode;
  className?: string;
}

export function WbChartHeader({
  title,
  subtitle,
  onExportSvg,
  onExportPng,
  exporting = false,
  onPinHighlight,
  extraAction,
  className = "mb-3",
}: WbChartHeaderProps) {
  const { t } = useTranslation();

  const svgLabel = t("whiteboard.exportSvg", { defaultValue: "Export SVG" });
  const pngLabel = t("whiteboard.exportPng", { defaultValue: "Export 2× PNG" });
  const pinLabel = t("whiteboard.pinHighlight", { defaultValue: "Pin Keypoint" });

  return (
    <div
      data-testid="wb-chart-header"
      className={`${className} flex flex-wrap items-start justify-between gap-2`.trim()}
    >
      <div className="min-w-[min(100%,200px)] flex-1">
        <h3
          data-testid="wb-chart-header-title"
          className="wb-board-serif text-[17px] font-semibold leading-snug text-[var(--foreground)]"
        >
          <InlineMathText text={normalizeChemProseAndMath(title)} inlineDisplayMath />
        </h3>
        {subtitle ? (
          <p className="mt-0.5 text-[13px] leading-[19px] text-[var(--foreground-secondary)]">
            <InlineMathText text={normalizeChemProseAndMath(subtitle)} inlineDisplayMath />
          </p>
        ) : null}
      </div>

      <div
        data-wb-interactive="true"
        role="group"
        aria-label={t("v1_1_polish_a.trackC.chartActionsAria", {
          defaultValue: "Chart actions",
        })}
        className="flex max-w-full flex-wrap items-center justify-end gap-1"
      >
        {extraAction}
        <Tooltip label={svgLabel}>
          <button
            type="button"
            data-testid="wb-chart-export-svg"
            aria-label={svgLabel}
            onClick={onExportSvg}
            className="inline-flex h-8 w-8 items-center justify-center rounded-[var(--dt-radius-sm)] border border-[var(--border)] bg-[var(--background)] text-[var(--foreground-secondary)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
          >
            <Download size={14} aria-hidden="true" />
          </button>
        </Tooltip>

        <Tooltip label={pngLabel}>
          <button
            type="button"
            data-testid="wb-chart-export-png"
            aria-label={pngLabel}
            disabled={exporting}
            onClick={onExportPng}
            className="inline-flex h-8 w-8 items-center justify-center rounded-[var(--dt-radius-sm)] border border-[var(--border)] bg-[var(--background)] text-[var(--foreground-secondary)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)] disabled:cursor-not-allowed disabled:opacity-50"
          >
            <ImageIcon size={14} aria-hidden="true" />
          </button>
        </Tooltip>

        {onPinHighlight ? (
          <Tooltip label={pinLabel}>
            <button
              type="button"
              data-testid="wb-chart-pin-btn"
              aria-label={pinLabel}
              onClick={onPinHighlight}
              className="inline-flex h-8 w-8 items-center justify-center rounded-[var(--dt-radius-sm)] border border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)] transition-colors hover:bg-[var(--primary)] hover:text-[var(--primary-foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
            >
              <BookmarkPlus size={14} aria-hidden="true" />
            </button>
          </Tooltip>
        ) : null}
      </div>
    </div>
  );
}

export default WbChartHeader;
