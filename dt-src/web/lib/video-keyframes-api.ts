import { apiFetch, apiUrl } from "@/lib/api";
import { extractBase64FromDataUrl } from "@/lib/file-attachments";
import type { VideoFreezeFrameAttachment } from "@/lib/video-frame-capture";
import { sanitizeSttText } from "@/lib/video-segment-hints";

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
  if (rawUrl.startsWith("data:")) return rawUrl;
  return apiUrl(rawUrl);
}

const DATA_IMAGE_MIME_RE = /^data:(image\/[a-zA-Z0-9.+-]+);base64,/i;
let lastFreezeFrameId = 0;

function nextFreezeFrameId(): number {
  const now = Date.now();
  lastFreezeFrameId = now > lastFreezeFrameId ? now : lastFreezeFrameId + 1;
  return lastFreezeFrameId;
}

function imageExtensionForMime(mimeType: string): string {
  const normalized = mimeType.toLowerCase();
  if (normalized === "image/png") return "png";
  if (normalized === "image/webp") return "webp";
  if (normalized === "image/gif") return "gif";
  return "jpg";
}

function sniffImageMime(bytes: Uint8Array): string | null {
  if (bytes.length < 4) return null;
  if (bytes[0] === 0xff && bytes[1] === 0xd8 && bytes[2] === 0xff) {
    return "image/jpeg";
  }
  if (
    bytes[0] === 0x89 &&
    bytes[1] === 0x50 &&
    bytes[2] === 0x4e &&
    bytes[3] === 0x47
  ) {
    return "image/png";
  }
  if (
    bytes.length >= 12 &&
    bytes[0] === 0x52 &&
    bytes[1] === 0x49 &&
    bytes[2] === 0x46 &&
    bytes[3] === 0x46 &&
    bytes[8] === 0x57 &&
    bytes[9] === 0x45 &&
    bytes[10] === 0x42 &&
    bytes[11] === 0x50
  ) {
    return "image/webp";
  }
  if (
    bytes[0] === 0x47 &&
    bytes[1] === 0x49 &&
    bytes[2] === 0x46 &&
    bytes[3] === 0x38
  ) {
    return "image/gif";
  }
  return null;
}

/**
 * Convert a `data:image/...;base64,...` keyframe URL into the exact
 * `VideoFreezeFrameAttachment` shape consumed by `VideoStudyComposer`.
 */
export function buildKeyframeFreezeFrameFromDataUrl(
  dataUrl: string,
  timestamp: number,
  timeLabel: string,
): VideoFreezeFrameAttachment | null {
  if (!dataUrl.startsWith("data:image/")) return null;
  const base64 = extractBase64FromDataUrl(dataUrl);
  if (!base64) return null;
  const mimeMatch = DATA_IMAGE_MIME_RE.exec(dataUrl);
  const mimeType = mimeMatch ? mimeMatch[1].toLowerCase() : "image/jpeg";
  const safeSec = Math.max(0, Math.floor(Number.isFinite(timestamp) ? timestamp : 0));
  const ext = imageExtensionForMime(mimeType);
  return {
    id: nextFreezeFrameId(),
    filename: `video-keyframe-${safeSec}s.${ext}`,
    base64,
    mimeType,
    previewUrl: dataUrl,
    timeLabel: timeLabel || `${safeSec}s`,
  };
}

/**
 * Fetch a keyframe image through the typed transport layer and convert it into
 * a `data:image/...` URL suitable for multimodal chat attachments and preview.
 */
export async function fetchKeyframeImageDataUrl(
  rawUrl: string | null | undefined,
  signal?: AbortSignal,
): Promise<string | null> {
  const resolvedUrl = resolveKeyframeImageUrl(rawUrl);
  if (!resolvedUrl) return null;
  if (resolvedUrl.startsWith("data:image/")) return resolvedUrl;
  const res = await apiFetch(resolvedUrl, { signal });
  if (!res.ok) return null;
  const blob = await res.blob();
  if (!blob || blob.size === 0) return null;
  let effectiveBlob = blob;
  const declaredType = (blob.type || "").toLowerCase();
  if (!declaredType.startsWith("image/")) {
    if (
      declaredType &&
      declaredType !== "application/octet-stream" &&
      declaredType !== "binary/octet-stream"
    ) {
      return null;
    }
    const headerBuf = await blob.slice(0, 16).arrayBuffer();
    const sniffedMime = sniffImageMime(new Uint8Array(headerBuf));
    if (!sniffedMime) return null;
    effectiveBlob = new Blob([blob], { type: sniffedMime });
  }
  return new Promise<string | null>((resolve) => {
    const reader = new FileReader();
    reader.onload = () => {
      const value = typeof reader.result === "string" ? reader.result : "";
      resolve(value.startsWith("data:image/") ? value : null);
    };
    reader.onerror = () => resolve(null);
    reader.readAsDataURL(effectiveBlob);
  });
}

/**
 * Resolve a slide keyframe item into a `VideoFreezeFrameAttachment` payload for
 * `VIDEO_FREEZE_FRAME_EVENT` / `VideoStudyComposer`.
 */
export async function fetchKeyframeFreezeFrame(
  item: Pick<VideoKeyframeItem, "image_url" | "timestamp" | "time_label">,
  signal?: AbortSignal,
): Promise<VideoFreezeFrameAttachment | null> {
  const dataUrl = await fetchKeyframeImageDataUrl(item.image_url, signal);
  if (!dataUrl) return null;
  return buildKeyframeFreezeFrameFromDataUrl(dataUrl, item.timestamp, item.time_label);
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
  const lines = withImages.map((it) => {
    const safeCaption = sanitizeSttText(it.caption);
    return `- [${it.time_label}] ${safeCaption ? `${safeCaption} — ` : ""}![${it.time_label}](${it.image_url})`;
  });
  if (zh) {
    return `${basePrompt}\n\n本视频已提取以下关键板书/PPT快照，请在对应时间点的核心章节处恰当内嵌这些 Markdown 图片链接，使整理出的讲义图文并茂：\n${lines.join("\n")}`;
  }
  return `${basePrompt}\n\nThe following lecture slide snapshots are available for this video. Embed the matching Markdown image links in the corresponding timestamped sections:\n${lines.join("\n")}`;
}
