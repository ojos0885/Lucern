"use client";

import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { ChevronDown, ChevronUp } from "lucide-react";
import type { NotebookEntry } from "@/lib/notebook-api";
import {
  getEvidenceGroups,
  type EvidenceGroupedSummary,
} from "@/lib/practice-api";

const COUNT_KEYS = ["independent", "hinted", "revealed", "unmastered"] as const;

export function entryChapterGroupKey(
  entry: Pick<NotebookEntry, "material_title" | "section_title">,
): string {
  const book = (entry.material_title || "").trim();
  const section = (entry.section_title || "").trim();
  if (section) return `${book}\u0000${section}`;
  if (book) return `${book}\u0000`;
  return "\u0000";
}

export function entryTopicGroupKey(
  entry: Pick<NotebookEntry, "knowledge_point_id">,
): string {
  return (entry.knowledge_point_id || "").trim() || "\u0000";
}

export interface SelectedEvidenceGroup {
  groupBy: "chapter" | "topic";
  key: string;
  label: string;
}

export interface BankMasteryPanelProps {
  workspaceId?: string;
  scopeActive?: boolean;
  scopeLoading?: boolean;
  scopedItems?: Pick<
    NotebookEntry,
    "material_title" | "section_title" | "knowledge_point_id"
  >[];
  selectedGroup?: SelectedEvidenceGroup | null;
  onSelectGroup?: (group: SelectedEvidenceGroup | null) => void;
}

/**
 * Chapter / knowledge-point rollup of the four evidence states.
 *
 * Denominator is stated on screen: only questions with a graded attempt count.
 * An empty group says 「暂无作答」 rather than "0%" — a percentage with no
 * answers would claim the learner failed rather than that nothing happened.
 */
export function BankMasteryPanel({
  workspaceId,
  scopeActive = false,
  scopeLoading = false,
  scopedItems,
  selectedGroup = null,
  onSelectGroup,
}: BankMasteryPanelProps) {
  const { t } = useTranslation();
  const [groupBy, setGroupBy] = useState<"chapter" | "topic">("chapter");
  const [expanded, setExpanded] = useState(false);
  const requestKey = JSON.stringify([workspaceId ?? "", groupBy]);
  const [result, setResult] = useState<{
    key: string;
    summary: EvidenceGroupedSummary | null;
    error: string;
  } | null>(null);
  const summary = result?.key === requestKey ? result.summary : null;
  const error = result?.key === requestKey ? result.error : "";

  useEffect(() => {
    let cancelled = false;
    getEvidenceGroups(groupBy, workspaceId)
      .then((value) => {
        if (!cancelled) setResult({ key: requestKey, summary: value, error: "" });
      })
      .catch((err) => {
        if (!cancelled) {
          setResult({
            key: requestKey,
            summary: null,
            error: err instanceof Error ? err.message : String(err),
          });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [groupBy, workspaceId, requestKey]);

  const visibleGroups = useMemo(() => {
    if (!summary) return [];
    if (!scopeActive) return summary.groups;
    const allowedKeys = new Set(
      (scopedItems ?? []).map((entry) =>
        groupBy === "chapter"
          ? entryChapterGroupKey(entry)
          : entryTopicGroupKey(entry),
      ),
    );
    return summary.groups.filter((g) => allowedKeys.has(g.key));
  }, [summary, scopeActive, scopedItems, groupBy]);

  const label = (key: string) =>
    key === "independent"
      ? t("Independent")
      : key === "hinted"
        ? t("Used hints")
        : key === "revealed"
          ? t("Answer revealed")
          : t("Unmastered");

  const collapsible = Boolean(onSelectGroup);
  const isExpanded = collapsible ? expanded || Boolean(selectedGroup) : true;

  // When scoped to a subject/module/course, wait for scoped items and avoid
  // flashing unrelated cross-subject groups or empty shells before expansion.
  if (scopeActive) {
    if (scopeLoading) return null;
    if ((scopedItems?.length ?? 0) === 0) return null;
    if (!isExpanded) {
      if (!summary && !error) return null;
      if (summary && visibleGroups.length === 0) return null;
    } else if (!collapsible && summary && visibleGroups.length === 0) {
      return null;
    }
  }

  return (
    <section
      data-mastery-groups="true"
      data-group-by={groupBy}
      data-denominator={summary?.denominator ?? undefined}
      className="rounded-xl border border-[var(--border)] bg-[var(--card)] px-4 py-2.5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex min-w-0 items-center gap-2">
          <h2 className="text-[13px] font-semibold text-[var(--foreground)]">
            {t("Mastery evidence")}
          </h2>
          {summary ? (
            <span className="text-[12px] tabular-nums text-[var(--muted-foreground)]">
              ({visibleGroups.length})
            </span>
          ) : null}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {isExpanded && (
            <div
              role="tablist"
              aria-label={t("Group mastery by")}
              className="flex items-center gap-1 rounded-lg bg-muted/60 p-0.5"
            >
              {(["chapter", "topic"] as const).map((key) => (
                <button
                  key={key}
                  type="button"
                  role="tab"
                  aria-selected={groupBy === key}
                  data-mastery-group-tab={key}
                  onClick={() => setGroupBy(key)}
                  className={`rounded-md px-2.5 py-1 text-[12px] font-medium transition-colors ${
                    groupBy === key
                      ? "bg-[var(--card)] text-[var(--foreground)] shadow-sm"
                      : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                  }`}
                >
                  {key === "chapter" ? t("Chapter") : t("Knowledge point")}
                </button>
              ))}
            </div>
          )}

          {collapsible && (
            <button
              type="button"
              data-testid="bank-mastery-toggle-btn"
              aria-expanded={isExpanded}
              onClick={() => setExpanded((prev) => !prev)}
              className="inline-flex items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-[12px] font-medium text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
            >
              <span>{isExpanded ? t("Collapse") : t("Expand")}</span>
              {isExpanded ? (
                <ChevronUp size={13} aria-hidden="true" />
              ) : (
                <ChevronDown size={13} aria-hidden="true" />
              )}
            </button>
          )}
        </div>
      </div>

      {isExpanded && (
        <>
          {error ? (
            <p role="alert" className="mt-2 text-[12px] text-[var(--danger-text)]">
              {t("Could not load the evidence summary.")}
            </p>
          ) : !summary ? (
            <p role="status" className="mt-2 text-[12px] text-[var(--muted-foreground)]">
              {t("Loading…")}
            </p>
          ) : visibleGroups.length === 0 ? (
            <p className="mt-2 text-[12px] text-[var(--muted-foreground)]">
              {t("No graded answers yet")}
            </p>
          ) : (
            <ul className="mt-2 max-h-56 divide-y divide-[var(--border)] overflow-y-auto pr-1">
              {visibleGroups.map((group) => {
                const isSelected =
                  selectedGroup?.groupBy === groupBy &&
                  selectedGroup.key === group.key;
                const rowBody = (
                  <>
                    <div className="flex flex-wrap items-baseline justify-between gap-2">
                      <span
                        className={`text-[12.5px] font-medium ${
                          isSelected
                            ? "text-[var(--accent-foreground)]"
                            : "text-[var(--foreground)]"
                        }`}
                      >
                        {group.label}
                      </span>
                      <span className="text-[12px] tabular-nums text-[var(--muted-foreground)]">
                        {group.denominator === 0
                          ? t("No graded answers yet")
                          : `${t("Independent rate")} ${Math.round(
                              (group.rates.independent || 0) * 100,
                            )}% (${group.counts.independent}/${group.denominator})`}
                      </span>
                    </div>
                    <div className="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-[12px] text-[var(--muted-foreground)]">
                      {COUNT_KEYS.map((key) => (
                        <span key={key} data-mastery-count={key}>
                          {label(key)} {group.counts[key] ?? 0}
                        </span>
                      ))}
                    </div>
                  </>
                );

                return (
                  <li
                    key={group.key}
                    data-mastery-group={group.key}
                    data-denominator={group.denominator}
                    className="py-1"
                  >
                    {onSelectGroup ? (
                      <button
                        type="button"
                        aria-pressed={isSelected}
                        data-mastery-group-btn={group.key}
                        onClick={() =>
                          onSelectGroup(
                            isSelected
                              ? null
                              : {
                                  groupBy,
                                  key: group.key,
                                  label: group.label,
                                },
                          )
                        }
                        className={`block w-full rounded-[var(--dt-radius-md)] px-2.5 py-1.5 text-left transition-colors ${
                          isSelected
                            ? "border border-primary/30 bg-[var(--accent)] text-[var(--accent-foreground)]"
                            : "border border-transparent hover:bg-muted/60"
                        }`}
                      >
                        {rowBody}
                      </button>
                    ) : (
                      <div className="py-1">{rowBody}</div>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
          <p className="mt-1.5 text-[12px] text-[var(--muted-foreground)]">
            {t("Counts only include questions with a graded attempt.")}
          </p>
        </>
      )}
    </section>
  );
}

export default BankMasteryPanel;
