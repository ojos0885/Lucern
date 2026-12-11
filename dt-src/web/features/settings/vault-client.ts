import { requestJson } from "@/shared/api/client";

import type { SchemaVaultStatus } from "@/contracts/generated/components";

export type VaultStatus = SchemaVaultStatus;

export type VaultOperation = "unlock" | "passphrase" | "reset" | "retry";

interface VaultBridge {
  vaultUnlock: (options: { passphrase?: string; retryKeychain?: boolean }) => Promise<unknown>;
  vaultSetupPassphrase: (options: { passphrase: string }) => Promise<unknown>;
  vaultReset: (options: { confirmed: true; expected_kid: string; passphrase: string }) => Promise<unknown>;
}

export function desktopVault(): VaultBridge | undefined {
  if (typeof window === "undefined") return;
  const bridge = (window as Window & { deeptutorDesktop?: Partial<VaultBridge> }).deeptutorDesktop;
  if (bridge?.vaultUnlock && bridge.vaultSetupPassphrase && bridge.vaultReset) return bridge as VaultBridge;
}

export function readVaultStatus(signal?: AbortSignal): Promise<VaultStatus> {
  return requestJson("/api/settings/vault/status", { cache: "no-store", scope: "settings", signal });
}

export async function changeVault(operation: VaultOperation, passphrase: string, kid: string | null) {
  const bridge = desktopVault();
  if (operation === "retry") {
    if (!bridge) throw new Error("vault_keychain_unavailable");
    await bridge.vaultUnlock({ retryKeychain: true });
  } else {
    if (operation === "reset" && !kid) throw new Error("vault_missing_key_id");
    const reset = { confirmed: true as const, expected_kid: kid ?? "", passphrase };
    if (bridge) {
      if (operation === "reset") await bridge.vaultReset(reset);
      else if (operation === "passphrase") await bridge.vaultSetupPassphrase({ passphrase });
      else await bridge.vaultUnlock({ passphrase });
    } else {
      return requestJson<VaultStatus>(`/api/settings/vault/${operation}`, {
        scope: "settings",
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(operation === "reset" ? reset : { passphrase }),
        cache: "no-store",
      });
    }
  }
  return readVaultStatus();
}
