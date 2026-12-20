import { apiFetch, apiUrl } from "@/lib/api";
import { invalidateClientCache, readClientCache, withClientCache } from "@/lib/client-cache";
import { readPrincipalLocal, writePrincipalLocal } from "@/lib/principal-storage";
import type { LLMSelection } from "@/features/chat/model/protocol";
import { browserStorage } from "@/shared/storage";

import { recoveryPrincipal, recoveryPrincipalVersion } from "./recovery-principal";
import { activeWorkspaceId } from "./workspace-scope";
import { MODEL_CATALOG_INVALIDATED } from "./model-catalog-events";

const LLM_OPTIONS_CACHE_KEY = "llm-options:list";
const LLM_OPTIONS_STORAGE_KEY = "lucern.llm_options.v1";
const readinessListeners = new Set<() => void>();

function catalogScope(): string {
  return "principal=" + recoveryPrincipalVersion() + ":workspace=" + activeWorkspaceId();
}

function sanitizeLLMOptionsForStorage(
  payload: LLMOptionsResponse,
): LLMOptionsResponse {
  const active =
    payload.active &&
    typeof payload.active.profile_id === "string" &&
    typeof payload.active.model_id === "string"
      ? {
          profile_id: payload.active.profile_id,
          model_id: payload.active.model_id,
        }
      : null;

  const options: LLMOption[] = Array.isArray(payload.options)
    ? payload.options
        .filter(
          (item): item is LLMOption =>
            Boolean(item) &&
            typeof item === "object" &&
            typeof item.profile_id === "string" &&
            typeof item.model_id === "string",
        )
        .map((item) => ({
          profile_id: item.profile_id,
          model_id: item.model_id,
          profile_name: String(item.profile_name ?? ""),
          model_name: String(item.model_name ?? ""),
          model: String(item.model ?? ""),
          provider: String(item.provider ?? ""),
          ...(typeof item.provider_label === "string"
            ? { provider_label: item.provider_label }
            : {}),
          ...(typeof item.supports_vision === "boolean"
            ? { supports_vision: item.supports_vision }
            : {}),
          is_active_default: Boolean(item.is_active_default),
        }))
    : [];

  return { active, options };
}

function readPersistedLLMOptions(): LLMOptionsResponse | undefined {
  if (typeof window === "undefined") return undefined;
  try {
    const raw = readPrincipalLocal(LLM_OPTIONS_STORAGE_KEY);
    if (!raw) return undefined;
    const parsed = JSON.parse(raw) as {
      v?: number;
      data?: LLMOptionsResponse;
    } | null;
    if (!parsed || parsed.v !== 1 || !parsed.data || typeof parsed.data !== "object") {
      return undefined;
    }
    const sanitized = sanitizeLLMOptionsForStorage(parsed.data);
    if (!sanitized.active && sanitized.options.length === 0) {
      return undefined;
    }
    return sanitized;
  } catch {
    return undefined;
  }
}

function writePersistedLLMOptions(payload: LLMOptionsResponse): void {
  if (typeof window === "undefined") return;
  try {
    const sanitized = sanitizeLLMOptionsForStorage(payload);
    writePrincipalLocal(
      LLM_OPTIONS_STORAGE_KEY,
      JSON.stringify({ v: 1, savedAt: Date.now(), data: sanitized }),
    );
  } catch {
    /* best-effort persistence */
  }
}

function clearPersistedLLMOptions(): void {
  if (typeof window === "undefined") return;
  try {
    const entries = browserStorage.listRaw("local", LLM_OPTIONS_STORAGE_KEY);
    for (const [key] of entries) {
      browserStorage.removeRaw("local", key);
    }
  } catch {
    /* best-effort cleanup */
  }
}

export function readCachedLLMOptions(): LLMOptionsResponse | undefined {
  const inMemory = readClientCache<LLMOptionsResponse>(LLM_OPTIONS_CACHE_KEY, {
    scope: catalogScope(),
    allowStale: true,
  });
  if (inMemory) return inMemory;
  return readPersistedLLMOptions();
}

export function configuredModelSnapshot(): boolean | null {
  const catalog = readCachedLLMOptions();
  return catalog ? catalog.options.length > 0 : null;
}

function notifyCatalogSubscribers(): void {
  for (const listener of readinessListeners) listener();
}

function refreshConfiguredModel(): void {
  void listLLMOptions().catch(() => undefined);
}

export function subscribeToConfiguredModel(listener: () => void): () => void {
  readinessListeners.add(listener);
  if (readinessListeners.size === 1) window.addEventListener("focus", refreshConfiguredModel);
  refreshConfiguredModel();
  return () => {
    readinessListeners.delete(listener);
    if (readinessListeners.size === 0) window.removeEventListener("focus", refreshConfiguredModel);
  };
}

const DEFAULT_LLM_OPTIONS_TIMEOUT_MS = 30_000;

export interface LLMOption extends Omit<LLMSelection, "reasoning_effort"> {
  profile_name: string;
  model_name: string;
  model: string;
  provider: string;
  /** Human-readable provider name from the registry ("OpenRouter"). */
  provider_label?: string;
  context_window?: number;
  reasoning_effort?: string;
  supported_reasoning_efforts?: string[];
  declared_reasoning?: boolean;
  supports_vision?: boolean;
  is_active_default: boolean;
}

export interface LLMOptionsResponse {
  active: LLMSelection | null;
  options: LLMOption[];
}

export function llmSelectionKey(selection: Pick<LLMSelection, "profile_id" | "model_id"> | null | undefined) {
  if (!selection?.profile_id || !selection.model_id) return "";
  return `${selection.profile_id}:${selection.model_id}`;
}

export function sameLLMSelection(
  a: Pick<LLMSelection, "profile_id" | "model_id"> | null | undefined,
  b: Pick<LLMSelection, "profile_id" | "model_id"> | null | undefined,
) {
  return llmSelectionKey(a) === llmSelectionKey(b);
}

/** List the configured model profiles.
 *
 *  Cached so the many consumers that need the model list (composer, model
 *  picker, capability gate, partner forms) share one round-trip instead of
 *  each firing their own on mount. Editing a profile calls
 *  ``invalidateLLMOptionsCache``; pass ``force`` to bypass the cache. */
export async function listLLMOptions(options?: {
  force?: boolean;
  timeoutMs?: number;
}): Promise<LLMOptionsResponse> {
  const scope = catalogScope();
  const cold = recoveryPrincipalVersion() === 0;
  const workspace = activeWorkspaceId();
  let loaded = false;
  const result = await withClientCache<LLMOptionsResponse>(
    LLM_OPTIONS_CACHE_KEY,
    async () => {
      const controller = new AbortController();
      const timeout = setTimeout(
        () => controller.abort(),
        options?.timeoutMs ?? DEFAULT_LLM_OPTIONS_TIMEOUT_MS,
      );
      try {
        const response = await apiFetch(apiUrl("/api/settings/llm-options"), {
          cache: "no-store",
          priority: "high",
          signal: controller.signal,
        });
        if (!response.ok) {
          throw new Error(`Failed to load LLM options: ${response.status}`);
        }
        const data = (await response.json()) as LLMOptionsResponse;
        const normalized = {
          active: data.active ?? null,
          options: Array.isArray(data.options) ? data.options : [],
        };
        loaded = true;
        return normalized;
      } finally {
        clearTimeout(timeout);
      }
    },
    { force: options?.force, scope },
  );
  if (typeof window === "undefined") return result;
  // An unowned request can overlap the initial local sign-in. The local shell
  // deliberately skips invalidation here, so join the authenticated request.
  if (cold && recoveryPrincipalVersion() === 1 && recoveryPrincipal()?.startsWith("local:") &&
      workspace === activeWorkspaceId()) {
    return listLLMOptions({ timeoutMs: options?.timeoutMs });
  }
  // The loader is not the commit point. Invalidation, a forced refresh or a
  // workspace/account switch can supersede it before response.json() resolves.
  if (scope !== catalogScope() || readClientCache(LLM_OPTIONS_CACHE_KEY, { scope }) !== result) {
    throw new DOMException("Model catalog superseded", "AbortError");
  }
  if (loaded) {
    writePersistedLLMOptions(result);
    notifyCatalogSubscribers();
  }
  return result;
}

export function invalidateLLMOptionsCache(): void {
  invalidateClientCache(LLM_OPTIONS_CACHE_KEY);
  clearPersistedLLMOptions();
  if (typeof window !== "undefined") window.dispatchEvent?.(new Event(MODEL_CATALOG_INVALIDATED));
  notifyCatalogSubscribers();
  if (readinessListeners.size) refreshConfiguredModel();
}
