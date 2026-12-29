"use client";

import { useState, type ComponentPropsWithoutRef, type ReactNode } from "react";

type IconImageProps = Omit<
  ComponentPropsWithoutRef<"img">,
  "src" | "srcSet" | "alt" | "onError" | "children"
> & { src?: string | null; fallback: ReactNode };

/** Decorative artwork only. Keep the owning control and its accessible name intact. */
export function IconImage({ src, fallback, ...props }: IconImageProps) {
  const url = src?.trim();
  if (!url) return fallback;
  // Remount on a new URL so a late error cannot hide the replacement.
  return <ImageAttempt key={url} src={url} fallback={fallback} {...props} />;
}

function ImageAttempt({ src, fallback, ...props }: IconImageProps & { src: string }) {
  const [failed, setFailed] = useState(false);
  if (failed) return fallback;
  // eslint-disable-next-line @next/next/no-img-element
  return <img {...props} src={src} alt="" aria-hidden onError={() => setFailed(true)} />;
}
