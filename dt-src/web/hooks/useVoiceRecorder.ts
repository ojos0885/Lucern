"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { apiFetch, apiUrl } from "@/lib/api";
import { isImeComposing } from "@/lib/composer-keyboard";
import { stripAudioMimeParameters } from "@/lib/voice-mime";
import {
  getCachedVoiceCapabilities,
  getStaleVoiceCapabilities,
  prewarmVoiceCapabilities,
} from "@/features/pedagogy/store/voice-capabilities-store";
import type { VoiceCapabilitiesResponse } from "@/features/pedagogy/model/types";

export type RecorderState = "idle" | "recording" | "transcribing";

export type VoiceErrorCode =
  | "mic_denied"
  | "mic_unavailable"
  | "stt_network"
  | "stt_quota"
  | "stt_not_configured"
  | "recording_unsupported"
  | "browser_dictation_failed"
  | "transcription_failed";

export interface UseVoiceRecorderOptions {
  enableAltV?: boolean;
  disabled?: boolean;
}

const HOLD_THRESHOLD_MS = 250;
const MAX_RECORDING_MS = 180_000;
const COLD_CAPABILITIES_WAIT_MS = 25;

interface BrowserSpeechRecognitionResult {
  isFinal: boolean;
  0?: { transcript?: string };
}

interface BrowserSpeechRecognition {
  continuous: boolean;
  interimResults: boolean;
  lang: string;
  onresult: ((ev: { resultIndex: number; results: ArrayLike<BrowserSpeechRecognitionResult> }) => void) | null;
  onerror: ((ev: { error?: string }) => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
}

type SpeechRecognitionCtor = new () => BrowserSpeechRecognition;

function browserSpeechCtor(): SpeechRecognitionCtor | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as {
    SpeechRecognition?: SpeechRecognitionCtor;
    webkitSpeechRecognition?: SpeechRecognitionCtor;
  };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

class SttHttpError extends Error {
  code: VoiceErrorCode;
  status: number;

  constructor(code: VoiceErrorCode, status: number, message: string) {
    super(message);
    this.code = code;
    this.status = status;
  }
}

const VOICE_ERROR_KEYS: Record<Exclude<VoiceErrorCode, "transcription_failed" | "browser_dictation_failed">, string> = {
  mic_denied: "voice.error.micDenied",
  mic_unavailable: "voice.error.micUnavailable",
  stt_network: "voice.error.browserNetwork",
  stt_quota: "voice.error.sttQuota",
  stt_not_configured: "voice.error.sttNotConfigured",
  recording_unsupported: "voice.error.recordingUnsupported",
};

function translateError(
  t: (key: string, opts?: Record<string, unknown>) => string,
  code: VoiceErrorCode,
  detail?: { reason?: string; status?: number; serverMessage?: string },
): string {
  if (code === "browser_dictation_failed") {
    return t("voice.error.browserDictationFailed", { reason: detail?.reason || "unknown" });
  }
  if (code === "transcription_failed") {
    if (detail?.serverMessage) return detail.serverMessage;
    return detail?.status
      ? t("voice.error.transcriptionFailed", { status: detail.status })
      : t("voice.error.transcriptionFailedGeneric");
  }
  return t(VOICE_ERROR_KEYS[code]);
}

/**
 * Microphone capture -> backend STT transcription with pre-warmed capabilities (<40ms start),
 * live interim transcripts, tap/hold + Alt+V (with IME guard), and typed i18n errors.
 */
export function useVoiceRecorder(
  onTranscript: (text: string) => void,
  options?: UseVoiceRecorderOptions,
) {
  const { t } = useTranslation();
  const [state, setState] = useState<RecorderState>("idle");
  const [error, setError] = useState<string | null>(null);
  const [errorCode, setErrorCode] = useState<VoiceErrorCode | null>(null);
  const [interimTranscript, setInterimTranscript] = useState("");
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [capabilities, setCapabilities] = useState<VoiceCapabilitiesResponse | null>(
    () => getCachedVoiceCapabilities(),
  );

  const stateRef = useRef<RecorderState>("idle");
  stateRef.current = state;

  const recorderRef = useRef<MediaRecorder | null>(null);
  const recognitionRef = useRef<BrowserSpeechRecognition | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const streamRef = useRef<MediaStream | null>(null);
  const startingRef = useRef(false);
  const mountedRef = useRef(true);
  const maxDurationTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const elapsedTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const pressStartTimeRef = useRef(0);
  const pressWasIdleRef = useRef(false);
  const suppressClickRef = useRef(false);
  const altVHeldRef = useRef(false);
  const isComposingRef = useRef(false);

  const onTranscriptRef = useRef(onTranscript);
  onTranscriptRef.current = onTranscript;
  const tRef = useRef(t);
  tRef.current = t;
  const disabledRef = useRef(Boolean(options?.disabled));
  disabledRef.current = Boolean(options?.disabled);

  const setTypedError = useCallback(
    (
      code: VoiceErrorCode,
      detail?: { reason?: string; status?: number; serverMessage?: string },
    ) => {
      if (!mountedRef.current) return;
      setErrorCode(code);
      setError(translateError(tRef.current, code, detail));
    },
    [],
  );

  const clearError = useCallback(() => {
    setError(null);
    setErrorCode(null);
  }, []);

  const clearTimers = useCallback(() => {
    if (maxDurationTimerRef.current) {
      clearTimeout(maxDurationTimerRef.current);
      maxDurationTimerRef.current = null;
    }
    if (elapsedTimerRef.current) {
      clearInterval(elapsedTimerRef.current);
      elapsedTimerRef.current = null;
    }
  }, []);

  const startElapsedClock = useCallback(() => {
    clearTimers();
    setElapsedSeconds(0);
    const startedAt = Date.now();
    elapsedTimerRef.current = setInterval(() => {
      if (!mountedRef.current) return;
      setElapsedSeconds(Math.floor((Date.now() - startedAt) / 1000));
    }, 1000);
  }, [clearTimers]);

  const releaseStream = useCallback(() => {
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
  }, []);

  const stopBrowserRecognition = useCallback(() => {
    const rec = recognitionRef.current;
    recognitionRef.current = null;
    setInterimTranscript("");
    clearTimers();
    if (rec) {
      rec.onresult = null;
      rec.onerror = null;
      rec.onend = null;
      try {
        rec.stop();
      } catch {
        /* ignore */
      }
    }
  }, [clearTimers]);

  const startBrowserRecognition = useCallback(
    (SpeechCtor: SpeechRecognitionCtor) => {
      try {
        const rec = new SpeechCtor();
        rec.continuous = true;
        rec.interimResults = true;
        rec.lang =
          typeof document !== "undefined" &&
          document.documentElement.lang?.toLowerCase().startsWith("en")
            ? "en-US"
            : "zh-CN";
        rec.onresult = (ev) => {
          let finalSpoken = "";
          let interimSpoken = "";
          for (let i = ev.resultIndex; i < ev.results.length; i += 1) {
            const item = ev.results[i];
            const piece = item?.[0]?.transcript ?? "";
            if (!piece) continue;
            if (item?.isFinal) {
              finalSpoken += piece;
            } else {
              interimSpoken += piece;
            }
          }
          if (mountedRef.current) {
            setInterimTranscript(interimSpoken.trim());
          }
          if (finalSpoken.trim()) {
            onTranscriptRef.current(finalSpoken.trim());
          }
        };
        rec.onerror = (ev) => {
          if (ev.error === "not-allowed" || ev.error === "service-not-allowed") {
            setTypedError("mic_denied");
          } else if (ev.error === "audio-capture") {
            setTypedError("mic_unavailable");
          } else if (ev.error === "network") {
            setTypedError("stt_network");
          } else if (ev.error && ev.error !== "no-speech" && ev.error !== "aborted") {
            setTypedError("browser_dictation_failed", { reason: ev.error });
          }
          stopBrowserRecognition();
          if (mountedRef.current) {
            stateRef.current = "idle";
            setState("idle");
          }
        };
        rec.onend = () => {
          recognitionRef.current = null;
          clearTimers();
          if (mountedRef.current) {
            setInterimTranscript("");
            stateRef.current = "idle";
            setState("idle");
          }
        };
        rec.start();
        recognitionRef.current = rec;
        stateRef.current = "recording";
        setState("recording");
        startElapsedClock();
        return true;
      } catch {
        return false;
      }
    },
    [clearTimers, setTypedError, startElapsedClock, stopBrowserRecognition],
  );

  const prewarm = useCallback(() => {
    void prewarmVoiceCapabilities().then((caps) => {
      if (caps && mountedRef.current) {
        setCapabilities(caps);
      }
    });
  }, []);

  useEffect(() => {
    // Avoid queuing an optional three-second probe behind desktop startup.
    // Hover, focus and start() can still request capabilities immediately.
    const delay = "deeptutorDesktop" in window ? 6_000 - performance.now() : 0;
    if (delay > 0) {
      const timer = window.setTimeout(prewarm, delay);
      return () => window.clearTimeout(timer);
    }
    prewarm();
  }, [prewarm]);

  const stop = useCallback(() => {
    startingRef.current = false;
    clearTimers();
    if (recognitionRef.current) {
      stopBrowserRecognition();
      stateRef.current = "idle";
      setState("idle");
      return;
    }
    const recorder = recorderRef.current;
    if (recorder && recorder.state !== "inactive") {
      recorder.stop(); // fires onstop -> transcribe
    } else if (stateRef.current === "recording") {
      stateRef.current = "idle";
      setState("idle");
    }
  }, [clearTimers, stopBrowserRecognition]);

  const start = useCallback(async () => {
    if (stateRef.current !== "idle" || startingRef.current || disabledRef.current) return;
    startingRef.current = true;
    setError(null);
    setErrorCode(null);
    setInterimTranscript("");

    try {
      // Zero-blocking capability resolution (<40ms guarantee).
      let resolvedCaps = getCachedVoiceCapabilities();
      if (!resolvedCaps) {
        const stale = getStaleVoiceCapabilities();
        if (stale) {
          resolvedCaps = stale;
          prewarm();
        } else {
          resolvedCaps = await Promise.race<VoiceCapabilitiesResponse | null>([
            prewarmVoiceCapabilities(),
            new Promise<null>((resolve) =>
              setTimeout(() => resolve(null), COLD_CAPABILITIES_WAIT_MS),
            ),
          ]);
        }
      }
      if (resolvedCaps && mountedRef.current) {
        setCapabilities(resolvedCaps);
      }
      if (!mountedRef.current || !startingRef.current) return;

      const serverSttReady = Boolean(resolvedCaps?.stt_configured);

      if (!serverSttReady) {
        const SpeechCtor = browserSpeechCtor();
        if (SpeechCtor && startBrowserRecognition(SpeechCtor)) {
          return;
        }
        setTypedError("stt_not_configured");
        return;
      }

      if (
        typeof navigator === "undefined" ||
        !navigator.mediaDevices?.getUserMedia ||
        typeof MediaRecorder === "undefined"
      ) {
        const SpeechCtor = browserSpeechCtor();
        if (SpeechCtor && startBrowserRecognition(SpeechCtor)) return;
        setTypedError("recording_unsupported");
        return;
      }

      let stream: MediaStream;
      try {
        stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      } catch (err) {
        if (
          err instanceof DOMException &&
          (err.name === "NotFoundError" || err.name === "DevicesNotFoundError")
        ) {
          setTypedError("mic_unavailable");
        } else {
          setTypedError("mic_denied");
        }
        return;
      }

      if (!mountedRef.current || !startingRef.current) {
        stream.getTracks().forEach((track) => track.stop());
        return;
      }

      streamRef.current = stream;
      const recorder = new MediaRecorder(stream);
      chunksRef.current = [];
      recorder.ondataavailable = (event) => {
        if (event.data && event.data.size > 0) chunksRef.current.push(event.data);
      };
      recorder.onstop = async () => {
        clearTimers();
        const mimeType = stripAudioMimeParameters(recorder.mimeType);
        releaseStream();
        const blob = new Blob(chunksRef.current, { type: mimeType });
        chunksRef.current = [];
        if (!blob.size || !mountedRef.current) {
          if (mountedRef.current) {
            stateRef.current = "idle";
            setState("idle");
          }
          return;
        }
        stateRef.current = "transcribing";
        setState("transcribing");
        try {
          const ext = mimeType.includes("ogg")
            ? "ogg"
            : mimeType.includes("mp4")
              ? "mp4"
              : "webm";
          const form = new FormData();
          form.append("file", blob, `recording.${ext}`);
          const resp = await apiFetch(apiUrl("/api/voice/stt"), {
            method: "POST",
            body: form,
          });
          if (!resp.ok) {
            const detail = (await resp.json().catch(() => null)) as {
              detail?: string;
            } | null;
            if (resp.status === 429) {
              throw new SttHttpError(
                "stt_quota",
                resp.status,
                detail?.detail || "",
              );
            }
            throw new SttHttpError(
              "transcription_failed",
              resp.status,
              detail?.detail || "",
            );
          }
          const data = (await resp.json()) as { text?: string };
          const text = (data.text || "").trim();
          if (mountedRef.current && text) onTranscriptRef.current(text);
        } catch (err) {
          if (mountedRef.current) {
            if (err instanceof SttHttpError) {
              setTypedError(err.code, {
                status: err.status,
                serverMessage: err.message || undefined,
              });
            } else {
              setTypedError("transcription_failed", {
                serverMessage: err instanceof Error ? err.message : undefined,
              });
            }
          }
        } finally {
          if (mountedRef.current) {
            stateRef.current = "idle";
            setState("idle");
          }
        }
      };

      recorder.start();
      recorderRef.current = recorder;
      stateRef.current = "recording";
      setState("recording");
      startElapsedClock();
      maxDurationTimerRef.current = setTimeout(() => {
        if (mountedRef.current && stateRef.current === "recording") {
          stop();
        }
      }, MAX_RECORDING_MS);
    } finally {
      startingRef.current = false;
    }
  }, [
    clearTimers,
    prewarm,
    releaseStream,
    setTypedError,
    startBrowserRecognition,
    startElapsedClock,
    stop,
  ]);

  const toggle = useCallback(() => {
    if (stateRef.current === "recording") stop();
    else if (stateRef.current === "idle") void start();
  }, [start, stop]);

  const pressStart = useCallback(() => {
    if (disabledRef.current || stateRef.current === "transcribing") return;
    if (stateRef.current === "idle") {
      pressWasIdleRef.current = true;
      pressStartTimeRef.current = Date.now();
      void start();
    } else if (stateRef.current === "recording") {
      pressWasIdleRef.current = false;
      pressStartTimeRef.current = Date.now();
    }
  }, [start]);

  const pressEnd = useCallback(() => {
    if (pressStartTimeRef.current === 0) return;
    const elapsed = Date.now() - pressStartTimeRef.current;
    pressStartTimeRef.current = 0;
    suppressClickRef.current = true;
    setTimeout(() => {
      suppressClickRef.current = false;
    }, 0);

    if (!pressWasIdleRef.current) {
      stop();
    } else if (elapsed >= HOLD_THRESHOLD_MS) {
      stop();
    }
  }, [stop]);

  const handlePointerDown = useCallback(
    (event?: { button?: number; pointerType?: string }) => {
      if (event && event.pointerType === "mouse" && event.button !== 0) return;
      pressStart();
    },
    [pressStart],
  );

  const handlePointerUp = useCallback(() => {
    pressEnd();
  }, [pressEnd]);

  const handlePointerCancel = useCallback(() => {
    if (pressStartTimeRef.current === 0) return;
    const elapsed = Date.now() - pressStartTimeRef.current;
    pressStartTimeRef.current = 0;
    if (pressWasIdleRef.current && elapsed >= HOLD_THRESHOLD_MS) {
      stop();
    }
  }, [stop]);

  const handleClick = useCallback(() => {
    if (suppressClickRef.current) {
      suppressClickRef.current = false;
      return;
    }
    toggle();
  }, [toggle]);

  // Global Alt+V shortcut with CJK IME composition guard (tap toggles, hold >=250ms stops on release).
  const enableAltV = Boolean(options?.enableAltV);
  useEffect(() => {
    if (!enableAltV || typeof window === "undefined") return;

    const onCompositionStart = () => {
      isComposingRef.current = true;
    };
    const onCompositionEnd = () => {
      setTimeout(() => {
        isComposingRef.current = false;
      }, 0);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (disabledRef.current || event.defaultPrevented) return;
      if (
        !event.altKey ||
        event.ctrlKey ||
        event.metaKey ||
        event.shiftKey ||
        event.key.toLowerCase() !== "v"
      ) {
        return;
      }
      if (isImeComposing(event, isComposingRef.current)) return;
      event.preventDefault();
      if (event.repeat) return;
      altVHeldRef.current = true;
      pressStart();
    };
    const onKeyUp = (event: KeyboardEvent) => {
      if (!altVHeldRef.current) return;
      if (event.key.toLowerCase() !== "v" && event.key !== "Alt") return;
      altVHeldRef.current = false;
      if (isImeComposing(event, isComposingRef.current)) return;
      event.preventDefault();
      pressEnd();
    };
    const onBlur = () => {
      altVHeldRef.current = false;
    };

    window.addEventListener("compositionstart", onCompositionStart, true);
    window.addEventListener("compositionend", onCompositionEnd, true);
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("keyup", onKeyUp);
    window.addEventListener("blur", onBlur);

    return () => {
      window.removeEventListener("compositionstart", onCompositionStart, true);
      window.removeEventListener("compositionend", onCompositionEnd, true);
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("keyup", onKeyUp);
      window.removeEventListener("blur", onBlur);
    };
  }, [enableAltV, pressEnd, pressStart]);

  // Stop the mic if the component unmounts mid-recording.
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      startingRef.current = false;
      clearTimers();
      stopBrowserRecognition();
      const recorder = recorderRef.current;
      if (recorder) {
        recorder.ondataavailable = null;
        recorder.onstop = null;
        if (recorder.state !== "inactive") recorder.stop();
      }
      streamRef.current?.getTracks().forEach((track) => track.stop());
    };
  }, [clearTimers, stopBrowserRecognition]);

  return {
    state,
    error,
    errorCode,
    interimTranscript,
    elapsedSeconds,
    capabilities,
    toggle,
    start,
    stop,
    clearError,
    prewarm,
    handlePointerDown,
    handlePointerUp,
    handlePointerCancel,
    handleClick,
  };
}
