import {
  fetchTtsAudioChunk,
} from "@/features/settings/transport/voice-quickwin-api";
import { apiFetch, apiUrl } from "@/lib/api";
import { browserStorage } from "@/shared/storage/store";
import { formatSvgMathLabel } from "./exportSvgAsset";
import type { WhiteboardNarration } from "../transport/whiteboard-api";

export const AUDIO_PLAYBACK_RATES = [
  { rate: 0.85, label: "0.85" },
  { rate: 1, label: "1.0" },
  { rate: 1.25, label: "1.25" },
  { rate: 1.5, label: "1.5" },
  { rate: 2, label: "2.0" },
] as const;

export type PlaybackRateValue = (typeof AUDIO_PLAYBACK_RATES)[number]["rate"];

export type WhiteboardPaceMode = "fast_45s" | "standard" | "socratic";

export interface PaceModeConfig {
  mode: WhiteboardPaceMode;
  interCuePauseMs: number;
  rateMultiplier: number;
  fallbackCharsPerSec: number;
}

export const PACE_MODE_CONFIGS: Record<WhiteboardPaceMode, PaceModeConfig> = {
  fast_45s: {
    mode: "fast_45s",
    interCuePauseMs: 0,
    rateMultiplier: 1.15,
    fallbackCharsPerSec: 5.5,
  },
  standard: {
    mode: "standard",
    interCuePauseMs: 0,
    rateMultiplier: 1.0,
    fallbackCharsPerSec: 4.2,
  },
  socratic: {
    mode: "socratic",
    interCuePauseMs: 800,
    rateMultiplier: 0.95,
    fallbackCharsPerSec: 3.6,
  },
};

export const WHITEBOARD_PLAYBACK_RATE_STORAGE_KEY = "lucern.whiteboard.playbackRate.v1";
export const WHITEBOARD_PACE_MODE_STORAGE_KEY = "lucern.whiteboard.paceMode.v1";
const VALID_PLAYBACK_RATES = new Set<number>(AUDIO_PLAYBACK_RATES.map((r) => r.rate));
const MAX_DEFAULT_SESSION_CACHE = 36;

export type CueDurationSource =
  | "server_header"
  | "audio_element"
  | "audio_buffer"
  | "estimated";

export type CueLoadStatus = "idle" | "loading" | "ready" | "degraded" | "error";

export type CueDegradedReason = "rate_limited" | "timeout" | "provider_error" | null;

export interface ScheduledCue {
  index: number;
  cueId: string;
  blockId: string;
  displayText: string;
  spokenText: string;
  estimatedStartMs: number;
  estimatedEndMs: number;
  actualStartMs: number;
  actualEndMs: number;
  actualDurationMs: number;
  pauseAfterMs: number;
  measured: boolean;
  durationSource: CueDurationSource;
  audioUrl: string | null;
  provider: string | null;
  ttsTier: string | null;
  status: CueLoadStatus;
}

export interface ReconcileTimelineResult {
  cues: ScheduledCue[];
  totalDurationMs: number;
  maxDriftMs: number;
  preReconcileDriftMs: number;
}

export interface CachedCueAudio {
  url: string;
  actualDurationMs: number | null;
  provider: string | null;
  ttsTier: string | null;
  durationSource: CueDurationSource;
}

export interface CueFetchRequest {
  cueId: string;
  blockId: string;
  text: string;
  language: "zh" | "en";
  paceMode: WhiteboardPaceMode;
  index: number;
  useLegacyTtsEndpoint: boolean;
}

export type CueFetchResult =
  | {
      ok: true;
      blob: Blob;
      actualDurationMs: number | null;
      provider: string | null;
      ttsTier: string | null;
      durationSource: CueDurationSource;
    }
  | {
      ok: false;
      aborted: boolean;
      status: number;
      detail: string;
      retryableFallback: boolean;
    };

export type LoadedCueOutcome =
  | {
      ok: true;
      cue: ScheduledCue;
      url: string;
      fromCache: boolean;
    }
  | {
      ok: false;
      aborted: boolean;
      status: number;
      detail: string;
      retryableFallback: boolean;
    };

export interface SeekTarget {
  cueIndex: number;
  cueId: string;
  blockId: string | null;
  offsetInCueMs: number;
  elapsedMs: number;
  inPauseGap: boolean;
  remainingPauseMs: number;
}

export interface CueSchedulerSnapshot {
  cues: ScheduledCue[];
  totalDurationMs: number;
  maxDriftMs: number;
  preReconcileDriftMs: number;
  currentCueIndex: number;
  activeCue: ScheduledCue | null;
  activeBlockId: string | null;
  elapsedMs: number;
  playing: boolean;
  synthesizing: boolean;
  paceMode: WhiteboardPaceMode;
  playbackRate: PlaybackRateValue;
  effectivePlaybackRate: number;
  dataSaverMode: boolean;
  degraded: boolean;
  degradedReason: CueDegradedReason;
  degradedDetail: string;
}

export interface CueAudioSchedulerOptions {
  cues: ScheduledCue[];
  language?: "zh" | "en";
  paceMode?: WhiteboardPaceMode;
  playbackRate?: PlaybackRateValue;
  dataSaverMode?: boolean;
  allowInterCuePause?: boolean;
  maxConcurrentPrefetch?: number;
  prefetchAhead?: number;
  useLegacyTtsEndpoint?: boolean;
  fetcher?: (req: CueFetchRequest, signal: AbortSignal) => Promise<CueFetchResult>;
  createObjectUrl?: (blob: Blob) => string;
  revokeObjectUrl?: (url: string) => void;
  sessionCache?: Map<string, CachedCueAudio>;
  deferredRevokeUrls?: Set<string>;
  getActiveAudioUrl?: () => string | null;
  cacheNamespace?: string;
  maxSessionCache?: number;
  onStateChange?: (snapshot: CueSchedulerSnapshot) => void;
}

export function normalizePlaybackRate(value: unknown): PlaybackRateValue {
  const num = typeof value === "number" ? value : Number(value);
  if (Number.isFinite(num) && VALID_PLAYBACK_RATES.has(num)) {
    return num as PlaybackRateValue;
  }
  return 1;
}

export function normalizePaceMode(value: unknown): WhiteboardPaceMode {
  if (value === "fast_45s" || value === "standard" || value === "socratic") {
    return value;
  }
  return "standard";
}

export function readPersistedPlaybackRate(): PlaybackRateValue {
  if (typeof window === "undefined") return 1;
  const raw = browserStorage.readRaw("local", WHITEBOARD_PLAYBACK_RATE_STORAGE_KEY);
  return raw ? normalizePlaybackRate(raw) : 1;
}

export function writePersistedPlaybackRate(rate: PlaybackRateValue): void {
  if (typeof window === "undefined") return;
  browserStorage.writeRaw("local", WHITEBOARD_PLAYBACK_RATE_STORAGE_KEY, String(rate));
}

export function readPersistedPaceMode(): WhiteboardPaceMode {
  if (typeof window === "undefined") return "standard";
  const raw = browserStorage.readRaw("local", WHITEBOARD_PACE_MODE_STORAGE_KEY);
  return raw ? normalizePaceMode(raw) : "standard";
}

export function writePersistedPaceMode(mode: WhiteboardPaceMode): void {
  if (typeof window === "undefined") return;
  browserStorage.writeRaw("local", WHITEBOARD_PACE_MODE_STORAGE_KEY, mode);
}

export function getEffectivePlaybackRate(
  rate: number,
  paceMode: WhiteboardPaceMode,
): number {
  const base = normalizePlaybackRate(rate);
  const mult = PACE_MODE_CONFIGS[paceMode].rateMultiplier;
  if (mult === 1) return base;
  const scaled = Math.round(base * mult * 100) / 100;
  return Math.min(2.5, Math.max(0.5, scaled));
}

export function estimateCueDurationMs(
  text: string,
  paceMode: WhiteboardPaceMode = "standard",
): number {
  const cleaned = (text || "").replace(/\s+/g, " ").trim();
  if (!cleaned) return 400;
  const cps = PACE_MODE_CONFIGS[paceMode].fallbackCharsPerSec;
  return Math.max(400, Math.round((cleaned.length / cps) * 1000));
}

export function formatCueTimeMs(ms: number): string {
  const clamped = Math.max(0, Math.round(Number.isFinite(ms) ? ms : 0));
  const totalSec = Math.floor(clamped / 1000);
  const mins = Math.floor(totalSec / 60);
  const secs = totalSec % 60;
  return `${mins}:${secs < 10 ? "0" : ""}${secs}`;
}

const HAS_RAW_LATEX_RE = /\$|\\(?:frac|xi|alpha|beta|gamma|delta|sum|int|lim|sqrt|vec|bar|overline|mathrm|text|cdot|times|leq|geq|neq|in)\b/;

export function splitSpokenSentences(text: string): string[] {
  const cleaned = (text || "").replace(/\s+/g, " ").trim();
  if (!cleaned) return [];
  const rawParts = cleaned.match(/[^。！？.!?；;\n]+[。！？.!?；;\n]*/g) ?? [cleaned];
  return rawParts.map((part) => part.trim()).filter(Boolean);
}

function sanitizeDisplayToSpoken(displayText: string): string {
  const plain = formatSvgMathLabel(displayText || "")
    .replace(/\$/g, "")
    .replace(/\s+/g, " ")
    .trim();
  return plain || (displayText || "").trim();
}

/**
 * Converts a frame's :class:`WhiteboardNarration` into semantic cue records
 * with cleanly separated display text (KaTeX-safe) and spoken text (TTS-safe).
 * Never slices mechanically at fixed character lengths.
 */
export function buildScheduledCues(
  narration: WhiteboardNarration,
  paceMode: WhiteboardPaceMode = "standard",
  options?: { allowInterCuePause?: boolean },
): ScheduledCue[] {
  const rawCues = narration.captions ?? [];
  const spokenFull = (narration.spoken_narration_zh || "").trim();
  const subtitleFull = (narration.subtitle_zh || "").trim();
  const allowPause = options?.allowInterCuePause ?? !narration.audio_url;
  const pauseGap = allowPause ? PACE_MODE_CONFIGS[paceMode].interCuePauseMs : 0;

  if (rawCues.length === 0) {
    const displayText = subtitleFull || spokenFull;
    const spokenText = spokenFull || sanitizeDisplayToSpoken(displayText);
    const estDuration =
      narration.duration_ms > 0
        ? Math.round(narration.duration_ms)
        : Math.max(2500, estimateCueDurationMs(spokenText, paceMode));
    return [
      {
        index: 0,
        cueId: "cue_0",
        blockId: "",
        displayText,
        spokenText,
        estimatedStartMs: 0,
        estimatedEndMs: estDuration,
        actualStartMs: 0,
        actualEndMs: estDuration,
        actualDurationMs: estDuration,
        pauseAfterMs: 0,
        measured: false,
        durationSource: "estimated",
        audioUrl: null,
        provider: null,
        ttsTier: null,
        status: "idle",
      },
    ];
  }

  const spokenSentences = splitSpokenSentences(spokenFull);
  const useExactSentencePairs =
    spokenSentences.length === rawCues.length && spokenSentences.length > 0;

  const seenCueIds = new Set<string>();
  const baseCues: ScheduledCue[] = rawCues.map((cue, idx) => {
    const rawCueId = (cue.cue_id || "").trim() || `cue_${idx}`;
    const uniqueCueId = seenCueIds.has(rawCueId) ? `${rawCueId}__${idx}` : rawCueId;
    seenCueIds.add(uniqueCueId);
    const displayText = (cue.text || "").trim() || subtitleFull || spokenFull;
    let spokenText: string;
    if (rawCues.length === 1 && spokenFull) {
      spokenText = spokenFull;
    } else if (useExactSentencePairs) {
      spokenText = spokenSentences[idx];
    } else if (!HAS_RAW_LATEX_RE.test(displayText)) {
      spokenText = displayText;
    } else if (spokenSentences.length >= rawCues.length) {
      const startBucket = Math.floor((idx * spokenSentences.length) / rawCues.length);
      const endBucket = Math.max(
        startBucket + 1,
        Math.floor(((idx + 1) * spokenSentences.length) / rawCues.length),
      );
      spokenText =
        spokenSentences.slice(startBucket, endBucket).join(" ").trim() ||
        sanitizeDisplayToSpoken(displayText);
    } else {
      spokenText = sanitizeDisplayToSpoken(displayText);
    }

    const estStart = Math.max(0, Math.round(cue.start_ms));
    const estEnd = Math.max(
      estStart + 1,
      Math.round(cue.end_ms > cue.start_ms ? cue.end_ms : estStart + estimateCueDurationMs(spokenText, paceMode)),
    );
    const estDur = estEnd - estStart;
    return {
      index: idx,
      cueId: uniqueCueId,
      blockId: cue.block_id || "",
      displayText,
      spokenText,
      estimatedStartMs: estStart,
      estimatedEndMs: estEnd,
      actualStartMs: estStart,
      actualEndMs: estEnd,
      actualDurationMs: estDur,
      pauseAfterMs: idx < rawCues.length - 1 ? pauseGap : 0,
      measured: false,
      durationSource: "estimated",
      audioUrl: null,
      provider: null,
      ttsTier: null,
      status: "idle",
    };
  });

  return reconcileCueTimings(baseCues, undefined, pauseGap).cues;
}

/**
 * Pure zero-drift timeline reconciler.
 * Back-fills contiguous ``[actualStartMs, actualEndMs]`` from measured audio
 * durations using floating-point accumulation so quantization error stays
 * <= 0.5 ms (strictly < 20 ms) even under 2.8x slow formula audio clips.
 */
export function reconcileCueTimings(
  cues: readonly ScheduledCue[],
  measuredDurationsMs?: Readonly<Record<string, number>>,
  interCuePauseMs = 0,
): ReconcileTimelineResult {
  if (cues.length === 0) {
    return {
      cues: [],
      totalDurationMs: 0,
      maxDriftMs: 0,
      preReconcileDriftMs: 0,
    };
  }

  const pauseGap = Math.max(0, Math.round(interCuePauseMs));
  let cursorExact = 0;
  let maxDriftMs = 0;
  let preReconcileDriftMs = 0;

  const reconciled: ScheduledCue[] = cues.map((cue, idx) => {
    const override = measuredDurationsMs?.[cue.cueId];
    const hasOverride =
      typeof override === "number" && Number.isFinite(override) && override > 0;
    const exactDur = hasOverride
      ? override
      : Math.max(1, cue.actualDurationMs || cue.estimatedEndMs - cue.estimatedStartMs || 400);
    const measured = hasOverride ? true : cue.measured;
    const pauseAfter = idx < cues.length - 1 ? pauseGap : 0;

    const exactStart = cursorExact;
    const exactEnd = exactStart + exactDur;
    const actualStartMs = Math.round(exactStart);
    const actualEndMs = Math.max(actualStartMs + 1, Math.round(exactEnd));
    const actualDurationMs = actualEndMs - actualStartMs;

    const residualDrift = Math.max(
      Math.abs(actualStartMs - exactStart),
      Math.abs(actualEndMs - exactEnd),
    );
    const estDrift = Math.max(
      Math.abs(cue.estimatedStartMs - actualStartMs),
      Math.abs(cue.estimatedEndMs - actualEndMs),
    );
    if (residualDrift > maxDriftMs) maxDriftMs = residualDrift;
    if (estDrift > preReconcileDriftMs) preReconcileDriftMs = estDrift;

    cursorExact = exactEnd + pauseAfter;
    return {
      ...cue,
      index: idx,
      actualStartMs,
      actualEndMs,
      actualDurationMs,
      pauseAfterMs: pauseAfter,
      measured,
    };
  });

  const totalDurationMs = Math.max(
    reconciled[reconciled.length - 1].actualEndMs,
    Math.round(cursorExact),
  );
  return {
    cues: reconciled,
    totalDurationMs,
    maxDriftMs: Math.round(maxDriftMs * 1000) / 1000,
    preReconcileDriftMs: Math.round(preReconcileDriftMs * 1000) / 1000,
  };
}

/**
 * Resolves the active cue index at ``positionMs`` using half-open intervals
 * ``[actualStartMs, actualEndMs + pauseAfterMs)`` for non-final cues so boundary
 * seeks never oscillate between adjacent cues.
 */
export function findCueIndexAtMs(
  cues: readonly ScheduledCue[],
  positionMs: number,
): number {
  if (cues.length === 0) return -1;
  const clamped = Math.max(0, positionMs);
  for (let i = 0; i < cues.length; i += 1) {
    const cue = cues[i];
    const windowEnd = cue.actualEndMs + cue.pauseAfterMs;
    if (i === cues.length - 1) {
      return i;
    }
    if (clamped < windowEnd) {
      return i;
    }
  }
  return cues.length - 1;
}

async function extractJsonErrorDetail(resp: Response): Promise<string> {
  try {
    const body = (await resp.json()) as { detail?: unknown };
    if (typeof body.detail === "string" && body.detail.trim()) {
      return body.detail;
    }
    if (Array.isArray(body.detail)) {
      const first = body.detail[0] as { msg?: string } | undefined;
      if (typeof first?.msg === "string" && first.msg.trim()) {
        return first.msg;
      }
    }
  } catch {
    /* non-JSON response body */
  }
  return "";
}

function isRetryableFallbackStatus(status: number): boolean {
  return status === 429 || status === 408 || status === 504 || status === 0;
}

/**
 * Fetches one semantic cue's audio from ``POST /api/voice/tts/cue`` (parsing
 * ``X-Lucern-Cue-Duration-Ms``) or from ``POST /api/voice/tts`` for legacy
 * single-string narrations without caption cues.
 */
export async function fetchCueAudioChunk(
  req: CueFetchRequest,
  signal?: AbortSignal,
): Promise<CueFetchResult> {
  if (req.useLegacyTtsEndpoint) {
    const res = await fetchTtsAudioChunk(req.text, signal);
    if (!res.ok) {
      return {
        ok: false,
        aborted: res.aborted,
        status: res.status,
        detail: res.detail,
        retryableFallback: !res.aborted && isRetryableFallbackStatus(res.status),
      };
    }
    return {
      ok: true,
      blob: res.blob,
      actualDurationMs: null,
      provider: null,
      ttsTier: res.ttsTier,
      durationSource: "estimated",
    };
  }

  try {
    const resp = await apiFetch(apiUrl("/api/voice/tts/cue"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        cue_id: req.cueId,
        block_id: req.blockId || undefined,
        text: req.text,
        language: req.language,
        pace_mode: req.paceMode,
      }),
      ...(signal ? { signal } : {}),
    });

    if (resp.status === 404 || resp.status === 405) {
      return fetchCueAudioChunk({ ...req, useLegacyTtsEndpoint: true }, signal);
    }

    if (!resp.ok) {
      return {
        ok: false,
        aborted: false,
        status: resp.status,
        detail: await extractJsonErrorDetail(resp),
        retryableFallback: isRetryableFallbackStatus(resp.status),
      };
    }

    const rawDuration = resp.headers?.get?.("X-Lucern-Cue-Duration-Ms") ?? "";
    const parsedDuration = Number(rawDuration);
    const hasServerDuration = Number.isFinite(parsedDuration) && parsedDuration > 0;
    const provider = resp.headers?.get?.("X-Lucern-Provider") ?? null;
    const ttsTier = resp.headers?.get?.("X-Lucern-TTS-Tier") ?? null;
    const blob = await resp.blob();
    if (!blob.size) {
      return {
        ok: false,
        aborted: false,
        status: 502,
        detail: "",
        retryableFallback: false,
      };
    }
    return {
      ok: true,
      blob,
      actualDurationMs: hasServerDuration ? Math.round(parsedDuration) : null,
      provider,
      ttsTier,
      durationSource: hasServerDuration ? "server_header" : "estimated",
    };
  } catch (err) {
    const aborted = err instanceof Error && err.name === "AbortError";
    return {
      ok: false,
      aborted,
      status: 0,
      detail: "",
      retryableFallback: !aborted,
    };
  }
}

/**
 * Best-effort client AudioBuffer duration probe when server duration headers
 * are unavailable. Safe no-op returning ``null`` under SSR or jsdom.
 */
export async function probeAudioBufferDurationMs(blob: Blob): Promise<number | null> {
  if (typeof window === "undefined") return null;
  const AudioCtx =
    window.AudioContext ??
    (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  if (typeof AudioCtx !== "function" || typeof blob.arrayBuffer !== "function") {
    return null;
  }
  let ctx: AudioContext | null = null;
  try {
    const arrayBuffer = await blob.arrayBuffer();
    if (!arrayBuffer.byteLength) return null;
    ctx = new AudioCtx();
    const decoded = await ctx.decodeAudioData(arrayBuffer.slice(0));
    if (Number.isFinite(decoded.duration) && decoded.duration > 0) {
      return Math.round(decoded.duration * 1000);
    }
    return null;
  } catch {
    return null;
  } finally {
    if (ctx && typeof ctx.close === "function") {
      try {
        await ctx.close();
      } catch {
        /* ignore */
      }
    }
  }
}

/**
 * Deterministic Cue-0 prioritized audio scheduler & zero-drift timeline engine.
 */
export class CueAudioScheduler {
  private cues: ScheduledCue[];
  private totalDurationMs: number;
  private maxDriftMs: number;
  private preReconcileDriftMs: number;
  private currentCueIndex = 0;
  private elapsedMs = 0;
  private playing = false;
  private synthesizing = false;
  private paceMode: WhiteboardPaceMode;
  private playbackRate: PlaybackRateValue;
  private dataSaverMode: boolean;
  private readonly allowInterCuePause: boolean;
  private readonly language: "zh" | "en";
  private readonly maxConcurrentPrefetch: number;
  private readonly prefetchAhead: number;
  private readonly useLegacyTtsEndpoint: boolean;
  private readonly fetcher: (req: CueFetchRequest, signal: AbortSignal) => Promise<CueFetchResult>;
  private readonly createObjectUrl: (blob: Blob) => string;
  private readonly revokeObjectUrl: (url: string) => void;
  private readonly sessionCache: Map<string, CachedCueAudio>;
  private readonly ownsSessionCache: boolean;
  private readonly deferredRevokeUrls: Set<string>;
  private readonly getActiveAudioUrl?: () => string | null;
  private cacheNamespace: string;
  private readonly maxSessionCache: number;
  private readonly onStateChange?: (snapshot: CueSchedulerSnapshot) => void;

  private generation = 0;
  private activeAbort: AbortController | null = null;
  private inFlight = new Map<number, Promise<LoadedCueOutcome>>();
  private degraded = false;
  private degradedReason: CueDegradedReason = null;
  private degradedDetail = "";

  constructor(options: CueAudioSchedulerOptions) {
    this.language = options.language ?? "zh";
    this.paceMode = normalizePaceMode(options.paceMode);
    this.playbackRate = normalizePlaybackRate(options.playbackRate);
    this.dataSaverMode = Boolean(options.dataSaverMode);
    this.allowInterCuePause = options.allowInterCuePause ?? true;
    this.maxConcurrentPrefetch = Math.max(1, options.maxConcurrentPrefetch ?? 2);
    this.prefetchAhead = Math.max(1, options.prefetchAhead ?? 2);
    this.useLegacyTtsEndpoint = Boolean(options.useLegacyTtsEndpoint);
    this.fetcher = options.fetcher ?? fetchCueAudioChunk;
    this.createObjectUrl = options.createObjectUrl ?? ((blob) => URL.createObjectURL(blob));
    this.revokeObjectUrl = options.revokeObjectUrl ?? ((url) => URL.revokeObjectURL(url));
    this.ownsSessionCache = !options.sessionCache;
    this.sessionCache = options.sessionCache ?? new Map<string, CachedCueAudio>();
    this.deferredRevokeUrls = options.deferredRevokeUrls ?? new Set<string>();
    this.getActiveAudioUrl = options.getActiveAudioUrl;
    this.cacheNamespace = options.cacheNamespace ?? "tts";
    this.maxSessionCache = Math.max(4, options.maxSessionCache ?? MAX_DEFAULT_SESSION_CACHE);
    this.onStateChange = options.onStateChange;

    const initial = reconcileCueTimings(
      options.cues,
      undefined,
      this.getInterCuePauseMs(),
    );
    this.cues = initial.cues;
    this.totalDurationMs = initial.totalDurationMs;
    this.maxDriftMs = initial.maxDriftMs;
    this.preReconcileDriftMs = initial.preReconcileDriftMs;
  }

  private getInterCuePauseMs(): number {
    return this.allowInterCuePause ? PACE_MODE_CONFIGS[this.paceMode].interCuePauseMs : 0;
  }

  getGeneration(): number {
    return this.generation;
  }

  getEffectiveRate(): number {
    return getEffectivePlaybackRate(this.playbackRate, this.paceMode);
  }

  getActiveCue(): ScheduledCue | null {
    if (this.cues.length === 0) return null;
    const idx = Math.max(0, Math.min(this.cues.length - 1, this.currentCueIndex));
    return this.cues[idx] ?? null;
  }

  getActiveBlockId(): string | null {
    const active = this.getActiveCue();
    return active?.blockId ? active.blockId : null;
  }

  getSnapshot(): CueSchedulerSnapshot {
    const activeCue = this.getActiveCue();
    return {
      cues: this.cues,
      totalDurationMs: this.totalDurationMs,
      maxDriftMs: this.maxDriftMs,
      preReconcileDriftMs: this.preReconcileDriftMs,
      currentCueIndex: this.currentCueIndex,
      activeCue,
      activeBlockId: activeCue?.blockId ? activeCue.blockId : null,
      elapsedMs: this.elapsedMs,
      playing: this.playing,
      synthesizing: this.synthesizing,
      paceMode: this.paceMode,
      playbackRate: this.playbackRate,
      effectivePlaybackRate: this.getEffectiveRate(),
      dataSaverMode: this.dataSaverMode,
      degraded: this.degraded,
      degradedReason: this.degradedReason,
      degradedDetail: this.degradedDetail,
    };
  }

  private emit(): CueSchedulerSnapshot {
    const snap = this.getSnapshot();
    this.onStateChange?.(snap);
    return snap;
  }

  setPlaying(playing: boolean): CueSchedulerSnapshot {
    this.playing = playing;
    if (!playing) {
      this.synthesizing = false;
    }
    return this.emit();
  }

  setSynthesizing(synthesizing: boolean): CueSchedulerSnapshot {
    this.synthesizing = synthesizing;
    return this.emit();
  }

  setDataSaverMode(enabled: boolean): CueSchedulerSnapshot {
    this.dataSaverMode = Boolean(enabled);
    return this.emit();
  }

  setCacheNamespace(namespace: string): void {
    this.cacheNamespace = namespace || "tts";
  }

  setPlaybackRate(rate: PlaybackRateValue): CueSchedulerSnapshot {
    this.playbackRate = normalizePlaybackRate(rate);
    return this.emit();
  }

  /**
   * Switches narration pace while preserving the active cue and local offset
   * (never resets learner progress to 0).
   */
  setPaceMode(mode: WhiteboardPaceMode): CueSchedulerSnapshot {
    const next = normalizePaceMode(mode);
    if (next === this.paceMode) {
      return this.getSnapshot();
    }
    const prevCue = this.getActiveCue();
    const rawOffset = prevCue ? Math.max(0, this.elapsedMs - prevCue.actualStartMs) : 0;
    const wasInPauseGap = Boolean(
      prevCue && prevCue.pauseAfterMs > 0 && rawOffset >= prevCue.actualDurationMs,
    );
    const localOffset = prevCue
      ? Math.min(prevCue.actualDurationMs, rawOffset)
      : 0;
    this.paceMode = next;
    const reconciled = reconcileCueTimings(
      this.cues,
      undefined,
      this.getInterCuePauseMs(),
    );
    this.cues = reconciled.cues;
    this.totalDurationMs = reconciled.totalDurationMs;
    this.maxDriftMs = reconciled.maxDriftMs;
    this.preReconcileDriftMs = reconciled.preReconcileDriftMs;
    const updatedCue = this.getActiveCue();
    if (updatedCue) {
      if (
        (wasInPauseGap || localOffset >= updatedCue.actualDurationMs) &&
        updatedCue.pauseAfterMs <= 0 &&
        updatedCue.index < this.cues.length - 1
      ) {
        const nextCue = this.cues[updatedCue.index + 1];
        this.currentCueIndex = nextCue.index;
        this.elapsedMs = nextCue.actualStartMs;
      } else {
        this.elapsedMs = Math.min(
          this.totalDurationMs,
          updatedCue.actualStartMs + Math.min(updatedCue.actualDurationMs, localOffset),
        );
      }
    }
    return this.emit();
  }

  private applyMeasuredDuration(
    cueId: string,
    durationMs: number,
    source: CueDurationSource,
    shouldEmit: boolean,
  ): CueSchedulerSnapshot {
    if (!Number.isFinite(durationMs) || durationMs <= 0) {
      return this.getSnapshot();
    }
    const targetIdx = this.cues.findIndex((c) => c.cueId === cueId);
    if (targetIdx < 0) {
      return this.getSnapshot();
    }

    const prevCurrentCue = this.getActiveCue();
    const prevLocalOffset = prevCurrentCue
      ? Math.max(0, this.elapsedMs - prevCurrentCue.actualStartMs)
      : 0;
    const wasInPauseGap = Boolean(
      prevCurrentCue && prevLocalOffset > prevCurrentCue.actualDurationMs,
    );

    const targetCue = this.cues[targetIdx];
    const targetCacheKey = this.getCacheKey(targetCue);
    const cachedEntry = this.sessionCache.get(targetCacheKey);
    if (cachedEntry) {
      cachedEntry.actualDurationMs = Math.round(durationMs);
      cachedEntry.durationSource = source;
    }

    const updatedCues = this.cues.map((cue, idx) =>
      idx === targetIdx
        ? {
            ...cue,
            actualDurationMs: Math.round(durationMs),
            measured: true,
            durationSource: source,
          }
        : cue,
    );

    const reconciled = reconcileCueTimings(
      updatedCues,
      { [cueId]: durationMs },
      this.getInterCuePauseMs(),
    );
    this.cues = reconciled.cues;
    this.totalDurationMs = reconciled.totalDurationMs;
    this.maxDriftMs = reconciled.maxDriftMs;
    this.preReconcileDriftMs = reconciled.preReconcileDriftMs;

    // Keep current elapsed position locked to the active cue's shifted start.
    const nextCurrentCue = this.getActiveCue();
    if (nextCurrentCue) {
      const isLastCue = nextCurrentCue.index === this.cues.length - 1;
      const maxLocal = wasInPauseGap
        ? isLastCue
          ? nextCurrentCue.actualDurationMs
          : Math.max(
              nextCurrentCue.actualDurationMs,
              nextCurrentCue.actualDurationMs + nextCurrentCue.pauseAfterMs - 1,
            )
        : nextCurrentCue.actualDurationMs;
      const clampedLocal = Math.min(maxLocal, prevLocalOffset);
      this.elapsedMs = Math.min(
        this.totalDurationMs,
        nextCurrentCue.actualStartMs + clampedLocal,
      );
    }
    return shouldEmit ? this.emit() : this.getSnapshot();
  }

  /**
   * Back-fills a cue's measured audio duration (from ``X-Lucern-Cue-Duration-Ms``,
   * ``HTMLAudioElement.duration``, or ``AudioBuffer.duration``) and shifts all
   * subsequent cues continuously while keeping the current cue locked (< 1 ms drift).
   */
  reportMeasuredDuration(
    cueId: string,
    durationMs: number,
    source: CueDurationSource,
  ): CueSchedulerSnapshot {
    return this.applyMeasuredDuration(cueId, durationMs, source, true);
  }

  /**
   * Synchronizes the logical timeline clock directly against live audio playback
   * time for ``cueIndex``. Guarantees < 1 ms alignment between played audio and
   * ``activeCue`` / ``activeBlockId``.
   */
  syncAudioTime(
    cueIndex: number,
    cueLocalMs: number,
    elementDurationMs?: number,
  ): CueSchedulerSnapshot {
    const cue = this.cues[cueIndex];
    if (!cue) return this.getSnapshot();

    const safeLocalMs = Math.max(0, Math.round(Number.isFinite(cueLocalMs) ? cueLocalMs : 0));
    this.currentCueIndex = cueIndex;

    if (
      typeof elementDurationMs === "number" &&
      Number.isFinite(elementDurationMs) &&
      elementDurationMs > 0
    ) {
      const roundedDur = Math.round(elementDurationMs);
      if (!cue.measured || Math.abs(roundedDur - cue.actualDurationMs) >= 5) {
        this.applyMeasuredDuration(cue.cueId, roundedDur, "audio_element", false);
      }
    }

    let latestCue = this.cues[cueIndex];
    if (!latestCue) return this.getSnapshot();
    if (safeLocalMs > latestCue.actualDurationMs) {
      // Defensive guard: never let elapsedMs spill into Cue i+1 or freeze while Cue i audio plays.
      this.applyMeasuredDuration(latestCue.cueId, safeLocalMs, "audio_element", false);
      latestCue = this.cues[cueIndex];
      if (!latestCue) return this.getSnapshot();
    }

    this.elapsedMs = Math.min(
      this.totalDurationMs,
      latestCue.actualStartMs + Math.min(latestCue.actualDurationMs, safeLocalMs),
    );
    return this.emit();
  }

  /**
   * Advances timeline smoothly during inter-cue pauses or silent fallback playback.
   */
  setElapsedMs(nextMs: number): CueSchedulerSnapshot {
    const clamped = Math.max(0, Math.min(this.totalDurationMs, Math.round(nextMs)));
    this.elapsedMs = clamped;
    const idx = findCueIndexAtMs(this.cues, clamped);
    if (idx >= 0) {
      this.currentCueIndex = idx;
    }
    return this.emit();
  }

  /**
   * Seeks immediately to any millisecond position on the reconciled timeline.
   */
  seekToMs(targetMs: number): SeekTarget {
    const clamped = Math.max(0, Math.min(this.totalDurationMs, Math.round(targetMs)));
    const targetIdx = Math.max(0, findCueIndexAtMs(this.cues, clamped));
    const cue = this.cues[targetIdx];
    this.currentCueIndex = targetIdx;
    this.elapsedMs = clamped;
    const inPauseGap = Boolean(
      cue &&
        cue.pauseAfterMs > 0 &&
        targetIdx < this.cues.length - 1 &&
        clamped >= cue.actualEndMs,
    );
    const remainingPauseMs =
      inPauseGap && cue
        ? Math.max(0, cue.actualEndMs + cue.pauseAfterMs - clamped)
        : 0;
    const offsetInCueMs = cue
      ? Math.max(0, Math.min(cue.actualDurationMs, clamped - cue.actualStartMs))
      : 0;
    this.emit();
    return {
      cueIndex: targetIdx,
      cueId: cue?.cueId ?? "cue_0",
      blockId: cue?.blockId ? cue.blockId : null,
      offsetInCueMs,
      elapsedMs: clamped,
      inPauseGap,
      remainingPauseMs,
    };
  }

  /**
   * Seeks directly to the start of a cue by zero-based index or ``cueId``.
   */
  seekToCue(cueIndexOrId: number | string): SeekTarget | null {
    const targetIdx =
      typeof cueIndexOrId === "number"
        ? cueIndexOrId
        : this.cues.findIndex((c) => c.cueId === cueIndexOrId);
    if (targetIdx < 0 || targetIdx >= this.cues.length) {
      return null;
    }
    const cue = this.cues[targetIdx];
    return this.seekToMs(cue.actualStartMs);
  }

  /**
   * Pauses playback and cancels obsolete network loads while preserving exact
   * ``currentCueIndex`` and ``elapsedMs`` (Iron Law #5).
   */
  pause(): CueSchedulerSnapshot {
    this.generation += 1;
    this.activeAbort?.abort();
    this.activeAbort = null;
    this.inFlight.clear();
    this.cues = this.cues.map((cue) =>
      cue.status === "loading" ? { ...cue, status: cue.audioUrl ? "ready" : "idle" } : cue,
    );
    this.playing = false;
    this.synthesizing = false;
    return this.emit();
  }

  resetDegraded(): CueSchedulerSnapshot {
    this.degraded = false;
    this.degradedReason = null;
    this.degradedDetail = "";
    return this.emit();
  }

  private getCacheKey(cue: ScheduledCue): string {
    const endpointTag = this.useLegacyTtsEndpoint ? "legacy" : "cue";
    return `${this.cacheNamespace}:${endpointTag}:${this.language}:${cue.spokenText}`;
  }

  private ensureAbortController(): AbortController {
    if (!this.activeAbort || this.activeAbort.signal.aborted) {
      this.activeAbort = new AbortController();
    }
    return this.activeAbort;
  }

  private storeCacheEntry(cacheKey: string, entry: CachedCueAudio): void {
    if (this.sessionCache.size >= this.maxSessionCache) {
      const oldestKey = this.sessionCache.keys().next().value;
      if (oldestKey !== undefined) {
        const evicted = this.sessionCache.get(oldestKey);
        this.sessionCache.delete(oldestKey);
        if (evicted) {
          const activeSrc = this.getActiveAudioUrl?.();
          if (activeSrc && activeSrc === evicted.url) {
            this.deferredRevokeUrls.add(evicted.url);
          } else {
            try {
              this.revokeObjectUrl(evicted.url);
            } catch {
              /* ignore */
            }
          }
        }
      }
    }
    this.sessionCache.set(cacheKey, entry);
  }

  private updateCueFields(index: number, patch: Partial<ScheduledCue>): void {
    if (index < 0 || index >= this.cues.length) return;
    this.cues = this.cues.map((cue, i) => (i === index ? { ...cue, ...patch } : cue));
  }

  /**
   * Loads one cue's audio (with session caching, in-flight deduplication, and
   * immediate ``X-Lucern-Cue-Duration-Ms`` timeline backfill).
   */
  async loadCue(index: number, options?: { priority?: boolean }): Promise<LoadedCueOutcome> {
    const cue = this.cues[index];
    if (!cue) {
      return {
        ok: false,
        aborted: false,
        status: 400,
        detail: "Cue index out of range.",
        retryableFallback: false,
      };
    }

    const gen = this.generation;
    const cacheKey = this.getCacheKey(cue);
    const cached = this.sessionCache.get(cacheKey);
    if (cached) {
      this.updateCueFields(index, {
        audioUrl: cached.url,
        provider: cached.provider,
        ttsTier: cached.ttsTier,
        status: "ready",
      });
      if (cached.actualDurationMs && cached.actualDurationMs > 0) {
        this.reportMeasuredDuration(cue.cueId, cached.actualDurationMs, cached.durationSource);
      } else {
        this.emit();
      }
      return {
        ok: true,
        cue: this.cues[index],
        url: cached.url,
        fromCache: true,
      };
    }

    const existing = this.inFlight.get(index);
    if (existing) {
      if (options?.priority && !this.synthesizing) {
        this.synthesizing = true;
        this.emit();
        return existing.finally(() => {
          if (gen === this.generation && this.synthesizing) {
            this.synthesizing = false;
            this.emit();
          }
        });
      }
      return existing;
    }

    // Do not hammer a 429 rate-limited backend again during the same playback run.
    if (this.degraded && this.degradedReason === "rate_limited") {
      this.updateCueFields(index, { status: "degraded" });
      if (options?.priority) {
        this.synthesizing = false;
      }
      this.emit();
      return {
        ok: false,
        aborted: false,
        status: 429,
        detail: this.degradedDetail,
        retryableFallback: true,
      };
    }

    const ac = this.ensureAbortController();
    this.updateCueFields(index, { status: "loading" });
    if (options?.priority) {
      this.synthesizing = true;
    }
    this.emit();

    const run = async (): Promise<LoadedCueOutcome> => {
      let res: CueFetchResult;
      try {
        res = await this.fetcher(
          {
            cueId: cue.cueId,
            blockId: cue.blockId,
            text: cue.spokenText,
            language: this.language,
            paceMode: this.paceMode,
            index,
            useLegacyTtsEndpoint: this.useLegacyTtsEndpoint,
          },
          ac.signal,
        );
      } catch (err) {
        const aborted = err instanceof Error && err.name === "AbortError";
        res = {
          ok: false,
          aborted,
          status: 0,
          detail: !aborted && err instanceof Error ? err.message : "",
          retryableFallback: !aborted,
        };
      }

      if (gen !== this.generation) {
        return {
          ok: false,
          aborted: true,
          status: 0,
          detail: "",
          retryableFallback: false,
        };
      }

      if (!res.ok) {
        if (!res.aborted) {
          this.degraded = true;
          const nextReason: CueDegradedReason =
            res.status === 429
              ? "rate_limited"
              : res.retryableFallback
                ? "timeout"
                : "provider_error";
          if (this.degradedReason !== "rate_limited" || nextReason === "rate_limited") {
            this.degradedReason = nextReason;
            this.degradedDetail = res.detail;
          }
          this.updateCueFields(index, {
            status: res.retryableFallback ? "degraded" : "error",
          });
          if (options?.priority) {
            this.synthesizing = false;
          }
          this.emit();
        }
        return res;
      }

      const existingAfterAwait = this.sessionCache.get(cacheKey);
      let url: string;
      if (existingAfterAwait) {
        url = existingAfterAwait.url;
      } else {
        url = this.createObjectUrl(res.blob);
        this.storeCacheEntry(cacheKey, {
          url,
          actualDurationMs: res.actualDurationMs,
          provider: res.provider,
          ttsTier: res.ttsTier,
          durationSource: res.durationSource,
        });
      }

      let measuredDurationMs = res.actualDurationMs;
      let durationSource = res.durationSource;
      if (measuredDurationMs === null) {
        const probed = await probeAudioBufferDurationMs(res.blob);
        if (gen !== this.generation) {
          return {
            ok: false,
            aborted: true,
            status: 0,
            detail: "",
            retryableFallback: false,
          };
        }
        if (probed && probed > 0) {
          measuredDurationMs = probed;
          durationSource = "audio_buffer";
          const cachedRef = this.sessionCache.get(cacheKey);
          if (cachedRef) {
            cachedRef.actualDurationMs = probed;
            cachedRef.durationSource = "audio_buffer";
          }
        }
      }

      this.updateCueFields(index, {
        audioUrl: url,
        provider: res.provider,
        ttsTier: res.ttsTier,
        status: "ready",
      });
      if (options?.priority) {
        this.synthesizing = false;
        if (this.degraded && this.degradedReason !== "rate_limited") {
          this.degraded = false;
          this.degradedReason = null;
          this.degradedDetail = "";
        }
      }
      if (measuredDurationMs && measuredDurationMs > 0) {
        this.reportMeasuredDuration(cue.cueId, measuredDurationMs, durationSource);
      } else {
        this.emit();
      }

      return {
        ok: true,
        cue: this.cues[index],
        url,
        fromCache: false,
      };
    };

    const task: Promise<LoadedCueOutcome> = run().finally(() => {
      if (this.inFlight.get(index) === task) {
        this.inFlight.delete(index);
      }
    });

    this.inFlight.set(index, task);
    return task;
  }

  /**
   * Computes which future cue indices should be prefetched after ``currentIndex``.
   * Under ``dataSaverMode`` this is strictly capped to ``[currentIndex + 1]``.
   */
  getPrefetchTargets(currentIndex: number): number[] {
    const windowSize = this.dataSaverMode ? 1 : this.prefetchAhead;
    const targets: number[] = [];
    for (let offset = 1; offset <= windowSize; offset += 1) {
      const idx = currentIndex + offset;
      if (idx < this.cues.length) {
        targets.push(idx);
      }
    }
    return targets;
  }

  /**
   * Background bounded-concurrency prefetcher for upcoming cues.
   */
  async schedulePrefetchAfter(currentIndex: number): Promise<void> {
    if (this.degraded) return;
    const gen = this.generation;
    const targets = this.getPrefetchTargets(currentIndex);
    if (targets.length === 0) return;

    const concurrency = this.dataSaverMode ? 1 : Math.min(this.maxConcurrentPrefetch, targets.length);
    let cursor = 0;

    const worker = async (): Promise<void> => {
      while (cursor < targets.length) {
        if (gen !== this.generation || this.degraded) return;
        const nextIdx = targets[cursor];
        cursor += 1;
        await this.loadCue(nextIdx, { priority: false });
      }
    };

    await Promise.all(Array.from({ length: concurrency }, () => worker()));
  }

  /**
   * Cue-0 fast-start pipeline: resolves the active cue FIRST so playback starts
   * immediately without network/CPU contention, then launches bounded prefetch
   * for Cue 1..2 (or only Cue 1 in ``data_saver_mode``).
   */
  async startCuePipeline(startIndex = this.currentCueIndex): Promise<LoadedCueOutcome> {
    if (this.cues.length === 0) {
      this.playing = false;
      this.synthesizing = false;
      this.emit();
      return {
        ok: false,
        aborted: false,
        status: 400,
        detail: "No cues to schedule.",
        retryableFallback: false,
      };
    }
    const safeIdx = Math.max(0, Math.min(this.cues.length - 1, startIndex));
    this.generation += 1;
    this.activeAbort?.abort();
    this.activeAbort = new AbortController();
    this.inFlight.clear();
    this.degraded = false;
    this.degradedReason = null;
    this.degradedDetail = "";
    this.currentCueIndex = safeIdx;
    this.playing = true;
    const gen = this.generation;

    const first = await this.loadCue(safeIdx, { priority: true });
    if (first.ok && gen === this.generation && !this.degraded) {
      void this.schedulePrefetchAfter(safeIdx);
    }
    return first;
  }

  dispose(): void {
    this.generation += 1;
    this.activeAbort?.abort();
    this.activeAbort = null;
    this.inFlight.clear();
    this.playing = false;
    this.synthesizing = false;
    if (this.ownsSessionCache) {
      for (const entry of this.sessionCache.values()) {
        try {
          this.revokeObjectUrl(entry.url);
        } catch {
          /* ignore */
        }
      }
      this.sessionCache.clear();
      for (const url of this.deferredRevokeUrls) {
        try {
          this.revokeObjectUrl(url);
        } catch {
          /* ignore */
        }
      }
      this.deferredRevokeUrls.clear();
    }
  }
}
