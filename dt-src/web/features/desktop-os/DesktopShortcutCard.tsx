'use client'

import { useState, type KeyboardEvent as ReactKeyboardEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { AlertTriangle, Camera, Keyboard, RotateCcw } from 'lucide-react'
import { keyboardEventToAccelerator, useDesktopOsBridge } from './bridge'

const DEFAULT_ACCELERATOR = 'CommandOrControl+Alt+S'

/**
 * Reusable desktop OS global capture shortcut rebinding & conflict banner card.
 * Renders cleanly only in desktop mode (`window.lucernDesktop`) and hides itself in web mode.
 */
export function DesktopShortcutCard() {
  const { t } = useTranslation()
  const {
    captureAvailable,
    shortcutStatus,
    shortcutConflict,
    updateCaptureShortcut,
    triggerCapture,
  } = useDesktopOsBridge()
  const [recording, setRecording] = useState(false)
  const [saving, setSaving] = useState(false)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)

  if (!captureAvailable) return null

  const applyShortcut = async (accelerator: string) => {
    setSaving(true)
    setErrorMessage(null)
    try {
      const result = await updateCaptureShortcut(accelerator)
      if (result && !result.ok) {
        setErrorMessage(
          result.error === 'shortcut_conflict'
            ? t('desktopOs.shortcutConflictNotice', {
                shortcut: result.conflictDetail?.displayLabel || accelerator,
              })
            : t('desktopOs.shortcutInvalid'),
        )
      }
    } finally {
      setSaving(false)
      setRecording(false)
    }
  }

  const handleKeyDown = (event: ReactKeyboardEvent<HTMLButtonElement>) => {
    if (!recording) return
    event.preventDefault()
    event.stopPropagation()
    if (event.key === 'Escape') {
      setRecording(false)
      return
    }
    const acc = keyboardEventToAccelerator(event.nativeEvent)
    if (acc) {
      void applyShortcut(acc)
    }
  }

  return (
    <section
      aria-label={t('desktopOs.captureTitle')}
      className="rounded-xl border border-[var(--border)] bg-[var(--card)] p-4 text-sm"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex items-center gap-2 font-semibold text-[var(--foreground)]">
            <Keyboard size={16} strokeWidth={1.7} aria-hidden="true" />
            <span>{t('desktopOs.captureTitle')}</span>
          </div>
          <p className="text-xs text-[var(--muted-foreground)]">
            {t('desktopOs.captureDescription')}
          </p>
        </div>
        <button
          type="button"
          onClick={() => void triggerCapture()}
          className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-1.5 text-xs font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
        >
          <Camera size={14} strokeWidth={1.7} aria-hidden="true" />
          <span>{t('desktopOs.captureTriggerNow')}</span>
        </button>
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <button
          type="button"
          disabled={saving}
          onClick={() => {
            setErrorMessage(null)
            setRecording((prev) => !prev)
          }}
          onKeyDown={handleKeyDown}
          aria-pressed={recording}
          className={`inline-flex min-h-[34px] items-center gap-2 rounded-lg border px-3 py-1.5 font-mono text-xs font-medium ${
            recording
              ? 'border-[var(--primary)] bg-[var(--accent)] text-[var(--foreground)]'
              : 'border-[var(--border)] bg-[var(--background)] text-[var(--foreground)]'
          }`}
        >
          <span>
            {recording
              ? t('desktopOs.shortcutPressKeys')
              : shortcutStatus?.displayLabel || t('desktopOs.shortcutUnbound')}
          </span>
        </button>

        <button
          type="button"
          disabled={saving}
          onClick={() => void applyShortcut(DEFAULT_ACCELERATOR)}
          className="inline-flex min-h-[34px] items-center gap-1 rounded-lg border border-[var(--border)] px-2.5 py-1.5 text-xs text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
        >
          <RotateCcw size={13} strokeWidth={1.7} aria-hidden="true" />
          <span>{t('desktopOs.shortcutResetDefault')}</span>
        </button>

        {shortcutStatus?.enabled && (
          <button
            type="button"
            disabled={saving}
            onClick={() => void applyShortcut('')}
            className="inline-flex min-h-[34px] items-center rounded-lg border border-[var(--border)] px-2.5 py-1.5 text-xs text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
          >
            {t('desktopOs.shortcutDisable')}
          </button>
        )}
      </div>

      {(shortcutConflict || errorMessage) && (
        <div
          role="alert"
          className="mt-3 space-y-2 rounded-lg border border-[var(--primary)] bg-[var(--accent)] p-2.5 text-xs text-[var(--foreground)]"
        >
          <div className="flex items-start gap-2">
            <AlertTriangle size={15} strokeWidth={1.8} className="mt-0.5 shrink-0 text-[var(--primary)]" aria-hidden="true" />
            <span>
              {errorMessage ||
                t('desktopOs.shortcutConflictNotice', {
                  shortcut: shortcutConflict?.displayLabel || shortcutConflict?.accelerator || '',
                })}
            </span>
          </div>
          {shortcutConflict?.suggestions && shortcutConflict.suggestions.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-[var(--muted-foreground)]">
                {t('desktopOs.shortcutSuggestedAlternatives')}
              </span>
              {shortcutConflict.suggestions.map((item) => (
                <button
                  key={item.accelerator}
                  type="button"
                  disabled={saving}
                  onClick={() => void applyShortcut(item.accelerator)}
                  className="rounded border border-[var(--border)] bg-[var(--card)] px-2 py-0.5 font-mono text-[11px] hover:border-[var(--primary)]"
                >
                  {item.label}
                </button>
              ))}
            </div>
          )}
        </div>
      )}
    </section>
  )
}
