"use client";

import dynamic from "next/dynamic";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Cpu,
  Inbox,
  Loader2,
  Play,
  Plus,
  RotateCcw,
  Square,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  cancelExamParseJob,
  createExamPaperSet,
  getExamParseJob,
  listExamPaperSets,
  resumeExamParseJob,
  startExamSetParse,
  type ExamPaperSetSummary,
  type ExamParseJobSummary,
  type KaoyanTrack,
} from "@/features/exam-heatmap/transport/exam-heatmap-api";
import { learningLibrary, type LearningOrigin } from "@/lib/learning-library";
import { Dialog } from "@/shared/ui/Dialog";

const LazyMappingInboxModal = dynamic(
  () => import("./MappingInboxModal").then((m) => m.MappingInboxModal),
  { ssr: false },
);

export interface ExamSetMaterialOption extends LearningOrigin {
  material_id: string;
  title: string;
  filename: string;
  render_mode?: string;
  status?: string;
}

export interface ExamSetManagerDrawerProps {
  open: boolean;
  workspaceId?: string;
  defaultScopeId?: string;
  defaultTrack?: KaoyanTrack;
  availableMaterials?: ExamSetMaterialOption[];
  onClose: () => void;
  onSetsChanged?: (sets: ExamPaperSetSummary[]) => void;
  onSelectSet?: (set: ExamPaperSetSummary) => void;
}

const POLL_INTERVAL_MS = 1800;

export function ExamSetManagerDrawer({
  open,
  workspaceId,
  defaultScopeId = "u_calc",
  defaultTrack = "M1",
  availableMaterials,
  onClose,
  onSetsChanged,
  onSelectSet,
}: ExamSetManagerDrawerProps) {
  const { t } = useTranslation();
  const [loadedScope, setLoadedScope] = useState("");
  const [sets, setSets] = useState<ExamPaperSetSummary[]>([]);
  const [fetchedMaterials, setFetchedMaterials] = useState<
    ExamSetMaterialOption[]
  >([]);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState("");
  const [jobsBySetId, setJobsBySetId] = useState<
    Record<string, ExamParseJobSummary>
  >({});
  const [inboxSet, setInboxSet] = useState<ExamPaperSetSummary | null>(null);

  // Create form state
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [newName, setNewName] = useState("");
  const [newScopeId, setNewScopeId] = useState(defaultScopeId);
  const [newTrack, setNewTrack] = useState<KaoyanTrack>(defaultTrack);
  const [selectedIds, setSelectedIds] = useState<Record<string, boolean>>({});
  const [yearByMaterial, setYearByMaterial] = useState<Record<string, string>>(
    {},
  );

  const pollTimersRef = useRef<Record<string, number>>({});
  const scopeKey = `${workspaceId ?? ""}`;
  const materials = availableMaterials ?? fetchedMaterials;

  const clearAllTimers = useCallback(() => {
    for (const id of Object.values(pollTimersRef.current)) {
      window.clearTimeout(id);
    }
    pollTimersRef.current = {};
  }, []);

  useEffect(() => () => clearAllTimers(), [clearAllTimers]);

  const pollJob = useCallback(
    (setId: string, jobId: string) => {
      if (pollTimersRef.current[setId]) {
        window.clearTimeout(pollTimersRef.current[setId]);
      }
      const runPoll = async () => {
        try {
          const job = await getExamParseJob(jobId, workspaceId);
          setJobsBySetId((prev) => ({ ...prev, [setId]: job }));
          if (job.status === "queued" || job.status === "running") {
            pollTimersRef.current[setId] = window.setTimeout(
              () => void runPoll(),
              POLL_INTERVAL_MS,
            );
          } else {
            const refreshed = await listExamPaperSets(undefined, workspaceId);
            const list = refreshed.sets ?? [];
            setSets(list);
            onSetsChanged?.(list);
          }
        } catch {
          // Stop polling silently on transient unmount/abort
        }
      };
      pollTimersRef.current[setId] = window.setTimeout(
        () => void runPoll(),
        POLL_INTERVAL_MS,
      );
    },
    [onSetsChanged, workspaceId],
  );

  const refreshSets = useCallback(async () => {
    try {
      const res = await listExamPaperSets(undefined, workspaceId);
      const list = res.sets ?? [];
      setSets(list);
      onSetsChanged?.(list);
      setError("");

      const jobPromises = list
        .filter((s) => Boolean(s.latest_job_id))
        .map(async (s) => {
          try {
            const job = await getExamParseJob(s.latest_job_id!, workspaceId);
            return [s.set_id, job] as const;
          } catch {
            return null;
          }
        });
      const resolved = await Promise.all(jobPromises);
      const nextJobs: Record<string, ExamParseJobSummary> = {};
      for (const pair of resolved) {
        if (!pair) continue;
        nextJobs[pair[0]] = pair[1];
        if (pair[1].status === "queued" || pair[1].status === "running") {
          pollJob(pair[0], pair[1].job_id);
        }
      }
      setJobsBySetId(nextJobs);

      if (!availableMaterials) {
        try {
          const lib = await learningLibrary<ExamSetMaterialOption>("materials");
          if (Array.isArray(lib?.items)) {
            setFetchedMaterials(lib.items);
          }
        } catch {
          // Library materials optional when already supplied
        }
      }
      setLoadedScope(scopeKey);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : t("examHeatmap.sets.loadError", {
              defaultValue: "Could not load exam paper sets.",
            }),
      );
      setLoadedScope(scopeKey);
    }
  }, [availableMaterials, onSetsChanged, pollJob, scopeKey, t, workspaceId]);

  useEffect(() => {
    if (!open) {
      clearAllTimers();
      return;
    }
    let alive = true;
    void Promise.resolve().then(() => {
      if (alive) return refreshSets();
    });
    return () => {
      alive = false;
    };
  }, [clearAllTimers, open, refreshSets]);

  const loading = open && loadedScope !== scopeKey;
  const pdfMaterials = materials.filter(
    (m) =>
      (!m.render_mode || m.render_mode === "pdf") &&
      (!m.status || m.status === "ready"),
  );

  const handleCreateSet = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmedName = newName.trim();
    const chosenIds = Object.entries(selectedIds)
      .filter(([, checked]) => checked)
      .map(([id]) => id);
    if (!trimmedName || chosenIds.length === 0 || creating) return;

    setCreating(true);
    setError("");
    try {
      const created = await createExamPaperSet(
        {
          name: trimmedName,
          target_scope_kind: "atlas_subject",
          target_scope_id: newScopeId.trim() || "u_calc",
          kaoyan_track: newTrack,
          members: chosenIds.map((id) => {
            const mat = materials.find((m) => m.material_id === id);
            const yr = Number(yearByMaterial[id]);
            return {
              material_id: id,
              exam_year: Number.isInteger(yr) && yr >= 1980 && yr <= 2100 ? yr : null,
              paper_label: mat?.title || mat?.filename || id,
            };
          }),
        },
        workspaceId,
      );
      setSets((prev) => {
        const next = [created, ...prev];
        onSetsChanged?.(next);
        return next;
      });
      setNewName("");
      setSelectedIds({});
      setShowCreateForm(false);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : t("examHeatmap.sets.createError", {
              defaultValue: "Failed to create exam paper set.",
            }),
      );
    } finally {
      setCreating(false);
    }
  };

  const handleStartParse = async (setId: string) => {
    setError("");
    try {
      const job = await startExamSetParse(
        setId,
        { allow_llm_disambig: true, use_offline_ocr_if_available: true },
        workspaceId,
      );
      setJobsBySetId((prev) => ({ ...prev, [setId]: job }));
      if (job.status === "queued" || job.status === "running") {
        pollJob(setId, job.job_id);
      }
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : t("examHeatmap.sets.parseStartError", {
              defaultValue: "Could not start parsing this exam set.",
            }),
      );
    }
  };

  const handleResumeJob = async (setId: string, jobId: string) => {
    setError("");
    try {
      const job = await resumeExamParseJob(jobId, workspaceId);
      setJobsBySetId((prev) => ({ ...prev, [setId]: job }));
      if (job.status === "queued" || job.status === "running") {
        pollJob(setId, job.job_id);
      }
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : t("examHeatmap.sets.resumeError", {
              defaultValue: "Failed to resume parse job.",
            }),
      );
    }
  };

  const handleCancelJob = async (setId: string, jobId: string) => {
    setError("");
    try {
      const job = await cancelExamParseJob(jobId, workspaceId);
      setJobsBySetId((prev) => ({ ...prev, [setId]: job }));
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : t("examHeatmap.sets.cancelError", {
              defaultValue: "Failed to cancel parse job.",
            }),
      );
    }
  };

  const renderJobStatusBadge = (job: ExamParseJobSummary) => {
    switch (job.status) {
      case "paused_memory":
        return (
          <span
            data-testid={`parse-job-paused-memory-${job.job_id}`}
            className="inline-flex items-center gap-1 rounded-full bg-[var(--warning-surface)] px-2.5 py-0.5 text-[12px] font-medium text-[var(--warning-foreground)]"
          >
            <Cpu size={12} aria-hidden="true" />
            <span>
              {t("examHeatmap.sets.statusPausedMemory", {
                level: job.resource_guard_level || "CRITICAL",
                defaultValue: "Paused (Memory {{level}})",
              })}
            </span>
          </span>
        );
      case "running":
      case "queued":
        return (
          <span className="inline-flex items-center gap-1 rounded-full bg-[var(--info-surface)] px-2.5 py-0.5 text-[12px] font-medium text-[var(--info-foreground)]">
            <Loader2 size={12} className="animate-spin" aria-hidden="true" />
            <span>
              {t("examHeatmap.sets.statusRunning", {
                done: job.processed_pages ?? 0,
                total: job.total_pages ?? 0,
                defaultValue: "Parsing {{done}}/{{total}} pages",
              })}
            </span>
          </span>
        );
      case "completed":
        return (
          <span className="inline-flex items-center gap-1 rounded-full bg-[var(--success-surface)] px-2.5 py-0.5 text-[12px] font-medium text-[var(--success-foreground)]">
            <CheckCircle2 size={12} aria-hidden="true" />
            <span>
              {t("examHeatmap.sets.statusCompleted", {
                count: job.extracted_questions ?? 0,
                defaultValue: "Parsed {{count}} items",
              })}
            </span>
          </span>
        );
      case "cancelled":
        return (
          <span className="inline-flex items-center rounded-full bg-[var(--muted)] px-2.5 py-0.5 text-[12px] font-medium text-[var(--muted-foreground)]">
            {t("examHeatmap.sets.statusCancelled", {
              defaultValue: "Cancelled",
            })}
          </span>
        );
      case "failed":
        return (
          <span className="inline-flex items-center rounded-full bg-[var(--warning-surface)] px-2.5 py-0.5 text-[12px] font-medium text-[var(--destructive)]">
            {t("examHeatmap.sets.statusFailed", {
              defaultValue: "Parse failed",
            })}
          </span>
        );
      case "paused_user":
      default:
        return (
          <span className="inline-flex items-center rounded-full bg-[var(--secondary)] px-2.5 py-0.5 text-[12px] font-medium text-[var(--foreground-secondary)]">
            {t("examHeatmap.sets.statusPausedUser", {
              defaultValue: "Paused",
            })}
          </span>
        );
    }
  };

  return (
    <>
      <Dialog
        open={open}
        onClose={onClose}
        size="lg"
        title={t("examHeatmap.sets.title", {
          defaultValue: "Exam Paper Sets",
        })}
        description={t("examHeatmap.sets.subtitle", {
          defaultValue:
            "Group past exams or syllabi, parse questions safely, and overlay heat onto your knowledge map.",
        })}
        closeLabel={t("examHeatmap.common.close", { defaultValue: "Close" })}
      >
        <div data-testid="exam-set-manager-drawer" className="space-y-4">
          <div className="flex justify-end">
            <button
              type="button"
              data-testid="exam-set-new-toggle-btn"
              onClick={() => setShowCreateForm((v) => !v)}
              className="inline-flex h-8 items-center gap-1 rounded-lg bg-[var(--primary)] px-3 text-[12px] font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90"
            >
              <Plus size={13} aria-hidden="true" />
              <span>
                {t("examHeatmap.sets.newSetBtn", {
                  defaultValue: "New Set",
                })}
              </span>
            </button>
          </div>

          {error ? (
            <div className="flex items-start gap-2 rounded-xl border border-[var(--destructive)] bg-[var(--warning-surface)] px-3.5 py-2.5 text-[12.5px] text-[var(--destructive)]">
              <AlertTriangle
                size={14}
                className="mt-0.5 shrink-0"
                aria-hidden="true"
              />
              <span>{error}</span>
            </div>
          ) : null}

          {showCreateForm ? (
            <form
              data-testid="exam-set-create-form"
              onSubmit={(e) => void handleCreateSet(e)}
              className="space-y-3 rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] p-4"
            >
              <h3 className="text-[13.5px] font-semibold">
                {t("examHeatmap.sets.createHeading", {
                  defaultValue: "Create Exam Paper Set",
                })}
              </h3>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <label className="flex flex-col gap-1 text-[12px] text-[var(--muted-foreground)] sm:col-span-2">
                  <span>
                    {t("examHeatmap.sets.nameLabel", {
                      defaultValue: "Set Name",
                    })}
                  </span>
                  <input
                    type="text"
                    required
                    value={newName}
                    onChange={(e) => setNewName(e.target.value)}
                    placeholder={t("examHeatmap.sets.namePlaceholder", {
                      defaultValue: "e.g. Calculus Midterm Papers 2022-2025",
                    })}
                    className="h-9 rounded-lg border border-[var(--input)] bg-[var(--background)] px-3 text-[13px] text-[var(--foreground)] outline-none focus:border-[var(--ring)]"
                  />
                </label>

                <label className="flex flex-col gap-1 text-[12px] text-[var(--muted-foreground)]">
                  <span>
                    {t("examHeatmap.sets.subjectLabel", {
                      defaultValue: "Target Subject",
                    })}
                  </span>
                  <select
                    value={newScopeId}
                    onChange={(e) => setNewScopeId(e.target.value)}
                    aria-label={t("examHeatmap.sets.subjectLabel", {
                      defaultValue: "Target Subject",
                    })}
                    className="h-9 rounded-lg border border-[var(--input)] bg-[var(--background)] px-2.5 text-[13px] text-[var(--foreground)] outline-none focus:border-[var(--ring)]"
                  >
                    <option value="u_calc">
                      {t("examHeatmap.subjects.u_calc", {
                        defaultValue: "University Calculus (u_calc)",
                      })}
                    </option>
                    <option value="u_linalg">
                      {t("examHeatmap.subjects.u_linalg", {
                        defaultValue: "Linear Algebra (u_linalg)",
                      })}
                    </option>
                    <option value="u_prob">
                      {t("examHeatmap.subjects.u_prob", {
                        defaultValue: "Probability & Stats (u_prob)",
                      })}
                    </option>
                  </select>
                </label>

                <label className="flex flex-col gap-1 text-[12px] text-[var(--muted-foreground)]">
                  <span>
                    {t("examHeatmap.sets.trackLabel", {
                      defaultValue: "Exam Track",
                    })}
                  </span>
                  <select
                    value={newTrack}
                    onChange={(e) => setNewTrack(e.target.value as KaoyanTrack)}
                    aria-label={t("examHeatmap.sets.trackLabel", {
                      defaultValue: "Exam Track",
                    })}
                    className="h-9 rounded-lg border border-[var(--input)] bg-[var(--background)] px-2.5 text-[13px] text-[var(--foreground)] outline-none focus:border-[var(--ring)]"
                  >
                    <option value="M1">
                      {t("examHeatmap.track.M1", {
                        defaultValue: "Math I (M1)",
                      })}
                    </option>
                    <option value="M2">
                      {t("examHeatmap.track.M2", {
                        defaultValue: "Math II (M2)",
                      })}
                    </option>
                    <option value="M3">
                      {t("examHeatmap.track.M3", {
                        defaultValue: "Math III (M3)",
                      })}
                    </option>
                  </select>
                </label>
              </div>

              <div className="space-y-1.5">
                <div className="text-[12px] font-medium text-[var(--muted-foreground)]">
                  {t("examHeatmap.sets.selectPdfsLabel", {
                    defaultValue: "Select PDF Materials & Exam Year",
                  })}
                </div>
                {pdfMaterials.length === 0 ? (
                  <p className="rounded-lg border border-dashed border-[var(--border)] px-3 py-3 text-[12.5px] text-[var(--muted-foreground)]">
                    {t("examHeatmap.sets.noPdfMaterials", {
                      defaultValue:
                        "Upload ready PDF materials in the library first to bind them into a set.",
                    })}
                  </p>
                ) : (
                  <ul className="max-h-48 space-y-1.5 overflow-y-auto pr-1">
                    {pdfMaterials.map((mat) => {
                      const checked = Boolean(selectedIds[mat.material_id]);
                      return (
                        <li
                          key={mat.material_id}
                          className="flex items-center justify-between gap-2 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 py-1.5 text-[12.5px]"
                        >
                          <label className="flex min-w-0 flex-1 cursor-pointer items-center gap-2">
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={(e) =>
                                setSelectedIds((prev) => ({
                                  ...prev,
                                  [mat.material_id]: e.target.checked,
                                }))
                              }
                            />
                            <span className="truncate font-medium">
                              {mat.title || mat.filename}
                            </span>
                          </label>
                          <input
                            type="number"
                            min={1980}
                            max={2100}
                            placeholder={t("study.yearUnknown")}
                            value={yearByMaterial[mat.material_id] ?? ""}
                            onChange={(e) =>
                              setYearByMaterial((prev) => ({
                                ...prev,
                                [mat.material_id]: e.target.value,
                              }))
                            }
                            aria-label={t("examHeatmap.sets.yearInputAria", {
                              name: mat.title || mat.filename,
                              defaultValue: "Exam year for {{name}}",
                            })}
                            className="min-h-11 w-32 rounded border border-[var(--input)] bg-[var(--card)] px-2 text-right text-[12px] tabular-nums"
                          />
                        </li>
                      );
                    })}
                  </ul>
                )}
              </div>

              <div className="flex justify-end gap-2 pt-1">
                <button
                  type="button"
                  onClick={() => setShowCreateForm(false)}
                  className="h-8 rounded-lg border border-[var(--border)] px-3 text-[12.5px] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                >
                  {t("examHeatmap.common.cancel", { defaultValue: "Cancel" })}
                </button>
                <p className="mr-auto self-center text-xs text-muted-foreground">{t("study.undatedHint")}</p>
                <button
                  type="submit"
                  data-testid="exam-set-submit-btn"
                  disabled={
                    creating ||
                    !newName.trim() ||
                    !Object.values(selectedIds).some(Boolean)
                  }
                  className="inline-flex h-8 items-center gap-1 rounded-lg bg-[var(--primary)] px-3 text-[12.5px] font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:opacity-45"
                >
                  {creating ? (
                    <Loader2
                      size={13}
                      className="animate-spin"
                      aria-hidden="true"
                    />
                  ) : null}
                  <span>
                    {t("examHeatmap.sets.createSubmitBtn", {
                      defaultValue: "Create Set",
                    })}
                  </span>
                </button>
              </div>
            </form>
          ) : null}

          {loading ? (
            <div className="flex items-center justify-center gap-2 py-12 text-[13px] text-[var(--muted-foreground)]">
              <Loader2 size={16} className="animate-spin" aria-hidden="true" />
              <span>
                {t("examHeatmap.sets.loading", {
                  defaultValue: "Loading exam paper sets...",
                })}
              </span>
            </div>
          ) : sets.length === 0 ? (
            <div className="rounded-xl border border-dashed border-[var(--border)] bg-[var(--card)] py-10 text-center text-[13px] text-[var(--muted-foreground)]">
              {t("examHeatmap.sets.empty", {
                defaultValue:
                  "No exam paper sets yet. Create one to parse local past papers.",
              })}
            </div>
          ) : (
            <ul className="space-y-3">
              {sets.map((s) => {
                const job = jobsBySetId[s.set_id];
                const isRunning =
                  job?.status === "running" || job?.status === "queued";
                const isPausedMemory = job?.status === "paused_memory";
                const ocrNeeded = job?.ocr_needed_pages ?? 0;
                return (
                  <li
                    key={s.set_id}
                    data-testid={`exam-set-card-${s.set_id}`}
                    className="space-y-2.5 rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] p-4"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="min-w-0 flex-1 space-y-1">
                        <h3 className="truncate font-serif text-[14.5px] font-semibold">
                          {s.name}
                        </h3>
                        <div className="flex flex-wrap items-center gap-2 text-[12px] tabular-nums text-[var(--muted-foreground)]">
                          <span>
                            {t("examHeatmap.sets.cardMeta", {
                              count: s.member_count ?? 0,
                              parsed: s.parsed_evidence_count ?? 0,
                              scope: s.target_scope_id,
                              defaultValue:
                                "{{scope}} · {{count}} papers · {{parsed}} mapped items",
                            })}
                          </span>
                          {s.kaoyan_track ? (
                            <span className="rounded-md bg-[var(--secondary)] px-1.5 py-0.5 font-medium text-[var(--foreground-secondary)]">
                              {s.kaoyan_track}
                            </span>
                          ) : null}
                        </div>
                      </div>
                      {job ? renderJobStatusBadge(job) : null}
                    </div>

                    {job && job.confidence_breakdown ? (
                      <div className="flex flex-wrap items-center gap-2 text-[12px] tabular-nums text-[var(--muted-foreground)]">
                        <span>
                          {t("examHeatmap.sets.confidenceBreakdown", {
                            high: job.confidence_breakdown.high ?? 0,
                            medium: job.confidence_breakdown.medium ?? 0,
                            low: job.confidence_breakdown.low ?? 0,
                            defaultValue:
                              "High {{high}} · Medium {{medium}} · Low {{low}}",
                          })}
                        </span>
                        {ocrNeeded > 0 ? (
                          <span className="text-[var(--warning-foreground)]">
                            {t("examHeatmap.sets.ocrPagesCount", {
                              count: ocrNeeded,
                              defaultValue: "{{count}} needs OCR",
                            })}
                          </span>
                        ) : null}
                      </div>
                    ) : null}

                    <div className="flex flex-wrap items-center gap-2 pt-1">
                      {!isRunning && !isPausedMemory ? (
                        <button
                          type="button"
                          data-testid={`exam-set-parse-btn-${s.set_id}`}
                          onClick={() => void handleStartParse(s.set_id)}
                          className="inline-flex h-8 items-center gap-1 rounded-lg bg-[var(--primary)] px-2.5 text-[12px] font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90"
                        >
                          <Play size={12} aria-hidden="true" />
                          <span>
                            {t("examHeatmap.sets.parseBtn", {
                              defaultValue: "Parse Papers",
                            })}
                          </span>
                        </button>
                      ) : null}

                      {isPausedMemory && job ? (
                        <button
                          type="button"
                          data-testid={`exam-set-resume-btn-${s.set_id}`}
                          onClick={() =>
                            void handleResumeJob(s.set_id, job.job_id)
                          }
                          className="inline-flex h-8 items-center gap-1 rounded-lg bg-[var(--primary)] px-2.5 text-[12px] font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90"
                        >
                          <RotateCcw size={12} aria-hidden="true" />
                          <span>
                            {t("examHeatmap.sets.resumeBtn", {
                              defaultValue: "Resume Parse",
                            })}
                          </span>
                        </button>
                      ) : null}

                      {(isRunning || isPausedMemory) && job ? (
                        <button
                          type="button"
                          data-testid={`exam-set-cancel-btn-${s.set_id}`}
                          onClick={() =>
                            void handleCancelJob(s.set_id, job.job_id)
                          }
                          className="inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 text-[12px] text-[var(--muted-foreground)] hover:border-[var(--destructive)] hover:text-[var(--destructive)]"
                        >
                          <Square size={11} aria-hidden="true" />
                          <span>
                            {t("examHeatmap.sets.cancelBtn", {
                              defaultValue: "Cancel",
                            })}
                          </span>
                        </button>
                      ) : null}

                      <button
                        type="button"
                        data-testid={`exam-set-inbox-btn-${s.set_id}`}
                        onClick={() => setInboxSet(s)}
                        className="inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 text-[12px] font-medium text-[var(--foreground)] hover:border-[var(--primary)] hover:text-[var(--primary)]"
                      >
                        <Inbox size={12} aria-hidden="true" />
                        <span>
                          {t("examHeatmap.sets.inboxBtn", {
                            count: s.unmapped_inbox_count ?? 0,
                            defaultValue: "Inbox ({{count}})",
                          })}
                        </span>
                      </button>

                      {onSelectSet ? (
                        <button
                          type="button"
                          data-testid={`exam-set-apply-btn-${s.set_id}`}
                          onClick={() => {
                            onSelectSet(s);
                            onClose();
                          }}
                          className="ml-auto inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--primary)] bg-[var(--accent)] px-2.5 text-[12px] font-medium text-[var(--accent-foreground)]"
                        >
                          <span>
                            {t("examHeatmap.sets.applyBtn", {
                              defaultValue: "Use in Heatmap",
                            })}
                          </span>
                        </button>
                      ) : null}
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      </Dialog>

      {inboxSet ? (
        <LazyMappingInboxModal
          open={Boolean(inboxSet)}
          setId={inboxSet.set_id}
          setName={inboxSet.name}
          workspaceId={workspaceId}
          onClose={() => setInboxSet(null)}
          onResolved={() => void refreshSets()}
        />
      ) : null}
    </>
  );
}
