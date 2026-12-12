import React from "react";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import {
  CHUNK_DURATION_SEC,
  MAX_PEAK_HEAP_BYTES,
  PcmChunkAccumulator,
  TARGET_CHANNELS,
  TARGET_SAMPLE_RATE,
  decodeFileInStreamingChunks,
  isWebCodecsAudioDecoderSupported,
  shouldUseStreamingWebCodecs,
  type AudioDataLike,
  type DecodedPcmChunk,
} from "@/features/reading-asr/workers/audio-chunk-decoder.worker";
import {
  LECTURE_AUDIO_ACCEPT,
  importLectureAudioWithWorker,
  ingestLectureSegmentToWiki,
  cancelLocalTranscription,
  startFallbackLocalTranscription,
  uploadAudioChunksSerially,
} from "@/features/reading-asr/transport/asr-upload-client";
import { LectureAudioImportCard } from "@/features/reading-asr/components/LectureAudioImportCard";
import { OfflineMultimodalPacksCard } from "@/features/settings/sections/models/OfflineMultimodalPacksCard";
import { LocalVoicePacksCard } from "@/features/settings/sections/models/LocalVoicePacksCard";

const mocks = vi.hoisted(() => ({
  apiFetch: vi.fn(),
  apiRequest: vi.fn(),
  notify: vi.fn(),
  getReadingOcrCapabilities: vi.fn(),
}));

vi.mock("@/shared/api/client", async (orig) => {
  const actual = await orig<typeof import("@/shared/api/client")>();
  return {
    ...actual,
    apiFetch: (...args: unknown[]) => mocks.apiFetch(...args),
    apiUrl: (p: string) => p,
  };
});

vi.mock("@/shared/api/typed-client", () => ({
  apiRequest: (...args: unknown[]) => mocks.apiRequest(...args),
}));

vi.mock("@/lib/notifications", () => ({
  notify: (...args: unknown[]) => mocks.notify(...args),
}));

vi.mock("@/features/reading-ocr/transport/offline-ocr-client", () => ({
  getReadingOcrCapabilities: (...args: unknown[]) =>
    mocks.getReadingOcrCapabilities(...args),
}));

function buildSyntheticOggOpusPacketFile(name = "lecture.opus"): File {
  // Minimal valid OggS page with 1 audio segment (16 bytes)
  const segLen = 16;
  const page = new Uint8Array(27 + 1 + segLen);
  page.set([0x4f, 0x67, 0x67, 0x53], 0); // "OggS"
  page[26] = 1; // 1 segment
  page[27] = segLen;
  return new File([page], name, { type: "audio/opus" });
}

describe("Batch X1 Track T4 — WebCodecs Streaming Worker, ASR Client & Pack UI", () => {
  beforeEach(async () => {
    vi.clearAllMocks();
    await initI18n("en");
  });

  afterEach(() => {
    cleanup();
  });

  it("enforces WebCodecs streaming threshold (> 900s or unknown) and bounded 120s 16kHz mono PCM16 chunks (< 25 MB heap)", async () => {
    expect(shouldUseStreamingWebCodecs(901)).toBe(true);
    expect(shouldUseStreamingWebCodecs(null)).toBe(true);
    expect(shouldUseStreamingWebCodecs(undefined)).toBe(true);
    expect(shouldUseStreamingWebCodecs(0)).toBe(true);
    expect(shouldUseStreamingWebCodecs(300)).toBe(false);

    const emitted: DecodedPcmChunk[] = [];
    // Use smaller test window (16,000 samples = 1s) to verify chunk splitting without slow CPU loop,
    // plus verify production defaults equal 120s @ 16kHz mono (< 25 MB).
    expect(CHUNK_DURATION_SEC).toBe(120);
    expect(TARGET_SAMPLE_RATE).toBe(16000);
    expect(TARGET_CHANNELS).toBe(1);
    expect(MAX_PEAK_HEAP_BYTES).toBe(25 * 1024 * 1024);

    const acc = new PcmChunkAccumulator((c) => {
      emitted.push(c);
    }, 16_000);

    // Push 2.5 seconds of stereo 48 kHz frames -> should yield 2 full 1s chunks + 0.5s final chunk
    const stereoLeft = new Float32Array(48_000 * 2.5).fill(0.25);
    const stereoRight = new Float32Array(48_000 * 2.5).fill(-0.25);
    acc.pushChannels([stereoLeft, stereoRight], 48_000);
    const total = await acc.flush(true);

    expect(total).toBe(3);
    expect(emitted).toHaveLength(3);
    expect(emitted[0].sampleRate).toBe(16000);
    expect(emitted[0].channels).toBe(1);
    expect(emitted[0].pcm16Bytes.byteLength).toBe(16_000 * 2);
    expect(emitted[2].isLast).toBe(true);
    expect(acc.peakBytes).toBeLessThan(MAX_PEAK_HEAP_BYTES);

    // Verify WebCodecs AudioDecoder streaming path without calling decodeAudioData
    const decodeAudioDataSpy = vi.fn();
    (globalThis as unknown as { AudioContext?: unknown }).AudioContext = class {
      decodeAudioData = decodeAudioDataSpy;
    };

    const closedFrames: number[] = [];
    class MockAudioDecoder {
      static async isConfigSupported() {
        return { supported: true };
      }
      state = "configured";
      private outputCb: (data: AudioDataLike) => void;
      constructor(init: { output: (data: AudioDataLike) => void }) {
        this.outputCb = init.output;
      }
      configure() {}
      decode() {
        const fakeData: AudioDataLike = {
          numberOfFrames: 1600,
          numberOfChannels: 1,
          sampleRate: 16000,
          copyTo: (dest) => {
            if (dest instanceof Float32Array) {
              dest.fill(0.1);
            }
          },
          close: () => {
            closedFrames.push(1);
          },
        };
        this.outputCb(fakeData);
      }
      async flush() {}
      close() {
        this.state = "closed";
      }
    }
    class MockEncodedAudioChunk {
      constructor(public readonly init: unknown) {}
    }

    const file = buildSyntheticOggOpusPacketFile("long-lecture.opus");
    const streamedChunks: DecodedPcmChunk[] = [];
    const outcome = await decodeFileInStreamingChunks(file, {
      durationSec: 1800,
      onChunk: (c) => {
        streamedChunks.push(c);
      },
      webCodecsScope: {
        AudioDecoder: MockAudioDecoder,
        EncodedAudioChunk: MockEncodedAudioChunk,
      },
    });

    expect(outcome.mode).toBe("webcodecs_stream");
    if (outcome.mode === "webcodecs_stream") {
      expect(outcome.totalChunks).toBe(1);
      expect(outcome.peakHeapBytes).toBeLessThan(MAX_PEAK_HEAP_BYTES);
    }
    expect(closedFrames.length).toBe(1);
    expect(decodeAudioDataSpy).not.toHaveBeenCalled();

    // Graceful fallback when WebCodecs AudioDecoder is unavailable (e.g. JSDOM)
    expect(isWebCodecsAudioDecoderSupported({})).toBe(false);
    const fallbackOutcome = await decodeFileInStreamingChunks(file, {
      durationSec: 1800,
      onChunk: () => undefined,
      webCodecsScope: {},
    });
    expect(fallbackOutcome).toEqual({
      mode: "fallback_direct_upload",
      reason: "webcodecs_unavailable_long_audio",
    });
  });

  it("uploads PCM16 chunks serially with 2x per-chunk retry, AbortSignal cancel, and Wiki lecture_asr ingest", async () => {
    const chunks: DecodedPcmChunk[] = [
      {
        chunkIndex: 0,
        chunkStartMs: 0,
        durationMs: 120_000,
        sampleRate: 16000,
        channels: 1,
        pcm16Bytes: new Uint8Array([1, 2, 3, 4]),
        isLast: false,
      },
      {
        chunkIndex: 1,
        chunkStartMs: 120_000,
        durationMs: 60_000,
        sampleRate: 16000,
        channels: 1,
        pcm16Bytes: new Uint8Array([5, 6]),
        isLast: true,
      },
    ];

    // Chunk 0 fails twice (503) then succeeds on 3rd attempt (2x retry)
    let chunk0Calls = 0;
    mocks.apiFetch.mockImplementation(async (_url: string, init?: RequestInit) => {
      const form = init?.body as FormData;
      const idx = String(form.get("chunk_index"));
      if (idx === "0") {
        chunk0Calls += 1;
        if (chunk0Calls <= 2) {
          return new Response(JSON.stringify({ detail: "temporary" }), { status: 503 });
        }
      }
      return new Response(
        JSON.stringify({
          material_id: "mat-lecture-1",
          job_id: "job-1",
          chunk_index: Number(idx),
          received_chunks: Number(idx) + 1,
          total_chunks: 2,
          finalize: form.get("finalize") === "true",
          status: form.get("finalize") === "true" ? "queued" : "receiving",
        }),
        { status: 200 },
      );
    });

    const progressUpdates: number[] = [];
    const results = await uploadAudioChunksSerially({
      materialId: "mat-lecture-1",
      chunks,
      language: "zh",
      maxRetriesPerChunk: 2,
      onProgress: (p) => progressUpdates.push(p.uploadedChunks),
    });

    expect(chunk0Calls).toBe(3);
    expect(results).toHaveLength(2);
    expect(progressUpdates).toEqual([1, 2]);

    const secondCallForm = mocks.apiFetch.mock.calls[3]?.[1]?.body as FormData;
    const uploadId = secondCallForm.get("upload_id");
    expect(uploadId).toBeTruthy();
    for (const [, init] of mocks.apiFetch.mock.calls) {
      expect(init.body.get("upload_id")).toBe(uploadId);
    }
    expect(secondCallForm.get("chunk_index")).toBe("1");
    expect(secondCallForm.get("total_chunks")).toBe("2");
    expect(secondCallForm.get("sample_rate")).toBe("16000");
    expect(secondCallForm.get("channels")).toBe("1");
    expect(secondCallForm.get("finalize")).toBe("true");
    expect(secondCallForm.get("language")).toBe("zh");

    // Verify AbortSignal cancellation stops before second chunk
    mocks.apiFetch.mockReset();
    const controller = new AbortController();
    mocks.apiFetch.mockImplementationOnce(async () => {
      controller.abort();
      return new Response(
        JSON.stringify({
          material_id: "mat-lecture-1",
          job_id: "job-1",
          chunk_index: 0,
          received_chunks: 1,
          total_chunks: 2,
          finalize: false,
          status: "receiving",
        }),
        { status: 200 },
      );
    });

    await expect(
      uploadAudioChunksSerially({
        materialId: "mat-lecture-1",
        chunks,
        signal: controller.signal,
      }),
    ).rejects.toMatchObject({ name: "AbortError" });
    expect(mocks.apiFetch).toHaveBeenCalledTimes(1);

    // Verify Wiki ingest payload uses source_kind="lecture_asr" and non-mutating flags
    mocks.apiRequest.mockResolvedValueOnce({
      ingest_id: "ing-1",
      target_page_key: "materials/mat-lecture-1",
    });
    const wikiRes = await ingestLectureSegmentToWiki({
      materialId: "mat-lecture-1",
      title: "Lecture #t=01:05",
      excerptMarkdown: "Euler identity",
      audioTimestampSec: 65,
    });
    expect(wikiRes.ingest_id).toBe("ing-1");
    expect(mocks.apiRequest).toHaveBeenCalledWith(
      "post",
      "/api/wiki/ingest",
      expect.objectContaining({
        body: expect.objectContaining({
          source_kind: "lecture_asr",
          audio_timestamp_sec: 65,
          metadata: { mutates_verified_mastered: false, mutates_fsrs: false },
        }),
      }),
    );
  });

  it("rejects missing or failed fallback jobs and cancels the exact acknowledged job", async () => {
    mocks.apiFetch.mockResolvedValueOnce({ ok: false, status: 503 });
    await expect(startFallbackLocalTranscription("m", 2)).rejects.toMatchObject({ status: 503 });
    for (const result of [{}, { job: { state: "queued" } }, { job: { id: "j", state: "failed", error: "asr_pack_not_installed" } }]) {
      mocks.apiFetch.mockResolvedValueOnce({ ok: true, json: async () => result });
      await expect(startFallbackLocalTranscription("m", 2)).rejects.toThrow();
    }
    mocks.apiFetch.mockResolvedValueOnce({ ok: true, json: async () => ({ job: { id: "j", state: "cancelled" } }) });
    await cancelLocalTranscription("m", "j");
    expect(mocks.apiFetch).toHaveBeenLastCalledWith("/api/reading/materials/m/local-transcription/j/cancel", { method: "POST" });
  });

  it("renders LectureAudioImportCard with supported extensions, #t=mm:ss jumps, non-destructive formula_drafts KaTeX toggle, and Wiki ingest", async () => {
    mocks.apiRequest.mockResolvedValue({
      ingest_id: "ing-seg-1",
      target_page_key: "lecture/note",
    });

    render(
      <LectureAudioImportCard
        defaultExpanded
        initialMaterialId="mat-lec-42"
        initialSegments={[
          {
            locator: 1,
            text: "Let us integrate x squared from zero to one",
            raw_text: "Let us integrate x squared from zero to one",
            title: "01:05",
            source_href: "#t=65.000",
            start_sec: 65,
            formula_drafts: [
              {
                draft_id: "d1",
                raw_phrase: "integrate x squared from zero to one",
                latex: "\\int_0^1 x^2\\,dx",
                confidence: 0.92,
                confirmed: false,
              },
            ],
          },
        ]}
      />,
    );

    const fileInput = screen.getByTestId("lecture-asr-file-input") as HTMLInputElement;
    expect(fileInput.accept).toBe(LECTURE_AUDIO_ACCEPT);
    for (const ext of [".wav", ".mp3", ".m4a", ".opus", ".ogg", ".webm"]) {
      expect(fileInput.accept).toContain(ext);
    }

    const jumpLink = screen.getByTestId("lecture-segment-jump-1");
    expect(jumpLink).toHaveTextContent("#t=01:05");
    expect(jumpLink).toHaveAttribute("href", "#t=01:05");

    // Raw text remains preserved and KaTeX preview renders
    expect(screen.getByTestId("lecture-segment-raw-1")).toHaveTextContent(
      "Let us integrate x squared from zero to one",
    );
    const katexPreview = screen.getByTestId("lecture-formula-katex-1-0");
    expect(katexPreview.querySelector(".katex")).not.toBeNull();

    // Non-destructive confirm <-> keep-raw toggle
    const toggleBtn = screen.getByTestId("lecture-formula-toggle-1-0");
    expect(toggleBtn).toHaveAttribute("aria-pressed", "false");
    fireEvent.click(toggleBtn);
    expect(toggleBtn).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByTestId("lecture-segment-raw-1")).toHaveTextContent(
      "Let us integrate x squared from zero to one",
    );
    fireEvent.click(toggleBtn);
    expect(toggleBtn).toHaveAttribute("aria-pressed", "false");

    // Confirm formula and save to Personal Wiki
    fireEvent.click(toggleBtn);
    fireEvent.click(screen.getByTestId("lecture-save-wiki-1"));
    await waitFor(() => {
      expect(mocks.apiRequest).toHaveBeenCalledWith(
        "post",
        "/api/wiki/ingest",
        expect.objectContaining({
          body: expect.objectContaining({
            source_kind: "lecture_asr",
            material_id: "mat-lec-42",
            audio_timestamp_sec: 65,
          }),
        }),
      );
    });
    expect(await screen.findByTestId("lecture-save-wiki-1")).toHaveTextContent(
      "Saved to Wiki",
    );
  });

  it("renders OfflineMultimodalPacksCard with ocr-umi-rapid-v1, sensevoice-small-int8-onnx, RAM mutex, and read-only Umi-OCR loopback probe", async () => {
    mocks.apiRequest.mockImplementation(async (method: string, route: string) => {
      if (method === "get" && route === "/api/local-packs") {
        return {
          schema_version: 2,
          onnx_runtime_available: true,
          packs: [
            {
              asset_domain: "ocr_formula",
              pack_id: "ocr-umi-rapid-v1",
              display_name: {
                zh: "离线公式与版面识别引擎包",
                en: "Offline Formula & Layout OCR Pack",
              },
              engine: "onnxruntime",
              license_spdx: "MIT",
              total_bytes: 0,
              min_ram_gb: 4,
              files: [],
              runtime_state: { status: "not_installed", downloaded_bytes: 0 },
            },
            {
              asset_domain: "asr_lecture",
              pack_id: "sensevoice-small-int8-onnx",
              display_name: {
                zh: "离线课堂语音转写包",
                en: "Offline Lecture ASR Pack (SenseVoice ONNX)",
              },
              engine: "onnxruntime",
              license_spdx: "Apache-2.0",
              mutex_group: "heavy_local_llm",
              total_bytes: 0,
              min_ram_gb: 4,
              files: [],
              runtime_state: { status: "not_installed", downloaded_bytes: 0 },
            },
          ],
        };
      }
      return {};
    });

    mocks.getReadingOcrCapabilities
      .mockResolvedValueOnce({
        local_formula_ocr_available: false,
        umi_ocr_available: false,
        umi_ocr_url: "http://127.0.0.1:1224",
        vlm_available: false,
        recommended_engine: "vlm",
      })
      .mockResolvedValueOnce({
        local_formula_ocr_available: false,
        umi_ocr_available: true,
        umi_ocr_url: "http://127.0.0.1:1224",
        vlm_available: false,
        recommended_engine: "umi_ocr",
      });

    render(<OfflineMultimodalPacksCard />);

    expect(await screen.findByTestId("offline-multimodal-pack-ocr-umi-rapid-v1")).toBeInTheDocument();
    expect(screen.getByTestId("offline-multimodal-pack-sensevoice-small-int8-onnx")).toBeInTheDocument();
    expect(screen.getByTestId("offline-pack-mutex-sensevoice-small-int8-onnx")).toBeInTheDocument();
    expect(screen.getByTestId("offline-pack-awaiting-ocr-umi-rapid-v1")).toBeInTheDocument();

    // Umi-OCR loopback URL is read-only (no arbitrary URL <input>) + manual re-probe works
    expect(screen.getByTestId("umi-ocr-loopback-url")).toHaveTextContent("http://127.0.0.1:1224");
    expect(screen.queryByRole("textbox")).toBeNull();
    expect(screen.getByTestId("umi-ocr-status-badge")).toHaveTextContent("Not detected locally");

    await act(async () => {
      fireEvent.click(screen.getByTestId("umi-ocr-reprobe-btn"));
    });

    await waitFor(() => {
      expect(mocks.getReadingOcrCapabilities).toHaveBeenCalledWith({
        forceProbe: true,
      });
    });
    expect(screen.getByTestId("umi-ocr-status-badge")).toHaveTextContent("Loopback online");
    expect(document.body.textContent).not.toMatch(/sherpa[-_]?onnx/i);
  });

  it("renders LocalVoicePacksCard with qwen3-tts-12hz-0.6b (>=12 GB RAM, Apache-2.0, mutex, awaiting-mirror) and kokoro-v1.1-zh-q8 (8 GB fallback)", async () => {
    mocks.apiRequest.mockImplementation(async (method: string, route: string) => {
      if (method === "get" && route === "/api/voice/local-packs") {
        return {
          onnx_runtime_available: true,
          os_native_available: true,
          packs: [
            {
              pack_id: "kokoro-v1.1-zh-q8",
              display_name: { zh: "Kokoro 语音包", en: "Lucern Kokoro Bilingual" },
              license_spdx: "Apache-2.0",
              total_bytes: 130_495_025,
              sample_rate: 24000,
              languages: ["zh", "en"],
              runtime_state: { status: "not_installed", downloaded_bytes: 0, error_code: null },
            },
          ],
        };
      }
      return {};
    });

    mocks.apiFetch.mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          packs: [
            {
              asset_domain: "voice_tts",
              pack_id: "kokoro-v1.1-zh-q8",
              display_name: { zh: "Kokoro 语音包", en: "Lucern Kokoro Bilingual" },
              license_spdx: "Apache-2.0",
              total_bytes: 130_495_025,
              min_ram_gb: 8,
              sample_rate: 24000,
              languages: ["zh", "en"],
              files: [{ relative_path: "onnx/model_quantized.onnx", size_bytes: 127356597, sha256: "abc" }],
              runtime_state: { status: "not_installed", downloaded_bytes: 0, error_code: null },
            },
            {
              asset_domain: "voice_tts",
              pack_id: "qwen3-tts-12hz-0.6b",
              display_name: { zh: "Qwen3-TTS-12Hz-0.6B 语音包", en: "Qwen3-TTS-12Hz-0.6B Voice Pack" },
              license_spdx: "Apache-2.0",
              total_bytes: 0,
              min_ram_gb: 12,
              mutex_group: "heavy_local_llm",
              fallback_pack_id: "kokoro-v1.1-zh-q8",
              sample_rate: 24000,
              languages: ["zh", "en"],
              files: [],
              pending_sources: [{ mirror_id: "huggingface", url: "https://huggingface.co/Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice" }],
              runtime_state: { status: "not_installed", downloaded_bytes: 0, error_code: null },
            },
          ],
        }),
        { status: 200 },
      ),
    );

    render(<LocalVoicePacksCard />);

    const qwenCard = await screen.findByTestId("local-voice-pack-qwen3-tts-12hz-0.6b");
    expect(qwenCard).toHaveTextContent("Expressive Bilingual Offline Voice Pack");
    expect(qwenCard).not.toHaveTextContent("Qwen3-TTS-12Hz-0.6B");
    expect(qwenCard).toHaveTextContent("Apache-2.0");
    expect(qwenCard).toHaveTextContent(">= 12 GB RAM recommended");
    const mutexNote = screen.getByTestId("local-voice-pack-mutex-qwen3-tts-12hz-0.6b");
    expect(mutexNote).toHaveTextContent("lightweight voice pack");
    expect(mutexNote).not.toHaveTextContent("kokoro-v1.1-zh-q8");
    expect(screen.getByTestId("local-voice-pack-awaiting-qwen3-tts-12hz-0.6b")).toBeInTheDocument();

    const kokoroCard = screen.getByTestId("local-voice-pack-kokoro-v1.1-zh-q8");
    expect(kokoroCard).toHaveTextContent("Lucern Lightweight Bilingual Offline Voice Pack");
    expect(kokoroCard).toHaveTextContent("8 GB RAM fallback");
    expect(screen.getByTestId("local-voice-pack-download-kokoro-v1.1-zh-q8")).toBeInTheDocument();

    expect(document.body.textContent).not.toMatch(/sherpa[-_]?onnx|IndexTTS|Qwen3-TTS-12Hz-0\.6B|kokoro-v1\.1-zh-q8/i);
  });

  it("marks exact-multiple 120s boundary chunks with isLast=true, clamps underestimated total_chunks, and re-probes capabilities with forceProbe=true on uninstall", async () => {
    // 1. Exact multiple of chunkMaxSamples -> final chunk must still carry isLast=true
    const exactEmitted: DecodedPcmChunk[] = [];
    const exactAcc = new PcmChunkAccumulator((c) => {
      exactEmitted.push(c);
    }, 16_000);
    exactAcc.pushChannels([new Float32Array(32_000).fill(0.2)], 16_000);
    const exactTotal = await exactAcc.flush(true);
    expect(exactTotal).toBe(2);
    expect(exactEmitted).toHaveLength(2);
    expect(exactEmitted[0].isLast).toBe(false);
    expect(exactEmitted[1].isLast).toBe(true);

    // 2. Worker emits 2 chunks while estimatedTotalChunks=1 (boundary underestimate):
    //    total_chunks must clamp >= chunkIndex + 1 and final chunk must send finalize=true + ack
    const postedToWorker: unknown[] = [];
    class FakeStreamWorker {
      onmessage: ((ev: MessageEvent) => void) | null = null;
      onerror: ((ev: ErrorEvent) => void) | null = null;
      postMessage(msg: { type: string; jobId: string }) {
        postedToWorker.push(msg);
        if (msg.type === "start") {
          queueMicrotask(() => {
            this.onmessage?.({
              data: {
                type: "chunk",
                jobId: msg.jobId,
                chunk: {
                  chunkIndex: 0,
                  chunkStartMs: 0,
                  durationMs: 120_000,
                  sampleRate: 16000,
                  channels: 1,
                  pcm16Bytes: new Uint8Array([1, 2]),
                  isLast: false,
                },
                totalEstimatedChunks: 1,
                peakHeapBytes: 4096,
              },
            } as MessageEvent);
            this.onmessage?.({
              data: {
                type: "chunk",
                jobId: msg.jobId,
                chunk: {
                  chunkIndex: 1,
                  chunkStartMs: 120_000,
                  durationMs: 120_000,
                  sampleRate: 16000,
                  channels: 1,
                  pcm16Bytes: new Uint8Array([3, 4]),
                  isLast: true,
                },
                totalEstimatedChunks: 1,
                peakHeapBytes: 4096,
              },
            } as MessageEvent);
            this.onmessage?.({
              data: {
                type: "complete",
                jobId: msg.jobId,
                totalChunks: 2,
                peakHeapBytes: 4096,
              },
            } as MessageEvent);
          });
        }
      }
      terminate() {}
    }

    mocks.apiFetch.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url.includes("/audio-chunks")) {
        const form = init?.body as FormData;
        return new Response(
          JSON.stringify({
            material_id: "mat-exact-240s",
            job_id: "job-exact-1",
            chunk_index: Number(form.get("chunk_index")),
            received_chunks: Number(form.get("chunk_index")) + 1,
            total_chunks: Number(form.get("total_chunks")),
            finalize: form.get("finalize") === "true",
            status: form.get("finalize") === "true" ? "queued" : "receiving",
          }),
          { status: 200 },
        );
      }
      if (url.includes("/transcript")) {
        return new Response(
          JSON.stringify({ material_id: "mat-exact-240s", revision: 2, segments: [] }),
          { status: 200 },
        );
      }
      return new Response("{}", { status: 404 });
    });

    const importRes = await importLectureAudioWithWorker({
      file: buildSyntheticOggOpusPacketFile("exact-240s.opus"),
      materialId: "mat-exact-240s",
      durationSec: 119,
      language: "en",
      createWorker: () => new FakeStreamWorker() as unknown as Worker,
    });
    expect(importRes.uploadedChunks).toBe(2);

    const chunkCalls = mocks.apiFetch.mock.calls.filter(([u]) =>
      String(u).includes("/audio-chunks"),
    );
    expect(chunkCalls).toHaveLength(2);
    const firstForm = chunkCalls[0]?.[1]?.body as FormData;
    const secondForm = chunkCalls[1]?.[1]?.body as FormData;
    expect(Number(firstForm.get("chunk_index"))).toBe(0);
    expect(Number(firstForm.get("total_chunks"))).toBeGreaterThanOrEqual(1);
    expect(firstForm.get("finalize")).toBe("false");
    expect(Number(secondForm.get("chunk_index"))).toBe(1);
    expect(Number(secondForm.get("total_chunks"))).toBe(2);
    expect(secondForm.get("finalize")).toBe("true");
    expect(postedToWorker.some((m) => (m as { type?: string }).type === "ack")).toBe(true);

    // 3. Uninstalling ocr-umi-rapid-v1 triggers probeCapabilities(true) to bypass 30s cache
    cleanup();
    vi.clearAllMocks();
    let installed = true;
    mocks.apiRequest.mockImplementation(async (method: string, route: string) => {
      if (method === "get" && route === "/api/local-packs") {
        return {
          schema_version: 2,
          onnx_runtime_available: true,
          packs: [
            {
              asset_domain: "ocr_formula",
              pack_id: "ocr-umi-rapid-v1",
              display_name: { zh: "公式识别", en: "Offline Formula OCR" },
              engine: "onnxruntime",
              license_spdx: "MIT",
              total_bytes: 0,
              files: [],
              runtime_state: {
                status: installed ? "ready" : "not_installed",
                downloaded_bytes: 0,
              },
            },
          ],
        };
      }
      if (method === "delete" && route === "/api/local-packs/{pack_id}") {
        installed = false;
        return {};
      }
      return {};
    });
    mocks.getReadingOcrCapabilities
      .mockResolvedValueOnce({
        local_formula_ocr_available: true,
        umi_ocr_available: false,
        umi_ocr_url: "http://127.0.0.1:1224",
        vlm_available: false,
        recommended_engine: "rapid_latex_onnx",
      })
      .mockResolvedValueOnce({
        local_formula_ocr_available: false,
        umi_ocr_available: false,
        umi_ocr_url: "http://127.0.0.1:1224",
        vlm_available: false,
        recommended_engine: "vlm",
      });

    render(<OfflineMultimodalPacksCard />);
    const card = await screen.findByTestId("offline-multimodal-pack-ocr-umi-rapid-v1");
    const removeBtn = card.querySelector("button");
    expect(removeBtn).not.toBeNull();
    fireEvent.click(removeBtn!);

    await waitFor(() => {
      expect(mocks.getReadingOcrCapabilities).toHaveBeenLastCalledWith({
        forceProbe: true,
      });
    });
  });
});
