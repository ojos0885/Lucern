import { apiFetch, apiUrl } from "@/shared/api/client";

export interface LocalVoicePackV2FileEntry {
  relative_path: string;
  size_bytes: number;
  sha256: string;
}

export interface LocalVoicePackV2PendingSource {
  mirror_id?: string;
  region?: string;
  url: string;
}

export interface LocalVoicePackV2Item {
  pack_id: string;
  asset_domain?: string;
  display_name: { zh: string; en: string };
  license_spdx: string;
  total_bytes: number;
  sample_rate: number;
  languages: string[];
  min_ram_gb?: number;
  mutex_group?: string | null;
  fallback_pack_id?: string | null;
  files?: LocalVoicePackV2FileEntry[];
  pending_sources?: LocalVoicePackV2PendingSource[];
  runtime_state: {
    status:
      | "not_installed"
      | "downloading"
      | "verifying"
      | "ready"
      | "corrupted"
      | "removing";
    downloaded_bytes: number;
    verified_at?: string | null;
    error_code?: string | null;
  };
}

/**
 * Tolerant v2 local-pack metadata loader for voice packs (`qwen3-tts-12hz-0.6b`,
 * `kokoro-v1.1-zh-q8`). Falls back to `[]` if unavailable so existing
 * `/api/voice/local-packs` callers remain unaffected.
 */
export async function fetchVoiceLocalPacksV2(): Promise<LocalVoicePackV2Item[]> {
  try {
    const res = await apiFetch(apiUrl("/api/local-packs?domain=voice_tts"), {
      cache: "no-store",
    });
    if (!res || !res.ok) return [];
    const payload = (await res.json()) as { packs?: LocalVoicePackV2Item[] };
    return Array.isArray(payload?.packs) ? payload.packs : [];
  } catch {
    return [];
  }
}
