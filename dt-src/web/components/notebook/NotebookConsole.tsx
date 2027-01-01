"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  ChevronDown,
  Cloud,
  Download,
  FileText,
  FileUp,
  Image as ImageIcon,
  Layers,
  Loader2,
  NotebookPen,
  Package,
  Pencil,
  Plus,
  School,
  Search,
  Trash2,
  X,
} from "lucide-react";

const ExamCheatsheetModal = dynamic(
  () =>
    import("@/components/learning/ExamCheatsheetModal").then(
      (mod) => mod.ExamCheatsheetModal,
    ),
  { ssr: false },
);

const InfographicExportModal = dynamic(
  () =>
    import("@/components/learning/InfographicExportModal").then(
      (mod) => mod.InfographicExportModal,
    ),
  { ssr: false },
);

const PracticeExportModal = dynamic(
  () =>
    import("@/components/learning/practice/PracticeExportModal").then(
      (mod) => mod.PracticeExportModal,
    ),
  { ssr: false },
);

const WebDavSettings = dynamic(
  () =>
    import("@/features/settings/sections/mobile-sync/WebDavSettings").then(
      (mod) => mod.WebDavSettings,
    ),
  { ssr: false },
);

const NoteDocumentImportModal = dynamic(
  () =>
    import("@/components/notebook/NoteDocumentImportModal").then(
      (mod) => mod.NoteDocumentImportModal,
    ),
  { ssr: false },
);

function WikiConsoleSkeleton() {
  return (
    <div
      aria-hidden="true"
      data-testid="wiki-console-skeleton"
      className="grid min-h-[520px] flex-1 grid-cols-1 gap-4 bg-[var(--background)] p-4 md:grid-cols-[260px_1fr]"
    >
      <div className="space-y-2.5 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-3">
        <div className="h-9 rounded-xl bg-[var(--secondary)]" />
        <div className="h-9 rounded-xl bg-[var(--secondary)]" />
        <div className="h-8 rounded-lg bg-[var(--secondary)]" />
        <div className="h-8 rounded-lg bg-[var(--secondary)]" />
        <div className="h-8 rounded-lg bg-[var(--secondary)]" />
      </div>
      <div className="space-y-4 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-6">
        <div className="h-7 w-1/2 rounded-lg bg-[var(--secondary)]" />
        <div className="h-28 rounded-xl bg-[var(--secondary)]" />
        <div className="h-36 rounded-xl bg-[var(--secondary)]" />
      </div>
    </div>
  );
}

const LazyWikiConsoleView = dynamic(
  () =>
    import("@/features/wiki/components/WikiConsoleView").then(
      (mod) => mod.WikiConsoleView,
    ),
  { ssr: false, loading: () => <WikiConsoleSkeleton /> },
);

const LazyMistakeArchiveView = dynamic(
  () =>
    import("@/features/mistake-triage/components/MistakeArchiveView").then(
      (mod) => mod.MistakeArchiveView,
    ),
  { ssr: false },
);

const LazyLearningJournalPanel = dynamic(
  () => import("@/components/space/LearningJournalPanel"),
  { ssr: false },
);

import { Dialog } from "@/shared/ui/Dialog";
import { useTranslation } from "react-i18next";
import Tooltip from "@/shared/ui/Tooltip";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import NotebookRecordRow from "@/components/notebook/NotebookRecordRow";
import { useNotebookLibrary } from "@/components/notebook/useNotebookLibrary";
import { attachCourseResource } from "@/lib/courses-api";
import { convertAnnotationToCard, notifyClosedLoopUpdated } from "@/lib/closed-loop-api";
import { notify } from "@/lib/notifications";
import {
  createNotebook,
  exportNotebookMarkdown,
  locateFavoriteRecord,
  type NotebookSummary,
} from "@/lib/notebook-api";
import { activeWorkspaceId } from "@/lib/workspace-scope";
import { notebookRoute } from "@/lib/resource-routes";
import {
  fetchClassroomOutcomes,
  type ClassroomOutcomeItem,
} from "@/features/pedagogy/transport/knowledge-map-api";
import MarkdownRenderer from "@/components/common/MarkdownRenderer";
import { InlineMathText } from "@/shared/ui/InlineMathText";

function resolveClassroomOutcomeKcLabel(item: ClassroomOutcomeItem): string | null {
  const extended = item as ClassroomOutcomeItem & {
    kc_label?: string;
    knowledge_point_name?: string;
    section_title?: string;
  };
  const meta = item.metadata;
  const candidates = [
    extended.kc_label,
    extended.knowledge_point_name,
    extended.section_title,
    meta?.kc_label,
    meta?.knowledge_point_name,
    meta?.kp_name,
    meta?.section_title,
    meta?.topic_title,
  ];
  for (const candidate of candidates) {
    if (typeof candidate === "string" && candidate.trim()) {
      return candidate.trim();
    }
  }
  const rawId = typeof meta?.kp_id === "string" ? meta.kp_id.trim() : "";
  if (!rawId) return null;
  if (/^[a-z0-9_]+(?:\.[a-z0-9_]+)+$/i.test(rawId)) {
    return null;
  }
  return rawId;
}

const SWATCHES = [
  "var(--folder-violet)",
  "var(--folder-blue)",
  "var(--folder-teal)",
  "var(--folder-green)",
  "var(--folder-amber)",
  "var(--folder-orange)",
  "var(--folder-rose)",
  "var(--folder-slate)",
] as const;

/** The course this visit is scoped to, resolved by the route. */
export interface NotebookCourseScope {
  id: string;
  workspaceId: string;
  name: string;
  /** Notebooks the course references. Empty means the course has none. */
  notebookIds: string[];
}

export type NotebookConsoleSection =
  | "wiki"
  | "cheatsheets"
  | "mistakes"
  | "notebooks"
  | "journal";
export type NotebookConsoleInitialSection =
  | NotebookConsoleSection
  | "highlights"
  | "annotations"
  | "outcomes";

function normalizeSection(
  section?: NotebookConsoleInitialSection,
): NotebookConsoleSection {
  if (section === "highlights" || section === "annotations" || section === "outcomes") {
    return "cheatsheets";
  }
  if (
    section === "wiki" ||
    section === "cheatsheets" ||
    section === "mistakes" ||
    section === "notebooks" ||
    section === "journal"
  ) {
    return section;
  }
  return "notebooks";
}

interface NotebookConsoleProps {
  /** Notebook to open on arrival from `/notebooks/<id>`. */
  initialNotebookId?: string | null;
  initialRecordId?: string | null;
  startCreating?: boolean;
  initialSection?: NotebookConsoleInitialSection;
  initialKcId?: string | null;
  /** Present when arriving from a course; narrows the library to its notebooks. */
  courseScope?: NotebookCourseScope | null;
  /** Called after this console attaches something to the course, so the route can re-read it. */
  onScopeChanged?: () => void;
}

export default function NotebookConsole({
  initialNotebookId,
  initialRecordId = null,
  startCreating = false,
  initialSection = "notebooks",
  initialKcId = null,
  courseScope = null,
  onScopeChanged,
}: NotebookConsoleProps) {
  const { t } = useTranslation();
  const router = useRouter();
  const library = useNotebookLibrary(
    courseScope && initialNotebookId && !courseScope.notebookIds.includes(initialNotebookId)
      ? null
      : initialNotebookId,
    courseScope?.notebookIds ?? null,
  );

  const [notebookQuery, setNotebookQuery] = useState("");
  const [recordQuery, setRecordQuery] = useState("");
  const [expandedRecordId, setExpandedRecordId] = useState<string | null>(initialRecordId);
  const recordRef = useRef<HTMLDivElement>(null);
  const handledRecordRouteRef = useRef<string | null>(null);
  const pendingRecordRouteRef = useRef<{ from: string | null; to: string | null } | null>(null);
  const [creating, setCreating] = useState(startCreating);
  const [pendingLink, setPendingLink] = useState<{ createdId: string; name: string } | null>(null);
  const [savingNotebook, setSavingNotebook] = useState(false);
  const createRequest = useRef<symbol | null>(null);
  // A late response from a previous visit cannot use the new workspace's API.
  useLayoutEffect(() => () => {
    createRequest.current = null;
  }, [courseScope?.id, courseScope?.workspaceId]);
  const [newName, setNewName] = useState("");
  const [newDescription, setNewDescription] = useState("");
  const [editingNotebookId, setEditingNotebookId] = useState<string | null>(
    null,
  );
  const [metaName, setMetaName] = useState("");
  const [metaDescription, setMetaDescription] = useState("");
  const [metaColor, setMetaColor] = useState<string>(SWATCHES[0]);
  const [banner, setBanner] = useState<string | null>(null);
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [convertingCards, setConvertingCards] = useState(false);
  const [cheatsheetOpen, setCheatsheetOpen] = useState(false);
  const [cheatsheetPathId, setCheatsheetPathId] = useState<string | undefined>(
    undefined,
  );
  const [infographicOpen, setInfographicOpen] = useState(false);
  const [ankiExportOpen, setAnkiExportOpen] = useState(false);
  const [webdavOpen, setWebdavOpen] = useState(false);
  const [importDocOpen, setImportDocOpen] = useState(false);
  const [activeSection, setActiveSection] = useState<NotebookConsoleSection>(() =>
    normalizeSection(initialSection),
  );
  const [prevInitialSection, setPrevInitialSection] = useState(initialSection);
  const [wikiPageOverride, setWikiPageOverride] = useState<string | null>(null);
  const [wikiKcOverride, setWikiKcOverride] = useState<string | null>(null);
  const sectionTabsRef = useRef<HTMLDivElement>(null);
  const exportMenuRef = useRef<HTMLDetailsElement>(null);

  const selectSection = useCallback(
    (next: NotebookConsoleSection) => {
      if (next === "wiki") {
        setWikiPageOverride(null);
        setWikiKcOverride(null);
      }
      setActiveSection(next);
      if (typeof window !== "undefined" && window.location.pathname === "/notebooks") {
        const params = new URLSearchParams(window.location.search);
        params.set("tab", next);
        const query = params.toString();
        router?.replace?.(`/notebooks${query ? `?${query}` : ""}`, { scroll: false });
      }
    },
    [router],
  );
  if (initialSection !== prevInitialSection) {
    setPrevInitialSection(initialSection);
    setActiveSection(normalizeSection(initialSection));
  }
  const [outcomes, setOutcomes] = useState<ClassroomOutcomeItem[]>([]);
  const [outcomesLoading, setOutcomesLoading] = useState(false);
  const [outcomesError, setOutcomesError] = useState<string | null>(null);
  const [outcomesNonce, setOutcomesNonce] = useState(0);

  useEffect(() => {
    if (activeSection !== "cheatsheets") return;
    let cancelled = false;
    setOutcomesLoading(true);
    setOutcomesError(null);
    void fetchClassroomOutcomes({ includeBody: true })
      .then((rows) => {
        if (!cancelled) setOutcomes(Array.isArray(rows) ? rows : []);
      })
      .catch((err) => {
        if (!cancelled) {
          setOutcomesError(
            err instanceof Error
              ? err.message
              : t("Unable to load classroom keypoints right now.", {
                  defaultValue: "无法加载课堂精选重点",
                }),
          );
        }
      })
      .finally(() => {
        if (!cancelled) setOutcomesLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [activeSection, outcomesNonce, t]);

  const classroomHighlights = useMemo(
    () =>
      outcomes.filter(
        (item) =>
          item.kind === "note" &&
          item.metadata?.artifact_kind !== "exam_cheatsheet",
      ),
    [outcomes],
  );
  const cheatsheetArchives = useMemo(
    () =>
      outcomes.filter(
        (item) =>
          item.metadata?.artifact_kind === "exam_cheatsheet" ||
          /速查表|Cheatsheet/i.test(item.title),
      ),
    [outcomes],
  );

  const { notebooks } = library;
  const selectedId = courseScope && library.selectedId && !courseScope.notebookIds.includes(library.selectedId)
    ? null
    : library.selectedId;
  // A previous detail remains in the library while the next request is pending.
  // Never label or act on that previous notebook under the new selection.
  const selected = library.selected?.id === selectedId ? library.selected : null;
  const headerNotebook = selected ?? notebooks.find((notebook) => notebook.id === selectedId);
  const courseId = courseScope?.id ?? null;
  const recordRoute = useCallback((notebookId: string, recordId: string | null) => {
    const route = notebookRoute(notebookId, courseId);
    return recordId ? `${route}${route.includes("?") ? "&" : "?"}record=${encodeURIComponent(recordId)}` : route;
  }, [courseId]);

  useEffect(() => {
    setExpandedRecordId(initialRecordId);
  }, [initialNotebookId, initialRecordId]);

  // A saved source remains identifiable after moving it to another collection.
  // Resolve only once the requested detail is current, never from stale data.
  useEffect(() => {
    let cancelled = false;
    if (!initialRecordId) {
      handledRecordRouteRef.current = null;
      pendingRecordRouteRef.current = null;
      return;
    }
    if (!initialNotebookId || library.loading || library.detailLoading || selectedId !== initialNotebookId) return;
    if (selected?.records.some(record => record.id === initialRecordId)) {
      const route = recordRoute(initialNotebookId, initialRecordId);
      const pending = pendingRecordRouteRef.current;
      if (pending && initialRecordId === pending.from) return;
      pendingRecordRouteRef.current = null;
      if (pending && initialRecordId === pending.to) {
        handledRecordRouteRef.current = route;
        return;
      }
      if (handledRecordRouteRef.current !== route && recordRef.current) {
        handledRecordRouteRef.current = route;
        recordRef.current.scrollIntoView({ block: "start" });
      }
      return;
    }
    if (!selected && !library.detailError) return;
    void locateFavoriteRecord(initialRecordId, initialNotebookId).then(collectionId => {
      if (cancelled) return;
      if (collectionId && collectionId !== initialNotebookId && (!courseScope || courseScope.notebookIds.includes(collectionId))) {
        router.replace(recordRoute(collectionId, initialRecordId));
      } else {
        setBanner(t("This favorite is no longer available."));
      }
    }).catch(() => {
      if (!cancelled) setBanner(t("Could not locate this favorite. Try reopening the source link."));
    });
    return () => { cancelled = true; };
  }, [initialRecordId, initialNotebookId, library.loading, library.detailLoading, library.detailError, selected, selectedId, recordRoute, courseScope, router, t]);

  // Default selection, scope repair, create, and delete can all change the
  // visible resource without a click. Keep the address bar canonical too.
  useEffect(() => {
    // Replacing /notebooks?create=1 with a dynamic segment can remount
    // the editor and lose an already-created notebook awaiting its link.
    if (activeSection !== "notebooks" || creating) return;
    if (!selectedId || selectedId === initialNotebookId) return;
    router.replace(notebookRoute(selectedId, courseId));
  }, [activeSection, courseId, creating, initialNotebookId, router, selectedId]);

  // How many notebooks exist *for this visit*. Everything the console counts —
  // the badge, whether a filter box is worth showing, which empty state to use
  // — reads this rather than the whole library, or a course-scoped visit would
  // report numbers the list does not back up.
  const scopedNotebooks = useMemo(
    () =>
      courseScope
        ? notebooks.filter((notebook) =>
            courseScope.notebookIds.includes(notebook.id),
          )
        : notebooks,
    [courseScope, notebooks],
  );

  const visibleNotebooks = useMemo(() => {
    const needle = notebookQuery.trim().toLowerCase();
    if (!needle) return scopedNotebooks;
    return scopedNotebooks.filter((notebook) =>
      `${notebook.name} ${notebook.description ?? ""}`
        .toLowerCase()
        .includes(needle),
    );
  }, [scopedNotebooks, notebookQuery]);

  // The library opens the most recent notebook by default, which under a course
  // scope can be one the course does not reference — the list then shows one
  // notebook while the pane beside it shows another. Pull the selection back
  // inside the scope, and when the scope is empty clear it outright: a course
  // with no notebooks must not leave some other course's notes on screen next
  // to a list that says there are none.
  const scopedSelect = library.select;
  useEffect(() => {
    if (!courseScope) return;
    if (selectedId && courseScope.notebookIds.includes(selectedId)) return;
    scopedSelect(scopedNotebooks.length ? scopedNotebooks[0].id : null);
  }, [courseScope, scopedNotebooks, scopedSelect, selectedId]);

  const visibleRecords = useMemo(() => {
    const records = selected?.records ?? [];
    const needle = recordQuery.trim().toLowerCase();
    if (!needle) return records;
    return records.filter((record) => record.id === initialRecordId ||
      `${record.title} ${record.summary ?? ""} ${record.output ?? ""}`
        .toLowerCase()
        .includes(needle),
    );
  }, [selected, recordQuery, initialRecordId]);

  const handleCreate = useCallback(async () => {
    const name = pendingLink?.name ?? newName.trim();
    const workspaceId = courseScope?.workspaceId ?? activeWorkspaceId();
    if (!name || createRequest.current || activeWorkspaceId() !== workspaceId) return;
    const request = Symbol();
    createRequest.current = request;
    const isCurrent = () => createRequest.current === request && activeWorkspaceId() === workspaceId;
    setSavingNotebook(true);
    setBanner(null);
    let createdId = pendingLink?.createdId ?? null;
    try {
      if (courseScope) {
        // library.create also opens the detail. A scoped notebook may only
        // become selectable once its course link has been confirmed.
        if (!createdId) {
          const created = await createNotebook({ name, description: newDescription.trim() });
          if (!isCurrent()) return;
          createdId = created.id;
          setPendingLink({ createdId, name });
        }
        await attachCourseResource(courseScope.id, {
          kind: "notebook",
          ref_id: createdId,
          label: name,
        });
        if (!isCurrent()) return;
        setPendingLink(null);
        onScopeChanged?.();
      } else {
        createdId = await library.create(name, newDescription);
        if (!isCurrent() || !createdId) return;
      }
      router.push(notebookRoute(createdId, courseId, workspaceId));
      setNewName("");
      setNewDescription("");
      setCreating(false);
    } catch (err) {
      if (isCurrent()) {
        setBanner(createdId && courseScope
          ? t("notebooks.linkFailed")
          : err instanceof Error ? err.message : String(err));
      }
    } finally {
      if (createRequest.current === request) {
        createRequest.current = null;
        setSavingNotebook(false);
      }
    }
  }, [courseId, courseScope, library, newName, newDescription, onScopeChanged, pendingLink, router, t]);

  const beginNotebookEdit = useCallback((notebook: NotebookSummary) => {
    setMetaName(notebook.name);
    setMetaDescription(notebook.description ?? "");
    setMetaColor(notebook.color ?? SWATCHES[0]);
    setEditingNotebookId(notebook.id);
  }, []);

  const saveMeta = useCallback(async () => {
    if (!editingNotebookId || !metaName.trim()) return;
    try {
      await library.rename(editingNotebookId, {
        name: metaName.trim(),
        description: metaDescription.trim(),
        color: metaColor,
      });
      setEditingNotebookId(null);
    } catch (err) {
      setBanner(err instanceof Error ? err.message : String(err));
    }
  }, [editingNotebookId, library, metaName, metaDescription, metaColor]);

  const handleDeleteNotebook = useCallback(async () => {
    if (!selected) return;
    const name = selected.name;
    setDeleting(true);
    try {
      await library.remove(selected.id);
      router.replace(notebookRoute(null, courseId));
      notify(t('Deleted "{{name}}"', { name }), { tone: "success" });
      setConfirmingDelete(false);
      setEditingNotebookId(null);
    } catch (err) {
      setBanner(err instanceof Error ? err.message : String(err));
    } finally {
      setDeleting(false);
    }
  }, [courseId, library, router, selected, t]);

  const handleExport = useCallback(async () => {
    if (!selected) return;
    try {
      const markdown = await exportNotebookMarkdown(selected.id);
      const blob = new Blob([markdown], {
        type: "text/markdown;charset=utf-8",
      });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `${selected.name || selected.id}.md`;
      anchor.click();
      URL.revokeObjectURL(url);
      notify(t("Notebook exported"), { tone: "success" });
    } catch (err) {
      setBanner(err instanceof Error ? err.message : String(err));
    }
  }, [selected, t]);

  const handleBatchConvertFlashcards = useCallback(async () => {
    if (!selected || !selected.records.length || convertingCards) return;
    const eligible = selected.records
      .map((rec) => ({
        quote: (rec.output || rec.title || "").trim(),
        note: (rec.user_query || rec.title || "").trim(),
      }))
      .filter((item) => item.quote.length >= 12)
      .slice(0, 12);
    if (!eligible.length) {
      notify(t("No clips are long enough to turn into flashcards yet."), { tone: "info" });
      return;
    }
    setConvertingCards(true);
    setBanner(null);
    let created = 0;
    try {
      for (const item of eligible) {
        await convertAnnotationToCard({
          quote: item.quote.slice(0, 1200),
          note: item.note.slice(0, 300),
          material_title: selected.name,
          source_kind: "reading",
        });
        created += 1;
      }
      notifyClosedLoopUpdated();
      notify(
        t("Added {{count}} flashcards to your review queue", { count: created }),
        { tone: "success" },
      );
    } catch (err) {
      if (created > 0) {
        notifyClosedLoopUpdated();
        notify(
          t("Added {{count}} flashcards to your review queue", { count: created }),
          { tone: "info" },
        );
      }
      setBanner(err instanceof Error ? err.message : String(err));
    } finally {
      setConvertingCards(false);
    }
  }, [convertingCards, selected, t]);

  const openSession = useCallback(
    (sessionId: string) => {
      router.push(`/chat/${encodeURIComponent(sessionId)}`);
    },
    [router],
  );

  if (activeSection === "notebooks" && library.loading) {
    return (
      <div role="status" className="flex h-full items-center justify-center">
        <Loader2 aria-hidden className="h-5 w-5 animate-spin motion-reduce:animate-none text-[var(--muted-foreground)]" />
        <span className="sr-only">{t("Loading...")}</span>
      </div>
    );
  }

  const sectionTabs: ReadonlyArray<{
    id: NotebookConsoleSection;
    testId: string;
    label: string;
  }> = [
    {
      id: "wiki",
      testId: "notebooks-tab-wiki",
      label: t("v1_1_wiki.tabs.wiki", { defaultValue: "Knowledge Wiki" }),
    },
    {
      id: "cheatsheets",
      testId: "notebooks-tab-highlights",
      label: t("v1_1_wiki.tabs.cheatsheets", {
        defaultValue: "Cheatsheets & Keypoints",
      }),
    },
    {
      id: "mistakes",
      testId: "notebooks-tab-mistakes",
      label: t("v1_1_wiki.tabs.mistakes", {
        defaultValue: "Mistake Archive",
      }),
    },
    {
      id: "notebooks",
      testId: "notebooks-tab-notebooks",
      label: t("v1_1_wiki.tabs.notebooks", {
        defaultValue: "Inspiration Clips",
      }),
    },
    {
      id: "journal",
      testId: "notebooks-tab-journal",
      label: t("Learning journal"),
    },
  ];

  return (
    <div className="flex h-full min-h-0 min-w-0 flex-col bg-[var(--background)]">
      {/* ── Top unified notes workspace switch ────────────────── */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--card)] px-3 py-2 sm:px-4">
        <div
          ref={sectionTabsRef}
          role="radiogroup"
          aria-label={t("Notebook section switch", {
            defaultValue: "笔记与重点视图切换",
          })}
          className="lk-seg flex-wrap"
        >
          {sectionTabs.map((tab, idx) => {
            const checked = activeSection === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                role="radio"
                data-testid={tab.testId}
                aria-checked={checked}
                tabIndex={checked ? 0 : -1}
                onClick={() => selectSection(tab.id)}
                onKeyDown={(event) => {
                  if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) {
                    return;
                  }
                  event.preventDefault();
                  const nextIdx =
                    event.key === "Home"
                      ? 0
                      : event.key === "End"
                        ? sectionTabs.length - 1
                        : event.key === "ArrowRight"
                          ? (idx + 1) % sectionTabs.length
                          : (idx - 1 + sectionTabs.length) % sectionTabs.length;
                  const nextTab = sectionTabs[nextIdx];
                  selectSection(nextTab.id);
                  sectionTabsRef.current
                    ?.querySelector<HTMLButtonElement>(`[data-testid="${nextTab.testId}"]`)
                    ?.focus();
                }}
                className="min-h-[40px] px-3 text-[13px]"
              >
                {tab.label}
              </button>
            );
          })}
        </div>

        <details ref={exportMenuRef} className="relative" data-testid="notebooks-export-sync-menu">
          <summary className="inline-flex min-h-9 cursor-pointer list-none items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-[12px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]">
            <Download size={13} aria-hidden="true" />
            <span>{t("notebooks.exportAndSync", { defaultValue: "导出与同步" })}</span>
            <ChevronDown size={13} aria-hidden="true" className="opacity-70" />
          </summary>
          <div
            role="menu"
            className="absolute right-0 top-[calc(100%+6px)] z-30 min-w-[210px] rounded-xl border border-[var(--border)] bg-[var(--popover)] p-1.5 text-[var(--popover-foreground)] shadow-[var(--shadow-raised)]"
          >
            <button
              type="button"
              role="menuitem"
              data-testid="notebooks-export-infographic-btn"
              onMouseEnter={() => {
                void import("@/components/learning/InfographicExportModal");
              }}
              onClick={() => {
                exportMenuRef.current?.removeAttribute("open");
                setInfographicOpen(true);
              }}
              className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--accent)]"
            >
              <ImageIcon size={14} aria-hidden="true" className="shrink-0 text-[var(--muted-foreground)]" />
              <span>{t("Export 2x Infographic")}</span>
            </button>
            <button
              type="button"
              role="menuitem"
              data-testid="notebooks-export-anki-btn"
              onMouseEnter={() => {
                void import("@/components/learning/practice/PracticeExportModal");
              }}
              onClick={() => {
                exportMenuRef.current?.removeAttribute("open");
                setAnkiExportOpen(true);
              }}
              className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--accent)]"
            >
              <Package size={14} aria-hidden="true" className="shrink-0 text-[var(--muted-foreground)]" />
              <span>{t("Export Anki (.apkg)")}</span>
            </button>
            <button
              type="button"
              role="menuitem"
              data-testid="notebooks-webdav-sync-btn"
              onMouseEnter={() => {
                void import("@/features/settings/sections/mobile-sync/WebDavSettings");
              }}
              onClick={() => {
                exportMenuRef.current?.removeAttribute("open");
                setWebdavOpen(true);
              }}
              className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--accent)]"
            >
              <Cloud size={14} aria-hidden="true" className="shrink-0 text-[var(--muted-foreground)]" />
              <span>{t("WebDAV Encrypted Sync")}</span>
            </button>
          </div>
        </details>
      </div>

      {activeSection === "wiki" ? (
        <LazyWikiConsoleView
          initialKcId={wikiKcOverride ?? initialKcId}
          initialPageKey={wikiPageOverride}
          onOpenMistakeArchive={() => selectSection("mistakes")}
        />
      ) : activeSection === "mistakes" ? (
        <LazyMistakeArchiveView
          workspaceId={activeWorkspaceId()}
          onOpenWikiPage={(pageKey, kcId) => {
            setWikiPageOverride(pageKey?.trim() || null);
            setWikiKcOverride(kcId?.trim() || null);
            setActiveSection("wiki");
            if (typeof window !== "undefined" && window.location.pathname === "/notebooks") {
              const params = new URLSearchParams(window.location.search);
              params.set("tab", "wiki");
              router?.replace?.(`/notebooks?${params.toString()}`, { scroll: false });
            }
          }}
        />
      ) : activeSection === "journal" ? (
        <div className="min-h-0 flex-1 overflow-y-auto" data-testid="notebooks-journal-panel">
          <div className="mx-auto w-full max-w-4xl px-5 py-6 sm:px-8">
            <LazyLearningJournalPanel />
          </div>
        </div>
      ) : (
      <div className="flex min-h-0 min-w-0 flex-1 flex-col md:flex-row">
      {/* ── Notebook rail ─────────────────────────────────── */}
      {activeSection === "notebooks" ? (
      <aside className="flex max-h-[40%] min-h-0 w-full shrink-0 flex-col overflow-y-auto border-b border-[var(--border)] md:max-h-none md:w-[250px] md:overflow-y-visible md:border-b-0 md:border-r">
        <div className="flex shrink-0 flex-col gap-2.5 px-3 pb-2.5 pt-3">
          <Link
            href="/space"
            className="group inline-flex w-fit items-center gap-1.5 text-[12px] text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)] md:hidden"
          >
            <ArrowLeft
              size={13}
              strokeWidth={1.8}
              className="transition-transform group-hover:-translate-x-0.5"
            />
            {t("Learning Space")}
          </Link>

          <div className="flex items-center justify-between gap-1.5">
            <h2 className="flex min-w-0 flex-1 items-center gap-1.5 font-serif text-[14px] font-semibold tracking-tight text-[var(--foreground)]">
              <span className="truncate">{t("Inspiration Clips")}</span>
              <span className="shrink-0 rounded-full bg-[var(--muted)] px-1.5 py-0.5 text-[12px] font-normal tabular-nums text-[var(--muted-foreground)]">
                {scopedNotebooks.length}
              </span>
            </h2>
            <div className="flex shrink-0 items-center gap-0.5">
              <Tooltip label={t("closedLoop.cheatsheetBtn")} side="top">
                <button
                  type="button"
                  data-testid="notebook-open-cheatsheet-btn"
                  onMouseEnter={() => {
                    void import("@/components/learning/ExamCheatsheetModal");
                  }}
                  onClick={() => {
                    setCheatsheetPathId(undefined);
                    setCheatsheetOpen(true);
                  }}
                  aria-label={t("closedLoop.cheatsheetBtn")}
                  className="rounded-md p-1 text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
                >
                  <FileText size={15} />
                </button>
              </Tooltip>
              <Tooltip label={t("wave2Docs.importNoteBtn")} side="top">
                <button
                  type="button"
                  data-testid="notebook-import-doc-btn"
                  onMouseEnter={() => {
                    void import("@/components/notebook/NoteDocumentImportModal");
                  }}
                  onClick={() => setImportDocOpen(true)}
                  aria-label={t("wave2Docs.importNoteBtn")}
                  className="rounded-md p-1 text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
                >
                  <FileUp size={15} aria-hidden="true" />
                </button>
              </Tooltip>
              <Tooltip label={t("New notebook")} side="top">
                <button
                  type="button"
                  disabled={savingNotebook || !!pendingLink}
                  onClick={() => setCreating((v) => !v)}
                  aria-label={t("New notebook")}
                  aria-expanded={creating}
                  className="rounded-md p-1 text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
                >
                  <Plus size={15} />
                </button>
              </Tooltip>
            </div>
          </div>

          {creating && (
            <div className="flex flex-col gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] p-2">
              <input
                aria-label={t("Notebook name")}
                autoFocus
                disabled={savingNotebook || !!pendingLink}
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                onKeyDown={(e) => {
                  if (e.nativeEvent.isComposing || e.keyCode === 229) return;
                  if (e.key === "Enter") void handleCreate();
                  if (e.key === "Escape") setCreating(false);
                }}
                placeholder={t("Notebook name")}
                className="rounded-md border border-[var(--border)] bg-[var(--background)] px-2 py-1.5 text-[12.5px] text-[var(--foreground)] outline-none focus:border-primary/50"
              />
              <input
                aria-label={t("Description (optional)")}
                disabled={savingNotebook || !!pendingLink}
                value={newDescription}
                onChange={(e) => setNewDescription(e.target.value)}
                onKeyDown={(e) => {
                  if (e.nativeEvent.isComposing || e.keyCode === 229) return;
                  if (e.key === "Enter") void handleCreate();
                  if (e.key === "Escape") setCreating(false);
                }}
                placeholder={t("Description (optional)")}
                className="rounded-md border border-[var(--border)] bg-[var(--background)] px-2 py-1.5 text-[12px] text-[var(--foreground)] outline-none focus:border-primary/50"
              />
              <div className="flex gap-1.5">
                <button
                  type="button"
                  onClick={() => void handleCreate()}
                  disabled={savingNotebook || !newName.trim()}
                  className="flex-1 rounded-md bg-[var(--primary)] px-2 py-1.5 text-[12px] font-medium text-[var(--primary-foreground)] disabled:opacity-40"
                >
                  {savingNotebook ? t("Loading…") : pendingLink ? t("notebooks.retryLink") : t("Create")}
                </button>
                <button
                  type="button"
                  disabled={savingNotebook}
                  onClick={() => {
                    if (pendingLink) {
                      setPendingLink(null);
                      setNewName("");
                      setNewDescription("");
                      setBanner(null);
                    }
                    setCreating(false);
                  }}
                  className="rounded-md border border-[var(--border)] px-2 py-1.5 text-[12px] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                >
                  {pendingLink && !savingNotebook ? t("notebooks.keepUnlinked") : t("Cancel")}
                </button>
              </div>
            </div>
          )}

          {courseScope ? (
            <div className="flex items-center gap-1.5 rounded-md border border-[var(--border)] bg-[var(--card)] py-1 pl-2 pr-1 text-[12px] text-[var(--muted-foreground)]">
              <School size={11} strokeWidth={1.8} className="shrink-0" />
              <Link
                href={`/courses/${courseScope.id}`}
                className="min-w-0 flex-1 truncate transition-colors hover:text-[var(--foreground)]"
              >
                {courseScope.name || t("This course")}
              </Link>
              <Link
                href="/notebooks"
                aria-label={t("Show every notebook")}
                className="shrink-0 rounded p-0.5 transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
              >
                <X size={11} />
              </Link>
            </div>
          ) : null}

          {scopedNotebooks.length > 6 && (
            <div className="relative">
              <Search
                size={12}
                className="pointer-events-none absolute left-2 top-1/2 -translate-y-1/2 text-[var(--muted-foreground)]"
              />
              <input
                aria-label={t("Filter notebooks")}
                value={notebookQuery}
                onChange={(e) => setNotebookQuery(e.target.value)}
                placeholder={t("Filter notebooks")}
                className="w-full rounded-md border border-[var(--border)] bg-[var(--background)] py-1.5 pl-7 pr-2 text-[12px] text-[var(--foreground)] outline-none focus:border-primary/50"
              />
            </div>
          )}
        </div>

        <nav aria-label={t("Notebooks")} className="min-h-0 flex-1 overflow-y-auto px-2 pb-3">
          {visibleNotebooks.map((notebook) => {
            const active = selectedId === notebook.id;
            if (editingNotebookId === notebook.id) {
              return (
                <form
                  key={notebook.id}
                  aria-label={t("Edit notebook")}
                  className="mb-0.5 flex flex-col gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] p-2"
                  onSubmit={(event) => {
                    event.preventDefault();
                    void saveMeta();
                  }}
                >
                  <input
                    autoFocus
                    aria-label={t("Notebook name")}
                    value={metaName}
                    onChange={(e) => setMetaName(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Escape") setEditingNotebookId(null);
                    }}
                    placeholder={t("Notebook name")}
                    className="rounded-md border border-[var(--border)] bg-[var(--background)] px-2 py-1.5 text-[12.5px] text-[var(--foreground)] outline-none focus:border-primary/50"
                  />
                  <input
                    aria-label={t("Description (optional)")}
                    value={metaDescription}
                    onChange={(e) => setMetaDescription(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Escape") setEditingNotebookId(null);
                    }}
                    placeholder={t("Description (optional)")}
                    className="rounded-md border border-[var(--border)] bg-[var(--background)] px-2 py-1.5 text-[12px] text-[var(--foreground)] outline-none focus:border-primary/50"
                  />
                  <div className="flex items-center gap-1.5">
                    <div className="flex items-center gap-1">
                      {SWATCHES.map((swatch) => (
                        <button
                          key={swatch}
                          type="button"
                          onClick={() => setMetaColor(swatch)}
                          aria-label={swatch}
                          className={`h-3.5 w-3.5 rounded-full transition-transform ${
                            metaColor === swatch
                              ? "ring-2 ring-foreground/40 ring-offset-1 ring-offset-[var(--card)]"
                              : "hover:scale-110"
                          }`}
                          style={{ backgroundColor: swatch }}
                        />
                      ))}
                    </div>
                    <button
                      type="button"
                      onClick={() => setEditingNotebookId(null)}
                      className="ml-auto rounded-md border border-[var(--border)] px-2 py-1 text-xs text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                    >
                      {t("Cancel")}
                    </button>
                    <button
                      type="submit"
                      disabled={!metaName.trim()}
                      className="rounded-md border border-primary/35 bg-[var(--accent)] px-2 py-1 text-xs font-medium text-[var(--accent-foreground)] disabled:opacity-40"
                    >
                      {t("Save")}
                    </button>
                  </div>
                </form>
              );
            }

            return (
              <div
                key={notebook.id}
                style={{
                  contentVisibility: "auto",
                  containIntrinsicSize: "auto 44px",
                }}
                className={`group/nb relative mb-0.5 flex w-full items-start gap-2 rounded-lg py-2 pl-3 pr-2 text-left transition-[background-color,color] duration-150 focus-visible:outline-transparent forced-colors:focus-visible:outline-[Highlight] focus-visible:ring-2 focus-visible:ring-primary/40 ${
                  active
                    ? "bg-primary/10"
                    : "hover:bg-muted/50"
                }`}
              >
                {/* A left rail on the active row: the dot alone carries the
                    notebook's colour, not its selected state. */}
                <span
                  aria-hidden
                  className={`absolute left-0 top-1/2 w-[2.5px] -translate-y-1/2 rounded-r-full bg-[var(--primary)] transition-[height,opacity] ${
                    active ? "h-[62%] opacity-100" : "h-0 opacity-0"
                  }`}
                />
                <span
                  aria-hidden
                  className="mt-1.5 h-2 w-2 shrink-0 rounded-full"
                  style={{ backgroundColor: notebook.color || "var(--folder-violet)" }}
                />
                <button
                  type="button"
                  onClick={() => {
                    setActiveSection("notebooks");
                    library.select(notebook.id);
                    router.push(notebookRoute(notebook.id, courseId));
                  }}
                  aria-current={active ? "true" : undefined}
                  className="flex min-w-0 flex-1 items-start gap-2 text-left focus-visible:outline-transparent forced-colors:focus-visible:outline-[Highlight]"
                >
                  <span className="min-w-0 flex-1">
                    <span className="flex items-center gap-1.5">
                      <span
                        className={`min-w-0 flex-1 truncate text-[12.5px] ${active ? "font-semibold text-[var(--foreground)]" : "font-medium text-foreground/85"}`}
                      >
                        {notebook.name}
                      </span>
                      {notebook.unreadable ? (
                        <AlertTriangle
                          size={11}
                          className="shrink-0 text-[var(--destructive)]"
                        />
                      ) : (
                        <span className="shrink-0 text-xs tabular-nums text-[var(--muted-foreground)]">
                          {notebook.record_count ?? 0}
                        </span>
                      )}
                    </span>
                    {notebook.description && (
                      <span className="mt-0.5 block truncate text-xs text-[var(--muted-foreground)]">
                        {notebook.description}
                      </span>
                    )}
                  </span>
                </button>
                <Tooltip label={t("Edit notebook")} side="bottom">
                  <button
                    type="button"
                    aria-label={t("Edit notebook")}
                    onClick={() => beginNotebookEdit(notebook)}
                    className="mt-0.5 inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-md text-[var(--muted-foreground)] opacity-60 transition-[background-color,color,opacity,transform] duration-150 active:scale-[0.97] hover:bg-[var(--muted)] hover:text-[var(--foreground)] hover:opacity-100 focus-visible:bg-[var(--muted)] focus-visible:text-[var(--foreground)] focus-visible:opacity-100 focus-visible:outline-transparent forced-colors:focus-visible:outline-[Highlight]"
                  >
                    <Pencil size={12} />
                  </button>
                </Tooltip>
              </div>
            );
          })}
          {!library.error && !visibleNotebooks.length && (
            <p
              data-test="notebooks-empty"
              className="px-2 py-8 text-center text-[12px] text-[var(--muted-foreground)]"
            >
              {scopedNotebooks.length
                ? t("No notebooks match your filter.")
                : t("No notebooks yet.")}
            </p>
          )}
        </nav>
      </aside>
      ) : null}

      {/* ── Records ───────────────────────────────────────── */}
      <section className="flex min-h-0 min-w-0 flex-1 flex-col">
        {banner && (
          <div
            role="alert"
            className="flex items-center gap-2 border-b border-destructive/30 bg-destructive/10 px-4 py-2 text-[12px] text-[var(--destructive)]"
          >
            <AlertTriangle size={13} />
            <span className="flex-1">{banner}</span>
            <button type="button" onClick={() => setBanner(null)}>
              <X size={13} />
            </button>
          </div>
        )}

        {activeSection === "cheatsheets" ? (
          <div
            data-testid="notebooks-highlights-panel"
            className="flex min-h-0 flex-1 flex-col overflow-y-auto p-4 sm:p-6"
          >
            <header className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border)] pb-4">
              <div>
                <h2 className="font-serif text-[18px] font-semibold text-[var(--foreground)]">
                  {t("Selected Classroom Keypoints", {
                    defaultValue: "课堂精选重点（我的重点）与 A4 速查表",
                  })}
                </h2>
                <p className="mt-0.5 text-[13px] text-[var(--muted-foreground)]">
                  {t("Collects pinned whiteboard keypoints and A4 cheatsheets across courses for review or printing.", {
                    defaultValue:
                      "白板课堂中标记的公式解剖与易错陷阱会自动汇入此处，并置顶合入 A4 考前速查表。",
                  })}
                </p>
              </div>
              <button
                type="button"
                data-testid="notebooks-generate-cheatsheet-btn"
                onMouseEnter={() => {
                  void import("@/components/learning/ExamCheatsheetModal");
                }}
                onClick={() => {
                  setCheatsheetPathId(undefined);
                  setCheatsheetOpen(true);
                }}
                className="inline-flex min-h-9 items-center gap-1.5 rounded-xl bg-[var(--primary)] px-3.5 py-1.5 text-[13px] font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90"
              >
                <FileText size={14} aria-hidden="true" />
                <span>
                  {t("Generate A4 Cheatsheet", {
                    defaultValue: "生成 A4 考前速查表",
                  })}
                </span>
              </button>
            </header>

            {outcomesLoading ? (
              <div className="flex items-center gap-2 py-10 text-[13px] text-[var(--muted-foreground)]">
                <Loader2
                  size={16}
                  className="animate-spin motion-reduce:animate-none"
                  aria-hidden="true"
                />
                <span>{t("Loading...")}</span>
              </div>
            ) : outcomesError ? (
              <ConsoleNotice
                tone="error"
                title={t("Unable to load classroom keypoints right now.", {
                  defaultValue: "无法加载课堂精选重点",
                })}
                detail={outcomesError}
                action={
                  <button
                    type="button"
                    onClick={() => setOutcomesNonce((n) => n + 1)}
                    className="rounded-lg border border-[var(--border)] bg-[var(--secondary)] px-3.5 py-1.5 text-[12.5px] font-medium text-[var(--foreground)] hover:border-[var(--primary)]"
                  >
                    {t("Retry")}
                  </button>
                }
              />
            ) : (
              <div className="mt-5 flex flex-col gap-6">
                <section className="space-y-3">
                  <div className="flex items-center justify-between">
                    <h3 className="text-[14px] font-semibold text-[var(--foreground)]">
                      {t("Pinned Classroom Notes ({{count}})", {
                        count: classroomHighlights.length,
                        defaultValue: "课堂精选重点 ({{count}})",
                      })}
                    </h3>
                  </div>

                  {classroomHighlights.length > 0 ? (
                    <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
                      {classroomHighlights.map((item) => {
                        const kcLabel = resolveClassroomOutcomeKcLabel(item);
                        return (
                        <article
                          key={item.id}
                          data-testid={`notebooks-highlight-card-${item.id}`}
                          className="flex flex-col justify-between gap-3 rounded-xl border border-[var(--border)] bg-[var(--card)] p-4"
                        >
                          <div className="space-y-2">
                            <div className="flex items-start justify-between gap-2">
                              <h4 className="font-serif text-[15px] font-semibold text-[var(--foreground)]">
                                <InlineMathText text={item.title} inlineDisplayMath />
                              </h4>
                              {kcLabel ? (
                                <span className="shrink-0 rounded-full bg-[var(--dt-state-familiar-wash)] px-2.5 py-0.5 text-[12.5px] font-medium text-[var(--dt-state-familiar)]">
                                  <InlineMathText text={kcLabel} inlineDisplayMath />
                                </span>
                              ) : null}
                            </div>
                            {item.body ? (
                              <div className="prose prose-sm max-w-none text-[13.5px] leading-relaxed text-[var(--foreground-secondary)]">
                                <MarkdownRenderer content={item.body} />
                              </div>
                            ) : null}
                          </div>

                          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border)] pt-2.5">
                            <span className="text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
                              {new Date(
                                item.updated_at * 1000,
                              ).toLocaleDateString()}
                            </span>
                            {item.metadata?.path_id ? (
                              <button
                                type="button"
                                onMouseEnter={() => {
                                  void import("@/components/learning/ExamCheatsheetModal");
                                }}
                                onClick={() => {
                                  setCheatsheetPathId(
                                    String(item.metadata?.path_id),
                                  );
                                  setCheatsheetOpen(true);
                                }}
                                className="inline-flex items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-[12.5px] font-medium text-[var(--primary)] hover:border-[var(--primary)]"
                              >
                                <FileText size={12} aria-hidden="true" />
                                <span>
                                  {t("Open / Print A4", {
                                    defaultValue: "生成本课速查表",
                                  })}
                                </span>
                              </button>
                            ) : null}
                          </div>
                        </article>
                        );
                      })}
                    </div>
                  ) : (
                    <p className="py-4 text-center text-[13px] text-[var(--muted-foreground)]">
                      {t("Pin keypoints during a whiteboard lesson to collect formulas, charts, and notes here.", {
                        defaultValue:
                          "暂无课堂精选重点。在白板课中点击「记重点」即可自动收录到这里。",
                      })}
                    </p>
                  )}
                </section>

                <section className="space-y-3">
                  <h3 className="text-[14px] font-semibold text-[var(--foreground)]">
                    {t("A4 Cheatsheet Archive ({{count}})", {
                      count: cheatsheetArchives.length,
                      defaultValue: "A4 速查表档案 ({{count}})",
                    })}
                  </h3>
                  {cheatsheetArchives.length > 0 ? (
                    <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
                      {cheatsheetArchives.map((sheet) => (
                        <article
                          key={sheet.id}
                          data-testid={`notebooks-cheatsheet-archive-${sheet.id}`}
                          className="flex flex-col gap-2 rounded-xl border border-[var(--border)] bg-[var(--card)] p-4"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <h4 className="font-serif text-[15px] font-semibold text-[var(--foreground)]">
                              {sheet.title}
                            </h4>
                            <span className="text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
                              {new Date(
                                sheet.updated_at * 1000,
                              ).toLocaleDateString()}
                            </span>
                          </div>
                          {sheet.body ? (
                            <div className="max-h-60 overflow-y-auto rounded-lg border border-[var(--border)] bg-[var(--background)] p-3 text-[13px]">
                              <MarkdownRenderer content={sheet.body} />
                            </div>
                          ) : null}
                        </article>
                      ))}
                    </div>
                  ) : (
                    <p className="py-4 text-center text-[13px] text-[var(--muted-foreground)]">
                      {t("No A4 cheatsheets generated yet. Use the button above to create one.", {
                        defaultValue:
                          "尚未保存 A4 速查表档案，点击右上角按钮即可生成并保存。",
                      })}
                    </p>
                  )}
                </section>
              </div>
            )}
          </div>
        ) : library.error ? (
          <ConsoleNotice
            tone="error"
            title={t("Could not load your notebooks")}
            detail={library.error}
            action={
              <button
                type="button"
                onClick={() => void library.reload()}
                className="rounded-lg border border-[var(--border)] bg-[var(--secondary)] px-3.5 py-1.5 text-xs font-medium text-[var(--foreground)] hover:border-[var(--primary)]"
              >
                {t("Retry")}
              </button>
            }
          />
        ) : !selected && !library.detailLoading ? (
          <ConsoleNotice
            tone={library.detailError ? "error" : "empty"}
            title={
              library.detailError
                ? t("This notebook could not be opened")
                : courseScope && scopedNotebooks.length === 0
                  ? t("This course has no notebook yet")
                  : t("No notebook selected")
            }
            detail={
              library.detailError ??
              (courseScope && scopedNotebooks.length === 0
                ? t(
                    "Make one here and it joins this course — its notes then travel with everything else in it.",
                  )
                : t(
                    "Pick a notebook on the left, or create one to get started.",
                  ))
            }
          />
        ) : (
          <>
            <header className="flex shrink-0 flex-col gap-2 border-b border-[var(--border)] px-4 py-3">
              <div className="flex items-start gap-2.5 md:items-center">
                <span
                  aria-hidden
                  className="h-2.5 w-2.5 shrink-0 rounded-full"
                  style={{ backgroundColor: headerNotebook?.color || "var(--folder-violet)" }}
                />
                <div className="min-w-0 flex-1">
                  <h2 className="break-words text-[14.5px] font-semibold tracking-tight text-[var(--foreground)] md:truncate">
                    {headerNotebook?.name || t("Loading...")}
                  </h2>
                  {headerNotebook?.description && (
                    <p className="break-words text-xs text-[var(--muted-foreground)] md:truncate">
                      {headerNotebook.description}
                    </p>
                  )}
                </div>
                {selected && !library.detailLoading && (
                  <span className="shrink-0 text-xs tabular-nums text-[var(--muted-foreground)]">
                    {selected.records.length} {t("records")}
                  </span>
                )}
                <div className="flex shrink-0 items-center gap-1">
                  {selected && selected.records.length > 0 && !library.detailLoading && (
                    <Tooltip label={t("Batch to flashcards")} side="bottom">
                      <button
                        type="button"
                        data-testid="clips-to-flashcards-btn"
                        aria-label={t("Batch to flashcards")}
                        disabled={convertingCards}
                        onClick={() => void handleBatchConvertFlashcards()}
                        className="inline-flex h-7 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 text-xs font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)] disabled:opacity-50"
                      >
                        {convertingCards ? (
                          <Loader2 size={12.5} className="animate-spin" aria-hidden="true" />
                        ) : (
                          <Layers size={12.5} aria-hidden="true" />
                        )}
                        <span className="hidden md:inline">{t("Batch to flashcards")}</span>
                      </button>
                    </Tooltip>
                  )}
                  <HeaderAction
                    label={t("Export as Markdown")}
                    icon={Download}
                    disabled={!selected || library.detailLoading}
                    onClick={() => void handleExport()}
                  />
                  <HeaderAction
                    label={t("Delete notebook")}
                    icon={Trash2}
                    tone="danger"
                    disabled={!selected || library.detailLoading}
                    onClick={() => setConfirmingDelete(true)}
                  />
                </div>
              </div>

              {(selected?.records.length ?? 0) > 1 && (
                <div className="relative">
                  <Search
                    size={12}
                    className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-[var(--muted-foreground)]"
                  />
                  <input
                    aria-label={t("Search records in this notebook")}
                    value={recordQuery}
                    onChange={(e) => setRecordQuery(e.target.value)}
                    placeholder={t("Search records in this notebook")}
                    className="w-full rounded-lg border border-[var(--border)] bg-[var(--background)] py-1.5 pl-8 pr-2 text-[12px] text-[var(--foreground)] outline-none focus:border-primary/50"
                  />
                </div>
              )}
            </header>

            <div aria-busy={library.detailLoading} className="min-h-0 flex-1 overflow-y-auto">
              {library.detailLoading ? (
                <div role="status" className="flex h-full items-center justify-center">
                  <Loader2 aria-hidden className="h-5 w-5 animate-spin text-[var(--muted-foreground)]" />
                  <span className="sr-only">{t("Loading...")}</span>
                </div>
              ) : visibleRecords.length ? (
                <div className="divide-y divide-border/70">
                  {visibleRecords.map((record) => (
                    <div key={record.id} ref={record.id === initialRecordId ? recordRef : undefined}>
                    <NotebookRecordRow
                      record={record}
                      notebooks={scopedNotebooks}
                      currentNotebookId={selected!.id}
                      expanded={expandedRecordId === record.id}
                      onToggle={() => {
                        const nextId = expandedRecordId === record.id ? null : record.id;
                        pendingRecordRouteRef.current = { from: initialRecordId, to: nextId };
                        setExpandedRecordId(nextId);
                        const route = recordRoute(selected!.id, nextId);
                        handledRecordRouteRef.current = route;
                        router.replace(route, { scroll: false });
                      }}
                      onEdit={library.editRecord}
                      onDelete={library.removeRecord}
                      onRelocate={library.relocateRecord}
                      onOpenSession={openSession}
                    />
                    </div>
                  ))}
                </div>
              ) : (
                <ConsoleNotice
                  tone="empty"
                  title={
                    recordQuery
                      ? t("No records match your search")
                      : t("This notebook is empty")
                  }
                  detail={
                    recordQuery
                      ? t("Try a different word.")
                      : t("notebook.emptyDetail", {
                          defaultValue: "Save something to it from a chat or reading session.",
                        })
                  }
                />
              )}
            </div>
          </>
        )}
      </section>
      </div>
      )}

      <ConfirmDialog
        open={confirmingDelete && Boolean(selected)}
        title={t("Delete this notebook?")}
        confirmLabel={t("Delete")}
        tone="danger"
        busy={deleting}
        onConfirm={() => void handleDeleteNotebook()}
        onCancel={() => setConfirmingDelete(false)}
      >
        <p className="text-[13px] leading-relaxed text-[var(--muted-foreground)]">
          {(selected?.record_count ?? 0) > 0
            ? t(
                '"{{name}}" and its {{count}} records will be deleted. This cannot be undone.',
                {
                  name: selected?.name ?? "",
                  count: selected?.record_count ?? 0,
                },
              )
            : t('"{{name}}" will be deleted.', { name: selected?.name ?? "" })}
        </p>
      </ConfirmDialog>
      {cheatsheetOpen ? (
        <ExamCheatsheetModal
          open={cheatsheetOpen}
          pathId={cheatsheetPathId}
          onSavedToOutcomes={() => setOutcomesNonce((n) => n + 1)}
          onClose={() => setCheatsheetOpen(false)}
        />
      ) : null}
      {infographicOpen ? (
        <InfographicExportModal
          open={infographicOpen}
          onClose={() => setInfographicOpen(false)}
          defaultTitle={selected?.name || courseScope?.name || ""}
          pathId={cheatsheetPathId}
        />
      ) : null}
      {ankiExportOpen ? (
        <PracticeExportModal
          open={ankiExportOpen}
          onClose={() => setAnkiExportOpen(false)}
        />
      ) : null}
      {webdavOpen ? (
        <Dialog
          open={webdavOpen}
          title={t("WebDAV Encrypted Backup & Sync")}
          onClose={() => setWebdavOpen(false)}
          size="lg"
          closeLabel={t("Close")}
        >
          <WebDavSettings />
        </Dialog>
      ) : null}
      {importDocOpen ? (
        <NoteDocumentImportModal
          open={importDocOpen}
          notebooks={scopedNotebooks}
          defaultNotebookId={selectedId}
          onClose={() => setImportDocOpen(false)}
          onImported={async (payload) => {
            const { saveImportedNoteRecord } = await import(
              "./note-document-importer"
            );
            let notebookId = payload.notebookId;
            if (!notebookId) {
              const createdName = payload.title.slice(0, 48);
              const created = await createNotebook({ name: createdName });
              notebookId = created.id;
              if (courseScope) {
                await attachCourseResource(courseScope.id, {
                  kind: "notebook",
                  ref_id: notebookId,
                  label: createdName,
                });
                onScopeChanged?.();
              }
            }
            const saved = await saveImportedNoteRecord({ ...payload, notebookId });
            notify(t("wave2Docs.importSuccess"), { tone: "success" });
            await library.reload();
            await library.refreshDetail(notebookId);
            if (saved.recordId) {
              setExpandedRecordId(saved.recordId);
            }
          }}
        />
      ) : null}
    </div>
  );
}

function HeaderAction({
  label,
  icon: Icon,
  onClick,
  tone = "default",
  disabled = false,
}: {
  label: string;
  icon: typeof Pencil;
  onClick: () => void;
  tone?: "default" | "danger";
  disabled?: boolean;
}) {
  return (
    <Tooltip label={label} side="bottom">
      <button
        type="button"
        onClick={onClick}
        aria-label={label}
        disabled={disabled}
        className={`inline-flex h-7 w-7 items-center justify-center rounded-lg text-[var(--muted-foreground)] transition-[background-color,color,transform] duration-150 active:scale-[0.97] focus-visible:outline-transparent forced-colors:focus-visible:outline-[Highlight] focus-visible:ring-2 focus-visible:ring-primary/40 disabled:pointer-events-none disabled:opacity-40 ${
          tone === "danger"
            ? "hover:bg-destructive/10 hover:text-[var(--destructive)]"
            : "hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
        }`}
      >
        <Icon size={13} />
      </button>
    </Tooltip>
  );
}

function ConsoleNotice({
  tone,
  title,
  detail,
  action,
}: {
  tone: "empty" | "error";
  title: string;
  detail: string;
  action?: React.ReactNode;
}) {
  const Icon = tone === "error" ? AlertTriangle : NotebookPen;
  return (
    <div
      role={tone === "error" ? "alert" : undefined}
      className="flex h-full flex-col items-center justify-center gap-2.5 px-6 py-16 text-center"
    >
      <span
        className={`flex h-9 w-9 items-center justify-center rounded-xl ${
          tone === "error"
            ? "bg-destructive/10 text-[var(--destructive)]"
            : "bg-[var(--muted)] text-[var(--muted-foreground)]"
        }`}
      >
        <Icon size={16} />
      </span>
      <p className="text-[13.5px] font-medium text-[var(--foreground)]">
        {title}
      </p>
      <p className="max-w-sm text-[12.5px] leading-relaxed text-[var(--muted-foreground)]">
        {detail}
      </p>
      {action}
    </div>
  );
}
