"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { transcribeLectureWavChunk } from "../api";
import type { LectureSegment } from "@/lib/learning-browser";

const TARGET_SAMPLE_RATE = 16000;
const WINDOW_SAMPLES = TARGET_SAMPLE_RATE * 10; // 10.0s window
const OVERLAP_SAMPLES = Math.floor(TARGET_SAMPLE_RATE * 1.5); // 1.5s overlap
const VALLEY_MIN = Math.floor(TARGET_SAMPLE_RATE * 7.5);
const VALLEY_MAX = Math.floor(TARGET_SAMPLE_RATE * 10.5);
const MAX_IN_FLIGHT = 2;
const MAX_QUEUED = 6;
const VOICE_RMS_THRESHOLD = 0.008;
const SILENCE_DIAG_SECONDS = 6;

function resampleFloatToInt16(input: Float32Array, inputRate: number): Int16Array {
  if (input.length === 0) return new Int16Array(0);
  if (inputRate === TARGET_SAMPLE_RATE) {
    const out = new Int16Array(input.length);
    for (let i = 0; i < input.length; i += 1) {
      const s = Math.max(-1, Math.min(1, input[i]));
      out[i] = s < 0 ? Math.round(s * 0x8000) : Math.round(s * 0x7fff);
    }
    return out;
  }
  const ratio = inputRate / TARGET_SAMPLE_RATE;
  const outLen = Math.max(1, Math.floor(input.length / ratio));
  const out = new Int16Array(outLen);
  for (let i = 0; i < outLen; i += 1) {
    const pos = i * ratio;
    const idx = Math.floor(pos);
    const frac = pos - idx;
    const s0 = input[idx] ?? 0;
    const s1 = input[Math.min(input.length - 1, idx + 1)] ?? s0;
    const sample = Math.max(-1, Math.min(1, s0 + (s1 - s0) * frac));
    out[i] = sample < 0 ? Math.round(sample * 0x8000) : Math.round(sample * 0x7fff);
  }
  return out;
}

function findValley(samples: Int16Array): number {
  const total = samples.length;
  const win = Math.floor((TARGET_SAMPLE_RATE * 80) / 1000);
  const lo = Math.max(0, Math.min(total - win, VALLEY_MIN));
  const hi = Math.max(lo, Math.min(total - win, VALLEY_MAX));
  if (hi <= lo || total < win) return Math.min(total, WINDOW_SAMPLES);
  let bestPos = hi;
  let bestRms = Number.POSITIVE_INFINITY;
  const step = Math.max(1, Math.floor(win / 2));
  for (let pos = lo; pos <= hi; pos += step) {
    let sumSq = 0;
    for (let j = 0; j < win; j += 1) {
      const norm = samples[pos + j] / 32768;
      sumSq += norm * norm;
    }
    const rms = Math.sqrt(sumSq / win);
    if (rms < bestRms) {
      bestRms = rms;
      bestPos = pos + Math.floor(win / 2);
    }
  }
  return bestPos;
}

function hasVoicedAudio(samples: Int16Array): { voiced: boolean; silentAllZero: boolean } {
  const frameLen = Math.floor((TARGET_SAMPLE_RATE * 40) / 1000);
  let voicedFrames = 0;
  let maxAbs = 0;
  for (let off = 0; off + frameLen <= samples.length; off += frameLen) {
    let sumSq = 0;
    for (let i = 0; i < frameLen; i += 1) {
      const a = Math.abs(samples[off + i]);
      if (a > maxAbs) maxAbs = a;
      const s = samples[off + i] / 32768;
      sumSq += s * s;
    }
    if (Math.sqrt(sumSq / frameLen) >= VOICE_RMS_THRESHOLD) voicedFrames += 1;
  }
  return { voiced: voicedFrames * 40 >= 400, silentAllZero: maxAbs === 0 };
}

function encodeWavBlob(samples: Int16Array): Blob {
  const dataBytes = samples.length * 2;
  const buffer = new ArrayBuffer(44 + dataBytes);
  const view = new DataView(buffer);
  const writeStr = (off: number, s: string) => {
    for (let i = 0; i < s.length; i += 1) view.setUint8(off + i, s.charCodeAt(i));
  };
  writeStr(0, "RIFF");
  view.setUint32(4, 36 + dataBytes, true);
  writeStr(8, "WAVE");
  writeStr(12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, TARGET_SAMPLE_RATE, true);
  view.setUint32(28, TARGET_SAMPLE_RATE * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  writeStr(36, "data");
  view.setUint32(40, dataBytes, true);
  new Int16Array(buffer, 44, samples.length).set(samples);
  return new Blob([buffer], { type: "audio/wav" });
}

export interface UseLiveAudioAsrOptions {
  enabled: boolean;
  /** D-VID-1: Default Tier 1 single-tab capture; Tier 2 loopback requires explicit user opt-in. */
  allowLoopbackFallback: boolean;
  language: string;
  workspaceId?: string;
  materialId?: string;
  playing: boolean;
  getCurrentSeconds: () => number;
  armCapture: (mode: "tab" | "loopback") => Promise<boolean>;
  onSegments: (segments: LectureSegment[]) => void;
  onStatus: (status: string) => void;
}

export function useLiveAudioAsr({
  enabled,
  allowLoopbackFallback,
  language,
  workspaceId,
  materialId,
  playing,
  getCurrentSeconds,
  armCapture,
  onSegments,
  onStatus,
}: UseLiveAudioAsrOptions) {
  const { t } = useTranslation();
  const [activeBusy, setActiveBusy] = useState(false);
  const [activeTier, setActiveTier] = useState<"idle" | "tier1_tab" | "tier2_loopback">("idle");
  const [activeSilentWarning, setActiveSilentWarning] = useState(false);

  // A capture belongs to one source and permission grant. Discard status
  // from the old source before displaying the next capture's controls.
  const [capture, setCapture] = useState({ enabled, workspaceId, materialId, language, allowLoopbackFallback });
  if (
    capture.enabled !== enabled || capture.workspaceId !== workspaceId ||
    capture.materialId !== materialId || capture.language !== language ||
    capture.allowLoopbackFallback !== allowLoopbackFallback
  ) {
    setCapture({ enabled, workspaceId, materialId, language, allowLoopbackFallback });
    setActiveBusy(false);
    setActiveTier("idle");
    setActiveSilentWarning(false);
  }

  const playingRef = useRef(playing);
  const getSecRef = useRef(getCurrentSeconds);
  const onSegmentsRef = useRef(onSegments);
  const onStatusRef = useRef(onStatus);

  useEffect(() => {
    playingRef.current = playing;
    getSecRef.current = getCurrentSeconds;
    onSegmentsRef.current = onSegments;
    onStatusRef.current = onStatus;
  });

  const stopResources = useCallback(
    (ctx: AudioContext | null, stream: MediaStream | null, node: ScriptProcessorNode | null) => {
      try {
        node?.disconnect();
      } catch {}
      try {
        stream?.getTracks().forEach((t) => t.stop());
      } catch {}
      try {
        void ctx?.close();
      } catch {}
    },
    [],
  );

  useEffect(() => {
    if (!enabled) {
      return;
    }

    const controller = new AbortController();
    let cancelled = false;
    let audioCtx: AudioContext | null = null;
    let mediaStream: MediaStream | null = null;
    let processor: ScriptProcessorNode | null = null;

    let ring = new Int16Array(0);
    let ringStartSec = getSecRef.current();
    let consecutiveZeroSec = 0;

    const queue: Array<{ blob: Blob; startSec: number }> = [];
    let inFlight = 0;

    const pumpQueue = () => {
      while (!cancelled && inFlight < MAX_IN_FLIGHT && queue.length > 0) {
        const next = queue.shift();
        if (!next) break;
        inFlight += 1;
        setActiveBusy(true);
        void transcribeLectureWavChunk({
          wavBlob: next.blob,
          signal: controller.signal,
          startSeconds: next.startSec,
          language,
          workspaceId,
          materialId,
        })
          .then((res) => {
            if (cancelled) return;
            if (res.engine === "memory_critical") {
              onStatusRef.current("memory_critical");
              return;
            }
            if (res.ok && res.segments.length > 0) {
              onSegmentsRef.current(res.segments);
            } else if (!res.ok && res.engine === "unconfigured") {
              onStatusRef.current("unconfigured");
            } else if (!res.ok) {
              onStatusRef.current(t("reading.asr.liveFailed", { time: Math.floor(next.startSec) }));
            }
          })
          .catch(() => {
            if (!cancelled) {
              onStatusRef.current(t("reading.asr.liveFailed", { time: Math.floor(next.startSec) }));
            }
          })
          .finally(() => {
            inFlight = Math.max(0, inFlight - 1);
            if (!cancelled && inFlight === 0 && queue.length === 0) setActiveBusy(false);
            pumpQueue();
          });
      }
    };

    const start = async () => {
      if (typeof navigator === "undefined" || !navigator.mediaDevices?.getDisplayMedia) {
        onStatusRef.current("capture_unsupported");
        return;
      }
      const mode: "tab" | "loopback" = allowLoopbackFallback ? "loopback" : "tab";
      const armed = await armCapture(mode);
      if (cancelled) return;
      if (!armed) {
        onStatusRef.current("capture_not_armed");
        return;
      }
      try {
        const stream = await navigator.mediaDevices.getDisplayMedia({
          video: true,
          audio: true,
        });
        if (cancelled) {
          stream.getTracks().forEach((t) => t.stop());
          return;
        }
        // Zero video encoding overhead: immediately stop video tracks at t=0ms
        stream.getVideoTracks().forEach((track) => {
          track.stop();
          stream.removeTrack(track);
        });
        if (stream.getAudioTracks().length === 0) {
          stream.getTracks().forEach((t) => t.stop());
          onStatusRef.current("no_audio_track");
          return;
        }
        mediaStream = stream;
        setActiveTier(mode === "loopback" ? "tier2_loopback" : "tier1_tab");

        const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
        audioCtx = new AudioCtx();
        const source = audioCtx.createMediaStreamSource(stream);
        processor = audioCtx.createScriptProcessor(4096, 1, 1);
        const sampleRate = audioCtx.sampleRate || 48000;

        processor.onaudioprocess = (event) => {
          if (cancelled) return;
          const input = event.inputBuffer.getChannelData(0);
          const chunk16 = resampleFloatToInt16(input, sampleRate);
          if (ring.length === 0) ringStartSec = getSecRef.current();
          const merged = new Int16Array(ring.length + chunk16.length);
          merged.set(ring, 0);
          merged.set(chunk16, ring.length);
          ring = merged;

          // Detect continuous all-zero PCM while video is playing (muted or hardware/EME protected stream)
          let framePeak = 0;
          for (let i = 0; i < chunk16.length; i += 1) {
            const a = Math.abs(chunk16[i]);
            if (a > framePeak) framePeak = a;
          }
          if (playingRef.current && framePeak === 0) {
            consecutiveZeroSec += chunk16.length / TARGET_SAMPLE_RATE;
            if (consecutiveZeroSec >= SILENCE_DIAG_SECONDS) {
              setActiveSilentWarning(true);
            }
          } else {
            consecutiveZeroSec = 0;
            setActiveSilentWarning(false);
          }

          if (ring.length >= VALLEY_MAX) {
            const splitAt = findValley(ring);
            const slice = ring.subarray(0, splitAt);
            const keepFrom = Math.max(0, splitAt - OVERLAP_SAMPLES);
            const nextRing = ring.slice(keepFrom);
            const sliceStartSec = ringStartSec;
            ring = nextRing;
            ringStartSec = sliceStartSec + keepFrom / TARGET_SAMPLE_RATE;

            const vad = hasVoicedAudio(slice);
            if (vad.voiced) {
              const wavBlob = encodeWavBlob(slice);
              if (queue.length >= MAX_QUEUED) {
                const missing = queue.shift();
                if (missing) {
                  onStatusRef.current(t("reading.asr.liveGap", { time: Math.floor(missing.startSec) }));
                }
              }
              queue.push({ blob: wavBlob, startSec: sliceStartSec });
              pumpQueue();
            }
          }
        };

        source.connect(processor);
        processor.connect(audioCtx.destination);
      } catch {
        if (!cancelled) onStatusRef.current("audio_capture_failed");
      }
    };

    void start().catch(() => {
      if (!cancelled) onStatusRef.current("audio_capture_failed");
    });
    return () => {
      cancelled = true;
      controller.abort();
      queue.length = 0;
      stopResources(audioCtx, mediaStream, processor);
    };
  }, [allowLoopbackFallback, armCapture, enabled, language, materialId, stopResources, t, workspaceId]);

  return {
    busy: enabled ? activeBusy : false,
    captureTier: enabled ? activeTier : "idle",
    silentStreamWarning: enabled ? activeSilentWarning : false,
  };
}
