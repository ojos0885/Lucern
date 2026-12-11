/**
 * Shared types and deterministic utilities for Lucern's Audio Overview 2.0 player
 * (`episode.manifest.json` v1 contract).
 */

import { browserStorage } from "@/shared/storage";

export interface EpisodeCitation {
  source_id: string;
  material_id?: string;
  workspace_id?: string;
  title?: string;
  page_or_timestamp?: string;
  locator_href?: string;
  quote?: string;
  grounded_verified?: boolean;
}

export interface EpisodeSpeakerMeta {
  label?: string;
  voice_id?: string;
}

export interface EpisodeSegment {
  index: number;
  id: string;
  speaker: string;
  kind?: string;
  start_ms: number;
  end_ms: number;
  pause_after_ms: number;
  display_text: string;
  spoken_text?: string;
  citations?: EpisodeCitation[];
  entry_id?: number | null;
}

export interface EpisodeManifest {
  schema_version: number;
  episode_id: string;
  title: string;
  language?: string;
  pedagogy_mode?: "dialogue" | "monologue" | "exam_drill" | string;
  source_kind?: string;
  duration_ms: number;
  sample_rate?: number;
  audio_filename?: string;
  audio_mime?: string;
  voice_engine?: string;
  voice_degraded?: boolean;
  voice_degraded_notice?: string | null;
  speakers?: Record<string, EpisodeSpeakerMeta>;
  sources?: EpisodeCitation[];
  segments: EpisodeSegment[];
}

const RESUME_KEY_PREFIX = "lucern:audio:resume:";

/** Binary-search the active segment for `currentTimeMs` in O(log n). */
export function findActiveSegmentIndex(
  segments: readonly EpisodeSegment[],
  currentTimeMs: number,
): number {
  if (!segments.length) return -1;
  if (!Number.isFinite(currentTimeMs) || currentTimeMs < 0) return 0;

  let lo = 0;
  let hi = segments.length - 1;
  let candidate = 0;

  while (lo <= hi) {
    const mid = (lo + hi) >>> 1;
    const seg = segments[mid];
    const windowEnd = seg.end_ms + Math.max(0, seg.pause_after_ms || 0);
    if (currentTimeMs < seg.start_ms) {
      hi = mid - 1;
    } else if (currentTimeMs >= windowEnd) {
      candidate = mid;
      lo = mid + 1;
    } else {
      return mid;
    }
  }

  return Math.max(0, Math.min(candidate, segments.length - 1));
}

/** Format milliseconds as tabular `mm:ss` (or `h:mm:ss` when >= 1 hour). */
export function formatAudioTimestamp(ms: number): string {
  const safeSec = Math.max(0, Math.floor((Number.isFinite(ms) ? ms : 0) / 1000));
  const hours = Math.floor(safeSec / 3600);
  const mins = Math.floor((safeSec % 3600) / 60);
  const secs = safeSec % 60;
  const pad = (n: number) => String(n).padStart(2, "0");
  if (hours > 0) return `${hours}:${pad(mins)}:${pad(secs)}`;
  return `${pad(mins)}:${pad(secs)}`;
}

/** Safe URL validator for citation jump links (relative paths or http/https only). */
export function safeCitationHref(href: string | undefined | null): string | null {
  const raw = String(href || "").trim();
  if (!raw) return null;
  if (raw.startsWith("/") && !raw.startsWith("//")) return raw;
  if (/^https?:\/\//i.test(raw)) return raw;
  return null;
}

/** Build a focused, non-spoiler Socratic follow-up draft for "Pause & Ask Tutor". */
export function buildSocraticSegmentPrompt(params: {
  episodeTitle: string;
  segment: EpisodeSegment;
  sources?: readonly EpisodeCitation[];
  t: (key: string, opts?: Record<string, unknown>) => string;
}): string {
  const { episodeTitle, segment, sources, t } = params;
  const ts = formatAudioTimestamp(segment.start_ms);
  const firstCite = segment.citations?.[0];
  const matchedSource = firstCite
    ? sources?.find((s) => s.source_id === firstCite.source_id) ?? firstCite
    : undefined;
  const citationLabel = matchedSource
    ? [matchedSource.title, matchedSource.page_or_timestamp].filter(Boolean).join(" ")
    : "";

  const lines = [
    t("audioPlayer.askPromptHeader", { title: episodeTitle, time: ts }),
    `> ${segment.display_text.trim()}`,
  ];
  if (citationLabel) {
    lines.push(t("audioPlayer.askPromptSource", { source: citationLabel }));
  }
  lines.push(t("audioPlayer.askPromptQuestionLead"));
  return lines.join("\n");
}

export function readResumePositionMs(episodeId: string | undefined): number {
  const id = String(episodeId || "").trim();
  if (!id || typeof window === "undefined") return 0;
  try {
    const raw = browserStorage.readRaw("local", `${RESUME_KEY_PREFIX}${id}`);
    const parsed = Number(raw);
    return Number.isFinite(parsed) && parsed > 0 ? parsed : 0;
  } catch {
    return 0;
  }
}

export function writeResumePositionMs(episodeId: string | undefined, ms: number): void {
  const id = String(episodeId || "").trim();
  if (!id || typeof window === "undefined") return;
  try {
    const clamped = Math.max(0, Math.round(Number.isFinite(ms) ? ms : 0));
    if (clamped <= 0) {
      browserStorage.removeRaw("local", `${RESUME_KEY_PREFIX}${id}`);
    } else {
      browserStorage.writeRaw("local", `${RESUME_KEY_PREFIX}${id}`, String(clamped));
    }
  } catch {
    /* private browsing or quota exceeded */
  }
}

export function parseEpisodeManifest(raw: unknown): EpisodeManifest | null {
  if (!raw || typeof raw !== "object") return null;
  const rec = raw as Record<string, unknown>;
  if (!Array.isArray(rec.segments)) return null;

  const segments: EpisodeSegment[] = [];
  for (let i = 0; i < rec.segments.length; i += 1) {
    const row = rec.segments[i];
    if (!row || typeof row !== "object") continue;
    const item = row as Record<string, unknown>;
    const displayText = String(item.display_text ?? item.text ?? "").trim();
    if (!displayText) continue;
    const startMs = Number(item.start_ms ?? 0);
    const endMs = Number(item.end_ms ?? startMs);
    const pauseMs = Number(item.pause_after_ms ?? 0);
    const citations = Array.isArray(item.citations)
      ? (item.citations.filter((c) => c && typeof c === "object") as EpisodeCitation[])
      : undefined;
    segments.push({
      index: typeof item.index === "number" ? item.index : i,
      id: String(item.id ?? `seg_${i}`),
      speaker: String(item.speaker ?? "host"),
      kind: typeof item.kind === "string" ? item.kind : undefined,
      start_ms: Number.isFinite(startMs) ? startMs : 0,
      end_ms: Number.isFinite(endMs) ? Math.max(endMs, startMs) : startMs,
      pause_after_ms: Number.isFinite(pauseMs) ? Math.max(0, pauseMs) : 0,
      display_text: displayText,
      spoken_text: typeof item.spoken_text === "string" ? item.spoken_text : undefined,
      citations,
      entry_id: typeof item.entry_id === "number" ? item.entry_id : null,
    });
  }

  return {
    schema_version: Number(rec.schema_version ?? 1) || 1,
    episode_id: String(rec.episode_id ?? ""),
    title: String(rec.title ?? ""),
    language: typeof rec.language === "string" ? rec.language : undefined,
    pedagogy_mode: typeof rec.pedagogy_mode === "string" ? rec.pedagogy_mode : undefined,
    source_kind: typeof rec.source_kind === "string" ? rec.source_kind : undefined,
    duration_ms: Number(rec.duration_ms ?? 0) || 0,
    sample_rate: typeof rec.sample_rate === "number" ? rec.sample_rate : undefined,
    audio_filename: typeof rec.audio_filename === "string" ? rec.audio_filename : undefined,
    audio_mime: typeof rec.audio_mime === "string" ? rec.audio_mime : undefined,
    voice_engine: typeof rec.voice_engine === "string" ? rec.voice_engine : undefined,
    voice_degraded: Boolean(rec.voice_degraded),
    voice_degraded_notice:
      typeof rec.voice_degraded_notice === "string" ? rec.voice_degraded_notice : null,
    speakers:
      rec.speakers && typeof rec.speakers === "object"
        ? (rec.speakers as Record<string, EpisodeSpeakerMeta>)
        : undefined,
    sources: Array.isArray(rec.sources)
      ? (rec.sources.filter((s) => s && typeof s === "object") as EpisodeCitation[])
      : undefined,
    segments,
  };
}

export function isManifestFilename(filename: string | undefined): boolean {
  return /\.manifest\.json$/i.test(String(filename || "").trim());
}

/** Extract episode id stem like `ep_a1b2c3d4e5f6` from filename when present. */
export function extractEpisodeIdFromFilename(filename: string | undefined): string | null {
  const base = String(filename || "")
    .trim()
    .split("/")
    .pop() || "";
  const m = /^(ep_[a-zA-Z0-9_-]{4,64})\.(?:wav|mp3|ogg|m4a|manifest\.json)$/i.exec(base);
  return m ? m[1] : null;
}

export interface PairedAudioAttachment<T> {
  audioIndex: number;
  manifestItem?: T;
  manifestIndex?: number;
}

/**
 * Pair `audio/*` attachments/items with companion `*.manifest.json` files in the
 * same message or block so the player loads timed transcripts automatically and
 * the raw `.manifest.json` does not duplicate as a bare file card.
 */
export function pairAudioWithManifests<
  T extends { filename?: string; mime_type?: string; url?: string },
>(items: readonly T[]): {
  manifestByAudioIndex: Map<number, T>;
  consumedManifestIndices: Set<number>;
} {
  const manifestByAudioIndex = new Map<number, T>();
  const consumedManifestIndices = new Set<number>();

  const manifestCandidates = items
    .map((item, idx) => ({ item, idx, stem: stripAudioOrManifestExt(item.filename) }))
    .filter(({ item }) => isManifestFilename(item.filename));

  if (!manifestCandidates.length) {
    return { manifestByAudioIndex, consumedManifestIndices };
  }

  items.forEach((item, idx) => {
    const mime = String(item.mime_type || "");
    const fname = String(item.filename || "");
    const isAudio = mime.startsWith("audio/") || /\.(?:wav|mp3|m4a|ogg)$/i.test(fname);
    if (!isAudio) return;

    const audioStem = stripAudioOrManifestExt(fname);
    const exactMatch = manifestCandidates.find(
      (cand) => !consumedManifestIndices.has(cand.idx) && cand.stem && cand.stem === audioStem,
    );
    const fallbackMatch =
      exactMatch ??
      manifestCandidates.find((cand) => !consumedManifestIndices.has(cand.idx));

    if (fallbackMatch) {
      manifestByAudioIndex.set(idx, fallbackMatch.item);
      consumedManifestIndices.add(fallbackMatch.idx);
    }
  });

  return { manifestByAudioIndex, consumedManifestIndices };
}

function stripAudioOrManifestExt(filename: string | undefined): string {
  const base = String(filename || "")
    .trim()
    .split("/")
    .pop() || "";
  return base
    .replace(/\.manifest\.json$/i, "")
    .replace(/\.(?:wav|mp3|m4a|ogg|opus)$/i, "")
    .toLowerCase();
}
