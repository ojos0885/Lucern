"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useLayoutEffect,
  useState,
  useSyncExternalStore,
  Suspense,
} from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Menu, Search } from "lucide-react";
import { TarnLogoMark } from "@/components/common/TarnLogoMark";
import { PageChromeProvider } from "./PageChrome";
import {
  getServerZenModeSnapshot,
  getZenModeSnapshot,
  hydrateStudioChrome,
  subscribeZenMode,
  triggerStudioPalette,
} from "@/lib/studio-chrome";
import { applyStudyStyleToDocument } from "@/lib/study-style";
import { recordBetaDailyHeartbeat } from "@/lib/beta-telemetry";
import { recordLastStudyPath } from "@/lib/startup-view";
import { useTranslation } from "react-i18next";
import { useDevice } from "@/hooks/useDevice";
import { useOptionalAppShell } from "@/context/AppShellContext";
import type { ReactNode } from "react";
import dynamic from 'next/dynamic';
const ContextFeatureGuide=dynamic(()=>import('@/components/help/ContextFeatureGuide'),{ssr:false,loading:()=> null});
const MobileNavigationBackButton = dynamic(
  () => import("./NavigationHistoryButtons").then((module) => module.MobileNavigationBackButton),
  { ssr: false, loading: () => null },
);
import QuietLoading from '@/components/common/QuietLoading';

/* Lets the sidebar dismiss the drawer after a nav click without every layout
   threading a callback down through WorkspaceSidebar/UtilitySidebar. Null on
   desktop and anywhere outside AppShell, so `drawer?.close()` is a no-op there
   rather than a crash. */
const SidebarDrawerContext = createContext<{ close: () => void } | null>(null);

export function useSidebarDrawer() {
  return useContext(SidebarDrawerContext);
}

interface AppShellProps {
  /** The route group's sidebar (workspace or utility). */
  sidebar: ReactNode;
  /** Bar above the page (the layout variant decides what, if anything). */
  pageBar?: ReactNode;
  homeHref?: string;
  children: ReactNode;
}

/**
 * The app frame, shared by the (workspace) and (utility) route groups.
 *
 * Two layouts, picked by width:
 *
 *   >= 768px  sidebar and content are siblings in a flex row — unchanged from
 *             what this app has always rendered.
 *   <  768px  the sidebar leaves the flow entirely and becomes an overlay
 *             drawer behind a scrim, with a compact top bar owning the toggle.
 *             A 220px fixed column against a 390px viewport leaves 170px of
 *             content, and the overflow is clipped rather than scrollable.
 *
 * The split is expressed in CSS (`max-md:` / `md:`), not in `useDevice()`, so
 * the very first server-rendered paint is already correct on a phone. JS only
 * owns the part that is stateful anyway: whether the drawer is open.
 */
export default function AppShell({ sidebar, pageBar, children, homeHref = "/" }: AppShellProps) {
  const { t, i18n } = useTranslation();
  const pathname = usePathname();
  const { isMobile } = useDevice();
  // Large desktop zoom can leave just a few lines for a course exercise.
  const compactStudy = isMobile && pathname?.startsWith("/learning/study/");
  const appShell = useOptionalAppShell();
  const hideChrome = Boolean(
    appShell?.fullscreenOnboarding || appShell?.zenPracticeMode,
  );
  const [drawerOpen, setDrawerOpen] = useState(false);
  const zenMode = useSyncExternalStore(
    subscribeZenMode,
    getZenModeSnapshot,
    getServerZenModeSnapshot,
  );
  const sidebarInert = (isMobile && !drawerOpen) || (!isMobile && zenMode);

  const close = useCallback(() => setDrawerOpen(false), []);

  // Any route change hands the screen back to the content. Compared during
  // render rather than in an effect (same pattern as SessionViewerPanel's
  // session reset) so the drawer never paints open over the new route.
  const [trackedPathname, setTrackedPathname] = useState(pathname);
  if (trackedPathname !== pathname) {
    setTrackedPathname(pathname);
    setDrawerOpen(false);
  }

  useLayoutEffect(() => {
    hydrateStudioChrome();
  }, []);

  useEffect(() => {
    applyStudyStyleToDocument();
    const uiLang = String(i18n?.language || "zh").toLowerCase().startsWith("zh") ? "zh" : "en";
    recordBetaDailyHeartbeat(uiLang);
  }, [i18n?.language]);

  useEffect(() => {
    recordLastStudyPath(pathname);
  }, [pathname]);

  useEffect(() => {
    if (!drawerOpen) return;
    const onKeyDown = (event: KeyboardEvent) => {
      // A dialog opened from inside the drawer (the batch-delete confirm, for
      // one) owns Escape while it is up: it closes itself and returns focus to
      // the button that opened it. Closing the drawer on the same keystroke
      // unmounts that button and drops focus on <body>.
      if (event.defaultPrevented) return;
      if (event.key === "Escape") setDrawerOpen(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [drawerOpen]);

  return (
    <SidebarDrawerContext.Provider value={{ close }}>
      {/* dvh, not vh: iOS Safari's 100vh includes the retracted address bar, so
          a vh-sized shell pushes the composer under it. */}
      <div data-app-ready="true" className="dt-app-frame flex h-dvh overflow-clip">
        {!hideChrome && drawerOpen ? (
          <div
            onClick={close}
            aria-hidden
            className="fixed inset-0 z-40 bg-black/40 md:hidden"
          />
        ) : null}

        {/* `inert` (not just translate-x) while closed: a drawer parked
            off-screen still holds ~20 focusable nav items, and without this
            Tab walks the user into a sidebar they cannot see. This is the
            half `max-md:` cannot express, hence useDevice(). */}
        {!hideChrome && (
          <div
            inert={sidebarInert ? true : undefined}
            aria-hidden={sidebarInert ? true : undefined}
            className={`dt-app-sidebar md:relative md:z-30 max-md:fixed max-md:inset-y-0 max-md:left-0 max-md:z-50 max-md:shadow-xl max-md:transition-transform max-md:duration-200 max-md:ease-out ${
              drawerOpen ? "max-md:translate-x-0" : "max-md:-translate-x-full"
            }`}
          >
            {sidebar}
          </div>
        )}

        <main className="dt-app-main flex min-w-0 flex-1 flex-col overflow-hidden bg-[var(--background)]">
          {!hideChrome && (
            <div data-selection-toolbar className="dt-mobile-toolbar flex h-11 shrink-0 items-center gap-1 border-b border-[var(--border)] px-1 md:hidden">
              <button
                type="button"
                data-liquid-control="icon"
                onClick={() => setDrawerOpen(true)}
                aria-label={t("Open navigation")}
                aria-expanded={drawerOpen}
                className="inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-lg text-[var(--muted-foreground)] transition-colors hover:bg-muted/55 hover:text-[var(--foreground)]"
              >
                <Menu size={18} strokeWidth={1.7} />
              </button>
              <MobileNavigationBackButton pathname={pathname ?? ""} />
              <Link href={homeHref} className="flex min-w-0 items-center gap-2">
                <TarnLogoMark size={20} />
                <span className={compactStudy ? "sr-only" : "font-serif text-[15px] font-semibold tracking-[0.06em] text-[var(--foreground)]"}>
                  {t("Lucern")}
                </span>
              </Link>
              <button
                type="button"
                data-liquid-control="icon"
                onClick={() => triggerStudioPalette("open")}
                aria-label={t("navigation.search")}
                aria-haspopup="dialog"
                className="ml-auto inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-lg text-[var(--muted-foreground)] transition-colors hover:bg-muted/55 hover:text-[var(--foreground)]"
              >
                <Search size={18} strokeWidth={1.7} />
              </button>
              {compactStudy && <ContextFeatureGuide key={pathname} path={pathname ?? '/chat'} inline />}
            </div>
          )}

          {/* The bar and the page share slots: a page header hands its
              actions up into the bar (see PageChrome). */}
          <PageChromeProvider>
            {!hideChrome && pageBar}
            {!hideChrome && !compactStudy && (
              <Suspense fallback={null}><ContextFeatureGuide key={pathname} path={pathname ?? '/chat'} /></Suspense>
            )}
            <div className="min-h-0 flex-1 overflow-hidden">
              <Suspense fallback={<QuietLoading fill />}>
                {children}
              </Suspense>
            </div>
          </PageChromeProvider>
        </main>
      </div>
    </SidebarDrawerContext.Provider>
  );
}
