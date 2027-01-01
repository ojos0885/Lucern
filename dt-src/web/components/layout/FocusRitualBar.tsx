"use client";

import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { Check, Flame, Lightbulb, Play, Sparkles, Square, Stamp } from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  captureDistractionNote,
  completeShutdownCeremony,
  computeElapsedMinutes,
  computeRemainingSeconds,
  finishFocusRitual,
  getFocusRitualSnapshot,
  getServerFocusRitualSnapshot,
  startFocusRitual,
  subscribeFocusRitual,
  toggleDistractionResolved,
} from "@/lib/focus-ritual";
import { setZenMode } from "@/lib/studio-chrome";
import { isImeComposing } from "@/lib/ime";
import { playFeedbackTone, playSubtleFoley } from "@/lib/feedback-sound";
import { triggerCelebrationBurst } from "@/lib/celebration-particles";

const FOCUS_COPY = {
  zh: {
    ariaLabel: "澄灯沉浸心流仪式",
    heading: "澄灯心流三段式仪式",
    stats: (sessions: number, mins: number) => `已完成 ${sessions} 轮 · 累计 ${mins} 分钟`,
    phaseFocusing: "心流中",
    phaseShutdown: "收官落印",
    phaseIdle: "待启幕",
    defaultGoal: "攻克本节核心推导与 3 道变式",
    goalLabel: "本轮唯一研习目标",
    soundLabel: "开局伴随书房声景",
    startBtn: "启幕专注 · 自动入禅",
    distractionLabel: "灵光 / 走神暂存箱（不离屏）",
    distractionPlaceholder: "先记一句杂念，稍后处理…",
    parkBtn: "暂存",
    finishBtn: "结束本轮 · 进入收官落印",
    shutdownTitle: "本轮沉浸心流圆满收官！",
    shutdownSummary: (goal: string, mins: number, count: number) =>
      `目标「${goal}」· 专注 ${mins} 分钟 · 暂存 ${count} 条灵光`,
    sealBtn: "落澄灯朱印 · 返回书桌",
    presets: {
      rainy_study: "听雨夜读",
      warm_hearth: "围炉温书",
      bamboo_breeze: "竹院晨诵",
      deep_flow: "深度心流",
      silent: "纯静无声",
    } as Record<string, string>,
  },
  en: {
    ariaLabel: "Lucern Focus Ritual",
    heading: "Lucern Flow Ritual",
    stats: (sessions: number, mins: number) => `${sessions} sessions · ${mins} min focused`,
    phaseFocusing: "In Flow",
    phaseShutdown: "Shutdown",
    phaseIdle: "Ready",
    defaultGoal: "Master core proof & 3 drills",
    goalLabel: "Single Focus Target",
    soundLabel: "Companion Soundscape",
    startBtn: "Begin Flow Ritual",
    distractionLabel: "Distraction Park (stay in flow)",
    distractionPlaceholder: "Park a stray thought...",
    parkBtn: "Park",
    finishBtn: "Finish & Seal Session",
    shutdownTitle: "Focus Session Sealed!",
    shutdownSummary: (goal: string, mins: number, count: number) =>
      `Goal "${goal}" · ${mins} min · ${count} parked notes`,
    sealBtn: "Stamp Lucern Seal",
    presets: {
      rainy_study: "Rainy Study",
      warm_hearth: "Fireside",
      bamboo_breeze: "Bamboo",
      deep_flow: "Alpha Flow",
      silent: "Silent",
    } as Record<string, string>,
  },
} as const;

const DURATION_CHOICES = [15, 25, 45] as const;

function formatClock(totalSec: number): string {
  const m = Math.floor(totalSec / 60);
  const s = totalSec % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

export function QuickFocusRitualPopover({ onClose }: { onClose: () => void }) {
  const { i18n } = useTranslation();
  const isZh = String(i18n?.language || "zh").toLowerCase().startsWith("zh");
  const copy = FOCUS_COPY[isZh ? "zh" : "en"];
  const ritual = useSyncExternalStore(
    subscribeFocusRitual,
    getFocusRitualSnapshot,
    getServerFocusRitualSnapshot,
  );
  const [goalDraft, setGoalDraft] = useState(ritual.goalTitle || copy.defaultGoal);
  const [durationMin, setDurationMin] = useState<number>(ritual.durationMin || 25);
  const [distractionDraft, setDistractionDraft] = useState("");
  const [nowMs, setNowMs] = useState(() => Date.now());
  const chimedCompletionSessionRef = useRef<number | null>(null);

  useEffect(() => {
    if (ritual.phase !== "focusing") return;
    const timer = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [ritual.phase]);

  const remainingSec = computeRemainingSeconds(ritual, nowMs);

  // Gently chime once when the countdown reaches 00:00
  useEffect(() => {
    if (
      ritual.phase === "focusing" &&
      ritual.startedAt &&
      remainingSec === 0 &&
      chimedCompletionSessionRef.current !== ritual.startedAt
    ) {
      chimedCompletionSessionRef.current = ritual.startedAt;
      playSubtleFoley("ritual_chime");
    }
  }, [remainingSec, ritual.phase, ritual.startedAt]);

  const handleStart = () => {
    startFocusRitual({ goalTitle: goalDraft, durationMin, soundPresetId: "silent" });
    setZenMode(true);
    playSubtleFoley("ritual_chime");
  };

  const handleCaptureDistraction = () => {
    if (!distractionDraft.trim()) return;
    captureDistractionNote(distractionDraft);
    setDistractionDraft("");
    playSubtleFoley("task_check");
  };

  const handleFinish = () => {
    finishFocusRitual(Date.now());
    setZenMode(false);
    playFeedbackTone("gate_clear");
    triggerCelebrationBurst("daily_seal");
  };

  const handleCompleteSeal = () => {
    completeShutdownCeremony();
    playFeedbackTone("bounty");
    onClose();
  };

  return (
    <div
      role="dialog"
      data-no-drag="true"
      data-testid="quick-focus-ritual-popover"
      aria-label={copy.ariaLabel}
      className="dt-popover left-auto right-0 top-[calc(100%+8px)] bottom-auto z-menu w-80 max-w-[calc(100vw-24px)] origin-top-right rounded-2xl border border-border bg-popover p-3.5 text-popover-foreground shadow-xl"
    >
      <div className="flex items-center justify-between gap-2 border-b border-border/70 pb-2.5">
        <div className="flex items-center gap-2">
          <span className="inline-flex h-7 w-7 items-center justify-center rounded-lg bg-primary/12 text-primary">
            <Flame size={14} />
          </span>
          <div>
            <p className="text-xs font-semibold text-foreground">{copy.heading}</p>
            <p className="text-[10.5px] text-muted-foreground">
              {copy.stats(ritual.completedSessions, ritual.totalFocusMinutes)}
            </p>
          </div>
        </div>
        <span className="rounded-full bg-primary/10 px-2 py-0.5 text-[10px] font-medium text-primary">
          {ritual.phase === "focusing"
            ? copy.phaseFocusing
            : ritual.phase === "shutdown"
              ? copy.phaseShutdown
              : copy.phaseIdle}
        </span>
      </div>

      {ritual.phase === "idle" && (
        <div className="mt-3 space-y-3">
          <div>
            <label className="block text-[11px] font-medium text-muted-foreground">
              {copy.goalLabel}
            </label>
            <input
              aria-label={copy.goalLabel}
              type="text"
              data-testid="focus-ritual-goal-input"
              value={goalDraft}
              onChange={(e) => setGoalDraft(e.target.value)}
              className="mt-1 h-8 w-full rounded-lg border border-border bg-background px-2.5 text-xs text-foreground outline-none focus:border-primary"
            />
          </div>

          <div className="flex items-center gap-1.5">
            {DURATION_CHOICES.map((min) => (
              <button
                key={min}
                type="button"
                data-liquid-control="button"
                onClick={() => setDurationMin(min)}
                className={`flex-1 rounded-lg border py-1 text-xs font-medium tabular-nums transition-colors ${
                  durationMin === min
                    ? "border-primary/50 bg-primary/12 text-primary"
                    : "border-border bg-background text-muted-foreground hover:text-foreground"
                }`}
              >
                {`${min}m`}
              </button>
            ))}
          </div>

          <button
            type="button"
            data-testid="focus-ritual-start-btn"
            data-liquid-control="primary"
            onClick={handleStart}
            className="inline-flex h-9 w-full items-center justify-center gap-1.5 rounded-xl bg-primary text-xs font-semibold text-primary-foreground transition hover:opacity-90"
          >
            <Play size={13} />
            <span>{copy.startBtn}</span>
          </button>
        </div>
      )}

      {ritual.phase === "focusing" && (
        <div className="mt-3 space-y-3">
          <div className="rounded-xl border border-primary/25 bg-primary/8 px-3 py-2.5 text-center">
            <p className="truncate text-[11px] font-medium text-primary">{ritual.goalTitle}</p>
            <p
              data-testid="focus-ritual-countdown"
              className="mt-1 text-2xl font-bold tracking-tight tabular-nums text-foreground"
            >
              {formatClock(remainingSec)}
            </p>
          </div>

          <div className="space-y-1.5">
            <label className="flex items-center gap-1 text-[11px] font-medium text-muted-foreground">
              <Lightbulb size={12} className="text-warning" />
              <span>{copy.distractionLabel}</span>
            </label>
            <div className="flex gap-1.5">
              <input
                aria-label={copy.distractionLabel}
                type="text"
                data-testid="focus-distraction-input"
                value={distractionDraft}
                onChange={(e) => setDistractionDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (isImeComposing(e)) return;
                  if (e.key === "Enter") handleCaptureDistraction();
                }}
                placeholder={copy.distractionPlaceholder}
                className="h-8 min-w-0 flex-1 rounded-lg border border-border bg-background px-2.5 text-xs text-foreground outline-none focus:border-primary"
              />
              <button
                type="button"
                data-testid="focus-distraction-add"
                data-liquid-control="button"
                onClick={handleCaptureDistraction}
                className="inline-flex h-8 shrink-0 items-center rounded-lg border border-border bg-secondary px-2.5 text-xs font-medium text-foreground hover:bg-muted"
              >
                {copy.parkBtn}
              </button>
            </div>
            {ritual.distractions.length > 0 && (
              <ul className="max-h-24 space-y-1 overflow-y-auto pt-1">
                {ritual.distractions.slice(0, 4).map((d) => (
                  <li key={d.id} className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
                    <button
                      type="button"
                      onClick={() => {
                        toggleDistractionResolved(d.id);
                        playSubtleFoley("task_check");
                      }}
                      className={`inline-flex h-4 w-4 shrink-0 items-center justify-center rounded border ${
                        d.resolved
                          ? "border-success bg-success/15 text-success"
                          : "border-border"
                      }`}
                    >
                      {d.resolved && <Check size={10} />}
                    </button>
                    <span className={d.resolved ? "line-through opacity-60" : "truncate text-foreground"}>
                      {d.text}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <button
            type="button"
            data-testid="focus-ritual-finish-btn"
            data-liquid-control="button"
            onClick={handleFinish}
            className="inline-flex h-8 w-full items-center justify-center gap-1.5 rounded-xl border border-warning/40 bg-warning/12 text-xs font-semibold text-warning-foreground transition hover:bg-warning/20"
          >
            <Square size={12} />
            <span>{copy.finishBtn}</span>
          </button>
        </div>
      )}

      {ritual.phase === "shutdown" && (
        <div className="mt-3 space-y-3">
          <div
            data-testid="focus-ritual-shutdown-card"
            className="rounded-xl border border-success/35 bg-success/10 p-3 text-center"
          >
            <Sparkles size={18} className="mx-auto text-success" />
            <p className="mt-1 text-xs font-semibold text-foreground">{copy.shutdownTitle}</p>
            <p className="mt-0.5 text-[11px] text-muted-foreground">
              {copy.shutdownSummary(
                ritual.goalTitle,
                computeElapsedMinutes(ritual),
                ritual.distractions.length,
              )}
            </p>
          </div>
          <button
            type="button"
            data-testid="focus-ritual-seal-confirm"
            data-liquid-control="primary"
            onClick={handleCompleteSeal}
            className="inline-flex h-9 w-full items-center justify-center gap-1.5 rounded-xl bg-primary text-xs font-semibold text-primary-foreground transition hover:opacity-90"
          >
            <Stamp size={13} />
            <span>{copy.sealBtn}</span>
          </button>
        </div>
      )}
    </div>
  );
}
