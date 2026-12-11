"use client";

import { useCallback, useId, useMemo, useRef, useState } from "react";
import { Download, Image as ImageIcon, Maximize2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import Modal from "@/components/common/Modal";
import { sanitizeSvg } from "@/lib/svg-sanitize";
import { InlineMathText } from "@/shared/ui/InlineMathText";

export interface DiagramSvgFrameProps {
  svg: string;
  title?: string;
  testId?: string;
  className?: string;
  /** When mounted inside an already framed collapsible section (e.g. Whiteboard persistent visual),
   * omit the duplicate outer card border and duplicate title bar. */
  embedded?: boolean;
}

const DARK_INK_VALUES = new Set([
  "#000",
  "#000000",
  "#111",
  "#111111",
  "#111827",
  "#18181b",
  "#1e1b18",
  "#1f2937",
  "#222",
  "#222222",
  "#333",
  "#333333",
  "black",
  "rgb(0,0,0)",
  "rgb(0, 0, 0)",
]);

const MUTED_INK_VALUES = new Set([
  "#555",
  "#555555",
  "#666",
  "#666666",
  "#6b7280",
  "#71717a",
  "#777",
  "#888",
  "#999",
  "gray",
  "grey",
]);

const WHITE_SURFACE_VALUES = new Set([
  "#fff",
  "#ffffff",
  "white",
  "rgb(255,255,255)",
  "rgb(255, 255, 255)",
]);

const LEGACY_ACCENT_VALUES = new Set([
  "#2563eb",
  "#3b82f6",
  "#1d4ed8",
  "#0284c7",
  "blue",
]);

function mapSemanticColor(rawValue: string): string {
  const normalized = rawValue.trim().toLowerCase();
  if (DARK_INK_VALUES.has(normalized)) return "var(--foreground)";
  if (MUTED_INK_VALUES.has(normalized)) return "var(--muted-foreground)";
  if (WHITE_SURFACE_VALUES.has(normalized)) return "var(--card)";
  if (LEGACY_ACCENT_VALUES.has(normalized)) return "var(--primary)";
  return rawValue;
}

function adaptSanitizedSvg(
  sanitizedMarkup: string,
  instancePrefix: string,
): { html: string; width: number; height: number } {
  if (!sanitizedMarkup || typeof DOMParser === "undefined") {
    return { html: sanitizedMarkup, width: 640, height: 360 };
  }
  const parser = new DOMParser();
  const doc = parser.parseFromString(sanitizedMarkup, "image/svg+xml");
  const svgEl = doc.documentElement;
  if (!svgEl || svgEl.localName !== "svg" || doc.querySelector("parsererror")) {
    return { html: sanitizedMarkup, width: 640, height: 360 };
  }

  // Isolate any remaining unprefixed ids deterministically under this instance.
  const ids = new Set<string>();
  svgEl.querySelectorAll("[id]").forEach((el) => {
    const id = el.getAttribute("id");
    if (id && !id.startsWith(instancePrefix)) {
      ids.add(id);
    }
  });

  const walk = (el: Element) => {
    const id = el.getAttribute("id");
    if (id && ids.has(id)) {
      el.setAttribute("id", `${instancePrefix}${id}`);
    }
    for (const attr of Array.from(el.attributes)) {
      const lname = attr.name.toLowerCase();
      let nextVal = attr.value;
      if (ids.size > 0) {
        nextVal = nextVal.replace(
          /url\(\s*(['"]?)#([^)'"\s]+)\1\s*\)/g,
          (match, quote: string, refId: string) =>
            ids.has(refId) ? `url(${quote}#${instancePrefix}${refId}${quote})` : match,
        );
        if (
          (lname === "href" || lname.endsWith(":href")) &&
          nextVal.startsWith("#") &&
          ids.has(nextVal.slice(1))
        ) {
          nextVal = `#${instancePrefix}${nextVal.slice(1)}`;
        }
      }
      if (lname === "fill" || lname === "stroke" || lname === "color") {
        nextVal = mapSemanticColor(nextVal);
      }
      if (nextVal !== attr.value) {
        el.setAttribute(attr.name, nextVal);
      }
    }
    Array.from(el.children).forEach(walk);
  };
  walk(svgEl);

  let vbWidth = 640;
  let vbHeight = 360;
  const viewBox = svgEl.getAttribute("viewBox");
  if (viewBox) {
    const parts = viewBox
      .trim()
      .split(/[\s,]+/)
      .map(Number);
    if (parts.length === 4 && parts[2] > 0 && parts[3] > 0) {
      vbWidth = parts[2];
      vbHeight = parts[3];
    }
  } else {
    const rawW = parseFloat(svgEl.getAttribute("width") || "");
    const rawH = parseFloat(svgEl.getAttribute("height") || "");
    if (Number.isFinite(rawW) && rawW > 0 && Number.isFinite(rawH) && rawH > 0) {
      vbWidth = rawW;
      vbHeight = rawH;
      svgEl.setAttribute("viewBox", `0 0 ${rawW} ${rawH}`);
    }
  }

  svgEl.removeAttribute("width");
  svgEl.removeAttribute("height");
  svgEl.setAttribute("preserveAspectRatio", "xMidYMid meet");
  if (!svgEl.getAttribute("fill")) {
    svgEl.setAttribute("fill", "none");
  }

  return { html: svgEl.outerHTML, width: vbWidth, height: vbHeight };
}

function resolveSvgCssVarsForExport(svgMarkup: string): string {
  if (typeof document === "undefined") return svgMarkup;
  const rootStyle = getComputedStyle(document.documentElement);
  const readVar = (name: string, fallback: string) =>
    rootStyle.getPropertyValue(name).trim() || fallback;

  const palette: Record<string, string> = {
    "--foreground": readVar("--foreground", "#1e1b18"),
    "--muted-foreground": readVar("--muted-foreground", "#6e665d"),
    "--foreground-secondary": readVar("--foreground-secondary", "#4c463f"),
    "--primary": readVar("--primary", "#a84b18"),
    "--card": readVar("--card", "#ffffff"),
    "--background": readVar("--background", "#f7f5f0"),
    "--border": readVar("--border", "#e3ddd1"),
    "--success": readVar("--success", "#1e6f43"),
    "--warning": readVar("--warning", "#9a5700"),
    "--destructive": readVar("--destructive", "#b83227"),
  };

  return svgMarkup.replace(/var\((--[\w-]+)\)/g, (match, name: string) => {
    return palette[name] ?? readVar(name, match);
  });
}

function slugifyFilename(title: string): string {
  const base = title
    .toLowerCase()
    .replace(/[^a-z0-9\u4e00-\u9fff]+/gi, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 48);
  return base || "diagram";
}

export function DiagramSvgFrame({
  svg,
  title,
  testId = "diagram-svg-frame",
  className = "",
  embedded = false,
}: DiagramSvgFrameProps) {
  const { t } = useTranslation();
  const reactId = useId();
  const instancePrefix = useMemo(
    () => `diag-${reactId.replace(/[^a-zA-Z0-9_-]/g, "")}-`,
    [reactId],
  );
  const [lightboxOpen, setLightboxOpen] = useState(false);
  const [exportingPng, setExportingPng] = useState(false);
  const frameRef = useRef<HTMLDivElement | null>(null);

  const sanitized = useMemo(() => {
    const clean = sanitizeSvg(svg);
    if (!clean) return null;
    return adaptSanitizedSvg(clean, instancePrefix);
  }, [svg, instancePrefix]);

  const handleExportSvg = useCallback(() => {
    if (!sanitized?.html) return;
    const resolved = resolveSvgCssVarsForExport(sanitized.html);
    const blob = new Blob([resolved], { type: "image/svg+xml;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `${slugifyFilename(title || "diagram")}.svg`;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }, [sanitized, title]);

  const handleExportPng = useCallback(async () => {
    if (!sanitized?.html || exportingPng) return;
    setExportingPng(true);
    try {
      const resolved = resolveSvgCssVarsForExport(sanitized.html);
      const exportWidth = Math.min(2048, Math.max(640, Math.round(sanitized.width * 2)));
      const exportHeight = Math.min(
        2048,
        Math.max(440, Math.round((sanitized.height / Math.max(1, sanitized.width)) * exportWidth)),
      );
      const parser = new DOMParser();
      const doc = parser.parseFromString(resolved, "image/svg+xml");
      const root = doc.documentElement;
      root.setAttribute("width", String(exportWidth));
      root.setAttribute("height", String(exportHeight));
      const serialized = root.outerHTML;
      const svgBlob = new Blob([serialized], {
        type: "image/svg+xml;charset=utf-8",
      });
      const svgUrl = URL.createObjectURL(svgBlob);
      try {
        const img = new window.Image();
        await new Promise<void>((resolve, reject) => {
          img.onload = () => resolve();
          img.onerror = () => reject(new Error("Failed to rasterize SVG"));
          img.src = svgUrl;
        });
        const canvas = document.createElement("canvas");
        canvas.width = exportWidth;
        canvas.height = exportHeight;
        const ctx = canvas.getContext("2d");
        if (!ctx) return;
        const bgColor =
          getComputedStyle(document.documentElement)
            .getPropertyValue("--card")
            .trim() || "#ffffff";
        ctx.fillStyle = bgColor;
        ctx.fillRect(0, 0, exportWidth, exportHeight);
        ctx.drawImage(img, 0, 0, exportWidth, exportHeight);
        const pngBlob = await new Promise<Blob | null>((resolve) =>
          canvas.toBlob(resolve, "image/png"),
        );
        if (!pngBlob) return;
        const pngUrl = URL.createObjectURL(pngBlob);
        const anchor = document.createElement("a");
        anchor.href = pngUrl;
        anchor.download = `${slugifyFilename(title || "diagram")}@2x.png`;
        document.body.appendChild(anchor);
        anchor.click();
        anchor.remove();
        window.setTimeout(() => URL.revokeObjectURL(pngUrl), 1000);
      } finally {
        URL.revokeObjectURL(svgUrl);
      }
    } catch {
      // Fall back quietly to SVG export if canvas rasterization is blocked.
      handleExportSvg();
    } finally {
      setExportingPng(false);
    }
  }, [exportingPng, handleExportSvg, sanitized, title]);

  if (!sanitized) return null;

  return (
    <>
      <div
        ref={frameRef}
        data-testid={testId}
        data-embedded={embedded ? "true" : undefined}
        className={
          embedded
            ? `flex flex-col ${className}`
            : `flex flex-col overflow-hidden rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--card)] ${className}`
        }
      >
        <div
          className={
            embedded
              ? "flex items-center justify-end gap-1 pb-1.5"
              : "flex items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--background)] px-3 py-1.5"
          }
        >
          {!embedded ? (
            <span className="min-w-0 flex-1 truncate text-[12px] font-medium text-[var(--muted-foreground)]">
              <InlineMathText
                text={title || t("b2b.practice.diagramTitle")}
                inlineDisplayMath
              />
            </span>
          ) : null}
          <div className="flex shrink-0 items-center gap-1">
            <button
              type="button"
              data-testid="diagram-export-svg-btn"
              onClick={handleExportSvg}
              aria-label={t("b2b.practice.diagramExportSvg")}
              className="inline-flex min-h-[28px] items-center gap-1 rounded-[var(--dt-radius-sm)] px-2 py-1 text-[12px] font-medium text-[var(--foreground-secondary)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[var(--ring)]"
            >
              <Download size={12} aria-hidden="true" />
              <span>{t("b2b.practice.diagramSvgShort")}</span>
            </button>
            <button
              type="button"
              data-testid="diagram-export-png-btn"
              disabled={exportingPng}
              onClick={() => void handleExportPng()}
              aria-label={t("b2b.practice.diagramExportPng")}
              className="inline-flex min-h-[28px] items-center gap-1 rounded-[var(--dt-radius-sm)] px-2 py-1 text-[12px] font-medium text-[var(--foreground-secondary)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[var(--ring)] disabled:opacity-50"
            >
              <ImageIcon size={12} aria-hidden="true" />
              <span>{t("b2b.practice.diagramPngShort")}</span>
            </button>
            <button
              type="button"
              data-testid="diagram-zoom-btn"
              onClick={() => setLightboxOpen(true)}
              aria-label={t("b2b.practice.diagramZoom")}
              className="inline-flex min-h-[28px] items-center gap-1 rounded-[var(--dt-radius-sm)] px-2 py-1 text-[12px] font-medium text-[var(--foreground-secondary)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[var(--ring)]"
            >
              <Maximize2 size={12} aria-hidden="true" />
              <span>{t("b2b.practice.diagramZoomShort")}</span>
            </button>
          </div>
        </div>
        <div
          role="button"
          tabIndex={0}
          aria-label={t("b2b.practice.diagramZoomHint")}
          onDoubleClick={() => setLightboxOpen(true)}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === " ") {
              e.preventDefault();
              setLightboxOpen(true);
            }
          }}
          className={`flex min-h-[200px] max-h-[420px] w-full cursor-zoom-in items-center justify-center overflow-auto text-[var(--foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-[var(--ring)] [&_svg]:max-h-[388px] [&_svg]:min-h-[180px] [&_svg]:w-auto [&_svg]:max-w-full ${
            embedded ? "p-1" : "p-3"
          }`}
          dangerouslySetInnerHTML={{ __html: sanitized.html }}
        />
      </div>

      <Modal
        isOpen={lightboxOpen}
        onClose={() => setLightboxOpen(false)}
        title={
          <InlineMathText
            text={title || t("b2b.practice.diagramTitle")}
            inlineDisplayMath
          />
        }
        width="xl"
        footer={
          <div className="flex flex-wrap items-center justify-end gap-2">
            <button
              type="button"
              onClick={handleExportSvg}
              className="inline-flex min-h-[36px] items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-3 py-1.5 text-[13px] font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)]"
            >
              <Download size={14} aria-hidden="true" />
              <span>{t("b2b.practice.diagramExportSvg")}</span>
            </button>
            <button
              type="button"
              disabled={exportingPng}
              onClick={() => void handleExportPng()}
              className="inline-flex min-h-[36px] items-center gap-1.5 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-3.5 py-1.5 text-[13px] font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:opacity-50"
            >
              <ImageIcon size={14} aria-hidden="true" />
              <span>{t("b2b.practice.diagramExportPng")}</span>
            </button>
          </div>
        }
      >
        <div
          data-testid="diagram-lightbox-body"
          className="flex min-h-[360px] w-full items-center justify-center bg-[var(--background)] p-6 text-[var(--foreground)] [&_svg]:max-h-[70vh] [&_svg]:w-full [&_svg]:max-w-full"
          dangerouslySetInnerHTML={{ __html: sanitized.html }}
        />
      </Modal>
    </>
  );
}
