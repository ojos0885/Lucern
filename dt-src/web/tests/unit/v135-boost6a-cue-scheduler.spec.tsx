import fs from "node:fs";
import path from "node:path";
import React from "react";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  AUDIO_PLAYBACK_RATES,
  CueAudioScheduler,
  WHITEBOARD_PACE_MODE_STORAGE_KEY,
  WHITEBOARD_PLAYBACK_RATE_STORAGE_KEY,
  buildScheduledCues,
  reconcileCueTimings,
  type CueFetchRequest,
  type CueFetchResult,
} from "@/features/whiteboard/lib/cue-audio-scheduler";
import { ChapterScrubberBar } from "@/features/whiteboard/components/ChapterScrubberBar";
import {
  WhiteboardSubtitleBar,
  resetWhiteboardVoiceCacheForTest,
} from "@/features/whiteboard/components/WhiteboardSubtitleBar";
import type { WhiteboardNarration } from "@/features/whiteboard/transport/whiteboard-api";

const mocks = vi.hoisted(() => ({
  fetch: vi.fn(),
  notify: vi.fn(),
}));

vi.mock("@/lib/api", () => ({
  apiUrl: (url: string) => url,
  apiFetch: (...args: unknown[]) => mocks.fetch(...args),
}));

vi.mock("@/lib/notifications", () => ({
  notify: (...args: unknown[]) => mocks.notify(...args),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) => {
      const base = typeof opts?.defaultValue === "string" ? opts.defaultValue : key;
      return opts
        ? base.replace(/\{\{(\w+)\}\}/g, (_m, name: string) => String(opts[name] ?? ""))
        : base;
    },
    i18n: { language: "zh" },
  }),
}));

class FakeAudio {
  src = "";
  playbackRate = 1;
  currentTime = 0;
  duration = Number.NaN;
  onended: (() => void) | null = null;
  onerror: (() => void) | null = null;
  onloadedmetadata: (() => void) | null = null;
  ondurationchange: (() => void) | null = null;
  private listeners = new Map<string, Set<() => void>>();
  static instances: FakeAudio[] = [];

  constructor(src?: string) {
    if (src) this.src = src;
    FakeAudio.instances.push(this);
  }

  play = vi.fn(() => Promise.resolve());
  pause = vi.fn();
  load = vi.fn();

  addEventListener = vi.fn((event: string, cb: () => void) => {
    let set = this.listeners.get(event);
    if (!set) {
      set = new Set();
      this.listeners.set(event, set);
    }
    set.add(cb);
  });

  removeEventListener = vi.fn((event: string, cb: () => void) => {
    this.listeners.get(event)?.delete(cb);
  });

  emit(event: string) {
    if (event === "loadedmetadata") this.onloadedmetadata?.();
    if (event === "durationchange") this.ondurationchange?.();
    if (event === "ended") this.onended?.();
    if (event === "error") this.onerror?.();
    this.listeners.get(event)?.forEach((cb) => cb());
  }
}

function makeMultiCueNarration(count = 3): WhiteboardNarration {
  const texts = [
    "先观察导数公式 $f'(\\xi)=\\frac{f(b)-f(a)}{b-a}$。",
    "第二步代入区间端点计算平均变化率。",
    "第三步验证闭区间连续与开区间可导。",
    "第四步检查中值点是否落在开区间内。",
    "第五步总结拉格朗日中值定理核心直觉。",
  ];
  const spokenTexts = [
    "先观察拉格朗日中值定理的导数公式。",
    "第二步代入区间端点计算平均变化率。",
    "第三步验证闭区间连续与开区间可导。",
    "第四步检查中值点是否落在开区间内。",
    "第五步总结拉格朗日中值定理核心直觉。",
  ];
  const captions = Array.from({ length: count }, (_, i) => ({
    cue_id: `f1_cue_${i}`,
    block_id: `block_${i}`,
    start_ms: i * 2000,
    end_ms: (i + 1) * 2000,
    text: texts[i % texts.length],
  }));
  return {
    audio_url: null,
    tts_fallback_mode: "web_speech",
    spoken_narration_zh: spokenTexts.slice(0, count).join(""),
    subtitle_zh: captions[0]?.text ?? "",
    duration_ms: count * 2000,
    captions,
  };
}

function stubNeuralCapabilities() {
  mocks.fetch.mockImplementation(async (url: string, init?: RequestInit) => {
    if (url === "/api/voice/capabilities") {
      return {
        ok: true,
        json: async () => ({
          tts_configured: true,
          tts_free_fallback: true,
          stt_configured: false,
          active_tier: "local_onnx",
          active_voice_quality: "local_neural",
          active_tts_label: "Kokoro Local ONNX",
        }),
      };
    }
    if (url === "/api/voice/tts/cue") {
      const parsed = JSON.parse(String(init?.body ?? "{}")) as { cue_id?: string };
      const cueId = parsed.cue_id ?? "f1_cue_0";
      const dur = cueId === "f1_cue_0" ? 5600 : 2100;
      return {
        ok: true,
        headers: new Headers({
          "X-Lucern-Cue-Id": cueId,
          "X-Lucern-Cue-Duration-Ms": String(dur),
          "X-Lucern-Provider": "local_onnx",
          "X-Lucern-TTS-Tier": "local_onnx",
        }),
        blob: async () => new Blob([`wav-${cueId}`], { type: "audio/wav" }),
      };
    }
    throw new Error(`Unexpected fetch URL: ${url}`);
  });
}

beforeEach(() => {
  window.localStorage.clear();
  mocks.fetch.mockReset();
  mocks.notify.mockReset();
  resetWhiteboardVoiceCacheForTest();
  FakeAudio.instances = [];
  vi.stubGlobal("Audio", FakeAudio);
  let urlSeq = 0;
  URL.createObjectURL = vi.fn(() => `blob:cue-${++urlSeq}`);
  URL.revokeObjectURL = vi.fn();
});

afterEach(() => {
  cleanup();
  window.localStorage.clear();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("Boost #6A: CueAudioScheduler pure kernel", () => {
  it("prioritizes Cue 0 first, prefetches Cue 1..2 concurrently in normal mode, and caps prefetch to Cue 1 in data_saver_mode", async () => {
    const narration = makeMultiCueNarration(5);
    const order: string[] = [];

    const makeFetcher = (delayMs = 5) =>
      vi.fn(async (req: CueFetchRequest): Promise<CueFetchResult> => {
        order.push(`start:${req.cueId}`);
        await new Promise((resolve) => setTimeout(resolve, delayMs));
        order.push(`end:${req.cueId}`);
        return {
          ok: true,
          blob: new Blob([req.cueId], { type: "audio/wav" }),
          actualDurationMs: req.index === 0 ? 5600 : 2000,
          provider: "local_onnx",
          ttsTier: "local_onnx",
          durationSource: "server_header",
        };
      });

    // Normal mode: Cue 0 completes first, then ONLY Cue 1 & Cue 2 are prefetched (not Cue 3, 4)
    const normalFetcher = makeFetcher(5);
    const normalScheduler = new CueAudioScheduler({
      cues: buildScheduledCues(narration, "standard"),
      dataSaverMode: false,
      prefetchAhead: 2,
      maxConcurrentPrefetch: 2,
      fetcher: normalFetcher,
    });

    const first = await normalScheduler.startCuePipeline(0);
    expect(first.ok).toBe(true);
    await waitFor(() => expect(normalFetcher).toHaveBeenCalledTimes(3));
    expect(order[0]).toBe("start:f1_cue_0");
    expect(order[1]).toBe("end:f1_cue_0");
    const normalIds = normalFetcher.mock.calls.map(([req]) => req.cueId);
    expect(normalIds).toEqual(["f1_cue_0", "f1_cue_1", "f1_cue_2"]);
    expect(normalScheduler.getSnapshot().maxDriftMs).toBeLessThan(20);
    normalScheduler.dispose();

    // Data saver mode: Cue 0 completes first, then ONLY Cue 1 is prefetched (never Cue 2..4)
    order.length = 0;
    const saverFetcher = makeFetcher(5);
    const saverScheduler = new CueAudioScheduler({
      cues: buildScheduledCues(narration, "standard"),
      dataSaverMode: true,
      prefetchAhead: 2,
      fetcher: saverFetcher,
    });

    const saverFirst = await saverScheduler.startCuePipeline(0);
    expect(saverFirst.ok).toBe(true);
    await waitFor(() => expect(saverFetcher).toHaveBeenCalledTimes(2));
    // Give event loop a tick to prove Cue 2 is NOT dispatched
    await new Promise((resolve) => setTimeout(resolve, 25));
    expect(saverFetcher).toHaveBeenCalledTimes(2);
    expect(saverFetcher.mock.calls.map(([req]) => req.cueId)).toEqual([
      "f1_cue_0",
      "f1_cue_1",
    ]);
    saverScheduler.dispose();
  });

  it("back-fills 2.8x slow formula duration and locks activeCue/block alignment within < 20ms", () => {
    const narration = makeMultiCueNarration(3);
    const baseCues = buildScheduledCues(narration, "standard");

    const rec = reconcileCueTimings(baseCues, {
      f1_cue_0: 5600.4,
      f1_cue_1: 2149.6,
      f1_cue_2: 1850.2,
    });
    expect(rec.preReconcileDriftMs).toBeGreaterThanOrEqual(3600);
    expect(rec.maxDriftMs).toBeLessThan(20);
    expect(rec.maxDriftMs).toBeLessThanOrEqual(0.5);
    expect(rec.cues.map((c) => [c.actualStartMs, c.actualEndMs])).toEqual([
      [0, 5600],
      [5600, 7750],
      [7750, 9600],
    ]);

    const scheduler = new CueAudioScheduler({
      cues: baseCues,
      paceMode: "standard",
    });
    scheduler.reportMeasuredDuration("f1_cue_0", 5600, "server_header");
    // At 3500 ms into Cue 0 audio, naive timeline would have jumped to Cue 1,
    // but reconciled scheduler stays locked on Cue 0 / block_0 with 0 ms drift.
    const snapMid = scheduler.syncAudioTime(0, 3500);
    expect(snapMid.activeCue?.cueId).toBe("f1_cue_0");
    expect(snapMid.activeBlockId).toBe("block_0");
    expect(snapMid.elapsedMs).toBe(3500);
    expect(Math.abs(snapMid.elapsedMs - 3500)).toBeLessThan(20);

    // Seeking to 5600 ms snaps immediately to Cue 1 / block_1
    const seek = scheduler.seekToMs(5600);
    expect(seek.cueIndex).toBe(1);
    expect(seek.blockId).toBe("block_1");
    expect(seek.offsetInCueMs).toBe(0);
    scheduler.dispose();
  });

  it("back-fills duration from HTMLAudioElement.duration when X-Lucern-Cue-Duration-Ms header is absent and updates socratic pauses without resetting elapsedMs", async () => {
    const narration = makeMultiCueNarration(3);
    mocks.fetch.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url === "/api/voice/capabilities") {
        return {
          ok: true,
          json: async () => ({
            tts_configured: true,
            tts_free_fallback: true,
            stt_configured: false,
            active_tier: "local_onnx",
            active_voice_quality: "local_neural",
            active_tts_label: "Kokoro Local ONNX",
          }),
        };
      }
      if (url === "/api/voice/tts/cue") {
        const parsed = JSON.parse(String(init?.body ?? "{}")) as { cue_id?: string };
        return {
          ok: true,
          headers: new Headers({ "X-Lucern-TTS-Tier": "local_onnx" }), // intentionally omit X-Lucern-Cue-Duration-Ms
          blob: async () => new Blob([parsed.cue_id ?? "c0"], { type: "audio/wav" }),
        };
      }
      throw new Error(`Unexpected fetch URL: ${url}`);
    });

    const onActiveBlockChange = vi.fn();
    render(
      <WhiteboardSubtitleBar
        frameId="f1"
        narration={narration}
        language="zh"
        onActiveBlockChange={onActiveBlockChange}
      />,
    );

    await screen.findByTestId("wb-natural-voice-badge");
    fireEvent.click(screen.getByTestId("wb-subtitle-play-btn"));
    await waitFor(() => expect(FakeAudio.instances[0]?.play).toHaveBeenCalledTimes(1));

    const audio = FakeAudio.instances[0];
    // Simulate client HTMLAudioElement.duration reporting 5.6s (2.8x estimate) via loadedmetadata
    act(() => {
      audio.duration = 5.6;
      audio.emit("loadedmetadata");
      audio.currentTime = 3.2;
      audio.emit("timeupdate");
    });

    const slider = screen.getByTestId("wb-chapter-scrubber");
    expect(slider).toHaveAttribute("aria-valuemax", "9600");
    expect(slider).toHaveAttribute("aria-valuenow", "3200");
    expect(onActiveBlockChange).toHaveBeenLastCalledWith("block_0");

    // Switching pace to socratic mid-playback adds 800ms reflective pauses between cues WITHOUT resetting 3200ms progress!
    fireEvent.click(screen.getByTestId("wb-pace-mode-socratic"));
    expect(slider).toHaveAttribute("aria-valuenow", "3200");
    expect(slider).toHaveAttribute("aria-valuemax", String(9600 + 800 * 2));
  });
});

describe("Boost #6A: WhiteboardSubtitleBar + ChapterScrubberBar integration", () => {
  it("supports all 5 playback rates (0.85x-2.0x) with persistence and 3 pace modes (fast_45s/standard/socratic)", async () => {
    stubNeuralCapabilities();
    const onPaceModeChange = vi.fn();
    const narration = makeMultiCueNarration(3);

    const first = render(
      <WhiteboardSubtitleBar
        frameId="f1"
        narration={narration}
        language="zh"
        onPaceModeChange={onPaceModeChange}
      />,
    );

    await screen.findByTestId("wb-natural-voice-badge");

    // Verify all 5 speed buttons exist
    expect(AUDIO_PLAYBACK_RATES.map((r) => r.rate)).toEqual([0.85, 1, 1.25, 1.5, 2]);
    for (const { rate } of AUDIO_PLAYBACK_RATES) {
      expect(screen.getByTestId(`wb-audio-rate-${rate}`)).toBeInTheDocument();
    }
    expect(screen.getByTestId("wb-audio-rate-1")).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByTestId("wb-pace-mode-standard")).toHaveAttribute("aria-pressed", "true");

    // Select 2.0x speed and Socratic pace -> persisted & callback fired
    fireEvent.click(screen.getByTestId("wb-audio-rate-2"));
    expect(screen.getByTestId("wb-audio-rate-2")).toHaveAttribute("aria-pressed", "true");
    expect(window.localStorage.getItem(WHITEBOARD_PLAYBACK_RATE_STORAGE_KEY)).toBe("2");

    fireEvent.click(screen.getByTestId("wb-pace-mode-socratic"));
    expect(onPaceModeChange).toHaveBeenCalledWith("socratic");
    expect(screen.getByTestId("wb-pace-mode-socratic")).toHaveAttribute("aria-pressed", "true");
    expect(window.localStorage.getItem(WHITEBOARD_PACE_MODE_STORAGE_KEY)).toBe("socratic");

    // Switch to fast_45s
    fireEvent.click(screen.getByTestId("wb-pace-mode-fast_45s"));
    expect(onPaceModeChange).toHaveBeenCalledWith("fast_45s");
    expect(window.localStorage.getItem(WHITEBOARD_PACE_MODE_STORAGE_KEY)).toBe("fast_45s");

    // Switch back to standard at 1.5x and verify persistence across unmount/remount
    fireEvent.click(screen.getByTestId("wb-pace-mode-standard"));
    fireEvent.click(screen.getByTestId("wb-audio-rate-1.5"));
    first.unmount();

    render(<WhiteboardSubtitleBar frameId="f1" narration={narration} language="zh" />);
    await screen.findByTestId("wb-natural-voice-badge");
    expect(screen.getByTestId("wb-audio-rate-1.5")).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByTestId("wb-pace-mode-standard")).toHaveAttribute("aria-pressed", "true");

    // Clicking Play applies 1.5x directly to HTMLAudioElement.playbackRate
    fireEvent.click(screen.getByTestId("wb-subtitle-play-btn"));
    await waitFor(() => expect(FakeAudio.instances[0]?.play).toHaveBeenCalledTimes(1));
    expect(FakeAudio.instances[0]?.playbackRate).toBe(1.5);
  });

  it("reconciles measured X-Lucern-Cue-Duration-Ms in real time so activeCue and onActiveBlockChange drift < 20ms", async () => {
    stubNeuralCapabilities();
    const onActiveBlockChange = vi.fn();
    const narration = makeMultiCueNarration(3);

    render(
      <WhiteboardSubtitleBar
        frameId="f1"
        narration={narration}
        language="zh"
        onActiveBlockChange={onActiveBlockChange}
      />,
    );

    await screen.findByTestId("wb-natural-voice-badge");
    expect(onActiveBlockChange).toHaveBeenLastCalledWith("block_0");

    fireEvent.click(screen.getByTestId("wb-subtitle-play-btn"));
    await waitFor(() => expect(FakeAudio.instances[0]?.play).toHaveBeenCalledTimes(1));

    const audio = FakeAudio.instances[0];
    // Cue 0 returned X-Lucern-Cue-Duration-Ms = 5600 (2.8x estimate).
    // At t = 3.5s inside Cue 0, active block MUST still be block_0 (0ms drift).
    act(() => {
      audio.duration = 5.6;
      audio.currentTime = 3.5;
      audio.emit("timeupdate");
    });
    expect(onActiveBlockChange).toHaveBeenLastCalledWith("block_0");
    expect(screen.getByTestId("wb-chapter-scrubber")).toHaveAttribute("aria-valuenow", "3500");

    // End Cue 0 -> seamlessly transitions to Cue 1 at 5600 ms
    await act(async () => {
      audio.currentTime = 5.6;
      audio.emit("ended");
    });
    await waitFor(() => expect(audio.play).toHaveBeenCalledTimes(2));
    expect(onActiveBlockChange).toHaveBeenLastCalledWith("block_1");

    act(() => {
      audio.duration = 2.1;
      audio.currentTime = 0.25;
      audio.emit("timeupdate");
    });
    const reportedMs = Number(screen.getByTestId("wb-chapter-scrubber").getAttribute("aria-valuenow"));
    expect(Math.abs(reportedMs - 5850)).toBeLessThan(20);
  });

  it("seeks instantaneously via scrubber drag, chapter cue pills, and ArrowLeft/ArrowRight without leaking to window", async () => {
    const onActiveBlockChange = vi.fn();
    const windowArrowSpy = vi.fn();
    window.addEventListener("keydown", windowArrowSpy);

    const narration = makeMultiCueNarration(3);
    mocks.fetch.mockResolvedValue({ ok: false, status: 500 });

    try {
      render(
        <WhiteboardSubtitleBar
          frameId="f1"
          narration={narration}
          language="zh"
          onActiveBlockChange={onActiveBlockChange}
        />,
      );

      const slider = screen.getByTestId("wb-chapter-scrubber");
      expect(slider).toHaveAttribute("role", "slider");
      expect(slider).toHaveAttribute("aria-valuemin", "0");
      expect(slider).toHaveAttribute("aria-valuemax", "6000");

      // Mock track geometry (width = 300px, left = 0) and drag to 75% (4500 ms -> Cue 2)
      vi.spyOn(slider, "getBoundingClientRect").mockReturnValue({
        x: 0,
        y: 0,
        left: 0,
        right: 300,
        top: 0,
        bottom: 24,
        width: 300,
        height: 24,
        toJSON: () => ({}),
      });

      fireEvent.mouseDown(slider, { button: 0, clientX: 150 }); // 50% -> 3000ms (Cue 1)
      expect(onActiveBlockChange).toHaveBeenLastCalledWith("block_1");
      expect(slider).toHaveAttribute("aria-valuenow", "3000");

      fireEvent.mouseMove(window, { clientX: 240 }); // 80% -> 4800ms (Cue 2)
      expect(onActiveBlockChange).toHaveBeenLastCalledWith("block_2");
      expect(slider).toHaveAttribute("aria-valuenow", "4800");
      fireEvent.mouseUp(window);

      // Click chapter pill 0 -> jumps back to Cue 0
      fireEvent.click(screen.getByTestId("wb-chapter-cue-0"));
      expect(onActiveBlockChange).toHaveBeenLastCalledWith("block_0");
      expect(slider).toHaveAttribute("aria-valuenow", "0");

      // Keyboard ArrowRight jumps to Cue 1 and does NOT bubble to window frame navigation
      fireEvent.keyDown(slider, { key: "ArrowRight" });
      expect(onActiveBlockChange).toHaveBeenLastCalledWith("block_1");
      expect(slider).toHaveAttribute("aria-valuenow", "2000");
      expect(windowArrowSpy).not.toHaveBeenCalled();

      // Keyboard ArrowLeft returns to Cue 0
      fireEvent.keyDown(slider, { key: "ArrowLeft" });
      expect(onActiveBlockChange).toHaveBeenLastCalledWith("block_0");
      expect(slider).toHaveAttribute("aria-valuenow", "0");
      expect(windowArrowSpy).not.toHaveBeenCalled();
    } finally {
      window.removeEventListener("keydown", windowArrowSpy);
    }
  });

  it("pauses on interrupt Q&A without losing progress and resumes in-place on resumeSignal (Iron Law #5)", async () => {
    stubNeuralCapabilities();
    const onActiveBlockChange = vi.fn();
    const narration = makeMultiCueNarration(3);

    const { rerender } = render(
      <WhiteboardSubtitleBar
        frameId="f1"
        narration={narration}
        language="zh"
        pausedByInterrupt={false}
        resumeSignal={0}
        onActiveBlockChange={onActiveBlockChange}
      />,
    );

    await screen.findByTestId("wb-natural-voice-badge");
    fireEvent.click(screen.getByTestId("wb-subtitle-play-btn"));
    await waitFor(() => expect(FakeAudio.instances[0]?.play).toHaveBeenCalledTimes(1));

    // Advance into Cue 1 at 600ms local offset (elapsedMs = 5600 + 600 = 6200)
    const audio = FakeAudio.instances[0];
    await act(async () => {
      audio.duration = 5.6;
      audio.emit("ended");
    });
    await waitFor(() => expect(audio.play).toHaveBeenCalledTimes(2));

    act(() => {
      audio.duration = 2.1;
      audio.currentTime = 0.6;
      audio.emit("timeupdate");
    });
    expect(onActiveBlockChange).toHaveBeenLastCalledWith("block_1");
    expect(screen.getByTestId("wb-chapter-scrubber")).toHaveAttribute("aria-valuenow", "6200");

    // Interrupt Q&A pauses playback -> position stays at 6200ms / block_1 (NEVER reset to 0!)
    rerender(
      <WhiteboardSubtitleBar
        frameId="f1"
        narration={narration}
        language="zh"
        pausedByInterrupt={true}
        resumeSignal={0}
        onActiveBlockChange={onActiveBlockChange}
      />,
    );
    expect(audio.pause).toHaveBeenCalled();
    expect(screen.getByTestId("wb-chapter-scrubber")).toHaveAttribute("aria-valuenow", "6200");
    expect(onActiveBlockChange).toHaveBeenLastCalledWith("block_1");

    // Rising resumeSignal resumes in-place at Cue 1 (~0.6s), NOT Cue 0!
    rerender(
      <WhiteboardSubtitleBar
        frameId="f1"
        narration={narration}
        language="zh"
        pausedByInterrupt={false}
        resumeSignal={1}
        onActiveBlockChange={onActiveBlockChange}
      />,
    );
    await waitFor(() => expect(audio.play).toHaveBeenCalledTimes(3));
    expect(onActiveBlockChange).toHaveBeenLastCalledWith("block_1");
    expect(audio.currentTime).toBeCloseTo(0.6, 1);
  });

  it("gracefully falls back to Web Speech on 429/timeout without resetting read progress (Iron Law #5)", async () => {
    const spokenTexts: string[] = [];
    class MockUtterance {
      text: string;
      lang = "";
      rate = 1;
      onend: (() => void) | null = null;
      constructor(t: string) {
        this.text = t;
      }
    }
    const speakSpy = vi.fn((u: { text: string }) => spokenTexts.push(u.text));
    vi.stubGlobal("SpeechSynthesisUtterance", MockUtterance);
    vi.stubGlobal("speechSynthesis", { speak: speakSpy, cancel: vi.fn() });

    mocks.fetch.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url === "/api/voice/capabilities") {
        return {
          ok: true,
          json: async () => ({
            tts_configured: true,
            tts_free_fallback: true,
            stt_configured: false,
            active_tier: "cloud",
            active_voice_quality: "neural_cloud",
            active_tts_label: "Cloud Neural",
          }),
        };
      }
      if (url === "/api/voice/tts/cue") {
        const parsed = JSON.parse(String(init?.body ?? "{}")) as { cue_id?: string };
        if (parsed.cue_id === "f1_cue_0") {
          return {
            ok: true,
            headers: new Headers({
              "X-Lucern-Cue-Id": "f1_cue_0",
              "X-Lucern-Cue-Duration-Ms": "5600",
              "X-Lucern-Provider": "siliconflow",
              "X-Lucern-TTS-Tier": "cloud",
            }),
            blob: async () => new Blob(["cue0-wav"], { type: "audio/wav" }),
          };
        }
        return {
          ok: false,
          status: 429,
          json: async () => ({ detail: "Daily voice allowance reached" }),
        };
      }
      throw new Error(`Unexpected fetch: ${url}`);
    });

    const onActiveBlockChange = vi.fn();
    const narration = makeMultiCueNarration(3);

    render(
      <WhiteboardSubtitleBar
        frameId="f1"
        narration={narration}
        language="zh"
        dataSaverMode={true}
        onActiveBlockChange={onActiveBlockChange}
      />,
    );

    await screen.findByTestId("wb-natural-voice-badge");
    fireEvent.click(screen.getByTestId("wb-subtitle-play-btn"));
    await waitFor(() => expect(FakeAudio.instances[0]?.play).toHaveBeenCalledTimes(1));

    // Finish Cue 0 -> Cue 1 hits 429 -> seamlessly falls back to Web Speech starting at Cue 1 (NOT Cue 0!)
    const audio = FakeAudio.instances[0];
    await act(async () => {
      audio.duration = 5.6;
      audio.emit("ended");
    });

    await waitFor(() => expect(speakSpy).toHaveBeenCalledTimes(1));
    expect(spokenTexts[0]).toContain("第二步代入区间端点");
    expect(spokenTexts[0]).not.toContain("先观察");
    expect(onActiveBlockChange).toHaveBeenLastCalledWith("block_1");
    expect(Number(screen.getByTestId("wb-chapter-scrubber").getAttribute("aria-valuenow"))).toBeGreaterThanOrEqual(
      5600,
    );
    expect(screen.getByTestId("wb-subtitle-caption").textContent).toContain("第二步");
  });

  it("enforces data_saver_mode prefetch limit inside WhiteboardSubtitleBar", async () => {
    stubNeuralCapabilities();
    const narration = makeMultiCueNarration(5);

    render(
      <WhiteboardSubtitleBar
        frameId="f1"
        narration={narration}
        language="zh"
        dataSaverMode={true}
      />,
    );

    await screen.findByTestId("wb-natural-voice-badge");
    fireEvent.click(screen.getByTestId("wb-subtitle-play-btn"));
    await waitFor(() => expect(FakeAudio.instances[0]?.play).toHaveBeenCalledTimes(1));
    await waitFor(() => {
      const cueCalls = mocks.fetch.mock.calls.filter(([u]) => u === "/api/voice/tts/cue");
      expect(cueCalls).toHaveLength(2);
    });

    // Wait briefly to confirm Cue 2..4 are NOT prefetched in dataSaverMode
    await new Promise((resolve) => setTimeout(resolve, 30));
    const cueIdsFetched = mocks.fetch.mock.calls
      .filter(([u]) => u === "/api/voice/tts/cue")
      .map(([, init]) => (JSON.parse(String((init as RequestInit)?.body ?? "{}")) as { cue_id: string }).cue_id);
    expect(cueIdsFetched).toEqual(["f1_cue_0", "f1_cue_1"]);
  });

  it("renders ChapterScrubberBar cleanly for single-cue and disabled edge cases", () => {
    const onSeekMs = vi.fn();
    render(
      <ChapterScrubberBar
        cues={[{ cueId: "only", blockId: "b0", label: "单步讲解", startMs: 0, endMs: 3000 }]}
        elapsedMs={1500}
        totalDurationMs={3000}
        activeCueIndex={0}
        disabled
        onSeekMs={onSeekMs}
      />,
    );
    const slider = screen.getByTestId("wb-chapter-scrubber");
    expect(slider).toHaveAttribute("aria-disabled", "true");
    expect(screen.queryByTestId("wb-chapter-cue-list")).toBeNull();
    fireEvent.keyDown(slider, { key: "ArrowRight" });
    expect(onSeekMs).not.toHaveBeenCalled();
  });

  it("keeps Warm Paper semantic tokens and eliminates legacy 4.2 chars/s & splitChineseSpeechChunks debt", () => {
    const webRoot = process.cwd();
    const files = [
      "features/whiteboard/lib/cue-audio-scheduler.ts",
      "features/whiteboard/components/ChapterScrubberBar.tsx",
      "features/whiteboard/components/WhiteboardSubtitleBar.tsx",
    ];
    for (const rel of files) {
      const src = fs.readFileSync(path.join(webRoot, rel), "utf8");
      expect(src, `${rel} must have 0 dark:`).not.toMatch(/\bdark:/);
      expect(src, `${rel} must have 0 transition-all`).not.toMatch(/\btransition-all\b/);
      expect(src, `${rel} must have 0 as any`).not.toMatch(/\bas\s+any\b/);
      expect(src, `${rel} must have 0 tiny text`).not.toMatch(/\btext-\[(?:9|10|11)(?:\.\d+)?px\]/);
      expect(src, `${rel} must not use legacy splitChineseSpeechChunks`).not.toContain(
        "splitChineseSpeechChunks",
      );
      expect(src, `${rel} must not use legacy SILENT_READING_CHARS_PER_SEC`).not.toContain(
        "SILENT_READING_CHARS_PER_SEC",
      );
    }
  });

  it("prevents stale Cue 0 currentTime/duration from corrupting Cue 1 during cue transition rAF ticks", async () => {
    stubNeuralCapabilities();
    const rafCallbacks: FrameRequestCallback[] = [];
    vi.spyOn(window, "requestAnimationFrame").mockImplementation((cb) => {
      rafCallbacks.push(cb);
      return rafCallbacks.length;
    });
    vi.spyOn(window, "cancelAnimationFrame").mockImplementation(() => {});

    const narration = makeMultiCueNarration(3);
    render(<WhiteboardSubtitleBar frameId="f1" narration={narration} language="zh" />);
    await screen.findByTestId("wb-natural-voice-badge");

    fireEvent.click(screen.getByTestId("wb-subtitle-play-btn"));
    await waitFor(() => expect(FakeAudio.instances[0]?.play).toHaveBeenCalledTimes(1));

    const audio = FakeAudio.instances[0];
    act(() => {
      audio.duration = 5.6;
      audio.emit("loadedmetadata");
      audio.currentTime = 5.6;
      audio.emit("timeupdate");
    });

    // End Cue 0 -> Cue 1 loads with server duration 2100ms, while FakeAudio.duration STILL holds stale 5.6
    await act(async () => {
      audio.emit("ended");
    });
    await waitFor(() => expect(audio.play).toHaveBeenCalledTimes(2));

    // Cue 1 MUST reset currentTime to 0, and firing rAF or timeupdate BEFORE Cue 1 loadedmetadata
    // must NOT overwrite 2100ms with Cue 0's stale 5600ms duration!
    expect(audio.currentTime).toBe(0);
    act(() => {
      const latestRaf = rafCallbacks[rafCallbacks.length - 1];
      latestRaf?.(16);
      audio.currentTime = 0.25;
      audio.emit("timeupdate");
    });
    const slider = screen.getByTestId("wb-chapter-scrubber");
    // Expected total: Cue 0 (5600) + Cue 1 (2100) + Cue 2 (2100) = 9800 (NOT 5600 + 5600 + 2100 = 13300!)
    expect(slider).toHaveAttribute("aria-valuemax", "9800");
    expect(slider).toHaveAttribute("aria-valuenow", "5850");

    // Once Cue 1's own loadedmetadata fires with true duration 2.4s, duration backfill applies cleanly.
    act(() => {
      audio.duration = 2.4;
      audio.emit("loadedmetadata");
    });
    expect(slider).toHaveAttribute("aria-valuemax", "10100");
    expect(slider).toHaveAttribute("aria-valuenow", "5850");
  });

  it("keeps Web Speech ticker locked within the spoken cue until utter.onend and degrades cleanly on utter.onerror", async () => {
    vi.useFakeTimers();
    try {
      const utterances: Array<{
        text: string;
        onend: (() => void) | null;
        onerror: (() => void) | null;
      }> = [];
      class MockUtterance {
        text: string;
        lang = "";
        rate = 1;
        onend: (() => void) | null = null;
        onerror: (() => void) | null = null;
        constructor(t: string) {
          this.text = t;
          utterances.push(this);
        }
      }
      vi.stubGlobal("SpeechSynthesisUtterance", MockUtterance);
      vi.stubGlobal("speechSynthesis", { speak: vi.fn(), cancel: vi.fn() });
      mocks.fetch.mockResolvedValue({ ok: false, status: 500 });

      const onActiveBlockChange = vi.fn();
      const narration = makeMultiCueNarration(3); // 3 cues * 2000ms = 6000ms total
      render(
        <WhiteboardSubtitleBar
          frameId="f1"
          narration={narration}
          language="zh"
          onActiveBlockChange={onActiveBlockChange}
        />,
      );

      fireEvent.click(screen.getByTestId("wb-subtitle-play-btn"));
      expect(utterances).toHaveLength(1);

      // Advance 4500ms while Cue 0 is STILL speaking (onend has not fired):
      // MUST NOT prematurely jump to block_1/block_2 or kill playback!
      act(() => {
        vi.advanceTimersByTime(4500);
      });
      expect(onActiveBlockChange).toHaveBeenLastCalledWith("block_0");
      expect(screen.getByTestId("wb-subtitle-play-btn")).toHaveAttribute(
        "aria-label",
        "Pause narration",
      );
      expect(Number(screen.getByTestId("wb-chapter-scrubber").getAttribute("aria-valuenow"))).toBeLessThan(
        2000,
      );

      // Now Cue 0 finishes -> advances to Cue 1
      act(() => {
        utterances[0]?.onend?.();
      });
      expect(utterances).toHaveLength(2);
      expect(onActiveBlockChange).toHaveBeenLastCalledWith("block_1");

      // Simulate speech synthesis error on Cue 1 -> degrades cleanly to silent cue timer without resetting progress!
      act(() => {
        utterances[1]?.onerror?.();
      });
      expect(
        Number(screen.getByTestId("wb-chapter-scrubber").getAttribute("aria-valuenow")),
      ).toBeGreaterThanOrEqual(2000);
      expect(screen.getByTestId("wb-silent-cue-fallback-hint")).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it("avoids spamming /api/voice/tts/cue during scrubber drag while playing and never gets stuck dragging on sync pointerDown+pointerUp", async () => {
    stubNeuralCapabilities();
    const onActiveBlockChange = vi.fn();
    const narration = makeMultiCueNarration(5);

    render(
      <WhiteboardSubtitleBar
        frameId="f1"
        narration={narration}
        language="zh"
        dataSaverMode={true}
        onActiveBlockChange={onActiveBlockChange}
      />,
    );

    await screen.findByTestId("wb-natural-voice-badge");
    fireEvent.click(screen.getByTestId("wb-subtitle-play-btn"));
    await waitFor(() => expect(FakeAudio.instances[0]?.play).toHaveBeenCalledTimes(1));
    await waitFor(() => {
      expect(mocks.fetch.mock.calls.filter(([u]) => u === "/api/voice/tts/cue")).toHaveLength(2);
    });

    const slider = screen.getByTestId("wb-chapter-scrubber");
    vi.spyOn(slider, "getBoundingClientRect").mockReturnValue({
      x: 0,
      y: 0,
      left: 0,
      right: 400,
      top: 0,
      bottom: 24,
      width: 400,
      height: 24,
      toJSON: () => ({}),
    });

    // Drag across Cue 2 -> Cue 3 -> Cue 4 while playing: MUST NOT fire intermediate TTS requests during mousemove!
    const callsBeforeDrag = mocks.fetch.mock.calls.filter(([u]) => u === "/api/voice/tts/cue").length;
    fireEvent.mouseDown(slider, { button: 0, clientX: 220 });
    fireEvent.mouseMove(window, { clientX: 280 });
    fireEvent.mouseMove(window, { clientX: 350 });
    expect(slider).toHaveAttribute("data-dragging", "true");
    expect(mocks.fetch.mock.calls.filter(([u]) => u === "/api/voice/tts/cue").length).toBe(
      callsBeforeDrag,
    );
    expect(onActiveBlockChange).toHaveBeenLastCalledWith("block_4");

    // Releasing mouse commits ONCE for Cue 4 (and no Cue 2/Cue 3 fetches wasted!)
    fireEvent.mouseUp(window);
    expect(slider).toHaveAttribute("data-dragging", "false");
    await waitFor(() => expect(FakeAudio.instances[0]?.play).toHaveBeenCalledTimes(2));
    const fetchedIds = mocks.fetch.mock.calls
      .filter(([u]) => u === "/api/voice/tts/cue")
      .map(([, init]) => (JSON.parse(String((init as RequestInit)?.body ?? "{}")) as { cue_id: string }).cue_id);
    expect(fetchedIds).toEqual(["f1_cue_0", "f1_cue_1", "f1_cue_4"]);

    // Synchronous pointerDown + pointerUp must NEVER leave data-dragging stuck true
    fireEvent.pointerDown(slider, { button: 0, pointerId: 7, clientX: 100 });
    fireEvent.pointerUp(window, { pointerId: 7 });
    expect(slider).toHaveAttribute("data-dragging", "false");

    // Pressing End while playing stops cleanly at totalDurationMs without replaying Cue 4
    fireEvent.keyDown(slider, { key: "End" });
    expect(screen.getByTestId("wb-subtitle-play-btn")).toHaveAttribute(
      "aria-label",
      "Play narration",
    );
  });

  it("back-fills duration via client AudioBuffer.duration when server header is absent and avoids phantom Socratic pauses on single-file audio_url", async () => {
    const closeSpy = vi.fn().mockResolvedValue(undefined);
    const decodeSpy = vi.fn().mockResolvedValue({ duration: 4.325 });
    class MockAudioContext {
      decodeAudioData = decodeSpy;
      close = closeSpy;
    }
    vi.stubGlobal("AudioContext", MockAudioContext);

    const narration = makeMultiCueNarration(2);
    const fakeBlob = new Blob(["wav-bytes"], { type: "audio/wav" });
    Object.defineProperty(fakeBlob, "arrayBuffer", {
      value: async () => new ArrayBuffer(16),
    });

    const scheduler = new CueAudioScheduler({
      cues: buildScheduledCues(narration, "standard"),
      fetcher: async () => ({
        ok: true,
        blob: fakeBlob,
        actualDurationMs: null,
        provider: "local_onnx",
        ttsTier: "local_onnx",
        durationSource: "estimated",
      }),
    });

    const outcome = await scheduler.loadCue(0, { priority: true });
    expect(outcome.ok).toBe(true);
    expect(decodeSpy).toHaveBeenCalledTimes(1);
    expect(closeSpy).toHaveBeenCalledTimes(1);
    const snap = scheduler.getSnapshot();
    expect(snap.cues[0].actualDurationMs).toBe(4325);
    expect(snap.cues[0].durationSource).toBe("audio_buffer");
    expect(snap.cues[1].actualStartMs).toBe(4325);
    expect(snap.maxDriftMs).toBeLessThan(1);
    scheduler.dispose();

    // Single-file pre-recorded audio_url must NOT inject phantom 800ms Socratic pauses between cues
    const opusNarration: WhiteboardNarration = {
      ...makeMultiCueNarration(3),
      audio_url: "/api/mastery-paths/whiteboard-audio/clip.opus",
      tts_fallback_mode: "opus_pack",
    };
    const opusCues = buildScheduledCues(opusNarration, "socratic");
    expect(opusCues.every((c) => c.pauseAfterMs === 0)).toBe(true);
    const opusScheduler = new CueAudioScheduler({
      cues: opusCues,
      paceMode: "standard",
      allowInterCuePause: false,
    });
    const afterSocratic = opusScheduler.setPaceMode("socratic");
    expect(afterSocratic.totalDurationMs).toBe(6000);
    expect(afterSocratic.cues.every((c) => c.pauseAfterMs === 0)).toBe(true);
    opusScheduler.dispose();

    // Socratic pause-gap seek exposes inPauseGap & remainingPauseMs
    const socraticScheduler = new CueAudioScheduler({
      cues: buildScheduledCues(makeMultiCueNarration(2), "socratic"),
      paceMode: "socratic",
    });
    const pauseSeek = socraticScheduler.seekToMs(2400); // Cue 0 is [0, 2000], pause is [2000, 2800)
    expect(pauseSeek.cueIndex).toBe(0);
    expect(pauseSeek.inPauseGap).toBe(true);
    expect(pauseSeek.remainingPauseMs).toBe(400);
    socraticScheduler.dispose();

    // Socratic neural playback smoothly glides elapsedMs across the 800ms reflective pause using effectivePlaybackRate (0.95x -> ~842ms)
    vi.useFakeTimers();
    try {
      stubNeuralCapabilities();
      render(
        <WhiteboardSubtitleBar
          frameId="f_soc"
          narration={makeMultiCueNarration(2)}
          language="zh"
          paceMode="socratic"
        />,
      );
      await act(async () => {
        await Promise.resolve();
        await Promise.resolve();
      });
      fireEvent.click(screen.getByTestId("wb-subtitle-play-btn"));
      await act(async () => {
        await Promise.resolve();
        await Promise.resolve();
        await Promise.resolve();
      });
      const socAudio = FakeAudio.instances[0];
      expect(socAudio?.play).toHaveBeenCalledTimes(1);
      expect(socAudio?.playbackRate).toBe(0.95);

      act(() => {
        socAudio.duration = 5.6;
        socAudio.emit("loadedmetadata");
        socAudio.currentTime = 5.6;
        socAudio.emit("ended");
      });

      // Halfway through 842ms pause (~420ms): elapsedMs has progressed INTO (5600, 6400) and Cue 1 has NOT started yet!
      act(() => {
        vi.advanceTimersByTime(420);
      });
      const midVal = Number(screen.getByTestId("wb-chapter-scrubber").getAttribute("aria-valuenow"));
      expect(midVal).toBeGreaterThan(5600);
      expect(midVal).toBeLessThan(6400);
      expect(socAudio.play).toHaveBeenCalledTimes(1);

      // After full 842ms pause -> Cue 1 starts at 6400ms
      await act(async () => {
        vi.advanceTimersByTime(500);
        await Promise.resolve();
        await Promise.resolve();
      });
      expect(socAudio.play).toHaveBeenCalledTimes(2);
      expect(screen.getByTestId("wb-chapter-scrubber")).toHaveAttribute("aria-valuenow", "6400");
    } finally {
      vi.useRealTimers();
    }
  });

  it("does not re-hammer a 429 rate-limited backend after background prefetch failure and keeps controlled paceMode clean", async () => {
    const narration = makeMultiCueNarration(3);
    const cueFetchCalls: string[] = [];
    const scheduler = new CueAudioScheduler({
      cues: buildScheduledCues(narration, "standard"),
      dataSaverMode: true,
      fetcher: async (req) => {
        cueFetchCalls.push(req.cueId);
        if (req.cueId === "f1_cue_0") {
          return {
            ok: true,
            blob: new Blob(["c0"], { type: "audio/wav" }),
            actualDurationMs: 2000,
            provider: "siliconflow",
            ttsTier: "cloud",
            durationSource: "server_header",
          };
        }
        return {
          ok: false,
          aborted: false,
          status: 429,
          detail: "Daily voice allowance reached",
          retryableFallback: true,
        };
      },
    });

    const first = await scheduler.startCuePipeline(0);
    expect(first.ok).toBe(true);
    await waitFor(() => expect(cueFetchCalls).toEqual(["f1_cue_0", "f1_cue_1"]));
    expect(scheduler.getSnapshot().degradedReason).toBe("rate_limited");

    // Subsequent loadCue(1) on Cue 0 ended MUST short-circuit without calling fetcher a second time!
    const retry = await scheduler.loadCue(1, { priority: true });
    expect(retry.ok).toBe(false);
    if (!retry.ok) {
      expect(retry.status).toBe(429);
      expect(retry.retryableFallback).toBe(true);
    }
    expect(cueFetchCalls).toEqual(["f1_cue_0", "f1_cue_1"]);
    scheduler.dispose();

    // Controlled paceMode prop must NOT mutate localStorage when user clicks another pace chip
    const onPaceModeChange = vi.fn();
    mocks.fetch.mockResolvedValue({ ok: false, status: 500 });
    render(
      <WhiteboardSubtitleBar
        frameId="f1"
        narration={narration}
        language="zh"
        paceMode="standard"
        onPaceModeChange={onPaceModeChange}
      />,
    );
    fireEvent.click(screen.getByTestId("wb-pace-mode-fast_45s"));
    expect(onPaceModeChange).toHaveBeenCalledWith("fast_45s");
    expect(window.localStorage.getItem(WHITEBOARD_PACE_MODE_STORAGE_KEY)).toBeNull();
  });

  it("aborts in-flight Cue 0 load and background prefetches when entering drag pause so stale fetches cannot mutate elapsedMs or leave synthesizing spinning", async () => {
    type DeferredCue = {
      cueId: string;
      signal?: AbortSignal;
      resolve: (resp: unknown) => void;
    };
    const pendingCueFetches: DeferredCue[] = [];
    const fetchedCueIds: string[] = [];

    mocks.fetch.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url === "/api/voice/capabilities") {
        return {
          ok: true,
          json: async () => ({
            tts_configured: true,
            tts_free_fallback: true,
            stt_configured: false,
            active_tier: "local_onnx",
            active_voice_quality: "local_neural",
            active_tts_label: "Kokoro Local ONNX",
          }),
        };
      }
      if (url === "/api/voice/tts/cue") {
        const parsed = JSON.parse(String(init?.body ?? "{}")) as { cue_id?: string };
        const cueId = parsed.cue_id ?? "f1_cue_0";
        fetchedCueIds.push(cueId);
        if (cueId === "f1_cue_0" || cueId === "f1_cue_1") {
          return new Promise((resolve) => {
            pendingCueFetches.push({ cueId, signal: init?.signal ?? undefined, resolve });
          });
        }
        return {
          ok: true,
          headers: new Headers({
            "X-Lucern-Cue-Id": cueId,
            "X-Lucern-Cue-Duration-Ms": "2200",
            "X-Lucern-Provider": "local_onnx",
            "X-Lucern-TTS-Tier": "local_onnx",
          }),
          blob: async () => new Blob([`wav-${cueId}`], { type: "audio/wav" }),
        };
      }
      throw new Error(`Unexpected fetch URL: ${url}`);
    });

    const onActiveBlockChange = vi.fn();
    const narration = makeMultiCueNarration(5); // 5 * 2000 = 10000ms initial total

    render(
      <WhiteboardSubtitleBar
        frameId="f_drag_inflight"
        narration={narration}
        language="zh"
        onActiveBlockChange={onActiveBlockChange}
      />,
    );

    await screen.findByTestId("wb-natural-voice-badge");
    const playBtn = screen.getByTestId("wb-subtitle-play-btn");
    const slider = screen.getByTestId("wb-chapter-scrubber");
    vi.spyOn(slider, "getBoundingClientRect").mockReturnValue({
      x: 0,
      y: 0,
      left: 0,
      right: 400,
      top: 0,
      bottom: 24,
      width: 400,
      height: 24,
      toJSON: () => ({}),
    });

    // Click Play -> Cue 0 is in-flight and synthesizing spinner is active
    fireEvent.click(playBtn);
    await waitFor(() => expect(pendingCueFetches).toHaveLength(1));
    expect(playBtn).toHaveAttribute("aria-busy", "true");
    const staleCue0 = pendingCueFetches[0];
    expect(staleCue0.cueId).toBe("f1_cue_0");
    expect(staleCue0.signal?.aborted).toBe(false);

    // Begin dragging to 45% (4500ms -> Cue 2) BEFORE Cue 0 resolves
    fireEvent.mouseDown(slider, { button: 0, clientX: 180 });
    expect(slider).toHaveAttribute("aria-valuenow", "4500");
    expect(onActiveBlockChange).toHaveBeenLastCalledWith("block_2");
    expect(playBtn).toHaveAttribute("aria-busy", "false");
    expect(staleCue0.signal?.aborted).toBe(true);

    // Even if the stale Cue 0 fetch ignores AbortSignal and resolves mid-drag with 5600ms duration,
    // it MUST NOT mutate elapsedMs/totalDurationMs or launch Cue 1..2 background prefetches during drag!
    await act(async () => {
      staleCue0.resolve({
        ok: true,
        headers: new Headers({
          "X-Lucern-Cue-Id": "f1_cue_0",
          "X-Lucern-Cue-Duration-Ms": "5600",
          "X-Lucern-Provider": "local_onnx",
          "X-Lucern-TTS-Tier": "local_onnx",
        }),
        blob: async () => new Blob(["stale-cue0"], { type: "audio/wav" }),
      });
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(slider).toHaveAttribute("aria-valuenow", "4500");
    expect(slider).toHaveAttribute("aria-valuemax", "10000");
    expect(playBtn).toHaveAttribute("aria-busy", "false");
    expect(fetchedCueIds).toEqual(["f1_cue_0"]);

    // Release drag -> commits cleanly to Cue 2 and starts playing
    fireEvent.mouseUp(window);
    await waitFor(() => expect(FakeAudio.instances[0]?.play).toHaveBeenCalledTimes(1));
    expect(fetchedCueIds[1]).toBe("f1_cue_2");
    expect(onActiveBlockChange).toHaveBeenLastCalledWith("block_2");

    // Part 2: Verify an in-flight background prefetch is also aborted when entering drag pause
    // Jump back to Cue 0 so Cue 0 resolves immediately and Cue 1 background prefetch stays pending
    fireEvent.click(screen.getByTestId("wb-chapter-cue-0"));
    await waitFor(() => expect(pendingCueFetches).toHaveLength(2));
    const cue0Retry = pendingCueFetches[1];
    expect(cue0Retry.cueId).toBe("f1_cue_0");
    await act(async () => {
      cue0Retry.resolve({
        ok: true,
        headers: new Headers({
          "X-Lucern-Cue-Id": "f1_cue_0",
          "X-Lucern-Cue-Duration-Ms": "2000",
          "X-Lucern-Provider": "local_onnx",
          "X-Lucern-TTS-Tier": "local_onnx",
        }),
        blob: async () => new Blob(["cue0-ok"], { type: "audio/wav" }),
      });
    });
    await waitFor(() => expect(pendingCueFetches.some((p) => p.cueId === "f1_cue_1")).toBe(true));
    const stalePrefetchCue1 = pendingCueFetches.find((p) => p.cueId === "f1_cue_1")!;
    expect(stalePrefetchCue1.signal?.aborted).toBe(false);

    // Drag into Cue 4 -> enters drag pause and aborts Cue 1 prefetch
    const maxBeforeDrag2 = slider.getAttribute("aria-valuemax");
    fireEvent.mouseDown(slider, { button: 0, clientX: 360 }); // 90% -> Cue 4
    expect(stalePrefetchCue1.signal?.aborted).toBe(true);
    const valDuringDrag2 = slider.getAttribute("aria-valuenow");

    await act(async () => {
      stalePrefetchCue1.resolve({
        ok: true,
        headers: new Headers({
          "X-Lucern-Cue-Id": "f1_cue_1",
          "X-Lucern-Cue-Duration-Ms": "9000",
          "X-Lucern-Provider": "local_onnx",
          "X-Lucern-TTS-Tier": "local_onnx",
        }),
        blob: async () => new Blob(["stale-cue1"], { type: "audio/wav" }),
      });
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(slider).toHaveAttribute("aria-valuenow", valDuringDrag2);
    expect(slider).toHaveAttribute("aria-valuemax", maxBeforeDrag2);
    fireEvent.mouseUp(window);
    await waitFor(() => expect(FakeAudio.instances[0]?.play).toHaveBeenCalledTimes(3));
    expect(onActiveBlockChange).toHaveBeenLastCalledWith("block_4");
  });

  it("flushes cleanly to live Cue i+1 start when switching paceMode from socratic to standard or fast_45s mid-pause", async () => {
    vi.useFakeTimers();
    try {
      stubNeuralCapabilities();
      const onActiveBlockChange = vi.fn();
      const narration = makeMultiCueNarration(3);

      const first = render(
        <WhiteboardSubtitleBar
          frameId="f_soc_switch"
          narration={narration}
          language="zh"
          onActiveBlockChange={onActiveBlockChange}
        />,
      );
      await act(async () => {
        await Promise.resolve();
        await Promise.resolve();
      });

      // Enter socratic mode and start playback
      fireEvent.click(screen.getByTestId("wb-pace-mode-socratic"));
      fireEvent.click(screen.getByTestId("wb-subtitle-play-btn"));
      await act(async () => {
        await Promise.resolve();
        await Promise.resolve();
        await Promise.resolve();
      });
      const audio = FakeAudio.instances[0];
      expect(audio?.play).toHaveBeenCalledTimes(1);

      // End Cue 0 (5600ms) -> enters Socratic 800ms pause gap [5600, 6400)
      act(() => {
        audio.duration = 5.6;
        audio.emit("loadedmetadata");
        audio.currentTime = 5.6;
        audio.emit("ended");
      });
      act(() => {
        vi.advanceTimersByTime(300);
      });
      const slider = screen.getByTestId("wb-chapter-scrubber");
      const midPauseVal = Number(slider.getAttribute("aria-valuenow"));
      expect(midPauseVal).toBeGreaterThan(5600);
      expect(midPauseVal).toBeLessThan(6400);
      expect(audio.play).toHaveBeenCalledTimes(1);

      // Switch paceMode from socratic -> standard mid-pause:
      // MUST immediately flush to Cue 1's live start (5600ms) and NEVER overshoot to stale 6400ms!
      await act(async () => {
        fireEvent.click(screen.getByTestId("wb-pace-mode-standard"));
        await Promise.resolve();
        await Promise.resolve();
        await Promise.resolve();
      });
      expect(audio.play).toHaveBeenCalledTimes(2);
      expect(audio.playbackRate).toBe(1);
      expect(onActiveBlockChange).toHaveBeenLastCalledWith("block_1");
      expect(slider).toHaveAttribute("aria-valuenow", "5600");
      expect(slider).toHaveAttribute("aria-valuemax", "9800");

      // Advance well past the original 842ms Socratic pause timer:
      // elapsedMs must NOT drift to stale 6400ms and audio.play must NOT re-fire!
      await act(async () => {
        vi.advanceTimersByTime(1000);
        await Promise.resolve();
        await Promise.resolve();
      });
      expect(slider).toHaveAttribute("aria-valuenow", "5600");
      expect(audio.play).toHaveBeenCalledTimes(2);
      first.unmount();

      // Also verify socratic -> fast_45s flush during Web Speech fallback inter-cue pause
      const utterances: Array<{ text: string; rate: number; onend: (() => void) | null }> = [];
      class MockUtterance {
        text: string;
        lang = "";
        rate = 1;
        onend: (() => void) | null = null;
        onerror: (() => void) | null = null;
        constructor(t: string) {
          this.text = t;
          utterances.push(this);
        }
      }
      vi.stubGlobal("SpeechSynthesisUtterance", MockUtterance);
      vi.stubGlobal("speechSynthesis", { speak: vi.fn(), cancel: vi.fn() });
      mocks.fetch.mockResolvedValue({ ok: false, status: 500 });
      resetWhiteboardVoiceCacheForTest();

      const onBlockWebSpeech = vi.fn();
      render(
        <WhiteboardSubtitleBar
          frameId="f_soc_ws"
          narration={makeMultiCueNarration(2)}
          language="zh"
          onActiveBlockChange={onBlockWebSpeech}
        />,
      );
      fireEvent.click(screen.getByTestId("wb-pace-mode-socratic"));
      fireEvent.click(screen.getByTestId("wb-subtitle-play-btn"));
      expect(utterances).toHaveLength(1);

      // End Cue 0 -> enters Socratic 800ms pause [2000, 2800)
      act(() => {
        utterances[0]?.onend?.();
      });
      act(() => {
        vi.advanceTimersByTime(250);
      });
      expect(utterances).toHaveLength(1);

      // Switch socratic -> fast_45s mid-pause: immediately speaks Cue 1 at 1.15x and starts at 2000ms
      fireEvent.click(screen.getByTestId("wb-pace-mode-fast_45s"));
      expect(utterances).toHaveLength(2);
      expect(utterances[1]?.rate).toBe(1.15);
      expect(onBlockWebSpeech).toHaveBeenLastCalledWith("block_1");
      expect(screen.getByTestId("wb-chapter-scrubber")).toHaveAttribute("aria-valuenow", "2000");

      // Advance past old Socratic pause timer: Cue 1 is NOT re-spoken!
      act(() => {
        vi.advanceTimersByTime(1000);
      });
      expect(utterances).toHaveLength(2);
    } finally {
      vi.useRealTimers();
    }
  });

  it("hardens CueAudioScheduler edge cases: paused Socratic->Standard index alignment, concurrent 429 reason precedence, timeout recovery, throwing fetcher, and non-duplicate LaTeX spoken fallback", async () => {
    // 1. Paused inside Socratic pause gap -> switching to standard aligns currentCueIndex & activeBlockId with elapsedMs
    const nar = makeMultiCueNarration(3);
    const socraticSched = new CueAudioScheduler({
      cues: buildScheduledCues(nar, "socratic"),
      paceMode: "socratic",
    });
    const gapSeek = socraticSched.seekToMs(2400); // Cue 0 is [0, 2000], pause is [2000, 2800)
    expect(gapSeek.cueIndex).toBe(0);
    expect(gapSeek.inPauseGap).toBe(true);
    const afterStandard = socraticSched.setPaceMode("standard");
    expect(afterStandard.elapsedMs).toBe(2000);
    expect(afterStandard.currentCueIndex).toBe(1);
    expect(afterStandard.activeBlockId).toBe("block_1");
    socraticSched.dispose();

    // 2. Concurrent 429 + subsequent 504 prefetch error MUST preserve rate_limited short-circuit
    const calls429: string[] = [];
    const raceSched = new CueAudioScheduler({
      cues: buildScheduledCues(makeMultiCueNarration(4), "standard"),
      prefetchAhead: 2,
      maxConcurrentPrefetch: 2,
      fetcher: async (req) => {
        calls429.push(req.cueId);
        if (req.index === 0) {
          return {
            ok: true,
            blob: new Blob(["c0"], { type: "audio/wav" }),
            actualDurationMs: 2000,
            provider: "siliconflow",
            ttsTier: "cloud",
            durationSource: "server_header",
          };
        }
        if (req.index === 1) {
          return {
            ok: false,
            aborted: false,
            status: 429,
            detail: "Rate limited",
            retryableFallback: true,
          };
        }
        await new Promise((r) => setTimeout(r, 15));
        return {
          ok: false,
          aborted: false,
          status: 504,
          detail: "Gateway timeout",
          retryableFallback: true,
        };
      },
    });
    await raceSched.startCuePipeline(0);
    await waitFor(() => expect(calls429).toEqual(["f1_cue_0", "f1_cue_1", "f1_cue_2"]));
    await new Promise((r) => setTimeout(r, 30));
    expect(raceSched.getSnapshot().degradedReason).toBe("rate_limited");
    const shortCircuit = await raceSched.loadCue(1, { priority: true });
    expect(shortCircuit.ok).toBe(false);
    expect(calls429).toEqual(["f1_cue_0", "f1_cue_1", "f1_cue_2"]);
    raceSched.dispose();

    // 3. Transient prefetch timeout recovers cleanly when foreground priority loadCue succeeds
    let cue1Attempts = 0;
    const recoveryCalls: string[] = [];
    const recoverySched = new CueAudioScheduler({
      cues: buildScheduledCues(makeMultiCueNarration(4), "standard"),
      dataSaverMode: true,
      fetcher: async (req) => {
        recoveryCalls.push(req.cueId);
        if (req.index === 1 && cue1Attempts === 0) {
          cue1Attempts += 1;
          return {
            ok: false,
            aborted: false,
            status: 504,
            detail: "Transient timeout",
            retryableFallback: true,
          };
        }
        return {
          ok: true,
          blob: new Blob([req.cueId], { type: "audio/wav" }),
          actualDurationMs: 2000,
          provider: "local_onnx",
          ttsTier: "local_onnx",
          durationSource: "server_header",
        };
      },
    });
    await recoverySched.startCuePipeline(0);
    await waitFor(() => expect(recoveryCalls).toEqual(["f1_cue_0", "f1_cue_1"]));
    expect(recoverySched.getSnapshot().degradedReason).toBe("timeout");
    const retryOk = await recoverySched.loadCue(1, { priority: true });
    expect(retryOk.ok).toBe(true);
    expect(recoverySched.getSnapshot().degraded).toBe(false);
    await recoverySched.schedulePrefetchAfter(1);
    expect(recoveryCalls).toEqual(["f1_cue_0", "f1_cue_1", "f1_cue_1", "f1_cue_2"]);
    recoverySched.dispose();

    // 4. Throwing custom fetcher degrades cleanly instead of leaving synthesizing=true / status="loading"
    const throwSched = new CueAudioScheduler({
      cues: buildScheduledCues(makeMultiCueNarration(2), "standard"),
      fetcher: async () => {
        throw new Error("Network disconnected");
      },
    });
    const throwOutcome = await throwSched.loadCue(0, { priority: true });
    expect(throwOutcome.ok).toBe(false);
    expect(throwSched.getSnapshot().synthesizing).toBe(false);
    expect(throwSched.getSnapshot().cues[0].status).toBe("degraded");
    throwSched.dispose();

    // 5. Fewer spokenSentences than LaTeX cues must NOT duplicate sentence 0 across consecutive cues
    const shortSpokenNar: WhiteboardNarration = {
      audio_url: null,
      tts_fallback_mode: "web_speech",
      spoken_narration_zh: "只有第一句。只有第二句。",
      subtitle_zh: "导数推导",
      duration_ms: 6000,
      captions: [
        { cue_id: "c0", block_id: "b0", start_ms: 0, end_ms: 2000, text: "公式 $x^2$" },
        { cue_id: "c1", block_id: "b1", start_ms: 2000, end_ms: 4000, text: "导数 $2x$" },
        { cue_id: "c2", block_id: "b2", start_ms: 4000, end_ms: 6000, text: "二阶导 $2$" },
      ],
    };
    const built = buildScheduledCues(shortSpokenNar, "standard");
    expect(built[0].spokenText).not.toBe(built[1].spokenText);
    expect(built[1].spokenText).not.toBe(built[2].spokenText);
  });

  it("reuses the same voice when play starts as soon as the natural voice badge appears", async () => {
    stubNeuralCapabilities();
    let started = false;
    const startWhenReady = () => {
      // Exercise the first commit with a playable voice, before React flushes passive effects.
      if (started || !screen.queryByTestId("wb-natural-voice-badge")) return;
      started = true;
      screen.getByTestId("wb-subtitle-play-btn").click();
    };
    render(
      <React.Profiler id="voice-ready" onRender={startWhenReady}>
        <WhiteboardSubtitleBar frameId="early" narration={makeMultiCueNarration(1)} language="zh" />
      </React.Profiler>,
    );
    await waitFor(() => expect(FakeAudio.instances[0]?.play).toHaveBeenCalledTimes(1));
    const play = screen.getByTestId("wb-subtitle-play-btn");
    fireEvent.click(play);
    fireEvent.click(play);
    await waitFor(() => expect(FakeAudio.instances[0].play).toHaveBeenCalledTimes(2));
    expect(mocks.fetch.mock.calls.filter(([url]) => url === "/api/voice/tts/cue")).toHaveLength(1);
  });

  it("never reuses the paused voice when the announced voice changes", async () => {
    stubNeuralCapabilities();
    const nextVoice = "Another local voice";
    let switched = false;
    const resumeOnSwitch = () => {
      if (switched || screen.queryByTestId("wb-natural-voice-badge")?.title !== nextVoice) return;
      switched = true;
      screen.getByTestId("wb-subtitle-play-btn").click();
    };
    render(
      <React.Profiler id="voice-change" onRender={resumeOnSwitch}>
        <WhiteboardSubtitleBar frameId="switch" narration={makeMultiCueNarration(1)} language="zh" />
      </React.Profiler>,
    );
    await screen.findByTitle("Kokoro Local ONNX");
    const play = screen.getByTestId("wb-subtitle-play-btn");
    fireEvent.click(play);
    await waitFor(() => expect(FakeAudio.instances[0]?.play).toHaveBeenCalledTimes(1));
    const previous = FakeAudio.instances[0].src;
    fireEvent.click(play);
    mocks.fetch.mockResolvedValueOnce({
      ok: true,
      json: async () => ({ active_voice_quality: "local_neural", active_tts_label: nextVoice }),
    });
    act(() => {
      window.dispatchEvent(new Event("lucern:voice-capabilities-changed"));
    });
    await waitFor(() => expect(FakeAudio.instances[0].play).toHaveBeenCalledTimes(2));
    expect(FakeAudio.instances[0].src).not.toBe(previous);
    expect(mocks.fetch.mock.calls.filter(([url]) => url === "/api/voice/tts/cue")).toHaveLength(2);
  });

  it("ignores a stale capability reply after the announced voice changes", async () => {
    stubNeuralCapabilities();
    let complete!: (reply: unknown) => void;
    mocks.fetch.mockReturnValueOnce(
      new Promise((resolve) => {
        complete = resolve;
      }),
    );
    render(<WhiteboardSubtitleBar frameId="late" narration={makeMultiCueNarration(1)} language="zh" />);
    act(() => {
      window.dispatchEvent(new Event("lucern:voice-capabilities-changed"));
    });
    await screen.findByTitle("Kokoro Local ONNX");
    await act(async () => {
      complete({
        ok: true,
        json: async () => ({ active_voice_quality: "local_neural", active_tts_label: "Stale voice" }),
      });
    });
    expect(screen.getByTestId("wb-natural-voice-badge").title).toBe("Kokoro Local ONNX");
  });

  it("immediately pauses prior Cue 0 audio on chapter-pill seek before Cue 2 resolves, aborts prefetches on same-cue drag, and protects non-zero seek offsets until loadedmetadata", async () => {
    const pendingFetches: Array<{
      cueId: string;
      signal?: AbortSignal;
      resolve: (val: unknown) => void;
    }> = [];

    mocks.fetch.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url === "/api/voice/capabilities") {
        return {
          ok: true,
          json: async () => ({
            tts_configured: true,
            tts_free_fallback: true,
            stt_configured: false,
            active_tier: "local_onnx",
            active_voice_quality: "local_neural",
            active_tts_label: "Kokoro Local ONNX",
          }),
        };
      }
      if (url === "/api/voice/tts/cue") {
        const parsed = JSON.parse(String(init?.body ?? "{}")) as { cue_id?: string };
        const cueId = parsed.cue_id ?? "f1_cue_0";
        if (cueId === "f1_cue_0") {
          return {
            ok: true,
            headers: new Headers({
              "X-Lucern-Cue-Id": cueId,
              "X-Lucern-Cue-Duration-Ms": "5600",
              "X-Lucern-Provider": "local_onnx",
              "X-Lucern-TTS-Tier": "local_onnx",
            }),
            blob: async () => new Blob(["wav-c0"], { type: "audio/wav" }),
          };
        }
        return new Promise((resolve) => {
          pendingFetches.push({ cueId, signal: init?.signal ?? undefined, resolve });
        });
      }
      throw new Error(`Unexpected fetch URL: ${url}`);
    });

    const narration = makeMultiCueNarration(4);
    render(<WhiteboardSubtitleBar frameId="f_seek_pause" narration={narration} language="zh" />);
    await screen.findByTestId("wb-natural-voice-badge");

    const slider = screen.getByTestId("wb-chapter-scrubber");
    vi.spyOn(slider, "getBoundingClientRect").mockReturnValue({
      x: 0,
      y: 0,
      left: 0,
      right: 400,
      top: 0,
      bottom: 24,
      width: 400,
      height: 24,
      toJSON: () => ({}),
    });

    // Start playing Cue 0; Cue 1 & Cue 2 prefetches remain pending
    fireEvent.click(screen.getByTestId("wb-subtitle-play-btn"));
    await waitFor(() => expect(FakeAudio.instances[0]?.play).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(pendingFetches.length).toBeGreaterThanOrEqual(1));
    const audio = FakeAudio.instances[0];
    const cue1Prefetch = pendingFetches.find((p) => p.cueId === "f1_cue_1")!;

    // 1. Dragging WITHIN the active loaded Cue 0 MUST also pause audio & abort Cue 1 prefetch so
    // totalDurationMs cannot jump mid-drag, then resume Cue 0 from session cache on mouseup!
    const pauseBeforeDrag = audio.pause.mock.calls.length;
    const maxBeforeDrag = slider.getAttribute("aria-valuemax");
    fireEvent.mouseDown(slider, { button: 0, clientX: 60 }); // inside Cue 0 [0, 5600]
    expect(audio.pause.mock.calls.length).toBeGreaterThan(pauseBeforeDrag);
    expect(cue1Prefetch.signal?.aborted).toBe(true);
    await act(async () => {
      cue1Prefetch.resolve({
        ok: true,
        headers: new Headers({
          "X-Lucern-Cue-Id": "f1_cue_1",
          "X-Lucern-Cue-Duration-Ms": "9500",
          "X-Lucern-Provider": "local_onnx",
          "X-Lucern-TTS-Tier": "local_onnx",
        }),
        blob: async () => new Blob(["stale-c1"], { type: "audio/wav" }),
      });
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(slider.getAttribute("aria-valuemax")).toBe(maxBeforeDrag);

    // Release within Cue 0 -> resumes Cue 0 from cache (only 1 network fetch for f1_cue_0 total!)
    fireEvent.mouseUp(window);
    await waitFor(() => expect(audio.play).toHaveBeenCalledTimes(2));
    const cue0FetchCount = mocks.fetch.mock.calls.filter(
      ([u, init]) =>
        u === "/api/voice/tts/cue" &&
        (JSON.parse(String((init as RequestInit)?.body ?? "{}")) as { cue_id?: string }).cue_id ===
          "f1_cue_0",
    ).length;
    expect(cue0FetchCount).toBe(1);

    // Simulate a browser that ignores currentTime assignment before loadedmetadata (reads back 0):
    // timeupdate with currentTime===0 before loadedmetadata MUST NOT snap elapsedMs back to 0!
    act(() => {
      audio.currentTime = 0;
      audio.emit("timeupdate");
    });
    expect(Number(slider.getAttribute("aria-valuenow"))).toBeGreaterThan(0);

    // Once loadedmetadata fires, pending seek offset is applied and elapsedMs stays synced!
    act(() => {
      audio.duration = 5.6;
      audio.emit("loadedmetadata");
    });
    expect(audio.currentTime).toBeGreaterThan(0);
    expect(Number(slider.getAttribute("aria-valuenow"))).toBeGreaterThan(0);

    // 2. Clicking chapter pill 2 while Cue 0 is playing MUST immediately pause Cue 0 audio
    // BEFORE Cue 2's TTS fetch resolves!
    const pauseBeforePillSeek = audio.pause.mock.calls.length;
    fireEvent.click(screen.getByTestId("wb-chapter-cue-2"));
    expect(audio.pause.mock.calls.length).toBeGreaterThan(pauseBeforePillSeek);
  });

  it("dynamically accelerates remaining Socratic pause when playbackRate switches from 0.85x to 2.0x mid-pause, stops audio_url on End key, and cancels drag if disabled flips true", async () => {
    // Part A: Socratic pause rate rescaling (0.85x -> 2.0x mid-pause)
    vi.useFakeTimers();
    try {
      stubNeuralCapabilities();
      const first = render(
        <WhiteboardSubtitleBar
          frameId="f_soc_rate"
          narration={makeMultiCueNarration(2)}
          language="zh"
          paceMode="socratic"
        />,
      );
      await act(async () => {
        await Promise.resolve();
        await Promise.resolve();
      });

      // Set 0.85x speed (effRate = 0.81 -> 800ms pause would take ~988ms at 0.85x)
      fireEvent.click(screen.getByTestId("wb-audio-rate-0.85"));
      fireEvent.click(screen.getByTestId("wb-subtitle-play-btn"));
      await act(async () => {
        await Promise.resolve();
        await Promise.resolve();
        await Promise.resolve();
      });
      const audio = FakeAudio.instances[0];
      expect(audio?.play).toHaveBeenCalledTimes(1);

      act(() => {
        audio.duration = 5.6;
        audio.emit("loadedmetadata");
        audio.currentTime = 5.6;
        audio.emit("ended");
      });

      // Advance 100ms at 0.85x (consumes ~81ms of 800ms pause), then switch speed to 2.0x (effRate = 1.90)
      act(() => {
        vi.advanceTimersByTime(100);
      });
      expect(audio.play).toHaveBeenCalledTimes(1);
      fireEvent.click(screen.getByTestId("wb-audio-rate-2"));

      // Remaining ~719ms at 1.90x completes in ~379ms (total ~479ms << old 988ms!)
      await act(async () => {
        vi.advanceTimersByTime(450);
        await Promise.resolve();
        await Promise.resolve();
        await Promise.resolve();
      });
      expect(audio.play).toHaveBeenCalledTimes(2);
      expect(audio.playbackRate).toBe(1.9);
      first.unmount();
    } finally {
      vi.useRealTimers();
    }

    // Part B: Pressing End key stops single-file narration.audio_url cleanly
    mocks.fetch.mockResolvedValue({ ok: false, status: 500 });
    const opusNarration: WhiteboardNarration = {
      ...makeMultiCueNarration(2),
      audio_url: "/api/mastery-paths/whiteboard-audio/demo.opus",
      tts_fallback_mode: "opus_pack",
    };
    const opusView = render(
      <WhiteboardSubtitleBar frameId="f_opus_end" narration={opusNarration} language="zh" />,
    );
    fireEvent.click(screen.getByTestId("wb-subtitle-play-btn"));
    expect(screen.getByTestId("wb-subtitle-play-btn")).toHaveAttribute("aria-label", "Pause narration");
    fireEvent.keyDown(screen.getByTestId("wb-chapter-scrubber"), { key: "End" });
    expect(screen.getByTestId("wb-subtitle-play-btn")).toHaveAttribute("aria-label", "Play narration");
    opusView.unmount();

    // Part C: ChapterScrubberBar clears data-dragging immediately if disabled flips true mid-drag
    const onSeekMs = vi.fn();
    const scrubberView = render(
      <ChapterScrubberBar
        cues={[
          { cueId: "c0", blockId: "b0", label: "第一步", startMs: 0, endMs: 2000 },
          { cueId: "c1", blockId: "b1", label: "第二步", startMs: 2000, endMs: 4000 },
        ]}
        elapsedMs={500}
        totalDurationMs={4000}
        activeCueIndex={0}
        disabled={false}
        onSeekMs={onSeekMs}
      />,
    );
    const scrubber = screen.getByTestId("wb-chapter-scrubber");
    fireEvent.mouseDown(scrubber, { button: 0, clientX: 50 });
    expect(scrubber).toHaveAttribute("data-dragging", "true");
    scrubberView.rerender(
      <ChapterScrubberBar
        cues={[
          { cueId: "c0", blockId: "b0", label: "第一步", startMs: 0, endMs: 2000 },
          { cueId: "c1", blockId: "b1", label: "第二步", startMs: 2000, endMs: 4000 },
        ]}
        elapsedMs={500}
        totalDurationMs={4000}
        activeCueIndex={0}
        disabled={true}
        onSeekMs={onSeekMs}
      />,
    );
    expect(scrubber).toHaveAttribute("data-dragging", "false");
  });
});
