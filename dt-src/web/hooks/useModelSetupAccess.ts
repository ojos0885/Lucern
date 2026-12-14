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
  if (!auth.enabled) {
    if (!auth.authenticated || auth.learning_policy) return null;
    const id = auth.user_id?.trim();
    const expectedLocalOwner = id ? `local:${encodeURIComponent(id)}` : null;
    const isLocalOwner =
      owner === "single-user" ||
      (expectedLocalOwner !== null && owner === expectedLocalOwner);
    if (!isLocalOwner) return null;
    return { owner, admin: auth.role === "admin" || auth.is_admin !== false };
  }
  const userId = auth.user_id?.trim();
  if (
    !auth.authenticated ||
    !userId ||
    (owner !== `user:${userId}` && owner !== `user:${encodeURIComponent(userId)}`) ||
    auth.learning_policy
  ) {
    return null;
  }
  return { owner, admin: auth.role === "admin" || auth.is_admin === true };
}
