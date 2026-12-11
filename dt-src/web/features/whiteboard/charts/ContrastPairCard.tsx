"use client";

import { useCallback, useState } from "react";
import { useTranslation } from "react-i18next";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { WbChartHeader } from "./WbChartHeader";
import type { ContrastPairCardSpec } from "../transport/whiteboard-api";
import {
  buildMirrorCardSvg,
  exportSvgMarkupAsPng2x,
  exportSvgMarkupAsSvg,
  formatLatexForInline,
  formatSvgMathLabel,
  toneStyleTokens,
} from "../lib/exportSvgAsset";

export interface ContrastPairCardProps {
  spec: ContrastPairCardSpec;
  titleOverride?: string;
  onPinHighlight?: () => void;
  anchorId?: string;
  isPulsed?: boolean;
}

export function ContrastPairCard({
  spec,
  titleOverride,
  onPinHighlight,
  anchorId,
  isPulsed = false,
}: ContrastPairCardProps) {
  const { t } = useTranslation();
  const [exporting, setExporting] = useState(false);

  const title =
    titleOverride ||
    spec.title_zh ||
    t("whiteboard.chartFallbackTitle", { defaultValue: "Structured Board Comparison" });

  const buildSvg = useCallback(() => {
    const leftBullets = spec.left?.bullets ?? [];
    const rightBullets = spec.right?.bullets ?? [];
    return buildMirrorCardSvg({
      title: formatSvgMathLabel(title),
      leftTitle: formatSvgMathLabel(spec.left?.heading || ""),
      leftBody: [
        ...(spec.left?.formula_latex ? [formatSvgMathLabel(spec.left.formula_latex)] : []),
        ...leftBullets.map((b) => formatSvgMathLabel(b)),
      ],
      rightTitle: formatSvgMathLabel(spec.right?.heading || ""),
      rightRows: [
        ...leftBullets.slice(0, 2).map((b) => ({
          label: formatSvgMathLabel(spec.left?.heading || ""),
          detail: formatSvgMathLabel(b),
          tone: spec.left?.tone ?? ("ok" as const),
        })),
        ...rightBullets.slice(0, 3).map((b) => ({
          label: formatSvgMathLabel(spec.right?.heading || ""),
          detail: formatSvgMathLabel(b),
          tone: spec.right?.tone ?? ("risk" as const),
        })),
      ],
    });
  }, [spec.left, spec.right, title]);

  const handleExportSvg = () => {
    const { markup } = buildSvg();
    exportSvgMarkupAsSvg(markup, title);
  };

  const handleExportPng = async () => {
    if (exporting) return;
    setExporting(true);
    try {
      const { markup, width, height } = buildSvg();
      await exportSvgMarkupAsPng2x(markup, width, height, title);
    } finally {
      setExporting(false);
    }
  };

  const leftTone = toneStyleTokens(spec.left?.tone ?? "ok");
  const rightTone = toneStyleTokens(spec.right?.tone ?? "risk");

  return (
    <section
      id={anchorId}
      data-testid="wb-chart-contrast_pair_card"
      data-anchor-pulse={isPulsed ? "true" : undefined}
      className="wb-anchor-target rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] p-4 sm:p-5"
    >
      <WbChartHeader
        title={title}
        onExportSvg={handleExportSvg}
        onExportPng={() => void handleExportPng()}
        exporting={exporting}
        onPinHighlight={onPinHighlight}
      />

      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
        {[
          { col: spec.left, style: leftTone, key: "left" },
          { col: spec.right, style: rightTone, key: "right" },
        ].map(({ col, style, key }) => (
          <div
            key={key}
            className="rounded-[var(--dt-radius-lg)] border p-3.5"
            style={{
              backgroundColor: style.wash,
              borderColor: style.border,
            }}
          >
            <h4
              className="text-[14px] font-semibold"
              style={{ color: style.ink }}
            >
              <InlineMathText text={col?.heading || ""} inlineDisplayMath />
            </h4>
            {col?.formula_latex ? (
              <div className="mt-2 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] px-3 py-2 text-center text-[15px] text-[var(--foreground)]">
                <InlineMathText
                  text={formatLatexForInline(col.formula_latex, true)}
                />
              </div>
            ) : null}
            <ul className="mt-2.5 space-y-1.5 text-[13.5px] leading-[20px] text-[var(--foreground)]">
              {(col?.bullets ?? []).map((bullet, bi) => (
                <li key={bi} className="flex items-start gap-2">
                  <span
                    aria-hidden="true"
                    className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full"
                    style={{ backgroundColor: style.ink }}
                  />
                  <span className="min-w-0 flex-1">
                    <InlineMathText text={bullet} inlineDisplayMath />
                  </span>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </section>
  );
}
export default ContrastPairCard;
