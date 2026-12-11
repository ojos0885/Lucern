"use client";

import { InlineMathText } from "@/shared/ui/InlineMathText";
import { MasteryBadges } from "@/shared/ui/MasteryBadges";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  Award,
  Check,
  ChevronRight,
  Circle,
  CircleDot,
  Loader2,
  LockKeyhole,
  ShieldCheck,
  Sparkles,
  Undo2,
} from "lucide-react";

import {
  fetchObjectiveReport,
  type MapKnowledgePoint,
  type MasteryTopic,
  type ObjectiveReport,
} from "@/lib/learning-api";

import { ChapterBossCheckpointModal } from "./ChapterBossCheckpointModal";
import { knowledgeTypeLabel, topicDisplayName, type Translate } from "./format";
import { ObjectiveDetail } from "./ObjectiveDetail";
import { PrerequisiteGraph } from "./PrerequisiteGraph";

function statusLabel(point: MapKnowledgePoint, t: Translate) {
  if (point.mastery_source === "learner") return t("Marked as known");
  if (point.status === "mastered") return t("Mastered");
  if (point.status === "learning") return t("In progress");
  return t("Not started");
}

function StatusMark({ point }: { point: MapKnowledgePoint }) {
  // Fill -> ring -> outline. Progression stays legible without inventing a
  // success colour the product does not have, and without relying on hue
  // alone to carry the state.
  const base =
    "flex h-6 w-6 shrink-0 items-center justify-center rounded-full border";
  if (point.status === "mastered") {
    return (
      <span
        className={`${base} border-[var(--primary)] bg-[var(--primary)] text-[var(--primary-foreground)]`}
      >
        {point.mastery_source === "learner" ? (
          <Sparkles className="h-3 w-3" />
        ) : (
          <Check className="h-3.5 w-3.5" />
        )}
      </span>
    );
  }
  if (point.status === "learning") {
    return (
      <span
        className={`${base} border-[var(--primary)] bg-[var(--card)] text-[var(--primary)]`}
      >
        <CircleDot className="h-3.5 w-3.5" />
      </span>
    );
  }
  return (
    <span
      className={`${base} border-[var(--border)] bg-[var(--card)] text-[var(--muted-foreground)]`}
    >
      <Circle className="h-3 w-3" />
    </span>
  );
}

/**
 * The topic's modules and knowledge points, as an outline.
 *
 * This replaced an illustrated route map. The map filled the page's main
 * column but the only thing you could do with it was click a point — the same
 * affordance a list row gives in a fraction of the space, while showing far
 * more of the topic at once.
 */
export function ModuleOutline({
  topic,
  revision,
  selectedId,
  zh,
  onSelect,
  onOverride,
}: {
  topic: MasteryTopic;
  revision: number;
  selectedId: string | null;
  zh: boolean;
  onSelect: (id: string | null) => void;
  onOverride: (
    objectiveId: string,
    mastered: boolean,
    note: string,
  ) => Promise<void>;
}) {
  const { t } = useTranslation();
  const nextId = topic.next.knowledge_point_id;
  const topicName = topicDisplayName(topic, t);
  const [activeCheckpoint, setActiveCheckpoint] = useState<{
    moduleId: string;
    mode: "boss" | "pretest";
  } | null>(null);
  const [localBossPassed, setLocalBossPassed] = useState<Set<string>>(() => new Set());
  const [localCheckpointStats, setLocalCheckpointStats] = useState<
    Record<string, { pretest: number | null; gain: number | null }>
  >({});

  const activeCheckpointModule = activeCheckpoint
    ? topic.map.modules.find((mod) => mod.id === activeCheckpoint.moduleId) ?? null
    : null;

  return (
    // One block per module rather than one list divided into modules. A
    // module is the unit the learner reasons about — it has its own objective,
    // its own progress, and it is what `mastery_revise` operates on. Blocks are
    // set apart by space and a heading, not by frames: ten framed modules read
    // as ten boxes before they read as an outline.
    <section
      id="mastery-outline-start"
      aria-label={t("Topic outline")}
    >
      {topic.map.modules.map((module, moduleIndex) => {
        const isBossPassed =
          Boolean(module.boss_checkpoint_passed) || localBossPassed.has(module.id);
        const stats = localCheckpointStats[module.id];
        const effPretest = stats ? stats.pretest : module.pretest_score_pct ?? null;
        const effGain = stats ? stats.gain : module.gain_delta_pct ?? null;
        const effPost = effPretest !== null && effGain !== null ? effPretest + effGain : null;
        const isBossOpen = activeCheckpoint?.moduleId === module.id;

  return (
        <div key={module.id} className="dt-outline-module">
          <div>
            <header>
              <div className="dt-outline-module-head">
                <span>{t("Module {{n}}", { n: moduleIndex + 1 })}</span>
                {module.name.trim() !== topicName.trim() ? (
                  <h2>
                    <InlineMathText text={module.name} inlineDisplayMath />
                  </h2>
                ) : (
                  <span className="flex-1" />
                )}
                {effPretest !== null && effPost !== null && effGain !== null ? (
                  <span
                    data-testid="chapter-gain-delta-badge"
                    className="inline-flex shrink-0 items-center gap-1 rounded-full border border-emerald-500/40 bg-emerald-500/10 px-2 py-0.5 text-[10.5px] font-semibold tabular-nums text-emerald-700 dark:text-emerald-300"
                  >
                    <span>
                      {t("closedLoop.chapterGainBadge", {
                        pre: Math.round(effPretest),
                        post: Math.round(effPost),
                        delta: `${effGain >= 0 ? "+" : ""}${Math.round(effGain)}`,
                      })}
                    </span>
                  </span>
                ) : effPretest !== null ? (
                  <span
                    data-testid="chapter-pretest-score-badge"
                    className="inline-flex shrink-0 items-center gap-1 rounded-full border border-border bg-muted/50 px-2 py-0.5 text-[10.5px] font-medium tabular-nums text-[var(--muted-foreground)]"
                  >
                    {t("closedLoop.pretestBaselineBadge", { pre: Math.round(effPretest) })}
                  </span>
                ) : (
                  <button
                    type="button"
                    data-testid="chapter-pretest-trigger-btn"
                    aria-expanded={isBossOpen && activeCheckpoint?.mode === "pretest"}
                    onClick={() =>
                      setActiveCheckpoint((prev) =>
                        prev?.moduleId === module.id && prev.mode === "pretest"
                          ? null
                          : { moduleId: module.id, mode: "pretest" },
                      )
                    }
                    className="inline-flex shrink-0 items-center gap-1 rounded-full border border-[var(--border)] bg-background px-2 py-0.5 text-[10.5px] font-medium text-[var(--muted-foreground)] transition hover:border-primary/35 hover:text-[var(--foreground)]"
                  >
                    <span>{t("closedLoop.pretestTriggerBtn")}</span>
                  </button>
                )}
                {isBossPassed && (
                  <span
                    data-testid="chapter-boss-gold-badge"
                    className="inline-flex shrink-0 items-center gap-1 rounded-full border border-amber-500/45 bg-amber-500/15 px-2 py-0.5 text-[10.5px] font-semibold text-amber-800 dark:text-amber-200"
                  >
                    <Award className="h-3 w-3" aria-hidden="true" />
                    <span>{t("closedLoop.bossGoldBadge")}</span>
                  </span>
                )}
                <button
                  type="button"
                  data-testid="chapter-boss-trigger-btn"
                  aria-expanded={isBossOpen && activeCheckpoint?.mode === "boss"}
                  onClick={() =>
                    setActiveCheckpoint((prev) =>
                      prev?.moduleId === module.id && prev.mode === "boss"
                        ? null
                        : { moduleId: module.id, mode: "boss" },
                    )
                  }
                  className="inline-flex shrink-0 items-center gap-1 rounded-full border border-primary/35 bg-primary/[0.08] px-2.5 py-0.5 text-[10.5px] font-medium text-[var(--primary)] transition hover:bg-primary/15"
                >
                  <ShieldCheck className="h-3 w-3" aria-hidden="true" />
                  <span>
                    {isBossPassed
                      ? t("closedLoop.bossRetakeBtn")
                      : t("closedLoop.bossTriggerBtn")}
                  </span>
                </button>
                <span>
                  {module.mastered}/{module.total}
                </span>
              </div>
              {/* The ability this module delivers. A bare noun tells a learner
                  nothing about why these waypoints belong together, and this
                  sentence is also the contract the tutor may revise them
                  against — so it is worth the second line. */}
              {module.objective.trim() && (
                <p className="-mt-1 px-2.5 pb-1.5 text-[12px] leading-5 text-[var(--muted-foreground)]">
                  <InlineMathText text={module.objective} inlineDisplayMath />
                </p>
              )}
            </header>
            <ul>
              {module.knowledge_points.map((point) => {
                const selected = point.id === selectedId;
                const current = point.id === nextId;

  return (
                  <li key={point.id}>
                    <button
                      type="button"
                      onClick={() => onSelect(selected ? null : point.id)}
                      aria-pressed={selected}
                      className="dt-panel-row"
                    >
                      <StatusMark point={point} />
                      <span
                        className={`min-w-0 flex-1 truncate text-[13px] ${
                          point.status === "new"
                            ? "text-[var(--muted-foreground)]"
                            : "text-[var(--foreground)]"
                        }`}
                      >
                        <InlineMathText text={point.name} inlineDisplayMath />
                      </span>
                      {current && (
                        <span className="shrink-0 rounded-full bg-primary/10 px-2 py-0.5 text-[10px] font-semibold text-[var(--primary)]">
                          {t("Next")}
                        </span>
                      )}
                      <MasteryBadges acquisition={point.acquisition_score} retention={point.live_mastery} />
                      {point.decay_warning ||
                      point.retention_state === "decay_warning" ? (
                        <span
                          data-testid="kp-decay-warning-badge"
                          className="shrink-0 rounded-full border border-warning bg-warning-surface px-2 py-0.5 text-xs font-semibold text-warning-foreground"
                        >
                          {t("closedLoop.kpDecayWarningBadge")}
                        </span>
                      ) : point.retention_state === "pending_confirmation" ? (
                        <span
                          data-testid="kp-pending-confirmation-badge"
                          className="shrink-0 rounded-full border border-warning bg-warning-surface px-2 py-0.5 text-xs font-medium tabular-nums text-warning-foreground"
                        >
                          {t("closedLoop.kpPendingConfirmationBadge", {
                            pct: Math.round((point.live_mastery ?? point.mastery) * 100),
                          })}
                        </span>
                      ) : point.retention_state === "decaying" ? (
                        <span
                          data-testid="kp-decaying-badge"
                          className="shrink-0 rounded-full border border-warning bg-warning-surface px-2 py-0.5 text-xs font-medium tabular-nums text-warning-foreground"
                        >
                          {t("closedLoop.kpDecayingBadge", {
                            pct: Math.round((point.live_mastery ?? point.mastery) * 100),
                          })}
                        </span>
                      ) : point.live_mastery != null &&
                        point.acquisition_score == null && point.retention_state === "verified" ? (
                        <span
                          data-testid="kp-live-mastery-pct"
                          className="shrink-0 rounded-full bg-success-surface px-2 py-0.5 text-xs font-medium tabular-nums text-success-foreground"
                        >
                          {Math.round(point.live_mastery * 100)}%
                        </span>
                      ) : null}
                      <span className="hidden shrink-0 text-[11px] text-[var(--muted-foreground)] sm:inline">
                        {statusLabel(point, t)}
                      </span>
                      <ChevronRight
                        className={`h-3.5 w-3.5 shrink-0 text-[var(--muted-foreground)] transition ${
                          selected ? "rotate-90" : ""
                        }`}
                      />
                    </button>
                    {selected && <PrerequisiteGraph key={`prereq-${point.id}`} point={point} map={topic.map} />}
                    {selected && (
                      <ObjectiveDrawer
                        key={`drawer-${point.id}`}
                        pathId={topic.path_id}
                        objectiveId={point.id}
                        revision={revision}
                        zh={zh}
                        onClose={() => onSelect(null)}
                        onOverride={onOverride}
                      />
                    )}
                  </li>
                );
              })}
            </ul>
          </div>
        </div>
        );
      })}
      {activeCheckpoint && activeCheckpointModule ? (
        <ChapterBossCheckpointModal
          key={`${activeCheckpointModule.id}:${activeCheckpoint.mode}`}
          pathId={topic.path_id}
          moduleId={activeCheckpointModule.id}
          moduleName={activeCheckpointModule.name}
          mode={activeCheckpoint.mode}
          onSubmitted={(res) => {
            const { pretest_score_pct: pretest, gain_delta_pct: gain } = res;
            if (pretest === undefined || gain === undefined) return;
            setLocalCheckpointStats((prev) => ({
              ...prev,
              [activeCheckpointModule.id]: { pretest, gain },
            }));
          }}
          onPassed={() =>
            setLocalBossPassed((prev) => {
              const next = new Set(prev);
              next.add(activeCheckpointModule.id);
              return next;
            })
          }
          onClose={() => setActiveCheckpoint(null)}
        />
      ) : null}
    </section>
  );
}

function ObjectiveDrawer({
  pathId,
  objectiveId,
  revision,
  zh,
  onClose,
  onOverride,
}: {
  pathId: string;
  objectiveId: string;
  revision: number;
  zh: boolean;
  onClose: () => void;
  onOverride: (
    objectiveId: string,
    mastered: boolean,
    note: string,
  ) => Promise<void>;
}) {
  const { t } = useTranslation();
  const [report, setReport] = useState<ObjectiveReport | null>(null);
  const [noteOpen, setNoteOpen] = useState(false);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    fetchObjectiveReport(pathId, objectiveId, { signal: controller.signal })
      .then(setReport)
      .catch(() => {
        if (!controller.signal.aborted)
          setError(t("Evidence could not be loaded"));
      });
    return () => controller.abort();
  }, [objectiveId, pathId, revision, t]);

  const applyOverride = async (mastered: boolean) => {
    setBusy(true);
    setError(null);
    try {
      await onOverride(objectiveId, mastered, note);
      setNoteOpen(false);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t("Update failed"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <aside className="dt-outline-drawer">
      {!report ? (
        <div className="flex min-h-32 items-center justify-center text-[var(--muted-foreground)]">
          {error ? error : <Loader2 className="h-5 w-5 animate-spin" />}
        </div>
      ) : (
        <>
          <div className="flex items-start justify-between gap-4">
            <div>
              <div className="flex items-center gap-2 text-[11px] text-[var(--muted-foreground)]">
                <span>{knowledgeTypeLabel(report.type, t)}</span>
                {report.mastery_source === "learner" && (
                  <span className="inline-flex items-center gap-1 rounded-full bg-muted-foreground/10 px-2 py-0.5 text-[var(--muted-foreground)]">
                    <Sparkles className="h-3 w-3" />
                    {t("Confirmed by you")}
                  </span>
                )}
              </div>
            </div>
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg px-2 py-1 text-[11px] text-[var(--muted-foreground)] hover:bg-[var(--accent)]"
            >
              {t("Collapse")}
            </button>
          </div>
          <ObjectiveDetail report={report} zh={zh} />

          {!report.assessed_mastered && (
            <div className="mt-5 pt-1">
              {report.mastery_source === "learner" ? (
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="text-xs leading-5 text-[var(--muted-foreground)]">
                    {t(
                      "Marked as known by you; assessed evidence is unchanged.",
                    )}
                  </div>
                  <button
                    type="button"
                    onClick={() => void applyOverride(false)}
                    disabled={busy}
                    className="inline-flex h-9 items-center gap-2 rounded-xl border border-[var(--border)] px-3 text-xs font-medium hover:bg-[var(--accent)] disabled:opacity-50"
                  >
                    {busy ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <Undo2 className="h-3.5 w-3.5" />
                    )}
                    {t("Return to assessment")}
                  </button>
                </div>
              ) : noteOpen ? (
                <div>
                  <label className="text-xs font-medium text-[var(--foreground)]">
                    {t("Optional: why are you skipping this?")}
                    <textarea
                      autoFocus
                      value={note}
                      onChange={(event) => setNote(event.target.value)}
                      rows={2}
                      maxLength={500}
                      className="mt-2 w-full resize-none rounded-xl border border-[var(--input)] bg-[var(--background)] p-3 text-xs outline-none focus:border-[var(--ring)]"
                    />
                  </label>
                  <div className="mt-2 flex justify-end gap-2">
                    <button
                      type="button"
                      onClick={() => setNoteOpen(false)}
                      className="h-9 rounded-xl px-3 text-xs text-[var(--muted-foreground)] hover:bg-[var(--accent)]"
                    >
                      {t("Cancel")}
                    </button>
                    <button
                      type="button"
                      onClick={() => void applyOverride(true)}
                      disabled={busy}
                      className="inline-flex h-9 items-center gap-2 rounded-xl bg-[var(--primary)] px-3 text-xs font-medium text-[var(--primary-foreground)] disabled:opacity-50"
                    >
                      {busy && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                      {t("Confirm mastery")}
                    </button>
                  </div>
                </div>
              ) : (
                <button
                  type="button"
                  onClick={() => setNoteOpen(true)}
                  className="inline-flex h-9 items-center gap-2 rounded-xl border border-[var(--border)] px-3 text-xs font-medium hover:bg-[var(--accent)]"
                >
                  <LockKeyhole className="h-3.5 w-3.5" />
                  {t("I already know this — advance")}
                </button>
              )}
              {error && <p className="mt-2 text-xs text-red-600">{error}</p>}
            </div>
          )}
        </>
      )}
    </aside>
  );
}
