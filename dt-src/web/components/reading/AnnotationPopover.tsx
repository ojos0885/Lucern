'use client'

import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { PointerEvent as ReactPointerEvent } from 'react'
import {
  BookmarkPlus,
  ChevronDown,
  Highlighter,
  MessageSquareQuote,
  MoreHorizontal,
  Sparkles,
  StickyNote,
} from 'lucide-react'
import { useTranslation } from 'react-i18next'
import Tooltip from '@/shared/ui/Tooltip'
import {
  collectProtectedSubmitRects,
  computeSafeFloatingPosition,
  toRectLike,
} from '@/shared/ui/floating-collision'
import type { TooltipSide } from '@/shared/ui/tooltip-position'
import { useDevice } from '@/hooks/useDevice'
import { ANNOTATION_COLORS, ANNOTATION_SWATCH, type AnnotationColor } from '@/lib/reading-api'
import { PlayAudioButton } from '@/components/voice/SpeechButton'
import { getOrderedCognitiveLenses } from '@/features/pedagogy/model/lenses'
import type { CognitiveLensId } from '@/features/pedagogy/model/types'
import { QuickFollowUpPanel, QuickFollowUpTrigger } from './QuickFollowUpChips'

export interface AnnotationPopoverProps {
  /** Viewport coordinates of the selection's end. */
  anchor: { x: number; y: number }
  quote: string
  materialKind?: 'general' | 'paper'
  onHighlight: (color: AnnotationColor) => void
  onUnderline?: (color: AnnotationColor) => void
  onNote: (note: string, color: AnnotationColor) => void
  onCitation: (color: AnnotationColor) => void
  onMakeFlashcard?: (color: AnnotationColor) => void
  onSelectLens?: (lensId: CognitiveLensId) => void
  onAsk: () => void
  onQuickFollowUp?: (prompt: string) => void
  onDismiss: () => void
  /**
   * AI actions on the selection, shown as a second row under the marking
   * tools. Without them the popover is the annotation toolbar it always was,
   * with "Ask about this" as its last icon.
   */
  aiActions?: PopoverAiAction[]
}

export interface PopoverAiAction {
  key: string
  /** Short chip text ("Explain"); `title` carries the full name. */
  label: string
  title: string
  onClick: () => void
}

/** Chips that fit on the row before the rest go behind ⋯. */
const INLINE_AI_ACTIONS = 3

/** How far the sheet must be pulled down before the drag counts as "close". */
const DRAG_CLOSE_THRESHOLD = 48

/**
 * Toolbar that appears over a selection.
 *
 * On a desktop it is positioned in fixed coordinates and clamped to the
 * window after mount, so a selection near the top or right edge still shows
 * the whole toolbar instead of being cut off — the failure people actually
 * hit, since the interesting text is often at the top of a page.
 *
 * Below 768px it is a bottom card instead (#916): the anchored popover that
 * a long-press summons competes with the system selection menu for the same
 * few pixels around the finger, so on a phone the panel drops to the bottom
 * of the screen. The collapsed rows fit without scrolling; the expanded
 * states — the note editor, the extra AI actions — get a capped, scrollable
 * body; and a drag handle offers pull-down-to-dismiss next to Escape and
 * tapping the page.
 *
 * Dismissal is on Escape and on pointerdown outside. Deliberately not on blur:
 * clicking a colour swatch blurs the toolbar, and a blur-based dismissal would
 * race the click and eat every second annotation.
 */
export function AnnotationPopover({
  anchor,
  quote,
  materialKind = 'general',
  onHighlight,
  onNote,
  onCitation,
  onMakeFlashcard,
  onSelectLens,
  onAsk,
  onQuickFollowUp,
  onDismiss,
  aiActions,
}: AnnotationPopoverProps) {
  const { t } = useTranslation()
  const { isMobile } = useDevice()
  const ref = useRef<HTMLDivElement | null>(null)
  const [color, setColor] = useState<AnnotationColor>('yellow')
  const [noteOpen, setNoteOpen] = useState(false)
  const [note, setNote] = useState('')
  const [overflowOpen, setOverflowOpen] = useState(false)
  const [lensOpen, setLensOpen] = useState(false)
  const [followUpOpen, setFollowUpOpen] = useState(false)
  const inlineActionCount = onSelectLens ? INLINE_AI_ACTIONS - 1 : INLINE_AI_ACTIONS
  const inlineAi = aiActions?.slice(0, inlineActionCount) ?? []
  const overflowAi = aiActions?.slice(inlineActionCount) ?? []
  const orderedLenses = getOrderedCognitiveLenses(materialKind)
  const [position, setPosition] = useState<{ left: number; top: number; side: TooltipSide }>({
    left: anchor.x,
    top: anchor.y,
    side: 'top',
  })

  // -- pull-down-to-dismiss ------------------------------------------------
  //
  // Only the handle drags; the body stays live so a scroll or a tap inside
  // the card never reads as "close". The threshold is generous: an accidental
  // nudge moves the sheet visually without closing it.
  const dragRef = useRef<{ id: number; startY: number } | null>(null)
  const [dragOffset, setDragOffset] = useState(0)
  const onHandlePointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    dragRef.current = { id: event.pointerId, startY: event.clientY }
    try {
      event.currentTarget.setPointerCapture(event.pointerId)
    } catch {
      // jsdom / rare engines without capture: element handlers still fire.
    }
  }
  const onHandlePointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    const drag = dragRef.current
    if (!drag || drag.id !== event.pointerId) return
    setDragOffset(Math.max(0, event.clientY - drag.startY))
  }
  const onHandlePointerEnd = (event: ReactPointerEvent<HTMLDivElement>) => {
    const drag = dragRef.current
    if (!drag || drag.id !== event.pointerId) return
    dragRef.current = null
    const travelled = Math.max(0, event.clientY - drag.startY)
    setDragOffset(0)
    if (travelled >= DRAG_CLOSE_THRESHOLD) onDismiss()
  }

  useLayoutEffect(() => {
    if (isMobile) return
    const element = ref.current
    if (!element) return
    const updatePosition = () => {
      const box = element.getBoundingClientRect()
      // Use transform-invariant offsetWidth/offsetHeight so the 120ms scale(0.96 -> 1)
      // entrance animation never under-measures the settled toolbar dimensions.
      const panelWidth = element.offsetWidth || box.width || 320
      const panelHeight = element.offsetHeight || box.height || 44
      // Protect the active selected line (approx 22px tall) and any visible Submit CTA.
      const selectedLineRect = toRectLike({
        left: anchor.x - 40,
        top: anchor.y - 2,
        width: 80,
        height: 24,
      })
      const placed = computeSafeFloatingPosition({
        anchor: selectedLineRect,
        panel: {
          width: panelWidth,
          height: panelHeight,
          minHeight: panelHeight,
        },
        preferredSide: 'top',
        align: 'center',
        viewport: { width: window.innerWidth, height: window.innerHeight },
        gap: 10,
        margin: 10,
        avoidRects: collectProtectedSubmitRects(element),
        protectedAnchorRect: selectedLineRect,
      })
      setPosition((prev) =>
        prev.left === placed.left && prev.top === placed.top && prev.side === placed.side
          ? prev
          : {
              left: placed.left,
              top: placed.top,
              side: placed.side,
            },
      )
    }
    updatePosition()
    window.addEventListener('resize', updatePosition)
    return () => window.removeEventListener('resize', updatePosition)
  }, [anchor.x, anchor.y, isMobile, lensOpen, noteOpen, overflowOpen, followUpOpen])

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.stopPropagation()
        window.getSelection()?.removeAllRanges()
        onDismiss()
      }
    }
    const onPointerDown = (event: PointerEvent) => {
      const target = event.target as Node | null
      if (!ref.current?.contains(target)) {
        // Clicking non-interactive blank space should also clear the visual DOM selection
        // so the blue highlight never gets trapped, while clicking toolbar buttons keeps
        // selection-gated actions alive through click dispatch.
        const isInteractiveControl =
          target instanceof Element &&
          Boolean(
            target.closest(
              'button, a, input, textarea, [role="button"], [role="menuitem"], [role="toolbar"], [data-selection-toolbar]',
            ),
          )
        if (!isInteractiveControl) {
          window.getSelection()?.removeAllRanges()
        }
        onDismiss()
      }
    }
    document.addEventListener('keydown', onKey)
    // Capture phase: the reader's own mouseup handler would otherwise clear the
    // selection before this listener ran.
    document.addEventListener('pointerdown', onPointerDown, true)
    return () => {
      document.removeEventListener('keydown', onKey)
      document.removeEventListener('pointerdown', onPointerDown, true)
    }
  }, [onDismiss])

  // The rows are shared by both presentations; only the frame they sit in
  // differs. `expanded` is what makes the body long: the note editor and the
  // overflow action list are the states whose content can outgrow a thumb's
  // reach, so they are the ones that switch the body to capped-and-scrollable.
  const expanded = noteOpen || overflowOpen || lensOpen || followUpOpen

  const body = (
    <>
      <div className="flex items-center gap-1">
        <div onPointerDown={event => event.preventDefault()}>
          <PlayAudioButton
            key={quote}
            content={quote}
            autoPlayFresh={false}
            selection
            className="inline-flex h-7 w-7 items-center justify-center rounded-lg text-[var(--foreground)] transition hover:bg-[var(--muted)]"
          />
        </div>
        <div className="flex items-center gap-0.5 pr-1">
          {ANNOTATION_COLORS.map(swatch => (
            <Tooltip key={swatch} label={t(swatchLabel(swatch))} side="top">
              <button
                type="button"
                aria-label={t(swatchLabel(swatch))}
                aria-pressed={color === swatch}
                onClick={() => setColor(swatch)}
                className={`h-5 w-5 rounded-full border transition ${
                  color === swatch
                    ? 'border-[var(--foreground)] scale-110'
                    : 'border-black/10 hover:scale-105'
                }`}
                style={{ background: ANNOTATION_SWATCH[swatch] }}
              />
            </Tooltip>
          ))}
        </div>
        <span className="h-5 w-px bg-[var(--border)]" aria-hidden />
        <IconButton icon={Highlighter} label={t('Highlight')} onClick={() => onHighlight(color)} />
        <IconButton
          icon={StickyNote}
          label={t('Add note')}
          active={noteOpen}
          onClick={() => setNoteOpen(open => !open)}
        />
        <IconButton
          icon={BookmarkPlus}
          label={t('Save citation')}
          onClick={() => onCitation(color)}
        />
        {onMakeFlashcard &&
          quote.trim().length >= 4 && (
            <Tooltip label={t('Make flashcard (spaced review)')} side="top">
              <button
                type="button"
                data-testid="popover-make-flashcard-btn"
                aria-label={t('Make flashcard (spaced review)')}
                onClick={() => onMakeFlashcard(color)}
                className="inline-flex h-7 shrink-0 items-center gap-1 whitespace-nowrap rounded-lg border border-primary/30 bg-primary/10 px-2 text-[11.5px] font-medium text-[var(--primary)] transition hover:bg-primary/15"
              >
                <Sparkles size={13} aria-hidden="true" />
                <span>{t('Flashcard')}</span>
              </button>
            </Tooltip>
          )}
        {aiActions ? null : (
          <IconButton icon={MessageSquareQuote} label={t('Ask about this')} onClick={onAsk} />
        )}
      </div>

      {(aiActions || onSelectLens || onQuickFollowUp) && (
        <div className="mt-1.5 flex flex-wrap items-center gap-1 border-t border-[var(--border)] pt-1.5">
          {onQuickFollowUp && (
            <QuickFollowUpTrigger
              expanded={followUpOpen}
              testId="popover-quick-followup-trigger"
              onToggle={() => {
                setNoteOpen(false)
                setLensOpen(false)
                setOverflowOpen(false)
                setFollowUpOpen(open => !open)
              }}
            />
          )}
          <button
            type="button"
            aria-label={t('Ask about this')}
            onClick={onAsk}
            className="inline-flex h-7 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg bg-[var(--primary)] px-2.5 text-[12px] font-medium text-[var(--primary-foreground)] transition hover:opacity-90"
          >
            <MessageSquareQuote size={13} className="shrink-0" />
            <span>{t('Ask')}</span>
          </button>
          {inlineAi[0] && (
            <AiChip key={inlineAi[0].key} action={inlineAi[0]} />
          )}
          {onSelectLens && (
            <button
              type="button"
              data-testid="popover-lens-trigger"
              aria-haspopup="menu"
              aria-expanded={lensOpen}
              onClick={() => {
                setOverflowOpen(false)
                setLensOpen(open => !open)
              }}
              className={`inline-flex h-7 shrink-0 items-center gap-1 whitespace-nowrap rounded-lg px-2 text-xs font-medium transition-colors ${
                lensOpen
                  ? 'bg-[var(--muted)] text-[var(--foreground)]'
                  : 'text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)]'
              }`}
            >
              <span>{t('pedagogy.lens.menuLabel')}</span>
              <ChevronDown size={12} aria-hidden="true" />
            </button>
          )}
          {inlineAi.slice(1).map(action => (
            <AiChip key={action.key} action={action} />
          ))}
          {overflowAi.length > 0 && (
            <IconButton
              icon={MoreHorizontal}
              label={t('More actions')}
              active={overflowOpen}
              tooltipSide="top"
              onClick={() => {
                setLensOpen(false)
                setOverflowOpen(open => !open)
              }}
            />
          )}
        </div>
      )}

      {followUpOpen && onQuickFollowUp && (
        <QuickFollowUpPanel
          testIdPrefix="popover-followup"
          onSubmitPrompt={(prompt) => {
            setFollowUpOpen(false)
            onQuickFollowUp(prompt)
          }}
        />
      )}

      {lensOpen && onSelectLens && (
        <div
          role="menu"
          data-testid="popover-lens-menu"
          aria-label={t('pedagogy.lens.menuLabel')}
          className="mt-1 flex flex-col gap-0.5 border-t border-[var(--border)] pt-1"
        >
          {orderedLenses.map(lens => (
            <button
              key={lens.id}
              type="button"
              role="menuitem"
              data-testid={`popover-lens-item-${lens.id}`}
              onClick={() => {
                setLensOpen(false)
                onSelectLens(lens.id)
              }}
              className="flex flex-col rounded-lg px-2.5 py-1.5 text-left transition-colors hover:bg-[var(--muted)]"
            >
              <span className="text-[13px] font-medium text-[var(--foreground)]">
                {t(lens.labelKey)}
              </span>
              <span className="text-xs text-[var(--muted-foreground)]">
                {t(lens.descriptionKey)}
              </span>
            </button>
          ))}
        </div>
      )}

      {overflowOpen && overflowAi.length > 0 && (
        <div className="mt-1 grid gap-0.5 border-t border-[var(--border)] pt-1">
          {overflowAi.map(action => (
            <button
              key={action.key}
              type="button"
              onClick={action.onClick}
              className="rounded-lg px-2 py-1.5 text-left text-[12px] text-[var(--foreground)] transition hover:bg-[var(--muted)]"
            >
              {action.title}
            </button>
          ))}
        </div>
      )}

      {noteOpen && (
        <div className="mt-1.5 border-t border-[var(--border)] pt-1.5">
          <p className="mb-1 line-clamp-2 px-1 text-[11px] italic text-[var(--muted-foreground)]">
            “{quote}”
          </p>
          <textarea
            aria-label={t('Your note…')}
            autoFocus
            value={note}
            onChange={event => setNote(event.target.value)}
            onKeyDown={event => {
              if (event.nativeEvent.isComposing || event.keyCode === 229) return
              if (event.key === 'Enter' && (event.metaKey || event.ctrlKey)) {
                event.preventDefault()
                onNote(note, color)
              }
            }}
            rows={3}
            placeholder={t('Your note…')}
            className="w-full resize-none rounded-lg border border-[var(--border)] bg-[var(--background)] px-2 py-1.5 text-[12px] leading-relaxed text-[var(--foreground)] outline-none transition focus:border-[var(--ring)] focus:ring-2 focus:ring-[color-mix(in_srgb,var(--ring)_20%,transparent)]"
          />
          <div className="mt-1 flex items-center justify-end gap-1.5">
            <button
              type="button"
              onClick={onDismiss}
              className="rounded-lg px-2 py-1 text-[11px] text-[var(--muted-foreground)] transition hover:bg-[var(--muted)]"
            >
              {t('Cancel')}
            </button>
            <button
              type="button"
              onClick={() => onNote(note, color)}
              className="rounded-lg bg-[var(--primary)] px-2.5 py-1 text-[11px] font-medium text-[var(--primary-foreground)] transition hover:opacity-90"
            >
              {t('Save note')}
            </button>
          </div>
        </div>
      )}
    </>
  )

  if (isMobile) {
    return (
      <div
        ref={ref}
        role="dialog"
        aria-label={t("Annotate selection")}
        style={{ transform: dragOffset ? `translateY(${dragOffset}px)` : undefined }}
        className="dt-reader-sheet fixed inset-x-0 bottom-0 z-popover rounded-t-2xl border-t border-[var(--border)] bg-[var(--popover)] pb-[calc(env(safe-area-inset-bottom)+10px)] shadow-[0_-12px_40px_-16px_rgba(0,0,0,0.45)]"
      >
        <div
          data-testid="sheet-handle"
          aria-hidden
          onPointerDown={onHandlePointerDown}
          onPointerMove={onHandlePointerMove}
          onPointerUp={onHandlePointerEnd}
          onPointerCancel={onHandlePointerEnd}
          className="flex cursor-grab touch-none justify-center pb-0.5 pt-2"
        >
          <span className="h-1.5 w-10 rounded-full bg-muted-foreground/40" />
        </div>
        <div
          data-scroll={expanded ? 'long' : 'short'}
          className={`px-2 ${expanded ? 'max-h-[60dvh] overflow-y-auto overscroll-contain' : ''}`}
        >
          {body}
        </div>
      </div>
    )
  }

  return (
    <div
      ref={ref}
      role="dialog"
      aria-label={t("Annotate selection")}
      data-annotation-popover=""
      data-side={position.side}
      style={{ left: position.left, top: position.top }}
      className="dt-reader-popover fixed z-popover w-max max-w-[min(520px,94vw)] rounded-xl border border-[var(--border)] bg-[var(--popover)] p-1.5 shadow-[0_10px_30px_-12px_rgba(0,0,0,0.35)]"
    >
      {body}
    </div>
  )
}

function IconButton({
  icon: Icon,
  label,
  onClick,
  active,
  tooltipSide = 'top',
}: {
  icon: typeof Highlighter
  label: string
  onClick: () => void
  active?: boolean
  tooltipSide?: 'top' | 'bottom'
}) {
  return (
    <Tooltip label={label} side={tooltipSide}>
      <button
        type="button"
        aria-label={label}
        data-liquid-control="icon"
        onClick={onClick}
        className={`inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-lg transition ${
          active
            ? 'bg-[var(--muted)] text-[var(--foreground)]'
            : 'text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)]'
        }`}
      >
        <Icon size={14} />
      </button>
    </Tooltip>
  )
}

function AiChip({ action }: { action: PopoverAiAction }) {
  return (
    <Tooltip label={action.title} side="top">
      <button
        type="button"
        aria-label={action.title}
        onClick={action.onClick}
        className="inline-flex h-7 shrink-0 items-center whitespace-nowrap rounded-lg px-2 text-[12px] font-medium text-[var(--muted-foreground)] transition hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
      >
        {action.label}
      </button>
    </Tooltip>
  )
}

function swatchLabel(color: AnnotationColor): string {
  switch (color) {
    case 'green':
      return 'Green'
    case 'blue':
      return 'Blue'
    case 'pink':
      return 'Pink'
    case 'purple':
      return 'Purple'
    default:
      return 'Yellow'
  }
}
