/**
 * Contract-typed Video 2.0 Study API adapter (ADR-VID-200 §1.3 & T-12).
 *
 * Uses `@/shared/api/typed-client` (`apiRequest`) for all OpenAPI JSON routes and
 * delegates binary multipart FormData WAV upload & SSE streaming to `@/lib/video-transcription-api`.
 */

import { apiFetch, apiUrl } from "@/shared/api/client";
import { apiRequest } from "@/shared/api/typed-client";
import type { LectureProvider } from "@/lib/learning-browser";
import type { TimelineKeyframeItem } from "./components/LectureTimelineView";

export {
  fetchKeyframeAsDataUrl,
  streamBrowserSidecarAsk,
  transcribeLectureWavChunk,
  type SidecarStreamCitation,
  type SidecarStreamStep,
} from "@/lib/video-transcription-api";

export async function askBrowserSidecarJson(payload: {
  title: string;
  timestamp_seconds: number;
  question: string;
  history: Array<{ role: "user" | "assistant"; content: string }>;
  recent_subtitles?: string;
  image_base64?: string;
  language?: string;
}): Promise<{ ok: boolean; answer?: string }> {
  try {
    const data = await apiRequest("post", "/api/reading/browser-sidecar/ask", {
      body: {
        title: payload.title,
        timestamp_seconds: payload.timestamp_seconds,
        question: payload.question,
        history: payload.history,
        recent_subtitles: payload.recent_subtitles ?? "",
        image_base64: payload.image_base64 ?? "",
        language: payload.language ?? "zh",
      },
    });
    return { ok: true, answer: data?.answer };
  } catch {
    return { ok: false };
  }
}

export interface LectureCheckpoint {
  tab_id: string;
  canonical_url: string;
  title: string;
  provider: string;
  episode: number;
  current_seconds: number;
  playback_rate: number;
  scroll_y: number;
  workspace_id: string;
  material_id: string;
  updated_at: number;
}

export interface PersistedTranscriptCue {
  seq: number;
  start_ms: number;
  end_ms: number;
  text: string;
  translated_text?: string;
  source: string;
  confidence?: number;
}

export async function fetchLectureCheckpoints(limit = 6): Promise<LectureCheckpoint[]> {
  try {
    const data = await apiRequest("get", "/api/reading/browser-sidecar/checkpoints", {
      query: { limit: Math.max(1, Math.min(12, limit)) },
      cache: "no-store",
    });
    return Array.isArray(data?.checkpoints) ? (data.checkpoints as LectureCheckpoint[]) : [];
  } catch {
    return [];
  }
}

export async function upsertLectureCheckpoint(payload: {
  canonical_url: string;
  title?: string;
  provider?: LectureProvider;
  episode?: number;
  current_seconds?: number;
  position_verified?: boolean;
  playback_rate?: number;
  scroll_y?: number;
  workspace_id?: string;
  material_id?: string;
}): Promise<LectureCheckpoint | null> {
  try {
    const data = await apiRequest("put", "/api/reading/browser-sidecar/checkpoints", {
      body: {
        canonical_url: payload.canonical_url,
        title: payload.title ?? "",
        provider: payload.provider ?? "youtube",
        episode: payload.episode ?? 1,
        current_seconds: payload.current_seconds ?? 0,
        ...(payload.position_verified ? { position_verified: true } : {}),
        playback_rate: payload.playback_rate ?? 1,
        scroll_y: payload.scroll_y ?? 0,
        workspace_id: payload.workspace_id ?? "",
        material_id: payload.material_id ?? "",
      },
    });
    return (data?.checkpoint as LectureCheckpoint | undefined) ?? null;
  } catch {
    return null;
  }
}

export async function deleteLectureCheckpoint(tabId: string): Promise<boolean> {
  const cleanId = tabId.trim();
  if (!cleanId) return false;
  try {
    const res = await apiFetch(
      apiUrl(`/api/reading/browser-sidecar/checkpoints/${encodeURIComponent(cleanId)}`),
      { method: "DELETE" },
    );
    return res.ok;
  } catch {
    return false;
  }
}

export async function appendMaterialTranscriptCues(
  materialId: string,
  cues: Array<{
    start?: number;
    end?: number;
    start_ms?: number;
    end_ms?: number;
    text: string;
    source?: string;
  }>,
  options?: { stitch?: boolean; title?: string },
): Promise<{ inserted_count: number; total_count: number; cues: PersistedTranscriptCue[] }> {
  try {
    const data = await apiRequest(
      "post",
      "/api/reading/materials/{material_id}/transcript/append",
      {
        path: { material_id: materialId },
        body: {
          cues: cues.map((c) => ({
            start: c.start,
            end: c.end,
            start_ms: c.start_ms,
            end_ms: c.end_ms,
            text: c.text,
            source: c.source ?? "live_asr",
          })),
          stitch: options?.stitch ?? true,
          title: options?.title ?? "",
        },
      },
    );
    return {
      inserted_count: Number(data?.inserted_count ?? 0),
      total_count: Number(data?.total_count ?? 0),
      cues: Array.isArray(data?.cues) ? (data.cues as PersistedTranscriptCue[]) : [],
    };
  } catch {
    return { inserted_count: 0, total_count: 0, cues: [] };
  }
}

export async function listMaterialTranscriptCues(
  materialId: string,
  options?: { offset?: number; limit?: number; q?: string; strict?: boolean },
): Promise<{ total_count: number; cues: PersistedTranscriptCue[] }> {
  try {
    const data = await apiRequest(
      "get",
      "/api/reading/materials/{material_id}/transcript/cues",
      {
        path: { material_id: materialId },
        query: {
          ...(options?.offset ? { offset: options.offset } : {}),
          ...(options?.limit ? { limit: options.limit } : {}),
          ...(options?.q ? { q: options.q } : {}),
        },
        cache: "no-store",
      },
    );
    return {
      total_count: Number(data?.total_count ?? 0),
      cues: Array.isArray(data?.cues) ? (data.cues as PersistedTranscriptCue[]) : [],
    };
  } catch (error) {
    if (options?.strict) throw error;
    return { total_count: 0, cues: [] };
  }
}

export async function fetchMaterialKeyframes(materialId: string): Promise<TimelineKeyframeItem[]> {
  try {
    const data = await apiRequest("get", "/api/reading/materials/{material_id}/keyframes", {
      path: { material_id: materialId },
      cache: "no-store",
    });
    return Array.isArray(data?.items) ? (data.items as unknown as TimelineKeyframeItem[]) : [];
  } catch {
    return [];
  }
}

export async function autoCaptureMaterialKeyframe(
  materialId: string,
  payload: { seconds: number; base64_data: string; caption?: string },
): Promise<{ accepted: boolean; reason: string; keyframe: TimelineKeyframeItem | null }> {
  try {
    const data = await apiRequest(
      "post",
      "/api/reading/materials/{material_id}/keyframes/auto-capture",
      {
        path: { material_id: materialId },
        body: {
          seconds: payload.seconds,
          base64_data: payload.base64_data,
          caption: payload.caption ?? "",
        },
      },
    );
    return {
      accepted: Boolean(data?.accepted),
      reason: String(data?.reason ?? ""),
      keyframe: (data?.keyframe as unknown as TimelineKeyframeItem | null) ?? null,
    };
  } catch {
    return { accepted: false, reason: "request_failed", keyframe: null };
  }
}

export async function patchMaterialKeyframe(
  materialId: string,
  keyframeId: string,
  patch: {
    pinned?: boolean;
    deleted?: boolean;
    merge_into_id?: string;
    caption?: string;
    ocr_text?: string;
    archived?: boolean;
    card_linked?: boolean;
  },
): Promise<TimelineKeyframeItem[]> {
  try {
    const data = await apiRequest(
      "patch",
      "/api/reading/materials/{material_id}/keyframes/{keyframe_id}",
      {
        path: { material_id: materialId, keyframe_id: keyframeId },
        body: patch,
      },
    );
    return Array.isArray(data?.items) ? (data.items as unknown as TimelineKeyframeItem[]) : [];
  } catch {
    return [];
  }
}

export async function linkSidecarToWorkspace(
  materialId: string,
  targetWorkspaceId: string,
): Promise<{ ok: boolean; workspace_id: string; workspace_title: string }> {
  try {
    const data = await apiRequest("post", "/api/reading/browser-sidecar/workspace-link", {
      body: {
        material_id: materialId,
        target_workspace_id: targetWorkspaceId,
      },
    });
    return {
      ok: Boolean(data?.ok),
      workspace_id: String(data?.workspace_id ?? targetWorkspaceId),
      workspace_title: String(data?.workspace_title ?? ""),
    };
  } catch {
    return { ok: false, workspace_id: targetWorkspaceId, workspace_title: "" };
  }
}
