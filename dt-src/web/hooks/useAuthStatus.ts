"use client";

import { useEffect, useRef, useState } from "react";
import {
  AUTH_STATUS_UPDATED_EVENT,
  cachedAuthStatusSnapshot,
  fetchAuthStatus,
  type AuthStatus,
  type FamilyProfileSummary,
} from "@/lib/auth";

export interface LearningPolicyState {
  /** Surfaces this account may open. Everything else is hidden, not a 403. */
  allowedSurfaces: string[];
}

export interface AuthStatusState {
  /** Whether auth is enabled on the backend. */
  enabled: boolean;
  /** Whether the current session is authenticated. */
  authenticated: boolean;
  /** Whether the authenticated user is an admin. */
  isAdmin: boolean;
  /** Stable account id for account-scoped browser state. */
  userId: string | null;
  /** False when the runtime status endpoint could not be reached. */
  statusAvailable: boolean;
  /** True until the first status fetch resolves. */
  loading: boolean;
  /** Whether self-hosted OIDC login is enabled on the backend. */
  oidcEnabled: boolean;
  /** Optional display label for the OIDC provider button. */
  oidcProviderLabel: string | null;
  /** Whether multiple local family learner profiles are active. */
  familyProfilesEnabled: boolean;
  /** Active family profile id in local passwordless mode. */
  activeFamilyProfileId: string | null;
  /** Available local family learner profiles. */
  familyProfiles: FamilyProfileSummary[];
  /** Whether a 4-digit guardian PIN is configured for profile mutations. */
  guardianPinSet: boolean;
  /**
   * Effective learning policy from ``GET /api/auth/status``. Null for accounts
   * without one. The shell reads ``allowedSurfaces`` so denied features are
   * absent instead of offered and then rejected (#1222).
   */
  learningPolicy: LearningPolicyState | null;
}

const INITIAL: AuthStatusState = {
  enabled: false,
  authenticated: false,
  isAdmin: false,
  userId: null,
  statusAvailable: false,
  loading: true,
  oidcEnabled: false,
  oidcProviderLabel: null,
  familyProfilesEnabled: false,
  activeFamilyProfileId: null,
  familyProfiles: [],
  guardianPinSet: false,
  learningPolicy: null,
};

function learningPolicyFromStatus(
  status: AuthStatus | null,
): LearningPolicyState | null {
  const policy = status?.learning_policy;
  if (!policy) return null;
  const surfaces = (policy.allowed_surfaces ?? ["chat", "reading"]).filter(
    (surface) => surface.trim().length > 0,
  );
  return { allowedSurfaces: surfaces.length ? surfaces : ["chat", "reading"] };
}

function statusToState(status: AuthStatus | null): AuthStatusState {
  return {
    enabled: Boolean(status?.enabled),
    authenticated: Boolean(status?.authenticated),
    isAdmin: status?.role === "admin",
    userId:
      typeof status?.user_id === "string" && status.user_id.trim()
        ? status.user_id
        : null,
    statusAvailable: status !== null,
    loading: false,
    oidcEnabled: Boolean(status?.oidc_enabled),
    oidcProviderLabel:
      typeof status?.oidc_provider_label === "string" && status.oidc_provider_label.trim()
        ? status.oidc_provider_label
        : null,
    familyProfilesEnabled: Boolean(status?.family_profiles_enabled),
    activeFamilyProfileId:
      typeof status?.active_family_profile_id === "string" &&
      status.active_family_profile_id.trim()
        ? status.active_family_profile_id
        : null,
    familyProfiles: Array.isArray(status?.family_profiles)
      ? status.family_profiles
      : [],
    guardianPinSet: Boolean(status?.guardian_pin_set),
    learningPolicy: learningPolicyFromStatus(status),
  };
}

/**
 * Resolve auth state at runtime from the backend (`/api/auth/status`).
 *
 * The frontend bundle is URL- and auth-agnostic (see web/lib/api.ts): the auth
 * toggle is a runtime setting read from `data/user/settings/auth.json`, never
 * baked into the build. Components that need to know whether auth is on — to
 * show the Sign-out / Admin affordances — use this hook instead of a build-time
 * constant, so it works identically on Docker (read-only rootfs), the PyPI
 * `deeptutor start` launcher, and source dev.
 */
function loadAuthStatus(): Promise<AuthStatusState> {
  return fetchAuthStatus().then(statusToState);
}

export function useAuthStatus(): AuthStatusState {
  const [state, setState] = useState<AuthStatusState>(INITIAL);
  const inFlightRef = useRef(false);
  const pendingRefreshRef = useRef(false);

  useEffect(() => {
    let alive = true;
    const refresh = () => {
      if (inFlightRef.current) {
        pendingRefreshRef.current = true;
        return;
      }
      inFlightRef.current = true;
      pendingRefreshRef.current = false;
      loadAuthStatus()
        .then((next) => {
          if (!alive || pendingRefreshRef.current) return;
          setState(next);
        })
        .finally(() => {
          inFlightRef.current = false;
          if (alive && pendingRefreshRef.current) {
            pendingRefreshRef.current = false;
            refresh();
          }
        });
    };

    refresh();

    const onUpdated = () => {
      if (!alive) return;
      const snapshot = cachedAuthStatusSnapshot();
      if (snapshot !== null) {
        pendingRefreshRef.current = false;
        setState(statusToState(snapshot));
        return;
      }
      refresh();
    };

    if (typeof window !== "undefined") {
      window.addEventListener(AUTH_STATUS_UPDATED_EVENT, onUpdated);
    }
    return () => {
      alive = false;
      if (typeof window !== "undefined") {
        window.removeEventListener(AUTH_STATUS_UPDATED_EVENT, onUpdated);
      }
    };
  }, []);

  return state;
}
