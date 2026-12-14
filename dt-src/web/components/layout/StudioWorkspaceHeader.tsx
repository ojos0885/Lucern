"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  useEffect,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";
import {
  BookOpen,
  Check,
  ChevronDown,
  Maximize2,
  MessageSquarePlus,
  Minimize2,
  Palette,
  Search,
  SlidersHorizontal,
  X,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { useAuthStatus } from "@/hooks/useAuthStatus";
import { useDevice } from "@/hooks/useDevice";
import { useCapabilityFilter } from "@/features/capabilities/useCapabilityCatalog";
import { usePageSlotRef } from "@/components/layout/PageChrome";
import { FeatureCrumb } from "@/components/layout/LocationCrumbs";
import { NavigationHistoryButtons } from "@/components/layout/NavigationHistoryButtons";
import { locatePage, pageSections } from "@/components/sidebar/page-sections";
import { useWorkspaceChoices } from "@/components/workspaces/useWorkspaceChoices";
import { WorkspaceGlyph } from "@/components/sidebar/WorkspaceMenu";
import { useMenuPopover } from "@/shared/ui/useMenuPopover";
import Tooltip from "@/shared/ui/Tooltip";
import { SHORTCUTS, shortcutKeys } from "@/lib/shortcuts";
import { STUDIO_DOMAINS, studioDomainForPath } from "@/lib/studio-domains";
import { useLabsExtensionsEnabled, useStudyStyleMode } from "@/lib/study-style";
import { isDesktopSingleUserMode } from "@/lib/runtime-surface-policy";
import { useSubjectFocusScope } from "@/hooks/useSubjectFocusScope";
import {
  findStemAtlasSubject,
  STEM_ATLAS_SUBJECTS,
} from "@/features/pedagogy/data/stem-atlas-catalog";
import type { MasteryTopic } from "@/lib/learning-api";
import {
  learningLibrary,
} from "@/lib/learning-library";
import { MASTERY_HOME, masteryTopicRoute } from "@/lib/learning-routes";
import { activeWorkspaceId, scopedUrl } from "@/lib/workspace-scope";
import {
  getServerStudioTaskSnapshot,
  getServerZenModeSnapshot,
  getStudioTaskSnapshot,
  getZenModeSnapshot,
  setZenMode,
  subscribeStudioTaskStatus,
  subscribeZenMode,
  toggleZenMode,
  triggerStudioPalette,
} from "@/lib/studio-chrome";

const LazyWorkspacePopover = dynamic(
  () => import("./StudioHeaderPopovers").then((module) => module.QuickWorkspacePopover),
  { ssr: false },
);

const LazyAppearancePopover = dynamic(
  () => import("./StudioHeaderPopovers").then((module) => module.QuickAppearancePopover),
  { ssr: false },
);

const LazyTopbarSyncStatusPill = dynamic(
  () =>
    import("@/features/sync-status/components/TopbarSyncStatusPill").then(
      (module) => module.TopbarSyncStatusPill,
    ),
  { ssr: false },
);

const LazyFamilyProfileSwitcher = dynamic(
  () =>
    import("@/features/family-profiles/components/FamilyProfileSwitcher").then(
      (module) => module.FamilyProfileSwitcher,
    ),
  { ssr: false },
);

const LazyQuickFeedbackDialog = dynamic(
  () =>
    import("@/components/feedback/QuickFeedbackDialog").then(
      (module) => module.QuickFeedbackDialog,
    ),
  { ssr: false },
);

const OWN_HEADER_PATTERNS = [
  /^\/learning\/reading\/(?!folders\/|materials$)[^/]+/,
  /^\/learning\/watching\//,
  /^\/learning\/video-browser(\/|$)/,
];

function useLocatedFeature(pathname: string) {
  const { t, i18n } = useTranslation();
  const { learningPolicy, enabled: authEnabled } = useAuthStatus();
  const isAvailable = useCapabilityFilter();
  const labsExtensions = useLabsExtensionsEnabled();
  const studyStyle = useStudyStyleMode();
  const hideGeekExtensions = isDesktopSingleUserMode(authEnabled);
  return useMemo(() => {
    const sections = pageSections({
      t,
      zh: (i18n?.language ?? "").startsWith("zh"),
      allowedSurfaces: learningPolicy?.allowedSurfaces ?? null,
      isAvailable,
      labsExtensions,
      studyStyle,
      hideGeekExtensions,
    });
    return locatePage(pathname, sections);
  }, [hideGeekExtensions, i18n?.language, isAvailable, labsExtensions, learningPolicy?.allowedSurfaces, pathname, studyStyle, t]);
}

function HeaderSectionLabel({ pathname }: { pathname: string }) {
  const { t } = useTranslation();
  if (pathname === "/chat" || pathname.startsWith("/chat/")) {
    return (
      <span className="truncate px-1.5 text-[12.5px] font-medium text-[var(--foreground)]">
        {t("Chat")}
      </span>
    );
  }
  if (pathname === "/courses" || pathname.startsWith("/courses/")) {
    return <span className="truncate px-1.5 text-sm font-medium">{t("Courses")}</span>;
  }
  if (pathname.startsWith("/learning/study/")) {
    return <span className="truncate px-1.5 text-sm font-medium">{t("study.enter")}</span>;
  }
  if (pathname.startsWith("/settings")) {
    return <span className="truncate px-1.5 text-[12.5px] font-medium text-[var(--foreground)]">{t("Settings")}</span>;
  }
  if (pathname.startsWith("/help")) {
    return <span className="truncate px-1.5 text-[12.5px] font-medium text-[var(--foreground)]">{t("How to use")}</span>;
  }
  if (pathname === "/profile" || pathname.startsWith("/profile/")) {
    return (
      <span className="truncate px-1.5 text-[12.5px] font-medium text-[var(--foreground)]">
        {t("profile.pageTitle", { defaultValue: "Scholar Profile" })}
      </span>
    );
  }
  if (pathname === "/learning/lab" || pathname.startsWith("/learning/lab/")) {
    return (
      <span className="truncate px-1.5 text-[12.5px] font-medium text-[var(--foreground)]">
        {t("studio.learningLab")}
      </span>
    );
  }
  if (pathname === "/memory" || pathname.startsWith("/memory/")) {
    return (
      <span className="truncate px-1.5 text-[12.5px] font-medium text-[var(--foreground)]">
        {t("v1_1_polish_a.trackA.crumbMemory", { defaultValue: "Memory" })}
      </span>
    );
  }
  if (pathname === "/knowledge-bases" || pathname.startsWith("/knowledge-bases/")) {
    return (
      <span className="truncate px-1.5 text-[12.5px] font-medium text-[var(--foreground)]">
        {t("materialsLibrary.title", { defaultValue: "Materials Library" })}
      </span>
    );
  }
  const domainId = studioDomainForPath(pathname);
  const domain = STUDIO_DOMAINS.find((entry) => entry.id === domainId);
  return domain ? (
    <span className="truncate px-1.5 text-[12.5px] font-medium text-[var(--foreground)]">
      {t(domain.labelKey)}
    </span>
  ) : null;
}

export function StudioWorkspaceHeader() {
  const { t, i18n } = useTranslation();
  const pathname = usePathname() ?? "";
  const router = useRouter();
  const zh = (i18n?.language ?? "").startsWith("zh");
  const { isMobile } = useDevice();
  const instanceRef = usePageSlotRef("instance");
  const metaRef = usePageSlotRef("meta");
  const actionsRef = usePageSlotRef("actions");
  const guideRef = usePageSlotRef("guide");
  const located = useLocatedFeature(pathname);
  const { active, currentName, choices } = useWorkspaceChoices();
  const showWorkspaceSwitcher =
    Boolean(active) || choices.some((c) => Boolean(c.workspace_id));
  const { subjectId, setSubjectId, clearSubject, isScoped } =
    useSubjectFocusScope({ workspaceId: active || undefined });
  const activeSubject = findStemAtlasSubject(subjectId);
  const showSubjectFocus =
    !pathname.startsWith("/settings") && !pathname.startsWith("/help");

  const [wsOpen, setWsOpen] = useState(false);
  const [subjectOpen, setSubjectOpen] = useState(false);
  const jumpSequence = useRef(0);
  const visitContext = useMemo(
    () => ({ workspace: active, pathname, subjectId, subjectOpen }),
    [active, pathname, subjectId, subjectOpen],
  );
  const [pendingVisit, setPendingVisit] = useState<typeof visitContext | null>(null);
  const lookingUp = pendingVisit === visitContext;
  useEffect(() => () => { jumpSequence.current += 1; }, [visitContext]);

  function selectFocus(next?: string) {
    jumpSequence.current += 1;
    if (next) setSubjectId(next);
    else clearSubject();
    setSubjectOpen(false);
    subjectRef.current?.querySelector<HTMLElement>('[aria-haspopup="menu"]')?.focus({ preventScroll: true });
  }

  // A filter never leaves the document. Only the explicit action looks up a course.
  async function visitSubject() {
    if (!activeSubject || lookingUp) return;
    const ticket = ++jumpSequence.current;
    const workspace = active;
    const subject = activeSubject.subjectId;
    const directory = scopedUrl(`${MASTERY_HOME}?subject=${encodeURIComponent(subject)}`, workspace);
    setPendingVisit(visitContext);
    let target = directory;
    try {
      const { items } = await learningLibrary<MasteryTopic>("mastery");
      const existing = items.find(item =>
        item.atlas_subject_id?.trim() === subject &&
        (!item.content_workspace_id || item.content_workspace_id === workspace) &&
        (!item.metadata?.status || item.metadata.status === "active"),
      );
      if (existing?.path_id) {
        target = masteryTopicRoute(existing.path_id, workspace);
      }
    } catch {
      // The directory has its own visible load error and retry action.
      target = directory;
    }
    if (ticket !== jumpSequence.current || activeWorkspaceId() !== workspace) return;
    setPendingVisit(null);
    setSubjectOpen(false);
    router.push(target);
  }

  const [themeOpen, setThemeOpen] = useState(false);
  const [toolsOpen, setToolsOpen] = useState(false);
  const [feedbackOpen, setFeedbackOpen] = useState(false);
  const [activeCompactTool, setActiveCompactTool] = useState<"theme" | null>(null);
  const [scrolledPath, setScrolledPath] = useState(pathname);
  const [scrolled, setScrolled] = useState(false);
  const mainElRef = useRef<HTMLElement | null>(null);
  const scrollRafRef = useRef<number | null>(null);
  const pendingScrollTargetRef = useRef<EventTarget | null>(null);

  if (scrolledPath !== pathname) {
    setScrolledPath(pathname);
    setScrolled(false);
  }
  useEffect(() => {
    const resolveMain = (): HTMLElement | null => {
      if (mainElRef.current && mainElRef.current.isConnected) {
        return mainElRef.current;
      }
      mainElRef.current = document.querySelector<HTMLElement>(".dt-app-main");
      return mainElRef.current;
    };
    resolveMain();

    const commitScrollState = (target: EventTarget | null) => {
      if (target instanceof HTMLElement) {
        const next = target.scrollTop > 0;
        setScrolled((prev) => (prev === next ? prev : next));
      } else if (target === document || target === window) {
        const next = window.scrollY > 0;
        setScrolled((prev) => (prev === next ? prev : next));
      }
    };

    const isValidScrollTarget = (target: EventTarget | null): boolean => {
      if (target === document || target === window) return true;
      if (!(target instanceof HTMLElement)) return false;
      const mainEl = resolveMain();
      if (!mainEl || !mainEl.contains(target)) return false;
      if (target.closest(".dt-popover, [role='menu'], [role='dialog']")) return false;
      return true;
    };

    const onScroll = (event: Event) => {
      const target = event.target;
      if (!isValidScrollTarget(target)) return;
      if (scrollRafRef.current !== null) {
        pendingScrollTargetRef.current = target;
        return;
      }
      commitScrollState(target);
      pendingScrollTargetRef.current = null;
      scrollRafRef.current = window.requestAnimationFrame(() => {
        scrollRafRef.current = null;
        const pending = pendingScrollTargetRef.current;
        if (pending) {
          pendingScrollTargetRef.current = null;
          commitScrollState(pending);
        }
      });
    };

    document.addEventListener("scroll", onScroll, { capture: true, passive: true });
    return () => {
      document.removeEventListener("scroll", onScroll, { capture: true });
      if (scrollRafRef.current !== null) {
        window.cancelAnimationFrame(scrollRafRef.current);
        scrollRafRef.current = null;
      }
    };
  }, []);
  const wsRef = useMenuPopover<HTMLDivElement>(wsOpen, setWsOpen);
  const subjectRef = useMenuPopover<HTMLDivElement>(subjectOpen, setSubjectOpen);
  const themeRef = useMenuPopover<HTMLDivElement>(themeOpen, setThemeOpen);
  const toolsRef = useMenuPopover<HTMLDivElement>(toolsOpen, (open) => {
    setToolsOpen(open);
    if (!open) setActiveCompactTool(null);
  });

  const zenMode = useSyncExternalStore(
    subscribeZenMode,
    getZenModeSnapshot,
    getServerZenModeSnapshot,
  );
  const taskStatus = useSyncExternalStore(
    subscribeStudioTaskStatus,
    getStudioTaskSnapshot,
    getServerStudioTaskSnapshot,
  );

  // Single-layer Esc exits Zen Focus mode when no modal/menu holds Esc.
  useEffect(() => {
    if (!zenMode) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.key !== "Escape") return;
      const openDialog = document.querySelector(
        '[role="dialog"][aria-modal="true"], [role="alertdialog"][aria-modal="true"], [role="menu"]',
      );
      if (openDialog) return;
      setZenMode(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [zenMode]);

  const ownHeader = OWN_HEADER_PATTERNS.some((pattern) => pattern.test(pathname));
  if (isMobile || ownHeader) return null;

  const isChat = pathname === "/chat" || pathname.startsWith("/chat/");
  const exact = located ? located.page.href === pathname : false;
  const searchHint = shortcutKeys(SHORTCUTS.search).join("");

  return (
    <nav
      aria-label={t("navigation.location")}
      data-selection-toolbar
      data-window-drag="true"
      data-exact={exact || undefined}
      data-scrolled={scrolled ? "true" : undefined}
      data-header-layers="2"
      className="dt-page-bar dt-studio-header hidden md:flex"
    >
      {/* Layer 1: Primary Context Row (history + single-ws-aware switcher + breadcrumb + SubjectFocusScope) */}
      <div
        data-header-layer="context"
        className="flex min-w-0 flex-1 items-center gap-1"
      >
        <NavigationHistoryButtons pathname={pathname} />

        {showWorkspaceSwitcher && (
          <>
            <div ref={wsRef} className="relative shrink-0">
              <Tooltip label={currentName} description={t("Workspace")} side="bottom" suppressed={wsOpen}>
                <button
                  data-no-drag="true"
                  type="button"
                  aria-haspopup="menu"
                  aria-expanded={wsOpen}
                  onClick={() => {
                    setThemeOpen(false);
                    setSubjectOpen(false);
                    setWsOpen((open) => !open);
                  }}
                  className="dt-studio-header-btn max-w-[128px] xl:max-w-[168px] border border-border/70 bg-secondary/65 text-[var(--foreground)]"
                >
                  <WorkspaceGlyph name={currentName} general={!active} size={16} />
                  <span className="truncate font-medium">{currentName}</span>
                  <ChevronDown size={13} strokeWidth={1.7} className="shrink-0 opacity-60" aria-hidden="true" />
                </button>
              </Tooltip>
              {wsOpen && <LazyWorkspacePopover onClose={() => setWsOpen(false)} />}
            </div>

            <span aria-hidden="true" className="mx-0.5 h-3.5 w-px shrink-0 bg-[var(--border)]" />
          </>
        )}

        <div
          className="flex min-w-0 flex-1 items-center gap-0.5 overflow-hidden"
        >
          {located && !isChat ? (
            <>
              <FeatureCrumb section={located.section} page={located.page} />
              <div ref={instanceRef} className="dt-page-bar-instance" />
              {exact && <div ref={metaRef} className="dt-page-bar-meta" />}
            </>
          ) : (
            <HeaderSectionLabel pathname={pathname} />
          )}
        </div>

        {showSubjectFocus && (
          <div ref={subjectRef} className="relative ml-1 shrink-0">
            <Tooltip
              label={t("navigation.subjectFocusLabel", { defaultValue: "Subject focus" })}
              side="bottom"
              suppressed={subjectOpen}
            >
              <button
                data-no-drag="true"
                type="button"
                data-testid="header-subject-focus-trigger"
                aria-haspopup="menu"
                aria-expanded={subjectOpen}
                onClick={() => {
                  setWsOpen(false);
                  setThemeOpen(false);
                  setSubjectOpen((open) => !open);
                }}
                className={`dt-studio-header-btn max-w-[160px] border text-[12.5px] ${
                  isScoped
                    ? "border-[var(--primary)] bg-[var(--accent)] font-medium text-[var(--foreground)]"
                    : "border-border/70 bg-secondary/50 text-[var(--muted-foreground)]"
                }`}
              >
                <BookOpen size={13.5} strokeWidth={1.7} className="shrink-0" aria-hidden="true" />
                <span className="truncate">
                  {activeSubject
                    ? zh
                      ? activeSubject.nameZh
                      : activeSubject.nameEn
                    : t("navigation.subjectFocusAll", { defaultValue: "All subjects" })}
                </span>
                <ChevronDown size={12} strokeWidth={1.8} className="shrink-0 opacity-60" aria-hidden="true" />
              </button>
            </Tooltip>
            {subjectOpen && (
              <div
                role="menu"
                data-testid="header-subject-focus-menu"
                data-no-drag="true"
                aria-label={t("navigation.subjectFocusLabel", { defaultValue: "Subject focus" })}
                className="dt-popover left-0 right-auto top-[calc(100%+8px)] bottom-auto w-60 origin-top-left rounded-xl border border-[var(--border)] bg-[var(--popover)] p-1.5 text-[var(--popover-foreground)] shadow-[var(--shadow-raised)]"
              >
                <div className="dt-menu-label flex items-center justify-between gap-2">
                  <span>{t("navigation.subjectFocusLabel", { defaultValue: "Subject focus" })}</span>
                  {isScoped && (
                    <button
                      data-no-drag="true"
                      type="button"
                      data-testid="header-subject-focus-clear"
                      onClick={() => selectFocus()}
                      className="inline-flex min-h-[24px] items-center gap-1 rounded px-1.5 text-[12px] font-medium text-[var(--primary)] hover:bg-[var(--muted)]"
                    >
                      <X size={12} aria-hidden="true" />
                      <span>{t("navigation.subjectFocusClear", { defaultValue: "Clear" })}</span>
                    </button>
                  )}
                </div>
                <button
                  data-no-drag="true"
                  type="button"
                  role="menuitemradio"
                  aria-checked={!isScoped}
                  onClick={() => selectFocus()}
                  className="dt-menu-item min-h-[36px]"
                >
                  <span className="min-w-0 flex-1 truncate">
                    {t("navigation.subjectFocusAll", { defaultValue: "All subjects" })}
                  </span>
                  {!isScoped && <Check size={14} strokeWidth={2} className="shrink-0 text-[var(--primary)]" />}
                </button>
                <div className="dt-menu-divider" />
                <div className="max-h-[260px] overflow-y-auto overscroll-contain">
                  {STEM_ATLAS_SUBJECTS.map((subj) => {
                    const selected = subjectId === subj.subjectId;
                    return (
                      <button
                        key={subj.subjectId}
                        type="button"
                        role="menuitemradio"
                        aria-checked={selected}
                        onClick={() => selectFocus(subj.subjectId)}
                        className="dt-menu-item min-h-[36px]"
                      >
                        <span className="min-w-0 flex-1 truncate">
                          {zh ? subj.nameZh : subj.nameEn}
                        </span>
                        {selected && <Check size={14} strokeWidth={2} className="shrink-0 text-[var(--primary)]" />}
                      </button>
                    );
                  })}
                </div>
                {activeSubject && (
                  <button
                    data-no-drag="true"
                    type="button"
                    role="menuitem"
                    data-testid="header-subject-visit"
                    className="dt-menu-item min-h-11 border-t border-border text-primary"
                    disabled={lookingUp}
                    onClick={() => void visitSubject()}
                  >
                    <BookOpen size={15} aria-hidden />
                    {lookingUp ? t("Loading...") : t("navigation.visitFocusedCourse", {
                      subject: zh ? activeSubject.nameZh : activeSubject.nameEn,
                    })}
                  </button>
                )}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Empty flexible spacer remains draggable in Electron frameless mode */}
      <div className="min-w-2 flex-[0_1_auto]" data-window-drag="true" />

      {/* Layer 2: Secondary Action Strip */}
      <div
        data-header-layer="actions"
        className="flex min-w-0 shrink items-center gap-1"
      >
        {located && !isChat && <div ref={actionsRef} className="dt-page-bar-actions mr-0.5 min-w-0 shrink" />}
        <div ref={guideRef} className="flex shrink-0 items-center gap-0.5" />

        {taskStatus.activeCount > 0 && (
          <Link
            href={
              taskStatus.activeHref ||
              (taskStatus.activeSessionId
                ? `/chat/${encodeURIComponent(taskStatus.activeSessionId)}`
                : "/chat")
            }
            prefetch={false}
            role="status"
            className="inline-flex h-7 items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--secondary)] px-2.5 text-[12px] font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)]"
          >
            <span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-[var(--primary)]" />
            <span className="max-w-[96px] truncate tabular-nums">
              {taskStatus.primaryLabel || t("studio.tasksRunning", { count: taskStatus.activeCount })}
            </span>
          </Link>
        )}

        <LazyTopbarSyncStatusPill />
        <LazyFamilyProfileSwitcher />

        <Tooltip
          label={t("feedback.triggerTooltip", {
            defaultValue: "快捷反馈（支持上传截图，自动归档至仓库 feedback 分支）",
          })}
          side="bottom"
        >
          <button
            data-no-drag="true"
            type="button"
            data-testid="studio-feedback-trigger"
            data-liquid-control="button"
            aria-label={t("feedback.triggerLabel", { defaultValue: "反馈" })}
            aria-haspopup="dialog"
            onClick={() => {
              setWsOpen(false);
              setSubjectOpen(false);
              setThemeOpen(false);
              setToolsOpen(false);
              setFeedbackOpen(true);
            }}
            className="dt-studio-header-btn shrink-0 whitespace-nowrap border border-border/70 bg-secondary/50 px-2.5 text-[var(--foreground-secondary)] hover:border-[var(--primary)] hover:text-[var(--primary)]"
          >
            <MessageSquarePlus size={13.5} strokeWidth={1.75} className="shrink-0" aria-hidden="true" />
            <span className="hidden whitespace-nowrap sm:inline text-[12px] font-medium">
              {t("feedback.triggerLabel", { defaultValue: "反馈" })}
            </span>
          </button>
        </Tooltip>

        <Tooltip label={t("navigation.search")} side="bottom" shortcut={SHORTCUTS.search}>
          <button
            data-no-drag="true"
            type="button"
            data-liquid-control="button"
            data-shortcut-target="palette"
            aria-label={t("navigation.search")}
            aria-haspopup="dialog"
            onClick={() => triggerStudioPalette("open")}
            className="dt-studio-header-btn shrink-0 whitespace-nowrap border border-border/70 bg-secondary/50 px-2.5"
          >
            <Search size={13.5} strokeWidth={1.7} className="shrink-0" aria-hidden="true" />
            <span className="dt-caption hidden whitespace-nowrap 2xl:inline">{t("studio.searchShort")}</span>
            <kbd className="shrink-0 rounded bg-[var(--muted)] px-1 py-0.5 dt-caption font-medium text-[var(--foreground)]">
              {searchHint}
            </kbd>
          </button>
        </Tooltip>

        {zenMode && (
          <Tooltip label={`${t("studio.exitZen")} (${t("Esc")})`} side="bottom">
            <button
              data-no-drag="true"
              type="button"
              data-testid="studio-exit-zen-btn"
              aria-label={t("studio.exitZen")}
              aria-pressed={true}
              onClick={() => setZenMode(false)}
              className="inline-flex h-7 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-[var(--dt-radius-md)] border border-primary/45 bg-[var(--accent)] px-2.5 text-[12.5px] font-medium text-[var(--accent-foreground)] transition-colors hover:border-[var(--primary)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
            >
              <Minimize2 size={13.5} strokeWidth={1.85} aria-hidden="true" />
              <span>{t("studio.exitZenShort", { defaultValue: "Exit focus" })}</span>
              <kbd
                aria-hidden="true"
                className="hidden sm:inline-flex rounded bg-background/80 px-1 py-0.5 dt-caption font-medium uppercase text-[var(--foreground)]"
              >
                {t("Esc")}
              </kbd>
            </button>
          </Tooltip>
        )}

        {/* R73 P3-2: Collapse the ambiance controls into 1 compact menu below xl (or <2xl in Electron frameless mode) to protect the 44px bar & right 144px window controls. */}
        <div
          ref={toolsRef}
          className="relative flex xl:hidden [html[data-desktop-overlay]_&]:flex [html[data-desktop-overlay]_&]:2xl:hidden"
        >
          <Tooltip label={t("Studio tools")} side="bottom" suppressed={toolsOpen}>
            <button
              data-no-drag="true"
              type="button"
              data-testid="studio-tools-compact-trigger"
              data-liquid-control="icon"
              aria-label={t("Studio tools")}
              aria-haspopup="menu"
              aria-expanded={toolsOpen}
              onClick={() => {
                setWsOpen(false);
                setSubjectOpen(false);
                setToolsOpen((open) => {
                  const next = !open;
                  if (!next) setActiveCompactTool(null);
                  return next;
                });
              }}
              className="dt-studio-header-btn relative"
            >
              <SlidersHorizontal size={14.5} strokeWidth={1.7} aria-hidden="true" />
            </button>
          </Tooltip>
          {toolsOpen && activeCompactTool === null && (
            <div
              role="menu"
              data-no-drag="true"
              data-testid="studio-tools-compact-menu"
              className="absolute right-0 top-[calc(100%+6px)] z-50 w-48 rounded-2xl border border-[var(--border)] bg-[var(--popover)] p-1.5 text-[12.5px] text-[var(--popover-foreground)] shadow-xl"
            >
              <button
                data-no-drag="true"
                type="button"
                role="menuitem"
                onClick={() => setActiveCompactTool("theme")}
                className="flex w-full items-center gap-2 rounded-xl px-2.5 py-2 text-left hover:bg-[var(--muted)]"
              >
                <Palette size={14} aria-hidden="true" />
                <span>{t("Theme")}</span>
              </button>
              <button
                data-no-drag="true"
                type="button"
                role="menuitem"
                onClick={() => {
                  toggleZenMode();
                  setToolsOpen(false);
                }}
                className="flex w-full items-center gap-2 rounded-xl px-2.5 py-2 text-left hover:bg-[var(--muted)]"
              >
                {zenMode ? (
                  <Minimize2 size={14} aria-hidden="true" />
                ) : (
                  <Maximize2 size={14} aria-hidden="true" />
                )}
                <span>{zenMode ? t("studio.exitZen") : t("studio.enterZen")}</span>
              </button>
            </div>
          )}
          {toolsOpen && activeCompactTool === "theme" && (
            <LazyAppearancePopover
              onClose={() => {
                setActiveCompactTool(null);
                setToolsOpen(false);
              }}
            />
          )}
        </div>

        <div className="hidden items-center gap-1 xl:flex [html[data-desktop-overlay]_&]:hidden [html[data-desktop-overlay]_&]:2xl:flex">
        <div ref={themeRef} className="relative">
          <Tooltip label={t("Theme")} side="bottom" suppressed={themeOpen}>
            <button
              data-no-drag="true"
              type="button"
              data-liquid-control="icon"
              aria-label={t("Theme")}
              aria-haspopup="menu"
              aria-expanded={themeOpen}
              onClick={() => {
                setWsOpen(false);
                setSubjectOpen(false);
                setThemeOpen((open) => !open);
              }}
              className="dt-studio-header-btn"
            >
              <Palette size={15} strokeWidth={1.7} aria-hidden="true" />
            </button>
          </Tooltip>
          {themeOpen && (
            <LazyAppearancePopover onClose={() => {
              setThemeOpen(false);
              themeRef.current?.querySelector<HTMLElement>('[aria-haspopup="menu"]')?.focus();
            }} />
          )}
        </div>

        {!zenMode && (
          <Tooltip label={t("studio.enterZen")} side="bottom">
            <button
              data-no-drag="true"
              type="button"
              data-liquid-control="icon"
              aria-label={t("studio.enterZen")}
              aria-pressed={false}
              onClick={() => toggleZenMode()}
              className="dt-studio-header-btn"
            >
              <Maximize2 size={14.5} strokeWidth={1.7} aria-hidden="true" />
            </button>
          </Tooltip>
        )}
        </div>
      </div>
      {feedbackOpen ? (
        <LazyQuickFeedbackDialog
          open={feedbackOpen}
          onClose={() => setFeedbackOpen(false)}
        />
      ) : null}
    </nav>
  );
}
