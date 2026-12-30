"use client";

import Image from "next/image";
import type { ComponentProps } from "react";

type SourceImageProps = Omit<ComponentProps<"img">, "src" | "srcSet" | "alt" | "placeholder" | "onError"> & {
  src?: string | null;
  alt: string;
};

/**
 * Content images include authenticated API responses and short-lived blob/data
 * URLs. The browser must read the original resource. Use known dimensions for
 * thumbnails. For scans of unknown aspect ratio, CSS sizes both axes (auto
 * preserves intrinsic size) and zero attributes reserve no artificial ratio.
 * Use onErrorCapture for failures. Next reassigns img.src when attaching or
 * replacing onError, which can re-request protected images during streaming.
 */
export function SourceImage({
  src, alt, width, height, loading = "eager", decoding = "auto", style, ...props
}: SourceImageProps) {
  const url = src?.trim();
  if (!url) return null;
  return (
    <Image
      {...props}
      src={url}
      unoptimized
      alt={alt}
      width={Number(width) || 0}
      height={Number(height) || 0}
      loading={loading}
      decoding={decoding}
      style={{ color: "inherit", ...style }}
    />
  );
}
