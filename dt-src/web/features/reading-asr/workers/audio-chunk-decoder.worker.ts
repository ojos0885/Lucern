/**
 * Off-main-thread Web Worker for streaming lecture audio decoding.
 *
 * Guardrails:
 * - For `durationSec > 900` (> 15 min) or unknown duration: streams via WebCodecs
 *   `AudioDecoder` into `120s` `16 kHz mono PCM16` chunks (`< 25 MB` peak JS heap).
 * - NEVER calls whole-file `decodeAudioData`.
 * - Falls back gracefully to a `fallback_direct_upload` signal when WebCodecs
 *   `AudioDecoder` is unavailable or unsupported (e.g. older browsers / JSDOM tests).
 */

export const LONG_AUDIO_DURATION_SEC = 900;
export const CHUNK_DURATION_SEC = 120;
export const TARGET_SAMPLE_RATE = 16_000;
export const TARGET_CHANNELS = 1;
export const CHUNK_MAX_SAMPLES = TARGET_SAMPLE_RATE * CHUNK_DURATION_SEC; // 1,920,000 samples (~3.66 MiB PCM16)
export const MAX_PEAK_HEAP_BYTES = 25 * 1024 * 1024;
export const MAX_IN_FLIGHT_CHUNKS = 2;
const STREAM_SLICE_BYTES = 512 * 1024; // 512 KiB read slices keep peak heap well below 25 MB

export interface DecodedPcmChunk {
  chunkIndex: number;
  chunkStartMs: number;
  durationMs: number;
  sampleRate: 16000;
  channels: 1;
  pcm16Bytes: Uint8Array;
  isLast: boolean;
}

export type WorkerInboundMessage =
  | {
      type: "start";
      jobId: string;
      file: File;
      durationSec?: number | null;
      language?: string;
    }
  | {
      type: "ack";
      jobId: string;
      chunkIndex: number;
    }
  | {
      type: "cancel";
      jobId: string;
    };

export type WorkerOutboundMessage =
  | {
      type: "chunk";
      jobId: string;
      chunk: DecodedPcmChunk;
      totalEstimatedChunks: number | null;
      peakHeapBytes: number;
    }
  | {
      type: "complete";
      jobId: string;
      totalChunks: number;
      peakHeapBytes: number;
    }
  | {
      type: "fallback_direct_upload";
      jobId: string;
      reason: string;
    }
  | {
      type: "cancelled";
      jobId: string;
    }
  | {
      type: "error";
      jobId: string;
      message: string;
    };

export interface AudioDecoderInitLike {
  output: (data: AudioDataLike) => void;
  error: (err: unknown) => void;
}

export interface AudioDecoderConfigLike {
  codec: string;
  sampleRate: number;
  numberOfChannels: number;
  description?: BufferSource;
}

export interface AudioDataLike {
  numberOfFrames: number;
  numberOfChannels: number;
  sampleRate: number;
  format?: string | null;
  copyTo: (
    destination: ArrayBufferView | ArrayBuffer,
    options: { planeIndex: number; format?: string },
  ) => void;
  close: () => void;
}

export interface EncodedAudioChunkInitLike {
  type: "key" | "delta";
  timestamp: number;
  duration?: number;
  data: BufferSource;
}

export interface AudioDecoderLike {
  state?: string;
  configure: (config: AudioDecoderConfigLike) => void;
  decode: (chunk: unknown) => void;
  flush: () => Promise<void>;
  close: () => void;
}

export interface AudioDecoderConstructorLike {
  new (init: AudioDecoderInitLike): AudioDecoderLike;
  isConfigSupported?: (
    config: AudioDecoderConfigLike,
  ) => Promise<{ supported?: boolean }>;
}

export interface EncodedAudioChunkConstructorLike {
  new (init: EncodedAudioChunkInitLike): unknown;
}

interface WebCodecsGlobals {
  AudioDecoder?: AudioDecoderConstructorLike;
  EncodedAudioChunk?: EncodedAudioChunkConstructorLike;
}

export function shouldUseStreamingWebCodecs(
  durationSec: number | null | undefined,
): boolean {
  if (durationSec == null) return true;
  if (!Number.isFinite(durationSec) || durationSec <= 0) return true;
  return durationSec > LONG_AUDIO_DURATION_SEC;
}

export function isWebCodecsAudioDecoderSupported(
  scope: WebCodecsGlobals = globalThis as unknown as WebCodecsGlobals,
): boolean {
  return (
    typeof scope.AudioDecoder === "function" &&
    typeof scope.EncodedAudioChunk === "function"
  );
}

/**
 * Mix multi-channel planar Float32 frames to mono Float32.
 * Reuses `out` when supplied to minimize GC churn inside long-lecture streaming.
 */
export function mixToMonoFloat32(
  channels: readonly Float32Array[],
  out?: Float32Array,
): Float32Array {
  if (channels.length === 0) return new Float32Array(0);
  const frameCount = channels[0].length;
  if (channels.length === 1) {
    if (out && out.length >= frameCount) {
      out.set(channels[0]);
      return out.subarray(0, frameCount);
    }
    return channels[0];
  }
  const target =
    out && out.length >= frameCount ? out.subarray(0, frameCount) : new Float32Array(frameCount);
  const scale = 1 / channels.length;
  for (let i = 0; i < frameCount; i += 1) {
    let sum = 0;
    for (let ch = 0; ch < channels.length; ch += 1) {
      sum += channels[ch][i] ?? 0;
    }
    target[i] = sum * scale;
  }
  return target;
}

export function float32ToInt16Sample(sample: number): number {
  const clamped = sample < -1 ? -1 : sample > 1 ? 1 : sample;
  return clamped < 0 ? Math.round(clamped * 0x8000) : Math.round(clamped * 0x7fff);
}

/**
 * Bounded 120s 16 kHz mono PCM16 accumulator.
 * Holds at most one `120s` Int16 buffer (~3.66 MiB) in memory at any point.
 */
export class PcmChunkAccumulator {
  private readonly chunkBuffer: Int16Array;
  private filledSamples = 0;
  private emittedChunks = 0;
  private emittedSamplesTotal = 0;
  private monoScratch = new Float32Array(0);
  private lastSample = 0;
  private hasLastSample = false;
  private phase = 0;
  private peakHeapBytes: number;
  private heldChunk: DecodedPcmChunk | null = null;
  private readonly onChunk: (chunk: DecodedPcmChunk) => void | Promise<void>;
  private pendingChain: Promise<void> = Promise.resolve();

  constructor(
    onChunk: (chunk: DecodedPcmChunk) => void | Promise<void>,
    private readonly chunkMaxSamples = CHUNK_MAX_SAMPLES,
  ) {
    this.onChunk = onChunk;
    this.chunkBuffer = new Int16Array(chunkMaxSamples);
    this.peakHeapBytes = this.chunkBuffer.byteLength;
  }

  get totalChunksEmitted(): number {
    return this.emittedChunks;
  }

  get peakBytes(): number {
    return this.peakHeapBytes;
  }

  pushChannels(channels: readonly Float32Array[], sourceSampleRate: number): void {
    if (channels.length === 0 || channels[0].length === 0) return;
    const frameCount = channels[0].length;
    if (this.monoScratch.length < frameCount) {
      this.monoScratch = new Float32Array(frameCount);
      this.trackHeap(this.chunkBuffer.byteLength + this.monoScratch.byteLength);
    }
    const mono = mixToMonoFloat32(channels, this.monoScratch);
    const srcRate = sourceSampleRate > 0 ? sourceSampleRate : TARGET_SAMPLE_RATE;

    if (srcRate === TARGET_SAMPLE_RATE) {
      for (let i = 0; i < mono.length; i += 1) {
        this.pushSample(float32ToInt16Sample(mono[i]));
      }
      return;
    }

    const step = srcRate / TARGET_SAMPLE_RATE;
    let pos = this.phase;
    // Handle fractional interpolation bridging from the previous frame's final sample.
    while (pos < 0 && mono.length > 0) {
      const frac = pos + 1;
      const prev = this.hasLastSample ? this.lastSample : mono[0];
      const val = prev + (mono[0] - prev) * frac;
      this.pushSample(float32ToInt16Sample(val));
      pos += step;
    }

    while (pos < mono.length - 1) {
      const idx = Math.floor(pos);
      const frac = pos - idx;
      const a = mono[idx];
      const b = mono[idx + 1];
      this.pushSample(float32ToInt16Sample(a + (b - a) * frac));
      pos += step;
    }

    if (mono.length > 0) {
      this.lastSample = mono[mono.length - 1];
      this.hasLastSample = true;
      this.phase = pos - mono.length;
    }
  }

  private pushSample(int16Sample: number): void {
    this.chunkBuffer[this.filledSamples] = int16Sample;
    this.filledSamples += 1;
    if (this.filledSamples >= this.chunkMaxSamples) {
      this.emitFilled();
    }
  }

  private emitFilled(): void {
    if (this.filledSamples === 0) return;
    const count = this.filledSamples;
    const startMs = Math.round((this.emittedSamplesTotal / TARGET_SAMPLE_RATE) * 1000);
    const durationMs = Math.round((count / TARGET_SAMPLE_RATE) * 1000);
    const chunkIndex = this.emittedChunks;

    const bytes = new Uint8Array(count * 2);
    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    for (let i = 0; i < count; i += 1) {
      view.setInt16(i * 2, this.chunkBuffer[i], true);
    }
    this.trackHeap(this.chunkBuffer.byteLength + this.monoScratch.byteLength + bytes.byteLength);

    this.emittedChunks += 1;
    this.emittedSamplesTotal += count;
    this.filledSamples = 0;

    const nextChunk: DecodedPcmChunk = {
      chunkIndex,
      chunkStartMs: startMs,
      durationMs,
      sampleRate: TARGET_SAMPLE_RATE,
      channels: TARGET_CHANNELS,
      pcm16Bytes: bytes,
      isLast: false,
    };

    if (this.heldChunk !== null) {
      const prev = this.heldChunk;
      this.pendingChain = this.pendingChain.then(() => this.onChunk(prev));
    }
    this.heldChunk = nextChunk;
  }

  private trackHeap(bytes: number): void {
    if (bytes > this.peakHeapBytes) {
      this.peakHeapBytes = bytes;
    }
  }

  async drain(): Promise<void> {
    await this.pendingChain;
  }

  async flush(markFinal = true): Promise<number> {
    if (this.filledSamples > 0) {
      this.emitFilled();
    }
    if (this.heldChunk !== null) {
      const finalChunk: DecodedPcmChunk = {
        ...this.heldChunk,
        isLast: markFinal,
      };
      this.heldChunk = null;
      this.pendingChain = this.pendingChain.then(() => this.onChunk(finalChunk));
    }
    await this.pendingChain;
    return this.emittedChunks;
  }
}

export interface DetectedCodecCandidate {
  codec: string;
  sampleRate: number;
  numberOfChannels: number;
  container: "ogg" | "mp3" | "webm" | "mp4" | "wav" | "unknown";
}

export function detectAudioCodecCandidate(
  filename: string,
  header: Uint8Array,
): DetectedCodecCandidate {
  const lower = filename.toLowerCase();
  if (
    header.length >= 4 &&
    header[0] === 0x4f &&
    header[1] === 0x67 &&
    header[2] === 0x67 &&
    header[3] === 0x53
  ) {
    return {
      codec: "opus",
      sampleRate: 48_000,
      numberOfChannels: 2,
      container: "ogg",
    };
  }
  if (
    header.length >= 4 &&
    header[0] === 0x1a &&
    header[1] === 0x45 &&
    header[2] === 0xdf &&
    header[3] === 0xa3
  ) {
    return {
      codec: "opus",
      sampleRate: 48_000,
      numberOfChannels: 2,
      container: "webm",
    };
  }
  if (
    header.length >= 12 &&
    header[0] === 0x52 &&
    header[1] === 0x49 &&
    header[2] === 0x46 &&
    header[3] === 0x46 &&
    header[8] === 0x57 &&
    header[9] === 0x41 &&
    header[10] === 0x56 &&
    header[11] === 0x45
  ) {
    return {
      codec: "pcm-s16",
      sampleRate: 16_000,
      numberOfChannels: 1,
      container: "wav",
    };
  }
  if (
    (header.length >= 3 &&
      header[0] === 0x49 &&
      header[1] === 0x44 &&
      header[2] === 0x33) ||
    (header.length >= 2 && header[0] === 0xff && (header[1] & 0xe0) === 0xe0) ||
    lower.endsWith(".mp3")
  ) {
    return {
      codec: "mp3",
      sampleRate: 44_100,
      numberOfChannels: 2,
      container: "mp3",
    };
  }
  if (lower.endsWith(".opus") || lower.endsWith(".ogg")) {
    return {
      codec: "opus",
      sampleRate: 48_000,
      numberOfChannels: 2,
      container: "ogg",
    };
  }
  if (lower.endsWith(".webm")) {
    return {
      codec: "opus",
      sampleRate: 48_000,
      numberOfChannels: 2,
      container: "webm",
    };
  }
  if (lower.endsWith(".m4a")) {
    return {
      codec: "mp4a.40.2",
      sampleRate: 44_100,
      numberOfChannels: 2,
      container: "mp4",
    };
  }
  if (lower.endsWith(".wav")) {
    return {
      codec: "pcm-s16",
      sampleRate: 16_000,
      numberOfChannels: 1,
      container: "wav",
    };
  }
  return {
    codec: "opus",
    sampleRate: 48_000,
    numberOfChannels: 2,
    container: "unknown",
  };
}

/**
 * Minimal Ogg packet extractor so `.ogg` / `.opus` streams feed `AudioDecoder`
 * packet-by-packet without buffering the entire lecture file.
 */
class StreamingOggPacketExtractor {
  private buffer: Uint8Array = new Uint8Array(0);
  private packetFragments: Uint8Array[] = [];
  private headerPacketsSeen = 0;

  push(chunk: Uint8Array): Uint8Array[] {
    const merged = new Uint8Array(this.buffer.length + chunk.length);
    merged.set(this.buffer, 0);
    merged.set(chunk, this.buffer.length);
    this.buffer = merged;

    const audioPackets: Uint8Array[] = [];
    let offset = 0;

    while (offset + 27 <= this.buffer.length) {
      if (
        this.buffer[offset] !== 0x4f ||
        this.buffer[offset + 1] !== 0x67 ||
        this.buffer[offset + 2] !== 0x67 ||
        this.buffer[offset + 3] !== 0x53
      ) {
        const nextSync = this.findNextSync(offset + 1);
        if (nextSync === -1) {
          this.buffer = new Uint8Array(0);
          return audioPackets;
        }
        offset = nextSync;
        continue;
      }

      const segCount = this.buffer[offset + 26];
      const headerSize = 27 + segCount;
      if (offset + headerSize > this.buffer.length) break;

      let payloadSize = 0;
      for (let i = 0; i < segCount; i += 1) {
        payloadSize += this.buffer[offset + 27 + i];
      }
      if (offset + headerSize + payloadSize > this.buffer.length) break;

      let cursor = offset + headerSize;
      for (let i = 0; i < segCount; i += 1) {
        const segLen = this.buffer[offset + 27 + i];
        if (segLen > 0) {
          this.packetFragments.push(this.buffer.slice(cursor, cursor + segLen));
        }
        cursor += segLen;
        if (segLen < 255) {
          const totalLen = this.packetFragments.reduce((s, p) => s + p.length, 0);
          const packet = new Uint8Array(totalLen);
          let pOff = 0;
          for (const frag of this.packetFragments) {
            packet.set(frag, pOff);
            pOff += frag.length;
          }
          this.packetFragments = [];

          // Skip OpusHead / OpusTags / Vorbis header packets before feeding audio frames
          if (
            this.headerPacketsSeen < 2 &&
            (startsWithAscii(packet, "OpusHead") || startsWithAscii(packet, "OpusTags"))
          ) {
            this.headerPacketsSeen += 1;
          } else {
            audioPackets.push(packet);
          }
        }
      }

      offset = cursor;
    }

    this.buffer = offset > 0 ? this.buffer.slice(offset) : this.buffer;
    return audioPackets;
  }

  private findNextSync(start: number): number {
    for (let i = start; i + 3 < this.buffer.length; i += 1) {
      if (
        this.buffer[i] === 0x4f &&
        this.buffer[i + 1] === 0x67 &&
        this.buffer[i + 2] === 0x67 &&
        this.buffer[i + 3] === 0x53
      ) {
        return i;
      }
    }
    return -1;
  }
}

function startsWithAscii(bytes: Uint8Array, prefix: string): boolean {
  if (bytes.length < prefix.length) return false;
  for (let i = 0; i < prefix.length; i += 1) {
    if (bytes[i] !== prefix.charCodeAt(i)) return false;
  }
  return true;
}

const MP3_BITRATES_V1_L3 = [
  0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 0,
];
const MP3_SAMPLE_RATES_V1 = [44100, 48000, 32000, 0];

class StreamingMp3FrameExtractor {
  private buffer: Uint8Array = new Uint8Array(0);
  private skippedId3 = false;

  push(chunk: Uint8Array): Array<{ frame: Uint8Array; sampleRate: number; durationUs: number }> {
    const merged = new Uint8Array(this.buffer.length + chunk.length);
    merged.set(this.buffer, 0);
    merged.set(chunk, this.buffer.length);
    this.buffer = merged;

    const frames: Array<{ frame: Uint8Array; sampleRate: number; durationUs: number }> = [];
    let offset = 0;

    if (!this.skippedId3 && this.buffer.length >= 10) {
      if (
        this.buffer[0] === 0x49 &&
        this.buffer[1] === 0x44 &&
        this.buffer[2] === 0x33
      ) {
        const tagSize =
          ((this.buffer[6] & 0x7f) << 21) |
          ((this.buffer[7] & 0x7f) << 14) |
          ((this.buffer[8] & 0x7f) << 7) |
          (this.buffer[9] & 0x7f);
        const totalId3 = 10 + tagSize;
        if (this.buffer.length < totalId3) {
          return frames;
        }
        offset = totalId3;
      }
      this.skippedId3 = true;
    }

    while (offset + 4 <= this.buffer.length) {
      if (this.buffer[offset] !== 0xff || (this.buffer[offset + 1] & 0xe0) !== 0xe0) {
        offset += 1;
        continue;
      }
      const versionBits = (this.buffer[offset + 1] >> 3) & 0x03;
      const layerBits = (this.buffer[offset + 1] >> 1) & 0x03;
      const bitrateIdx = (this.buffer[offset + 2] >> 4) & 0x0f;
      const sampleRateIdx = (this.buffer[offset + 2] >> 2) & 0x03;
      const padding = (this.buffer[offset + 2] >> 1) & 0x01;

      if (versionBits !== 3 || layerBits !== 1 || bitrateIdx === 0 || bitrateIdx === 15 || sampleRateIdx === 3) {
        offset += 1;
        continue;
      }
      const bitrate = MP3_BITRATES_V1_L3[bitrateIdx] * 1000;
      const sampleRate = MP3_SAMPLE_RATES_V1[sampleRateIdx];
      const frameLen = Math.floor((144 * bitrate) / sampleRate) + padding;
      if (frameLen < 4) {
        offset += 1;
        continue;
      }
      if (offset + frameLen > this.buffer.length) break;

      frames.push({
        frame: this.buffer.slice(offset, offset + frameLen),
        sampleRate,
        durationUs: Math.round((1152 / sampleRate) * 1_000_000),
      });
      offset += frameLen;
    }

    this.buffer = offset > 0 ? this.buffer.slice(offset) : this.buffer;
    return frames;
  }
}

export interface StreamingDecodeOptions {
  durationSec?: number | null;
  signal?: AbortSignal;
  onChunk: (chunk: DecodedPcmChunk, peakHeapBytes: number) => void | Promise<void>;
  webCodecsScope?: WebCodecsGlobals;
}

export type StreamingDecodeOutcome =
  | { mode: "webcodecs_stream"; totalChunks: number; peakHeapBytes: number }
  | { mode: "fallback_direct_upload"; reason: string }
  | { mode: "cancelled" };

function copyAudioDataChannels(data: AudioDataLike): Float32Array[] {
  const frames = data.numberOfFrames;
  const chCount = Math.max(1, data.numberOfChannels);
  const channels: Float32Array[] = [];
  for (let ch = 0; ch < chCount; ch += 1) {
    const plane = new Float32Array(frames);
    try {
      data.copyTo(plane, { planeIndex: ch, format: "f32-planar" });
    } catch {
      // Fallback for interleaved f32 if planar plane extraction throws
      if (ch === 0) {
        const interleaved = new Float32Array(frames * chCount);
        data.copyTo(interleaved, { planeIndex: 0, format: "f32" });
        for (let c = 0; c < chCount; c += 1) {
          const out = new Float32Array(frames);
          for (let f = 0; f < frames; f += 1) {
            out[f] = interleaved[f * chCount + c] ?? 0;
          }
          channels.push(out);
        }
        return channels;
      }
    }
    channels.push(plane);
  }
  return channels;
}

function toArrayBuffer(bytes: Uint8Array): ArrayBuffer {
  const buffer = new ArrayBuffer(bytes.byteLength);
  new Uint8Array(buffer).set(bytes);
  return buffer;
}

/**
 * Streamingly decode a lecture audio file into bounded `120s` `16 kHz mono PCM16`
 * chunks using WebCodecs `AudioDecoder`.
 *
 * Never calls `decodeAudioData` (which buffers entire uncompressed PCM in JS heap).
 */
export async function decodeFileInStreamingChunks(
  file: File,
  options: StreamingDecodeOptions,
): Promise<StreamingDecodeOutcome> {
  const scope =
    options.webCodecsScope ?? (globalThis as unknown as WebCodecsGlobals);
  if (options.signal?.aborted) {
    return { mode: "cancelled" };
  }

  const requiresStreaming = shouldUseStreamingWebCodecs(options.durationSec);
  if (!isWebCodecsAudioDecoderSupported(scope)) {
    return {
      mode: "fallback_direct_upload",
      reason: requiresStreaming ? "webcodecs_unavailable_long_audio" : "webcodecs_unavailable",
    };
  }

  const headSlice = await file.slice(0, Math.min(64, file.size)).arrayBuffer();
  const header = new Uint8Array(headSlice);
  const candidate = detectAudioCodecCandidate(file.name, header);
  if (candidate.container !== "ogg" && candidate.container !== "mp3") {
    return {
      mode: "fallback_direct_upload",
      reason: `container_${candidate.container}_direct_upload`,
    };
  }

  const AudioDecoderCtor = scope.AudioDecoder!;
  const EncodedAudioChunkCtor = scope.EncodedAudioChunk!;

  if (typeof AudioDecoderCtor.isConfigSupported === "function") {
    try {
      const support = await AudioDecoderCtor.isConfigSupported({
        codec: candidate.codec,
        sampleRate: candidate.sampleRate,
        numberOfChannels: candidate.numberOfChannels,
      });
      if (!support?.supported) {
        return {
          mode: "fallback_direct_upload",
          reason: `codec_${candidate.codec}_unsupported`,
        };
      }
    } catch {
      return {
        mode: "fallback_direct_upload",
        reason: "webcodecs_probe_failed",
      };
    }
  }

  let latestPeak = 0;
  const accumulator = new PcmChunkAccumulator(async (chunk) => {
    latestPeak = Math.max(latestPeak, accumulator.peakBytes);
    await options.onChunk(chunk, latestPeak);
  });

  let decoderError: unknown = null;
  const decoder = new AudioDecoderCtor({
    output: (audioData) => {
      try {
        const planes = copyAudioDataChannels(audioData);
        accumulator.pushChannels(planes, audioData.sampleRate);
      } finally {
        audioData.close();
      }
    },
    error: (err) => {
      decoderError = err ?? new Error("AudioDecoder error");
    },
  });

  try {
    decoder.configure({
      codec: candidate.codec,
      sampleRate: candidate.sampleRate,
      numberOfChannels: candidate.numberOfChannels,
    });

    const oggExtractor =
      candidate.container === "ogg" ? new StreamingOggPacketExtractor() : null;
    const mp3Extractor =
      candidate.container === "mp3" ? new StreamingMp3FrameExtractor() : null;

    let timestampUs = 0;
    let decodedPacketCount = 0;

    for (let offset = 0; offset < file.size; offset += STREAM_SLICE_BYTES) {
      if (options.signal?.aborted) {
        return { mode: "cancelled" };
      }
      if (decoderError) {
        throw decoderError;
      }

      const end = Math.min(file.size, offset + STREAM_SLICE_BYTES);
      const bytes = new Uint8Array(await file.slice(offset, end).arrayBuffer());

      if (oggExtractor) {
        const packets = oggExtractor.push(bytes);
        for (const packet of packets) {
          if (options.signal?.aborted) return { mode: "cancelled" };
          decoder.decode(
            new EncodedAudioChunkCtor({
              type: "key",
              timestamp: timestampUs,
              duration: 20_000,
              data: toArrayBuffer(packet),
            }),
          );
          timestampUs += 20_000;
          decodedPacketCount += 1;
        }
      } else if (mp3Extractor) {
        const frames = mp3Extractor.push(bytes);
        for (const item of frames) {
          if (options.signal?.aborted) return { mode: "cancelled" };
          decoder.decode(
            new EncodedAudioChunkCtor({
              type: "key",
              timestamp: timestampUs,
              duration: item.durationUs,
              data: toArrayBuffer(item.frame),
            }),
          );
          timestampUs += item.durationUs;
          decodedPacketCount += 1;
        }
      }

      // Enforce bounded in-flight backpressure between file slices
      await accumulator.drain();
    }

    if (decodedPacketCount === 0) {
      return {
        mode: "fallback_direct_upload",
        reason: "no_decodable_packets",
      };
    }

    await decoder.flush();
    if (decoderError) {
      throw decoderError;
    }

    const totalChunks = await accumulator.flush(true);
    return {
      mode: "webcodecs_stream",
      totalChunks,
      peakHeapBytes: Math.max(latestPeak, accumulator.peakBytes),
    };
  } catch {
    return {
      mode: "fallback_direct_upload",
      reason: "webcodecs_decode_failed",
    };
  } finally {
    try {
      if (decoder.state !== "closed") {
        decoder.close();
      }
    } catch {
      // Ignore close cleanup errors
    }
  }
}

interface JobAckGate {
  inFlight: number;
  waiters: Array<() => void>;
}

const activeControllers = new Map<string, AbortController>();
const jobAckGates = new Map<string, JobAckGate>();

function releaseGateWaiters(gate: JobAckGate | undefined): void {
  if (!gate) return;
  while (gate.waiters.length > 0) {
    const wake = gate.waiters.shift();
    wake?.();
  }
}

function postWorkerMessage(
  msg: WorkerOutboundMessage,
  transfer: Transferable[] = [],
): void {
  const scope = globalThis as unknown as {
    postMessage?: (message: unknown, transfer?: Transferable[]) => void;
    document?: unknown;
  };
  if (typeof scope.document === "undefined" && typeof scope.postMessage === "function") {
    if (transfer.length > 0) {
      scope.postMessage(msg, transfer);
    } else {
      scope.postMessage(msg);
    }
  }
}

export async function handleWorkerMessage(
  msg: WorkerInboundMessage,
): Promise<void> {
  if (msg.type === "ack") {
    const gate = jobAckGates.get(msg.jobId);
    if (gate) {
      gate.inFlight = Math.max(0, gate.inFlight - 1);
      if (gate.inFlight < MAX_IN_FLIGHT_CHUNKS) {
        const wake = gate.waiters.shift();
        wake?.();
      }
    }
    return;
  }

  if (msg.type === "cancel") {
    const controller = activeControllers.get(msg.jobId);
    if (controller) {
      controller.abort();
      activeControllers.delete(msg.jobId);
    }
    releaseGateWaiters(jobAckGates.get(msg.jobId));
    return;
  }

  if (msg.type !== "start") return;
  const controller = new AbortController();
  const gate: JobAckGate = { inFlight: 0, waiters: [] };
  activeControllers.set(msg.jobId, controller);
  jobAckGates.set(msg.jobId, gate);

  const estChunks =
    msg.durationSec && Number.isFinite(msg.durationSec) && msg.durationSec > 0
      ? Math.max(1, Math.ceil(msg.durationSec / CHUNK_DURATION_SEC))
      : null;

  try {
    const outcome = await decodeFileInStreamingChunks(msg.file, {
      durationSec: msg.durationSec,
      signal: controller.signal,
      onChunk: async (chunk, peakHeapBytes) => {
        if (gate.inFlight >= MAX_IN_FLIGHT_CHUNKS && !controller.signal.aborted) {
          await new Promise<void>((resolve) => {
            gate.waiters.push(resolve);
          });
        }
        if (controller.signal.aborted) return;
        gate.inFlight += 1;
        const transferList: Transferable[] =
          chunk.pcm16Bytes.buffer instanceof ArrayBuffer
            ? [chunk.pcm16Bytes.buffer]
            : [];
        postWorkerMessage(
          {
            type: "chunk",
            jobId: msg.jobId,
            chunk,
            totalEstimatedChunks: estChunks,
            peakHeapBytes,
          },
          transferList,
        );
      },
    });

    if (outcome.mode === "cancelled") {
      postWorkerMessage({ type: "cancelled", jobId: msg.jobId });
    } else if (outcome.mode === "fallback_direct_upload") {
      postWorkerMessage({
        type: "fallback_direct_upload",
        jobId: msg.jobId,
        reason: outcome.reason,
      });
    } else if (outcome.totalChunks === 0) {
      postWorkerMessage({
        type: "error",
        jobId: msg.jobId,
        message: "No audio chunks were decoded from the lecture file.",
      });
    } else {
      postWorkerMessage({
        type: "complete",
        jobId: msg.jobId,
        totalChunks: outcome.totalChunks,
        peakHeapBytes: outcome.peakHeapBytes,
      });
    }
  } catch (err) {
    postWorkerMessage({
      type: "error",
      jobId: msg.jobId,
      message: err instanceof Error ? err.message : "Worker decode failed",
    });
  } finally {
    activeControllers.delete(msg.jobId);
    releaseGateWaiters(jobAckGates.get(msg.jobId));
    jobAckGates.delete(msg.jobId);
  }
}

if (
  typeof globalThis !== "undefined" &&
  typeof (globalThis as unknown as { document?: unknown }).document === "undefined" &&
  typeof (globalThis as unknown as { addEventListener?: unknown }).addEventListener ===
    "function"
) {
  (
    globalThis as unknown as {
      addEventListener: (
        event: string,
        listener: (ev: MessageEvent<WorkerInboundMessage>) => void,
      ) => void;
    }
  ).addEventListener("message", (event) => {
    void handleWorkerMessage(event.data);
  });
}
