"use client";

import { useOverlayFocus } from "@/shared/ui/useOverlayFocus";

import { useMemo, useState } from "react";
import { ArrowLeftRight, Camera, Check, Scissors, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Tooltip } from "@/shared/ui/Tooltip";
import { FigureCropRenderer } from "./Schematics";
import { buildFigureCropUrl } from "./transport/knowledge-sheet-client";
import {
  getFigureConfidenceTier,
  hasRealFigureCrop,
  type FigureCandidateAlternative,
  type FigureCropRef,
} from "./types";

export interface FigurePickerPopoverProps {
  materialId: string;
  nodeId: string;
  figureCrop?: FigureCropRef | null;
  defaultLocator?: number | null;
  onSelectFigure: (fig: FigureCropRef) => void;
  onOpenManualCrop: (locator: number) => void;
}

interface CandidateOption {
  key: string;
  locator: number;
  bboxNorm?: [number, number, number, number];
  assetId?: string;
  caption?: string;
  score?: number;
  url: string;
}

function collectCandidates(
  materialId: string,
  fig?: FigureCropRef | null,
): CandidateOption[] {
  if (!fig || fig.track === "inline_svg_schematic") return [];
  const list: CandidateOption[] = [];
  const seen = new Set<string>();

  const pushEntry = (
    item: {
      locator?: number;
      bboxNorm?: [number, number, number, number];
      assetId?: string;
      caption?: string;
      score?: number;
    },
  ) => {
    const url = buildFigureCropUrl(materialId, {
      ...item,
      materialId: fig.materialId || materialId,
      track: fig.track,
    } as FigureCropRef);
    if (!url) return;
    const boxKey = item.bboxNorm
      ? item.bboxNorm.map((v) => v.toFixed(3)).join(",")
      : item.assetId || "";
    const key = `${item.locator ?? 0}:${boxKey}`;
    if (seen.has(key)) return;
    seen.add(key);
    list.push({
      key,
      locator: item.locator ?? 1,
      bboxNorm: item.bboxNorm,
      assetId: item.assetId,
      caption: item.caption,
      score: item.score,
      url,
    });
  };

  if (hasRealFigureCrop(fig)) {
    pushEntry({
      locator: fig.locator,
      bboxNorm: fig.bboxNorm,
      assetId: fig.assetId,
      caption: fig.caption,
      score: fig.confidence,
    });
  }
  for (const alt of (fig.candidateAlternatives ?? []) as FigureCandidateAlternative[]) {
    pushEntry(alt);
  }
  return list;
}

export function FigurePickerPopover({
  materialId,
  nodeId,
  figureCrop,
  defaultLocator,
  onSelectFigure,
  onOpenManualCrop,
}: FigurePickerPopoverProps) {
  const { t } = useTranslation();
  const [stripOpen, setStripOpen] = useState(false);
  const { root: stripRef } = useOverlayFocus<HTMLDivElement>(stripOpen, () => setStripOpen(false));

  const tier = getFigureConfidenceTier(figureCrop);
  const candidates = useMemo(
    () => collectCandidates(materialId, figureCrop),
    [materialId, figureCrop],
  );
  const resolvedLocator =
    figureCrop?.locator && figureCrop.locator >= 1
      ? figureCrop.locator
      : typeof defaultLocator === "number" && defaultLocator >= 1
        ? defaultLocator
        : 1;
  const hasValidLocator =
    (typeof figureCrop?.locator === "number" && figureCrop.locator >= 1) ||
    (typeof defaultLocator === "number" && defaultLocator >= 1);

  const handleChooseCandidate = (cand: CandidateOption) => {
    const nextTrack =
      figureCrop?.track === "vlm"
        ? "vlm"
        : figureCrop?.track === "visual_asset" && cand.assetId
          ? "visual_asset"
          : "zero_vlm";
    onSelectFigure({
      track: nextTrack,
      materialId: figureCrop?.materialId || materialId,
      locator: cand.locator,
      ...(cand.bboxNorm ? { bboxNorm: cand.bboxNorm } : {}),
      ...(cand.assetId ? { assetId: cand.assetId } : {}),
      ...(cand.caption ? { caption: cand.caption } : {}),
      ...(figureCrop?.figureLabel ? { figureLabel: figureCrop.figureLabel } : {}),
      placement: figureCrop?.placement ?? "right_rail",
      confidence: Math.max(0.9, cand.score ?? 0.9),
      ...(figureCrop?.candidateAlternatives?.length
        ? { candidateAlternatives: figureCrop.candidateAlternatives }
        : {}),
    });
    setStripOpen(false);
  };

  if (tier === "high" && figureCrop) {
    return (
      <div
        className="ks-fig-picker-high"
        data-testid={`ks-fig-picker-${nodeId}`}
        data-fig-tier="high"
      >
        <div className="ks-fig-hover-actions">
          {candidates.length > 0 ? (
            <Tooltip
              label={t("knowledgeSheet.figureSwapTooltip", {
                defaultValue: "切换候选原书插图",
              })}
            >
              <button
                type="button"
                className="ks-fig-icon-btn"
                data-testid={`ks-fig-swap-btn-${nodeId}`}
                aria-label={t("knowledgeSheet.figureSwapTooltip", {
                  defaultValue: "切换候选原书插图",
                })}
                onClick={() => setStripOpen((prev) => !prev)}
              >
                <ArrowLeftRight size={12} aria-hidden="true" />
              </button>
            </Tooltip>
          ) : null}
          {materialId ? (
            <Tooltip
              label={t("knowledgeSheet.figureRecropTooltip", {
                defaultValue: "重新框选原书插图",
              })}
            >
              <button
                type="button"
                className="ks-fig-icon-btn"
                data-testid={`ks-fig-recrop-btn-${nodeId}`}
                aria-label={t("knowledgeSheet.figureRecropTooltip", {
                  defaultValue: "重新框选原书插图",
                })}
                onClick={() => onOpenManualCrop(resolvedLocator)}
              >
                <Scissors size={12} aria-hidden="true" />
              </button>
            </Tooltip>
          ) : null}
        </div>

        <FigureCropRenderer figureCrop={figureCrop} materialId={materialId} />

        {stripOpen && candidates.length > 0 ? (
          <div
            ref={stripRef}
            className="ks-fig-strip-popover"
            role="region"
            aria-label={t("knowledgeSheet.figureCandidatesRegionAria", {
              defaultValue: "原书插图候选列表",
            })}
            data-testid={`ks-fig-strip-${nodeId}`}
          >
            <div className="ks-fig-strip-head">
              <span>
                {t("knowledgeSheet.figureCandidatesHeading", {
                  count: candidates.length,
                  defaultValue: `${candidates.length} 张原书候选图`,
                })}
              </span>
              <Tooltip
                label={t("knowledgeSheet.closeLabel", { defaultValue: "关闭" })}
              >
                <button
                  type="button"
                  className="ks-fig-icon-btn"
                  aria-label={t("knowledgeSheet.closeLabel", { defaultValue: "关闭" })}
                  onClick={() => setStripOpen(false)}
                >
                  <X size={11} aria-hidden="true" />
                </button>
              </Tooltip>
            </div>
            <div className="ks-fig-strip-list">
              {candidates.map((cand) => (
                <button
                  key={cand.key}
                  type="button"
                  className="ks-fig-strip-item"
                  data-testid={`ks-fig-cand-${nodeId}`}
                  onClick={() => handleChooseCandidate(cand)}
                >
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img
                    src={cand.url}
                    alt={cand.caption || `p.${cand.locator}`}
                    className="ks-fig-strip-thumb"
                    loading="lazy"
                  />
                  <span className="ks-fig-strip-meta">{`p.${cand.locator}`}</span>
                </button>
              ))}
            </div>
          </div>
        ) : null}
      </div>
    );
  }

  if (tier === "medium" && candidates.length > 0) {
    return (
      <div
        className="ks-fig-picker-medium"
        data-testid={`ks-fig-picker-${nodeId}`}
        data-fig-tier="medium"
      >
        <button
          type="button"
          className="ks-fig-candidate-pill"
          data-testid={`ks-fig-candidates-btn-${nodeId}`}
          onClick={() => setStripOpen((prev) => !prev)}
        >
          <Camera size={12} aria-hidden="true" />
          <span>
            {t("knowledgeSheet.figureMediumPill", {
              count: candidates.length,
              defaultValue: `${candidates.length} 张原书候选图 · 1 秒贴边`,
            })}
          </span>
        </button>

        {stripOpen ? (
          <div
            ref={stripRef}
            className="ks-fig-strip-popover"
            role="region"
            aria-label={t("knowledgeSheet.figureCandidatesRegionAria", {
              defaultValue: "原书插图候选列表",
            })}
            data-testid={`ks-fig-strip-${nodeId}`}
          >
            <div className="ks-fig-strip-list">
              {candidates.map((cand) => (
                <button
                  key={cand.key}
                  type="button"
                  className="ks-fig-strip-item"
                  data-testid={`ks-fig-cand-${nodeId}`}
                  onClick={() => handleChooseCandidate(cand)}
                >
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img
                    src={cand.url}
                    alt={cand.caption || `p.${cand.locator}`}
                    className="ks-fig-strip-thumb"
                    loading="lazy"
                  />
                  <span className="ks-fig-strip-attach">
                    <Check size={10} aria-hidden="true" />
                    <span>{`p.${cand.locator}`}</span>
                  </span>
                </button>
              ))}
            </div>
            {hasValidLocator && materialId ? (
              <button
                type="button"
                className="ks-mini-action"
                onClick={() => onOpenManualCrop(resolvedLocator)}
              >
                <Scissors size={11} aria-hidden="true" />
                <span>
                  {t("knowledgeSheet.cropFromPage", {
                    page: resolvedLocator,
                    defaultValue: `从第 ${resolvedLocator} 页手动框选`,
                  })}
                </span>
              </button>
            ) : null}
          </div>
        ) : null}
      </div>
    );
  }

  if (hasValidLocator && materialId) {
    return (
      <div
        className="ks-fig-picker-empty"
        data-testid={`ks-fig-picker-${nodeId}`}
        data-fig-tier="none"
      >
        <Tooltip label={t("knowledgeSheet.manualReason")}>
          <button
            type="button"
            className="ks-fig-manual-btn"
            data-testid={`ks-fig-manual-btn-${nodeId}`}
            onClick={() => onOpenManualCrop(resolvedLocator)}
          >
            <Scissors size={12} aria-hidden="true" />
            <span>
              {t("knowledgeSheet.cropFromPage", {
                page: resolvedLocator,
                defaultValue: `从第 ${resolvedLocator} 页框选插图`,
              })}
            </span>
          </button>
        </Tooltip>
      </div>
    );
  }

  return null;
}
