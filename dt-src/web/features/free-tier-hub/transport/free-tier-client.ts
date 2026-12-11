import { apiRequest, type ResponseData } from "@/shared/api/typed-client";

export interface FreeTierRequestOptions {
  signal?: AbortSignal;
  workspaceId?: string;
}

export interface FreeTierCatalogItem {
  id: string;
  name_zh: string;
  name_en: string;
  region: "domestic" | "international";
  tier_kind: "permanent_free_model" | "starter_credits" | "low_cost_paid";
  binding: string;
  base_url: string;
  recommended_model: string;
  portal_url: string;
  pricing_url: string;
  model_url: string;
  sources_verified_on: string;
  cn_direct: boolean;
  free_tier: boolean;
  badge_zh: string;
  badge_en: string;
  cost_hint_zh: string;
  cost_hint_en: string;
  requires_credit_card: boolean;
  oauth_pkce_supported: boolean;
  quota_summary_zh: string;
  quota_summary_en: string;
  setup_minutes: number;
  channel_priority: number;
}

export interface FreeTierReadinessSnapshot {
  llm_configured: boolean;
  zero_key_ready: boolean;
  beginner_cloud_providers: FreeTierCatalogItem[];
}

export type OpenRouterOAuthStartResponse = ResponseData<
  "post",
  "/api/settings/oauth/openrouter/start"
>;

export type OpenRouterOAuthStatusResponse = ResponseData<
  "get",
  "/api/settings/oauth/openrouter/status"
>;

export type OpenRouterOAuthCompleteResponse = ResponseData<
  "post",
  "/api/settings/oauth/openrouter/complete"
>;

export type SilentLocalDiscoveryResponse = ResponseData<
  "get",
  "/api/settings/local-runtimes/silent-discovery"
>;

export type SilentLocalDiscoveryRuntimeItem =
  SilentLocalDiscoveryResponse["runtimes"][number];

export type RoutingPolicySnapshot = ResponseData<"get", "/api/routing/policy">;
export type RoutingStrategy = RoutingPolicySnapshot["strategy"];
export type RoutingTier = NonNullable<RoutingPolicySnapshot["tasks"]>[string];

export interface SetupShortcodeEncodePayload {
  mode: "key" | "lan_proxy";
  pin: string;
  provider: string;
  model: string;
  base_url?: string;
  api_key?: string;
  daily_soft_cap?: number;
  expires_in_days?: number;
  allowed_models?: string[];
}

export type SetupShortcodeEncodeResponse = ResponseData<
  "post",
  "/api/setup-shortcode/encode"
>;

export interface SetupShortcodePreviewPayload {
  raw_code: string;
  pin: string;
}

export type SetupShortcodePreviewResponse = ResponseData<
  "post",
  "/api/setup-shortcode/preview"
>;

export interface SetupShortcodeApplyPayload {
  raw_code: string;
  pin: string;
  activate?: boolean;
}

export type SetupShortcodeApplyResponse = ResponseData<
  "post",
  "/api/setup-shortcode/apply"
>;

export interface CreateFamilyProxySessionPayload {
  device_hint?: string;
  ttl_seconds?: number;
  allowed_models?: string[];
  daily_req_limit?: number;
  daily_token_limit?: number;
  expires_in_hours?: number;
}

export type FamilyProxySessionResponse = ResponseData<
  "post",
  "/api/lan-pairing/sessions"
>;

export interface LanPairedDeviceItem {
  device_id: string;
  device_name: string;
  scope: string;
  active: boolean;
  created_at: string;
  last_seen_at: string;
  revoked_at: string | null;
  allowed_models: string[];
  daily_req_limit: number | null;
  daily_token_limit: number | null;
  daily_req_used: number | null;
  daily_token_used: number | null;
  expires_at: string | null;
}

const VALID_TIERS: ReadonlySet<string> = new Set([
  "T0_LOCAL",
  "T1_FAST",
  "T2_BALANCED",
  "T3_REASONING",
  "T4_VISION",
  "M_EMBED",
  "M_RERANK",
  "M_MEDIA",
]);

function isRoutingTier(value: unknown): value is RoutingTier {
  return typeof value === "string" && VALID_TIERS.has(value);
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function readString(
  obj: Record<string, unknown>,
  key: string,
  fallback = "",
): string {
  if (!(key in obj)) return fallback;
  const val = obj[key];
  return typeof val === "string" ? val : fallback;
}

function readBoolean(
  obj: Record<string, unknown>,
  key: string,
  fallback = false,
): boolean {
  if (!(key in obj)) return fallback;
  const val = obj[key];
  return typeof val === "boolean" ? val : fallback;
}

function readNumber(
  obj: Record<string, unknown>,
  key: string,
  fallback = 0,
): number {
  if (!(key in obj)) return fallback;
  const val = obj[key];
  return typeof val === "number" && Number.isFinite(val) ? val : fallback;
}

function readNullableNumber(
  obj: Record<string, unknown>,
  key: string,
): number | null {
  if (!(key in obj)) return null;
  const val = obj[key];
  return typeof val === "number" && Number.isFinite(val) ? val : null;
}

function readNullableString(
  obj: Record<string, unknown>,
  key: string,
): string | null {
  if (!(key in obj)) return null;
  const val = obj[key];
  return typeof val === "string" ? val : null;
}

function readStringArray(obj: Record<string, unknown>, key: string): string[] {
  if (!(key in obj)) return [];
  const val = obj[key];
  if (!Array.isArray(val)) return [];
  return val.filter((item): item is string => typeof item === "string");
}

export function adaptBeginnerCloudProvider(
  raw: unknown,
): FreeTierCatalogItem | null {
  if (!isRecord(raw)) return null;
  const id = readString(raw, "id");
  if (!id) return null;
  const rawRegion = readString(raw, "region", "domestic");
  const region: FreeTierCatalogItem["region"] =
    rawRegion === "international" ? "international" : "domestic";
  const rawTierKind = readString(raw, "tier_kind", "permanent_free_model");
  const tier_kind: FreeTierCatalogItem["tier_kind"] =
    rawTierKind === "starter_credits" || rawTierKind === "low_cost_paid"
      ? rawTierKind
      : "permanent_free_model";

  return {
    id,
    name_zh: readString(raw, "name_zh", id),
    name_en: readString(raw, "name_en", id),
    region,
    tier_kind,
    binding: readString(raw, "binding", id),
    base_url: readString(raw, "base_url"),
    recommended_model: readString(raw, "recommended_model"),
    portal_url: readString(raw, "portal_url"),
    pricing_url: readString(raw, "pricing_url"),
    model_url: readString(raw, "model_url"),
    sources_verified_on: readString(raw, "sources_verified_on"),
    cn_direct: readBoolean(raw, "cn_direct", region === "domestic"),
    free_tier: readBoolean(raw, "free_tier", tier_kind !== "low_cost_paid"),
    badge_zh: readString(raw, "badge_zh"),
    badge_en: readString(raw, "badge_en"),
    cost_hint_zh: readString(raw, "cost_hint_zh"),
    cost_hint_en: readString(raw, "cost_hint_en"),
    requires_credit_card: readBoolean(raw, "requires_credit_card", false),
    oauth_pkce_supported: readBoolean(
      raw,
      "oauth_pkce_supported",
      id === "openrouter",
    ),
    quota_summary_zh: readString(raw, "quota_summary_zh"),
    quota_summary_en: readString(raw, "quota_summary_en"),
    setup_minutes: readNumber(raw, "setup_minutes", 2),
    channel_priority: readNumber(raw, "channel_priority", 50),
  };
}

export async function fetchFreeTierReadiness(
  probeLocal = false,
  options?: FreeTierRequestOptions,
): Promise<FreeTierReadinessSnapshot> {
  const res = await apiRequest("get", "/api/settings/onboarding/readiness", {
    query: { probe_local: probeLocal },
    signal: options?.signal,
    workspaceId: options?.workspaceId,
  });
  const obj: Record<string, unknown> = isRecord(res) ? res : {};
  const rawProviders =
    "beginner_cloud_providers" in obj &&
    Array.isArray(obj.beginner_cloud_providers)
      ? obj.beginner_cloud_providers
      : [];
  const providers = rawProviders
    .map(adaptBeginnerCloudProvider)
    .filter((item): item is FreeTierCatalogItem => item !== null)
    .sort((a, b) => a.channel_priority - b.channel_priority);
  return {
    llm_configured: readBoolean(obj, "llm_configured", false),
    zero_key_ready: readBoolean(obj, "zero_key_ready", false),
    beginner_cloud_providers: providers,
  };
}

export async function startOpenRouterOAuth(
  payload?: { callback_base_url?: string },
  options?: FreeTierRequestOptions,
): Promise<OpenRouterOAuthStartResponse> {
  return apiRequest("post", "/api/settings/oauth/openrouter/start", {
    body: payload ?? {},
    signal: options?.signal,
    workspaceId: options?.workspaceId,
  });
}

export async function getOpenRouterOAuthStatus(
  state: string,
  options?: FreeTierRequestOptions,
): Promise<OpenRouterOAuthStatusResponse> {
  return apiRequest("get", "/api/settings/oauth/openrouter/status", {
    query: { state },
    signal: options?.signal,
    workspaceId: options?.workspaceId,
  });
}

export async function completeOpenRouterOAuth(
  payload: { state: string; code?: string; callback_url?: string },
  options?: FreeTierRequestOptions,
): Promise<OpenRouterOAuthCompleteResponse> {
  return apiRequest("post", "/api/settings/oauth/openrouter/complete", {
    body: payload,
    signal: options?.signal,
    workspaceId: options?.workspaceId,
  });
}

export async function fetchSilentLocalDiscovery(
  refresh = false,
  options?: FreeTierRequestOptions,
): Promise<SilentLocalDiscoveryResponse> {
  const res = await apiRequest(
    "get",
    "/api/settings/local-runtimes/silent-discovery",
    {
      query: { refresh },
      signal: options?.signal,
      workspaceId: options?.workspaceId,
    },
  );
  const obj: Record<string, unknown> = isRecord(res) ? res : {};
  const rawRuntimes =
    "runtimes" in obj && Array.isArray(obj.runtimes) ? obj.runtimes : [];
  const runtimes: SilentLocalDiscoveryRuntimeItem[] = [];
  for (const item of rawRuntimes) {
    if (!isRecord(item)) continue;
    const rawId = readString(item, "id");
    if (rawId !== "ollama" && rawId !== "lmstudio" && rawId !== "jan") continue;
    runtimes.push({
      id: rawId,
      label: readString(item, "label", rawId),
      base_url: readString(item, "base_url"),
      binding: readString(item, "binding", "openai"),
      reachable: readBoolean(item, "reachable", false),
      models: readStringArray(item, "models"),
    });
  }
  return {
    probed: readBoolean(obj, "probed", false),
    cached: readBoolean(obj, "cached", false),
    detected_any: readBoolean(obj, "detected_any", false),
    probed_at_ms: readNumber(obj, "probed_at_ms", 0),
    runtimes,
    recommended_runtime: readString(obj, "recommended_runtime"),
    recommended_model: readString(obj, "recommended_model"),
    recommended_base_url: readString(obj, "recommended_base_url"),
    recommended_binding: readString(obj, "recommended_binding"),
  };
}

export async function activateLocalDiscoveryRuntime(
  runtime: {
    id: string;
    label: string;
    base_url: string;
    binding: string;
    model: string;
  },
  options?: FreeTierRequestOptions,
): Promise<void> {
  const apiKey =
    runtime.id === "ollama"
      ? "ollama"
      : runtime.id === "lmstudio"
        ? "lm-studio"
        : "jan-local";
  await apiRequest("post", "/api/settings/apply/provider", {
    body: {
      service: "llm",
      activate: true,
      active_model_id: "wizard-local-chat",
      profile: {
        id: `wizard-local-${runtime.id}`,
        name: runtime.label || runtime.id,
        binding: runtime.binding || "openai",
        provider: runtime.binding || "openai",
        base_url: runtime.base_url,
        api_key: apiKey,
        api_version: "",
        models: [
          {
            id: "wizard-local-chat",
            name: runtime.model,
            model: runtime.model,
          },
        ],
      },
    },
    signal: options?.signal,
    workspaceId: options?.workspaceId,
  });
}

function adaptRoutingPolicy(raw: unknown): RoutingPolicySnapshot {
  const obj: Record<string, unknown> = isRecord(raw) ? raw : {};
  const rawStrategy = readString(obj, "strategy", "single");
  const strategy: RoutingStrategy =
    rawStrategy === "smart_saver" ||
    rawStrategy === "custom" ||
    rawStrategy === "free_failover"
      ? rawStrategy
      : "single";
  const tasks: Record<string, RoutingTier> = {};
  if ("tasks" in obj && isRecord(obj.tasks)) {
    for (const [k, v] of Object.entries(obj.tasks)) {
      if (isRoutingTier(v)) tasks[k] = v;
    }
  }
  const models: NonNullable<RoutingPolicySnapshot["models"]> = [];
  if ("models" in obj && Array.isArray(obj.models)) {
    for (const item of obj.models) {
      if (!isRecord(item)) continue;
      const tierVal = "tier" in item ? item.tier : undefined;
      if (!isRoutingTier(tierVal)) continue;
      models.push({
        profile_id: readString(item, "profile_id"),
        model_id: readString(item, "model_id"),
        tier: tierVal,
      });
    }
  }
  return {
    version: readNumber(obj, "version", 0),
    strategy,
    tasks,
    models,
  };
}

export async function fetchRoutingPolicy(
  options?: FreeTierRequestOptions,
): Promise<RoutingPolicySnapshot> {
  const raw = await apiRequest("get", "/api/routing/policy", {
    signal: options?.signal,
    workspaceId: options?.workspaceId,
  });
  return adaptRoutingPolicy(raw);
}

export async function setFreeFailoverEnabled(
  enabled: boolean,
  currentPolicy?: RoutingPolicySnapshot | null,
  options?: FreeTierRequestOptions,
): Promise<RoutingPolicySnapshot> {
  const base = currentPolicy ?? (await fetchRoutingPolicy(options));
  const nextStrategy: RoutingStrategy = enabled ? "free_failover" : "single";
  const raw = await apiRequest("put", "/api/routing/policy", {
    body: {
      expected_version: base.version,
      strategy: nextStrategy,
      tasks: base.tasks ?? {},
      models: base.models ?? [],
    },
    signal: options?.signal,
    workspaceId: options?.workspaceId,
  });
  return adaptRoutingPolicy(raw);
}

export async function encodeSetupShortcode(
  payload: SetupShortcodeEncodePayload,
  options?: FreeTierRequestOptions,
): Promise<SetupShortcodeEncodeResponse> {
  return apiRequest("post", "/api/setup-shortcode/encode", {
    body: payload,
    signal: options?.signal,
    workspaceId: options?.workspaceId,
  });
}

export async function previewSetupShortcode(
  payload: SetupShortcodePreviewPayload,
  options?: FreeTierRequestOptions,
): Promise<SetupShortcodePreviewResponse> {
  return apiRequest("post", "/api/setup-shortcode/preview", {
    body: payload,
    signal: options?.signal,
    workspaceId: options?.workspaceId,
  });
}

export async function applySetupShortcode(
  payload: SetupShortcodeApplyPayload,
  options?: FreeTierRequestOptions,
): Promise<SetupShortcodeApplyResponse> {
  return apiRequest("post", "/api/setup-shortcode/apply", {
    body: {
      raw_code: payload.raw_code,
      pin: payload.pin,
      activate: payload.activate ?? true,
    },
    signal: options?.signal,
    workspaceId: options?.workspaceId,
  });
}

export async function createFamilyProxySession(
  payload: CreateFamilyProxySessionPayload,
  options?: FreeTierRequestOptions,
): Promise<FamilyProxySessionResponse> {
  return apiRequest("post", "/api/lan-pairing/sessions", {
    body: {
      scope: "family_proxy",
      device_hint: payload.device_hint ?? "",
      ttl_seconds: payload.ttl_seconds ?? 300,
      allowed_models: payload.allowed_models ?? [],
      daily_req_limit: payload.daily_req_limit ?? 120,
      daily_token_limit: payload.daily_token_limit ?? 200000,
      expires_in_hours: payload.expires_in_hours ?? 720,
    },
    signal: options?.signal,
    workspaceId: options?.workspaceId,
  });
}

export async function listLanDevices(
  options?: FreeTierRequestOptions,
): Promise<LanPairedDeviceItem[]> {
  const res = await apiRequest("get", "/api/lan-pairing/devices", {
    signal: options?.signal,
    workspaceId: options?.workspaceId,
  });
  const obj: Record<string, unknown> = isRecord(res) ? res : {};
  const rawDevices =
    "devices" in obj && Array.isArray(obj.devices) ? obj.devices : [];
  const items: LanPairedDeviceItem[] = [];
  for (const item of rawDevices) {
    if (!isRecord(item)) continue;
    const device_id = readString(item, "device_id");
    if (!device_id) continue;
    items.push({
      device_id,
      device_name: readString(item, "device_name", device_id),
      scope: readString(item, "scope", "companion"),
      active: readBoolean(item, "active", true),
      created_at: readString(item, "created_at"),
      last_seen_at: readString(item, "last_seen_at"),
      revoked_at: readNullableString(item, "revoked_at"),
      allowed_models: readStringArray(item, "allowed_models"),
      daily_req_limit: readNullableNumber(item, "daily_req_limit"),
      daily_token_limit: readNullableNumber(item, "daily_token_limit"),
      daily_req_used: readNullableNumber(item, "daily_req_used"),
      daily_token_used: readNullableNumber(item, "daily_token_used"),
      expires_at: readNullableString(item, "expires_at"),
    });
  }
  return items;
}

export async function revokeLanDevice(
  deviceId: string,
  options?: FreeTierRequestOptions,
): Promise<{ device_id: string; revoked: boolean }> {
  const res = await apiRequest(
    "delete",
    "/api/lan-pairing/devices/{device_id}",
    {
      path: { device_id: deviceId },
      signal: options?.signal,
      workspaceId: options?.workspaceId,
    },
  );
  const obj: Record<string, unknown> = isRecord(res) ? res : {};
  return {
    device_id: readString(obj, "device_id", deviceId),
    revoked: readBoolean(obj, "revoked", true),
  };
}
