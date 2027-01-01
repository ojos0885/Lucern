"use client";

import { useCallback, useEffect, useState } from "react";
import {
  CheckCircle2,
  Clock,
  FileEdit,
  Loader2,
  RotateCcw,
  Search,
  Sparkles,
  XCircle,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { isImeComposing } from "@/lib/ime";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { SemanticCallout } from "@/shared/ui/SemanticCallout";
import {
  getPracticeHistory,
  type HistorySourceFilter,
  type HistoryVerdictFilter,
  type PracticeHistoryAttemptItem,
  type PracticeHistorySessionRun,
} from "../transport/review-workbench-api";
import { historyVerdictLabel } from "../model/history-verdict";
import { toApiScopeFilterParams, type ReviewScope } from "../model/review-scope";

export interface PracticeHistoryTimelineProps {
  scope: ReviewScope;
  onOpenEntry: (entryId: number, contentWorkspaceId?: string) => void;
  onRetryMistakes: (entryIds: number[]) => void;
  onClearRunFilter?: () => void;
}

function formatDurationMs(ms: number | null | undefined): string {
  if (typeof ms !== "number" || !Number.isFinite(ms) || ms <= 0) return "—";
  const sec = Math.round(ms / 1000);
  if (sec < 60) return `${sec}s`;
  const min = Math.floor(sec / 60);
  const rem = sec % 60;
  return `${min}m ${rem}s`;
}

export function PracticeHistoryTimeline({
  scope,
  onOpenEntry,
  onRetryMistakes,
  onClearRunFilter,
}: PracticeHistoryTimelineProps) {
  const { t } = useTranslation();
  const [groupBy, setGroupBy] = useState<"timeline" | "session_run">(
    scope.sessionRunId ? "session_run" : "timeline",
  );
  const [verdict, setVerdict] = useState<HistoryVerdictFilter>("all");
  const [source, setSource] = useState<HistorySourceFilter>("all");
  const [hasHandwriting, setHasHandwriting] = useState(false);
  const [includeUndone, setIncludeUndone] = useState(false);
  const [searchInput, setSearchInput] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [items, setItems] = useState<PracticeHistoryAttemptItem[]>([]);
  const [runs, setRuns] = useState<PracticeHistorySessionRun[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setSearchQuery(searchInput.trim());
    }, 250);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  const scopeFilter = toApiScopeFilterParams(scope);

  const loadFirstPage = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await getPracticeHistory(
        {
          ...scopeFilter,
          verdict,
          source,
          has_handwriting: hasHandwriting || undefined,
          include_undone: includeUndone || undefined,
          search: searchQuery || undefined,
          session_run_id: scope.sessionRunId || undefined,
          group_by: groupBy,
          limit: 30,
        },
        scope.workspace,
      );
      setItems(res.items ?? []);
      setRuns(res.session_runs ?? []);
      setNextCursor(res.next_cursor ?? null);
      setHasMore(Boolean(res.has_more && res.next_cursor));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    groupBy,
    hasHandwriting,
    includeUndone,
    scope.courseId,
    scope.gradeBand,
    scope.kcId,
    scope.materialId,
    scope.misconceptionCode,
    scope.moduleId,
    scope.sessionRunId,
    scope.subjectId,
    scope.uncategorized,
    scope.workspace,
    searchQuery,
    source,
    verdict,
  ]);

  useEffect(() => {
    void loadFirstPage();
  }, [loadFirstPage]);

  const handleLoadMore = async () => {
    if (!hasMore || !nextCursor || loadingMore) return;
    setLoadingMore(true);
    try {
      const res = await getPracticeHistory(
        {
          ...scopeFilter,
          verdict,
          source,
          has_handwriting: hasHandwriting || undefined,
          include_undone: includeUndone || undefined,
          search: searchQuery || undefined,
          session_run_id: scope.sessionRunId || undefined,
          group_by: groupBy,
          cursor: nextCursor,
          limit: 30,
        },
        scope.workspace,
      );
      setItems((prev) => [...prev, ...(res.items ?? [])]);
      if (res.session_runs?.length) {
        setRuns((prev) => {
          const seen = new Set(prev.map((r) => r.session_run_id));
          return [
            ...prev,
            ...res.session_runs.filter((r) => !seen.has(r.session_run_id)),
          ];
        });
      }
      setNextCursor(res.next_cursor ?? null);
      setHasMore(Boolean(res.has_more && res.next_cursor));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoadingMore(false);
    }
  };

  return (
    <section data-testid="practice-history-timeline" className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border)] pb-3">
        <div>
          <h2 className="text-[18px] font-semibold text-[var(--foreground)]">
            {t("reviewWorkbench.history.title")}
          </h2>
          <p className="text-[12.5px] text-[var(--muted-foreground)]">
            {t("reviewWorkbench.history.subtitle")}
          </p>
        </div>

        <div
          role="group"
          aria-label={t("reviewWorkbench.history.groupByLabel")}
          className="inline-flex rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] p-0.5 text-[12.5px]"
        >
          <button
            type="button"
            data-testid="history-group-timeline-btn"
            aria-pressed={groupBy === "timeline"}
            onClick={() => setGroupBy("timeline")}
            className={`rounded-[var(--dt-radius-sm)] px-3 py-1 font-medium transition-colors ${
              groupBy === "timeline"
                ? "bg-[var(--primary)] text-[var(--primary-foreground)]"
                : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
            }`}
          >
            {t("reviewWorkbench.history.groupByTimeline")}
          </button>
          <button
            type="button"
            data-testid="history-group-runs-btn"
            aria-pressed={groupBy === "session_run"}
            onClick={() => setGroupBy("session_run")}
            className={`rounded-[var(--dt-radius-sm)] px-3 py-1 font-medium transition-colors ${
              groupBy === "session_run"
                ? "bg-[var(--primary)] text-[var(--primary-foreground)]"
                : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
            }`}
          >
            {t("reviewWorkbench.history.groupByRuns")}
          </button>
        </div>
      </div>

      {scope.sessionRunId && (
        <SemanticCallout
          tone="info"
          action={
            onClearRunFilter ? (
              <button
                type="button"
                onClick={onClearRunFilter}
                className="text-[12.5px] font-semibold underline"
              >
                {t("reviewWorkbench.history.clearRunFilter")}
              </button>
            ) : undefined
          }
        >
          {t("reviewWorkbench.history.filteringByRun", { run: scope.sessionRunId })}
        </SemanticCallout>
      )}

      <div className="flex flex-wrap items-center gap-2">
        <div className="relative min-w-[200px] flex-1">
          <Search
            size={14}
            className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[var(--muted-foreground)]"
            aria-hidden="true"
          />
          <input
            aria-label={t("reviewWorkbench.history.searchPlaceholder")}
            type="text"
            data-testid="history-search-input"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            onKeyDown={(e) => {
              if (isImeComposing(e)) return;
              if (e.key === "Escape") setSearchInput("");
            }}
            placeholder={t("reviewWorkbench.history.searchPlaceholder")}
            className="h-9 w-full rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] pl-8 pr-3 text-[13px] text-[var(--foreground)] placeholder:text-[var(--muted-foreground)] focus:border-[var(--ring)] focus:outline-none"
          />
        </div>

        <select
          aria-label={t("reviewWorkbench.history.verdictLabel")}
          data-testid="history-verdict-select"
          value={verdict}
          onChange={(e) => setVerdict(e.target.value as HistoryVerdictFilter)}
          className="h-9 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-2.5 text-[12.5px] text-[var(--foreground)]"
        >
          <option value="all">{t("reviewWorkbench.history.verdict.all")}</option>
          <option value="independent">{t("reviewWorkbench.history.verdict.independent")}</option>
          <option value="wrong">{t("reviewWorkbench.history.verdict.wrong")}</option>
          <option value="hinted">{t("reviewWorkbench.history.verdict.hinted")}</option>
          <option value="revealed">{t("reviewWorkbench.history.verdict.revealed")}</option>
          <option value="appealed">{t("reviewWorkbench.history.verdict.appealed")}</option>
          <option value="cram">{t("reviewWorkbench.history.verdict.cram")}</option>
        </select>

        <select
          aria-label={t("reviewWorkbench.history.sourceLabel")}
          data-testid="history-source-select"
          value={source}
          onChange={(e) => setSource(e.target.value as HistorySourceFilter)}
          className="h-9 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-2.5 text-[12.5px] text-[var(--foreground)]"
        >
          <option value="all">{t("reviewWorkbench.history.source.all")}</option>
          <option value="practice">{t("reviewWorkbench.history.source.practice")}</option>
          <option value="mastery_path">{t("reviewWorkbench.history.source.mastery_path")}</option>
          <option value="immersive_reading">
            {t("reviewWorkbench.history.source.immersive_reading")}
          </option>
          <option value="deep_question">{t("reviewWorkbench.history.source.deep_question")}</option>
          <option value="placement">{t("reviewWorkbench.history.source.placement")}</option>
          <option value="import">{t("reviewWorkbench.history.source.import")}</option>
        </select>

        <label className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-2.5 text-[12.5px] text-[var(--foreground)]">
          <input
            type="checkbox"
            checked={hasHandwriting}
            onChange={(e) => setHasHandwriting(e.target.checked)}
            className="h-3.5 w-3.5 accent-[var(--primary)]"
          />
          <span>{t("reviewWorkbench.history.onlyHandwriting")}</span>
        </label>

        <label className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-2.5 text-[12.5px] text-[var(--foreground)]">
          <input
            type="checkbox"
            checked={includeUndone}
            onChange={(e) => setIncludeUndone(e.target.checked)}
            className="h-3.5 w-3.5 accent-[var(--primary)]"
          />
          <span>{t("reviewWorkbench.history.includeUndone")}</span>
        </label>
      </div>

      {error ? <SemanticCallout tone="danger">{error}</SemanticCallout> : null}

      {loading ? (
        <div className="flex items-center justify-center py-12 text-[13px] text-[var(--muted-foreground)]">
          <Loader2 size={16} className="mr-2 animate-spin" />
          <span>{t("Loading…")}</span>
        </div>
      ) : groupBy === "session_run" && runs.length > 0 ? (
        <div className="space-y-3">
          {runs.map((run) => (
            <div
              key={run.session_run_id}
              data-testid={`history-run-card-${run.session_run_id}`}
              className="rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] p-4"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="min-w-0 flex-1 space-y-0.5">
                  <div className="text-[14px] font-semibold text-[var(--foreground)]">
                    {run.subject_summary || t("reviewWorkbench.history.defaultRunTitle")}
                  </div>
                  <div className="text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
                    {`${t("reviewWorkbench.history.runStats", {
                      count: run.attempt_count,
                      accuracy:
                        typeof run.accuracy_pct === "number"
                          ? `${Math.round(run.accuracy_pct)}%`
                          : "—",
                      duration: formatDurationMs(run.total_duration_ms),
                    })} · ${new Date(run.started_at * 1000).toLocaleString()}`}
                  </div>
                </div>
                {run.mistake_entry_ids.length > 0 && (
                  <button
                    type="button"
                    data-testid={`history-retry-run-${run.session_run_id}`}
                    onClick={() => onRetryMistakes(run.mistake_entry_ids)}
                    className="inline-flex min-h-[34px] items-center gap-1.5 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-3 py-1.5 text-[12.5px] font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90"
                  >
                    <RotateCcw size={13} aria-hidden="true" />
                    <span>
                      {t("reviewWorkbench.history.retryRunMistakesBtn", {
                        count: run.mistake_entry_ids.length,
                      })}
                    </span>
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      ) : items.length === 0 ? (
        <div className="rounded-[var(--dt-radius-lg)] border border-dashed border-[var(--border)] px-6 py-10 text-center">
          <p className="text-[14px] font-medium text-[var(--foreground)]">
            {t("reviewWorkbench.history.emptyTitle")}
          </p>
          <p className="mt-1 text-[13px] text-[var(--muted-foreground)]">
            {t("reviewWorkbench.history.emptyHint")}
          </p>
        </div>
      ) : (
        <ul className="space-y-2">
          {items.map((item) => (
            <li key={item.attempt_key}>
              <button
                type="button"
                data-testid={`history-attempt-row-${item.attempt_key}`}
                disabled={item.entry_id == null}
                onClick={() => {
                  if (item.entry_id == null) return;
                  if (item.content_workspace_id) {
                    onOpenEntry(item.entry_id, item.content_workspace_id);
                  } else {
                    onOpenEntry(item.entry_id);
                  }
                }}
                className={`flex w-full items-start justify-between gap-3 rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] px-4 py-3 text-left transition-colors duration-[var(--dt-duration-short)] ${
                  item.entry_id == null
                    ? "cursor-default opacity-90"
                    : "hover:border-[var(--primary)]"
                }`}
              >
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex flex-wrap items-center gap-1.5 text-[12.5px] text-[var(--muted-foreground)]">
                    {item.is_correct === true ? (
                      <CheckCircle2
                        size={14}
                        className="shrink-0 text-[var(--success)]"
                        aria-hidden="true"
                      />
                    ) : item.is_correct === false ? (
                      <XCircle
                        size={14}
                        className="shrink-0 text-[var(--danger-text)]"
                        aria-hidden="true"
                      />
                    ) : null}
                    <span className="font-medium text-[var(--foreground)]">
                      {historyVerdictLabel(item.verdict_badge, t)}
                    </span>
                    {(item.subject_name || item.module_name || item.kc_label) && (
                      <span>
                        <InlineMathText
                          text={`· ${[item.subject_name, item.module_name, item.kc_label]
                            .filter(Boolean)
                            .join(" / ")}`}
                          inlineDisplayMath
                        />
                      </span>
                    )}
                    {item.is_cram && item.verdict_badge !== "cram" && (
                      <span className="font-medium text-[var(--warning)]">
                        {`· ${t("reviewWorkbench.history.cramBadge")}`}
                      </span>
                    )}
                    {item.misconception_tag && (
                      <span className="text-[var(--warning)]">{`· ${item.misconception_tag}`}</span>
                    )}
                  </div>

                  <div className="line-clamp-2 text-[14px] text-[var(--foreground)]">
                    <InlineMathText text={item.question_preview} inlineDisplayMath />
                  </div>

                  {item.user_answer_preview && (
                    <div className="truncate text-[12.5px] text-[var(--foreground-secondary)]">
                      {`${t("Your Answer")}: `}
                      <InlineMathText text={item.user_answer_preview} inlineDisplayMath />
                    </div>
                  )}
                </div>

                <div className="flex shrink-0 flex-col items-end gap-1 text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
                  <span>{new Date(item.occurred_at * 1000).toLocaleDateString()}</span>
                  <span className="inline-flex items-center gap-1.5">
                    {item.has_handwriting && (
                      <span
                        title={t("reviewWorkbench.history.handwritingTag")}
                        className="inline-flex items-center"
                      >
                        <FileEdit size={12} aria-hidden="true" />
                      </span>
                    )}
                    {item.has_step_audit && (
                      <span
                        title={t("reviewWorkbench.history.stepAuditTag")}
                        className="inline-flex items-center"
                      >
                        <Sparkles size={12} aria-hidden="true" />
                      </span>
                    )}
                    <Clock size={12} aria-hidden="true" />
                    <span>{formatDurationMs(item.response_time_ms)}</span>
                  </span>
                </div>
              </button>
            </li>
          ))}
        </ul>
      )}

      {hasMore && (
        <div className="flex justify-center pt-2">
          <button
            type="button"
            data-testid="history-load-more-btn"
            disabled={loadingMore}
            onClick={() => void handleLoadMore()}
            className="inline-flex min-h-[38px] items-center gap-2 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-4 py-1.5 text-[13px] font-medium text-[var(--foreground)] transition-colors hover:bg-muted disabled:opacity-45"
          >
            {loadingMore && <Loader2 size={14} className="animate-spin" />}
            <span>{t("reviewWorkbench.history.loadMoreBtn")}</span>
          </button>
        </div>
      )}
    </section>
  );
}
