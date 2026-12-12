import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import { useLiveAudioAsr } from "@/features/video-study/hooks/useLiveAudioAsr";

const transcribe = vi.hoisted(() => vi.fn());
vi.mock("@/features/video-study/api", () => ({ transcribeLectureWavChunk: transcribe }));

function setup() {
  const processor = { connect: vi.fn(), disconnect: vi.fn(), onaudioprocess: null as ((event: unknown) => void) | null };
  const track = { stop: vi.fn() };
  const stream = { getTracks: () => [track], getAudioTracks: () => [track], getVideoTracks: () => [] };
  vi.stubGlobal("navigator", { mediaDevices: { getDisplayMedia: async () => stream } });
  vi.stubGlobal("AudioContext", class {
    sampleRate = 16000;
    createMediaStreamSource() { return { connect: vi.fn() }; }
    createScriptProcessor() { return processor; }
    close() { return Promise.resolve(); }
  });
  const options = {
    enabled: true, allowLoopbackFallback: false, language: "en", playing: true,
    getCurrentSeconds: () => 42, armCapture: async () => true,
    onStatus: vi.fn(), onSegments: vi.fn(),
  };
  const hook = renderHook(
    (props) => useLiveAudioAsr({ ...options, ...props }),
    { initialProps: { workspaceId: "a", materialId: "m" } },
  );
  const input = new Float32Array(168000).fill(0.2);
  async function feed(count = 1) {
    await waitFor(() => expect(hook.result.current.captureTier).toBe("tier1_tab"));
    await act(async () => {
      for (let i = 0; i < count; i += 1) {
        processor.onaudioprocess!({ inputBuffer: { getChannelData: () => input } });
      }
    });
  }
  return { ...hook, ...options, feed, track };
}

describe("live audio ASR", () => {
  beforeEach(async () => {
    transcribe.mockReset();
    await initI18n("en");
  });
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("reports the exact failed window on network and engine failures", async () => {
    transcribe.mockRejectedValueOnce(new Error("offline")).mockResolvedValueOnce({ ok: false, engine: "failed" });
    const hook = setup();
    await hook.feed(2);
    expect(hook.onStatus).toHaveBeenCalledWith(expect.stringMatching(/failed at 42 s/));
    expect(hook.onStatus).toHaveBeenCalledTimes(2);
    expect(hook.onSegments).not.toHaveBeenCalled();
    expect(hook.result.current.busy).toBe(false);
  });

  it("reports overflow, aborts stale work and never forwards its late captions", async () => {
    let finish!: (value: unknown) => void;
    transcribe.mockImplementation(() => new Promise((resolve) => { finish = resolve; }));
    const hook = setup();
    await hook.feed(9);
    expect(transcribe).toHaveBeenCalledTimes(2);
    expect(hook.onStatus).toHaveBeenCalledWith(expect.stringMatching(/missing section at [0-9]+ s/));
    const signal = transcribe.mock.calls[0][0].signal;
    await act(async () => { hook.rerender({ workspaceId: "b", materialId: "new" }); });
    expect(signal.aborted).toBe(true);
    await act(async () => { finish({ ok: true, segments: [{ text: "old" }] }); });
    expect(hook.onSegments).not.toHaveBeenCalled();
    expect(transcribe).toHaveBeenCalledTimes(2);
    await hook.feed();
    const last = transcribe.mock.calls[2][0];
    expect(last).toMatchObject({ workspaceId: "b", materialId: "new" });
    hook.unmount();
    expect(last.signal.aborted).toBe(true);
    expect(hook.track.stop).toHaveBeenCalledTimes(2);
  });
});
