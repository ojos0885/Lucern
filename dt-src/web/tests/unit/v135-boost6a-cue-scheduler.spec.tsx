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

    // Cue 1 MUST reset currentTime to 0, and firing rAF BEFORE Cue 1 loadedmetadata must NOT overwrite 2100ms with 5600ms!
    expect(audio.currentTime).toBe(0);
    act(() => {
      const latestRaf = rafCallbacks[rafCallbacks.length - 1];
      latestRaf?.(16);
    });
    const slider = screen.getByTestId("wb-chapter-scrubber");
    // Expected total: Cue 0 (5600) + Cue 1 (2100) + Cue 2 (2100) = 9800 (NOT 5600 + 5600 + 2100 = 13300!)
    expect(slider).toHaveAttribute("aria-valuemax", "9800");
    expect(slider).toHaveAttribute("aria-valuenow", "5600");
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
});
