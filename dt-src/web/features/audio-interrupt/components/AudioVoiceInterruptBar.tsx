"use client";

import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { Loader2, Mic, Play, Send, Volume2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  chunkSpeechForBrowser,
  claimActivePlayback,
  releaseActivePlayback,
} from "@/components/voice/SpeechButton";
import type {
  EpisodeManifest,
  EpisodeSegment,
} from "@/components/voice/audio-player-types";
import { useVoiceRecorder } from "@/hooks/useVoiceRecorder";
import { isImeComposing } from "@/lib/composer-keyboard";
import { getLocale } from "@/lib/datetime";
import { DockedComposerBanner } from "@/shared/ui/DockedComposerBanner";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import {
  streamAudioInterruptQa,
  type InterruptCitationRef,
  type InterruptPedagogyMode,
  type InterruptQaPayload,
} from "../transport/interrupt-sse";
import { playInterruptCue } from "../transport/webaudio-cue";

export type AudioInterruptState =
  | "IDLE_OR_PLAYING"
  | "LISTENING"
  | "TRANSCRIBING"
  | "THINKING_AND_STREAMING"
  | "SPEAKING_ANSWER"
  | "RESUMING";

export interface AudioVoiceInterruptController {
  handlePointerDown: (event?: { button?: number; pointerType?: string }) => void;
  handlePointerUp: () => void;
  handlePointerCancel: () => void;
  handleClick: () => void;
  openTextAsk: () => void;
}

export interface AudioVoiceInterruptBarProps {
  episodeId: string;
  language?: "zh" | "en";
  currentTimeSec: number;
  activeSegment: EpisodeSegment | null;
  activeIndex: number;
  manifest?: EpisodeManifest | null;
  pedagogyMode?: InterruptPedagogyMode;
  hideTrigger?: boolean;
  onPauseMainAudio: () => void;
  onResumeMainAudio: (resumeMs: number) => void;
  onStateChange?: (state: AudioInterruptState) => void;
  onControllerReady?: (controller: AudioVoiceInterruptController | null) => void;
}

const MAX_INTERRUPT_RECORDING_MS = 30_000;
const RESUME_BUFFER_MS = 400;
const REWIND_ON_RESUME_MS = 1500;

type PlaybackQueueItem =
  | { kind: "audio"; base64: string; mimeType: string }
  | { kind: "speech"; text: string };

function decodeBase64ToBlob(base64: string, mimeType: string): Blob {
  const binary = atob(base64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i);
  }
  return new Blob([bytes], { type: mimeType || "audio/wav" });
}

function formatSec(sec: number): string {
  const safe = Math.max(0, Math.floor(sec));
  const mins = Math.floor(safe / 60);
  const rem = safe % 60;
  return `${String(mins).padStart(2, "0")}:${String(rem).padStart(2, "0")}`;
}

function startAudioClipPlayback(
  audioHost: { current: HTMLAudioElement | null },
  urlHost: { current: string | null },
  base64: string,
  mimeType: string,
  onComplete: () => void,
): boolean {
  if (typeof Audio === "undefined") return false;
  const blob = decodeBase64ToBlob(base64, mimeType);
  const url = URL.createObjectURL(blob);
  urlHost.current = url;
  const el = audioHost.current ?? new Audio();
  audioHost.current = el;
  el.playbackRate = 1.0;
  const finish = () => {
    if (urlHost.current !== url) return;
    el.onended = null;
    el.onerror = null;
    URL.revokeObjectURL(url);
    urlHost.current = null;
    onComplete();
  };
  el.onended = finish;
  el.onerror = finish;
  el.src = url;
  const p = el.play();
  if (p && typeof p.catch === "function") {
    p.catch(() => finish());
  }
  return true;
}

export function AudioVoiceInterruptBar(props: AudioVoiceInterruptBarProps) {
  // Stream callbacks, queued speech, retry payload and resume timer all belong
  // to the episode that paused playback, even if the player itself is reused.
  const episode = props.episodeId || props.manifest?.episode_id || "brief";
  return <EpisodeInterrupt key={episode} {...props} />;
}

function EpisodeInterrupt({
  episodeId,
  language = "zh",
  currentTimeSec,
  activeSegment,
  activeIndex,
  manifest,
  pedagogyMode = "direct_qa",
  hideTrigger = false,
  onPauseMainAudio,
  onResumeMainAudio,
  onStateChange,
  onControllerReady,
}: AudioVoiceInterruptBarProps) {
  const { t } = useTranslation();
  const [fsmState, setFsmState] = useState<AudioInterruptState>("IDLE_OR_PLAYING");
  const [textOpen, setTextOpen] = useState(false);
  const [questionDraft, setQuestionDraft] = useState("");
  const [answerDisplayText, setAnswerDisplayText] = useState("");
  const [citations, setCitations] = useState<InterruptCitationRef[]>([]);
  const [voiceDegraded, setVoiceDegraded] = useState(() => Boolean(manifest?.voice_degraded));
  const [ttsTierUsed, setTtsTierUsed] = useState("");
  const [retryPayload, setRetryPayload] = useState<InterruptQaPayload | null>(null);

  const fsmRef = useRef<AudioInterruptState>("IDLE_OR_PLAYING");
  const resumeMsRef = useRef(0);
  const resumeHintMsRef = useRef<number | null>(null);
  const currentTimeSecRef = useRef(currentTimeSec);
  useEffect(() => {
    currentTimeSecRef.current = currentTimeSec;
  }, [currentTimeSec]);

  const interruptOwnerRef = useRef<object>({});
  const abortControllerRef = useRef<AbortController | null>(null);
  const playbackAudioRef = useRef<HTMLAudioElement | null>(null);
  const activeObjectUrlRef = useRef<string | null>(null);
  const playbackQueueRef = useRef<PlaybackQueueItem[]>([]);
  const playingQueueRef = useRef(false);
  const cuePlayedForTurnRef = useRef(false);
  const streamDoneRef = useRef(false);
  const sentenceMapRef = useRef<
    Map<number, { displayText: string; spokenText: string; hasAudio: boolean }>
  >(new Map());
  const cancelledByEscRef = useRef(false);
  const transcriptDeliveredRef = useRef(false);
  const capTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const resumeTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const drainQueueRef = useRef<() => void>(() => {});
  const mountedRef = useRef(true);
  const manifestVoiceDegraded = Boolean(manifest?.voice_degraded);

  const setFsm = useCallback(
    (next: AudioInterruptState) => {
      fsmRef.current = next;
      if (mountedRef.current) {
        setFsmState(next);
      }
      onStateChange?.(next);
    },
    [onStateChange],
  );

  const clearCapTimer = useCallback(() => {
    if (capTimerRef.current) {
      clearTimeout(capTimerRef.current);
      capTimerRef.current = null;
    }
  }, []);

  const clearResumeTimer = useCallback(() => {
    if (resumeTimerRef.current) {
      clearTimeout(resumeTimerRef.current);
      resumeTimerRef.current = null;
    }
  }, []);

  const stopOutputPlayback = useCallback(() => {
    playbackQueueRef.current = [];
    playingQueueRef.current = false;
    if (activeObjectUrlRef.current) {
      try {
        URL.revokeObjectURL(activeObjectUrlRef.current);
      } catch {
        /* ignore */
      }
      activeObjectUrlRef.current = null;
    }
    const audioEl = playbackAudioRef.current;
    if (audioEl) {
      audioEl.onended = null;
      audioEl.onerror = null;
      try {
        audioEl.pause();
        audioEl.removeAttribute("src");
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
  }, []);

  const abortActiveSse = useCallback(() => {
    const controller = abortControllerRef.current;
    abortControllerRef.current = null;
    controller?.abort();
  }, []);

  const stopAllInterrupt = useCallback(() => {
    clearCapTimer();
    clearResumeTimer();
    abortActiveSse();
    stopOutputPlayback();
    sentenceMapRef.current.clear();
    streamDoneRef.current = false;
    releaseActivePlayback(interruptOwnerRef.current);
  }, [abortActiveSse, clearCapTimer, clearResumeTimer, stopOutputPlayback]);

  const finishAndResumeMainPodcast = useCallback(
    (overrideMs?: number, owner = abortControllerRef.current) => {
      if (owner !== abortControllerRef.current) return;
      if (fsmRef.current === "RESUMING" || (fsmRef.current === "IDLE_OR_PLAYING" && !textOpen)) {
        return;
      }
      clearCapTimer();
      abortActiveSse();
      stopOutputPlayback();
      sentenceMapRef.current.clear();
      streamDoneRef.current = false;
      setTextOpen(false);
      setFsm("RESUMING");

      const targetMs =
        typeof overrideMs === "number"
          ? Math.max(0, overrideMs)
          : resumeHintMsRef.current !== null
            ? Math.max(0, resumeHintMsRef.current)
            : Math.max(0, resumeMsRef.current - REWIND_ON_RESUME_MS);

      clearResumeTimer();
      const timer = setTimeout(() => {
        if (!mountedRef.current || resumeTimerRef.current !== timer) return;
        resumeTimerRef.current = null;
        releaseActivePlayback(interruptOwnerRef.current);
        setFsm("IDLE_OR_PLAYING");
        onResumeMainAudio(targetMs);
      }, RESUME_BUFFER_MS);
      resumeTimerRef.current = timer;
    },
    [abortActiveSse, clearCapTimer, clearResumeTimer, onResumeMainAudio, setFsm, stopOutputPlayback, textOpen],
  );

  const drainPlaybackQueue = useCallback(() => {
    const owner = abortControllerRef.current;
    if (!mountedRef.current || !owner || owner.signal.aborted) return;
    if (playingQueueRef.current) return;

    const next = playbackQueueRef.current.shift();
    if (!next) {
      if (streamDoneRef.current && fsmRef.current === "SPEAKING_ANSWER") {
        finishAndResumeMainPodcast(undefined, owner);
      }
      return;
    }

    playingQueueRef.current = true;
    if (fsmRef.current !== "SPEAKING_ANSWER") {
      setFsm("SPEAKING_ANSWER");
    }
    if (!cuePlayedForTurnRef.current) {
      cuePlayedForTurnRef.current = true;
      if (voiceDegraded || manifestVoiceDegraded) {
        playInterruptCue();
      }
    }

    if (next.kind === "audio") {
      try {
        const started = startAudioClipPlayback(
          playbackAudioRef,
          activeObjectUrlRef,
          next.base64,
          next.mimeType,
          () => {
            if (abortControllerRef.current !== owner) return;
            playingQueueRef.current = false;
            drainQueueRef.current();
          },
        );
        if (!started) {
          playingQueueRef.current = false;
          drainQueueRef.current();
        }
      } catch {
        playingQueueRef.current = false;
        drainQueueRef.current();
      }
      return;
    }

    // Browser speechSynthesis fallback
    if (
      typeof window !== "undefined" &&
      "speechSynthesis" in window &&
      typeof SpeechSynthesisUtterance !== "undefined"
    ) {
      const chunks = chunkSpeechForBrowser(next.text, 140);
      const speakChunk = (idx: number) => {
        if (abortControllerRef.current !== owner) return;
        if (!mountedRef.current || fsmRef.current !== "SPEAKING_ANSWER") {
          playingQueueRef.current = false;
          return;
        }
        if (idx >= chunks.length) {
          playingQueueRef.current = false;
          drainQueueRef.current();
          return;
        }
        try {
          const utter = new SpeechSynthesisUtterance(chunks[idx]);
          utter.lang = getLocale(language);
          utter.rate = voiceDegraded || manifestVoiceDegraded ? 1.07 : 1.0;
          let settled = false;
          const done = () => {
            if (settled) return;
            settled = true;
            speakChunk(idx + 1);
          };
          utter.onend = done;
          utter.onerror = done;
          window.speechSynthesis.speak(utter);
        } catch {
          playingQueueRef.current = false;
          drainQueueRef.current();
        }
      };
      speakChunk(0);
      return;
    }

    playingQueueRef.current = false;
    drainQueueRef.current();
  }, [finishAndResumeMainPodcast, language, manifestVoiceDegraded, setFsm, voiceDegraded]);

  useEffect(() => {
    drainQueueRef.current = drainPlaybackQueue;
  }, [drainPlaybackQueue]);

  const startInterruptQaStream = useCallback(
    async (question: string, retry?: InterruptQaPayload) => {
      const cleanQ = question.trim();
      if (cleanQ.length < 2) {
        finishAndResumeMainPodcast();
        return;
      }

      clearResumeTimer();
      abortActiveSse();
      stopOutputPlayback();
      sentenceMapRef.current.clear();
      streamDoneRef.current = false;
      cuePlayedForTurnRef.current = false;
      resumeHintMsRef.current = null;
      setAnswerDisplayText("");
      setCitations([]);
      setRetryPayload(null);
      setTtsTierUsed("");
      setTextOpen(false);
      setFsm("THINKING_AND_STREAMING");

      const controller = new AbortController();
      abortControllerRef.current = controller;
      const isCurrent = () =>
        mountedRef.current && abortControllerRef.current === controller && !controller.signal.aborted;

      const segs = manifest?.segments ?? [];
      const prevSeg = activeIndex > 0 ? segs[activeIndex - 1] : undefined;
      const nextSeg = activeIndex >= 0 && activeIndex + 1 < segs.length ? segs[activeIndex + 1] : undefined;
      const firstCite = activeSegment?.citations?.[0];
      const matchedSource = firstCite
        ? manifest?.sources?.find((s) => s.source_id === firstCite.source_id) ?? firstCite
        : undefined;

      const rawLocator = firstCite?.page_or_timestamp || matchedSource?.page_or_timestamp || "";
      const locMatch = /(\d+)/.exec(rawLocator);
      const parsedLocator = locMatch ? Number(locMatch[1]) : null;

      const payload: InterruptQaPayload = retry
        ? { ...retry, current_time_ms: resumeMsRef.current }
        : {
            question: cleanQ,
            segment_index: Math.max(0, activeIndex),
            current_time_ms: resumeMsRef.current,
            language,
            pedagogy_mode: pedagogyMode,
            inline_segment_fallback: {
              title: manifest?.title || "",
              segment_text: activeSegment?.display_text || activeSegment?.spoken_text || "",
              prev_text: prevSeg?.display_text || "",
              next_text: nextSeg?.display_text || "",
              source_title: matchedSource?.title || "",
              material_id: firstCite?.material_id || matchedSource?.material_id || null,
              locator: parsedLocator && parsedLocator >= 1 ? parsedLocator : null,
              voice_degraded: Boolean(manifest?.voice_degraded),
              voice_engine: manifest?.voice_engine || "",
            },
          };
      try {
        await streamAudioInterruptQa(
          episodeId || manifest?.episode_id || "brief",
          payload,
          {
            onTextDelta: (ev) => {
              if (!isCurrent() || streamDoneRef.current) return;
              setAnswerDisplayText((prev) => prev + ev.delta);
            },
            onSentenceReady: (ev) => {
              if (!isCurrent() || streamDoneRef.current) return;
              sentenceMapRef.current.set(ev.sentence_idx, {
                displayText: ev.display_text,
                spokenText: ev.spoken_text,
                hasAudio: false,
              });
            },
            onAudioChunk: (ev) => {
              if (!isCurrent() || streamDoneRef.current) return;
              const existing = sentenceMapRef.current.get(ev.sentence_idx);
              if (existing) {
                existing.hasAudio = true;
              }
              if (ev.voice_degraded) {
                setVoiceDegraded(true);
              }
              if (ev.tts_tier_used) {
                setTtsTierUsed(ev.tts_tier_used);
              }
              playbackQueueRef.current.push({
                kind: "audio",
                base64: ev.audio_base64,
                mimeType: ev.mime_type || "audio/wav",
              });
              drainPlaybackQueue();
            },
            onDone: (ev) => {
              if (!isCurrent() || streamDoneRef.current) return;
              streamDoneRef.current = true;
              setCitations(ev.citations || []);
              setVoiceDegraded(Boolean(ev.voice_degraded));
              setTtsTierUsed(ev.tts_tier_used || "");
              if (typeof ev.resume_hint_ms === "number") {
                resumeHintMsRef.current = ev.resume_hint_ms;
              }

              // Queue browser_fallback speech for any sentence without audio_chunk
              const ordered = Array.from(sentenceMapRef.current.entries()).sort(
                (a, b) => a[0] - b[0],
              );
              for (const [, entry] of ordered) {
                if (!entry.hasAudio && entry.spokenText.trim()) {
                  playbackQueueRef.current.push({
                    kind: "speech",
                    text: entry.spokenText,
                  });
                }
              }

              if (playbackQueueRef.current.length > 0 || playingQueueRef.current) {
                drainPlaybackQueue();
              } else {
                finishAndResumeMainPodcast(ev.resume_hint_ms, controller);
              }
            },
          },
          controller.signal,
        );
      } catch {
        // An upstream AbortError is a failed stream unless we aborted this turn.
        if (!isCurrent()) return;
        setRetryPayload(payload);
        finishAndResumeMainPodcast(undefined, controller);
      }
    },
    [
      abortActiveSse,
      activeIndex,
      activeSegment,
      clearResumeTimer,
      drainPlaybackQueue,
      episodeId,
      finishAndResumeMainPodcast,
      language,
      manifest,
      pedagogyMode,
      setFsm,
      stopOutputPlayback,
    ],
  );

  const handleVoiceTranscript = useCallback(
    (rawText: string) => {
      clearCapTimer();
      transcriptDeliveredRef.current = true;
      if (cancelledByEscRef.current) {
        cancelledByEscRef.current = false;
        return;
      }
      const cleaned = (rawText || "").trim();
      if (cleaned.length < 2) {
        finishAndResumeMainPodcast();
        return;
      }
      void startInterruptQaStream(cleaned);
    },
    [clearCapTimer, finishAndResumeMainPodcast, startInterruptQaStream],
  );

  const recorder = useVoiceRecorder(handleVoiceTranscript, { enableAltV: true });

  const prepareListeningSession = useCallback(() => {
    clearResumeTimer();
    clearCapTimer();
    // Barge-in: abort any in-flight SSE or mentor audio immediately
    abortActiveSse();
    stopOutputPlayback();
    sentenceMapRef.current.clear();
    streamDoneRef.current = false;
    cancelledByEscRef.current = false;
    transcriptDeliveredRef.current = false;
    setRetryPayload(null);
    setTextOpen(false);
    resumeHintMsRef.current = null;
    resumeMsRef.current = Math.round(currentTimeSecRef.current * 1000);
    onPauseMainAudio();
    claimActivePlayback(interruptOwnerRef.current, stopAllInterrupt);
    setFsm("LISTENING");
  }, [
    abortActiveSse,
    clearCapTimer,
    clearResumeTimer,
    onPauseMainAudio,
    setFsm,
    stopAllInterrupt,
    stopOutputPlayback,
  ]);

  // Synchronize recorder.state transitions -> FSM & 30s hard recording cap
  const prevRecorderStateRef = useRef(recorder.state);
  useEffect(() => {
    const prev = prevRecorderStateRef.current;
    prevRecorderStateRef.current = recorder.state;

    if (recorder.state === "recording" && prev !== "recording") {
      clearCapTimer();
      capTimerRef.current = setTimeout(() => {
        if (mountedRef.current && fsmRef.current === "LISTENING") {
          recorder.stop();
        }
      }, MAX_INTERRUPT_RECORDING_MS);
      if (fsmRef.current !== "LISTENING") {
        const timer = setTimeout(() => {
          if (mountedRef.current && fsmRef.current !== "LISTENING") {
            prepareListeningSession();
          }
        }, 0);
        return () => clearTimeout(timer);
      }
    } else if (recorder.state === "transcribing") {
      clearCapTimer();
      const timer = setTimeout(() => {
        if (mountedRef.current) setFsm("TRANSCRIBING");
      }, 0);
      return () => clearTimeout(timer);
    } else if (recorder.state === "idle" && (prev === "recording" || prev === "transcribing")) {
      clearCapTimer();
      const timer = setTimeout(() => {
        if (!mountedRef.current) return;
        if (cancelledByEscRef.current) {
          cancelledByEscRef.current = false;
          releaseActivePlayback(interruptOwnerRef.current);
          setFsm("IDLE_OR_PLAYING");
        } else if (!transcriptDeliveredRef.current && !recorder.error && fsmRef.current === "LISTENING") {
          // Short accidental tap / empty capture -> resume cleanly
          finishAndResumeMainPodcast();
        }
      }, 0);
      return () => clearTimeout(timer);
    }
    return undefined;
  }, [
    clearCapTimer,
    finishAndResumeMainPodcast,
    prepareListeningSession,
    recorder,
    recorder.error,
    recorder.state,
    setFsm,
  ]);

  const cancelListening = useCallback(() => {
    cancelledByEscRef.current = true;
    clearCapTimer();
    recorder.stop();
    releaseActivePlayback(interruptOwnerRef.current);
    setFsm("IDLE_OR_PLAYING");
  }, [clearCapTimer, recorder, setFsm]);

  // Esc key handling (IME-safe) during LISTENING
  useEffect(() => {
    if (typeof window === "undefined") return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.defaultPrevented || isImeComposing(e)) return;
      if (e.key !== "Escape") return;
      if (fsmRef.current === "LISTENING") {
        e.preventDefault();
        cancelListening();
      } else if (
        fsmRef.current === "THINKING_AND_STREAMING" ||
        fsmRef.current === "SPEAKING_ANSWER" ||
        textOpen
      ) {
        e.preventDefault();
        finishAndResumeMainPodcast();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [cancelListening, finishAndResumeMainPodcast, textOpen]);

  const handleHoldPointerDown = useCallback(
    (event?: { button?: number; pointerType?: string }) => {
      if (event && event.pointerType === "mouse" && event.button !== 0) return;
      prepareListeningSession();
      recorder.handlePointerDown(event);
    },
    [prepareListeningSession, recorder],
  );

  const handleHoldPointerUp = useCallback(() => {
    recorder.handlePointerUp();
  }, [recorder]);

  const handleHoldPointerCancel = useCallback(() => {
    recorder.handlePointerCancel();
  }, [recorder]);

  const handleHoldClick = useCallback(() => {
    recorder.handleClick();
  }, [recorder]);

  const openTextAsk = useCallback(() => {
    clearResumeTimer();
    abortActiveSse();
    stopOutputPlayback();
    resumeHintMsRef.current = null;
    resumeMsRef.current = Math.round(currentTimeSecRef.current * 1000);
    onPauseMainAudio();
    claimActivePlayback(interruptOwnerRef.current, stopAllInterrupt);
    setRetryPayload(null);
    setFsm("IDLE_OR_PLAYING");
    setTextOpen(true);
  }, [abortActiveSse, clearResumeTimer, onPauseMainAudio, setFsm, stopAllInterrupt, stopOutputPlayback]);

  const controller = useMemo<AudioVoiceInterruptController>(
    () => ({
      handlePointerDown: handleHoldPointerDown,
      handlePointerUp: handleHoldPointerUp,
      handlePointerCancel: handleHoldPointerCancel,
      handleClick: handleHoldClick,
      openTextAsk,
    }),
    [
      handleHoldClick,
      handleHoldPointerCancel,
      handleHoldPointerDown,
      handleHoldPointerUp,
      openTextAsk,
    ],
  );

  useEffect(() => {
    onControllerReady?.(controller);
    return () => onControllerReady?.(null);
  }, [controller, onControllerReady]);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      stopAllInterrupt();
    };
  }, [stopAllInterrupt]);

  const handleSubmitTextQuestion = (e: FormEvent) => {
    e.preventDefault();
    const q = questionDraft.trim();
    if (!q) return;
    setQuestionDraft("");
    void startInterruptQaStream(q);
  };

  const showSideChatLane =
    fsmState !== "IDLE_OR_PLAYING" ||
    textOpen ||
    Boolean(retryPayload) ||
    Boolean(recorder.error);

  return (
    <div
      data-testid="audio-voice-interrupt-bar"
      data-interrupt-state={fsmState}
      className="space-y-2"
    >
      {!hideTrigger && (
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            data-testid="audio-interrupt-hold-btn"
            aria-pressed={fsmState === "LISTENING"}
            onPointerDown={handleHoldPointerDown}
            onPointerUp={handleHoldPointerUp}
            onPointerCancel={handleHoldPointerCancel}
            onClick={handleHoldClick}
            className="inline-flex min-h-[44px] items-center gap-2 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--secondary)] px-3 py-2 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-transparent forced-colors:focus-visible:outline-[Highlight] focus-visible:ring-2 focus-visible:ring-[var(--ring)]"
          >
            <Mic size={14} aria-hidden="true" className="text-[var(--primary)]" />
            <span>
              {fsmState === "LISTENING"
                ? t("m9Flow.audio.releaseToSend", { defaultValue: "松手发送提问" })
                : t("m9Flow.audio.holdToInterrupt", { defaultValue: "按住语音插话" })}
            </span>
          </button>
          <button
            type="button"
            data-testid="audio-interrupt-text-btn"
            onClick={openTextAsk}
            className="inline-flex min-h-[44px] items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-3 py-2 text-xs font-medium text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)]"
          >
            <span>{t("m9Flow.audio.typeQuestion", { defaultValue: "文字提问" })}</span>
          </button>
        </div>
      )}

      {showSideChatLane && (
        <div
          data-testid="audio-interrupt-lane"
          className="space-y-2 rounded-[var(--dt-radius-lg)] border border-dashed border-primary/40 bg-[var(--card)] p-3 text-xs text-[var(--foreground)]"
        >
          {fsmState === "LISTENING" && (
            <DockedComposerBanner
              tone="warning"
              title={
                <span className="inline-flex items-center gap-2">
                  <span
                    aria-hidden="true"
                    className="size-2 shrink-0 rounded-full bg-[var(--primary)] motion-safe:animate-pulse"
                  />
                  <span>
                    {t("m9Flow.audio.listeningHint", {
                      defaultValue: "正在聆听… 按 Esc 取消",
                    })}
                  </span>
                  <span className="font-mono tabular-nums text-[var(--muted-foreground)]">
                    {formatSec(recorder.elapsedSeconds)} / 00:30
                  </span>
                </span>
              }
              description={recorder.interimTranscript || undefined}
              secondaryAction={{
                label: t("m9Flow.audio.typeQuestion", { defaultValue: "文字提问" }),
                onClick: () => {
                  cancelListening();
                  openTextAsk();
                },
              }}
              onDismiss={cancelListening}
            />
          )}

          {fsmState === "TRANSCRIBING" && (
            <DockedComposerBanner
              tone="info"
              title={
                <span className="inline-flex items-center gap-2">
                  <Loader2 size={14} aria-hidden="true" className="motion-safe:animate-spin" />
                  <span>
                    {t("m9Flow.audio.transcribing", {
                      defaultValue: "正在识别语音…",
                    })}
                  </span>
                </span>
              }
              onDismiss={cancelListening}
            />
          )}

          {(fsmState === "THINKING_AND_STREAMING" ||
            fsmState === "SPEAKING_ANSWER" ||
            fsmState === "RESUMING") && (
            <div className="space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 font-medium text-[var(--primary)]">
                  {fsmState === "THINKING_AND_STREAMING" ? (
                    <Loader2 size={13} aria-hidden="true" className="motion-safe:animate-spin" />
                  ) : (
                    <Volume2 size={13} aria-hidden="true" />
                  )}
                  <span>
                    {fsmState === "THINKING_AND_STREAMING"
                      ? t("m9Flow.audio.thinking", { defaultValue: "导师正在核对原文…" })
                      : fsmState === "RESUMING"
                        ? t("m9Flow.audio.resumingPodcast", { defaultValue: "正在平滑续播…" })
                        : t("m9Flow.audio.speakingAnswer", { defaultValue: "导师解答中" })}
                  </span>
                </span>

                <div className="flex flex-wrap items-center gap-2">
                  {voiceDegraded && (
                    <span className="text-[var(--muted-foreground)]">
                      {ttsTierUsed === "browser_fallback"
                        ? t("m9Flow.audio.browserSpeechFallback", {
                            defaultValue: "内存负载较高，已自动切换浏览器朗读与字幕",
                          })
                        : t("m9Flow.audio.singleVoiceCue", {
                            defaultValue: "导师插话解答（1.07× 语速区分）",
                          })}
                    </span>
                  )}
                  <button
                    type="button"
                    data-testid="audio-interrupt-resume-btn"
                    onClick={() => finishAndResumeMainPodcast()}
                    className="inline-flex min-h-[32px] items-center gap-1 rounded-[var(--dt-radius-sm)] border border-[var(--border)] bg-[var(--secondary)] px-2.5 py-1 font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)]"
                  >
                    <Play size={12} aria-hidden="true" />
                    <span>{t("m9Flow.audio.resumeNow", { defaultValue: "回到原播客" })}</span>
                  </button>
                </div>
              </div>

              {answerDisplayText && (
                <div
                  data-testid="audio-interrupt-answer-text"
                  className="rounded-[var(--dt-radius-md)] bg-[var(--background)] px-3 py-2 text-sm leading-relaxed text-[var(--foreground)]"
                >
                  <InlineMathText text={answerDisplayText} inlineDisplayMath />
                </div>
              )}

              {citations.length > 0 && (
                <div className="flex flex-wrap items-center gap-2 text-[12.5px] text-[var(--muted-foreground)]">
                  {citations.map((cit, i) => (
                    <span key={`${cit.source_id ?? "src"}-${i}`}>
                      [{cit.source_id || `S${i + 1}`}]{" "}
                      {[cit.title, cit.page_or_timestamp].filter(Boolean).join(" · ")}
                    </span>
                  ))}
                </div>
              )}
            </div>
          )}

          {textOpen && fsmState === "IDLE_OR_PLAYING" && (
            <form
              onSubmit={handleSubmitTextQuestion}
              data-testid="audio-interrupt-text-form"
              className="flex flex-wrap items-center gap-2"
            >
              <input
                aria-label={t("m9Flow.audio.questionPlaceholder")}
                type="text"
                data-testid="audio-interrupt-text-input"
                value={questionDraft}
                onChange={(e) => setQuestionDraft(e.target.value)}
                placeholder={t("m9Flow.audio.questionPlaceholder", {
                  defaultValue: "输入关于当前片段的疑问…",
                })}
                className="min-w-0 flex-1 rounded-[var(--dt-radius-sm)] border border-[var(--input)] bg-[var(--background)] px-3 py-2 text-xs text-[var(--foreground)] placeholder:text-[var(--muted-foreground)] focus:outline-none focus:ring-2 focus:ring-[var(--ring)]"
              />
              <button
                type="submit"
                data-testid="audio-interrupt-text-submit"
                disabled={questionDraft.trim().length < 2}
                className="inline-flex min-h-[44px] items-center gap-1.5 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-3 py-2 text-xs font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:opacity-45"
              >
                <Send size={13} aria-hidden="true" />
                <span>{t("m9Flow.audio.sendQuestion", { defaultValue: "发送" })}</span>
              </button>
            </form>
          )}

          {(retryPayload || recorder.error) && (
            <DockedComposerBanner
              tone="danger"
              title={retryPayload ? t("m9Flow.audio.interrupted") : recorder.error || ""}
              primaryAction={retryPayload ? {
                label: t("Retry"),
                disabled: fsmState === "RESUMING",
                onClick: () => {
                  openTextAsk();
                  void startInterruptQaStream(retryPayload.question, retryPayload);
                },
              } : undefined}
              secondaryAction={{
                label: t("m9Flow.audio.typeQuestion", { defaultValue: "文字提问" }),
                onClick: () => {
                  if (retryPayload) setQuestionDraft(retryPayload.question);
                  recorder.clearError();
                  openTextAsk();
                },
              }}
              onDismiss={() => {
                setRetryPayload(null);
                recorder.clearError();
                if (fsmRef.current !== "IDLE_OR_PLAYING") {
                  finishAndResumeMainPodcast();
                }
              }}
            />
          )}
        </div>
      )}
    </div>
  );
}

export default AudioVoiceInterruptBar;
