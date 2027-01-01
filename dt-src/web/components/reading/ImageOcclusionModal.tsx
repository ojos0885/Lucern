"use client";

import { useEffect, useRef, useState } from "react";
import { EyeOff, Loader2, Sparkles, Trash2, Wand2, X } from "lucide-react";
import { SourceImage } from "@/shared/ui/SourceImage";
import { useTranslation } from "react-i18next";
import { notify } from "@/lib/notifications";
import {
  detectPdfAutoMaskBoxes,
  stageImageOcclusionCards,
  type OcclusionBox,
} from "@/lib/r82-batch1-api";
import type { NormalisedRect } from "@/lib/reading-api";

export interface ImageOcclusionModalProps {
  open: boolean;
  materialId: string;
  materialTitle?: string;
  locator: number;
  normRect: NormalisedRect;
  bbox: [number, number, number, number];
  imageDataUrl: string;
  /** B4-RT1: Skip PDF vector-box probe when masking a raster video slide keyframe. */
  skipPdfAutoDetect?: boolean;
  onClose: () => void;
  onCommitted?: (createdCount: number) => void;
}

/**
 * 3-Tier Hybrid Image Occlusion Editor Modal (R82-B1 · V5 Remediated).
 *
 * - Tier 1 (0 Token): Auto-detects vector PDF label boxes inside the snipped region.
 * - Tier 2 (0 Token): Smooth drag-to-draw masks & inline label editing for any raster/vector figure.
 * - Tier 3 (Opt-in VLM): Explicit button for raster PNG figures when user wants AI label detection.
 * Commits Hide-All-Guess-One atomic cards cleanly into Card Inbox (never bypasses inbox).
 */
export function ImageOcclusionModal({
  open,
  materialId,
  materialTitle = "",
  locator,
  normRect,
  bbox,
  imageDataUrl,
  skipPdfAutoDetect = false,
  onClose,
  onCommitted,
}: ImageOcclusionModalProps) {
  const { t, i18n } = useTranslation();
  const lang: "zh" | "en" = (i18n.language || "zh").toLowerCase().startsWith("zh") ? "zh" : "en";
  const stageRef = useRef<HTMLDivElement | null>(null);
  const [boxes, setBoxes] = useState<OcclusionBox[]>([]);
  const [tier, setTier] = useState<"vector_pdf" | "raster_fallback" | "vlm_assist">("vector_pdf");
  const [isRaster, setIsRaster] = useState(false);
  const [detecting, setDetecting] = useState(false);
  const [vlmBusy, setVlmBusy] = useState(false);
  const [saving, setSaving] = useState(false);
  const [mode, setMode] = useState<"hide_all_guess_one" | "hide_all_guess_all">("hide_all_guess_one");
  const [title, setTitle] = useState(materialTitle ? `${materialTitle} · p.${locator}` : `p.${locator}`);
  const [drawing, setDrawing] = useState<{
    startX: number;
    startY: number;
    curX: number;
    curY: number;
  } | null>(null);

  useEffect(() => {
    if (!open) return;
    setBoxes([]);
    if (skipPdfAutoDetect) {
      setDetecting(false);
      setTier("raster_fallback");
      setIsRaster(true);
      return;
    }
    let active = true;
    setDetecting(true);
    setIsRaster(false);
    void detectPdfAutoMaskBoxes(materialId, locator, { norm_rect: normRect, use_vlm: false, language: lang })
      .then((res) => {
        if (!active) return;
        setBoxes(Array.isArray(res.boxes) ? res.boxes : []);
        setTier(res.tier);
        setIsRaster(Boolean(res.is_raster_fallback));
      })
      .catch(() => {
        if (!active) return;
        setTier("raster_fallback");
        setIsRaster(true);
      })
      .finally(() => {
        if (active) setDetecting(false);
      });
    return () => {
      active = false;
    };
  }, [lang, locator, materialId, normRect, open, skipPdfAutoDetect]);

  if (!open) return null;

  const toLocalNorm = (clientX: number, clientY: number): [number, number] | null => {
    const el = stageRef.current;
    if (!el) return null;
    const rect = el.getBoundingClientRect();
    if (!rect.width || !rect.height) return null;
    const nx = Math.max(0, Math.min(1, (clientX - rect.left) / rect.width));
    const ny = Math.max(0, Math.min(1, (clientY - rect.top) / rect.height));
    return [nx, ny];
  };

  const handlePointerDown = (event: React.PointerEvent<HTMLDivElement>) => {
    if (event.button !== 0) return;
    if ((event.target as HTMLElement).closest("[data-mask-box-control]")) return;
    const pt = toLocalNorm(event.clientX, event.clientY);
    if (!pt) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    setDrawing({ startX: pt[0], startY: pt[1], curX: pt[0], curY: pt[1] });
  };

  const handlePointerMove = (event: React.PointerEvent<HTMLDivElement>) => {
    if (!drawing) return;
    const pt = toLocalNorm(event.clientX, event.clientY);
    if (!pt) return;
    setDrawing((prev) => (prev ? { ...prev, curX: pt[0], curY: pt[1] } : null));
  };

  const handlePointerUp = () => {
    if (!drawing) return;
    const x0 = Math.min(drawing.startX, drawing.curX);
    const y0 = Math.min(drawing.startY, drawing.curY);
    const x1 = Math.max(drawing.startX, drawing.curX);
    const y1 = Math.max(drawing.startY, drawing.curY);
    setDrawing(null);
    if (x1 - x0 < 0.02 || y1 - y0 < 0.02) return;
    setBoxes((prev) => [
      ...prev.slice(0, 23),
      {
        id: `manual_${Date.now()}_${prev.length + 1}`,
        x0: Number(x0.toFixed(4)),
        y0: Number(y0.toFixed(4)),
        x1: Number(x1.toFixed(4)),
        y1: Number(y1.toFixed(4)),
        label: t("r82.occlusion.defaultLabel", { index: prev.length + 1 }),
      },
    ]);
  };

  const handleRunVlmAssist = async () => {
    if (vlmBusy) return;
    setVlmBusy(true);
    try {
      const res = await detectPdfAutoMaskBoxes(materialId, locator, {
        norm_rect: normRect,
        use_vlm: true,
        language: lang,
      });
      if (res.boxes.length > 0) {
        setBoxes(res.boxes);
        setTier("vlm_assist");
        setIsRaster(false);
      } else {
        notify(t("r82.occlusion.vlmEmpty"), { tone: "info" });
      }
    } catch (err) {
      notify(err instanceof Error ? err.message : t("r82.occlusion.vlmFailed"), { tone: "error" });
    } finally {
      setVlmBusy(false);
    }
  };

  const handleCommit = async () => {
    if (saving || boxes.length === 0) return;
    setSaving(true);
    try {
      const res = await stageImageOcclusionCards({
        image_data_url: imageDataUrl,
        boxes,
        mode,
        title: title.trim() || materialTitle,
        material_id: materialId,
        material_title: materialTitle,
        locator,
        bbox,
        language: lang,
      });
      notify(t("r82.occlusion.stagedNotice", { count: res.created_count }), { tone: "success" });
      onCommitted?.(res.created_count);
      onClose();
    } catch (err) {
      notify(err instanceof Error ? err.message : String(err), { tone: "error" });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={t("r82.occlusion.modalTitle")}
      data-testid="image-occlusion-modal"
      data-snip-action-bar="true"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/55 p-4 backdrop-blur-[2px]"
    >
      <div className="flex max-h-[90vh] w-full max-w-4xl flex-col overflow-hidden rounded-2xl border border-[var(--border)] bg-[var(--card)] text-[var(--foreground)] shadow-2xl">
        <div className="flex items-center justify-between border-b border-[var(--border)] px-5 py-3.5">
          <div className="flex items-center gap-2.5">
            <span className="inline-flex h-8 w-8 items-center justify-center rounded-xl bg-[color-mix(in_srgb,var(--primary)_14%,transparent)] text-[var(--primary)]">
              <EyeOff size={16} aria-hidden="true" />
            </span>
            <div>
              <h2 className="text-sm font-semibold">{t("r82.occlusion.modalTitle")}</h2>
              <p className="text-[11px] text-[var(--muted-foreground)]">
                {t("r82.occlusion.modalSubtitle")}
              </p>
            </div>
          </div>
          <button
            type="button"
            aria-label={t("Close")}
            onClick={onClose}
            className="inline-flex h-7 w-7 items-center justify-center rounded-lg text-[var(--muted-foreground)] hover:bg-[var(--muted)]"
          >
            <X size={15} />
          </button>
        </div>

        <div className="grid flex-1 gap-4 overflow-y-auto p-5 md:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-[var(--muted)] px-2.5 py-1 text-[11px] font-medium">
                {detecting ? (
                  <>
                    <Loader2 size={12} className="animate-spin" />
                    {t("r82.occlusion.detectingVector")}
                  </>
                ) : tier === "vector_pdf" ? (
                  <>
                    <Wand2 size={12} className="text-[var(--primary)]" />
                    {t("r82.occlusion.vectorDetected", { count: boxes.length })}
                  </>
                ) : tier === "vlm_assist" ? (
                  <>
                    <Sparkles size={12} className="text-[var(--primary)]" />
                    {t("r82.occlusion.vlmDetected", { count: boxes.length })}
                  </>
                ) : (
                  <span>{t("r82.occlusion.rasterFallbackHint")}</span>
                )}
              </span>

              {isRaster && !detecting && (
                <button
                  type="button"
                  data-testid="occlusion-vlm-assist-btn"
                  disabled={vlmBusy}
                  onClick={() => void handleRunVlmAssist()}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-[11px] font-medium hover:bg-[var(--muted)] disabled:opacity-50"
                >
                  {vlmBusy ? <Loader2 size={12} className="animate-spin" /> : <Sparkles size={12} />}
                  {t("r82.occlusion.vlmAssistButton")}
                </button>
              )}
            </div>

            <div
              ref={stageRef}
              data-testid="occlusion-draw-stage"
              onPointerDown={handlePointerDown}
              onPointerMove={handlePointerMove}
              onPointerUp={handlePointerUp}
              className="relative select-none overflow-hidden rounded-xl border border-[var(--border)] bg-[var(--background)] cursor-crosshair"
            >
              <SourceImage src={imageDataUrl} alt={title} className="block w-full h-auto pointer-events-none" />

              {boxes.map((box, idx) => (
                <div
                  key={box.id}
                  data-mask-box-control="true"
                  style={{
                    left: `${box.x0 * 100}%`,
                    top: `${box.y0 * 100}%`,
                    width: `${(box.x1 - box.x0) * 100}%`,
                    height: `${(box.y1 - box.y0) * 100}%`,
                  }}
                  className="absolute flex items-center justify-center rounded border-2 border-warning bg-warning/75 text-[10px] font-bold text-warning-foreground shadow-sm"
                >
                  <span className="truncate px-1">#{idx + 1}</span>
                </div>
              ))}

              {drawing && (
                <div
                  style={{
                    left: `${Math.min(drawing.startX, drawing.curX) * 100}%`,
                    top: `${Math.min(drawing.startY, drawing.curY) * 100}%`,
                    width: `${Math.abs(drawing.curX - drawing.startX) * 100}%`,
                    height: `${Math.abs(drawing.curY - drawing.startY) * 100}%`,
                  }}
                  className="pointer-events-none absolute rounded border-2 border-dashed border-[var(--primary)] bg-[color-mix(in_srgb,var(--primary)_22%,transparent)]"
                />
              )}
            </div>
            <p className="text-[11px] text-[var(--muted-foreground)]">
              {t("r82.occlusion.drawTip")}
            </p>
          </div>

          <div className="flex flex-col gap-3">
            <div>
              <label className="mb-1 block text-[11px] font-medium text-[var(--muted-foreground)]">
                {t("r82.occlusion.cardTitleLabel")}
              </label>
              <input
                aria-label={t("r82.occlusion.cardTitleLabel")}
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                className="w-full rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 py-1.5 text-xs"
              />
            </div>

            <div className="flex gap-1.5 text-xs">
              <button
                type="button"
                onClick={() => setMode("hide_all_guess_one")}
                className={`flex-1 rounded-lg border px-2.5 py-1.5 font-medium transition ${
                  mode === "hide_all_guess_one"
                    ? "border-[var(--primary)] bg-[color-mix(in_srgb,var(--primary)_12%,transparent)] text-[var(--primary)]"
                    : "border-[var(--border)] text-[var(--muted-foreground)]"
                }`}
              >
                {t("r82.occlusion.modeGuessOne")}
              </button>
              <button
                type="button"
                onClick={() => setMode("hide_all_guess_all")}
                className={`flex-1 rounded-lg border px-2.5 py-1.5 font-medium transition ${
                  mode === "hide_all_guess_all"
                    ? "border-[var(--primary)] bg-[color-mix(in_srgb,var(--primary)_12%,transparent)] text-[var(--primary)]"
                    : "border-[var(--border)] text-[var(--muted-foreground)]"
                }`}
              >
                {t("r82.occlusion.modeGuessAll")}
              </button>
            </div>

            <div className="flex-1 space-y-1.5 overflow-y-auto rounded-xl border border-[var(--border)] bg-[var(--background)] p-2.5">
              <div className="flex items-center justify-between text-[11px] font-medium text-[var(--muted-foreground)]">
                <span>{t("r82.occlusion.maskListHeading", { count: boxes.length })}</span>
                {boxes.length > 0 && (
                  <button
                    type="button"
                    onClick={() => setBoxes([])}
                    className="text-[11px] text-destructive hover:underline"
                  >
                    {t("r82.occlusion.clearAll")}
                  </button>
                )}
              </div>
              {boxes.length === 0 ? (
                <p className="py-6 text-center text-[11px] text-[var(--muted-foreground)]">
                  {t("r82.occlusion.emptyMasks")}
                </p>
              ) : (
                boxes.map((box, idx) => (
                  <div key={box.id} className="flex items-center gap-1.5">
                    <span className="inline-flex h-5 w-6 shrink-0 items-center justify-center rounded bg-warning/25 text-[10px] font-bold text-warning-foreground">
                      #{idx + 1}
                    </span>
                    <input
                      aria-label={t("r82.occlusion.defaultLabel", { index: idx + 1 })}
                      type="text"
                      value={box.label}
                      onChange={(e) =>
                        setBoxes((prev) =>
                          prev.map((item) =>
                            item.id === box.id ? { ...item, label: e.target.value } : item,
                          ),
                        )
                      }
                      className="min-w-0 flex-1 rounded-md border border-[var(--border)] bg-[var(--card)] px-2 py-1 text-xs"
                    />
                    <button
                      type="button"
                      aria-label={t("Remove")}
                      onClick={() => setBoxes((prev) => prev.filter((item) => item.id !== box.id))}
                      className="inline-flex h-6 w-6 items-center justify-center rounded text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-destructive"
                    >
                      <Trash2 size={12} />
                    </button>
                  </div>
                ))
              )}
            </div>

            <div className="flex items-center justify-end gap-2 pt-1">
              <button
                type="button"
                onClick={onClose}
                className="rounded-lg border border-[var(--border)] px-3 py-1.5 text-xs font-medium hover:bg-[var(--muted)]"
              >
                {t("Cancel")}
              </button>
              <button
                type="button"
                data-testid="occlusion-stage-submit"
                disabled={saving || boxes.length === 0}
                onClick={() => void handleCommit()}
                className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3.5 py-1.5 text-xs font-semibold text-[var(--primary-foreground)] transition hover:opacity-90 disabled:opacity-50"
              >
                {saving && <Loader2 size={13} className="animate-spin" />}
                {t("r82.occlusion.stageToInbox", {
                  count: mode === "hide_all_guess_all" ? 1 : Math.min(boxes.length, 12),
                })}
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
