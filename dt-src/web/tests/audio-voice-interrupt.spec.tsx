import type { ComponentProps } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";

const dynamicControl = vi.hoisted(() => ({
  defer: false,
  resolveMount: null as (() => void) | null,
}));

vi.mock("next/dynamic", async () => {
  const { useEffect, useState } = await import("react");
  return {
    default: () =>
      function MockDynamicInterruptBar(props: ComponentProps<typeof AudioVoiceInterruptBar>) {
        const [ready, setReady] = useState(!dynamicControl.defer);
        useEffect(() => {
          if (!dynamicControl.defer) {
            setReady(true);
            return;
          }
          dynamicControl.resolveMount = () => setReady(true);
          return () => {
            dynamicControl.resolveMount = null;
          };
        }, []);
        if (!ready) return null;
        return <AudioVoiceInterruptBar {...props} />;
      },
  };
});

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      typeof opts?.defaultValue === "string" ? opts.defaultValue : key,
    i18n: { language: "zh" },
  }),
}));

const mockRecorderHandle = {
  state: "idle" as "idle" | "recording" | "transcribing",
  error: null as string | null,
  errorCode: null,
  interimTranscript: "",
  elapsedSeconds: 0,
  capabilities: { stt_configured: true },
  toggle: vi.fn(),
  start: vi.fn(),
  stop: vi.fn(),
  clearError: vi.fn(),
  prewarm: vi.fn(),
  handlePointerDown: vi.fn(),
  handlePointerUp: vi.fn(),
  handlePointerCancel: vi.fn(),
  handleClick: vi.fn(),
};

let capturedOnTranscript: ((text: string) => void) | null = null;

vi.mock("@/hooks/useVoiceRecorder", () => ({
  useVoiceRecorder: (onTranscript: (text: string) => void) => {
    capturedOnTranscript = onTranscript;
    return mockRecorderHandle;
  },
}));

const mockPlayInterruptCue = vi.fn();
vi.mock("@/features/audio-interrupt/transport/webaudio-cue", () => ({
  playInterruptCue: () => mockPlayInterruptCue(),
}));

const mockStreamAudioInterruptQa = vi.fn();
vi.mock("@/features/audio-interrupt/transport/interrupt-sse", () => ({
  streamAudioInterruptQa: (...args: unknown[]) => mockStreamAudioInterruptQa(...args),
}));

import { AudioOverviewPlayer } from "@/components/voice/AudioOverviewPlayer";
import { AudioVoiceInterruptBar } from "@/features/audio-interrupt/components/AudioVoiceInterruptBar";
import type { EpisodeManifest } from "@/components/voice/audio-player-types";

const TEST_MANIFEST: EpisodeManifest = {
  schema_version: 1,
  episode_id: "ep_interrupt_01",
  title: "Linear Algebra",
  language: "zh",
  duration_ms: 30_000,
  voice_degraded: true,
  voice_engine: "os_native:Single",
  sources: [{ source_id: "S1", title: "Kuttler.pdf", page_or_timestamp: "p.14" }],
  segments: [
    {
      index: 0,
      id: "seg_000",
      speaker: "host",
      start_ms: 0,
      end_ms: 15_000,
      pause_after_ms: 650,
      display_text: "What is Gaussian elimination?",
      citations: [{ source_id: "S1", page_or_timestamp: "p.14" }],
    },
  ],
};

describe("M9-B2 AudioVoiceInterruptBar 6-state FSM, barge-in, and resume rewind", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.useFakeTimers();
    dynamicControl.defer = false;
    dynamicControl.resolveMount = null;
    mockRecorderHandle.state = "idle";
    mockRecorderHandle.error = null;
    mockRecorderHandle.interimTranscript = "";
    mockRecorderHandle.elapsedSeconds = 0;

    Object.defineProperty(window, "speechSynthesis", {
      configurable: true,
      value: {
        speak: vi.fn((utter: { onend?: () => void }) => {
          setTimeout(() => utter.onend?.(), 20);
        }),
        cancel: vi.fn(),
      },
    });
    (globalThis as unknown as { SpeechSynthesisUtterance: unknown }).SpeechSynthesisUtterance =
      class MockUtterance {
        lang = "zh-CN";
        rate = 1.0;
        onend: (() => void) | null = null;
        onerror: (() => void) | null = null;
        constructor(public text: string) {}
      };
  });

  afterEach(() => {
    vi.useRealTimers();
    cleanup();
  });

  it("transitions through 6 FSM states with browser_fallback speech, WebAudio cue, and 1500ms rewind", async () => {
    const onPause = vi.fn();
    const onResume = vi.fn();

    mockStreamAudioInterruptQa.mockImplementation(
      async (_epId: string, _payload: unknown, handlers: {
        onTextDelta?: (ev: { delta: string }) => void;
        onSentenceReady?: (ev: { sentence_idx: number; display_text: string; spoken_text: string }) => void;
        onDone?: (ev: { citations: unknown[]; voice_degraded: boolean; tts_tier_used: string; resume_hint_ms: number }) => void;
      }) => {
        handlers.onTextDelta?.({ delta: "高斯消元不改变方程组解集 $Ax=b$。" });
        handlers.onSentenceReady?.({
          sentence_idx: 0,
          display_text: "高斯消元不改变方程组解集 $Ax=b$。",
          spoken_text: "高斯消元不改变方程组解集 A x 等于 b。",
        });
        handlers.onDone?.({
          citations: [{ source_id: "S1", title: "Kuttler.pdf", page_or_timestamp: "p.14" }],
          voice_degraded: true,
          tts_tier_used: "browser_fallback",
          resume_hint_ms: 11_000,
        });
      },
    );

    render(
      <AudioVoiceInterruptBar
        episodeId="ep_interrupt_01"
        language="zh"
        currentTimeSec={12.5}
        activeSegment={TEST_MANIFEST.segments[0]}
        activeIndex={0}
        manifest={TEST_MANIFEST}
        onPauseMainAudio={onPause}
        onResumeMainAudio={onResume}
      />,
    );

    const holdBtn = screen.getByTestId("audio-interrupt-hold-btn");
    expect(holdBtn.className).toContain("min-h-[44px]");
    expect(holdBtn.className).not.toMatch(/\bw-\d+/);

    fireEvent.pointerDown(holdBtn, { button: 0, pointerType: "mouse" });
    expect(onPause).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId("audio-voice-interrupt-bar").getAttribute("data-interrupt-state")).toBe("LISTENING");

    // Deliver transcript >= 2 chars -> THINKING_AND_STREAMING -> SPEAKING_ANSWER -> RESUMING -> IDLE_OR_PLAYING
    await act(async () => {
      capturedOnTranscript?.("为什么不改变解集？");
    });

    expect(mockStreamAudioInterruptQa).toHaveBeenCalledTimes(1);
    expect(mockPlayInterruptCue).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId("audio-interrupt-answer-text")).toBeTruthy();

    // Let SpeechSynthesisUtterance finish + 400ms resume buffer
    await act(async () => {
      vi.advanceTimersByTime(500);
    });

    expect(onResume).toHaveBeenCalledWith(11_000);
    expect(screen.getByTestId("audio-voice-interrupt-bar").getAttribute("data-interrupt-state")).toBe("IDLE_OR_PLAYING");
  });

  it("cancels LISTENING on Esc (non-IME) without calling SSE or resuming", () => {
    const onPause = vi.fn();
    const onResume = vi.fn();

    render(
      <AudioVoiceInterruptBar
        episodeId="ep_interrupt_01"
        language="zh"
        currentTimeSec={12.5}
        activeSegment={TEST_MANIFEST.segments[0]}
        activeIndex={0}
        manifest={TEST_MANIFEST}
        onPauseMainAudio={onPause}
        onResumeMainAudio={onResume}
      />,
    );

    fireEvent.pointerDown(screen.getByTestId("audio-interrupt-hold-btn"), { button: 0, pointerType: "mouse" });
    expect(screen.getByTestId("audio-voice-interrupt-bar").getAttribute("data-interrupt-state")).toBe("LISTENING");

    // IME Escape ignored
    fireEvent.keyDown(window, { key: "Escape", keyCode: 229 });
    expect(screen.getByTestId("audio-voice-interrupt-bar").getAttribute("data-interrupt-state")).toBe("LISTENING");

    // Real Escape cancels cleanly
    fireEvent.keyDown(window, { key: "Escape" });
    expect(mockRecorderHandle.stop).toHaveBeenCalled();
    expect(mockStreamAudioInterruptQa).not.toHaveBeenCalled();
    expect(onResume).not.toHaveBeenCalled();
    expect(screen.getByTestId("audio-voice-interrupt-bar").getAttribute("data-interrupt-state")).toBe("IDLE_OR_PLAYING");
  });

  it("aborts active SSE and speech immediately on barge-in", async () => {
    const onPause = vi.fn();
    const onResume = vi.fn();
    let capturedSignal: AbortSignal | undefined;

    mockStreamAudioInterruptQa.mockImplementation(
      async (_epId: string, _payload: unknown, _handlers: unknown, signal?: AbortSignal) => {
        capturedSignal = signal;
        await new Promise(() => {
          /* keep pending until aborted */
        });
      },
    );

    render(
      <AudioVoiceInterruptBar
        episodeId="ep_interrupt_01"
        language="zh"
        currentTimeSec={10.0}
        activeSegment={TEST_MANIFEST.segments[0]}
        activeIndex={0}
        manifest={TEST_MANIFEST}
        onPauseMainAudio={onPause}
        onResumeMainAudio={onResume}
      />,
    );

    await act(async () => {
      capturedOnTranscript?.("First question?");
    });
    expect(screen.getByTestId("audio-voice-interrupt-bar").getAttribute("data-interrupt-state")).toBe(
      "THINKING_AND_STREAMING",
    );
    expect(capturedSignal?.aborted).toBe(false);

    // Barge-in by holding interrupt button again
    fireEvent.pointerDown(screen.getByTestId("audio-interrupt-hold-btn"), { button: 0, pointerType: "mouse" });
    expect(capturedSignal?.aborted).toBe(true);
    expect(window.speechSynthesis.cancel).toHaveBeenCalled();
    expect(screen.getByTestId("audio-voice-interrupt-bar").getAttribute("data-interrupt-state")).toBe("LISTENING");
  });

  it("does not start a dangling recording when cold-mount pointerDown is released before controller ready", () => {
    dynamicControl.defer = true;

    render(
      <AudioOverviewPlayer
        audioUrl="/files/ep_interrupt_01.wav"
        manifest={TEST_MANIFEST}
      />,
    );

    const holdBtn = screen.getByTestId("audio-interrupt-hold-btn");
    fireEvent.pointerDown(holdBtn, { button: 0, pointerType: "mouse" });
    // Release (and trailing click) before DynamicAudioVoiceInterruptBar finishes mounting
    fireEvent.pointerUp(holdBtn);
    fireEvent.click(holdBtn);

    expect(screen.queryByTestId("audio-voice-interrupt-bar")).toBeNull();

    act(() => {
      dynamicControl.resolveMount?.();
    });

    expect(screen.getByTestId("audio-voice-interrupt-bar").getAttribute("data-interrupt-state")).toBe(
      "IDLE_OR_PLAYING",
    );
    expect(mockRecorderHandle.handlePointerDown).not.toHaveBeenCalled();
    expect(mockRecorderHandle.handleClick).not.toHaveBeenCalled();

    // Subsequent hold after mount still works normally
    fireEvent.pointerDown(holdBtn, { button: 0, pointerType: "mouse" });
    expect(mockRecorderHandle.handlePointerDown).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId("audio-voice-interrupt-bar").getAttribute("data-interrupt-state")).toBe(
      "LISTENING",
    );
    fireEvent.pointerUp(holdBtn);
    expect(mockRecorderHandle.handlePointerUp).toHaveBeenCalledTimes(1);
  });

  it("does not start a dangling recording when cold-mount pointerDown is cancelled before controller ready", () => {
    dynamicControl.defer = true;

    render(
      <AudioOverviewPlayer
        audioUrl="/files/ep_interrupt_01.wav"
        manifest={TEST_MANIFEST}
      />,
    );

    const holdBtn = screen.getByTestId("audio-interrupt-hold-btn");
    fireEvent.pointerDown(holdBtn, { button: 0, pointerType: "touch" });
    fireEvent.pointerCancel(holdBtn);

    act(() => {
      dynamicControl.resolveMount?.();
    });

    expect(screen.getByTestId("audio-voice-interrupt-bar").getAttribute("data-interrupt-state")).toBe(
      "IDLE_OR_PLAYING",
    );
    expect(mockRecorderHandle.handlePointerDown).not.toHaveBeenCalled();
  });
});
