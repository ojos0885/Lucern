"use client";

import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from "react";
import { useContext } from "react";
import { registerOverlay, isTopOverlay, OverlayDepth } from "./overlay-stack";
import { isImeComposing } from "@/lib/ime";
import { createPortal } from "react-dom";
import { autoUpdate, computePosition, flip, offset, shift, size } from "@floating-ui/dom";
import { Check, ChevronDown, Search } from "lucide-react";
import { useTranslation } from "react-i18next";

export interface WarmSelectOption {
  value: string;
  label: string;
  disabled?: boolean;
}

export interface WarmSelectProps {
  value: string;
  options: WarmSelectOption[];
  onChange: (value: string) => void;
  placeholder?: string;
  disabled?: boolean;
  ariaLabel?: string;
  testId?: string;
  className?: string;
  sizeVariant?: "sm" | "md";
  searchable?: boolean;
}

/**
 * Custom warm-paper select control matching Lucern's palette across all OSes.
 * Eliminates Windows Chromium's dated sharp-white native <select> popup and
 * vertical baseline drift.
 */
export function WarmSelect({
  value,
  options,
  onChange,
  placeholder = "",
  disabled = false,
  ariaLabel,
  testId,
  className = "",
  sizeVariant = "md",
  searchable,
}: WarmSelectProps) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [portalRoot, setPortalRoot] = useState<HTMLElement | null>(null);
  const [query, setQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(-1);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const menuRef = useRef<HTMLDivElement | null>(null);
  const searchRef = useRef<HTMLInputElement | null>(null);
  const listboxId = useId();

  const showSearch = searchable ?? options.length > 10;

  const selectedOption = useMemo(
    () => options.find((opt) => opt.value === value) ?? null,
    [options, value],
  );

  const filteredOptions = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return options;
    return options.filter(
      (opt) =>
        opt.label.toLowerCase().includes(q) || opt.value.toLowerCase().includes(q),
    );
  }, [options, query]);

  const modalDepth = useContext(OverlayDepth);
  const openMenu = () => {
    setPortalRoot(triggerRef.current?.closest<HTMLElement>('[role="dialog"], [role="alertdialog"]') ?? document.body);
    setQuery("");
    const selected = options.findIndex((opt) => opt.value === value && !opt.disabled);
    setActiveIndex(selected >= 0 ? selected : options.findIndex((opt) => !opt.disabled));
    setOpen(true);
  };

  useEffect(() => {
    if (open && showSearch) searchRef.current?.focus();
  }, [open, showSearch]);

  useLayoutEffect(() => {
    if (!open || !triggerRef.current || !menuRef.current) return;
    const reference = triggerRef.current;
    const floating = menuRef.current;

    const update = () => {
      void computePosition(reference, floating, {
        placement: "bottom-start",
        strategy: "fixed",
        middleware: [
          offset(6),
          flip({ padding: 10 }),
          shift({ padding: 10 }),
          size({
            padding: 10,
            apply({ rects, availableHeight, elements }) {
              Object.assign(elements.floating.style, {
                minWidth: `${Math.max(140, Math.round(rects.reference.width))}px`,
                maxWidth: "min(420px, calc(100vw - 20px))",
                maxHeight: `${Math.max(160, Math.min(320, availableHeight))}px`,
              });
            },
          }),
        ],
      }).then(({ x, y, placement }) => {
        if (!floating.isConnected) return;
        floating.dataset.side = placement.split("-")[0];
        Object.assign(floating.style, {
          left: `${Math.round(x)}px`,
          top: `${Math.round(y)}px`,
        });
      });
    };

    const cleanup = autoUpdate(reference, floating, update);
    return cleanup;
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: PointerEvent) => {
      const target = event.target as Node | null;
      if (!target || !isTopOverlay(menuRef.current)) return;
      if (triggerRef.current?.contains(target) || menuRef.current?.contains(target)) {
        return;
      }
      setOpen(false);
    };
    const root = menuRef.current;
    if (!root) return;
    const unregister = registerOverlay({root, modal: false, depth: modalDepth + 1, onEscape: () => {
      setOpen(false);
      triggerRef.current?.focus();
    }});
    document.addEventListener("pointerdown", onPointerDown, true);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown, true);
      unregister();
    };
  }, [open, modalDepth]);

  const handleSelect = (opt: WarmSelectOption) => {
    if (opt.disabled) return;
    onChange(opt.value);
    setOpen(false);
    triggerRef.current?.focus();
  };

  const handleKeyNav = (event: React.KeyboardEvent) => {
    if (isImeComposing(event)) return;
    if (!open) {
      if (event.key === "ArrowDown" || event.key === "ArrowUp" || event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        openMenu();
      }
      return;
    }
    if (event.key === "Tab") {
      const trigger = triggerRef.current;
      const modal = trigger?.closest<HTMLElement>('[role="dialog"], [role="alertdialog"]');
      if (modal && trigger) {
        const targets = Array.from(modal.querySelectorAll<HTMLElement>(
          'button:not([disabled]), a[href], input:not([disabled]), textarea:not([disabled]), select:not([disabled]), [tabindex="0"]',
        )).filter(item => !menuRef.current?.contains(item) && !item.closest("[inert]"));
        const start = targets.indexOf(trigger);
        if (start >= 0) {
          event.preventDefault();
          const direction = event.shiftKey ? -1 : 1;
          targets[(start + direction + targets.length) % targets.length]?.focus();
        }
      } else {
        trigger?.focus();
      }
      setOpen(false);
      return;
    }
    if (event.key === "ArrowDown") {
      event.preventDefault();
      if (!filteredOptions.length) return;
      setActiveIndex((prev) => {
        let next = prev;
        for (let i = 0; i < filteredOptions.length; i++) {
          next = (next + 1 + filteredOptions.length) % filteredOptions.length;
          if (!filteredOptions[next]?.disabled) return next;
        }
        return prev;
      });
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      if (!filteredOptions.length) return;
      setActiveIndex((prev) => {
        let next = prev < 0 ? 0 : prev;
        for (let i = 0; i < filteredOptions.length; i++) {
          next = (next - 1 + filteredOptions.length) % filteredOptions.length;
          if (!filteredOptions[next]?.disabled) return next;
        }
        return prev;
      });
    } else if (event.key === "Enter") {
      const target = filteredOptions[activeIndex];
      if (target && !target.disabled) {
        event.preventDefault();
        handleSelect(target);
      }
    }
  };

  const heightCls =
    sizeVariant === "sm"
      ? "h-8 px-2.5 text-xs"
      : "h-9 px-3 text-xs sm:text-[13px]";

  const popoverNode =
    open && typeof document !== "undefined"
      ? createPortal(
          <div
            ref={menuRef}
            data-select-menu=""
            id={listboxId}
            role="listbox"
            data-testid={testId ? `${testId}-listbox` : undefined}
            onKeyDown={handleKeyNav}
            style={{ position: "fixed", left: -9999, top: -9999 }}
            className={`${modalDepth ? "z-modal-popover" : "z-popover"} flex flex-col overflow-hidden rounded-xl border border-[var(--border)] bg-[var(--popover)] p-1.5 text-[var(--popover-foreground)] shadow-[0_14px_34px_-10px_rgba(69,49,31,0.22),0_2px_8px_-2px_rgba(69,49,31,0.1)]`}
          >
            {showSearch && (
              <div className="mb-1 flex items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2 py-1">
                <Search size={12} className="shrink-0 text-[var(--muted-foreground)]" aria-hidden="true" />
                <input
                  aria-label={t("Filter…")}
                  ref={searchRef}
                  type="text"
                  value={query}
                  onChange={(e) => {
                    setQuery(e.target.value);
                    setActiveIndex(0);
                  }}
                  placeholder={t("Filter…")}
                  className="min-w-0 flex-1 bg-transparent text-xs text-[var(--foreground)] placeholder:text-[var(--muted-foreground)] outline-none"
                />
              </div>
            )}
            <div className="min-h-0 flex-1 overflow-y-auto space-y-0.5">
              {filteredOptions.length === 0 ? (
                <div className="px-2.5 py-2 text-center text-xs text-[var(--muted-foreground)]">
                  {t("No matching options")}
                </div>
              ) : (
                filteredOptions.map((opt, idx) => {
                  const isSelected = opt.value === value;
                  const isActive = idx === activeIndex;
                  return (
                    <button
                      key={`${opt.value}-${idx}`}
                      type="button"
                      role="option"
                      aria-selected={isSelected}
                      disabled={opt.disabled}
                      onMouseEnter={() => setActiveIndex(idx)}
                      onClick={() => handleSelect(opt)}
                      className={`flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs leading-5 transition-colors disabled:cursor-not-allowed disabled:opacity-45 ${
                        isSelected
                          ? "bg-[color-mix(in_srgb,var(--primary)_11%,transparent)] font-medium text-[var(--primary)]"
                          : isActive
                            ? "bg-[var(--muted)] text-[var(--foreground)]"
                            : "text-[var(--foreground)] hover:bg-[var(--muted)]"
                      }`}
                    >
                      <span className="min-w-0 flex-1 truncate">{opt.label}</span>
                      {isSelected && (
                        <Check size={13} strokeWidth={2.2} className="shrink-0 text-[var(--primary)]" aria-hidden="true" />
                      )}
                    </button>
                  );
                })
              )}
            </div>
          </div>,
          portalRoot ?? document.body,
        )
      : null;

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        role="combobox"
        data-testid={testId}
        aria-label={ariaLabel}
        aria-expanded={open}
        aria-controls={open ? listboxId : undefined}
        aria-haspopup="listbox"
        disabled={disabled}
        onClick={() => open ? setOpen(false) : openMenu()}
        onKeyDown={handleKeyNav}
        className={`inline-flex items-center justify-between gap-2 rounded-lg border border-[var(--border)] bg-[var(--background)] text-left text-[var(--foreground)] transition-colors hover:border-[color-mix(in_srgb,var(--foreground)_22%,var(--border))] focus-visible:border-[var(--primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-transparent forced-colors:focus-visible:outline-[Highlight] focus-visible:ring-2 focus-visible:ring-[color-mix(in_srgb,var(--primary)_18%,transparent)] disabled:cursor-not-allowed disabled:opacity-50 ${heightCls} ${className}`}
      >
        <span className="min-w-0 flex-1 truncate leading-none">
          {selectedOption ? selectedOption.label : placeholder}
        </span>
        <ChevronDown
          size={14}
          aria-hidden="true"
          className={`shrink-0 text-[var(--muted-foreground)] transition-transform duration-150 ${
            open ? "rotate-180" : ""
          }`}
        />
      </button>
      {popoverNode}
    </>
  );
}
