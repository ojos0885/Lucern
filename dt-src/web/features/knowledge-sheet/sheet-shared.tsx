"use client";

import type { SheetSourceJump } from "./types";

import { useOverlayFocus } from "@/shared/ui/useOverlayFocus";

import {
  createContext,
  useContext,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactNode,
} from "react";
import type { AnnotationColor, AnnotationItem } from "@/lib/reading-api";
import {
  dominantAnnotationColorForPage,
  emitSemanticJumpColor,
  resolveNodeSemanticColor,
  semanticColorAccentStyle,
} from "@/lib/reading-semantic-colors";
import {
  AlertTriangle,
  BookOpen,
  Check,
  ChevronRight,
  GitBranchPlus,
  Pin,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  StickyNote,
  X,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { Tooltip } from "@/shared/ui/Tooltip";
import { BraceSlot } from "./ElasticBrace";
import { InlineMathFormula, PureTexFormula } from "./InlineMathFormula";
import { FigureCropRenderer } from "./Schematics";
import type { ProtectedAiSuggestion } from "./useSheetOverrides";
import type {
  ClozeMode,
  FigureCropRef,
  FooterModule,
  FormulaItem,
  FsrsHydratedMetrics,
  KnowledgeSheetPage,
  HeatTier,
  MicroExampleBlock,
  NodePatch,
  RedlineBlock,
  SheetEdge,
  SheetNode,
  SmallMultiplesSlots,
  SourceAnchor,
  UserOverridesLayer,
} from "./types";

export interface SheetSemanticColorContextValue {
  annotations?: readonly AnnotationItem[];
  colorByLocator: ReadonlyMap<number, AnnotationColor>;
  colorByNodeId: ReadonlyMap<string, AnnotationColor>;
}

const EMPTY_COLOR_MAP: ReadonlyMap<number, AnnotationColor> = new Map();
const EMPTY_NODE_COLOR_MAP: ReadonlyMap<string, AnnotationColor> = new Map();

export const SheetSemanticColorContext =
  createContext<SheetSemanticColorContextValue>({
    annotations: undefined,
    colorByLocator: EMPTY_COLOR_MAP,
    colorByNodeId: EMPTY_NODE_COLOR_MAP,
  });

export interface SheetInteractionContext {
  materialId?: string;
  annotations?: readonly AnnotationItem[];
  isPrintMode?: boolean;
  isStreaming?: boolean;
  clozeMode: ClozeMode;
  revealedClozeIds: ReadonlySet<string>;
  onToggleCloze: (id: string) => void;
  onJumpToLocator?: SheetSourceJump;
  onJumpToPage?: (pageId: string) => void;
  knownPageIds?: ReadonlySet<string>;
  overviewPages?: readonly KnowledgeSheetPage[];
  userOverrides?: UserOverridesLayer;
  cramActive?: boolean;
  expandedMasteredIds?: ReadonlySet<string>;
  onToggleMasteredNode?: (nodeId: string) => void;
  onInlineEdit?: (nodeId: string, patch: Partial<NodePatch>) => void;
  onOpenBranchExpand?: (pageId: string, node: SheetNode) => void;
  onSelectFigure?: (nodeId: string, fig: FigureCropRef) => void;
  onOpenManualCrop?: (nodeId: string, locator: number) => void;
  onPinMistake?: (nodeId: string, pinnedIds: number[]) => void;
  protectedSuggestions?: Record<string, ProtectedAiSuggestion>;
  onAdoptAiSuggestion?: (nodeId: string) => void;
  onDismissAiSuggestion?: (nodeId: string) => void;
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
  compact = false,
  nodeId,
  semanticColor,
}: {
  anchors?: SourceAnchor[];
  onJumpToLocator?: SheetSourceJump;
  compact?: boolean;
  nodeId?: string;
  semanticColor?: AnnotationColor;
}) {
  const { t } = useTranslation();
  const semanticCtx = useContext(SheetSemanticColorContext);
  if (!anchors?.length) return null;

  const valid = anchors.filter(
    (a): a is SourceAnchor & { locator: number } =>
      typeof a.locator === "number" && Number.isInteger(a.locator) && a.locator >= 1 &&
      a.groundingType !== "ai_synthesis",
  );
  if (valid.length === 0) return null;

  const unique = new Map<string, (typeof valid)[number]>();
  for (const item of valid) {
    const key = compact
      ? JSON.stringify([item.materialId, item.locator])
      : JSON.stringify([item.materialId, item.locator, item.bboxNorm ?? null]);
    const prev = unique.get(key);
    if (!prev) {
      unique.set(key, item);
    } else if (compact) {
      const prevMatched = prev.groundingType === "verbatim_source" && (prev.matchScore ?? 0) >= 0.55;
      const curMatched = item.groundingType === "verbatim_source" && (item.matchScore ?? 0) >= 0.55;
      if ((curMatched && !prevMatched) || (item.matchScore ?? 0) > (prev.matchScore ?? 0)) {
        unique.set(key, item);
      }
    }
  }
  const books = [...new Set(valid.map((item) => item.materialId))];
  const firstMatch = [...unique.values()].find(
    item => item.groundingType === "verbatim_source" && (item.matchScore ?? 0) >= 0.55,
  );

  return (
    <>
      {Array.from(unique, ([key, item]) => {
        const { locator, materialId, bboxNorm } = item;
        const matched = item.groundingType === "verbatim_source" && (item.matchScore ?? 0) >= 0.55;
        const chipColor: AnnotationColor =
          semanticColor ??
          (nodeId ? semanticCtx.colorByNodeId.get(nodeId) : undefined) ??
          semanticCtx.colorByLocator.get(locator) ??
          resolveNodeSemanticColor({
            dominantAnnotationColor: dominantAnnotationColorForPage(
              semanticCtx.annotations,
              locator,
            ),
            hasMistakes: item.groundingType === "mistake_record",
          });
        const accent = semanticColorAccentStyle(chipColor);
        const label = t("knowledgeSheet.jumpToPageTitle", {
          page: locator,
          defaultValue: `跳转到阅读器第 ${locator} 页`,
        });
        const jumpLabel = [
          matched && t("knowledgeSheet.sourceMatched", { defaultValue: "原文位置已匹配" }),
          materialId,
          label,
          item.quote,
        ].filter(Boolean).join(" · ");
        return (
          <Tooltip key={key} label={jumpLabel}>
            <button
              type="button"
              className={`ks-src-chip${matched ? " is-matched" : ""}${compact ? " is-compact" : ""}`}
              data-jump-page={locator}
              data-source-material={materialId}
              data-semantic-color={chipColor}
              data-compact-chip={compact ? "true" : undefined}
              style={{
                borderColor: accent.chipBorder,
                backgroundColor: accent.chipBackground,
              }}
              aria-label={jumpLabel}
              onClick={() => {
                emitSemanticJumpColor({
                  materialId,
                  locator,
                  color: chipColor,
                  quote: item.quote,
                  bboxNorm: bboxNorm ?? null,
                });
                onJumpToLocator?.(locator, materialId, bboxNorm);
              }}
            >
              <span
                aria-hidden="true"
                className="inline-block size-1.5 shrink-0 rounded-full"
                style={{ backgroundColor: accent.dotColor }}
              />
              {compact && matched ? (
                <Check size={10} className="ks-src-chip-check" aria-hidden="true" />
              ) : null}
              {!compact && item === firstMatch && (
                <span>{t("knowledgeSheet.sourceMatched", { defaultValue: "原文位置已匹配" })} · </span>
              )}
              {books.length > 1 ? `${books.indexOf(materialId) + 1} · ` : ""}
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
  nodeId,
  semanticColor,
}: {
  locator?: number | null;
  onJumpToLocator?: SheetSourceJump;
  nodeId?: string;
  semanticColor?: AnnotationColor;
}) {
  const { t } = useTranslation();
  const semanticCtx = useContext(SheetSemanticColorContext);
  if (typeof locator !== "number" || locator < 1) return null;

  const chipColor: AnnotationColor =
    semanticColor ??
    (nodeId ? semanticCtx.colorByNodeId.get(nodeId) : undefined) ??
    semanticCtx.colorByLocator.get(locator) ??
    resolveNodeSemanticColor({
      dominantAnnotationColor: dominantAnnotationColorForPage(
        semanticCtx.annotations,
        locator,
      ),
    });
  const accent = semanticColorAccentStyle(chipColor);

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
        data-semantic-color={chipColor}
        style={{
          borderColor: accent.chipBorder,
          backgroundColor: accent.chipBackground,
        }}
        aria-label={jumpLabel}
        onClick={() => {
          emitSemanticJumpColor({
            locator,
            color: chipColor,
          });
          onJumpToLocator?.(locator);
        }}
      >
        <span
          aria-hidden="true"
          className="inline-block size-1.5 shrink-0 rounded-full"
          style={{ backgroundColor: accent.dotColor }}
        />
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
          <span className="ks-formula-item" data-formula-id={f.id}>
            {f.label ? (
              <span className="ks-formula-label">
                <InlineMathFormula text={f.label} />
                {": "}
              </span>
            ) : null}
            <PureTexFormula latex={f.latex} />
            {f.note ? (
              <span className="ks-cell-note">
                <InlineMathFormula text={f.note} />
              </span>
            ) : null}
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
          <InlineEditableText
            value={redline.text}
            editable={Boolean(ctx.onInlineEdit)}
            testId={`ks-edit-redline-${nodeId}`}
            ariaLabel={t("knowledgeSheet.editRedlineAria", {
              defaultValue: "双击编辑前提红线",
            })}
            onCommit={(nextVal) =>
              ctx.onInlineEdit?.(nodeId, { redlineOverride: nextVal })
            }
          >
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
          </InlineEditableText>
        </span>
      </div>
    </div>
  );
}

export function SmallMultiplesRows({
  slots,
  ctx,
  nodeId,
  trailingAnchors,
  compactAnchors = false,
  includeLaws = true,
  includeCorollaries = true,
  includeApplications = true,
}: {
  slots?: SmallMultiplesSlots;
  ctx: SheetInteractionContext;
  nodeId?: string;
  trailingAnchors?: SourceAnchor[];
  compactAnchors?: boolean;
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
                    compact={compactAnchors}
                    nodeId={nodeId}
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
  nodeId,
  figureCrop,
  materialId,
  eager = false,
  figureSlot,
}: {
  example: MicroExampleBlock;
  nodeId?: string;
  figureCrop?: FigureCropRef | null;
  materialId?: string;
  eager?: boolean;
  figureSlot?: ReactNode;
}) {
  const { t } = useTranslation();

  return (
    <div className="ks-micro-example" data-min-zoom="L3">
      <div className="ks-micro-example-body">
        <div className="ks-micro-example-title">
          <span>
            <InlineMathFormula
              text={
                example.title ||
                t("knowledgeSheet.microExampleDefaultTitle", {
                  defaultValue: "典型微例题",
                })
              }
            />
          </span>
          {typeof example.fromMistakeEntryId === "number" ? (
            <span className="ks-role-pill is-mistakes">
              {t("knowledgeSheet.mistakeDerivedBadge", { defaultValue: "错题置换" })}
            </span>
          ) : null}
          <SympyVerifiedBadge status={example.sympyVerified} nodeId={nodeId} />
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
      {figureSlot ? (
        <div className="ks-micro-example-fig">{figureSlot}</div>
      ) : figureCrop ? (
        <div className="ks-micro-example-fig">
          <FigureCropRenderer
            figureCrop={figureCrop}
            materialId={materialId}
            compact
            eager={eager}
          />
        </div>
      ) : null}
    </div>
  );
}

export function InlineEditableText({
  value,
  editable,
  onCommit,
  children,
  className,
  ariaLabel,
  testId,
  allowEmpty = false,
}: {
  value: string;
  editable: boolean;
  onCommit: (nextValue: string) => void;
  children: ReactNode;
  className?: string;
  ariaLabel: string;
  testId?: string;
  allowEmpty?: boolean;
}) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(value);
  const trigger = useRef<HTMLSpanElement>(null);
  const cancel = () => {
    setDraft(value);
    setEditing(false);
    requestAnimationFrame(() => trigger.current?.focus({ preventScroll: true }));
  };
  const { root: editorRoot } = useOverlayFocus<HTMLInputElement>(editing, cancel);

  if (!editable) {
    return <>{children}</>;
  }

  if (editing) {
    const commit = () => {
      const trimmed = draft.trim();
      setEditing(false);
      if (!allowEmpty && !trimmed) return;
      if (trimmed !== value.trim()) {
        onCommit(trimmed);
      }
    };
    return (
      <input
        type="text"
        ref={editorRoot}
        className={`ks-inline-edit-input ${className ?? ""}`}
        data-testid={testId ? `${testId}-input` : undefined}
        aria-label={ariaLabel}
        value={draft}
        autoFocus
        onClick={(e) => e.stopPropagation()}
        onDoubleClick={(e) => e.stopPropagation()}
        onChange={(e) => setDraft(e.target.value)}
        onBlur={commit}
        onKeyDown={(e) => {
          if (e.nativeEvent.isComposing || e.keyCode === 229) return;
          if (e.key === "Enter") {
            e.preventDefault();
            e.stopPropagation();
            commit();
          } else if (e.key === "Escape") {
            e.preventDefault();
            e.stopPropagation();
            cancel();
          }
        }}
      />
    );
  }

  return (
    <span
      ref={trigger}
      tabIndex={0}
      role="button"
      aria-label={ariaLabel}
      onKeyDown={(event) => {
        if (event.key === "Enter" || event.key === "F2") {
          event.stopPropagation();
          event.preventDefault();
          setDraft(value);
          setEditing(true);
        }
      }}
      className={`ks-inline-editable ${className ?? ""}`}
      data-testid={testId}
      onDoubleClick={(e) => {
        e.stopPropagation();
        setDraft(value);
        setEditing(true);
      }}
    >
      {children}
    </span>
  );
}

export function NodeCoCreationActions({
  pageId,
  node,
  ctx,
}: {
  pageId: string;
  node: SheetNode;
  ctx: SheetInteractionContext;
}) {
  const { t } = useTranslation();
  if (node.tier === "root" || ctx.isPrintMode) return null;

  const isCritical = node.fsrsMetrics?.heatTier === "critical";
  const pinnedIds = node.pinnedMistakeIds ?? [];
  const hasPinned = pinnedIds.length > 0;
  const showPin = Boolean(ctx.onPinMistake && (isCritical || hasPinned || ctx.cramActive));

  if (!ctx.onOpenBranchExpand && !showPin) return null;

  const expandAction = ctx.onOpenBranchExpand ? (
    <Tooltip
      key="expand"
      label={t("knowledgeSheet.expandBranchAction", {
        defaultValue: "只扩写这一支",
      })}
    >
      <button
        type="button"
        className="ks-node-action-btn"
        data-testid={`ks-expand-trigger-${node.id}`}
        aria-label={t("knowledgeSheet.expandBranchAction", {
          defaultValue: "只扩写这一支",
        })}
        onClick={(e) => {
          e.stopPropagation();
          ctx.onOpenBranchExpand?.(pageId, node);
        }}
      >
        <GitBranchPlus size={11} aria-hidden="true" />
      </button>
    </Tooltip>
  ) : null;

  const pinAction = showPin ? (
    <Tooltip
      key="pin"
      label={
        hasPinned
          ? t("knowledgeSheet.unpinMistakeAction", { defaultValue: "取消钉入错题" })
          : t("knowledgeSheet.pinMistakeAction", { defaultValue: "钉入高危错题" })
      }
    >
      <button
        type="button"
        className={`ks-node-action-btn ${hasPinned ? "is-pinned" : ""}`}
        data-testid={`ks-pin-mistake-${node.id}`}
        aria-pressed={hasPinned}
        aria-label={
          hasPinned
            ? t("knowledgeSheet.unpinMistakeAction", { defaultValue: "取消钉入错题" })
            : t("knowledgeSheet.pinMistakeAction", { defaultValue: "钉入高危错题" })
        }
        onClick={(e) => {
          e.stopPropagation();
          const nextIds = hasPinned
            ? []
            : [node.microExample?.fromMistakeEntryId ?? 1];
          ctx.onPinMistake?.(node.id, nextIds);
        }}
      >
        <Pin size={11} aria-hidden="true" />
      </button>
    </Tooltip>
  ) : null;

  return (
    <span className={`ks-node-actions${hasPinned ? " has-pinned" : ""}`}>
      {hasPinned ? pinAction : null}
      {expandAction}
      {hasPinned ? null : pinAction}
    </span>
  );
}

export function NodeCustomNoteRow({
  nodeId,
  ctx,
}: {
  nodeId: string;
  ctx: SheetInteractionContext;
}) {
  const { t } = useTranslation();
  const [adding, setAdding] = useState(false);
  const [draft, setDraft] = useState("");
  const note = ctx.userOverrides?.nodes?.[nodeId]?.customNote ?? "";

  if (!note && !ctx.onInlineEdit) return null;

  if (adding) {
    const commit = () => {
      const trimmed = draft.trim();
      setAdding(false);
      ctx.onInlineEdit?.(nodeId, { customNote: trimmed || null });
    };
    return (
      <div className="ks-custom-note-row" data-min-zoom="L2">
        <StickyNote size={11} aria-hidden="true" />
        <input
          type="text"
          className="ks-inline-edit-input"
          data-testid={`ks-note-input-${nodeId}`}
          aria-label={t("knowledgeSheet.customNoteAria", {
            defaultValue: "编辑个人批注",
          })}
          value={draft}
          autoFocus
          onChange={(e) => setDraft(e.target.value)}
          onBlur={commit}
          onKeyDown={(e) => {
            if (e.nativeEvent.isComposing || e.keyCode === 229) return;
            if (e.key === "Enter") {
              e.preventDefault();
              commit();
            } else if (e.key === "Escape") {
              e.preventDefault();
              setAdding(false);
            }
          }}
        />
      </div>
    );
  }

  if (note) {
    return (
      <div
        className="ks-custom-note-row"
        data-min-zoom="L2"
        data-testid={`ks-custom-note-${nodeId}`}
      >
        <StickyNote size={11} aria-hidden="true" />
        <InlineEditableText
          value={note}
          editable={Boolean(ctx.onInlineEdit)}
          allowEmpty
          testId={`ks-edit-note-${nodeId}`}
          ariaLabel={t("knowledgeSheet.customNoteAria", {
            defaultValue: "双击编辑个人批注",
          })}
          onCommit={(nextVal) =>
            ctx.onInlineEdit?.(nodeId, { customNote: nextVal || null })
          }
        >
          <span>{note}</span>
        </InlineEditableText>
      </div>
    );
  }

  return (
    <button
      type="button"
      className="ks-add-note-btn"
      data-min-zoom="L3"
      data-testid={`ks-add-note-${nodeId}`}
      onClick={() => {
        setDraft("");
        setAdding(true);
      }}
    >
      <StickyNote size={10} aria-hidden="true" />
      <span>{t("knowledgeSheet.addCustomNote", { defaultValue: "批注" })}</span>
    </button>
  );
}

export function ProtectedAiSuggestionPill({
  nodeId,
  ctx,
}: {
  nodeId: string;
  ctx: SheetInteractionContext;
}) {
  const { t } = useTranslation();
  const suggestion = ctx.protectedSuggestions?.[nodeId];
  if (!suggestion) return null;

  const previewParts: string[] = [];
  if (suggestion.title) previewParts.push(suggestion.title);
  if (suggestion.redlineText) previewParts.push(suggestion.redlineText);
  if (suggestion.slots) {
    for (const vals of Object.values(suggestion.slots)) {
      if (Array.isArray(vals) && vals.length > 0) {
        previewParts.push(vals[0]);
        break;
      }
    }
  }
  const previewText = previewParts.join(" · ");
  if (!previewText) return null;

  return (
    <div
      className="ks-ai-suggestion-pill"
      data-testid={`ks-ai-suggestion-${nodeId}`}
      role="status"
    >
      <Sparkles size={11} aria-hidden="true" />
      <span className="ks-ai-suggestion-text">
        {t("knowledgeSheet.protectedAiSuggestion", {
          defaultValue: "AI 已生成新建议（已保留你的编辑）",
        })}
        {": "}
        <span className="ks-ai-suggestion-preview" data-testid={`ks-ai-suggestion-preview-${nodeId}`}>
          {previewText.length > 80 ? `${previewText.slice(0, 79)}…` : previewText}
        </span>
      </span>
      <button
        type="button"
        className="ks-mini-action"
        data-testid={`ks-adopt-ai-${nodeId}`}
        onClick={() => ctx.onAdoptAiSuggestion?.(nodeId)}
      >
        <Check size={10} aria-hidden="true" />
        <span>{t("knowledgeSheet.adoptAiBtn", { defaultValue: "采纳" })}</span>
      </button>
      <Tooltip
        label={t("knowledgeSheet.dismissAiTooltip", { defaultValue: "忽略" })}
      >
        <button
          type="button"
          className="ks-fig-icon-btn"
          aria-label={t("knowledgeSheet.dismissAiTooltip", { defaultValue: "忽略" })}
          onClick={() => ctx.onDismissAiSuggestion?.(nodeId)}
        >
          <X size={10} aria-hidden="true" />
        </button>
      </Tooltip>
    </div>
  );
}

export function CramCollapsedPill({
  nodeId,
  title,
  metrics,
  heatTier,
  isPrintMode,
  onExpand,
}: {
  nodeId: string;
  title: string;
  metrics?: FsrsHydratedMetrics;
  heatTier?: HeatTier;
  isPrintMode?: boolean;
  onExpand: (nodeId: string) => void;
}) {
  const { t } = useTranslation();
  return (
    <button
      type="button"
      className="ks-cram-collapsed-pill"
      data-cram-collapsed="true"
      data-node-id={nodeId}
      data-testid={`ks-cram-pill-${nodeId}`}
      onClick={() => onExpand(nodeId)}
    >
      {!isPrintMode && <ChevronRight size={12} aria-hidden="true" />}
      <span className="ks-cram-pill-title">
        <InlineMathFormula text={title} />
      </span>
      <FsrsHeatChip metrics={metrics} heatTier={heatTier} />
      <span className="ks-cram-pill-hint">
        {isPrintMode ? t("knowledgeSheet.masteredOnPaper") : (
          <>
            <span className="ks-screen-hint">{t("knowledgeSheet.cramExpandHint", { defaultValue: "已稳固 · 点击展开" })}</span>
            <span className="ks-paper-hint">{t("knowledgeSheet.masteredOnPaper")}</span>
          </>
        )}
      </span>
    </button>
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
              <InlineMathFormula text={footer.title} />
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
      <div className="ks-footer-header-title">
        <InlineMathFormula text={footer.title} />
      </div>
      {grid}
    </section>
  );
}

const DIAGNOSTIC_TITLE_SUFFIX_RE =
  /\s*[·•]\s*(?:缺少双向推导依据|缺少可比较字段|缺少完整双向关系)[，,、\s]*按分类树展示\s*$/u;

export function publicSheetTitle(text?: string): string {
  const raw = (text ?? "").trim();
  if (!raw) return "";
  const cleaned = raw.replace(DIAGNOSTIC_TITLE_SUFFIX_RE, "").trim();
  return cleaned || raw;
}

export function isRedundantRootTitle(rootTitle?: string, pageTitle?: string): boolean {
  const r = publicSheetTitle(rootTitle).replace(/[\s·•：:—–-]+/g, "");
  const p = publicSheetTitle(pageTitle).replace(/[\s·•：:—–-]+/g, "");
  if (!r || !p) return true;
  if (r === p || p.includes(r) || r.includes(p)) return true;
  // Subsequence/character-overlap guard for minor variants like "铁三角转化网" vs "铁三角价态转化路径网"
  const shorter = r.length <= p.length ? r : p;
  const longer = r.length <= p.length ? p : r;
  let hits = 0;
  for (const ch of shorter) {
    if (longer.includes(ch)) hits += 1;
  }
  return shorter.length >= 3 && hits / shorter.length >= 0.78;
}

const CHAPTER_PREFIX_ZH_RE =
  /^第[一二三四五六七八九十百\d]+[章单元节讲篇]\s*(?:[：:·•—–-]\s*)?/u;
const CHAPTER_PREFIX_EN_RE =
  /^(?:Chapter|Unit|Section|Part|Module|Ch\.?)\s+[IVX\d]+\s*(?:[：:·•—–-]\s*)?/i;

export function isLatinDominantText(text?: string): boolean {
  const clean = (text ?? "").trim();
  if (!clean) return false;
  return /[A-Za-z]/.test(clean) && !/[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]/.test(clean);
}

export function distillRootSpineTitle(rootTitle: string, pageTitle?: string): string {
  const cleanRoot = publicSheetTitle(rootTitle);
  const cleanPage = publicSheetTitle(pageTitle);
  if (!cleanRoot) return cleanPage;

  const isLatin = isLatinDominantText(cleanRoot);

  // Strip structural chapter/unit prefixes when substantive topic text follows
  const stripped = cleanRoot
    .replace(CHAPTER_PREFIX_ZH_RE, "")
    .replace(CHAPTER_PREFIX_EN_RE, "")
    .trim();
  const base = stripped.length >= 2 ? stripped : cleanRoot;

  if (isLatin) {
    if (base.length <= 36) return base;
    const colonIdx = base.search(/[：:]/);
    if (colonIdx >= 3 && colonIdx <= 34) {
      const stem = base.slice(0, colonIdx).trim();
      if (stem.length >= 3) return stem;
    }
    const dotParts = base.split(/\s*[·•—–]\s*/).map((s) => s.trim()).filter(Boolean);
    if (dotParts.length >= 2) {
      const candidate =
        dotParts[0].length >= 3 && dotParts[0].length <= 34
          ? dotParts[0]
          : dotParts[dotParts.length - 1];
      if (candidate.length >= 3 && candidate.length <= 34) return candidate;
    }
    // Truncate cleanly on a word boundary without trailing conjunctions/punctuation
    const clipped = base.slice(0, 34);
    const lastSpace = clipped.lastIndexOf(" ");
    const cleanCut = (lastSpace >= 12 ? clipped.slice(0, lastSpace) : clipped)
      .replace(/[\s&,:/;–—-]+$/, "")
      .trim();
    return `${cleanCut}…`;
  }

  // Already concise CJK (<= 11 chars): preserve verbatim
  if (base.length <= 11) return base;
  // When repeating a compound page title ("核心主题：展开细节..."), show the concise stem on the vertical spine
  const colonIdx = base.search(/[：:]/);
  if (colonIdx >= 2 && colonIdx <= 12) {
    const stem = base.slice(0, colonIdx).trim();
    if (stem.length >= 2) return stem;
  }
  const dotParts = base.split(/\s*[·•—–]\s*/).map((s) => s.trim()).filter(Boolean);
  if (dotParts.length >= 2) {
    const candidate =
      dotParts[dotParts.length - 1].length <= 10 && dotParts[dotParts.length - 1].length >= 2
        ? dotParts[dotParts.length - 1]
        : dotParts[0];
    if (candidate.length >= 2 && candidate.length <= 12) return candidate;
  }
  return base;
}

export function publicSubtitle(text?: string): string {
  return (text ?? "").replace(/\s*(?:->|→)\s*pg_[A-Za-z0-9_-]+\s*$/i, "").trim();
}
export function resolveOverviewJumpTarget(
  node: Pick<SheetNode, "id" | "subtitle">,
  knownPageIds?: ReadonlySet<string>,
): string | null {
  const sub = node.subtitle ?? "";
  const arrowMatch = /->\s*([A-Za-z0-9_-]+)\s*$/.exec(sub);
  if (arrowMatch?.[1]) {
    const candidate = arrowMatch[1];
    if (!knownPageIds || knownPageIds.has(candidate)) {
      return candidate;
    }
  }
  if (node.id.startsWith("ks_ov_jump_")) {
    const candidate = node.id.slice("ks_ov_jump_".length);
    if (candidate && (!knownPageIds || knownPageIds.has(candidate))) {
      return candidate;
    }
  }
  return null;
}

export function SympyVerifiedBadge({
  status,
  nodeId,
}: {
  status?: MicroExampleBlock["sympyVerified"];
  nodeId?: string;
}) {
  const { t } = useTranslation();
  if (status === "skipped") {
    return (
      <span className="ks-sympy-badge" data-sympy-status={status}>
        {t("knowledgeSheet.sympyPending", { defaultValue: "待核验" })}
      </span>
    );
  }
  if (status !== "verified" && status !== "flagged") return null;

  const isFlagged = status === "flagged";
  return (
    <span
      className={`ks-sympy-badge ${isFlagged ? "is-flagged" : "is-verified"}`}
      data-testid={nodeId ? `ks-sympy-badge-${nodeId}` : undefined}
      data-sympy-status={status}
    >
      {isFlagged ? (
        <ShieldAlert size={10} aria-hidden="true" />
      ) : (
        <ShieldCheck size={10} aria-hidden="true" />
      )}
      <span>
        {isFlagged
          ? t("knowledgeSheet.sympyFlagged", { defaultValue: "算式存疑" })
          : t("knowledgeSheet.sympyVerified", { defaultValue: "SymPy 验算通过" })}
      </span>
    </span>
  );
}

export function NodeMetaBadges({ node }: { node: SheetNode }) {
  const { t } = useTranslation();
  const tags = node.examTags ?? [];
  const hasUserNote = Boolean(
    node.sourceAnchors?.some((a) => a.groundingType === "user_note"),
  );
  const hasMistakeAnchor = Boolean(
    node.sourceAnchors?.some((a) => a.groundingType === "mistake_record") ||
      (node.pinnedMistakeIds?.length ?? 0) > 0,
  );
  const sympyStatus = node.microExample?.sympyVerified;
  const hasSympy = sympyStatus === "verified" || sympyStatus === "flagged";

  if (tags.length === 0 && !hasUserNote && !hasMistakeAnchor && !hasSympy) {
    return null;
  }

  const labelForTag = (tag: string): string => {
    switch (tag) {
      case "classroom_emphasis":
        return t("knowledgeSheet.examTagClassroom", { defaultValue: "课堂强调" });
      case "high_freq":
        return t("knowledgeSheet.examTagHighFreq", { defaultValue: "高频考点" });
      case "pitfall":
        return t("knowledgeSheet.examTagPitfall", { defaultValue: "易错陷阱" });
      case "critical_boundary":
        return t("knowledgeSheet.examTagBoundary", { defaultValue: "关键边界" });
      case "multi_process":
        return t("knowledgeSheet.examTagMultiProcess", { defaultValue: "多过程" });
      default:
        return tag;
    }
  };

  return (
    <div className="ks-node-meta-badges" data-min-zoom="L2">
      {tags.slice(0, 3).map((tag) => (
        <span key={tag} className={`ks-exam-tag tag-${tag}`}>
          {labelForTag(tag)}
        </span>
      ))}
      {hasUserNote ? (
        <span className="ks-role-pill is-notes">
          <BookOpen size={9} aria-hidden="true" />
          <span>{t("knowledgeSheet.roleNotesBadge", { defaultValue: "笔记锚点" })}</span>
        </span>
      ) : null}
      {hasMistakeAnchor ? (
        <span className="ks-role-pill is-mistakes">
          {t("knowledgeSheet.roleMistakesBadge", { defaultValue: "错题关联" })}
        </span>
      ) : null}
      {!node.microExample && hasSympy ? (
        <SympyVerifiedBadge status={sympyStatus} nodeId={node.id} />
      ) : null}
    </div>
  );
}

export function EdgeConditionCapsule({
  edge,
  ctx,
  fallbackLabel,
  tone = "neutral",
}: {
  edge: SheetEdge;
  ctx: SheetInteractionContext;
  fallbackLabel?: string;
  tone?: "yes" | "no" | "branch" | "neutral";
}) {
  const { t } = useTranslation();
  const label = edge.conditionLabel || fallbackLabel || "";
  if (!label && !edge.conditionLatex) return null;

  return (
    <span className={`ks-edge-capsule tone-${tone}`} data-edge-id={edge.id}>
      <ClozeTarget
        id={`edge_${edge.id}`}
        kind="redline"
        clozeMode={ctx.clozeMode}
        clozeable={edge.clozeable}
        revealedIds={ctx.revealedClozeIds}
        onToggle={ctx.onToggleCloze}
        hintText={t("knowledgeSheet.clozeHintEdgeCondition", {
          defaultValue: "点击回忆转换条件",
        })}
        printHintText={t("knowledgeSheet.clozePrintEdgeCondition", {
          defaultValue: "填空 · 条件",
        })}
      >
        <span className="ks-edge-capsule-inner">
          {label ? <InlineMathFormula text={label} /> : null}
          {edge.conditionLatex ? <PureTexFormula latex={edge.conditionLatex} /> : null}
        </span>
      </ClozeTarget>
    </span>
  );
}
