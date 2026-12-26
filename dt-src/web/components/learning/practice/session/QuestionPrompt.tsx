'use client'

import Markdown from '@/components/common/MarkdownRenderer'
import { normalizeChemProseAndMath } from '@/lib/katex-config'
import { practiceMarkdown } from '@/lib/practice-content'
import {
  displayPracticeMaterialTitle,
  filterDisplayCategories,
} from '@/lib/practice-source-clean'
import { type PracticeTurnState } from './usePracticeTurn'

export function QuestionPrompt({
  correct,
  draft,
  entry,
  examMode,
  id,
  multi,
  practiceStage,
  question,
  reference,
  t,
}: Pick<PracticeTurnState, 'correct' | 'draft' | 'examMode' | 'id' | 'multi' | 'practiceStage' | 'question' | 'reference' | 't'> & { entry: NonNullable<PracticeTurnState['entry']> }) {
  const cleanMaterialTitle = displayPracticeMaterialTitle(
    entry.material_title,
    reference?.explanation,
    t('Practice'),
  )
  const visibleCategories = filterDisplayCategories(entry.categories)
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        {practiceStage !== 'draft' && !(practiceStage === 'graded' && correct === null) && (
          <span className="rounded-full border border-border bg-muted/40 px-2 py-0.5 text-[11px] font-medium text-foreground">
            {practiceStage === 'appealed'
              ? t('Submitted')
              : practiceStage === 'checking'
                ? t('Checking…')
                : t('Completed')}
          </span>
        )}
        <span>{cleanMaterialTitle}</span>
        {typeof question?.state?.retrievability === 'number' &&
          (question.state.review_count ?? 0) > 0 &&
          question.state.retrievability < 0.98 &&
          !examMode && (
          <span
            data-testid="practice-fsrs-pill"
            className="inline-flex items-center gap-1 rounded-full border border-primary/25 bg-primary/8 px-2 py-0.5 text-[11px] font-medium text-primary tabular-nums"
          >
            <span>
              {t('closedLoop.fsrsPillRetention', {
                pct: Math.round(question.state.retrievability * 100),
              })}
            </span>
            {question.state.schedule_reason && (
              <>
                <span aria-hidden="true">·</span>
                <span>
                  {question.state.schedule_reason === 'interleaved_mix'
                    ? t('closedLoop.fsrsReasonInterleaved')
                    : question.state.schedule_reason === 'fresh_mistake'
                      ? t('closedLoop.fsrsReasonFresh')
                      : question.state.schedule_reason === 'deep_backlog'
                        ? t('closedLoop.fsrsReasonBacklog')
                        : t('closedLoop.fsrsReasonRescue')}
                </span>
              </>
            )}
          </span>
        )}
        {visibleCategories.map(tag => (
          <span key={tag.id} className="rounded-full bg-muted px-2 py-1">
            {tag.name}
          </span>
        ))}
      </div>
      {question?.state?.ready_for_strict_recheck && question.state.rephrased_question && !examMode && (
        <div
          data-testid="delayed-strict-recheck-banner"
          className="mb-3 rounded-xl border border-info/35 bg-info-surface px-3.5 py-2.5 text-xs"
        >
          <p className="font-semibold text-info-foreground">
            {t('closedLoop.strictRecheckBannerTitle')}
          </p>
          <div className="mt-1 text-foreground">
            <Markdown
              learningTextSize={15}
              content={normalizeChemProseAndMath(practiceMarkdown(question.state.rephrased_question))}
              allowHtml={false}
              variant="compact"
            />
          </div>
        </div>
      )}
      <div className="text-base leading-relaxed">
        <Markdown
          learningTextSize={16}
          content={normalizeChemProseAndMath(practiceMarkdown(entry.question))}
          allowHtml={false}
          className="[overflow-wrap:anywhere] [&_pre]:max-w-full [&_pre]:overflow-x-auto"
        />
      </div>
      {multi && (
        <p className="mt-3 text-xs text-muted-foreground">{t('Select all correct answers')}</p>
      )}
    </>
  )
}
