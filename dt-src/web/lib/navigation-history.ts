import { browserStorage } from "@/shared/storage";
import {
  activeWorkspaceId,
  scopedUrl,
  selectWorkspace,
  workspaceIdOf,
} from "@/lib/workspace-scope";

const STORAGE_KEY = "deeptutor:nav-history:v1";
const SETTINGS_RETURN_STORAGE_KEY = "deeptutor:settings-return";
const MAX_ENTRIES = 60;
const PENDING_STEP_TTL_MS = 5000;
const WORKSPACE_STEP_TTL_MS = 8000;
const REPLACE_INTENT_TTL_MS = 3000;

const TRANSIENT_KEY_PARAMS = new Set([
  "create",
  "video",
  "import",
  "from",
  "bbox",
  "quote",
  "bboxSpace",
  "locatorOnly",
  "message",
  "unit",
  "tab",
  "view",
  "compare",
  "assign",
  "handoff",
  "session",
  "page",
  "at",
  "videoStart",
  "focus",
  "expr",
]);

const STRIP_HREF_PARAMS = new Set([
  "create",
  "video",
  "import",
  "from",
  "bbox",
  "quote",
  "bboxSpace",
  "locatorOnly",
  "message",
  "handoff",
  "assign",
  "compare",
]);

const ROOT_HUBS = new Set([
  "",
  "/",
  "/chat",
  "/learning",
  "/learning/reading/materials",
  "/learning/practice",
  "/partners",
  "/calendar",
  "/kanban",
  "/knowledge-bases",
  "/notebooks",
  "/space",
  "/personalization",
  "/agents",
  "/memory",
  "/courses",
]);

export interface NavHistoryEntry {
  id: string;
  href: string;
  pathname: string;
  key: string;
  workspaceId: string;
}

export interface NavHistorySnapshot {
  entries: readonly NavHistoryEntry[];
  index: number;
  isTransitioning: boolean;
}

export interface NavDestination {
  href: string;
  pathname: string;
  labelKey: string;
}

interface PendingStep {
  targetIndex: number;
  targetKey: string;
  previousIndex: number;
  expiresAt: number;
}

interface PendingReplaceIntent {
  targetPathname: string | null;
  expiresAt: number;
}

const SERVER_SNAPSHOT: NavHistorySnapshot = Object.freeze({
  entries: Object.freeze([]),
  index: -1,
  isTransitioning: false,
});

let entries: NavHistoryEntry[] = [];
let index = -1;
let hydrated = false;
let isTransitioning = false;
let pendingStep: PendingStep | null = null;
let popstatePending = false;
let popstateNavId: string | undefined;
let pendingReplace: PendingReplaceIntent | null = null;
let navIdCounter = 0;
let workspaceErrorListenerAttached = false;
let snapshot: NavHistorySnapshot = SERVER_SNAPSHOT;

const listeners = new Set<() => void>();
const guards = new Set<(proceed: () => void) => boolean>();

function nextNavId(): string {
  navIdCounter += 1;
  return `nav-${Date.now().toString(36)}-${navIdCounter.toString(36)}`;
}

function normalizePathname(pathname: string): string {
  if (pathname.length > 1) {
    return pathname.replace(/\/+$/, "") || "/";
  }
  return pathname;
}

function isLocalHref(value: unknown): value is string {
  if (typeof value !== "string" || !value.startsWith("/") || value.startsWith("//")) return false;
  if (/[\\\u0000-\u0020\u007f]/.test(value)) return false;
  try {
    const origin = typeof window === "undefined" ? "http://workspace.local" : window.location.origin;
    return new URL(value, origin).origin === origin;
  } catch {
    return false;
  }
}

function normalizeHydratedEntry(candidate: unknown): NavHistoryEntry | null {
  if (!candidate || typeof candidate !== "object") return null;
  const record = candidate as Record<string, unknown>;
  if (
    !isLocalHref(record.href) ||
    !isLocalHref(record.pathname) ||
    !isLocalHref(record.key)
  ) {
    return null;
  }
  const id = typeof record.id === "string" && record.id ? record.id : nextNavId();
  let workspaceId = typeof record.workspaceId === "string" ? record.workspaceId : "";
  if (typeof record.workspaceId !== "string") {
    try {
      const parsed = new URL(record.href, "http://workspace.local");
      workspaceId = workspaceIdOf(parsed.searchParams) ?? "";
    } catch {
      workspaceId = "";
    }
  }
  return {
    id,
    href: record.href,
    pathname: normalizePathname(record.pathname),
    key: record.key,
    workspaceId,
  };
}

function updateSnapshot(): void {
  snapshot =
    entries.length === 0 || index < 0
      ? SERVER_SNAPSHOT
      : Object.freeze({
          entries: Object.freeze([...entries]),
          index,
          isTransitioning,
        });
}

function persistHistory(): void {
  if (typeof window === "undefined") return;
  try {
    browserStorage.writeRaw(
      "session",
      STORAGE_KEY,
      JSON.stringify({ entries, index }),
    );
  } catch {
    /* Session history works in-memory when browser storage is disabled. */
  }
}

function notifyListeners(): void {
  listeners.forEach((listener) => listener());
}

function commitHistory(persist = true): void {
  updateSnapshot();
  if (persist) persistHistory();
  notifyListeners();
}

function revertPendingWorkspaceTransition(): void {
  if (!pendingStep && !isTransitioning) return;
  if (pendingStep && pendingStep.previousIndex >= 0 && pendingStep.previousIndex < entries.length) {
    index = pendingStep.previousIndex;
  }
  pendingStep = null;
  isTransitioning = false;
  commitHistory(false);
}

function attachWorkspaceErrorListener(): void {
  if (workspaceErrorListenerAttached || typeof window === "undefined") return;
  workspaceErrorListenerAttached = true;
  window.addEventListener("deeptutor:workspace-switch-error", () => {
    revertPendingWorkspaceTransition();
  });
}

function ensureHydrated(): void {
  if (typeof window === "undefined") return;
  attachWorkspaceErrorListener();
  if (hydrated) return;
  hydrated = true;
  try {
    const raw = browserStorage.readRaw("session", STORAGE_KEY);
    if (!raw) return;
    const parsed = JSON.parse(raw) as { entries?: unknown; index?: unknown };
    if (!parsed || !Array.isArray(parsed.entries)) return;
    const valid = parsed.entries
      .map(normalizeHydratedEntry)
      .filter((item): item is NavHistoryEntry => item !== null)
      .slice(-MAX_ENTRIES);
    if (valid.length === 0) return;
    const rawIndex =
      typeof parsed.index === "number" && Number.isFinite(parsed.index)
        ? Math.trunc(parsed.index)
        : valid.length - 1;
    entries = valid;
    index = Math.max(0, Math.min(valid.length - 1, rawIndex));
    updateSnapshot();
  } catch {
    entries = [];
    index = -1;
    snapshot = SERVER_SNAPSHOT;
  }
}

function shouldIgnorePathname(pathname: string): boolean {
  const clean = normalizePathname(pathname);
  if (!clean || clean === "/") return true;
  if (clean === "/settings") return true;
  if (clean === "/login" || clean.startsWith("/login/")) return true;
  if (clean === "/register" || clean.startsWith("/register/")) return true;
  if (clean === "/handoff" || clean.startsWith("/handoff/")) return true;
  if (/^\/learning\/watching\/[^/]+/.test(clean)) return true;
  return false;
}

function persistSettingsReturnTarget(entry: NavHistoryEntry): void {
  if (typeof window === "undefined") return;
  if (
    entry.pathname === "/settings" ||
    entry.pathname.startsWith("/settings/") ||
    entry.pathname === "/" ||
    entry.pathname.startsWith("/login") ||
    entry.pathname.startsWith("/register") ||
    entry.pathname.startsWith("/handoff")
  ) {
    return;
  }
  try {
    const parsed = new URL(entry.href, "http://workspace.local");
    parsed.searchParams.delete("dt_workspace");
    parsed.searchParams.delete("workspace");
    const suffix = parsed.searchParams.toString();
    const target = suffix ? `${entry.pathname}?${suffix}` : entry.pathname;
    browserStorage.writeRaw("session", SETTINGS_RETURN_STORAGE_KEY, target);
  } catch {
    /* Settings return falls back safely to /chat. */
  }
}

function stampHistoryStateNavId(id: string): void {
  if (typeof window === "undefined" || typeof window.history?.replaceState !== "function") {
    return;
  }
  try {
    const currentState = window.history.state;
    if (currentState && typeof currentState === "object" && (currentState as { __dtNavId?: unknown }).__dtNavId === id) {
      return;
    }
    const nextState =
      currentState && typeof currentState === "object"
        ? { ...(currentState as Record<string, unknown>), __dtNavId: id }
        : { __dtNavId: id };
    window.history.replaceState(nextState, "");
  } catch {
    /* Ignore history state errors in restricted sandboxes. */
  }
}

function isDraftToSessionCoalesce(
  prevPathname: string,
  nextPathname: string,
  replaceArmed: boolean,
): boolean {
  const readingWs = /^\/learning\/reading\/([^/]+)$/.exec(prevPathname);
  if (
    readingWs &&
    prevPathname !== "/learning/reading/materials" &&
    new RegExp(`^/learning/reading/${readingWs[1].replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}/sessions/[^/]+$`).test(
      nextPathname,
    )
  ) {
    return true;
  }

  const masteryNew = /^\/learning\/mastery\/([^/]+)\/sessions\/new$/.exec(prevPathname);
  if (
    masteryNew &&
    new RegExp(`^/learning/mastery/${masteryNew[1].replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}/sessions/[^/]+$`).test(
      nextPathname,
    ) &&
    nextPathname !== prevPathname
  ) {
    return true;
  }

  if (replaceArmed && prevPathname === "/chat" && /^\/chat\/[^/]+$/.test(nextPathname)) {
    return true;
  }

  return false;
}

export function buildNavEntry(
  pathname: string,
  rawSearch = "",
): NavHistoryEntry | null {
  if (!isLocalHref(pathname)) return null;
  const cleanPath = normalizePathname(pathname);
  if (shouldIgnorePathname(cleanPath)) return null;
  const query = rawSearch.startsWith("?") ? rawSearch.slice(1) : rawSearch;
  const params = new URLSearchParams(query);
  const workspaceId = workspaceIdOf(params) ?? activeWorkspaceId();
  params.delete("workspace");
  params.set("dt_workspace", workspaceId);

  const keyPairs: [string, string][] = [];
  for (const [k, v] of params.entries()) {
    if (TRANSIENT_KEY_PARAMS.has(k) || v === "") continue;
    keyPairs.push([k, v]);
  }
  keyPairs.sort((a, b) => a[0].localeCompare(b[0]) || a[1].localeCompare(b[1]));
  const keySearch = new URLSearchParams(keyPairs).toString();
  const key = keySearch ? `${cleanPath}?${keySearch}` : cleanPath;

  const hrefParams = new URLSearchParams(params);
  for (const param of STRIP_HREF_PARAMS) {
    hrefParams.delete(param);
  }
  const hrefSearch = hrefParams.toString();
  const href = hrefSearch ? `${cleanPath}?${hrefSearch}` : cleanPath;

  return { id: nextNavId(), href, pathname: cleanPath, key, workspaceId };
}

export function subscribeNavigationHistory(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function getNavigationHistorySnapshot(): NavHistorySnapshot {
  if (typeof window === "undefined") return SERVER_SNAPSHOT;
  ensureHydrated();
  return snapshot;
}

export function getServerNavigationHistorySnapshot(): NavHistorySnapshot {
  return SERVER_SNAPSHOT;
}

export function resetNavigationHistoryForTest(): void {
  entries = [];
  index = -1;
  hydrated = false;
  isTransitioning = false;
  pendingStep = null;
  popstatePending = false;
  popstateNavId = undefined;
  pendingReplace = null;
  navIdCounter = 0;
  guards.clear();
  snapshot = SERVER_SNAPSHOT;
  if (typeof window !== "undefined") {
    try {
      window.sessionStorage?.removeItem(STORAGE_KEY);
    } catch {
      /* Ignore cleanup errors under restricted storage mocks. */
    }
  }
  notifyListeners();
}

export function markNextNavigationReplace(targetPathname?: string): void {
  pendingReplace = {
    targetPathname: targetPathname ? normalizePathname(targetPathname) : null,
    expiresAt: Date.now() + REPLACE_INTENT_TTL_MS,
  };
}

export function markPopstateEvent(navId?: string): void {
  popstatePending = true;
  popstateNavId = navId;
}

export function recordNavigation(pathname: string, rawSearch = ""): void {
  ensureHydrated();
  const entry = buildNavEntry(pathname, rawSearch);
  if (!entry) return;

  persistSettingsReturnTarget(entry);

  const replaceArmed = Boolean(
    pendingReplace &&
      Date.now() < pendingReplace.expiresAt &&
      (!pendingReplace.targetPathname || pendingReplace.targetPathname === entry.pathname),
  );
  pendingReplace = null;

  if (entries.length === 0) {
    pendingStep = null;
    isTransitioning = false;
    popstatePending = false;
    popstateNavId = undefined;
    entries = [entry];
    index = 0;
    stampHistoryStateNavId(entry.id);
    commitHistory(true);
    return;
  }

  if (pendingStep && Date.now() < pendingStep.expiresAt) {
    if (entries[pendingStep.targetIndex]?.key === entry.key) {
      index = pendingStep.targetIndex;
      entries[index] = { ...entry, id: entries[index]?.id || entry.id };
      pendingStep = null;
      isTransitioning = false;
      popstatePending = false;
      popstateNavId = undefined;
      stampHistoryStateNavId(entries[index].id);
      commitHistory(true);
      return;
    }
    const isSupersededStep = entries.some(
      (candidate, candidateIndex) =>
        candidate.key === entry.key &&
        candidateIndex !== pendingStep?.targetIndex &&
        candidateIndex !== index,
    );
    if (isSupersededStep && !popstatePending) {
      return;
    }
  }
  pendingStep = null;
  isTransitioning = false;

  if (popstatePending) {
    const targetNavId = popstateNavId;
    popstatePending = false;
    popstateNavId = undefined;

    if (targetNavId) {
      const exactIdIndex = entries.findIndex((candidate) => candidate.id === targetNavId);
      if (exactIdIndex >= 0) {
        index = exactIdIndex;
        entries[index] = { ...entry, id: entries[index].id };
        commitHistory(true);
        return;
      }
    }

    if (index > 0 && entries[index - 1]?.key === entry.key) {
      index -= 1;
      entries[index] = { ...entry, id: entries[index].id };
      stampHistoryStateNavId(entries[index].id);
      commitHistory(true);
      return;
    }
    if (index + 1 < entries.length && entries[index + 1]?.key === entry.key) {
      index += 1;
      entries[index] = { ...entry, id: entries[index].id };
      stampHistoryStateNavId(entries[index].id);
      commitHistory(true);
      return;
    }
    for (let i = index - 2; i >= 0; i -= 1) {
      if (entries[i]?.key === entry.key) {
        index = i;
        entries[index] = { ...entry, id: entries[index].id };
        stampHistoryStateNavId(entries[index].id);
        commitHistory(true);
        return;
      }
    }
    for (let i = index + 2; i < entries.length; i += 1) {
      if (entries[i]?.key === entry.key) {
        index = i;
        entries[index] = { ...entry, id: entries[index].id };
        stampHistoryStateNavId(entries[index].id);
        commitHistory(true);
        return;
      }
    }
  }

  const current = entries[index];
  if (current?.key === entry.key) {
    const changed = current.href !== entry.href;
    entries[index] = { ...entry, id: current.id };
    stampHistoryStateNavId(current.id);
    if (changed) commitHistory(true);
    return;
  }

  if (
    current &&
    current.workspaceId === entry.workspaceId &&
    isDraftToSessionCoalesce(current.pathname, entry.pathname, replaceArmed)
  ) {
    const next = entries.slice(0, index + 1);
    next[index] = { ...entry, id: current.id };
    entries = next;
    stampHistoryStateNavId(current.id);
    commitHistory(true);
    return;
  }

  const next = entries.slice(0, index + 1);
  next.push(entry);
  if (next.length > MAX_ENTRIES) {
    next.splice(0, next.length - MAX_ENTRIES);
  }
  entries = next;
  index = entries.length - 1;
  stampHistoryStateNavId(entry.id);
  commitHistory(true);
}

export function resolveFallbackBackHref(pathname: string): string | null {
  const clean = normalizePathname(pathname);
  if (ROOT_HUBS.has(clean)) return null;

  if (clean === "/settings" || clean.startsWith("/settings/")) {
    try {
      const stored = browserStorage.readRaw(
        "session",
        SETTINGS_RETURN_STORAGE_KEY,
      );
      if (
        isLocalHref(stored) &&
        stored !== "/" &&
        !stored.startsWith("/settings")
      ) {
        return stored;
      }
    } catch {
      /* Safe fallback to /chat below. */
    }
    return "/chat";
  }

  if (/^\/chat\/.+/.test(clean)) return "/chat";

  const bookPage = /^\/learning\/books\/([^/]+)\/pages\/.+/.exec(clean);
  if (bookPage) return `/learning/books/${bookPage[1]}`;
  if (/^\/learning\/books\/[^/]+/.test(clean)) return "/learning/books";

  const masterySession = /^\/learning\/mastery\/([^/]+)\/sessions\/.+/.exec(clean);
  if (masterySession) return `/learning/mastery/${masterySession[1]}`;
  if (/^\/learning\/mastery\/[^/]+/.test(clean)) return "/learning/mastery";

  const courseStudy = /^\/learning\/study\/([A-Za-z0-9_-]+)$/.exec(clean);
  if (courseStudy) return `/courses/${courseStudy[1]}`;

  const readingSession = /^\/learning\/reading\/([^/]+)\/sessions\/.+/.exec(clean);
  if (
    readingSession &&
    readingSession[1] !== "folders" &&
    readingSession[1] !== "materials"
  ) {
    return `/learning/reading/folders/${readingSession[1]}`;
  }
  if (/^\/learning\/reading\/(?!materials$).+/.test(clean)) {
    return "/learning/reading/materials";
  }
  if (/^\/learning\/.+/.test(clean)) return "/learning";
  if (/^\/partners\/.+/.test(clean)) return "/partners";
  if (/^\/knowledge-bases\/.+/.test(clean)) return "/knowledge-bases";
  if (/^\/notebooks\/.+/.test(clean)) return "/notebooks";
  if (/^\/courses\/.+/.test(clean)) return "/courses";
  if (/^\/space\/.+/.test(clean)) return "/space";
  if (/^\/memory\/.+/.test(clean)) return "/memory";
  if (/^\/(help|profile|session-handoff|admin)(\/|$)/.test(clean)) {
    return "/chat";
  }
  return null;
}

export function resolveRouteLabelKey(pathname: string): string {
  const clean = normalizePathname(pathname);
  if (clean === "/chat" || clean.startsWith("/chat/")) return "Chat";
  if (clean.startsWith("/learning/study/")) return "study.enter";
  if (clean.startsWith("/learning/reading")) return "Immersive Reading";
  if (clean.startsWith("/learning/practice")) return "Practice";
  if (clean.startsWith("/learning/mastery")) return "Mastery Path";
  if (clean.startsWith("/learning/lab")) return "studio.learningLab";
  if (clean.startsWith("/learning/video-browser") || clean.startsWith("/learning/watching")) {
    return "Video learning";
  }
  if (clean.startsWith("/learning")) return "navigation.learning";
  if (clean.startsWith("/notebooks")) return "Notebooks";
  if (clean.startsWith("/settings")) return "Settings";
  if (clean.startsWith("/knowledge-bases")) return "settingsTour.knowledge.title";
  if (clean.startsWith("/pocket")) return "Pocket Mobile";
  if (clean.startsWith("/help")) return "Help";
  return "navigation.learning";
}

export function getNavigationTargets(
  currentSnapshot: NavHistorySnapshot,
  pathname: string,
  explicitFallbackHref?: string | null,
): { backTarget: NavDestination | null; forwardTarget: NavDestination | null } {
  let backTarget: NavDestination | null = null;
  if (currentSnapshot.index > 0) {
    const prev = currentSnapshot.entries[currentSnapshot.index - 1];
    if (prev) {
      backTarget = {
        href: prev.href,
        pathname: prev.pathname,
        labelKey: resolveRouteLabelKey(prev.pathname),
      };
    }
  } else {
    const fallback =
      explicitFallbackHref !== undefined
        ? explicitFallbackHref
        : resolveFallbackBackHref(pathname);
    if (fallback && isLocalHref(fallback)) {
      const fallbackPath = normalizePathname(fallback.split(/[?#]/, 1)[0]);
      backTarget = {
        href: fallback,
        pathname: fallbackPath,
        labelKey: resolveRouteLabelKey(fallbackPath),
      };
    }
  }

  let forwardTarget: NavDestination | null = null;
  if (
    currentSnapshot.index >= 0 &&
    currentSnapshot.index < currentSnapshot.entries.length - 1
  ) {
    const next = currentSnapshot.entries[currentSnapshot.index + 1];
    if (next) {
      forwardTarget = {
        href: next.href,
        pathname: next.pathname,
        labelKey: resolveRouteLabelKey(next.pathname),
      };
    }
  }

  return { backTarget, forwardTarget };
}

export function canGoBackFrom(
  currentSnapshot: NavHistorySnapshot,
  pathname: string,
  explicitFallbackHref?: string | null,
): boolean {
  if (currentSnapshot.index > 0) return true;
  const fallback =
    explicitFallbackHref !== undefined
      ? explicitFallbackHref
      : resolveFallbackBackHref(pathname);
  return Boolean(fallback);
}

export function canGoForwardFrom(currentSnapshot: NavHistorySnapshot): boolean {
  return (
    currentSnapshot.index >= 0 &&
    currentSnapshot.index < currentSnapshot.entries.length - 1
  );
}

export function registerNavigationGuard(
  guard: (proceed: () => void) => boolean,
): () => void {
  guards.add(guard);
  return () => {
    guards.delete(guard);
  };
}

function runWithGuards(action: () => void): void {
  for (const guard of guards) {
    if (guard(action)) return;
  }
  action();
}

function isCrossWorkspaceHref(href: string): boolean {
  if (typeof window === "undefined" || !isLocalHref(href)) return false;
  const url = new URL(href, window.location.origin);
  const targetWs = workspaceIdOf(url.searchParams);
  return targetWs !== null && targetWs !== activeWorkspaceId();
}

function navigateHistoryHref(
  href: string,
  routerPush: (href: string) => void,
): void {
  if (!isLocalHref(href)) return;
  const origin =
    typeof window !== "undefined"
      ? window.location.origin
      : "http://workspace.local";
  const url = new URL(href, origin);
  const targetWs = workspaceIdOf(url.searchParams);
  if (
    typeof window !== "undefined" &&
    targetWs !== null &&
    targetWs !== activeWorkspaceId()
  ) {
    void Promise.resolve(selectWorkspace(targetWs, url.toString())).catch(() => {
      revertPendingWorkspaceTransition();
    });
    return;
  }
  routerPush(scopedUrl(href));
}

function stepToIndex(
  targetIndex: number,
  routerPush: (href: string) => void,
): void {
  const target = entries[targetIndex];
  if (!target) return;
  const previousIndex = index;

  if (isCrossWorkspaceHref(target.href)) {
    pendingStep = {
      targetIndex,
      targetKey: target.key,
      previousIndex,
      expiresAt: Date.now() + WORKSPACE_STEP_TTL_MS,
    };
    isTransitioning = true;
    commitHistory(false);
    navigateHistoryHref(target.href, routerPush);
    return;
  }

  pendingStep = {
    targetIndex,
    targetKey: target.key,
    previousIndex,
    expiresAt: Date.now() + PENDING_STEP_TTL_MS,
  };
  index = targetIndex;
  isTransitioning = false;
  commitHistory(true);
  try {
    navigateHistoryHref(target.href, routerPush);
  } catch {
    pendingStep = null;
    index = previousIndex;
    commitHistory(true);
  }
}

export function goBackInApp(
  routerPush: (href: string) => void,
  options?: {
    pathname?: string;
    fallbackHref?: string | null;
    /** @deprecated Ignored internally; linear history strictly drives Back. */
    explicitBackHref?: string | null;
    onFallbackOverride?: () => void;
  },
): boolean {
  ensureHydrated();

  if (index > 0) {
    runWithGuards(() => {
      stepToIndex(index - 1, routerPush);
    });
    return true;
  }

  if (options?.onFallbackOverride) {
    const override = options.onFallbackOverride;
    runWithGuards(override);
    return true;
  }

  const currentPath =
    options?.pathname ??
    entries[index]?.pathname ??
    (typeof window !== "undefined" ? window.location.pathname : "");
  const fallback =
    options?.fallbackHref !== undefined
      ? options.fallbackHref
      : resolveFallbackBackHref(currentPath);
  if (!fallback || !isLocalHref(fallback)) return false;

  runWithGuards(() => {
    const [rawPath, rawQuery = ""] = fallback.split(/[?#]/, 2);
    const parentEntry = buildNavEntry(rawPath, rawQuery);
    if (parentEntry && parentEntry.key !== entries[0]?.key) {
      const nextEntries = [parentEntry, ...entries];
      if (nextEntries.length > MAX_ENTRIES) {
        nextEntries.length = MAX_ENTRIES;
      }
      entries = nextEntries;
      if (index >= 0) index += 1;
      else index = 0;
      stepToIndex(0, routerPush);
      return;
    }
    navigateHistoryHref(fallback, routerPush);
  });
  return true;
}

export function goForwardInApp(routerPush: (href: string) => void): boolean {
  ensureHydrated();
  if (index < 0 || index >= entries.length - 1) return false;

  runWithGuards(() => {
    stepToIndex(index + 1, routerPush);
  });
  return true;
}
