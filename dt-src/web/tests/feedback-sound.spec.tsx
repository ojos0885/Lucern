import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  comboPitchRatio,
  getFeedbackAudioStatsForTests,
  playFeedbackTone,
  playSubtleFoley,
  previewSoundPack,
  resetFeedbackAudioForTests,
  SOUND_PACK_CATALOG,
} from "@/lib/feedback-sound";
import {
  setFeedbackMode,
  setFeedbackSfxVolume,
  setFeedbackSoundEnabled,
  setSubtleFoleyEnabled,
} from "@/lib/feedback-experience";

describe("feedback-sound shared bus, reduced-motion independence, and subtle Foley", () => {
  let oscFrequencies: number[] = [];

  class MockAudioParam {
    value = 0;
    setValueAtTime(v: number) {
      this.value = v;
      if (v > 30) oscFrequencies.push(v);
    }
    linearRampToValueAtTime(v: number) {
      this.value = v;
    }
    exponentialRampToValueAtTime(v: number) {
      this.value = v;
    }
  }

  class MockNode {
    connect() {
      return this;
    }
    disconnect() {}
  }

  class MockAudioContext {
    state = "running";
    sampleRate = 22050;
    currentTime = 0;
    destination = new MockNode();
    createGain() {
      return Object.assign(new MockNode(), { gain: new MockAudioParam() });
    }
    createBiquadFilter() {
      return Object.assign(new MockNode(), {
        type: "lowpass",
        frequency: new MockAudioParam(),
        Q: new MockAudioParam(),
      });
    }
    createDelay() {
      return Object.assign(new MockNode(), { delayTime: new MockAudioParam() });
    }
    createOscillator() {
      return Object.assign(new MockNode(), {
        type: "sine",
        frequency: new MockAudioParam(),
        onended: null as (() => void) | null,
        start() {},
        stop() {
          this.onended?.();
        },
      });
    }
    createBufferSource() {
      return Object.assign(new MockNode(), {
        buffer: null as unknown,
        onended: null as (() => void) | null,
        start() {
          this.onended?.();
        },
      });
    }
    createBuffer(_ch: number, length: number, sampleRate: number) {
      const data = new Float32Array(length);
      return {
        duration: length / sampleRate,
        getChannelData: () => data,
      };
    }
    resume() {
      return Promise.resolve();
    }
  }

  beforeEach(() => {
    vi.useFakeTimers();
    oscFrequencies = [];
    localStorage.clear();
    resetFeedbackAudioForTests();
    vi.stubGlobal("AudioContext", MockAudioContext);
    Object.defineProperty(window, "AudioContext", {
      configurable: true,
      writable: true,
      value: MockAudioContext,
    });
    // Simulate Windows "Turn off animations" (prefers-reduced-motion: reduce)
    vi.stubGlobal("matchMedia", () => ({
      matches: true,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    }));
    setFeedbackSoundEnabled(true);
    setFeedbackSfxVolume(0.8);
    setSubtleFoleyEnabled(true);
    setFeedbackMode("minimal");
  });

  afterEach(() => {
    resetFeedbackAudioForTests();
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("plays feedback tones and sound-pack previews even when OS prefers-reduced-motion is reduce, and reuses 1 shared bus without leaks", () => {
    expect(SOUND_PACK_CATALOG.length).toBe(7);

    const packs = ["crisp", "porcelain", "pen-paper", "frost-chime", "guqin", "starlight-bell"];
    for (let i = 0; i < 60; i += 1) {
      const pack = packs[i % packs.length];
      playFeedbackTone("hit", true, pack, { comboCount: (i % 6) + 1 });
    }
    previewSoundPack("porcelain");

    const activeStats = getFeedbackAudioStatsForTests();
    expect(activeStats.sharedBusCreateCount).toBe(1);
    expect(activeStats.activeVoiceSendCount).toBeGreaterThan(0);
    expect(oscFrequencies.length).toBeGreaterThan(20);

    // Advance past longest bell tail so all ephemeral voice sends disconnect cleanly
    vi.advanceTimersByTime(2500);
    const settledStats = getFeedbackAudioStatsForTests();
    expect(settledStats.sharedBusCreateCount).toBe(1);
    expect(settledStats.activeVoiceSendCount).toBe(0);
  });

  it("applies bounded rising pitch progression across combos and gates subtle Foley cleanly", () => {
    expect(comboPitchRatio(1)).toBe(1);
    expect(comboPitchRatio(3)).toBeGreaterThan(comboPitchRatio(2));
    expect(comboPitchRatio(20)).toBe(1.22);

    oscFrequencies = [];
    playSubtleFoley("task_check");
    expect(oscFrequencies.length).toBeGreaterThan(0);

    // Disabling subtle Foley blocks automatic desk ticks unless forced for preview
    vi.advanceTimersByTime(100);
    setSubtleFoleyEnabled(false);
    oscFrequencies = [];
    playSubtleFoley("task_check");
    expect(oscFrequencies.length).toBe(0);

    playSubtleFoley("task_check", { force: true });
    expect(oscFrequencies.length).toBeGreaterThan(0);

    // Pure mode stays completely quiet for automatic subtle Foley
    setSubtleFoleyEnabled(true);
    setFeedbackMode("pure");
    vi.advanceTimersByTime(100);
    oscFrequencies = [];
    playSubtleFoley("ritual_chime");
    expect(oscFrequencies.length).toBe(0);
  });
});
