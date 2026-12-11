"use client";

import { apiFetch, apiUrl } from "@/lib/api";
import { browserStorage } from "@/shared/storage";

export type BetaEventName =
  | "app_first_launch"
  | "onboarding_launchpad_viewed"
  | "sample_walkthrough_completed"
  | "first_pdf_drop_started"
  | "model_connect_opened"
  | "onboarding_mode_selected"
  | "key_verified"
  | "ollama_local_verified"
  | "sample_pack_installed"
  | "curated_pack_installed"
  | "first_material_imported"
  | "first_grounded_qa_completed"
  | "grounded_qa_turn"
  | "socratic_session_completed"
  | "formula_self_healed"
  | "first_card_created"
  | "first_review_completed"
  | "day_active_heartbeat"
  | "pocket_sync_completed"
  | "webdav_sync_attempted"
  | "lecture_blackboard_captured"
  | "pdf_parse_fallback"
  | "beta_health_exported";

export interface BetaEventMeta {
  mode?: "sample" | "byok" | "local_ollama";
  provider?:
    | "groq"
    | "modelscope"
    | "siliconflow-global"
    | "siliconflow"
    | "zhipu"
    | "dashscope"
    | "deepseek"
    | "moonshot"
    | "volcengine"
    | "anthropic"
    | "openrouter"
    | "openai"
    | "gemini"
    | "ollama"
    | "lm_studio"
    | "custom"
    | "none";
  pack_id?:
    | "stem_math"
    | "humanities_reading"
    | "exam_cert"
    | "calculus_core"
    | "linear_algebra_eigen"
    | "probability_traps"
    | "cs408_os_net"
    | "humanities_critical_arg"
    | "remote";
  sync_direction?: "push" | "pull" | "test" | "pair";
  surface?: "chat" | "reading" | "practice" | "mastery" | "partners" | "settings" | "pocket";
  study_style?: "pure" | "partner";
  ui_language?: "en" | "zh";
  labs_enabled?: boolean;
  all_in_one_bound?: boolean;
  cards_reviewed?: number;
  due_count?: number;
  turn_llm_calls?: number;
  estimated_cost_cny_cents?: number;
  ttft_ms?: number;
}

export interface BetaHealthExport {
  schema_version: string;
  generated_at_utc: string;
  privacy_attestation: {
    contains_chat_content: boolean;
    contains_document_content: boolean;
    contains_filenames: boolean;
    contains_api_keys: boolean;
    network_auto_upload: boolean;
  };
  environment: {
    os: string;
    python_minor: string;
    app_version: string;
    ui_language: "en" | "zh";
    active_provider: string;
    install_age_days: number;
    first_active_date_utc: string | null;
  };
  funnel_milestones: {
    launched: boolean;
    onboarding_selected: boolean;
    key_verified: boolean;
    ollama_local_verified?: boolean;
    sample_pack_installed: boolean;
    first_material_imported: boolean;
    first_grounded_qa_completed?: boolean;
    grounded_qa_turns?: number;
    d0_activated?: boolean;
    first_card_created: boolean;
    first_review_completed: boolean;
    pocket_synced: boolean;
    seconds_to_key_verified: number | null;
    seconds_to_sample_pack: number | null;
    seconds_to_first_review: number | null;
  };
  m4_quality_metrics?: {
    avg_turn_llm_calls: number | null;
    p50_ttft_ms: number | null;
    estimated_monthly_cost_cny: number | null;
    formula_self_healed_pages: number;
    socratic_sessions_completed: number;
  };
  retention_summary: {
    total_events: number;
    active_days_count: number;
    day_buckets_hit: string[];
    retained_d7: boolean;
    retained_d14: boolean;
  };
  event_counts: Record<string, number>;
  recent_events: Array<{
    event_name: string;
    utc_hour: string;
    day_offset: number;
    elapsed_ms: number | null;
    status_code: string | null;
    meta: BetaEventMeta;
  }>;
}

const FIRST_LAUNCH_KEY = "dt.betaTelemetry.firstLaunch.v1";
const HEARTBEAT_DAY_KEY = "dt.betaTelemetry.heartbeatDay.v1";

/** Fire-and-forget local funnel event recorder (never throws or blocks UX). */
export async function recordBetaEvent(
  eventName: BetaEventName,
  options?: {
    elapsedMs?: number;
    statusCode?: "ok" | "auth_error" | "unavailable" | "rate_limited" | "network_error" | "sample" | "byok";
    meta?: BetaEventMeta;
  },
): Promise<void> {
  try {
    await apiFetch(apiUrl("/api/settings/beta-telemetry/event"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        event_name: eventName,
        elapsed_ms: options?.elapsedMs ?? null,
        status_code: options?.statusCode ?? null,
        meta: options?.meta ?? {},
      }),
    });
  } catch {
    // Telemetry is strictly local and optional; never surface errors to learners.
  }
}

/** Deduplicated local first-launch & daily active heartbeat recorder. */
export function recordBetaDailyHeartbeat(uiLanguage: "en" | "zh"): void {
  if (typeof window === "undefined") return;
  try {
    if (browserStorage.readRaw("local", FIRST_LAUNCH_KEY) !== "1") {
      browserStorage.writeRaw("local", FIRST_LAUNCH_KEY, "1");
      void recordBetaEvent("app_first_launch", {
        statusCode: "ok",
        meta: { ui_language: uiLanguage },
      });
    }
    const todayUtc = new Date().toISOString().slice(0, 10);
    if (browserStorage.readRaw("local", HEARTBEAT_DAY_KEY) !== todayUtc) {
      browserStorage.writeRaw("local", HEARTBEAT_DAY_KEY, todayUtc);
      void recordBetaEvent("day_active_heartbeat", {
        statusCode: "ok",
        meta: { ui_language: uiLanguage },
      });
    }
  } catch {
    // Ignore storage errors in sandboxed frames
  }
}

export async function fetchBetaHealthExport(): Promise<BetaHealthExport> {
  const res = await apiFetch(apiUrl("/api/settings/beta-telemetry/export"), {
    cache: "no-store",
  });
  if (!res.ok) {
    throw new Error(`HTTP ${res.status}`);
  }
  return (await res.json()) as BetaHealthExport;
}

export async function clearBetaTelemetry(): Promise<{ ok: boolean; deleted: number }> {
  const res = await apiFetch(apiUrl("/api/settings/beta-telemetry"), {
    method: "DELETE",
  });
  if (!res.ok) {
    throw new Error(`HTTP ${res.status}`);
  }
  return (await res.json()) as { ok: boolean; deleted: number };
}

export function downloadBetaHealthJson(report: BetaHealthExport): void {
  const stamp = new Date().toISOString().slice(0, 10).replace(/-/g, "");
  const blob = new Blob([JSON.stringify(report, null, 2)], {
    type: "application/json;charset=utf-8",
  });
  const url = URL.createObjectURL(blob);
  try {
    const a = document.createElement("a");
    a.href = url;
    a.download = `lucern-beta-health-${stamp}.json`;
    document.body.appendChild(a);
    a.click();
    a.remove();
  } finally {
    URL.revokeObjectURL(url);
  }
}
