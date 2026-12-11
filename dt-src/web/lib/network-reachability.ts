import { RECOVERY_PRINCIPAL_CHANGED, recoveryPrincipalVersion } from "./recovery-principal";

const changed = "lucern:international-network-failure";
let affectedPrincipal: number | null = null;

export function reportInternationalNetworkFailure(): void {
  if (typeof window === "undefined") return;
  affectedPrincipal = recoveryPrincipalVersion();
  window.dispatchEvent(new Event(changed));
}

export function internationalNetworkFailed(): boolean {
  return affectedPrincipal === recoveryPrincipalVersion();
}

export function subscribeToNetworkFailure(notify: () => void): () => void {
  window.addEventListener(changed, notify);
  window.addEventListener(RECOVERY_PRINCIPAL_CHANGED, notify);
  return () => {
    window.removeEventListener(changed, notify);
    window.removeEventListener(RECOVERY_PRINCIPAL_CHANGED, notify);
  };
}
