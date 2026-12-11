"use client";

import {
  forwardRef,
  useEffect,
  useImperativeHandle,
  useRef,
  useState,
} from "react";
import type { MathfieldElement } from "mathlive";
import { useTranslation } from "react-i18next";
import { isImeComposing } from "@/lib/composer-keyboard";

export interface MathVisualFieldHandle {
  insertSnippet: (mathliveSnippet: string) => void;
  setLatex: (latex: string) => void;
  getLatex: () => string;
  focus: () => void;
  clear: () => void;
}

export interface MathVisualFieldProps {
  value: string;
  onChange: (latex: string) => void;
  onCommit: () => void;
  onEscape?: () => void;
  placeholder?: string;
  ariaLabel?: string;
  /** Compact inline styling for Lab expression/equation inputs (single-row height, borderless inside parent shell). */
  compact?: boolean;
  /** Focus the field automatically after mount (default: true for popup palette, false for inline Lab inputs). */
  autoFocus?: boolean;
}

let mathliveLoadedPromise: Promise<typeof import("mathlive")> | null = null;

function canUseMathliveCustomElement(): boolean {
  if (typeof window === "undefined") return false;
  if (typeof customElements === "undefined") return false;
  // jsdom lacks ShadowRoot adoptedStyleSheets & real layout geometry that MathLive relies on.
  if (typeof navigator !== "undefined" && /jsdom/i.test(navigator.userAgent)) {
    return false;
  }
  return true;
}

async function ensureMathliveLoaded(): Promise<typeof import("mathlive") | null> {
  if (!canUseMathliveCustomElement()) return null;
  if (!mathliveLoadedPromise) {
    mathliveLoadedPromise = import("mathlive").then((mod) => {
      if (mod.MathfieldElement) {
        mod.MathfieldElement.fontsDirectory = "/mathlive/fonts";
        mod.MathfieldElement.soundsDirectory = null;
      }
      return mod;
    });
  }
  try {
    return await mathliveLoadedPromise;
  } catch {
    return null;
  }
}

export const MathVisualField = forwardRef<
  MathVisualFieldHandle,
  MathVisualFieldProps
>(function MathVisualField(
  {
    value,
    onChange,
    onCommit,
    onEscape,
    placeholder,
    ariaLabel,
    compact = false,
    autoFocus = true,
  },
  ref,
) {
  const { t } = useTranslation();
  const hostRef = useRef<HTMLDivElement | null>(null);
  const mfRef = useRef<MathfieldElement | null>(null);
  const fallbackInputRef = useRef<HTMLInputElement | null>(null);
  const valueRef = useRef(value);
  const onChangeRef = useRef(onChange);
  const onCommitRef = useRef(onCommit);
  const onEscapeRef = useRef(onEscape);
  const [nativeReady, setNativeReady] = useState(false);

  useEffect(() => {
    valueRef.current = value;
  }, [value]);
  useEffect(() => {
    onChangeRef.current = onChange;
  }, [onChange]);
  useEffect(() => {
    onCommitRef.current = onCommit;
  }, [onCommit]);
  useEffect(() => {
    onEscapeRef.current = onEscape;
  }, [onEscape]);

  useEffect(() => {
    let cancelled = false;
    const host = hostRef.current;
    if (!host) return;

    void ensureMathliveLoaded().then((mod) => {
      if (cancelled || !mod || !hostRef.current) return;
      const mf = new mod.MathfieldElement();
      mf.setAttribute("data-math-visual-field", "true");
      if (compact) {
        mf.setAttribute("data-math-visual-compact", "true");
      }
      mf.setAttribute("aria-label", ariaLabel || t("Visual formula editor"));
      mf.style.display = "block";
      mf.style.width = "100%";
      mf.style.minHeight = compact ? "40px" : "52px";
      mf.style.maxHeight = compact ? "72px" : "96px";
      mf.style.overflowY = "auto";
      mf.style.padding = compact ? "5px 10px" : "8px 12px";
      mf.style.fontSize = compact ? "17px" : "21px";
      mf.style.lineHeight = "1.4";
      mf.style.borderRadius = compact ? "8px" : "12px";
      mf.style.border = compact ? "none" : "1.5px solid var(--border)";
      mf.style.background = compact ? "transparent" : "var(--card)";
      mf.style.color = "var(--foreground)";
      mf.style.outline = "none";
      mf.style.setProperty("--caret-color", "var(--primary)");
      mf.style.setProperty("--selection-color", "var(--foreground)");
      mf.style.setProperty("--smart-fence-color", "var(--foreground)");
      mf.style.setProperty(
        "--selection-background-color",
        "color-mix(in srgb, var(--primary) 22%, transparent)",
      );
      mf.style.setProperty(
        "--contains-highlight-background-color",
        "color-mix(in srgb, var(--primary) 10%, transparent)",
      );
      mf.style.setProperty("--placeholder-color", "var(--primary)");
      mf.style.setProperty("--placeholder-opacity", "0.75");

      // Append to DOM first so MathLive's connectedCallback initializes internal state
      // before setting mounted-only options like `menuItems` and `value`.
      host.innerHTML = "";
      host.appendChild(mf);
      mf.mathVirtualKeyboardPolicy = "manual";
      mf.menuItems = [];
      mf.smartFence = true;
      mf.smartSuperscript = true;
      mf.smartMode = false;
      mf.placeholderSymbol = "▢";
      mf.value = valueRef.current;

      const handleInput = () => {
        const next = mf.value;
        valueRef.current = next;
        onChangeRef.current(next);
      };

      const handleKeyDown = (event: KeyboardEvent) => {
        if (isImeComposing(event)) return;
        if (event.key === "Enter" && !event.shiftKey) {
          event.preventDefault();
          event.stopPropagation();
          onCommitRef.current();
          return;
        }
        if (event.key === "Escape") {
          event.preventDefault();
          event.stopPropagation();
          onEscapeRef.current?.();
        }
      };

      mf.addEventListener("input", handleInput);
      mf.addEventListener("keydown", handleKeyDown);

      mfRef.current = mf;
      setNativeReady(true);

      if (autoFocus) {
        requestAnimationFrame(() => {
          if (!cancelled) {
            mf.focus();
          }
        });
      }
    });

    return () => {
      cancelled = true;
      const mf = mfRef.current;
      if (mf && mf.parentNode) {
        mf.parentNode.removeChild(mf);
      }
      mfRef.current = null;
    };
  }, [ariaLabel, autoFocus, compact, t]);

  // Keep <math-field> synced if parent modifies LaTeX externally (e.g., source editor or clear).
  useEffect(() => {
    const mf = mfRef.current;
    if (mf && mf.value !== value) {
      mf.value = value;
    }
  }, [value]);

  useImperativeHandle(
    ref,
    () => ({
      insertSnippet: (mathliveSnippet: string) => {
        const mf = mfRef.current;
        if (mf) {
          mf.focus();
          mf.insert(mathliveSnippet, {
            insertionMode: "replaceSelection",
            selectionMode: "placeholder",
            focus: true,
          });
          const next = mf.value;
          valueRef.current = next;
          onChangeRef.current(next);
          return;
        }
        // Fallback path for jsdom tests where <math-field> custom element is disabled.
        const fallbackClean = mathliveSnippet.replace(/#\?/g, "");
        const next = valueRef.current + fallbackClean;
        valueRef.current = next;
        onChangeRef.current(next);
        fallbackInputRef.current?.focus();
      },
      setLatex: (latex: string) => {
        valueRef.current = latex;
        if (mfRef.current) {
          mfRef.current.value = latex;
        }
        onChangeRef.current(latex);
      },
      getLatex: () => mfRef.current?.value ?? valueRef.current,
      focus: () => {
        if (mfRef.current) {
          mfRef.current.focus();
        } else {
          fallbackInputRef.current?.focus();
        }
      },
      clear: () => {
        valueRef.current = "";
        if (mfRef.current) {
          mfRef.current.value = "";
          mfRef.current.focus();
        }
        onChangeRef.current("");
      },
    }),
    [],
  );

  return (
    <div className="relative">
      <div
        ref={hostRef}
        className={nativeReady ? "block" : "hidden"}
        data-math-visual-host="true"
      />
      {!nativeReady && (
        <input
          ref={fallbackInputRef}
          type="text"
          data-math-visual-fallback="true"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={(e) => {
            if (isImeComposing(e)) return;
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              onCommit();
            } else if (e.key === "Escape") {
              e.preventDefault();
              onEscape?.();
            }
          }}
          placeholder={
            placeholder ??
            t("Click a template below or type math directly (e.g. 1/2, x^2, sqrt)…")
          }
          aria-label={ariaLabel || t("Visual formula editor")}
          className={
            compact
              ? "min-h-[40px] w-full bg-transparent px-2.5 py-1.5 font-mono text-[14px] text-[var(--foreground)] outline-none"
              : "h-[52px] w-full rounded-xl border border-[var(--border)] bg-[var(--card)] px-3 font-mono text-[15px] text-[var(--foreground)] outline-none focus:border-[var(--primary)]"
          }
        />
      )}
      {nativeReady && !value.trim() && (
        <span
          aria-hidden="true"
          className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-[12.5px] text-muted-foreground/80"
        >
          {placeholder ??
            t("Click a template below or type math directly (e.g. 1/2, x^2, sqrt)…")}
        </span>
      )}
    </div>
  );
});
