import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useReadAloudSpeech } from "@/components/reading/use-read-aloud-speech";
import { readReadingAloudAudio } from "@/lib/reading-api";

vi.mock("@/lib/reading-api", () => ({ readReadingAloudAudio: vi.fn() }));
vi.mock("@/lib/browser-math-speech", () => ({
  prepareBrowserSpeech: async (text: string) => ({ text }),
}));

const speak = vi.fn();
const cancel = vi.fn();
const getVoices = vi.fn();
const input = {
  materialId: "lesson",
  locator: 1,
  locale: "zh-CN",
  fallbackText: "求极限",
  onPlaybackError: vi.fn(),
};
beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal("speechSynthesis", { speak, cancel, getVoices });
  vi.stubGlobal("SpeechSynthesisUtterance", class {});
  getVoices.mockReturnValue([{}]);
  vi.mocked(readReadingAloudAudio).mockRejectedValue(new DOMException("aborted", "AbortError"));
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.resetAllMocks();
});

it("reports the absence of voices and releases the button", async () => {
  getVoices.mockReturnValue([]);
  const { result } = renderHook(() => useReadAloudSpeech());
  await act(async () => {
    const pending = result.current.speak(input);
    await vi.advanceTimersByTimeAsync(0);
    await vi.advanceTimersByTimeAsync(600);
    expect(await pending).toBe(false);
  });
  expect(result.current.speaking).toBe(false);
  expect(speak).not.toHaveBeenCalled();
});

it.each(["onend", "onerror"])("does not overwrite synchronous %s with a stuck stop button", async (event) => {
  speak.mockImplementationOnce((utterance) => utterance[event]({ error: "synthesis-failed" }));
  const { result } = renderHook(() => useReadAloudSpeech());
  await act(async () => { await result.current.speak(input); });
  expect(result.current.speaking).toBe(false);
  expect(input.onPlaybackError).toHaveBeenCalledTimes(event === "onerror" ? 1 : 0);
});

it("recovers from a silent engine, ignoring late callbacks and cancellation", async () => {
  const { result } = renderHook(() => useReadAloudSpeech());
  await act(async () => { await result.current.speak(input); });
  expect(result.current.speaking).toBe(true);
  await act(async () => { await vi.advanceTimersByTimeAsync(6_000); });
  expect(result.current.speaking).toBe(false);
  expect(input.onPlaybackError).toHaveBeenCalledTimes(1);
  await act(async () => { await result.current.speak(input); });
  act(() => speak.mock.calls[0][0].onend?.());
  expect(result.current.speaking).toBe(true);
  act(() => result.current.stop());
  await act(async () => { await vi.advanceTimersByTimeAsync(6_000); });
  expect(result.current.speaking).toBe(false);
  expect(input.onPlaybackError).toHaveBeenCalledTimes(1);
});

it("cancels a pending request on navigation without speaking the previous page", async () => {
  let signal: AbortSignal | undefined;
  vi.mocked(readReadingAloudAudio).mockImplementationOnce((_id, _body, s) => {
    signal = s;
    return new Promise((_resolve, reject) => {
      s?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")));
    });
  });
  const { result } = renderHook(() => useReadAloudSpeech());
  const pending = result.current.speak(input);
  act(() => result.current.stop());
  expect(signal?.aborted).toBe(true);
  await act(async () => { await pending; });
  expect(result.current.speaking).toBe(false);
  expect(speak).not.toHaveBeenCalled();
  expect(input.onPlaybackError).not.toHaveBeenCalled();
});

it("also falls back on an empty audio body", async () => {
  vi.mocked(readReadingAloudAudio).mockResolvedValueOnce(new Blob());
  const { result } = renderHook(() => useReadAloudSpeech());
  await act(async () => { await result.current.speak(input); });
  expect(speak).toHaveBeenCalledOnce();
  act(() => result.current.stop());
});

it("bounds unresponsive audio requests and resets when a started voice loses its end event", async () => {
  vi.mocked(readReadingAloudAudio).mockReturnValueOnce(new Promise(() => {}));
  const { result } = renderHook(() => useReadAloudSpeech());
  await act(async () => {
    const pending = result.current.speak(input);
    await vi.advanceTimersByTimeAsync(10_100);
    expect(await pending).toBe(true);
  });
  expect(result.current.speaking).toBe(true);
  expect(speak).toHaveBeenCalledOnce();
  const utterance = speak.mock.calls[0][0];
  act(() => utterance.onstart());
  await act(async () => { await vi.advanceTimersByTimeAsync(5_000); });
  expect(result.current.speaking).toBe(false);
  expect(input.onPlaybackError).not.toHaveBeenCalled();
});
