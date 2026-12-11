"use client";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Lightbulb, Loader2 } from "lucide-react";
import Markdown from "@/components/common/MarkdownRenderer";
import { practiceMarkdown } from "@/lib/practice-content";
import { getPracticeHint, getPracticeHintState, revealPracticeSolution, PracticeRequestError } from "@/lib/practice-api";

export function HintPanel({ questionId, workspaceId }: { questionId: number; workspaceId?: string }) {
  const { t } = useTranslation()
  const [level, setLevel] = useState<0 | 1 | 2 | 3>(0)
  const [content, setContent] = useState<Partial<Record<1 | 2 | 3, string>>>({})
  const [loading, setLoading] = useState<0 | 1 | 2 | 3>(0)
  const [error, setError] = useState<{ message: string; level: 1 | 2 | 3; retryable: boolean } | null>(null)
  const [confirming, setConfirming] = useState(false)

  const [restoring, setRestoring] = useState(true)
  const [restoreError, setRestoreError] = useState(false)
  const [restoreVersion, setRestoreVersion] = useState(0)
  const alive = useRef(false)
  const pending = useRef(false)
  useEffect(() => {
    alive.current = true
    let active = true
    setRestoring(true)
    setRestoreError(false)
    void getPracticeHintState(questionId, workspaceId).then(state => {
      if (!active) return
      setContent(state.hints ?? {})
      setLevel(Math.min(3, Math.max(0, state.hint_level_used)) as 0 | 1 | 2 | 3)
    }).catch(() => { if (active) setRestoreError(true) }).finally(() => {
      if (active) setRestoring(false)
    })
    return () => { active = false; alive.current = false }
  }, [questionId, workspaceId, restoreVersion])

  async function load(next: 1 | 2 | 3) {
    if (pending.current || restoring || restoreError) return
    pending.current = true
    setLoading(next)
    setError(null)
    try {
      const result =
        next === 3
          ? await revealPracticeSolution(questionId, workspaceId)
          : await getPracticeHint(questionId, next, workspaceId)
      if (!alive.current) return
      setContent(prev => ({ ...prev, [result.level]: result.content }))
      setLevel(prev => (result.level > prev ? (result.level as 0 | 1 | 2 | 3) : prev))
      setConfirming(false)
    } catch (err) {
      if (!alive.current) return
      const retryable = err instanceof PracticeRequestError ? err.retryable !== false : true
      // A bare `Failed to fetch` is not a sentence a learner can act on; a
      // network failure gets the same "try again" wording as a failed
      // generation, because the recovery is the same.
      const message =
        err instanceof PracticeRequestError ? err.message : t('Could not load the hint. Check your connection and retry.')
      setError({ message, level: next, retryable })
      setConfirming(false)
    } finally {
      pending.current = false
      if (alive.current) setLoading(0)
    }
  }

  const loadRef = useRef(load)
  loadRef.current = load
  useEffect(() => {
    const onHotkey = () => {
      if (level === 0) void loadRef.current(1)
      else if (level === 1) void loadRef.current(2)
    }
    window.addEventListener('dt-practice-hint-hotkey', onHotkey)
    return () => window.removeEventListener('dt-practice-hint-hotkey', onHotkey)
  }, [level])

  if (restoring || restoreError) return (
    <section aria-label={t('Hints')} className="mt-5 rounded-xl border border-border bg-muted/20 p-3">
      {restoring ? <p role="status" className="text-xs text-muted-foreground">{t('Restoring saved hints…')}</p> : (
        <div role="alert" className="text-sm text-destructive">
          <p>{t('Could not restore saved hints. Retry before requesting more help.')}</p>
          <button type="button" className="mt-2 rounded-md border border-border px-3 py-1" onClick={() => setRestoreVersion(value => value + 1)}>{t('Retry')}</button>
        </div>
      )}
    </section>
  )

  const visible = level > 0 ? content[level as 1 | 2 | 3] : undefined
  return (
    <section
      data-hint-panel="true"
      data-hint-level={level}
      aria-label={t('Hints')}
      className="mt-5 rounded-xl border border-border bg-muted/20 p-3"
    >
      <div className="flex flex-wrap items-center gap-2">
        <Lightbulb size={14} className="text-primary" aria-hidden="true" />
        <span className="text-xs font-semibold">{t('Hints')}</span>
        <span className="text-[11px] text-muted-foreground">{t('One level at a time.')}</span>
      </div>

      {level === 0 && !error ? (
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <button
            type="button"
            data-hint-request="1"
            disabled={loading !== 0}
            onClick={() => void load(1)}
            className="rounded-lg border border-border px-3 py-1.5 text-xs font-medium hover:bg-muted disabled:opacity-50"
          >
            {loading === 1 ? t('Generating…') : t('Get a hint')}
          </button>
          <span className="text-[11px] text-muted-foreground">
            {t('The answer stays hidden until you ask for it.')}
          </span>
        </div>
      ) : null}

      {visible ? (
        <div className="dt-reveal-block mt-2">
          <div data-hint-content={level} className="text-sm leading-relaxed">
            <Markdown content={content[level as 1 | 2 | 3] ?? ''} allowHtml={false} />
          </div>
        </div>
      ) : null}

      {level > 0 && level < 3 ? (
        <div className="mt-2 flex flex-wrap items-center gap-2">
          {level === 1 ? (
            <button
              type="button"
              data-hint-request="2"
              disabled={loading !== 0}
              onClick={() => void load(2)}
              className="rounded-lg border border-border px-3 py-1.5 text-xs font-medium hover:bg-muted disabled:opacity-50"
            >
              {loading === 2 ? t('Generating…') : t('One more step')}
            </button>
          ) : null}
          {!confirming ? (
            <button
              type="button"
              data-hint-reveal="true"
              disabled={loading !== 0}
              onClick={() => setConfirming(true)}
              className="rounded-lg border border-border px-3 py-1.5 text-xs font-medium hover:bg-muted disabled:opacity-50"
            >
              {t('Show the full solution')}
            </button>
          ) : (
            <div
              role="alertdialog"
              aria-label={t('Confirm the full solution')}
              className="flex w-full flex-wrap items-center gap-2 rounded-lg border border-destructive/30 bg-destructive/5 p-2"
            >
              <p className="min-w-0 flex-1 text-xs">
                {t('The full solution includes the answer and the complete working.')}
              </p>
              <button
                type="button"
                data-hint-reveal-confirm="true"
                disabled={loading !== 0}
                onClick={() => void load(3)}
                className="rounded-md bg-primary px-2.5 py-1 text-xs font-medium text-primary-foreground disabled:opacity-50"
              >
                {loading === 3 ? t('Generating…') : t('Yes, show it')}
              </button>
              <button
                type="button"
                onClick={() => setConfirming(false)}
                className="rounded-md px-2.5 py-1 text-xs text-muted-foreground hover:underline"
              >
                {t('Cancel')}
              </button>
            </div>
          )}
          {loading !== 0 && level !== loading && loading !== 3 ? (
            <span role="status" className="flex items-center gap-1 text-[11px] text-muted-foreground">
              <Loader2 size={12} className="animate-spin" />
              {t('Generating…')}
            </span>
          ) : null}
        </div>
      ) : null}

      {level === 3 ? (
        <p className="mt-2 text-[11px] text-muted-foreground">
          {t('This attempt is recorded as “answer revealed”.')}
        </p>
      ) : null}

      {error ? (
        <div role="alert" data-hint-error="true" className="mt-2 space-y-1.5 text-sm text-destructive">
          <p>{error.message}</p>
          {error.retryable ? (
            <button
              type="button"
              data-hint-retry="true"
              disabled={loading !== 0}
              onClick={() => void load(error.level)}
              className="rounded-md border border-destructive/40 px-2.5 py-1 text-xs font-medium hover:bg-destructive/10 disabled:opacity-50"
            >
              {t('Retry')}
            </button>
          ) : null}
        </div>
      ) : null}
    </section>
  )
}
