"use client";

import { Check } from "lucide-react";
import { useId } from "react";

import type { UiSettings } from "@/features/settings/store/SettingsStore";
import {
  THEME_PREVIEW_PALETTES,
  type ThemePreviewPalette,
} from "@/lib/design-palettes";
import type { RevealOrigin } from "@/lib/theme";

type Theme = UiSettings["theme"];
type Palette = ThemePreviewPalette;

const PALETTES: Record<Theme, Palette> = THEME_PREVIEW_PALETTES;

// Renders a miniature DeepTutor UI mockup in the given theme's palette —
// a left sidebar with one highlighted nav row, a content area with two
// text lines and an accent button. Pure SVG so it stays crisp at any
// device pixel ratio without leaking real interactive controls.
function PreviewShapes({ palette }: { palette: Palette }) {
  const { bg, fg, card, primary, muted, border } = palette;
  return (
    <>
      <rect width="160" height="96" rx="6" fill={bg} />
      <rect width="44" height="96" fill={palette.sidebar ?? muted} />
      <rect x="6" y="26" width="32" height="10" rx="3" fill={card} />
      {[15, 30, 44, 55, 66, 77].map((y, index) => (
        <rect key={y} x="9" y={y} width={index % 2 ? 20 : 27} height="2.7" rx="1.3"
          fill={palette.sidebarInk ?? fg} opacity={index === 1 ? 0.9 : 0.45} />
      ))}
      <rect x="54" y="14" width="96" height="68" rx="4" fill={card} stroke={border} strokeWidth="0.5" />
      <rect x="62" y="22" width="40" height="3.5" rx="1.5" fill={fg} />
      {[78, 64, 72].map((width, index) => (
        <rect key={width} x="62" y={34 + index * 8} width={width} height="2.5" rx="1.25" fill={fg} opacity="0.35" />
      ))}
      <rect x="62" y="64" width="22" height="9" rx="2.5" fill={primary} />
    </>
  );
}

function MiniPreview({ palette }: { palette: Palette }) {
  const clipId = useId();
  if (!palette.split) {
    return (
      <svg viewBox="0 0 160 96" className="block h-full w-full" aria-hidden>
        <PreviewShapes palette={palette} />
      </svg>
    );
  }
  // Light page on the left, dark page on the right, each with its own text.
  return (
    <svg viewBox="0 0 160 96" className="block h-full w-full" aria-hidden>
      <defs>
        <clipPath id={clipId + "-left"}>
          <rect x="0" y="0" width="80" height="96" />
        </clipPath>
        <clipPath id={clipId + "-right"}>
          <rect x="80" y="0" width="80" height="96" />
        </clipPath>
      </defs>
      <g clipPath={"url(#" + clipId + "-left)"}>
        <PreviewShapes palette={PALETTES.light} />
      </g>
      <g clipPath={"url(#" + clipId + "-right)"}>
        <PreviewShapes palette={PALETTES.dark} />
      </g>
    </svg>
  );
}

export function ThemePreviewCard({
  theme,
  label,
  selected,
  onSelect,
}: {
  theme: Theme;
  label: string;
  selected: boolean;
  onSelect: (theme: Theme, origin?: RevealOrigin) => void;
}) {
  const palette = PALETTES[theme];
  return (
    <button
      type="button"
      onClick={(event) => {
        const rect = event.currentTarget.getBoundingClientRect();
        const pointerHit = event.clientX > 0 || event.clientY > 0;
        onSelect(theme, {
          x: pointerHit ? event.clientX : Math.round(rect.left + rect.width / 2),
          y: pointerHit ? event.clientY : Math.round(rect.top + rect.height / 2),
        });
      }}
      aria-pressed={selected}
      data-liquid-control="tab"
      className={`group relative flex flex-col items-stretch gap-2 rounded-xl border p-1.5 text-left transition-[background-color,border-color,box-shadow] focus-visible:outline-transparent forced-colors:focus-visible:outline-[Highlight] focus-visible:ring-2 focus-visible:ring-[var(--ring)] ${
        selected
          ? "border-[var(--foreground)] bg-[var(--card)] shadow-sm"
          : "border-border/60 bg-transparent hover:border-[var(--border)] hover:bg-muted/25"
      }`}
    >
      <div
        className="relative overflow-hidden rounded-lg ring-1"
        style={{
          aspectRatio: "5 / 3",
          boxShadow: `inset 0 0 0 1px ${palette.border}`,
        }}
      >
        <MiniPreview palette={palette} />
        {selected && (
          <div className="absolute right-1.5 top-1.5 flex h-4 w-4 items-center justify-center rounded-full bg-[var(--foreground)] text-[var(--background)]">
            <Check className="h-2.5 w-2.5" strokeWidth={3} />
          </div>
        )}
      </div>
      <div className="flex items-center justify-between px-1 pb-0.5">
        <span
          className={`text-[12.5px] tracking-tight ${
            selected
              ? "font-medium text-[var(--foreground)]"
              : "text-[var(--muted-foreground)] group-hover:text-[var(--foreground)]"
          }`}
        >
          {label}
        </span>
        <div className="flex -space-x-1">
          {[palette.primary, palette.fg, palette.muted].map((c, i) => (
            <span
              key={i}
              className="h-2.5 w-2.5 rounded-full ring-1 ring-[var(--background)]"
              style={{ background: c }}
            />
          ))}
        </div>
      </div>
    </button>
  );
}
