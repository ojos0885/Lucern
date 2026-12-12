/** Recovery ownership comes only from a resolved server authentication status. */
export const RECOVERY_PRINCIPAL_CHANGED = "deeptutor:recovery-principal-changed";
export const BEFORE_FAMILY_CHANGE = "deeptutor:before-family-change";
let principal: string | null = null;
let version = 0;
let switching = false;
let legacyLocal = false;

export function recoveryPrincipalVersion(): number { return version; }
export function recoveryPrincipal(): string | null { return principal; }
export function legacyLocalPreferences(): boolean { return legacyLocal; }

export function subscribeRecoveryPrincipal(listener: () => void) {
  window.addEventListener(RECOVERY_PRINCIPAL_CHANGED, listener);
  return () => window.removeEventListener(RECOVERY_PRINCIPAL_CHANGED, listener);
}

function publish(next: string | null, force = false) {
  if (!force && next === principal) return;
  version += 1;
  principal = next;
  if (typeof window !== "undefined") window.dispatchEvent(new Event(RECOVERY_PRINCIPAL_CHANGED));
}

export function updateRecoveryPrincipal(status: {
  enabled: boolean; authenticated: boolean; user_id?: string;
  active_family_profile_id?: string | null;
} | null): void {
  if (switching) return;
  // Old local servers had no identity fields. This is never a draft owner.
  legacyLocal = status?.enabled === false && status.authenticated === false &&
    !("user_id" in status) && !("active_family_profile_id" in status);
  const id = status?.user_id?.trim();
  if (!id || !status?.authenticated || typeof status.enabled !== "boolean" ||
      (!status.enabled && status.active_family_profile_id && status.active_family_profile_id !== id)) {
    publish(null);
    return;
  }
  publish((status.enabled ? "user:" : "local:") + encodeURIComponent(id));
}

/** Fence pending saves before the server may change the HttpOnly cookie.
 * Neither a late status request nor an ambiguous network failure may restore
 * the prior owner. The existing auth client rechecks the actual cookie. */
export async function changeFamilyPrincipal(change: () => Promise<unknown>, onFailure: () => void): Promise<void> {
  if (switching) return;
  switching = true;
  let started = false;
  try {
    if (principal && typeof window !== "undefined") {
      const pending: Promise<void>[] = [];
      window.dispatchEvent(new CustomEvent(BEFORE_FAMILY_CHANGE, { detail: pending }));
      if (pending.length) await Promise.all(pending);
    }
    started = true;
    legacyLocal = false;
    publish(null, true);
    // The family client already broadcasts a successful cookie change.
    await change();
  } catch (error) {
    if (started) onFailure();
    throw error;
  } finally {
    switching = false;
  }
}
