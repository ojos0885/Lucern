"use client";

import { useEffect, useMemo, useRef, useState, type MouseEvent } from "react";
import { useRouter } from "next/navigation";
import {
  BookOpen,
  Edit3,
  FolderSync,
  GitPullRequest,
  Loader2,
  MapPin,
  RefreshCw,
  Save,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import MarkdownRenderer from "@/components/common/MarkdownRenderer";
import { openPdfPreciseAnchor } from "@/lib/pdf-anchor-navigation";
import {
  parseAnchorFragment,
  type PdfPreciseAnchor,
} from "@/shared/reading/pdf-precise-anchor";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import type { WikiPageDetailResponse, WikiTreeResponse } from "../model/types";
import { WikiBookOverview } from "./WikiBookOverview";
import { WikiIndexOverview } from "./WikiIndexOverview";
import { WikiLintBanner } from "./WikiLintBanner";

export interface WikiPageViewerProps {
  detail: WikiPageDetailResponse;
  tree?: WikiTreeResponse | null;
  compiling?: boolean;
  refining?: boolean;
  savingUserSection?: boolean;
  userSaveError?: string | null;
  busyLintFindingId?: string | null;
  runningLint?: boolean;
  onCompileDeterministic: () => void;
  onRefineWithModel: () => void;
  onSaveUserSection: (markdown: string, expectedUserHash: string) => Promise<boolean>;
  onOpenDiffReview: () => void;
  onOpenObsidianSync: () => void;
  onNavigateWikilink: (target: string) => void;
  onSelectSubject?: (subjectId: string) => void;
  onOpenMistakeArchive?: () => void;
  onUpdateLintFinding: (
    findingId: string,
    status: "acknowledged" | "resolved" | "dismissed",
  ) => void;
  onRunLint: () => void;
}

const SKIP_SPAN_RE =
  /(```[\s\S]*?```|~~~[\s\S]*?~~~|`[^`\n]+`|\$\$[\s\S]*?\$\$|\$[^$\n]+\$)/g;
const WIKILINK_RE = /\[\[([^\]|\n]+?)(?:\|([^\]\n]+?))?\]\]/g;

function defaultWikilinkLabel(target: string): string {
  const clean = target.trim().replace(/^\.?\//, "").replace(/\.md$/i, "");
  if (clean === "errors/index") return "错题索引目录";
  if (clean === "index") return "Wiki 总览";
  if (clean === "log") return "审计日志";
  if (clean.endsWith("/_book")) return "教材概览";
  return clean.split("/").pop() ?? clean;
}

function isDefaultUserPlaceholder(markdown: string): boolean {
  const stripped = String(markdown ?? "").trim();
  if (!stripped) return true;
  return (
    stripped.startsWith("## 我的费曼讲通笔记与自检边界") &&
    stripped.includes("（用户完全拥有区：") &&
    stripped.split(/\r?\n/).filter((l) => l.trim()).length <= 3
  );
}

export function preprocessWikilinks(markdown: string): string {
  if (!markdown || !markdown.includes("[[")) return markdown;
  const parts = markdown.split(SKIP_SPAN_RE);
  return parts
    .map((part, idx) => {
      if (idx % 2 === 1) return part;
      return part.replace(WIKILINK_RE, (_match, rawTarget: string, rawLabel?: string) => {
        const target = rawTarget.trim();
        const label = (rawLabel ?? defaultWikilinkLabel(target))
          .trim()
          .replace(/\[/g, "\\[")
          .replace(/\]/g, "\\]");
        return `[${label}](#wiki-link:${encodeURIComponent(target)})`;
      });
    })
    .join("");
}

function stripLeadingBlockHeading(markdown: string, blockTitle: string): string {
  const lines = String(markdown ?? "").replace(/^\s*\r?\n/, "").split(/\r?\n/);
  if (lines.length === 0) return "";
  const firstLine = lines[0]?.trim() ?? "";
  const headingMatch = firstLine.match(/^#{1,6}\s+(.+?)\s*#*\s*$/);
  if (!headingMatch) return markdown;
  const norm = (s: string) => s.replace(/\s+/g, " ").trim().toLowerCase();
  const headingText = norm(headingMatch[1] ?? "");
  const titleText = norm(blockTitle ?? "");
  if (headingText && titleText && headingText === titleText) {
    let idx = 1;
    while (idx < lines.length && lines[idx]?.trim() === "") {
      idx += 1;
    }
    return lines.slice(idx).join("\n");
  }
  return markdown;
}

export function WikiPageViewer({
  detail,
  tree = null,
  compiling = false,
  refining = false,
  savingUserSection = false,
  userSaveError = null,
  busyLintFindingId = null,
  runningLint = false,
  onCompileDeterministic,
  onRefineWithModel,
  onSaveUserSection,
  onOpenDiffReview,
  onOpenObsidianSync,
  onNavigateWikilink,
  onSelectSubject,
  onOpenMistakeArchive,
  onUpdateLintFinding,
  onRunLint,
}: WikiPageViewerProps) {
  const { t } = useTranslation();
  const router = useRouter();
  const pageKey = detail.page_meta.page_key;
  const currentPageKeyRef = useRef(pageKey);
  useEffect(() => {
    currentPageKeyRef.current = pageKey;
  }, [pageKey]);
  const [unsavedDrafts, setUnsavedDrafts] = useState<Record<string, string>>({});
  const [editingUser, setEditingUser] = useState(false);
  const [userDraft, setUserDraft] = useState(detail.user_section_md);
  const [restoredDraftNotice, setRestoredDraftNotice] = useState(false);
  const syncKey = `${pageKey}:${detail.user_section_hash}`;
  const [prevSyncKey, setPrevSyncKey] = useState(syncKey);

  if (syncKey !== prevSyncKey) {
    setPrevSyncKey(syncKey);
    const cached = unsavedDrafts[pageKey];
    if (cached !== undefined && cached !== detail.user_section_md) {
      setUserDraft(cached);
      setEditingUser(true);
      setRestoredDraftNotice(true);
    } else {
      setEditingUser(false);
      setUserDraft(detail.user_section_md);
      setRestoredDraftNotice(false);
    }
  }

  const blocks = useMemo(() => {
    if (detail.blocks.length > 0) return detail.blocks;
    if (detail.compiled_md.trim()) {
      return [
        {
          block_id: "compiled",
          title: detail.page_meta.title,
          markdown: detail.compiled_md,
          readonly: true,
        },
      ];
    }
    return [];
  }, [detail.blocks, detail.compiled_md, detail.page_meta.title]);

  const handleMarkdownClick = (event: MouseEvent<HTMLElement>) => {
    const anchorEl = (event.target as HTMLElement | null)?.closest("a");
    if (!anchorEl) return;
    const href = anchorEl.getAttribute("href") ?? "";
    if (!href) return;

    if (href.includes("#dt-anchor=") || href.startsWith("dt-anchor=")) {
      event.preventDefault();
      const parsed = parseAnchorFragment(href);
      if (parsed) {
        openPdfPreciseAnchor(parsed, (path) => router.push(path));
      }
      return;
    }

    if (href.startsWith("#wiki-link:")) {
      event.preventDefault();
      const target = decodeURIComponent(href.slice("#wiki-link:".length));
      if (target) {
        onNavigateWikilink(target);
      }
      return;
    }

    const cleanHref = href.replace(/^\.?\//, "").replace(/\.md$/i, "");
    if (
      cleanHref === "index" ||
      cleanHref === "log" ||
      cleanHref === "errors/index" ||
      cleanHref.startsWith("books/") ||
      cleanHref.startsWith("subjects/")
    ) {
      event.preventDefault();
      onNavigateWikilink(cleanHref);
    }
  };

  const handleAnchorChipClick = (anchor: PdfPreciseAnchor) => {
    openPdfPreciseAnchor(anchor, (path) => router.push(path));
  };

  const handleSaveUser = async () => {
    const savedKey = pageKey;
    const savedDraft = userDraft;
    setUnsavedDrafts((prev) => {
      if (!(savedKey in prev)) return prev;
      const next = { ...prev };
      delete next[savedKey];
      return next;
    });
    const ok = await onSaveUserSection(savedDraft, detail.user_section_hash);
    if (ok) {
      if (currentPageKeyRef.current === savedKey) {
        setRestoredDraftNotice(false);
        setEditingUser(false);
      }
    } else {
      setUnsavedDrafts((prev) =>
        savedKey in prev ? prev : { ...prev, [savedKey]: savedDraft },
      );
    }
  };

  const tierLabel = (tier: string) => {
    switch (tier) {
      case "mastered_fresh":
        return t("v1_1_wiki.mastery.fresh", { defaultValue: "Mastered" });
      case "provisional_mastered":
        return t("v1_1_wiki.mastery.provisional", {
          defaultValue: "Provisional",
        });
      case "learning":
        return t("v1_1_wiki.mastery.learning", { defaultValue: "Learning" });
      case "decaying":
        return t("v1_1_wiki.mastery.decaying", {
          defaultValue: "Review Due",
        });
      default:
        return t("v1_1_wiki.mastery.unseen", { defaultValue: "Not Started" });
    }
  };

  const retentionPct =
    typeof detail.honest_mastery.retrievability === "number"
      ? `${Math.round(detail.honest_mastery.retrievability * 100)}%`
      : null;

  const isIndexOverview =
    detail.page_meta.page_kind === "index" && Boolean(tree);
  const isBookRoot = detail.page_meta.page_kind === "book_root";
  const isBookSection = detail.page_meta.page_kind === "book_section";
  const isSubjectKc = detail.page_meta.page_kind === "subject_kc";

  const currentBook = useMemo(
    () =>
      tree?.books.find(
        (b) =>
          b.material_id === detail.page_meta.material_id ||
          b.book_root_key === detail.page_meta.page_key,
      ) ?? null,
    [detail.page_meta.material_id, detail.page_meta.page_key, tree?.books],
  );

  const visibleBlocks = useMemo(() => {
    if (isIndexOverview) {
      return blocks.filter((block, idx) => {
        const trimmedTitle = block.title.trim();
        if (
          trimmedTitle.startsWith("①") ||
          trimmedTitle.startsWith("②") ||
          trimmedTitle.startsWith("③") ||
          trimmedTitle.startsWith("④") ||
          (idx < 4 &&
            (block.block_id === "block_1" ||
              block.block_id === "block_2" ||
              block.block_id === "block_3" ||
              block.block_id === "block_4"))
        ) {
          return false;
        }
        return true;
      });
    }
    if (isBookRoot) {
      return blocks.filter((block, idx) => {
        const trimmedTitle = block.title.trim();
        if (
          trimmedTitle.startsWith("①") ||
          (idx === 0 && block.block_id === "block_1")
        ) {
          return false;
        }
        return true;
      });
    }
    return blocks;
  }, [blocks, isBookRoot, isIndexOverview]);

  const hasCustomUserNotes = !isDefaultUserPlaceholder(detail.user_section_md);

  const topBadgeLabel = useMemo(() => {
    const kind = detail.page_meta.page_kind;
    if (kind === "index") {
      return t("v1_1_wiki.index.badgeTitle", { defaultValue: "Overview" });
    }
    if (kind === "subject_kc") {
      const subj = tree?.subjects.find(
        (s) => s.subject_id === detail.page_meta.subject_id,
      );
      return (
        subj?.title ||
        t("v1_1_wiki.tree.subjectsHeading", { defaultValue: "Subjects" })
      );
    }
    if (kind === "book_root") {
      return t("v1_1_wiki.tree.booksHeading", { defaultValue: "Textbooks" });
    }
    if (kind === "book_section") {
      return (
        currentBook?.title ||
        t("v1_1_wiki.tree.booksHeading", { defaultValue: "Textbooks" })
      );
    }
    return t("v1_1_wiki.drawer.title", { defaultValue: "Personal Wiki" });
  }, [
    currentBook?.title,
    detail.page_meta.page_kind,
    detail.page_meta.subject_id,
    t,
    tree?.subjects,
  ]);

  return (
    <article
      data-testid="wiki-page-viewer"
      className="mx-auto flex w-full max-w-[68ch] flex-col gap-5 pb-12"
    >
      {/* Header & 3 restrained primary actions */}
      <header className="flex flex-col gap-3 border-b border-[var(--border)] pb-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0 flex-1 space-y-1">
            <nav
              aria-label={t("wiki.breadcrumb.aria", { defaultValue: "Wiki breadcrumb" })}
              data-testid="wiki-breadcrumbs"
              className="flex flex-wrap items-center gap-1.5 text-[12.5px] text-[var(--muted-foreground)]"
            >
              {detail.page_meta.page_kind === "index" ? (
                <span data-testid="wiki-viewer-badge">{topBadgeLabel}</span>
              ) : (
                <>
                  <button
                    type="button"
                    data-testid="wiki-breadcrumb-index"
                    onClick={() => onNavigateWikilink("index")}
                    className="rounded px-1 py-0.5 transition-colors hover:bg-[var(--card)] hover:text-[var(--primary)]"
                  >
                    {t("wiki.breadcrumb.overview", { defaultValue: "Wiki 总览" })}
                  </button>
                  <span aria-hidden="true">/</span>
                  {isSubjectKc ? (
                    <button
                      type="button"
                      data-testid="wiki-viewer-badge"
                      onClick={() =>
                        onSelectSubject
                          ? onSelectSubject(detail.page_meta.subject_id)
                          : onNavigateWikilink("index")
                      }
                      className="rounded px-1 py-0.5 transition-colors hover:bg-[var(--card)] hover:text-[var(--primary)]"
                    >
                      {topBadgeLabel}
                    </button>
                  ) : isBookSection ? (
                    <button
                      type="button"
                      data-testid="wiki-viewer-badge"
                      onClick={() => {
                        const targetBookKey =
                          currentBook?.book_root_key ||
                          detail.page_meta.page_key.replace(/\/[^/]+$/, "/_book");
                        onNavigateWikilink(targetBookKey);
                      }}
                      className="max-w-[28ch] truncate rounded px-1 py-0.5 transition-colors hover:bg-[var(--card)] hover:text-[var(--primary)]"
                    >
                      {topBadgeLabel}
                    </button>
                  ) : (
                    <span data-testid="wiki-viewer-badge">{topBadgeLabel}</span>
                  )}
                  <span aria-hidden="true">/</span>
                  <span className="max-w-[32ch] truncate text-[var(--foreground-secondary)]">
                    <InlineMathText text={detail.page_meta.title} />
                  </span>
                </>
              )}
              <span aria-hidden="true">·</span>
              <span className="tabular-nums">
                {t("v1_1_wiki.viewer.revLabel", {
                  rev: detail.page_meta.compiled_rev,
                  defaultValue: "Rev {{rev}}",
                })}
              </span>
            </nav>
            <h1 className="font-serif text-[22px] font-semibold leading-snug text-[var(--foreground)]">
              <InlineMathText text={detail.page_meta.title} />
            </h1>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {!isIndexOverview ? (
              <button
                type="button"
                data-testid="wiki-edit-user-btn"
                onClick={() => {
                  setUserDraft(hasCustomUserNotes ? detail.user_section_md : "");
                  setEditingUser((prev) => !prev);
                }}
                className="inline-flex min-h-[44px] items-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--card)] px-3.5 text-[13px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
              >
                <Edit3 size={14} aria-hidden="true" />
                <span>
                  {editingUser
                    ? t("v1_1_wiki.viewer.closeEditorBtn", {
                        defaultValue: "Cancel Edit",
                      })
                    : t("v1_1_wiki.viewer.editNotesBtn", {
                        defaultValue: "Edit My Notes",
                      })}
                </span>
              </button>
            ) : null}

            {detail.pending_revisions.length > 0 ? (
              <button
                type="button"
                data-testid="wiki-open-diff-btn"
                onClick={onOpenDiffReview}
                className="inline-flex min-h-[44px] items-center gap-1.5 rounded-xl border border-[var(--primary)] bg-[var(--accent)] px-3.5 text-[13px] font-semibold text-[var(--accent-foreground)] transition-opacity hover:opacity-90"
              >
                <GitPullRequest size={14} aria-hidden="true" />
                <span>
                  {t("v1_1_wiki.viewer.reviewDiffBtn", {
                    count: detail.pending_revisions.length,
                    defaultValue: "Diff Review ({{count}})",
                  })}
                </span>
              </button>
            ) : null}

            <button
              type="button"
              data-testid="wiki-open-obsidian-btn"
              onClick={onOpenObsidianSync}
              className="inline-flex min-h-[44px] items-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--card)] px-3.5 text-[13px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
            >
              <FolderSync size={14} aria-hidden="true" />
              <span>
                {t("v1_1_wiki.viewer.obsidianBtn", {
                  defaultValue: "Obsidian Mirror",
                })}
              </span>
            </button>
          </div>
        </div>

        {/* Read-only honest mastery indicator (subject_kc only) + secondary compile controls */}
        <div
          className={
            isSubjectKc
              ? "flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--border)] bg-[var(--card)] px-3.5 py-2.5 text-[12.5px]"
              : "flex flex-wrap items-center justify-end gap-2 text-[12.5px]"
          }
        >
          {isSubjectKc ? (
            <div
              data-testid="wiki-mastery-strip"
              className="flex flex-wrap items-center gap-2 text-[var(--foreground-secondary)]"
            >
              <ShieldCheck
                size={14}
                className="shrink-0 text-[var(--primary)]"
                aria-hidden="true"
              />
              <span className="font-medium text-[var(--foreground)]">
                {tierLabel(detail.honest_mastery.epistemic_tier)}
              </span>
              {retentionPct ? (
                <span className="tabular-nums text-[var(--muted-foreground)]">
                  {t("v1_1_wiki.viewer.retentionMetric", {
                    pct: retentionPct,
                    defaultValue: "Retention {{pct}}",
                  })}
                </span>
              ) : null}
              <span className="text-[var(--muted-foreground)]">
                {detail.honest_mastery.readonly_notice ||
                  t("v1_1_wiki.viewer.readonlyMasteryNotice", {
                    defaultValue:
                      "Read-only view: browsing or editing notes does not change verified mastery or spaced review.",
                  })}
              </span>
            </div>
          ) : null}

          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              data-testid="wiki-compile-btn"
              disabled={compiling}
              onClick={onCompileDeterministic}
              className="inline-flex min-h-[44px] items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] disabled:opacity-50"
            >
              <RefreshCw
                size={13}
                className={compiling ? "animate-spin" : ""}
                aria-hidden="true"
              />
              <span>
                {t("v1_1_wiki.viewer.recompileBtn", {
                  defaultValue: "Recompile",
                })}
              </span>
            </button>
            {!isIndexOverview ? (
              <button
                type="button"
                data-testid="wiki-refine-btn"
                disabled={refining}
                onClick={onRefineWithModel}
                className="inline-flex min-h-[44px] items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] disabled:opacity-50"
              >
                <Sparkles size={13} aria-hidden="true" />
                <span>
                  {t("v1_1_wiki.viewer.refineBtn", {
                    defaultValue: "Propose Refinement",
                  })}
                </span>
              </button>
            ) : null}
            {detail.pending_revisions.length === 0 &&
            detail.recent_revisions.length > 0 ? (
              <button
                type="button"
                data-testid="wiki-history-btn"
                onClick={onOpenDiffReview}
                className="inline-flex min-h-[44px] items-center rounded-lg px-2.5 text-[12.5px] text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)]"
              >
                {t("v1_1_wiki.viewer.historyBtn", {
                  defaultValue: "History",
                })}
              </button>
            ) : null}
          </div>
        </div>
      </header>

      {/* Subtle warm-paper Lint banner */}
      <WikiLintBanner
        findings={detail.lint_findings}
        busyFindingId={busyLintFindingId}
        runningLint={runningLint}
        onRunLint={onRunLint}
        onUpdateStatus={onUpdateLintFinding}
        onOpenTargetPage={onNavigateWikilink}
      />

      {/* Structured index overview when viewing Wiki index */}
      {isIndexOverview && tree ? (
        <WikiIndexOverview
          tree={tree}
          compiledMd={detail.compiled_md}
          openLintCount={
            Math.max(
              tree.open_lint_count,
              detail.lint_findings.filter((f) => f.status === "open").length,
            )
          }
          runningLint={runningLint}
          onRunLint={onRunLint}
          onOpenMistakeArchive={onOpenMistakeArchive}
          onNavigateWikilink={onNavigateWikilink}
          onSelectSubject={onSelectSubject}
        />
      ) : null}

      {/* Structured textbook TOC when viewing book_root */}
      {isBookRoot ? (
        <WikiBookOverview
          book={currentBook}
          compiledMd={detail.compiled_md}
          anchors={detail.anchors}
          materialId={detail.page_meta.material_id}
          onNavigateWikilink={onNavigateWikilink}
          onOpenAnchor={handleAnchorChipClick}
        />
      ) : null}

      {/* Compiled read-only projection blocks */}
      {(visibleBlocks.length > 0 || detail.anchors.length > 0) ? (
      <div
        data-testid="wiki-compiled-blocks"
        onClick={handleMarkdownClick}
        className="space-y-4"
      >
        {visibleBlocks.map((block) => {
          const dedupedMarkdown = stripLeadingBlockHeading(
            block.markdown,
            block.title,
          );
          return (
            <section
              key={block.block_id}
              data-testid={`wiki-block-${block.block_id}`}
              className="rounded-2xl border border-[var(--border)] bg-[var(--card)] p-5"
            >
              <div className="mb-2.5 flex items-center justify-between gap-2">
                <h2 className="font-serif text-[16px] font-semibold text-[var(--foreground)]">
                  <InlineMathText text={block.title} />
                </h2>
                {block.readonly ? (
                  <span className="text-[12.5px] text-[var(--muted-foreground)]">
                    {t("v1_1_wiki.viewer.compiledBlockBadge", {
                      defaultValue: "Synced source",
                    })}
                  </span>
                ) : null}
              </div>
              <div className="max-w-[68ch] text-[14px] leading-relaxed text-[var(--foreground)]">
                <MarkdownRenderer
                  content={preprocessWikilinks(dedupedMarkdown)}
                />
              </div>
            </section>
          );
        })}

        {detail.anchors.length > 0 ? (
          <section
            data-testid="wiki-anchors-strip"
            className="rounded-xl border border-[var(--border)] bg-[var(--card)] px-4 py-3"
          >
            <div className="mb-2 flex items-center gap-1.5 text-[12.5px] font-semibold text-[var(--foreground)]">
              <BookOpen size={13} aria-hidden="true" />
              <span>
                {t("v1_1_wiki.viewer.anchorsTitle", {
                  defaultValue: "Textbook Source Anchors",
                })}
              </span>
            </div>
            <div className="flex flex-wrap gap-2">
              {detail.anchors.map((anchor, idx) => (
                <button
                  key={anchor.anchor_id ?? `${anchor.material_id}-${anchor.page_1based}-${idx}`}
                  type="button"
                  data-testid={`wiki-anchor-chip-${anchor.anchor_id ?? idx}`}
                  onClick={() => handleAnchorChipClick(anchor)}
                  className="inline-flex min-h-[44px] items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 text-[12.5px] font-medium text-[var(--primary)] transition-colors hover:border-[var(--primary)]"
                >
                  <MapPin size={13} aria-hidden="true" />
                  <span className="tabular-nums">
                    {t("v1_1_wiki.viewer.anchorPage", {
                      page: anchor.page_1based,
                      defaultValue: "p.{{page}}",
                    })}
                  </span>
                  {anchor.fallback_quote ? (
                    <span className="max-w-[26ch] truncate text-[var(--foreground-secondary)]">
                      {anchor.fallback_quote}
                    </span>
                  ) : null}
                </button>
              ))}
            </div>
          </section>
        ) : null}
      </div>
      ) : null}

      {/* User-owned zone (byte-preserved across compiles; hidden on overview unless user wrote notes) */}
      {(!isIndexOverview || hasCustomUserNotes || editingUser) ? (
      <section
        data-testid="wiki-user-section"
        className="rounded-2xl border border-[var(--border)] bg-[var(--card)] p-5"
      >
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="font-serif text-[16px] font-semibold text-[var(--foreground)]">
              {t("v1_1_wiki.viewer.userSectionTitle", {
                defaultValue: "My Notes & Feynman Check",
              })}
            </h2>
            <p className="text-[12.5px] text-[var(--muted-foreground)]">
              {t("v1_1_wiki.viewer.userSectionHint", {
                defaultValue:
                  "Your own writing here is never overwritten by auto-compilation.",
              })}
            </p>
          </div>
          {!editingUser ? (
            <button
              type="button"
              onClick={() => {
                setUserDraft(hasCustomUserNotes ? detail.user_section_md : "");
                setEditingUser(true);
              }}
              className="inline-flex min-h-[44px] items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
            >
              <Edit3 size={13} aria-hidden="true" />
              <span>
                {t("v1_1_wiki.viewer.editHereBtn", { defaultValue: "Edit" })}
              </span>
            </button>
          ) : null}
        </div>

        {userSaveError ? (
          <div
            role="alert"
            className="mb-3 rounded-xl border border-[var(--destructive)] bg-[var(--background)] px-3.5 py-2.5 text-[13px] text-[var(--destructive)]"
          >
            {userSaveError}
          </div>
        ) : null}

        {editingUser ? (
          <div className="space-y-3">
            {restoredDraftNotice && (
              <p
                role="status"
                className="text-xs font-medium text-[var(--primary)]"
              >
                {t("v1_1_wiki.viewer.restoredUnsavedDraft", {
                  defaultValue: "Restored unsaved draft — press Ctrl+S / ⌘S or click Save Notes.",
                })}
              </p>
            )}
            <textarea
              data-testid="wiki-user-editor"
              aria-label={t("v1_1_wiki.viewer.userEditorAria", {
                defaultValue: "Personal wiki notes markdown editor",
              })}
              value={userDraft}
              onChange={(event) => {
                const next = event.target.value;
                setUserDraft(next);
                setUnsavedDrafts((prev) => {
                  if (next !== detail.user_section_md) {
                    return { ...prev, [pageKey]: next };
                  }
                  if (!(pageKey in prev)) return prev;
                  const copy = { ...prev };
                  delete copy[pageKey];
                  return copy;
                });
              }}
              onKeyDown={(event) => {
                if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s") {
                  event.preventDefault();
                  if (!savingUserSection) void handleSaveUser();
                }
              }}
              rows={8}
              className="min-h-[180px] w-full max-w-[68ch] rounded-xl border border-[var(--input)] bg-[var(--background)] p-3.5 font-mono text-[13px] leading-relaxed text-[var(--foreground)] outline-none focus:border-[var(--primary)]"
            />
            <div className="flex flex-wrap items-center justify-end gap-2">
              <button
                type="button"
                onClick={() => {
                  setUnsavedDrafts((prev) => {
                    if (!(pageKey in prev)) return prev;
                    const copy = { ...prev };
                    delete copy[pageKey];
                    return copy;
                  });
                  setRestoredDraftNotice(false);
                  setUserDraft(detail.user_section_md);
                  setEditingUser(false);
                }}
                className="inline-flex min-h-[44px] items-center rounded-xl border border-[var(--border)] bg-[var(--background)] px-4 text-[13px] font-medium text-[var(--foreground)]"
              >
                {t("Cancel", { defaultValue: "Cancel" })}
              </button>
              <button
                type="button"
                data-testid="wiki-save-user-btn"
                disabled={savingUserSection}
                onClick={() => void handleSaveUser()}
                className="inline-flex min-h-[44px] items-center gap-1.5 rounded-xl bg-[var(--primary)] px-4 text-[13px] font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:opacity-50"
              >
                {savingUserSection ? (
                  <Loader2
                    size={14}
                    className="animate-spin"
                    aria-hidden="true"
                  />
                ) : (
                  <Save size={14} aria-hidden="true" />
                )}
                <span>
                  {t("v1_1_wiki.viewer.saveNotesBtn", {
                    defaultValue: "Save Notes",
                  })}
                </span>
              </button>
            </div>
          </div>
        ) : hasCustomUserNotes ? (
          <div
            onClick={handleMarkdownClick}
            className="max-w-[68ch] text-[14px] leading-relaxed text-[var(--foreground)]"
          >
            <MarkdownRenderer
              content={preprocessWikilinks(detail.user_section_md)}
            />
          </div>
        ) : (
          <p className="rounded-xl border border-dashed border-[var(--border)] bg-[var(--background)] px-4 py-6 text-center text-[13px] text-[var(--muted-foreground)]">
            {t("v1_1_wiki.viewer.emptyUserSection", {
              defaultValue:
                "No personal notes yet. Click Edit to write your own intuition or counterexamples.",
            })}
          </p>
        )}
      </section>
      ) : null}
    </article>
  );
}
