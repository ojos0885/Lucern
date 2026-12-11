import { nativeJson } from "@/lib/native-json";


export interface OptionalParserPluginInfo {
  id: string;
  name: string;
  installed: boolean;
  detected_module: string;
  version: string;
  estimated_size_mb: number;
  best_for: string;
  required: boolean;
}

export interface ParserPluginsResponse {
  synergy_id: string;
  plugins: OptionalParserPluginInfo[];
  installed_ids: string[];
  high_precision_ocr_ready: boolean;
  colqwen_visual_ready: boolean;
  active_fallback_chain: string[];
}

export interface LocalDoctorSnapshot {
  synergy_id: string;
  schema: string;
  timestamp_utc: string;
  zero_pii_verified: boolean;
  sqlite: {
    healthy: boolean;
    quick_check: string;
    journal_mode: string;
  };
  cloud_rerank_health: Record<string, unknown>;
  parser_plugins_installed: string[];
  healed_actions: string[];
  overall_status: string;
}

export function fetchParserPlugins(signal?: AbortSignal): Promise<ParserPluginsResponse> {
  return nativeJson<ParserPluginsResponse>("/api/system/parser-plugins", {
    method: "GET",
    signal,
  });
}

export function runDoctorSelfHeal(applySafeHeal = true): Promise<LocalDoctorSnapshot> {
  return nativeJson<LocalDoctorSnapshot>(
    `/api/system/doctor/self-heal?apply_safe_heal=${applySafeHeal ? "true" : "false"}`,
    { method: "POST" },
  );
}
