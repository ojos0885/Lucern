'use client'

import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { apiRequest } from '@/shared/api/typed-client'

interface VoiceChoice {
  id: string
  label: string
}

const PEDAGOGY_MODES = [
  { value: 'dialogue', labelKey: 'audioPlayer.modeDialogue' },
  { value: 'monologue', labelKey: 'audioPlayer.modeMonologue' },
  { value: 'exam_drill', labelKey: 'audioPlayer.modeExamDrill' },
] as const

const DURATION_OPTIONS = [1, 3, 5, 10, 15] as const

/**
 * Structured Audio Overview generator options.
 * Uses discovered voice selectors, pedagogy mode, and target duration.
 */
export default function NoteAudioOptions({
  value,
  disabled,
  onChange,
}: {
  value: Record<string, unknown>
  disabled?: boolean
  onChange: (value: Record<string, unknown>) => void
}) {
  const { t } = useTranslation()
  const [voices, setVoices] = useState<VoiceChoice[]>([])

  useEffect(() => {
    let active = true
    void apiRequest('get', '/api/voice/capabilities')
      .then((res) => {
        if (!active || !res || typeof res !== 'object') return
        const rec = res as Record<string, unknown>
        const out: VoiceChoice[] = []
        const seen = new Set<string>()
        const pushVoice = (id: unknown, label?: unknown) => {
          const clean = String(id || '').trim()
          if (!clean || seen.has(clean)) return
          seen.add(clean)
          out.push({ id: clean, label: String(label || clean).trim() || clean })
        }
        const osVoices = rec.os_native_voices
        if (Array.isArray(osVoices)) {
          for (const v of osVoices) {
            if (v && typeof v === 'object') {
              const r = v as Record<string, unknown>
              pushVoice(r.id, r.label || r.id)
            }
          }
        }
        const localPacks = rec.local_voice_packs
        if (Array.isArray(localPacks)) {
          for (const pack of localPacks) {
            if (!pack || typeof pack !== 'object') continue
            const p = pack as Record<string, unknown>
            const defaults = p.default_voices
            if (defaults && typeof defaults === 'object') {
              for (const pair of Object.values(defaults as Record<string, unknown>)) {
                if (pair && typeof pair === 'object') {
                  for (const vid of Object.values(pair as Record<string, unknown>)) {
                    pushVoice(vid, vid)
                  }
                }
              }
            }
          }
        }
        setVoices(out)
      })
      .catch(() => {
        /* non-blocking: Auto voice selection always works */
      })
    return () => {
      active = false
    }
  }, [])

  const pedagogyMode = String(value.pedagogy_mode || 'dialogue')
  const targetMinutes = Number(value.target_minutes) || 3

  return (
    <fieldset
      disabled={disabled}
      data-testid="note-audio-options"
      className="dt-note-audio-options flex flex-wrap items-end gap-3 rounded-xl border border-[var(--border)] bg-[var(--background)] p-3 text-xs"
    >
      <label className="flex min-w-[132px] flex-col gap-1 text-xs font-medium text-[var(--foreground)]">
        <span>{t('audioPlayer.pedagogyModeLabel')}</span>
        <select
          data-testid="note-audio-mode-select"
          value={pedagogyMode}
          onChange={(e) => onChange({ ...value, pedagogy_mode: e.target.value })}
          className="min-h-[34px] rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-xs text-[var(--foreground)]"
        >
          {PEDAGOGY_MODES.map((m) => (
            <option key={m.value} value={m.value}>
              {t(m.labelKey)}
            </option>
          ))}
        </select>
      </label>

      <label className="flex min-w-[116px] flex-col gap-1 text-xs font-medium text-[var(--foreground)]">
        <span>{t('Duration (minutes)')}</span>
        <select
          data-testid="note-audio-duration-select"
          value={targetMinutes}
          onChange={(e) => onChange({ ...value, target_minutes: Number(e.target.value) })}
          className="min-h-[34px] rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-xs text-[var(--foreground)]"
        >
          {DURATION_OPTIONS.map((n) => (
            <option key={n} value={n}>
              {t('audioPlayer.minutesOption', { count: n })}
            </option>
          ))}
        </select>
      </label>

      {(['host_voice', 'expert_voice'] as const).map((key, i) => {
        const selected = String(value[key] || '')
        const hasSelected = selected && voices.some((v) => v.id === selected)
        return (
          <label
            key={key}
            className="flex min-w-[152px] flex-col gap-1 text-xs font-medium text-[var(--foreground)]"
          >
            <span>{t(i ? 'Expert voice' : 'Host voice')}</span>
            <select
              data-testid={`note-audio-${key}-select`}
              value={selected}
              onChange={(e) => onChange({ ...value, [key]: e.target.value || undefined })}
              className="min-h-[34px] rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-xs text-[var(--foreground)]"
            >
              <option value="">{t('audioPlayer.voiceAuto')}</option>
              {selected && !hasSelected && <option value={selected}>{selected}</option>}
              {voices.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.label}
                </option>
              ))}
            </select>
          </label>
        )
      })}
    </fieldset>
  )
}
