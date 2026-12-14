'use client'

import { useId, useLayoutEffect, useRef } from 'react'
import { useTranslation } from 'react-i18next'
import { ArrowRight } from 'lucide-react'
import { InlineMathText } from '@/shared/ui/InlineMathText'
import type { Lesson } from './api'

type Props = {
  lessons: readonly Lesson[]
  current?: Lesson | null
  onChoose: (lesson: Lesson) => void
  onMaterials: () => void
}

// Before a document is linked this is a choice of intention, not recorded
// coverage. No progress request or inferred citation on selecting a lesson.
export default function LessonStart({ lessons, current, onChoose, onMaterials }: Props) {
  const { t } = useTranslation()
  const name = useId()
  const selected = lessons.find(item => item.id === current?.id) ?? lessons[0]
  const anchor = useRef<HTMLInputElement>(null)
  useLayoutEffect(() => {
    anchor.current?.scrollIntoView?.({ block: 'nearest' })
  }, [selected?.id])
  if (!selected) return null
  return (
    <div className="study-scroll flex flex-1">
      <section className="m-auto w-full max-w-2xl px-8 py-8" aria-labelledby={name}>
        <p className="study-meta mb-2">{t('study.plannedLessons', { n: lessons.length })}</p>
        <h2 id={name} className="study-heading">
          {t('study.chooseLesson')}
        </h2>
        <p className="study-margin mt-2 text-muted-foreground">{t('study.chooseLessonHint')}</p>
        <fieldset className="mt-6 min-w-0">
          <legend className="sr-only">{t('study.chooseLesson')}</legend>
          <ol className="max-h-[40dvh] overflow-y-auto border-y border-border divide-y divide-border">
            {lessons.map((row, i) => {
              const checked = row.id === selected.id
              return (
                <li key={row.id}>
                  <label className="study-margin flex min-h-12 cursor-pointer items-center gap-4 rounded-sm px-2 py-2 hover:bg-muted">
                    <input
                      ref={checked ? anchor : undefined}
                      name={name}
                      type="radio"
                      className="study-check"
                      checked={checked}
                      onChange={() => onChoose(row)}
                    />
                    <span className="study-meta shrink-0">
                      {t('study.lectureNumber', { n: i + 1 })}
                    </span>
                    <span className={checked ? 'min-w-0 font-semibold' : 'min-w-0'}>
                      <InlineMathText text={row.title} />
                    </span>
                  </label>
                </li>
              )
            })}
          </ol>
        </fieldset>
        <button
          className="study-primary mt-6"
          type="button"
          onClick={() => {
            onChoose(selected)
            onMaterials()
          }}
        >
          {t('study.chooseMaterials')}
          <ArrowRight size={16} aria-hidden />
        </button>
      </section>
    </div>
  )
}
