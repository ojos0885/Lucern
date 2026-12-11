import { apiFetch, apiUrl } from "@/lib/api";

export type VoiceQualityTier =
  | "neural_cloud"
  | "local_neural"
  | "local_openai_endpoint"
  | "os_robotic"
  | "none";

export interface ReusableTtsProviderItem {
  provider: string;
  label: string;
  has_saved_key: boolean;
  recommended_model: string;
  recommended_voice?: string;
  source_service?: string;
  source_label?: string;
}

export interface VoiceCapabilitiesPayload {
  tts_configured: boolean;
  tts_free_fallback: boolean;
  stt_configured: boolean;
  offline_mode?: boolean;
  local_pack_ready?: boolean;
  os_native_available?: boolean;
  active_tier?: string;
  active_voice_quality?: VoiceQualityTier;
  active_tts_label?: string;
  reusable_tts_providers?: ReusableTtsProviderItem[];
}

export interface QuickEnableVoiceRequest {
  mode: "reuse_key" | "local_openai_tts";
  provider?: string;
  model?: string;
  base_url?: string;
  voice?: string;
  response_format?: string;
}

export interface QuickEnableVoiceResponse {
  status: "enabled";
  mode: "reuse_key" | "local_openai_tts";
  provider: string;
  profile_id: string;
  model_id: string;
  model: string;
  active_tier: string;
  active_voice_quality: VoiceQualityTier;
  active_tts_label: string;
}

export type TtsAudioChunkResult =
  | { ok: true; blob: Blob; ttsTier: string | null }
  | { ok: false; aborted: boolean; status: number; detail: string };

async function extractErrorDetail(resp: Response): Promise<string> {
  try {
    const body = (await resp.json()) as { detail?: unknown };
    if (typeof body.detail === "string" && body.detail.trim()) return body.detail;
    if (Array.isArray(body.detail)) {
      const first = body.detail[0] as { msg?: string } | undefined;
      if (typeof first?.msg === "string" && first.msg.trim()) return first.msg;
    }
  } catch {
    /* non-JSON error body */
  }
  return "";
}

export async function fetchVoiceCapabilities(): Promise<VoiceCapabilitiesPayload | null> {
  try {
    const resp = await apiFetch(apiUrl("/api/voice/capabilities"));
    if (!resp.ok) return null;
    return (await resp.json()) as VoiceCapabilitiesPayload;
  } catch {
    return null;
  }
}

export async function quickEnableVoice(
  payload: QuickEnableVoiceRequest,
): Promise<{ ok: true; data: QuickEnableVoiceResponse } | { ok: false; detail: string }> {
  try {
    const resp = await apiFetch(apiUrl("/api/voice/quick-enable"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!resp.ok) {
      return { ok: false, detail: await extractErrorDetail(resp) };
    }
    return { ok: true, data: (await resp.json()) as QuickEnableVoiceResponse };
  } catch {
    return { ok: false, detail: "" };
  }
}

export async function fetchTtsAudioChunk(
  text: string,
  signal?: AbortSignal,
): Promise<TtsAudioChunkResult> {
  try {
    const resp = await apiFetch(apiUrl("/api/voice/tts"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }),
      ...(signal ? { signal } : {}),
    });
    if (!resp.ok) {
      return {
        ok: false,
        aborted: false,
        status: resp.status,
        detail: await extractErrorDetail(resp),
      };
    }
    const ttsTier = resp.headers?.get?.("X-Lucern-TTS-Tier") ?? null;
    const blob = await resp.blob();
    if (!blob.size) {
      return { ok: false, aborted: false, status: 502, detail: "" };
    }
    return { ok: true, blob, ttsTier };
  } catch (err) {
    const aborted = err instanceof Error && err.name === "AbortError";
    return { ok: false, aborted, status: 0, detail: "" };
  }
}

export async function fetchVoicePreviewAudio(
  catalog: unknown,
  profileId: string,
  modelId: string,
  text: string,
  signal?: AbortSignal,
): Promise<TtsAudioChunkResult> {
  try {
    const resp = await apiFetch(apiUrl("/api/settings/voice/preview"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        catalog,
        profile_id: profileId,
        model_id: modelId,
        text,
      }),
      ...(signal ? { signal } : {}),
    });
    if (!resp.ok) {
      return {
        ok: false,
        aborted: false,
        status: resp.status,
        detail: await extractErrorDetail(resp),
      };
    }
    const ttsTier = resp.headers?.get?.("X-Lucern-TTS-Tier") ?? null;
    const blob = await resp.blob();
    if (!blob.size) {
      return { ok: false, aborted: false, status: 502, detail: "" };
    }
    return { ok: true, blob, ttsTier };
  } catch (err) {
    const aborted = err instanceof Error && err.name === "AbortError";
    return { ok: false, aborted, status: 0, detail: "" };
  }
}
