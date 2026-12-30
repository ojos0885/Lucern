'use client'

import QuietLoading from '@/components/common/QuietLoading'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { Suspense, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Check, ChevronDown, PenLine, Plus, Search, type LucideIcon } from 'lucide-react'
import { AnchoredMenu } from '@/shared/ui/AnchoredMenu'
import { formatRelativeTime } from '@/lib/relative-time'
import { locatePage, pageSections, type PageEntry, type PageSection } from '@/components/sidebar/page-sections'
import { useAuthStatus } from '@/hooks/useAuthStatus'
import { useCapabilityFilter } from '@/features/capabilities/useCapabilityCatalog'
import { useLabsExtensionsEnabled, useStudyStyleMode } from '@/lib/study-style'
import { isDesktopSingleUserMode } from '@/lib/runtime-surface-policy'
import { LazyInlineMathText as InlineMathText, preloadInlineMathText } from '@/shared/ui/LazyInlineMathText'

/**
 * The shelf and feature entry for a feature page, for views that draw the
 * crumbs in a toolbar of their own (see `OWN_HEADER`), strictly filtered by
 * the unified Studio visibility policy.
 */
export function useShelfFeature(href: string) {
  const { t, i18n } = useTranslation()
  const { learningPolicy, enabled: authEnabled } = useAuthStatus()
  const isAvailable = useCapabilityFilter()
  const labsExtensions = useLabsExtensionsEnabled()
  const studyStyle = useStudyStyleMode()
  const hideGeekExtensions = isDesktopSingleUserMode(authEnabled)
  const sections = useMemo(
    () =>
      pageSections({
        t,
        zh: (i18n?.language ?? '').startsWith('zh'),
        allowedSurfaces: learningPolicy?.allowedSurfaces ?? null,
        isAvailable,
        labsExtensions,
        studyStyle,
        hideGeekExtensions,
      }),
    [hideGeekExtensions, i18n?.language, isAvailable, labsExtensions, learningPolicy?.allowedSurfaces, studyStyle, t],
  )
  return useMemo(() => locatePage(href, sections), [href, sections])
}

/**
 * The top-left of every page reads 「feature / one use of it」: the feature
 * as a soft chip that opens onto the other features of its shelf, and the
 * open session, document or folder as plain text beside it that opens onto
 * the others of its kind. The page bar hosts them; views with a toolbar of
 * their own (the reader) host the same pieces there.
 */

/** The feature: opens onto every feature of the sidebar shelf it lives on.
 * For `learning` (which now exposes visible inline workspace tabs), renders a
 * static non-dropdown breadcrumb so core workspaces are never hidden inside a menu.
 */
export function FeatureCrumb({ section, page }: { section: PageSection; page: PageEntry }) {
  const { t } = useTranslation()
  const [open, setOpen] = useState(false)
  const rootRef = useRef<HTMLDivElement>(null)
  const inlineWorkspaceTabs = section.id === 'learning'
  const showSectionContext = section.pages.length > 1
  const sectionHomeHref =
    section.id === 'learning'
      ? '/learning'
      : section.id === 'resources'
        ? '/space'
        : section.id === 'personalization'
          ? '/personalization'
          : null
  const createEntries = section.pages.filter(entry => entry.href === '/learning/new')
  const moduleEntries = section.pages.filter(entry => entry.href !== '/learning/new')

  return (
    <div ref={rootRef} className="dt-location-group relative flex min-w-0 shrink items-center gap-1">
      {showSectionContext && (
        <>
          {sectionHomeHref ? (
            <Link
              href={sectionHomeHref}
              prefetch={false}
              className="hidden sm:inline-flex items-center rounded-md px-1.5 py-1 text-[12px] font-medium text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
            >
              {section.label}
            </Link>
          ) : (
            <span className="hidden sm:inline-flex items-center px-1 text-[12px] font-medium text-[var(--muted-foreground)]">
              {section.label}
            </span>
          )}
          <span aria-hidden className="hidden sm:inline dt-crumb-sep">
            /
          </span>
        </>
      )}
      {inlineWorkspaceTabs ? (
        <span className="dt-crumb is-feature cursor-default">
          <page.icon size={15} strokeWidth={1.6} className="shrink-0 opacity-75" />
          <span className="truncate">{page.label}</span>
        </span>
      ) : (
        <button
          type="button"
          aria-haspopup="menu"
          aria-expanded={open}
          aria-label={showSectionContext ? `${section.label} · ${page.label} · ${t('Switch')}` : page.label}
          onClick={() => setOpen(value => !value)}
          className="dt-crumb is-feature inline-flex items-center gap-1.5"
        >
          <page.icon size={15} strokeWidth={1.6} className="shrink-0 opacity-75" />
          <span className="truncate">{page.label}</span>
          {showSectionContext && (
            <ChevronDown
              size={13}
              strokeWidth={1.8}
              aria-hidden="true"
              className={`shrink-0 opacity-60 transition-transform ${open ? 'rotate-180' : ''}`}
            />
          )}
        </button>
      )}
      {!inlineWorkspaceTabs && open && (
        <AnchoredMenu
          anchor={rootRef}
          setOpen={setOpen}
          label={section.label}
          side="bottom"
          align="start"
          className="dt-crumb-panel w-[248px] gap-0"
        >
          <div className="dt-menu-label">{section.label}</div>
          {moduleEntries.map(entry => {
            const active = entry.href === page.href
            return (
              <Link
                key={entry.href}
                role="menuitem"
                href={entry.href}
                prefetch={false}
                aria-current={active ? 'page' : undefined}
                onClick={() => setOpen(false)}
                className="dt-menu-item"
              >
                <entry.icon size={16} strokeWidth={1.6} />
                <span className="min-w-0 flex-1 truncate">{entry.label}</span>
                {active && <Check size={14} strokeWidth={2} className="shrink-0 text-[var(--primary)]" aria-hidden="true" />}
              </Link>
            )
          })}
          {createEntries.length > 0 && (
            <div className="mt-1 border-t border-[var(--border)] pt-1">
              {createEntries.map(entry => (
                <Link
                  key={entry.href}
                  role="menuitem"
                  href={entry.href}
                  prefetch={false}
                  aria-current={entry.href === page.href ? 'page' : undefined}
                  onClick={() => setOpen(false)}
                  className="dt-menu-item"
                >
                  <entry.icon size={16} strokeWidth={1.6} />
                  <span className="min-w-0 flex-1 truncate">{entry.label}</span>
                </Link>
              ))}
            </div>
          )}
        </AnchoredMenu>
      )}
    </div>
  )
}

export interface CrumbItem {
  id: string
  label: string
  href?: string
  /** Seconds since the epoch, shown as a relative time at the row's end. */
  updatedAt?: number
  /** Short text at the row's end when there is no time to show. */
  detail?: string
  icon?: LucideIcon
  /** A colour dot in front of the label (folders carry one). */
  color?: string
}

/** Rows a switcher shows before it asks for a search. */
const VISIBLE_ROWS = 60

/**
 * One use of the feature — a conversation, a document, a folder. Clicking
 * opens the others of its kind (fetched when opened, newest first), a way
 * to start a new one and a way to see them all; renaming, when the page
 * allows it, is in the menu and on double-click.
 */
export function InstanceCrumb({
  label,
  icon: Icon,
  color,
  menuLabel,
  currentId,
  load,
  search,
  create,
  all,
  onSelect,
  onRename,
  lead,
  trail,
  separator = true,
  placeholder = false,
}: {
  label: ReactNode
  icon?: LucideIcon
  color?: string
  /** Drawn in front of the label instead of the icon or dot (an avatar). */
  lead?: ReactNode
  /** Drawn right after the label (a status mark). */
  trail?: ReactNode
  /** Names the list for assistive technology and heads it. */
  menuLabel: string
  currentId?: string | null
  load: () => Promise<CrumbItem[]>
  /** Server-side search; without it the loaded rows are filtered in place. */
  search?: (query: string, signal: AbortSignal) => Promise<CrumbItem[]>
  create?: { label: string; href?: string; onSelect?: () => void }
  all?: { label: string; href: string }
  /** Items without an href are handed here. */
  onSelect?: (item: CrumbItem) => void
  onRename?: () => void
  separator?: boolean
  /** The label is a stand-in (an unnamed draft): drawn quieter. */
  placeholder?: boolean
}) {
  const { t, i18n } = useTranslation()
  const router = useRouter()
  const [open, setOpen] = useState(false)
  const [items, setItems] = useState<CrumbItem[] | null>(null)
  const [failed, setFailed] = useState(false)
  const [query, setQuery] = useState('')
  const [found, setFound] = useState<CrumbItem[] | null>(null)
  const rootRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)
  const request = useRef(0)

  // Fresh on every open: the list is only worth anything if it is current.
  const toggle = () => {
    if (open) return setOpen(false)
    const id = ++request.current
    setFailed(false)
    setItems(null)
    setQuery('')
    setFound(null)
    setOpen(true)
    preloadInlineMathText()
    load()
      .then(rows => request.current === id && setItems(rows))
      .catch(() => request.current === id && setFailed(true))
  }

  const trimmed = query.trim()
  useEffect(() => {
    // An empty query shows the loaded rows; a stale `found` is never read.
    if (!search || !trimmed) return
    const controller = new AbortController()
    const timer = window.setTimeout(() => {
      search(trimmed, controller.signal)
        .then(rows => setFound(rows))
        .catch(() => undefined)
    }, 180)
    return () => {
      window.clearTimeout(timer)
      controller.abort()
    }
  }, [search, trimmed])

  const rows = useMemo(() => {
    if (!items) return null
    if (!trimmed) return items.slice(0, VISIBLE_ROWS)
    if (search) return found
    const needle = trimmed.toLowerCase()
    return items.filter(item => item.label.toLowerCase().includes(needle)).slice(0, VISIBLE_ROWS)
  }, [found, items, search, trimmed])
  const searchable = Boolean(search) || (items?.length ?? 0) > 7
  // Typing is the fastest way through a long list; arrows still reach rows.
  useEffect(() => {
    if (open && searchable) inputRef.current?.focus()
  }, [open, searchable])

  const choose = useCallback(
    (item: CrumbItem) => {
      setOpen(false)
      if (item.href) router.push(item.href)
      else onSelect?.(item)
    },
    [onSelect, router]
  )

  return (
    <>
      {separator && (
        <span aria-hidden className="dt-crumb-sep">
          /
        </span>
      )}
      <div ref={rootRef} className="relative min-w-[72px] max-w-[240px] shrink">
        <button
          type="button"
          aria-haspopup="menu"
          aria-expanded={open}
          onClick={toggle}
          onDoubleClick={onRename ? () => (setOpen(false), onRename()) : undefined}
          className={`dt-crumb is-instance${placeholder ? ' is-placeholder' : ''}`}
        >
          {lead ??
            (color ? (
              <span aria-hidden className="dt-crumb-dot" style={{ background: color }} />
            ) : Icon ? (
              <Icon size={15} strokeWidth={1.6} className="shrink-0 opacity-70" />
            ) : null)}
          <span className="truncate">{label}</span>
          {trail}
          <ChevronDown size={13} strokeWidth={1.8} aria-hidden className="dt-crumb-caret" />
        </button>
        {open && (
          <AnchoredMenu
            anchor={rootRef}
            setOpen={setOpen}
            label={menuLabel}
            side="bottom"
            align="start"
            className="dt-crumb-panel is-instances w-[320px] gap-0"
          >
            {searchable && (
              <label className="dt-crumb-search">
                <Search size={14} strokeWidth={1.7} aria-hidden />
                <input
                  ref={inputRef}
                  value={query}
                  onChange={event => setQuery(event.target.value)}
                  placeholder={t('Search')}
                  aria-label={t('Search')}
                />
              </label>
            )}
            {create &&
              (create.href ? (
                <Link
                  role="menuitem"
                  href={create.href}
                  prefetch={false}
                  onClick={() => setOpen(false)}
                  className="dt-menu-item"
                >
                  <Plus size={16} strokeWidth={1.6} />
                  <span className="min-w-0 flex-1 truncate">{create.label}</span>
                </Link>
              ) : (
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => (setOpen(false), create.onSelect?.())}
                  className="dt-menu-item"
                >
                  <Plus size={16} strokeWidth={1.6} />
                  <span className="min-w-0 flex-1 truncate">{create.label}</span>
                </button>
              ))}
            <div className="dt-menu-label">{menuLabel}</div>
            <div className="dt-crumb-rows">
              {rows === null ? (
                failed ? <div role="alert" className="dt-crumb-empty">{t('Failed to load')}</div> : <QuietLoading />
              ) : rows.length === 0 ? (
                <div className="dt-crumb-empty">{trimmed ? t('No matches') : t('Nothing here yet')}</div>
              ) : (
                <Suspense fallback={<QuietLoading />}>
                  {rows.map(item => {
                    const current = item.id === currentId
                    return (
                      <button
                        key={item.id}
                        type="button"
                        role="menuitem"
                        aria-current={current ? 'page' : undefined}
                        onClick={() => choose(item)}
                        className="dt-menu-item"
                      >
                        {item.color ? (
                          <span aria-hidden className="dt-crumb-dot" style={{ background: item.color }} />
                        ) : item.icon ? (
                          <item.icon size={15} strokeWidth={1.6} />
                        ) : null}
                        <span className="min-w-0 flex-1 truncate">
                          <InlineMathText text={item.label} inlineDisplayMath />
                        </span>
                        {current ? (
                          <Check size={14} strokeWidth={1.8} className="dt-crumb-check" />
                        ) : item.updatedAt ? (
                          <span className="dt-crumb-detail">{formatRelativeTime(item.updatedAt, i18n.language)}</span>
                        ) : item.detail ? (
                          <span className="dt-crumb-detail">{item.detail}</span>
                        ) : null}
                      </button>
                    )
                  })}
                </Suspense>
              )}
            </div>
            {(all || onRename) && <div className="dt-menu-divider" />}
            {onRename && (
              <button
                type="button"
                role="menuitem"
                onClick={() => (setOpen(false), onRename())}
                className="dt-menu-item is-quiet"
              >
                <PenLine size={15} strokeWidth={1.6} />
                <span className="min-w-0 flex-1 truncate">{t('Rename')}</span>
              </button>
            )}
            {all && (
              <Link
                role="menuitem"
                href={all.href}
                prefetch={false}
                onClick={() => setOpen(false)}
                className="dt-menu-item is-quiet"
              >
                <span className="min-w-0 flex-1 truncate">{all.label}</span>
              </Link>
            )}
          </AnchoredMenu>
        )}
      </div>
    </>
  )
}

/**
 * An instance crumb being renamed in place: same box, an input instead of
 * the label. Enter commits, Escape cancels, leaving commits.
 */
export function CrumbRename({
  value,
  onChange,
  onCommit,
  onCancel,
  disabled,
  label,
  maxLength = 100,
}: {
  value: string
  onChange: (value: string) => void
  onCommit: () => void
  onCancel: () => void
  disabled?: boolean
  label: string
  maxLength?: number
}) {
  const ref = useRef<HTMLInputElement>(null)
  useEffect(() => {
    ref.current?.focus()
    ref.current?.select()
  }, [])
  return (
    <>
      <span aria-hidden className="dt-crumb-sep">
        /
      </span>
      <input
        ref={ref}
        value={value}
        onChange={event => onChange(event.target.value)}
        onBlur={onCommit}
        onKeyDown={event => {
          if (event.nativeEvent.isComposing || event.keyCode === 229) return
          if (event.key === 'Enter') {
            event.preventDefault()
            onCommit()
          } else if (event.key === 'Escape') {
            event.preventDefault()
            onCancel()
          }
        }}
        disabled={disabled}
        aria-label={label}
        maxLength={maxLength}
        size={Math.max(8, Math.min(48, value.length + 2))}
        className="dt-crumb-input"
      />
    </>
  )
}
