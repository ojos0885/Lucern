"use client";

import { useId } from "react";

/**
 * Canonical inline vector emblem for Lucern (澄灯 · "Luminous Folio"):
 * - Warm alabaster squircle tile (`#FAF7F0`) with a thin obsidian circular ring,
 *   symmetrical open folio book in deep charcoal ink, and a warm-amber lantern
 *   diamond illuminating the spine cavity.
 * - Matches `public/brand/lucern-mark.svg`, Desktop `icon.ico`, and startup
 *   splash emblems 1:1 from 16px favicon to 512px splash.
 */
const LEFT_COVER_PATH =
  "M34.0 44.2 L37.3 44.2 L37.3 79.8 C47.6 81.1 56.9 85.6 62.8 95.4 C56.6 88.4 47.0 84.0 34.0 83.7 Z";
const RIGHT_COVER_PATH =
  "M94.0 44.2 L90.7 44.2 L90.7 79.8 C80.4 81.1 71.1 85.6 65.2 95.4 C71.4 88.4 81.0 84.0 94.0 83.7 Z";
const LEFT_PAGE_PATH =
  "M40.3 36.8 C50.5 38.0 59.8 43.2 62.6 51.4 C63.2 54.4 60.4 59.2 56.0 65.4 C60.4 71.6 63.0 76.6 62.8 82.0 L62.8 94.2 C58.6 85.2 50.2 79.8 40.3 77.7 Z";
const RIGHT_PAGE_PATH =
  "M87.7 36.8 C77.5 38.0 68.2 43.2 65.4 51.4 C64.8 54.4 67.6 59.2 72.0 65.4 C67.6 71.6 65.0 76.6 65.2 82.0 L65.2 94.2 C69.4 85.2 77.8 79.8 87.7 77.7 Z";

export function LucernLogoMark({
  size = 22,
  variant = "color",
  animated = false,
  className = "",
}: {
  size?: number;
  variant?: "color" | "mono";
  animated?: boolean;
  className?: string;
}) {
  const uid = useId().replace(/:/g, "");

  if (variant === "mono") {
    return (
      <svg
        width={size}
        height={size}
        viewBox="0 0 128 128"
        fill="none"
        aria-hidden="true"
        className={`shrink-0 select-none ${className}`}
      >
        <circle
          cx="64"
          cy="64"
          r="46"
          stroke="currentColor"
          strokeOpacity="0.82"
          strokeWidth="4.2"
        />
        <path d={LEFT_COVER_PATH} fill="currentColor" fillOpacity="0.72" />
        <path d={RIGHT_COVER_PATH} fill="currentColor" fillOpacity="0.72" />
        <path d={LEFT_PAGE_PATH} fill="currentColor" />
        <path d={RIGHT_PAGE_PATH} fill="currentColor" />
      </svg>
    );
  }

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 128 128"
      fill="none"
      aria-hidden="true"
      className={`dt-lucern-mark shrink-0 select-none ${className}`}
    >
      <defs>
        <linearGradient
          id={`luc-tile-${uid}`}
          x1="16"
          y1="6"
          x2="112"
          y2="122"
          gradientUnits="userSpaceOnUse"
        >
          <stop offset="0%" stopColor="#FFFDF9" />
          <stop offset="56%" stopColor="#FAF7F0" />
          <stop offset="100%" stopColor="#F2ECE0" />
        </linearGradient>
        <radialGradient
          id={`luc-aura-${uid}`}
          cx="64"
          cy="65"
          r="44"
          gradientUnits="userSpaceOnUse"
        >
          <stop offset="0%" stopColor="#F5BC6B" stopOpacity="0.56" />
          <stop offset="46%" stopColor="#F2BE74" stopOpacity="0.28" />
          <stop offset="78%" stopColor="#EBB467" stopOpacity="0.11" />
          <stop offset="100%" stopColor="#FAF7F0" stopOpacity="0" />
        </radialGradient>
        <radialGradient
          id={`luc-flame-${uid}`}
          cx="64"
          cy="65.5"
          r="18.5"
          gradientUnits="userSpaceOnUse"
        >
          <stop offset="0%" stopColor="#FFFDF5" stopOpacity="1" />
          <stop offset="42%" stopColor="#FCE0AE" stopOpacity="0.96" />
          <stop offset="80%" stopColor="#EAA64E" stopOpacity="0.56" />
          <stop offset="100%" stopColor="#E49E48" stopOpacity="0" />
        </radialGradient>
        <radialGradient
          id={`luc-ink-${uid}`}
          cx="64"
          cy="65.5"
          r="30"
          gradientUnits="userSpaceOnUse"
        >
          <stop offset="0%" stopColor="#7A5226" />
          <stop offset="30%" stopColor="#2D1E11" />
          <stop offset="60%" stopColor="#151311" />
          <stop offset="100%" stopColor="#0E0D0C" />
        </radialGradient>
      </defs>
      <rect
        x="4"
        y="4"
        width="120"
        height="120"
        rx="28"
        fill={`url(#luc-tile-${uid})`}
        stroke="#171512"
        strokeOpacity="0.09"
        strokeWidth="1.25"
      />
      <circle
        cx="64"
        cy="65"
        r="43"
        fill={`url(#luc-aura-${uid})`}
        className={animated ? "lucern-splash-aura" : undefined}
      />
      <circle
        cx="64"
        cy="64"
        r="43.8"
        stroke="#141210"
        strokeWidth={size <= 24 ? "3.2" : "2.2"}
        className={animated ? "lucern-splash-ring" : undefined}
      />
      <circle
        cx="64"
        cy="65.5"
        r="18.5"
        fill={`url(#luc-flame-${uid})`}
        className={animated ? "lucern-splash-flame" : undefined}
      />
      <g className={animated ? "lucern-splash-leaf-l" : undefined}>
        <path d={LEFT_COVER_PATH} fill="#141210" />
        <path d={LEFT_PAGE_PATH} fill={`url(#luc-ink-${uid})`} />
      </g>
      <g className={animated ? "lucern-splash-leaf-r" : undefined}>
        <path d={RIGHT_COVER_PATH} fill="#141210" />
        <path d={RIGHT_PAGE_PATH} fill={`url(#luc-ink-${uid})`} />
      </g>
    </svg>
  );
}
