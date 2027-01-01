"use client";

import { useEffect, useMemo } from "react";
import { Keyboard, Loader2, Mic, Square } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useVoiceRecorder } from "@/hooks/useVoiceRecorder";

export interface FeynmanVoiceInputProps {
  onAppendTranscript: (text: string) => void;
  disabled?: boolean;
}

function hasBrowserSpeechRecognition(): boolean {
  if (typeof window === "undefined") return false;
  const w = window as unknown as {
    SpeechRecognition?: unknown;
    webkitSpeechRecognition?: unknown;
  };
  return Boolean(w.SpeechRecognition || w.webkitSpeechRecognition);
}

function formatSeconds(totalSeconds: number): string {
  const mins = Math.floor(totalSeconds / 60);
  const secs = totalSeconds % 60;
  return `${mins}:${secs.toString().padStart(2, "0")}`;
}

/**
 * Voice dictation bar reusing Lucern's existing `/api/voice/stt` + `/api/voice/capabilities`.
 * Smoothly degrades to calm text-only input guidance with ZERO error alerts when STT is unconfigured.
 */
export function FeynmanVoiceInput({
  onAppendTranscript,
  disabled = false,
}: FeynmanVoiceInputProps) {
  const { t } = useTranslation();
  const recorder = useVoiceRecorder(onAppendTranscript, {
    enableAltV: false,
    disabled,
  });

  const browserSpeechSupported = useMemo(() => hasBrowserSpeechRecognition(), []);

  // Gracefully degrade without error when server STT is absent and browser dictation is unavailable
  const sttUnavailable =
    recorder.errorCode === "stt_not_configured" ||
    recorder.errorCode === "recording_unsupported" ||
    (recorder.capabilities !== null &&
      !recorder.capabilities.stt_configured &&
      !browserSpeechSupported);

  const isRecording = recorder.state === "recording";
  const isTranscribing = recorder.state === "transcribing";
  const { stop: stopRecording } = recorder;

  // Stop active microphone capture immediately when composer becomes disabled (e.g. submit in flight)
  useEffect(() => {
    if (disabled && isRecording) {
      stopRecording?.();
    }
  }, [disabled, isRecording, stopRecording]);

  if (sttUnavailable) {
    return (
      <div
        data-testid="feynman-voice-fallback-hint"
        className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--secondary)] px-2.5 py-1.5 text-xs text-[var(--muted-foreground)]"
      >
        <Keyboard size={13} aria-hidden="true" className="shrink-0" />
        <span>{t("feynmanRubric.voiceFallbackTextOnly")}</span>
      </div>
    );
  }

  return (
    <div className="flex flex-wrap items-center gap-2">
      <button
        type="button"
        data-testid="feynman-voice-toggle-btn"
        disabled={disabled || isTranscribing}
        onClick={recorder.handleClick}
        aria-pressed={isRecording}
        aria-description={isTranscribing ? undefined : isRecording
          ? t("feynmanRubric.voiceStopAria")
          : t("feynmanRubric.voiceStartAria")}
        className={`inline-flex min-h-8 items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-medium transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)] disabled:opacity-50 ${
          isRecording
            ? "border-[var(--destructive)] bg-[var(--background)] text-[var(--danger-text)]"
            : "border-[var(--border)] bg-[var(--card)] text-[var(--foreground)] hover:border-[var(--primary)] hover:text-[var(--primary)]"
        }`}
      >
        {isTranscribing ? (
          <Loader2
            size={13}
            aria-hidden="true"
            className="animate-spin motion-reduce:animate-none"
          />
        ) : isRecording ? (
          <Square size={12} aria-hidden="true" />
        ) : (
          <Mic size={13} aria-hidden="true" />
        )}
        <span>
          {isTranscribing
            ? t("feynmanRubric.voiceTranscribing")
            : isRecording
              ? t("feynmanRubric.voiceRecordingLabel", {
                  time: formatSeconds(recorder.elapsedSeconds),
                })
              : t("feynmanRubric.voiceStartBtn")}
        </span>
      </button>

      {isRecording && recorder.interimTranscript && (
        <span
          data-testid="feynman-voice-interim"
          className="max-w-xs truncate text-xs text-[var(--muted-foreground)]"
        >
          {recorder.interimTranscript}
        </span>
      )}

      {recorder.error &&
        recorder.errorCode !== "stt_not_configured" &&
        recorder.errorCode !== "recording_unsupported" && (
          <span
            role="status"
            data-testid="feynman-voice-notice"
            className="rounded-md bg-[var(--warning-surface)] px-2 py-0.5 text-xs text-[var(--warning-foreground)]"
          >
            {recorder.error}
          </span>
        )}
    </div>
  );
}
