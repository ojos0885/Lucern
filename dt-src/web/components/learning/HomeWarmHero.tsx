"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useRef, useState } from "react";
import { ArrowRight, Compass, FileText, MessageSquareText, Presentation, Zap } from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  SUBJECT_COVER_TOKEN_MAP,
  SubjectCoverSvg,
} from "@/components/courses/SubjectCoverSvg";
import { STEM_ATLAS_SUBJECTS } from "@/features/pedagogy/data/stem-atlas-catalog";
import type { GuidancePolicyMode } from "@/features/pedagogy/transport/guidance-policy-api";
import { scopedUrl } from "@/lib/workspace-scope";

const ExamCheatsheetModal = dynamic(
  () =>
    import("@/components/learning/ExamCheatsheetModal").then(
      (mod) => mod.ExamCheatsheetModal,
    ),
  { ssr: false },
);

export interface HomeWarmHeroProps {
  mode?: GuidancePolicyMode;
  onModeChange?: (mode: GuidancePolicyMode) => void;
  className?: string;
}

export function HomeWarmHero({
  mode: controlledMode,
  onModeChange,
  className = "",
}: HomeWarmHeroProps) {
  const { t, i18n } = useTranslation();
  const isZh = String(i18n?.language ?? "zh").toLowerCase().startsWith("zh");
  const [localMode, setLocalMode] =
    useState<GuidancePolicyMode>("direct_walkthrough");
  const [cheatsheetOpen, setCheatsheetOpen] = useState(false);
  const segRef = useRef<HTMLDivElement>(null);

  const activeMode: GuidancePolicyMode =
    controlledMode === "guided_flexible" || controlledMode === "direct_walkthrough"
      ? controlledMode
      : localMode;

  const selectMode = (next: GuidancePolicyMode) => {
    setLocalMode(next);
    onModeChange?.(next);
  };

  const modes: Array<{
    id: GuidancePolicyMode;
    label: string;
    hint: string;
    Icon: typeof Presentation;
  }> = [
    {
      id: "guided_flexible",
      label: t("b2b.hero.modeLesson", { defaultValue: "定制白板课" }),
      hint: t("b2b.hero.lessonHint", {
        defaultValue: "按学科脉络分步讲解，随时可点开完整示范",
      }),
      Icon: Presentation,
    },
    {
      id: "direct_walkthrough",
      label: t("b2b.hero.modeQuickQa", { defaultValue: "即时答疑" }),
      hint: t("b2b.hero.quickQaHint", {
        defaultValue: "直给清晰三段式推导，考前速查更省时间",
      }),
      Icon: MessageSquareText,
    },
  ];

  const activeHint =
    modes.find((item) => item.id === activeMode)?.hint ?? modes[1].hint;

  return (
    <section
      data-testid="home-warm-hero"
      aria-label={t("b2b.hero.subjectsTitle", { defaultValue: "十科精编课程" })}
      className={`mx-auto w-full max-w-[960px] px-6 pb-3 pt-4 ${className}`}
    >
      <div className="rounded-2xl border border-[var(--border)] bg-[var(--card)] p-4 sm:p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-col gap-1.5">
            <div
              ref={segRef}
              role="radiogroup"
              aria-label={t("b2b.hero.modeQuickQa", { defaultValue: "即时答疑" })}
              className="lk-seg inline-flex w-fit items-center gap-1 rounded-xl border border-[var(--border)] bg-[var(--secondary)] p-1"
            >
              {modes.map(({ id, label, Icon }) => {
                const selected = activeMode === id;
                return (
                  <button
                    key={id}
                    type="button"
                    role="radio"
                    data-testid={`home-hero-mode-${id}`}
                    data-liquid-control="tab"
                    aria-checked={selected}
                    tabIndex={selected ? 0 : -1}
                    onClick={() => selectMode(id)}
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
                          ? "guided_flexible"
                          : event.key === "End"
                            ? "direct_walkthrough"
                            : activeMode === "guided_flexible"
                              ? "direct_walkthrough"
                              : "guided_flexible";
                      selectMode(next);
                      segRef.current
                        ?.querySelector<HTMLButtonElement>(
                          `[data-testid="home-hero-mode-${next}"]`,
                        )
                        ?.focus();
                    }}
                    className={`inline-flex min-h-9 items-center gap-1.5 rounded-lg px-3 py-1.5 text-[13px] font-medium transition-colors ${
                      selected
                        ? "bg-[var(--card)] text-[var(--foreground)] shadow-xs ring-1 ring-[var(--border)]"
                        : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                    }`}
                  >
                    <Icon size={14} aria-hidden="true" />
                    <span>{label}</span>
                  </button>
                );
              })}
            </div>
            <p className="text-[12.5px] leading-[1.45] text-[var(--muted-foreground)]">
              {activeHint}
            </p>
          </div>

          <button
            type="button"
            data-testid="home-hero-cheatsheet-btn"
            data-liquid-control="button"
            onClick={() => setCheatsheetOpen(true)}
            className="inline-flex min-h-9 items-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--background)] px-3.5 py-1.5 text-[13px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
          >
            <FileText size={14} aria-hidden="true" />
            <span>
              {t("b2b.hero.openCheatsheet", { defaultValue: "考前 1 页速查表" })}
            </span>
          </button>
        </div>

        <div
          data-testid="home-hero-track-split"
          className="mt-3.5 grid grid-cols-1 gap-2.5 sm:grid-cols-2"
        >
          <Link
            href={scopedUrl("/learning/mastery")}
            data-testid="home-hero-track-systematic"
            className="group flex items-start justify-between gap-3 rounded-xl border border-[var(--border)] bg-[var(--background)] px-3.5 py-2.5 transition-colors hover:border-[var(--primary)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
          >
            <div className="min-w-0">
              <div className="flex items-center gap-1.5 text-[13px] font-semibold text-[var(--foreground)] group-hover:text-[var(--primary)]">
                <Compass size={14} aria-hidden="true" />
                <span>
                  {t("v130Home.trackSystematicTitle", {
                    defaultValue: "系统学 · 10 科先修图谱",
                  })}
                </span>
              </div>
              <p className="mt-0.5 text-[12px] leading-[1.45] text-[var(--muted-foreground)]">
                {t("v130Home.trackSystematicDesc", {
                  defaultValue: "按教材章节与跨科先修桥扎实建构，适合日常跟课与彻底吃透",
                })}
              </p>
            </div>
            <ArrowRight
              size={14}
              aria-hidden="true"
              className="mt-0.5 shrink-0 text-[var(--muted-foreground)] transition-transform group-hover:translate-x-0.5 group-hover:text-[var(--primary)]"
            />
          </Link>

          <Link
            href={scopedUrl("/learning/mastery?view=courses")}
            data-testid="home-hero-track-cram"
            className="group flex items-start justify-between gap-3 rounded-xl border border-[var(--border)] bg-[var(--background)] px-3.5 py-2.5 transition-colors hover:border-[var(--primary)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
          >
            <div className="min-w-0">
              <div className="flex items-center gap-1.5 text-[13px] font-semibold text-[var(--foreground)] group-hover:text-[var(--primary)]">
                <Zap size={14} aria-hidden="true" />
                <span>
                  {t("v130Home.trackCramTitle", {
                    defaultValue: "考前速通 · 真题破题与冲刺课",
                  })}
                </span>
              </div>
              <p className="mt-0.5 text-[12px] leading-[1.45] text-[var(--muted-foreground)]">
                {t("v130Home.trackCramDesc", {
                  defaultValue: "导入历年真题与讲义，直出高频考点权重与考场起手破题手册",
                })}
              </p>
            </div>
            <ArrowRight
              size={14}
              aria-hidden="true"
              className="mt-0.5 shrink-0 text-[var(--muted-foreground)] transition-transform group-hover:translate-x-0.5 group-hover:text-[var(--primary)]"
            />
          </Link>
        </div>

        <div className="mt-4">
          <div className="mb-2.5 flex items-center justify-between">
            <h2 className="font-serif text-[15px] font-semibold text-[var(--foreground)]">
              {t("b2b.hero.subjectsTitle", { defaultValue: "十科精编课程" })}
            </h2>
          </div>

          <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-5">
            {STEM_ATLAS_SUBJECTS.map((subject) => {
              const title = isZh ? subject.nameZh : subject.nameEn;
              const palette = SUBJECT_COVER_TOKEN_MAP[subject.subjectId];
              return (
                <Link
                  key={subject.subjectId}
                  href={scopedUrl(
                    `/learning/mastery?subject=${encodeURIComponent(subject.subjectId)}`,
                  )}
                  data-testid={`home-hero-subject-${subject.subjectId}`}
                  className="group flex flex-col overflow-hidden rounded-xl border border-[var(--border)] bg-[var(--background)] transition-colors hover:border-[var(--primary)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
                >
                  <div
                    className="h-14 w-full overflow-hidden border-b border-[var(--border)]"
                    style={{ backgroundColor: palette.wash }}
                  >
                    <SubjectCoverSvg
                      subjectId={subject.subjectId}
                      title={title}
                      className="h-full w-full object-cover"
                    />
                  </div>
                  <div className="flex min-w-0 flex-1 flex-col justify-between px-2.5 py-2">
                    <span className="truncate text-[12.5px] font-medium text-[var(--foreground)] group-hover:text-[var(--primary)]">
                      {title}
                    </span>
                    <span className="mt-0.5 text-[12px] tabular-nums text-[var(--muted-foreground)]">
                      {t("b2b.hero.subjectMeta", {
                        modules: subject.moduleCount,
                        kcs: subject.kcCount,
                        defaultValue: "{{modules}} 章 · {{kcs}} 考点",
                      })}
                    </span>
                  </div>
                </Link>
              );
            })}
          </div>
        </div>
      </div>

      {cheatsheetOpen ? (
        <ExamCheatsheetModal
          open={cheatsheetOpen}
          onClose={() => setCheatsheetOpen(false)}
        />
      ) : null}
    </section>
  );
}
