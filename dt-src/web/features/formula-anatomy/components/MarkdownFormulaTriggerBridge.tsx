"use client";

import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Atom } from "lucide-react";
import { useTranslation } from "react-i18next";
import { dispatchOpenFormulaAnatomy } from "../model/events";
import { FormulaAnatomyHost } from "./FormulaAnatomyHost";

interface DiscoveredFormulaSlot {
  host: HTMLElement;
  target: HTMLElement;
  inToolbar: boolean;
  tex: string;
}

const INTERACTIVE_ANCESTOR_SELECTOR =
  'button, a[href], summary, label, [role="button"], [role="radio"], [role="option"], [role="menuitem"]';

function readTexFromDisplayHost(host: HTMLElement): string {
  const selfAttr = host.getAttribute("data-tex")?.trim();
  if (selfAttr) return selfAttr;
  const display = host.querySelector<HTMLElement>(".katex-display");
  const fromAttr = display?.getAttribute("data-tex")?.trim();
  if (fromAttr) return fromAttr;
  const ann = host.querySelector('annotation[encoding="application/x-tex"]');
  return ann?.textContent?.trim() ?? "";
}

/**
 * Non-invasive bridge mounted alongside `RichMarkdownRenderer` inside `MarkdownRenderer.tsx`.
 * Observes `.dt-math-display` block formulas and portals a low-intrusion top-right hover
 * button ("解剖公式") that dispatches `lucern:open-formula-anatomy` without touching
 * `RichMarkdownRenderer.tsx`, `BlockFormula.tsx`, or `FastAskThread.tsx`.
 */
export function MarkdownFormulaTriggerBridge({
  enabled,
  isStreaming = false,
  contextText = "",
}: {
  enabled: boolean;
  isStreaming?: boolean;
  contextText?: string;
}) {
  const { t } = useTranslation();
  const anchorRef = useRef<HTMLSpanElement | null>(null);
  const [slots, setSlots] = useState<DiscoveredFormulaSlot[]>([]);

  useEffect(() => {
    if (!enabled || isStreaming) {
      return;
    }
    const anchor = anchorRef.current;
    const parent = anchor?.parentElement;
    if (!anchor || !parent) return;

    let active = true;
    const scan = () => {
      if (!active) return;
      const root = anchor.previousElementSibling as HTMLElement | null;
      if (!root) {
        setSlots((prev) => (prev.length ? [] : prev));
        return;
      }
      const nodes = Array.from(root.querySelectorAll<HTMLElement>(".dt-math-display"));
      const next: DiscoveredFormulaSlot[] = [];
      for (const node of nodes) {
        if (node.closest(INTERACTIVE_ANCESTOR_SELECTOR)) continue;
        const tex = readTexFromDisplayHost(node);
        if (!tex) continue;
        const toolbar = node.querySelector<HTMLElement>(":scope > .dt-math-copy-control");
        next.push({
          host: node,
          target: toolbar ?? node,
          inToolbar: Boolean(toolbar),
          tex,
        });
      }
      setSlots((prev) => {
        if (
          prev.length === next.length &&
          prev.every(
            (p, idx) =>
              p.host === next[idx].host &&
              p.target === next[idx].target &&
              p.inToolbar === next[idx].inToolbar &&
              p.tex === next[idx].tex,
          )
        ) {
          return prev;
        }
        return next;
      });
    };

    queueMicrotask(scan);
    if (typeof MutationObserver === "undefined") {
      return () => {
        active = false;
      };
    }
    const observer = new MutationObserver(scan);
    observer.observe(parent, {
      childList: true,
      subtree: true,
      attributes: true,
      attributeFilter: ["data-tex", "class"],
    });
    return () => {
      active = false;
      observer.disconnect();
    };
  }, [enabled, isStreaming, contextText]);

  const visibleSlots =
    enabled && !isStreaming
      ? slots.filter((slot) => slot.host.isConnected && slot.target.isConnected)
      : [];

  return (
    <>
      <span ref={anchorRef} className="hidden" aria-hidden="true" />
      {visibleSlots.map((slot, idx) =>
        createPortal(
          <button
            key={`${slot.tex.slice(0, 24)}-${idx}`}
            type="button"
            data-testid="formula-anatomy-md-trigger"
            data-formula-tex={slot.tex}
            aria-label={t("v130Formula.dissectFormulaAria", {
              formula: slot.tex.slice(0, 60),
            })}
            onClick={(e) => {
              e.stopPropagation();
              dispatchOpenFormulaAnatomy({
                latex: slot.tex,
                context: contextText.slice(0, 600),
                source: "markdown_block",
              });
            }}
            className={`${
              slot.inToolbar ? "" : "absolute right-1.5 top-1 z-10 "
            }inline-flex min-h-[26px] items-center gap-1 rounded-[var(--dt-radius-sm)] border border-[var(--border)] bg-[var(--card)] px-2 text-xs font-medium text-[var(--primary)] opacity-0 transition-opacity duration-short ease-standard hover:border-[var(--primary)] hover:bg-[var(--accent)] group-hover:opacity-100 group-focus-within:opacity-100 focus-visible:opacity-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)] max-sm:min-h-[36px] max-sm:opacity-100`}
          >
            <Atom size={12} aria-hidden="true" />
            <span>{t("v130Formula.dissectShort")}</span>
          </button>,
          slot.target,
        ),
      )}
      <FormulaAnatomyHost />
    </>
  );
}
