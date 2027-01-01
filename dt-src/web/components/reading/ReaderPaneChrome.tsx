"use client";

import { controlName } from "@/shared/ui/control-name";
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode, type RefObject } from "react";
import { createPortal } from "react-dom";
import {
  Columns2,
  Eye,
  EyeOff,
  type FileText,
  Highlighter,
  Maximize2,
  Minimize2,
  Minus,
  Plus,
  Rows2,
  Square,
  SunMoon,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import Tooltip from "@/shared/ui/Tooltip";
import type { ReaderTheme } from "@/lib/reading-display-preferences";
import { MAX_PDF_ZOOM, MIN_PDF_ZOOM } from "@/lib/reading-zoom";

export type PdfSplitMode = "single" | "vertical" | "horizontal";

export function HeaderButton({
  icon: Icon,
  label,
  shortLabel,
  shortLabelClassName = "hidden lg:inline",
  onClick,
  active,
  spinning,
  disabled,
  menu = false,
  badgeDot = false,
  badgeTestId,
  buttonRef,
  testId,
  className = "",
}: {
  icon: typeof FileText;
  label: string;
  /** Optional restrained 2-char short text label (gracefully collapses to icon-only on narrow screens). */
  shortLabel?: string;
  shortLabelClassName?: string;
  onClick: () => void;
  active?: boolean;
  spinning?: boolean;
  disabled?: boolean;
  menu?: boolean;
  badgeDot?: boolean;
  badgeTestId?: string;
  buttonRef?: RefObject<HTMLButtonElement | null>;
  testId?: string;
  className?: string;
}) {
  return (
    <Tooltip label={label} suppressed={Boolean(menu && active)}>
      <button
        ref={buttonRef}
        data-testid={testId}
        data-liquid-control="icon"
        type="button"
        aria-label={label}
        aria-pressed={menu ? undefined : active}
        aria-haspopup={menu ? "menu" : undefined}
        aria-expanded={menu ? active : undefined}
        disabled={spinning || disabled}
        onClick={onClick}
        className={`relative h-7 shrink-0 items-center justify-center rounded-lg transition-colors disabled:cursor-default ${
          shortLabel ? "gap-1 px-1.5 lg:px-2" : "w-7"
        } ${
          className || "inline-flex"
        } ${
          active
            ? "bg-[color-mix(in_srgb,var(--primary)_12%,transparent)] text-[var(--primary)]"
            : "text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)] disabled:opacity-35 disabled:hover:bg-transparent"
        }`}
      >
        <Icon size={14} className={spinning ? "animate-spin motion-reduce:animate-none" : undefined} />
        {shortLabel ? (
          <span className={`${shortLabelClassName} whitespace-nowrap text-xs font-medium leading-none`}>
            {shortLabel}
          </span>
        ) : null}
        {badgeDot && (
          <span
            data-testid={badgeTestId}
            aria-hidden="true"
            className="pointer-events-none absolute right-1 top-1 size-1.5 rounded-full bg-[var(--warning)]"
          />
        )}
      </button>
    </Tooltip>
  );
}

export function MenuToolButton({
  icon: Icon,
  label,
  onClick,
  active,
  spinning,
  disabled,
  hint,
  className = "",
}: {
  icon: typeof FileText;
  label: string;
  onClick: () => void;
  active?: boolean;
  spinning?: boolean;
  disabled?: boolean;
  /** A second line saying what the setting currently does. */
  hint?: string;
  className?: string;
}) {
  return (
    <button
      type="button"
      role={active === undefined ? "menuitem" : "menuitemcheckbox"}
      data-liquid-control="menu-item"
      aria-label={hint ? `${label}. ${hint}` : label}
      aria-checked={active}
      disabled={spinning || disabled}
      onClick={onClick}
      className={`${className} flex w-full items-center gap-2 rounded-lg px-2.5 text-left text-[12px] transition disabled:cursor-default ${hint ? "py-1.5" : "h-9"} ${
        active
          ? "bg-[color-mix(in_srgb,var(--primary)_12%,transparent)] text-[var(--primary)]"
          : "text-[var(--foreground)] hover:bg-[var(--muted)] disabled:opacity-35 disabled:hover:bg-transparent"
      }`}
    >
      <Icon
        size={14}
        className={
          spinning
            ? "animate-spin text-[var(--muted-foreground)]"
            : "text-[var(--muted-foreground)]"
        }
      />
      <span className="min-w-0 flex-1">
        <span className="block truncate">{label}</span>
        {hint ? (
          <span className="block text-[10.5px] leading-snug opacity-75">
            {hint}
          </span>
        ) : null}
      </span>
    </button>
  );
}

export function ChromeToolButton({
  icon: Icon,
  label,
  shortLabel,
  onClick,
  active,
  disabled,
  spinning,
  ariaExpanded,
  ariaPressed,
  testId,
  className = "",
}: {
  icon: typeof FileText;
  label: string;
  shortLabel: string;
  onClick: () => void;
  active?: boolean;
  disabled?: boolean;
  spinning?: boolean;
  ariaExpanded?: boolean;
  ariaPressed?: boolean;
  testId?: string;
  className?: string;
}) {
  return (
    <Tooltip label={label}>
      <button
        type="button"
        data-liquid-control="icon"
        data-testid={testId}
        disabled={disabled}
        onClick={onClick}
        aria-label={controlName(shortLabel, label)}
        aria-expanded={ariaExpanded}
        aria-pressed={ariaPressed}
        className={`inline-flex h-7 shrink-0 items-center justify-center gap-1 rounded-md px-1.5 text-xs font-medium transition-colors hover:bg-[var(--muted)] disabled:cursor-not-allowed disabled:opacity-40 lg:px-2 pointer-coarse:min-h-11 ${
          active
            ? "bg-[color-mix(in_srgb,var(--primary)_10%,transparent)] text-[var(--primary)]"
            : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
        } ${className}`}
      >
        <Icon
          size={14}
          aria-hidden="true"
          className={spinning ? "animate-spin motion-reduce:animate-none" : "shrink-0"}
        />
        <span className="hidden whitespace-nowrap leading-none lg:inline">
          {shortLabel}
        </span>
      </button>
    </Tooltip>
  );
}

/** The title row: in the host's bar when it offers one, else atop the pane. */
export function ReaderHead({
  slot,
  children,
}: {
  slot?: HTMLElement | null;
  children: ReactNode;
}) {
  if (slot) return createPortal(children, slot);
  if (slot === null) return null;
  return (
    <header className="dt-reader-head flex h-11 shrink-0 items-center gap-1 px-3">
      {children}
    </header>
  );
}

export interface ReaderDisplayPopoverProps {
  zoomScale: number;
  onZoomIn: () => void;
  onZoomOut: () => void;
  onZoomReset: () => void;
  cropMargins: boolean;
  onToggleCropMargins: () => void;
  readerTheme: ReaderTheme;
  onSelectTheme: (theme: ReaderTheme) => void;
  splitMode: PdfSplitMode;
  onSelectSplitMode: (mode: PdfSplitMode) => void;
  activePaneLabel?: string | null;
  hideEmbeddedAnnotations: boolean;
  onToggleHideEmbeddedAnnotations: () => void;
  hoverPeekEnabled: boolean;
  onToggleHoverPeek: () => void;
  lockedHighlight: boolean;
  onToggleLockedHighlight: () => void;
}

/**
 * Zotero 7-style compact `Aa` display popover consolidating zoom, fit mode,
 * paper theme, split viewport mode, and reading display toggles into a single
 * clean top-bar trigger.
 */
export function ReaderDisplayPopover({
  zoomScale,
  onZoomIn,
  onZoomOut,
  onZoomReset,
  cropMargins,
  onToggleCropMargins,
  readerTheme,
  onSelectTheme,
  splitMode,
  onSelectSplitMode,
  activePaneLabel,
  hideEmbeddedAnnotations,
  onToggleHideEmbeddedAnnotations,
  hoverPeekEnabled,
  onToggleHoverPeek,
  lockedHighlight,
  onToggleLockedHighlight,
}: ReaderDisplayPopoverProps) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const panelRef = useRef<HTMLDivElement | null>(null);
  const [coords, setCoords] = useState<{ top: number; right: number } | null>(null);

  useLayoutEffect(() => {
    if (!open || !triggerRef.current) return;
    const updatePosition = () => {
      const rect = triggerRef.current?.getBoundingClientRect();
      if (!rect) return;
      const vw = window.innerWidth || 1280;
      const vh = window.innerHeight || 800;
      const estimatedHeight = 310;
      const fitsBelow = rect.bottom + 8 + estimatedHeight <= vh;
      const top = fitsBelow
        ? Math.round(rect.bottom + 6)
        : Math.max(8, Math.round(rect.top - estimatedHeight - 6));
      const right = Math.max(8, Math.round(vw - rect.right));
      setCoords({ top, right });
    };
    updatePosition();
    window.addEventListener("resize", updatePosition);
    window.addEventListener("scroll", updatePosition, true);
    return () => {
      window.removeEventListener("resize", updatePosition);
      window.removeEventListener("scroll", updatePosition, true);
    };
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      event.preventDefault();
      event.stopPropagation();
      setOpen(false);
      triggerRef.current?.focus();
    };
    const onPointerDown = (event: PointerEvent) => {
      const target = event.target as Node;
      if (
        !panelRef.current?.contains(target) &&
        !triggerRef.current?.contains(target)
      ) {
        setOpen(false);
      }
    };
    document.addEventListener("keydown", onKeyDown);
    document.addEventListener("pointerdown", onPointerDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      document.removeEventListener("pointerdown", onPointerDown);
    };
  }, [open]);

  const zoomPercent = Math.round(zoomScale * 100);
  const popoverNode =
    open && typeof document !== "undefined"
      ? createPortal(
          <div
            ref={panelRef}
            data-testid="reader-display-popover"
            data-anchored="true"
            role="dialog"
            aria-label={t("reader.displayPopoverTitle")}
            style={
              coords
                ? { top: `${coords.top}px`, right: `${coords.right}px` }
                : { top: "48px", right: "12px" }
            }
            className="dt-aa-popover fixed z-modal w-72 rounded-xl border border-[var(--border)] bg-[var(--card)] p-3 text-xs text-[var(--foreground)] shadow-xl"
          >
            <div className="mb-2 flex items-center justify-between">
              <span className="text-xs font-semibold text-[var(--foreground)]">
                {t("reader.displayPopoverTitle")}
              </span>
              {activePaneLabel ? (
                <span
                  data-testid="reader-display-active-pane"
                  className="rounded-md bg-[color-mix(in_srgb,var(--primary)_12%,transparent)] px-1.5 py-0.5 text-xs font-semibold text-[var(--primary)]"
                >
                  {activePaneLabel}
                </span>
              ) : null}
            </div>

            {/* Zoom */}
            <div className="mb-2.5 flex items-center justify-between gap-2">
              <span className="text-xs text-[var(--muted-foreground)]">
                {t("reader.displayZoom")}
              </span>
              <div className="inline-flex items-center gap-0.5 rounded-lg border border-[var(--border)] bg-[var(--background)] p-0.5">
                <button
                  type="button"
                  data-testid="pdf-zoom-out"
                  aria-label={t("Zoom out")}
                  disabled={zoomScale <= MIN_PDF_ZOOM}
                  onClick={onZoomOut}
                  className="inline-flex h-6 w-6 items-center justify-center rounded-md text-[var(--muted-foreground)] transition hover:bg-[var(--muted)] hover:text-[var(--foreground)] disabled:opacity-35"
                >
                  <Minus size={12} aria-hidden="true" />
                </button>
                <button
                  type="button"
                  data-testid="pdf-zoom-reset"
                  aria-label={t("Reset zoom to 100%")}
                  onClick={onZoomReset}
                  className="h-6 min-w-[44px] rounded-md px-1.5 text-xs font-semibold tabular-nums text-[var(--foreground)] transition hover:bg-[var(--muted)]"
                >
                  {zoomPercent}%
                </button>
                <button
                  type="button"
                  data-testid="pdf-zoom-in"
                  aria-label={t("Zoom in")}
                  disabled={zoomScale >= MAX_PDF_ZOOM}
                  onClick={onZoomIn}
                  className="inline-flex h-6 w-6 items-center justify-center rounded-md text-[var(--muted-foreground)] transition hover:bg-[var(--muted)] hover:text-[var(--foreground)] disabled:opacity-35"
                >
                  <Plus size={12} aria-hidden="true" />
                </button>
              </div>
            </div>

            {/* Fit mode */}
            <div className="mb-2.5 grid grid-cols-2 gap-1 rounded-lg border border-[var(--border)] bg-[var(--background)] p-0.5">
              <button
                type="button"
                data-testid="reader-fit-page"
                aria-pressed={!cropMargins}
                onClick={() => {
                  if (cropMargins) onToggleCropMargins();
                }}
                className={`inline-flex h-7 items-center justify-center gap-1 rounded-md text-xs font-medium transition ${
                  !cropMargins
                    ? "bg-[color-mix(in_srgb,var(--primary)_14%,transparent)] text-[var(--primary)]"
                    : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                }`}
              >
                <Maximize2 size={11} aria-hidden="true" />
                <span>{t("Fit page")}</span>
              </button>
              <button
                type="button"
                data-testid="reader-fit-text"
                aria-pressed={cropMargins}
                onClick={() => {
                  if (!cropMargins) onToggleCropMargins();
                }}
                className={`inline-flex h-7 items-center justify-center gap-1 rounded-md text-xs font-medium transition ${
                  cropMargins
                    ? "bg-[color-mix(in_srgb,var(--primary)_14%,transparent)] text-[var(--primary)]"
                    : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                }`}
              >
                <Minimize2 size={11} aria-hidden="true" />
                <span>{t("Fit text")}</span>
              </button>
            </div>

            {/* Paper Theme */}
            <div className="mb-2.5">
              <div className="mb-1 flex items-center gap-1 text-xs text-[var(--muted-foreground)]">
                <SunMoon size={11} aria-hidden="true" />
                <span>{t("reader.displayTheme")}</span>
              </div>
              <div className="grid grid-cols-3 gap-1 rounded-lg border border-[var(--border)] bg-[var(--background)] p-0.5">
                {(
                  [
                    ["auto", t("reader.themeAuto")],
                    ["sepia", t("reader.themeSepia")],
                    ["night", t("reader.themeNight")],
                  ] as const
                ).map(([themeId, label]) => (
                  <button
                    key={themeId}
                    type="button"
                    data-testid={`reader-theme-${themeId}`}
                    aria-pressed={readerTheme === themeId}
                    onClick={() => onSelectTheme(themeId)}
                    className={`h-7 rounded-md text-xs font-medium transition ${
                      readerTheme === themeId
                        ? "bg-[color-mix(in_srgb,var(--primary)_14%,transparent)] text-[var(--primary)]"
                        : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>

            {/* Zotero 7 Split Viewport */}
            <div className="mb-2.5">
              <div className="mb-1 text-xs text-[var(--muted-foreground)]">
                {t("reader.splitViewportTitle")}
              </div>
              <div className="grid grid-cols-3 gap-1 rounded-lg border border-[var(--border)] bg-[var(--background)] p-0.5">
                {(
                  [
                    ["single", Square, t("reader.splitSingle")],
                    ["vertical", Columns2, t("reader.splitVertical")],
                    ["horizontal", Rows2, t("reader.splitHorizontal")],
                  ] as const
                ).map(([modeId, Icon, label]) => (
                  <button
                    key={modeId}
                    type="button"
                    data-testid={`reader-split-${modeId}`}
                    aria-pressed={splitMode === modeId}
                    onClick={() => {
                      onSelectSplitMode(modeId);
                      setOpen(false);
                    }}
                    className={`inline-flex h-7 items-center justify-center gap-1 rounded-md text-xs font-medium transition ${
                      splitMode === modeId
                        ? "bg-[color-mix(in_srgb,var(--primary)_14%,transparent)] text-[var(--primary)]"
                        : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                    }`}
                  >
                    <Icon size={11} aria-hidden="true" />
                    <span>{label}</span>
                  </button>
                ))}
              </div>
            </div>

            {/* Quick display toggles */}
            <div className="space-y-1 border-t border-[var(--border)] pt-2">
              <button
                type="button"
                data-testid="reader-display-toggle-embedded-ann"
                aria-pressed={hideEmbeddedAnnotations}
                onClick={onToggleHideEmbeddedAnnotations}
                className="flex h-7 w-full items-center justify-between rounded-md px-2 text-xs text-[var(--foreground)] transition hover:bg-[var(--muted)]"
              >
                <span className="inline-flex items-center gap-1.5">
                  {hideEmbeddedAnnotations ? <EyeOff size={12} /> : <Eye size={12} />}
                  <span>
                    {hideEmbeddedAnnotations
                      ? t("reader.showEmbeddedAnnotations")
                      : t("reader.hideEmbeddedAnnotations")}
                  </span>
                </span>
                <span className="text-xs text-[var(--muted-foreground)]">
                  {hideEmbeddedAnnotations ? t("reader.stateOn") : t("reader.stateOff")}
                </span>
              </button>
              <button
                type="button"
                data-testid="reader-display-toggle-hover-peek"
                aria-pressed={hoverPeekEnabled}
                onClick={onToggleHoverPeek}
                className="flex h-7 w-full items-center justify-between rounded-md px-2 text-xs text-[var(--foreground)] transition hover:bg-[var(--muted)]"
              >
                <span className="inline-flex items-center gap-1.5">
                  {hoverPeekEnabled ? <Eye size={12} /> : <EyeOff size={12} />}
                  <span>{t("wp07.reader.hoverPeek")}</span>
                </span>
                <span className="text-xs text-[var(--muted-foreground)]">
                  {hoverPeekEnabled ? t("reader.stateOn") : t("reader.stateOff")}
                </span>
              </button>
              <button
                type="button"
                data-testid="reader-display-toggle-locked-highlight"
                aria-pressed={lockedHighlight}
                onClick={onToggleLockedHighlight}
                className="flex h-7 w-full items-center justify-between rounded-md px-2 text-xs text-[var(--foreground)] transition hover:bg-[var(--muted)]"
              >
                <span className="inline-flex items-center gap-1.5">
                  <Highlighter size={12} />
                  <span>{t("reader.lockedHighlightToggle")}</span>
                </span>
                <span className="text-xs text-[var(--muted-foreground)]">
                  {lockedHighlight ? t("reader.stateOn") : t("reader.stateOff")}
                </span>
              </button>
            </div>
          </div>,
          document.body,
        )
      : null;

  return (
    <>
      <Tooltip label={t("reader.displayPopoverTitle")} suppressed={open}>
        <button
          ref={triggerRef}
          type="button"
          data-testid="reader-display-popover-trigger"
          data-liquid-control="icon"
          aria-label={controlName(
            `${t("reader.displayTriggerGlyph")} ${zoomPercent}%`,
            t("reader.displayPopoverTitle"),
          )}
          aria-expanded={open}
          onClick={() => setOpen((prev) => !prev)}
          className={`inline-flex h-7 shrink-0 items-center gap-1 rounded-lg border px-2 text-xs font-medium tabular-nums transition-colors ${
            open || splitMode !== "single" || readerTheme !== "auto"
              ? "border-[color-mix(in_srgb,var(--primary)_40%,var(--border))] bg-[color-mix(in_srgb,var(--primary)_10%,transparent)] text-[var(--primary)]"
              : "border-[var(--border)] text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
          }`}
        >
          <span className="font-serif text-[12.5px] font-semibold leading-none">
            {t("reader.displayTriggerGlyph")}
          </span>{" "}
          <span className="hidden text-xs leading-none lg:inline">{zoomPercent}%</span>
        </button>
      </Tooltip>
      {popoverNode}
    </>
  );
}
