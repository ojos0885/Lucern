"use client";

import Link from 'next/link';
import { Fragment } from 'react';
import { ArrowRight, ArrowUpRight, ChevronDown } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { pageActionClass } from '@/components/layout/FeaturePage';
import { FEATURE_GUIDES, type FeatureGuide } from '@/lib/feature-help-content';
import enGuide from '@/locales/en/guide.json';
import zhGuide from '@/locales/zh/guide.json';

const HELP_INLINE_TOKEN_RE = /\[\[link:(\/[a-z0-9/_-]+)\|([^\]]+)\]\]|[（(](\/[a-z0-9/_-]+)[)）]/gi;

const FALLBACK_ROUTE_KEYS: Record<string, string> = {
  '/learning/reading/materials': 'Immersive Reading',
  '/settings/llm': 'Models & Providers',
  '/knowledge-bases': 'Knowledge Bases',
  '/learning/practice': 'Practice & Question Bank',
  '/notebooks': 'Notebooks',
  '/space/chat-history': 'Chat History',
  '/settings/network': 'Network & Proxy',
  '/settings/usage': 'Usage & Costs',
  '/settings/appearance': 'Appearance',
  '/settings/data-migration': 'Backup & Export',
  '/memory': 'Memory Workbench',
};

function renderGuideRichText(raw: string, text: (key: string) => string) {
  HELP_INLINE_TOKEN_RE.lastIndex = 0;
  if (!HELP_INLINE_TOKEN_RE.test(raw)) {
    return raw;
  }
  HELP_INLINE_TOKEN_RE.lastIndex = 0;
  const parts: Array<string | { route: string; label: string }> = [];
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  while ((match = HELP_INLINE_TOKEN_RE.exec(raw)) !== null) {
    if (match.index > lastIndex) {
      parts.push(raw.slice(lastIndex, match.index));
    }
    const route = match[1] || match[3];
    const fallbackKey = FALLBACK_ROUTE_KEYS[route];
    const label = match[2] || (fallbackKey ? text(fallbackKey) : route);
    parts.push({ route, label });
    lastIndex = match.index + match[0].length;
  }
  if (lastIndex < raw.length) {
    parts.push(raw.slice(lastIndex));
  }
  return parts.map((part, index) => {
    if (typeof part === 'string') {
      return <Fragment key={`txt-${index}`}>{part}</Fragment>;
    }
    return (
      <Link
        key={`lnk-${part.route}-${index}`}
        href={part.route}
        prefetch={false}
        className="mx-0.5 inline-flex items-center gap-0.5 rounded-md border border-[var(--border)] bg-[var(--secondary)] px-1.5 py-0.5 text-[12.5px] font-medium text-[var(--primary)] no-underline transition-colors hover:border-[var(--primary)] hover:bg-[var(--accent)] focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
      >
        <span>{part.label}</span>
        <ArrowUpRight size={12} aria-hidden="true" className="shrink-0" />
      </Link>
    );
  });
}

export default function FeatureGuideArticle({
  topic,
  showAction = false,
  omitSteps = false,
  variant = 'page',
}: {
  topic: string;
  showAction?: boolean;
  omitSteps?: boolean;
  variant?: 'page' | 'drawer';
}) {
  const { i18n } = useTranslation();
  const isZh = i18n.language.startsWith('zh');
  const copy: Record<string, string> = isZh ? zhGuide : enGuide;
  const text = (key: string) => copy[key] ?? key;

  const guide: FeatureGuide =
    FEATURE_GUIDES.find((item) => item.id === topic) ?? FEATURE_GUIDES[0];
  const isDrawer = variant === 'drawer';

  return (
    <article
      data-feature-guide
      data-guide-variant={variant}
      className="min-w-0 max-w-[65ch] text-sm leading-[1.7] text-[var(--foreground)]"
    >
      <header>
        <h2
          className={`font-serif font-semibold tracking-[-0.02em] text-[var(--foreground)] ${
            isDrawer ? 'text-[22px] leading-[1.3]' : 'text-[22px] leading-[1.3] sm:text-[26px]'
          }`}
        >
          {text(guide.title)}
        </h2>
        <p className="mt-2 text-sm leading-[1.7] text-[var(--muted-foreground)]">
          {renderGuideRichText(text(guide.intro), text)}
        </p>
      </header>

      <section className="mt-5 border-l-2 border-primary/45 py-0.5 pl-3.5">
        <h3 className="text-sm font-semibold leading-5 text-[var(--foreground)]">
          {text('Prepare before starting')}
        </h3>
        <p className="mt-1 text-sm leading-[1.65] text-[var(--muted-foreground)]">
          {renderGuideRichText(text(guide.ready), text)}
        </p>
      </section>

      {!omitSteps ? (
        <section data-testid="feature-guide-steps" className="mt-7">
          <h3 className="text-sm font-semibold leading-5 text-[var(--foreground)]">
            {text('How to do it')}
          </h3>
          <ol className="mt-2.5 list-none divide-y divide-border/50 border-t border-border/50 pl-0">
            {guide.steps.map((step, index) => (
              <li key={step} className="flex items-baseline gap-3 py-3.5 first:pt-3 last:pb-1">
                <span
                  aria-hidden="true"
                  className="w-5 shrink-0 text-sm font-semibold tabular-nums text-[var(--primary)]"
                >
                  {index + 1}.
                </span>
                <span className="min-w-0 flex-1 text-sm leading-[1.7] text-[var(--foreground)]">
                  {renderGuideRichText(text(step), text)}
                </span>
              </li>
            ))}
          </ol>
        </section>
      ) : null}

      {guide.example ? (
        <section className="mt-6 rounded-xl bg-secondary/65 px-4 py-3.5">
          <h3 className="text-sm font-semibold leading-5 text-[var(--foreground)]">
            {text('Try this first')}
          </h3>
          <p className="mt-1.5 text-sm leading-[1.65] text-[var(--foreground)]">
            {renderGuideRichText(text(guide.example), text)}
          </p>
        </section>
      ) : null}

      {guide.saved || guide.costs ? (
        <div
          className={`mt-6 grid gap-5 border-t border-border/60 pt-5 ${
            isDrawer ? 'grid-cols-1' : 'sm:grid-cols-2'
          }`}
        >
          {guide.saved ? (
            <section>
              <h3 className="text-sm font-semibold leading-5 text-[var(--foreground)]">
                {text('Where it is saved')}
              </h3>
              <p className="mt-1.5 text-[13px] leading-6 text-[var(--muted-foreground)]">
                {renderGuideRichText(text(guide.saved), text)}
              </p>
            </section>
          ) : null}
          {guide.costs ? (
            <section>
              <h3 className="text-sm font-semibold leading-5 text-[var(--foreground)]">
                {text('Costs and data use')}
              </h3>
              <p className="mt-1.5 text-[13px] leading-6 text-[var(--muted-foreground)]">
                {renderGuideRichText(text(guide.costs), text)}
              </p>
            </section>
          ) : null}
        </div>
      ) : null}

      {guide.questions?.length ? (
        <section className="mt-6 border-t border-border/60 pt-5">
          <h3 className="text-sm font-semibold leading-5 text-[var(--foreground)]">
            {text('Common questions')}
          </h3>
          <dl className="mt-3 space-y-4">
            {guide.questions.map((item) => (
              <div key={item.question}>
                <dt className="text-sm font-medium leading-6 text-[var(--foreground)]">
                  {text(item.question)}
                </dt>
                <dd className="mt-1 text-[13px] leading-6 text-[var(--muted-foreground)]">
                  {renderGuideRichText(text(item.answer), text)}
                </dd>
              </div>
            ))}
          </dl>
        </section>
      ) : null}

      <div className="mt-6 border-t border-border/60 pt-4">
        <details className="group">
          <summary className="flex cursor-pointer list-none items-center justify-between gap-2 rounded-md py-1 text-sm font-medium text-[var(--foreground)] transition-colors hover:text-[var(--primary)] focus-visible:outline-2 focus-visible:outline-[var(--ring)]">
            <span>{text('If something is unclear or fails')}</span>
            <ChevronDown
              size={16}
              className="shrink-0 text-[var(--muted-foreground)] transition-transform group-open:rotate-180"
              aria-hidden="true"
            />
          </summary>
          <p className="mt-2 pb-1 text-[13px] leading-6 text-[var(--muted-foreground)]">
            {renderGuideRichText(text(guide.recovery), text)}
          </p>
        </details>
      </div>

      {showAction ? (
        <div className="mt-6 pt-1">
          <Link href={guide.href} prefetch={false} className={pageActionClass()}>
            <span>{text(guide.action)}</span>
            <ArrowRight size={15} aria-hidden="true" />
          </Link>
        </div>
      ) : null}
    </article>
  );
}
