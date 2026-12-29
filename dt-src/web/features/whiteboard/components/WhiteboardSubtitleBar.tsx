"use client";

import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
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
  fetchVoiceCapabilities,
  type VoiceCapabilitiesPayload,
} from "@/features/settings/transport/voice-quickwin-api";
import { getLocale } from "@/lib/datetime";
import { notify } from "@/lib/notifications";
import { useDataSaverMode } from "@/shared/storage/data-saver";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { ChapterScrubberBar, type ChapterScrubberCue } from "./ChapterScrubberBar";
import {
  AUDIO_PLAYBACK_RATES,
  CueAudioScheduler,
  buildScheduledCues,
  getEffectivePlaybackRate,
  normalizePaceMode,
  normalizePlaybackRate,
  readPersistedPaceMode,
  readPersistedPlaybackRate,
  splitSpokenSentences,
  writePersistedPaceMode,
  writePersistedPlaybackRate,
  type CachedCueAudio,
  type CueSchedulerSnapshot,
  type PlaybackRateValue,
  type WhiteboardPaceMode,
} from "../lib/cue-audio-scheduler";
import { formatSvgMathLabel } from "../lib/exportSvgAsset";
import type { WhiteboardNarration } from "../transport/whiteboard-api";

export type { PlaybackRateValue, WhiteboardPaceMode };

export interface WhiteboardSubtitleBarProps {
  frameId: string;
  narration: WhiteboardNarration;
  language?: "zh" | "en";
  paceMode?: WhiteboardPaceMode;
  onPaceModeChange?: (mode: WhiteboardPaceMode) => void;
  hidePaceModeControl?: boolean;
  dataSaverMode?: boolean;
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

const VOICE_CAPABILITIES_CACHE_TTL_MS = 5000;
const VOICE_CAPABILITIES_CHANGED_EVENT = "lucern:voice-capabilities-changed";
const MAX_TTS_SESSION_CACHE = 36;
const SILENT_TICK_INTERVAL_MS = 50;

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

function buildNarrationFingerprint(
  frameId: string,
  language: "zh" | "en",
  narration: WhiteboardNarration,
): string {
  return JSON.stringify([
    frameId,
    language,
    narration.audio_url ?? "",
    narration.tts_fallback_mode,
    narration.spoken_narration_zh ?? "",
    narration.subtitle_zh ?? "",
    narration.duration_ms ?? 0,
    (narration.captions ?? []).map((c) => [c.cue_id, c.block_id, c.start_ms, c.end_ms, c.text]),
  ]);
}

export function WhiteboardSubtitleBar({
  frameId,
  narration,
  language = "zh",
  paceMode: controlledPaceMode,
  onPaceModeChange,
  hidePaceModeControl = false,
  dataSaverMode: dataSaverModeProp,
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
  const storeDataSaver = useDataSaverMode();
  const effectiveDataSaver = dataSaverModeProp ?? storeDataSaver;

  const [internalPaceMode, setInternalPaceMode] = useState<WhiteboardPaceMode>(() =>
    readPersistedPaceMode(),
  );
  const activePaceMode = controlledPaceMode
    ? normalizePaceMode(controlledPaceMode)
    : internalPaceMode;
  const paceModeRef = useRef<WhiteboardPaceMode>(activePaceMode);

  const [playbackRate, setPlaybackRate] = useState<PlaybackRateValue>(() =>
    readPersistedPlaybackRate(),
  );
  const playbackRateRef = useRef<PlaybackRateValue>(playbackRate);

  const [playing, setPlaying] = useState(false);
  const [synthesizing, setSynthesizing] = useState(false);
  const [usingNeuralAudio, setUsingNeuralAudio] = useState(false);
  const [ttsDegradedToFallback, setTtsDegradedToFallback] = useState(false);
  const [capabilities, setCapabilities] = useState<VoiceCapabilitiesPayload | null>(() =>
    readFreshCapabilitiesCache(),
  );
  const capabilitiesRef = useRef<VoiceCapabilitiesPayload | null>(capabilities);
  capabilitiesRef.current = capabilities;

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
  const loadedAudioUrlRef = useRef<string | null>(null);
  const audioCacheRef = useRef<Map<string, CachedCueAudio>>(new Map());
  const deferredRevokeUrlsRef = useRef<Set<string>>(new Set());
  const playbackGenRef = useRef(0);
  const pauseProgressIntervalRef = useRef<number | null>(null);
  const inInterCuePauseRef = useRef(false);
  const pendingInterCuePauseRef = useRef<{
    gen: number;
    nextCueIndex: number;
    onDone: () => void;
  } | null>(null);
  const audioCueReadyRef = useRef(false);
  const audioMetaLoadedRef = useRef(false);
  const pendingAudioSeekSecRef = useRef<number | null>(null);
  const webSpeechCueIndexRef = useRef<number | null>(null);
  const dragPausedPlaybackRef = useRef(false);
  const activeAudioCueIndexRef = useRef(0);
  const lastBlockRef = useRef<string | null>(null);
  const lastPauseSignalRef = useRef<number>(pauseSignal ?? 0);
  const lastResumeSignalRef = useRef<number>(resumeSignal ?? 0);
  const startPlayRef = useRef<() => void>(() => {});
  const lastFocusTickAtRef = useRef<number>(0);

  const narrationFingerprint = useMemo(
    () => buildNarrationFingerprint(frameId, language, narration),
    [frameId, language, narration],
  );
  const narrationRef = useRef(narration);
  narrationRef.current = narration;

  const snapshotListenerRef = useRef<(snap: CueSchedulerSnapshot) => void>(() => {});
  const schedulerRef = useRef<CueAudioScheduler | null>(null);
  const createScheduler = useCallback(
    (
      srcNarration: WhiteboardNarration,
      lang: "zh" | "en",
      pace: WhiteboardPaceMode,
      rate: PlaybackRateValue,
      dataSaver: boolean,
      cacheNs: string,
    ) => {
      const allowInterCuePause = !srcNarration.audio_url;
      const cues = buildScheduledCues(srcNarration, pace, { allowInterCuePause });
      const useLegacyTtsEndpoint = (srcNarration.captions?.length ?? 0) === 0;
      return new CueAudioScheduler({
        cues,
        language: lang,
        paceMode: pace,
        playbackRate: rate,
        dataSaverMode: dataSaver,
        allowInterCuePause,
        maxConcurrentPrefetch: 2,
        prefetchAhead: 2,
        useLegacyTtsEndpoint,
        sessionCache: audioCacheRef.current,
        deferredRevokeUrls: deferredRevokeUrlsRef.current,
        getActiveAudioUrl: () => audioRef.current?.src ?? null,
        cacheNamespace: cacheNs,
        maxSessionCache: MAX_TTS_SESSION_CACHE,
        onStateChange: (snap) => snapshotListenerRef.current(snap),
      });
    },
    [],
  );

  const [snapshot, setSnapshot] = useState<CueSchedulerSnapshot>(() => {
    const cacheNs =
      capabilities?.active_tts_label || capabilities?.active_voice_quality || "tts";
    const initialScheduler = createScheduler(
      narration,
      language,
      activePaceMode,
      playbackRate,
      effectiveDataSaver,
      cacheNs,
    );
    schedulerRef.current = initialScheduler;
    return initialScheduler.getSnapshot();
  });
  snapshotListenerRef.current = setSnapshot;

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

  const clearPendingPauseTimer = useCallback(() => {
    if (pauseProgressIntervalRef.current !== null && typeof window !== "undefined") {
      window.clearInterval(pauseProgressIntervalRef.current);
      pauseProgressIntervalRef.current = null;
    }
    inInterCuePauseRef.current = false;
    pendingInterCuePauseRef.current = null;
  }, []);

  const pauseAndDetachAudio = useCallback(() => {
    if (!audioRef.current) return;
    try {
      audioRef.current.pause();
      audioRef.current.onended = null;
      audioRef.current.onerror = null;
      audioRef.current.onloadedmetadata = null;
      audioRef.current.ondurationchange = null;
    } catch {
      /* ignore */
    }
  }, []);

  const scheduleInterCuePause = useCallback(
    (
      gen: number,
      pauseCueIndex: number,
      nextCueIndex: number,
      fromMs: number,
      pauseMs: number,
      onDone: () => void,
    ) => {
      clearPendingPauseTimer();
      const scheduler = schedulerRef.current;
      const initialSnap = scheduler?.getSnapshot();
      const initialPrevEnd = initialSnap?.cues[pauseCueIndex]?.actualEndMs ?? fromMs;
      const initialOffsetIntoPause = Math.max(0, fromMs - initialPrevEnd);
      const totalLogicalPauseMs = Math.max(1, pauseMs);
      if (typeof window !== "undefined") {
        inInterCuePauseRef.current = true;
        pendingInterCuePauseRef.current = { gen, nextCueIndex, onDone };
        let consumedLogicalMs = 0;
        let lastTickAt = Date.now();
        pauseProgressIntervalRef.current = window.setInterval(() => {
          if (gen !== playbackGenRef.current) {
            clearPendingPauseTimer();
            return;
          }
          const latestSnap = scheduler?.getSnapshot();
          const livePrevCue = latestSnap?.cues[pauseCueIndex];
          const liveNextCue = latestSnap?.cues[nextCueIndex];
          if (!livePrevCue || !liveNextCue) {
            clearPendingPauseTimer();
            return;
          }
          const liveNextStart = liveNextCue.actualStartMs;
          const liveFrom = Math.min(liveNextStart, livePrevCue.actualEndMs + initialOffsetIntoPause);
          if (livePrevCue.pauseAfterMs <= 0 || liveNextStart <= liveFrom) {
            clearPendingPauseTimer();
            scheduler?.setElapsedMs(liveNextStart);
            onDone();
            return;
          }
          const now = Date.now();
          const wallDeltaMs = Math.max(1, now - lastTickAt);
          lastTickAt = now;
          const effRate = Math.max(
            0.5,
            getEffectivePlaybackRate(playbackRateRef.current, paceModeRef.current),
          );
          consumedLogicalMs += wallDeltaMs * effRate;
          if (consumedLogicalMs >= totalLogicalPauseMs) {
            clearPendingPauseTimer();
            scheduler?.setElapsedMs(liveNextStart);
            onDone();
            return;
          }
          const ratio = Math.min(1, consumedLogicalMs / totalLogicalPauseMs);
          const capMs = Math.max(liveFrom, liveNextStart - 1);
          const interpMs = Math.min(
            capMs,
            Math.round(liveFrom + (liveNextStart - liveFrom) * ratio),
          );
          scheduler?.setElapsedMs(interpMs);
        }, 25);
      }
    },
    [clearPendingPauseTimer],
  );

  const stopSpeech = useCallback(() => {
    playbackGenRef.current += 1;
    clearPendingPauseTimer();
    audioCueReadyRef.current = false;
    audioMetaLoadedRef.current = false;
    pendingAudioSeekSecRef.current = null;
    webSpeechCueIndexRef.current = null;
    dragPausedPlaybackRef.current = false;
    schedulerRef.current?.pause();
    pauseAndDetachAudio();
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
  }, [clearPendingPauseTimer, pauseAndDetachAudio]);

  // Query active voice capabilities & subscribe to live updates from Settings
  useEffect(() => {
    let active = true;
    let latest = 0;
    const refresh = (force: boolean) => {
      const request = ++latest;
      void getCachedVoiceCapabilities(force).then((next) => {
        if (!active || request !== latest) return;
        if (next !== capabilitiesRef.current) {
          setCapabilities(next);
        }
        if (force) setTtsDegradedToFallback(false);
      });
    };
    refresh(false);
    const onCapabilitiesChanged = () => refresh(true);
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

  // Play can run as soon as the voice badge commits. Select its cache before that first click.
  useLayoutEffect(() => {
    const cacheNs =
      capabilities?.active_tts_label || capabilities?.active_voice_quality || "tts";
    schedulerRef.current?.setCacheNamespace(cacheNs);
  }, [capabilities]);

  useEffect(() => {
    schedulerRef.current?.setDataSaverMode(effectiveDataSaver);
  }, [effectiveDataSaver]);

  useEffect(() => {
    paceModeRef.current = activePaceMode;
    const scheduler = schedulerRef.current;
    const snap = scheduler?.setPaceMode(activePaceMode);
    if (audioRef.current) {
      audioRef.current.playbackRate = getEffectivePlaybackRate(
        playbackRateRef.current,
        activePaceMode,
      );
    }
    const pendingPause = pendingInterCuePauseRef.current;
    if (
      inInterCuePauseRef.current &&
      pendingPause &&
      pendingPause.gen === playbackGenRef.current &&
      snap
    ) {
      const prevCue = snap.cues[pendingPause.nextCueIndex - 1];
      const nextCue = snap.cues[pendingPause.nextCueIndex];
      if (!prevCue || prevCue.pauseAfterMs <= 0) {
        clearPendingPauseTimer();
        if (nextCue) {
          scheduler?.setElapsedMs(nextCue.actualStartMs);
          pendingPause.onDone();
        }
      }
    }
  }, [activePaceMode, clearPendingPauseTimer]);

  useEffect(() => {
    playbackRateRef.current = playbackRate;
    schedulerRef.current?.setPlaybackRate(playbackRate);
    if (audioRef.current) {
      audioRef.current.playbackRate = getEffectivePlaybackRate(
        playbackRate,
        paceModeRef.current,
      );
    }
  }, [playbackRate]);

  // Reset clock & rebuild scheduler cleanly ONLY on actual frame/narration content transition
  const prevFingerprintRef = useRef<string>(narrationFingerprint);
  useEffect(() => {
    if (prevFingerprintRef.current === narrationFingerprint && schedulerRef.current) {
      return;
    }
    prevFingerprintRef.current = narrationFingerprint;
    stopSpeech();
    schedulerRef.current?.dispose();
    const curNarration = narrationRef.current;
    const cacheNs =
      capabilities?.active_tts_label || capabilities?.active_voice_quality || "tts";
    const nextScheduler = createScheduler(
      curNarration,
      language,
      paceModeRef.current,
      playbackRateRef.current,
      effectiveDataSaver,
      cacheNs,
    );
    schedulerRef.current = nextScheduler;
    activeAudioCueIndexRef.current = 0;
    setSnapshot(nextScheduler.getSnapshot());
    setPlaying(false);
    setTtsDegradedToFallback(false);
    const webSpeechReady =
      !curNarration.audio_url &&
      (curNarration.tts_fallback_mode === "web_speech" ||
        (typeof window !== "undefined" && "speechSynthesis" in window));
    setUsingWebSpeechFallback(webSpeechReady);
    setUsingSilentFallback(!curNarration.audio_url && !webSpeechReady);
    lastBlockRef.current = null;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [narrationFingerprint]);

  // External pause (e.g. tutor Q&A interrupt) — preserves elapsedMs & currentCueIndex (Iron Law #5)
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
      if (pauseProgressIntervalRef.current !== null && typeof window !== "undefined") {
        window.clearInterval(pauseProgressIntervalRef.current);
        pauseProgressIntervalRef.current = null;
      }
      inInterCuePauseRef.current = false;
      pendingInterCuePauseRef.current = null;
      audioCueReadyRef.current = false;
      audioMetaLoadedRef.current = false;
      pendingAudioSeekSecRef.current = null;
      webSpeechCueIndexRef.current = null;
      schedulerRef.current?.dispose();
      if (audioRef.current) {
        try {
          audioRef.current.pause();
          audioRef.current.onended = null;
          audioRef.current.onerror = null;
          audioRef.current.onloadedmetadata = null;
          audioRef.current.ondurationchange = null;
          audioRef.current.src = "";
          loadedAudioUrlRef.current = null;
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

  // High-precision audio clock sync (< 16 ms frame lock) & silent/Web Speech cue timer
  useEffect(() => {
    if (!playing) return;
    const scheduler = schedulerRef.current;
    if (!scheduler) return;

    if ((narration.audio_url || usingNeuralAudio) && !usingSilentFallback && audioRef.current) {
      const el = audioRef.current;
      el.playbackRate = getEffectivePlaybackRate(playbackRateRef.current, paceModeRef.current);
      let lastSyncedMs = Number.isFinite(el.currentTime)
        ? Math.max(0, Math.round(el.currentTime * 1000))
        : 0;
      let lastSyncedCueIdx = activeAudioCueIndexRef.current;

      const syncAudio = (allowDurationProbe = true) => {
        if (usingNeuralAudio && (!audioCueReadyRef.current || inInterCuePauseRef.current)) {
          return;
        }
        if (!Number.isFinite(el.currentTime)) return;
        const localMs = Math.max(0, Math.round(el.currentTime * 1000));
        // Ignore bogus 0ms reads while waiting for loadedmetadata to apply a non-zero seek offset.
        if (
          pendingAudioSeekSecRef.current !== null &&
          pendingAudioSeekSecRef.current > 0.05 &&
          !audioMetaLoadedRef.current &&
          localMs === 0
        ) {
          return;
        }
        const hasMetadata =
          typeof el.readyState !== "number" || el.readyState >= 1;
        const canReadDuration =
          allowDurationProbe &&
          hasMetadata &&
          Number.isFinite(el.duration) &&
          el.duration > 0;
        const durMs = canReadDuration ? Math.round(el.duration * 1000) : undefined;
        if (usingNeuralAudio) {
          scheduler.syncAudioTime(activeAudioCueIndexRef.current, localMs, durMs);
          lastSyncedCueIdx = activeAudioCueIndexRef.current;
        } else {
          if (durMs && scheduler.getSnapshot().cues.length === 1) {
            const firstCue = scheduler.getSnapshot().cues[0];
            if (firstCue && (!firstCue.measured || Math.abs(durMs - firstCue.actualDurationMs) >= 5)) {
              scheduler.reportMeasuredDuration(firstCue.cueId, durMs, "audio_element");
            }
          }
          scheduler.setElapsedMs(localMs);
        }
        lastSyncedMs = localMs;
      };

      const onTimeUpdate = () => syncAudio(!usingNeuralAudio || audioMetaLoadedRef.current);
      const onLoadedMetadata = () => {
        if (usingNeuralAudio) return;
        if (
          pendingAudioSeekSecRef.current !== null &&
          pendingAudioSeekSecRef.current > 0 &&
          Number.isFinite(el.duration) &&
          el.duration > 0
        ) {
          const seekSec = pendingAudioSeekSecRef.current;
          pendingAudioSeekSecRef.current = null;
          try {
            el.currentTime = Math.min(el.duration, seekSec);
          } catch {
            /* ignore */
          }
        }
        audioMetaLoadedRef.current = true;
        syncAudio(true);
      };
      const onDurationChange = () => syncAudio(!usingNeuralAudio || audioMetaLoadedRef.current);

      el.addEventListener("timeupdate", onTimeUpdate);
      el.addEventListener("loadedmetadata", onLoadedMetadata);
      el.addEventListener("durationchange", onDurationChange);

      let rafId = 0;
      const tickRaf = () => {
        const canPoll =
          el.paused !== true &&
          (!usingNeuralAudio || (audioCueReadyRef.current && !inInterCuePauseRef.current));
        if (canPoll && Number.isFinite(el.currentTime)) {
          const nextMs = Math.max(0, Math.round(el.currentTime * 1000));
          if (usingNeuralAudio && activeAudioCueIndexRef.current !== lastSyncedCueIdx) {
            lastSyncedCueIdx = activeAudioCueIndexRef.current;
            lastSyncedMs = nextMs;
          } else if (Math.abs(nextMs - lastSyncedMs) >= 8) {
            syncAudio(!usingNeuralAudio || audioMetaLoadedRef.current);
          }
        }
        if (typeof window !== "undefined" && typeof window.requestAnimationFrame === "function") {
          rafId = window.requestAnimationFrame(tickRaf);
        }
      };
      if (typeof window !== "undefined" && typeof window.requestAnimationFrame === "function") {
        rafId = window.requestAnimationFrame(tickRaf);
      }

      if (narration.audio_url) {
        const onEnded = () => {
          const snap = scheduler.getSnapshot();
          scheduler.setElapsedMs(snap.totalDurationMs);
          scheduler.setPlaying(false);
          setPlaying(false);
        };
        const onError = () => {
          setUsingSilentFallback(true);
        };
        el.addEventListener("ended", onEnded);
        el.addEventListener("error", onError);
        return () => {
          if (rafId && typeof window !== "undefined" && typeof window.cancelAnimationFrame === "function") {
            window.cancelAnimationFrame(rafId);
          }
          el.removeEventListener("timeupdate", onTimeUpdate);
          el.removeEventListener("loadedmetadata", onLoadedMetadata);
          el.removeEventListener("durationchange", onDurationChange);
          el.removeEventListener("ended", onEnded);
          el.removeEventListener("error", onError);
        };
      }

      return () => {
        if (rafId && typeof window !== "undefined" && typeof window.cancelAnimationFrame === "function") {
          window.cancelAnimationFrame(rafId);
        }
        el.removeEventListener("timeupdate", onTimeUpdate);
        el.removeEventListener("loadedmetadata", onLoadedMetadata);
        el.removeEventListener("durationchange", onDurationChange);
      };
    }

    const timer = window.setInterval(() => {
      if (inInterCuePauseRef.current || dragPausedPlaybackRef.current) {
        return;
      }
      const snap = scheduler.getSnapshot();
      const effRate = getEffectivePlaybackRate(playbackRateRef.current, paceModeRef.current);
      const stepMs = Math.round(SILENT_TICK_INTERVAL_MS * effRate);
      if (usingWebSpeechFallback && !usingSilentFallback) {
        // Never let the visual ticker outrun or terminate active Web Speech cues.
        const spokenIdx = webSpeechCueIndexRef.current ?? snap.currentCueIndex;
        const spokenCue = snap.cues[spokenIdx];
        if (!spokenCue) return;
        const capMs = Math.max(spokenCue.actualStartMs, spokenCue.actualEndMs - 1);
        const nextMs = Math.min(capMs, snap.elapsedMs + stepMs);
        if (nextMs > snap.elapsedMs) {
          scheduler.setElapsedMs(nextMs);
        }
        return;
      }
      const nextMs = snap.elapsedMs + stepMs;
      if (nextMs >= snap.totalDurationMs) {
        scheduler.setElapsedMs(snap.totalDurationMs);
        scheduler.setPlaying(false);
        setPlaying(false);
        return;
      }
      scheduler.setElapsedMs(nextMs);
    }, SILENT_TICK_INTERVAL_MS);
    return () => window.clearInterval(timer);
  }, [
    narration.audio_url,
    playbackRate,
    activePaceMode,
    playing,
    usingNeuralAudio,
    usingSilentFallback,
    usingWebSpeechFallback,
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

  const activeCue = snapshot.activeCue;
  useEffect(() => {
    const nextBlock = activeCue?.blockId ? activeCue.blockId : null;
    if (nextBlock !== lastBlockRef.current) {
      lastBlockRef.current = nextBlock;
      onActiveBlockChange?.(nextBlock);
    }
  }, [activeCue, onActiveBlockChange]);

  // Fallback playback (Web Speech cue-by-cue or silent cue timer) — synchronous start for tests
  const startFallbackFromCue = useCallback(
    (startIndex: number, offsetInCueMs = 0) => {
      const scheduler = schedulerRef.current;
      if (!scheduler) return;
      const snap = scheduler.getSnapshot();
      const cues = snap.cues;
      const safeIdx = Math.max(0, Math.min(cues.length - 1, startIndex));
      const targetCue = cues[safeIdx];
      if (!targetCue) return;

      const gen = ++playbackGenRef.current;
      clearPendingPauseTimer();
      audioCueReadyRef.current = false;
      audioMetaLoadedRef.current = false;
      pendingAudioSeekSecRef.current = null;
      webSpeechCueIndexRef.current = safeIdx;
      dragPausedPlaybackRef.current = false;
      scheduler.pause();
      pauseAndDetachAudio();
      scheduler.setElapsedMs(targetCue.actualStartMs + Math.max(0, offsetInCueMs));
      scheduler.setPlaying(true);

      const hasTextToSpeak = cues.some((c) => Boolean(c.spokenText.trim()));
      if (
        hasTextToSpeak &&
        typeof window !== "undefined" &&
        "speechSynthesis" in window &&
        typeof SpeechSynthesisUtterance !== "undefined"
      ) {
        try {
          window.speechSynthesis.cancel();
          setUsingWebSpeechFallback(true);
          setUsingSilentFallback(false);
          const lang = getLocale(language);

          const speakCueAt = (idx: number) => {
            if (gen !== playbackGenRef.current) return;
            const latestSnap = scheduler.getSnapshot();
            const cue = latestSnap.cues[idx];
            if (!cue) {
              webSpeechCueIndexRef.current = null;
              scheduler.setElapsedMs(latestSnap.totalDurationMs);
              scheduler.setPlaying(false);
              setPlaying(false);
              return;
            }
            webSpeechCueIndexRef.current = idx;
            const spoken = cue.spokenText.trim();
            const segments =
              spoken.length > 240 ? splitSpokenSentences(spoken) : spoken ? [spoken] : [];
            if (segments.length === 0) {
              if (idx + 1 < latestSnap.cues.length) {
                scheduler.setElapsedMs(latestSnap.cues[idx + 1].actualStartMs);
                speakCueAt(idx + 1);
              } else {
                webSpeechCueIndexRef.current = null;
                scheduler.setElapsedMs(latestSnap.totalDurationMs);
                scheduler.setPlaying(false);
                setPlaying(false);
              }
              return;
            }

            let segIdx = 0;
            const speakSegment = () => {
              if (gen !== playbackGenRef.current) return;
              if (segIdx >= segments.length) {
                const postSnap = scheduler.getSnapshot();
                const doneCue = postSnap.cues[idx];
                if (idx + 1 < postSnap.cues.length) {
                  const nextCue = postSnap.cues[idx + 1];
                  const pauseMs = doneCue?.pauseAfterMs ?? 0;
                  if (pauseMs > 0) {
                    const fromMs = doneCue?.actualEndMs ?? postSnap.elapsedMs;
                    scheduler.setElapsedMs(fromMs);
                    scheduleInterCuePause(gen, idx, idx + 1, fromMs, pauseMs, () => {
                      speakCueAt(idx + 1);
                    });
                    return;
                  }
                  scheduler.setElapsedMs(nextCue.actualStartMs);
                  speakCueAt(idx + 1);
                  return;
                }
                webSpeechCueIndexRef.current = null;
                scheduler.setElapsedMs(postSnap.totalDurationMs);
                scheduler.setPlaying(false);
                setPlaying(false);
                return;
              }
              const utter = new SpeechSynthesisUtterance(segments[segIdx]);
              segIdx += 1;
              utter.lang = lang;
              utter.rate = getEffectivePlaybackRate(
                playbackRateRef.current,
                paceModeRef.current,
              );
              utter.onend = speakSegment;
              utter.onerror = () => {
                if (gen !== playbackGenRef.current) return;
                // Preserve exact cue progress and degrade to silent cue-synced timer.
                webSpeechCueIndexRef.current = null;
                setUsingWebSpeechFallback(false);
                setUsingSilentFallback(true);
              };
              window.speechSynthesis.speak(utter);
            };
            speakSegment();
          };

          speakCueAt(safeIdx);
          setPlaying(true);
          return;
        } catch {
          webSpeechCueIndexRef.current = null;
          setUsingWebSpeechFallback(false);
          setUsingSilentFallback(true);
        }
      } else {
        webSpeechCueIndexRef.current = null;
        setUsingWebSpeechFallback(false);
        setUsingSilentFallback(true);
      }
      setPlaying(true);
    },
    [clearPendingPauseTimer, language, pauseAndDetachAudio, scheduleInterCuePause],
  );

  // Cue-level neural TTS pipeline powered by CueAudioScheduler
  const startNeuralFromCue = useCallback(
    (startIndex: number, offsetInCueMs = 0) => {
      const scheduler = schedulerRef.current;
      if (!scheduler) return;
      const snap = scheduler.getSnapshot();
      const cues = snap.cues;
      const safeIdx = Math.max(0, Math.min(cues.length - 1, startIndex));

      const gen = ++playbackGenRef.current;
      clearPendingPauseTimer();
      audioCueReadyRef.current = false;
      audioMetaLoadedRef.current = false;
      pendingAudioSeekSecRef.current = null;
      webSpeechCueIndexRef.current = null;
      dragPausedPlaybackRef.current = false;
      pauseAndDetachAudio();
      if (typeof window !== "undefined" && "speechSynthesis" in window) {
        try {
          window.speechSynthesis.cancel();
        } catch {
          /* ignore */
        }
      }

      const hasRemainingSpokenText = cues
        .slice(safeIdx)
        .some((c) => Boolean(c.spokenText.trim()));
      if (!cues[safeIdx] || !hasRemainingSpokenText) {
        scheduler.pause();
        setUsingNeuralAudio(false);
        setUsingWebSpeechFallback(false);
        setUsingSilentFallback(true);
        setSynthesizing(false);
        setPlaying(true);
        scheduler.setPlaying(true);
        return;
      }

      const audio = audioRef.current ?? new Audio();
      audioRef.current = audio;

      setTtsDegradedToFallback(false);
      setUsingWebSpeechFallback(false);
      setUsingSilentFallback(false);
      setUsingNeuralAudio(true);
      setSynthesizing(true);
      setPlaying(true);

      const failHonest = (detail?: string) => {
        audioCueReadyRef.current = false;
        audioMetaLoadedRef.current = false;
        pendingAudioSeekSecRef.current = null;
        pauseAndDetachAudio();
        scheduler.pause();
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

      const degradeGracefully = (cueIdx: number, cueOffsetMs: number, detail?: string) => {
        audioCueReadyRef.current = false;
        audioMetaLoadedRef.current = false;
        pendingAudioSeekSecRef.current = null;
        pauseAndDetachAudio();
        scheduler.pause();
        setTtsDegradedToFallback(true);
        setUsingNeuralAudio(false);
        setSynthesizing(false);
        notify(
          detail ||
            t("whiteboard.ttsDegradedFallback", {
              defaultValue:
                "Voice service is busy; switched to backup narration without losing progress.",
            }),
          { tone: "info" },
        );
        startFallbackFromCue(cueIdx, cueOffsetMs);
      };

      const playCueAt = async (idx: number, cueOffsetMs: number, isFirstInRun: boolean) => {
        if (gen !== playbackGenRef.current) return;
        audioCueReadyRef.current = false;
        audioMetaLoadedRef.current = false;
        pendingAudioSeekSecRef.current = null;
        inInterCuePauseRef.current = false;
        pauseAndDetachAudio();
        const preSnap = scheduler.getSnapshot();
        const targetCue = preSnap.cues[idx];
        if (!targetCue) {
          scheduler.setElapsedMs(preSnap.totalDurationMs);
          scheduler.setPlaying(false);
          setPlaying(false);
          setUsingNeuralAudio(false);
          setSynthesizing(false);
          return;
        }
        if (!targetCue.spokenText.trim()) {
          if (idx + 1 < preSnap.cues.length) {
            scheduler.setElapsedMs(preSnap.cues[idx + 1].actualStartMs);
            void playCueAt(idx + 1, 0, isFirstInRun);
            return;
          }
          scheduler.setElapsedMs(preSnap.totalDurationMs);
          scheduler.setPlaying(false);
          setPlaying(false);
          setUsingNeuralAudio(false);
          setSynthesizing(false);
          return;
        }
        if (!isFirstInRun && targetCue.status !== "ready") {
          setSynthesizing(true);
        }
        const outcome = isFirstInRun
          ? await scheduler.startCuePipeline(idx)
          : await scheduler.loadCue(idx, { priority: true });
        if (gen !== playbackGenRef.current) return;
        setSynthesizing(false);

        if (!outcome.ok) {
          if (outcome.aborted) return;
          if (outcome.retryableFallback) {
            degradeGracefully(idx, cueOffsetMs, outcome.detail);
            return;
          }
          failHonest(outcome.detail);
          return;
        }

        if (!isFirstInRun) {
          void scheduler.schedulePrefetchAfter(idx);
        }

        activeAudioCueIndexRef.current = idx;
        pendingAudioSeekSecRef.current = cueOffsetMs > 0 ? cueOffsetMs / 1000 : null;

        const reportAudioMeta = () => {
          if (gen !== playbackGenRef.current || activeAudioCueIndexRef.current !== idx) return;
          if (Number.isFinite(audio.duration) && audio.duration > 0) {
            scheduler.reportMeasuredDuration(
              outcome.cue.cueId,
              Math.round(audio.duration * 1000),
              "audio_element",
            );
          }
        };

        // Attach cue handlers BEFORE assigning src / calling load() so synchronous or rapid
        // loadedmetadata / error events are never missed or routed to a prior cue's handlers.
        loadedAudioUrlRef.current = null;
        audio.onloadedmetadata = () => {
          if (gen !== playbackGenRef.current || activeAudioCueIndexRef.current !== idx) return;
          audioCueReadyRef.current = true;
          audioMetaLoadedRef.current = true;
          const seekSec = pendingAudioSeekSecRef.current;
          pendingAudioSeekSecRef.current = null;
          if (
            seekSec !== null &&
            seekSec > 0 &&
            Number.isFinite(audio.duration) &&
            audio.duration > 0
          ) {
            try {
              audio.currentTime = Math.min(audio.duration, seekSec);
            } catch {
              /* ignore */
            }
          }
          reportAudioMeta();
          const localMs = Number.isFinite(audio.currentTime)
            ? Math.max(0, Math.round(audio.currentTime * 1000))
            : cueOffsetMs;
          scheduler.syncAudioTime(
            idx,
            localMs,
            Number.isFinite(audio.duration) && audio.duration > 0
              ? Math.round(audio.duration * 1000)
              : undefined,
          );
        };
        audio.ondurationchange = () => {
          if (!audioMetaLoadedRef.current) return;
          reportAudioMeta();
        };

        audio.onended = () => {
          if (gen !== playbackGenRef.current) return;
          audioCueReadyRef.current = false;
          pendingAudioSeekSecRef.current = null;
          if (audioMetaLoadedRef.current && Number.isFinite(audio.duration) && audio.duration > 0) {
            scheduler.reportMeasuredDuration(
              outcome.cue.cueId,
              Math.round(audio.duration * 1000),
              "audio_element",
            );
          }
          const latestSnap = scheduler.getSnapshot();
          const finishedCue = latestSnap.cues[idx];
          if (finishedCue) {
            scheduler.syncAudioTime(idx, finishedCue.actualDurationMs);
          }
          if (idx + 1 < latestSnap.cues.length) {
            const pauseMs = finishedCue?.pauseAfterMs ?? 0;
            if (pauseMs > 0 && finishedCue) {
              pauseAndDetachAudio();
              scheduleInterCuePause(
                gen,
                idx,
                idx + 1,
                finishedCue.actualEndMs,
                pauseMs,
                () => {
                  void playCueAt(idx + 1, 0, false);
                },
              );
              return;
            }
            void playCueAt(idx + 1, 0, false);
            return;
          }
          pauseAndDetachAudio();
          scheduler.setElapsedMs(latestSnap.totalDurationMs);
          scheduler.setPlaying(false);
          setPlaying(false);
          setUsingNeuralAudio(false);
          setSynthesizing(false);
        };

        audio.onerror = () => {
          if (gen !== playbackGenRef.current || activeAudioCueIndexRef.current !== idx) return;
          failHonest();
        };

        audio.src = outcome.url;
        if (typeof audio.load === "function") {
          audio.load();
        }
        audio.playbackRate = getEffectivePlaybackRate(
          playbackRateRef.current,
          paceModeRef.current,
        );
        // Always reset currentTime (including 0) so the previous cue's end offset never leaks.
        try {
          audio.currentTime = cueOffsetMs > 0 ? cueOffsetMs / 1000 : 0;
        } catch {
          /* ignore before metadata */
        }

        scheduler.syncAudioTime(idx, cueOffsetMs);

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
          return;
        }
        audioCueReadyRef.current = true;
      };

      void playCueAt(safeIdx, offsetInCueMs, true);
    },
    [
      clearPendingPauseTimer,
      hasSpeechSynthesisApi,
      pauseAndDetachAudio,
      scheduleInterCuePause,
      startFallbackFromCue,
      t,
    ],
  );

  const handleTogglePlay = () => {
    const scheduler = schedulerRef.current;
    if (!scheduler) return;

    if (playing) {
      stopSpeech();
      setPlaying(false);
      return;
    }

    let snap = scheduler.getSnapshot();
    if (snap.elapsedMs >= snap.totalDurationMs && snap.totalDurationMs > 0) {
      scheduler.seekToMs(0);
      snap = scheduler.getSnapshot();
    }

    let startCueIdx = Math.max(0, snap.currentCueIndex);
    let startCue = snap.cues[startCueIdx];
    let cueOffsetMs = startCue
      ? Math.max(0, Math.min(startCue.actualDurationMs, snap.elapsedMs - startCue.actualStartMs))
      : 0;
    if (
      !narration.audio_url &&
      startCue &&
      startCueIdx + 1 < snap.cues.length &&
      cueOffsetMs >= Math.max(1, startCue.actualDurationMs - 20)
    ) {
      startCueIdx += 1;
      startCue = snap.cues[startCueIdx];
      cueOffsetMs = 0;
      scheduler.setElapsedMs(startCue.actualStartMs);
    }

    if (narration.audio_url) {
      try {
        const audio = audioRef.current ?? new Audio(narration.audio_url);
        audioRef.current = audio;
        const resumeMs = scheduler.getSnapshot().elapsedMs;
        const needsSrcAssign = loadedAudioUrlRef.current !== narration.audio_url;
        if (needsSrcAssign) {
          audioMetaLoadedRef.current = false;
        } else if (audio.readyState >= 1) {
          audioMetaLoadedRef.current = true;
        }
        pendingAudioSeekSecRef.current = resumeMs > 0 ? resumeMs / 1000 : null;
        if (resumeMs > 0 && needsSrcAssign) {
          audio.onloadedmetadata = () => {
            audioMetaLoadedRef.current = true;
            const seekSec = pendingAudioSeekSecRef.current;
            pendingAudioSeekSecRef.current = null;
            if (
              seekSec !== null &&
              seekSec > 0 &&
              Number.isFinite(audio.duration) &&
              audio.duration > 0
            ) {
              try {
                audio.currentTime = Math.min(audio.duration, seekSec);
              } catch {
                /* ignore */
              }
            }
          };
        } else {
          audio.onloadedmetadata = null;
        }
        if (needsSrcAssign) {
          audio.src = narration.audio_url;
          loadedAudioUrlRef.current = narration.audio_url;
        }
        audio.playbackRate = getEffectivePlaybackRate(
          playbackRateRef.current,
          paceModeRef.current,
        );
        if (resumeMs > 0) {
          try {
            audio.currentTime = resumeMs / 1000;
          } catch {
            /* ignore */
          }
        }
        setUsingNeuralAudio(false);
        setUsingSilentFallback(false);
        setPlaying(true);
        scheduler.setPlaying(true);
        void audio.play().catch(() => {
          setUsingSilentFallback(true);
        });
        return;
      } catch {
        setUsingSilentFallback(true);
      }
    }

    if (!narration.audio_url && hasNaturalTts && !ttsDegradedToFallback) {
      startNeuralFromCue(startCueIdx, cueOffsetMs);
      return;
    }

    startFallbackFromCue(startCueIdx, cueOffsetMs);
  };

  startPlayRef.current = () => {
    if (!playing) {
      handleTogglePlay();
    }
  };

  const commitSeekPlayback = useCallback(
    (target: ReturnType<CueAudioScheduler["seekToMs"]>) => {
      const scheduler = schedulerRef.current;
      if (!scheduler) return;
      const wasDragPaused = dragPausedPlaybackRef.current;
      dragPausedPlaybackRef.current = false;

      if (!playing) return;

      const snap = scheduler.getSnapshot();
      if (snap.totalDurationMs > 0 && target.elapsedMs >= snap.totalDurationMs) {
        stopSpeech();
        scheduler.setElapsedMs(snap.totalDurationMs);
        setPlaying(false);
        return;
      }

      if (narration.audio_url) {
        if (audioRef.current) {
          try {
            audioRef.current.currentTime = target.elapsedMs / 1000;
          } catch {
            /* ignore */
          }
        }
        return;
      }

      const useNeural = usingNeuralAudio || (hasNaturalTts && !ttsDegradedToFallback);

      if (target.inPauseGap && target.cueIndex + 1 < snap.cues.length) {
        const nextIdx = target.cueIndex + 1;
        const nextCue = snap.cues[nextIdx];
        if (target.remainingPauseMs <= 40) {
          scheduler.setElapsedMs(nextCue.actualStartMs);
          if (useNeural) {
            startNeuralFromCue(nextIdx, 0);
          } else {
            startFallbackFromCue(nextIdx, 0);
          }
          return;
        }
        const gen = ++playbackGenRef.current;
        clearPendingPauseTimer();
        audioCueReadyRef.current = false;
        audioMetaLoadedRef.current = false;
        pendingAudioSeekSecRef.current = null;
        scheduler.pause();
        scheduler.setPlaying(true);
        setSynthesizing(false);
        pauseAndDetachAudio();
        if (typeof window !== "undefined" && "speechSynthesis" in window) {
          try {
            window.speechSynthesis.cancel();
          } catch {
            /* ignore */
          }
        }
        scheduleInterCuePause(
          gen,
          target.cueIndex,
          nextIdx,
          target.elapsedMs,
          target.remainingPauseMs,
          () => {
            if (useNeural) {
              startNeuralFromCue(nextIdx, 0);
            } else {
              startFallbackFromCue(nextIdx, 0);
            }
          },
        );
        return;
      }

      if (
        !wasDragPaused &&
        usingNeuralAudio &&
        target.cueIndex === activeAudioCueIndexRef.current &&
        audioCueReadyRef.current &&
        !inInterCuePauseRef.current &&
        audioRef.current
      ) {
        try {
          audioRef.current.currentTime = target.offsetInCueMs / 1000;
        } catch {
          /* ignore */
        }
        scheduler.syncAudioTime(target.cueIndex, target.offsetInCueMs);
        return;
      }

      if (useNeural) {
        startNeuralFromCue(target.cueIndex, target.offsetInCueMs);
        return;
      }

      startFallbackFromCue(target.cueIndex, target.offsetInCueMs);
    },
    [
      clearPendingPauseTimer,
      hasNaturalTts,
      narration.audio_url,
      pauseAndDetachAudio,
      playing,
      scheduleInterCuePause,
      startFallbackFromCue,
      startNeuralFromCue,
      stopSpeech,
      ttsDegradedToFallback,
      usingNeuralAudio,
    ],
  );

  const handleSeekMs = useCallback(
    (targetMs: number, options?: { dragging?: boolean }) => {
      const scheduler = schedulerRef.current;
      if (!scheduler) return;
      const target = scheduler.seekToMs(targetMs);

      if (narration.audio_url && audioRef.current) {
        try {
          audioRef.current.currentTime = target.elapsedMs / 1000;
        } catch {
          /* ignore */
        }
      }

      if (!playing) return;

      if (options?.dragging) {
        if (narration.audio_url) return;
        // Pause uniformly during scrubber drag so live audio/rAF never fights the thumb,
        // onended never triggers mid-drag, and in-flight prefetches never jump totalDurationMs.
        if (!dragPausedPlaybackRef.current) {
          dragPausedPlaybackRef.current = true;
          playbackGenRef.current += 1;
          clearPendingPauseTimer();
          audioCueReadyRef.current = false;
          audioMetaLoadedRef.current = false;
          pendingAudioSeekSecRef.current = null;
          webSpeechCueIndexRef.current = null;
          scheduler.pause();
          setSynthesizing(false);
          pauseAndDetachAudio();
          if (typeof window !== "undefined" && "speechSynthesis" in window) {
            try {
              window.speechSynthesis.cancel();
            } catch {
              /* ignore */
            }
          }
        }
        return;
      }

      commitSeekPlayback(target);
    },
    [clearPendingPauseTimer, commitSeekPlayback, narration.audio_url, pauseAndDetachAudio, playing],
  );

  const handleSeekEnd = useCallback(
    (targetMs: number) => {
      const scheduler = schedulerRef.current;
      if (!scheduler) return;
      const target = scheduler.seekToMs(targetMs);
      commitSeekPlayback(target);
    },
    [commitSeekPlayback],
  );

  const handleSeekCue = useCallback(
    (cueIndex: number) => {
      const scheduler = schedulerRef.current;
      if (!scheduler) return;
      const cue = scheduler.getSnapshot().cues[cueIndex];
      if (!cue) return;
      handleSeekMs(cue.actualStartMs);
    },
    [handleSeekMs],
  );

  const handleSelectPlaybackRate = (nextRate: PlaybackRateValue) => {
    const normalized = normalizePlaybackRate(nextRate);
    setPlaybackRate(normalized);
    writePersistedPlaybackRate(normalized);
  };

  const handleSelectPaceMode = (nextMode: WhiteboardPaceMode) => {
    const normalized = normalizePaceMode(nextMode);
    if (controlledPaceMode === undefined) {
      setInternalPaceMode(normalized);
      writePersistedPaceMode(normalized);
    }
    onPaceModeChange?.(normalized);
  };

  const paceModeOptions = useMemo(
    () =>
      [
        {
          mode: "fast_45s" as const,
          label: t("whiteboard.paceFast45s", { defaultValue: "45s Fast" }),
          ariaLabel: t("whiteboard.paceFast45sAria", {
            defaultValue: "45-second fast key-step pace",
          }),
        },
        {
          mode: "standard" as const,
          label: t("whiteboard.paceStandard", { defaultValue: "Standard" }),
          ariaLabel: t("whiteboard.paceStandardAria", {
            defaultValue: "Standard step-by-step pace",
          }),
        },
        {
          mode: "socratic" as const,
          label: t("whiteboard.paceSocratic", { defaultValue: "Socratic" }),
          ariaLabel: t("whiteboard.paceSocraticAria", {
            defaultValue: "Socratic pace with reflective micro-pauses",
          }),
        },
      ] as const,
    [t],
  );

  const scrubberCues: ChapterScrubberCue[] = useMemo(
    () =>
      snapshot.cues.map((cue) => ({
        cueId: cue.cueId,
        blockId: cue.blockId,
        label: resolveSubtitleDisplayText(narration, cue.displayText),
        startMs: cue.actualStartMs,
        endMs: cue.actualEndMs,
        measured: cue.measured,
      })),
    [narration, snapshot.cues],
  );

  const captionText = resolveSubtitleDisplayText(narration, activeCue?.displayText);
  const captionPlainTitle = formatSvgMathLabel(captionText);

  return (
    <div
      data-testid="wb-subtitle-bar"
      className="wb-subtitle-glass flex min-h-[46px] shrink-0 flex-wrap items-center justify-between gap-x-5 gap-y-2.5 border-t border-[var(--border)] px-3.5 py-1.5"
    >
      <div className="flex min-w-0 flex-[1_1_28rem] items-center gap-2.5">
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
            <Loader2
              size={14}
              className="animate-spin motion-reduce:animate-none"
              aria-hidden="true"
            />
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
            {/* Keep the end of a condition visible. Only an oversized formula or a
                cue longer than three lines needs its own scroll area. */}
            <div
              key={frameId + ":" + (activeCue?.cueId ?? "")}
              className="max-h-[88px] min-w-[min(100%,14rem)] max-w-full flex-[1_1_14rem] overflow-auto"
            >
              <p
                data-testid="wb-subtitle-caption"
                title={captionPlainTitle}
                className="min-w-min overflow-visible whitespace-normal py-1 text-[13px] leading-[26px] text-[var(--foreground)] [overflow-wrap:anywhere]"
              >
                <InlineMathText text={captionText} inlineDisplayMath />
              </p>
            </div>

            <div className="flex max-w-full flex-wrap items-center gap-1.5">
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
              ) : showNaturalBadge ? (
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
              ) : null}

              {!hidePaceModeControl ? (
                <div
                  role="group"
                  data-testid="wb-pace-mode-group"
                  aria-label={t("whiteboard.paceGroupAria", {
                    defaultValue: "Narration pace",
                  })}
                  className="inline-flex items-center gap-0.5 rounded-full border border-[var(--border)] bg-[var(--background)] p-0.5"
                >
                  {paceModeOptions.map(({ mode, label, ariaLabel }) => {
                    const active = activePaceMode === mode;
                    return (
                      <button
                        key={mode}
                        type="button"
                        data-testid={`wb-pace-mode-${mode}`}
                        aria-pressed={active}
                        aria-label={ariaLabel}
                        onClick={() => handleSelectPaceMode(mode)}
                        className={`rounded-full px-2 py-0.5 text-[12px] font-medium transition-colors ${
                          active
                            ? "bg-[var(--primary)] text-[var(--primary-foreground)]"
                            : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                        }`}
                      >
                        {label}
                      </button>
                    );
                  })}
                </div>
              ) : null}

              <div
                role="group"
                data-testid="wb-audio-speed-group"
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
                      onClick={() => handleSelectPlaybackRate(rate)}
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
          </div>

          <div className="mt-1 flex flex-wrap items-center gap-2">
            <ChapterScrubberBar
              cues={scrubberCues}
              elapsedMs={snapshot.elapsedMs}
              totalDurationMs={snapshot.totalDurationMs}
              activeCueIndex={snapshot.currentCueIndex}
              onSeekMs={handleSeekMs}
              onSeekEnd={handleSeekEnd}
              onSeekCue={handleSeekCue}
            />

            {!hasOpusAudio &&
            (!hasNaturalTts || ttsDegradedToFallback) &&
            usingWebSpeechFallback ? (
              <span
                data-testid="wb-web-speech-fallback-hint"
                className="inline-flex max-w-full flex-wrap items-center gap-1 text-[12px] text-[var(--muted-foreground)]"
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
              <span
                data-testid="wb-silent-cue-fallback-hint"
                className="inline-flex shrink-0 items-center gap-1 text-[12px] text-[var(--muted-foreground)]"
              >
                <Volume2 size={12} aria-hidden="true" />
                <span>
                  {t("whiteboard.silentCueTimerHint", {
                    defaultValue: "Silent cue-synced reading",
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
