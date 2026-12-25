"use client";

import { useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import {
  BookOpen,
  ChevronDown,
  ChevronRight,
  MapPin,
  Search,
  X,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { openPdfPreciseAnchor } from "@/lib/pdf-anchor-navigation";
import { activeWorkspaceId } from "@/lib/workspace-scope";
import {
  clampFallbackQuote,
  parseAnchorFragment,
  type PdfPreciseAnchor,
} from "@/shared/reading/pdf-precise-anchor";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import type { WikiTreeBookNode } from "../model/types";

export interface WikiBookOverviewProps {
  book?: WikiTreeBookNode | null;
  compiledMd: string;
  anchors?: PdfPreciseAnchor[];
  materialId?: string;
  onNavigateWikilink: (target: string) => void;
  onOpenAnchor?: (anchor: PdfPreciseAnchor) => void;
}

interface ParsedBookSection {
  pageKey: string;
  title: string;
  level: number;
  locatorFrom: number;
  locatorTo: number;
  anchor: PdfPreciseAnchor | null;
}

interface ChapterGroup {
  groupId: string;
  root: ParsedBookSection | null;
  children: ParsedBookSection[];
}

function inferHierarchyLevel(title: string, explicitLevel?: number): number {
  if (typeof explicitLevel === "number" && explicitLevel > 1) {
    return Math.min(3, Math.max(1, Math.floor(explicitLevel)));
  }
  const clean = title.trim();
  if (/^(?:chapter|part|第\s*[一二三四五六七八九十百\d]+\s*[章篇编])/i.test(clean)) {
    return 1;
  }
  const numMatch = clean.match(/^(\d+(?:\.\d+){0,3})(?=[\s.:：、)\-]|$)/);
  if (numMatch) {
    const parts = numMatch[1].split(".").filter(Boolean);
    if (parts.length >= 3) return 3;
    if (parts.length === 2) return 2;
    return 1;
  }
  return explicitLevel && explicitLevel >= 1 ? Math.min(3, explicitLevel) : 1;
}

function formatPageRangeLabel(from: number, to: number): string {
  const safeFrom = Math.max(1, Math.floor(from || 1));
  const safeTo = Math.max(safeFrom, Math.floor(to || safeFrom));
  return safeFrom === safeTo ? `p.${safeFrom}` : `p.${safeFrom}–${safeTo}`;
}

function parseBookSectionsFromMarkdown(
  compiledMd: string,
  materialId: string,
): ParsedBookSection[] {
  if (!compiledMd) return [];
  const results: ParsedBookSection[] = [];
  const lines = compiledMd.split(/\r?\n/);

  for (const rawLine of lines) {
    const line = rawLine.trim();
    if (!line.startsWith("- ")) continue;

    let pageKey = "";
    let title = "";
    const wikiMatch = line.match(
      /^-\s+\[\[(books\/[^\]|\n]+?)(?:\|([^\]\n]+?))?\]\]/,
    );
    if (wikiMatch) {
      pageKey = (wikiMatch[1] ?? "").trim();
      title = (wikiMatch[2] ?? pageKey.split("/").pop() ?? "").trim();
    } else {
      const mdMatch = line.match(
        /^-\s+\[([^\]]+)\]\((books\/[^)\s]+)\)/,
      );
      if (mdMatch) {
        title = (mdMatch[1] ?? "").trim();
        pageKey = (mdMatch[2] ?? "").trim();
      }
    }
    if (!pageKey || !title) continue;

    const rangeMatch = line.match(/`?p\.(\d+)(?:[-–—](\d+))?`?/i);
    const locatorFrom = rangeMatch ? Number.parseInt(rangeMatch[1] ?? "1", 10) : 1;
    const locatorTo =
      rangeMatch && rangeMatch[2]
        ? Number.parseInt(rangeMatch[2], 10)
        : locatorFrom;

    let anchor: PdfPreciseAnchor | null = null;
    const dtMatch = line.match(/\[[^\]]+\]\((#dt-anchor=[^)\s]+)\)/);
    if (dtMatch?.[1]) {
      anchor = parseAnchorFragment(dtMatch[1]);
    }
    if (!anchor && materialId) {
      anchor = {
        schema_version: 1,
        content_workspace_id: activeWorkspaceId(),
        reading_collection_id: "",
        material_id: materialId,
        sha256: "",
        page_1based: Math.max(1, locatorFrom),
        bbox_norm: null,
        quote_hash: "",
        fallback_quote: clampFallbackQuote(title),
        source_kind: "locator_only",
      };
    }

    results.push({
      pageKey,
      title,
      level: inferHierarchyLevel(title),
      locatorFrom: Math.max(1, locatorFrom),
      locatorTo: Math.max(Math.max(1, locatorFrom), locatorTo),
      anchor,
    });
  }

  return results;
}

export function WikiBookOverview({
  book = null,
  compiledMd,
  anchors = [],
  materialId = "",
  onNavigateWikilink,
  onOpenAnchor,
}: WikiBookOverviewProps) {
  const { t } = useTranslation();
  const router = useRouter();
  const [filterQuery, setFilterQuery] = useState("");
  const [collapsedChapters, setCollapsedChapters] = useState<Record<string, boolean>>({});

  const effectiveMaterialId = book?.material_id || materialId || "";

  const sections = useMemo<ParsedBookSection[]>(() => {
    const mdParsed = parseBookSectionsFromMarkdown(compiledMd, effectiveMaterialId);
    const mdByPageKey = new Map(mdParsed.map((item) => [item.pageKey, item]));

    if (book && book.sections.length > 0) {
      return book.sections.map((sec) => {
        const fromMd = mdByPageKey.get(sec.page_key);
        const locFrom = Math.max(
          1,
          sec.locator_from ?? fromMd?.locatorFrom ?? 1,
        );
        const locTo = Math.max(
          locFrom,
          sec.locator_to ?? fromMd?.locatorTo ?? locFrom,
        );
        const matchedAnchor =
          fromMd?.anchor ??
          anchors.find((a) => a.page_1based === locFrom) ??
          (effectiveMaterialId
            ? {
                schema_version: 1 as const,
                content_workspace_id: activeWorkspaceId(),
                reading_collection_id: "",
                material_id: effectiveMaterialId,
                sha256: "",
                page_1based: locFrom,
                bbox_norm: null,
                quote_hash: "",
                fallback_quote: clampFallbackQuote(sec.title),
                source_kind: "locator_only" as const,
              }
            : null);
        return {
          pageKey: sec.page_key,
          title: sec.title,
          level: inferHierarchyLevel(sec.title, sec.level),
          locatorFrom: locFrom,
          locatorTo: locTo,
          anchor: matchedAnchor,
        };
      });
    }

    return mdParsed;
  }, [anchors, book, compiledMd, effectiveMaterialId]);

  const filteredSections = useMemo(() => {
    const q = filterQuery.trim().toLowerCase();
    if (!q) return sections;
    return sections.filter((sec) => {
      const pageLabel = formatPageRangeLabel(sec.locatorFrom, sec.locatorTo);
      return `${sec.title} ${pageLabel} ${sec.pageKey}`.toLowerCase().includes(q);
    });
  }, [filterQuery, sections]);

  const chapterGroups = useMemo<ChapterGroup[]>(() => {
    if (filterQuery.trim()) {
      return filteredSections.map((sec) => ({
        groupId: sec.pageKey,
        root: sec,
        children: [],
      }));
    }
    const groups: ChapterGroup[] = [];
    let currentGroup: ChapterGroup | null = null;
    for (const sec of filteredSections) {
      if (sec.level <= 1 || !currentGroup) {
        currentGroup = {
          groupId: sec.pageKey,
          root: sec.level <= 1 ? sec : null,
          children: sec.level <= 1 ? [] : [sec],
        };
        groups.push(currentGroup);
      } else {
        currentGroup.children.push(sec);
      }
    }
    return groups;
  }, [filterQuery, filteredSections]);

  const handleOpenSourceAnchor = (sec: ParsedBookSection) => {
    const targetAnchor: PdfPreciseAnchor = sec.anchor ?? {
      schema_version: 1,
      content_workspace_id: activeWorkspaceId(),
      reading_collection_id: "",
      material_id: effectiveMaterialId,
      sha256: "",
      page_1based: sec.locatorFrom,
      bbox_norm: null,
      quote_hash: "",
      fallback_quote: clampFallbackQuote(sec.title),
      source_kind: "locator_only",
    };
    if (onOpenAnchor) {
      onOpenAnchor(targetAnchor);
    } else {
      openPdfPreciseAnchor(targetAnchor, (path) => router.push(path));
    }
  };

  const renderSectionRow = (sec: ParsedBookSection, indentLevel: number) => {
    const pageLabel = formatPageRangeLabel(sec.locatorFrom, sec.locatorTo);
    const indentClass =
      indentLevel >= 3 ? "pl-10" : indentLevel === 2 ? "pl-6" : "pl-3";
    const canOpenSource = Boolean(effectiveMaterialId || sec.anchor?.material_id);

    return (
      <div
        key={sec.pageKey}
        data-testid={`wiki-book-row-${sec.pageKey}`}
        className={`flex min-h-[44px] items-center justify-between gap-2 rounded-xl border border-[var(--border)] bg-[var(--background)] pr-2 transition-colors hover:border-[var(--primary)] hover:bg-[var(--accent)] ${indentClass}`}
      >
        <button
          type="button"
          data-testid={`wiki-book-section-${sec.pageKey}`}
          onClick={() => onNavigateWikilink(sec.pageKey)}
          className="flex min-h-[44px] min-w-0 flex-1 items-center gap-2 py-2 text-left text-[13.5px] font-medium text-[var(--foreground)]"
        >
          <span className="min-w-0 flex-1 truncate">
            <InlineMathText text={sec.title} />
          </span>
        </button>

        {canOpenSource ? (
          <button
            type="button"
            data-testid={`wiki-book-anchor-${sec.pageKey}`}
            onClick={(event) => {
              event.stopPropagation();
              handleOpenSourceAnchor(sec);
            }}
            className="inline-flex min-h-[36px] shrink-0 items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--card)] px-2.5 text-[12.5px] font-medium tabular-nums text-[var(--primary)] transition-colors hover:border-[var(--primary)]"
          >
            <MapPin size={12} aria-hidden="true" />
            <span>
              {pageLabel} ·{" "}
              {t("wiki.bookOverview.openAnchor", { defaultValue: "打开原文" })}
            </span>
          </button>
        ) : (
          <span className="shrink-0 rounded-full border border-[var(--border)] bg-[var(--card)] px-2.5 py-0.5 text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
            {pageLabel}
          </span>
        )}
      </div>
    );
  };

  return (
    <section
      data-testid="wiki-book-overview"
      className="rounded-2xl border border-[var(--border)] bg-[var(--card)] p-5"
    >
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <BookOpen
            size={17}
            className="shrink-0 text-[var(--primary)]"
            aria-hidden="true"
          />
          <h2 className="font-serif text-[16px] font-semibold text-[var(--foreground)]">
            ①{" "}
            {t("wiki.bookOverview.title", {
              defaultValue: "教材章节目录",
            })}
          </h2>
          <span className="rounded-full border border-[var(--border)] bg-[var(--background)] px-2 py-0.5 text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
            {t("wiki.bookOverview.sections", {
              count: sections.length,
              defaultValue: "{{count}} 节",
            })}
          </span>
        </div>

        <div className="relative w-full sm:w-[240px]">
          <Search
            size={14}
            className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[var(--muted-foreground)]"
            aria-hidden="true"
          />
          <input
            type="text"
            data-testid="wiki-book-filter"
            value={filterQuery}
            onChange={(event) => setFilterQuery(event.target.value)}
            aria-label={t("wiki.bookOverview.filterPlaceholder", {
              defaultValue: "筛选章节或页码…",
            })}
            placeholder={t("wiki.bookOverview.filterPlaceholder", {
              defaultValue: "筛选章节或页码…",
            })}
            className="min-h-[44px] w-full rounded-xl border border-[var(--input)] bg-[var(--background)] pl-9 pr-8 text-[13px] text-[var(--foreground)] outline-none focus:border-[var(--primary)]"
          />
          {filterQuery ? (
            <button
              type="button"
              aria-label={t("Clear", { defaultValue: "Clear" })}
              onClick={() => setFilterQuery("")}
              className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-1 text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
            >
              <X size={13} aria-hidden="true" />
            </button>
          ) : null}
        </div>
      </div>

      {chapterGroups.length === 0 ? (
        <p className="rounded-xl border border-dashed border-[var(--border)] bg-[var(--background)] px-4 py-6 text-center text-[13px] text-[var(--muted-foreground)]">
          {t("wiki.bookOverview.emptyFilter", {
            defaultValue: "未找到匹配的章节。",
          })}
        </p>
      ) : (
        <div className="space-y-2.5">
          {chapterGroups.map((group) => {
            const hasChildren = group.children.length > 0;
            const collapsed = Boolean(collapsedChapters[group.groupId]);
            return (
              <div key={group.groupId} className="space-y-1.5">
                {group.root ? (
                  <div className="flex items-center gap-1.5">
                    {hasChildren ? (
                      <button
                        type="button"
                        data-testid={`wiki-book-chapter-toggle-${group.groupId}`}
                        aria-expanded={!collapsed}
                        aria-label={group.root.title}
                        onClick={() =>
                          setCollapsedChapters((prev) => ({
                            ...prev,
                            [group.groupId]: !prev[group.groupId],
                          }))
                        }
                        className="inline-flex min-h-[44px] w-8 shrink-0 items-center justify-center rounded-xl border border-[var(--border)] bg-[var(--background)] text-[var(--muted-foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--foreground)]"
                      >
                        {collapsed ? (
                          <ChevronRight size={14} aria-hidden="true" />
                        ) : (
                          <ChevronDown size={14} aria-hidden="true" />
                        )}
                      </button>
                    ) : null}
                    <div className="min-w-0 flex-1">
                      {renderSectionRow(group.root, 1)}
                    </div>
                  </div>
                ) : null}

                {hasChildren && !collapsed ? (
                  <div className="space-y-1.5">
                    {group.children.map((child) =>
                      renderSectionRow(child, child.level),
                    )}
                  </div>
                ) : null}
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
