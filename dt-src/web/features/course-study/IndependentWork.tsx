'use client'

import { useTranslation } from 'react-i18next'
import type { Practice } from './useAttempt'

export default function IndependentWork({ practice }: { practice: Practice }) {
  const { t } = useTranslation()
  const { work, edit } = practice
  return (
    <section className="study-scroll min-h-0 bg-card" aria-label={t('study.mode.independent')}>
      <div className="practice-column flex min-h-full flex-col">
        <h2 className="study-heading">{t('study.ownAnswer')}</h2>
        <p className="study-margin mt-2">{t('study.closedBook')}</p>
        <label className="mt-7 flex flex-1 flex-col gap-2">
          <span className="font-semibold">{t('study.mySteps')}</span>
          <textarea
            data-independent-work=""
            rows={7}
            className="study-field dt-learning-prose study-prose min-h-40 w-full flex-1 resize-y"
            value={work.reasoning ?? ''}
            maxLength={12000}
            spellCheck={false}
            autoComplete="off"
            placeholder={t('study.reasonPlaceholder')}
            onChange={e => edit({ reasoning: e.target.value })}
          />
        </label>
        <label className="mt-5 flex flex-col gap-2">
          <span className="font-semibold">{t('study.myAnswer')}</span>
          <textarea
            data-independent-final=""
            rows={2}
            className="study-field dt-learning-prose study-prose w-full resize-y"
            value={work.final ?? ''}
            maxLength={4000}
            spellCheck={false}
            autoComplete="off"
            placeholder={t('study.answerPlaceholder')}
            onChange={e => edit({ final: e.target.value })}
          />
        </label>
        <p className="study-meta mt-2">{t('study.independentPolicy')}</p>
      </div>
    </section>
  )
}
