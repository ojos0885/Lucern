"use client";

import { useState } from "react";
import Link from "next/link";
import { Eye, EyeOff, ExternalLink } from "lucide-react";
import { useTranslation } from "react-i18next";
import type { ImageOcclusionData } from "@/lib/r82-batch1-api";
import { scopedUrl } from "@/lib/workspace-scope";

export interface ImageOcclusionReviewCardProps {
  occlusion: ImageOcclusionData;
  revealed: boolean;
  onToggleReveal?: () => void;
}

export function extractImageOcclusion(
  options: Record<string, unknown> | null | undefined,
): ImageOcclusionData | null {
  if (!options || typeof options !== "object") return null;
  const rec = options as Record<string, unknown>;
  const raw = rec.__lucern_image_occlusion__ ?? rec.__tarn_image_occlusion__;
  if (!raw || typeof raw !== "object") return null;
  const data = raw as Partial<ImageOcclusionData>;
  if (typeof data.image_data_url !== "string" || !Array.isArray(data.boxes) || data.boxes.length === 0) {
    return null;
  }
  return data as ImageOcclusionData;
}

/**
 * Interactive Image Occlusion review card renderer inside PracticeSession (R82-B1).
 */
export function ImageOcclusionReviewCard({
  occlusion,
  revealed,
  onToggleReveal,
}: ImageOcclusionReviewCardProps) {
  const { t } = useTranslation();
  const [peekState, setPeekState] = useState<{
    occlusion: ImageOcclusionData;
    ids: Set<string>;
  }>(() => ({ occlusion, ids: new Set() }));

  const peekIds =
    peekState.occlusion === occlusion ? peekState.ids : new Set<string>();

  const toggleMask = (id: string) => {
    setPeekState((prev) => {
      const next = new Set(prev.occlusion === occlusion ? prev.ids : []);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return { occlusion, ids: next };
    });
  };

  const jumpHref =
    occlusion.material_id && occlusion.locator
      ? scopedUrl(
          `/learning/reading/${encodeURIComponent(occlusion.material_id)}?locator=${occlusion.locator}`,
        )
      : null;

  return (
    <div
      data-testid="image-occlusion-review-card"
      className="my-3 rounded-xl border border-[var(--border)] bg-[var(--background)] p-3"
    >
      <div className="mb-2 flex items-center justify-between gap-2 text-xs">
        <span className="inline-flex items-center gap-1.5 font-medium text-[var(--foreground)]">
          {revealed ? <Eye size={13} className="text-emerald-600" /> : <EyeOff size={13} className="text-amber-600" />}
          {revealed ? t("r82.occlusion.reviewRevealed") : t("r82.occlusion.reviewPrompt")}
        </span>
        <div className="flex items-center gap-2">
          {onToggleReveal && (
            <button
              type="button"
              onClick={onToggleReveal}
              className="rounded-md border border-[var(--border)] px-2 py-0.5 text-[11px] font-medium hover:bg-[var(--muted)]"
            >
              {revealed ? t("r82.occlusion.hideMasks") : t("r82.occlusion.revealMasks")}
            </button>
          )}
          {jumpHref && (
            <Link
              href={jumpHref}
              className="inline-flex items-center gap-1 text-[11px] font-medium text-[var(--primary)] hover:underline"
            >
              <span>p.{occlusion.locator}</span>
              <ExternalLink size={11} />
            </Link>
          )}
        </div>
      </div>

      <div className="relative overflow-hidden rounded-lg border border-[var(--border)] bg-[var(--card)]">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          src={occlusion.image_data_url}
          alt={t("r82.occlusion.modalTitle")}
          className="block w-full h-auto"
        />
        {occlusion.boxes.map((box, idx) => {
          const isTarget =
            occlusion.mode === "hide_all_guess_all" ||
            !occlusion.active_box_id ||
            box.id === occlusion.active_box_id;
          const isUncovered = revealed || peekIds.has(box.id);
          if (occlusion.mode === "hide_one_guess_one" && !isTarget) {
            return null;
          }
          return (
            <button
              key={box.id}
              type="button"
              data-testid={`occlusion-mask-${box.id}`}
              onClick={() => toggleMask(box.id)}
              style={{
                left: `${box.x0 * 100}%`,
                top: `${box.y0 * 100}%`,
                width: `${(box.x1 - box.x0) * 100}%`,
                height: `${(box.y1 - box.y0) * 100}%`,
              }}
              className={`absolute flex items-center justify-center rounded border-2 transition ${
                isUncovered
                  ? "border-emerald-500/80 bg-emerald-500/10"
                  : isTarget
                    ? "border-[var(--primary)] bg-[var(--primary)] text-[var(--primary-foreground)] shadow-sm"
                    : "border-amber-500 bg-amber-400/90 text-amber-950"
              }`}
              aria-label={isUncovered ? box.label : t("r82.occlusion.clickToPeek")}
            >
              {!isUncovered && (
                <span className="truncate px-1 text-[10px] font-bold">
                  {isTarget ? "?" : `#${idx + 1}`}
                </span>
              )}
            </button>
          );
        })}
      </div>
    </div>
  );
}
