"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type MouseEvent } from "react";
import {
  AlertTriangle,
  ArrowUpRight,
  BookOpen,
  Loader2,
  X,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import MarkdownRenderer from "@/components/common/MarkdownRenderer";
import { openPdfPreciseAnchor } from "@/lib/pdf-anchor-navigation";
import { activeWorkspaceId, scopedUrl } from "@/lib/workspace-scope";
import {
  normalizeWorkspaceId,
  parseAnchorFragment,
} from "@/shared/reading/pdf-precise-anchor";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import type { WikiPageDetailResponse } from "../model/types";
import { fetchWikiPage } from "../transport/wiki-client";
import { preprocessWikilinks } from "./WikiPageViewer";

export interface WikiPageDrawerViewProps {
  subjectId: string;
  kcId: string;
  kcName?: string;
  workspaceId?: string;
  onClose?: () => void;
}

export function WikiPageDrawerView({
  subjectId,
  kcId,
  kcName,
  workspaceId,
  onClose,
}: WikiPageDrawerViewProps) {
  const { t } = useTranslation();
  const router = useRouter();
  const [fetchState, setFetchState] = useState<{
    pageKey: string;
    error: string | null;
    detail: WikiPageDetailResponse | null;
  } | null>(null);

  const cleanSubject = subjectId.trim();
  const cleanKc = kcId.trim();
  const pageKey =
    cleanSubject && cleanKc ? `subjects/${cleanSubject}/${cleanKc}` : "";

  useEffect(() => {
    if (!pageKey) return;
    const controller = new AbortController();
    void fetchWikiPage(pageKey, {
      signal: controller.signal,
      workspaceId: normalizeWorkspaceId(workspaceId ?? activeWorkspaceId()),
    })
      .then((res) => {
        if (!controller.signal.aborted) {
          setFetchState({ pageKey, error: null, detail: res });
        }
      })
      .catch((err) => {
        if (!controller.signal.aborted) {
          setFetchState({
            pageKey,
            error: err instanceof Error ? err.message : String(err),
            detail: null,
          });
        }
      });
    return () => controller.abort();
  }, [pageKey, workspaceId]);

  const loading = Boolean(pageKey) && fetchState?.pageKey !== pageKey;
  const error = fetchState?.pageKey === pageKey ? fetchState.error : null;
  const detail = fetchState?.pageKey === pageKey ? fetchState.detail : null;

  const fullWikiHref = scopedUrl(
    `/notebooks?tab=wiki&kc=${encodeURIComponent(cleanKc)}`,
    normalizeWorkspaceId(workspaceId ?? activeWorkspaceId()),
  );

  const handleAnchorClick = (event: MouseEvent<HTMLElement>) => {
    const link = (event.target as HTMLElement | null)?.closest("a");
    if (!link) return;
    const href = link.getAttribute("href") ?? "";
    if (href.startsWith("#wiki-link:")) {
      event.preventDefault();
      const target = decodeURIComponent(href.slice("#wiki-link:".length)).trim();
      if (target) {
        const cleanTarget = target.replace(/^\.?\//, "").replace(/\.md$/i, "");
        const targetKc = cleanTarget.split("/").pop() ?? cleanTarget;
        router.push(
          scopedUrl(
            `/notebooks?tab=wiki&kc=${encodeURIComponent(targetKc)}`,
            normalizeWorkspaceId(workspaceId ?? activeWorkspaceId()),
          ),
        );
      }
      return;
    }
    if (href.includes("#dt-anchor=") || href.startsWith("dt-anchor=")) {
      event.preventDefault();
      const parsed = parseAnchorFragment(href);
      if (parsed) {
        openPdfPreciseAnchor(parsed, (path) => router.push(path));
      }
    }
  };

  return (
    <aside
      data-testid={`wiki-drawer-${cleanKc}`}
      aria-label={t("v1_1_wiki.drawer.ariaLabel", {
        defaultValue: "Personal Wiki summary",
      })}
      className="mt-2.5 flex flex-col gap-3 rounded-xl border border-[var(--border)] bg-[var(--background)] p-3.5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] pb-2.5">
        <div className="flex min-w-0 items-center gap-2">
          <BookOpen
            size={15}
            className="shrink-0 text-[var(--primary)]"
            aria-hidden="true"
          />
          <div className="min-w-0">
            <div className="text-[12.5px] font-medium text-[var(--muted-foreground)]">
              {t("v1_1_wiki.drawer.title", { defaultValue: "Personal Wiki" })}
            </div>
            <div className="truncate font-serif text-[14px] font-semibold text-[var(--foreground)]">
              <InlineMathText text={detail?.page_meta.title || kcName || cleanKc} />
            </div>
          </div>
        </div>

        <div className="flex items-center gap-1.5">
          <Link
            href={fullWikiHref}
            data-testid={`wiki-drawer-open-full-${cleanKc}`}
            className="inline-flex min-h-[44px] items-center gap-1 rounded-xl border border-[var(--border)] bg-[var(--card)] px-3 text-[12.5px] font-medium text-[var(--primary)] transition-colors hover:border-[var(--primary)]"
          >
            <span>
              {t("v1_1_wiki.drawer.openFullBtn", {
                defaultValue: "Open Wiki",
              })}
            </span>
            <ArrowUpRight size={13} aria-hidden="true" />
          </Link>
          {onClose ? (
            <button
              type="button"
              onClick={onClose}
              aria-label={t("Close", { defaultValue: "Close" })}
              className="inline-flex min-h-[44px] min-w-[44px] items-center justify-center rounded-xl border border-[var(--border)] bg-[var(--card)] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
            >
              <X size={14} aria-hidden="true" />
            </button>
          ) : null}
        </div>
      </div>

      {loading ? (
        <div className="flex items-center gap-2 py-4 text-[13px] text-[var(--muted-foreground)]">
          <Loader2 size={14} className="animate-spin motion-reduce:animate-none" aria-hidden="true" />
          <span>{t("Loading…", { defaultValue: "Loading…" })}</span>
        </div>
      ) : error ? (
        <p className="text-[12.5px] text-[var(--destructive)]">{error}</p>
      ) : detail ? (
        <div className="space-y-3" onClick={handleAnchorClick}>
          {detail.lint_findings.filter((f) => f.status === "open").length > 0 ? (
            <div
              className="flex items-center gap-1.5 rounded-lg px-3 py-2 text-[12.5px] font-medium"
              style={{
                backgroundColor: "var(--dt-state-decaying-wash)",
                color: "var(--dt-state-decaying)",
              }}
            >
              <AlertTriangle size={13} aria-hidden="true" />
              <span>
                {t("v1_1_wiki.lint.openCount", {
                  count: detail.lint_findings.filter((f) => f.status === "open")
                    .length,
                  defaultValue: "{{count}} memory checks",
                })}
              </span>
            </div>
          ) : null}

          <div className="max-h-[300px] space-y-2.5 overflow-y-auto pr-1">
            {detail.blocks.map((block) => (
              <div
                key={block.block_id}
                className="max-w-[68ch] rounded-lg border border-[var(--border)] bg-[var(--card)] p-3 text-[13px]"
              >
                <div className="mb-1 font-semibold text-[var(--foreground)]">
                  <InlineMathText text={block.title} />
                </div>
                <MarkdownRenderer content={preprocessWikilinks(block.markdown)} />
              </div>
            ))}
            {detail.user_section_md.trim() ? (
              <div className="max-w-[68ch] rounded-lg border border-[var(--border)] bg-[var(--card)] p-3 text-[13px]">
                <div className="mb-1 font-semibold text-[var(--foreground)]">
                  {t("v1_1_wiki.viewer.userSectionTitle", {
                    defaultValue: "My Notes & Feynman Check",
                  })}
                </div>
                <MarkdownRenderer content={preprocessWikilinks(detail.user_section_md)} />
              </div>
            ) : null}
          </div>
        </div>
      ) : null}
    </aside>
  );
}
