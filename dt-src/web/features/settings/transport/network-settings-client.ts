import { apiFetch, apiUrl } from "@/lib/api";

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
