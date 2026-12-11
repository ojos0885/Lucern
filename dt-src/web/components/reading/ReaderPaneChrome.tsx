"use client";

import type { ReactNode, RefObject } from "react";
import { createPortal } from "react-dom";
import type { FileText } from "lucide-react";
import Tooltip from "@/shared/ui/Tooltip";

export function HeaderButton({
  icon: Icon,
  label,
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
        className={`relative h-7 w-7 shrink-0 items-center justify-center rounded-lg transition disabled:cursor-default ${
          className || "inline-flex"
        } ${
          active
            ? "bg-[color-mix(in_srgb,var(--primary)_12%,transparent)] text-[var(--primary)]"
            : "text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)] disabled:opacity-35 disabled:hover:bg-transparent"
        }`}
      >
        <Icon size={14} className={spinning ? "animate-spin" : undefined} />
        {badgeDot && (
          <span
            data-testid={badgeTestId}
            aria-hidden="true"
            className="pointer-events-none absolute right-1 top-1 size-1.5 rounded-full bg-amber-500"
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
