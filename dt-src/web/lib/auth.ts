import { invalidateLLMOptionsCache, listLLMOptions } from "./llm-options";
import { MODEL_CATALOG_INVALIDATED } from "./model-catalog-events";
import { clearTranscriptCache } from "./transcript-cache";
import { invalidateClientCache } from "./client-cache";
import { apiRequest } from "@/shared/api/typed-client";
import { browserStorage } from "@/shared/storage";
import { apiFetch, apiUrl, setRuntimeAuthEnabled } from "@/lib/api";
import {
  recoveryPrincipal,
  recoveryPrincipalVersion,
  updateRecoveryPrincipal,
} from "@/lib/recovery-principal";

// Auth state is resolved at runtime from the backend (`/api/auth/status`),
// not from a build-time/env constant: the browser bundle never sees
// `DEEPTUTOR_AUTH_ENABLED` (not a `NEXT_PUBLIC_` var), and auth is runtime
// config that must not be baked into the bundle. Components observe it via the
// `useAuthStatus` hook (web/hooks/useAuthStatus.ts); `apiFetch`'s redirect gate
// is driven by `setRuntimeAuthEnabled`, which `fetchAuthStatus` calls below.

export interface FamilyProfileSummary {
  id: string;
  name: string;
  grade_band: string;
  avatar_color: string;
  is_default: boolean;
}

export interface AuthStatus {
  enabled: boolean;
  authenticated: boolean;
  user_id?: string;
  username?: string;
  role?: string;
  is_admin?: boolean;
  /** Server-side account preset; null for identities without a local account. */
  preset?: "standard" | "learner" | "custom" | null;
  /** Avatar marker: "", "icon:<name>:<color>", or "img:<version>". */
  avatar?: string;
  oidc_enabled?: boolean;
  oidc_provider_label?: string | null;
  family_profiles_enabled?: boolean;
  active_family_profile_id?: string | null;
  family_profiles?: FamilyProfileSummary[] | null;
  guardian_pin_set?: boolean;
  learning_policy?: {
    age_band: string;
    locked_persona: string;
    allowed_capabilities: string[];
    default_capability: string;
    allowed_surfaces?: string[];
    reading?: {
      allow_upload: boolean;
      material_ids: string[];
      extensions: string[];
    };
  } | null;
}

const AUTH_STATUS_CACHE_MS = 5_000;
const AUTH_BOUNDARY_KEY = "deeptutor.authBoundary";
export const AUTH_STATUS_UPDATED_EVENT = "deeptutor:auth-status-updated";
let authGeneration = 0;
let boundaryListenerInstalled = false;
let authStatusRequest: Promise<AuthStatus | null> | null = null;
let cachedAuthStatus: { value: AuthStatus | null; expiresAt: number } | null =
  null;

/** Synchronous read-only snapshot of the most recently fetched auth status. */
export function cachedAuthStatusSnapshot(): AuthStatus | null {
  return cachedAuthStatus?.value ?? null;
}

export function invalidateAuthStatusCache(): void {
  clearTranscriptCache();
  invalidateClientCache("navigation:");
  invalidateClientCache("workspaces:");
  authGeneration += 1;
  authStatusRequest = null;
  cachedAuthStatus = null;
  updateRecoveryPrincipal(null);
  invalidateLLMOptionsCache();
  if (typeof window !== "undefined") {
    window.dispatchEvent(new Event(AUTH_STATUS_UPDATED_EVENT));
  }
}

export function notifyAuthPrincipalChanged(): void {
  invalidateAuthStatusCache();
  broadcastAuthBoundary();
}

function broadcastAuthBoundary(): void {
  // Notify other tabs to re-check the server, never convey/trust a principal
  // through shared browser storage. No private recovery records are deleted.
  if (typeof window === "undefined") return;
  try { browserStorage.writeRaw("local", AUTH_BOUNDARY_KEY, `${Date.now()}:${Math.random()}`); }
  catch { /* Storage may be unavailable; this tab still fails closed. */ }
}

function listenForAuthBoundary(): void {
  if (boundaryListenerInstalled || typeof window === "undefined") return;
  boundaryListenerInstalled = true;
  window.addEventListener("storage", (event) => {
    if (event.key !== AUTH_BOUNDARY_KEY) return;
    invalidateAuthStatusCache();
    void fetchAuthStatus();
  });
}

/**
 * Call the backend to check whether the current session is authenticated.
 * Returns null on network error so callers can decide how to handle it.
 */
export function fetchAuthStatus({ force = false } = {}): Promise<AuthStatus | null> {
  listenForAuthBoundary();
  if (!force && !authStatusRequest && cachedAuthStatus && cachedAuthStatus.expiresAt > Date.now()) {
    return Promise.resolve(cachedAuthStatus.value);
  }
  if (!authStatusRequest) {
    const generation = authGeneration;
    const request = (async () => {
      try {
        const status = await apiRequest("get", "/api/auth/status");
        const raw = status as typeof status & Partial<AuthStatus>;
        const policy = status.learning_policy;
        return {
          ...status,
          user_id: status.user_id ?? undefined,
          username: status.username ?? undefined,
          role: status.role ?? undefined,
          oidc_enabled: Boolean(raw.oidc_enabled),
          oidc_provider_label:
            typeof raw.oidc_provider_label === "string"
              ? raw.oidc_provider_label
              : null,
          family_profiles_enabled: Boolean(raw.family_profiles_enabled),
          active_family_profile_id:
            typeof raw.active_family_profile_id === "string"
              ? raw.active_family_profile_id
              : null,
          family_profiles: Array.isArray(raw.family_profiles)
            ? raw.family_profiles
            : [],
          guardian_pin_set: Boolean(raw.guardian_pin_set),
          learning_policy: policy ? {
            ...policy,
            age_band: policy.age_band ?? "",
            locked_persona: policy.locked_persona ?? "",
            allowed_capabilities: policy.allowed_capabilities ?? [],
            default_capability: policy.default_capability ?? "chat",
          } : null,
        } satisfies AuthStatus;
      } catch {
        return null;
      }
    })()
      .then((status) => {
        if (generation !== authGeneration) return null;
        if (status !== null) setRuntimeAuthEnabled(Boolean(status.enabled));
        const previousVersion = recoveryPrincipalVersion();
        const previousPrincipal = recoveryPrincipal();
        updateRecoveryPrincipal(status);
        cachedAuthStatus = {
          value: status,
          // Retry unavailable backends quickly; stable answers can be shared
          // across the shell and Settings providers for one navigation.
          expiresAt: Date.now() + (status === null ? 1_000 : AUTH_STATUS_CACHE_MS),
        };
        const nextPrincipal = recoveryPrincipal();
        const principalChanged =
          previousVersion !== recoveryPrincipalVersion() &&
          previousPrincipal !== nextPrincipal;
        if (principalChanged) {
          if (
            previousVersion === 0 &&
            (nextPrincipal === "single-user" || nextPrincipal?.startsWith("local:"))
          ) {
            // Cold-boot hydration to single-user/local keeps cached llm options intact
            // so cached /chat renders skip the startup skeleton without re-invalidating.
          } else if (previousVersion === 0 && nextPrincipal?.startsWith("user:")) {
            // Clear only any cold-start fallback in memory without wiping user:<id>'s persisted cache.
            invalidateClientCache("llm-options:list");
            if (typeof window !== "undefined") {
              window.dispatchEvent(new Event(MODEL_CATALOG_INVALIDATED));
            }
          } else {
            invalidateLLMOptionsCache();
          }
        }
        // Start the desktop composer request as soon as the local identity
        // is known, ahead of background panels. The picker joins this flight.
        if (previousVersion === 0 && nextPrincipal?.startsWith("local:") &&
            typeof window !== "undefined" && "deeptutorDesktop" in window &&
            /^\/chat(?:\/|$)/.test(window.location.pathname)) {
          void listLLMOptions().catch(() => undefined);
        }
        if (typeof window !== "undefined") {
          window.dispatchEvent(new Event(AUTH_STATUS_UPDATED_EVENT));
        }
        return status;
      })
      .finally(() => {
        if (authStatusRequest === request) authStatusRequest = null;
      });
    authStatusRequest = request;
  }
  return authStatusRequest;
}

/**
 * POST credentials to the backend. Returns true on success.
 */
export async function login(
  username: string,
  password: string,
): Promise<{ ok: boolean; error?: string; mustChangePassword?: boolean }> {
  try {
    const res = await apiFetch(apiUrl("/api/auth/login"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password }),
      // A 401 here means "wrong credentials", not an expired session — handle it
      // inline as a form error instead of triggering the global login redirect.
      skipAuthRedirect: true,
    });

    if (res.ok) {
      const data = (await res.json().catch(() => ({}))) as {
        must_change_password?: boolean;
      };
      invalidateAuthStatusCache();
      broadcastAuthBoundary();
      return { ok: true, mustChangePassword: Boolean(data.must_change_password) };
    }

    const data = await res.json().catch(() => ({}));
    return { ok: false, error: extractDetail(data.detail) ?? "Login failed" };
  } catch {
    return { ok: false, error: "Could not reach the server" };
  }
}

/**
 * Normalise a FastAPI error detail to a plain string.
 * FastAPI can return detail as a string (HTTPException) or as an array of
 * validation error objects (422 Unprocessable Entity).
 */
function extractDetail(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.length > 0) {
    const first = detail[0];
    if (typeof first === "object" && first !== null && "msg" in first)
      return String((first as { msg: unknown }).msg);
  }
  return "Request failed";
}

/**
 * Register a new account. The first user to register becomes admin.
 */
export async function register(
  username: string,
  password: string,
): Promise<{
  ok: boolean;
  role?: string;
  is_first_user?: boolean;
  error?: string;
}> {
  try {
    const res = await apiFetch(apiUrl("/api/auth/register"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password }),
      // Registration validation failures (e.g. 400/401) should surface inline
      // rather than bounce the user through the global login redirect.
      skipAuthRedirect: true,
    });

    const data = await res.json().catch(() => ({}));
    if (res.ok) {
      invalidateAuthStatusCache();
      broadcastAuthBoundary();
      return { ok: true, role: data.role, is_first_user: data.is_first_user };
    }
    return { ok: false, error: extractDetail(data.detail) };
  } catch {
    return { ok: false, error: "Could not reach the server" };
  }
}

/**
 * Check whether the user store is empty (first user will become admin).
 */
export async function checkIsFirstUser(): Promise<boolean> {
  try {
    const res = await apiFetch(apiUrl("/api/auth/is_first_user"));
    if (!res.ok) return false;
    const data = await res.json();
    return Boolean(data.is_first_user);
  } catch {
    return false;
  }
}

/**
 * POST to the logout endpoint to clear the session cookie.
 */
export async function logout(): Promise<void> {
  invalidateAuthStatusCache();
  try {
    await apiFetch(apiUrl("/api/auth/logout"), {
      method: "POST",
    });
  } catch {
    // Ignore — we'll redirect regardless
  } finally {
    invalidateAuthStatusCache();
    broadcastAuthBoundary();
  }
}
