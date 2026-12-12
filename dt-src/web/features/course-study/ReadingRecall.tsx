'use client'

import { useEffect, useRef, useState } from 'react'
import { ArrowLeft, ArrowUpRight, Check, RotateCcw } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { isApiError } from '@/shared/api/errors'
import { randomUuid } from '@/lib/random-uuid'
import { InlineMathText } from '@/shared/ui/InlineMathText'
import type { Citation, Note, Schema, Scope } from './api'
import { sourceTitle, studyError } from './core'
import { updateProgress, type RecallPanel } from './progress'
import { References, type ReferenceProps } from './References'

type Recall = Schema['ReadingRecall']
type RecallSubmission = Schema['SaveReadingRecall']
type Props = ReferenceProps & {
  note: Note
  panel: RecallPanel
  scope: Scope
  navigate: (next: RecallPanel | null) => void
  apply: (next: Recall) => void
  refresh: () => Promise<void>
}

// Only shorten a verified citation if the sentence has one exact match.
// A Markdown heading, diagram labels or other paragraphs are not part of
// the prompt. The original offset counts Unicode scalars, not UTF-16 units.
function checkedPassage(source: Citation, cue: Schema['ReadingChoice']) {
  const found = cue.options.flatMap(word => {
    const sentence = cue.before + word + cue.after
    const at = source.quote.indexOf(sentence)
    return at >= 0 ? [{ word, sentence, at }] : []
  })
  if (found.length !== 1) return null
  const { word, sentence, at } = found[0]
  if (at !== source.quote.lastIndexOf(sentence)) return null
  const offset = source.offset + Array.from(source.quote.slice(0, at)).length
  const tail = source.quote.slice(at + sentence.length).split(/[\n\r]/, 1)[0]
  return {
    word,
    target: { ...source, offset, quote: sentence },
    context: tail.length <= 200 ? tail : '',
  }
}

// This surface is for checking the wording of a cited passage. It never
// starts a paper attempt, asks a model or declares mastery.
export default function ReadingRecall({
  note,
  panel,
  scope,
  navigate,
  apply,
  refresh,
  ...refs
}: Props) {
  const { t, i18n } = useTranslation()
  const [flipped, flip] = useState(false)
  const [chosen, choose] = useState('')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const last = useRef<{ content: string; id: string } | null>(null)
  const saving = useRef(false)
  const title = useRef<HTMLHeadingElement>(null)
  const review = note.recall
  const cue = review?.question
  const source = cue && note.citations[cue.citation]
  const file =
    source &&
    refs.materials.find(
      m =>
        m.material_id === source.material_id &&
        m.revision === source.revision &&
        m.status === 'ready'
    )
  const previous = review?.recent ?? []
  const latest = previous[0]
  const answering = panel === 'quiz'
  const card = panel === 'card'
  const passage = panel === 'result' && cue && source && checkedPassage(source, cue)
  useEffect(() => {
    title.current?.focus()
  }, [panel])
  if (
    !review ||
    note.unavailable ||
    note.citations.some(
      c =>
        !refs.materials.some(
          m => m.material_id === c.material_id && m.revision === c.revision && m.status === 'ready'
        )
    ) ||
    (!card && (!cue || !source || !file || (!answering && !latest)))
  )
    return (
      <div className="py-4">
        <p role="alert">{t('study.noteHeld')}</p>
        <button type="button" className="study-action" onClick={() => navigate(null)}>
          {t('study.allNotes')}
        </button>
      </div>
    )
  function move(to: RecallPanel | null) {
    if (saving.current) return
    setError('')
    choose('')
    flip(false)
    navigate(to)
  }
  async function save(value: RecallSubmission) {
    if (!review || saving.current) return
    saving.current = true
    setError('')
    setPending(true)
    // Retrying a reply lost in transit must not count a second answer.
    const content = JSON.stringify([value, review.version])
    if (last.current?.content !== content) last.current = { content, id: randomUuid() }
    try {
      const response = await updateProgress(scope, {
        recall: value,
        base_version: review.version ?? 0,
        request_id: last.current.id,
      })
      if (!response.recall || response.recall.card_id !== review.card_id)
        throw new Error('Missing recall receipt')
      apply(response.recall)
      last.current = null
      if (value.selection) navigate('result')
    } catch (reason) {
      const message = studyError(reason, 'study.recallFailed')
      setError(message)
      if (
        isApiError(reason) &&
        (reason.status === 403 ||
          reason.status === 404 ||
          message === 'study.changed' ||
          message === 'study.independent')
      ) {
        await refresh()
      }
    } finally {
      setPending(false)
      saving.current = false
    }
  }
  const identity = { note_id: note.note_id, card_id: review.card_id }
  return (
    <section className="study-margin pb-5" data-reading-recall={panel} aria-busy={pending}>
      <div className="-ml-2 flex min-h-12 items-center justify-between border-b border-border">
        <button
          type="button"
          className="study-action"
          disabled={pending}
          onClick={() => move(null)}
        >
          <ArrowLeft size={15} aria-hidden />
          {t('study.allNotes')}
        </button>
        {card && cue && (
          <button
            type="button"
            className="study-action text-primary"
            disabled={pending}
            onClick={() => move('quiz')}
          >
            {t('study.tryQuote')}
          </button>
        )}
      </div>
      <h3 ref={title} tabIndex={-1} className="study-subhead mt-5">
        {t(card ? 'study.recallTitle' : answering ? 'study.pickWording' : 'study.compareWording')}
      </h3>
      {card ? (
        <>
          <p className="study-prose dt-learning-prose mb-4 mt-3 break-words">
            <InlineMathText text={note.question} />
          </p>
          {!flipped ? (
            <button
              type="button"
              className="study-action border border-border"
              onClick={() => flip(true)}
            >
              <RotateCcw size={15} aria-hidden />
              {t('study.flip')}
            </button>
          ) : (
            <>
              {note.text && (
                <p className="mb-4 whitespace-pre-wrap break-words">
                  <InlineMathText text={note.text} />
                </p>
              )}
              <References entries={note.citations} {...refs} />
              <fieldset disabled={pending} className="mt-4 min-w-0 border-t border-border pt-2">
                <legend className="study-meta pr-2">{t('study.rateCard')}</legend>
                <div className="flex flex-wrap gap-2">
                  {(['again', 'remembered'] as const).map(rating => (
                    <button
                      key={rating}
                      type="button"
                      className="study-action border border-border aria-pressed:bg-accent"
                      aria-pressed={review.rating === rating}
                      onClick={() => {
                        if (review.rating !== rating) void save({ ...identity, rating })
                      }}
                    >
                      {review.rating === rating && <Check size={15} aria-hidden />}
                      {t(`study.rate.${rating}`)}
                    </button>
                  ))}
                </div>
              </fieldset>
              <p role="status" className="study-meta mt-2">
                {t(review.rating ? 'study.ratingSaved' : 'study.ratingOnly')}
              </p>
            </>
          )}
        </>
      ) : (
        cue &&
        source &&
        file && (
          <>
            <p className="study-meta mt-2">
              {source.title} · {sourceTitle(t, file, source.locator)}
            </p>
            {answering ? (
              <form
                className="mt-4"
                onSubmit={e => {
                  e.preventDefault()
                  if (chosen) void save({ ...identity, selection: chosen })
                }}
              >
                <fieldset className="min-w-0" disabled={pending}>
                  <legend className="study-prose mb-5 break-words">
                    {cue.before}
                    <span
                      aria-label={t('study.missingTerm')}
                      className="font-semibold text-primary"
                    >
                      ____
                    </span>
                    {cue.after}
                  </legend>
                  {cue.options.map(option => (
                    <label
                      key={option}
                      className="flex min-h-12 cursor-pointer items-center gap-3 border-b border-border font-medium"
                    >
                      <input
                        type="radio"
                        name="quote"
                        className="size-4 accent-primary"
                        checked={chosen === option}
                        onChange={() => choose(option)}
                      />
                      {option}
                    </label>
                  ))}
                  <button
                    type="submit"
                    className="study-primary mt-5"
                    disabled={!chosen || pending}
                  >
                    {t(pending ? 'study.saving' : 'study.checkQuote')}
                  </button>
                </fieldset>
              </form>
            ) : (
              latest && (
                <>
                  <p role="status" className="mt-5 font-semibold">
                    {t(latest.matches ? 'study.wordMatch' : 'study.wordMismatch', {
                      word: latest.selection,
                    })}
                  </p>
                  <blockquote className="study-prose dt-learning-prose mt-3 whitespace-pre-wrap break-words border-l-2 border-border pl-3">
                    {passage ? (
                      <>
                        {cue.before}
                        <strong>{passage.word}</strong>
                        {cue.after}
                        {passage.context && <InlineMathText text={passage.context} />}
                      </>
                    ) : (
                      <InlineMathText text={source.quote} />
                    )}
                  </blockquote>
                  <button
                    className="study-action mr-2 mt-1 text-primary"
                    type="button"
                    onClick={() => refs.onJump(passage ? passage.target : source)}
                  >
                    {t('study.returnSource')}
                    <ArrowUpRight aria-hidden size={15} />
                  </button>
                  {review.rating && (
                    <p className="study-meta my-3">
                      {t('study.previousRating', { rating: t(`study.rate.${review.rating}`) })}
                    </p>
                  )}
                  {previous.length > 1 && (
                    <details className="mt-3 border-y border-border">
                      <summary className="flex min-h-11 cursor-pointer items-center">
                        {t('study.recentChoices', { n: previous.length })}
                      </summary>
                      <ol>
                        {previous.map(answer => (
                          <li
                            key={answer.saved_at}
                            className="study-meta flex flex-wrap justify-between gap-2 py-2"
                          >
                            <time>
                              {new Date(answer.saved_at * 1000).toLocaleString(i18n.language)}
                            </time>
                            <span>
                              {answer.selection} ·{' '}
                              {t(answer.matches ? 'study.matchesSource' : 'study.diffSource')}
                            </span>
                          </li>
                        ))}
                      </ol>
                    </details>
                  )}
                  <button
                    className="study-action mt-4 border border-border"
                    type="button"
                    onClick={() => move('quiz')}
                  >
                    {t('study.tryQuoteAgain')}
                  </button>
                </>
              )
            )}
            <p className="study-meta mt-4">{t('study.quotePolicy')}</p>
          </>
        )
      )}
      {error && (
        <div role="alert" className="mt-3">
          <p>{t(error)}</p>
          <button
            className="study-action text-primary"
            type="button"
            onClick={() => void refresh()}
          >
            {t('study.reloadNotes')}
          </button>
        </div>
      )}
    </section>
  )
}
