"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import {
  ArrowRight,
  BookOpen,
  ChevronDown,
  ChevronRight,
  Loader2,
  Pencil,
  Play,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { scopedUrl } from "@/lib/workspace-scope";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import type {
  AtlasEditionChapterNode,
  AtlasEditionOutlineResponse,
  AtlasEditionSubKcNode,
  AtlasEditionSummary,
  AtlasEditionVolumeNode,
} from "../transport/stem-atlas-api";

export interface TextbookEditionOutlinePanelProps {
  pathId: string;
  sessionId?: string;
  workspaceId?: string;
  editions: readonly AtlasEditionSummary[];
  selectedEditionId: string;
  onSelectEdition: (editionId: string) => void;
  editionOutline: AtlasEditionOutlineResponse | null;
  loading?: boolean;
  error?: string | null;
  onRetry?: () => void;
}

const RAW_STATE_STYLES: Record<
  AtlasEditionSubKcNode["raw_state"],
  { ink: string; wash: string; labelKey: string }
> = {
  verified: {
    ink: "var(--dt-state-verified)",
    wash: "var(--dt-state-verified-wash)",
    labelKey: "Verified mastered",
  },
  familiar: {
    ink: "var(--dt-state-familiar)",
    wash: "var(--dt-state-familiar-wash)",
    labelKey: "Familiar",
  },
  practicing: {
    ink: "var(--dt-state-practicing)",
    wash: "var(--dt-state-practicing-wash)",
    labelKey: "Studying",
  },
  decaying: {
    ink: "var(--dt-state-decaying)",
    wash: "var(--dt-state-decaying-wash)",
    labelKey: "Review Due",
  },
  unseen: {
    ink: "var(--dt-state-unseen)",
    wash: "var(--dt-state-unseen-wash)",
    labelKey: "Upcoming",
  },
};

function findNextTargetCoordinates(
  outline: AtlasEditionOutlineResponse | null,
): {
  volumeId: string;
  chapterKey: string;
  sectionKey: string;
  subKc: AtlasEditionSubKcNode | null;
} {
  if (!outline || !outline.volumes.length) {
    return { volumeId: "", chapterKey: "", sectionKey: "", subKc: null };
  }
  const targetId = outline.next_sub_kc_id;
  if (targetId) {
    for (const vol of outline.volumes) {
      for (const ch of vol.chapters) {
        for (const sec of ch.sections) {
          const hit = sec.sub_kcs.find((kc) => kc.sub_kc_id === targetId);
          if (hit) {
            return {
              volumeId: vol.volume_id,
              chapterKey: `${vol.volume_id}:${ch.chapter_id}`,
              sectionKey: `${vol.volume_id}:${ch.chapter_id}:${sec.section_id}`,
              subKc: hit,
            };
          }
        }
      }
    }
  }
  const firstVol = outline.volumes[0];
  const firstCh = firstVol?.chapters[0];
  const firstSec = firstCh?.sections[0];
  return {
    volumeId: firstVol?.volume_id ?? "",
    chapterKey: firstVol && firstCh ? `${firstVol.volume_id}:${firstCh.chapter_id}` : "",
    sectionKey:
      firstVol && firstCh && firstSec
        ? `${firstVol.volume_id}:${firstCh.chapter_id}:${firstSec.section_id}`
        : "",
    subKc: null,
  };
}

export function TextbookEditionOutlinePanel({
  pathId,
  sessionId,
  workspaceId,
  editions,
  selectedEditionId,
  onSelectEdition,
  editionOutline,
  loading = false,
  error = null,
  onRetry,
}: TextbookEditionOutlinePanelProps) {
  const { t, i18n } = useTranslation();
  const zh = String(i18n?.language ?? "zh")
    .toLowerCase()
    .startsWith("zh");

  const nextCoords = useMemo(
    () => findNextTargetCoordinates(editionOutline),
    [editionOutline],
  );

  const editionKey = editionOutline
    ? `${editionOutline.subject_id}:${editionOutline.edition_id}`
    : "";

  const [volumeSelection, setVolumeSelection] = useState<{
    editionKey: string;
    volumeId: string;
  } | null>(null);
  const [chapterExpansion, setChapterExpansion] = useState<{
    editionKey: string;
    overrides: Record<string, boolean>;
  }>({ editionKey: "", overrides: {} });
  const [sectionExpansion, setSectionExpansion] = useState<{
    editionKey: string;
    overrides: Record<string, boolean>;
  }>({ editionKey: "", overrides: {} });

  const selectedVolumeId =
    volumeSelection?.editionKey === editionKey
      ? volumeSelection.volumeId
      : nextCoords.volumeId;

  const activeVolume: AtlasEditionVolumeNode | undefined = useMemo(() => {
    if (!editionOutline?.volumes.length) return undefined;
    return (
      editionOutline.volumes.find((v) => v.volume_id === selectedVolumeId) ??
      editionOutline.volumes[0]
    );
  }, [editionOutline, selectedVolumeId]);

  const buildSessionHref = (subKcId: string, stage: "learn" | "practice") => {
    const safeSession = sessionId?.trim() || "new";
    const base = `/learning/mastery/${encodeURIComponent(pathId)}/sessions/${encodeURIComponent(safeSession)}?kc=${encodeURIComponent(subKcId)}&stage=${stage}`;
    return scopedUrl(base, workspaceId);
  };

  const isChapterExpanded = (chapterKey: string): boolean => {
    if (
      chapterExpansion.editionKey === editionKey &&
      Object.prototype.hasOwnProperty.call(
        chapterExpansion.overrides,
        chapterKey,
      )
    ) {
      return Boolean(chapterExpansion.overrides[chapterKey]);
    }
    return chapterKey === nextCoords.chapterKey;
  };

  const isSectionExpanded = (sectionKey: string): boolean => {
    if (
      sectionExpansion.editionKey === editionKey &&
      Object.prototype.hasOwnProperty.call(
        sectionExpansion.overrides,
        sectionKey,
      )
    ) {
      return Boolean(sectionExpansion.overrides[sectionKey]);
    }
    return sectionKey === nextCoords.sectionKey;
  };

  const toggleChapter = (chapterKey: string) => {
    const currentlyOpen = isChapterExpanded(chapterKey);
    setChapterExpansion((prev) => ({
      editionKey,
      overrides: {
        ...(prev.editionKey === editionKey ? prev.overrides : {}),
        [chapterKey]: !currentlyOpen,
      },
    }));
  };

  const toggleSection = (sectionKey: string) => {
    const currentlyOpen = isSectionExpanded(sectionKey);
    setSectionExpansion((prev) => ({
      editionKey,
      overrides: {
        ...(prev.editionKey === editionKey ? prev.overrides : {}),
        [sectionKey]: !currentlyOpen,
      },
    }));
  };

  const activeEditionMeta = useMemo(
    () =>
      editions.find((e) => e.edition_id === (editionOutline?.edition_id || selectedEditionId)) ??
      editions[0],
    [editions, editionOutline?.edition_id, selectedEditionId],
  );

  const summary = editionOutline?.state_summary ?? {
    verified: 0,
    learning: 0,
    review_due: 0,
    unseen: 0,
  };
  const overallPct = Math.max(
    0,
    Math.min(100, Math.round(editionOutline?.progress_pct ?? 0)),
  );

  return (
    <section
      data-testid="textbook-edition-outline-panel"
      aria-label={t("Textbook")}
      className="flex flex-col gap-3 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-4"
    >
      {/* Edition Selector Strip */}
      <div className="flex flex-col gap-2.5 border-b border-[var(--border)] pb-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex min-w-0 items-center gap-2">
            <BookOpen
              size={15}
              className="shrink-0 text-[var(--primary)]"
              aria-hidden="true"
            />
            <span className="text-[13px] font-semibold text-[var(--foreground)]">
              {t("Choose textbook")}
            </span>
            {activeEditionMeta?.publisher_zh ? (
              <span className="truncate text-[12px] text-[var(--muted-foreground)]">
                · {activeEditionMeta.publisher_zh}
              </span>
            ) : null}
          </div>
          {loading ? (
            <span
              data-testid="edition-outline-loading"
              className="inline-flex items-center gap-1.5 text-[12px] text-[var(--muted-foreground)]"
            >
              <Loader2
                size={13}
                className="animate-spin motion-reduce:animate-none"
                aria-hidden="true"
              />
              <span>{t("Loading…")}</span>
            </span>
          ) : null}
        </div>

        <div
          role="group"
          aria-label={t("Choose textbook")}
          data-testid="edition-pill-group"
          className="flex flex-wrap items-center gap-1.5"
        >
          {editions.map((ed) => {
            const isSelected = ed.edition_id === selectedEditionId;
            const label = zh
              ? ed.edition_name_zh
              : ed.edition_name_en || ed.edition_name_zh;
            return (
              <button
                key={ed.edition_id}
                type="button"
                aria-pressed={isSelected}
                data-testid={`edition-pill-${ed.edition_id}`}
                onClick={() => onSelectEdition(ed.edition_id)}
                className={`inline-flex min-h-8 items-center gap-1.5 rounded-full border px-3 py-1 text-[12.5px] font-medium transition-colors ${
                  isSelected
                    ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--primary)]"
                    : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground-secondary)] hover:border-[var(--primary)] hover:text-[var(--foreground)]"
                }`}
              >
                <span>{label}</span>
                {ed.is_default ? (
                  <span className="rounded-full bg-[var(--muted)] px-1.5 py-0.5 text-[12px] font-medium text-[var(--muted-foreground)]">
                    {t("Default")}
                  </span>
                ) : null}
              </button>
            );
          })}
        </div>
      </div>

      {error ? (
        <div
          data-testid="edition-outline-error"
          className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--border)] bg-[var(--background)] px-3.5 py-2.5 text-[12.5px] text-[var(--muted-foreground)]"
        >
          <span>{error}</span>
          {onRetry ? (
            <button
              type="button"
              data-testid="edition-outline-retry"
              onClick={onRetry}
              className="rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-[12px] font-medium text-[var(--primary)] hover:border-[var(--primary)]"
            >
              {t("Try again")}
            </button>
          ) : null}
        </div>
      ) : null}

      {!editionOutline && loading ? (
        <div className="flex min-h-32 items-center justify-center">
          <Loader2
            size={18}
            className="animate-spin text-[var(--muted-foreground)] motion-reduce:animate-none"
            aria-hidden="true"
          />
        </div>
      ) : editionOutline ? (
        <>
          {/* Progress + Next-Up Strip */}
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[var(--border)] bg-[var(--background)] px-3.5 py-2.5">
            <div className="flex flex-wrap items-center gap-2 text-[12px] tabular-nums">
              <span className="font-semibold text-[var(--foreground)]">
                {editionOutline.completed_sub_kcs}/{editionOutline.total_sub_kcs}{" "}
                {t("knowledge points")} ({overallPct}%)
              </span>
              <span
                className="inline-flex items-center rounded-full px-2 py-0.5 font-medium"
                style={{
                  backgroundColor: "var(--dt-state-verified-wash)",
                  color: "var(--dt-state-verified)",
                }}
              >
                {t("Mastered {{count}}", { count: summary.verified })}
              </span>
              <span
                className="inline-flex items-center rounded-full px-2 py-0.5 font-medium"
                style={{
                  backgroundColor: "var(--dt-state-practicing-wash)",
                  color: "var(--dt-state-practicing)",
                }}
              >
                {t("Learning {{count}}", { count: summary.learning })}
              </span>
              {summary.review_due > 0 ? (
                <span
                  className="inline-flex items-center rounded-full px-2 py-0.5 font-medium"
                  style={{
                    backgroundColor: "var(--dt-state-decaying-wash)",
                    color: "var(--dt-state-decaying)",
                  }}
                >
                  {t("Review Due {{count}}", { count: summary.review_due })}
                </span>
              ) : null}
            </div>

            {nextCoords.subKc ? (
              <Link
                href={buildSessionHref(nextCoords.subKc.sub_kc_id, "learn")}
                data-testid="edition-next-up-link"
                className="inline-flex min-h-8 items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 py-1 text-[12px] font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90"
              >
                <span>{t("Next up")}:</span>
                <span className="max-w-[200px] truncate">
                  <InlineMathText text={nextCoords.subKc.name_zh} />
                </span>
                <ArrowRight size={13} aria-hidden="true" />
              </Link>
            ) : null}
          </div>

          {/* Volume Selector Tabs */}
          {editionOutline.volumes.length > 0 ? (
            <div
              role="tablist"
              aria-label={t("Chapter Outline")}
              data-testid="edition-volume-tabs"
              className="flex flex-wrap items-center gap-1.5"
            >
              {editionOutline.volumes.map((vol) => {
                const isSelected = vol.volume_id === activeVolume?.volume_id;
                return (
                  <button
                    key={vol.volume_id}
                    type="button"
                    role="tab"
                    aria-selected={isSelected}
                    data-testid={`edition-volume-tab-${vol.volume_id}`}
                    onClick={() =>
                      setVolumeSelection({
                        editionKey,
                        volumeId: vol.volume_id,
                      })
                    }
                    className={`inline-flex min-h-8 items-center gap-1.5 rounded-xl border px-3 py-1 text-[12.5px] font-medium transition-colors ${
                      isSelected
                        ? "border-[var(--primary)] bg-[var(--card)] text-[var(--foreground)] shadow-xs"
                        : "border-[var(--border)] bg-[var(--secondary)] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                    }`}
                  >
                    <span>{vol.title_zh}</span>
                    <span className="tabular-nums text-[12px] opacity-75">
                      {vol.completed_sub_kcs}/{vol.total_sub_kcs}
                    </span>
                  </button>
                );
              })}
            </div>
          ) : null}

          {/* Chapters -> Sections -> Sub-KCs */}
          {activeVolume ? (
            <div
              data-testid={`edition-volume-panel-${activeVolume.volume_id}`}
              className="flex flex-col gap-2.5"
            >
              {activeVolume.chapters.map((ch: AtlasEditionChapterNode) => {
                const chapterKey = `${activeVolume.volume_id}:${ch.chapter_id}`;
                const isChapterOpen = isChapterExpanded(chapterKey);
                const chPct = Math.max(
                  0,
                  Math.min(100, Math.round(ch.progress_pct)),
                );
                return (
                  <div
                    key={chapterKey}
                    data-testid={`edition-chapter-${ch.chapter_id}`}
                    className="rounded-xl border border-[var(--border)] bg-[var(--background)]"
                  >
                    <button
                      type="button"
                      aria-expanded={isChapterOpen}
                      data-testid={`edition-chapter-toggle-${ch.chapter_id}`}
                      onClick={() => toggleChapter(chapterKey)}
                      className="flex w-full items-center justify-between gap-3 px-3.5 py-2.5 text-left"
                    >
                      <div className="flex min-w-0 items-center gap-2">
                        {isChapterOpen ? (
                          <ChevronDown
                            size={15}
                            className="shrink-0 text-[var(--muted-foreground)]"
                            aria-hidden="true"
                          />
                        ) : (
                          <ChevronRight
                            size={15}
                            className="shrink-0 text-[var(--muted-foreground)]"
                            aria-hidden="true"
                          />
                        )}
                        <span className="truncate text-[13.5px] font-semibold text-[var(--foreground)]">
                          <InlineMathText text={ch.title_zh} />
                        </span>
                      </div>
                      <div className="flex shrink-0 items-center gap-2.5">
                        <div className="hidden h-1.5 w-16 overflow-hidden rounded-full bg-[var(--muted)] sm:block">
                          <div
                            className="h-full rounded-full bg-[var(--primary)]"
                            style={{ width: `${chPct}%` }}
                          />
                        </div>
                        <span className="text-[12px] tabular-nums text-[var(--muted-foreground)]">
                          {ch.completed_sub_kcs}/{ch.total_sub_kcs}
                        </span>
                      </div>
                    </button>

                    {isChapterOpen ? (
                      <div className="flex flex-col gap-2 border-t border-[var(--border)] px-3.5 py-2.5">
                        {ch.sections.map((sec) => {
                          const sectionKey = `${chapterKey}:${sec.section_id}`;
                          const isSecOpen = isSectionExpanded(sectionKey);
                          return (
                            <div
                              key={sectionKey}
                              data-testid={`edition-section-${ch.chapter_id}-${sec.section_id}`}
                              className="rounded-lg border border-[var(--border)] bg-[var(--card)]"
                            >
                              <button
                                type="button"
                                aria-expanded={isSecOpen}
                                data-testid={`edition-section-toggle-${ch.chapter_id}-${sec.section_id}`}
                                onClick={() => toggleSection(sectionKey)}
                                className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left"
                              >
                                <div className="flex min-w-0 items-center gap-1.5">
                                  {isSecOpen ? (
                                    <ChevronDown
                                      size={14}
                                      className="shrink-0 text-[var(--muted-foreground)]"
                                      aria-hidden="true"
                                    />
                                  ) : (
                                    <ChevronRight
                                      size={14}
                                      className="shrink-0 text-[var(--muted-foreground)]"
                                      aria-hidden="true"
                                    />
                                  )}
                                  <span className="truncate text-[13px] font-medium text-[var(--foreground)]">
                                    <InlineMathText text={sec.title_zh} />
                                  </span>
                                </div>
                                <span className="shrink-0 text-[12px] tabular-nums text-[var(--muted-foreground)]">
                                  {sec.completed_sub_kcs}/{sec.total_sub_kcs}
                                </span>
                              </button>

                              {isSecOpen && sec.sub_kcs.length > 0 ? (
                                <ul className="flex flex-col gap-1.5 border-t border-[var(--border)] px-3 py-2">
                                  {sec.sub_kcs.map((kc) => {
                                    const stateStyle =
                                      RAW_STATE_STYLES[kc.raw_state] ??
                                      RAW_STATE_STYLES.unseen;
                                    const isNext =
                                      editionOutline.next_sub_kc_id ===
                                      kc.sub_kc_id;
                                    return (
                                      <li
                                        key={kc.sub_kc_id}
                                        data-testid={`edition-subkc-${kc.sub_kc_id}`}
                                        className={`flex flex-wrap items-center justify-between gap-2 rounded-lg border px-2.5 py-2 ${
                                          isNext
                                            ? "border-[var(--primary)] bg-[var(--accent)]"
                                            : "border-[var(--border)] bg-[var(--background)]"
                                        }`}
                                      >
                                        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2">
                                          <span
                                            className="inline-flex shrink-0 items-center gap-1 rounded-full px-2 py-0.5 text-[12px] font-medium"
                                            style={{
                                              backgroundColor: stateStyle.wash,
                                              color: stateStyle.ink,
                                            }}
                                          >
                                            <span
                                              aria-hidden="true"
                                              className="h-1.5 w-1.5 rounded-full"
                                              style={{
                                                backgroundColor: stateStyle.ink,
                                              }}
                                            />
                                            <span>{t(stateStyle.labelKey)}</span>
                                          </span>
                                          <span className="min-w-0 text-[13px] font-medium text-[var(--foreground)]">
                                            <InlineMathText text={kc.name_zh} />
                                          </span>
                                          {isNext ? (
                                            <span className="rounded-full bg-[var(--primary)] px-2 py-0.5 text-[12px] font-medium text-[var(--primary-foreground)]">
                                              {t("Current focus")}
                                            </span>
                                          ) : null}
                                          <span className="text-[12px] tabular-nums text-[var(--muted-foreground)]">
                                            {t("~{{minutes}} min", {
                                              minutes: kc.est_minutes,
                                            })}
                                          </span>
                                        </div>

                                        <div className="flex shrink-0 flex-wrap items-center gap-1.5">
                                          <Link
                                            href={buildSessionHref(
                                              kc.sub_kc_id,
                                              "learn",
                                            )}
                                            data-testid={`edition-learn-btn-${kc.sub_kc_id}`}
                                            className="inline-flex min-h-8 items-center gap-1 rounded-lg bg-[var(--primary)] px-2.5 py-1 text-[12px] font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90"
                                          >
                                            <Play size={12} aria-hidden="true" />
                                            <span>
                                              {t("Whiteboard Lesson")}
                                            </span>
                                          </Link>
                                          <Link
                                            href={buildSessionHref(
                                              kc.sub_kc_id,
                                              "practice",
                                            )}
                                            data-testid={`edition-practice-btn-${kc.sub_kc_id}`}
                                            className="inline-flex min-h-8 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-[12px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
                                          >
                                            <Pencil
                                              size={12}
                                              aria-hidden="true"
                                            />
                                            <span>{t("Direct Practice")}</span>
                                          </Link>
                                        </div>
                                      </li>
                                    );
                                  })}
                                </ul>
                              ) : null}
                            </div>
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
    </section>
  );
}
