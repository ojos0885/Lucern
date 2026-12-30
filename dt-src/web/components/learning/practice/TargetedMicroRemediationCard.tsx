"use client";

import { SourceImage } from "@/shared/ui/SourceImage";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { ArrowRight, BookOpen, FlaskConical, GitBranch, Lightbulb, Loader2, Sparkles } from "lucide-react";
import { useTranslation } from "react-i18next";
import Markdown from "@/components/common/MarkdownRenderer";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { dispatchLabSocraticFollowup } from "@/features/lab/model/lab-followup";
import { openLabIntent } from "@/features/lab/model/lab-intent-bridge";
import { apiUrl } from "@/lib/api";

const InteractiveMathLab = dynamic(
  () => import("@/components/visualize/InteractiveMathLab"),
  { ssr: false },
);
import {
  fetchInlineSourceSnippet,
  requestMicroRemediation,
  type MicroRemediationResponse,
  type SourceSnippetResponse,
} from "@/lib/closed-loop-api";

export function TargetedMicroRemediationCard({
  entryId,
  wrongAnswer,
  workspaceId,
  autoStart = false,
}: {
  entryId: number;
  wrongAnswer: string;
  workspaceId?: string;
  autoStart?: boolean;
}) {
  const { t, i18n } = useTranslation();
  const [loading, setLoading] = useState(false);
  const [data, setData] = useState<MicroRemediationResponse | null>(null);
  const [sourceOpen, setSourceOpen] = useState(false);
  const [sourceLoading, setSourceLoading] = useState(false);
  const [snippet, setSnippet] = useState<SourceSnippetResponse | null>(null);
  const autoFiredRef = useRef(false);

  async function handleDiagnose() {
    if (loading) return;
    setLoading(true);
    try {
      const res = await requestMicroRemediation(
        entryId,
        {
          wrong_answer: wrongAnswer,
          language: i18n.language || "zh",
        },
        workspaceId,
      );
      setData(res);
    } catch {
      // Keep trigger retryable
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (autoStart && !autoFiredRef.current && !data && !loading) {
      autoFiredRef.current = true;
      void handleDiagnose();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [autoStart, entryId]);

  async function toggleSourceDrawer() {
    if (!data?.material_id) return;
    if (sourceOpen) {
      setSourceOpen(false);
      return;
    }
    setSourceOpen(true);
    if (snippet || sourceLoading) return;
    setSourceLoading(true);
    try {
      const next = await fetchInlineSourceSnippet(
        data.material_id,
        data.locator || 1,
        workspaceId,
      );
      setSnippet(next);
    } catch {
      // Non-fatal if material file was moved
    } finally {
      setSourceLoading(false);
    }
  }

  return (
    <div
      data-testid="targeted-micro-remediation-card"
      className="rounded-2xl border border-warning/30 bg-warning-surface/60 p-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="inline-flex items-center gap-1.5 rounded-full bg-warning-surface px-2.5 py-0.5 text-xs font-semibold text-warning-foreground">
          <Lightbulb size={12.5} aria-hidden="true" />
          <span>{t("closedLoop.remediationBadge")}</span>
        </span>
        {!data && (
          <button
            type="button"
            data-testid="micro-remediation-trigger"
            disabled={loading}
            onClick={() => void handleDiagnose()}
            className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-3 py-1.5 text-xs font-medium text-primary-foreground hover:opacity-95 disabled:opacity-50"
          >
            {loading ? (
              <Loader2 size={13} className="animate-spin" aria-hidden="true" />
            ) : (
              <Sparkles size={13} aria-hidden="true" />
            )}
            <span>
              {loading
                ? t("closedLoop.remediationLoading")
                : t("closedLoop.remediationBtn")}
            </span>
          </button>
        )}
      </div>

      {data && (
        <div data-testid="micro-remediation-body" className="mt-3 space-y-2.5 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <div className="inline-flex items-center gap-1.5 rounded-md border border-warning/30 bg-background px-2.5 py-1 text-xs font-semibold text-foreground">
              <InlineMathText text={data.trap_hit} inlineDisplayMath />
            </div>
            {data.from_distractor_tag && (
              <span
                data-testid="distractor-misconception-tag-badge"
                className="inline-flex items-center rounded-full bg-warning-surface px-2 py-0.5 text-xs font-medium text-warning-foreground"
              >
                {t("closedLoop.distractorTagRoutedBadge")}
              </span>
            )}
          </div>

          <div className="rounded-xl border border-border bg-card p-3">
            <p className="text-xs font-semibold text-warning-foreground">
              {t("closedLoop.remediationWhyWrong")}
            </p>
            <div className="mt-1 text-xs leading-relaxed text-foreground">
              <Markdown content={data.why_wrong} />
            </div>
          </div>

          <div className="rounded-xl border border-success/30 bg-success-surface p-3">
            <p className="text-xs font-semibold text-success-foreground">
              {t("closedLoop.remediationCoreBridge")}
            </p>
            <div className="mt-1 text-xs leading-relaxed text-foreground">
              <Markdown content={data.core_bridge} />
            </div>
          </div>

          {data.prerequisite_root_cause && (
            <div
              data-testid="remediation-prereq-root-cause"
              className="rounded-xl border border-destructive/30 bg-card p-3"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-[var(--danger-text)]">
                  <GitBranch size={13} aria-hidden="true" />
                  <span>
                    {t("closedLoop.prereqRootCauseTitle", {
                      name: data.prerequisite_root_cause.prereq_kp_name,
                      pct: Math.round(data.prerequisite_root_cause.prereq_mastery * 100),
                    })}
                  </span>
                </span>
                <Link
                  href={`/learning/mastery/${encodeURIComponent(data.prerequisite_root_cause.path_id)}`}
                  className="inline-flex items-center gap-1 rounded-lg bg-primary px-2.5 py-1 text-xs font-medium text-primary-foreground hover:opacity-90"
                >
                  <span>{t("closedLoop.prereqPatchBtn")}</span>
                  <ArrowRight size={11} aria-hidden="true" />
                </Link>
              </div>
              <div className="mt-1.5 text-xs leading-relaxed text-foreground">
                <Markdown content={data.prerequisite_root_cause.causal_bridge} variant="compact" />
              </div>
            </div>
          )}

          {data.math_lab && (
            <div
              data-testid="remediation-math-lab"
              className="space-y-2 overflow-hidden rounded-xl border border-primary/25 bg-background p-2.5"
            >
              <InteractiveMathLab
                payload={data.math_lab}
                title={t("closedLoop.remediationMathLabTitle")}
                compact
                onFollowup={(summaryLines, promptText) => {
                  dispatchLabSocraticFollowup(
                    {
                      mode: "math",
                      title: t("closedLoop.remediationMathLabTitle"),
                      summaryLines,
                      socraticAntiSpoiler: true,
                      hostSurface: "practice",
                      origin: {
                        source: "practice_remediation",
                        entryId,
                        workspaceId,
                      },
                    },
                    {
                      promptOverride: promptText,
                      zh: String(i18n.language || "zh").toLowerCase().startsWith("zh"),
                    },
                  );
                }}
              />
              <div className="flex justify-end">
                <button
                  type="button"
                  onClick={() =>
                    openLabIntent({
                      version: 1,
                      mode: "math",
                      displayTarget: "page",
                      title: t("closedLoop.remediationMathLabTitle"),
                      origin: {
                        source: "practice_remediation",
                        entryId,
                        workspaceId,
                      },
                      mathPayload: data.math_lab ?? undefined,
                    })
                  }
                  className="inline-flex items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-xs font-medium text-[var(--primary)] hover:bg-[var(--accent)]"
                >
                  <FlaskConical size={12} aria-hidden="true" />
                  <span>{t("lab.actions.expandInFullLab")}</span>
                </button>
              </div>
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
            {data.has_source && data.material_id && (
              <button
                type="button"
                data-testid="inline-source-drawer-toggle"
                onClick={() => void toggleSourceDrawer()}
                className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-background px-2.5 py-1.5 text-xs font-medium text-foreground hover:bg-muted"
              >
                <BookOpen size={13} className="text-primary" aria-hidden="true" />
                <span>
                  {sourceOpen
                    ? t("closedLoop.remediationHideSource")
                    : t("closedLoop.remediationViewSource", {
                        page: data.locator || 1,
                      })}
                </span>
              </button>
            )}
            <span className="text-[11.5px] font-medium text-muted-foreground">
              {t("closedLoop.remediationReadyTransfer")}
            </span>
          </div>

          {sourceOpen && (
            <div
              data-testid="inline-source-drawer"
              className="mt-2 space-y-2 rounded-xl border border-border bg-background p-3 text-xs"
            >
              {sourceLoading ? (
                <p className="flex items-center gap-1.5 text-muted-foreground">
                  <Loader2 size={13} className="animate-spin" aria-hidden="true" />
                  <span>{t("Loading…")}</span>
                </p>
              ) : snippet ? (
                <>
                  {snippet.has_formula_garble && snippet.page_image_url && (
                    <p className="rounded-md bg-primary/10 px-2.5 py-1 text-xs font-medium text-primary">
                      {t("closedLoop.remediationGarbleHint")}
                    </p>
                  )}
                  {snippet.page_image_url?.trim() && (
                    <SourceImage
                      src={apiUrl(snippet.page_image_url)}
                      alt={`${snippet.title} p.${snippet.locator}`}
                      className="h-auto max-h-96 w-full rounded-lg border border-border object-contain bg-white"
                    />
                  )}
                  {snippet.text && (
                    <div className="max-h-56 overflow-y-auto leading-relaxed text-foreground">
                      <Markdown content={snippet.text} />
                    </div>
                  )}
                </>
              ) : null}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
