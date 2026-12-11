"use client";

import { Suspense, useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { useTranslation } from 'react-i18next';
import {
  ArrowLeft,
  ArrowRight,
  BookOpen,
  Compass,
  KeyRound,
  MessageSquare,
  RotateCcw,
  Search,
  Sparkles,
  X,
} from 'lucide-react';
import {
  FeaturePage,
  PageHeader,
  pageActionClass,
} from '@/components/layout/FeaturePage';
import FeatureGuideArticle from '@/components/help/FeatureGuideArticle';
import { FEATURE_GUIDES, GUIDE_GROUPS } from '@/lib/feature-help-content';
import { safeHelpReturn } from '@/lib/feature-help-routes';
import { resetAllFeatureSpotlights } from '@/lib/feature-spotlights';
import enGuide from '@/locales/en/guide.json';
import zhGuide from '@/locales/zh/guide.json';

function HelpContent() {
  const params = useSearchParams();
  const { t, i18n } = useTranslation();
  const [query, setQuery] = useState('');
  const [spotlightsReset, setSpotlightsReset] = useState(false);
  const scrollRef = useRef<HTMLElement>(null);

  const copy: Record<string, string> = i18n.language.startsWith('zh') ? zhGuide : enGuide;
  const guideText = (key: string) => copy[key] ?? key;

  const requestedTopic = params.get('topic');
  const urlSelected =
    FEATURE_GUIDES.find((item) => item.id === requestedTopic) ?? FEATURE_GUIDES[0];
  const from = safeHelpReturn(params.get('from'));
  const normalizedQuery = query.trim().toLowerCase();
  const queryTerms = useMemo(
    () => normalizedQuery.split(/\s+/).filter(Boolean),
    [normalizedQuery],
  );

  const groupedGuides = useMemo(() => {
    const resolve = (key: string | undefined) =>
      key
        ? (copy[key] ?? key).replace(/\[\[link:\/[^|\]]+\|([^\]]+)\]\]/g, '$1')
        : '';
    return GUIDE_GROUPS.map((group) => {
      const items = FEATURE_GUIDES.filter((item) => {
        if (item.group !== group.id) return false;
        if (!queryTerms.length) return true;
        const searchable = [
          item.id,
          item.title,
          resolve(item.title),
          item.intro,
          resolve(item.intro),
          item.ready,
          resolve(item.ready),
          item.example ?? '',
          resolve(item.example),
          item.saved ?? '',
          resolve(item.saved),
          item.costs ?? '',
          resolve(item.costs),
          item.recovery,
          resolve(item.recovery),
          ...(item.keywords ?? []),
          ...item.steps,
          ...item.steps.map((step) => resolve(step)),
          ...(item.questions ?? []).flatMap((q) => [
            q.question,
            resolve(q.question),
            q.answer,
            resolve(q.answer),
          ]),
        ]
          .join(' ')
          .toLowerCase();
        return queryTerms.every((term) => searchable.includes(term));
      });
      return { group, items };
    }).filter((section) => section.items.length > 0);
  }, [queryTerms, copy]);

  const flatVisible = useMemo(
    () => groupedGuides.flatMap((section) => section.items),
    [groupedGuides],
  );

  const selected = useMemo(() => {
    if (!queryTerms.length) return urlSelected;
    if (flatVisible.some((item) => item.id === urlSelected.id)) return urlSelected;
    return flatVisible[0] ?? urlSelected;
  }, [flatVisible, queryTerms.length, urlSelected]);

  useEffect(() => {
    scrollRef.current?.scrollTo?.({ top: 0, behavior: 'instant' as ScrollBehavior });
  }, [selected.id]);

  const navList = queryTerms.length ? flatVisible : FEATURE_GUIDES;
  const currentIdx = navList.findIndex((item) => item.id === selected.id);
  const prevGuide = currentIdx > 0 ? navList[currentIdx - 1] : null;
  const nextGuide =
    currentIdx >= 0 && currentIdx < navList.length - 1 ? navList[currentIdx + 1] : null;

  const onboardingSteps = [
    {
      topic: 'models',
      icon: KeyRound,
      title: '1. Connect model or try a sample pack',
      desc: 'Paste one cloud API key, connect a running local model, or load a free 3-minute offline sample pack.',
    },
    {
      topic: 'materials',
      icon: BookOpen,
      title: '2. Drop in your PDF textbook',
      desc: 'Import a PDF or EPUB in Immersive Reading, highlight passages, or snip formulas with the Scissors tool.',
    },
    {
      topic: 'practice',
      icon: MessageSquare,
      title: '3. Ask with citations & review on schedule',
      desc: 'Ask AI grounded to the exact textbook page and turn tricky concepts into spaced review drills.',
    },
  ];

  return (
    <FeaturePage scrollRef={scrollRef}>
      <PageHeader
        icon={Compass}
        title={guideText('DeepTutor Usage & Onboarding Guide')}
        description={guideText(
          'Pick the task you are working on, read concise step-by-step instructions, and jump straight back when ready.',
        )}
        action={
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              data-testid="help-replay-spotlights-btn"
              onClick={() => {
                resetAllFeatureSpotlights();
                setSpotlightsReset(true);
              }}
              className={pageActionClass('secondary')}
            >
              <RotateCcw size={14} aria-hidden="true" />
              <span>
                {spotlightsReset
                  ? t('spotlight_replayed_done', { defaultValue: '已重置轻提示' })
                  : t('spotlight_replay_btn', { defaultValue: '重放新手功能提示' })}
              </span>
            </button>
            <Link href={from} prefetch={false} className={pageActionClass('secondary')}>
              <ArrowLeft size={15} aria-hidden="true" />
              {t('Back to learning')}
            </Link>
          </div>
        }
      />

      {selected.id === 'quickstart' && !normalizedQuery ? (
        <section className="mb-6 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-4 shadow-2xs sm:p-5">
          <div className="mb-3.5 flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-primary/10 px-2.5 py-0.5 text-xs font-medium text-[var(--primary)]">
              <Sparkles size={13} aria-hidden="true" />
              <span>{guideText('3-minute onboarding')}</span>
            </span>
            <h2 className="text-sm font-semibold text-[var(--foreground)]">
              {guideText('Recommended first steps')}
            </h2>
          </div>
          <div className="grid gap-3 md:grid-cols-3">
            {onboardingSteps.map((card) => {
              const Icon = card.icon;
              return (
                <Link
                  key={card.topic}
                  href={`/help?topic=${card.topic}&from=${encodeURIComponent(from)}`}
                  prefetch={false}
                  className="group flex flex-col justify-between rounded-xl border border-[var(--border)] bg-secondary/35 p-4 transition-colors hover:border-primary/45 hover:bg-secondary/65 focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
                >
                  <div>
                    <div className="inline-flex h-8 w-8 items-center justify-center rounded-lg bg-primary/10 text-[var(--primary)]">
                      <Icon size={16} aria-hidden="true" />
                    </div>
                    <p className="mt-2.5 text-sm font-semibold leading-5 text-[var(--foreground)] group-hover:text-[var(--primary)]">
                      {guideText(card.title)}
                    </p>
                    <p className="mt-1.5 text-xs leading-5 text-[var(--muted-foreground)]">
                      {guideText(card.desc)}
                    </p>
                  </div>
                </Link>
              );
            })}
          </div>
        </section>
      ) : null}

      <div className="grid min-w-0 items-start gap-6 md:grid-cols-[248px_minmax(0,1fr)] lg:gap-8">
        <aside className="min-w-0 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-3 md:sticky md:top-2 md:max-h-[calc(100dvh-6.5rem)] md:overflow-y-auto">
          <div className="relative mb-3">
            <Search
              size={14}
              aria-hidden="true"
              className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[var(--muted-foreground)]"
            />
            <input
              type="text"
              inputMode="search"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder={guideText('Search modules or 401…')}
              aria-label={guideText('Search features, errors (e.g. 401), or workflows…')}
              className="h-9 w-full rounded-xl border border-[var(--border)] bg-[var(--background)] pl-8 pr-8 text-xs text-[var(--foreground)] placeholder:text-[var(--muted-foreground)] focus:border-[var(--primary)] focus:outline-none"
            />
            {query ? (
              <button
                type="button"
                onClick={() => setQuery('')}
                aria-label={guideText('Clear search')}
                className="absolute right-2 top-1/2 -translate-y-1/2 rounded-md p-1 text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
              >
                <X size={13} aria-hidden="true" />
              </button>
            ) : null}
          </div>

          <nav
            aria-label={t('Help topics')}
            className="flex max-h-64 flex-col gap-3.5 overflow-y-auto md:max-h-none md:overflow-visible"
          >
            {groupedGuides.length ? (
              groupedGuides.map(({ group, items }) => (
                <div key={group.id} className="space-y-1">
                  <p className="px-2 text-[10.5px] font-semibold uppercase tracking-wider text-[var(--muted-foreground)]">
                    {guideText(group.label)}
                  </p>
                  <div className="flex flex-col gap-0.5">
                    {items.map((item) => {
                      const active = item.id === selected.id;
                      return (
                        <Link
                          key={item.id}
                          href={`/help?topic=${item.id}&from=${encodeURIComponent(from)}`}
                          prefetch={false}
                          aria-current={active ? 'page' : undefined}
                          className={`rounded-lg px-2.5 py-1.5 text-[13px] leading-5 transition-colors focus-visible:outline-2 focus-visible:outline-[var(--ring)] ${
                            active
                              ? 'bg-[var(--accent)] font-semibold text-[var(--foreground)]'
                              : 'text-[var(--muted-foreground)] hover:bg-muted/55 hover:text-[var(--foreground)]'
                          }`}
                        >
                          {guideText(item.title)}
                        </Link>
                      );
                    })}
                  </div>
                </div>
              ))
            ) : (
              <div className="rounded-xl border border-dashed border-[var(--border)] p-4 text-center">
                <p className="text-xs leading-5 text-[var(--muted-foreground)]">
                  {guideText('No matching help topics found. Try clearing the search filter.')}
                </p>
                <button
                  type="button"
                  onClick={() => setQuery('')}
                  className="mt-2 inline-flex items-center rounded-md px-2.5 py-1 text-xs font-medium text-[var(--primary)] hover:bg-[var(--muted)]"
                >
                  {guideText('Clear search')}
                </button>
              </div>
            )}
          </nav>
        </aside>

        <div className="min-w-0 space-y-6">
          <div className="rounded-2xl border border-[var(--border)] bg-[var(--card)] p-5 sm:p-7">
            <FeatureGuideArticle
              topic={selected.id}
              showAction
              omitSteps={selected.id === 'quickstart' && !normalizedQuery}
            />
          </div>

          {(prevGuide || nextGuide) && (
            <nav
              aria-label={guideText('Chapter navigation')}
              className="grid gap-3 sm:grid-cols-2"
            >
              {prevGuide ? (
                <Link
                  href={`/help?topic=${prevGuide.id}&from=${encodeURIComponent(from)}`}
                  prefetch={false}
                  className="group flex flex-col justify-between rounded-2xl border border-[var(--border)] bg-[var(--card)] p-4 transition-colors hover:border-primary/45 hover:bg-secondary/35"
                >
                  <span className="inline-flex items-center gap-1 text-[11px] font-medium text-[var(--muted-foreground)]">
                    <ArrowLeft size={12} aria-hidden="true" />
                    {guideText('Previous chapter')}
                  </span>
                  <span className="mt-1.5 truncate text-sm font-semibold text-[var(--foreground)] group-hover:text-[var(--primary)]">
                    {guideText(prevGuide.title)}
                  </span>
                </Link>
              ) : (
                <div className="hidden sm:block" />
              )}
              {nextGuide ? (
                <Link
                  href={`/help?topic=${nextGuide.id}&from=${encodeURIComponent(from)}`}
                  prefetch={false}
                  className="group flex flex-col items-end justify-between rounded-2xl border border-[var(--border)] bg-[var(--card)] p-4 text-right transition-colors hover:border-primary/45 hover:bg-secondary/35"
                >
                  <span className="inline-flex items-center gap-1 text-[11px] font-medium text-[var(--muted-foreground)]">
                    {guideText('Next chapter')}
                    <ArrowRight size={12} aria-hidden="true" />
                  </span>
                  <span className="mt-1.5 max-w-full truncate text-sm font-semibold text-[var(--foreground)] group-hover:text-[var(--primary)]">
                    {guideText(nextGuide.title)}
                  </span>
                </Link>
              ) : null}
            </nav>
          )}
        </div>
      </div>
    </FeaturePage>
  );
}

export default function HelpPage() {
  return (
    <Suspense fallback={<div aria-busy="true" />}>
      <HelpContent />
    </Suspense>
  );
}
