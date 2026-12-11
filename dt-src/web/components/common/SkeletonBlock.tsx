"use client";

import { useReducedMotion } from "framer-motion";

/**
 * One grey block of a loading layout.
 *
 * The point of a skeleton is that the page does not jump when content lands:
 * the blocks are the real layout (same widths, same line heights), only the
 * text is missing. Reduced-motion users get the same blocks without the pulse,
 * because a pulsing placeholder is motion for its own sake.
 */
export function SkeletonBlock({
  className = "",
  rounded = "rounded-md",
}: {
  className?: string;
  rounded?: string;
}) {
  const reduced = useReducedMotion();
  return (
    <div
      aria-hidden="true"
      data-skeleton="true"
      className={`${rounded} bg-[color-mix(in_srgb,var(--dt-color-ink)_9%,transparent)] ${reduced ? "" : "animate-pulse"} ${className}`}
    />
  );
}

export default SkeletonBlock;
