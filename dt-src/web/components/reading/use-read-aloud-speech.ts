"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { readReadingAloudAudio } from "@/lib/reading-api";

type Playback = { audio: HTMLAudioElement; url: string; disposed: boolean };

// Chromium can return an empty voice list for the first few milliseconds.
function browserVoiceReady(signal: AbortSignal): boolean | Promise<boolean> {
  const synth = window.speechSynthesis;
  if (signal.aborted || !synth || !window.SpeechSynthesisUtterance) return false;
  if (!synth.getVoices || synth.getVoices().length > 0) return true;
  return new Promise<boolean>((resolve) => {
    const done = () => {
      synth.removeEventListener?.("voiceschanged", done);
      signal.removeEventListener("abort", done);
      window.clearTimeout(timer);
      resolve(!signal.aborted && synth.getVoices().length > 0);
    };
    const timer = window.setTimeout(done, 250);
    synth.addEventListener?.("voiceschanged", done);
    signal.addEventListener("abort", done, { once: true });
  });
}

/** Prefer configured speech. Without it, speak the verified passage locally. */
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
    async ({ materialId, locator, locale, fallbackText, ttsConfigured, onPlaybackError }: {
      materialId: string;
      locator: number;
      locale: string;
      fallbackText: string;
      ttsConfigured?: boolean;
      onPlaybackError?: () => void;
    }) => {
      cancel();
      const token = tokenRef.current;
      setSpeaking(false);
      const checkBrowser = async () => {
        if (!fallbackText.trim()) return false;
        const probe = new AbortController();
        pendingRef.current = probe;
        try {
          return await browserVoiceReady(probe.signal);
        } finally {
          if (pendingRef.current === probe) pendingRef.current = null;
        }
      };
      // Older servers omit the flag. Keep their original server-first order.
      const local = ttsConfigured === false && await checkBrowser();
      if (tokenRef.current !== token) return true;
      if (!local) {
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
        // No browser voice was found on the first pass; avoid a second wait.
        if (ttsConfigured === false) return false;
        const ready = await checkBrowser();
        if (tokenRef.current !== token) return true;
        if (!ready) return false;
      }
      const { prepareBrowserSpeech } = await import("@/lib/browser-math-speech");
      if (tokenRef.current !== token) return true;
      const spoken = await prepareBrowserSpeech(fallbackText, locale);
      if (tokenRef.current !== token) return true;
      if (!spoken.text.trim()) return false;
      const synth = window.speechSynthesis;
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
