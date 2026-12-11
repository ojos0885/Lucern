'use client'

import {
  getFeedbackMode,
  getFeedbackSfxVolume,
  getFeedbackSoundEnabled,
  getSubtleFoleyEnabled,
  type FeedbackTone,
} from './feedback-experience'
import { getCachedSoundPack } from './growth-api'

export type SoundPackId =
  | 'crisp'
  | 'silent'
  | 'porcelain'
  | 'pen-paper'
  | 'frost-chime'
  | 'guqin'
  | 'starlight-bell'

export type SubtleFoleyKind = 'card_flip' | 'task_check' | 'ritual_chime' | 'switch_tick'

export interface SoundPackCatalogItem {
  id: SoundPackId
  unlockLevel: number
  nameZh: string
  nameEn: string
  descZh: string
  descEn: string
}

export const SOUND_PACK_CATALOG: readonly SoundPackCatalogItem[] = [
  {
    id: 'crisp',
    unlockLevel: 1,
    nameZh: '清脆木叩',
    nameEn: 'Crisp Rosewood',
    descZh: '温润胡桃木微动与玫瑰木琴泛音',
    descEn: 'Warm walnut tactile tap & rosewood marimba resonance',
  },
  {
    id: 'silent',
    unlockLevel: 1,
    nameZh: '静音专注',
    nameEn: 'Silent Focus',
    descZh: '关闭全部交互提示音效，仅保留视觉反馈',
    descEn: 'Mute all UI sound cues while keeping visual feedback',
  },
  {
    id: 'porcelain',
    unlockLevel: 2,
    nameZh: '青瓷轻鸣',
    nameEn: 'Celadon Bell',
    descZh: '汝窑青瓷杯壁清越泛音',
    descEn: 'Delicate celadon ceramic cup modal chime',
  },
  {
    id: 'pen-paper',
    unlockLevel: 3,
    nameZh: '钢笔落纸',
    nameEn: 'Fountain Pen & Paper',
    descZh: '金尖划过棉浆纸页的沙沙笔触',
    descEn: 'Gold nib gliding over cotton paper with blotter rest',
  },
  {
    id: 'frost-chime',
    unlockLevel: 4,
    nameZh: '冰晶风铃',
    nameEn: 'Frost Chime',
    descZh: '清透冰川玻璃风铃与微风气息',
    descEn: 'Suspended crystal glass rods with gentle breeze',
  },
  {
    id: 'guqin',
    unlockLevel: 6,
    nameZh: '竹林古琴',
    nameEn: 'Bamboo Guqin',
    descZh: '桐木丝弦散音与空灵泛音',
    descEn: 'Plucked silk string & paulownia wood flageolet harmonics',
  },
  {
    id: 'starlight-bell',
    unlockLevel: 8,
    nameZh: '星海编钟',
    nameEn: 'Starlight Bell',
    descZh: '双音青铜编钟与五度星辉余韵',
    descEn: 'Dual-tone ancient bronze bell with fifth overtones',
  },
] as const

export interface PlayFeedbackOptions {
  comboCount?: number
  volumeOverride?: number
}

interface SharedStudioBus {
  dryInput: GainNode
  wetInput: GainNode | null
  master: GainNode
}

let audioCtx: AudioContext | null = null
let cachedNoiseBuffer: AudioBuffer | null = null
let cachedNoiseCtx: AudioContext | null = null
const sharedStudioBuses = new WeakMap<AudioContext, SharedStudioBus>()
let sharedBusCreateCount = 0
let activeVoiceSendCount = 0
let lastSubtleFoleyMs = 0

/**
 * Resolve WebAudio context on demand.
 * NOTE: Do NOT gate audio on `prefers-reduced-motion: reduce` — many Windows
 * users disable OS window animations while still expecting sound cues and
 * sound-pack previews to work. Audio is controlled by `soundEnabled`,
 * `sfxVolume`, and `soundPack`.
 */
function getAudioContext(): AudioContext | null {
  if (typeof window === 'undefined') return null
  const Ctor =
    window.AudioContext ||
    (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
  if (!Ctor) return null
  try {
    if (!audioCtx || audioCtx.state === 'closed') {
      audioCtx = new Ctor()
    }
    if (audioCtx.state === 'suspended') {
      void audioCtx.resume().catch(() => {})
    }
    return audioCtx
  } catch {
    return null
  }
}

/** Normalize both hyphen and underscore sound pack IDs ('pen-paper' === 'pen_paper'). */
export function normalizeSoundPackId(raw?: string | null): SoundPackId {
  const cleaned = String(raw || 'crisp')
    .trim()
    .toLowerCase()
    .replace(/_/g, '-')
  if (
    cleaned === 'silent' ||
    cleaned === 'crisp' ||
    cleaned === 'porcelain' ||
    cleaned === 'pen-paper' ||
    cleaned === 'frost-chime' ||
    cleaned === 'guqin' ||
    cleaned === 'starlight-bell'
  ) {
    return cleaned
  }
  return 'crisp'
}

/**
 * Gentle rising pitch multiplier for consecutive correct streaks (inspired by
 * joshwcomeau/use-sound rising-pitch pattern), capped at 1.22x so high streaks
 * stay warm and never turn shrill.
 */
export function comboPitchRatio(comboCount?: number): number {
  const n = typeof comboCount === 'number' && Number.isFinite(comboCount) ? Math.floor(comboCount) : 1
  if (n <= 1) return 1
  const table = [1, 1, 1.0595, 1.1225, 1.16, 1.1892, 1.22]
  return table[Math.min(n, table.length - 1)]
}

/** Generate a 1.2s Paul Kellet 1/f pink-noise buffer once per AudioContext for natural Foley textures. */
function getPinkNoiseBuffer(ctx: AudioContext): AudioBuffer | null {
  if (cachedNoiseBuffer && cachedNoiseCtx === ctx) return cachedNoiseBuffer
  if (typeof ctx.createBuffer !== 'function') return null
  try {
    const sampleRate = ctx.sampleRate || 44100
    const length = Math.floor(sampleRate * 1.2)
    const buffer = ctx.createBuffer(1, length, sampleRate)
    const out = buffer.getChannelData(0)
    let b0 = 0
    let b1 = 0
    let b2 = 0
    let b3 = 0
    let b4 = 0
    let b5 = 0
    let b6 = 0
    for (let i = 0; i < length; i++) {
      const white = Math.random() * 2 - 1
      b0 = 0.99886 * b0 + white * 0.0555179
      b1 = 0.99332 * b1 + white * 0.0750759
      b2 = 0.969 * b2 + white * 0.153852
      b3 = 0.8665 * b3 + white * 0.3104856
      b4 = 0.55 * b4 + white * 0.5329522
      b5 = -0.7616 * b5 - white * 0.016898
      out[i] = (b0 + b1 + b2 + b3 + b4 + b5 + b6 + white * 0.5362) * 0.11
      b6 = white * 0.115926
    }
    cachedNoiseBuffer = buffer
    cachedNoiseCtx = ctx
    return buffer
  } catch {
    return null
  }
}

/** Obtain or initialize the singleton studio warmth + early-reflection bus for an AudioContext. */
function getSharedStudioBus(ctx: AudioContext): SharedStudioBus | null {
  const existing = sharedStudioBuses.get(ctx)
  if (existing) return existing
  if (typeof ctx.createGain !== 'function' || typeof ctx.createBiquadFilter !== 'function') {
    return null
  }

  const dryInput = ctx.createGain()
  dryInput.gain.value = 1

  const master = ctx.createGain()
  master.gain.value = 0.92

  const warmth = ctx.createBiquadFilter()
  warmth.type = 'lowpass'
  warmth.frequency.value = 4600
  warmth.Q.value = 0.65

  dryInput.connect(warmth)
  warmth.connect(master)
  master.connect(ctx.destination)

  let wetInput: GainNode | null = null
  if (typeof ctx.createDelay === 'function') {
    wetInput = ctx.createGain()
    wetInput.gain.value = 1

    const d1 = ctx.createDelay(0.25)
    const d2 = ctx.createDelay(0.25)
    d1.delayTime.value = 0.043
    d2.delayTime.value = 0.089

    const damp = ctx.createBiquadFilter()
    damp.type = 'lowpass'
    damp.frequency.value = 1950

    wetInput.connect(d1)
    wetInput.connect(d2)
    d1.connect(damp)
    d2.connect(damp)
    damp.connect(master)
  }

  const bus: SharedStudioBus = { dryInput, wetInput, master }
  sharedStudioBuses.set(ctx, bus)
  sharedBusCreateCount += 1
  return bus
}

/**
 * Acquire an ephemeral per-cue send node into the shared studio bus that
 * automatically disconnects after `lifetimeSec`, preventing permanent DSP node
 * accumulation across long review sessions.
 */
function acquireVoiceSend(
  ctx: AudioContext,
  wetAmount = 0.14,
  volumeScale = 1,
  lifetimeSec = 1.4,
): AudioNode {
  const shared = getSharedStudioBus(ctx)
  if (!shared || typeof ctx.createGain !== 'function') return ctx.destination

  const voice = ctx.createGain()
  voice.gain.value = Math.max(0.0001, volumeScale)
  voice.connect(shared.dryInput)

  let wetSend: GainNode | null = null
  if (wetAmount > 0 && shared.wetInput) {
    wetSend = ctx.createGain()
    wetSend.gain.value = wetAmount
    voice.connect(wetSend)
    wetSend.connect(shared.wetInput)
  }

  activeVoiceSendCount += 1
  const ttlMs = Math.max(60, Math.ceil((lifetimeSec + 0.15) * 1000))
  const timer = setTimeout(() => {
    try {
      voice.disconnect()
      wetSend?.disconnect()
    } catch {
      // Ignore already-disconnected nodes
    }
    activeVoiceSendCount = Math.max(0, activeVoiceSendCount - 1)
  }, ttlMs)
  if (typeof (timer as unknown as { unref?: () => void }).unref === 'function') {
    ;(timer as unknown as { unref: () => void }).unref()
  }

  return voice
}

/** Schedule a short filtered pink-noise transient (wood tap, felt mallet, or paper stroke). */
function triggerNoiseGrain(
  ctx: AudioContext,
  dest: AudioNode,
  startTime: number,
  opts: {
    duration: number
    freqStart: number
    freqEnd?: number
    q?: number
    gain: number
    attack?: number
    filterType?: BiquadFilterType
  },
) {
  const noiseBuf = getPinkNoiseBuffer(ctx)
  if (!noiseBuf || typeof ctx.createBufferSource !== 'function') return
  const src = ctx.createBufferSource()
  src.buffer = noiseBuf
  const maxOffset = Math.max(0, noiseBuf.duration - opts.duration - 0.05)
  const randOffset = maxOffset > 0 ? Math.random() * maxOffset : 0

  const filter = ctx.createBiquadFilter()
  filter.type = opts.filterType ?? 'bandpass'
  filter.Q.value = opts.q ?? 2.2
  filter.frequency.setValueAtTime(opts.freqStart, startTime)
  if (opts.freqEnd && opts.freqEnd !== opts.freqStart) {
    filter.frequency.exponentialRampToValueAtTime(
      Math.max(60, opts.freqEnd),
      startTime + opts.duration,
    )
  }

  const env = ctx.createGain()
  const atk = Math.min(opts.duration * 0.4, opts.attack ?? 0.008)
  env.gain.setValueAtTime(0.0001, startTime)
  env.gain.linearRampToValueAtTime(Math.max(0.0002, opts.gain), startTime + atk)
  env.gain.exponentialRampToValueAtTime(0.0001, startTime + opts.duration)

  src.connect(filter)
  filter.connect(env)
  env.connect(dest)
  src.onended = () => {
    try {
      src.disconnect()
      filter.disconnect()
      env.disconnect()
    } catch {
      // Ignore cleanup race
    }
  }
  src.start(startTime, randOffset, opts.duration + 0.02)
}

/** Schedule a modal harmonic/inharmonic partial with smooth exponential decay. */
function triggerPartial(
  ctx: AudioContext,
  dest: AudioNode,
  startTime: number,
  opts: {
    freq: number
    freqEnd?: number
    duration: number
    gain: number
    attack?: number
    wave?: OscillatorType
    lowpassStart?: number
    lowpassEnd?: number
  },
) {
  const osc = ctx.createOscillator()
  osc.type = opts.wave ?? 'sine'
  osc.frequency.setValueAtTime(opts.freq, startTime)
  if (opts.freqEnd && opts.freqEnd !== opts.freq) {
    osc.frequency.exponentialRampToValueAtTime(
      Math.max(40, opts.freqEnd),
      startTime + Math.min(opts.duration, 0.08),
    )
  }

  const env = ctx.createGain()
  const atk = opts.attack ?? 0.006
  env.gain.setValueAtTime(0.0001, startTime)
  env.gain.linearRampToValueAtTime(Math.max(0.0002, opts.gain), startTime + atk)
  env.gain.exponentialRampToValueAtTime(0.0001, startTime + opts.duration)

  let lp: BiquadFilterNode | null = null
  if (opts.lowpassStart && typeof ctx.createBiquadFilter === 'function') {
    lp = ctx.createBiquadFilter()
    lp.type = 'lowpass'
    lp.Q.value = 1.15
    lp.frequency.setValueAtTime(opts.lowpassStart, startTime)
    if (opts.lowpassEnd) {
      lp.frequency.exponentialRampToValueAtTime(
        Math.max(120, opts.lowpassEnd),
        startTime + Math.min(opts.duration * 0.65, 0.36),
      )
    }
    osc.connect(lp)
    lp.connect(env)
  } else {
    osc.connect(env)
  }

  env.connect(dest)
  osc.onended = () => {
    try {
      osc.disconnect()
      lp?.disconnect()
      env.disconnect()
    } catch {
      // Ignore cleanup race
    }
  }
  osc.start(startTime)
  osc.stop(startTime + opts.duration + 0.025)
}

/* ============================================================================
 * 6 BESPOKE ACOUSTIC INSTRUMENT & FOLEY MODELS
 * ============================================================================ */

/** 1. CRISP ('清脆木叩'): Warm walnut mechanical switch / damped rosewood marimba tap. */
function playCrispWoodPack(
  ctx: AudioContext,
  tone: FeedbackTone,
  vol: number,
  pitchMult: number,
) {
  const bus = acquireVoiceSend(ctx, 0.08, vol, 0.55)
  const t0 = ctx.currentTime + 0.005

  const tapWood = (at: number, pitch: number, strength = 1) => {
    triggerNoiseGrain(ctx, bus, at, {
      duration: 0.016,
      freqStart: 1750,
      freqEnd: 920,
      q: 2.6,
      gain: 0.055 * strength,
      attack: 0.002,
    })
    triggerPartial(ctx, bus, at, {
      freq: pitch * 1.18,
      freqEnd: pitch,
      duration: 0.095,
      gain: 0.052 * strength,
      attack: 0.003,
      wave: 'sine',
    })
    triggerPartial(ctx, bus, at, {
      freq: pitch * 3.92,
      duration: 0.032,
      gain: 0.012 * strength,
      attack: 0.002,
      wave: 'sine',
    })
  }

  if (tone === 'miss') {
    tapWood(t0, 196, 0.85)
    return
  }
  if (tone === 'hint') {
    tapWood(t0, 293.66, 0.75)
    return
  }
  if (tone === 'hit') {
    tapWood(t0, 329.63 * pitchMult, 0.9)
    tapWood(t0 + 0.068, 440 * pitchMult, 1.0)
    return
  }
  const seq =
    tone === 'secret_reveal'
      ? [329.63, 440, 554.37, 659.25]
      : tone === 'gate_clear'
        ? [293.66, 369.99, 440, 587.33]
        : [329.63, 493.88]
  seq.forEach((f, idx) => tapWood(t0 + idx * 0.072, f, 0.85 + idx * 0.06))
}

/** 2. PEN-PAPER ('钢笔落纸'): Fountain-pen gold nib gliding across textured cotton paper + gentle blotter thud. */
function playPenPaperPack(
  ctx: AudioContext,
  tone: FeedbackTone,
  vol: number,
  pitchMult: number,
) {
  const bus = acquireVoiceSend(ctx, 0.06, vol, 0.7)
  const t0 = ctx.currentTime + 0.005

  const nibStroke = (at: number, dur: number, fStart: number, fEnd: number, level = 1) => {
    triggerNoiseGrain(ctx, bus, at, {
      duration: dur,
      freqStart: fStart,
      freqEnd: fEnd,
      q: 1.85,
      gain: 0.075 * level,
      attack: Math.min(0.018, dur * 0.25),
    })
    triggerNoiseGrain(ctx, bus, at + 0.004, {
      duration: dur * 0.8,
      freqStart: 2750,
      freqEnd: 2150,
      q: 3.4,
      gain: 0.024 * level,
      attack: 0.012,
    })
  }

  triggerPartial(ctx, bus, t0, {
    freq: 148,
    freqEnd: 96,
    duration: 0.048,
    gain: 0.028,
    attack: 0.004,
  })

  if (tone === 'miss' || tone === 'hint') {
    nibStroke(t0, 0.09, 1250, 880, 0.85)
    return
  }
  if (tone === 'hit') {
    nibStroke(t0, 0.065, 1100 * pitchMult, 920 * pitchMult, 0.9)
    nibStroke(t0 + 0.072, 0.135, 1180 * pitchMult, 1680 * pitchMult, 1.05)
    return
  }
  nibStroke(t0, 0.125, 1080, 1460, 1.0)
  nibStroke(t0 + 0.145, 0.085, 1380, 1060, 0.88)
  nibStroke(t0 + 0.25, 0.155, 1120, 1740, 1.08)
  triggerPartial(ctx, bus, t0 + 0.41, {
    freq: 220,
    freqEnd: 146,
    duration: 0.07,
    gain: 0.032,
    attack: 0.004,
  })
}

/** 3. PORCELAIN ('青瓷轻鸣'): Ru-kiln celadon teacup resonant modal chime. */
function playPorcelainPack(
  ctx: AudioContext,
  tone: FeedbackTone,
  vol: number,
  pitchMult: number,
) {
  const bus = acquireVoiceSend(ctx, 0.2, vol, 1.05)
  const t0 = ctx.currentTime + 0.005

  const strikeCeladon = (at: number, f0: number, level = 1) => {
    triggerNoiseGrain(ctx, bus, at, {
      duration: 0.011,
      freqStart: 2300,
      freqEnd: 1400,
      q: 3.0,
      gain: 0.032 * level,
      attack: 0.002,
    })
    triggerPartial(ctx, bus, at, {
      freq: f0,
      duration: 0.56,
      gain: 0.048 * level,
      attack: 0.004,
    })
    triggerPartial(ctx, bus, at, {
      freq: f0 * 2.68,
      duration: 0.21,
      gain: 0.018 * level,
      attack: 0.003,
    })
    triggerPartial(ctx, bus, at, {
      freq: f0 * 4.92,
      duration: 0.075,
      gain: 0.007 * level,
      attack: 0.002,
    })
  }

  if (tone === 'miss') {
    strikeCeladon(t0, 392.0, 0.75)
    return
  }
  if (tone === 'hit' || tone === 'hint') {
    const m = tone === 'hit' ? pitchMult : 1
    strikeCeladon(t0, 659.25 * m, 0.95)
    if (tone === 'hit') strikeCeladon(t0 + 0.11, 880.0 * m, 0.82)
    return
  }
  const notes =
    tone === 'secret_reveal'
      ? [587.33, 739.99, 880.0, 1174.66]
      : [587.33, 880.0, 1046.5]
  notes.forEach((f, i) => strikeCeladon(t0 + i * 0.115, f, 0.92 - i * 0.05))
}

/** 4. FROST-CHIME ('冰晶风铃'): High-purity suspended glacier glass rods + gentle wind breath. */
function playFrostChimePack(
  ctx: AudioContext,
  tone: FeedbackTone,
  vol: number,
  pitchMult: number,
) {
  const bus = acquireVoiceSend(ctx, 0.28, vol, 1.2)
  const t0 = ctx.currentTime + 0.005

  triggerNoiseGrain(ctx, bus, t0, {
    duration: 0.28,
    freqStart: 1600,
    freqEnd: 2400,
    q: 1.2,
    gain: 0.012,
    attack: 0.06,
  })

  const ringGlassRod = (at: number, f0: number, level = 1) => {
    triggerPartial(ctx, bus, at, {
      freq: f0,
      duration: 0.72,
      gain: 0.034 * level,
      attack: 0.008,
    })
    triggerPartial(ctx, bus, at, {
      freq: f0 * 2.756,
      duration: 0.28,
      gain: 0.011 * level,
      attack: 0.004,
    })
  }

  if (tone === 'miss') {
    ringGlassRod(t0, 523.25, 0.7)
    return
  }
  const m = tone === 'hit' ? pitchMult : 1
  const rods =
    tone === 'hit' || tone === 'hint'
      ? [739.99 * m, 1108.73 * m]
      : [739.99, 987.77, 1108.73, 1479.98]
  rods.forEach((f, i) => ringGlassRod(t0 + i * 0.088, f, 0.9))
}

/** 5. GUQIN ('竹林古琴'): Plucked silk string + paulownia wood body lowpass sweep & harmonic 泛音. */
function playGuqinPack(
  ctx: AudioContext,
  tone: FeedbackTone,
  vol: number,
  pitchMult: number,
) {
  const bus = acquireVoiceSend(ctx, 0.24, vol, 1.55)
  const t0 = ctx.currentTime + 0.005

  const pluckSilkString = (at: number, f0: number, isHarmonic = false, level = 1) => {
    triggerNoiseGrain(ctx, bus, at, {
      duration: 0.018,
      freqStart: isHarmonic ? 1900 : 1200,
      freqEnd: 580,
      q: 2.0,
      gain: 0.028 * level,
      attack: 0.003,
    })

    if (isHarmonic) {
      triggerPartial(ctx, bus, at, {
        freq: f0,
        duration: 0.95,
        gain: 0.048 * level,
        attack: 0.012,
        wave: 'sine',
      })
      triggerPartial(ctx, bus, at, {
        freq: f0 * 2,
        duration: 0.45,
        gain: 0.014 * level,
        attack: 0.01,
        wave: 'sine',
      })
    } else {
      triggerPartial(ctx, bus, at, {
        freq: f0 * 0.996,
        freqEnd: f0,
        duration: 1.05,
        gain: 0.058 * level,
        attack: 0.008,
        wave: 'triangle',
        lowpassStart: 2200,
        lowpassEnd: 460,
      })
      triggerPartial(ctx, bus, at, {
        freq: f0 * 2,
        duration: 0.52,
        gain: 0.022 * level,
        attack: 0.01,
        wave: 'sine',
      })
    }
  }

  if (tone === 'miss') {
    pluckSilkString(t0, 196.0, false, 0.85)
    return
  }
  if (tone === 'hit' || tone === 'hint') {
    const m = tone === 'hit' ? pitchMult : 1
    pluckSilkString(t0, 293.66 * m, false, 0.95)
    if (tone === 'hit') pluckSilkString(t0 + 0.14, 440.0 * m, true, 0.9)
    return
  }
  pluckSilkString(t0, 293.66, false, 1.0)
  pluckSilkString(t0 + 0.18, 440.0, false, 0.92)
  pluckSilkString(t0 + 0.36, 587.33, true, 1.0)
}

/** 6. STARLIGHT-BELL ('星海编钟'): Ancient dual-tone Bianzhong bronze bell + astral fifth shimmer. */
function playStarlightBellPack(
  ctx: AudioContext,
  tone: FeedbackTone,
  vol: number,
  pitchMult: number,
) {
  const bus = acquireVoiceSend(ctx, 0.3, vol, 1.8)
  const t0 = ctx.currentTime + 0.005

  const strikeBianzhong = (at: number, f0: number, level = 1) => {
    triggerNoiseGrain(ctx, bus, at, {
      duration: 0.015,
      freqStart: 1450,
      freqEnd: 720,
      q: 2.2,
      gain: 0.034 * level,
      attack: 0.003,
    })
    triggerPartial(ctx, bus, at, {
      freq: f0,
      duration: 1.18,
      gain: 0.048 * level,
      attack: 0.007,
    })
    triggerPartial(ctx, bus, at, {
      freq: f0 * 1.189,
      duration: 0.62,
      gain: 0.021 * level,
      attack: 0.006,
    })
    triggerPartial(ctx, bus, at, {
      freq: f0 * 3.0,
      duration: 0.55,
      gain: 0.013 * level,
      attack: 0.01,
    })
  }

  if (tone === 'miss') {
    strikeBianzhong(t0, 261.63, 0.8)
    return
  }
  if (tone === 'hit' || tone === 'hint') {
    const m = tone === 'hit' ? pitchMult : 1
    strikeBianzhong(t0, 392.0 * m, 0.92)
    if (tone === 'hit') strikeBianzhong(t0 + 0.15, 587.33 * m, 0.95)
    return
  }
  const bells = [392.0, 493.88, 587.33, 783.99]
  bells.forEach((f, i) => strikeBianzhong(t0 + i * 0.145, f, 0.95))
}

export function playFeedbackTone(
  tone: FeedbackTone,
  enabled?: boolean,
  packOverride?: string,
  options?: PlayFeedbackOptions,
): void {
  const userSoundEnabled = getFeedbackSoundEnabled()
  if (enabled === false) return
  if (!packOverride) {
    if (!userSoundEnabled) return
    if (getFeedbackMode() === 'pure') return
  }
  const pack = normalizeSoundPackId(packOverride || getCachedSoundPack())
  if (pack === 'silent') return

  const configuredVol = options?.volumeOverride ?? getFeedbackSfxVolume()
  const effectiveVol = packOverride
    ? Math.max(0.25, configuredVol)
    : configuredVol
  if (effectiveVol <= 0.005) return

  const ctx = getAudioContext()
  if (!ctx) return

  const pitchMult = tone === 'hit' ? comboPitchRatio(options?.comboCount) : 1

  const dispatchTone = () => {
    try {
      switch (pack) {
        case 'pen-paper':
          playPenPaperPack(ctx, tone, effectiveVol, pitchMult)
          break
        case 'porcelain':
          playPorcelainPack(ctx, tone, effectiveVol, pitchMult)
          break
        case 'frost-chime':
          playFrostChimePack(ctx, tone, effectiveVol, pitchMult)
          break
        case 'guqin':
          playGuqinPack(ctx, tone, effectiveVol, pitchMult)
          break
        case 'starlight-bell':
          playStarlightBellPack(ctx, tone, effectiveVol, pitchMult)
          break
        case 'crisp':
        default:
          playCrispWoodPack(ctx, tone, effectiveVol, pitchMult)
          break
      }
    } catch {
      // WebAudio synthesis must never interrupt study interactions
    }
  }

  if (ctx.state === 'suspended' && typeof ctx.resume === 'function') {
    void ctx.resume().then(dispatchTone).catch(() => {})
    return
  }
  dispatchTone()
}

export function previewSoundPack(packId: string): void {
  const normalized = normalizeSoundPackId(packId)
  if (normalized === 'silent') return
  const showcaseTone: FeedbackTone =
    normalized === 'starlight-bell'
      ? 'secret_reveal'
      : normalized === 'guqin' || normalized === 'frost-chime'
        ? 'gate_clear'
        : 'insight'
  playFeedbackTone(showcaseTone, true, normalized)
}

/**
 * Curated subtle desk micro-Foley (<18ms soft textures at ~25% gain) restricted
 * strictly to 4 high-value study gestures:
 *  - `card_flip`: turning a flashcard
 *  - `task_check`: completing a study task / checklist item
 *  - `ritual_chime`: starting or sealing a Focus Ritual timer
 *  - `switch_tick`: toggling a tactile studio switch
 */
export function playSubtleFoley(
  kind: SubtleFoleyKind,
  opts?: { force?: boolean },
): void {
  const force = Boolean(opts?.force)
  if (!force) {
    if (!getFeedbackSoundEnabled() || !getSubtleFoleyEnabled()) return
    if (getFeedbackMode() === 'pure') return
    if (normalizeSoundPackId(getCachedSoundPack()) === 'silent') return
    const nowMs = Date.now()
    if (nowMs - lastSubtleFoleyMs < 45) return
    lastSubtleFoleyMs = nowMs
  }

  const vol = force ? Math.max(0.35, getFeedbackSfxVolume()) : getFeedbackSfxVolume()
  if (vol <= 0.01) return

  const ctx = getAudioContext()
  if (!ctx) return

  try {
    const t0 = ctx.currentTime + 0.003
    if (kind === 'card_flip') {
      const bus = acquireVoiceSend(ctx, 0.04, vol, 0.16)
      triggerNoiseGrain(ctx, bus, t0, {
        duration: 0.036,
        freqStart: 880,
        freqEnd: 1850,
        q: 1.7,
        gain: 0.026,
        attack: 0.006,
      })
      return
    }
    if (kind === 'task_check') {
      const bus = acquireVoiceSend(ctx, 0.06, vol, 0.2)
      triggerNoiseGrain(ctx, bus, t0, {
        duration: 0.022,
        freqStart: 1320,
        freqEnd: 1960,
        q: 2.3,
        gain: 0.024,
        attack: 0.003,
      })
      triggerPartial(ctx, bus, t0 + 0.008, {
        freq: 440,
        freqEnd: 523.25,
        duration: 0.055,
        gain: 0.018,
        attack: 0.003,
      })
      return
    }
    if (kind === 'switch_tick') {
      const bus = acquireVoiceSend(ctx, 0.02, vol, 0.12)
      triggerNoiseGrain(ctx, bus, t0, {
        duration: 0.011,
        freqStart: 1680,
        freqEnd: 960,
        q: 2.8,
        gain: 0.018,
        attack: 0.0015,
      })
      triggerPartial(ctx, bus, t0, {
        freq: 380,
        freqEnd: 260,
        duration: 0.018,
        gain: 0.014,
        attack: 0.0015,
      })
      return
    }
    if (kind === 'ritual_chime') {
      const bus = acquireVoiceSend(ctx, 0.22, vol, 0.95)
      triggerPartial(ctx, bus, t0, {
        freq: 528,
        duration: 0.68,
        gain: 0.03,
        attack: 0.008,
      })
      triggerPartial(ctx, bus, t0 + 0.09, {
        freq: 792,
        duration: 0.54,
        gain: 0.02,
        attack: 0.01,
      })
    }
  } catch {
    // Ignore WebAudio transient errors
  }
}

export function getFeedbackAudioStatsForTests(): {
  sharedBusCreateCount: number
  activeVoiceSendCount: number
} {
  return {
    sharedBusCreateCount,
    activeVoiceSendCount,
  }
}

export function resetFeedbackAudioForTests(): void {
  audioCtx = null
  cachedNoiseBuffer = null
  cachedNoiseCtx = null
  sharedBusCreateCount = 0
  activeVoiceSendCount = 0
  lastSubtleFoleyMs = 0
}
