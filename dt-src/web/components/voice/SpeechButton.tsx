'use client'

import { useCallback, useEffect, useRef, useState } from 'react'
import { ChevronDown, Play, Square, Volume2 } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { VOICE_PLAYBACK_RATES } from '@/hooks/useVoicePlaybackRate'
import { AnchoredMenu } from '@/shared/ui/AnchoredMenu'
import { browserStorage } from '@/shared/storage'
import Tooltip from '@/shared/ui/Tooltip'
import {
  fetchTtsAudioChunk,
  type TtsAudioChunkResult,
} from '@/features/settings/transport/voice-quickwin-api'
import { getLocale } from '@/lib/datetime'
import { notify } from '@/lib/notifications'
import { useVoiceAutoplay } from '@/hooks/useVoiceAutoplay'
import { SPEECH_PLAYBACK_FAILURE_MESSAGE, SPEECH_TIMEOUT_MESSAGE } from '@/lib/voice-settings'

// Speaker button: synthesizes this one reply and plays it. Auto-play of later
// replies is a Settings preference (`autoPlayFresh`), not a first-click prompt.
let activePlayback: { owner: object; stop: () => void } | null = null

export function claimActivePlayback(owner: object, stop: () => void): void {
  if (activePlayback && activePlayback.owner !== owner) {
    activePlayback.stop()
  }
  activePlayback = { owner, stop }
}

export function releaseActivePlayback(owner: object): void {
  if (activePlayback?.owner === owner) {
    activePlayback = null
  }
}

/** Split speech into <= 140-char chunks to avoid Chromium's 15s speechSynthesis silence cutoff. */
export function chunkSpeechForBrowser(text: string, maxChars = 140): string[] {
  const cleaned = text.replace(/\s+/g, ' ').trim()
  if (!cleaned) return []
  const chunks: string[] = []
  let rest = cleaned
  while (rest.length > maxChars) {
    const window = rest.slice(0, maxChars)
    let cut = -1
    for (const sep of ['。', '！', '？', '；', '.', '!', '?', ';', '，', ',', ' ']) {
      const idx = window.lastIndexOf(sep)
      if (idx > Math.floor(maxChars * 0.45)) {
        cut = Math.max(cut, idx + 1)
      }
    }
    if (cut <= 0) cut = maxChars
    const head = rest.slice(0, cut).trim()
    if (head) chunks.push(head)
    rest = rest.slice(cut).trim()
  }
  if (rest) chunks.push(rest)
  return chunks
}

const CJK_CHAR_RE = /[\u3400-\u9fff]/
const SENTENCE_CHUNK_RE = /[^。！？；.!?\n]+[。！？；.!?\n]?/g
const OS_ROBOTIC_NOTIFIED_KEY = 'deeptutor.voice.osRoboticNotified.v1'
let osRoboticNotifiedInSession = false

export function resetOsRoboticNoticeForTest(): void {
  osRoboticNotifiedInSession = false
  if (typeof window !== 'undefined') {
    browserStorage.removeRaw('session', OS_ROBOTIC_NOTIFIED_KEY)
  }
}

function hasShownOsRoboticNotice(): boolean {
  if (osRoboticNotifiedInSession) return true
  if (typeof window !== 'undefined') {
    if (browserStorage.readRaw('session', OS_ROBOTIC_NOTIFIED_KEY) === '1') {
      osRoboticNotifiedInSession = true
      return true
    }
  }
  return false
}

function markOsRoboticNoticeShown(): void {
  osRoboticNotifiedInSession = true
  if (typeof window !== 'undefined') {
    browserStorage.writeRaw('session', OS_ROBOTIC_NOTIFIED_KEY, '1')
  }
}

export function shouldChunkChineseSpeech(text: string, threshold = 120): boolean {
  const trimmed = text.trim()
  return trimmed.length > threshold && CJK_CHAR_RE.test(trimmed)
}

export function splitChineseSpeechChunks(text: string, maxChars = 120): string[] {
  const cleaned = text.replace(/\r\n/g, '\n').trim()
  if (!cleaned) return []
  if (cleaned.length <= maxChars) return [cleaned]
  const rawSentences = cleaned.match(SENTENCE_CHUNK_RE) ?? [cleaned]
  const chunks: string[] = []
  let current = ''
  for (const raw of rawSentences) {
    const sentence = raw.trim()
    if (!sentence) continue
    if (sentence.length > maxChars) {
      if (current) {
        chunks.push(current)
        current = ''
      }
      for (const piece of chunkSpeechForBrowser(sentence, maxChars)) {
        chunks.push(piece)
      }
      continue
    }
    if (!current) {
      current = sentence
    } else if (current.length + 1 + sentence.length <= maxChars) {
      current = `${current} ${sentence}`
    } else {
      chunks.push(current)
      current = sentence
    }
  }
  if (current) chunks.push(current)
  return chunks
}
// 50 ms of playable unsigned 8-bit PCM silence; an empty WAV cannot unlock playback.
const SILENT_UNLOCK_WAV =
  'data:audio/wav;base64,UklGRrQBAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YZABAACAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICA'

export function PlayAudioButton({
  content,
  conversationKey,
  autoPlayFresh,
  selection = false,
  playbackRate = 1,
  onPlaybackRateChange,
  className,
}: {
  content: string
  conversationKey?: string
  autoPlayFresh: boolean
  playbackRate?: number
  onPlaybackRateChange?: (rate: number) => void
  selection?: boolean
  className?: string
}) {
  const { t } = useTranslation()
  const { autoplayEnabled } = useVoiceAutoplay(conversationKey)
  const [state, setState] = useState<'idle' | 'loading' | 'playing'>('idle')
  const [rateMenuOpen, setRateMenuOpen] = useState(false)
  const rateMenuRef = useRef<HTMLDivElement>(null)
  const audioRef = useRef<HTMLAudioElement | null>(null)
  const rateRef = useRef(playbackRate)
  useEffect(() => {
    rateRef.current = playbackRate
    if (audioRef.current) audioRef.current.playbackRate = playbackRate
  }, [playbackRate])
  const urlRef = useRef<string | null>(null)
  const abortRef = useRef<AbortController | null>(null)
  const genRef = useRef(0)
  const autoPlayedRef = useRef(false)
  const playbackOwnerRef = useRef<object>({})

  const speechUtteranceRef = useRef<SpeechSynthesisUtterance | null>(null)

  const notifyOsRoboticFallback = useCallback(() => {
    if (hasShownOsRoboticNotice()) return
    markOsRoboticNoticeShown()
    notify(
      t('voice.osRoboticNotice', {
        defaultValue:
          'Currently using system basic voice. Enable natural AI voice in Voice Settings for clearer tutoring.',
      }),
      {
        tone: 'info',
        durationMs: 7000,
        dedupeKey: 'voice-os-robotic-fallback',
        action: {
          label: t('voice.openVoiceSettings', { defaultValue: 'Voice Settings' }),
          onClick: () => {
            if (typeof window !== 'undefined') {
              window.location.assign('/settings/voice')
            }
          },
        },
      },
    )
  }, [t])

  const cleanup = useCallback(() => {
    abortRef.current?.abort()
    abortRef.current = null
    if (audioRef.current) {
      audioRef.current.pause()
      audioRef.current = null
    }
    if (urlRef.current) {
      URL.revokeObjectURL(urlRef.current)
      urlRef.current = null
    }
    if (speechUtteranceRef.current) {
      speechUtteranceRef.current = null
      if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
        try {
          window.speechSynthesis.cancel()
        } catch {
          /* ignore */
        }
      }
    }
  }, [])

  const speakWithBrowserFallback = useCallback(
    async (gen: number): Promise<boolean> => {
      if (
        typeof window === 'undefined' ||
        !('speechSynthesis' in window) ||
        typeof SpeechSynthesisUtterance === 'undefined'
      ) {
        return false
      }
      const { prepareBrowserSpeech } = await import('@/lib/browser-math-speech')
      const { text: cleanText, language } = await prepareBrowserSpeech(content)
      if (gen !== genRef.current) return true
      if (!cleanText) return false
      try {
        if (audioRef.current) {
          audioRef.current.pause()
          audioRef.current.src = ''
          audioRef.current = null
        }
        if (urlRef.current) {
          URL.revokeObjectURL(urlRef.current)
          urlRef.current = null
        }
        window.speechSynthesis.cancel()
        const chunks = chunkSpeechForBrowser(cleanText.slice(0, 3000), 140)
        if (!chunks.length) return false
        const lang = getLocale(language)
        const rate = Math.min(2, Math.max(0.5, rateRef.current || 1))
        let index = 0
        const speakNext = () => {
          if (gen !== genRef.current) return
          if (index >= chunks.length) {
            speechUtteranceRef.current = null
            setState('idle')
            releaseActivePlayback(playbackOwnerRef.current)
            return
          }
          const utter = new SpeechSynthesisUtterance(chunks[index++])
          utter.lang = lang
          utter.rate = rate
          utter.onend = () => {
            if (gen !== genRef.current) return
            speakNext()
          }
          utter.onerror = () => {
            if (gen !== genRef.current) return
            speechUtteranceRef.current = null
            setState('idle')
            releaseActivePlayback(playbackOwnerRef.current)
          }
          speechUtteranceRef.current = utter
          window.speechSynthesis.speak(utter)
        }
        setState('playing')
        notifyOsRoboticFallback()
        speakNext()
        return true
      } catch {
        return false
      }
    },
    [content, notifyOsRoboticFallback],
  )

  const stop = useCallback(() => {
    genRef.current += 1
    cleanup()
    setState('idle')
    if (activePlayback?.owner === playbackOwnerRef.current) activePlayback = null
  }, [cleanup])

  const play = useCallback(async () => {
    activePlayback?.stop()
    const gen = ++genRef.current
    abortRef.current?.abort()
    const ac = new AbortController()
    abortRef.current = ac
    activePlayback = { owner: playbackOwnerRef.current, stop }
    setState('loading')

    // WebKit evaluates media playback eligibility when play() is called. Keep
    // this element unlocked in the click task, then replace its source after
    // synthesis completes rather than constructing a new audio element then.
    const audio = new Audio(SILENT_UNLOCK_WAV)
    audioRef.current = audio
    void Promise.resolve(audio.play()).catch(() => {
      /* Unlocking playback can fail on clients that already permit it. */
    })

    const chunks = shouldChunkChineseSpeech(content, 120)
      ? splitChineseSpeechChunks(content, 120)
      : [content]
    if (!chunks.length) {
      stop()
      return
    }

    const chunkPromises = new Map<number, Promise<TtsAudioChunkResult>>()
    const ensurePrefetched = (index: number): Promise<TtsAudioChunkResult> => {
      const existing = chunkPromises.get(index)
      if (existing) return existing
      const promise = fetchTtsAudioChunk(chunks[index], ac.signal)
      chunkPromises.set(index, promise)
      return promise
    }

    const playChunk = async (index: number): Promise<void> => {
      const result = await ensurePrefetched(index)
      if (gen !== genRef.current) return
      if (!result.ok) {
        if (result.aborted) return
        const detailMsg = result.detail.trim()
        const notifiedDetail = index === 0 && Boolean(detailMsg)
        if (notifiedDetail) {
          notify(detailMsg, { tone: 'error' })
        }
        if (index === 0 && (await speakWithBrowserFallback(gen))) return
        if (gen !== genRef.current) return
        if (!notifiedDetail) {
          notify(
            detailMsg ||
              t(
                result.status === 504 ? SPEECH_TIMEOUT_MESSAGE : SPEECH_PLAYBACK_FAILURE_MESSAGE,
              ),
            { tone: 'error' },
          )
        }
        stop()
        return
      }
      if (result.ttsTier === 'os_native') {
        notifyOsRoboticFallback()
      }
      if (index + 1 < chunks.length) {
        void ensurePrefetched(index + 1)
      }
      if (urlRef.current) {
        URL.revokeObjectURL(urlRef.current)
        urlRef.current = null
      }
      const url = URL.createObjectURL(result.blob)
      urlRef.current = url
      audio.src = url
      audio.load()
      audio.playbackRate = rateRef.current
      audio.onended = () => {
        if (gen !== genRef.current) return
        if (index + 1 < chunks.length) {
          void playChunk(index + 1)
          return
        }
        setState('idle')
        cleanup()
        if (activePlayback?.owner === playbackOwnerRef.current) activePlayback = null
      }
      audio.onerror = async () => {
        if (gen !== genRef.current) return
        if (await speakWithBrowserFallback(gen)) return
        notify(t(SPEECH_PLAYBACK_FAILURE_MESSAGE), {
          tone: 'error',
        })
        stop()
      }
      try {
        await audio.play()
      } catch {
        if (gen !== genRef.current) return
        if (await speakWithBrowserFallback(gen)) return
        notify(t(SPEECH_PLAYBACK_FAILURE_MESSAGE), {
          tone: 'error',
        })
        stop()
        return
      }
      if (gen !== genRef.current) {
        audio.pause()
        return
      }
      setState('playing')
    }

    await playChunk(0)
  }, [cleanup, content, notifyOsRoboticFallback, speakWithBrowserFallback, stop, t])

  const handleClick = useCallback(() => {
    if (state === 'playing' || state === 'loading') {
      stop()
      return
    }
    void play()
  }, [play, state, stop])

  // Auto-play a freshly-generated reply when Settings auto-play is on.
  useEffect(() => {
    if (!autoPlayFresh || !autoplayEnabled) return
    if (autoPlayedRef.current) return
    if (!content.trim()) return
    autoPlayedRef.current = true
    const id = window.setTimeout(() => void play(), 0)
    return () => window.clearTimeout(id)
  }, [autoPlayFresh, autoplayEnabled, content, play])

  useEffect(
    () => () => {
      genRef.current += 1
      cleanup()
      if (activePlayback?.owner === playbackOwnerRef.current) activePlayback = null
    },
    [cleanup]
  )

  return (
    <div data-study-actions="" className={`relative inline-flex ${selection ? 'h-full' : ''}`}>
      <Tooltip
        label={state !== 'idle' ? t('Stop') : t(selection ? 'Read aloud' : 'Play aloud')}
        side="top"
      >
        <button
          type="button"
          onClick={handleClick}
          aria-label={state !== 'idle' ? t('Stop') : t(selection ? 'Read aloud' : 'Play aloud')}
          aria-busy={state === 'loading'}
          className={
            className ??
            `inline-flex items-center justify-center rounded-md p-1 transition-colors ${
              state === 'playing'
                ? 'text-[var(--primary)]'
                : 'text-[var(--muted-foreground)] hover:bg-muted/50 hover:text-[var(--foreground)]'
            }`
          }
        >
          {state === 'loading' ? (
            <Volume2 size={15} strokeWidth={1.8} className="animate-pulse text-[var(--primary)]" />
          ) : state === 'playing' ? (
            <Square size={13} strokeWidth={1.8} className="fill-current" />
          ) : selection ? (
            <Play size={15} strokeWidth={1.8} className="fill-current" />
          ) : (
            <Volume2 size={15} strokeWidth={1.5} />
          )}
        </button>
      </Tooltip>
      {onPlaybackRateChange && (
        <div className="relative inline-flex" ref={rateMenuRef}>
          <Tooltip label={t('Playback speed')} side="top">
            <button
              type="button"
              aria-label={t('Playback speed')}
              aria-haspopup="menu"
              aria-expanded={rateMenuOpen}
              onClick={() => setRateMenuOpen(open => !open)}
              className="inline-flex items-center rounded px-1 text-muted-foreground hover:bg-muted"
            >
              <ChevronDown size={12} aria-hidden="true" />
            </button>
          </Tooltip>
          {rateMenuOpen && (
            <AnchoredMenu anchor={rateMenuRef} setOpen={setRateMenuOpen} label={t('Playback speed')}>
              {VOICE_PLAYBACK_RATES.map(rate => (
                <button
                  key={rate}
                  type="button"
                  role="menuitemradio"
                  aria-checked={playbackRate === rate}
                  className="rounded px-3 py-1 text-left text-xs text-muted-foreground hover:bg-muted aria-checked:font-semibold aria-checked:text-foreground"
                  onClick={() => {
                    onPlaybackRateChange(rate)
                    setRateMenuOpen(false)
                    rateMenuRef.current?.querySelector('button')?.focus()
                  }}
                >
                  {rate}×
                </button>
              ))}
            </AnchoredMenu>
          )}
        </div>
      )}
    </div>
  )
}
