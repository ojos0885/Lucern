'use client'

import { ChevronLeft, ChevronRight, CornerUpLeft, Link2, X } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import Tooltip from '@/shared/ui/Tooltip'
import { InlineMathText } from '@/shared/ui/InlineMathText'
import type { Lesson, Selection } from './api'
import { sourceKey } from './core'

export default function LessonBar({
  lessons,
  lesson,
  here,
  onOpen,
  onReturn,
  onLink,
}: {
  lessons: readonly Lesson[]
  lesson: Lesson
  here: Selection
  onOpen: (lesson: Lesson | null) => void
  onReturn: (source: Selection) => void
  onLink?: (lesson: Lesson) => void
}) {
  const { t } = useTranslation()
  const i = lessons.findIndex(x => x.id === lesson.id)
  const start = lesson.source
  const sameFile = start?.material_id === here.material_id && start.revision === here.revision
  return (
    <nav
      className="study-margin flex min-h-12 flex-wrap items-center gap-x-2 border-b border-border bg-card px-3"
      aria-label={t('study.lessonNav')}
    >
      <div className="flex min-w-36 flex-1 flex-wrap items-baseline gap-x-3 py-2">
        {i >= 0 && (
          <span className="study-meta">
            {t('study.whichLesson', { n: i + 1, total: lessons.length })}
          </span>
        )}
        <strong className="min-w-20 flex-1 truncate font-semibold" title={lesson.title}>
          <InlineMathText text={lesson.title} />
        </strong>
        {!start?.locator && (
          <span className="study-meta basis-full">
            {t(start ? 'study.wholeLesson' : 'study.readGoal')}
          </span>
        )}
      </div>
      {start && (start.locator ? sourceKey(start) !== sourceKey(here) : !sameFile) && (
        <button type="button" className="study-action text-primary" onClick={() => onReturn(start)}>
          <CornerUpLeft size={15} aria-hidden />
          {t(start.locator ? 'study.backLesson' : 'study.returnFile')}
        </button>
      )}
      {!start?.locator && onLink && (
        <button
          className="study-action text-primary"
          type="button"
          onClick={() => onLink({ ...lesson, source: here })}
        >
          <Link2 size={15} aria-hidden />
          {t('study.bindCurrent')}
        </button>
      )}
      <span className="ml-auto flex items-center">
        {([-1, 1] as const).map(offset => {
          const label = t(offset === -1 ? 'study.previousLesson' : 'study.followingLesson')
          const target = lessons[i + offset]
          const Icon = offset === -1 ? ChevronLeft : ChevronRight
          return (
            <Tooltip label={target ? `${label} · ${target.title}` : label} key={offset}>
              <button
                disabled={i < 0 || !target}
                type="button"
                className="study-tool"
                aria-label={label}
                onClick={() => onOpen(target)}
              >
                <Icon aria-hidden size={17} />
              </button>
            </Tooltip>
          )
        })}
        <Tooltip label={t('study.leaveLesson')}>
          <button
            type="button"
            className="study-tool"
            aria-label={t('study.leaveLesson')}
            onClick={() => onOpen(null)}
          >
            <X size={16} aria-hidden />
          </button>
        </Tooltip>
      </span>
    </nav>
  )
}
