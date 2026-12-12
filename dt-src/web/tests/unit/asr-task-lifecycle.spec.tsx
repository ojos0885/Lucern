import React from "react";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import { LectureAudioImportCard } from "@/features/reading-asr/components/LectureAudioImportCard";
import type { LectureImportOptions } from "@/features/reading-asr/transport/asr-upload-client";

const client = vi.hoisted(() => ({
  importLectureAudioWithWorker: vi.fn(),
  cancelLocalTranscription: vi.fn(),
  getLocalTranscriptionStatus: vi.fn(),
  getLectureTranscript: vi.fn(),
}));

vi.mock("@/features/reading-asr/transport/asr-upload-client", async (original) => ({
  ...(await original<typeof import("@/features/reading-asr/transport/asr-upload-client")>()),
  ...client,
}));

const imported = vi.fn();
async function start() {
  render(<LectureAudioImportCard defaultExpanded onImported={imported} />);
  fireEvent.change(screen.getByTestId("lecture-asr-file-input"), {
    target: { files: [new File(["audio"], "test.opus")] },
  });
  await act(async () => { fireEvent.click(screen.getByTestId("lecture-asr-start-btn")); });
}
async function advance(ms: number) {
  await act(async () => { await vi.advanceTimersByTimeAsync(ms); });
}

describe("offline ASR task ownership", () => {
  beforeEach(async () => {
    await initI18n("en");
    vi.useFakeTimers();
    vi.resetAllMocks();
    client.cancelLocalTranscription.mockResolvedValue(undefined);
    vi.stubGlobal("URL", class extends URL {
      static createObjectURL = () => "blob:test";
      static revokeObjectURL = () => {};
    });
    client.importLectureAudioWithWorker.mockResolvedValue({
      materialId: "m", jobId: "j", status: "queued", segments: [],
      decodeMode: "webcodecs_stream", uploadedChunks: 2,
    });
  });

  afterEach(() => {
    cleanup();
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it.each([false, true])("aborts uploads and cancels only acknowledged receiving jobs (ack=%s)", async (ack) => {
    client.importLectureAudioWithWorker.mockImplementation((options: LectureImportOptions) => {
      if (ack) options.onJob?.("m", "receiving", "receiving");
      return new Promise(() => {});
    });
    await start();
    const signal = client.importLectureAudioWithWorker.mock.calls[0][0].signal;
    await act(async () => { fireEvent.click(screen.getByTestId("lecture-asr-cancel-btn")); });
    expect(signal.aborted).toBe(true);
    expect(client.cancelLocalTranscription).toHaveBeenCalledTimes(ack ? 1 : 0);
    if (ack) expect(client.cancelLocalTranscription).toHaveBeenCalledWith("m", "receiving");
    expect(screen.getByTestId("lecture-asr-start-btn")).toBeEnabled();
  });

  it("releases acknowledged chunks on a decoder failure", async () => {
    client.importLectureAudioWithWorker.mockImplementation(async (options: LectureImportOptions) => {
      options.onJob?.("m", "partial", "receiving");
      throw new Error("decoder failed");
    });
    await start();
    expect(client.cancelLocalTranscription).toHaveBeenCalledWith("m", "partial");
    expect(screen.getByText("decoder failed")).toBeInTheDocument();
    expect(screen.getByTestId("lecture-asr-start-btn")).toBeEnabled();
  });

  it("cleans up an abandoned receiving job but leaves a finalized job running on unmount", async () => {
    client.importLectureAudioWithWorker.mockImplementationOnce((options: LectureImportOptions) => {
      options.onJob?.("m", "unfinished", "receiving");
      return new Promise(() => {});
    });
    await start();
    cleanup();
    expect(client.cancelLocalTranscription).toHaveBeenCalledWith("m", "unfinished");
    await start();
    cleanup();
    await advance(15000);
    expect(client.cancelLocalTranscription).toHaveBeenCalledTimes(1);
    expect(client.getLocalTranscriptionStatus).not.toHaveBeenCalled();
  });

  it("serializes slow polls and cancels the server job after finalize even with a late response", async () => {
    let finish!: (value: unknown) => void;
    client.getLocalTranscriptionStatus.mockImplementation(() => new Promise((resolve) => { finish = resolve; }));
    await start();
    await advance(15000);
    expect(client.getLocalTranscriptionStatus).toHaveBeenCalledTimes(1);
    await act(async () => { fireEvent.click(screen.getByTestId("lecture-asr-cancel-btn")); });
    expect(client.cancelLocalTranscription).toHaveBeenCalledWith("m", "j");
    expect(client.getLocalTranscriptionStatus.mock.calls[0][1].aborted).toBe(true);
    await act(async () => { finish({ job: { id: "j", state: "completed" } }); });
    expect(client.getLectureTranscript).not.toHaveBeenCalled();
    expect(imported).not.toHaveBeenCalled();
  });

  it("reports three consecutive failures, backs off and recovers", async () => {
    client.getLocalTranscriptionStatus.mockRejectedValue(new Error("offline"));
    await start();
    await advance(10499);
    expect(client.getLocalTranscriptionStatus).toHaveBeenCalledTimes(2);
    await advance(1);
    expect(screen.getByText(/Unable to check transcription progress/)).toBeInTheDocument();
    client.getLocalTranscriptionStatus.mockResolvedValue({ job: { id: "j", state: "completed" } });
    client.getLectureTranscript.mockResolvedValue({ segments: [] });
    await advance(12000);
    expect(imported).toHaveBeenCalledWith("m");
    expect(screen.queryByText(/Unable to check/)).toBeNull();
    await advance(15000);
    expect(client.getLocalTranscriptionStatus).toHaveBeenCalledTimes(4);
  });

  it("never consumes subtitles from a replacement job", async () => {
    client.getLocalTranscriptionStatus.mockResolvedValue({ job: { id: "new", state: "completed" } });
    await start();
    await advance(5000);
    expect(screen.getByText(/different transcription is active/)).toBeInTheDocument();
    expect(client.getLectureTranscript).not.toHaveBeenCalled();
    expect(imported).not.toHaveBeenCalled();
  });
});
