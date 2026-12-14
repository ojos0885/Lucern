"use client";

import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import dynamic from 'next/dynamic';
import Link from 'next/link';
import { ArrowUpRight, CircleHelp, X } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { helpHref, helpTopicFor } from '@/lib/feature-help-routes';
import QuietLoading from '@/components/common/QuietLoading';
import Tooltip from '@/shared/ui/Tooltip';
import { PageBarSlot, useHasPageChrome, usePageBarOffers } from '@/components/layout/PageChrome';
import FeatureHelpLink from './FeatureHelpLink';
import styles from './ContextFeatureGuide.module.css';

const Article = dynamic(() => import('./FeatureGuideArticle'), {
  loading: () => <QuietLoading />,
});

const OWN_CHROME_PATTERNS = [
  /^\/learning\/reading\/(?!folders\/|materials$)[^/]+/,
  /^\/learning\/watching\//,
  /^\/learning\/video-browser(\/|$)/,
];

export default function ContextFeatureGuide({ path, inline = false }: { path: string; inline?: boolean }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const dialogId = useId();
  const headingId = useId();
  const triggerRef = useRef<HTMLButtonElement>(null);
  const closeBtnRef = useRef<HTMLButtonElement>(null);
  const hasPageChrome = useHasPageChrome();
  const offersGuideSlot = usePageBarOffers('guide');
  const isHome = path === '/' || path === '/chat' || path === '/chat/';

  const closeDrawer = useCallback((restoreFocus = false) => {
    setOpen(false);
    if (restoreFocus) {
      requestAnimationFrame(() => triggerRef.current?.focus());
    }
  }, []);

  useEffect(() => {
    if (!open) return;
    closeBtnRef.current?.focus();
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.stopPropagation();
        closeDrawer(true);
      }
    };
    window.addEventListener('keydown', onKeyDown, true);
    return () => window.removeEventListener('keydown', onKeyDown, true);
  }, [open, closeDrawer]);

  if (path.startsWith('/help') || path.startsWith('/login')) return null;
  if (!offersGuideSlot && OWN_CHROME_PATTERNS.some((pattern) => pattern.test(path))) return null;

  const controls = (
    <div
      data-context-guide
      className={
        offersGuideSlot || inline
          ? 'inline-flex items-center'
          : `flex min-h-11 items-center justify-end border-b border-border/50 px-3 sm:px-6${
              hasPageChrome ? ' md:hidden' : ''
            }`
      }
    >
      {isHome ? (
        <FeatureHelpLink path={path} compact={offersGuideSlot} />
      ) : (
        <Tooltip
          label={t(open ? 'Close this guide' : 'How to use this page')}
          side="bottom"
          suppressed={open}
        >
          <button
            ref={triggerRef}
            type="button"
            aria-label={t(open ? 'Close this guide' : 'How to use this page')}
            aria-expanded={open}
            aria-controls={dialogId}
            onClick={() => setOpen((value) => !value)}
            className={
              inline
                ? 'inline-flex h-11 w-11 items-center justify-center rounded-lg hover:bg-muted'
                : offersGuideSlot
                ? `dt-studio-header-btn ${open ? 'bg-[var(--accent)] text-[var(--primary)]' : ''}`
                : `inline-flex h-10 w-10 items-center justify-center rounded-lg transition-colors focus-visible:outline-2 focus-visible:outline-[var(--ring)] ${
                    open
                      ? 'bg-[var(--accent)] text-[var(--primary)]'
                      : 'text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)]'
                  }`
            }
          >
            <CircleHelp size={offersGuideSlot ? 15 : 18} strokeWidth={1.7} aria-hidden="true" />
          </button>
        </Tooltip>
      )}
    </div>
  );

  const drawer =
    open && typeof document !== 'undefined'
      ? createPortal(
          <div data-context-guide-overlay className="fixed inset-0 z-drawer flex justify-end">
            <div
              aria-hidden="true"
              data-context-guide-backdrop
              onClick={() => closeDrawer(true)}
              className={`${styles.backdrop} fixed inset-0 backdrop-blur-[1px]`}
            />
            <aside
              id={dialogId}
              role="dialog"
              aria-modal="true"
              aria-labelledby={headingId}
              data-context-guide-drawer
              className={`${styles.sheet} relative flex h-dvh w-full max-w-[460px] flex-col border-l border-[var(--border)] bg-[var(--card)] text-[var(--foreground)]`}
            >
              <header className="flex h-12 shrink-0 items-center justify-between gap-3 border-b border-border/60 px-6">
                <span
                  id={headingId}
                  className="text-[13px] font-medium text-[var(--muted-foreground)]"
                >
                  {t('How to use this page')}
                </span>
                <button
                  ref={closeBtnRef}
                  type="button"
                  onClick={() => closeDrawer(true)}
                  aria-label={t('Close')}
                  className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
                >
                  <X size={16} strokeWidth={1.8} aria-hidden="true" />
                </button>
              </header>

              <div className="min-h-0 flex-1 overflow-y-auto px-6 py-6">
                <Article topic={helpTopicFor(path)} variant="drawer" />
              </div>

              <footer className="flex shrink-0 items-center justify-between gap-3 border-t border-border/60 bg-secondary/40 px-6 py-3">
                <Link
                  href={helpHref(path)}
                  prefetch={false}
                  onClick={() => closeDrawer(false)}
                  className="inline-flex items-center gap-1.5 rounded-md py-1 text-[13px] font-medium text-[var(--primary)] transition-colors hover:opacity-85 focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
                >
                  <span>{t('Open all guides')}</span>
                  <ArrowUpRight size={14} strokeWidth={1.8} aria-hidden="true" />
                </Link>
              </footer>
            </aside>
          </div>,
          document.body,
        )
      : null;

  return (
    <>
      <PageBarSlot name="guide">{controls}</PageBarSlot>
      {drawer}
    </>
  );
}
