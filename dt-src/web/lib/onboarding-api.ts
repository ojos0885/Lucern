import { apiFetch, apiUrl } from "@/lib/api";

const ONBOARDING_ROOT = "/api/settings/onboarding";

async function onboardingJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await apiFetch(apiUrl(`${ONBOARDING_ROOT}${path}`), init);
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as { detail?: string; message?: string } | null;
    throw new Error(String(body?.detail || body?.message || `HTTP ${res.status}`));
  }
  return (await res.json()) as T;
}

export interface HardwareLocalRec {
  ram_gb: number;
  cpu_cores: number;
  tier: "compact" | "balanced" | "performance" | string;
  recommended_model: string;
  pull_command: string;
  memory_basis?: "apple_unified_70pct" | "dedicated" | "system";
  disk_sufficient?: boolean;
  estimated_download_bytes?: number;
  disk_available_bytes?: number | null;
  ollama_download_url: string;
  summary_zh: string;
  summary_en: string;
}

export interface HostedTrialPublicStatus {
  available: boolean;
  quota_limit: number;
  model_label: string;
  provider_label: string;
}

export interface BeginnerCloudProvider {
  binding: string;
  id: string;
  name_zh: string;
  name_en: string;
  base_url: string;
  portal_url: string;
  recommended_model: string;
  pricing_url?: string;
  sources_verified_on?: string;
  tier_kind: "permanent_free_model" | "starter_credits" | "low_cost_paid";
  region: "domestic" | "international";
  cost_hint_en: string;
  cost_hint_zh: string;
}

export interface ZeroKeyReadinessResponse {
  llm_configured: boolean;
  beginner_cloud_providers?: BeginnerCloudProvider[];
  zero_key_ready: boolean;
  hosted_trial?: HostedTrialPublicStatus;
  zero_key_capabilities: Array<{
    id: string;
    title_zh: string;
    title_en: string;
    desc_zh?: string;
    desc_en?: string;
    href: string;
  }>;
  sample_packs: string[];
  local_ai: {
    hardware: HardwareLocalRec;
    runtime_state?: "not_installed" | "installed_stopped" | "running_empty" | "running_ready" | null;
    verified_16k?: boolean;
    ready_for_one_click: boolean;
    ready_runtime: string;
    ready_model: string;
    ready_base_url: string;
  };
}

export interface SmartPasteResult {
  detected: boolean;
  url_only_detected?: boolean;
  provider_id: string;
  confidence: "high" | "medium" | "low" | "none" | string;
  extracted_key: string;
  masked_key: string;
  base_url: string;
  recommended_model: string;
  hint_zh: string;
  hint_en: string;
}

export interface WebAiStageReplyResponse {
  staged_count: number;
  cards: Array<Record<string, unknown>>;
  unparsed_count?: number;
  unparsed_lines?: string[];
}

export function fetchZeroKeyReadiness(probeLocal = false): Promise<ZeroKeyReadinessResponse> {
  return onboardingJson<ZeroKeyReadinessResponse>(
    `/readiness?probe_local=${probeLocal ? "true" : "false"}`,
    { method: "GET" },
  );
}

export interface ActivateHostedTrialResponse {
  ok: boolean;
  provider_label: string;
  model: string;
  quota_limit: number;
}

export function activateHostedTrial(): Promise<ActivateHostedTrialResponse> {
  return onboardingJson<ActivateHostedTrialResponse>("/trial/activate", {
    method: "POST",
  });
}

export function detectSmartPaste(rawText: string): Promise<SmartPasteResult> {
  return onboardingJson<SmartPasteResult>("/smart-paste", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ raw_text: rawText }),
  });
}

export interface ConnectionErrorTranslation {
  category: string;
  title: string;
  action: string;
}

export function translateConnectionError(payload: {
  status_code?: number;
  raw_error?: string;
  language?: "zh" | "en";
}): Promise<ConnectionErrorTranslation> {
  return onboardingJson<ConnectionErrorTranslation>("/translate-error", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function stageWebAiReplyCards(payload: {
  reply_text: string;
  source_title?: string;
  material_id?: string;
  page?: number;
}): Promise<WebAiStageReplyResponse> {
  return onboardingJson<WebAiStageReplyResponse>("/web-ai-bridge/stage-reply", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}
