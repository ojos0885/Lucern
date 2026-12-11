/**
 * Lossless 16 kHz / 16-bit / mono PCM WAV audio capture utilities for Lucern Video 2.0 (ADR-VID-200 §2.1).
 *
 * Pure Apache-2.0 JavaScript (zero ffmpeg, zero av, zero Base64 overhead on the live upload path):
 * - Resamples any browser AudioContext sample rate (44.1k / 48k) to 16 kHz mono Int16.
 * - Finds short-time 80 ms RMS energy valleys inside [7.5s, 10.5s] so continuous overlapping
 *   10s / 1.5s-overlap slices never clip mid-word.
 * - Detects silence (< 0.4s voiced activity) to avoid redundant STT calls.
 * - Emits standard 44-byte RIFF/WAVE PCM_S16LE buffers that backend `normalize_wav()` and
 *   `whisper_sidecar_worker` consume directly via Python stdlib `wave` + `numpy`.
 */

export const TARGET_SAMPLE_RATE = 16000;
export const WINDOW_SECONDS = 10.0;
export const OVERLAP_SECONDS = 1.5;
export const VALLEY_MIN_SECONDS = 7.5;
export const VALLEY_MAX_SECONDS = 10.5;
export const MIN_VOICED_MS = 400;
export const VOICE_RMS_THRESHOLD = 0.008;

/**
 * Downmix multi-channel Float32 planar audio and linearly resample to 16 kHz mono Int16.
 */
export function resampleTo16kMonoInt16(channels, inputSampleRate, targetSampleRate = TARGET_SAMPLE_RATE) {
  if (!Array.isArray(channels) || channels.length === 0 || !channels[0]?.length) {
    return new Int16Array(0);
  }
  const srcLen = channels[0].length;
  const numCh = channels.length;
  const mono = new Float32Array(srcLen);
  if (numCh === 1) {
    mono.set(channels[0]);
  } else {
    for (let i = 0; i < srcLen; i += 1) {
      let sum = 0;
      for (let c = 0; c < numCh; c += 1) {
        sum += channels[c][i] || 0;
      }
      mono[i] = sum / numCh;
    }
  }

  const inRate = Number(inputSampleRate) > 0 ? Number(inputSampleRate) : targetSampleRate;
  if (inRate === targetSampleRate) {
    const out = new Int16Array(srcLen);
    for (let i = 0; i < srcLen; i += 1) {
      const s = Math.max(-1, Math.min(1, mono[i]));
      out[i] = s < 0 ? Math.round(s * 0x8000) : Math.round(s * 0x7fff);
    }
    return out;
  }

  const ratio = inRate / targetSampleRate;
  const outLen = Math.max(1, Math.floor(srcLen / ratio));
  const out = new Int16Array(outLen);
  for (let i = 0; i < outLen; i += 1) {
    const pos = i * ratio;
    const idx = Math.floor(pos);
    const frac = pos - idx;
    const s0 = mono[idx] ?? 0;
    const s1 = mono[Math.min(srcLen - 1, idx + 1)] ?? s0;
    const sample = Math.max(-1, Math.min(1, s0 + (s1 - s0) * frac));
    out[i] = sample < 0 ? Math.round(sample * 0x8000) : Math.round(sample * 0x7fff);
  }
  return out;
}

/**
 * Find the quietest 80 ms RMS energy valley inside [minSamples, maxSamples] for clean cut points.
 */
export function findValleySplitSample(
  int16Samples,
  {
    sampleRate = TARGET_SAMPLE_RATE,
    minSeconds = VALLEY_MIN_SECONDS,
    maxSeconds = VALLEY_MAX_SECONDS,
    windowMs = 80,
  } = {},
) {
  const total = int16Samples.length;
  const win = Math.max(1, Math.floor((sampleRate * windowMs) / 1000));
  const lo = Math.max(0, Math.min(total - win, Math.floor(minSeconds * sampleRate)));
  const hi = Math.max(lo, Math.min(total - win, Math.floor(maxSeconds * sampleRate)));
  if (hi <= lo || total < win) return Math.min(total, Math.floor(WINDOW_SECONDS * sampleRate));

  let bestPos = hi;
  let bestEnergy = Number.POSITIVE_INFINITY;
  const step = Math.max(1, Math.floor(win / 2));
  for (let pos = lo; pos <= hi; pos += step) {
    let sumSq = 0;
    for (let j = 0; j < win; j += 1) {
      const norm = int16Samples[pos + j] / 32768;
      sumSq += norm * norm;
    }
    const rms = Math.sqrt(sumSq / win);
    if (rms < bestEnergy) {
      bestEnergy = rms;
      bestPos = pos + Math.floor(win / 2);
    }
  }
  return Math.max(lo, Math.min(total, bestPos));
}

/**
 * Return true iff the Int16 buffer contains at least `minVoicedMs` of active speech above threshold.
 */
export function hasVoiceActivity(
  int16Samples,
  { sampleRate = TARGET_SAMPLE_RATE, minVoicedMs = MIN_VOICED_MS, rmsThreshold = VOICE_RMS_THRESHOLD } = {},
) {
  const frameLen = Math.max(1, Math.floor((sampleRate * 40) / 1000)); // 40 ms frames
  let voicedFrames = 0;
  let peakRms = 0;
  for (let off = 0; off + frameLen <= int16Samples.length; off += frameLen) {
    let sumSq = 0;
    for (let i = 0; i < frameLen; i += 1) {
      const s = int16Samples[off + i] / 32768;
      sumSq += s * s;
    }
    const rms = Math.sqrt(sumSq / frameLen);
    if (rms > peakRms) peakRms = rms;
    if (rms >= rmsThreshold) voicedFrames += 1;
  }
  const voicedMs = voicedFrames * 40;
  return { voiced: voicedMs >= minVoicedMs, voicedMs, peakRms };
}

/**
 * Encode Int16 mono PCM into a standard 44-byte RIFF/WAVE Uint8Array (16 kHz, 16-bit, mono).
 */
export function encodePcm16Wav(int16Samples, sampleRate = TARGET_SAMPLE_RATE) {
  const dataBytes = int16Samples.length * 2;
  const buffer = new ArrayBuffer(44 + dataBytes);
  const view = new DataView(buffer);
  const writeStr = (offset, str) => {
    for (let i = 0; i < str.length; i += 1) view.setUint8(offset + i, str.charCodeAt(i));
  };
  writeStr(0, 'RIFF');
  view.setUint32(4, 36 + dataBytes, true);
  writeStr(8, 'WAVE');
  writeStr(12, 'fmt ');
  view.setUint32(16, 16, true); // PCM chunk size
  view.setUint16(20, 1, true); // AudioFormat = PCM
  view.setUint16(22, 1, true); // NumChannels = 1 (mono)
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true); // ByteRate = SampleRate * 1 * 16/8
  view.setUint16(32, 2, true); // BlockAlign
  view.setUint16(34, 16, true); // BitsPerSample
  writeStr(36, 'data');
  view.setUint32(40, dataBytes, true);
  const dst = new Int16Array(buffer, 44, int16Samples.length);
  dst.set(int16Samples);
  return new Uint8Array(buffer);
}

/**
 * Legacy isolated-world Tier 3 fallback when desktop display-media capture is unavailable.
 */
export async function captureVideoAudio(durationMs) {
  const video = document.querySelector('video');
  if (!video) return { ok: false, error: 'no_video_element' };
  if (video.paused) return { ok: false, error: 'video_paused', currentTime: video.currentTime };
  const capture = video.captureStream || video.mozCaptureStream;
  if (!capture || typeof MediaRecorder === 'undefined') {
    return { ok: false, error: 'capture_stream_unsupported' };
  }
  const startSeconds = Math.max(0, Math.floor(video.currentTime || 0));
  let stream;
  try {
    stream = capture.call(video);
    const tracks = stream.getAudioTracks();
    if (!tracks.length) return { ok: false, error: 'no_audio_track' };
    const audio = new MediaStream(tracks);
    const mimeType = ['audio/webm;codecs=opus', 'audio/webm'].find((type) => MediaRecorder.isTypeSupported(type));
    const recorder = new MediaRecorder(audio, mimeType ? { mimeType } : undefined);
    const chunks = [];
    await new Promise((resolve, reject) => {
      let timer;
      recorder.ondataavailable = ({ data }) => {
        if (data?.size) chunks.push(data);
      };
      recorder.onerror = () => {
        clearTimeout(timer);
        reject(new Error('recorder_error'));
      };
      recorder.onstop = () => {
        clearTimeout(timer);
        resolve();
      };
      recorder.start();
      timer = setTimeout(() => {
        if (recorder.state !== 'inactive') recorder.stop();
      }, durationMs);
    });
    const endSeconds = Math.max(startSeconds, Math.floor(video.currentTime || startSeconds));
    const blob = new Blob(chunks, { type: recorder.mimeType || 'audio/webm' });
    if (!blob.size) return { ok: false, error: 'no_audio_track' };
    const base64 = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result).split(',')[1] || '');
      reader.onerror = reject;
      reader.readAsDataURL(blob);
    });
    return { ok: Boolean(base64), base64, mimeType: blob.type, startSeconds, endSeconds, captureSource: 'video_stream' };
  } catch {
    return { ok: false, error: 'audio_capture_failed' };
  } finally {
    for (const track of stream?.getTracks() || []) track.stop();
  }
}
