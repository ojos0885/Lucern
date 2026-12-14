"use client";

import * as feedbackExperience from "./feedback-experience";

const activeTimers = new WeakMap<Element, ReturnType<typeof setTimeout>>();

function isKeycapEchoAllowed(): boolean {
  try {
    const fn = feedbackExperience.getKeycapEchoEnabled;
    return typeof fn === "function" ? fn() : true;
  } catch {
    return true;
  }
}

/**
 * Briefly mark a target control or `<kbd>` badge with `[data-key-pressed="true"]`
 * (95ms) so keyboard-triggered actions share the same physical depression
 * feedback as pointer clicks. Under `prefers-reduced-motion: reduce`, CSS keeps
 * the subtle tint/border confirmation while suppressing scale/translate motion.
 */
export function flashKeycapEcho(
  target: string | Element | null | undefined,
  durationMs = 95,
): boolean {
  if (typeof document === "undefined" || !target) return false;
  if (!isKeycapEchoAllowed()) return false;

  let el: Element | null = null;
  try {
    el = typeof target === "string" ? document.querySelector(target) : target;
  } catch {
    return false;
  }
  if (!el) return false;

  const prevTimer = activeTimers.get(el);
  if (prevTimer !== undefined) {
    clearTimeout(prevTimer);
  }

  el.setAttribute("data-key-pressed", "true");
  const timer = setTimeout(() => {
    activeTimers.delete(el!);
    el?.removeAttribute("data-key-pressed");
  }, Math.max(40, durationMs));
  if (typeof (timer as unknown as { unref?: () => void }).unref === "function") {
    (timer as unknown as { unref: () => void }).unref();
  }
  activeTimers.set(el, timer);
  return true;
}
