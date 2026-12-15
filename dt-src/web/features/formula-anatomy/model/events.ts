export const FORMULA_ANATOMY_OPEN_EVENT = "lucern:open-formula-anatomy";
export const FORMULA_STEP_DRILL_EVENT = "lucern:drill-formula-step";

const READER_ASK_EVENT_NAME = "dt:reader-ask";

export type FormulaAnatomyEntrySource =
  | "pdf_snip"
  | "pdf_annotation"
  | "markdown_block"
  | "whiteboard"
  | "manual";

export interface OpenFormulaAnatomyDetail {
  latex: string;
  context?: string;
  materialId?: string;
  currentPage?: number;
  materialKind?: "general" | "paper";
  explicitPureMath?: boolean;
  source?: FormulaAnatomyEntrySource;
}

export interface DrillFormulaStepDetail {
  formula: string;
  stepIndex: number;
  stepLatex: string;
  context: string;
}

export function dispatchOpenFormulaAnatomy(detail: OpenFormulaAnatomyDetail): void {
  if (typeof window === "undefined") return;
  window.dispatchEvent(
    new CustomEvent<OpenFormulaAnatomyDetail>(FORMULA_ANATOMY_OPEN_EVENT, {
      detail,
    }),
  );
}

/**
 * Dispatch standard `lucern:drill-formula-step` event for Boost #2 drill-tree handoff.
 * Returns `true` when an external listener handled/cancelled the event, or `false`
 * after executing the graceful fallback to the existing ask composer / reading box.
 */
export function dispatchDrillFormulaStep(
  detail: DrillFormulaStepDetail,
  options?: { fallbackPrompt?: string; locator?: number },
): boolean {
  if (typeof window === "undefined") return false;
  const event = new CustomEvent<DrillFormulaStepDetail>(FORMULA_STEP_DRILL_EVENT, {
    detail,
    cancelable: true,
  });
  const notCancelled = window.dispatchEvent(event);
  if (!notCancelled) {
    return true;
  }

  // Graceful fallback when Boost #2 drill-tree listener is not mounted.
  // Prefill the active reading/chat question box cleanly without auto-submitting
  // duplicate requests.
  const prompt =
    options?.fallbackPrompt?.trim() ||
    `Step ${detail.stepIndex}: $$${detail.stepLatex}$$ (${detail.formula}) — ${detail.context}`;

  const readingComposer = document.querySelector<HTMLTextAreaElement>(
    "[data-reading-composer] textarea",
  );
  if (readingComposer || window.location.pathname.includes("/reading")) {
    window.dispatchEvent(
      new CustomEvent(READER_ASK_EVENT_NAME, {
        detail: {
          locator: options?.locator ?? 1,
          quote: detail.stepLatex,
          prompt,
          prefillOnly: true,
        },
      }),
    );
    return false;
  }

  const candidates = Array.from(
    document.querySelectorAll<HTMLTextAreaElement>(
      'textarea[data-testid="chat-input"], textarea[data-testid="composer-input"], textarea',
    ),
  );
  const chatInput = candidates.find(
    (el) =>
      !el.disabled &&
      !el.closest('[role="dialog"], [aria-modal="true"], [data-dialog-layer]'),
  );
  if (chatInput) {
    const nativeSetter = Object.getOwnPropertyDescriptor(
      window.HTMLTextAreaElement.prototype,
      "value",
    )?.set;
    if (nativeSetter) {
      nativeSetter.call(chatInput, prompt);
    } else {
      chatInput.value = prompt;
    }
    chatInput.dispatchEvent(new Event("input", { bubbles: true }));
    window.requestAnimationFrame(() => {
      if (chatInput.isConnected) chatInput.focus();
    });
  }
  return false;
}
