"use client";

import Link from "next/link";
import { useEffect, useMemo, useState, type JSX } from "react";
import {
  ArrowRight,
  CheckCircle2,
  Clock,
  Compass,
  Flame,
  Loader2,
  ShieldCheck,
  Sparkles,
  Timer,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  compressDirectorSession,
  getDirectorTodayPlan,
  type DirectorDailyPlanPayload,
  type DirectorItemKind,
  type DirectorItemPayload,
  type DirectorStagePhase,
} from "@/features/director/transport/director-api";
import { scopedUrl } from "@/lib/workspace-scope";
import { InlineMathText } from "@/shared/ui/InlineMathText";

export interface GuidedDailyDirectorCardProps {
  pathId?: string;
  subjectId?: string;
  workspaceId?: string;
  compact?: boolean;
  onPlanUpdated?: () => void;
}

function stagePhaseLabelKey(phase: DirectorStagePhase): {
  key: string;
  def: string;
} {
  switch (phase) {
    case "synthesis_boss":
      return {
        key: "director.phase.synthesisBoss",
        def: "综合联动攻坚期",
      };
    case "final_insulation":
      return {
        key: "director.phase.finalInsulation",
        def: "考前保温防坑期",
      };
    case "foundation_advance":
    default:
      return {
        key: "director.phase.foundationAdvance",
        def: "主线筑基推进期",
      };
  }
}

function itemKindLabelKey(kind: DirectorItemKind): {
  key: string;
  def: string;
} {
  switch (kind) {
    case "m0_warmup":
      return { key: "director.itemKind.m0Warmup", def: "M0 热身" };
    case "interleave_review":
      return { key: "director.itemKind.interleaveReview", def: "穿插复盘" };
    case "boss_fusion":
      return { key: "director.itemKind.bossFusion", def: "综合大题" };
    case "final_cram":
      return { key: "director.itemKind.finalCram", def: "保温防坑" };
    case "new_kc":
    default:
      return { key: "director.itemKind.newKc", def: "核心推进" };
  }
}

function pickPrimaryItem(
  items: DirectorItemPayload[],
): DirectorItemPayload | null {
  if (!items.length) return null;
  return (
    items.find((item) => item.outcome === "in_progress") ??
    items.find((item) => item.outcome === "pending") ??
    items[0] ??
    null
  );
}

export function GuidedDailyDirectorCard({
  pathId,
  subjectId,
  workspaceId,
  compact = false,
  onPlanUpdated,
}: GuidedDailyDirectorCardProps): JSX.Element | null {
  const { t, i18n } = useTranslation();
  const zh = !String(i18n?.language ?? "zh")
    .toLowerCase()
    .startsWith("en");
  const language: "zh" | "en" = zh ? "zh" : "en";

  const requestKey = `${pathId ?? ""}|${subjectId ?? ""}|${workspaceId ?? ""}|${language}`;
  const [planState, setPlanState] = useState<{
    key: string;
    plan: DirectorDailyPlanPayload | null;
    compressNotice: string;
  }>({ key: "", plan: null, compressNotice: "" });
  const [compressing, setCompressing] = useState(false);

  useEffect(() => {
    let active = true;
    void getDirectorTodayPlan({
      pathId,
      subjectId,
      language,
      workspaceId,
    })
      .then((res) => {
        if (!active) return;
        setPlanState({
          key: requestKey,
          plan: res.has_plan && res.plan && res.plan.items.length > 0 ? res.plan : null,
          compressNotice: "",
        });
      })
      .catch(() => {
        if (!active) return;
        setPlanState({
          key: requestKey,
          plan: null,
          compressNotice: "",
        });
      });
    return () => {
      active = false;
    };
  }, [language, pathId, requestKey, subjectId, workspaceId]);

  const loaded = planState.key === requestKey;
  const plan = loaded ? planState.plan : null;
  const compressNotice = loaded ? planState.compressNotice : "";

  const primaryItem = useMemo(
    () => (plan ? pickPrimaryItem(plan.items) : null),
    [plan],
  );

  const visibleRhythmItems = useMemo(() => {
    if (!plan) return [];
    const activeOnes = plan.items.filter((item) => item.outcome !== "deferred");
    const list = activeOnes.length > 0 ? activeOnes : plan.items;
    return list.slice(0, 4);
  }, [plan]);

  if (!loaded || !plan || !primaryItem) {
    return null;
  }

  const phaseMeta = stagePhaseLabelKey(plan.stage_phase);
  const totalMinutes = plan.items
    .filter((item) => item.outcome !== "deferred")
    .reduce(
      (acc, item) => acc + Math.max(1, item.calibrated_minutes || item.est_minutes),
      0,
    );
  const doneCount = plan.items.filter(
    (item) => item.outcome === "completed",
  ).length;
  const activeCount = plan.items.filter(
    (item) => item.outcome !== "deferred",
  ).length;

  const activeCompressNotice =
    compressNotice ||
    (zh
      ? plan.compress_notice_zh || ""
      : plan.compress_notice_en || plan.compress_notice_zh || "");

  const handleCompress10m = async () => {
    if (compressing) return;
    setCompressing(true);
    try {
      const res = await compressDirectorSession(
        plan.director_session_id,
        { target_minutes: 10, language },
        workspaceId,
      );
      const notice = zh
        ? res.notice_zh || res.notice_en
        : res.notice_en || res.notice_zh;
      setPlanState({
        key: requestKey,
        plan: res.plan,
        compressNotice: notice || "",
      });
      onPlanUpdated?.();
    } catch {
      /* keep existing plan visible without disrupting learner */
    } finally {
      setCompressing(false);
    }
  };

  return (
    <section
      data-testid="guided-daily-director-card"
      aria-label={t("director.card.ariaLabel", {
        defaultValue: "今日主动领学导演",
      })}
      className={`flex flex-col gap-3 rounded-2xl border border-[var(--border)] bg-[var(--card)] ${
        compact ? "p-3.5" : "p-4 sm:p-5"
      }`}
    >
      {/* Header: Stage phase, countdown & calibration status */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span
            data-testid="director-stage-phase-badge"
            className="inline-flex items-center gap-1.5 rounded-full bg-[var(--accent)] px-2.5 py-0.5 text-[12.5px] font-semibold text-[var(--accent-foreground)]"
          >
            {plan.stage_phase === "final_insulation" ? (
              <ShieldCheck size={13} aria-hidden="true" />
            ) : plan.stage_phase === "synthesis_boss" ? (
              <Flame size={13} aria-hidden="true" />
            ) : (
              <Compass size={13} aria-hidden="true" />
            )}
            <span>{t(phaseMeta.key, { defaultValue: phaseMeta.def })}</span>
          </span>

          {typeof plan.days_to_exam === "number" ? (
            <span className="inline-flex items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--background)] px-2.5 py-0.5 text-[12.5px] font-medium tabular-nums text-[var(--foreground-secondary)]">
              {t("director.card.daysToExam", {
                days: plan.days_to_exam,
                defaultValue: "距考 {{days}} 天",
              })}
            </span>
          ) : null}

          <span
            data-testid="director-meta-strip"
            className="inline-flex items-center gap-1 text-[12.5px] tabular-nums text-[var(--muted-foreground)]"
          >
            <Clock size={13} aria-hidden="true" />
            <span>
              {t("director.card.progressMinutes", {
                done: doneCount,
                total: activeCount,
                minutes: totalMinutes,
                defaultValue: "已完成 {{done}}/{{total}} 幕 · 约 {{minutes}} 分钟",
              })}
            </span>
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {!compact && plan.calibration_sample_count > 0 ? (
            <span className="rounded-md border border-[var(--border)] bg-[var(--background)] px-2 py-0.5 text-[12px] tabular-nums text-[var(--muted-foreground)]">
              {t("director.card.calibratedRatio", {
                ratio: plan.calibrated_multiplier.toFixed(2),
                defaultValue: "耗时自校准 ×{{ratio}}",
              })}
            </span>
          ) : null}

          {plan.cram_only ? (
            <span className="rounded-md bg-[var(--warning-surface)] px-2 py-0.5 text-[12px] font-medium text-[var(--warning-foreground)]">
              {t("director.card.cramOnlyBadge", {
                defaultValue: "保温零新学",
              })}
            </span>
          ) : null}
        </div>
      </div>

      {/* 4-Act Rhythm Strip */}
      <div
        data-testid="director-rhythm-strip"
        className={`grid grid-cols-1 gap-2 ${
          visibleRhythmItems.length >= 4
            ? "sm:grid-cols-2 lg:grid-cols-4"
            : visibleRhythmItems.length === 3
              ? "sm:grid-cols-3"
              : visibleRhythmItems.length === 2
                ? "sm:grid-cols-2"
                : ""
        }`}
      >
        {visibleRhythmItems.map((item, idx) => {
          const kindMeta = itemKindLabelKey(item.item_kind);
          const isPrimary = item.item_id === primaryItem.item_id;
          const isDone = item.outcome === "completed";
          const title = zh
            ? item.title_zh
            : item.title_en || item.title_zh;
          const mins = Math.max(1, item.calibrated_minutes || item.est_minutes);
          return (
            <Link
              key={item.item_id}
              href={scopedUrl(item.launch_href, workspaceId)}
              data-testid={`director-rhythm-item-${item.item_id}`}
              className={`flex flex-col justify-between gap-1.5 rounded-xl border px-3 py-2.5 transition-colors ${
                isPrimary
                  ? "border-[var(--primary)] bg-[var(--accent)]"
                  : isDone
                    ? "border-[var(--border)] bg-[var(--background)] opacity-75"
                    : "border-[var(--border)] bg-[var(--background)] hover:border-[var(--primary)]"
              }`}
            >
              <div className="flex items-center justify-between gap-1.5 text-[12px]">
                <span className="inline-flex items-center gap-1 font-medium text-[var(--primary)] tabular-nums">
                  {isDone ? (
                    <CheckCircle2
                      size={13}
                      className="text-[var(--success)]"
                      aria-hidden="true"
                    />
                  ) : (
                    <Sparkles size={12} aria-hidden="true" />
                  )}
                  <span>
                    {t("director.card.actIndex", {
                      index: idx + 1,
                      kind: t(kindMeta.key, { defaultValue: kindMeta.def }),
                      defaultValue: "第 {{index}} 幕 · {{kind}}",
                    })}
                  </span>
                </span>
                <span className="tabular-nums text-[var(--muted-foreground)]">
                  {t("director.card.itemMinutes", {
                    minutes: mins,
                    defaultValue: "{{minutes}} 分钟",
                  })}
                </span>
              </div>
              <div
                className={`line-clamp-2 text-[13px] font-medium leading-snug ${
                  isDone
                    ? "text-[var(--muted-foreground)] line-through"
                    : "text-[var(--foreground)]"
                }`}
              >
                <InlineMathText text={title} inlineDisplayMath />
              </div>
            </Link>
          );
        })}
      </div>

      {/* Gentle Deferral / Compression Notice */}
      {activeCompressNotice ? (
        <div
          role="status"
          data-testid="director-compress-notice"
          className="flex items-start gap-2 rounded-xl border border-[var(--warning)] bg-[var(--warning-surface)] px-3 py-2 text-[12.5px] text-[var(--warning-foreground)]"
        >
          <Timer size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
          <span>{activeCompressNotice}</span>
        </div>
      ) : null}

      {/* Actions Row */}
      <div className="flex flex-wrap items-center justify-between gap-2.5 pt-0.5">
        <div className="flex flex-wrap items-center gap-2">
          <Link
            href={scopedUrl(primaryItem.launch_href, workspaceId)}
            data-testid="director-primary-launch-link"
            className="inline-flex min-h-[40px] items-center gap-2 rounded-xl bg-[var(--primary)] px-4 py-2 text-[13.5px] font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-90 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
          >
            <span>
              {plan.status === "active"
                ? t("director.card.continueSessionBtn", {
                    defaultValue: "继续今日领学",
                  })
                : t("director.card.startSessionBtn", {
                    defaultValue: "开始今日领学",
                  })}
            </span>
            <ArrowRight size={14} aria-hidden="true" />
          </Link>

          <button
            type="button"
            data-testid="director-compress-10m-btn"
            disabled={compressing}
            onClick={() => void handleCompress10m()}
            className="inline-flex min-h-[40px] items-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--background)] px-3.5 py-2 text-[13px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:opacity-50"
          >
            {compressing ? (
              <Loader2
                size={13}
                className="animate-spin motion-reduce:animate-none"
                aria-hidden="true"
              />
            ) : (
              <Timer size={13} aria-hidden="true" />
            )}
            <span>
              {t("director.card.compress10mBtn", {
                defaultValue: "只剩 10 分钟",
              })}
            </span>
          </button>
        </div>

        <span className="text-[12px] text-[var(--muted-foreground)]">
          {plan.strategy === "probe_first"
            ? t("director.card.strategyProbeFirst", {
                defaultValue: "先测后讲 · 按错因精准切入",
              })
            : t("director.card.strategyTeachFirst", {
                defaultValue: "先讲后练 · 稳步搭脚手架",
              })}
        </span>
      </div>
    </section>
  );
}
