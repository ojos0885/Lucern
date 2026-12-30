'use client'

import { SourceImage } from '@/shared/ui/SourceImage'
import { useCallback, useId, useMemo, useRef, useState } from 'react'
import Markdown from '@/components/common/MarkdownRenderer'
import { hasMarkdownMath } from '@/lib/latex'
import { stabilizeStreamingMarkdown } from '@/lib/markdown-display'
import { getClosedValidMathExpressions } from '@/lib/math-input'
import { ImageOcclusionReviewCard } from '../ImageOcclusionReviewCard'
import {
  InlineMathEditor,
  type InlineMathEditorHandle,
} from '@/components/common/math/InlineMathEditor'
import type { MathFormulaEditTarget } from '@/components/common/math/MathSymbolPalette'
import { MathTextareaBar } from '@/components/common/math/MathTextareaAssist'
import { Camera, Mic, MicOff, X } from 'lucide-react'
import { type PracticeTurnState } from './usePracticeTurn'

const MATH_QUICK_SYMBOLS = ['∫', '∑', '∂', '√', '±', '≠', '≤', '≥', '⇒', '∈', '∞', 'π'] as const

export function WrittenAnswer({
  answer,
  answerInputRef,
  attachHandwrittenFile,
  busy,
  changeAnswer,
  error,
  handleAnswerPaste,
  handwrittenFileRef,
  handwrittenImg,
  handwrittenPages,
  imageOcclusion,
  insertSymbol,
  revealed,
  setHandwrittenImg,
  setHandwrittenPages,
  t,
  voiceDictation,
}: Pick<PracticeTurnState, 'answer' | 'answerInputRef' | 'attachHandwrittenFile' | 'busy' | 'changeAnswer' | 'error' | 'handleAnswerPaste' | 'handwrittenFileRef' | 'handwrittenImg' | 'handwrittenPages' | 'imageOcclusion' | 'insertSymbol' | 'revealed' | 'setHandwrittenImg' | 'setHandwrittenPages' | 't' | 'voiceDictation'> & Partial<Pick<PracticeTurnState, 'pocket' | 'setPocketListening' | 'setPocketOpen'>>) {
  const answerInputId = useId()
  const inlineEditorRef = useRef<InlineMathEditorHandle | null>(null)
  const [rawSourceMode, setRawSourceMode] = useState(false)
  const [cursorPos, setCursorPos] = useState(answer.length)
  const [editFormulaRequest, setEditFormulaRequest] = useState<{
    target: MathFormulaEditTarget
    nonce: number
  } | null>(null)
  const [togglePaletteNonce, setTogglePaletteNonce] = useState(0)

  const hasClosedMath = useMemo(
    () => getClosedValidMathExpressions(answer).length > 0,
    [answer],
  )
  const inlineMathActive = !revealed && !busy && !rawSourceMode && hasClosedMath
  const showRenderedSubmitted =
    revealed && answer.trim().length > 0 && (hasClosedMath || hasMarkdownMath(answer))

  const [hadAnswer, setHadAnswer] = useState(Boolean(answer))
  const hasAnswer = Boolean(answer)
  if (hasAnswer !== hadAnswer) {
    setHadAnswer(hasAnswer)
    if (!hasAnswer) {
      setRawSourceMode(false)
    }
  }

  const handleQuickSymbol = useCallback(
    (symbol: string) => {
      if (revealed || busy) return
      if (inlineMathActive && inlineEditorRef.current) {
        const { start, end } = inlineEditorRef.current.getSelection()
        const next = answer.slice(0, start) + symbol + answer.slice(end)
        const nextCaret = start + symbol.length
        setCursorPos(nextCaret)
        changeAnswer(next)
        requestAnimationFrame(() => {
          inlineEditorRef.current?.focusAt(nextCaret)
        })
        return
      }
      insertSymbol(symbol)
    },
    [answer, busy, changeAnswer, inlineMathActive, insertSymbol, revealed],
  )

  const handleToggleRawSourceMode = useCallback(() => {
    setRawSourceMode(prev => {
      const next = !prev
      requestAnimationFrame(() => {
        if (next) {
          const el = answerInputRef.current
          if (el) {
            el.focus()
            const pos = Math.min(cursorPos, answer.length)
            el.setSelectionRange(pos, pos)
          }
        } else {
          inlineEditorRef.current?.focusAt(Math.min(cursorPos, answer.length))
        }
      })
      return next
    })
  }, [answer.length, answerInputRef, cursorPos])

  const handleInlineKeyDownIntercept = useCallback(
    (event: React.KeyboardEvent<HTMLDivElement>) => {
      if (
        ((event.ctrlKey && !event.metaKey && !event.shiftKey) ||
          (event.metaKey && event.shiftKey && !event.ctrlKey)) &&
        !event.altKey &&
        event.key.toLowerCase() === 'm'
      ) {
        event.preventDefault()
        setTogglePaletteNonce(n => n + 1)
        return true
      }
      return false
    },
    [],
  )

  return (
    <>
      <div className="mt-6">
        {imageOcclusion && (
          <ImageOcclusionReviewCard occlusion={imageOcclusion} revealed={revealed} />
        )}
        <label htmlFor={answerInputId} className="block text-sm font-medium">
          {t('Your answer')}
        </label>
        <div
          className={`mt-2 rounded-xl border border-border bg-background transition-colors ${
            revealed || busy ? 'opacity-90' : 'focus-within:border-primary'
          }`}
        >
          {showRenderedSubmitted ? (
            <div
              data-testid="practice-submitted-math-answer"
              className="min-h-[120px] px-3 py-2.5 text-sm leading-relaxed text-foreground"
            >
              <Markdown
                learningTextSize={15}
                content={stabilizeStreamingMarkdown(answer)}
                allowHtml={false}
                variant="compact"
              />
            </div>
          ) : inlineMathActive ? (
            <InlineMathEditor
              ref={inlineEditorRef}
              value={answer}
              autoFocusOffset={cursorPos}
              placeholder={t('Try recalling the answer before revealing it.')}
              minHeight={120}
              ariaLabel={t('Your answer')}
              className="max-h-[280px] min-h-[120px] w-full overflow-y-auto whitespace-pre-wrap break-words bg-transparent p-3 text-sm font-normal leading-relaxed text-foreground outline-none"
              onChange={(nextVal, nextPos) => {
                setCursorPos(nextPos)
                changeAnswer(nextVal)
              }}
              onCursorChange={setCursorPos}
              onKeyDownIntercept={handleInlineKeyDownIntercept}
              onPaste={event =>
                handleAnswerPaste(
                  event as unknown as React.ClipboardEvent<HTMLTextAreaElement>,
                )
              }
              onEditFormula={target => {
                setEditFormulaRequest({ target, nonce: Date.now() })
              }}
            />
          ) : null}
          <textarea
            id={answerInputId}
            ref={answerInputRef}
            value={answer}
            onChange={event => {
              setCursorPos(event.target.selectionStart ?? event.target.value.length)
              changeAnswer(event.target.value)
            }}
            onPaste={handleAnswerPaste}
            disabled={revealed || busy}
            maxLength={20000}
            rows={5}
            tabIndex={inlineMathActive || showRenderedSubmitted ? -1 : undefined}
            aria-hidden={inlineMathActive || showRenderedSubmitted || undefined}
            placeholder={t('Try recalling the answer before revealing it.')}
            className={
              inlineMathActive || showRenderedSubmitted
                ? 'sr-only'
                : 'block w-full resize-y rounded-xl bg-transparent p-3 text-sm font-normal outline-none'
            }
          />
        </div>
        {!revealed && (
          <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <input
                ref={handwrittenFileRef}
                type="file"
                accept="image/*"
                disabled={busy}
                onChange={event => {
                  void attachHandwrittenFile(event.target.files?.[0])
                  event.target.value = ''
                }}
                className="hidden"
              />
              <button
                type="button"
                data-testid="handwritten-upload-btn"
                disabled={busy}
                onClick={() => handwrittenFileRef.current?.click()}
                className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-background px-2.5 py-1 text-xs font-medium text-foreground hover:bg-muted disabled:opacity-45"
              >
                <Camera size={13} className="text-primary" aria-hidden="true" />
                <span>{t('closedLoop.handwrittenBtn')}</span>
              </button>
              <button
                type="button"
                data-testid="subjective-voice-dictate-btn"
                disabled={busy || voiceDictation.state === 'transcribing'}
                onClick={voiceDictation.toggle}
                className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-medium transition-colors duration-150 motion-reduce:transition-none disabled:opacity-45 ${
                  voiceDictation.state === 'recording'
                    ? 'border-[var(--danger-text)] bg-[var(--secondary)] text-[var(--danger-text)]'
                    : 'border-border bg-background text-foreground hover:bg-muted'
                }`}
              >
                {voiceDictation.state === 'recording' ? (
                  <MicOff size={13} aria-hidden="true" />
                ) : (
                  <Mic size={13} className="text-primary" aria-hidden="true" />
                )}
                <span>
                  {voiceDictation.state === 'recording'
                    ? t('Stop dictating', { defaultValue: '停止口述' })
                    : voiceDictation.state === 'transcribing'
                      ? t('Transcribing...', { defaultValue: '转写中…' })
                      : t('Dictate answer', { defaultValue: '口述作答' })}
                </span>
              </button>
              {handwrittenImg && (
                <span
                  data-testid="handwritten-preview-pill"
                  className="inline-flex items-center gap-2 rounded-lg border border-primary/35 bg-primary/10 px-2 py-1 text-xs font-medium text-primary"
                >
                  <SourceImage
                    width={36}
                    height={36}
                    data-testid="handwritten-preview-img"
                    src={handwrittenImg.dataUrl}
                    alt={handwrittenImg.name}
                    className="h-9 w-9 shrink-0 rounded border border-primary/25 bg-background object-cover"
                  />
                  <span className="max-w-[160px] truncate">
                    {t('closedLoop.handwrittenAttached', { name: handwrittenImg.name })}
                  </span>
                  {handwrittenPages.length > 1 && (
                    <span className="inline-flex items-center gap-1 text-[12px]">
                      {handwrittenPages.map((pg, pIdx) => (
                        <button
                          key={`${pg.name}-${pIdx}`}
                          type="button"
                          onClick={() => setHandwrittenImg(pg)}
                          className={`rounded px-1 py-0.5 ${
                            pg.dataUrl === handwrittenImg.dataUrl
                              ? 'bg-primary text-primary-foreground'
                              : 'bg-background/80 text-foreground hover:bg-background'
                          }`}
                        >
                          P{pIdx + 1}
                        </button>
                      ))}
                    </span>
                  )}
                  <button
                    type="button"
                    onClick={() => {
                      setHandwrittenImg(null)
                      setHandwrittenPages([])
                    }}
                    aria-label={t('closedLoop.smartImportClearAttachment')}
                    className="hover:opacity-75"
                  >
                    <X size={12} aria-hidden="true" />
                  </button>
                </span>
              )}
              {voiceDictation.error && (
                <span role="alert" className="w-full text-xs text-[var(--danger-text)]">
                  {voiceDictation.error}
                </span>
              )}
            </div>
            <span className="text-[12.5px] text-muted-foreground">
              {t('closedLoop.handwrittenPasteHint')}
            </span>
          </div>
        )}
        <MathTextareaBar
          textareaRef={answerInputRef}
          value={answer}
          onChange={changeAnswer}
          disabled={revealed || busy}
          inlineEditorRef={inlineEditorRef}
          inlineMathActive={inlineMathActive}
          rawSourceMode={rawSourceMode}
          onToggleRawSourceMode={handleToggleRawSourceMode}
          editFormulaRequest={editFormulaRequest}
          togglePaletteNonce={togglePaletteNonce}
          onCursorPosChange={setCursorPos}
        />
        {!revealed && (
          <div
            role="toolbar"
            aria-label={t('Quick math symbols')}
            className="mt-2 flex flex-wrap items-center gap-1"
          >
            {MATH_QUICK_SYMBOLS.map(symbol => (
              <button
                key={symbol}
                type="button"
                disabled={busy}
                aria-label={t('Insert symbol {{symbol}}', { symbol })}
                onClick={() => handleQuickSymbol(symbol)}
                className="inline-flex h-7 min-w-7 items-center justify-center rounded-md border border-border bg-muted/30 px-1.5 font-mono text-xs text-foreground hover:bg-muted disabled:opacity-40"
              >
                {symbol}
              </button>
            ))}
          </div>
        )}
        {!revealed && answer.trim().length > 0 && hasMarkdownMath(answer) && (
          <div
            data-testid="practice-math-preview"
            aria-live="polite"
            className="mt-2 rounded-xl border border-border/70 bg-muted/20 px-3 py-2 text-sm"
          >
            <p className="mb-1 text-[12px] font-medium text-muted-foreground">
              {t('Formula preview')}
            </p>
            <Markdown
              learningTextSize={15}
              content={stabilizeStreamingMarkdown(answer)}
              isStreaming
              allowHtml={false}
              variant="compact"
            />
          </div>
        )}
      </div>
    </>
  )
}
