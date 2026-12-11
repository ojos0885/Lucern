"use client";

import { useCallback, useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { Crop } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Dialog } from "@/shared/ui/Dialog";

interface CropBox {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface BoardRegionCropModalProps {
  open: boolean;
  imageDataUrl: string;
  onClose: () => void;
  onConfirm: (croppedDataUrl: string) => void;
}

const MIN_BOX_FRAC = 0.06;

/**
 * ADR-VID-200 V2-P2: Zero-dependency native Canvas blackboard ROI cropper inside `@/shared/ui/Dialog`.
 * Supports pointer drag (`touch-action: none`) and arrow-key nudging (`Shift` = larger step).
 */
export function BoardRegionCropModal({
  open,
  imageDataUrl,
  onClose,
  onConfirm,
}: BoardRegionCropModalProps) {
  const { t } = useTranslation();
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const imgRef = useRef<HTMLImageElement | null>(null);
  const [box, setBox] = useState<CropBox>({ x: 0.1, y: 0.12, w: 0.8, h: 0.72 });
  const [dragOrigin, setDragOrigin] = useState<{ x: number; y: number } | null>(null);
  const [imgReady, setImgReady] = useState(false);

  const paint = useCallback(
    (currentBox: CropBox) => {
      const canvas = canvasRef.current;
      const img = imgRef.current;
      if (!canvas || !img) return;
      const ctx = canvas.getContext("2d");
      if (!ctx) return;

      const cw = canvas.width;
      const ch = canvas.height;
      ctx.clearRect(0, 0, cw, ch);
      ctx.drawImage(img, 0, 0, cw, ch);

      // Dim outside ROI
      ctx.fillStyle = "rgba(15, 23, 42, 0.55)";
      ctx.fillRect(0, 0, cw, ch);

      const rx = Math.round(currentBox.x * cw);
      const ry = Math.round(currentBox.y * ch);
      const rw = Math.round(currentBox.w * cw);
      const rh = Math.round(currentBox.h * ch);

      ctx.save();
      ctx.beginPath();
      ctx.rect(rx, ry, rw, rh);
      ctx.clip();
      ctx.drawImage(img, 0, 0, cw, ch);
      ctx.restore();

      ctx.strokeStyle = "#38bdf8";
      ctx.lineWidth = 2;
      ctx.strokeRect(rx + 1, ry + 1, Math.max(2, rw - 2), Math.max(2, rh - 2));
    },
    [],
  );

  useEffect(() => {
    if (!open || !imageDataUrl) return;
    let alive = true;
    const img = new Image();
    img.crossOrigin = "anonymous";
    img.onload = () => {
      if (!alive) return;
      imgRef.current = img;
      const canvas = canvasRef.current;
      if (canvas) {
        const aspect = img.naturalHeight / Math.max(1, img.naturalWidth);
        canvas.width = 640;
        canvas.height = Math.max(180, Math.min(420, Math.round(640 * aspect)));
      }
      setImgReady(true);
      paint({ x: 0.1, y: 0.12, w: 0.8, h: 0.72 });
    };
    img.src = imageDataUrl;
    return () => {
      alive = false;
    };
  }, [imageDataUrl, open, paint]);

  useEffect(() => {
    if (imgReady) paint(box);
  }, [box, imgReady, paint]);

  const pointFromEvent = (e: PointerEvent<HTMLCanvasElement>) => {
    const canvas = canvasRef.current;
    if (!canvas) return { x: 0, y: 0 };
    const rect = canvas.getBoundingClientRect();
    return {
      x: Math.max(0, Math.min(1, (e.clientX - rect.left) / Math.max(1, rect.width))),
      y: Math.max(0, Math.min(1, (e.clientY - rect.top) / Math.max(1, rect.height))),
    };
  };

  const handlePointerDown = (e: PointerEvent<HTMLCanvasElement>) => {
    e.currentTarget.setPointerCapture(e.pointerId);
    const pt = pointFromEvent(e);
    setDragOrigin(pt);
    setBox({ x: pt.x, y: pt.y, w: MIN_BOX_FRAC, h: MIN_BOX_FRAC });
  };

  const handlePointerMove = (e: PointerEvent<HTMLCanvasElement>) => {
    if (!dragOrigin) return;
    const pt = pointFromEvent(e);
    const x0 = Math.min(dragOrigin.x, pt.x);
    const y0 = Math.min(dragOrigin.y, pt.y);
    const w = Math.max(MIN_BOX_FRAC, Math.min(1 - x0, Math.abs(pt.x - dragOrigin.x)));
    const h = Math.max(MIN_BOX_FRAC, Math.min(1 - y0, Math.abs(pt.y - dragOrigin.y)));
    setBox({ x: x0, y: y0, w, h });
  };

  const handlePointerUp = () => {
    setDragOrigin(null);
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLCanvasElement>) => {
    const step = e.shiftKey ? 0.05 : 0.015;
    if (e.key === "ArrowLeft") {
      e.preventDefault();
      setBox((b) => ({ ...b, x: Math.max(0, b.x - step) }));
    } else if (e.key === "ArrowRight") {
      e.preventDefault();
      setBox((b) => ({ ...b, x: Math.min(1 - b.w, b.x + step) }));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setBox((b) => ({ ...b, y: Math.max(0, b.y - step) }));
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      setBox((b) => ({ ...b, y: Math.min(1 - b.h, b.y + step) }));
    }
  };

  const handleConfirm = () => {
    const img = imgRef.current;
    if (!img) return;
    const sx = Math.round(box.x * img.naturalWidth);
    const sy = Math.round(box.y * img.naturalHeight);
    const sw = Math.max(24, Math.round(box.w * img.naturalWidth));
    const sh = Math.max(24, Math.round(box.h * img.naturalHeight));
    const out = document.createElement("canvas");
    out.width = Math.min(1280, sw);
    out.height = Math.max(24, Math.round((out.width / sw) * sh));
    const ctx = out.getContext("2d");
    if (!ctx) return;
    ctx.drawImage(img, sx, sy, sw, sh, 0, 0, out.width, out.height);
    onConfirm(out.toDataURL("image/jpeg", 0.86));
  };

  return (
    <Dialog
      open={open}
      onClose={onClose}
      size="lg"
      title={t("Crop blackboard region")}
      description={t("Drag to select the exact formula or diagram, or nudge with arrow keys.")}
      footer={
        <div className="flex items-center justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 py-1.5 text-xs font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
          >
            {t("Cancel")}
          </button>
          <button
            type="button"
            data-testid="board-crop-confirm-btn"
            disabled={!imgReady}
            onClick={handleConfirm}
            className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3.5 py-1.5 text-xs font-semibold text-[var(--primary-foreground)] hover:opacity-95 disabled:opacity-45"
          >
            <Crop className="size-3.5" aria-hidden="true" />
            <span>{t("Use cropped region")}</span>
          </button>
        </div>
      }
    >
      <div className="flex justify-center overflow-hidden rounded-xl border border-[var(--border)] bg-[var(--muted)] p-2">
        <canvas
          ref={canvasRef}
          tabIndex={0}
          aria-label={t("Blackboard crop canvas")}
          onPointerDown={handlePointerDown}
          onPointerMove={handlePointerMove}
          onPointerUp={handlePointerUp}
          onKeyDown={handleKeyDown}
          style={{ touchAction: "none" }}
          className="max-h-[420px] w-full cursor-crosshair rounded-lg object-contain focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
        />
      </div>
    </Dialog>
  );
}
