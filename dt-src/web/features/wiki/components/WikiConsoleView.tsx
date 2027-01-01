"use client";

import dynamic from "next/dynamic";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  BookMarked,
  ChevronDown,
  ChevronRight,
  DownloadCloud,
  FileText,
  FolderTree,
  Loader2,
  RefreshCw,
  Search,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  invalidateClientCache,
  readClientCache,
  withClientCache,
} from "@/lib/client-cache";
import { notify } from "@/lib/notifications";
import { activeWorkspaceId } from "@/lib/workspace-scope";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import type {
  WikiPageDetailResponse,
  WikiTreePageNode,
  WikiTreeResponse,
} from "../model/types";
import {
  compileWikiPage,
  decideWikiRevision,
  fetchWikiPage,
  fetchWikiTree,
  importLegacyNotesToWiki,
  runWikiLint,
  updateWikiLintFinding,
  updateWikiUserSection,
} from "../transport/wiki-client";
import { WikiPageViewer } from "./WikiPageViewer";

const LazyWikiDiffReviewModal = dynamic(
  () => import("./WikiDiffReviewModal").then((m) => m.WikiDiffReviewModal),
  { ssr: false },
);

const LazyWikiObsidianSyncPanel = dynamic(
  () => import("./WikiObsidianSyncPanel").then((m) => m.WikiObsidianSyncPanel),
  { ssr: false },
);

export interface WikiConsoleViewProps {
  initialKcId?: string | null;
  initialPageKey?: string | null;
  onOpenMistakeArchive?: () => void;
}

const ALLOWED_WIKI_SUBJECTS = new Set([
  "j_math",
  "j_phys",
  "j_chem",
  "h_math",
  "h_phys",
  "h_chem",
  "h_bio",
  "u_calc",
  "u_linalg",
  "u_prob",
]);

function inferSubjectFromKcId(kcId: string): string {
  const clean = kcId.trim();
  if (!clean) return "";
  const dot = clean.indexOf(".");
  return dot > 0 ? clean.slice(0, dot) : "";
}

export function WikiConsoleView({
  initialKcId = null,
  initialPageKey = null,
  onOpenMistakeArchive,
}: WikiConsoleViewProps) {
  const { t } = useTranslation();
  const [tree, setTree] = useState<WikiTreeResponse | null>(null);
  const [treeLoading, setTreeLoading] = useState(true);
  const [treeError, setTreeError] = useState<string | null>(null);

  const [selectedPageKey, setSelectedPageKey] = useState<string>(
    () => initialPageKey?.trim() || "",
  );
  const [pageDetail, setPageDetail] = useState<WikiPageDetailResponse | null>(
    null,
  );
  const [pageLoading, setPageLoading] = useState(false);
  const [pageError, setPageError] = useState<string | null>(null);

  const [treeQuery, setTreeQuery] = useState("");
  const [onlyOpenLint, setOnlyOpenLint] = useState(false);
  const [expandedGroups, setExpandedGroups] = useState<Record<string, boolean>>(
    {},
  );
  const [sectionOpen, setSectionOpen] = useState<{
    subjects: boolean;
    books: boolean;
  }>({ subjects: true, books: true });
  const [loadingSubjects, setLoadingSubjects] = useState<
    Record<string, boolean>
  >({});
  const hydratedSubjectsRef = useRef<Set<string>>(new Set());
  const inflightSubjectsRef = useRef<Set<string>>(new Set());

  const [compiling, setCompiling] = useState(false);
  const [refining, setRefining] = useState(false);
  const [savingUser, setSavingUser] = useState(false);
  const [userSaveError, setUserSaveError] = useState<string | null>(null);
  const [busyRevisionId, setBusyRevisionId] = useState<string | null>(null);
  const [busyLintId, setBusyLintId] = useState<string | null>(null);
  const [runningLint, setRunningLint] = useState(false);
  const [importingLegacy, setImportingLegacy] = useState(false);

  const [diffModalOpen, setDiffModalOpen] = useState(false);
  const [obsidianModalOpen, setObsidianModalOpen] = useState(false);

  const loadTree = useCallback(async (signal?: AbortSignal) => {
    setTreeLoading(true);
    setTreeError(null);
    try {
      const ws = activeWorkspaceId();
      const data = await fetchWikiTree({ signal, workspaceId: ws });
      if (signal?.aborted) return;
      hydratedSubjectsRef.current.clear();
      setTree(data);
      setSelectedPageKey((current) => {
        if (current) return current;
        if (initialPageKey?.trim()) return initialPageKey.trim();
        if (initialKcId?.trim()) {
          const needle = initialKcId.trim();
          for (const subj of data.subjects) {
            const hit = subj.pages.find((p) => p.atlas_kc_id === needle);
            if (hit) return hit.page_key;
          }
          const inferredSubj = inferSubjectFromKcId(needle);
          if (inferredSubj) return `subjects/${inferredSubj}/${needle}`;
        }
        return (
          data.special_pages.find((p) => p.page_key === "index")?.page_key ??
          data.special_pages[0]?.page_key ??
          "index"
        );
      });
    } catch (err) {
      if (!signal?.aborted) {
        setTreeError(err instanceof Error ? err.message : String(err));
      }
    } finally {
      if (!signal?.aborted) {
        setTreeLoading(false);
      }
    }
  }, [initialKcId, initialPageKey]);

  useEffect(() => {
    const controller = new AbortController();
    void loadTree(controller.signal);
    return () => controller.abort();
  }, [loadTree]);

  const ensureSubjectHydrated = useCallback(
    async (subjectId: string) => {
      const sid = subjectId.trim();
      if (!sid || !ALLOWED_WIKI_SUBJECTS.has(sid)) return;
      if (
        hydratedSubjectsRef.current.has(sid) ||
        inflightSubjectsRef.current.has(sid)
      ) {
        return;
      }
      const existing = tree?.subjects.find((s) => s.subject_id === sid);
      if (
        existing &&
        existing.pages.length > 0 &&
        (existing.kc_count <= 0 || existing.pages.length >= existing.kc_count)
      ) {
        hydratedSubjectsRef.current.add(sid);
        return;
      }
      inflightSubjectsRef.current.add(sid);
      setLoadingSubjects((prev) => ({ ...prev, [sid]: true }));
      try {
        const ws = activeWorkspaceId();
        const partial = await fetchWikiTree({
          workspaceId: ws,
          subjectId: sid,
        });
        const hydratedSubj = partial.subjects.find((s) => s.subject_id === sid);
        hydratedSubjectsRef.current.add(sid);
        if (hydratedSubj) {
          setTree((prev) => {
            if (!prev) return prev;
            return {
              ...prev,
              subjects: prev.subjects.map((s) =>
                s.subject_id === sid
                  ? {
                      ...s,
                      pages: hydratedSubj.pages,
                      kc_count: Math.max(s.kc_count, hydratedSubj.kc_count),
                      compiled_count: hydratedSubj.compiled_count,
                      stale_count: hydratedSubj.stale_count,
                    }
                  : s,
              ),
            };
          });
        }
      } catch {
        // Ignore transient subject tree fetch failure; user can collapse/re-expand to retry
      } finally {
        inflightSubjectsRef.current.delete(sid);
        setLoadingSubjects((prev) => {
          if (!prev[sid]) return prev;
          const next = { ...prev };
          delete next[sid];
          return next;
        });
      }
    },
    [tree?.subjects],
  );

  useEffect(() => {
    if (!initialKcId?.trim() || !tree) return;
    const needle = initialKcId.trim();
    for (const subj of tree.subjects) {
      const hit = subj.pages.find((p) => p.atlas_kc_id === needle);
      if (hit) {
        setSelectedPageKey(hit.page_key);
        setExpandedGroups((prev) => ({
          ...prev,
          [`subj:${subj.subject_id}`]: true,
        }));
        if (subj.kc_count > 0 && subj.pages.length < subj.kc_count) {
          void ensureSubjectHydrated(subj.subject_id);
        }
        return;
      }
    }
    const inferredSubj = inferSubjectFromKcId(needle);
    if (inferredSubj) {
      setSelectedPageKey(`subjects/${inferredSubj}/${needle}`);
      setExpandedGroups((prev) => ({
        ...prev,
        [`subj:${inferredSubj}`]: true,
      }));
      void ensureSubjectHydrated(inferredSubj);
    }
  }, [ensureSubjectHydrated, initialKcId, tree]);

  const loadPage = useCallback(
    async (pageKey: string, signal?: AbortSignal) => {
      if (!pageKey) return;
      const cacheKey = `wiki:page:${pageKey}`;
      const cached = readClientCache<WikiPageDetailResponse>(cacheKey, {
        allowStale: true,
      });
      if (cached) {
        setPageDetail(cached);
        setPageLoading(false);
      } else {
        setPageLoading(true);
      }
      setPageError(null);
      setUserSaveError(null);
      try {
        const ws = activeWorkspaceId();
        const detail = await fetchWikiPage(pageKey, {
          signal,
          workspaceId: ws,
        });
        if (!signal?.aborted) {
          void withClientCache(cacheKey, async () => detail, {
            ttlMs: 30_000,
            force: true,
          });
          setPageDetail(detail);
        }
      } catch (err) {
        if (!signal?.aborted && !cached) {
          setPageError(err instanceof Error ? err.message : String(err));
        }
      } finally {
        if (!signal?.aborted) {
          setPageLoading(false);
        }
      }
    },
    [],
  );

  useEffect(() => {
    if (!selectedPageKey) return;
    const controller = new AbortController();
    void loadPage(selectedPageKey, controller.signal);
    return () => controller.abort();
  }, [selectedPageKey, loadPage]);

  const toggleGroup = (key: string) => {
    const nextOpen = !expandedGroups[key];
    setExpandedGroups((prev) => ({ ...prev, [key]: nextOpen }));
    if (nextOpen && key.startsWith("subj:")) {
      void ensureSubjectHydrated(key.slice("subj:".length));
    }
  };

  const filteredTree = useMemo(() => {
    if (!tree) return null;
    const q = treeQuery.trim().toLowerCase();
    const matchesPage = (page: WikiTreePageNode) => {
      if (onlyOpenLint && page.open_lint_count <= 0 && page.lint_status === "clean") {
        return false;
      }
      if (!q) return true;
      return `${page.title} ${page.page_key} ${page.atlas_kc_id}`
        .toLowerCase()
        .includes(q);
    };

    const special_pages = tree.special_pages.filter(matchesPage);
    const subjects = tree.subjects
      .map((subj) => {
        const pages = subj.pages.filter(matchesPage);
        const subjMatch =
          !onlyOpenLint &&
          (!q || `${subj.title} ${subj.subject_id}`.toLowerCase().includes(q));
        if (pages.length === 0 && !subjMatch) return null;
        return { ...subj, pages };
      })
      .filter((s): s is NonNullable<typeof s> => s !== null);

    const books = tree.books
      .map((book) => {
        const sections = book.sections.filter(matchesPage);
        const bookMatch =
          !onlyOpenLint &&
          (!q || `${book.title} ${book.material_id}`.toLowerCase().includes(q));
        if (sections.length === 0 && !bookMatch) return null;
        return { ...book, sections };
      })
      .filter((b): b is NonNullable<typeof b> => b !== null);

    return { special_pages, subjects, books };
  }, [onlyOpenLint, tree, treeQuery]);

  const handleNavigateWikilink = useCallback(
    (rawTarget: string) => {
      const target = rawTarget
        .trim()
        .replace(/^\.?\//, "")
        .replace(/\.md$/i, "");
      if (!target) return;
      const notifyUnavailable = () => {
        notify(
          t("wiki.link.unavailable", {
            defaultValue: "该条目的维基知识页尚未建立或不在当前学科目录中。",
          }),
          { tone: "info" },
        );
      };
      if (target === "index" || target === "log" || target === "errors/index") {
        setSelectedPageKey(target);
        return;
      }
      if (target.startsWith("subjects/")) {
        const parts = target.split("/");
        const sid = parts[1] ?? "";
        const kcPart = parts[2] ?? "";
        if (
          parts.length !== 3 ||
          !sid ||
          !kcPart ||
          !ALLOWED_WIKI_SUBJECTS.has(sid)
        ) {
          notifyUnavailable();
          return;
        }
        setExpandedGroups((prev) => ({ ...prev, [`subj:${sid}`]: true }));
        void ensureSubjectHydrated(sid);
        setSelectedPageKey(target);
        return;
      }
      if (target.startsWith("books/")) {
        const parts = target.split("/");
        if (parts.length !== 3 || !parts[1] || !parts[2]) {
          notifyUnavailable();
          return;
        }
        if (tree) {
          const matchedBook = tree.books.find(
            (b) =>
              b.book_root_key === target ||
              b.sections.some((sec) => sec.page_key === target) ||
              (b.book_root_key &&
                b.book_root_key.startsWith(`books/${parts[1]}/`)),
          );
          if (matchedBook) {
            setExpandedGroups((prev) => ({
              ...prev,
              [`book:${matchedBook.material_id}`]: true,
            }));
          } else if (tree.books.length > 0) {
            notifyUnavailable();
            return;
          }
        }
        setSelectedPageKey(target);
        return;
      }
      if (target.includes("/")) {
        notifyUnavailable();
        return;
      }
      if (tree) {
        for (const subj of tree.subjects) {
          const hit = subj.pages.find(
            (p) => p.atlas_kc_id === target || p.page_key === target,
          );
          if (hit) {
            setSelectedPageKey(hit.page_key);
            setExpandedGroups((prev) => ({
              ...prev,
              [`subj:${subj.subject_id}`]: true,
            }));
            return;
          }
        }
      }
      const sid = inferSubjectFromKcId(target);
      if (sid && ALLOWED_WIKI_SUBJECTS.has(sid)) {
        setExpandedGroups((prev) => ({
          ...prev,
          [`subj:${sid}`]: true,
        }));
        void ensureSubjectHydrated(sid);
        setSelectedPageKey(`subjects/${sid}/${target}`);
        return;
      }
      notifyUnavailable();
    },
    [ensureSubjectHydrated, t, tree],
  );

  const handleSelectSubject = useCallback(
    (subjectId: string) => {
      const sid = subjectId.trim();
      if (!sid) return;
      setExpandedGroups((prev) => ({ ...prev, [`subj:${sid}`]: true }));
      const subj = tree?.subjects.find((s) => s.subject_id === sid);
      if (subj && subj.pages.length > 0) {
        setSelectedPageKey(subj.pages[0].page_key);
        if (subj.kc_count > 0 && subj.pages.length < subj.kc_count) {
          void ensureSubjectHydrated(sid);
        }
      } else {
        void ensureSubjectHydrated(sid);
        if (typeof document !== "undefined") {
          const el = document.querySelector(
            `[data-testid="wiki-tree-subject-${sid}"]`,
          );
          if (el && "scrollIntoView" in el) {
            (el as HTMLElement).scrollIntoView({ block: "nearest" });
            (el as HTMLElement).focus();
          }
        }
      }
    },
    [ensureSubjectHydrated, tree],
  );

  const handleCompileDeterministic = async () => {
    if (!selectedPageKey || compiling) return;
    setCompiling(true);
    try {
      const ws = activeWorkspaceId();
      await compileWikiPage(
        selectedPageKey,
        { mode: "deterministic" },
        { workspaceId: ws },
      );
      invalidateClientCache("wiki:page:");
      await Promise.all([loadPage(selectedPageKey), loadTree()]);
      notify(
        t("v1_1_wiki.toast.compiled", {
          defaultValue: "Wiki page recompiled from source records.",
        }),
        { tone: "success" },
      );
    } catch (err) {
      notify(err instanceof Error ? err.message : String(err), {
        tone: "error",
      });
    } finally {
      setCompiling(false);
    }
  };

  const handleRefineWithModel = async () => {
    if (!selectedPageKey || refining) return;
    setRefining(true);
    try {
      const ws = activeWorkspaceId();
      const res = await compileWikiPage(
        selectedPageKey,
        { mode: "llm_refine" },
        { workspaceId: ws },
      );
      await loadPage(selectedPageKey);
      notify(
        res.message ||
          t("v1_1_wiki.toast.refineQueued", {
            defaultValue: "Refinement queued for review.",
          }),
        { tone: "info" },
      );
    } catch (err) {
      notify(err instanceof Error ? err.message : String(err), {
        tone: "error",
      });
    } finally {
      setRefining(false);
    }
  };

  const handleSaveUserSection = async (
    markdown: string,
    expectedUserHash: string,
  ): Promise<boolean> => {
    if (!selectedPageKey || savingUser) return false;
    setSavingUser(true);
    setUserSaveError(null);
    try {
      const ws = activeWorkspaceId();
      await updateWikiUserSection(
        selectedPageKey,
        { markdown, expected_user_hash: expectedUserHash },
        { workspaceId: ws },
      );
      invalidateClientCache("wiki:page:");
      await loadPage(selectedPageKey);
      notify(
        t("v1_1_wiki.toast.userSaved", {
          defaultValue: "Personal notes saved.",
        }),
        { tone: "success" },
      );
      return true;
    } catch (err) {
      setUserSaveError(err instanceof Error ? err.message : String(err));
      return false;
    } finally {
      setSavingUser(false);
    }
  };

  const handleDecideRevision = async (
    revisionId: string,
    action: "approve" | "reject" | "rollback",
  ) => {
    if (busyRevisionId) return;
    setBusyRevisionId(revisionId);
    try {
      const ws = activeWorkspaceId();
      await decideWikiRevision(revisionId, { action }, { workspaceId: ws });
      invalidateClientCache("wiki:page:");
      await Promise.all([loadPage(selectedPageKey), loadTree()]);
      notify(
        t("v1_1_wiki.toast.revisionApplied", {
          defaultValue: "Revision updated.",
        }),
        { tone: "success" },
      );
      if (action !== "reject") {
        setDiffModalOpen(false);
      }
    } catch (err) {
      notify(err instanceof Error ? err.message : String(err), {
        tone: "error",
      });
    } finally {
      setBusyRevisionId(null);
    }
  };

  const handleUpdateLintFinding = async (
    findingId: string,
    status: "acknowledged" | "resolved" | "dismissed",
  ) => {
    if (busyLintId) return;
    setBusyLintId(findingId);
    try {
      const ws = activeWorkspaceId();
      await updateWikiLintFinding(findingId, status, { workspaceId: ws });
      invalidateClientCache("wiki:page:");
      await Promise.all([loadPage(selectedPageKey), loadTree()]);
    } catch (err) {
      notify(err instanceof Error ? err.message : String(err), {
        tone: "error",
      });
    } finally {
      setBusyLintId(null);
    }
  };

  const handleRunLint = async () => {
    if (runningLint) return;
    setRunningLint(true);
    try {
      const ws = activeWorkspaceId();
      const res = await runWikiLint(null, { workspaceId: ws });
      invalidateClientCache("wiki:page:");
      await Promise.all([loadPage(selectedPageKey), loadTree()]);
      notify(
        t("v1_1_wiki.toast.lintDone", {
          count: res.open_count,
          defaultValue: "Memory check complete ({{count}} open items).",
        }),
        { tone: "info" },
      );
    } catch (err) {
      notify(err instanceof Error ? err.message : String(err), {
        tone: "error",
      });
    } finally {
      setRunningLint(false);
    }
  };

  const handleImportLegacy = async () => {
    if (importingLegacy) return;
    setImportingLegacy(true);
    try {
      const ws = activeWorkspaceId();
      const res = await importLegacyNotesToWiki(
        { source: "all" },
        { workspaceId: ws },
      );
      invalidateClientCache("wiki:page:");
      await Promise.all([loadTree(), loadPage(selectedPageKey)]);
      notify(
        t("v1_1_wiki.toast.legacyImported", {
          count: res.imported_count,
          defaultValue: "Imported {{count}} existing notes into your wiki.",
        }),
        { tone: "success" },
      );
    } catch (err) {
      notify(err instanceof Error ? err.message : String(err), {
        tone: "error",
      });
    } finally {
      setImportingLegacy(false);
    }
  };

  return (
    <div
      data-testid="wiki-console-view"
      className="flex min-h-0 flex-1 flex-col bg-[var(--background)] md:flex-row"
    >
      {/* Closed-schema Wiki Tree Sidebar */}
      <aside
        data-testid="wiki-tree-sidebar"
        aria-label={t("v1_1_wiki.tree.sidebarAria", {
          defaultValue: "Personal Wiki directory",
        })}
        className="flex max-h-[42%] min-h-0 w-full shrink-0 flex-col border-b border-[var(--border)] bg-[var(--paper-sidebar)] md:max-h-none md:w-[290px] md:border-b-0 md:border-r"
      >
        <div className="flex flex-col gap-2.5 border-b border-[var(--border)] p-3">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 font-serif text-[14px] font-semibold text-[var(--foreground)]">
              <FolderTree size={15} aria-hidden="true" />
              <span>
                {t("v1_1_wiki.tree.title", { defaultValue: "Knowledge Wiki" })}
              </span>
            </div>
            {tree && tree.open_lint_count > 0 ? (
              <button
                type="button"
                data-testid="wiki-lint-filter-btn"
                aria-pressed={onlyOpenLint}
                onClick={() => setOnlyOpenLint((prev) => !prev)}
                className="inline-flex min-h-[44px] items-center gap-1 rounded-full border px-2.5 text-[12.5px] font-medium tabular-nums transition-colors"
                style={{
                  backgroundColor: onlyOpenLint
                    ? "var(--dt-state-decaying)"
                    : "var(--dt-state-decaying-wash)",
                  color: onlyOpenLint
                    ? "var(--primary-foreground)"
                    : "var(--dt-state-decaying)",
                  borderColor: "var(--dt-state-decaying)",
                }}
              >
                <AlertTriangle size={12} aria-hidden="true" />
                <span>{tree.open_lint_count}</span>
              </button>
            ) : null}
          </div>

          <div className="relative">
            <Search
              size={14}
              className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[var(--muted-foreground)]"
              aria-hidden="true"
            />
            <input
              aria-label={t("v1_1_wiki.tree.searchPlaceholder")}
              type="text"
              data-testid="wiki-tree-search"
              value={treeQuery}
              onChange={(event) => setTreeQuery(event.target.value)}
              placeholder={t("v1_1_wiki.tree.searchPlaceholder", {
                defaultValue: "Filter subjects, concepts, or books",
              })}
              className="min-h-[44px] w-full rounded-xl border border-[var(--input)] bg-[var(--card)] pl-9 pr-3 text-[13px] text-[var(--foreground)] outline-none focus:border-[var(--primary)]"
            />
          </div>

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              data-testid="wiki-import-legacy-btn"
              disabled={importingLegacy}
              onClick={() => void handleImportLegacy()}
              className="inline-flex min-h-[44px] flex-1 items-center justify-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--card)] px-2.5 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)] disabled:opacity-50"
            >
              {importingLegacy ? (
                <Loader2 size={13} className="animate-spin" aria-hidden="true" />
              ) : (
                <DownloadCloud size={13} aria-hidden="true" />
              )}
              <span>
                {t("v1_1_wiki.tree.importLegacyBtn", {
                  defaultValue: "Import Notes",
                })}
              </span>
            </button>
            <button
              type="button"
              data-testid="wiki-tree-run-lint-btn"
              disabled={runningLint}
              onClick={() => void handleRunLint()}
              className="inline-flex min-h-[44px] items-center justify-center gap-1 rounded-xl border border-[var(--border)] bg-[var(--card)] px-3 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)] disabled:opacity-50"
            >
              <RefreshCw
                size={13}
                className={runningLint ? "animate-spin" : ""}
                aria-hidden="true"
              />
              <span>
                {t("v1_1_wiki.tree.lintBtn", { defaultValue: "Check" })}
              </span>
            </button>
          </div>
        </div>

        <nav className="min-h-0 flex-1 space-y-3 overflow-y-auto p-2.5">
          {treeLoading ? (
            <div className="flex items-center gap-2 px-2 py-4 text-[13px] text-[var(--muted-foreground)]">
              <Loader2 size={14} className="animate-spin" aria-hidden="true" />
              <span>{t("Loading…", { defaultValue: "Loading…" })}</span>
            </div>
          ) : treeError ? (
            <div
              role="alert"
              className="space-y-2 rounded-xl border border-[var(--destructive)] bg-[var(--card)] p-3 text-[12.5px] text-[var(--destructive)]"
            >
              <p>{treeError}</p>
              <button
                type="button"
                onClick={() => void loadTree()}
                className="inline-flex min-h-[44px] items-center rounded-lg bg-[var(--primary)] px-3 text-[12.5px] font-medium text-[var(--primary-foreground)]"
              >
                {t("Retry", { defaultValue: "Retry" })}
              </button>
            </div>
          ) : filteredTree ? (
            <>
              {/* Overview / Error Index / Audit Log */}
              {filteredTree.special_pages.length > 0 ? (
                <div className="space-y-1">
                  {filteredTree.special_pages.map((page) => {
                    const active = selectedPageKey === page.page_key;
                    return (
                      <button
                        key={page.page_key}
                        type="button"
                        data-testid={`wiki-tree-node-${page.page_key}`}
                        onClick={() => setSelectedPageKey(page.page_key)}
                        className={`flex min-h-[44px] w-full items-center justify-between gap-2 rounded-xl px-3 text-left text-[13px] transition-colors ${
                          active
                            ? "bg-[var(--accent)] font-semibold text-[var(--accent-foreground)]"
                            : "text-[var(--foreground)] hover:bg-[var(--card)]"
                        }`}
                      >
                        <span className="flex min-w-0 items-center gap-2">
                          <FileText size={14} aria-hidden="true" />
                          <span className="truncate">{page.title}</span>
                        </span>
                        {page.open_lint_count > 0 ? (
                          <span className="tabular-nums text-[12.5px] text-[var(--dt-state-decaying)]">
                            {page.open_lint_count}
                          </span>
                        ) : null}
                      </button>
                    );
                  })}
                </div>
              ) : null}

              {/* Closed Subject Tree (10 STEM + 4 International) */}
              <div className="space-y-1">
                <button
                  type="button"
                  data-testid="wiki-tree-subjects-group-toggle"
                  aria-expanded={sectionOpen.subjects || Boolean(treeQuery.trim())}
                  onClick={() =>
                    setSectionOpen((prev) => ({
                      ...prev,
                      subjects: !prev.subjects,
                    }))
                  }
                  className="flex w-full items-center gap-1 px-2 pt-1 text-left text-[12.5px] font-semibold text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                >
                  {sectionOpen.subjects || Boolean(treeQuery.trim()) ? (
                    <ChevronDown size={13} aria-hidden="true" />
                  ) : (
                    <ChevronRight size={13} aria-hidden="true" />
                  )}
                  <span>
                    {t("v1_1_wiki.tree.subjectsHeading", {
                      defaultValue: "Subjects",
                    })}
                  </span>
                </button>
                {(sectionOpen.subjects || Boolean(treeQuery.trim())) &&
                  filteredTree.subjects.map((subj) => {
                  const key = `subj:${subj.subject_id}`;
                  const open =
                    Boolean(expandedGroups[key]) || Boolean(treeQuery.trim());
                  const isHydrating = Boolean(loadingSubjects[subj.subject_id]);
                  return (
                    <div key={subj.subject_id} className="space-y-0.5">
                      <button
                        type="button"
                        data-testid={`wiki-tree-subject-${subj.subject_id}`}
                        aria-expanded={open}
                        onClick={() => toggleGroup(key)}
                        className="flex min-h-[44px] w-full items-center justify-between gap-2 rounded-xl px-2.5 text-left text-[13px] font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--card)]"
                      >
                        <span className="flex min-w-0 items-center gap-1.5">
                          {open ? (
                            <ChevronDown size={14} aria-hidden="true" />
                          ) : (
                            <ChevronRight size={14} aria-hidden="true" />
                          )}
                          <span className="truncate">{subj.title}</span>
                        </span>
                        <span className="shrink-0 tabular-nums text-[12.5px] text-[var(--muted-foreground)]">
                          {subj.kc_count === 0
                            ? t("v1_1_wiki.tree.pendingCompile", {
                                defaultValue: "Pending",
                              })
                            : `${subj.compiled_count}/${subj.kc_count}`}
                        </span>
                      </button>
                      {open ? (
                        <div className="ml-4 space-y-0.5 border-l border-[var(--border)] pl-2">
                          {isHydrating ? (
                            <div className="flex min-h-[36px] items-center gap-1.5 px-2.5 text-[12.5px] text-[var(--muted-foreground)]">
                              <Loader2
                                size={12}
                                className="animate-spin"
                                aria-hidden="true"
                              />
                              <span>
                                {t("wiki.tree.loadingSubject", {
                                  defaultValue: "正在加载知识点目录…",
                                })}
                              </span>
                            </div>
                          ) : subj.pages.length > 0 ? (
                            subj.pages.map((page) => {
                              const active = selectedPageKey === page.page_key;
                              return (
                                <button
                                  key={page.page_key}
                                  type="button"
                                  data-testid={`wiki-tree-node-${page.page_key}`}
                                  onClick={() => setSelectedPageKey(page.page_key)}
                                  style={{
                                    contentVisibility: "auto",
                                    containIntrinsicSize: "auto 44px",
                                  }}
                                  className={`flex min-h-[44px] w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-[12.5px] transition-colors ${
                                    active
                                      ? "bg-[var(--accent)] font-semibold text-[var(--accent-foreground)]"
                                      : "text-[var(--foreground-secondary)] hover:bg-[var(--card)] hover:text-[var(--foreground)]"
                                  }`}
                                >
                                  <span className="min-w-0 flex-1">
                                    <span className="block truncate">
                                      <InlineMathText text={page.title} />
                                    </span>
                                    {page.section_key ? (
                                      <span className="block truncate text-[12px] text-[var(--muted-foreground)]">
                                        {page.section_key}
                                      </span>
                                    ) : null}
                                  </span>
                                  {page.open_lint_count > 0 ? (
                                    <span
                                      className="shrink-0 rounded-full px-1.5 py-0.5 text-[12.5px] font-medium tabular-nums"
                                      style={{
                                        backgroundColor:
                                          "var(--dt-state-decaying-wash)",
                                        color: "var(--dt-state-decaying)",
                                      }}
                                    >
                                      {page.open_lint_count}
                                    </span>
                                  ) : null}
                                </button>
                              );
                            })
                          ) : (
                            <div className="px-2.5 py-2 text-[12.5px] text-[var(--muted-foreground)]">
                              {t("wiki.tree.emptySubject", {
                                defaultValue: "暂无可用知识点",
                              })}
                            </div>
                          )}
                        </div>
                      ) : null}
                    </div>
                  );
                })}
              </div>

              {/* Authorized Textbooks */}
              {filteredTree.books.length > 0 ? (
                <div className="space-y-1">
                  <button
                    type="button"
                    data-testid="wiki-tree-books-group-toggle"
                    aria-expanded={sectionOpen.books || Boolean(treeQuery.trim())}
                    onClick={() =>
                      setSectionOpen((prev) => ({
                        ...prev,
                        books: !prev.books,
                      }))
                    }
                    className="flex w-full items-center gap-1 px-2 pt-1 text-left text-[12.5px] font-semibold text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                  >
                    {sectionOpen.books || Boolean(treeQuery.trim()) ? (
                      <ChevronDown size={13} aria-hidden="true" />
                    ) : (
                      <ChevronRight size={13} aria-hidden="true" />
                    )}
                    <span>
                      {t("v1_1_wiki.tree.booksHeading", {
                        defaultValue: "Textbooks",
                      })}
                    </span>
                  </button>
                  {(sectionOpen.books || Boolean(treeQuery.trim())) &&
                    filteredTree.books.map((book) => {
                    const key = `book:${book.material_id}`;
                    const open =
                      Boolean(expandedGroups[key]) || Boolean(treeQuery.trim());
                    return (
                      <div key={book.material_id} className="space-y-0.5">
                        <button
                          type="button"
                          data-testid={`wiki-tree-book-${book.material_id}`}
                          aria-expanded={open}
                          onClick={() => toggleGroup(key)}
                          className="flex min-h-[44px] w-full items-center justify-between gap-2 rounded-xl px-2.5 text-left text-[13px] font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--card)]"
                        >
                          <span className="flex min-w-0 items-center gap-1.5">
                            <BookMarked size={14} aria-hidden="true" />
                            <span className="truncate">{book.title}</span>
                          </span>
                          <span className="shrink-0 tabular-nums text-[12.5px] text-[var(--muted-foreground)]">
                            {book.section_count}
                          </span>
                        </button>
                        {open ? (
                          <div className="ml-4 space-y-0.5 border-l border-[var(--border)] pl-2">
                            {book.book_root_key ? (
                              <button
                                type="button"
                                onClick={() =>
                                  setSelectedPageKey(book.book_root_key)
                                }
                                className={`flex min-h-[44px] w-full items-center rounded-lg px-2.5 text-left text-[12.5px] transition-colors ${
                                  selectedPageKey === book.book_root_key
                                    ? "bg-[var(--accent)] font-semibold text-[var(--accent-foreground)]"
                                    : "text-[var(--foreground-secondary)] hover:bg-[var(--card)]"
                                }`}
                              >
                                {t("v1_1_wiki.tree.bookOverview", {
                                  defaultValue: "Book Overview",
                                })}
                              </button>
                            ) : null}
                            {book.sections.map((sec) => {
                              const active = selectedPageKey === sec.page_key;
                              return (
                                <button
                                  key={sec.page_key}
                                  type="button"
                                  data-testid={`wiki-tree-node-${sec.page_key}`}
                                  onClick={() => setSelectedPageKey(sec.page_key)}
                                  style={{
                                    contentVisibility: "auto",
                                    containIntrinsicSize: "auto 44px",
                                  }}
                                  className={`flex min-h-[44px] w-full items-center justify-between gap-2 rounded-lg px-2.5 text-left text-[12.5px] transition-colors ${
                                    active
                                      ? "bg-[var(--accent)] font-semibold text-[var(--accent-foreground)]"
                                      : "text-[var(--foreground-secondary)] hover:bg-[var(--card)]"
                                  }`}
                                >
                                  <span className="min-w-0 flex-1 truncate">
                                    <InlineMathText text={sec.title} />
                                  </span>
                                </button>
                              );
                            })}
                          </div>
                        ) : null}
                      </div>
                    );
                  })}
                </div>
              ) : null}
            </>
          ) : null}
        </nav>
      </aside>

      {/* Main Warm-Paper Wiki Viewer */}
      <section
        aria-label={t("v1_1_wiki.tabs.wiki", { defaultValue: "Knowledge Wiki" })}
        className="min-h-0 min-w-0 flex-1 overflow-y-auto px-4 py-6 sm:px-8"
      >
        {pageLoading && !pageDetail ? (
          <div className="flex h-full items-center justify-center gap-2 text-[13px] text-[var(--muted-foreground)]">
            <Loader2 size={16} className="animate-spin" aria-hidden="true" />
            <span>{t("Loading…", { defaultValue: "Loading…" })}</span>
          </div>
        ) : pageError ? (
          <div
            role="alert"
            className="mx-auto max-w-[68ch] space-y-3 rounded-2xl border border-[var(--destructive)] bg-[var(--card)] p-5 text-[13px]"
          >
            <div className="font-semibold text-[var(--destructive)]">
              {t("v1_1_wiki.viewer.loadErrorTitle", {
                defaultValue: "Could not load this wiki page",
              })}
            </div>
            <p className="text-[var(--foreground-secondary)]">{pageError}</p>
            <button
              type="button"
              onClick={() => void loadPage(selectedPageKey)}
              className="inline-flex min-h-[44px] items-center rounded-xl bg-[var(--primary)] px-4 text-[13px] font-medium text-[var(--primary-foreground)]"
            >
              {t("Retry", { defaultValue: "Retry" })}
            </button>
          </div>
        ) : pageDetail ? (
          <WikiPageViewer
            detail={pageDetail}
            tree={tree}
            compiling={compiling}
            refining={refining}
            savingUserSection={savingUser}
            userSaveError={userSaveError}
            busyLintFindingId={busyLintId}
            runningLint={runningLint}
            onCompileDeterministic={() => void handleCompileDeterministic()}
            onRefineWithModel={() => void handleRefineWithModel()}
            onSaveUserSection={handleSaveUserSection}
            onOpenDiffReview={() => setDiffModalOpen(true)}
            onOpenObsidianSync={() => setObsidianModalOpen(true)}
            onNavigateWikilink={handleNavigateWikilink}
            onSelectSubject={handleSelectSubject}
            onOpenMistakeArchive={onOpenMistakeArchive}
            onUpdateLintFinding={(findingId, status) =>
              void handleUpdateLintFinding(findingId, status)
            }
            onRunLint={() => void handleRunLint()}
          />
        ) : (
          <div className="mx-auto max-w-[68ch] rounded-2xl border border-dashed border-[var(--border)] bg-[var(--card)] p-8 text-center text-[13px] text-[var(--muted-foreground)]">
            {t("v1_1_wiki.viewer.emptySelect", {
              defaultValue: "Select a page from the directory to begin.",
            })}
          </div>
        )}
      </section>

      {diffModalOpen && pageDetail ? (
        <LazyWikiDiffReviewModal
          open={diffModalOpen}
          pageTitle={pageDetail.page_meta.title}
          currentCompiledMd={pageDetail.compiled_md}
          pendingRevisions={pageDetail.pending_revisions}
          recentRevisions={pageDetail.recent_revisions}
          busyRevisionId={busyRevisionId}
          onClose={() => setDiffModalOpen(false)}
          onDecide={(revisionId, action) =>
            void handleDecideRevision(revisionId, action)
          }
        />
      ) : null}

      {obsidianModalOpen ? (
        <LazyWikiObsidianSyncPanel
          open={obsidianModalOpen}
          onClose={() => setObsidianModalOpen(false)}
          onSynced={() => {
            void loadTree();
            if (selectedPageKey) void loadPage(selectedPageKey);
          }}
        />
      ) : null}
    </div>
  );
}
