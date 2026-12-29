"use client";

import {
  useCallback,
  useContext,
  useEffect,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { createPortal } from "react-dom";
import { Check, ChevronDown } from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  collectBlankSlots,
  sanitizeBlankOptions,
  type BlankCellStatus,
  type EmbeddedMathBlankSpec,
  type MathBlankOption,
  type MathBlankSlot,
} from "@/lib/embedded-math-blank";
import { stripMathDelimitersToPlainText } from "@/lib/math-plain-text";
import { isImeComposing } from "@/lib/ime";
import { flashKeycapEcho } from "@/lib/keycap-echo";
import {
  collectProtectedSubmitRects,
  computeSafeFloatingPosition,
  toRectLike,
} from "@/shared/ui/floating-collision";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { OverlayDepth } from "@/shared/ui/overlay-stack";
import type { TooltipSide } from "@/shared/ui/tooltip-position";

export interface EmbeddedMathBlankScaffoldProps {
  spec: EmbeddedMathBlankSpec;
  values: Readonly<Record<string, string>>;
  onChange: (nextValues: Record<string, string>) => void;
  statuses?: Readonly<Record<string, BlankCellStatus>>;
  disabled?: boolean;
  onCompleteSubmit?: () => void;
  testId?: string;
  className?: string;
}

function formatMathToken(raw: string): string {
  const trimmed = raw.trim();
  if (!trimmed) return "";
  if (
    trimmed.includes("$") ||
    trimmed.includes("\\(") ||
    trimmed.includes("\\[")
  ) {
    return trimmed;
  }
  // Keep natural-language prose prefixes (e.g. "Fill eigenvalues: " or "选择特征值：")
  // in crisp sans-serif outside KaTeX math mode instead of squishing them into math italics.
  const proseLead = trimmed.match(/^([^\\$^_=]+[:：]\s*)(.+)$/);
  if (proseLead) {
    const [, prefix, rest] = proseLead;
    return `${prefix}$${rest.trim()}$`;
  }
  if (/[\u4e00-\u9fff]/.test(trimmed) && !/[\\^_=+-]/.test(trimmed)) {
    return trimmed;
  }
  return `$${trimmed}$`;
}

function optionDisplayText(option: MathBlankOption): string {
  if (option.latex) return formatMathToken(option.latex);
  if (option.label) return option.label;
  return formatMathToken(option.value);
}

interface BlankDropdownProps {
  slot: MathBlankSlot;
  slotIndex: number;
  value: string;
  status: BlankCellStatus;
  disabled: boolean;
  onSelect: (value: string, moveNext?: boolean) => void;
  onAdvanceNext: (currentValue?: string) => void;
  registerTrigger: (node: HTMLButtonElement | HTMLInputElement | null) => void;
}

function EmbeddedBlankDropdown({
  slot,
  slotIndex,
  value,
  status,
  disabled,
  onSelect,
  onAdvanceNext,
  registerTrigger,
}: BlankDropdownProps) {
  const { t } = useTranslation();
  const depth = useContext(OverlayDepth);
  const listboxId = useId();
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const menuRef = useRef<HTMLDivElement | null>(null);
  const optionRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const navSourceRef = useRef<"keyboard" | "hover">("keyboard");
  const [open, setOpen] = useState(false);
  const isOpen = open && !disabled;
  const [portalHost, setPortalHost] = useState<HTMLElement | null>(null);
  const [activeIndex, setActiveIndex] = useState(0);
  const [menuPos, setMenuPos] = useState<{
    left: number;
    top: number;
    side: TooltipSide;
    maxHeight: number;
  } | null>(null);

  const safeOptions = useMemo(
    () => sanitizeBlankOptions(slot?.options),
    [slot?.options],
  );
  const selectedOption = useMemo(
    () => safeOptions.find((opt) => opt.value === value) ?? null,
    [safeOptions, value],
  );

  const openMenu = useCallback(() => {
    if (disabled || safeOptions.length === 0) return;
    const currentIdx = safeOptions.findIndex((opt) => opt.value === value);
    navSourceRef.current = "keyboard";
    setActiveIndex(currentIdx >= 0 ? currentIdx : 0);
    setPortalHost(
      triggerRef.current?.closest<HTMLElement>(
        '[role="dialog"], [role="alertdialog"]',
      ) ?? null,
    );
    setOpen(true);
  }, [disabled, safeOptions, value]);

  const commitOption = useCallback(
    (option: MathBlankOption, moveNext = false) => {
      onSelect(option.value, moveNext);
      setOpen(false);
      flashKeycapEcho(triggerRef.current);
      if (!moveNext) {
        requestAnimationFrame(() => triggerRef.current?.focus());
      }
    },
    [onSelect],
  );

  useLayoutEffect(() => {
    if (!isOpen || typeof window === "undefined") return;
    const trigger = triggerRef.current;
    const menu = menuRef.current;
    if (!trigger || !menu) return;
    const updatePosition = () => {
      const anchorRect = toRectLike(trigger.getBoundingClientRect());
      // Prefer transform-invariant layout metrics (offsetWidth / offsetHeight / scrollHeight)
      // so the 120ms scale(0.96 -> 1) entrance animation never under-measures the listbox.
      const menuRect = menu.getBoundingClientRect();
      const menuWidth = menu.offsetWidth || menuRect.width || 148;
      const naturalMenuHeight = Math.max(menu.offsetHeight, menu.scrollHeight);
      const menuHeight =
        naturalMenuHeight || menuRect.height || Math.min(240, safeOptions.length * 36 + 12);
      const placed = computeSafeFloatingPosition({
        anchor: anchorRect,
        panel: {
          width: Math.max(menuWidth, anchorRect.width, 132),
          height: Math.min(260, menuHeight),
          minHeight: 84,
        },
        preferredSide: "bottom",
        align: "start",
        viewport: { width: window.innerWidth, height: window.innerHeight },
        gap: 6,
        margin: 8,
        avoidRects: collectProtectedSubmitRects(menu),
      });
      setMenuPos((prev) =>
        prev &&
        prev.left === placed.left &&
        prev.top === placed.top &&
        prev.side === placed.side &&
        prev.maxHeight === placed.maxHeight
          ? prev
          : placed,
      );
    };
    updatePosition();
    window.addEventListener("resize", updatePosition);
    window.addEventListener("scroll", updatePosition, true);
    return () => {
      window.removeEventListener("resize", updatePosition);
      window.removeEventListener("scroll", updatePosition, true);
    };
  }, [isOpen, safeOptions.length]);

  useEffect(() => {
    if (!isOpen || navSourceRef.current !== "keyboard") return;
    const optionNode = optionRefs.current[activeIndex];
    if (optionNode && typeof optionNode.scrollIntoView === "function") {
      optionNode.scrollIntoView({ block: "nearest" });
    }
  }, [activeIndex, isOpen]);

  useEffect(() => {
    if (!isOpen) return;
    const onPointerDown = (event: MouseEvent) => {
      const target = event.target as Node | null;
      if (triggerRef.current?.contains(target) || menuRef.current?.contains(target)) {
        return;
      }
      setOpen(false);
    };
    document.addEventListener("mousedown", onPointerDown);
    return () => document.removeEventListener("mousedown", onPointerDown);
  }, [isOpen]);

  const handleKeyDown = (event: React.KeyboardEvent<HTMLButtonElement>) => {
    if (disabled || isImeComposing(event) || safeOptions.length === 0) return;
    if (!isOpen) {
      if (
        event.key === "ArrowDown" ||
        event.key === "ArrowUp" ||
        event.key === " " ||
        event.key === "Enter"
      ) {
        event.preventDefault();
        event.stopPropagation();
        openMenu();
      }
      return;
    }

    if (event.key === "Tab") {
      setOpen(false);
      return;
    }
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      setOpen(false);
      return;
    }
    if (event.key === "Home") {
      event.preventDefault();
      event.stopPropagation();
      navSourceRef.current = "keyboard";
      setActiveIndex(0);
      return;
    }
    if (event.key === "End") {
      event.preventDefault();
      event.stopPropagation();
      navSourceRef.current = "keyboard";
      setActiveIndex(safeOptions.length - 1);
      return;
    }
    if (event.key === "ArrowDown") {
      event.preventDefault();
      event.stopPropagation();
      navSourceRef.current = "keyboard";
      setActiveIndex((prev) => (prev + 1) % safeOptions.length);
      return;
    }
    if (event.key === "ArrowUp") {
      event.preventDefault();
      event.stopPropagation();
      navSourceRef.current = "keyboard";
      setActiveIndex((prev) => (prev - 1 + safeOptions.length) % safeOptions.length);
      return;
    }
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      event.stopPropagation();
      const picked = safeOptions[activeIndex];
      if (picked) commitOption(picked, true);
      return;
    }
    if (/^[1-9]$/.test(event.key)) {
      const idx = Number(event.key) - 1;
      const picked = safeOptions[idx];
      if (picked) {
        event.preventDefault();
        event.stopPropagation();
        commitOption(picked, true);
      }
    }
  };

  const toneClass =
    status === "correct"
      ? "border-[var(--success)] bg-[var(--success-surface)] text-[var(--success-foreground)]"
      : status === "incorrect"
        ? "border-[var(--warning)] bg-[var(--warning-surface)] text-[var(--warning-foreground)]"
        : selectedOption || value.trim()
          ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--foreground)]"
          : "border-[var(--input)] bg-[var(--card)] text-[var(--muted-foreground)] hover:border-[var(--ring)] hover:text-[var(--foreground)]";

  const ariaLabel =
    slot.ariaLabel ||
    t("mathScaffold.blankAria", {
      index: slotIndex + 1,
    });

  // Weak-model degradation: if this slot has no valid selectable choices,
  // seamlessly fall back to a regular accessible inline text input.
  if (safeOptions.length === 0) {
    return (
      <span className="inline-flex align-middle">
        <input
          ref={(node) => registerTrigger(node)}
          type="text"
          aria-label={ariaLabel}
          data-testid={`math-blank-fallback-input-${slot.id}`}
          data-blank-fallback="input"
          data-blank-status={status}
          disabled={disabled}
          value={value}
          placeholder={slot.placeholder || t("mathScaffold.blankPlaceholder")}
          onChange={(event) => onSelect(event.target.value)}
          onKeyDown={(event) => {
            if (isImeComposing(event)) return;
            if (event.key === "Enter") {
              event.preventDefault();
              event.stopPropagation();
              onAdvanceNext(event.currentTarget.value);
            }
          }}
          className={`min-h-[36px] w-[104px] max-w-[168px] rounded-[var(--dt-radius-md)] border px-2.5 py-1 text-[13.5px] font-medium text-[var(--foreground)] transition-[border-color,background-color] duration-short ease-standard motion-reduce:transition-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:cursor-not-allowed disabled:opacity-65 ${toneClass}`}
        />
      </span>
    );
  }

  return (
    <span className="inline-flex align-middle">
      <button
        ref={(node) => {
          triggerRef.current = node;
          registerTrigger(node);
        }}
        type="button"
        role="combobox"
        aria-label={ariaLabel}
        aria-expanded={isOpen}
        aria-haspopup="listbox"
        aria-controls={isOpen ? listboxId : undefined}
        aria-activedescendant={
          isOpen && safeOptions[activeIndex]
            ? `${listboxId}-opt-${activeIndex}`
            : undefined
        }
        data-liquid-control="button"
        data-testid={`math-blank-trigger-${slot.id}`}
        data-blank-status={status}
        disabled={disabled}
        onClick={() => (isOpen ? setOpen(false) : openMenu())}
        onKeyDown={handleKeyDown}
        className={`inline-flex min-h-[36px] min-w-[68px] items-center justify-between gap-1.5 rounded-[var(--dt-radius-md)] border px-2.5 py-1 text-[13.5px] font-medium transition-[border-color,background-color,color] duration-short ease-standard motion-reduce:transition-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:cursor-not-allowed disabled:opacity-65 ${toneClass}`}
      >
        <span className="min-w-0 truncate">
          {selectedOption ? (
            <InlineMathText
              text={optionDisplayText(selectedOption)}
              inlineDisplayMath
            />
          ) : (
            <span>{slot.placeholder || t("mathScaffold.blankPlaceholder")}</span>
          )}
        </span>
        <ChevronDown
          size={13}
          aria-hidden="true"
          className={`shrink-0 opacity-70 transition-transform duration-short ease-standard motion-reduce:transition-none ${
            isOpen ? "rotate-180" : ""
          }`}
        />
      </button>

      {isOpen && typeof document !== "undefined"
        ? createPortal(
            <div
              ref={menuRef}
              id={listboxId}
              role="listbox"
              aria-label={ariaLabel}
              data-testid={`math-blank-listbox-${slot.id}`}
              data-math-floating=""
              data-side={menuPos?.side ?? "bottom"}
              data-align="start"
              style={
                menuPos
                  ? {
                      position: "fixed",
                      left: menuPos.left,
                      top: menuPos.top,
                      maxHeight: Math.min(260, menuPos.maxHeight),
                    }
                  : { position: "fixed", left: -9999, top: -9999 }
              }
              className={`${depth ? "z-modal-popover" : "z-popover"} min-w-[136px] max-w-[260px] overflow-y-auto overscroll-contain rounded-xl border border-[var(--border)] bg-[var(--popover)] p-1 text-[var(--popover-foreground)] shadow-[var(--shadow-raised)]`}
            >
              {safeOptions.map((opt, optIdx) => {
                const isSelected = opt.value === value;
                const isActive = optIdx === activeIndex;
                return (
                  <button
                    key={opt.value}
                    ref={(node) => {
                      optionRefs.current[optIdx] = node;
                    }}
                    id={`${listboxId}-opt-${optIdx}`}
                    type="button"
                    role="option"
                    aria-label={stripMathDelimitersToPlainText(optionDisplayText(opt)) || opt.value}
                    aria-selected={isSelected}
                    data-testid={`math-blank-option-${slot.id}-${optIdx}`}
                    onMouseDown={(event) => {
                      event.preventDefault();
                    }}
                    onMouseEnter={() => {
                      navSourceRef.current = "hover";
                      setActiveIndex(optIdx);
                    }}
                    onClick={() => commitOption(opt, false)}
                    className={`flex min-h-[34px] w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-[13.5px] transition-colors duration-short ease-standard motion-reduce:transition-none ${
                      isSelected
                        ? "bg-[var(--accent)] font-semibold text-[var(--accent-foreground)]"
                        : isActive
                          ? "bg-[var(--muted)] text-[var(--foreground)]"
                          : "text-[var(--foreground)] hover:bg-[var(--muted)]"
                    }`}
                  >
                    <span className="min-w-0 flex-1">
                      <InlineMathText
                        text={optionDisplayText(opt)}
                        inlineDisplayMath
                      />
                    </span>
                    <span className="inline-flex shrink-0 items-center gap-1.5">
                      {isSelected ? (
                        <Check
                          size={13}
                          aria-hidden="true"
                          className="text-[var(--primary)]"
                        />
                      ) : null}
                      {optIdx < 9 ? (
                        <kbd
                          aria-hidden="true"
                          className="rounded border border-[var(--border)] bg-[var(--background)] px-1 py-0.5 font-sans text-xs tabular-nums text-[var(--muted-foreground)]"
                        >
                          {optIdx + 1}
                        </kbd>
                      ) : null}
                    </span>
                  </button>
                );
              })}
            </div>,
            portalHost ?? document.body,
          )
        : null}
    </span>
  );
}

/**
 * Reusable embedded multi-blank math & matrix inline dropdown scaffold.
 * Eliminates error-prone raw LaTeX matrix typing while remaining 100% keyboard
 * navigable and viewport/Submit-button collision-safe.
 */
export function EmbeddedMathBlankScaffold({
  spec,
  values,
  onChange,
  statuses,
  disabled = false,
  onCompleteSubmit,
  testId = "embedded-math-blank-scaffold",
  className = "",
}: EmbeddedMathBlankScaffoldProps) {
  const { t } = useTranslation();
  const slots = useMemo(() => collectBlankSlots(spec), [spec]);
  const triggerRefs = useRef<Array<HTMLButtonElement | HTMLInputElement | null>>([]);
  const onCompleteSubmitRef = useRef(onCompleteSubmit);
  useEffect(() => {
    onCompleteSubmitRef.current = onCompleteSubmit;
  }, [onCompleteSubmit]);

  const safeValues = useMemo(
    () => (values && typeof values === "object" ? values : {}),
    [values],
  );

  const filledCount = useMemo(
    () =>
      slots.filter((slot) => Boolean((safeValues[slot.id] ?? "").trim())).length,
    [slots, safeValues],
  );

  const advanceFromSlot = useCallback(
    (currentIdx: number, nextValues: Record<string, string>) => {
      // Prefer the next unfilled slot (wrapping if earlier slots are still empty),
      // or focus the next slot in reading order; if all slots are filled, submit cleanly
      // via the latest callback ref after React flushes `onChange`.
      for (let offset = 1; offset < slots.length; offset += 1) {
        const candidateIdx = (currentIdx + offset) % slots.length;
        const candidateSlot = slots[candidateIdx];
        if (candidateSlot && !(nextValues[candidateSlot.id] ?? "").trim()) {
          requestAnimationFrame(() => triggerRefs.current[candidateIdx]?.focus());
          return;
        }
      }
      const allNowFilled =
        slots.length > 0 &&
        slots.every((slot) => Boolean((nextValues[slot.id] ?? "").trim()));
      if (allNowFilled && onCompleteSubmitRef.current) {
        requestAnimationFrame(() => {
          onCompleteSubmitRef.current?.();
        });
        return;
      }
      const nextIdx = currentIdx + 1;
      if (nextIdx < slots.length) {
        requestAnimationFrame(() => triggerRefs.current[nextIdx]?.focus());
      }
    },
    [slots],
  );

  const handleSelectSlot = useCallback(
    (slotId: string, slotIdx: number, nextVal: string, moveNext = false) => {
      const nextValues = { ...safeValues, [slotId]: nextVal };
      onChange(nextValues);
      if (moveNext) {
        advanceFromSlot(slotIdx, nextValues);
      }
    },
    [advanceFromSlot, onChange, safeValues],
  );

  const focusNextBlank = useCallback(
    (currentIdx: number, slotId: string, currentVal?: string) => {
      const nextValues =
        currentVal !== undefined
          ? { ...safeValues, [slotId]: currentVal }
          : { ...safeValues };
      advanceFromSlot(currentIdx, nextValues);
    },
    [advanceFromSlot, safeValues],
  );

  const isStructurallyValid =
    Boolean(spec) &&
    slots.length > 0 &&
    ((spec.kind === "formula" &&
      Array.isArray(spec.segments) &&
      spec.segments.length > 0) ||
      (spec.kind === "matrix" &&
        Array.isArray(spec.rows) &&
        spec.rows.some((row) => Array.isArray(row) && row.length > 0)));

  // Weak-model structural fallback: if the whole scaffold payload is incomplete
  // or corrupted (e.g. zero valid blanks/rows), degrade cleanly to a plain input.
  if (!isStructurallyValid) {
    const fallbackKey = slots[0]?.id ?? "answer";
    const fallbackValue = safeValues[fallbackKey] ?? safeValues.answer ?? "";
    return (
      <div
        data-testid={testId}
        data-scaffold-fallback="input"
        className={`space-y-2 rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--background)] p-4 ${className}`}
      >
        {spec?.prompt ? (
          <div className="text-xs text-[var(--muted-foreground)]">
            <InlineMathText text={spec.prompt} inlineDisplayMath />
          </div>
        ) : null}
        <input
          type="text"
          aria-label={t("mathScaffold.fallbackInputLabel")}
          data-testid={`${testId}-fallback-input`}
          disabled={disabled}
          value={fallbackValue}
          placeholder={t("mathScaffold.blankPlaceholder")}
          onChange={(event) =>
            onChange({ ...safeValues, [fallbackKey]: event.target.value })
          }
          onKeyDown={(event) => {
            if (isImeComposing(event)) return;
            if (event.key === "Enter" && fallbackValue.trim() && onCompleteSubmit) {
              event.preventDefault();
              onCompleteSubmit();
            }
          }}
          className="min-h-[42px] w-full rounded-[var(--dt-radius-md)] border border-[var(--input)] bg-[var(--card)] px-3 py-2 text-[14px] text-[var(--foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:cursor-not-allowed disabled:opacity-65"
        />
        <p className="text-xs text-[var(--muted-foreground)]">
          {t("mathScaffold.fallbackInputHint")}
        </p>
      </div>
    );
  }

  const bracket = spec.kind === "matrix" ? (spec.bracket ?? "bmatrix") : "bmatrix";
  const bracketLeftClass =
    bracket === "vmatrix"
      ? "border-l-2 border-[var(--foreground)]"
      : bracket === "pmatrix"
        ? "rounded-l-[18px] border-l-2 border-y border-[var(--foreground)]"
        : "rounded-l-[4px] border-l-2 border-y-2 border-[var(--foreground)]";
  const bracketRightClass =
    bracket === "vmatrix"
      ? "border-r-2 border-[var(--foreground)]"
      : bracket === "pmatrix"
        ? "rounded-r-[18px] border-r-2 border-y border-[var(--foreground)]"
        : "rounded-r-[4px] border-r-2 border-y-2 border-[var(--foreground)]";

  return (
    <div
      data-testid={testId}
      data-scaffold-kind={spec.kind}
      className={`space-y-3 rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--background)] p-4 ${className}`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[var(--muted-foreground)]">
        <span>
          {spec.prompt ? (
            <InlineMathText text={spec.prompt} inlineDisplayMath />
          ) : (
            t("mathScaffold.inlineGuide")
          )}
        </span>
        <span
          data-testid={`${testId}-progress`}
          className="rounded-full border border-[var(--border)] bg-[var(--card)] px-2.5 py-0.5 font-medium tabular-nums text-[var(--foreground-secondary)]"
        >
          {t("mathScaffold.filledCount", {
            filled: filledCount,
            total: slots.length,
          })}
        </span>
      </div>

      {spec.kind === "formula" ? (() => {
        let blankOccurrence = 0;
        return (
          <div className="flex flex-wrap items-center gap-x-2 gap-y-2.5 overflow-x-auto py-1 text-[16px] leading-relaxed text-[var(--foreground)]">
            {spec.segments.map((seg, idx) => {
              if (!seg || typeof seg !== "object") return null;
              if (seg.type === "math") {
                return (
                  <span key={`math-${idx}`} className="inline-flex items-center">
                    <InlineMathText
                      text={formatMathToken(typeof seg.latex === "string" ? seg.latex : "")}
                      inlineDisplayMath
                    />
                  </span>
                );
              }
              if (seg.type === "text") {
                return (
                  <span
                    key={`text-${idx}`}
                    data-scaffold-text-segment="true"
                    className="text-[15px] leading-relaxed text-[var(--foreground)]"
                  >
                    {typeof seg.text === "string" ? seg.text : ""}
                  </span>
                );
              }
              if (!seg.slot?.id) return null;
              const slotIdx = blankOccurrence;
              blankOccurrence += 1;
              return (
                <EmbeddedBlankDropdown
                  key={`${seg.slot.id}-${idx}`}
                  slot={seg.slot}
                  slotIndex={slotIdx}
                  value={safeValues[seg.slot.id] ?? ""}
                  status={statuses?.[seg.slot.id] ?? "idle"}
                  disabled={disabled}
                  onSelect={(val, moveNext) =>
                    handleSelectSlot(seg.slot.id, slotIdx, val, moveNext)
                  }
                  onAdvanceNext={(curVal) =>
                    focusNextBlank(slotIdx, seg.slot.id, curVal)
                  }
                  registerTrigger={(node) => {
                    triggerRefs.current[slotIdx] = node;
                  }}
                />
              );
            })}
          </div>
        );
      })() : (() => {
        let blankOccurrence = 0;
        return (
          <div className="flex flex-wrap items-center gap-3 overflow-x-auto py-1.5 text-[16px] text-[var(--foreground)]">
            {spec.prefixLatex ? (
              <span className="shrink-0">
                <InlineMathText
                  text={formatMathToken(spec.prefixLatex)}
                  inlineDisplayMath
                />
              </span>
            ) : null}

            <div
              role="group"
              aria-label={t("mathScaffold.matrixGroupAria")}
              className="inline-flex items-stretch"
            >
              <span
                aria-hidden="true"
                className={`w-2.5 shrink-0 ${bracketLeftClass}`}
              />
              <div
                className="grid gap-2 px-2.5 py-1.5"
                style={{
                  gridTemplateColumns: `repeat(${Math.max(
                    1,
                    ...spec.rows.map((r) => (Array.isArray(r) ? r.length : 0)),
                  )}, minmax(72px, auto))`,
                }}
              >
                {spec.rows.map((row, rIdx) =>
                  Array.isArray(row)
                    ? row.map((cell, cIdx) => {
                        if (!cell || typeof cell !== "object") {
                          return <div key={`empty-${rIdx}-${cIdx}`} className="min-h-[36px]" />;
                        }
                        if (cell.type === "fixed") {
                          return (
                            <div
                              key={`fixed-${rIdx}-${cIdx}`}
                              className="flex min-h-[36px] items-center justify-center rounded-[var(--dt-radius-md)] bg-[var(--card)] px-2.5 py-1 text-[15px]"
                            >
                              <InlineMathText
                                text={formatMathToken(typeof cell.latex === "string" ? cell.latex : "")}
                                inlineDisplayMath
                              />
                            </div>
                          );
                        }
                        if (!cell.slot?.id) return null;
                        const slotIdx = blankOccurrence;
                        blankOccurrence += 1;
                        return (
                          <div
                            key={`${cell.slot.id}-${rIdx}-${cIdx}`}
                            className="flex items-center justify-center"
                          >
                            <EmbeddedBlankDropdown
                              slot={cell.slot}
                              slotIndex={slotIdx}
                              value={safeValues[cell.slot.id] ?? ""}
                              status={statuses?.[cell.slot.id] ?? "idle"}
                              disabled={disabled}
                              onSelect={(val, moveNext) =>
                                handleSelectSlot(cell.slot.id, slotIdx, val, moveNext)
                              }
                              onAdvanceNext={(curVal) =>
                                focusNextBlank(slotIdx, cell.slot.id, curVal)
                              }
                              registerTrigger={(node) => {
                                triggerRefs.current[slotIdx] = node;
                              }}
                            />
                          </div>
                        );
                      })
                    : null,
                )}
              </div>
              <span
                aria-hidden="true"
                className={`w-2.5 shrink-0 ${bracketRightClass}`}
              />
            </div>

            {spec.suffixLatex ? (
              <span className="shrink-0">
                <InlineMathText
                  text={formatMathToken(spec.suffixLatex)}
                  inlineDisplayMath
                />
              </span>
            ) : null}
          </div>
        );
      })()}

      <p className="text-xs text-[var(--muted-foreground)]">
        {t("mathScaffold.keyboardHint")}
      </p>
    </div>
  );
}
