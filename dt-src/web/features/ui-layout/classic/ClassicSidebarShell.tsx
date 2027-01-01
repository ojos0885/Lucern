"use client";

import { controlName } from "@/shared/ui/control-name";
import { displaySessionTitle } from "@/lib/session-title";
import { navigateTask } from "@/lib/workspace-scope";
import dynamic from "next/dynamic";
import Link from "next/link";
import { TarnLogoMark } from "@/components/common/TarnLogoMark";
import { usePathname, useRouter } from "next/navigation";
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type ReactNode,
} from "react";
import * as AppShellCtx from "@/context/AppShellContext";

const useSidebarAppShellPrefs = Object.keys(AppShellCtx).includes(
  "useAppShellPrefs",
)
  ? AppShellCtx.useAppShellPrefs
  : AppShellCtx.useAppShell;
import {
  ChevronsLeft,
  ChevronsRight,
  CircleHelp,
  Lock,
  Plus,
  Search,
  Settings,
  SquarePen,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { useChatWorkspaces } from "@/hooks/useChatWorkspaces";
import { useSidebarDrawer } from "@/components/layout/AppShell";
import { useDevice } from "@/hooks/useDevice";
import type {
  SessionOrganizationPatch,
  SessionSummary,
} from "@/lib/session-api";
import type { MasteryTopicLabel } from "@/lib/learning-api";
import type { ReadingCollectionLabel } from "@/lib/reading-workspace-api";
import type { StudyCourse } from "@/lib/courses-api";
import { useSidebarResize } from "@/hooks/useSidebarResize";
import { useCapabilityAccess } from "@/components/access/CapabilityAccessContext";
import { useAuthStatus } from "@/hooks/useAuthStatus";
import { useModules } from "@/hooks/useModules";
import {
  PRIMARY_NAV,
  PRIMARY_NAV_HREFS,
  isNavActive,
  navVisibleUnderPolicy,
} from "@/components/sidebar/nav-entries";
import Tooltip from "@/shared/ui/Tooltip";

const StudioAccountMenu = dynamic(
  () =>
    import("@/components/sidebar/StudioAccountMenu").then(
      (module) => module.StudioAccountMenu,
    ),
  { ssr: false },
);
import { sessionRoute } from "@/lib/mastery-session";
import { LEARNING_HUB, MASTERY_HOME, PRACTICE_HOME, READING_MATERIALS, WATCHING_HOME } from "@/lib/learning-routes";
import { SHORTCUTS, matchesShortcut } from "@/lib/shortcuts";
import {
  mergeManualOrder,
  readSessionOrder,
  writeSessionOrder,
} from "@/lib/sidebar-layout";
import {
  studioDomainForPath,
  visibleStudioDomains,
  type StudioDomainId,
} from "@/lib/studio-domains";
import { useLabsExtensionsEnabled, useStudyStyleMode } from "@/lib/study-style";
import { isDesktopSingleUserMode } from "@/lib/runtime-surface-policy";
import { subscribePaletteCommand, triggerStudioPalette } from "@/lib/studio-chrome";
import { useUnifiedDueCount } from "@/lib/closed-loop-events";
import type { UiSurfacePreset } from "@/features/pedagogy/model/types";

const SessionList = dynamic(() => import("@/components/SessionList"), {
  ssr: false,
  loading: () => (
    <div aria-hidden="true" className="space-y-1.5 px-2 py-1">
      {[1, 2, 3].map((i) => (
        <div
          key={i}
          className="h-8 rounded-lg border border-[var(--border)] bg-[var(--card)] animate-pulse"
        />
      ))}
    </div>
  ),
});

const OrganizedSessionList = dynamic(
  () => import("@/components/courses/OrganizedSessionList"),
  {
    ssr: false,
    loading: () => (
      <div aria-busy="true" className="space-y-1.5 px-2 py-1">
        {[1, 2, 3].map((i) => (
          <div
            key={i}
            className="h-4 w-3/4 animate-pulse rounded bg-muted/40"
          />
        ))}
      </div>
    ),
  },
);

function PaletteLoading() {
  const { t } = useTranslation();
  return (
    <div data-testid="palette-loading" role="status" aria-busy="true"
      className="fixed left-1/2 top-20 z-modal -translate-x-1/2 rounded-xl border bg-popover px-6 py-3 text-sm text-popover-foreground shadow-md">
      {t("navigation.search")} · {t("Loading…")}
    </div>
  );
}

const CommandPalette = dynamic(
  () =>
    import("@/components/sidebar/CommandPalette").then(
      (module) => module.CommandPalette,
    ),
  { ssr: false, loading: PaletteLoading },
);

const EXACT_OVERVIEW_HREFS = new Set<string>(["/chat", LEARNING_HUB]);

function isEntryActive(pathname: string, href: string): boolean {
  if (EXACT_OVERVIEW_HREFS.has(href)) {
    return pathname === href || (href === LEARNING_HUB && pathname === `${LEARNING_HUB}/new`);
  }
  if (href === READING_MATERIALS) {
    return (
      (pathname === `${LEARNING_HUB}/reading` ||
        pathname.startsWith(`${LEARNING_HUB}/reading/`)) &&
      !pathname.startsWith(WATCHING_HOME)
    );
  }
  return isNavActive(pathname, href);
}

export interface SidebarShellProps {
  bodySlot?: (collapsed: boolean) => ReactNode;
  sessions?: SessionSummary[];
  activeSessionId?: string | null;
  liveSessionIds?: ReadonlySet<string>;
  loadingSessions?: boolean;
  loadingMoreSessions?: boolean;
  onLoadMoreSessions?: () => void;
  showSessions?: boolean;
  onNewChat?: () => void;
  onNewWorkspaceChat?: (workspaceId: string) => void;
  workspaceRefreshToken?: number;
  onSelectSession?: (sessionId: string, row?: SessionSummary) => void | Promise<void>;
  onRenameSession?: (sessionId: string, title: string) => void | Promise<void>;
  onDeleteSession?: (sessionId: string) => void | Promise<void>;
  onBatchDelete?: (sessionIds: string[]) => Promise<{
    deleted: number;
    missing: number;
    failed: number;
    failed_ids?: string[];
  }>;
  courses?: StudyCourse[];
  masteryTopics?: MasteryTopicLabel[];
  readingCollections?: ReadingCollectionLabel[];
  onOrganizeSession?: (
    sessionId: string,
    patch: SessionOrganizationPatch,
  ) => void | Promise<void>;
  footerSlot?: ReactNode | ((collapsed: boolean) => ReactNode);
}

export function ClassicSidebarShell({
  bodySlot,
  sessions = [],
  activeSessionId = null,
  liveSessionIds,
  loadingSessions = false,
  loadingMoreSessions = false,
  onLoadMoreSessions,
  showSessions = false,
  onNewChat,
  onNewWorkspaceChat,
  onSelectSession,
  onRenameSession,
  onDeleteSession,
  onBatchDelete,
  masteryTopics = [],
  readingCollections = [],
  onOrganizeSession,
  footerSlot,
}: SidebarShellProps) {
  const pathname = usePathname() ?? "/";
  const router = useRouter();
  const { t } = useTranslation();
  const {
    sidebarCollapsed,
    sidebarCollapsedPreference,
    setSidebarCollapsed: setCollapsed,
  } = useSidebarAppShellPrefs() as {
    sidebarCollapsed: boolean;
    sidebarCollapsedPreference?: boolean | null;
    setSidebarCollapsed: (collapsed: boolean) => void;
  };
  const { isMobile } = useDevice();
  const drawer = useSidebarDrawer();
  const recentsScrollRef = useRef<HTMLDivElement>(null);
  const { workspaces } = useChatWorkspaces();
  const { has: hasCapability } = useCapabilityAccess();
  const { learningPolicy, enabled: authEnabled } = useAuthStatus();
  const modules = useModules();
  const unifiedDueCount = useUnifiedDueCount();

  const [viewportBelow1280, setViewportBelow1280] = useState(false);
  useEffect(() => {
    if (typeof window === "undefined") return;
    const syncViewport = () => setViewportBelow1280(window.innerWidth < 1280);
    syncViewport();
    window.addEventListener("resize", syncViewport);
    return () => window.removeEventListener("resize", syncViewport);
  }, []);

  const isReadingWorkspaceRoute =
    pathname.startsWith("/learning/reading/") &&
    !pathname.startsWith("/learning/reading/materials") &&
    !pathname.startsWith("/learning/reading/folders");
  const [readingExpandedPath, setReadingExpandedPath] = useState<string | null>(null);

  const [paletteOpen, setPaletteOpen] = useState(false);
  const [paletteQuery, setPaletteQuery] = useState("");
  useEffect(() => {
    if (bodySlot || pathname !== "/search") {
      setPaletteQuery("");
      return;
    }
    const query = new URLSearchParams(window.location.search).get("q");
    setPaletteQuery((query ?? "").trim().slice(0, 200));
    setPaletteOpen(true);
  }, [bodySlot, pathname]);
  const [paletteLoaded, setPaletteLoaded] = useState(false);
  if (paletteOpen && !paletteLoaded) {
    setPaletteLoaded(true);
  }
  const [trackedPath, setTrackedPath] = useState(pathname);
  const [domainSelection, setDomainSelection] = useState<StudioDomainId>(() =>
    studioDomainForPath(pathname),
  );
  if (trackedPath !== pathname) {
    setTrackedPath(pathname);
    setDomainSelection(studioDomainForPath(pathname));
  }

  useEffect(() => {
    if (typeof window !== "undefined") {
      window.dispatchEvent(new CustomEvent("dt:route-change"));
    }
  }, [pathname]);

  const studyStyle = useStudyStyleMode();
  const labsExtensions = useLabsExtensionsEnabled();
  const hideGeekExtensions = isDesktopSingleUserMode(authEnabled);
  const [surfaceFlags, setSurfaceFlags] = useState<{
    effectiveUiPreset: UiSurfacePreset;
  }>({ effectiveUiPreset: "exam_prep" });

  useEffect(() => {
    let active = true;
    let unsubscribe: (() => void) | undefined;
    void import("@/features/pedagogy/store/cognitive-profile-store").then((store) => {
      if (!active) return;
      const sync = () => {
        if (active) setSurfaceFlags(store.getEffectiveSurfaceFlags());
      };
      sync();
      unsubscribe = store.subscribeLearningProfile(sync);
      if (!store.hasAttemptedLearningProfile()) {
        void store.refreshLearningProfile();
      }
    });
    return () => {
      active = false;
      unsubscribe?.();
    };
  }, []);

  const { effectiveUiPreset } = surfaceFlags;
  const showDueBadge = effectiveUiPreset === "exam_prep";
  const domains = useMemo(
    () =>
      visibleStudioDomains({
        allowedSurfaces: learningPolicy?.allowedSurfaces ?? null,
        isModuleAvailable: (route) => modules.available(route),
        studyStyle,
        labsExtensions,
        hideGeekExtensions,
        uiSurfacePreset: effectiveUiPreset,
      }),
    [
      effectiveUiPreset,
      hideGeekExtensions,
      labsExtensions,
      learningPolicy?.allowedSurfaces,
      modules,
      studyStyle,
    ],
  );

  const activeDomain =
    domains.find((item) => item.id === domainSelection) ??
    domains[0] ??
    null;

  const closeDrawerOnNav = (event: React.MouseEvent) => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.button === 1)
      return;
    drawer?.close();
  };

  const renderedAccountFooter =
    typeof footerSlot === "function" ? footerSlot(false) : footerSlot;

  const [sessionOrder, setSessionOrder] = useState<string[]>([]);
  const sessionOrderRef = useRef<string[]>([]);

  useEffect(() => {
    const stored = readSessionOrder();
    sessionOrderRef.current = stored;
    setSessionOrder(stored);
  }, []);

  const handleReorderSessions = useCallback((nextIds: string[]) => {
    const merged = mergeManualOrder(sessionOrderRef.current, nextIds);
    sessionOrderRef.current = merged;
    setSessionOrder(merged);
    writeSessionOrder(merged);
  }, []);

  const handleResetSessionOrder = useCallback(() => {
    sessionOrderRef.current = [];
    setSessionOrder([]);
    writeSessionOrder([]);
  }, []);

  const startNewChat = useCallback(() => {
    drawer?.close();
    onNewChat?.();
    navigateTask("/chat", router.push);
  }, [drawer, onNewChat, router]);

  const handleHomeClick = (event: React.MouseEvent) => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.button === 1)
      return;
    event.preventDefault();
    startNewChat();
  };

  // R73 P3-1 / live-fix: Subscribe to global ⌘K commands across ALL workspace routes,
  // including /chat (unified CommandPalette owns ⌘K everywhere).
  useEffect(() => {
    if (bodySlot) return;
    const unsubscribe = subscribePaletteCommand((action) => {
      if (action === "open") setPaletteOpen(true);
      else if (action === "close") setPaletteOpen(false);
      else setPaletteOpen((current) => !current);
    });
    const onKeyDown = (event: globalThis.KeyboardEvent) => {
      if (event.isComposing || event.keyCode === 229 || event.defaultPrevented) return;
      if (matchesShortcut(event, SHORTCUTS.search)) {
        event.preventDefault();
        setPaletteOpen((current) => !current);
      } else if (matchesShortcut(event, SHORTCUTS.newChat)) {
        event.preventDefault();
        startNewChat();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      unsubscribe();
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [bodySlot, startNewChat]);

  const visibleSessions = useMemo(
    () =>
      sessions.filter(
        (session) =>
          !session.preferences?.archived &&
          !session.preferences?.parent_session_id,
      ),
    [sessions],
  );

  const [domainLimit, setDomainLimit] = useState(12);
  useEffect(() => setDomainLimit(12), [activeDomain?.id]);
  const domainSessions = useMemo(() => {
    if (!activeDomain || activeDomain.id === "reading") return visibleSessions;
    return visibleSessions
      .filter((session) => {
        const route = sessionRoute(session).split("?")[0];
        return studioDomainForPath(route) === activeDomain.id;
      });
  }, [activeDomain, visibleSessions]);
  const moreInDomain = activeDomain?.id !== "reading" && domainSessions.length > domainLimit;

  const selectSessionRow = (session: SessionSummary) => {
    drawer?.close();
    return onSelectSession?.(session.session_id, session);
  };

  const runningSessions = useMemo(() => {
    if (!liveSessionIds || liveSessionIds.size === 0) return [];
    return sessions.filter((session) => liveSessionIds.has(session.session_id));
  }, [liveSessionIds, sessions]);
  const runningCount = liveSessionIds?.size ?? 0;

  const hoverPrefetchTimerRef = useRef<number | null>(null);
  const hoverPrefetchAbortRef = useRef<AbortController | null>(null);
  const prefetchedSummaryAtRef = useRef<Map<string, number>>(new Map());

  useEffect(() => {
    return () => {
      if (hoverPrefetchTimerRef.current !== null) {
        window.clearTimeout(hoverPrefetchTimerRef.current);
        hoverPrefetchTimerRef.current = null;
      }
      hoverPrefetchAbortRef.current?.abort();
      hoverPrefetchAbortRef.current = null;
    };
  }, []);

  const prewarmNavTarget = useCallback(
    (href: string) => {
      router.prefetch?.(href);
      if (typeof window === "undefined") return;
      if (hoverPrefetchTimerRef.current !== null) {
        window.clearTimeout(hoverPrefetchTimerRef.current);
        hoverPrefetchTimerRef.current = null;
      }
      hoverPrefetchAbortRef.current?.abort();
      const controller = new AbortController();
      hoverPrefetchAbortRef.current = controller;

      const lastWarmed = prefetchedSummaryAtRef.current.get(href) ?? 0;
      if (Date.now() - lastWarmed < 30_000) return;

      hoverPrefetchTimerRef.current = window.setTimeout(() => {
        hoverPrefetchTimerRef.current = null;
        if (controller.signal.aborted) return;
        prefetchedSummaryAtRef.current.set(href, Date.now());
        if (href === MASTERY_HOME) {
          void import("@/lib/learning-library")
            .then((mod) => {
              if (!controller.signal.aborted) return mod.learningLibrary("mastery");
              return undefined;
            })
            .catch(() => undefined);
        } else if (href === READING_MATERIALS) {
          void import("@/lib/learning-library")
            .then((mod) => {
              if (!controller.signal.aborted) return mod.learningLibrary("reading", { limit: 1 });
              return undefined;
            })
            .catch(() => undefined);
        } else if (href === PRACTICE_HOME) {
          void import("@/features/review/transport/review-workbench-api")
            .then((mod) => {
              if (!controller.signal.aborted) return mod.getSubjectsOverview();
              return undefined;
            })
            .catch(() => undefined);
        } else if (href === "/notebooks") {
          void import("@/lib/notebook-api")
            .then((mod) => {
              if (!controller.signal.aborted) return mod.listNotebooks();
              return undefined;
            })
            .catch(() => undefined);
        } else if (href === "/chat") {
          void import("@/lib/learning-library")
            .then((mod) => {
              if (!controller.signal.aborted) return mod.learningLibrary("books");
              return undefined;
            })
            .catch(() => undefined);
        }
      }, 120);
    },
    [router],
  );

  useEffect(() => {
    if (typeof window === "undefined" || typeof router?.prefetch !== "function") {
      return;
    }
    const prefetchAll = () => {
      for (const href of PRIMARY_NAV_HREFS) {
        router.prefetch(href);
      }
    };
    const win = window as Window & {
      requestIdleCallback?: (cb: () => void, opts?: { timeout: number }) => number;
      cancelIdleCallback?: (id: number) => void;
    };
    if (typeof win.requestIdleCallback === "function") {
      const id = win.requestIdleCallback(prefetchAll, { timeout: 1200 });
      return () => win.cancelIdleCallback?.(id);
    }
    const timer = window.setTimeout(prefetchAll, 800);
    return () => window.clearTimeout(timer);
  }, [router]);

  const allowedSurfaces = learningPolicy?.allowedSurfaces ?? null;
  const surfaceAllowed = (surface: string) =>
    allowedSurfaces === null || allowedSurfaces.includes(surface);

  const primaryRailItems = useMemo(
    () =>
      PRIMARY_NAV.filter((entry) => {
        if (!navVisibleUnderPolicy(entry.href, allowedSurfaces)) return false;
        if (
          (entry.href === MASTERY_HOME || entry.href === PRACTICE_HOME) &&
          !modules.available(entry.href)
        ) {
          return false;
        }
        return true;
      }).map((entry) => {
        const active =
          entry.href === "/chat"
            ? pathname === "/chat" || pathname.startsWith("/chat/")
            : entry.href === MASTERY_HOME
              ? isNavActive(pathname, MASTERY_HOME) ||
                isNavActive(pathname, `${LEARNING_HUB}/study`) ||
                isNavActive(pathname, "/courses") ||
                pathname === LEARNING_HUB ||
                pathname === `${LEARNING_HUB}/new`
              : entry.href === READING_MATERIALS
                ? isEntryActive(pathname, READING_MATERIALS)
                : entry.href === "/notebooks"
                  ? isNavActive(pathname, "/notebooks") ||
                    isNavActive(pathname, "/co-writer")
                  : isNavActive(pathname, entry.href);
        return {
          id: entry.href,
          href: entry.href,
          domain: entry.domain ?? studioDomainForPath(entry.href),
          icon: entry.icon,
          label: t(entry.labelKey, { defaultValue: entry.label }),
          ariaLabel: t(entry.ariaLabelKey ?? entry.labelKey, {
            defaultValue: entry.fullLabel ?? entry.label,
          }),
          testId: entry.testId,
          dueBadge:
            entry.dueBadgeAnchor && showDueBadge && unifiedDueCount > 0
              ? unifiedDueCount
              : 0,
          active,
        };
      }),
    [allowedSurfaces, modules, pathname, showDueBadge, t, unifiedDueCount],
  );

  const subnavEntries = useMemo(() => {
    if (!activeDomain) return [];
    const entries = [...activeDomain.visibleEntries];
    if (
      activeDomain.id === "practice" &&
      surfaceAllowed("chat") &&
      modules.available(MASTERY_HOME) &&
      !entries.some((entry) => entry.href === MASTERY_HOME)
    ) {
      entries.push({
        href: MASTERY_HOME,
        labelKey: "Mastery Path",
        surfaces: ["chat"],
        moduleRoute: MASTERY_HOME,
      });
    }
    if (
      labsExtensions &&
      activeDomain.id === "practice" &&
      surfaceAllowed("chat") &&
      !entries.some((entry) => entry.href === LEARNING_HUB)
    ) {
      entries.unshift({
        href: LEARNING_HUB,
        labelKey: "studio.cockpit",
        surfaces: ["chat"],
        labsOnly: true,
      });
    }
    return entries;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeDomain, allowedSurfaces, labsExtensions, modules]);

  const hasReadingSessions =
    Boolean(showSessions && onSelectSession && onRenameSession && onDeleteSession) &&
    activeDomain?.id === "reading" &&
    (loadingSessions || visibleSessions.length > 0 || Boolean(onLoadMoreSessions));
  const hasDomainSessions =
    Boolean(showSessions && onSelectSession && onRenameSession && onDeleteSession) &&
    Boolean(activeDomain && activeDomain.id !== "reading") &&
    (domainSessions.length > 0 || Boolean(onLoadMoreSessions));
  const hasDynamicDrawerItems =
    Boolean(bodySlot) || runningCount > 0 || hasReadingSessions || hasDomainSessions;
  const drawerThinAndStatic = subnavEntries.length <= 2 && !hasDynamicDrawerItems;

  const hasExplicitCollapsedPref =
    sidebarCollapsedPreference !== undefined
      ? sidebarCollapsedPreference !== null
      : false;
  const autoCollapsed =
    sidebarCollapsedPreference === null &&
    !isMobile &&
    !isReadingWorkspaceRoute &&
    (viewportBelow1280 || drawerThinAndStatic);
  const resolvedCollapsed =
    sidebarCollapsedPreference !== undefined
      ? (sidebarCollapsedPreference ?? autoCollapsed)
      : sidebarCollapsed;
  const collapsed = resolvedCollapsed && !isMobile;
  const readingAutoPreCollapse =
    isReadingWorkspaceRoute &&
    !collapsed &&
    !isMobile &&
    !hasExplicitCollapsedPref &&
    readingExpandedPath !== pathname;
  const visuallyCollapsed = collapsed || readingAutoPreCollapse;
  const resize = useSidebarResize(collapsed || isMobile, 240);

  const palette =
    !bodySlot && (paletteOpen || paletteLoaded) ? (
      <CommandPalette
        open={paletteOpen}
        initialQuery={paletteQuery}
        onClose={() => setPaletteOpen(false)}
        allowedSurfaces={learningPolicy?.allowedSurfaces ?? null}
        sessions={sessions}
        onSelectSession={onSelectSession}
        onNewChat={startNewChat}
      />
    ) : null;

  const helpLabel = t("b2b.nav.help", { defaultValue: "Help" });
  const asideWidth = collapsed
    ? undefined
    : ({
        "--sidebar-width": `${68 + resize.width}px`,
      } as CSSProperties);

  return (
    <aside
      style={asideWidth}
      className={`dt-studio-aside relative flex h-full shrink-0 ${
        readingAutoPreCollapse ? "" : "transition-[width] duration-150 "
      }${
        collapsed
          ? "w-[68px]"
          : readingAutoPreCollapse
            ? "w-[var(--sidebar-width,308px)] max-w-[45vw] md:!w-[68px] max-md:w-[300px] max-md:max-w-[88vw]"
            : "w-[var(--sidebar-width)] max-w-[45vw] max-md:w-[300px] max-md:max-w-[88vw]"
      }`}
    >
      {/* Layer 1: 68px Fixed Domain Icon Rail with micro-labels */}
      <div className="dt-studio-rail">
        <Tooltip label="Lucern" side="right">
          <Link
            href="/"
            onClick={closeDrawerOnNav}
            aria-label={t("Home")}
            className="dt-studio-rail-btn mb-1"
          >
            <TarnLogoMark size={22} />
          </Link>
        </Tooltip>

        {!isMobile && (
          <Tooltip
            label={visuallyCollapsed ? t("Expand sidebar") : t("Collapse sidebar")}
            side="right"
          >
            <button
              type="button"
              onClick={() => {
                if (visuallyCollapsed && isReadingWorkspaceRoute) {
                  setReadingExpandedPath(pathname);
                } else if (!visuallyCollapsed && isReadingWorkspaceRoute) {
                  setReadingExpandedPath(null);
                }
                setCollapsed(!visuallyCollapsed);
              }}
              aria-label={visuallyCollapsed ? t("Expand sidebar") : t("Collapse sidebar")}
              aria-expanded={!visuallyCollapsed}
              className="dt-studio-rail-btn mb-1.5 max-md:hidden"
            >
              {visuallyCollapsed ? (
                <ChevronsRight size={16} strokeWidth={1.7} aria-hidden="true" />
              ) : (
                <ChevronsLeft size={16} strokeWidth={1.7} aria-hidden="true" />
              )}
            </button>
          </Tooltip>
        )}

        <div
          aria-hidden="true"
          className="mb-2 h-px w-7 bg-border/80"
        />

        <nav
          aria-label={t("navigation.categories")}
          className="flex flex-col items-center gap-1"
        >
          {primaryRailItems.map((item) => {
            const Icon = item.icon;
            return (
              <Tooltip
                key={item.id}
                label={item.ariaLabel}
                side="right"
              >
                <Link
                  href={item.href}
                  aria-label={controlName(item.label, item.ariaLabel)}
                  aria-current={item.active ? "page" : undefined}
                  data-testid={item.testId}
                  onPointerEnter={() => prewarmNavTarget(item.href)}
                  onFocus={() => prewarmNavTarget(item.href)}
                  onClick={(event) => {
                    setDomainSelection(item.domain);
                    closeDrawerOnNav(event);
                  }}
                  className={`dt-studio-rail-btn dt-studio-rail-btn--labeled relative ${
                    item.active ? "is-active" : ""
                  }`}
                >
                  <Icon
                    size={17}
                    strokeWidth={1.75}
                    aria-hidden="true"
                  />
                  <span className="dt-studio-rail-label">{item.label}</span>
                  {item.dueBadge && item.dueBadge > 0 ? (
                    <span
                      data-testid="sidebar-practice-due-badge"
                      className="absolute right-0.5 top-0.5 inline-flex min-w-[16px] items-center justify-center rounded-md bg-[var(--primary)] px-1 text-[12px] font-semibold leading-4 tabular-nums text-[var(--primary-foreground)]"
                    >
                      {item.dueBadge > 99 ? "99+" : item.dueBadge}
                    </span>
                  ) : null}
                </Link>
              </Tooltip>
            );
          })}
        </nav>

        <div className="min-h-4 flex-1" />

        {/* Bottom Utility & Account Zone: Search (⌘K), Settings, Help, Account */}
        <div className="flex flex-col items-center gap-1 pt-2">
          <div
            aria-hidden="true"
            className="mb-1 h-px w-7 bg-border/80"
          />
          <Tooltip
            label={t("navigation.search")}
            side="right"
            shortcut={SHORTCUTS.search}
          >
            <button
              type="button"
              onClick={() => {
                if (bodySlot) triggerStudioPalette("open");
                else setPaletteOpen(true);
              }}
              aria-expanded={bodySlot ? undefined : paletteOpen}
              aria-label={t("navigation.search")}
              aria-haspopup="dialog"
              className="dt-studio-rail-btn dt-studio-rail-btn--labeled"
            >
              <Search size={16} strokeWidth={1.6} aria-hidden="true" />
              <span className="dt-studio-rail-label">
                {t("b2b.nav.searchShortcut", { defaultValue: "Search" })}
              </span>
            </button>
          </Tooltip>
          <Tooltip label={t("Settings")} side="right">
            <Link
              href="/settings"
              onMouseEnter={() => router.prefetch?.("/settings")}
              onClick={closeDrawerOnNav}
              aria-label={t("Settings")}
              className={`dt-studio-rail-btn dt-studio-rail-btn--labeled ${
                isNavActive(pathname, "/settings") ? "is-active" : ""
              }`}
            >
              <Settings size={16} strokeWidth={1.6} aria-hidden="true" />
              <span className="dt-studio-rail-label">
                {t("b2b.nav.settings", { defaultValue: "Settings" })}
              </span>
            </Link>
          </Tooltip>
          <Tooltip label={t("How to use")} side="right">
            <Link
              href="/help"
              onMouseEnter={() => router.prefetch?.("/help")}
              onClick={closeDrawerOnNav}
              aria-label={controlName(helpLabel, t("How to use"))}
              className={`dt-studio-rail-btn dt-studio-rail-btn--labeled ${
                isNavActive(pathname, "/help") ? "is-active" : ""
              }`}
            >
              <CircleHelp size={16} strokeWidth={1.6} aria-hidden="true" />
              <span className="dt-studio-rail-label">
                {helpLabel}
              </span>
            </Link>
          </Tooltip>
          <StudioAccountMenu
            footerSlot={renderedAccountFooter}
            onNavigate={() => drawer?.close()}
          />
        </div>
      </div>

      {/* Layer 2: Collapsible / Resizable Context Panel */}
      {!collapsed && (
        <div className={`dt-studio-panel${readingAutoPreCollapse ? " md:hidden" : ""}`}>
          {bodySlot ? (
            <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain p-2">
              {bodySlot(false)}
            </div>
          ) : (
            <>
              <div className="flex h-11 shrink-0 items-center justify-between gap-2 border-b border-border/65 px-3">
                <span className="min-w-0 truncate text-[12.5px] font-semibold tracking-[-0.01em] text-[var(--foreground)]">
                  {activeDomain ? t(activeDomain.labelKey) : "Lucern"}
                </span>
                {activeDomain &&
                  (activeDomain.id === "reading" ? (
                    <Tooltip label={t("navigation.newChat")} side="bottom">
                      <Link
                        href="/chat"
                        onMouseEnter={() => router.prefetch?.("/chat")}
                        onClick={handleHomeClick}
                        aria-label={t("navigation.newChat")}
                        className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-[var(--muted-foreground)] transition-colors hover:bg-background/70 hover:text-[var(--foreground)] max-md:h-10 max-md:w-10"
                      >
                        <SquarePen size={15} strokeWidth={1.7} aria-hidden="true" />
                      </Link>
                    </Tooltip>
                  ) : (
                    <Tooltip label={t(activeDomain.actionLabelKey)} side="bottom">
                      <Link
                        href={activeDomain.actionHref}
                        onMouseEnter={() => router.prefetch?.(activeDomain.actionHref)}
                        onClick={closeDrawerOnNav}
                        aria-label={t(activeDomain.actionLabelKey)}
                        className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-[var(--muted-foreground)] transition-colors hover:bg-background/70 hover:text-[var(--foreground)] max-md:h-10 max-md:w-10"
                      >
                        <Plus size={15} strokeWidth={1.8} aria-hidden="true" />
                      </Link>
                    </Tooltip>
                  ))}
              </div>

              {runningCount > 0 && (
                <button
                  type="button"
                  data-testid="sidebar-live-tasks-row"
                  aria-live="polite"
                  onClick={() => {
                    const first = runningSessions[0];
                    if (first) {
                      drawer?.close();
                      if (onSelectSession) void onSelectSession(first.session_id, first);
                      else navigateTask(sessionRoute(first), router.push);
                    }
                  }}
                  className="mx-2 mt-2 flex items-center gap-2 rounded-[var(--dt-radius-md)] border border-border/65 bg-card/80 px-2.5 py-1.5 text-left text-[12.5px] text-[var(--foreground)] transition-colors hover:bg-muted/70"
                >
                  <span aria-hidden="true" className="h-1.5 w-1.5 shrink-0 rounded-full bg-[var(--primary)]" />
                  <span className="min-w-0 flex-1 truncate">
                    {displaySessionTitle(
                      runningSessions[0]?.title,
                      t("studio.tasksRunning", { count: runningCount }),
                    )}
                  </span>
                  {runningCount > 1 && (
                    <span className="shrink-0 text-[12px] tabular-nums text-[var(--muted-foreground)]">
                      {runningCount}
                    </span>
                  )}
                </button>
              )}

              <div
                ref={recentsScrollRef}
                className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-2 py-2"
              >
                {activeDomain && (
                  <nav
                    aria-label={t(activeDomain.labelKey)}
                    className="space-y-0.5"
                  >
                    {subnavEntries.map((entry) => {
                      const active = isEntryActive(pathname, entry.href);
                      const locked =
                        entry.requires ? !hasCapability(entry.requires) : false;
                      return (
                        <Link
                          key={entry.href}
                          href={entry.href}
                          onMouseEnter={() => router.prefetch?.(entry.href)}
                          onClick={
                            entry.href === "/chat"
                              ? handleHomeClick
                              : closeDrawerOnNav
                          }
                          aria-current={active ? "page" : undefined}
                          className="dt-studio-subnav-link"
                        >
                          <span className="min-w-0 flex-1 truncate">
                            {t(entry.labelKey)}
                          </span>
                          {entry.href === "/learning/practice" && showDueBadge && unifiedDueCount > 0 && (
                            <span
                              data-testid="sidebar-practice-subnav-due-badge"
                              className="inline-flex min-w-[18px] shrink-0 items-center justify-center rounded-md bg-primary/15 px-1.5 py-0.5 text-[12px] font-semibold tabular-nums text-[var(--primary)]"
                            >
                              {unifiedDueCount > 99 ? "99+" : unifiedDueCount}
                            </span>
                          )}
                          {locked && (
                            <Lock
                              size={12}
                              aria-label={t("Requires model access")}
                              className="shrink-0 opacity-55"
                            />
                          )}
                        </Link>
                      );
                    })}
                  </nav>
                )}

                {showSessions &&
                  onSelectSession &&
                  onRenameSession &&
                  onDeleteSession &&
                  activeDomain?.id === "reading" && (
                    <section className="mt-3 border-t border-border/60 pt-2.5">
                      {!onOrganizeSession && (
                        <div className="mb-1.5 px-2 text-[12.5px] font-medium text-[var(--muted-foreground)]">
                          {t("Recent")}
                        </div>
                      )}
                      {loadingSessions ? (
                        <SessionList
                          sessions={[]}
                          activeSessionId={activeSessionId}
                          loading
                          onSelect={onSelectSession}
                          onRename={onRenameSession}
                          onDelete={onDeleteSession}
                          compact
                        />
                      ) : onOrganizeSession ? (
                        <OrganizedSessionList
                          sessions={visibleSessions}
                          courses={[]}
                          workspaces={workspaces}
                          groupWorkspaces
                          onNewWorkspaceChat={onNewWorkspaceChat}
                          masteryTopics={masteryTopics}
                          readingCollections={readingCollections}
                          activeSessionId={activeSessionId}
                          liveSessionIds={liveSessionIds}
                          manualOrder={sessionOrder}
                          onReorder={handleReorderSessions}
                          onResetOrder={handleResetSessionOrder}
                          scrollRef={recentsScrollRef}
                          onSelect={onSelectSession}
                          onSelectRow={selectSessionRow}
                          onRename={onRenameSession}
                          onDelete={onDeleteSession}
                          onOrganize={onOrganizeSession}
                          onBatchDelete={onBatchDelete}
                        />
                      ) : (
                        <SessionList
                          sessions={visibleSessions}
                          activeSessionId={activeSessionId}
                          onSelect={onSelectSession}
                          onSelectRow={selectSessionRow}
                          onRename={onRenameSession}
                          onDelete={onDeleteSession}
                          compact
                        />
                      )}
                    </section>
                  )}

                {showSessions &&
                  onSelectSession &&
                  onRenameSession &&
                  onDeleteSession &&
                  activeDomain &&
                  activeDomain.id !== "reading" &&
                  domainSessions.length > 0 && (
                    <section className="mt-3 border-t border-border/60 pt-2.5">
                      <div className="mb-1.5 px-2 text-[12.5px] font-medium text-[var(--muted-foreground)]">
                        {t("Recent")}
                      </div>
                      <SessionList
                        sessions={domainSessions.slice(0, domainLimit)}
                        masteryTopics={masteryTopics}
                        activeSessionId={activeSessionId}
                        onSelect={onSelectSession}
                        onSelectRow={selectSessionRow}
                        onRename={onRenameSession}
                        onDelete={onDeleteSession}
                        compact
                      />
                    </section>
                  )}
                {showSessions && activeDomain && (moreInDomain || onLoadMoreSessions) && (
                    <button
                      type="button"
                      className="w-full px-2 py-2 text-sm text-muted-foreground hover:text-foreground"
                      disabled={loadingMoreSessions}
                      onClick={() => {
                        if (activeDomain.id !== "reading") setDomainLimit(value => value + 12);
                        if (!moreInDomain) onLoadMoreSessions?.();
                      }}
                    >
                      {t(loadingMoreSessions ? "Loading..." : "Load more")}
                    </button>
                  )}
              </div>
            </>
          )}
        </div>
      )}

      {!collapsed && !isMobile && (
        <div
          role="separator"
          aria-label={t("Resize sidebar")}
          aria-orientation="vertical"
          aria-valuemin={resize.min}
          aria-valuemax={resize.max}
          aria-valuenow={resize.width}
          tabIndex={0}
          {...resize.handleProps}
          className="group/resize absolute inset-y-0 -right-1 z-30 w-2 touch-none cursor-col-resize outline-none max-md:hidden"
        >
          <div
            className={`mx-auto h-full w-0.5 transition-colors group-hover/resize:bg-[var(--ring)] group-focus-visible/resize:bg-[var(--ring)] ${
              resize.resizing ? "bg-[var(--ring)]" : "bg-transparent"
            }`}
          />
        </div>
      )}

      {palette}
    </aside>
  );
}
