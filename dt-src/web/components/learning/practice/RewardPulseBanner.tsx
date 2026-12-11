'use client'

import { Sparkles } from 'lucide-react'
import type {
  FeedbackExperienceMode,
  MomentumState,
  RewardPulse,
} from '@/lib/feedback-experience'

export function RewardPulseBanner({
  mode,
  pulse,
}: {
  mode: FeedbackExperienceMode
  partnerId?: string
  momentum?: MomentumState
  pulse: RewardPulse | null
}) {
  if (mode === 'pure' || !pulse?.insight) return null

  return (
    <div
      data-testid="reward-pulse-banner"
      aria-live="polite"
      className="mb-4 flex flex-wrap items-center gap-2 rounded-2xl border border-border/80 bg-muted/35 px-4 py-2 text-xs"
    >
      <span
        className="inline-flex max-w-full items-center gap-1.5 rounded-full border border-amber-500/40 bg-amber-500/10 px-2.5 py-1 font-medium text-amber-700 dark:text-amber-300"
      >
        <Sparkles className="size-3.5 shrink-0" aria-hidden="true" />
        <span className="truncate">
          {pulse.insight.label}
          {pulse.insight.evidenceQuote ? ` · “${pulse.insight.evidenceQuote.slice(0, 36)}”` : ''}
        </span>
      </span>
    </div>
  )
}
