'use client'

import { useCallback, useEffect, useState } from 'react'
import { ArrowLeft, Clock, Lock, ShieldCheck } from 'lucide-react'
import Modal from '@/components/common/Modal'
import { useOptionalAppShell } from '@/context/AppShellContext'
import {
  getGuidancePolicy,
  GuidancePolicyApiError,
  updateGuidancePolicy,
  type GuidancePolicyMode,
  type GuidancePolicySettings,
} from '@/features/pedagogy/transport/guidance-policy-api'
import { type PracticeQueueState } from './usePracticeQueueController'
import { ExamElapsedClock } from './PracticeSessionClock'

const DEFAULT_POLICY: GuidancePolicySettings = {
  chat_default_mode: 'direct_walkthrough',
  practice_default_mode: 'guided_flexible',
  strict_lock_enabled: false,
  strict_lock_has_pin: false,
  pin_locked_until: null,
  updated_at: 0,
}

const PIN_RE = /^\d{4}$/

export function PracticeSessionHeader({
  backLabel,
  complete,
  cramOnly,
  examFinished,
  examMode,
  examRecords,
  examStartedAtMs,
  index,
  onClose,
  queue,
  saved,
  saving,
  skipped,
  t,
  toggleExamMode,
  total,
}: Pick<
  PracticeQueueState,
  | 'backLabel'
  | 'complete'
  | 'cramOnly'
  | 'examFinished'
  | 'examMode'
  | 'examRecords'
  | 'examStartedAtMs'
  | 'index'
  | 'mode'
  | 'onClose'
  | 'queue'
  | 'saved'
  | 'saving'
  | 'skipped'
  | 't'
  | 'toggleExamMode'
  | 'total'
>) {
  const appShell = useOptionalAppShell() as {
    setZenPracticeMode?: (enabled: boolean) => void
  } | null
  const setZenPracticeMode = appShell?.setZenPracticeMode

  useEffect(() => {
    const active = !complete && !examFinished
    setZenPracticeMode?.(active)
    return () => {
      setZenPracticeMode?.(false)
    }
  }, [complete, examFinished, setZenPracticeMode])

  const handleExit = useCallback(() => {
    setZenPracticeMode?.(false)
    onClose()
  }, [onClose, setZenPracticeMode])

  const [policy, setPolicy] = useState<GuidancePolicySettings>(DEFAULT_POLICY)
  const [policySaving, setPolicySaving] = useState(false)
  const [pinModalOpen, setPinModalOpen] = useState(false)
  const [pendingMode, setPendingMode] = useState<GuidancePolicyMode | null>(null)
  const [currentPin, setCurrentPin] = useState('')
  const [newPin, setNewPin] = useState('')
  const [pinError, setPinError] = useState('')
  const [cooldownSec, setCooldownSec] = useState(0)

  useEffect(() => {
    let active = true
    void getGuidancePolicy()
      .then((res) => {
        if (!active || !res) return
        setPolicy(res)
        if (res.pin_locked_until && res.pin_locked_until > Date.now() / 1000) {
          setCooldownSec(Math.ceil(res.pin_locked_until - Date.now() / 1000))
        }
      })
      .catch(() => {})
    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    if (cooldownSec <= 0) return
    const timer = window.setInterval(() => {
      setCooldownSec((prev) => (prev > 1 ? prev - 1 : 0))
    }, 1000)
    return () => window.clearInterval(timer)
  }, [cooldownSec])

  const effectiveMode: GuidancePolicyMode = policy.strict_lock_enabled
    ? 'strict_lock'
    : policy.practice_default_mode

  const applyPolicyUpdate = useCallback(
    async (
      nextMode: GuidancePolicyMode,
      opts?: { current_pin?: string; new_pin?: string; clear_pin?: boolean },
    ) => {
      setPolicySaving(true)
      setPinError('')
      try {
        const res = await updateGuidancePolicy({
          practice_default_mode: nextMode,
          strict_lock_enabled: nextMode === 'strict_lock',
          ...(opts?.current_pin ? { current_pin: opts.current_pin } : {}),
          ...(opts?.new_pin ? { new_pin: opts.new_pin } : {}),
          ...(opts?.clear_pin ? { clear_pin: true } : {}),
        })
        setPolicy(res.policy)
        setPinModalOpen(false)
        setPendingMode(null)
        setCurrentPin('')
        setNewPin('')
      } catch (err) {
        if (err instanceof GuidancePolicyApiError) {
          if (err.errorCode === 'GUIDANCE_PIN_LOCKED_COOLDOWN') {
            setCooldownSec(Math.max(1, err.retryAfterSeconds))
            setPinError(
              t('b2b.guidance.pinCooldownError', {
                seconds: Math.max(1, err.retryAfterSeconds),
              }),
            )
          } else if (err.errorCode === 'GUIDANCE_PIN_REQUIRED') {
            setPendingMode(nextMode)
            setPinModalOpen(true)
            setPinError(t('b2b.guidance.pinRequiredHint'))
          } else if (err.errorCode === 'GUIDANCE_PIN_INVALID') {
            setPinError(t('b2b.guidance.pinInvalidError'))
          } else if (err.errorCode === 'GUIDANCE_PIN_INVALID_FORMAT') {
            setPinError(t('b2b.guidance.pinFormatError'))
          } else {
            setPinError(err.messageZh || err.message)
          }
        } else {
          setPinError(err instanceof Error ? err.message : String(err))
        }
      } finally {
        setPolicySaving(false)
      }
    },
    [t],
  )

  const handleSelectMode = (nextMode: GuidancePolicyMode) => {
    if (policySaving || nextMode === effectiveMode) return
    if (policy.strict_lock_enabled && policy.strict_lock_has_pin && nextMode !== 'strict_lock') {
      setPendingMode(nextMode)
      setPinError('')
      setCurrentPin('')
      setNewPin('')
      setPinModalOpen(true)
      return
    }
    void applyPolicyUpdate(nextMode)
  }

  const handleOpenPinManager = () => {
    setPendingMode(null)
    setPinError('')
    setCurrentPin('')
    setNewPin('')
    setPinModalOpen(true)
  }

  const handleSubmitPinModal = (e: React.FormEvent) => {
    e.preventDefault()
    if (policySaving || cooldownSec > 0) return
    if (pendingMode) {
      if (!PIN_RE.test(currentPin.trim())) {
        setPinError(t('b2b.guidance.pinFormatError'))
        return
      }
      void applyPolicyUpdate(pendingMode, { current_pin: currentPin.trim() })
      return
    }
    if (policy.strict_lock_has_pin) {
      if (!PIN_RE.test(currentPin.trim())) {
        setPinError(t('b2b.guidance.pinFormatError'))
        return
      }
      if (newPin.trim() && !PIN_RE.test(newPin.trim())) {
        setPinError(t('b2b.guidance.pinFormatError'))
        return
      }
      void applyPolicyUpdate(effectiveMode, {
        current_pin: currentPin.trim(),
        ...(newPin.trim() ? { new_pin: newPin.trim() } : { clear_pin: true }),
      })
      return
    }
    if (!PIN_RE.test(newPin.trim())) {
      setPinError(t('b2b.guidance.pinFormatError'))
      return
    }
    void applyPolicyUpdate('strict_lock', { new_pin: newPin.trim() })
  }

  const safeTotal = Math.max(1, total || 1)
  const completedCount = Math.min(safeTotal, examMode ? examRecords.length : saved)
  const remaining = examMode
    ? Math.max(0, total - examRecords.length)
    : Math.max(0, total - saved - skipped)
  const dotCount = safeTotal <= 12 ? safeTotal : 10
  const filledDots =
    safeTotal <= 12
      ? completedCount
      : Math.round((completedCount / safeTotal) * dotCount)

  return (
    <>
      <div
        data-testid="practice-session-header"
        className="mb-4 flex min-h-[44px] flex-wrap items-center justify-between gap-3 border-b border-[var(--border)] pb-2"
      >
        <button
          type="button"
          onClick={handleExit}
          disabled={saving}
          className="inline-flex min-h-[36px] items-center gap-2 rounded-[var(--dt-radius-md)] px-2 text-[14px] text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
        >
          <ArrowLeft size={15} aria-hidden="true" />
          <span>{backLabel ?? t('Back to practice')}</span>
        </button>

        <div
          role="progressbar"
          aria-label={t('Practice progress')}
          aria-valuemin={0}
          aria-valuemax={safeTotal}
          aria-valuenow={completedCount}
          data-testid="practice-progress-dots"
          className="flex items-center gap-1.5"
        >
          {Array.from({ length: dotCount }, (_, i) => {
            const isDone = i < filledDots
            const isCurrent = i === filledDots && !complete && !examFinished
            return (
              <span
                key={i}
                aria-hidden="true"
                className={`h-2 rounded-full transition-[width,background-color] duration-150 motion-reduce:transition-none ${
                  isCurrent
                    ? 'w-5 bg-[var(--primary)]'
                    : isDone
                      ? 'w-2 bg-[var(--primary)]'
                      : 'w-2 border border-[var(--border)] bg-[var(--background)]'
                }`}
              />
            )
          })}
          {safeTotal > 12 && (
            <span className="ml-1.5 text-[12px] font-medium tabular-nums text-[var(--muted-foreground)]">
              {completedCount}/{safeTotal}
            </span>
          )}
          <span className="sr-only">{t('{{count}} remaining', { count: remaining })}</span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {!complete && !examFinished && (
            <>
              <div
                role="radiogroup"
                aria-label={t('b2b.guidance.policyLabel')}
                data-testid="practice-guidance-policy-seg"
                className="lk-seg inline-flex items-center rounded-full border border-[var(--border)] bg-[var(--secondary)] p-0.5"
              >
                {(
                  [
                    ['direct_walkthrough', 'b2b.guidance.modeDirect'],
                    ['guided_flexible', 'b2b.guidance.modeGuided'],
                    ['strict_lock', 'b2b.guidance.modeStrict'],
                  ] as const
                ).map(([modeValue, labelKey]) => {
                  const selected = effectiveMode === modeValue
                  return (
                    <button
                      key={modeValue}
                      type="button"
                      role="radio"
                      aria-checked={selected}
                      disabled={policySaving}
                      data-testid={`guidance-mode-${modeValue}`}
                      onClick={() => handleSelectMode(modeValue)}
                      className={`rounded-full px-2.5 py-1 text-[12px] font-medium transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[var(--ring)] ${
                        selected
                          ? 'bg-[var(--card)] text-[var(--foreground)] shadow-2xs'
                          : 'text-[var(--muted-foreground)] hover:text-[var(--foreground)]'
                      }`}
                    >
                      {t(labelKey)}
                    </button>
                  )
                })}
              </div>

              <button
                type="button"
                data-testid="guidance-pin-manage-btn"
                onClick={handleOpenPinManager}
                aria-label={t('b2b.guidance.pinManageBtn')}
                className="inline-flex min-h-[32px] items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-[12px] font-medium text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[var(--ring)]"
              >
                {policy.strict_lock_has_pin ? (
                  <ShieldCheck size={13} className="text-[var(--primary)]" aria-hidden="true" />
                ) : (
                  <Lock size={13} aria-hidden="true" />
                )}
                <span>{t('b2b.guidance.pinBadge')}</span>
              </button>

              <button
                type="button"
                data-testid="exam-mode-toggle"
                aria-pressed={examMode}
                disabled={saving}
                onClick={toggleExamMode}
                className={`inline-flex min-h-[32px] items-center gap-1.5 rounded-full border px-3 py-1 text-[12px] font-medium transition-colors ${
                  examMode
                    ? 'border-[var(--warning)] bg-[var(--warning-surface)] text-[var(--warning-foreground)]'
                    : 'border-[var(--border)] bg-[var(--background)] text-[var(--foreground)] hover:bg-[var(--muted)]'
                }`}
              >
                <Clock size={12.5} aria-hidden="true" />
                <span>
                  {examMode ? (
                    <>
                      {t('closedLoop.examModeExit')} ·{' '}
                      <ExamElapsedClock
                        active={examMode && !examFinished && index < queue.length}
                        startedAtMs={examStartedAtMs}
                      />
                    </>
                  ) : (
                    t('closedLoop.examModeToggle')
                  )}
                </span>
              </button>
            </>
          )}
        </div>
      </div>

      {cramOnly && !complete && (
        <div
          data-testid="cram-only-banner"
          className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--success)] bg-[var(--success-surface)] px-3.5 py-2 text-[12.5px] font-medium text-[var(--success-foreground)]"
        >
          <span>{t('r82.examTriage.cramOnlySessionBanner')}</span>
        </div>
      )}
      {examMode && !examFinished && !complete && (
        <div
          data-testid="exam-mode-banner"
          className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--warning)] bg-[var(--warning-surface)] px-3.5 py-2 text-[12.5px] text-[var(--warning-foreground)]"
        >
          <span className="font-semibold">{t('closedLoop.examModeActiveBadge')}</span>
          <span className="font-mono font-semibold tabular-nums">
            <ExamElapsedClock
              active={examMode && !examFinished && index < queue.length}
              startedAtMs={examStartedAtMs}
            />
          </span>
        </div>
      )}

      <Modal
        isOpen={pinModalOpen}
        onClose={() => {
          setPinModalOpen(false)
          setPendingMode(null)
          setPinError('')
        }}
        title={
          pendingMode
            ? t('b2b.guidance.pinUnlockTitle')
            : policy.strict_lock_has_pin
              ? t('b2b.guidance.pinUpdateTitle')
              : t('b2b.guidance.pinSetTitle')
        }
        titleIcon={<Lock size={16} className="text-[var(--primary)]" aria-hidden="true" />}
        width="sm"
      >
        <form onSubmit={handleSubmitPinModal} className="space-y-4 p-4">
          <p className="text-[13px] leading-relaxed text-[var(--muted-foreground)]">
            {pendingMode
              ? t('b2b.guidance.pinUnlockDesc')
              : t('b2b.guidance.pinSetDesc')}
          </p>

          {(pendingMode || policy.strict_lock_has_pin) && (
            <div className="space-y-1.5">
              <label
                htmlFor="guidance-current-pin"
                className="block text-[12.5px] font-medium text-[var(--foreground)]"
              >
                {t('b2b.guidance.currentPinLabel')}
              </label>
              <input
                id="guidance-current-pin"
                data-testid="guidance-current-pin-input"
                type="password"
                inputMode="numeric"
                maxLength={4}
                pattern="\d{4}"
                autoComplete="off"
                value={currentPin}
                onChange={(e) => setCurrentPin(e.target.value.replace(/\D/g, '').slice(0, 4))}
                placeholder={t('b2b.guidance.pinPlaceholder')}
                className="min-h-[40px] w-full rounded-[var(--dt-radius-md)] border border-[var(--input)] bg-[var(--background)] px-3 text-[14px] tracking-widest tabular-nums text-[var(--foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
              />
            </div>
          )}

          {!pendingMode && (
            <div className="space-y-1.5">
              <label
                htmlFor="guidance-new-pin"
                className="block text-[12.5px] font-medium text-[var(--foreground)]"
              >
                {policy.strict_lock_has_pin
                  ? t('b2b.guidance.newOrClearPinLabel')
                  : t('b2b.guidance.newPinLabel')}
              </label>
              <input
                id="guidance-new-pin"
                data-testid="guidance-new-pin-input"
                type="password"
                inputMode="numeric"
                maxLength={4}
                autoComplete="off"
                value={newPin}
                onChange={(e) => setNewPin(e.target.value.replace(/\D/g, '').slice(0, 4))}
                placeholder={t('b2b.guidance.pinPlaceholder')}
                className="min-h-[40px] w-full rounded-[var(--dt-radius-md)] border border-[var(--input)] bg-[var(--background)] px-3 text-[14px] tracking-widest tabular-nums text-[var(--foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
              />
            </div>
          )}

          {(pinError || cooldownSec > 0) && (
            <div
              role="alert"
              data-testid="guidance-pin-error"
              className="rounded-[var(--dt-radius-md)] border border-[var(--destructive)] bg-[var(--background)] px-3 py-2 text-[12.5px] text-[var(--danger-text)]"
            >
              {cooldownSec > 0
                ? t('b2b.guidance.pinCooldownError', { seconds: cooldownSec })
                : pinError}
            </div>
          )}

          <div className="flex items-center justify-end gap-2 pt-1">
            <button
              type="button"
              onClick={() => {
                setPinModalOpen(false)
                setPendingMode(null)
              }}
              className="min-h-[38px] rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-3.5 text-[13px] font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
            >
              {t('Cancel')}
            </button>
            <button
              type="submit"
              data-testid="guidance-pin-submit-btn"
              disabled={policySaving || cooldownSec > 0}
              className="min-h-[38px] rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-4 text-[13px] font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:opacity-50"
            >
              {pendingMode
                ? t('b2b.guidance.pinUnlockBtn')
                : policy.strict_lock_has_pin && !newPin.trim()
                  ? t('b2b.guidance.pinClearBtn')
                  : t('b2b.guidance.pinSaveBtn')}
            </button>
          </div>
        </form>
      </Modal>
    </>
  )
}
