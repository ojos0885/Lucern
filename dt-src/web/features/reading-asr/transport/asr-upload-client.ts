import { apiFetch, apiUrl } from "@/shared/api/client";
import { ApiError } from "@/shared/api/errors";
import { apiRequest } from "@/shared/api/typed-client";
import {
  CHUNK_DURATION_SEC,
  TARGET_CHANNELS,
  TARGET_SAMPLE_RATE,
  decodeFileInStreamingChunks,
  type DecodedPcmChunk,
  type WorkerOutboundMessage,
} from "../workers/audio-chunk-decoder.worker";

export const LECTURE_AUDIO_EXTENSIONS = [
  ".wav",
  ".mp3",
  ".m4a",
  ".opus",
  ".ogg",
  ".webm",
] as const;

export const LECTURE_AUDIO_ACCEPT = LECTURE_AUDIO_EXTENSIONS.join(",");

export type AsrLanguage = "auto" | "zh" | "en";

export interface AsrFormulaDraft {
  draft_id?: string;
  raw_phrase?: string;
  latex: string;
  confidence?: number;
  confirmed?: boolean;
}

export interface LectureTranscriptSegment {
  locator: number;
  text: string;
  raw_text?: string;
  title: string;
  source_href: string;
  start_sec?: number;
  formula_drafts?: AsrFormulaDraft[];
}

export interface AudioChunkUploadResponse {
  material_id: string;
  job_id: string;
  chunk_index: number;
  received_chunks: number;
  total_chunks: number;
  finalize: boolean;
  status: "receiving" | "queued" | "processing" | "completed" | "failed" | "cancelled" | "interrupted";
  error?: string;
}

export interface AsrUploadProgress {
  phase:
    | "preparing"
    | "decoding_and_uploading"
    | "transcribing"
    | "completed"
    | "fallback_direct_upload"
    | "cancelled";
  decodeMode: "webcodecs_stream" | "direct_upload_fallback";
  chunkIndex: number;
  totalChunks: number | null;
  uploadedChunks: number;
  percent: number;
  peakHeapBytes: number;
  jobStatus?: string;
  message?: string;
}

export interface UploadChunksOptions {
  materialId: string;
  chunks: readonly DecodedPcmChunk[];
  language?: AsrLanguage;
  signal?: AbortSignal;
  maxRetriesPerChunk?: number;
  onProgress?: (progress: AsrUploadProgress) => void;
}

export interface LectureImportOptions {
  file: File;
  materialId?: string;
  durationSec?: number | null;
  language?: AsrLanguage;
  signal?: AbortSignal;
  onProgress?: (progress: AsrUploadProgress) => void;
  createWorker?: () => Worker;
  onJob?: (materialId: string, jobId: string, state: string) => void;
}

export interface LectureImportResult {
  materialId: string;
  jobId: string | null;
  decodeMode: "webcodecs_stream" | "direct_upload_fallback";
  uploadedChunks: number;
  status: string;
  segments: LectureTranscriptSegment[];
}

function newUploadId(): string {
  return globalThis.crypto?.randomUUID?.() ?? `asr-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

function throwIfAborted(signal?: AbortSignal): void {
  if (signal?.aborted) {
    throw new DOMException("Upload cancelled", "AbortError");
  }
}

function isRetryableUploadError(err: unknown): boolean {
  if (err instanceof DOMException && err.name === "AbortError") return false;
  if (err instanceof ApiError) {
    if (err.code === "request_aborted") return false;
    return err.retryable || err.status === 408 || err.status === 429 || (err.status ?? 500) >= 500;
  }
  return true;
}

export function isSupportedLectureAudioFile(filename: string): boolean {
  const lower = filename.trim().toLowerCase();
  return LECTURE_AUDIO_EXTENSIONS.some((ext) => lower.endsWith(ext));
}

export async function probeAudioDurationSec(file: File): Promise<number | null> {
  if (
    typeof document === "undefined" ||
    typeof URL === "undefined" ||
    typeof URL.createObjectURL !== "function"
  ) {
    return null;
  }
  return new Promise<number | null>((resolve) => {
    const audio = document.createElement("audio");
    const objectUrl = URL.createObjectURL(file);
    let settled = false;
    const timer = globalThis.setTimeout(() => finish(null), 1500);
    const finish = (val: number | null) => {
      if (settled) return;
      settled = true;
      globalThis.clearTimeout(timer);
      audio.removeAttribute("src");
      try {
        audio.load();
      } catch {
        // Ignore cleanup errors in headless DOM
      }
      URL.revokeObjectURL(objectUrl);
      resolve(val);
    };
    audio.preload = "metadata";
    audio.onloadedmetadata = () => {
      const dur = audio.duration;
      finish(Number.isFinite(dur) && dur > 0 ? dur : null);
    };
    audio.onerror = () => finish(null);
    audio.src = objectUrl;
  });
}

export async function registerLectureAudioMaterial(
  file: File,
  signal?: AbortSignal,
): Promise<{
  material_id: string;
  revision: number;
  title: string;
  duration_seconds?: number;
}> {
  throwIfAborted(signal);
  const form = new FormData();
  form.append("file", file, file.name);
  const response = await apiFetch(apiUrl("/api/reading/materials"), {
    method: "POST",
    body: form,
    signal,
  });
  if (!response.ok) {
    let detail = `Failed to upload lecture file (${response.status})`;
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (typeof body?.detail === "string" && body.detail) detail = body.detail;
    } catch {
      // Keep status text fallback
    }
    throw new ApiError({
      code: `http_${response.status}`,
      message: detail,
      retryable: response.status >= 500,
      scope: "network",
      status: response.status,
    });
  }
  return (await response.json()) as {
    material_id: string;
    revision: number;
    title: string;
    duration_seconds?: number;
  };
}

export async function uploadSingleAudioChunk(
  materialId: string,
  chunk: DecodedPcmChunk,
  totalChunks: number,
  language: AsrLanguage,
  signal?: AbortSignal,
  maxRetriesPerChunk = 2,
  uploadId?: string,
  estimatedTotal = false,
): Promise<AudioChunkUploadResponse> {
  const maxAttempts = Math.max(1, maxRetriesPerChunk + 1);
  let lastError: unknown = null;

  for (let attempt = 0; attempt < maxAttempts; attempt += 1) {
    throwIfAborted(signal);
    const form = new FormData();
    if (uploadId) form.append("upload_id", uploadId);
    if (estimatedTotal && !chunk.isLast) form.append("estimated_total", "true");
    form.append("chunk_index", String(chunk.chunkIndex));
    form.append("total_chunks", String(Math.max(1, totalChunks)));
    form.append("sample_rate", String(TARGET_SAMPLE_RATE));
    form.append("channels", String(TARGET_CHANNELS));
    form.append("chunk_start_ms", String(Math.max(0, Math.round(chunk.chunkStartMs))));
    form.append("duration_ms", String(Math.max(0, Math.round(chunk.durationMs))));
    form.append("finalize", chunk.isLast ? "true" : "false");
    form.append("language", language);
    const copy = new Uint8Array(chunk.pcm16Bytes.byteLength);
    copy.set(chunk.pcm16Bytes);
    const chunkBlob = new Blob([copy.buffer], {
      type: "application/octet-stream",
    });
    form.append("audio_chunk", chunkBlob, `chunk_${chunk.chunkIndex}.pcm`);

    try {
      const response = await apiFetch(
        apiUrl(`/api/reading/materials/${encodeURIComponent(materialId)}/audio-chunks`),
        {
          method: "POST",
          body: form,
          signal,
        },
      );
      if (!response.ok) {
        let message = `Chunk ${chunk.chunkIndex} upload failed (${response.status})`;
        try {
          const body = (await response.json()) as { detail?: unknown };
          if (typeof body?.detail === "string" && body.detail) {
            message = body.detail;
          }
        } catch {
          // Non-JSON body
        }
        throw new ApiError({
          code: `http_${response.status}`,
          message,
          retryable: response.status === 408 || response.status === 429 || response.status >= 500,
          scope: "network",
          status: response.status,
        });
      }
      return (await response.json()) as AudioChunkUploadResponse;
    } catch (err) {
      lastError = err;
      if (attempt + 1 >= maxAttempts || !isRetryableUploadError(err)) {
        throw err;
      }
    }
  }

  throw lastError instanceof Error ? lastError : new Error("Chunk upload failed");
}

/**
 * Serial chunk upload orchestrator (`2x` per-chunk retry, `AbortSignal` support).
 */
export async function uploadAudioChunksSerially(
  options: UploadChunksOptions,
): Promise<AudioChunkUploadResponse[]> {
  const {
    materialId,
    chunks,
    language = "auto",
    signal,
    maxRetriesPerChunk = 2,
    onProgress,
  } = options;

  const uploadId = newUploadId();
  const responses: AudioChunkUploadResponse[] = [];
  const totalChunks = chunks.length;

  for (let i = 0; i < totalChunks; i += 1) {
    throwIfAborted(signal);
    const chunk = chunks[i];
    const effectiveChunk: DecodedPcmChunk =
      i === totalChunks - 1 && !chunk.isLast ? { ...chunk, isLast: true } : chunk;
    const res = await uploadSingleAudioChunk(
      materialId,
      effectiveChunk,
      totalChunks,
      language,
      signal,
      maxRetriesPerChunk,
      uploadId,
    );
    responses.push(res);
    onProgress?.({
      phase: effectiveChunk.isLast ? "transcribing" : "decoding_and_uploading",
      decodeMode: "webcodecs_stream",
      chunkIndex: effectiveChunk.chunkIndex,
      totalChunks,
      uploadedChunks: responses.length,
      percent: totalChunks > 0 ? Math.round((responses.length / totalChunks) * 100) : 100,
      peakHeapBytes: effectiveChunk.pcm16Bytes.byteLength,
      jobStatus: res.status,
    });
  }

  return responses;
}

export async function startFallbackLocalTranscription(
  materialId: string,
  baseRevision: number,
  language: AsrLanguage = "auto",
  signal?: AbortSignal,
): Promise<{ job: { id: string; state: string } }> {
  throwIfAborted(signal);
  const response = await apiFetch(
    apiUrl(`/api/reading/materials/${encodeURIComponent(materialId)}/local-transcription`),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        base_revision: Math.max(1, baseRevision),
        language,
      }),
      signal,
    },
  );
  if (!response.ok) {
    throw new ApiError({
      code: "asr_start_failed",
      message: "asr_start_failed",
      status: response.status,
      retryable: response.status >= 500,
      scope: "network",
    });
  }
  const result = await response.json();
  if (!result?.job?.id || !result.job.state) throw new Error("asr_start_failed");
  if (["failed", "cancelled", "interrupted"].includes(result.job.state)) {
    throw new Error(result.job.error || "asr_start_failed");
  }
  return result;
}

export async function cancelLocalTranscription(materialId: string, jobId: string) {
  const response = await apiFetch(
    apiUrl(`/api/reading/materials/${encodeURIComponent(materialId)}/local-transcription/${encodeURIComponent(jobId)}/cancel`),
    { method: "POST" },
  );
  if (!response.ok) throw new Error("asr_cancel_failed");
  const { job } = await response.json();
  if (job?.id !== jobId || job.state !== "cancelled") throw new Error("asr_cancel_failed");
}

export async function getLocalTranscriptionStatus(
  materialId: string,
  signal?: AbortSignal,
): Promise<{
  job?: {
    id?: string;
    state?: string;
    completed?: number;
    total?: number | null;
    error?: string | null;
  } | null;
  revision?: number;
}> {
  throwIfAborted(signal);
  const response = await apiFetch(
    apiUrl(`/api/reading/materials/${encodeURIComponent(materialId)}/local-transcription`),
    { cache: "no-store", signal },
  );
  if (!response.ok) {
    throw new ApiError({
      code: `http_${response.status}`,
      message: `Status request failed (${response.status})`,
      retryable: response.status >= 500,
      scope: "network",
      status: response.status,
    });
  }
  return (await response.json()) as {
    job?: {
      id?: string;
      state?: string;
      completed?: number;
      total?: number | null;
      error?: string | null;
    } | null;
    revision?: number;
  };
}

export async function getLectureTranscript(
  materialId: string,
  signal?: AbortSignal,
): Promise<{
  material_id: string;
  revision: number;
  segments: LectureTranscriptSegment[];
}> {
  throwIfAborted(signal);
  const response = await apiFetch(
    apiUrl(`/api/reading/materials/${encodeURIComponent(materialId)}/transcript`),
    { cache: "no-store", signal },
  );
  if (!response.ok) {
    throw new ApiError({
      code: `http_${response.status}`,
      message: `Transcript request failed (${response.status})`,
      retryable: response.status >= 500,
      scope: "network",
      status: response.status,
    });
  }
  return (await response.json()) as {
    material_id: string;
    revision: number;
    segments: LectureTranscriptSegment[];
  };
}

export async function ingestLectureSegmentToWiki(params: {
  materialId: string;
  title: string;
  excerptMarkdown: string;
  audioTimestampSec: number;
  idempotencyKey?: string;
}): Promise<{ ingest_id: string; target_page_key: string }> {
  const key =
    params.idempotencyKey ||
    `lecture-asr:${params.materialId}:${Math.round(params.audioTimestampSec * 1000)}`;
  const res = await apiRequest("post", "/api/wiki/ingest", {
    body: {
      source_kind: "lecture_asr",
      idempotency_key: key,
      material_id: params.materialId,
      audio_timestamp_sec: Math.max(0, params.audioTimestampSec),
      title: params.title,
      excerpt_markdown: params.excerptMarkdown,
      metadata: {
        mutates_verified_mastered: false,
        mutates_fsrs: false,
      },
    },
  });
  return {
    ingest_id: res.ingest_id,
    target_page_key: res.target_page_key,
  };
}

function defaultCreateWorker(): Worker {
  return new Worker(
    new URL("../workers/audio-chunk-decoder.worker.ts", import.meta.url),
    { type: "module" },
  );
}

/**
 * End-to-end client pipeline:
 * 1. Register material if needed (`POST /api/reading/materials`).
 * 2. Off-main-thread Web Worker streaming decode (`120s` `16 kHz mono PCM16` chunks).
 * 3. Serial upload to `POST /api/reading/materials/{material_id}/audio-chunks` with `2x` retry.
 * 4. Graceful fallback to server transcription when WebCodecs `AudioDecoder` is unavailable.
 */
export async function importLectureAudioWithWorker(
  options: LectureImportOptions,
): Promise<LectureImportResult> {
  const { file, language = "auto", signal, onProgress } = options;
  throwIfAborted(signal);

  onProgress?.({
    phase: "preparing",
    decodeMode: "webcodecs_stream",
    chunkIndex: 0,
    totalChunks: null,
    uploadedChunks: 0,
    percent: 0,
    peakHeapBytes: 0,
  });

  const probedDuration =
    options.durationSec !== undefined
      ? options.durationSec
      : await probeAudioDurationSec(file);

  let materialId = options.materialId ?? "";
  let baseRevision = 1;
  if (!materialId) {
    const registered = await registerLectureAudioMaterial(file, signal);
    materialId = registered.material_id;
    baseRevision = registered.revision || 1;
  }

  let jobId: string | null = null;
  let uploadedChunks = 0;
  let finalStatus = "";
  const uploadId = newUploadId();
  const acceptChunk = (res: AudioChunkUploadResponse) => {
    if (!res.job_id || (jobId && jobId !== res.job_id)) throw new Error("asr_job_changed");
    jobId = res.job_id;
    finalStatus = res.status;
    options.onJob?.(materialId, jobId, finalStatus);
    if (["failed", "cancelled", "interrupted"].includes(finalStatus)) {
      throw new Error(res.error || "asr_start_failed");
    }
    uploadedChunks += 1;
  };
  const startFallback = async () => {
    // A decoder can fall back after acknowledging some chunks. Release that
    // receiving job before asking the server to transcribe the original file.
    if (jobId && finalStatus === "receiving") {
      await cancelLocalTranscription(materialId, jobId);
    }
    const { job } = await startFallbackLocalTranscription(materialId, baseRevision, language, signal);
    jobId = job.id;
    finalStatus = job.state;
    options.onJob?.(materialId, job.id, job.state);
  };
  let decodeMode: "webcodecs_stream" | "direct_upload_fallback" = "webcodecs_stream";

  const canSpawnWorker =
    typeof options.createWorker === "function" ||
    typeof Worker === "function";

  if (!canSpawnWorker) {
    const outcome = await decodeFileInStreamingChunks(file, {
      durationSec: probedDuration,
      signal,
      onChunk: async (chunk, peakHeapBytes) => {
        const rawEstimated =
          probedDuration && probedDuration > 0
            ? Math.ceil(probedDuration / CHUNK_DURATION_SEC)
            : chunk.chunkIndex + 1;
        const estTotal = chunk.isLast
          ? chunk.chunkIndex + 1
          : Math.max(rawEstimated, chunk.chunkIndex + 1);
        const res = await uploadSingleAudioChunk(
          materialId,
          chunk,
          estTotal,
          language,
          signal,
          2,
          uploadId,
          true,
        );
        acceptChunk(res);
        onProgress?.({
          phase: chunk.isLast ? "transcribing" : "decoding_and_uploading",
          decodeMode: "webcodecs_stream",
          chunkIndex: chunk.chunkIndex,
          totalChunks: estTotal,
          uploadedChunks,
          percent: Math.round((uploadedChunks / estTotal) * 100),
          peakHeapBytes,
          jobStatus: res.status,
        });
      },
    });

    if (outcome.mode === "cancelled") {
      throw new DOMException("Upload cancelled", "AbortError");
    }
    if (outcome.mode === "webcodecs_stream" && outcome.totalChunks === 0) {
      throw new Error("No audio chunks were decoded from the lecture file.");
    }
    if (outcome.mode === "fallback_direct_upload") {
      decodeMode = "direct_upload_fallback";
      onProgress?.({
        phase: "fallback_direct_upload",
        decodeMode,
        chunkIndex: 0,
        totalChunks: null,
        uploadedChunks: 0,
        percent: 50,
        peakHeapBytes: 0,
        message: outcome.reason,
      });
      await startFallback();
    }
  } else {
    const worker = (options.createWorker ?? defaultCreateWorker)();
    const workerJobId = `asr-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;

    await new Promise<void>((resolve, reject) => {
      let serialChain: Promise<void> = Promise.resolve();
      let settled = false;

      const cleanup = () => {
        signal?.removeEventListener("abort", onAbort);
        try {
          worker.terminate();
        } catch {
          // Ignore terminate errors
        }
      };

      const fail = (err: unknown) => {
        if (settled) return;
        settled = true;
        cleanup();
        reject(err);
      };

      const succeed = () => {
        if (settled) return;
        settled = true;
        cleanup();
        resolve();
      };

      const onAbort = () => {
        try {
          worker.postMessage({ type: "cancel", jobId: workerJobId });
        } catch {
          // Ignore postMessage failure on abort
        }
        fail(new DOMException("Upload cancelled", "AbortError"));
      };

      signal?.addEventListener("abort", onAbort, { once: true });

      worker.onerror = (ev) => {
        fail(new Error(ev.message || "Audio worker failed"));
      };

      worker.onmessage = (event: MessageEvent<WorkerOutboundMessage>) => {
        const msg = event.data;
        if (!msg || msg.jobId !== workerJobId) return;

        if (msg.type === "chunk") {
          serialChain = serialChain.then(async () => {
            throwIfAborted(signal);
            const estimated = msg.totalEstimatedChunks ?? msg.chunk.chunkIndex + 1;
            const total = msg.chunk.isLast
              ? msg.chunk.chunkIndex + 1
              : Math.max(estimated, msg.chunk.chunkIndex + 1);
            const res = await uploadSingleAudioChunk(
              materialId,
              msg.chunk,
              total,
              language,
              signal,
              2,
              uploadId,
              true,
            );
            acceptChunk(res);
            try {
              worker.postMessage({
                type: "ack",
                jobId: workerJobId,
                chunkIndex: msg.chunk.chunkIndex,
              });
            } catch {
              // Ignore ack failures if worker has already terminated
            }
            onProgress?.({
              phase: msg.chunk.isLast ? "transcribing" : "decoding_and_uploading",
              decodeMode: "webcodecs_stream",
              chunkIndex: msg.chunk.chunkIndex,
              totalChunks: total,
              uploadedChunks,
              percent: Math.round((uploadedChunks / Math.max(1, total)) * 100),
              peakHeapBytes: msg.peakHeapBytes,
              jobStatus: res.status,
            });
          });
          serialChain.catch(fail);
          return;
        }

        if (msg.type === "complete") {
          serialChain
            .then(() => {
              if (uploadedChunks === 0) {
                fail(new Error("No audio chunks were decoded from the lecture file."));
                return;
              }
              succeed();
            })
            .catch(fail);
          return;
        }

        if (msg.type === "fallback_direct_upload") {
          decodeMode = "direct_upload_fallback";
          serialChain
            .then(async () => {
              onProgress?.({
                phase: "fallback_direct_upload",
                decodeMode,
                chunkIndex: 0,
                totalChunks: null,
                uploadedChunks: 0,
                percent: 50,
                peakHeapBytes: 0,
                message: msg.reason,
              });
              await startFallback();
              succeed();
            })
            .catch(fail);
          return;
        }

        if (msg.type === "cancelled") {
          fail(new DOMException("Upload cancelled", "AbortError"));
          return;
        }

        if (msg.type === "error") {
          fail(new Error(msg.message));
        }
      };

      worker.postMessage({
        type: "start",
        jobId: workerJobId,
        file,
        durationSec: probedDuration,
        language,
      });
    });
  }

  throwIfAborted(signal);
  if (!jobId || !finalStatus || finalStatus === "receiving") throw new Error("asr_start_failed");
  // Existing subtitles belong to a previous revision until this job actually completes.
  let segments: LectureTranscriptSegment[] = [];
  if (finalStatus === "completed") {
    const transcript = await getLectureTranscript(materialId, signal);
    segments = Array.isArray(transcript.segments) ? transcript.segments : [];
  }

  onProgress?.({
    phase: finalStatus === "completed" ? "completed" : "transcribing",
    decodeMode,
    chunkIndex: Math.max(0, uploadedChunks - 1),
    totalChunks: uploadedChunks || null,
    uploadedChunks,
    percent: 100,
    peakHeapBytes: 0,
    jobStatus: finalStatus,
  });

  return {
    materialId,
    jobId,
    decodeMode,
    uploadedChunks,
    status: finalStatus,
    segments,
  };
}
