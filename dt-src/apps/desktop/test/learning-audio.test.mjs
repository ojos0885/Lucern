import test from 'node:test';
import assert from 'node:assert/strict';
import {
  TARGET_SAMPLE_RATE,
  encodePcm16Wav,
  findValleySplitSample,
  hasVoiceActivity,
  resampleTo16kMonoInt16,
} from '../src/learning-audio.mjs';

test('resampleTo16kMonoInt16 downmixes stereo 48kHz to 16kHz mono Int16 cleanly', () => {
  const sr = 48000;
  const len = sr; // 1.0s
  const left = new Float32Array(len);
  const right = new Float32Array(len);
  for (let i = 0; i < len; i += 1) {
    const val = Math.sin((2 * Math.PI * 440 * i) / sr) * 0.5;
    left[i] = val;
    right[i] = val;
  }
  const pcm = resampleTo16kMonoInt16([left, right], sr, TARGET_SAMPLE_RATE);
  assert.equal(pcm.length, TARGET_SAMPLE_RATE);
  const vad = hasVoiceActivity(pcm);
  assert.equal(vad.voiced, true);
  assert.ok(vad.voicedMs >= 900);
});

test('hasVoiceActivity skips pure silence buffers to prevent redundant STT calls', () => {
  const silence = new Int16Array(TARGET_SAMPLE_RATE * 5); // 5s zero PCM
  const vad = hasVoiceActivity(silence);
  assert.equal(vad.voiced, false);
  assert.equal(vad.voicedMs, 0);
  assert.equal(vad.peakRms, 0);
});

test('findValleySplitSample locates quiet pause inside [7.5s, 10.5s] instead of mid-speech cut', () => {
  const sr = TARGET_SAMPLE_RATE;
  const total = sr * 11; // 11 seconds
  const pcm = new Int16Array(total);
  // Fill with steady speech-level sine except a 300ms quiet pause at 8.8s - 9.1s
  for (let i = 0; i < total; i += 1) {
    const sec = i / sr;
    const amp = sec >= 8.8 && sec <= 9.1 ? 0.001 : 0.35;
    pcm[i] = Math.round(Math.sin((2 * Math.PI * 300 * i) / sr) * amp * 32767);
  }
  const splitSample = findValleySplitSample(pcm, { sampleRate: sr });
  const splitSec = splitSample / sr;
  assert.ok(splitSec >= 8.75 && splitSec <= 9.15, `expected valley near 8.95s, got ${splitSec.toFixed(3)}s`);
});

test('encodePcm16Wav produces valid 44-byte RIFF/WAVE 16kHz mono 16-bit PCM header', () => {
  const samples = new Int16Array([0, 1000, -1000, 32767, -32768]);
  const wav = encodePcm16Wav(samples, 16000);
  assert.equal(wav.byteLength, 44 + samples.length * 2);
  const view = new DataView(wav.buffer, wav.byteOffset, wav.byteLength);
  const ascii = (o, n) => String.fromCharCode(...wav.slice(o, o + n));
  assert.equal(ascii(0, 4), 'RIFF');
  assert.equal(ascii(8, 4), 'WAVE');
  assert.equal(ascii(12, 4), 'fmt ');
  assert.equal(view.getUint16(20, true), 1); // PCM
  assert.equal(view.getUint16(22, true), 1); // mono
  assert.equal(view.getUint32(24, true), 16000); // 16kHz
  assert.equal(view.getUint16(34, true), 16); // 16-bit
  assert.equal(ascii(36, 4), 'data');
  assert.equal(view.getUint32(40, true), samples.length * 2);
});
