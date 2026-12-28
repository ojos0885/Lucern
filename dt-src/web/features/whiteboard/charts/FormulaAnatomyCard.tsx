"use client";

import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { AlertTriangle, Compass } from "lucide-react";
import { useTranslation } from "react-i18next";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { normalizeChemProseAndMath } from "@/lib/katex-config";
import { WbChartHeader } from "./WbChartHeader";
import type { FormulaAnatomyCardSpec } from "../transport/whiteboard-api";
import {
  buildMirrorCardSvg,
  exportSvgMarkupAsPng2x,
  exportSvgMarkupAsSvg,
  formatLatexForInline,
  formatSvgMathLabel,
  toneStyleTokens,
} from "../lib/exportSvgAsset";

const HANZI_RE = /[\u4e00-\u9fff]/g;

export function isWideHeroFormula(latex: string): boolean {
  if (!latex) return false;
  if (latex.includes("\\\\") || latex.includes("\\begin{")) return true;
  const hanziCount = latex.match(HANZI_RE)?.length ?? 0;
  if (hanziCount >= 8) return true;
  const visibleText = latex
    .replace(/\$/g, "")
    .replace(/\\(?:text|mathrm|mathbf|mathit|operatorname|left|right|displaystyle|quad|qquad)/g, "")
    .replace(/[{}\s]/g, "");
  return visibleText.length > 24;
}

function FitFormulaBox({ children }: { children: ReactNode }) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const contentRef = useRef<HTMLDivElement | null>(null);
  const [scale, setScale] = useState(1);

  useEffect(() => {
    const container = containerRef.current;
    const content = contentRef.current;
    if (!container || !content) return;

    const updateScale = () => {
      const containerW = container.clientWidth || container.getBoundingClientRect().width;
      const contentW = Math.max(content.scrollWidth, content.offsetWidth);
      if (containerW > 0 && contentW > 0) {
        const next = Math.min(1, containerW / contentW);
        setScale((prev) => (Math.abs(prev - next) > 0.01 ? Number(next.toFixed(3)) : prev));
      } else {
        setScale(1);
      }
    };

    updateScale();
    if (typeof ResizeObserver === "undefined") {
      return;
    }
    const observer = new ResizeObserver(() => {
      updateScale();
    });
    observer.observe(container);
    observer.observe(content);
    return () => observer.disconnect();
  }, [children]);

  const isScaled = scale < 1;

  return (
    <div
      ref={containerRef}
      data-testid="fit-formula-box"
      data-fit-scale={String(scale)}
      className={`flex w-full overflow-hidden ${isScaled ? "justify-start" : "justify-center"}`}
    >
      <div
        ref={contentRef}
        className="inline-block shrink-0"
        style={
          isScaled
            ? {
                transform: `scale(${scale})`,
                transformOrigin: "left center",
              }
            : undefined
        }
      >
        {children}
      </div>
    </div>
  );
}

export interface FormulaAnatomyCardProps {
  spec: FormulaAnatomyCardSpec;
  titleOverride?: string;
  dissectAction?: ReactNode;
  onPinHighlight?: () => void;
  anchorId?: string;
  isPulsed?: boolean;
  compact?: boolean;
  activeByrneRefs?: string[] | null;
  onByrneHover?: (refs: string[] | null) => void;
}

export function FormulaAnatomyCard({
  spec,
  titleOverride,
  dissectAction,
  onPinHighlight,
  anchorId,
  isPulsed = false,
  compact = false,
  activeByrneRefs,
  onByrneHover,
}: FormulaAnatomyCardProps) {
  const { t } = useTranslation();
  const [exporting, setExporting] = useState(false);

  const title = titleOverride || spec.title_zh;
  const wideHero = isWideHeroFormula(spec.hero_formula_latex);

  const buildSvg = useCallback(() => {
    return buildMirrorCardSvg({
      title: formatSvgMathLabel(title),
      subtitle: formatSvgMathLabel(spec.intuition_one_liner_zh),
      leftTitle: t("whiteboard.keypointsProgress", { defaultValue: "Class Keypoints" }),
      leftBody: [
        formatSvgMathLabel(spec.hero_formula_latex),
        ...(spec.problem_it_solves_zh ? [formatSvgMathLabel(spec.problem_it_solves_zh)] : []),
      ],
      rightTitle: formatSvgMathLabel(title),
      rightRows: (spec.symbol_breakdowns ?? []).map((item) => ({
        label: `${formatSvgMathLabel(item.symbol_latex)} · ${item.role_label_zh}`,
        detail: formatSvgMathLabel(item.explanation_zh),
        tone: item.semantic_tone,
      })),
      footer: spec.top_trap?.trap_zh
        ? `${t("whiteboard.formulaTrapTitle", { defaultValue: "Common Trap" })}: ${formatSvgMathLabel(spec.top_trap.trap_zh)}`
        : undefined,
    });
  }, [spec, t, title]);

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

  return (
    <section
      id={anchorId}
      data-testid="wb-chart-formula_anatomy_card"
      data-anchor-pulse={isPulsed ? "true" : undefined}
      data-compact={compact ? "true" : undefined}
      className="wb-anchor-target rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] p-3.5"
    >
      <WbChartHeader
        title={title}
        subtitle={spec.intuition_one_liner_zh || undefined}
        onExportSvg={handleExportSvg}
        onExportPng={() => void handleExportPng()}
        exporting={exporting}
        onPinHighlight={onPinHighlight}
        extraAction={dissectAction}
        className="mb-2.5"
      />

      {/* Left 30% warm-paper hero formula box x Right 70% semantic symbol breakdowns (or stacked when wide/compact) */}
      <div className={`grid grid-cols-1 gap-3 ${compact ? "" : "lg:grid-cols-12"}`}>
        <div
          data-testid="formula-anatomy-hero"
          className={`flex min-w-0 flex-col justify-between overflow-hidden rounded-[var(--dt-radius-lg)] border border-[var(--primary)] bg-[var(--background)] ${
            compact ? "p-3" : "p-4"
          } ${compact ? "" : wideHero ? "lg:col-span-12" : "lg:col-span-4"}`}
        >
          <div className="my-auto py-1.5 text-center text-[16.5px] text-[var(--foreground)]">
            <FitFormulaBox>
              <InlineMathText
                text={formatLatexForInline(spec.hero_formula_latex, true)}
              />
            </FitFormulaBox>
          </div>
          {spec.problem_it_solves_zh ? (
            <p className="mt-2.5 border-t border-[var(--border)] pt-2 text-[12.5px] leading-[18px] text-[var(--muted-foreground)]">
              <InlineMathText text={normalizeChemProseAndMath(spec.problem_it_solves_zh)} inlineDisplayMath />
            </p>
          ) : null}
        </div>

        <div
          data-testid="formula-anatomy-breakdowns"
          className={
            compact
              ? "space-y-1.5"
              : wideHero
                ? "lg:col-span-12 grid grid-cols-1 gap-2 sm:grid-cols-2"
                : "space-y-2 lg:col-span-8"
          }
        >
          {(spec.symbol_breakdowns ?? []).map((item, idx) => {
            const tone = toneStyleTokens(item.semantic_tone);
            const byrneRef = item.byrne_ref?.trim() || "";
            const isByrneLit = Boolean(byrneRef && activeByrneRefs?.includes(byrneRef));
            return (
              <div
                key={`${item.symbol_latex}-${idx}`}
                tabIndex={byrneRef ? 0 : undefined}
                data-byrne-ref={byrneRef || undefined}
                data-byrne-lit={isByrneLit ? "true" : undefined}
                onMouseEnter={byrneRef ? () => onByrneHover?.([byrneRef]) : undefined}
                onMouseLeave={byrneRef ? () => onByrneHover?.(null) : undefined}
                onFocus={byrneRef ? () => onByrneHover?.([byrneRef]) : undefined}
                onBlur={byrneRef ? () => onByrneHover?.(null) : undefined}
                style={
                  isByrneLit
                    ? {
                        borderColor: tone.border,
                        backgroundColor: tone.wash,
                        boxShadow: `inset 0 0 0 1px ${tone.border}`,
                      }
                    : undefined
                }
                className={`flex flex-wrap items-baseline gap-2.5 rounded-[var(--dt-radius-md)] border px-3 py-2 transition-colors ${
                  byrneRef
                    ? "cursor-pointer focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
                    : ""
                } ${isByrneLit ? "" : "border-[var(--border)] bg-[var(--background)]"}`}
              >
                <span
                  className="inline-flex shrink-0 items-center rounded-[var(--dt-radius-sm)] px-2 py-0.5 text-[14px] font-semibold"
                  style={{
                    backgroundColor: tone.wash,
                    color: tone.ink,
                    border: `${isByrneLit ? "2px" : "1px"} solid ${tone.border}`,
                  }}
                >
                  <InlineMathText
                    text={formatLatexForInline(item.symbol_latex)}
                    inlineDisplayMath
                  />
                </span>
                {item.role_label_zh ? (
                  <span
                    className="shrink-0 text-[12.5px] font-semibold"
                    style={{ color: tone.ink }}
                  >
                    <InlineMathText text={normalizeChemProseAndMath(item.role_label_zh)} inlineDisplayMath />
                  </span>
                ) : null}
                <span className="wb-answer-layer min-w-0 flex-1 text-[13.5px] leading-[20px] text-[var(--foreground-secondary)]">
                  <InlineMathText text={normalizeChemProseAndMath(item.explanation_zh)} inlineDisplayMath />
                </span>
              </div>
            );
          })}
        </div>
      </div>

      {(spec.top_trap?.trap_zh || spec.prev_next_bridge_zh) ? (
        <div className={`mt-2.5 grid grid-cols-1 gap-2 ${compact ? "" : "sm:grid-cols-2"}`}>
          {spec.top_trap?.trap_zh ? (
            <div className="flex items-start gap-2 rounded-[var(--dt-radius-md)] border border-[var(--destructive)] bg-[var(--dt-state-decaying-wash)] px-3 py-2.5 text-[13px] leading-[19px] text-[var(--foreground)]">
              <AlertTriangle
                size={15}
                className="mt-0.5 shrink-0 text-[var(--destructive)]"
                aria-hidden="true"
              />
              <div className="min-w-0">
                <div className="text-[12.5px] font-semibold text-[var(--destructive)]">
                  {t("whiteboard.formulaTrapTitle", { defaultValue: "Common Trap" })}
                </div>
                <div className="wb-answer-layer">
                  <p className="mt-0.5">
                    <InlineMathText text={normalizeChemProseAndMath(spec.top_trap.trap_zh)} inlineDisplayMath />
                  </p>
                  {spec.top_trap.counterexample_zh ? (
                    <p className="mt-1 text-[12.5px] text-[var(--foreground-secondary)]">
                      <InlineMathText
                        text={spec.top_trap.counterexample_zh}
                        inlineDisplayMath
                      />
                    </p>
                  ) : null}
                </div>
              </div>
            </div>
          ) : null}

          {spec.prev_next_bridge_zh ? (
            <div className="flex items-start gap-2 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-3 py-2.5 text-[13px] leading-[19px] text-[var(--foreground-secondary)]">
              <Compass
                size={15}
                className="mt-0.5 shrink-0 text-[var(--info)]"
                aria-hidden="true"
              />
              <div className="min-w-0">
                <div className="text-[12.5px] font-semibold text-[var(--info)]">
                  {t("whiteboard.formulaBridgeTitle", { defaultValue: "Chapter Bridge" })}
                </div>
                <p className="mt-0.5">
                  <InlineMathText text={spec.prev_next_bridge_zh} inlineDisplayMath />
                </p>
              </div>
            </div>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
export default FormulaAnatomyCard;
