"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";

import type { Capability } from "@/lib/capability-routes";
import { fetchAuthStatus } from "@/lib/auth";
import { MODEL_CATALOG_INVALIDATED } from "@/lib/model-catalog-events";
import { listLLMOptions } from "@/lib/llm-options";
import { subscribeFocusRevalidate } from "@/lib/focus-revalidate";
import { RECOVERY_PRINCIPAL_CHANGED, recoveryPrincipalVersion } from "@/lib/recovery-principal";

type CapabilityAccessValue = {
  /** True until the first access probe resolves. */
  loading: boolean;
  /** Admins manage the catalog directly and are never gated. */
  isAdmin: boolean;
  /** Whether the current user has at least one usable LLM model. */
  hasLlm: boolean;
  /** Whether the current user may use a gated capability. */
  has: (capability: Capability) => boolean;
  /** Re-probe access (used on tab focus to pick up mid-session grant changes). */
  refresh: () => Promise<void>;
};

// Default value keeps the hook safe outside a provider (e.g. shared components
// rendered in the admin tree): everything reads as available, and the backend
// remains the real enforcement boundary.
const DEFAULT_VALUE: CapabilityAccessValue = {
  loading: false,
  isAdmin: true,
  hasLlm: true,
  has: () => true,
  refresh: async () => {},
};

const CapabilityAccessContext =
  createContext<CapabilityAccessValue>(DEFAULT_VALUE);

export function useCapabilityAccess(): CapabilityAccessValue {
  return useContext(CapabilityAccessContext);
}

export function CapabilityAccessProvider({
  children,
}: {
  children: ReactNode;
}) {
  // Optimistic until the first probe resolves so we never flash a locked UI
  // (admins and users-with-access stay unlocked; the backend enforces anyway).
  const [isAdmin, setIsAdmin] = useState(true);
  const [hasLlm, setHasLlm] = useState(true);
  const [loading, setLoading] = useState(true);
  const latestProbe = useRef(0);

  const refresh = useCallback(async (force = true) => {
    const probe = ++latestProbe.current;
    try {
      const status = await fetchAuthStatus({ force });
      if (!status || probe !== latestProbe.current) return;
      const ownerVersion = recoveryPrincipalVersion();
      if (status.enabled && !status.authenticated) {
        setIsAdmin(false);
        setHasLlm(false);
        return;
      }
      if (!status.enabled || status.is_admin || status.role === "admin") {
        setIsAdmin(true);
        setHasLlm(true);
        return;
      }
      setIsAdmin(false);
      // Non-admins: their grant-filtered LLM options decide access.
      const { options } = await listLLMOptions({ force });
      if (probe !== latestProbe.current || ownerVersion !== recoveryPrincipalVersion()) return;
      setHasLlm(options.length > 0);
    } catch {
      // Keep last known state; the backend still enforces access on every call.
    } finally {
      if (probe === latestProbe.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh(false);
    const onPrincipalChange = () => {
      setIsAdmin(false);
      setHasLlm(false);
      setLoading(false);
      void refresh();
    };
    const onModelsChange = () => { void refresh(false); };
    window.addEventListener(MODEL_CATALOG_INVALIDATED, onModelsChange);
    window.addEventListener(RECOVERY_PRINCIPAL_CHANGED, onPrincipalChange);
    return () => {
      latestProbe.current += 1;
      window.removeEventListener(MODEL_CATALOG_INVALIDATED, onModelsChange);
      window.removeEventListener(RECOVERY_PRINCIPAL_CHANGED, onPrincipalChange);
    };
  }, [refresh]);

  // Re-check when the user returns to the tab, governed by the shared focus
  // revalidation cooldown so Alt-Tab bursts do not stampede the backend.
  useEffect(() => {
    return subscribeFocusRevalidate("capability-access", () => refresh(), {
      cooldownMs: 120_000,
    });
  }, [refresh]);

  const has = useCallback(
    (_capability: Capability): boolean => {
      // Only LLM is gated today. Admins and the pre-load window are never gated.
      if (isAdmin || loading) return true;
      return hasLlm;
    },
    [isAdmin, loading, hasLlm],
  );

  return (
    <CapabilityAccessContext.Provider
      value={{ loading, isAdmin, hasLlm, has, refresh }}
    >
      {children}
    </CapabilityAccessContext.Provider>
  );
}
