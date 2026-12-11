"use client";

import { Check, Compass, Loader2, Sparkles, UserRound } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import type {
  LearnerProfile,
  UpdateLearnerProfileInput,
} from "@/lib/learning-api";
import type {
  CognitiveBand,
  CognitiveSubBand,
} from "@/features/pedagogy/model/types";
import { TEACH_FIRST_PROFILE_LABEL } from "./next-step-copy";

const GOAL_OPTIONS = [
  {
    id: "from_scratch",
    valueZh: "零基础入门",
    valueEn: "From scratch",
    key: "masteryProfile.goal.fromScratch",
  },
  {
    id: "fill_gaps",
    valueZh: "查漏补缺",
    valueEn: "Fill knowledge gaps",
    key: "masteryProfile.goal.fillGaps",
  },
  {
    id: "exam_sprint",
    valueZh: "考前提分",
    valueEn: "Exam score boost",
    key: "masteryProfile.goal.examSprint",
  },
  {
    id: "deepen_extend",
    valueZh: "进阶拓展",
    valueEn: "Deepen & extend",
    key: "masteryProfile.goal.deepenExtend",
  },
] as const;

const STYLE_OPTIONS = [
  {
    id: "intuitive",
    valueZh: "直觉生活举例",
    valueEn: "Intuitive everyday examples",
    key: "masteryProfile.style.intuitive",
  },
  {
    id: "rigorous",
    valueZh: "严谨推导",
    valueEn: "Rigorous derivation",
    key: "masteryProfile.style.rigorous",
  },
  {
    id: "concise",
    valueZh: "精炼直给要点",
    valueEn: "Concise key points",
    key: "masteryProfile.style.concise",
  },
  {
    id: "socratic",
    valueZh: "苏格拉底引导",
    valueEn: "Socratic guidance",
    key: "masteryProfile.style.socratic",
  },
] as const;

function localizedDefault(zh: boolean, textZh: string, textEn: string): string {
  return zh ? textZh : textEn;
}

function resolveGradeBandLabel(
  gradeBand: string | null | undefined,
  cognitiveBand: CognitiveBand | undefined,
  subBand: CognitiveSubBand | undefined,
  t: (key: string, opts?: Record<string, unknown>) => string,
  zh: boolean,
): string {
  const band = (gradeBand ?? "").trim().toLowerCase();
  if (band === "junior_high" || subBand === "junior_high") {
    return t("masteryProfile.band.juniorHigh", {
      defaultValue: localizedDefault(zh, "初中夯实", "Junior High · Foundation"),
    });
  }
  if (band === "high_school" || band === "senior_high" || subBand === "senior_high") {
    return t("masteryProfile.band.highSchool", {
      defaultValue: localizedDefault(zh, "高中提分", "High School · Exam Mastery"),
    });
  }
  if (band === "university" || band === "undergrad") {
    return t("masteryProfile.band.university", {
      defaultValue: localizedDefault(zh, "大学精研", "University · Core Mastery"),
    });
  }
  if (cognitiveBand === "foundational") {
    return t("masteryProfile.band.foundational", {
      defaultValue: localizedDefault(zh, "基础夯实", "Foundational"),
    });
  }
  if (cognitiveBand === "research_pro") {
    return t("masteryProfile.band.researchPro", {
      defaultValue: localizedDefault(zh, "科研精研", "Research & Advanced"),
    });
  }
  if (cognitiveBand === "undergrad_exam") {
    return t("masteryProfile.band.university", {
      defaultValue: localizedDefault(zh, "大学精研", "University · Core Mastery"),
    });
  }
  return t("masteryProfile.band.balanced", {
    defaultValue: localizedDefault(zh, "均衡推进", "Balanced Pace"),
  });
}

/**
 * Interactive learner profile & tutoring preference card (#Fix-9A).
 *
 * Persists foundation/goal and explanation style directly onto the topic's
 * ``LearningProgress.learner_profile`` so every turn's ``mastery_status``
 * snapshot adapts to the learner immediately, and reflects topic-scoped
 * grade band & adaptive placement outcomes without inheriting stale global
 * cognitive profiles.
 */
export function LearnerProfileCard({
  profile,
  cognitiveBand,
  subBand,
  gradeBand,
  atlasSubjectId,
  placementCompleted = false,
  placementExemptedCount = 0,
  weakPrereqCount = 0,
  onSaveProfile,
  onOpenPlacement,
}: {
  profile: LearnerProfile | null;
  cognitiveBand?: CognitiveBand;
  subBand?: CognitiveSubBand;
  gradeBand?: string | null;
  atlasSubjectId?: string | null;
  placementCompleted?: boolean;
  placementExemptedCount?: number;
  weakPrereqCount?: number;
  onSaveProfile?: (patch: UpdateLearnerProfileInput) => Promise<void>;
  onOpenPlacement?: () => void;
}) {
  const { t, i18n } = useTranslation();
  const zh = String(i18n.language ?? "zh")
    .toLowerCase()
    .startsWith("zh");
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [optimisticPatch, setOptimisticPatch] =
    useState<UpdateLearnerProfileInput | null>(null);

  const effectiveProfile: LearnerProfile | null = profile
    ? {
        ...profile,
        ...optimisticPatch,
      }
    : optimisticPatch
      ? {
          prior_knowledge: optimisticPatch.prior_knowledge ?? "",
          target_level: optimisticPatch.target_level ?? "",
          time_budget: optimisticPatch.time_budget ?? "",
          preferences: optimisticPatch.preferences ?? "",
          teaching_strategy: optimisticPatch.teaching_strategy,
          notes: optimisticPatch.notes ?? "",
          updated_at: 0,
        }
      : null;

  const bandLabel = resolveGradeBandLabel(
    gradeBand,
    cognitiveBand,
    subBand,
    t,
    zh,
  );

  const teachFirst =
    effectiveProfile?.teaching_strategy === "teach_first"
      ? zh
        ? TEACH_FIRST_PROFILE_LABEL.zh
        : t(TEACH_FIRST_PROFILE_LABEL.en)
      : "";
  const teachingPreference = [effectiveProfile?.preferences?.trim(), teachFirst]
    .filter(Boolean)
    .join(" · ");

  const extraRows: [string, string][] = effectiveProfile
    ? (
        [
          [t("Already knows"), effectiveProfile.prior_knowledge],
          [t("Wants to reach"), effectiveProfile.target_level],
          [t("Time available"), effectiveProfile.time_budget],
          [t("How to teach it"), teachingPreference],
          [t("Other"), effectiveProfile.notes],
        ] as [string, string][]
      ).filter(([, value]) => value.trim())
    : [];

  const applyPatch = async (patch: UpdateLearnerProfileInput) => {
    setOptimisticPatch((prev) => ({ ...(prev ?? {}), ...patch }));
    if (!onSaveProfile) return;
    setSaving(true);
    setSaveError(null);
    try {
      await onSaveProfile(patch);
      setOptimisticPatch(null);
    } catch {
      setSaveError(
        t("masteryProfile.saveError", {
          defaultValue: localizedDefault(
            zh,
            "保存失败，请重试",
            "Could not save profile preference. Try again.",
          ),
        }),
      );
    } finally {
      setSaving(false);
    }
  };

  const currentGoal = (effectiveProfile?.prior_knowledge ?? "").trim();
  const currentPref = (effectiveProfile?.preferences ?? "").trim();
  const currentStrategy = effectiveProfile?.teaching_strategy;

  return (
    <section
      data-testid="learner-profile-card"
      className="dt-panel shrink-0"
    >
      <div className="dt-panel-head justify-between gap-2">
        <div className="flex min-w-0 items-center gap-2">
          <UserRound className="h-3.5 w-3.5 shrink-0 text-[var(--primary)]" />
          <h2 className="truncate">
            {t("masteryProfile.cardTitle", {
              defaultValue: localizedDefault(
                zh,
                "学习画像与辅导偏好",
                "Learner Profile & Preferences",
              ),
            })}
          </h2>
        </div>
        <div className="flex shrink-0 items-center gap-1.5">
          {saving ? (
            <Loader2
              className="h-3.5 w-3.5 animate-spin text-[var(--primary)]"
              aria-label={t("Saving…")}
            />
          ) : null}
          <span
            data-testid="learner-profile-band-badge"
            className="inline-flex items-center rounded-full border border-[var(--border)] bg-[var(--accent)] px-2 py-0.5 text-[11px] font-medium text-[var(--accent-foreground)]"
          >
            {bandLabel}
          </span>
        </div>
      </div>

      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto px-4 pb-3 pt-1">
        {atlasSubjectId || onOpenPlacement ? (
          <div
            data-testid="learner-profile-placement-box"
            className="rounded-xl border border-[var(--border)] bg-[var(--background)] px-3 py-2.5"
          >
            {placementCompleted ? (
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-1.5 text-[11.5px]">
                  <span className="inline-flex items-center gap-1 font-medium text-[var(--foreground)]">
                    <Check className="h-3.5 w-3.5 text-[var(--primary)]" />
                    {t("masteryProfile.placementDone", {
                      defaultValue: localizedDefault(
                        zh,
                        "已完成摸底",
                        "Placement completed",
                      ),
                    })}
                  </span>
                  <span className="rounded-md bg-[var(--muted)] px-1.5 py-0.5 tabular-nums text-[11px] text-[var(--muted-foreground)]">
                    {t("masteryProfile.exemptedCount", {
                      count: placementExemptedCount,
                      defaultValue: localizedDefault(
                        zh,
                        `免修 ${placementExemptedCount} 项`,
                        `${placementExemptedCount} exempted`,
                      ),
                    })}
                  </span>
                  {weakPrereqCount > 0 ? (
                    <span className="rounded-md bg-[var(--warning-surface)] px-1.5 py-0.5 tabular-nums text-[11px] font-medium text-[var(--warning-foreground)]">
                      {t("masteryProfile.weakPrereqCount", {
                        count: weakPrereqCount,
                        defaultValue: localizedDefault(
                          zh,
                          `前置待补 ${weakPrereqCount} 项`,
                          `${weakPrereqCount} weak prereqs`,
                        ),
                      })}
                    </span>
                  ) : null}
                </div>
                {onOpenPlacement ? (
                  <button
                    type="button"
                    onClick={onOpenPlacement}
                    className="text-[11px] font-medium text-[var(--primary)] hover:underline"
                  >
                    {t("masteryProfile.reassess", {
                      defaultValue: localizedDefault(zh, "重测", "Reassess"),
                    })}
                  </button>
                ) : null}
              </div>
            ) : (
              <div className="flex items-center justify-between gap-2">
                <span className="text-[11.5px] leading-4 text-[var(--muted-foreground)]">
                  {t("masteryProfile.placementPrompt", {
                    defaultValue: localizedDefault(
                      zh,
                      "3 分钟跨学段摸底，定位免修项与薄弱前置",
                      "Take the 3-min placement to calibrate exemptions & prerequisites",
                    ),
                  })}
                </span>
                {onOpenPlacement ? (
                  <button
                    type="button"
                    data-testid="learner-profile-placement-cta"
                    onClick={onOpenPlacement}
                    className="inline-flex shrink-0 items-center gap-1 rounded-lg bg-[var(--primary)] px-2.5 py-1 text-[11px] font-medium text-[var(--primary-foreground)] transition hover:opacity-90"
                  >
                    <Compass className="h-3 w-3" />
                    {t("masteryProfile.startPlacement", {
                      defaultValue: localizedDefault(zh, "去摸底", "Start"),
                    })}
                  </button>
                ) : null}
              </div>
            )}
          </div>
        ) : null}

        <div className="space-y-1.5">
          <div className="text-[11px] font-medium text-[var(--muted-foreground)]">
            {t("masteryProfile.goalLabel", {
              defaultValue: localizedDefault(
                zh,
                "当前基础 / 目标",
                "Foundation & goal",
              ),
            })}
          </div>
          <div className="flex flex-wrap gap-1.5">
            {GOAL_OPTIONS.map((option) => {
              const optionValue = zh ? option.valueZh : option.valueEn;
              const selected =
                currentGoal === option.valueZh || currentGoal === option.valueEn;
              return (
                <button
                  key={option.id}
                  type="button"
                  data-testid={`profile-goal-${option.id}`}
                  aria-pressed={selected}
                  disabled={saving}
                  onClick={() => void applyPatch({ prior_knowledge: optionValue })}
                  className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11.5px] font-medium transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ring)] disabled:opacity-60 ${
                    selected
                      ? "border-[var(--primary)] bg-[var(--primary)] text-[var(--primary-foreground)]"
                      : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground)] hover:border-primary/40"
                  }`}
                >
                  {t(option.key, { defaultValue: optionValue })}
                </button>
              );
            })}
          </div>
        </div>

        <div className="space-y-1.5">
          <div className="text-[11px] font-medium text-[var(--muted-foreground)]">
            {t("masteryProfile.styleLabel", {
              defaultValue: localizedDefault(
                zh,
                "讲解偏好",
                "Explanation style",
              ),
            })}
          </div>
          <div className="flex flex-wrap gap-1.5">
            {STYLE_OPTIONS.map((option) => {
              const optionValue = zh ? option.valueZh : option.valueEn;
              const selected =
                currentPref === option.valueZh || currentPref === option.valueEn;
              return (
                <button
                  key={option.id}
                  type="button"
                  data-testid={`profile-style-${option.id}`}
                  aria-pressed={selected}
                  disabled={saving}
                  onClick={() => void applyPatch({ preferences: optionValue })}
                  className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11.5px] font-medium transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ring)] disabled:opacity-60 ${
                    selected
                      ? "border-[var(--primary)] bg-[var(--primary)] text-[var(--primary-foreground)]"
                      : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground)] hover:border-primary/40"
                  }`}
                >
                  {t(option.key, { defaultValue: optionValue })}
                </button>
              );
            })}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-[11px] text-[var(--muted-foreground)]">
            {t("masteryProfile.sequenceLabel", {
              defaultValue: localizedDefault(zh, "教学顺序：", "Pace:"),
            })}
          </span>
          {(
            [
              [
                "teach_first",
                t("masteryProfile.teachFirst", {
                  defaultValue: localizedDefault(
                    zh,
                    "先讲解再练习",
                    "Explain first",
                  ),
                }),
              ],
              [
                "probe_first",
                t("masteryProfile.probeFirst", {
                  defaultValue: localizedDefault(
                    zh,
                    "先探查再讲解",
                    "Check first",
                  ),
                }),
              ],
            ] as const
          ).map(([strategy, label]) => {
            const active = currentStrategy === strategy;
            return (
              <button
                key={strategy}
                type="button"
                data-testid={`profile-strategy-${strategy}`}
                aria-pressed={active}
                disabled={saving}
                onClick={() => void applyPatch({ teaching_strategy: strategy })}
                className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[11px] transition-colors ${
                  active
                    ? "border-primary/40 bg-primary/10 font-medium text-[var(--primary)]"
                    : "border-[var(--border)] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                }`}
              >
                <Sparkles className="h-2.5 w-2.5" aria-hidden="true" />
                {label}
              </button>
            );
          })}
        </div>

        {extraRows.length > 0 ? (
          <details
            data-testid="learner-profile-extra-details"
            className="group rounded-xl border border-[var(--border)] bg-background/60"
          >
            <summary className="flex cursor-pointer list-none items-center justify-between gap-2 px-3 py-2 text-[11.5px] font-medium text-[var(--muted-foreground)] hover:text-[var(--foreground)]">
              <span className="truncate">
                {t("masteryProfile.morePreferencesSummary", {
                  count: extraRows.length,
                  defaultValue: localizedDefault(
                    zh,
                    `更多背景与偏好（${extraRows.length} 项）`,
                    `More background & notes (${extraRows.length})`,
                  ),
                })}
              </span>
              <span className="shrink-0 text-[11px] text-[var(--primary)] group-open:hidden">
                {t("Expand", { defaultValue: localizedDefault(zh, "展开", "Show") })}
              </span>
              <span className="hidden shrink-0 text-[11px] text-[var(--primary)] group-open:inline">
                {t("Collapse", { defaultValue: localizedDefault(zh, "收起", "Hide") })}
              </span>
            </summary>
            <dl className="divide-y divide-[var(--border)] border-t border-[var(--border)]">
              {extraRows.map(([label, value]) => (
                <div key={label} className="px-3 py-1.5">
                  <dt className="text-[10.5px] text-[var(--muted-foreground)]">
                    {label}
                  </dt>
                  <dd className="mt-0.5 text-[11.5px] leading-4 text-[var(--foreground)]">
                    {value}
                  </dd>
                </div>
              ))}
            </dl>
          </details>
        ) : null}

        {saveError ? (
          <p role="alert" className="text-[11px] text-[var(--danger-text)]">
            {saveError}
          </p>
        ) : null}
      </div>

      <p className="border-t border-[var(--border)] px-4 py-2 text-[11.5px] leading-5 text-[var(--muted-foreground)]">
        {t("cognitive.workspaceMenuStatus", {
          band: bandLabel,
          defaultValue: localizedDefault(
            zh,
            `默认按「${bandLabel}」节奏推进，修改后立即同步到本课导师上下文。`,
            `Tuned for ${bandLabel}; updates apply to your tutor immediately.`,
          ),
        })}
      </p>
    </section>
  );
}
