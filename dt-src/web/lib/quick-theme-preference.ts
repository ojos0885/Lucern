import { apiFetch, apiUrl } from "@/lib/api";
import { recoveryPrincipalVersion } from "@/lib/recovery-principal";
import { setTheme, type RevealOrigin, type ThemePreference } from "@/lib/theme";

export interface PersistUiImmediateResult {
  ok: boolean;
  aborted?: boolean;
  data?: Record<string, unknown>;
}

let pendingWrite: Promise<PersistUiImmediateResult> | undefined;

export function hasPendingQuickThemeSave(): boolean {
  return pendingWrite !== undefined;
}

/**
 * Serialize minimal UI preference deltas per account so rapid clicks across
 * theme, language, typography, and code-block toggles persist immediately in
 * selection order without ever clobbering sibling fields or crossing accounts.
 */
export function persistUiImmediate(
  patch: Record<string, unknown>,
  options?: { keepalive?: boolean; skipAuthRedirect?: boolean },
): Promise<PersistUiImmediateResult> {
  const keys = Object.keys(patch);
  if (keys.length === 0) return Promise.resolve({ ok: true });

  const accountVersion = recoveryPrincipalVersion();
  const save = async (): Promise<PersistUiImmediateResult> => {
    if (accountVersion !== recoveryPrincipalVersion()) {
      return { ok: false, aborted: true };
    }
    try {
      const response = await apiFetch(apiUrl("/api/settings/ui"), {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(patch),
        keepalive: options?.keepalive ?? true,
        skipAuthRedirect: options?.skipAuthRedirect ?? true,
      });
      if (!response || !response.ok) return { ok: false };
      let data: Record<string, unknown> | undefined;
      try {
        const parsed = await response.json();
        if (parsed && typeof parsed === "object") {
          data = parsed as Record<string, unknown>;
        }
      } catch {
        // 204 or non-JSON body is fine.
      }
      return { ok: true, data };
    } catch {
      return { ok: false };
    }
  };

  const write = pendingWrite ? pendingWrite.then(save, save) : save();
  pendingWrite = write;
  void write.then(() => {
    if (pendingWrite === write) pendingWrite = undefined;
  });
  return write;
}

/** Paint immediately while keeping this account's server writes in selection order. */
export function chooseQuickTheme(theme: ThemePreference, origin?: RevealOrigin): void {
  setTheme(theme, origin);
  void persistUiImmediate({ theme }, { keepalive: true, skipAuthRedirect: true });
}

/** Test-only helper to clear the write queue between isolated unit specs. */
export function resetQuickUiWriteQueueForTest(): void {
  pendingWrite = undefined;
}
