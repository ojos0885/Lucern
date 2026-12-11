/**
 * Principal-scoped localStorage helpers (RT-10 / RT-28b).
 *
 * Prevents multi-user leakage on shared browsers:
 * - Authenticated multi-user accounts (`user:<id>`) read & write strictly inside
 *   `<baseKey>::user:<id>` and never fall back to unscoped legacy keys.
 * - Single-user local deployments (`single-user`) migrate seamlessly by falling
 *   back to the legacy unscoped key on read while writing only to the scoped key.
 * - Explicitly signed-out sessions (`principal === null` after auth status has
 *   resolved, i.e. `recoveryPrincipalVersion() > 0`) neither read nor write.
 */

import { recoveryPrincipal, recoveryPrincipalVersion } from "@/lib/recovery-principal";
import { browserStorage } from "@/shared/storage";

export function principalStorageKey(baseKey: string): string | null {
  const principal = recoveryPrincipal();
  if (principal) {
    return `${baseKey}::${principal}`;
  }
  if (recoveryPrincipalVersion() > 0) {
    return null;
  }
  return `${baseKey}::single-user`;
}

export function readPrincipalLocal(baseKey: string): string | null {
  const principal = recoveryPrincipal();
  if (principal && principal.startsWith("user:")) {
    return browserStorage.readRaw("local", `${baseKey}::${principal}`);
  }
  if (principal === null && recoveryPrincipalVersion() > 0) {
    return null;
  }
  const scoped = browserStorage.readRaw("local", `${baseKey}::single-user`);
  if (scoped !== null) return scoped;
  return browserStorage.readRaw("local", baseKey);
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
