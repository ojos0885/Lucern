/**
 * Unified keyboard protocol helpers shared across practice turns, choice lists,
 * placement diagnostics, and step scaffolds:
 * - `1–4` (up to `9`) or `A–D` select choice options by exact key or position
 * - Non-multiline / non-IME single-key `Enter` submits or advances
 * - `Space` flips cards when outside text inputs
 * - `H` opens progressive hints; `Esc` exits active layers
 */

const TOP_LAYER_OVERLAY_SELECTOR =
  '[role="dialog"], [role="alertdialog"], [aria-modal="true"], [data-testid="step-branch-drawer"], [data-overlay-surface="true"]';

/**
 * Returns true when an independent top-layer modal/drawer (such as
 * `StepBranchDrawer`, `WhiteboardInlineQaCard`, or a confirmation dialog) is
 * active above the caller's `hostElement`, so background practice hotkeys
 * (`1–4`, `A–D`, `Enter`, `Space`, `H`, `Esc`) do not leak through.
 */
export function isTopLayerOverlayActive(
  target?: EventTarget | null,
  hostElement?: Element | null,
): boolean {
  if (typeof document === "undefined") return false;
  const isExternalOverlay = (node: Element | null): boolean => {
    if (!node) return false;
    if (hostElement && (node === hostElement || node.contains(hostElement))) {
      return false;
    }
    if (node instanceof HTMLElement) {
      if (node.hidden || node.getAttribute("aria-hidden") === "true") {
        return false;
      }
    }
    return true;
  };
  if (target instanceof Element) {
    const hit = target.closest(TOP_LAYER_OVERLAY_SELECTOR);
    if (isExternalOverlay(hit)) return true;
  }
  const overlays = document.querySelectorAll(TOP_LAYER_OVERLAY_SELECTOR);
  for (const node of overlays) {
    if (isExternalOverlay(node)) return true;
  }
  return false;
}

export function isEditableTextTarget(target: EventTarget | null): boolean {
  if (!(target instanceof Element)) return false;
  return Boolean(
    target.closest(
      'input:not([type="radio"]):not([type="checkbox"]), textarea, select, [contenteditable="true"], math-field',
    ),
  );
}

export function isMultilineTextTarget(target: EventTarget | null): boolean {
  if (!(target instanceof Element)) return false;
  return Boolean(target.closest('textarea, [contenteditable="true"]'));
}

export function isNonChoiceInteractiveTarget(target: EventTarget | null): boolean {
  if (!(target instanceof Element)) return false;
  if (
    target.closest(
      '[data-practice-choice-idx], [data-placement-choice-idx], [data-step-choice-idx], [role="radio"]',
    )
  ) {
    return false;
  }
  return Boolean(target.closest("button, a, summary"));
}

/**
 * Resolve a keyboard key (`1`..`9` or `A`..`D` / exact choice key) to a
 * zero-based option index. Matches `1–9` directly, then exact key match,
 * then positional `A–D` fallback (so True/False or custom-keyed options still
 * support `A–D`).
 */
export function resolveChoiceKeyIndex(
  key: string,
  choiceKeys: readonly string[],
): number {
  if (!key || choiceKeys.length === 0) return -1;
  if (/^[1-9]$/.test(key)) {
    const idx = Number(key) - 1;
    return idx >= 0 && idx < choiceKeys.length ? idx : -1;
  }
  const lower = key.toLowerCase();
  const exactIdx = choiceKeys.findIndex((k) => k.toLowerCase() === lower);
  if (exactIdx >= 0) return exactIdx;
  if (/^[a-d]$/.test(lower)) {
    const positional = lower.charCodeAt(0) - 97;
    return positional >= 0 && positional < choiceKeys.length ? positional : -1;
  }
  return -1;
}
