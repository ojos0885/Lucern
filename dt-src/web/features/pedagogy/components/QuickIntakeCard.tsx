"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { ArrowRight, Check, Compass, Sparkles } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Button } from "@/shared/ui/Button";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import {
  submitLearnerIntake,
  type LearnerIntakeResponse,
} from "@/features/pedagogy/transport/guidance-policy-api";
import { scopedUrl } from "@/lib/workspace-scope";

const AdaptivePlacementDialog = dynamic(
  () =>
    import("./AdaptivePlacementDialog").then(
      (mod) => mod.AdaptivePlacementDialog,
    ),
  { ssr: false },
);

export interface QuickIntakeKnowledgePoint {
  id: string;
  name: string;
}

export interface QuickIntakeCardProps {
  pathId: string;
  courseTitle?: string;
  subjectId?: string;
  workspaceId?: string;
  knowledgePoints: QuickIntakeKnowledgePoint[];
  onCompleted?: (result: LearnerIntakeResponse) => void;
  onSkip?: () => void;
  className?: string;
}

export function QuickIntakeCard({
  pathId,
  courseTitle,
  subjectId,
  workspaceId,
  knowledgePoints,
  onCompleted,
  onSkip,
  className = "",
}: QuickIntakeCardProps) {
  const { t } = useTranslation();
  const [hydrated, setHydrated] = useState(false);
  useEffect(() => {
    setHydrated(true);
  }, []);
  const visibleKcs = knowledgePoints.slice(0, 10);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [paceMode, setPaceMode] = useState<"exam_sprint" | "systematic">(
    "systematic",
  );
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<LearnerIntakeResponse | null>(null);
  const [placementOpen, setPlacementOpen] = useState(false);
  const segRef = useRef<HTMLDivElement>(null);

  const toggleKc = (id: string) => {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id],
    );
  };

  const handleSubmit = async (skipped = false) => {
    if (submitting || !pathId) return;
    setSubmitting(true);
    setError(null);
    try {
      const response = await submitLearnerIntake(pathId, {
        claimed_known_kc_ids: skipped ? [] : selectedIds,
        study_pace_mode: paceMode,
        skipped,
      });
      setResult(response);
      onCompleted?.(response);
      if (skipped) onSkip?.();
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : t("Action failed", { defaultValue: "操作失败，请重试" }),
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <section
      data-testid="quick-intake-card"
      aria-label={t("b2b.intake.title", { defaultValue: "10 秒学前自报" })}
      className={`rounded-2xl border border-[var(--border)] bg-[var(--card)] p-4 sm:p-5 ${className}`}
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <Sparkles
              size={15}
              className="text-[var(--primary)]"
              aria-hidden="true"
            />
            <h2 className="font-serif text-[16px] font-semibold text-[var(--foreground)]">
              {t("b2b.intake.title", { defaultValue: "10 秒学前自报" })}
              {courseTitle ? ` · ${courseTitle}` : ""}
            </h2>
          </div>
          <p className="mt-1 text-[13px] leading-[1.5] text-[var(--muted-foreground)]">
            {t("b2b.intake.subtitle", {
              defaultValue:
                "点选你已熟悉的知识点，系统将优先推荐待强化内容，不影响真实练习验证记录。",
            })}
          </p>
        </div>

        <div
          ref={segRef}
          role="radiogroup"
          aria-label={t("b2b.intake.title", { defaultValue: "10 秒学前自报" })}
          className="lk-seg inline-flex items-center gap-1 rounded-xl border border-[var(--border)] bg-[var(--secondary)] p-1"
        >
          {(
            [
              {
                id: "exam_sprint",
                label: t("b2b.intake.goalCram", { defaultValue: "考前急救速通" }),
              },
              {
                id: "systematic",
                label: t("b2b.intake.goalSystematic", {
                  defaultValue: "系统精学",
                }),
              },
            ] as const
          ).map((option) => {
            const checked = paceMode === option.id;
            return (
              <button
                key={option.id}
                type="button"
                role="radio"
                data-liquid-control="tab"
                data-testid={`intake-pace-${option.id}`}
                aria-checked={checked}
                tabIndex={checked ? 0 : -1}
                onClick={() => setPaceMode(option.id)}
                onKeyDown={(event) => {
                  if (
                    !["ArrowLeft", "ArrowRight", "Home", "End"].includes(
                      event.key,
                    )
                  ) {
                    return;
                  }
                  event.preventDefault();
                  const next =
                    event.key === "Home"
                      ? "exam_sprint"
                      : event.key === "End"
                        ? "systematic"
                        : paceMode === "exam_sprint"
                          ? "systematic"
                          : "exam_sprint";
                  setPaceMode(next);
                  segRef.current
                    ?.querySelector<HTMLButtonElement>(
                      `[data-testid="intake-pace-${next}"]`,
                    )
                    ?.focus();
                }}
                className={`inline-flex min-h-8 items-center rounded-lg px-2.5 py-1 text-[12.5px] font-medium transition-colors ${
                  checked
                    ? "bg-[var(--card)] text-[var(--foreground)] shadow-xs ring-1 ring-[var(--border)]"
                    : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                }`}
              >
                {option.label}
              </button>
            );
          })}
        </div>
      </div>

      {visibleKcs.length > 0 ? (
        <div
          className="mt-3.5 flex flex-wrap gap-2"
          data-testid="intake-kc-pills"
        >
          {visibleKcs.map((kc) => {
            const active = selectedIds.includes(kc.id);
            return (
              <button
                key={kc.id}
                type="button"
                data-testid={`intake-kc-pill-${kc.id}`}
                aria-pressed={active}
                onClick={() => toggleKc(kc.id)}
                className={`inline-flex min-h-9 items-center gap-1.5 rounded-full border px-3 py-1 text-[12.5px] font-medium transition-colors ${
                  active
                    ? "border-[var(--primary)] bg-[var(--dt-state-familiar-wash)] text-[var(--dt-state-familiar)]"
                    : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground-secondary)] hover:border-[var(--primary)]"
                }`}
              >
                {active ? <Check size={13} aria-hidden="true" /> : null}
                <InlineMathText text={kc.name} inlineDisplayMath />
              </button>
            );
          })}
        </div>
      ) : null}

      {error ? (
        <p
          role="alert"
          className="mt-3 text-[12.5px] text-[var(--danger-text)]"
        >
          {error}
        </p>
      ) : null}

      {result ? (
        <div
          data-testid="intake-result-banner"
          className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[var(--border)] bg-[var(--dt-state-familiar-wash)] px-3.5 py-2.5"
        >
          <div className="min-w-0 flex-1">
            <p className="text-[13px] font-medium text-[var(--dt-state-familiar)]">
              {t("b2b.intake.appliedNotice", {
                defaultValue: "已按自报起点生成优先学习顺序",
              })}
            </p>
            {result.recommended_first_kp_title ? (
              <p className="mt-0.5 truncate text-[12.5px] text-[var(--foreground-secondary)]">
                <InlineMathText
                  text={result.recommended_first_kp_title}
                  inlineDisplayMath
                />
              </p>
            ) : null}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {result.next_kst_placement_available ? (
              <button
                type="button"
                data-testid="intake-deep-placement-btn"
                disabled={!hydrated}
                onClick={() => setPlacementOpen(true)}
                className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 py-1.5 text-[12.5px] font-medium text-[var(--foreground)] hover:border-[var(--primary)] disabled:opacity-50"
              >
                <Compass size={14} aria-hidden="true" />
                <span>
                  {t("b2b.intake.deepPlacement", {
                    defaultValue: "深度摸底诊断 →",
                  })}
                </span>
              </button>
            ) : null}
            <Link
              href={scopedUrl(result.recommended_entry_href, workspaceId)}
              data-testid="intake-start-recommended-link"
              className="inline-flex min-h-9 items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3.5 py-1.5 text-[12.5px] font-medium text-[var(--primary-foreground)]"
            >
              <span>
                {t("v1_1_polish_a.trackC.startWhiteboardLesson", {
                  defaultValue: "开始白板课",
                })}
              </span>
              <ArrowRight size={14} aria-hidden="true" />
            </Link>
          </div>
        </div>
      ) : (
        <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
          <button
            type="button"
            data-testid="intake-skip-btn"
            disabled={!hydrated || submitting}
            onClick={() => void handleSubmit(true)}
            className="inline-flex min-h-9 items-center rounded-lg px-2.5 py-1.5 text-[12.5px] font-medium text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)] disabled:opacity-50"
          >
            {t("Skip", { defaultValue: "跳过" })}
          </button>
          <Button
            variant="primary"
            size="sm"
            loading={!hydrated || submitting}
            data-testid="intake-submit-btn"
            onClick={() => void handleSubmit(false)}
          >
            {t("b2b.intake.submit", { defaultValue: "确认起点并开始" })}
          </Button>
        </div>
      )}

      {placementOpen ? (
        <AdaptivePlacementDialog
          open={placementOpen}
          pathId={pathId}
          subjectId={subjectId}
          workspaceId={workspaceId}
          onClose={() => setPlacementOpen(false)}
          onApplied={() => {
            setPlacementOpen(false);
          }}
        />
      ) : null}
    </section>
  );
}
