"use client";

import { useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  RefreshCw,
  Sparkles,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import MarkdownRenderer from "@/components/common/MarkdownRenderer";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import type { WikiLintFindingItem } from "../model/types";

const INLINE_WIKILINK_RE = /\[\[([^\]|\n]+?)(?:\|([^\]\n]+?))?\]\]/g;

function renderSummaryWithLinks(
  summary: string,
  onOpenTargetPage?: (pageKey: string) => void,
) {
  if (!summary || !summary.includes("[[")) {
    return <InlineMathText text={summary} />;
  }
  const nodes: React.ReactNode[] = [];
  let cursor = 0;
  let idx = 0;
  for (const match of summary.matchAll(INLINE_WIKILINK_RE)) {
    const start = match.index ?? 0;
    if (start > cursor) {
      nodes.push(
        <InlineMathText
          key={`t-${idx++}`}
          text={summary.slice(cursor, start)}
        />,
      );
    }
    const rawTarget = (match[1] ?? "").trim();
    const rawLabel = (match[2] ?? "").trim();
    const display =
      rawLabel ||
      rawTarget.split("/").pop()?.replace(/[_-]+/g, " ") ||
      rawTarget;
    if (onOpenTargetPage && rawTarget) {
      nodes.push(
        <button
          key={`l-${idx++}`}
          type="button"
          onClick={() => onOpenTargetPage(rawTarget)}
          className="mx-0.5 inline font-medium text-[var(--primary)] underline decoration-primary/40 underline-offset-2 hover:decoration-[var(--primary)]"
        >
          {display}
        </button>,
      );
    } else {
      nodes.push(
        <span key={`s-${idx++}`} className="font-medium text-[var(--foreground)]">
          {display}
        </span>,
      );
    }
    cursor = start + match[0].length;
  }
  if (cursor < summary.length) {
    nodes.push(
      <InlineMathText key={`t-${idx++}`} text={summary.slice(cursor)} />,
    );
  }
  return nodes;
}

export interface WikiLintBannerProps {
  findings: WikiLintFindingItem[];
  busyFindingId?: string | null;
  runningLint?: boolean;
  onRunLint?: () => void;
  onUpdateStatus: (
    findingId: string,
    status: "acknowledged" | "resolved" | "dismissed",
  ) => void;
  onOpenTargetPage?: (pageKey: string) => void;
}

export function WikiLintBanner({
  findings,
  busyFindingId = null,
  runningLint = false,
  onRunLint,
  onUpdateStatus,
  onOpenTargetPage,
}: WikiLintBannerProps) {
  const { t } = useTranslation();
  const [expanded, setExpanded] = useState(false);

  const activeFindings = findings.filter(
    (item) => item.status === "open" || item.status === "acknowledged",
  );
  if (activeFindings.length === 0) return null;

  const hasCritical = activeFindings.some(
    (item) => item.severity === "critical" || item.rule_code === "fsrs_decay_pitfall",
  );
  const badgeStyle = hasCritical
    ? {
        backgroundColor: "var(--dt-state-decaying-wash)",
        color: "var(--dt-state-decaying)",
        borderColor: "var(--dt-state-decaying)",
      }
    : {
        backgroundColor: "var(--dt-state-practicing-wash)",
        color: "var(--dt-state-practicing)",
        borderColor: "var(--dt-state-practicing)",
      };

  const ruleLabel = (ruleCode: string) => {
    switch (ruleCode) {
      case "fsrs_decay_pitfall":
        return t("v1_1_wiki.lint.ruleDecay", {
          defaultValue: "Spaced Review Alert",
        });
      case "contradiction_detected":
        return t("v1_1_wiki.lint.ruleContradiction", {
          defaultValue: "Note Contradiction",
        });
      case "cross_subject_elevation":
        return t("v1_1_wiki.lint.ruleElevation", {
          defaultValue: "Cross-Subject Elevation",
        });
      case "orphan_or_broken_link":
      default:
        return t("v1_1_wiki.lint.ruleBrokenLink", {
          defaultValue: "Citation / Link Check",
        });
    }
  };

  return (
    <section
      data-testid="wiki-lint-banner"
      aria-label={t("v1_1_wiki.lint.bannerAria", {
        defaultValue: "Memory lint reminders",
      })}
      className="rounded-xl border border-[var(--border)] bg-[var(--card)] px-4 py-2.5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <button
          type="button"
          data-testid="wiki-lint-toggle"
          aria-expanded={expanded}
          onClick={() => setExpanded((prev) => !prev)}
          className="inline-flex min-h-[44px] items-center gap-2 text-left text-[13px] font-medium text-[var(--foreground)]"
        >
          <span
            className="inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[12.5px] font-medium tabular-nums"
            style={badgeStyle}
          >
            <AlertTriangle size={13} aria-hidden="true" />
            <span>
              {t("v1_1_wiki.lint.openCount", {
                count: activeFindings.length,
                defaultValue: "{{count}} memory checks",
              })}
            </span>
          </span>
          <span className="text-[12.5px] text-[var(--muted-foreground)]">
            {expanded
              ? t("v1_1_wiki.lint.collapse", { defaultValue: "Hide details" })
              : t("v1_1_wiki.lint.expand", { defaultValue: "Inspect reminders" })}
          </span>
          {expanded ? (
            <ChevronUp size={14} aria-hidden="true" />
          ) : (
            <ChevronDown size={14} aria-hidden="true" />
          )}
        </button>

        {onRunLint ? (
          <button
            type="button"
            data-testid="wiki-lint-run-btn"
            disabled={runningLint}
            onClick={onRunLint}
            className="inline-flex min-h-[44px] items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)] disabled:opacity-50"
          >
            <RefreshCw
              size={13}
              className={runningLint ? "animate-spin" : ""}
              aria-hidden="true"
            />
            <span>
              {t("v1_1_wiki.lint.recheckBtn", { defaultValue: "Re-check" })}
            </span>
          </button>
        ) : null}
      </div>

      {expanded ? (
        <ul className="mt-3 space-y-2.5 border-t border-[var(--border)] pt-3">
          {activeFindings.map((finding) => {
            const pitfallPreview =
              typeof finding.payload?.pitfall_card_preview === "string"
                ? finding.payload.pitfall_card_preview.trim()
                : "";
            const payloadLink =
              typeof finding.payload?.target_page_key === "string"
                ? finding.payload.target_page_key.trim()
                : "";
            const targetLink =
              payloadLink ||
              (finding.page_key && finding.page_key !== "index"
                ? finding.page_key
                : "");
            const isBusy = busyFindingId === finding.finding_id;
            return (
              <li
                key={finding.finding_id}
                data-testid={`wiki-lint-finding-${finding.finding_id}`}
                className="flex flex-col gap-2 rounded-lg border border-[var(--border)] bg-[var(--background)] p-3"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5 text-[12.5px] font-semibold text-[var(--foreground)]">
                    <Sparkles
                      size={13}
                      className="text-[var(--primary)]"
                      aria-hidden="true"
                    />
                    <span>{ruleLabel(finding.rule_code)}</span>
                  </span>
                  <span className="text-[12.5px] text-[var(--muted-foreground)]">
                    {finding.status === "acknowledged"
                      ? t("v1_1_wiki.lint.statusAcknowledged", {
                          defaultValue: "Acknowledged",
                        })
                      : t("v1_1_wiki.lint.statusOpen", {
                          defaultValue: "Needs review",
                        })}
                  </span>
                </div>

                <div className="max-w-[68ch] text-[13px] leading-relaxed text-[var(--foreground-secondary)]">
                  {renderSummaryWithLinks(finding.summary, onOpenTargetPage)}
                </div>

                {pitfallPreview ? (
                  <div className="max-w-[68ch] rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 py-2 text-[13px] text-[var(--foreground)]">
                    <div className="mb-1 text-[12.5px] font-medium text-[var(--primary)]">
                      {t("v1_1_wiki.lint.pitfallCardLabel", {
                        defaultValue: "Personal Pitfall Card (Read-only)",
                      })}
                    </div>
                    <MarkdownRenderer content={pitfallPreview} />
                  </div>
                ) : null}

                <div className="flex flex-wrap items-center gap-2 pt-1">
                  {targetLink && onOpenTargetPage ? (
                    <button
                      type="button"
                      onClick={() => onOpenTargetPage(targetLink)}
                      className="inline-flex min-h-[44px] items-center rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 text-[12.5px] font-medium text-[var(--primary)] transition-colors hover:border-[var(--primary)]"
                    >
                      {t("v1_1_wiki.lint.openRelatedPage", {
                        defaultValue: "Open linked page",
                      })}
                    </button>
                  ) : null}
                  {finding.status === "open" ? (
                    <button
                      type="button"
                      disabled={isBusy}
                      onClick={() =>
                        onUpdateStatus(finding.finding_id, "acknowledged")
                      }
                      className="inline-flex min-h-[44px] items-center rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] disabled:opacity-50"
                    >
                      {t("v1_1_wiki.lint.ackBtn", {
                        defaultValue: "Acknowledge",
                      })}
                    </button>
                  ) : null}
                  <button
                    type="button"
                    disabled={isBusy}
                    onClick={() =>
                      onUpdateStatus(finding.finding_id, "resolved")
                    }
                    className="inline-flex min-h-[44px] items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] disabled:opacity-50"
                  >
                    <CheckCircle2 size={13} aria-hidden="true" />
                    <span>
                      {t("v1_1_wiki.lint.resolveBtn", {
                        defaultValue: "Mark resolved",
                      })}
                    </span>
                  </button>
                  <button
                    type="button"
                    disabled={isBusy}
                    onClick={() =>
                      onUpdateStatus(finding.finding_id, "dismissed")
                    }
                    className="inline-flex min-h-[44px] items-center rounded-lg px-3 text-[12.5px] text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)] disabled:opacity-50"
                  >
                    {t("v1_1_wiki.lint.dismissBtn", {
                      defaultValue: "Dismiss",
                    })}
                  </button>
                </div>
              </li>
            );
          })}
        </ul>
      ) : null}
    </section>
  );
}
