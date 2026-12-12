'use client'

import { useTranslation } from 'react-i18next'
import { BookOpen, ChevronRight, ListChecks, PenLine } from 'lucide-react'
import { randomUuid } from '@/lib/random-uuid'
import { type Start, type Target, questionLabel } from './attempts'
import type { PickOrigin } from './PaperShelf'
import StudyDialog from './StudyDialog'

const choices = [
  { mode: 'example', Icon: BookOpen },
  { mode: 'guided', Icon: ListChecks },
  { mode: 'independent', Icon: PenLine },
] as const

export default function PracticeLauncher({
  part,
  onStart,
  onClose,
}: {
  part: PickOrigin
  onStart: (target: Target) => void
  onClose: () => void
}) {
  const { t, i18n } = useTranslation()
  const { origin, file } = part
  function begin(mode: Start['mode']) {
    const { material_id, revision, item_id, version } = origin
    onStart({
      start: {
        mode,
        language: i18n.language.startsWith('zh') ? 'zh' : 'en',
        request_id: randomUuid(),
        source: { material_id, revision, item_id, version },
      },
    })
  }
  return (
    <StudyDialog title={origin.method} onClose={onClose}>
      <p className="study-meta mb-4">
        {file.title} · {questionLabel(origin.number, t)} · {t('study.page', { n: origin.page })}
      </p>
      <div className="divide-y divide-border border-y border-border">
        {choices.map(({ mode, Icon }) => (
          <button
            type="button"
            className="flex w-full items-center gap-x-4 px-2 py-4 text-left hover:bg-muted"
            key={mode}
            onClick={() => begin(mode)}
            aria-label={t(`study.mode.${mode}`)}
          >
            <Icon size={19} className="shrink-0 text-primary" aria-hidden />
            <span className="flex-1">
              <span className="block font-semibold">{t(`study.mode.${mode}`)}</span>
              <span className="study-margin mt-1 block text-muted-foreground">
                {t(`study.modeDetail.${mode}`)}
              </span>
            </span>
            <ChevronRight className="shrink-0" size={15} aria-hidden />
          </button>
        ))}
      </div>
    </StudyDialog>
  )
}
