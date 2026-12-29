import type { components } from "@/contracts/generated/components";
import { apiFetch, apiUrl } from "@/lib/api";
import { apiRequest } from "@/shared/api/typed-client";

type GatewayChange = components["schemas"]["GatewayChange"];
export type Gateway = {
  mode: GatewayChange["mode"];
  revision: string;
  local_proxy_url: string;
  needs_setup: boolean;
};
export type ProxyCandidate = { proxy_url: string; application?: string };

function readGateway(data: components["schemas"]["GatewayStatusResponse"]): Gateway {
  const { mode, revision } = data;
  if (
    typeof revision !== "string" || !revision ||
    (mode !== "inherit" && mode !== "direct" && mode !== "local_proxy" && mode !== "smart_domestic_direct")
  ) {
    throw new Error("Setup request failed");
  }
  return { mode, revision, local_proxy_url: data.local_proxy_url ?? "", needs_setup: data.needs_setup === true };
}

export async function fetchGateway(signal: AbortSignal) {
  return readGateway(await apiRequest("get", "/api/settings/network/gateway", { signal }));
}

export async function saveGateway(body: GatewayChange, signal: AbortSignal) {
  return readGateway(await apiRequest("put", "/api/settings/network/gateway", { body, signal }));
}

export async function scanLocalProxies(signal: AbortSignal): Promise<ProxyCandidate[]> {
  const data = await apiRequest("post", "/api/settings/network/local-proxies", { signal });
  if (!Array.isArray(data.candidates)) return [];
  return data.candidates.filter(
    (item): item is ProxyCandidate =>
      item && typeof item.proxy_url === "string" &&
      (item.application === undefined || typeof item.application === "string"),
  );
}

export type NetworkSettings = {
  backend_port: number;
  frontend_port: number;
  public_api_base: string;
  cors_origins: string[];
  ssrf_allow_proxy_fake_ip: boolean;
  ssrf_lan_whitelist: string[];
};

export type NetworkSettingsPayload = {
  settings: NetworkSettings;
  effective: {
    backend_url: string;
    frontend_url: string;
    browser_api_base: string;
    api_base_source: string;
    cors_mode: "explicit" | "permissive";
    cors_origins: string[];
    allow_remote_http_origins: boolean;
    ssrf_allow_proxy_fake_ip?: boolean;
    ssrf_lan_whitelist?: string[];
  };
  auth: {
    enabled: boolean;
    cookie_secure: boolean;
    cookie_samesite: string;
    cross_site_cookie_ready: boolean;
  };
  restart_required: boolean;
};

export async function fetchNetworkSettings(
  fallbackError: string,
): Promise<NetworkSettingsPayload> {
  const response = await apiFetch(apiUrl("/api/settings/network"));
  const data = (await response.json().catch(() => ({}))) as
    | NetworkSettingsPayload
    | { detail?: string };
  if (!response.ok) {
    throw new Error(
      "detail" in data && data.detail ? data.detail : fallbackError,
    );
  }
  return data as NetworkSettingsPayload;
}

export async function saveNetworkSettings(
  payload: NetworkSettings,
  fallbackError: string,
): Promise<NetworkSettingsPayload> {
  const response = await apiFetch(apiUrl("/api/settings/network"), {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = (await response.json().catch(() => ({}))) as
    | NetworkSettingsPayload
    | { detail?: string };
  if (!response.ok) {
    throw new Error(
      "detail" in data && data.detail ? data.detail : fallbackError,
    );
  }
  return data as NetworkSettingsPayload;
}
