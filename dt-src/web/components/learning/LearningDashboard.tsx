'use client'

import dynamic from 'next/dynamic'
import { pageGridClass } from '@/components/layout/FeaturePage'
import Link from 'next/link'
import { useState } from 'react'
import { ArrowUpRight, FlaskConical, Route } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { LearningCockpitHero } from './LearningCockpitHero'
import { useAuthStatus } from '@/hooks/useAuthStatus'
import { useLearningIndex } from '@/hooks/useLearningIndex'
import { useLLMOptions } from '@/hooks/useLLMOptions'
import { useModules } from '@/hooks/useModules'
import { LearningCreateMenu } from './LearningCreateMenu'
import { scopedUrl } from '@/lib/workspace-scope'
import {
  masterySessionRoute,
  masteryOpeningMessage,
  MASTERY_OPENING_SCOPE,
} from '@/lib/mastery-mode'
import { setPendingPrompt } from '@/lib/pending-prompt'
import {
  learningTodos,
  learningLibrary,
  learningHistory,
  type LearningKind,
} from '@/lib/learning-dashboard'
import {
  LearningShell,
  LearningEmptyState,
  LearningErrorState,
  LearningSkeleton,
} from './LearningShell'
import { LearningCard } from './LearningCard'
import { LearningWays } from './LearningWays'
import { LEARNING_SURFACES, learningSurface } from './surfaces'

const StemAtlasCatalogPanel = dynamic(
  () =>
    import('@/features/pedagogy/components/StemAtlasCatalogPanel').then(
      mod => mod.StemAtlasCatalogPanel
    ),
  {
    ssr: false,
    loading: () => (
      <div
        aria-hidden="true"
        className="mb-5 h-[260px] rounded-2xl border border-border/80 bg-card/50"
      />
    ),
  }
)

export function LearningDashboard() {
  const { t } = useTranslation()
  const { learningPolicy } = useAuthStatus()
  const { sources, failed, loading, retry } = useLearningIndex()
  const { options: llmOptions, loading: llmLoading, error: llmError } = useLLMOptions()
  const modules = useModules()
  const needsModelSetup = !llmLoading && !llmError && llmOptions.length === 0
  const dashboardBooting = loading || llmLoading || (modules.modules === null && !modules.error)
  const canMasteryStem =
    (!learningPolicy || learningPolicy.allowedSurfaces.includes('chat')) &&
    (modules.error || modules.available('/learning/mastery'))
  const [kind, setKind] = useState<LearningKind | 'all'>('all')
  const [query, setQuery] = useState('')
  const [limit, setLimit] = useState(24)
  const [view, setView] = useState<'library' | 'history'>('library')
  const [heroOwnsPrimaryCta, setHeroOwnsPrimaryCta] = useState(false)

  const selectedSurface = LEARNING_SURFACES.find(surface => surface.kind === kind)
  const todos = learningTodos(sources)
  const all = view === 'library' ? learningLibrary(sources) : learningHistory(sources)
  const recent = all.filter(item => (kind === 'all' || item.kind === kind || (kind === 'reading' && item.kind === 'watching')) && item.title.toLocaleLowerCase().includes(query.toLocaleLowerCase()))
  return (
    <LearningShell
      back={false}
      title={t('navigation.learning')}
      subtitle={t('navigation.learningDescription')}
      action={<LearningCreateMenu variant={heroOwnsPrimaryCta ? 'secondary' : 'primary'} />}
    >
      {dashboardBooting ? (
        <LearningSkeleton count={4} />
      ) : (
        <>
      {needsModelSetup && (
        <div
          data-testid="learning-model-setup-banner"
          className="mb-4 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border/80 bg-secondary/55 px-4 py-2 text-xs"
        >
          <span className="text-muted-foreground">
            {t('One step left to connect your AI model, or try an offline sample pack below.')}
          </span>
          <Link
            href="/chat"
            className="inline-flex h-7 shrink-0 items-center rounded-lg border border-primary/35 bg-[var(--card)] px-3 text-xs font-medium text-[var(--primary)] transition-colors hover:bg-primary/8"
          >
            {t('Complete 1-min setup')}
          </Link>
        </div>
      )}
      <LearningCockpitHero
        sources={sources}
        onPrimaryCtaInHeroChange={setHeroOwnsPrimaryCta}
      />
      {canMasteryStem && (
        <StemAtlasCatalogPanel
          existingTopics={sources.mastery}
          className="mb-5"
        />
      )}
      {modules.available('/learning/lab') && (
        <Link
          href={scopedUrl('/learning/lab')}
          prefetch={false}
          data-testid="learning-hub-lab-link"
          className="group mb-5 flex items-center justify-between gap-3 rounded-xl border border-border/80 bg-card/90 px-4 py-3 transition-colors hover:border-primary/35 hover:bg-card focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
        >
          <div className="flex min-w-0 items-center gap-3">
            <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
              <FlaskConical size={18} strokeWidth={1.75} aria-hidden="true" />
            </span>
            <div className="min-w-0">
              <p className="truncate text-[13.5px] font-semibold text-foreground">
                {t('studio.learningLab')}
              </p>
              <p className="truncate text-xs text-muted-foreground">
                {t('studio.learningLabSubtitle')}
              </p>
            </div>
          </div>
          <span className="inline-flex shrink-0 items-center gap-1 text-xs font-medium text-primary">
            <span>{t('Open')}</span>
            <ArrowUpRight
              size={14}
              aria-hidden="true"
              className="transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5 motion-reduce:transform-none"
            />
          </span>
        </Link>
      )}
      <div className="mb-5 space-y-2">
        <div className="flex flex-wrap items-center gap-2.5 rounded-2xl border border-border/80 bg-card/90 px-3 py-2">
          <div
            className="inline-flex rounded-xl bg-secondary/75 p-0.5"
            role="group"
            aria-label={t('Learning view')}
          >
            {(['library', 'history'] as const).map(value => (
              <button
                key={value}
                type="button"
                aria-pressed={view === value}
                onClick={() => {
                  setView(value)
                  setKind('all')
                  setQuery('')
                  setLimit(24)
                }}
                className={`min-h-9 rounded-lg px-3 py-1.5 text-xs font-medium transition-colors focus-visible:outline-2 focus-visible:outline-ring ${
                  view === value
                    ? 'bg-card text-foreground shadow-sm'
                    : 'text-muted-foreground hover:text-foreground'
                }`}
              >
                {t(value === 'library' ? 'Textbooks and materials' : 'Learning history')}
              </button>
            ))}
          </div>
          <span aria-hidden="true" className="hidden h-5 w-px bg-border sm:inline-block" />
          <div className="flex flex-wrap items-center gap-1" role="group" aria-label={t('navigation.learningFilter')}>
            {[
              { kind: 'all', title: 'navigation.allLearning' },
              ...LEARNING_SURFACES.filter(
                surface => view === 'history' || surface.kind === 'reading'
              ),
            ].map(surface => (
              <button
                key={surface.kind}
                type="button"
                aria-pressed={kind === surface.kind}
                onClick={() => {
                  setKind(surface.kind as LearningKind | 'all')
                  setLimit(24)
                }}
                className={`min-h-8 rounded-full px-3 py-1 text-xs transition-colors ${
                  kind === surface.kind
                    ? 'bg-primary/12 font-medium text-primary'
                    : 'text-muted-foreground hover:bg-muted/70 hover:text-foreground'
                }`}
              >
                {t(surface.title)}
              </button>
            ))}
          </div>
          <input
            aria-label={t('navigation.searchLearning')}
            placeholder={t('navigation.searchLearning')}
            value={query}
            onChange={event => {
              setQuery(event.target.value)
              setLimit(24)
            }}
            className="ml-auto h-9 min-w-[180px] flex-1 rounded-xl border border-border bg-background/80 px-3 text-xs placeholder:text-muted-foreground outline-none focus-visible:outline-none focus:border-ring sm:max-w-[220px] sm:flex-none"
          />
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2 px-1 text-xs text-muted-foreground">
          <p>{t(view === 'library' ? 'Your materials stay here when learning records are cleared.' : 'Saved reading and learning activity. Importing a textbook does not create a learning record.')}</p>
          {selectedSurface && (
            <Link
              href={scopedUrl(selectedSurface.href)}
              prefetch={false}
              className="inline-flex shrink-0 items-center gap-1.5 font-medium text-primary transition-opacity hover:opacity-80"
            >
              {t('Open')} {t(selectedSurface.title)} <span aria-hidden>↗</span>
            </Link>
          )}
        </div>
      </div>
      {failed.length > 0 && (
        <LearningErrorState
          message={t('Some learning activity could not be loaded: {{sources}}.', {
            sources: LEARNING_SURFACES.filter(surface => failed.includes(surface.kind))
              .map(surface => t(surface.title))
              .join(t('source list separator')),
          })}
          onRetry={retry}
        />
      )}
      {loading ? (
        <LearningSkeleton count={4} />
      ) : (
        <>
          {view === 'history' && todos.reviews.length > 0 && (
            <section aria-labelledby="learning-todos" className="mb-9">
              <h2 id="learning-todos" className="mb-3 text-[13.5px] font-semibold">
                {t('What needs your attention')}
              </h2>
              <div className={pageGridClass(2)}>
                {todos.reviews.map(topic => (
                  <LearningCard
                    key={`${topic.content_workspace_id}:${topic.path_id}`}
                    href={scopedUrl(masterySessionRoute(topic.path_id, 'review', topic.content_workspace_id || ''), topic.content_workspace_id || '')}
                    title={topic.name || topic.metadata.goal}
                    icon={<Route size={19} />}
                    subtitle={t('{{count}} reviews due', {
                      count: topic.reviews.filter(review => review.due).length,
                    })}
                    onClick={() =>
                      setPendingPrompt(
                        masteryOpeningMessage('review', t, {
                          dueTitles: topic.reviews
                            .filter(review => review.due)
                            .slice(0, 5)
                            .map(review => review.knowledge_point_name),
                        }),
                        MASTERY_OPENING_SCOPE
                      )
                    }
                  />
                ))}
              </div>
            </section>
          )}
          {recent.length > 0 && (
            <section aria-labelledby="learning-recent">
              <h2 id="learning-recent" className="mb-3 text-[13.5px] font-semibold">
                {t(view === 'library' ? 'Textbooks and materials' : 'Learning history')}
              </h2>
              <div className={pageGridClass(2)}>
                {recent.slice(0, limit).map(item => {
                  const surface = learningSurface(item.kind)
                  return (
                    <LearningCard
                      key={item.key}
                      href={item.href}
                      title={item.title}
                      updatedAt={view === 'history' && item.updatedAt > 0 ? item.updatedAt : undefined}
                      progress={view === 'history' ? item.progress : undefined}
                      subtitle={
                        item.subtitleDetail
                          ? `${t(surface.title)} · ${item.subtitleDetail}`
                          : t(surface.title)
                      }
                      icon={<surface.icon size={19} />}
                    />
                  )
                })}
              </div>
            </section>
          )}
          {recent.length > limit && <button className="mt-5 rounded-lg border border-border px-4 py-2 text-sm" onClick={() => setLimit(value => value + 24)}>{t('Show more')}</button>}
          {view === 'library' && !all.length && failed.length === 0 ? (
            <LearningWays />
          ) : (
            !recent.length &&
            failed.length === 0 && (
              <LearningEmptyState
                title={t(
                  all.length
                    ? 'navigation.noResults'
                    : view === 'history'
                      ? 'No learning history yet'
                      : 'Your next learning journey starts here',
                )}
                description={t(
                  view === 'history'
                    ? 'Open a textbook to begin. Your saved study will appear here.'
                    : 'Choose a book, a topic, a collection or a video to begin.',
                )}
              />
            )
          )}
        </>
      )}
        </>
      )}
    </LearningShell>
  )
}
