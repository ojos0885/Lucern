"use client";

import { useCallback, useEffect, useRef, useState, type CSSProperties } from "react";
import Link from "next/link";
import { Eye, EyeOff, ExternalLink } from "lucide-react";
import { useTranslation } from "react-i18next";
import type { ImageOcclusionData } from "@/lib/r82-batch1-api";
import { isTopLayerOverlayActive } from "@/lib/practice-keyboard";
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

function isEditableKeyboardTarget(node: EventTarget | null): boolean {
  if (!node || typeof Element === "undefined" || !(node instanceof Element)) {
    return false;
  }
  const tag = node.tagName.toUpperCase();
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || tag === "MATH-FIELD") {
    return true;
  }
  if (node instanceof HTMLElement && node.isContentEditable) return true;
  const ce = node.getAttribute("contenteditable");
  if (ce !== null && ce.toLowerCase() !== "false") return true;
  const role = node.getAttribute("role");
  if (role === "textbox" || role === "combobox" || role === "searchbox") return true;
  return Boolean(
    node.closest(
      'input, textarea, select, math-field, [contenteditable]:not([contenteditable="false"]), [role="textbox"], [role="combobox"], [role="searchbox"]',
    ),
  );
}

function washiTapeStyle(variant: "target" | "context" | "uncovered"): CSSProperties {
  if (variant === "uncovered") {
    return {
      backgroundColor: "color-mix(in oklab, var(--success) 14%, transparent)",
      borderColor: "var(--success)",
    };
  }
  if (variant === "target") {
    // Warm paper polka-dot washi tape texture using pure CSS radial gradients & semantic tokens
    return {
      backgroundColor: "var(--accent)",
      backgroundImage:
        "radial-gradient(circle, color-mix(in oklab, var(--primary) 28%, transparent) 1.5px, transparent 2px), radial-gradient(circle, color-mix(in oklab, var(--primary) 22%, transparent) 1.5px, transparent 2px)",
      backgroundSize: "12px 12px",
      backgroundPosition: "0 0, 6px 6px",
      borderColor: "var(--primary)",
      color: "var(--accent-foreground)",
    };
  }
  return {
    backgroundColor: "var(--dt-bridge-ochre-wash)",
    backgroundImage:
      "radial-gradient(circle, color-mix(in oklab, var(--dt-bridge-ochre) 26%, transparent) 1.4px, transparent 2px), radial-gradient(circle, color-mix(in oklab, var(--dt-bridge-ochre) 20%, transparent) 1.4px, transparent 2px)",
    backgroundSize: "12px 12px",
    backgroundPosition: "0 0, 6px 6px",
    borderColor: "var(--dt-bridge-ochre)",
    color: "var(--foreground)",
  };
}

/**
 * Interactive Image Occlusion review card renderer inside PracticeSession (R82-B1 · v1.4.0 Boost #7C).
 *
 * Tactile upgrades:
 * - Warm paper polka-dot washi-tape occlusion masks with high-contrast label pills.
 * - Forgiving unified click hitbox (`min-w-7 min-h-7` + expanded pointer hit-slop).
 * - Global `Alt+T` hotkey toggles all masks cleanly while automatically yielding when
 *   any text input, textarea, select, or contenteditable field has focus.
 */
export function ImageOcclusionReviewCard({
  occlusion,
  revealed,
  onToggleReveal,
}: ImageOcclusionReviewCardProps) {
  const { t, i18n } = useTranslation();
  const isEn = (i18n?.resolvedLanguage ?? i18n?.language ?? "zh").toLowerCase().startsWith("en");
  const cardRef = useRef<HTMLDivElement | null>(null);

  const [peekState, setPeekState] = useState<{
    occlusion: ImageOcclusionData;
    baseRevealed: boolean;
    ids: Set<string>;
  }>(() => ({ occlusion, baseRevealed: revealed, ids: new Set() }));

  const [localRevealState, setLocalRevealState] = useState<{
    occlusion: ImageOcclusionData;
    baseRevealed: boolean;
    override: boolean | null;
  }>(() => ({ occlusion, baseRevealed: revealed, override: null }));

  const peekIds =
    peekState.occlusion === occlusion && peekState.baseRevealed === revealed
      ? peekState.ids
      : new Set<string>();
  const localRevealOverride =
    localRevealState.occlusion === occlusion && localRevealState.baseRevealed === revealed
      ? localRevealState.override
      : null;
  const effectiveRevealed =
    onToggleReveal !== undefined
      ? revealed
      : localRevealOverride !== null
        ? localRevealOverride
        : revealed;

  const toggleAllMasks = useCallback(() => {
    const nextRevealed = !effectiveRevealed;
    if (!nextRevealed) {
      setPeekState({ occlusion, baseRevealed: revealed, ids: new Set() });
    }
    if (onToggleReveal) {
      onToggleReveal();
      return;
    }
    setLocalRevealState({ occlusion, baseRevealed: revealed, override: nextRevealed });
  }, [effectiveRevealed, occlusion, onToggleReveal, revealed]);

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.isComposing || event.repeat) return;
      if (!event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
      if (event.getModifierState?.("AltGraph")) return;
      const isTKey = event.key.toLowerCase() === "t" || event.code === "KeyT";
      if (!isTKey) return;
      if (isTopLayerOverlayActive(event.target, cardRef.current)) return;
      if (
        isEditableKeyboardTarget(event.target) ||
        isEditableKeyboardTarget(document.activeElement)
      ) {
        return;
      }
      event.preventDefault();
      toggleAllMasks();
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [toggleAllMasks]);

  const toggleMask = (id: string) => {
    if (effectiveRevealed) return;
    setPeekState((prev) => {
      const next = new Set(
        prev.occlusion === occlusion && prev.baseRevealed === revealed ? prev.ids : [],
      );
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return { occlusion, baseRevealed: revealed, ids: next };
    });
  };

  const jumpHref =
    occlusion.material_id && occlusion.locator
      ? scopedUrl(
          `/learning/reading/${encodeURIComponent(occlusion.material_id)}?locator=${occlusion.locator}`,
        )
      : null;

  const shortcutHint = t("boost7c.occlusion.altTHint", {
    defaultValue: isEn ? "Alt+T" : "Alt+T",
  });

  return (
    <div
      ref={cardRef}
      data-testid="image-occlusion-review-card"
      data-occlusion-revealed={effectiveRevealed ? "true" : "false"}
      className="my-3 rounded-xl border border-border bg-background p-3"
    >
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-xs">
        <span className="inline-flex items-center gap-1.5 font-medium text-foreground">
          {effectiveRevealed ? (
            <Eye size={13} className="text-success" aria-hidden="true" />
          ) : (
            <EyeOff size={13} className="text-warning" aria-hidden="true" />
          )}
          {effectiveRevealed ? t("r82.occlusion.reviewRevealed") : t("r82.occlusion.reviewPrompt")}
        </span>
        <div className="flex items-center gap-2">
          <button
            type="button"
            data-testid="occlusion-toggle-all-btn"
            aria-pressed={effectiveRevealed}
            onClick={toggleAllMasks}
            className="inline-flex items-center gap-1.5 rounded-md border border-border bg-card px-2.5 py-1 text-xs font-medium text-foreground transition-colors duration-short hover:bg-muted motion-reduce:transition-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
          >
            <span>
              {effectiveRevealed ? t("r82.occlusion.hideMasks") : t("r82.occlusion.revealMasks")}
            </span>
            <kbd className="rounded border border-border bg-secondary px-1 py-0.5 font-mono text-xs text-muted-foreground">
              {shortcutHint}
            </kbd>
          </button>
          {jumpHref && (
            <Link
              href={jumpHref}
              className="inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline"
            >
              <span>{`p.${occlusion.locator}`}</span>
              <ExternalLink size={11} aria-hidden="true" />
            </Link>
          )}
        </div>
      </div>

      <div className="relative overflow-hidden rounded-lg border border-border bg-card">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          src={occlusion.image_data_url}
          alt={t("r82.occlusion.modalTitle")}
          className="block h-auto w-full"
        />
        {occlusion.boxes.map((box, idx) => {
          const isTarget =
            occlusion.mode === "hide_all_guess_all" ||
            !occlusion.active_box_id ||
            box.id === occlusion.active_box_id;
          const isUncovered = effectiveRevealed || peekIds.has(box.id);
          if (occlusion.mode === "hide_one_guess_one" && !isTarget) {
            return null;
          }
          const tapeVariant: "target" | "context" | "uncovered" = isUncovered
            ? "uncovered"
            : isTarget
              ? "target"
              : "context";
          return (
            <button
              key={box.id}
              type="button"
              data-testid={`occlusion-mask-${box.id}`}
              data-washi-tape={tapeVariant}
              data-uncovered={isUncovered ? "true" : "false"}
              aria-pressed={isUncovered}
              onClick={() => toggleMask(box.id)}
              style={{
                left: `${box.x0 * 100}%`,
                top: `${box.y0 * 100}%`,
                width: `${Math.max(0, box.x1 - box.x0) * 100}%`,
                height: `${Math.max(0, box.y1 - box.y0) * 100}%`,
                ...washiTapeStyle(tapeVariant),
              }}
              className={`absolute flex min-h-7 min-w-7 cursor-pointer items-center justify-center rounded-sm border-2 transition-[background-color,border-color,opacity] duration-short motion-reduce:transition-none before:absolute before:-inset-1.5 before:content-[''] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] ${
                isUncovered ? "border-solid" : "border-dashed opacity-95 hover:opacity-100"
              }`}
              aria-label={isUncovered ? box.label : t("r82.occlusion.clickToPeek")}
            >
              {!isUncovered && (
                <span className="truncate rounded-full border border-border bg-card px-1.5 py-0.5 text-xs font-bold leading-none text-foreground">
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
