"use client";

import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent as ReactKeyboardEvent,
  type ReactNode,
} from "react";
import dynamic from "next/dynamic";
import Link from "next/link";
import {
  ChevronDown,
  Headphones,
  MessageSquarePlus,
  Pause,
  Play,
  RotateCcw,
  RotateCw,
  Sparkles,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import type {
  AudioInterruptState,
  AudioVoiceInterruptController,
} from "@/features/audio-interrupt/components/AudioVoiceInterruptBar";
import { AnchoredMenu } from "@/shared/ui/AnchoredMenu";
import { IconButton } from "@/shared/ui/IconButton";
import { StatusChip, type StatusTone } from "@/shared/ui/StatusChip";
import { isImeComposing } from "@/lib/composer-keyboard";
import { useVoicePlaybackRate, VOICE_PLAYBACK_RATES } from "@/hooks/useVoicePlaybackRate";
import { fetchEpisodeManifest, resolveAudioMediaUrl } from "./episode-manifest-loader";
import { setPendingPrompt } from "@/lib/pending-prompt";
import { claimActivePlayback, releaseActivePlayback } from "./SpeechButton";
import { AudioTranscriptList } from "./AudioTranscriptList";
import {
  buildSocraticSegmentPrompt,
  extractEpisodeIdFromFilename,
  findActiveSegmentIndex,
  formatAudioTimestamp,
  readResumePositionMs,
  writeResumePositionMs,
  type EpisodeCitation,
  type EpisodeManifest,
  type EpisodeSegment,
} from "./audio-player-types";

export interface AudioOverviewPlayerProps {
  audioUrl: string;
  manifest?: EpisodeManifest | null;
  manifestUrl?: string | null;
  title?: string;
  filename?: string;
  episodeId?: string;
  exportBundleUrl?: string | null;
  scopeKey?: string;
  onAskSegment?: (prompt: string, segment: EpisodeSegment) => void;
  onCitationClick?: (citation: EpisodeCitation) => void;
  renderSegmentFooter?: (segment: EpisodeSegment, index: number) => ReactNode;
  compact?: boolean;
  testId?: string;
  audioTestId?: string;
  className?: string;
}

function isEditableElement(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  const tag = target.tagName;
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return true;
  if (target.isContentEditable) return true;
  return Boolean(target.closest("[contenteditable='true']"));
}

const DynamicAudioVoiceInterruptBar = dynamic(
  () => import("@/features/audio-interrupt/components/AudioVoiceInterruptBar"),
  { ssr: false },
);

/**
 * Quiet, warm-paper interactive Audio Overview 2.0 player:
 * - Zero-CLS stable top control bar (44px primary play target, +/-15s, range scrubber,
 *   tabular-nums clock outside aria-live, AnchoredMenu speed picker, Pocket ZIP export)
 * - Synchronized KaTeX transcript with citation jumps & manual scroll respect
 * - Global playback mutex shared with SpeechButton
 * - Socratic "Pause & Ask Tutor" loop persisting resume timestamp to localStorage
 * - Non-blocking Tier 0 -> Kokoro upgrade hint (D-AUD-1)
 */
export function AudioOverviewPlayer({
  audioUrl,
  manifest: initialManifest = null,
  manifestUrl = null,
  title,
  filename,
  episodeId,
  scopeKey = "audio-overview",
  onAskSegment,
  onCitationClick,
  renderSegmentFooter,
  compact = false,
  testId = "audio-overview-player",
  audioTestId = "audio-overview-element",
  className = "",
}: AudioOverviewPlayerProps) {
  const { t } = useTranslation();
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const playbackOwnerRef = useRef<object>({});
  const rateAnchorRef = useRef<HTMLDivElement>(null);
  const interruptControllerRef = useRef<AudioVoiceInterruptController | null>(null);
  const pendingInterruptActionRef = useRef<"pointerDown" | "click" | "openTextAsk" | null>(null);
  const suppressColdClickRef = useRef(false);

  const [fetchedManifest, setFetchedManifest] = useState<EpisodeManifest | null>(null);
  const manifest = initialManifest ?? fetchedManifest;

  const [isPlaying, setIsPlaying] = useState(false);
  const [currentTimeSec, setCurrentTimeSec] = useState(0);
  const [durationSec, setDurationSec] = useState<number>(() =>
    manifest?.duration_ms ? manifest.duration_ms / 1000 : 0,
  );
  const [rateMenuOpen, setRateMenuOpen] = useState(false);
  const [transcriptOpen, setTranscriptOpen] = useState(true);
  const [savedResumeMs, setSavedResumeMs] = useState(0);
  const [interruptEngaged, setInterruptEngaged] = useState(false);
  const [interruptState, setInterruptState] = useState<AudioInterruptState>("IDLE_OR_PLAYING");

  const { rate: playbackRate, setRate: setPlaybackRate } = useVoicePlaybackRate(scopeKey);

  // Load companion episode.manifest.json when only manifestUrl is provided
  useEffect(() => {
    if (initialManifest || !manifestUrl) return;
    const ac = new AbortController();
    void fetchEpisodeManifest(manifestUrl, ac.signal)
      .then((parsed) => {
        if (!ac.signal.aborted && parsed) setFetchedManifest(parsed);
      })
      .catch(() => {
        /* non-blocking: player still plays audio without timed transcript */
      });
    return () => {
      ac.abort();
    };
  }, [initialManifest, manifestUrl]);

  const resolvedEpisodeId = useMemo(
    () =>
      manifest?.episode_id ||
      episodeId ||
      extractEpisodeIdFromFilename(filename || manifest?.audio_filename) ||
      "",
    [episodeId, filename, manifest?.audio_filename, manifest?.episode_id],
  );

  const resolvedTitle =
    title?.trim() || manifest?.title?.trim() || t("audioPlayer.defaultTitle");

  const resolvedAudioSrc = useMemo(() => resolveAudioMediaUrl(audioUrl), [audioUrl]);

  const segments = useMemo(() => manifest?.segments ?? [], [manifest?.segments]);

  const effectiveDurationSec = useMemo(() => {
    if (Number.isFinite(durationSec) && durationSec > 0) return durationSec;
    if (manifest?.duration_ms && manifest.duration_ms > 0) return manifest.duration_ms / 1000;
    const last = segments[segments.length - 1];
    if (last) return (last.end_ms + (last.pause_after_ms || 0)) / 1000;
    return 0;
  }, [durationSec, manifest?.duration_ms, segments]);

  const activeIndex = useMemo(
    () => findActiveSegmentIndex(segments, currentTimeSec * 1000),
    [segments, currentTimeSec],
  );

  // Sync saved resume timestamp on episode mount
  useEffect(() => {
    setSavedResumeMs(readResumePositionMs(resolvedEpisodeId));
  }, [resolvedEpisodeId]);

  // Sync playbackRate onto HTMLAudioElement
  useEffect(() => {
    if (audioRef.current) {
      audioRef.current.playbackRate = playbackRate;
    }
  }, [playbackRate]);

  const pauseAudio = useCallback(() => {
    const el = audioRef.current;
    if (el) {
      try {
        el.pause();
      } catch {
        /* ignore in environments without media pause */
      }
    }
    setIsPlaying(false);
    releaseActivePlayback(playbackOwnerRef.current);
  }, []);

  useEffect(() => {
    const owner = playbackOwnerRef.current;
    const el = audioRef.current;
    return () => {
      if (el) el.pause();
      releaseActivePlayback(owner);
    };
  }, []);

  const playAudio = useCallback(async () => {
    const el = audioRef.current;
    if (!el || !resolvedAudioSrc) return;
    claimActivePlayback(playbackOwnerRef.current, pauseAudio);
    el.playbackRate = playbackRate;
    try {
      await el.play();
      setIsPlaying(true);
    } catch {
      setIsPlaying(false);
      releaseActivePlayback(playbackOwnerRef.current);
    }
  }, [pauseAudio, playbackRate, resolvedAudioSrc]);

  const togglePlay = useCallback(() => {
    if (isPlaying) {
      pauseAudio();
    } else {
      void playAudio();
    }
  }, [isPlaying, pauseAudio, playAudio]);

  const seekToSeconds = useCallback(
    (nextSec: number, autoPlay = false) => {
      const clamped = Math.max(
        0,
        effectiveDurationSec > 0 ? Math.min(nextSec, effectiveDurationSec) : nextSec,
      );
      const el = audioRef.current;
      if (el) {
        try {
          el.currentTime = clamped;
        } catch {
          /* metadata not ready yet */
        }
      }
      setCurrentTimeSec(clamped);
      if (autoPlay && !isPlaying) {
        void playAudio();
      }
    },
    [effectiveDurationSec, isPlaying, playAudio],
  );

  const stepBySeconds = useCallback(
    (delta: number) => {
      const current = audioRef.current?.currentTime ?? currentTimeSec;
      seekToSeconds(current + delta);
    },
    [currentTimeSec, seekToSeconds],
  );

  const stepPlaybackRate = useCallback(
    (direction: -1 | 1) => {
      const idx = VOICE_PLAYBACK_RATES.indexOf(
        playbackRate as (typeof VOICE_PLAYBACK_RATES)[number],
      );
      const safeIdx = idx >= 0 ? idx : 1;
      const nextIdx = Math.max(0, Math.min(VOICE_PLAYBACK_RATES.length - 1, safeIdx + direction));
      setPlaybackRate(VOICE_PLAYBACK_RATES[nextIdx]);
    },
    [playbackRate, setPlaybackRate],
  );

  const handleAskSegment = useCallback(
    (seg: EpisodeSegment) => {
      pauseAudio();
      const resumeMs = Math.max(
        Math.round((audioRef.current?.currentTime ?? currentTimeSec) * 1000),
        seg.start_ms,
      );
      writeResumePositionMs(resolvedEpisodeId, resumeMs);
      setSavedResumeMs(resumeMs);

      const prompt = buildSocraticSegmentPrompt({
        episodeTitle: resolvedTitle,
        segment: seg,
        sources: manifest?.sources,
        t,
      });

      if (onAskSegment) {
        onAskSegment(prompt, seg);
        return;
      }

      // Default cross-surface handoff: try live Chat composer event first, then sessionStorage handoff
      if (typeof window !== "undefined") {
        const detail = { text: prompt, handled: false };
        window.dispatchEvent(new CustomEvent("dt:visualize-prompt", { detail }));
        if (!detail.handled) {
          setPendingPrompt(prompt, "chat");
        }
      }
    },
    [
      currentTimeSec,
      manifest?.sources,
      onAskSegment,
      pauseAudio,
      resolvedEpisodeId,
      resolvedTitle,
      t,
    ],
  );

  const handleKeyDown = useCallback(
    (e: ReactKeyboardEvent<HTMLElement>) => {
      if (e.nativeEvent.isComposing || e.keyCode === 229) return;
      if (isEditableElement(e.target)) return;
      if (e.metaKey || e.ctrlKey || e.altKey) return;

      if (e.key === " " || e.code === "Space") {
        e.preventDefault();
        togglePlay();
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        stepBySeconds(-15);
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        stepBySeconds(15);
      } else if (e.key === "[") {
        e.preventDefault();
        stepPlaybackRate(-1);
      } else if (e.key === "]") {
        e.preventDefault();
        stepPlaybackRate(1);
      } else if (e.key === "a" || e.key === "A") {
        const targetSeg = segments[activeIndex >= 0 ? activeIndex : 0];
        if (targetSeg) {
          e.preventDefault();
          handleAskSegment(targetSeg);
        }
      }
    },
    [activeIndex, handleAskSegment, segments, stepBySeconds, stepPlaybackRate, togglePlay],
  );

  const engineMeta = useMemo((): { label: string; tone: StatusTone } | null => {
    const raw = (manifest?.voice_engine || "").toLowerCase();
    if (!raw) return null;
    if (raw.startsWith("local_onnx")) {
      return { label: t("audioPlayer.engineLocalOnnx"), tone: "success" };
    }
    if (raw.startsWith("os_native")) {
      return { label: t("audioPlayer.engineOsNative"), tone: "neutral" };
    }
    return { label: t("audioPlayer.engineCloud"), tone: "info" };
  }, [manifest?.voice_engine, t]);

  const showTier0Banner = Boolean(
    manifest &&
      (manifest.voice_engine?.toLowerCase().startsWith("os_native") || manifest.voice_degraded),
  );

  const activeSegment = segments[activeIndex >= 0 ? activeIndex : 0] ?? null;
  const resolvedLanguage: "zh" | "en" = (manifest?.language || "")
    .toLowerCase()
    .startsWith("en")
    ? "en"
    : "zh";

  const handleInterruptControllerReady = useCallback(
    (ctrl: AudioVoiceInterruptController | null) => {
      interruptControllerRef.current = ctrl;
      if (!ctrl || !pendingInterruptActionRef.current) return;
      const pending = pendingInterruptActionRef.current;
      pendingInterruptActionRef.current = null;
      if (pending === "pointerDown") {
        ctrl.handlePointerDown();
      } else if (pending === "click") {
        ctrl.handleClick();
      } else if (pending === "openTextAsk") {
        ctrl.openTextAsk();
      }
    },
    [],
  );

  const handleResumeFromInterrupt = useCallback(
    (resumeMs: number) => {
      seekToSeconds(resumeMs / 1000, true);
    },
    [seekToSeconds],
  );

  // Lazy-mount DynamicAudioVoiceInterruptBar on Alt+V (non-IME) when activeSegment exists
  useEffect(() => {
    if (interruptEngaged || !activeSegment || typeof window === "undefined") return;
    const onAltV = (e: KeyboardEvent) => {
      if (e.defaultPrevented || isImeComposing(e)) return;
      if (e.altKey && !e.ctrlKey && !e.metaKey && !e.shiftKey && e.key.toLowerCase() === "v") {
        e.preventDefault();
        pendingInterruptActionRef.current = "pointerDown";
        setInterruptEngaged(true);
      }
    };
    window.addEventListener("keydown", onAltV);
    return () => window.removeEventListener("keydown", onAltV);
  }, [activeSegment, interruptEngaged]);

  return (
    <section
      data-testid={testId}
      tabIndex={0}
      aria-label={resolvedTitle}
      onKeyDown={handleKeyDown}
      className={`w-full max-w-[min(100%,740px)] overflow-hidden rounded-xl border border-[var(--border)] bg-[var(--card)] text-[var(--foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-transparent forced-colors:focus-visible:outline-[Highlight] focus-visible:ring-2 focus-visible:ring-[var(--ring)] ${className}`}
    >
      <audio
        ref={audioRef}
        data-testid={audioTestId}
        src={resolvedAudioSrc}
        preload="metadata"
        onLoadedMetadata={(e) => {
          const d = e.currentTarget.duration;
          if (Number.isFinite(d) && d > 0) setDurationSec(d);
        }}
        onTimeUpdate={(e) => {
          setCurrentTimeSec(e.currentTarget.currentTime);
        }}
        onPlay={() => {
          claimActivePlayback(playbackOwnerRef.current, pauseAudio);
          setIsPlaying(true);
        }}
        onPause={() => {
          setIsPlaying(false);
          releaseActivePlayback(playbackOwnerRef.current);
          if (resolvedEpisodeId && audioRef.current) {
            writeResumePositionMs(resolvedEpisodeId, audioRef.current.currentTime * 1000);
          }
        }}
        onEnded={() => {
          setIsPlaying(false);
          releaseActivePlayback(playbackOwnerRef.current);
          if (resolvedEpisodeId) {
            writeResumePositionMs(resolvedEpisodeId, 0);
            setSavedResumeMs(0);
          }
        }}
      />

      {/* Stable top header + transport bar (zero CLS) */}
      <div className="space-y-2.5 px-3.5 py-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex min-w-0 items-center gap-2">
            <Headphones size={16} aria-hidden="true" className="shrink-0 text-[var(--primary)]" />
            <h3 className="truncate text-sm font-semibold text-[var(--foreground)]">
              {resolvedTitle}
            </h3>
            {engineMeta && (
              <StatusChip tone={engineMeta.tone} data-testid="audio-engine-badge">
                {engineMeta.label}
              </StatusChip>
            )}
          </div>

          <div className="flex shrink-0 items-center gap-1.5">
            {savedResumeMs >= 3000 && currentTimeSec < 1 && (
              <button
                type="button"
                data-testid="audio-resume-pill"
                onClick={() => seekToSeconds(savedResumeMs / 1000, true)}
                className="inline-flex min-h-[32px] items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--secondary)] px-2.5 py-1 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)]"
              >
                <span>
                  {t("audioPlayer.resumeAt", {
                    time: formatAudioTimestamp(savedResumeMs),
                  })}
                </span>
              </button>
            )}
          </div>
        </div>

        {/* Transport controls row */}
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            data-testid="audio-player-play-btn"
            aria-label={isPlaying ? t("audioPlayer.pause") : t("audioPlayer.play")}
            onClick={togglePlay}
            className="inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-[var(--primary)] text-[var(--primary-foreground)] transition-opacity hover:opacity-90 focus-visible:outline focus-visible:outline-2 focus-visible:outline-transparent forced-colors:focus-visible:outline-[Highlight] focus-visible:ring-2 focus-visible:ring-[var(--ring)] focus-visible:ring-offset-2 focus-visible:ring-offset-[var(--card)]"
          >
            {isPlaying ? (
              <Pause size={18} aria-hidden="true" />
            ) : (
              <Play size={18} aria-hidden="true" className="translate-x-[1px]" />
            )}
          </button>

          <IconButton
            data-testid="audio-player-back15-btn"
            label={t("audioPlayer.rewind15")}
            icon={<RotateCcw size={16} aria-hidden="true" />}
            size="md"
            tooltipSide="top"
            onClick={() => stepBySeconds(-15)}
          />
          <IconButton
            data-testid="audio-player-fwd15-btn"
            label={t("audioPlayer.forward15")}
            icon={<RotateCw size={16} aria-hidden="true" />}
            size="md"
            tooltipSide="top"
            onClick={() => stepBySeconds(15)}
          />

          {/* Scrubber + non-aria-live tabular-nums clock */}
          <div className="flex min-w-[140px] flex-1 items-center gap-2.5">
            <div className="flex min-h-[44px] flex-1 items-center">
              <input
                type="range"
                data-testid="audio-player-scrubber"
                aria-label={t("audioPlayer.seekTimeline")}
                min={0}
                max={effectiveDurationSec > 0 ? effectiveDurationSec : 1}
                step={0.1}
                value={Math.min(currentTimeSec, effectiveDurationSec > 0 ? effectiveDurationSec : 1)}
                onChange={(e) => seekToSeconds(Number(e.target.value))}
                className="h-1.5 w-full cursor-pointer accent-[var(--primary)]"
              />
            </div>
            <span
              aria-live="off"
              data-testid="audio-player-clock"
              className="shrink-0 font-mono text-xs tabular-nums text-[var(--muted-foreground)]"
            >
              {formatAudioTimestamp(currentTimeSec * 1000)} /{" "}
              {formatAudioTimestamp(effectiveDurationSec * 1000)}
            </span>
          </div>

          {/* Playback rate AnchoredMenu */}
          <div ref={rateAnchorRef} className="relative inline-flex shrink-0">
            <button
              type="button"
              data-testid="audio-player-rate-btn"
              aria-label={t("Playback speed")}
              aria-haspopup="menu"
              aria-expanded={rateMenuOpen}
              onClick={() => setRateMenuOpen((open) => !open)}
              className="inline-flex min-h-[36px] items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 font-mono text-xs font-medium tabular-nums text-[var(--foreground)] transition-colors hover:bg-[var(--secondary)]"
            >
              <span>{playbackRate}×</span>
              <ChevronDown size={13} aria-hidden="true" />
            </button>
            {rateMenuOpen && (
              <AnchoredMenu
                anchor={rateAnchorRef}
                setOpen={setRateMenuOpen}
                label={t("Playback speed")}
                testId="audio-player-rate-menu"
              >
                {VOICE_PLAYBACK_RATES.map((rate) => (
                  <button
                    key={rate}
                    type="button"
                    role="menuitemradio"
                    aria-checked={playbackRate === rate}
                    onClick={() => {
                      setPlaybackRate(rate);
                      setRateMenuOpen(false);
                    }}
                    className="rounded px-3 py-1.5 text-left font-mono text-xs tabular-nums text-[var(--muted-foreground)] hover:bg-[var(--muted)] aria-checked:font-semibold aria-checked:text-[var(--foreground)]"
                  >
                    {rate}×
                  </button>
                ))}
              </AnchoredMenu>
            )}
          </div>

          {activeSegment && (
            <div className="inline-flex shrink-0 items-center gap-1.5">
              <button
                type="button"
                data-testid="audio-interrupt-hold-btn"
                aria-pressed={interruptState === "LISTENING"}
                onPointerDown={(e) => {
                  if (e.pointerType === "mouse" && e.button !== 0) return;
                  const ctrl = interruptControllerRef.current;
                  if (ctrl) {
                    ctrl.handlePointerDown(e);
                  } else {
                    suppressColdClickRef.current = false;
                    pendingInterruptActionRef.current = "pointerDown";
                    setInterruptEngaged(true);
                  }
                }}
                onPointerUp={() => {
                  if (interruptControllerRef.current) {
                    interruptControllerRef.current.handlePointerUp();
                  } else {
                    if (pendingInterruptActionRef.current === "pointerDown") {
                      pendingInterruptActionRef.current = null;
                    }
                    suppressColdClickRef.current = true;
                    setTimeout(() => {
                      suppressColdClickRef.current = false;
                    }, 0);
                  }
                }}
                onPointerCancel={() => {
                  if (interruptControllerRef.current) {
                    interruptControllerRef.current.handlePointerCancel();
                  } else {
                    if (pendingInterruptActionRef.current === "pointerDown") {
                      pendingInterruptActionRef.current = null;
                    }
                    suppressColdClickRef.current = true;
                    setTimeout(() => {
                      suppressColdClickRef.current = false;
                    }, 0);
                  }
                }}
                onClick={() => {
                  if (suppressColdClickRef.current) {
                    suppressColdClickRef.current = false;
                  } else if (interruptControllerRef.current) {
                    interruptControllerRef.current.handleClick();
                  } else {
                    pendingInterruptActionRef.current = "click";
                    setInterruptEngaged(true);
                  }
                }}
                className="inline-flex min-h-[44px] shrink-0 items-center gap-2 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--secondary)] px-3 py-2 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-transparent forced-colors:focus-visible:outline-[Highlight] focus-visible:ring-2 focus-visible:ring-[var(--ring)]"
              >
                <span
                  aria-hidden="true"
                  className={`size-2 shrink-0 rounded-full bg-[var(--primary)] ${
                    interruptState === "LISTENING" ? "motion-safe:animate-pulse" : "opacity-80"
                  }`}
                />
                <span>
                  {interruptState === "LISTENING"
                    ? t("m9Flow.audio.releaseToSend", { defaultValue: "松手发送提问" })
                    : interruptState === "SPEAKING_ANSWER"
                      ? t("m9Flow.audio.bargeIn", { defaultValue: "按住继续插话" })
                      : t("m9Flow.audio.holdToInterrupt", { defaultValue: "按住语音插话" })}
                </span>
              </button>
              <IconButton
                data-testid="audio-player-ask-btn"
                label={t("audioPlayer.pauseAndAsk")}
                icon={<MessageSquarePlus size={16} aria-hidden="true" />}
                size="md"
                tooltipSide="top"
                className="min-h-[44px] min-w-[44px]"
                onClick={() => {
                  if (onAskSegment) {
                    handleAskSegment(activeSegment);
                  } else if (interruptControllerRef.current) {
                    interruptControllerRef.current.openTextAsk();
                  } else {
                    pendingInterruptActionRef.current = "openTextAsk";
                    setInterruptEngaged(true);
                  }
                }}
              />
            </div>
          )}
        </div>

        {activeSegment && interruptEngaged && (
          <DynamicAudioVoiceInterruptBar
            episodeId={resolvedEpisodeId || "brief"}
            language={resolvedLanguage}
            currentTimeSec={currentTimeSec}
            activeSegment={activeSegment}
            activeIndex={activeIndex >= 0 ? activeIndex : 0}
            manifest={manifest}
            hideTrigger
            onPauseMainAudio={pauseAudio}
            onResumeMainAudio={handleResumeFromInterrupt}
            onStateChange={setInterruptState}
            onControllerReady={handleInterruptControllerReady}
          />
        )}

        {/* Quiet non-blocking Tier 0 -> Kokoro upgrade guidance (D-AUD-1) */}
        {showTier0Banner && (
          <div
            data-testid="audio-tier0-upgrade-banner"
            className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-2 text-xs text-[var(--muted-foreground)]"
          >
            <span className="flex min-w-0 flex-1 items-center gap-1.5">
              <Sparkles size={13} aria-hidden="true" className="shrink-0 text-[var(--primary)]" />
              <span>
                {manifest?.voice_degraded_notice || t("audioPlayer.tier0UpgradeHint")}
              </span>
            </span>
            <Link
              href="/settings/voice"
              className="shrink-0 font-medium text-[var(--primary)] underline underline-offset-2"
            >
              {t("audioPlayer.tier0UpgradeCta")}
            </Link>
          </div>
        )}
      </div>

      {/* Synchronized KaTeX Transcript */}
      {segments.length > 0 && (
        <>
          {compact && (
            <div className="flex items-center justify-between border-t border-[var(--border)] px-3.5 py-1.5">
              <button
                type="button"
                onClick={() => setTranscriptOpen((open) => !open)}
                className="text-xs font-medium text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
              >
                {transcriptOpen
                  ? t("audioPlayer.hideTranscript")
                  : t("audioPlayer.showTranscript", { count: segments.length })}
              </button>
            </div>
          )}
          {transcriptOpen && (
            <AudioTranscriptList
              segments={segments}
              speakers={manifest?.speakers}
              sources={manifest?.sources}
              activeIndex={activeIndex}
              isPlaying={isPlaying}
              onSeekSegment={(seg) => seekToSeconds(seg.start_ms / 1000, true)}
              onAskSegment={(seg) => handleAskSegment(seg)}
              onCitationClick={onCitationClick}
              renderSegmentFooter={renderSegmentFooter}
              maxHeightClass={compact ? "max-h-[240px]" : "max-h-[320px]"}
            />
          )}
        </>
      )}
    </section>
  );
}

/** Lightweight warm-paper audio clip player for plain audio files without a manifest. */
export function AudioClipPlayer({
  audioUrl,
  title,
  scopeKey = "audio-clip",
  className = "",
}: {
  audioUrl: string;
  title?: string;
  scopeKey?: string;
  className?: string;
}) {
  return (
    <AudioOverviewPlayer
      audioUrl={audioUrl}
      title={title}
      exportBundleUrl={null}
      scopeKey={scopeKey}
      compact
      testId="audio-clip-player"
      audioTestId="audio-clip-element"
      className={className}
    />
  );
}
