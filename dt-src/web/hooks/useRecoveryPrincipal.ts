"use client";
import { useSyncExternalStore } from 'react';
import { recoveryPrincipal, RECOVERY_PRINCIPAL_CHANGED } from '@/lib/recovery-principal';
const subscribe = (listener: () => void) => {
  window.addEventListener(RECOVERY_PRINCIPAL_CHANGED, listener);
  return () => window.removeEventListener(RECOVERY_PRINCIPAL_CHANGED, listener);
};
const serverSnapshot = () => null;
export function useRecoveryPrincipal() {
  return useSyncExternalStore(subscribe, recoveryPrincipal, serverSnapshot);
}
