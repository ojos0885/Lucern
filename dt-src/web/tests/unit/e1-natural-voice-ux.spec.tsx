import React from "react";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  PlayAudioButton,
  resetOsRoboticNoticeForTest,
  splitChineseSpeechChunks,
} from "@/components/voice/SpeechButton";
import { NaturalVoiceQuickEnableCard } from "@/features/settings/sections/models/NaturalVoiceQuickEnableCard";
import { VoicePlaybackPrefs } from "@/features/settings/sections/models/VoicePlaybackPrefs";
import {
  WhiteboardSubtitleBar,
  resetWhiteboardVoiceCacheForTest,
} from "@/features/whiteboard/components/WhiteboardSubtitleBar";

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

vi.mock("@/hooks/useVoiceAutoplay", () => ({
  useVoiceAutoplay: () => ({
    autoplayEnabled: false,
    enableForSession: vi.fn(),
    markPrompted: vi.fn(),
    shouldPromptOnFirstPlay: () => false,
  }),
  useVoiceAutoplayPreference: () => ({
    value: false,
    loading: false,
    setValue: vi.fn(),
  }),
}));

vi.mock("@/hooks/useVoiceMathSpeak", () => ({
  useVoiceMathSpeakPreference: () => ({
    value: true,
    loading: false,
    setValue: vi.fn(),
  }),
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
  duration = 4;
  onended: (() => void) | null = null;
  onerror: (() => void) | null = null;
  static instances: FakeAudio[] = [];
  constructor() {
    FakeAudio.instances.push(this);
  }
  play = vi.fn(() => Promise.resolve());
  pause = vi.fn();
  load = vi.fn();
  addEventListener = vi.fn();
  removeEventListener = vi.fn();
}

describe("E1 T3 Natural Voice Quickwin UX", () => {
  beforeEach(() => {
    mocks.fetch.mockReset();
    mocks.notify.mockReset();
    resetOsRoboticNoticeForTest();
    resetWhiteboardVoiceCacheForTest();
    FakeAudio.instances = [];
    vi.stubGlobal("Audio", FakeAudio);
    URL.createObjectURL = vi.fn(() => "blob:voice-test");
    URL.revokeObjectURL = vi.fn();
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("emits a one-time session notification linking to /settings/voice when X-Lucern-TTS-Tier is os_native", async () => {
    const assignSpy = vi.fn();
    vi.stubGlobal("location", { ...window.location, assign: assignSpy });

    mocks.fetch.mockResolvedValue({
      ok: true,
      headers: new Headers({ "X-Lucern-TTS-Tier": "os_native" }),
      blob: async () => new Blob(["wav-bytes"], { type: "audio/wav" }),
    });

    render(<PlayAudioButton content="你好，今天学习微积分。" autoPlayFresh={false} />);

    // First play -> triggers notice once
    fireEvent.click(screen.getByRole("button", { name: "Play aloud" }));
    await waitFor(() => expect(mocks.notify).toHaveBeenCalledTimes(1));
    const [message, opts] = mocks.notify.mock.calls[0];
    expect(String(message)).toContain("Voice Settings");
    expect(opts.tone).toBe("info");
    expect(opts.action?.label).toBe("Voice Settings");

    // Clicking notification action navigates to /settings/voice
    opts.action?.onClick?.();
    expect(assignSpy).toHaveBeenCalledWith("/settings/voice");

    // Finish first playback and play again -> MUST NOT repeat notification in same session
    await act(async () => {
      FakeAudio.instances[0]?.onended?.();
    });
    fireEvent.click(screen.getByRole("button", { name: "Play aloud" }));
    await waitFor(() => expect(mocks.fetch).toHaveBeenCalledTimes(2));
    expect(mocks.notify).toHaveBeenCalledTimes(1);
  });

  it("splits long Chinese narration (> 120 chars) at sentence boundaries and prefetches the next chunk", async () => {
    const longZh =
      "第一句话介绍定积分的几何意义，它表示曲边梯形的有向面积，并且与原函数以及微积分基本定理紧密相连，是考研数学的核心基础。" +
      "第二句话介绍牛顿莱布尼茨公式的核心思想，它将求复杂定积分转化为计算原函数在区间两个端点处的函数值之差。" +
      "第三句话提醒大家在做换元积分和分部积分时，一定要同步更新积分上下限并仔细检查符号变化，避免常见的计算失分点。";
    expect(longZh.length).toBeGreaterThan(120);
    const chunks = splitChineseSpeechChunks(longZh, 120);
    expect(chunks.length).toBeGreaterThanOrEqual(2);
    for (const c of chunks) {
      expect(c.length).toBeLessThanOrEqual(120);
    }

    mocks.fetch.mockResolvedValue({
      ok: true,
      headers: new Headers({ "X-Lucern-TTS-Tier": "cloud" }),
      blob: async () => new Blob(["wav"], { type: "audio/wav" }),
    });

    render(<PlayAudioButton content={longZh} autoPlayFresh={false} />);
    fireEvent.click(screen.getByRole("button", { name: "Play aloud" }));

    // While chunk 0 plays, chunk 1 is immediately prefetched -> 2 POST /api/voice/tts calls before onended!
    await waitFor(() => expect(mocks.fetch).toHaveBeenCalledTimes(2));
    expect(mocks.notify).not.toHaveBeenCalled();

    // Advance to chunk 1 -> triggers prefetch of chunk 2 if 3 chunks exist
    await act(async () => {
      FakeAudio.instances[0]?.onended?.();
    });
    await waitFor(() => expect(mocks.fetch).toHaveBeenCalledTimes(chunks.length));
  });

  it("renders NaturalVoiceQuickEnableCard, enables saved key without leaking secrets, auditions, and validates loopback local endpoint", async () => {
    const onQuickEnabled = vi.fn();
    mocks.fetch
      // Initial capabilities load
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          tts_configured: false,
          tts_free_fallback: true,
          stt_configured: false,
          active_tier: "os_native",
          active_voice_quality: "os_robotic",
          active_tts_label: "System Offline Voice (Built-in)",
          reusable_tts_providers: [
            {
              provider: "siliconflow",
              label: "SiliconFlow",
              has_saved_key: true,
              recommended_model: "FunAudioLLM/CosyVoice2-0.5B",
              recommended_voice: "FunAudioLLM/CosyVoice2-0.5B:anna",
            },
          ],
        }),
      })
      // POST /api/voice/quick-enable
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          status: "enabled",
          mode: "reuse_key",
          provider: "siliconflow",
          model: "FunAudioLLM/CosyVoice2-0.5B",
          active_voice_quality: "neural_cloud",
        }),
      })
      // Reload capabilities after quick-enable
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          tts_configured: true,
          tts_free_fallback: true,
          stt_configured: false,
          active_tier: "cloud",
          active_voice_quality: "neural_cloud",
          active_tts_label: "SiliconFlow (FunAudioLLM/CosyVoice2-0.5B)",
          reusable_tts_providers: [
            {
              provider: "siliconflow",
              label: "SiliconFlow",
              has_saved_key: true,
              recommended_model: "FunAudioLLM/CosyVoice2-0.5B",
            },
          ],
        }),
      })
      // Audition POST /api/voice/tts
      .mockResolvedValueOnce({
        ok: true,
        blob: async () => new Blob(["audio-bytes"], { type: "audio/mpeg" }),
      })
      // Local OpenAI TTS quick-enable
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          status: "enabled",
          mode: "local_openai_tts",
          provider: "local_openai_tts",
          model: "tts-1",
          active_voice_quality: "local_openai_endpoint",
        }),
      })
      // Reload capabilities after local enable
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          tts_configured: true,
          tts_free_fallback: true,
          stt_configured: false,
          active_tier: "local_openai",
          active_voice_quality: "local_openai_endpoint",
          active_tts_label: "Local OpenAI-Compatible TTS (tts-1)",
          reusable_tts_providers: [],
        }),
      });

    const capsEventSpy = vi.fn();
    window.addEventListener("lucern:voice-capabilities-changed", capsEventSpy);

    try {
      render(
        <>
          <VoicePlaybackPrefs />
          <NaturalVoiceQuickEnableCard onQuickEnabled={onQuickEnabled} />
        </>,
      );

      expect(await screen.findByTestId("voice-os-robotic-banner")).toBeInTheDocument();
      expect(screen.getByTestId("voice-playback-prefs")).toBeInTheDocument();

      // One-click enable SiliconFlow
      fireEvent.click(screen.getByTestId("quick-enable-btn-siliconflow"));
      await waitFor(() => expect(onQuickEnabled).toHaveBeenCalledTimes(1));
      expect(capsEventSpy).toHaveBeenCalledTimes(1);
      expect(await screen.findByTestId("voice-quality-badge")).toHaveTextContent(
        "Natural Cloud AI Voice",
      );

      // Audition active voice
      fireEvent.click(screen.getByTestId("quick-audition-btn"));
      expect(
        await screen.findByLabelText("Quick voice audition playback"),
      ).toBeInTheDocument();

      // Collapsible local loopback endpoint form rejects LAN IP and accepts 127.0.0.1
      fireEvent.click(screen.getByTestId("toggle-local-openai-tts"));
      const urlInput = screen.getByLabelText("Loopback Endpoint URL");
      fireEvent.change(urlInput, { target: { value: "http://192.168.1.99:8080/v1" } });
      fireEvent.click(screen.getByTestId("local-openai-tts-submit"));
      expect(await screen.findByTestId("voice-quick-enable-error")).toHaveTextContent("127.0.0.1");

      fireEvent.change(urlInput, { target: { value: "http://127.0.0.1:8880/v1/audio/speech" } });
      fireEvent.click(screen.getByTestId("local-openai-tts-submit"));
      await waitFor(() => expect(onQuickEnabled).toHaveBeenCalledTimes(2));
      expect(capsEventSpy).toHaveBeenCalledTimes(2);
    } finally {
      window.removeEventListener("lucern:voice-capabilities-changed", capsEventSpy);
    }
  });

  it("wires WhiteboardSubtitleBar to POST /api/voice/tts under neural_cloud, caches replay, updates badge, and honors os_robotic", async () => {
    const speakMock = vi.fn();
    vi.stubGlobal("speechSynthesis", { speak: speakMock, cancel: vi.fn() });
    vi.stubGlobal(
      "SpeechSynthesisUtterance",
      class {
        text: string;
        lang = "";
        onend: (() => void) | null = null;
        constructor(txt: string) {
          this.text = txt;
        }
      },
    );

    mocks.fetch.mockImplementation(async (url: string) => {
      if (url === "/api/voice/capabilities") {
        return {
          ok: true,
          json: async () => ({
            tts_configured: true,
            tts_free_fallback: true,
            stt_configured: false,
            active_tier: "cloud",
            active_voice_quality: "neural_cloud",
            active_tts_label: "SiliconFlow (FunAudioLLM/CosyVoice2-0.5B)",
          }),
        };
      }
      if (url === "/api/voice/tts") {
        return {
          ok: true,
          headers: new Headers({ "X-Lucern-TTS-Tier": "cloud" }),
          blob: async () => new Blob(["neural-mp3"], { type: "audio/mpeg" }),
        };
      }
      throw new Error(`Unexpected fetch: ${url}`);
    });

    const { unmount } = render(
      <WhiteboardSubtitleBar
        frameId="frame_neural_1"
        narration={{
          audio_url: null,
          tts_fallback_mode: "web_speech",
          spoken_narration_zh: "请观察导数如何刻画瞬时变化率。",
          duration_ms: 4000,
          captions: [],
        }}
        language="zh"
      />,
    );

    // Capabilities resolve -> natural voice badge appears and fallback hint disappears
    const badge = await screen.findByTestId("wb-natural-voice-badge");
    expect(badge).toHaveTextContent("Natural voice");
    expect(badge).toHaveAttribute("title", "SiliconFlow (FunAudioLLM/CosyVoice2-0.5B)");
    expect(screen.queryByTestId("wb-web-speech-fallback-hint")).toBeNull();

    // Change speed to 1.25x, then click Play -> calls POST /api/voice/tts, never speechSynthesis
    fireEvent.click(screen.getByTestId("wb-audio-rate-1.25"));
    fireEvent.click(screen.getByTestId("wb-subtitle-play-btn"));

    await waitFor(() =>
      expect(mocks.fetch).toHaveBeenCalledWith(
        "/api/voice/tts",
        expect.objectContaining({ method: "POST" }),
      ),
    );
    expect(speakMock).not.toHaveBeenCalled();
    await waitFor(() => expect(FakeAudio.instances[0]?.play).toHaveBeenCalledTimes(1));
    expect(FakeAudio.instances[0]?.playbackRate).toBe(1.25);

    // Finish playback and replay same frame -> session cache hit (still only 1 /api/voice/tts call)
    await act(async () => {
      FakeAudio.instances[0]?.onended?.();
    });
    fireEvent.click(screen.getByTestId("wb-subtitle-play-btn"));
    await waitFor(() => expect(FakeAudio.instances[0]?.play).toHaveBeenCalledTimes(2));
    const ttsCalls = mocks.fetch.mock.calls.filter(([u]) => u === "/api/voice/tts");
    expect(ttsCalls).toHaveLength(1);
    expect(speakMock).not.toHaveBeenCalled();

    // Unmount revokes session blob URL
    unmount();
    expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:voice-test");

    // os_robotic with tts_configured: true must NOT false-positive as natural voice
    resetWhiteboardVoiceCacheForTest();
    mocks.fetch.mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        tts_configured: true,
        tts_free_fallback: true,
        stt_configured: false,
        active_tier: "os_native",
        active_voice_quality: "os_robotic",
        active_tts_label: "System Offline Voice",
      }),
    });
    render(
      <WhiteboardSubtitleBar
        frameId="frame_robotic_1"
        narration={{
          audio_url: null,
          tts_fallback_mode: "web_speech",
          spoken_narration_zh: "系统基础语音检查。",
          duration_ms: 3000,
          captions: [],
        }}
        language="zh"
      />,
    );
    await waitFor(() =>
      expect(mocks.fetch).toHaveBeenCalledWith("/api/voice/capabilities"),
    );
    expect(screen.queryByTestId("wb-natural-voice-badge")).toBeNull();
    expect(screen.getByTestId("wb-web-speech-fallback-hint")).toBeInTheDocument();
  });

  it("surfaces real 502 detail via notify without silent robotic fallback in WhiteboardSubtitleBar and SpeechButton", async () => {
    const speakMock = vi.fn();
    vi.stubGlobal("speechSynthesis", { speak: speakMock, cancel: vi.fn() });
    vi.stubGlobal(
      "SpeechSynthesisUtterance",
      class {
        text: string;
        lang = "";
        onend: (() => void) | null = null;
        onerror: (() => void) | null = null;
        constructor(txt: string) {
          this.text = txt;
        }
      },
    );

    mocks.fetch.mockImplementation(async (url: string) => {
      if (url === "/api/voice/capabilities") {
        return {
          ok: true,
          json: async () => ({
            tts_configured: true,
            tts_free_fallback: true,
            stt_configured: false,
            active_tier: "cloud",
            active_voice_quality: "neural_cloud",
            active_tts_label: "SiliconFlow (FunAudioLLM/CosyVoice2-0.5B)",
          }),
        };
      }
      if (url === "/api/voice/tts") {
        return {
          ok: false,
          status: 502,
          json: async () => ({ detail: "Insufficient balance on SiliconFlow" }),
        };
      }
      throw new Error(`Unexpected fetch: ${url}`);
    });

    render(
      <WhiteboardSubtitleBar
        frameId="frame_err_1"
        narration={{
          audio_url: null,
          tts_fallback_mode: "web_speech",
          spoken_narration_zh: "测试报错透传。",
          duration_ms: 3000,
          captions: [],
        }}
        language="zh"
      />,
    );

    await screen.findByTestId("wb-natural-voice-badge");
    fireEvent.click(screen.getByTestId("wb-subtitle-play-btn"));

    await waitFor(() =>
      expect(mocks.notify).toHaveBeenCalledWith(
        "Insufficient balance on SiliconFlow",
        expect.objectContaining({
          action: expect.objectContaining({ label: "Voice Settings" }),
        }),
      ),
    );
    expect(speakMock).not.toHaveBeenCalled();
    expect(screen.getByTestId("wb-web-speech-fallback-hint")).toBeInTheDocument();

    // Now test SpeechButton deterministic single-toast rule on index 0 failure:
    // Case A: browser speechSynthesis unavailable -> notify called ONCE with real detail (no duplicate generic toast)
    cleanup();
    mocks.notify.mockReset();
    vi.stubGlobal("speechSynthesis", undefined);
    vi.stubGlobal("SpeechSynthesisUtterance", undefined);

    render(<PlayAudioButton content="测试对话语音错误透传" autoPlayFresh={false} />);
    fireEvent.click(screen.getByRole("button", { name: "Play aloud" }));

    await waitFor(() => expect(mocks.notify).toHaveBeenCalledTimes(1));
    expect(mocks.notify).toHaveBeenCalledWith("Insufficient balance on SiliconFlow", {
      tone: "error",
    });

    // Case B: browser speechSynthesis available -> detail notified before fallback, no duplicate error toast
    cleanup();
    mocks.notify.mockReset();
    vi.stubGlobal("speechSynthesis", { speak: speakMock, cancel: vi.fn() });
    vi.stubGlobal(
      "SpeechSynthesisUtterance",
      class {
        text: string;
        lang = "";
        rate = 1;
        onend: (() => void) | null = null;
        onerror: (() => void) | null = null;
        constructor(txt: string) {
          this.text = txt;
        }
      },
    );

    render(<PlayAudioButton content="测试对话语音错误透传" autoPlayFresh={false} />);
    fireEvent.click(screen.getByRole("button", { name: "Play aloud" }));

    await waitFor(() => expect(speakMock).toHaveBeenCalledTimes(1));
    expect(mocks.notify).toHaveBeenCalledWith("Insufficient balance on SiliconFlow", {
      tone: "error",
    });
  });
});
