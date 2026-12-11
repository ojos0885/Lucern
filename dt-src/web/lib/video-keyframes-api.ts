import { apiFetch, apiUrl } from "@/lib/api";

export interface VideoKeyframeItem {
  id: string;
  timestamp: number;
  time_label: string;
  locator: number;
  caption: string;
  kind: "slide" | "milestone" | "captured" | string;
  sharpness: number;
  image_url: string | null;
}

export interface VideoKeyframesResponse {
  material_id: string;
  source_mode: string;
  can_extract_local_video: boolean;
  items: VideoKeyframeItem[];
}

export async function fetchVideoKeyframes(
  materialId: string,
  signal?: AbortSignal,
): Promise<VideoKeyframesResponse> {
  const res = await apiFetch(
    `/api/reading/materials/${encodeURIComponent(materialId)}/keyframes`,
    { signal },
  );
  if (!res.ok) throw new Error(`Failed to fetch keyframes: HTTP ${res.status}`);
  return (await res.json()) as VideoKeyframesResponse;
}

export async function extractVideoKeyframes(
  materialId: string,
  maxSlides = 20,
): Promise<VideoKeyframesResponse> {
  const res = await apiFetch(
    `/api/reading/materials/${encodeURIComponent(materialId)}/keyframes/extract`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ max_slides: maxSlides }),
    },
  );
  if (!res.ok) throw new Error(`Failed to extract keyframes: HTTP ${res.status}`);
  return (await res.json()) as VideoKeyframesResponse;
}

export async function saveCapturedVideoKeyframe(
  materialId: string,
  payload: {
    seconds: number;
    base64_data: string;
    locator?: number;
    caption?: string;
  },
): Promise<VideoKeyframesResponse> {
  const res = await apiFetch(
    `/api/reading/materials/${encodeURIComponent(materialId)}/keyframes/capture`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  if (!res.ok) throw new Error(`Failed to save captured keyframe: HTTP ${res.status}`);
  return (await res.json()) as VideoKeyframesResponse;
}

export function resolveKeyframeImageUrl(rawUrl: string | null | undefined): string | null {
  if (!rawUrl) return null;
  return apiUrl(rawUrl);
}

/**
 * Enrich the AI Study Article prompt with extracted lecture slide snapshots so
 * generated Markdown handouts become illustrated lecture notes.
 */
export function buildIllustratedArticlePrompt(
  basePrompt: string,
  items: readonly VideoKeyframeItem[],
  zh = true,
): string {
  const withImages = items.filter((it) => Boolean(it.image_url)).slice(0, 12);
  if (withImages.length === 0) return basePrompt;
  const lines = withImages.map(
    (it) =>
      `- [${it.time_label}] ${it.caption ? `${it.caption} — ` : ""}![${it.time_label}](${it.image_url})`,
  );
  if (zh) {
    return `${basePrompt}\n\n本视频已提取以下关键板书/PPT快照，请在对应时间点的核心章节处恰当内嵌这些 Markdown 图片链接，使整理出的讲义图文并茂：\n${lines.join("\n")}`;
  }
  return `${basePrompt}\n\nThe following lecture slide snapshots are available for this video. Embed the matching Markdown image links in the corresponding timestamped sections:\n${lines.join("\n")}`;
}
