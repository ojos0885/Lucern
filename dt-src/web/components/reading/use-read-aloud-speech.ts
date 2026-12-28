"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { readReadingAloudAudio } from "@/lib/reading-api";

type Playback = { audio: HTMLAudioElement; url: string; disposed: boolean };

/** Play verified server speech, falling back to browser speech when unavailable. */
export function useReadAloudSpeech() {
  const [speaking, setSpeaking] = useState(false);
  const tokenRef = useRef(0);
  const pendingRef = useRef<AbortController | null>(null);
  const browserRef = useRef<(() => void) | null>(null);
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

  const cancel = useCallback(() => {
    tokenRef.current += 1;
    pendingRef.current?.abort();
    pendingRef.current = null;
    disposeAudio();
    if (browserRef.current) {
      browserRef.current();
      window.speechSynthesis?.cancel();
    }
  }, [disposeAudio]);

  const stop = useCallback(() => {
    cancel();
    setSpeaking(false);
  }, [cancel]);

  useEffect(() => cancel, [cancel]);

  const speak = useCallback(
    async ({ materialId, locator, locale, fallbackText, onPlaybackError }: {
      materialId: string;
      locator: number;
      locale: string;
      fallbackText: string;
      onPlaybackError?: () => void;
    }) => {
      cancel();
      const token = tokenRef.current;
      setSpeaking(false);
      let playback: Playback | null = null;
      const request = new AbortController();
      pendingRef.current = request;
      // The server stops synthesis after 8 s. Bound the full download too.
      const timer = window.setTimeout(() => request.abort(), 10_000);
      const interrupted = new Promise<never>((_, reject) => {
        request.signal.addEventListener("abort", () => reject(request.signal.reason), { once: true });
      });
      try {
        const blob = await Promise.race([
          readReadingAloudAudio(materialId, { locator }, request.signal),
          interrupted,
        ]);
        if (tokenRef.current !== token) return true;
        if (!blob.size) throw new Error("Empty speech audio");
        const audio = new Audio();
        const url = URL.createObjectURL(blob);
        playback = { audio, url, disposed: false };
        playbackRef.current = playback;
        const finished = () => {
          disposeAudio(playback);
          if (tokenRef.current === token) setSpeaking(false);
        };
        audio.src = url;
        audio.onended = finished;
        let playing = false;
        audio.onerror = () => {
          finished();
          if (playing && tokenRef.current === token) onPlaybackError?.();
        };
        // play() can remain pending if the host loses its playback device.
        await Promise.race([audio.play(), interrupted]);
        if (tokenRef.current !== token) {
          disposeAudio(playback);
          return true;
        }
        if (playback.disposed) return false;
        playing = true;
        setSpeaking(true);
        return true;
      } catch {
        disposeAudio(playback);
        if (tokenRef.current !== token) return true;
      } finally {
        window.clearTimeout(timer);
        if (pendingRef.current === request) pendingRef.current = null;
      }

      if (!window.speechSynthesis || !window.SpeechSynthesisUtterance || !fallbackText.trim()) {
        return false;
      }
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
      let watchdog: number;
      const clear = () => {
        window.clearTimeout(watchdog);
        utterance.onstart = utterance.onend = utterance.onerror = null;
        browserRef.current = null;
      };
      const finish = (failed: boolean) => {
        if (tokenRef.current !== token || browserRef.current !== clear) return;
        clear();
        setSpeaking(false);
        if (failed) onPlaybackError?.();
      };
      // Some Electron speech engines accept an utterance but never start it.
      // A second failure mode is a lost end event after successful playback.
      let started = false;
      browserRef.current = clear;
      utterance.onstart = () => { started = true; };
      const checkProgress = () => {
        if (tokenRef.current !== token || browserRef.current !== clear) return;
        if (synth.speaking) {
          started = true;
          watchdog = window.setTimeout(checkProgress, 2_000);
        } else {
          finish(!started);
          if (!started) synth.cancel();
        }
      };
      utterance.onend = () => {
        finish(false);
      };
      utterance.onerror = (event) => {
        finish(event?.error !== "canceled" && event?.error !== "interrupted");
      };
      watchdog = window.setTimeout(checkProgress, 4_000);
      setSpeaking(true);
      try {
        synth.speak(utterance);
      } catch {
        finish(true);
      }
      return true;
    },
    [cancel, disposeAudio],
  );

  return { speak, speaking, stop };
}
