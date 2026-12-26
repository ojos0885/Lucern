'use client'

import { StepAuditChallengeCard } from '../StepAuditChallenge'
import { TriadLockChallengeCard } from '../TriadLockChallenge'
import { FeynmanDefuseCard } from '../FeynmanDefuseChallenge'
import { HintPanel } from '../HintPanel'
import Link from 'next/link'
import { scopedUrl } from '@/lib/workspace-scope'
import { ChevronDown, ExternalLink } from 'lucide-react'
import { EvidenceBadge } from './PracticeEvidenceBadge'
import {
  displayPracticeMaterialTitle,
  sanitizePracticeSourceLabel,
} from '@/lib/practice-source-clean'
import { type PracticeTurnState } from './usePracticeTurn'

export function PracticeHintsAndSources({
  entry,
  entryMaterialId,
  examMode,
  feedbackMode,
  hasSourceContext,
  id,
  lectureSourceAnchor,
  onChallengeSolved,
  question,
  reference,
  reveal,
  revealed,
  solvedChallenges,
  sourceMaterialHref,
  t,
  workspaceId,
}: Pick<PracticeTurnState, 'entryMaterialId' | 'examMode' | 'feedbackMode' | 'hasSourceContext' | 'id' | 'lectureSourceAnchor' | 'onChallengeSolved' | 'question' | 'reference' | 'reveal' | 'revealed' | 'solvedChallenges' | 'sourceMaterialHref' | 't' | 'workspaceId'> & { entry: NonNullable<PracticeTurnState['entry']> }) {
  const cleanSessionTitle = sanitizePracticeSourceLabel(entry.session_title)
  const cleanSourceTitle = displayPracticeMaterialTitle(
    entry.material_title,
    reference?.explanation,
    cleanSessionTitle,
  )
  return (
    <>
      {!examMode && <aside className="mt-6 space-y-4 lg:sticky lg:top-4 lg:mt-0">
        {hasSourceContext && cleanSourceTitle && (
          <details
            data-practice-source-context="true"
            className="rounded-xl border border-border bg-muted/20 p-3"
          >
            <summary className="cursor-pointer text-xs font-semibold text-foreground">
              {t('Source')} · {cleanSourceTitle}
            </summary>
            <div className="mt-2 space-y-1 text-xs leading-relaxed text-muted-foreground">
              <p className="font-medium text-foreground">{cleanSourceTitle}</p>
              {entry.section_title ? (
                <p>{entry.section_title.replace(/\s*\[bbox:[^\]]+\]/g, '').trim()}</p>
              ) : null}
              {cleanSessionTitle && cleanSessionTitle !== cleanSourceTitle ? (
                <p>{cleanSessionTitle}</p>
              ) : null}
              {entryMaterialId && sourceMaterialHref ? (
                <Link
                  href={sourceMaterialHref}
                  data-testid="practice-source-jump-link"
                  className="mt-1.5 inline-flex items-center gap-1.5 rounded-md border border-border bg-background px-2 py-1 text-[11px] font-medium text-primary hover:bg-muted"
                >
                  <ExternalLink size={11} aria-hidden="true" />
                  <span>{t('Original question page')}</span>
                </Link>
              ) : null}
              {lectureSourceAnchor ? (
                <Link
                  href={scopedUrl(lectureSourceAnchor.href, workspaceId)}
                  data-testid="practice-lecture-jump-link"
                  className="mt-1.5 inline-flex items-center gap-1.5 rounded-md border border-primary/30 bg-primary/10 px-2 py-1 text-[11px] font-medium text-primary hover:bg-primary/15"
                >
                  <ExternalLink size={11} aria-hidden="true" />
                  <span>
                    {t('Jump to lecture {{time}}', { time: lectureSourceAnchor.clock })}
                  </span>
                </Link>
              ) : null}
            </div>
          </details>
        )}
        {/* Once the answer is open, ReviewRatings owns the current verdict and next step. */}
        {!revealed && (
          <>
            <EvidenceBadge key={`evidence-${id}`} questionId={id} workspaceId={workspaceId} />
            <HintPanel key={id} questionId={id} workspaceId={workspaceId} />
          </>
        )}
        {feedbackMode && feedbackMode !== 'pure' && (() => {
          const solvedCount = [
            `step_audit:${id}`,
            `triad_lock:${id}`,
            `feynman:${id}`,
          ].filter(key => solvedChallenges?.includes(key)).length
          return (
            <details
              data-testid="guided-discovery-lab"
              className="dt-reveal-accordion group rounded-xl border border-border/70 bg-muted/15 p-3"
            >
              <summary className="flex cursor-pointer list-none items-center justify-between gap-2 text-[11px] font-medium text-muted-foreground hover:text-foreground">
                <span>{t('closedLoop.optionalDiscoveryLab', { done: solvedCount })}</span>
                <ChevronDown
                  size={13}
                  aria-hidden="true"
                  className="shrink-0 transition-transform group-open:rotate-180"
                />
              </summary>
              <div className="mt-2.5 flex flex-wrap items-start gap-1.5">
                <StepAuditChallengeCard
                  entryId={id}
                  workspaceId={workspaceId}
                  completed={solvedChallenges?.includes(`step_audit:${id}`)}
                  onSolved={onChallengeSolved}
                />
                <TriadLockChallengeCard
                  entryId={id}
                  workspaceId={workspaceId}
                  completed={solvedChallenges?.includes(`triad_lock:${id}`)}
                  onSolved={onChallengeSolved}
                />
                <FeynmanDefuseCard
                  entryId={id}
                  workspaceId={workspaceId}
                  completed={solvedChallenges?.includes(`feynman:${id}`)}
                  onSolved={onChallengeSolved}
                />
              </div>
            </details>
          )
        })()}
      </aside>}
    </>
  )
}
