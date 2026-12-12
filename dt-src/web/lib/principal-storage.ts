/** Private keys are bound to the server identity and this tab's workspace.
 * Unowned single-user data is left in place, never migrated by inference. */
import { legacyLocalPreferences, recoveryPrincipal } from "@/lib/recovery-principal";
import { activeWorkspaceId } from "@/lib/workspace-scope";
import { browserStorage } from "@/shared/storage";

export function principalStorageKey(baseKey: string): string | null {
  const owner = recoveryPrincipal();
  return owner ? `${baseKey}::${owner}::workspace:${encodeURIComponent(activeWorkspaceId())}` : null;
}

export function readPrincipalLocal(baseKey: string): string | null {
  const key = principalStorageKey(baseKey);
  if (key) return browserStorage.readRaw("local", key);
  // RT-10 retained one unscoped, read-only display preference for old servers.
  if (legacyLocalPreferences() && baseKey === "dt.examTriage.prefs") {
    return browserStorage.readRaw("local", baseKey);
  }
  return null;
}

export function writePrincipalLocal(baseKey: string, value: string): void {
  const key = principalStorageKey(baseKey);
  if (!key) return;
  browserStorage.writeRaw("local", key, value);
}

export function removePrincipalLocal(baseKey: string): void {
  const key = principalStorageKey(baseKey);
  if (!key) return;
  browserStorage.removeRaw("local", key);
}
