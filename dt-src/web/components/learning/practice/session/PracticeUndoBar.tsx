'use client'

import { Undo2 } from 'lucide-react'
import { type PracticeQueueState } from './usePracticeQueueController'

export function PracticeUndoBar({
  examMode,
  handleOverrideToastFluency,
  handleUndoToast,
  lastSavedToast,
  saved,
  t,
  toastBusy,
  toastError,
}: Pick<PracticeQueueState, 'examMode' | 'handleOverrideToastFluency' | 'handleUndoToast' | 'lastSavedToast' | 'saved' | 't' | 'toastBusy' | 'toastError'>) {
  return (
    <>
      {!examMode && lastSavedToast && (
        <div
          role="status"
          data-review-saved="1"
          data-testid="cross-card-undo-bar"
          className="mb-4 flex flex-wrap items-center justify-between gap-2.5 rounded-xl border border-border bg-card/95 px-3.5 py-2 text-xs shadow-xs"
        >
          <div className="flex min-w-0 flex-wrap items-center gap-2">
            <span className="font-medium text-foreground">{t('Review saved.')}</span>
            {typeof lastSavedToast.intervalDays === 'number' && lastSavedToast.intervalDays >= 0.5 && (
              <span className="rounded-full bg-muted px-2 py-0.5 text-[11px] tabular-nums text-muted-foreground">
                {`${Math.max(1, Math.round(lastSavedToast.intervalDays))}d`}
              </span>
            )}
            {lastSavedToast.familiarSkip && (
              <span
                data-testid="familiar-skip-saved-pill"
                className="rounded-full border border-border bg-muted/60 px-2.5 py-0.5 text-[11px] font-medium text-muted-foreground"
              >
                {t('closedLoop.familiarSkipSaved')}
              </span>
            )}
            {lastSavedToast.pendingConfirmation && (
              <span
                data-testid="pending-confirmation-pill"
                className="rounded-full bg-info-surface px-2.5 py-0.5 text-[11px] font-medium text-info-foreground"
              >
                {t('closedLoop.pendingConfirmationSaved')}
              </span>
            )}
            {lastSavedToast.confirmedAfterDelay && (
              <span
                data-testid="confirmed-mastery-pill"
                className="rounded-full bg-success-surface px-2.5 py-0.5 text-[11px] font-medium text-success-foreground"
              >
                {t('closedLoop.confirmedMasterySaved')}
              </span>
            )}
            {lastSavedToast.generativeRecall && (
              <span
                data-testid="generative-recall-pill"
                className="rounded-full bg-success-surface px-2.5 py-0.5 text-[11px] font-medium text-success-foreground"
              >
                {t('closedLoop.generativeRecallSaved')}
              </span>
            )}
            {lastSavedToast.luckyGuessIntercepted && (
              <span
                data-testid="lucky-guess-saved-pill"
                className="rounded-full bg-warning-surface px-2.5 py-0.5 text-[11px] font-medium text-warning-foreground"
              >
                {t('closedLoop.cbmLuckyGuessSaved')}
              </span>
            )}
            {lastSavedToast.fluencyModulated && !lastSavedToast.fluencyOverridden && (
              <span
                data-testid="fluency-modulated-banner"
                className="inline-flex flex-wrap items-center gap-1.5 rounded-full border border-warning/35 bg-warning-surface px-2.5 py-0.5 text-[11px] font-medium text-warning-foreground"
              >
                <span>{t('closedLoop.fluencyModulatedNotice')}</span>
                <button
                  type="button"
                  data-testid="fluency-override-normal-btn"
                  disabled={toastBusy}
                  onClick={() => void handleOverrideToastFluency()}
                  className="rounded-full bg-background px-2 py-0.5 text-[11px] font-semibold text-foreground underline-offset-2 hover:underline disabled:opacity-50"
                >
                  {t('closedLoop.fluencyOverrideNormalBtn')}
                </button>
              </span>
            )}
            {lastSavedToast.fluencyOverridden && (
              <span
                data-testid="fluency-overridden-pill"
                className="rounded-full bg-success-surface px-2.5 py-0.5 text-[11px] font-medium text-success-foreground"
              >
                {t('closedLoop.fluencyOverriddenSaved')}
              </span>
            )}
            {lastSavedToast.fireCreditedLabels && lastSavedToast.fireCreditedLabels.length > 0 && (
              <span
                data-testid="fire-credit-pill"
                className="rounded-full bg-success-surface px-2.5 py-0.5 text-[11px] font-medium text-success-foreground"
              >
                {t('closedLoop.fireCreditToast', {
                  count: lastSavedToast.fireCreditedLabels.length,
                  names: lastSavedToast.fireCreditedLabels.slice(0, 2).join(', '),
                })}
              </span>
            )}
            {toastError && <span className="text-destructive">{toastError}</span>}
          </div>
          <button
            type="button"
            data-testid="cross-card-undo-btn"
            disabled={toastBusy}
            onClick={() => void handleUndoToast()}
            className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-border bg-background px-2.5 py-1 text-xs font-medium text-foreground hover:bg-muted disabled:opacity-50"
          >
            <Undo2 size={12.5} aria-hidden="true" />
            <span>{t('Undo this review')}</span>
            <kbd
              aria-hidden="true"
              className="hidden rounded border border-border/80 bg-muted/60 px-1 py-0.5 font-mono text-[10px] text-muted-foreground sm:inline-block"
            >
              {t('shortcuts.undo')}
            </kbd>
          </button>
        </div>
      )}
    </>
  )
}
