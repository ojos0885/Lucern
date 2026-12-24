'use client'

import { PageContainer } from '@/components/layout/FeaturePage'
import dynamic from 'next/dynamic'
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { browserStorage } from '@/shared/storage'
import { usePathname, useRouter } from 'next/navigation'
import Link from 'next/link'
import { ArrowLeft, CircleHelp, Menu, Search, SlidersHorizontal } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { helpHref } from '@/lib/feature-help-routes'
import { SHORTCUTS, matchesShortcut } from '@/lib/shortcuts'
import Tooltip from '@/shared/ui/Tooltip'
import SettingsNav from './SettingsNav'
import { SettingsToolbar } from './SettingsToolbar'
import { SettingsLoadStatusBanner } from './SettingsLoadStatusBanner'
import { SETTINGS_RETURN_KEY } from './SettingsReturnTracker'
import {
  MobileNavigationBackButton,
  NavigationHistoryButtons,
} from '@/components/layout/NavigationHistoryButtons'
import { registerNavigationGuard } from '@/lib/navigation-history'
import {
  hydrateDesktopShellBridge,
  subscribePaletteCommand,
  triggerStudioPalette,
} from '@/lib/studio-chrome'
import Modal from '@/components/common/Modal'
import { useSettings } from '@/features/settings/store/SettingsStore'
import { useSettingsAccess } from '@/features/settings/navigation/SettingsAccessProvider'
import { resolveSettingsKey } from '@/features/settings/navigation/settings-nav'
import { isWideSettingsPage, settingsPageLabel, visibleSettingsPages } from '@/features/settings/navigation/settings-pages'

const CommandPalette = dynamic(
  () =>
    import('@/components/sidebar/CommandPalette').then(
      (module) => module.CommandPalette,
    ),
  { ssr: false },
)

function getSettingsReturnDestination(): string {
  try {
    const stored = browserStorage.readRaw('session', SETTINGS_RETURN_KEY)
    if (
      stored?.startsWith('/') &&
      !stored.startsWith('//') &&
      stored !== '/' &&
      !stored.startsWith('/settings')
    ) {
      return stored
    }
  } catch {
    /* Chat is a safe fallback. */
  }
  return '/chat'
}

export default function SettingsMain({ children }: { children: React.ReactNode }) {
  const { t, i18n } = useTranslation()
  const zh = i18n?.language?.toLowerCase().startsWith('zh') ?? false
  const pathname = usePathname()
  const router = useRouter()
  const { hasUnsavedChanges, applyCatalogWithResult, saving, applying, toast, setActiveSection } = useSettings()
  const access = useSettingsAccess()
  const [mobileOpen, setMobileOpen] = useState(false)
  const [leaving, setLeaving] = useState(false)
  const [leaveFailed, setLeaveFailed] = useState(false)
  const [paletteOpen, setPaletteOpen] = useState(false)
  const [paletteLoaded, setPaletteLoaded] = useState(false)
  if (paletteOpen && !paletteLoaded) {
    setPaletteLoaded(true)
  }
  const scroller = useRef<HTMLDivElement>(null)
  const content = useRef<HTMLDivElement>(null)
  const priorPath = useRef(pathname)
  const pendingLeaveRef = useRef<(() => void) | null>(null)

  const section = pathname.split('/')[2] || 'general'
  const canonicalKey = resolveSettingsKey(section)
  const activeLeaf = visibleSettingsPages(access).find(item => item.key === canonicalKey)
  const activeTitle = activeLeaf
    ? (zh ? settingsPageLabel(activeLeaf.key, activeLeaf.label).zh : t(settingsPageLabel(activeLeaf.key, activeLeaf.label).en))
    : t('Settings')
  const widePage = isWideSettingsPage(canonicalKey)

  // Direct settings routes mount outside the workspace AppShell.
  useLayoutEffect(() => { hydrateDesktopShellBridge() }, [])

  // Keep global Ctrl/Cmd+K CommandPalette working seamlessly inside Settings.
  useEffect(() => {
    const unsubscribe = subscribePaletteCommand((action) => {
      if (action === 'open') setPaletteOpen(true)
      else if (action === 'close') setPaletteOpen(false)
      else setPaletteOpen((current) => !current)
    })
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.isComposing || event.keyCode === 229 || event.defaultPrevented) return
      if (matchesShortcut(event, SHORTCUTS.search)) {
        event.preventDefault()
        setPaletteOpen((current) => !current)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => {
      unsubscribe()
      window.removeEventListener('keydown', onKeyDown)
    }
  }, [])

  useEffect(() => {
    setActiveSection(section)
    scroller.current?.scrollTo({ top: 0, behavior: 'instant' })
    if (priorPath.current !== pathname) content.current?.focus({ preventScroll: true })
    priorPath.current = pathname
  }, [pathname, section, setActiveSection])

  const returnToApp = () => {
    router.push(getSettingsReturnDestination())
  }

  useEffect(() => {
    if (!hasUnsavedChanges && !saving && !applying) return
    return registerNavigationGuard((proceed) => {
      if (saving || applying) return true
      pendingLeaveRef.current = proceed
      setLeaveFailed(false)
      setLeaving(true)
      return true
    })
  }, [applying, hasUnsavedChanges, saving])

  const runPendingLeave = () => {
    const act = pendingLeaveRef.current ?? returnToApp
    pendingLeaveRef.current = null
    setLeaving(false)
    act()
  }

  const returnButton = (
    <button
      type="button"
      data-liquid-control="nav"
      disabled={saving || applying}
      onClick={() => {
        if (hasUnsavedChanges) {
          pendingLeaveRef.current = returnToApp
          setLeaveFailed(false)
          setLeaving(true)
        } else {
          returnToApp()
        }
      }}
      className="flex items-center gap-2 rounded-md px-2.5 py-1.5 text-[13px] font-medium text-foreground outline-none transition-colors hover:bg-accent/60 hover:text-foreground focus-visible:ring-2 focus-visible:ring-[var(--ring)] disabled:opacity-40"
    >
      <ArrowLeft size={16} strokeWidth={1.7} />
      {t('Back to app')}
    </button>
  )

  return (
    <div className="fixed inset-0 flex h-dvh overflow-hidden bg-[var(--background)]" data-settings-shell>
      <aside className="hidden w-[248px] shrink-0 flex-col border-r border-border/60 bg-[color-mix(in_srgb,var(--muted)_25%,var(--background))] md:flex">
        <div className="px-2.5 pb-1.5 pt-4">{returnButton}</div>
        <SettingsNav />
      </aside>
      <main className="flex min-w-0 flex-1 flex-col overflow-hidden">
        <header
          data-desktop-titlebar="true"
          className="flex h-11 shrink-0 items-center justify-between gap-3 border-b border-border/50 bg-[color-mix(in_srgb,var(--background)_94%,var(--muted))] px-3 md:px-6"
        >
          <div className="flex min-w-0 items-center gap-2.5">
            <span className="inline-flex items-center gap-1 md:hidden">
              <MobileNavigationBackButton pathname={pathname} />
              {returnButton}
            </span>
            <span className="hidden md:inline-flex">
              <NavigationHistoryButtons
                pathname={pathname}
                fallbackHref={getSettingsReturnDestination()}
              />
            </span>
            <span className="hidden min-w-0 items-center gap-2 text-xs text-muted-foreground md:inline-flex">
              <SlidersHorizontal size={13} className="shrink-0 opacity-75" aria-hidden="true" />
              <span>{t('Settings')}</span>
              <span aria-hidden="true">/</span>
              <span className="truncate font-medium text-foreground">{activeTitle}</span>
            </span>
          </div>
          <div className="flex items-center gap-1">
            <Tooltip label={t('navigation.search')} shortcut={SHORTCUTS.search}>
              <button
                type="button"
                data-testid="settings-search-trigger"
                aria-label={t('navigation.search')}
                aria-haspopup="dialog"
                onClick={() => triggerStudioPalette('open')}
                className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-accent/70 hover:text-foreground"
              >
                <Search size={15} strokeWidth={1.7} aria-hidden="true" />
              </button>
            </Tooltip>
            <Tooltip label={t('How to use this page')}>
              <Link
                href={helpHref(pathname)}
                prefetch={false}
                aria-label={t('How to use this page')}
                className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-accent/70 hover:text-foreground"
              >
                <CircleHelp size={16} strokeWidth={1.7} aria-hidden="true" />
              </Link>
            </Tooltip>
            <button
              type="button"
              aria-label={t('Settings sections')}
              data-liquid-control="icon"
              aria-expanded={mobileOpen}
              onClick={() => setMobileOpen(true)}
              className="rounded-md p-2 hover:bg-accent md:hidden"
            >
              <Menu size={20} />
            </button>
          </div>
        </header>
        <div
          ref={scroller}
          data-settings-scroll
          className="min-h-0 flex-1 overflow-y-auto overflow-x-hidden [scrollbar-gutter:stable]"
        >
          <PageContainer
            ref={content}
            tabIndex={-1}
            className={`pb-20 outline-none ${widePage ? '' : 'max-w-[960px]'}`}
          >
            <SettingsLoadStatusBanner />
            {children}
          </PageContainer>
        </div>
        <SettingsToolbar />
      </main>
      <Modal
        isOpen={mobileOpen}
        onClose={() => setMobileOpen(false)}
        title={t('Settings')}
        width="sm"
      >
        <div className="flex h-[70dvh] flex-col pt-3">
          <SettingsNav onNavigate={() => setMobileOpen(false)} />
        </div>
      </Modal>
      <Modal
        isOpen={leaving}
        onClose={() => {
          if (!saving && !applying) {
            pendingLeaveRef.current = null
            setLeaving(false)
          }
        }}
        title={t('Keep your changes?')}
        width="sm"
      >
        <div className="space-y-5 p-5">
          {leaveFailed && (
            <p role="alert" className="text-sm text-destructive">
              {toast}
            </p>
          )}
          <p className="text-sm leading-relaxed text-[var(--muted-foreground)]">
            {t(
              'Apply your changes now or keep editing.'
            )}
          </p>
          <div className="flex flex-wrap justify-end gap-2">
            <button
              type="button"
              disabled={saving || applying}
              onClick={() => {
                pendingLeaveRef.current = null
                setLeaving(false)
              }}
              data-liquid-control="button"
              className="rounded-lg border border-[var(--border)] px-3 py-2 text-sm"
            >
              {t('Keep editing')}
            </button>
            <button
              type="button"
              disabled={saving || applying || !applyCatalogWithResult}
              data-liquid-control="primary"
              aria-busy={applying || undefined}
              onClick={async () => {
                const applied = await applyCatalogWithResult?.()
                if (applied == null) return
                if (applied) runPendingLeave()
                else setLeaveFailed(true)
              }}
                className="rounded-lg bg-[var(--primary)] px-3 py-2 text-sm font-medium text-[var(--primary-foreground)] hover:brightness-95 disabled:opacity-40"
              >
                {t('Apply and return')}
            </button>
          </div>
          <button
            type="button"
            disabled={saving || applying}
            onClick={runPendingLeave}
            className="text-xs text-[var(--muted-foreground)] underline underline-offset-4"
          >
            {t('Leave without saving')}
          </button>
        </div>
      </Modal>
      {(paletteOpen || paletteLoaded) && (
        <CommandPalette
          open={paletteOpen}
          onClose={() => setPaletteOpen(false)}
          allowedSurfaces={null}
          sessions={[]}
          onNavigate={(proceed) => {
            setPaletteOpen(false)
            if (hasUnsavedChanges) {
              pendingLeaveRef.current = proceed
              setLeaveFailed(false)
              setLeaving(true)
            } else {
              proceed()
            }
          }}
          onNewChat={() => {
            setPaletteOpen(false)
            if (hasUnsavedChanges) {
              pendingLeaveRef.current = () => router.push('/chat')
              setLeaveFailed(false)
              setLeaving(true)
            } else {
              router.push('/chat')
            }
          }}
        />
      )}
    </div>
  )
}
