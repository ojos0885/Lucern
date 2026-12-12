'use client'

import Link from 'next/link'
import { usePathname } from 'next/navigation'
import {
  AlertCircle,
  BookOpen,
  BookText,
  ClipboardCheck,
  FlaskConical,
  LayoutGrid,
  PlaySquare,
  Plus,
  RefreshCw,
  Route,
  type LucideIcon,
} from 'lucide-react'
import type { ReactNode, Ref, UIEventHandler } from 'react'
import { useTranslation } from 'react-i18next'
import {
  LEARNING_HUB,
  MASTERY_HOME,
  PRACTICE_HOME,
  READING_HOME,
  READING_MATERIALS,
  WATCHING_HOME,
} from '@/lib/learning-routes'
import { activeWorkspaceId, scopedUrl } from '@/lib/workspace-scope'
import { FeaturePage, PageHeader } from '@/components/layout/FeaturePage'
import { LEARNING_SURFACES } from './surfaces'

interface LearningSubbarItem {
  id: string
  href: string
  labelKey: string
  defaultLabel: string
  icon: LucideIcon
  matchPrefix?: string
}

const LEARNING_SUBBAR_ITEMS: readonly LearningSubbarItem[] = [
  {
    id: 'overview',
    href: LEARNING_HUB,
    labelKey: 'studio.learningNav.overview',
    defaultLabel: 'Overview',
    icon: LayoutGrid,
  },
  {
    id: 'reading',
    href: READING_MATERIALS,
    labelKey: 'studio.learningNav.reading',
    defaultLabel: 'Reading',
    icon: BookText,
    matchPrefix: READING_HOME,
  },
  {
    id: 'mastery',
    href: MASTERY_HOME,
    labelKey: 'Mastery Path',
    defaultLabel: 'Mastery Path',
    icon: Route,
    matchPrefix: MASTERY_HOME,
  },
  {
    id: 'practice',
    href: PRACTICE_HOME,
    labelKey: 'studio.learningNav.practice',
    defaultLabel: 'Review & Practice',
    icon: ClipboardCheck,
    matchPrefix: PRACTICE_HOME,
  },
  {
    id: 'watching',
    href: WATCHING_HOME,
    labelKey: 'Video learning',
    defaultLabel: 'Video learning',
    icon: PlaySquare,
    matchPrefix: WATCHING_HOME,
  },
  {
    id: 'lab',
    href: `${LEARNING_HUB}/lab`,
    labelKey: 'studio.learningNav.lab',
    defaultLabel: 'Formula Lab',
    icon: FlaskConical,
    matchPrefix: `${LEARNING_HUB}/lab`,
  },
]

function isSubbarItemActive(pathname: string | null, item: LearningSubbarItem): boolean {
  if (!pathname) return false
  if (item.matchPrefix) {
    return pathname === item.matchPrefix || pathname.startsWith(`${item.matchPrefix}/`)
  }
  return pathname === item.href
}

/** The same page rhythm for the hub and each library; readers keep their full-screen layouts. */
export function LearningShell({
  title,
  subtitle,
  action,
  tabs,
  scopeChip,
  children,
  back: _back = true,
  className = '',
  scrollRef,
  onScroll,
  icon,
  hideSubbar = false,
}: {
  title: ReactNode
  subtitle: ReactNode
  action?: ReactNode
  tabs?: ReactNode
  scopeChip?: ReactNode
  children: ReactNode
  back?: boolean
  className?: string
  scrollRef?: Ref<HTMLElement>
  onScroll?: UIEventHandler<HTMLElement>
  /** Defaults to the icon of the learning surface this page belongs to. */
  icon?: LucideIcon
  hideSubbar?: boolean
}) {
  const { t } = useTranslation()
  const pathname = usePathname()
  const workspaceId = activeWorkspaceId()
  // usePathname is null outside the App Router (tests, embeds): no icon then.
  const surfaceIcon = LEARNING_SURFACES.find(surface => pathname?.startsWith(surface.href))?.icon
  const isNewPage = pathname === `${LEARNING_HUB}/new`

  return (
    <FeaturePage
      scrollRef={scrollRef}
      onScroll={onScroll}
      className={className}
    >
      {!hideSubbar && (
        <nav
          aria-label={t('navigation.learning')}
          data-testid="learning-workspace-subbar"
          className="mb-5 flex items-center justify-between gap-2 rounded-[var(--dt-radius-lg)] border border-border/80 bg-secondary/65 p-1"
        >
          <div className="flex min-w-0 flex-1 items-center gap-1 overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
            {LEARNING_SUBBAR_ITEMS.map((item) => {
              const active = isSubbarItemActive(pathname, item)
              const Icon = item.icon
              return (
                <Link
                  key={item.id}
                  href={scopedUrl(item.href, workspaceId)}
                  prefetch={false}
                  aria-current={active ? 'page' : undefined}
                  data-testid={`learning-subbar-${item.id}`}
                  className={`inline-flex h-8 max-md:h-9 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-[var(--dt-radius-md)] px-2.5 text-[13px] transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] ${
                    active
                      ? 'bg-[var(--card)] font-medium text-[var(--foreground)] shadow-xs'
                      : 'text-[var(--muted-foreground)] hover:bg-card/60 hover:text-[var(--foreground)]'
                  }`}
                >
                  <Icon size={14} strokeWidth={1.7} aria-hidden="true" />
                  <span>{t(item.labelKey, { defaultValue: item.defaultLabel })}</span>
                </Link>
              )
            })}
          </div>

          <Link
            href={scopedUrl(`${LEARNING_HUB}/new`, workspaceId)}
            prefetch={false}
            aria-current={isNewPage ? 'page' : undefined}
            data-testid="learning-subbar-new"
            className={`inline-flex h-8 max-md:h-9 shrink-0 items-center gap-1 whitespace-nowrap rounded-[var(--dt-radius-md)] px-2.5 text-[13px] font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] ${
              isNewPage
                ? 'bg-[var(--primary)] text-[var(--primary-foreground)]'
                : 'text-[var(--primary)] hover:bg-[var(--accent)]'
            }`}
          >
            <Plus size={14} strokeWidth={2} aria-hidden="true" />
            <span>{t('studio.learningNav.new', { defaultValue: 'New' })}</span>
          </Link>
        </nav>
      )}
      <PageHeader title={title} description={subtitle} action={action} icon={icon ?? surfaceIcon ?? BookOpen} />
      {scopeChip && <div className="mb-4">{scopeChip}</div>}
      {tabs}
      <div className={tabs ? (hideSubbar ? 'mt-3' : 'mt-6') : ''}>{children}</div>
    </FeaturePage>
  )
}

export function LearningEmptyState({
  title,
  description,
  action,
  icon,
}: {
  title: ReactNode
  description?: ReactNode
  action?: ReactNode
  icon?: ReactNode
}) {
  return (
    <div className="my-6 rounded-xl border border-dashed border-[var(--border)] px-6 py-12 text-center">
      {icon && (
        <div className="mb-4 flex justify-center text-[var(--muted-foreground)]">{icon}</div>
      )}
      <h2 className="font-serif text-lg font-semibold">{title}</h2>
      {description && (
        <p className="mx-auto mt-2 max-w-lg text-sm leading-relaxed text-[var(--muted-foreground)]">
          {description}
        </p>
      )}
      {action && <div className="mt-5">{action}</div>}
    </div>
  )
}

export function LearningErrorState({
  message,
  onRetry,
}: {
  message: ReactNode
  onRetry?: () => void
}) {
  const { t } = useTranslation()
  return (
    <div
      role="alert"
      className="my-4 flex flex-wrap items-center gap-3 rounded-xl border border-destructive/20 bg-destructive/5 p-4 text-sm"
    >
      <AlertCircle size={16} className="shrink-0 text-[var(--destructive)]" />
      <span className="min-w-0 flex-1">{message}</span>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="inline-flex items-center gap-1.5 font-medium hover:underline"
        >
          <RefreshCw size={14} />
          {t('Retry')}
        </button>
      )}
    </div>
  )
}

export function LearningSkeleton({ count = 3 }: { count?: number }) {
  const { t } = useTranslation()
  return (
    <div role="status" aria-label={t('Loading…')} className="my-6 grid gap-3" aria-busy="true">
      {Array.from({ length: count }, (_, index) => (
        <div
          key={index}
          className="h-20 animate-pulse rounded-xl border border-[var(--border)] bg-muted/60 motion-reduce:animate-none"
        />
      ))}
    </div>
  )
}
