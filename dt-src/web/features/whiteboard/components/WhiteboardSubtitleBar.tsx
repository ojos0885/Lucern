"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import {
  ArrowRight,
  ChevronLeft,
  ChevronRight,
  Loader2,
  Pause,
  Play,
  Volume2,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  chunkSpeechForBrowser,
  splitChineseSpeechChunks,
} from "@/components/voice/SpeechButton";
import {
  fetchTtsAudioChunk,
  fetchVoiceCapabilities,
  type VoiceCapabilitiesPayload,
} from "@/features/settings/transport/voice-quickwin-api";
import { getLocale } from "@/lib/datetime";
import { notify } from "@/lib/notifications";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { formatSvgMathLabel } from "../lib/exportSvgAsset";
import type { WhiteboardNarration } from "../transport/whiteboard-api";

export interface WhiteboardSubtitleBarProps {
  frameId: string;
  narration: WhiteboardNarration;
  language?: "zh" | "en";
  pausedByInterrupt?: boolean;
  pauseSignal?: number;
  resumeSignal?: number;
  onPlayingChange?: (playing: boolean) => void;
  onActiveBlockChange?: (blockId: string | null) => void;
  frameIndex?: number;
  totalFrames?: number;
  isFinalFrame?: boolean;
  ctaPrimary?: boolean;
  onPrevFrame?: () => void;
  onNextFrame?: () => void;
  onEnterPractice?: () => void;
}

const SILENT_READING_CHARS_PER_SEC = 4.2;
const VOICE_CAPABILITIES_CACHE_TTL_MS = 5000;
const VOICE_CAPABILITIES_CHANGED_EVENT = "lucern:voice-capabilities-changed";
const MAX_TTS_SESSION_CACHE = 24;
const AUDIO_PLAYBACK_RATES = [
  { rate: 0.85, label: "0.85" },
  { rate: 1, label: "1.0" },
  { rate: 1.25, label: "1.25" },
] as const;

let cachedCapabilitiesEntry: {
  value: VoiceCapabilitiesPayload | null;
  fetchedAt: number;
} | null = null;
let inFlightCapabilitiesPromise: Promise<VoiceCapabilitiesPayload | null> | null = null;
let capabilitiesCacheGen = 0;

export function resetWhiteboardVoiceCacheForTest(): void {
  capabilitiesCacheGen += 1;
  cachedCapabilitiesEntry = null;
  inFlightCapabilitiesPromise = null;
}

function readFreshCapabilitiesCache(): VoiceCapabilitiesPayload | null {
  if (
    cachedCapabilitiesEntry &&
    Date.now() - cachedCapabilitiesEntry.fetchedAt < VOICE_CAPABILITIES_CACHE_TTL_MS
  ) {
    return cachedCapabilitiesEntry.value;
  }
  return null;
}

async function getCachedVoiceCapabilities(
  force = false,
): Promise<VoiceCapabilitiesPayload | null> {
  if (!force) {
    if (
      cachedCapabilitiesEntry &&
      Date.now() - cachedCapabilitiesEntry.fetchedAt < VOICE_CAPABILITIES_CACHE_TTL_MS
    ) {
      return cachedCapabilitiesEntry.value;
    }
    if (inFlightCapabilitiesPromise) {
      return inFlightCapabilitiesPromise;
    }
  } else {
    capabilitiesCacheGen += 1;
    cachedCapabilitiesEntry = null;
    inFlightCapabilitiesPromise = null;
  }

  const gen = capabilitiesCacheGen;
  const req = fetchVoiceCapabilities()
    .then((val) => {
      if (gen === capabilitiesCacheGen) {
        cachedCapabilitiesEntry = { value: val, fetchedAt: Date.now() };
      }
      if (inFlightCapabilitiesPromise === req) {
        inFlightCapabilitiesPromise = null;
      }
      return val;
    })
    .catch(() => {
      if (inFlightCapabilitiesPromise === req) {
        inFlightCapabilitiesPromise = null;
      }
      return null;
    });

  inFlightCapabilitiesPromise = req;
  return req;
}

const SUBTITLE_MATH_SPAN_RE = /\$\$[^$]+\$\$|\$[^$]+\$/g;
const SUBTITLE_TTS_LEAK_RE =
  /(?:[A-Za-z0-9)\]\u0391-\u03C9]\s*分之|\bbar[A-Z]\b|f'\(\s*xi\s*\)|(?<=[\u4e00-\u9fff]\s*)xi(?=\s*[\u4e00-\u9fff])|下标|chi的平方|sigma的平方|\bvec(?:p|I|a|b|F|n|i|j|k)\b|0cdot无穷大|\[[AE]mid\s|\b[A-Z]\s+(?:cup|cap)\s+[A-Z]\b|\boverline[A-Z]\b)/;
const SUBTITLE_TTS_FRAC_RE =
  /([A-Za-z0-9)\]\u0391-\u03C9](?:[A-Za-z0-9\s+\-()[\]\u0391-\u03C9]{0,20}[A-Za-z0-9)\]\u0391-\u03C9])?)\s*分之\s*([A-Za-z0-9([\u0391-\u03C9](?:[A-Za-z0-9\s+\-()[\]\u0391-\u03C9]{0,24}[A-Za-z0-9)\]\u0391-\u03C9])?)/g;
const SUBTITLE_TTS_SUBSCRIPT_RE =
  /(?<![A-Za-z0-9_\\])([A-Za-z\u0391-\u03C9\u0394]{1,3})\s*下标\s*([\u4e00-\u9fff]{1,2}|[A-Za-z0-9]{1,3})/g;
const SUBTITLE_TTS_VEC_MAP: Record<string, string> = {
  vecp: "$\\vec{p}$",
  vecI: "$\\vec{I}$",
  veca: "$\\vec{a}$",
  vecb: "$\\vec{b}$",
  vecF: "$\\vec{F}$",
  vecn: "$\\vec{n}$",
  veci: "$\\vec{i}$",
  vecj: "$\\vec{j}$",
  veck: "$\\vec{k}$",
};

/**
 * Defensively converts residual oral TTS tokens (e.g. ``b - a分之f(b) - f(a)``,
 * ``f'(xi)``, ``Q下标吸``, ``barX``) into clean KaTeX display text so spoken TTS
 * strings never leak verbatim into the visible subtitle bar.
 */
export function sanitizeSubtitleDisplayText(raw: string): string {
  const input = (raw || "").replace(/[\t\r\f]+/g, " ").replace(/\s+/g, " ").trim();
  if (!input) return "";

  const preserved: string[] = [];
  let masked = input.replace(SUBTITLE_MATH_SPAN_RE, (match) => {
    const idx = preserved.length;
    preserved.push(match);
    return `@@WBSUB_${idx}@@`;
  });

  // Drop any stray unbalanced lone $ in outside prose.
  masked = masked.replace(/\$/g, "");
  masked = masked.replace(/f'\(\s*xi\s*\)/g, () => "$f'(\\xi)$");
  masked = masked.replace(
    /(?<![A-Za-z0-9_\\])xi(?![A-Za-z0-9_])/g,
    (match, offset: number, full: string) => {
      const before = full.slice(Math.max(0, offset - 1), offset);
      const after = full.slice(offset + match.length, offset + match.length + 1);
      if (
        before &&
        after &&
        /[\u4e00-\u9fff\s（(，,。；;：:∈]/.test(before) &&
        /[\u4e00-\u9fff\s）)，,。；;：:∈]/.test(after)
      ) {
        return "$\\xi$";
      }
      return match;
    },
  );
  masked = masked.replace(/chi的平方/g, () => "$\\chi^2$");
  masked = masked.replace(/sigma的平方/g, () => "$\\sigma^2$");
  masked = masked.replace(/(?<![A-Za-z\\])bar([A-Z])\b/g, (_m, sym: string) => `$\\bar{${sym}}$`);
  for (const [token, replacement] of Object.entries(SUBTITLE_TTS_VEC_MAP)) {
    masked = masked.replace(new RegExp(`(?<![A-Za-z\\\\])${token}\\b`, "g"), () => replacement);
  }
  masked = masked.replace(
    SUBTITLE_TTS_FRAC_RE,
    (_m, denom: string, numer: string) => {
      const d = denom.trim();
      const n = numer.trim();
      return d && n ? `$\\frac{${n}}{${d}}$` : _m;
    },
  );
  masked = masked.replace(
    SUBTITLE_TTS_SUBSCRIPT_RE,
    (_m, base: string, sub: string) =>
      /[\u4e00-\u9fff]/.test(sub) ? `$${base}_{\\text{${sub}}}$` : `$${base}_{${sub}}$`,
  );
  masked = masked.replace(/0cdot无穷大/g, () => "$0\\cdot\\infty$");
  masked = masked.replace(/\[Amid\s+([A-Za-z0-9]+)\]/g, (_m, rhs: string) => `$[A \\mid ${rhs}]$`);
  masked = masked.replace(/\[Emid\s+([^\]]+)\]/g, (_m, rhs: string) => `$[E \\mid ${rhs.trim()}]$`);
  masked = masked.replace(/\b([A-Z])\s+cup\s+([A-Z])\b/g, (_m, a: string, b: string) => `$${a} \\cup ${b}$`);
  masked = masked.replace(/\b([A-Z])\s+cap\s+([A-Z])\b/g, (_m, a: string, b: string) => `$${a} \\cap ${b}$`);
  masked = masked.replace(/\boverline([A-Z])\b/g, (_m, sym: string) => `$\\overline{${sym}}$`);
  masked = masked.replace(/\bnabla\s+([A-Za-z])/g, (_m, sym: string) => `$\\nabla ${sym}$`);

  for (let i = 0; i < preserved.length; i += 1) {
    masked = masked.replace(`@@WBSUB_${i}@@`, () => preserved[i]);
  }

  // Final balance guard on unescaped single-$ spans.
  const withoutEscaped = masked.replace(/\\\$/g, "").replace(/\$\$[^$]*\$\$/g, "");
  const singleCount = (withoutEscaped.match(/\$/g) ?? []).length;
  if (singleCount % 2 !== 0) {
    masked = masked.replace(/\$/g, "");
  }

  return masked.replace(/\s+/g, " ").trim();
}

/**
 * Resolves the visible subtitle string, strictly preferring clean display text
 * (``captions`` / ``subtitle_zh``) over raw TTS ``spoken_narration_zh`` and
 * filtering out oral pronunciation strings.
 */
export function resolveSubtitleDisplayText(
  narration: WhiteboardNarration,
  activeCueText?: string | null,
): string {
  const cue = (activeCueText || "").trim();
  const explicitSub = (narration.subtitle_zh || "").trim();
  if (cue && !SUBTITLE_TTS_LEAK_RE.test(cue)) {
    return sanitizeSubtitleDisplayText(cue);
  }
  if (explicitSub) {
    return sanitizeSubtitleDisplayText(explicitSub);
  }
  return sanitizeSubtitleDisplayText(cue || narration.spoken_narration_zh || "");
}

export function WhiteboardSubtitleBar({
  frameId,
  narration,
  language = "zh",
  pausedByInterrupt = false,
  pauseSignal,
  resumeSignal,
  onPlayingChange,
  onActiveBlockChange,
  frameIndex,
  totalFrames,
  isFinalFrame = false,
  ctaPrimary = false,
  onPrevFrame,
  onNextFrame,
  onEnterPractice,
}: WhiteboardSubtitleBarProps) {
  const { t } = useTranslation();
  const [playing, setPlaying] = useState(false);
  const [synthesizing, setSynthesizing] = useState(false);
  const [usingNeuralAudio, setUsingNeuralAudio] = useState(false);
  const [ttsDegradedToFallback, setTtsDegradedToFallback] = useState(false);
  const [capabilities, setCapabilities] = useState<VoiceCapabilitiesPayload | null>(() =>
    readFreshCapabilitiesCache(),
  );
  const [elapsedMs, setElapsedMs] = useState(0);
  const [playbackRate, setPlaybackRate] = useState<number>(1);
  const playbackRateRef = useRef<number>(1);
  const hasSpeechSynthesisApi =
    typeof window !== "undefined" &&
    "speechSynthesis" in window &&
    typeof SpeechSynthesisUtterance !== "undefined";
  const [usingWebSpeechFallback, setUsingWebSpeechFallback] = useState(
    !narration.audio_url &&
      (narration.tts_fallback_mode === "web_speech" || hasSpeechSynthesisApi),
  );
  const [usingSilentFallback, setUsingSilentFallback] = useState(
    !narration.audio_url &&
      narration.tts_fallback_mode === "silent_timer" &&
      !hasSpeechSynthesisApi,
  );
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const audioCacheRef = useRef<Map<string, { url: string; ttsTier: string | null }>>(
    new Map(),
  );
  const deferredRevokeUrlsRef = useRef<Set<string>>(new Set());
  const playbackGenRef = useRef(0);
  const ttsAbortRef = useRef<AbortController | null>(null);
  const priorChunksDurationMsRef = useRef(0);
  const lastBlockRef = useRef<string | null>(null);
  const lastPauseSignalRef = useRef<number>(pauseSignal ?? 0);
  const lastResumeSignalRef = useRef<number>(resumeSignal ?? 0);
  const startPlayRef = useRef<() => void>(() => {});
  const lastFocusTickAtRef = useRef<number>(0);
  const hasOpusAudio =
    narration.tts_fallback_mode === "opus_pack" && Boolean(narration.audio_url);
  const hasNaturalTts =
    !narration.audio_url &&
    Boolean(
      capabilities &&
        (capabilities.active_voice_quality
          ? capabilities.active_voice_quality === "neural_cloud" ||
            capabilities.active_voice_quality === "local_neural" ||
            capabilities.active_voice_quality === "local_openai_endpoint"
          : capabilities.tts_configured || capabilities.local_pack_ready),
    );
  const showNaturalBadge = !hasOpusAudio && hasNaturalTts && !ttsDegradedToFallback;
  const unifiedNavEnabled = totalFrames !== undefined;

  const totalDurationMs = useMemo(() => {
    if (narration.duration_ms > 0) return narration.duration_ms;
    const len = (narration.spoken_narration_zh || "").trim().length;
    return Math.max(2500, Math.round((len / SILENT_READING_CHARS_PER_SEC) * 1000));
  }, [narration.duration_ms, narration.spoken_narration_zh]);

  const stopSpeech = useCallback(() => {
    playbackGenRef.current += 1;
    ttsAbortRef.current?.abort();
    ttsAbortRef.current = null;
    if (audioRef.current) {
      try {
        audioRef.current.pause();
        audioRef.current.onended = null;
        audioRef.current.onerror = null;
      } catch {
        /* ignore */
      }
    }
    if (deferredRevokeUrlsRef.current.size > 0) {
      const activeSrc = audioRef.current?.src;
      for (const url of Array.from(deferredRevokeUrlsRef.current)) {
        if (url !== activeSrc) {
          deferredRevokeUrlsRef.current.delete(url);
          try {
            URL.revokeObjectURL(url);
          } catch {
            /* ignore */
          }
        }
      }
    }
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      try {
        window.speechSynthesis.cancel();
      } catch {
        /* ignore */
      }
    }
    setSynthesizing(false);
    setUsingNeuralAudio(false);
  }, []);

  // Query active voice capabilities & subscribe to live updates from Settings
  useEffect(() => {
    let active = true;
    void getCachedVoiceCapabilities(false).then((next) => {
      if (active) {
        setCapabilities(next);
      }
    });
    const onCapabilitiesChanged = () => {
      void getCachedVoiceCapabilities(true).then((next) => {
        if (active) {
          setCapabilities(next);
          setTtsDegradedToFallback(false);
        }
      });
    };
    if (typeof window !== "undefined") {
      window.addEventListener(VOICE_CAPABILITIES_CHANGED_EVENT, onCapabilitiesChanged);
    }
    return () => {
      active = false;
      if (typeof window !== "undefined") {
        window.removeEventListener(VOICE_CAPABILITIES_CHANGED_EVENT, onCapabilitiesChanged);
      }
    };
  }, []);

  // Reset clock cleanly on frame transition
  useEffect(() => {
    stopSpeech();
    setPlaying(false);
    setElapsedMs(0);
    setTtsDegradedToFallback(false);
    priorChunksDurationMsRef.current = 0;
    const webSpeechReady =
      !narration.audio_url &&
      (narration.tts_fallback_mode === "web_speech" ||
        (typeof window !== "undefined" && "speechSynthesis" in window));
    setUsingWebSpeechFallback(webSpeechReady);
    setUsingSilentFallback(!narration.audio_url && !webSpeechReady);
    lastBlockRef.current = null;
  }, [frameId, narration.audio_url, narration.tts_fallback_mode, stopSpeech]);

  // External pause (e.g. tutor Q&A interrupt)
  useEffect(() => {
    if (pausedByInterrupt && playing) {
      stopSpeech();
      setPlaying(false);
    }
  }, [pausedByInterrupt, playing, stopSpeech]);

  // Rising-edge pause signal (e.g. opening tutor drawer pauses once without locking Play)
  useEffect(() => {
    const nextSignal = pauseSignal ?? 0;
    if (nextSignal > lastPauseSignalRef.current) {
      lastPauseSignalRef.current = nextSignal;
      if (playing) {
        stopSpeech();
        setPlaying(false);
      }
    } else {
      lastPauseSignalRef.current = nextSignal;
    }
  }, [pauseSignal, playing, stopSpeech]);

  // Notify parent when playback state toggles (used by in-place interrupt Q&A card)
  useEffect(() => {
    onPlayingChange?.(playing);
  }, [onPlayingChange, playing]);

  // Rising-edge resume signal (e.g. resuming lecture audio after an inline interrupt Q&A)
  useEffect(() => {
    const nextResume = resumeSignal ?? 0;
    if (nextResume > lastResumeSignalRef.current) {
      lastResumeSignalRef.current = nextResume;
      startPlayRef.current();
    } else {
      lastResumeSignalRef.current = nextResume;
    }
  }, [resumeSignal]);

  // Unmount cleanup: cancel in-flight playback & revoke all session blob URLs
  useEffect(() => {
    const cache = audioCacheRef.current;
    const deferred = deferredRevokeUrlsRef.current;
    return () => {
      playbackGenRef.current += 1;
      ttsAbortRef.current?.abort();
      ttsAbortRef.current = null;
      if (audioRef.current) {
        try {
          audioRef.current.pause();
          audioRef.current.onended = null;
          audioRef.current.onerror = null;
          audioRef.current.src = "";
        } catch {
          /* ignore */
        }
      }
      if (typeof window !== "undefined" && "speechSynthesis" in window) {
        try {
          window.speechSynthesis.cancel();
        } catch {
          /* ignore */
        }
      }
      for (const entry of cache.values()) {
        try {
          URL.revokeObjectURL(entry.url);
        } catch {
          /* ignore */
        }
      }
      cache.clear();
      for (const url of deferred) {
        try {
          URL.revokeObjectURL(url);
        } catch {
          /* ignore */
        }
      }
      deferred.clear();
    };
  }, []);

  useEffect(() => {
    playbackRateRef.current = playbackRate;
    if (audioRef.current) {
      audioRef.current.playbackRate = playbackRate;
    }
  }, [playbackRate]);

  // Silent reading timer decoupled from .opus / neural TTS <audio>
  useEffect(() => {
    if (!playing) return;
    if ((narration.audio_url || usingNeuralAudio) && !usingSilentFallback && audioRef.current) {
      const el = audioRef.current;
      el.playbackRate = playbackRate;
      const syncAudio = () => {
        if (Number.isFinite(el.currentTime)) {
          const offset = usingNeuralAudio ? priorChunksDurationMsRef.current : 0;
          setElapsedMs(Math.min(totalDurationMs, offset + Math.round(el.currentTime * 1000)));
        }
      };
      el.addEventListener("timeupdate", syncAudio);
      if (narration.audio_url) {
        const onEnded = () => {
          setPlaying(false);
          setElapsedMs(totalDurationMs);
        };
        const onError = () => {
          setUsingSilentFallback(true);
        };
        el.addEventListener("ended", onEnded);
        el.addEventListener("error", onError);
        return () => {
          el.removeEventListener("timeupdate", syncAudio);
          el.removeEventListener("ended", onEnded);
          el.removeEventListener("error", onError);
        };
      }
      return () => {
        el.removeEventListener("timeupdate", syncAudio);
      };
    }

    const timer = window.setInterval(() => {
      setElapsedMs((prev) => {
        const next = prev + Math.round(120 * playbackRate);
        if (next >= totalDurationMs) {
          setPlaying(false);
          return totalDurationMs;
        }
        return next;
      });
    }, 120);
    return () => window.clearInterval(timer);
  }, [
    narration.audio_url,
    playbackRate,
    playing,
    totalDurationMs,
    usingNeuralAudio,
    usingSilentFallback,
  ]);

  // Emit throttled learning ticks (every 15s) while whiteboard narration is playing
  useEffect(() => {
    if (!playing || typeof window === "undefined") return;
    const emitTick = () => {
      const now = Date.now();
      if (now - lastFocusTickAtRef.current < 15_000) return;
      lastFocusTickAtRef.current = now;
      window.dispatchEvent(
        new CustomEvent("dt:learning-tick", {
          detail: {
            surface_kind: "whiteboard",
            active_source: "whiteboard_audio",
          },
        }),
      );
    };
    emitTick();
    const tickTimer = window.setInterval(emitTick, 15_000);
    return () => {
      window.clearInterval(tickTimer);
    };
  }, [playing]);

  const activeCue = useMemo(() => {
    const cues = narration.captions ?? [];
    if (cues.length === 0) return null;
    const hit = cues.find((c) => elapsedMs >= c.start_ms && elapsedMs <= c.end_ms);
    return hit ?? (elapsedMs >= totalDurationMs ? cues[cues.length - 1] : cues[0]);
  }, [elapsedMs, narration.captions, totalDurationMs]);

  useEffect(() => {
    const nextBlock = activeCue?.block_id ?? null;
    if (nextBlock !== lastBlockRef.current) {
      lastBlockRef.current = nextBlock;
      onActiveBlockChange?.(nextBlock);
    }
  }, [activeCue, onActiveBlockChange]);

  const handleTogglePlay = () => {
    if (playing) {
      stopSpeech();
      setPlaying(false);
      return;
    }

    if (elapsedMs >= totalDurationMs) {
      setElapsedMs(0);
    }

    if (narration.audio_url) {
      try {
        const audio = audioRef.current ?? new Audio(narration.audio_url);
        audioRef.current = audio;
        if (audio.src !== narration.audio_url) {
          audio.src = narration.audio_url;
        }
        audio.playbackRate = playbackRateRef.current;
        setUsingNeuralAudio(false);
        setUsingSilentFallback(false);
        setPlaying(true);
        void audio.play().catch(() => {
          setUsingSilentFallback(true);
        });
        return;
      } catch {
        setUsingSilentFallback(true);
      }
    }

    const text = (narration.spoken_narration_zh || "").trim();
    if (!narration.audio_url && hasNaturalTts) {
      const chunks = splitChineseSpeechChunks(text, 120);
      if (chunks.length === 0) {
        setUsingNeuralAudio(false);
        setUsingWebSpeechFallback(false);
        setUsingSilentFallback(true);
        setPlaying(true);
        return;
      }

      const gen = ++playbackGenRef.current;
      ttsAbortRef.current?.abort();
      const ac = new AbortController();
      ttsAbortRef.current = ac;

      const audio = audioRef.current ?? new Audio();
      audioRef.current = audio;

      priorChunksDurationMsRef.current = 0;
      setTtsDegradedToFallback(false);
      setUsingWebSpeechFallback(false);
      setUsingSilentFallback(false);
      setUsingNeuralAudio(true);
      setSynthesizing(true);
      setPlaying(true);

      const cacheNs =
        capabilities?.active_tts_label || capabilities?.active_voice_quality || "tts";
      type ChunkUrlResult =
        | { ok: true; url: string; ttsTier: string | null }
        | { ok: false; aborted: boolean; status: number; detail: string };
      const chunkPromises = new Map<number, Promise<ChunkUrlResult>>();

      const getOrFetchChunk = (idx: number): Promise<ChunkUrlResult> => {
        const existing = chunkPromises.get(idx);
        if (existing) return existing;
        const chunkText = chunks[idx];
        const cacheKey = `${cacheNs}:${chunkText}`;
        const cached = audioCacheRef.current.get(cacheKey);
        if (cached) {
          const hit = Promise.resolve({
            ok: true as const,
            url: cached.url,
            ttsTier: cached.ttsTier,
          });
          chunkPromises.set(idx, hit);
          return hit;
        }
        const promise: Promise<ChunkUrlResult> = fetchTtsAudioChunk(
          chunkText,
          ac.signal,
        ).then((res) => {
          if (!res.ok) {
            return res;
          }
          const cache = audioCacheRef.current;
          const existingAfterAwait = cache.get(cacheKey);
          if (existingAfterAwait) {
            return {
              ok: true as const,
              url: existingAfterAwait.url,
              ttsTier: existingAfterAwait.ttsTier,
            };
          }
          const url = URL.createObjectURL(res.blob);
          if (cache.size >= MAX_TTS_SESSION_CACHE) {
            const oldestKey = cache.keys().next().value;
            if (oldestKey !== undefined) {
              const evicted = cache.get(oldestKey);
              cache.delete(oldestKey);
              if (evicted) {
                if (audioRef.current?.src === evicted.url) {
                  deferredRevokeUrlsRef.current.add(evicted.url);
                } else {
                  try {
                    URL.revokeObjectURL(evicted.url);
                  } catch {
                    /* ignore */
                  }
                }
              }
            }
          }
          cache.set(cacheKey, { url, ttsTier: res.ttsTier });
          return { ok: true as const, url, ttsTier: res.ttsTier };
        });
        chunkPromises.set(idx, promise);
        return promise;
      };

      const failHonest = (detail?: string) => {
        setTtsDegradedToFallback(true);
        setUsingNeuralAudio(false);
        setSynthesizing(false);
        setUsingWebSpeechFallback(hasSpeechSynthesisApi);
        setUsingSilentFallback(!hasSpeechSynthesisApi);
        setPlaying(false);
        notify(
          detail ||
            t("whiteboard.ttsFailed", {
              defaultValue: "Natural voice synthesis failed.",
            }),
          {
            tone: "error",
            action: {
              label: t("voice.openVoiceSettings", {
                defaultValue: "Voice Settings",
              }),
              onClick: () => {
                if (typeof window !== "undefined") {
                  window.location.assign("/settings/voice");
                }
              },
            },
          },
        );
      };

      const playChunk = async (idx: number): Promise<void> => {
        if (gen !== playbackGenRef.current) return;
        const res = await getOrFetchChunk(idx);
        if (gen !== playbackGenRef.current) return;
        setSynthesizing(false);
        if (!res.ok) {
          if (res.aborted) return;
          failHonest(res.detail);
          return;
        }
        if (idx + 1 < chunks.length) {
          void getOrFetchChunk(idx + 1);
        }
        audio.src = res.url;
        if (typeof audio.load === "function") {
          audio.load();
        }
        audio.playbackRate = playbackRateRef.current;
        audio.onended = () => {
          if (gen !== playbackGenRef.current) return;
          const chunkDurMs =
            Number.isFinite(audio.duration) && audio.duration > 0
              ? Math.round(audio.duration * 1000)
              : Math.round(
                  (chunks[idx].length / Math.max(1, text.length)) * totalDurationMs,
                );
          priorChunksDurationMsRef.current += chunkDurMs;
          if (idx + 1 < chunks.length) {
            void playChunk(idx + 1);
            return;
          }
          setPlaying(false);
          setUsingNeuralAudio(false);
          setSynthesizing(false);
          setElapsedMs(totalDurationMs);
        };
        audio.onerror = () => {
          if (gen !== playbackGenRef.current) return;
          failHonest();
        };
        try {
          await audio.play();
        } catch {
          if (gen !== playbackGenRef.current) return;
          failHonest();
          return;
        }
        if (gen !== playbackGenRef.current) {
          try {
            audio.pause();
          } catch {
            /* ignore */
          }
        }
      };

      void playChunk(0);
      return;
    }

    // Attempt Web Speech fallback if available; silent 4.2 chars/s clock always runs in parallel
    if (
      text &&
      typeof window !== "undefined" &&
      "speechSynthesis" in window &&
      typeof SpeechSynthesisUtterance !== "undefined"
    ) {
      try {
        window.speechSynthesis.cancel();
        const chunks = chunkSpeechForBrowser(text, 140);
        if (chunks.length > 0) {
          setUsingWebSpeechFallback(true);
          setUsingSilentFallback(false);
          const lang = getLocale(language);
          let idx = 0;
          const speakNext = () => {
            if (idx >= chunks.length) return;
            const utter = new SpeechSynthesisUtterance(chunks[idx++]);
            utter.lang = lang;
            utter.onend = speakNext;
            window.speechSynthesis.speak(utter);
          };
          speakNext();
        } else {
          setUsingWebSpeechFallback(false);
          setUsingSilentFallback(true);
        }
      } catch {
        setUsingWebSpeechFallback(false);
        setUsingSilentFallback(true);
      }
    } else {
      setUsingWebSpeechFallback(false);
      setUsingSilentFallback(true);
    }
    setPlaying(true);
  };

  startPlayRef.current = () => {
    if (!playing) {
      handleTogglePlay();
    }
  };

  const progressPct = Math.min(
    100,
    Math.max(0, Math.round((elapsedMs / Math.max(1, totalDurationMs)) * 100)),
  );
  const captionText = resolveSubtitleDisplayText(narration, activeCue?.text);
  const captionPlainTitle = formatSvgMathLabel(captionText);

  return (
    <div
      data-testid="wb-subtitle-bar"
      className="wb-subtitle-glass flex min-h-[46px] flex-wrap items-center justify-between gap-2.5 border-t border-[var(--border)] px-3.5 py-1.5"
    >
      <div className="flex min-w-0 flex-1 items-center gap-2.5">
        <button
          type="button"
          data-testid="wb-subtitle-play-btn"
          onClick={handleTogglePlay}
          aria-busy={synthesizing}
          aria-label={
            playing
              ? t("whiteboard.pauseAudio", { defaultValue: "Pause narration" })
              : t("whiteboard.playAudio", { defaultValue: "Play narration" })
          }
          className="inline-flex min-h-[34px] shrink-0 items-center gap-1.5 rounded-full border border-[var(--primary)] bg-[var(--accent)] px-3 text-[12.5px] font-semibold text-[var(--accent-foreground)] transition-colors hover:bg-[var(--primary)] hover:text-[var(--primary-foreground)]"
        >
          {synthesizing ? (
            <Loader2 size={14} className="animate-spin" aria-hidden="true" />
          ) : playing ? (
            <Pause size={14} aria-hidden="true" />
          ) : (
            <Play size={14} aria-hidden="true" />
          )}
          <span>
            {playing
              ? t("whiteboard.pauseAudio", { defaultValue: "Pause narration" })
              : t("whiteboard.playAudio", { defaultValue: "Play narration" })}
          </span>
        </button>

        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p
              data-testid="wb-subtitle-caption"
              title={captionPlainTitle}
              className="min-w-0 flex-1 overflow-x-clip overflow-y-visible text-ellipsis whitespace-nowrap py-1 text-[13px] leading-[26px] text-[var(--foreground)]"
            >
              <InlineMathText text={captionText} inlineDisplayMath />
            </p>
            {hasOpusAudio || showNaturalBadge ? (
              <div className="flex shrink-0 flex-wrap items-center gap-1.5">
                {hasOpusAudio ? (
                  <span
                    data-testid="wb-opus-audio-badge"
                    className="inline-flex items-center gap-1 rounded-full border border-[var(--success)] bg-[var(--success-surface)] px-2 py-0.5 text-[12px] font-medium text-[var(--success)]"
                  >
                    <Volume2 size={11} aria-hidden="true" />
                    <span>
                      {t("whiteboard.opusAudioReadyBadge", {
                        defaultValue: "Offline voice ready",
                      })}
                    </span>
                  </span>
                ) : (
                  <span
                    data-testid="wb-natural-voice-badge"
                    title={capabilities?.active_tts_label || undefined}
                    className="inline-flex items-center gap-1 rounded-full border border-[var(--primary)] bg-[var(--accent)] px-2 py-0.5 text-[12px] font-medium text-[var(--accent-foreground)]"
                  >
                    <Volume2 size={12} aria-hidden="true" />
                    <span>
                      {t("whiteboard.naturalVoiceReadyBadge", {
                        defaultValue: "Natural voice",
                      })}
                    </span>
                  </span>
                )}
                <div
                  role="group"
                  aria-label={t("whiteboard.audioSpeedGroupAria", {
                    defaultValue: "Playback speed",
                  })}
                  className="inline-flex items-center gap-0.5 rounded-full border border-[var(--border)] bg-[var(--background)] p-0.5"
                >
                  {AUDIO_PLAYBACK_RATES.map(({ rate, label }) => {
                    const active = playbackRate === rate;
                    return (
                      <button
                        key={rate}
                        type="button"
                        data-testid={`wb-audio-rate-${rate}`}
                        aria-pressed={active}
                        aria-label={t("whiteboard.audioSpeedAria", {
                          rate: label,
                          defaultValue: "Playback speed {{rate}}x",
                        })}
                        onClick={() => setPlaybackRate(rate)}
                        className={`rounded-full px-2 py-0.5 text-[12px] font-medium tabular-nums transition-colors ${
                          active
                            ? "bg-[var(--primary)] text-[var(--primary-foreground)]"
                            : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                        }`}
                      >
                        {t("whiteboard.audioSpeedChip", {
                          rate: label,
                          defaultValue: "{{rate}}x",
                        })}
                      </button>
                    );
                  })}
                </div>
              </div>
            ) : null}
          </div>
          <div className="mt-1 flex items-center gap-2">
            <div className="h-1 flex-1 overflow-hidden rounded-full bg-[var(--muted)]">
              <div
                className="h-full rounded-full bg-[var(--primary)] transition-[width] duration-150"
                style={{ width: `${progressPct}%` }}
              />
            </div>
            {!hasOpusAudio &&
            (!hasNaturalTts || ttsDegradedToFallback) &&
            usingWebSpeechFallback ? (
              <span
                data-testid="wb-web-speech-fallback-hint"
                className="inline-flex shrink-0 items-center gap-1 text-[12px] text-[var(--muted-foreground)]"
              >
                <Volume2 size={12} aria-hidden="true" />
                {unifiedNavEnabled ? (
                  <Link
                    href="/settings/voice"
                    data-testid="wb-web-speech-settings-link"
                    className="underline decoration-[var(--border)] underline-offset-2 transition-colors hover:text-[var(--foreground)]"
                  >
                    {t("whiteboard.webSpeechCompactAction", {
                      defaultValue: "Voice settings",
                    })}
                  </Link>
                ) : (
                  <>
                    <span>
                      {t("whiteboard.webSpeechFallbackPrefix", {
                        defaultValue: "System basic voice",
                      })}
                    </span>
                    <span aria-hidden="true">·</span>
                    <Link
                      href="/settings/voice"
                      data-testid="wb-web-speech-settings-link"
                      className="underline decoration-[var(--border)] underline-offset-2 transition-colors hover:text-[var(--foreground)]"
                    >
                      {t("whiteboard.webSpeechFallbackAction", {
                        defaultValue: "Enable natural voice in Settings",
                      })}
                    </Link>
                  </>
                )}
              </span>
            ) : !unifiedNavEnabled && !showNaturalBadge && usingSilentFallback ? (
              <span className="inline-flex shrink-0 items-center gap-1 text-[12px] text-[var(--muted-foreground)]">
                <Volume2 size={12} aria-hidden="true" />
                <span>
                  {t("whiteboard.subtitleFallbackHint", {
                    defaultValue: "Silent reading timer · {{rate}} chars/s",
                    rate: SILENT_READING_CHARS_PER_SEC,
                  })}
                </span>
              </span>
            ) : null}
          </div>
        </div>
      </div>

      {unifiedNavEnabled ? (
        <div className="flex shrink-0 items-center gap-2">
          <div className="inline-flex items-center gap-0.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] p-0.5">
            <button
              type="button"
              data-testid="wb-subtitle-prev-frame-btn"
              disabled={!onPrevFrame || (frameIndex ?? 0) <= 0}
              onClick={onPrevFrame}
              aria-label={t("whiteboard.prevFrame", { defaultValue: "Previous frame" })}
              className="inline-flex h-8 items-center gap-1 rounded-[var(--dt-radius-sm)] px-2 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)] disabled:opacity-40"
            >
              <ChevronLeft size={14} aria-hidden="true" />
              <span className="hidden sm:inline">
                {t("whiteboard.prevFrame", { defaultValue: "Previous frame" })}
              </span>
            </button>
            <span
              data-testid="wb-subtitle-frame-counter"
              className="wb-mono-num px-1.5 text-[12.5px] font-semibold text-[var(--foreground)]"
            >
              {t("whiteboard.frameCounter", {
                defaultValue: "{{current}} / {{total}}",
                current: (frameIndex ?? 0) + 1,
                total: totalFrames,
              })}
            </span>
            <button
              type="button"
              data-testid="wb-subtitle-next-frame-btn"
              disabled={!onNextFrame || (frameIndex ?? 0) >= totalFrames - 1}
              onClick={onNextFrame}
              aria-label={t("whiteboard.nextFrame", { defaultValue: "Next frame" })}
              className="inline-flex h-8 items-center gap-1 rounded-[var(--dt-radius-sm)] px-2 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)] disabled:opacity-40"
            >
              <span className="hidden sm:inline">
                {t("whiteboard.nextFrame", { defaultValue: "Next frame" })}
              </span>
              <ChevronRight size={14} aria-hidden="true" />
            </button>
          </div>

          {onEnterPractice ? (
            <button
              type="button"
              data-testid="wb-enter-practice-cta"
              onClick={onEnterPractice}
              className={`inline-flex min-h-[34px] items-center gap-1.5 rounded-[var(--dt-radius-md)] px-3.5 text-[13px] font-semibold transition-colors ${
                isFinalFrame || ctaPrimary
                  ? "bg-[var(--primary)] text-[var(--primary-foreground)] hover:opacity-95"
                  : "border border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)] hover:bg-[var(--primary)] hover:text-[var(--primary-foreground)]"
              }`}
            >
              <span>
                {t("whiteboard.enterPracticeCta", {
                  defaultValue: "Start Zen Practice",
                })}
              </span>
              <ArrowRight size={14} aria-hidden="true" />
            </button>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
export default WhiteboardSubtitleBar;
