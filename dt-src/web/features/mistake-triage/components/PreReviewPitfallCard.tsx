"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, BookOpen, Check, Loader2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useTranslation } from "react-i18next";
import { scopedUrl } from "@/lib/workspace-scope";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import {
  acknowledgePreReviewPitfall,
  type PreReviewPitfallCardPayload,
} from "../transport/mistake-triage-client";

export interface PreReviewPitfallCardProps {
  pitfall: PreReviewPitfallCardPayload | null | undefined;
  workspaceId?: string;
  onDismissed?: (findingId: string) => void;
  onOpenWikiPage?: (pageKey: string, kcId?: string) => void;
}

function isAbortError(err: unknown, signal?: AbortSignal): boolean {
  if (signal?.aborted) return true;
  if (!err || typeof err !== "object") return false;
  const rec = err as { name?: unknown; code?: unknown };
  return rec.name === "AbortError" || rec.code === "request_aborted";
}

export function PreReviewPitfallCard({
  pitfall,
  workspaceId,
  onDismissed,
  onOpenWikiPage,
}: PreReviewPitfallCardProps) {
  const { t } = useTranslation();
  const router = useRouter();

  const [dismissedId, setDismissedId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    setErrorMsg("");
    setBusy(false);
  }, [pitfall?.finding_id]);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  const handleAcknowledge = useCallback(async () => {
    if (!pitfall || busy) return;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setBusy(true);
    setErrorMsg("");
    try {
      await acknowledgePreReviewPitfall(
        pitfall.finding_id,
        "acknowledged",
        {
          signal: controller.signal,
          workspaceId: workspaceId === "*" ? undefined : workspaceId,
        },
      );
      if (!controller.signal.aborted) {
        setDismissedId(pitfall.finding_id);
        onDismissed?.(pitfall.finding_id);
      }
    } catch (err) {
      if (!isAbortError(err, controller.signal)) {
        setErrorMsg(
          err instanceof Error
            ? err.message
            : t("v1_1_triage.pitfall.ackError", {
                defaultValue: "标记已知状态失败，请稍后重试。",
              }),
        );
      }
    } finally {
      if (!controller.signal.aborted) {
        setBusy(false);
      }
    }
  }, [busy, onDismissed, pitfall, t, workspaceId]);

  const handleOpenWiki = useCallback(() => {
    if (!pitfall) return;
    if (onOpenWikiPage) {
      onOpenWikiPage(pitfall.page_key, pitfall.atlas_kc_id);
      return;
    }
    const params = new URLSearchParams({ tab: "wiki" });
    if (pitfall.atlas_kc_id) {
      params.set("kc", pitfall.atlas_kc_id);
    } else if (pitfall.page_key) {
      params.set("page", pitfall.page_key);
    }
    const rawPath = `/notebooks?${params.toString()}`;
    const target =
      workspaceId && workspaceId !== "*" ? scopedUrl(rawPath, workspaceId) : rawPath;
    router.push(target);
  }, [onOpenWikiPage, pitfall, router, workspaceId]);

  if (!pitfall || dismissedId === pitfall.finding_id) {
    return null;
  }

  const reasonLabel =
    pitfall.top_reason_dim === "formula_theorem_gap"
      ? t("v1_1_triage.dim.formulaTheoremGap", {
          defaultValue: "公式/定理不熟",
        })
      : pitfall.top_reason_dim === "reasoning_derail_step_k"
        ? t("v1_1_triage.dim.reasoningDerail", {
            defaultValue: "第 k 步思路跑偏",
          })
        : pitfall.top_reason_dim === "calculation_slip"
          ? t("v1_1_triage.dim.calculationSlip", {
              defaultValue: "计算粗心",
            })
          : "";

  const retentionPct =
    typeof pitfall.retrievability === "number" &&
    Number.isFinite(pitfall.retrievability)
      ? Math.max(0, Math.min(100, Math.round(pitfall.retrievability * 100)))
      : null;

  return (
    <section
      data-testid="pre-review-pitfall-card"
      aria-label={t("v1_1_triage.pitfall.regionLabel", {
        defaultValue: "考前防坑提醒",
      })}
      className="rounded-[var(--dt-radius-xl)] border border-[var(--warning)] bg-[var(--warning-surface)] p-4 text-[var(--warning-foreground)]"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1 space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 text-[12.5px] font-semibold text-[var(--warning)]">
              <AlertTriangle size={14} aria-hidden="true" />
              <span>
                {t("v1_1_triage.pitfall.badge", {
                  defaultValue: "高频易错提醒",
                })}
              </span>
            </span>
            {reasonLabel ? (
              <span className="rounded-full border border-[var(--border)] bg-[var(--card)] px-2.5 py-0.5 text-[12.5px] font-medium text-[var(--foreground)]">
                {reasonLabel}
              </span>
            ) : null}
            {retentionPct !== null ? (
              <span className="text-[12.5px] tabular-nums text-[var(--foreground-secondary)]">
                {t("v1_1_triage.pitfall.retentionHint", {
                  pct: retentionPct,
                  defaultValue: "记忆稳固度约 {{pct}}%",
                })}
              </span>
            ) : null}
          </div>

          <h3 className="font-serif text-[15px] font-semibold text-[var(--foreground)]">
            <InlineMathText
              text={pitfall.kc_title || pitfall.atlas_kc_id}
              inlineDisplayMath
            />
          </h3>

          {pitfall.summary ? (
            <p className="text-[13px] leading-relaxed text-[var(--foreground)]">
              <InlineMathText text={pitfall.summary} inlineDisplayMath />
            </p>
          ) : null}

          {pitfall.preview ? (
            <div className="rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--card)] px-3 py-2 text-[12.5px] leading-relaxed text-[var(--foreground-secondary)]">
              <InlineMathText text={pitfall.preview} inlineDisplayMath />
            </div>
          ) : null}
        </div>

        <div className="flex shrink-0 flex-wrap items-center gap-2">
          <button
            type="button"
            data-testid="pitfall-open-wiki-btn"
            onClick={handleOpenWiki}
            className="inline-flex min-h-[44px] items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] px-3.5 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
          >
            <BookOpen size={14} aria-hidden="true" />
            <span>
              {t("v1_1_triage.pitfall.openWikiBtn", {
                defaultValue: "翻看知识档案",
              })}
            </span>
          </button>

          <button
            type="button"
            data-testid="pitfall-ack-btn"
            disabled={busy}
            onClick={() => void handleAcknowledge()}
            className="inline-flex min-h-[44px] items-center gap-1.5 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-4 text-[12.5px] font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-95 disabled:opacity-50"
          >
            {busy ? (
              <Loader2
                size={14}
                className="animate-spin motion-reduce:animate-none"
                aria-hidden="true"
              />
            ) : (
              <Check size={14} aria-hidden="true" />
            )}
            <span>
              {t("v1_1_triage.pitfall.ackBtn", {
                defaultValue: "知道了",
              })}
            </span>
          </button>
        </div>
      </div>

      {errorMsg ? (
        <p role="alert" className="mt-2 text-[12.5px] text-[var(--danger-text)]">
          {errorMsg}
        </p>
      ) : null}
    </section>
  );
}
