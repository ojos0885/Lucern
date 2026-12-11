"use client";

import { useCallback, useRef, useState, type PointerEvent } from "react";
import { ChevronLeft, ChevronRight, Scissors } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Dialog } from "@/shared/ui/Dialog";
import { Tooltip } from "@/shared/ui/Tooltip";
import {
  buildFigureCropUrl,
  buildUnitPageRenderUrl,
} from "./transport/knowledge-sheet-client";
import type { FigureCropRef } from "./types";

export interface ManualCropModalProps {
  open: boolean;
  materialId: string;
  initialLocator: number;
  onConfirm: (fig: FigureCropRef) => void;
  onClose: () => void;
}

const MIN_BOX_SPAN = 0.04;

function clamp01(val: number): number {
  if (!Number.isFinite(val)) return 0;
  return Math.max(0, Math.min(1, val));
}

function normalizeBox(
  ax: number,
  ay: number,
  bx: number,
  by: number,
): [number, number, number, number] {
  const x0 = clamp01(Math.min(ax, bx));
  const y0 = clamp01(Math.min(ay, by));
  const x1 = clamp01(Math.max(ax, bx));
  const y1 = clamp01(Math.max(ay, by));
  return [
    Number(x0.toFixed(4)),
    Number(y0.toFixed(4)),
    Number(x1.toFixed(4)),
    Number(y1.toFixed(4)),
  ];
}

function isBoxValid(box: [number, number, number, number] | null): box is [number, number, number, number] {
  if (!box) return false;
  return box[2] - box[0] >= MIN_BOX_SPAN && box[3] - box[1] >= MIN_BOX_SPAN;
}

export function ManualCropModal({
  open,
  materialId,
  initialLocator,
  onConfirm,
  onClose,
}: ManualCropModalProps) {
  const { t } = useTranslation();
  const safeInitial = Math.max(1, Math.floor(initialLocator || 1));
  const [prevInitial, setPrevInitial] = useState(safeInitial);
  const [prevOpen, setPrevOpen] = useState(open);
  const [locator, setLocator] = useState(safeInitial);
  const [box, setBox] = useState<[number, number, number, number] | null>(null);
  const [tooSmallHint, setTooSmallHint] = useState(false);
  const [failedPreviewUrl, setFailedPreviewUrl] = useState<string | null>(null);

  if (open !== prevOpen || safeInitial !== prevInitial) {
    setPrevOpen(open);
    setPrevInitial(safeInitial);
    if (open) {
      setLocator(safeInitial);
      setBox(null);
      setTooSmallHint(false);
    }
  }

  const stageRef = useRef<HTMLDivElement>(null);
  const dragOriginRef = useRef<{ x: number; y: number } | null>(null);

  const pageUrl = buildUnitPageRenderUrl(materialId, locator, undefined, 150);
  const validBox = isBoxValid(box) ? box : null;
  const cropPreviewUrl = validBox
    ? buildFigureCropUrl(materialId, {
        track: "user_manual",
        materialId,
        locator,
        bboxNorm: validBox,
      })
    : "";

  const pointFromEvent = useCallback((e: PointerEvent<HTMLDivElement>) => {
    const rect = stageRef.current?.getBoundingClientRect();
    if (!rect || rect.width <= 0 || rect.height <= 0) {
      return { x: 0, y: 0 };
    }
    return {
      x: clamp01((e.clientX - rect.left) / rect.width),
      y: clamp01((e.clientY - rect.top) / rect.height),
    };
  }, []);

  const handlePointerDown = useCallback(
    (e: PointerEvent<HTMLDivElement>) => {
      if (e.button !== 0) return;
      e.preventDefault();
      const pt = pointFromEvent(e);
      dragOriginRef.current = pt;
      setTooSmallHint(false);
      setBox([pt.x, pt.y, pt.x, pt.y]);
      if (typeof e.currentTarget.setPointerCapture === "function") {
        try {
          e.currentTarget.setPointerCapture(e.pointerId);
        } catch {
          // ignore in synthetic test environments
        }
      }
    },
    [pointFromEvent],
  );

  const handlePointerMove = useCallback(
    (e: PointerEvent<HTMLDivElement>) => {
      const origin = dragOriginRef.current;
      if (!origin) return;
      const pt = pointFromEvent(e);
      setBox(normalizeBox(origin.x, origin.y, pt.x, pt.y));
    },
    [pointFromEvent],
  );

  const handlePointerUp = useCallback(
    (e: PointerEvent<HTMLDivElement>) => {
      const origin = dragOriginRef.current;
      if (!origin) return;
      dragOriginRef.current = null;
      const pt = pointFromEvent(e);
      const next = normalizeBox(origin.x, origin.y, pt.x, pt.y);
      if (!isBoxValid(next)) {
        setBox(null);
        setTooSmallHint(true);
      } else {
        setBox(next);
        setTooSmallHint(false);
      }
    },
    [pointFromEvent],
  );

  const handleConfirm = useCallback(() => {
    if (!validBox) return;
    onConfirm({
      track: "user_manual",
      materialId,
      locator,
      bboxNorm: validBox,
      placement: "right_rail",
      confidence: 1.0,
    });
  }, [validBox, onConfirm, materialId, locator]);

  const stepPage = useCallback((delta: number) => {
    setLocator((prev) => Math.max(1, prev + delta));
    setBox(null);
    setTooSmallHint(false);
  }, []);

  const title = t("knowledgeSheet.manualCropTitle", {
    defaultValue: "从原书页面框选插图",
  });
  const description = t("knowledgeSheet.manualCropDesc", {
    defaultValue: "在下方页面预览图上按住并拖拽框选插图区域，仅截取原书真实像素。",
  });

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={title}
      description={description}
      size="lg"
      closeLabel={t("knowledgeSheet.closeLabel", { defaultValue: "关闭" })}
      footer={
        <div className="ks-crop-modal-footer">
          <button
            type="button"
            className="ks-pill-btn"
            data-testid="ks-crop-cancel-btn"
            onClick={onClose}
          >
            {t("knowledgeSheet.cancel", { defaultValue: "取消" })}
          </button>
          <button
            type="button"
            className="ks-pill-btn is-print"
            data-testid="ks-crop-confirm-btn"
            disabled={!validBox}
            onClick={handleConfirm}
          >
            <Scissors size={13} aria-hidden="true" />
            <span>
              {t("knowledgeSheet.manualCropConfirm", { defaultValue: "确认贴图" })}
            </span>
          </button>
        </div>
      }
    >
      <div className="ks-crop-modal-body" data-testid="ks-manual-crop-modal">
        <div className="ks-crop-stepper">
          <Tooltip
            label={t("knowledgeSheet.prevPage", { defaultValue: "上一页" })}
          >
            <button
              type="button"
              className="ks-mini-action"
              data-testid="ks-crop-prev-page"
              disabled={locator <= 1}
              aria-label={t("knowledgeSheet.prevPage", { defaultValue: "上一页" })}
              onClick={() => stepPage(-1)}
            >
              <ChevronLeft size={13} aria-hidden="true" />
            </button>
          </Tooltip>
          <span className="ks-crop-page-label" data-testid="ks-crop-page-label">
            {t("knowledgeSheet.cropPageNumber", {
              page: locator,
              defaultValue: `第 ${locator} 页`,
            })}
          </span>
          <Tooltip
            label={t("knowledgeSheet.nextPage", { defaultValue: "下一页" })}
          >
            <button
              type="button"
              className="ks-mini-action"
              data-testid="ks-crop-next-page"
              aria-label={t("knowledgeSheet.nextPage", { defaultValue: "下一页" })}
              onClick={() => stepPage(1)}
            >
              <ChevronRight size={13} aria-hidden="true" />
            </button>
          </Tooltip>
          {tooSmallHint ? (
            <span className="ks-crop-hint is-warn" role="status">
              {t("knowledgeSheet.manualCropTooSmall", {
                defaultValue: "选区过小（需大于 4% 宽高），请重新拖拽框选。",
              })}
            </span>
          ) : null}
        </div>

        <div className="ks-crop-workspace">
          <div
            ref={stageRef}
            className="ks-crop-stage"
            data-testid="ks-crop-stage"
            onPointerDown={handlePointerDown}
            onPointerMove={handlePointerMove}
            onPointerUp={handlePointerUp}
          >
            {pageUrl && failedPreviewUrl !== pageUrl ? (
              /* eslint-disable-next-line @next/next/no-img-element */
              <img
                src={pageUrl}
                alt={t("knowledgeSheet.cropPageAlt", {
                  page: locator,
                  defaultValue: `第 ${locator} 页预览`,
                })}
                className="ks-crop-page-img"
                draggable={false}
                onError={() => setFailedPreviewUrl(pageUrl)}
              />
            ) : (
              <div className="ks-crop-page-fallback">
                {t("knowledgeSheet.cropPreviewUnavailable", {
                  defaultValue: "无法加载该页预览图",
                })}
              </div>
            )}
            {box ? (
              <div
                className="ks-crop-selection-box"
                data-testid="ks-crop-selection-box"
                style={{
                  left: `${box[0] * 100}%`,
                  top: `${box[1] * 100}%`,
                  width: `${(box[2] - box[0]) * 100}%`,
                  height: `${(box[3] - box[1]) * 100}%`,
                }}
              />
            ) : null}
          </div>

          <div className="ks-crop-preview-pane">
            <div className="ks-crop-preview-title">
              {t("knowledgeSheet.manualCropPreviewTitle", {
                defaultValue: "裁图预览",
              })}
            </div>
            {cropPreviewUrl && validBox ? (
              <div className="ks-crop-preview-box">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={cropPreviewUrl}
                  alt={t("knowledgeSheet.manualCropPreviewAlt", {
                    defaultValue: "裁切区域预览",
                  })}
                  className="ks-crop-preview-img"
                  data-testid="ks-crop-preview-img"
                />
                <div className="ks-crop-coords">
                  {`[${validBox.map((n) => n.toFixed(2)).join(", ")}]`}
                </div>
              </div>
            ) : (
              <div className="ks-crop-preview-empty">
                {t("knowledgeSheet.manualCropDragHint", {
                  defaultValue: "拖拽框选左侧页面区域以预览裁图",
                })}
              </div>
            )}
          </div>
        </div>
      </div>
    </Dialog>
  );
}
