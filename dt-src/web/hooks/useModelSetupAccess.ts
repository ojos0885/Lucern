"use client";

import { useSyncExternalStore } from "react";
import { AUTH_STATUS_UPDATED_EVENT, cachedAuthStatusSnapshot } from "@/lib/auth";
import { useRecoveryPrincipal } from "./useRecoveryPrincipal";

function subscribe(listener: () => void) {
  window.addEventListener(AUTH_STATUS_UPDATED_EVENT, listener);
  return () => window.removeEventListener(AUTH_STATUS_UPDATED_EVENT, listener);
}

export function useModelSetupAccess() {
  const owner = useRecoveryPrincipal();
  const auth = useSyncExternalStore(subscribe, cachedAuthStatusSnapshot, () => null);
  if (!owner || !auth) return null;
  if (!auth.enabled) return owner === "single-user" ? {owner, admin: true} : null;
  if (!auth.authenticated || owner !== "user:" + auth.user_id || auth.learning_policy) return null;
  return {owner, admin: auth.role === "admin" || auth.is_admin === true};
}
