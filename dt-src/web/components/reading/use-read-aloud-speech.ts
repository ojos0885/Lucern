"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { readReadingAloudAudio } from "@/lib/reading-api";

type Playback = { audio: HTMLAudioElement; url: string; disposed: boolean };

/** Play verified server speech, falling back to browser speech when unavailable. */
export function useReadAloudSpeech() {
  const [speaking, setSpeaking] = useState(false);
  const tokenRef = useRef(0);
  const playbackRef = useRef<Playback | null>(null);

  const disposeAudio = useCallback((playback = playbackRef.current) => {
    if (!playback) return;
    if (!playback.disposed) {
      playback.disposed = true;
      playback.audio.onended = null;
      playback.audio.onerror = null;
      playback.audio.pause();
      URL.revokeObjectURL(playback.url);
    }
    if (playbackRef.current === playback) playbackRef.current = null;
  }, []);

  const stop = useCallback(() => {
    tokenRef.current += 1;
    disposeAudio();
    window.speechSynthesis?.cancel();
    setSpeaking(false);
  }, [disposeAudio]);

  useEffect(() => () => {
    tokenRef.current += 1;
    disposeAudio();
    window.speechSynthesis?.cancel();
  }, [disposeAudio]);

  const speak = useCallback(
    async ({ materialId, locator, locale, fallbackText, onPlaybackError }: {
      materialId: string;
      locator: number;
      locale: string;
      fallbackText: string;
      onPlaybackError?: () => void;
    }) => {
      const token = ++tokenRef.current;
      disposeAudio();
      window.speechSynthesis?.cancel();
      setSpeaking(false);
      let playback: Playback | null = null;
      try {
        const blob = await readReadingAloudAudio(materialId, { locator });
        if (tokenRef.current !== token || !blob.size) return false;
        const url = URL.createObjectURL(blob);
        const audio = new Audio(url);
        playback = { audio, url, disposed: false };
        playbackRef.current = playback;
        const finished = () => {
          disposeAudio(playback);
          if (tokenRef.current === token) setSpeaking(false);
        };
        audio.onended = finished;
        audio.onerror = finished;
        await audio.play();
        if (tokenRef.current !== token) {
          disposeAudio(playback);
          return true;
        }
        if (!playback.disposed) setSpeaking(true);
        return true;
      } catch {
        disposeAudio(playback);
        if (tokenRef.current !== token) return true;
      }

      if (!("speechSynthesis" in window) || !fallbackText.trim()) return false;
      const { prepareBrowserSpeech } = await import("@/lib/browser-math-speech");
      const spoken = await prepareBrowserSpeech(fallbackText, locale);
      if (tokenRef.current !== token) return true;
      if (!spoken.text.trim()) return false;
      const synth = window.speechSynthesis;
      if (typeof synth.getVoices === "function" && synth.getVoices().length === 0) {
        await new Promise<void>((resolve) => {
          let settled = false;
          const done = () => {
            if (settled) return;
            settled = true;
            synth.removeEventListener?.("voiceschanged", done);
            window.clearTimeout(timer);
            resolve();
          };
          const timer = window.setTimeout(done, 250);
          synth.addEventListener?.("voiceschanged", done);
        });
        if (tokenRef.current !== token) return true;
        if (synth.getVoices().length === 0) return false;
      }
      const utterance = new SpeechSynthesisUtterance(spoken.text);
      utterance.lang = locale;
      utterance.onend = () => {
        if (tokenRef.current === token) setSpeaking(false);
      };
      utterance.onerror = (event) => {
        if (tokenRef.current === token) {
          setSpeaking(false);
          const errorCode = (event as { error?: string } | undefined)?.error;
          if (errorCode !== "canceled" && errorCode !== "interrupted") {
            onPlaybackError?.();
          }
        }
      };
      synth.speak(utterance);
      setSpeaking(true);
      return true;
    },
    [disposeAudio],
  );

  return { speak, speaking, stop };
}
