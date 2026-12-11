"use client";

import type { KeyboardEvent, ReactNode } from "react";
import { AlertTriangle } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Tooltip } from "@/shared/ui/Tooltip";
import { BraceSlot } from "./ElasticBrace";
import { InlineMathFormula, PureTexFormula } from "./InlineMathFormula";
import { FigureCropRenderer } from "./Schematics";
import type {
  ClozeMode,
  FigureCropRef,
  FooterModule,
  FormulaItem,
  FsrsHydratedMetrics,
  HeatTier,
  MicroExampleBlock,
  RedlineBlock,
  SmallMultiplesSlots,
  SourceAnchor,
} from "./types";

export interface SheetInteractionContext {
  clozeMode: ClozeMode;
  revealedClozeIds: ReadonlySet<string>;
  onToggleCloze: (id: string) => void;
  onJumpToLocator?: (locator: number) => void;
}

export function isClozeKindActive(
  clozeMode: ClozeMode,
  kind: "formula" | "redline",
): boolean {
  return (
    clozeMode === "all" ||
    (clozeMode === "formulas" && kind === "formula") ||
    (clozeMode === "redlines" && kind === "redline")
  );
}

export interface ClozeTargetProps {
  id: string;
  kind: "formula" | "redline";
  clozeMode: ClozeMode;
  clozeable?: boolean;
  revealedIds: ReadonlySet<string>;
  onToggle: (id: string) => void;
  hintText: string;
  printHintText: string;
  children: ReactNode;
}

export function ClozeTarget({
  id,
  kind,
  clozeMode,
  clozeable = true,
  revealedIds,
  onToggle,
  hintText,
  printHintText,
  children,
}: ClozeTargetProps) {
  const { t } = useTranslation();

  if (!clozeable || !isClozeKindActive(clozeMode, kind)) {
    return <>{children}</>;
  }

  const isRevealed = revealedIds.has(id);
  const className = isRevealed
    ? "ks-cloze-target is-revealed"
    : "ks-cloze-target is-masked";

  const handleKeyDown = (e: KeyboardEvent<HTMLSpanElement>) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      e.stopPropagation();
      onToggle(id);
    }
  };

  return (
    <span
      className={className}
      data-cloze-id={id}
      data-cloze-kind={kind}
      data-cloze-hint={hintText}
      data-cloze-print-hint={printHintText}
      tabIndex={0}
      role="button"
      aria-pressed={isRevealed}
      aria-label={t("knowledgeSheet.clozeRevealAria", {
        hint: hintText,
        defaultValue: `点击揭晓：${hintText}`,
      })}
      onClick={(e) => {
        e.stopPropagation();
        onToggle(id);
      }}
      onKeyDown={handleKeyDown}
    >
      <span className="ks-cloze-inner">{children}</span>
    </span>
  );
}

export function FsrsHeatChip({
  metrics,
  heatTier,
}: {
  metrics?: FsrsHydratedMetrics;
  heatTier?: HeatTier;
}) {
  const { t } = useTranslation();
  const tier = metrics?.heatTier ?? heatTier;
  if (!tier || tier === "unreviewed") return null;

  const rVal =
    typeof metrics?.examRetrievability === "number"
      ? Math.round(metrics.examRetrievability * 100)
      : typeof metrics?.avgRetrievability === "number"
        ? Math.round(metrics.avgRetrievability * 100)
        : null;
  const mistakes = metrics?.mistakeCount ?? 0;

  let text = "";
  if (tier === "critical") {
    text =
      rVal !== null
        ? t("knowledgeSheet.fsrsCriticalWithStats", {
            r: rVal,
            mistakes,
            defaultValue: `高危 R=${rVal}% · 错${mistakes}`,
          })
        : t("knowledgeSheet.fsrsCritical", { defaultValue: "高危" });
  } else if (tier === "warning") {
    text =
      rVal !== null
        ? t("knowledgeSheet.fsrsWarningWithStats", {
            r: rVal,
            mistakes,
            defaultValue: `巩固 R=${rVal}% · 错${mistakes}`,
          })
        : t("knowledgeSheet.fsrsWarning", { defaultValue: "巩固" });
  } else {
    text =
      rVal !== null
        ? t("knowledgeSheet.fsrsMasteredWithStats", {
            r: rVal,
            defaultValue: `稳固 R=${rVal}%`,
          })
        : t("knowledgeSheet.fsrsMastered", { defaultValue: "稳固" });
  }

  return <span className={`ks-fsrs-chip tier-${tier}`}>{text}</span>;
}

export function SourceAnchorChips({
  anchors,
  onJumpToLocator,
}: {
  anchors?: SourceAnchor[];
  onJumpToLocator?: (locator: number) => void;
}) {
  const { t } = useTranslation();
  if (!anchors?.length) return null;

  const valid = anchors.filter(
    (a): a is SourceAnchor & { locator: number } =>
      typeof a.locator === "number" && a.locator >= 1,
  );
  if (valid.length === 0) return null;

  // Deduplicate page numbers while preserving order
  const seen = new Set<number>();
  const uniqueLocators: number[] = [];
  for (const item of valid) {
    if (!seen.has(item.locator)) {
      seen.add(item.locator);
      uniqueLocators.push(item.locator);
    }
  }

  return (
    <>
      {uniqueLocators.slice(0, 3).map((locator) => {
        const jumpLabel = t("knowledgeSheet.jumpToPageTitle", {
          page: locator,
          defaultValue: `跳转到阅读器第 ${locator} 页`,
        });
        return (
          <Tooltip key={locator} label={jumpLabel}>
            <button
              type="button"
              className="ks-src-chip"
              data-jump-page={locator}
              aria-label={jumpLabel}
              onClick={() => onJumpToLocator?.(locator)}
            >
              {`p.${locator}`}
            </button>
          </Tooltip>
        );
      })}
    </>
  );
}

export function SourceLocatorChip({
  locator,
  onJumpToLocator,
}: {
  locator?: number | null;
  onJumpToLocator?: (locator: number) => void;
}) {
  const { t } = useTranslation();
  if (typeof locator !== "number" || locator < 1) return null;

  const jumpLabel = t("knowledgeSheet.jumpToPageTitle", {
    page: locator,
    defaultValue: `跳转到阅读器第 ${locator} 页`,
  });

  return (
    <Tooltip label={jumpLabel}>
      <button
        type="button"
        className="ks-src-chip"
        data-jump-page={locator}
        aria-label={jumpLabel}
        onClick={() => onJumpToLocator?.(locator)}
      >
        {`p.${locator}`}
      </button>
    </Tooltip>
  );
}

export function FormulaFlow({
  formulas,
  ctx,
}: {
  formulas: FormulaItem[];
  ctx: SheetInteractionContext;
}) {
  const { t } = useTranslation();
  if (!formulas.length) return null;

  return (
    <div className="ks-formula-flow">
      {formulas.map((f) => {
        const hint = f.isCoreLaw
          ? t("knowledgeSheet.clozeHintCoreFormula", {
              defaultValue: "点击回忆母公式",
            })
          : t("knowledgeSheet.clozeHintFormula", {
              defaultValue: "点击回忆公式",
            });
        const printHint = f.isCoreLaw
          ? t("knowledgeSheet.clozePrintCoreFormula", {
              defaultValue: "填空 · 母公式",
            })
          : t("knowledgeSheet.clozePrintFormula", {
              defaultValue: "填空 · 公式",
            });

        const inner = (
          <span className="ks-formula-item">
            {f.label ? (
              <span className="ks-formula-label">
                {f.label}
                {": "}
              </span>
            ) : null}
            <PureTexFormula latex={f.latex} />
            {f.note ? <span className="ks-cell-note">{f.note}</span> : null}
          </span>
        );

        const wrapped = (
          <ClozeTarget
            id={f.id}
            kind="formula"
            clozeMode={ctx.clozeMode}
            clozeable={f.clozeable}
            revealedIds={ctx.revealedClozeIds}
            onToggle={ctx.onToggleCloze}
            hintText={hint}
            printHintText={printHint}
          >
            {inner}
          </ClozeTarget>
        );

        return f.isCoreLaw ? (
          <span key={f.id} className="ks-core-law">
            {wrapped}
          </span>
        ) : (
          <span key={f.id}>{wrapped}</span>
        );
      })}
    </div>
  );
}

export function RedlinePill({
  nodeId,
  redline,
  ctx,
  minZoom = "L2",
}: {
  nodeId: string;
  redline: RedlineBlock;
  ctx: SheetInteractionContext;
  minZoom?: "L1" | "L2" | "L3";
}) {
  const { t } = useTranslation();
  const label =
    redline.label ||
    t("knowledgeSheet.defaultRedlineLabel", { defaultValue: "红线" });

  return (
    <div data-min-zoom={minZoom}>
      <div className="ks-redline-pill">
        <span className="ks-redline-tag">
          <AlertTriangle size={11} className="ks-redline-icon" aria-hidden="true" />
          <span>{label}</span>
        </span>
        <span>
          <ClozeTarget
            id={`${nodeId}_redline`}
            kind="redline"
            clozeMode={ctx.clozeMode}
            clozeable={redline.clozeable}
            revealedIds={ctx.revealedClozeIds}
            onToggle={ctx.onToggleCloze}
            hintText={t("knowledgeSheet.clozeHintRedline", {
              defaultValue: "点击回忆前提红线",
            })}
            printHintText={t("knowledgeSheet.clozePrintRedline", {
              defaultValue: "填空 · 前提红线",
            })}
          >
            <>
              <InlineMathFormula text={redline.text} />
              {redline.latex ? (
                <>
                  {" "}
                  <PureTexFormula latex={redline.latex} />
                </>
              ) : null}
            </>
          </ClozeTarget>
        </span>
      </div>
    </div>
  );
}

export function SmallMultiplesRows({
  slots,
  ctx,
  trailingAnchors,
  includeLaws = true,
  includeCorollaries = true,
  includeApplications = true,
}: {
  slots?: SmallMultiplesSlots;
  ctx: SheetInteractionContext;
  trailingAnchors?: SourceAnchor[];
  includeLaws?: boolean;
  includeCorollaries?: boolean;
  includeApplications?: boolean;
}) {
  const { t } = useTranslation();
  if (!slots) return null;

  const rows: Array<{
    key: string;
    tag: string;
    zoom: "L1" | "L2" | "L3";
    items: string[];
  }> = [];

  if (slots.features?.length) {
    rows.push({
      key: "features",
      tag: t("knowledgeSheet.slotFeatures", { defaultValue: "特点：" }),
      zoom: "L2",
      items: slots.features,
    });
  }
  if (includeLaws && slots.laws?.length) {
    rows.push({
      key: "laws",
      tag: t("knowledgeSheet.slotLaws", { defaultValue: "规律：" }),
      zoom: "L1",
      items: slots.laws,
    });
  }
  if (includeCorollaries && slots.corollaries?.length) {
    rows.push({
      key: "corollaries",
      tag: t("knowledgeSheet.slotCorollaries", { defaultValue: "推论：" }),
      zoom: "L2",
      items: slots.corollaries,
    });
  }
  if (slots.specialCases?.length) {
    rows.push({
      key: "specialCases",
      tag: t("knowledgeSheet.slotSpecialCases", { defaultValue: "特例：" }),
      zoom: "L3",
      items: slots.specialCases,
    });
  }
  if (includeApplications && slots.applications?.length) {
    rows.push({
      key: "applications",
      tag: t("knowledgeSheet.slotApplications", { defaultValue: "应用：" }),
      zoom: "L3",
      items: slots.applications,
    });
  }

  return (
    <>
      {rows.map((row, idx) => (
        <div key={row.key} className="ks-slot-row" data-min-zoom={row.zoom}>
          <span className="ks-slot-tag">{row.tag}</span>
          <div className="ks-slot-content">
            {row.items.map((item, itemIdx) => (
              <div key={itemIdx} className={row.items.length > 1 ? "ks-slot-line" : undefined}>
                <InlineMathFormula text={item} />
                {idx === 0 && itemIdx === 0 && trailingAnchors?.length ? (
                  <SourceAnchorChips
                    anchors={trailingAnchors}
                    onJumpToLocator={ctx.onJumpToLocator}
                  />
                ) : null}
              </div>
            ))}
          </div>
        </div>
      ))}
    </>
  );
}

export function MicroExampleCard({
  example,
  figureCrop,
}: {
  example: MicroExampleBlock;
  figureCrop?: FigureCropRef | null;
}) {
  const { t } = useTranslation();

  return (
    <div className="ks-micro-example" data-min-zoom="L3">
      <div className="ks-micro-example-body">
        <div className="ks-micro-example-title">
          {example.title ||
            t("knowledgeSheet.microExampleDefaultTitle", {
              defaultValue: "典型微例题",
            })}
        </div>
        <div>
          <InlineMathFormula text={example.stem} />
        </div>
        {example.solutionSteps.map((step, idx) => (
          <div key={idx}>
            <InlineMathFormula text={step} />
          </div>
        ))}
        {example.keyResultLatex ? (
          <div className="ks-micro-example-result">
            <PureTexFormula latex={example.keyResultLatex} />
          </div>
        ) : null}
      </div>
      {figureCrop ? (
        <div className="ks-micro-example-fig">
          <FigureCropRenderer figureCrop={figureCrop} compact />
        </div>
      ) : null}
    </div>
  );
}

export function FooterModuleBox({
  footer,
  minZoom = "L2",
  withBrace = false,
}: {
  footer?: FooterModule;
  minZoom?: "L1" | "L2" | "L3";
  withBrace?: boolean;
}) {
  if (!footer || !footer.items?.length) return null;

  const grid = (
    <div className="ks-footer-grid">
      {footer.items.map((item) => (
        <div key={item.index} className="ks-footer-item">
          <span className="ks-footer-num">{`${item.index}.`}</span>
          <span>
            <InlineMathFormula text={item.text} />
          </span>
        </div>
      ))}
    </div>
  );

  if (withBrace) {
    return (
      <section className="ks-footer-module" data-min-zoom={minZoom}>
        <div className="ks-brace-node ks-depth-2" data-brace-group="" data-brace-level="2">
          <div className="ks-brace-label-col ks-footer-label-col">
            <div className="ks-concept-title ks-footer-title-serif">
              {footer.title}
            </div>
          </div>
          <BraceSlot level={2} />
          <div className="ks-brace-children" data-brace-children="">
            {grid}
          </div>
        </div>
      </section>
    );
  }

  return (
    <section className="ks-footer-module" data-min-zoom={minZoom}>
      <div className="ks-footer-header-title">{footer.title}</div>
      {grid}
    </section>
  );
}
