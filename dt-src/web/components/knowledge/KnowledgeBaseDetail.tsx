"use client";

import { KnowledgeBaseCrumb } from "@/components/layout/instance-crumbs";
import Tooltip from "@/shared/ui/Tooltip";
import { formatFileSize, knowledgeBaseRef } from "@/lib/knowledge-helpers";
import type { EmbeddingModelSelection } from "@/features/knowledge/model/types";

import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { useTranslation } from "react-i18next";
import {
  ArrowLeft,
  BookOpen,
  Check,
  ChevronDown,
  FileText,
  FolderSync,
  Github,
  Globe,
  Layers,
  Loader2,
  MessageSquare,
  Plus,
  RefreshCw,
  Settings as SettingsIcon,
  ShieldCheck,
  Sparkles,
  Star,
  Upload,
} from "lucide-react";
import {
  writeKbChatHandoff,
  type KbChatPresetAction,
} from "@/lib/kb-chat-handoff";
import { scopedUrl } from "@/lib/workspace-scope";
import type {
  LinkedFolderInfo,
  KnowledgeUploadPolicy,
  SyncFolderResponse,
} from "@/features/knowledge/model/types";
import {
  formatKnowledgeTimestamp,
  isMarginNoteKb,
  kbProvider,
  kbDetailSections,
  resolveKbStatus,
  type KbDetailSection,
  type KnowledgeBase,
} from "@/lib/knowledge-helpers";
import {
  listKnowledgeBaseFiles,
  summarizeKbFilePools,
  type KbDocRole,
  type KnowledgeBaseFile,
} from "@/features/knowledge/api/files";
import { updateKnowledgeBaseSubject } from "@/features/knowledge/api/catalog";
import type { ReadingLibraryMaterial } from "@/lib/reading-workspace-api";
import {
  MATERIAL_SUBJECT_GROUPS,
  SUBJECT_META,
  buildMaterialWorkSummary,
  resolveKbSubject,
  setStoredKbSubject,
  type MaterialSubjectId,
} from "@/lib/materials-library-meta";
import { notify } from "@/lib/notifications";
import type { TaskState } from "@/hooks/useKnowledgeProgress";
import type { HistoryEntry } from "@/hooks/useKnowledgeHistory";
import KbStatusBadge from "./KbStatusBadge";
import KbTaskLogs from "./KbTaskLogs";
import KbIndexingRun from "./KbIndexingRun";
import KbFilesTab from "./KbFilesTab";
import KbDocumentsSection from "./KbDocumentsSection";
import KbIndexVersionsSection from "./KbIndexVersionsSection";
import KbSettingsSection from "./KbSettingsSection";
import KbGitHubSourcesSection from "./KbGitHubSourcesSection";
import KbLinkedFoldersSection from "./KbLinkedFoldersSection";
import KbWebSourcesSection from "./KbWebSourcesSection";

interface KnowledgeBaseDetailProps {
  kb: KnowledgeBase | null;
  uploadPolicy: KnowledgeUploadPolicy;
  task?: TaskState;
  history: HistoryEntry[];
  onCreate: () => void;
  onUpload: (
    kbName: string,
    files: File[],
    destSubdir?: string,
  ) => Promise<void>;
  onLinkFolder: (
    kbName: string,
    folderPath: string,
  ) => Promise<LinkedFolderInfo>;
  onUnlinkFolder: (kbName: string, folderId: string) => Promise<void>;
  onSyncFolder: (
    kbName: string,
    folderId: string,
  ) => Promise<SyncFolderResponse>;
  onReindex: (
    kbName: string,
    configFingerprint?: string,
    embeddingModel?: EmbeddingModelSelection,
  ) => Promise<void>;
  onRetry: (kbName: string) => Promise<void>;
  onSetDefault: (kbName: string) => Promise<void>;
  onDelete: (kbName: string) => Promise<void>;
  onMove?: (kbName: string, targetWorkspaceId: string) => Promise<void>;
  onUpdateSubject?: (kbName: string, subjectId: MaterialSubjectId) => Promise<void>;
  onClearHistory: (kbName: string) => void;
  onBack?: () => void;
}

const SECTION_CHROME: Record<
  KbDetailSection,
  { label: string; Icon: typeof FileText }
> = {
  files: { label: "Files", Icon: FileText },
  add: { label: "Add documents", Icon: Upload },
  folders: { label: "Linked folders", Icon: FolderSync },
  github: { label: "GitHub", Icon: Github },
  web: { label: "Web", Icon: Globe },
  versions: { label: "Index versions", Icon: Layers },
  kiwix: { label: "Articles", Icon: FileText },
  settings: { label: "Settings", Icon: SettingsIcon },
};

const ADVANCED_SECTIONS = new Set<KbDetailSection>([
  "github",
  "web",
  "versions",
]);

/** Sections that fill the detail body edge-to-edge (no max-w wrapper). */
const FULL_BLEED_SECTIONS = new Set<KbDetailSection>(["files"]);

export default function KnowledgeBaseDetail({
  kb,
  uploadPolicy,
  task,
  history,
  onCreate,
  onUpload,
  onLinkFolder,
  onUnlinkFolder,
  onSyncFolder,
  onReindex,
  onRetry,
  onSetDefault,
  onDelete,
  onMove,
  onUpdateSubject,
  onClearHistory,
  onBack,
}: KnowledgeBaseDetailProps) {
  const { t } = useTranslation();
  const router = useRouter();
  const [section, setSection] = useState<KbDetailSection>("files");
  const [retrySubmitting, setRetrySubmitting] = useState(false);
  const [openingReader, setOpeningReader] = useState(false);
  const [quickMenuOpen, setQuickMenuOpen] = useState(false);
  const [subjectPickerOpen, setSubjectPickerOpen] = useState(false);
  const [optimisticSubject, setOptimisticSubject] = useState<MaterialSubjectId | null>(null);
  const [updatingSubject, setUpdatingSubject] = useState(false);
  const [kbFiles, setKbFiles] = useState<KnowledgeBaseFile[] | undefined>(
    undefined,
  );
  const [readingMaterials, setReadingMaterials] = useState<
    ReadingLibraryMaterial[]
  >([]);
  const quickMenuRef = useRef<HTMLDivElement | null>(null);
  const subjectPickerRef = useRef<HTMLDivElement | null>(null);

  const kbRef = kb ? knowledgeBaseRef(kb) : "";

  useEffect(() => {
    setOptimisticSubject(null);
    setSubjectPickerOpen(false);
  }, [kbRef, kb?.metadata?.subject_id]);

  useEffect(() => {
    if (!kb || isMarginNoteKb(kb) || kb.metadata?.type === "kiwix") {
      setKbFiles(undefined);
      return;
    }
    let cancelled = false;
    void listKnowledgeBaseFiles(kbRef)
      .then((files) => {
        if (!cancelled) setKbFiles(files);
      })
      .catch(() => {
        if (!cancelled) setKbFiles(undefined);
      });
    void import("@/lib/reading-workspace-api")
      .then(({ listReadingLibraryMaterials }) => listReadingLibraryMaterials())
      .then((res) => {
        if (!cancelled) setReadingMaterials(res.materials ?? []);
      })
      .catch(() => {
        if (!cancelled) setReadingMaterials([]);
      });
    return () => {
      cancelled = true;
    };
  }, [kb, kbRef]);

  useEffect(() => {
    if (!quickMenuOpen && !subjectPickerOpen) return;
    const onPointerDown = (event: MouseEvent) => {
      if (
        quickMenuOpen &&
        quickMenuRef.current &&
        !quickMenuRef.current.contains(event.target as Node)
      ) {
        setQuickMenuOpen(false);
      }
      if (
        subjectPickerOpen &&
        subjectPickerRef.current &&
        !subjectPickerRef.current.contains(event.target as Node)
      ) {
        setSubjectPickerOpen(false);
      }
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        if (subjectPickerOpen) {
          event.stopPropagation();
          setSubjectPickerOpen(false);
        } else if (quickMenuOpen) {
          event.stopPropagation();
          setQuickMenuOpen(false);
        }
      }
    };
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [quickMenuOpen, subjectPickerOpen]);

  const workSummary = useMemo(
    () =>
      kb ? buildMaterialWorkSummary(kb, kbFiles, readingMaterials) : null,
    [kb, kbFiles, readingMaterials],
  );
  const poolSummary = useMemo(() => summarizeKbFilePools(kbFiles), [kbFiles]);

  const handleFileRoleChanged = (filename: string, nextRole: KbDocRole) => {
    setKbFiles((prev) =>
      prev?.map((item) =>
        item.name === filename
          ? { ...item, doc_role: nextRole, doc_role_source: "manual" }
          : item,
      ),
    );
  };

  if (!kb) {
    return (
      <main className="flex flex-1 items-center justify-center bg-[var(--background)] p-6">
        <div className="max-w-sm rounded-2xl border border-dashed border-[var(--border)] bg-[var(--card)] p-8 text-center">
          <div className="mx-auto mb-4 flex h-12 w-12 items-center justify-center rounded-2xl bg-[var(--accent)] text-[var(--primary)]">
            <BookOpen className="h-5 w-5" />
          </div>
          <div className="text-[14px] font-medium text-[var(--foreground)]">
            {t("No knowledge base selected")}
          </div>
          <p className="mx-auto mt-2 text-xs leading-relaxed text-[var(--muted-foreground)]">
            {t(
              "Pick a knowledge base from the list, or create a new one to get started.",
            )}
          </p>
          <button
            type="button"
            onClick={onCreate}
            className="mt-4 inline-flex items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3.5 py-1.5 text-[13px] font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90"
          >
            {t("materialsLibrary.importBtn", {
              defaultValue: "Import textbook / pack",
            })}
          </button>
        </div>
      </main>
    );
  }

  const meta = kb.metadata || {};
  const isMarginNote = isMarginNoteKb(kb);
  const updatedLabel =
    formatKnowledgeTimestamp(meta.last_updated) || t("Unknown time");
  const documentCount =
    workSummary && kbFiles !== undefined
      ? workSummary.fileCount
      : typeof kb.statistics?.raw_documents === "number"
        ? kb.statistics.raw_documents
        : null;
  const pageCount = workSummary?.pageCount ?? null;

  const subject =
    optimisticSubject ??
    resolveKbSubject(
      kbRef,
      kb.name,
      workSummary?.files.map((item) => item.name) ?? [],
      kb.metadata?.subject_id,
    );
  const subjectMeta = SUBJECT_META[subject];

  const handleSelectSubject = async (nextSubject: MaterialSubjectId) => {
    if (kb.read_only || updatingSubject) return;
    setOptimisticSubject(nextSubject);
    setSubjectPickerOpen(false);
    setStoredKbSubject(kbRef, nextSubject);
    setStoredKbSubject(kb.name, nextSubject);
    setUpdatingSubject(true);
    try {
      if (onUpdateSubject) {
        await onUpdateSubject(kbRef, nextSubject);
      } else {
        await updateKnowledgeBaseSubject(kbRef, nextSubject);
      }
    } catch (err) {
      setOptimisticSubject(null);
      notify(
        err instanceof Error
          ? err.message
          : t("materialsLibrary.subjectUpdateFailed", {
              defaultValue: "Failed to update subject.",
            }),
        { tone: "error" },
      );
    } finally {
      setUpdatingSubject(false);
    }
  };

  const isReindexingLocally =
    (task?.kind === "reindex" || task?.kind === "retry") &&
    task.executing === true;
  const status = resolveKbStatus(kb);
  const canRetry =
    status === "error" &&
    !kb.read_only &&
    !isMarginNote &&
    kb.metadata?.type !== "kiwix";
  const canStudyNow =
    status !== "error" &&
    status !== "initializing" &&
    !isReindexingLocally &&
    kb.metadata?.type !== "subagent";

  const openInReader = async () => {
    const targetFile = workSummary?.primaryReadableFile;
    if (!targetFile || openingReader) {
      notify(
        t("materialsLibrary.noReadableFile", {
          defaultValue:
            "Add a PDF, Markdown, EPUB, or Office file first to open the reader.",
        }),
        { tone: "info" },
      );
      return;
    }
    setOpeningReader(true);
    try {
      const { ensureReadingMaterial } = await import(
        "@/lib/reading-workspace-api"
      );
      const ensured = await ensureReadingMaterial({
        kb_name: kbRef,
        document_key: targetFile.name,
        title: targetFile.name,
      });
      if (!ensured.available || !ensured.material_id) {
        notify(
          ensured.detail ||
            t("materialsLibrary.noReadableFile", {
              defaultValue:
                "Add a PDF, Markdown, EPUB, or Office file first to open the reader.",
            }),
          {
            tone: "error",
          },
        );
        return;
      }
      const { openOrReuseReadingWorkspace } = await import(
        "@/lib/reading-workspace-reuse"
      );
      const workspace = await openOrReuseReadingWorkspace({
        title: targetFile.name.replace(/\.[^.]+$/, "") || kb.name,
        material_ids: [ensured.material_id],
      });
      router.push(
        scopedUrl(
          `/learning/reading/${encodeURIComponent(workspace.workspace_id)}?material=${encodeURIComponent(ensured.material_id)}`,
        ),
      );
    } catch (err) {
      notify(
        err instanceof Error
          ? err.message
          : t("materialsLibrary.noReadableFile"),
        { tone: "error" },
      );
    } finally {
      setOpeningReader(false);
    }
  };

  const openInChat = (action?: KbChatPresetAction) => {
    setQuickMenuOpen(false);
    if (action) {
      writeKbChatHandoff(kbRef, action);
    }
    router.push(scopedUrl(`/chat?kb=${encodeURIComponent(kbRef)}`));
  };

  const handleRetry = async () => {
    if (!canRetry || retrySubmitting || isReindexingLocally) return;
    if (kbProvider(kb) === "lightrag") {
      setSection("versions");
      return;
    }
    setRetrySubmitting(true);
    try {
      await onRetry(kbRef);
    } finally {
      setRetrySubmitting(false);
    }
  };

  const sections = kbDetailSections(kb);
  const primarySections = sections.filter((s) => !ADVANCED_SECTIONS.has(s));
  const advancedSections = sections.filter((s) => ADVANCED_SECTIONS.has(s));
  const activeSection = sections.includes(section) ? section : sections[0];
  const fullBleed = FULL_BLEED_SECTIONS.has(activeSection);

  return (
    <main className="flex h-full flex-1 flex-col overflow-hidden bg-[var(--background)]">
      <KnowledgeBaseCrumb id={kb.name} label={kb.name} />
      {/* Header */}
      <div className="border-b border-[var(--border)] bg-[var(--card)] px-6 py-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex min-w-0 flex-1 items-start gap-3">
            <div
              aria-hidden="true"
              className={`mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-lg ${subjectMeta.iconBoxClass}`}
            >
              <BookOpen className="h-4 w-4" strokeWidth={1.75} />
            </div>
            <div className="min-w-0 flex-1">
              {onBack && (
                <button
                  type="button"
                  onClick={onBack}
                  className="dt-section-back mb-1.5 inline-flex items-center gap-1 text-xs font-medium text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)]"
                >
                  <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
                  {t("materialsLibrary.title", {
                    defaultValue: "Materials Library",
                  })}
                </button>
              )}
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="truncate font-serif text-[18px] font-semibold tracking-tight text-[var(--foreground)]">
                  {kb.name}
                </h2>
                <div ref={subjectPickerRef} className="relative">
                  <button
                    type="button"
                    data-testid="kb-detail-subject-picker-btn"
                    disabled={Boolean(kb.read_only) || updatingSubject}
                    aria-haspopup="menu"
                    aria-expanded={subjectPickerOpen}
                    onClick={() => setSubjectPickerOpen((open) => !open)}
                    className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-medium transition-opacity hover:opacity-90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:cursor-default disabled:opacity-75 ${subjectMeta.badgeClass}`}
                  >
                    <span>
                      {t(subjectMeta.labelKey, {
                        defaultValue: subjectMeta.defaultLabel,
                      })}
                    </span>
                    {!kb.read_only && (
                      <ChevronDown
                        className={`h-3 w-3 opacity-75 transition-transform duration-[var(--dt-duration-short)] ${
                          subjectPickerOpen ? "rotate-180" : ""
                        }`}
                        aria-hidden="true"
                      />
                    )}
                  </button>
                  {subjectPickerOpen && !kb.read_only && (
                    <div
                      role="menu"
                      data-testid="kb-detail-subject-picker-menu"
                      className="absolute left-0 top-full z-popover mt-1.5 w-80 max-w-[calc(100vw-2rem)] rounded-xl border border-[var(--border)] bg-[var(--popover)] p-3 shadow-[var(--shadow-raised)]"
                    >
                      <div className="space-y-2.5">
                        {MATERIAL_SUBJECT_GROUPS.map((group) => (
                          <div key={group.id} className="space-y-1.5">
                            <div className="text-xs font-medium text-[var(--muted-foreground)]">
                              {t(group.labelKey, {
                                defaultValue: group.defaultLabel,
                              })}
                            </div>
                            <div className="flex flex-wrap gap-1.5">
                              {group.subjects.map((item) => {
                                const selected = subject === item;
                                const metaItem = SUBJECT_META[item];
                                return (
                                  <button
                                    key={item}
                                    type="button"
                                    role="menuitemradio"
                                    aria-checked={selected}
                                    data-testid={`kb-subject-option-${item}`}
                                    onClick={() => void handleSelectSubject(item)}
                                    className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-xs font-medium transition-colors ${
                                      selected
                                        ? `border-[var(--primary)] ${metaItem.badgeClass}`
                                        : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground-secondary)] hover:border-[var(--ring)]"
                                    }`}
                                  >
                                    {selected && (
                                      <Check className="h-3 w-3 shrink-0" aria-hidden="true" />
                                    )}
                                    <span>
                                      {t(metaItem.labelKey, {
                                        defaultValue: metaItem.defaultLabel,
                                      })}
                                    </span>
                                  </button>
                                );
                              })}
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
                {kb.is_default && (
                  <span className="inline-flex items-center gap-1 rounded-full bg-[var(--accent)] px-2 py-0.5 text-xs font-medium text-[var(--accent-foreground)]">
                    <Star className="h-3 w-3" fill="currentColor" aria-hidden="true" />
                    {t("Default")}
                  </span>
                )}
                {kb.assigned && kb.provenance_label && (
                  <span
                    data-testid="kb-detail-provenance-badge"
                    className="inline-flex items-center rounded-full bg-[var(--dt-state-verified-wash)] px-2 py-0.5 text-xs font-medium text-[var(--dt-state-verified)]"
                  >
                    {kb.provenance_label}
                  </span>
                )}
                <KbStatusBadge
                  kb={kb}
                  isReindexingLocally={isReindexingLocally}
                />
                {poolSummary.dual_pool_active && (
                  <span
                    data-testid="kb-dual-pool-capsule"
                    className="inline-flex items-center gap-1 rounded-full border border-[var(--primary)] bg-[var(--accent)] px-2.5 py-0.5 text-xs font-medium tabular-nums text-[var(--accent-foreground)]"
                  >
                    <ShieldCheck
                      className="h-3 w-3 shrink-0 text-[var(--primary)]"
                      aria-hidden="true"
                    />
                    <span>
                      {t("knowledge.dualPoolCapsule", {
                        examTargetCount: poolSummary.exam_target_count,
                        referenceCount: poolSummary.reference_count,
                        defaultValue:
                          "Dual-pool isolation active · {{examTargetCount}} syllabus/exam · {{referenceCount}} textbook/slides",
                      })}
                    </span>
                  </span>
                )}
              </div>
              <p className="mt-1 text-xs text-[var(--muted-foreground)] tabular-nums">
                {documentCount !== null
                  ? `${t("{{count}} documents", { count: documentCount })} · `
                  : ""}
                {pageCount !== null && pageCount > 0
                  ? `${t("materialsLibrary.pageCount", { count: pageCount, defaultValue: "{{count}} pages" })} · `
                  : ""}
                {workSummary && workSummary.totalBytes > 0 && `${formatFileSize(workSummary.totalBytes)} · `}
                {t("Updated")} {updatedLabel}
              </p>
              {typeof kb.metadata?.retired_provider_notice === "string" &&
                kb.metadata.retired_provider_notice && (
                  <p className="mt-2 rounded-lg border border-[var(--border)] bg-[var(--warning-surface)] px-2.5 py-1.5 text-xs text-[var(--warning-foreground)]">
                    {kb.metadata.retired_provider_notice}
                  </p>
                )}
            </div>
          </div>

          <div className="flex shrink-0 flex-wrap items-center gap-2">
            {workSummary?.primaryReadableFile && (
              <button
                type="button"
                data-testid="kb-detail-open-reader-btn"
                disabled={openingReader}
                onClick={() => void openInReader()}
                className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--ring)] disabled:opacity-50"
              >
                {openingReader ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                ) : (
                  <BookOpen className="h-3.5 w-3.5" aria-hidden="true" />
                )}
                <span>
                  {t("materialsLibrary.actionRead", {
                    defaultValue: "Open reader",
                  })}
                </span>
              </button>
            )}

            {!kb.read_only && sections.includes("add") && (
              <button
                type="button"
                data-testid="kb-detail-add-btn"
                onClick={() => setSection("add")}
                className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--ring)]"
              >
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                <span>
                  {t("materialsLibrary.detailAddBtn", {
                    defaultValue: "Add materials",
                  })}
                </span>
              </button>
            )}

            {canStudyNow && (
              <>
                <button
                  type="button"
                  data-testid="kb-ask-chat-btn"
                  onClick={() => openInChat()}
                  className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 text-xs font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90"
                >
                  <MessageSquare className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>
                    {t("materialsLibrary.actionAsk", {
                      defaultValue: "Ask about book",
                    })}
                  </span>
                </button>
                <div ref={quickMenuRef} className="relative">
                  <button
                    type="button"
                    data-testid="kb-quick-actions-btn"
                    aria-haspopup="menu"
                    aria-expanded={quickMenuOpen}
                    onClick={() => setQuickMenuOpen((open) => !open)}
                    className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
                  >
                    <Sparkles className="h-3.5 w-3.5 text-[var(--primary)]" aria-hidden="true" />
                    <span>{t("Quick study")}</span>
                    <ChevronDown className="h-3 w-3 opacity-70" aria-hidden="true" />
                  </button>
                  {quickMenuOpen && (
                    <div
                      role="menu"
                      data-testid="kb-quick-actions-menu"
                      className="absolute right-0 top-full z-30 mt-1.5 w-60 rounded-xl border border-[var(--border)] bg-[var(--card)] p-1 shadow-[var(--shadow-raised)]"
                    >
                      <button
                        type="button"
                        role="menuitem"
                        data-testid="kb-quick-action-study-guide"
                        onClick={() => openInChat("study_guide")}
                        className="flex w-full flex-col rounded-lg px-2.5 py-2 text-left transition-colors hover:bg-[var(--muted)]"
                      >
                        <span className="text-xs font-medium text-[var(--foreground)]">
                          {t("Study guide & formula cheatsheet")}
                        </span>
                        <span className="text-xs text-[var(--muted-foreground)]">
                          {t("Key definitions, formulas, and pitfalls with page citations")}
                        </span>
                      </button>
                      <button
                        type="button"
                        role="menuitem"
                        data-testid="kb-quick-action-diagnostic-quiz"
                        onClick={() => openInChat("diagnostic_quiz")}
                        className="flex w-full flex-col rounded-lg px-2.5 py-2 text-left transition-colors hover:bg-[var(--muted)]"
                      >
                        <span className="text-xs font-medium text-[var(--foreground)]">
                          {t("5-question diagnostic quiz")}
                        </span>
                        <span className="text-xs text-[var(--muted-foreground)]">
                          {t("Progressive self-test across core concepts")}
                        </span>
                      </button>
                      <button
                        type="button"
                        role="menuitem"
                        data-testid="kb-quick-action-concept-matrix"
                        onClick={() => openInChat("concept_matrix")}
                        className="flex w-full flex-col rounded-lg px-2.5 py-2 text-left transition-colors hover:bg-[var(--muted)]"
                      >
                        <span className="text-xs font-medium text-[var(--foreground)]">
                          {t("Cross-document concept comparison")}
                        </span>
                        <span className="text-xs text-[var(--muted-foreground)]">
                          {t("Contrast easily confused concepts & boundary cases")}
                        </span>
                      </button>
                    </div>
                  )}
                </div>
              </>
            )}

            {canRetry && (
              <Tooltip
                label={t(
                  "Retry indexing from the documents already stored in this knowledge base.",
                )}
                side="top"
              >
                <button
                  type="button"
                  onClick={handleRetry}
                  disabled={retrySubmitting || isReindexingLocally}
                  className="inline-flex shrink-0 items-center gap-1.5 rounded-md border border-[var(--border)] bg-[var(--warning-surface)] px-2.5 py-1 text-xs font-medium text-[var(--warning-foreground)] transition-colors hover:opacity-90 disabled:opacity-50"
                >
                  {retrySubmitting || isReindexingLocally ? (
                    <Loader2 className="h-3 w-3 animate-spin" />
                  ) : (
                    <RefreshCw className="h-3 w-3" />
                  )}
                  {retrySubmitting || isReindexingLocally
                    ? t("Retrying…")
                    : t("materialsLibrary.repairIndex", {
                        defaultValue: "Repair index",
                      })}
                </button>
              </Tooltip>
            )}
          </div>
        </div>

        {/* Primary Section Nav */}
        <nav className="-mb-3 mt-3 flex gap-1 overflow-x-auto">
          {primarySections.map((key) => {
            const { label, Icon } = SECTION_CHROME[key];
            const active = activeSection === key;
            return (
              <button
                key={key}
                type="button"
                onClick={() => setSection(key)}
                className={`inline-flex shrink-0 items-center gap-1.5 rounded-t-md px-3 py-2 text-[12.5px] font-medium transition-colors ${
                  active
                    ? "border-b-2 border-[var(--primary)] text-[var(--foreground)]"
                    : "border-b-2 border-transparent text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                }`}
              >
                <Icon size={13} />
                {t(label)}
              </button>
            );
          })}
        </nav>
      </div>

      {/* Live / Errored Task Logs remain observable */}
      <KbTaskLogs key={kbRef} kb={kb} task={task} />

      {/* Default-collapsed advanced sources, versions & indexing recovery */}
      {(advancedSections.length > 0 || !isMarginNote) && (
        <details
          data-testid="kb-detail-advanced"
          className="border-b border-[var(--border)] bg-[var(--secondary)] px-6 py-2"
        >
          <summary
            data-testid="kb-detail-advanced-summary"
            className="cursor-pointer select-none text-xs font-medium text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)]"
          >
            {t("materialsLibrary.detailAdvancedFold", {
              defaultValue:
                "Advanced: External sources, index versions & task logs",
            })}
          </summary>
          <div className="mt-2.5 space-y-2.5 pb-1">
            {advancedSections.length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {advancedSections.map((key) => {
                  const { label, Icon } = SECTION_CHROME[key];
                  const active = activeSection === key;
                  return (
                    <button
                      key={key}
                      type="button"
                      onClick={() => setSection(key)}
                      className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium transition-colors ${
                        active
                          ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)]"
                          : "border-[var(--border)] bg-[var(--card)] text-[var(--foreground-secondary)] hover:border-[var(--ring)]"
                      }`}
                    >
                      <Icon size={13} />
                      {t(label)}
                    </button>
                  );
                })}
              </div>
            )}
            <KbIndexingRun
              key={`run-${kbRef}`}
              kbName={kbRef}
              readOnly={kb.read_only}
            />
          </div>
        </details>
      )}

      {/* Body */}
      <div className="min-h-0 flex-1 overflow-hidden">
        {activeSection === "files" ? (
          <KbFilesTab
            key={kbRef}
            kb={kb}
            task={task}
            onFileRoleChanged={handleFileRoleChanged}
            onFilesLoaded={setKbFiles}
          />
        ) : (
          <div className="h-full overflow-y-auto px-6 py-5">
            <div className={fullBleed ? "" : "mx-auto max-w-3xl"}>
              {activeSection === "add" && (
                <KbDocumentsSection
                  kb={kb}
                  uploadPolicy={uploadPolicy}
                  task={task}
                  history={history}
                  onClearHistory={() => onClearHistory(kbRef)}
                  onRetry={handleRetry}
                  onUpload={(files, destSubdir) =>
                    kb.read_only
                      ? Promise.resolve()
                      : onUpload(kbRef, files, destSubdir)
                  }
                />
              )}
              {activeSection === "folders" && (
                <KbLinkedFoldersSection
                  key={kbRef}
                  kb={kb}
                  task={task}
                  onLinkFolder={async (folderPath) => {
                    await onLinkFolder(kbRef, folderPath);
                  }}
                  onUnlinkFolder={(folderId) => onUnlinkFolder(kbRef, folderId)}
                  onSyncFolder={(folderId) => onSyncFolder(kbRef, folderId)}
                />
              )}
              {activeSection === "versions" && (
                <KbIndexVersionsSection
                  kb={kb}
                  task={task}
                  onReindex={(configFingerprint, embeddingModel) =>
                    kb.read_only
                      ? Promise.resolve()
                      : status === "error" &&
                          kbProvider(kb) !== "lightrag" &&
                          !embeddingModel
                        ? handleRetry()
                        : onReindex(kbRef, configFingerprint, embeddingModel)
                  }
                />
              )}
              {activeSection === "github" && (
                <KbGitHubSourcesSection kbName={kbRef} />
              )}
              {activeSection === "web" && (
                <KbWebSourcesSection kbName={kbRef} />
              )}
              {activeSection === "settings" && (
                <KbSettingsSection
                  kb={kb}
                  onMove={
                    onMove
                      ? (targetWorkspaceId) => onMove(kbRef, targetWorkspaceId)
                      : undefined
                  }
                  onUpdateSubject={(nextSubject) =>
                    handleSelectSubject(nextSubject)
                  }
                  onSetDefault={() =>
                    kb.read_only ? Promise.resolve() : onSetDefault(kbRef)
                  }
                  onDelete={() =>
                    kb.read_only ? Promise.resolve() : onDelete(kbRef)
                  }
                />
              )}
            </div>
          </div>
        )}
      </div>
    </main>
  );
}
