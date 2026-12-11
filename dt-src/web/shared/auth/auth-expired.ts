/**
 * What happens when the session cookie stops being accepted mid-use.
 *
 * The old behaviour was a hard `location.href = /login?next=…` from inside the
 * fetch wrapper: correct about *why*, wrong about *how*. A reload throws away
 * the page the user was on, and nothing on the login page can tell them that
 * the message they just typed never left the tab.
 *
 * Now: mark the attempt (a small localStorage marker), raise a persistent toast
 * whose action is the way in, and leave the tab alone until the user clicks —
 * the in-flight promise still never settles, exactly as before, so callers do
 * not start rendering errors for a request that is merely unauthenticated.
 *
 * On the next page load after signing in, the toast viewport notices the marker
 * and offers the second half: "resend". `chat-retry-bridge` decides whether the
 * current page can do it or the user should be sent back to the conversation.
 */

import i18n from "i18next";
import { notify } from "@/lib/notifications";
import { browserStorage } from "@/shared/storage";
import { browserReturnPath, loginHref } from "./return-url";

export interface AuthResume {
  returnPath: string;
  at: number;
}

const RESUME_KEY = "dt.auth.resume";

/**
 * A 401 has no "one request" to blame: the session list, the outline, the
 * reading catalogue all fire at once and each of them hits the same expired
 * cookie. One toast per page, not one per fetch.
 */
let expiryNotified = false;
/** A login detour older than this is stale enough to forget. */
const MAX_AGE_MS = 60 * 60 * 1000;

export function markAuthExpired(returnPath: string): void {
  if (typeof window === "undefined") return;
  try {
    const resume: AuthResume = { returnPath, at: Date.now() };
    browserStorage.writeRaw("local", RESUME_KEY, JSON.stringify(resume));
  } catch {
    /* private mode / quota — the toast below still explains what to do */
  }
}

export function readAuthResume(): AuthResume | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = browserStorage.readRaw("local", RESUME_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<AuthResume>;
    if (typeof parsed?.returnPath !== "string" || typeof parsed?.at !== "number") {
      return null;
    }
    if (Date.now() - parsed.at > MAX_AGE_MS) return null;
    return { returnPath: parsed.returnPath, at: parsed.at };
  } catch {
    return null;
  }
}

export function clearAuthResume(): void {
  if (typeof window === "undefined") return;
  try {
    browserStorage.removeRaw("local", RESUME_KEY);
  } catch {
    /* ignore */
  }
}

/**
 * Called by `apiFetch` / `expectJson` on a 401. Returns a promise that never
 * settles, so the caller stops exactly here (same contract as the old
 * redirect).
 */
export function handleAuthExpired(): Promise<never> {
  const returnPath = browserReturnPath(window.location);
  markAuthExpired(returnPath);
  const target = loginHref(returnPath);
  if (expiryNotified) return new Promise<never>(() => {});
  expiryNotified = true;
  notify(i18n.t("Your session has expired. Sign in again to resend your message."), {
    tone: "error",
    action: {
      label: i18n.t("Sign in again"),
      onClick: () => {
        window.location.href = target;
      },
    },
  });
  return new Promise<never>(() => {});
}
