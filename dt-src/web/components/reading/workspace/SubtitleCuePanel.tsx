"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { History, Pencil, Play, RotateCw, Square, X } from "lucide-react";
import { useVideoLearningText } from "@/hooks/useVideoLearningText";
import { formatMediaTime } from "@/lib/reading-media-time";
import {
  getSubtitleCueDetail,
  patchSubtitleCueText,
  ReadingWorkspaceApiError,
  SubtitleCorrectionConflictError,
  type SubtitleConflictDetail,
  type SubtitleCueDetail,
} from "@/lib/reading-workspace-api";

type SourceKind =
  | SubtitleCueDetail["source"]
  | SubtitleCueDetail["transcript_source"];

function sourceKey(source: SourceKind): string {
  switch (source) {
    case "local_whisper":
      return "cue_source_local_whisper";
    case "youtube_captions":
      return "cue_source_youtube_captions";
    case "imported_captions":
      return "cue_source_imported_captions";
    case "user_edit":
      return "cue_source_user_edit";
    case "material":
    default:
      return "cue_source_material";
  }
}

function endSourceKey(endSource: SubtitleCueDetail["end_source"]): string {
  switch (endSource) {
    case "caption":
      return "cue_end_caption";
    case "next_cue":
      return "cue_end_next_cue";
    case "duration":
      return "cue_end_duration";
    case "unknown":
    default:
      return "cue_end_unknown";
  }
}

function formatLocalEditedAt(iso: string | null | undefined): string {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  try {
    return new Intl.DateTimeFormat(undefined, {
      dateStyle: "short",
      timeStyle: "medium",
    }).format(date);
  } catch {
    return date.toLocaleString();
  }
}

interface ConflictState {
  code: SubtitleConflictDetail["code"];
  currentRevision: number | null;
  latest: SubtitleCueDetail | null;
}

export function SubtitleCuePanel({
  materialId,
  locator,
  mode,
  canEdit,
  replayActive,
  onModeChange,
  onReplay,
  onStopReplay,
  onSaved,
  onSyncRevision,
  onClose,
}: {
  materialId: string;
  locator: number;
  mode: "edit" | "history";
  canEdit: boolean;
  replayActive: boolean;
  onModeChange: (mode: "edit" | "history") => void;
  onReplay: (detail: SubtitleCueDetail) => void;
  onStopReplay: () => void;
  onSaved: (saved: SubtitleCueDetail) => void;
  onSyncRevision: () => Promise<unknown>;
  onClose: () => void;
}) {
  const videoText = useVideoLearningText();
  const videoTextRef = useRef(videoText);
  videoTextRef.current = videoText;
  const [detail, setDetail] = useState<SubtitleCueDetail | null>(null);
  const [historicalSnapshot, setHistoricalSnapshot] =
    useState<SubtitleCueDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [readonlyError, setReadonlyError] = useState(false);
  const [savedRevision, setSavedRevision] = useState<number | null>(null);
  const [conflict, setConflict] = useState<ConflictState | null>(null);
  const [draft, setDraft] = useState("");
  const draftTargetRef = useRef("");
  const abortRef = useRef<AbortController | null>(null);

  const loadCue = useCallback(
    async (opts?: { preserveDraft?: boolean }) => {
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;
      setLoading(true);
      setError("");
      try {
        const fetched = await getSubtitleCueDetail(materialId, locator, {
          signal: controller.signal,
        });
        if (controller.signal.aborted) return null;
        setDetail(fetched);
        setHistoricalSnapshot(null);
        const key = `${materialId}:${locator}`;
        if (!opts?.preserveDraft || draftTargetRef.current !== key) {
          draftTargetRef.current = key;
          setDraft(fetched.text);
        }
        return fetched;
      } catch (caught) {
        if (controller.signal.aborted) return null;
        setError(
          caught instanceof Error
            ? caught.message
            : videoTextRef.current("request_failed"),
        );
        return null;
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    },
    [locator, materialId],
  );

  useEffect(() => {
    setSavedRevision(null);
    setConflict(null);
    setReadonlyError(false);
    setHistoricalSnapshot(null);
    void loadCue({ preserveDraft: false });
    return () => {
      abortRef.current?.abort();
    };
  }, [loadCue]);

  async function saveCue(overrideBaseRevision?: number) {
    if (!detail || saving || !canEdit) return;
    setSaving(true);
    setError("");
    setSavedRevision(null);
    try {
      const saved = await patchSubtitleCueText(
        materialId,
        locator,
        overrideBaseRevision ?? detail.revision,
        draft,
      );
      setDetail(saved);
      setDraft(saved.text);
      draftTargetRef.current = `${materialId}:${locator}`;
      setConflict(null);
      setHistoricalSnapshot(null);
      setSavedRevision(saved.revision);
      onSaved(saved);
    } catch (caught) {
      if (caught instanceof SubtitleCorrectionConflictError) {
        let latest: SubtitleCueDetail | null = null;
        if (caught.code === "subtitle_revision_changed") {
          try {
            latest = await getSubtitleCueDetail(materialId, locator);
            setDetail(latest);
            void onSyncRevision();
          } catch {
            // Fall back to showing only draft vs unknown saved revision.
          }
        }
        setConflict({
          code: caught.code,
          currentRevision: latest?.revision ?? caught.currentRevision,
          latest,
        });
      } else if (
        caught instanceof ReadingWorkspaceApiError &&
        caught.status === 403
      ) {
        setReadonlyError(true);
      } else {
        setError(
          caught instanceof Error ? caught.message : videoText("request_failed"),
        );
      }
    } finally {
      setSaving(false);
    }
  }

  async function refreshAfterLock() {
    setConflict(null);
    const refreshed = await loadCue({ preserveDraft: true });
    if (refreshed) {
      void onSyncRevision();
    }
  }

  async function inspectRevisionSnapshot(targetRevision: number) {
    setError("");
    try {
      const snap = await getSubtitleCueDetail(materialId, locator, {
        revision: targetRevision,
      });
      setHistoricalSnapshot(snap);
    } catch (caught) {
      setError(
        caught instanceof Error ? caught.message : videoText("request_failed"),
      );
    }
  }

  const effectiveCanEdit = canEdit && !readonlyError;
  const activeMode = effectiveCanEdit || mode === "history" ? mode : "history";
  const localEditedTime = formatLocalEditedAt(detail?.edited_at);

  return (
    <section
      data-testid="subtitle-cue-panel"
      aria-label={videoText("cue_label", { locator })}
      className="mt-3 rounded-xl border border-[var(--border)] bg-[var(--card)] p-3.5 text-xs shadow-[var(--dt-shadow-xs,0_0_0_1px_rgba(0,0,0,.06))]"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] pb-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-semibold text-[var(--foreground)]">
            {videoText("cue_label", { locator })}
          </span>
          {detail && (
            <>
              <span className="rounded-md bg-[var(--muted)] px-1.5 py-0.5 text-[10.5px] tabular-nums text-[var(--muted-foreground)]">
                {formatMediaTime(detail.start_seconds)}
                {detail.end_seconds !== null
                  ? ` – ${formatMediaTime(detail.end_seconds)}`
                  : ""}
                {" · "}
                {videoText(endSourceKey(detail.end_source))}
              </span>
              <span className="rounded-md bg-[var(--muted)] px-1.5 py-0.5 text-[10.5px] font-medium text-[var(--foreground)]">
                {videoText("cue_revision_badge", { revision: detail.revision })}
              </span>
            </>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-1">
          {detail && (
            <button
              type="button"
              data-testid="cue-panel-replay"
              onClick={() => (replayActive ? onStopReplay() : onReplay(detail))}
              className="inline-flex h-7 items-center gap-1 rounded-md border border-[var(--border)] px-2 text-[11px] font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
            >
              {replayActive ? (
                <Square size={11} aria-hidden="true" />
              ) : (
                <Play size={11} aria-hidden="true" />
              )}
              <span>
                {replayActive
                  ? videoText("cue_stop_replay")
                  : videoText("cue_replay")}
              </span>
            </button>
          )}
          <button
            type="button"
            disabled={!effectiveCanEdit}
            onClick={() => onModeChange("edit")}
            className={`inline-flex h-7 items-center gap-1 rounded-md px-2 text-[11px] font-medium disabled:cursor-not-allowed disabled:opacity-40 ${
              activeMode === "edit"
                ? "bg-[var(--muted)] text-[var(--foreground)]"
                : "text-[var(--muted-foreground)] hover:bg-muted/60"
            }`}
          >
            <Pencil size={11} aria-hidden="true" />
            <span>{videoText("cue_proofread")}</span>
          </button>
          <button
            type="button"
            onClick={() => onModeChange("history")}
            className={`inline-flex h-7 items-center gap-1 rounded-md px-2 text-[11px] font-medium ${
              activeMode === "history"
                ? "bg-[var(--muted)] text-[var(--foreground)]"
                : "text-[var(--muted-foreground)] hover:bg-muted/60"
            }`}
          >
            <History size={11} aria-hidden="true" />
            <span>{videoText("cue_history")}</span>
          </button>
          <button
            type="button"
            aria-label={videoText("cue_close")}
            onClick={onClose}
            className="inline-flex h-7 w-7 items-center justify-center rounded-md text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
          >
            <X size={13} aria-hidden="true" />
          </button>
        </div>
      </div>

      {detail && (
        <div className="mt-2.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-[var(--muted-foreground)]">
          <span>
            {videoText("cue_transcript_origin", {
              source: videoText(sourceKey(detail.transcript_source)),
            })}
          </span>
          <span>
            {videoText("cue_current_source", {
              source: videoText(sourceKey(detail.source)),
            })}
          </span>
          {localEditedTime && (
            <span>{videoText("cue_edited_at", { time: localEditedTime })}</span>
          )}
        </div>
      )}

      {!effectiveCanEdit && (
        <p
          role="status"
          className="mt-2 rounded-lg border border-[var(--border)] bg-muted/50 px-3 py-2 text-[11px] text-[var(--muted-foreground)]"
        >
          {videoText("cue_edit_readonly")}
        </p>
      )}

      {loading && !detail ? (
        <p role="status" className="mt-3 text-[11.5px] text-[var(--muted-foreground)]">
          {videoText("cue_loading")}
        </p>
      ) : null}

      {error && (
        <p role="alert" className="mt-2.5 text-[11.5px] text-[var(--destructive)]">
          {error}
        </p>
      )}

      {detail && activeMode === "edit" && effectiveCanEdit && (
        <div className="mt-3 space-y-2.5">
          <label className="block text-[11px] font-medium text-[var(--foreground)]">
            {videoText("cue_edit_text")}
            <textarea
              data-testid="cue-edit-textarea"
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              rows={3}
              className="mt-1.5 w-full resize-y rounded-lg border border-[var(--border)] bg-[var(--background)] p-2.5 text-[12px] leading-relaxed text-[var(--foreground)] outline-none focus:border-[var(--primary)]"
            />
          </label>

          {conflict && conflict.code === "subtitle_revision_changed" && (
            <div
              role="alert"
              data-testid="cue-conflict-box"
              className="space-y-2.5 rounded-lg border border-amber-500/40 bg-amber-500/5 p-3"
            >
              <p className="font-medium text-[var(--foreground)]">
                {conflict.currentRevision !== null
                  ? videoText("cue_conflict_changed", {
                      revision: conflict.currentRevision,
                    })
                  : videoText("cue_conflict_changed_unknown")}
              </p>
              <div className="grid gap-2 sm:grid-cols-2">
                <div className="rounded-md border border-[var(--border)] bg-[var(--background)] p-2">
                  <p className="text-[10.5px] font-semibold text-[var(--muted-foreground)]">
                    {videoText("cue_conflict_your_draft")}
                  </p>
                  <p className="mt-1 text-[11.5px] leading-relaxed text-[var(--foreground)]">
                    {draft}
                  </p>
                </div>
                {conflict.latest && (
                  <div className="rounded-md border border-[var(--border)] bg-[var(--background)] p-2">
                    <p className="text-[10.5px] font-semibold text-[var(--muted-foreground)]">
                      {videoText("cue_conflict_saved_version", {
                        revision: conflict.latest.revision,
                        source: videoText(sourceKey(conflict.latest.source)),
                      })}
                    </p>
                    <p className="mt-1 text-[11.5px] leading-relaxed text-[var(--foreground)]">
                      {conflict.latest.text}
                    </p>
                  </div>
                )}
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {conflict.latest && (
                  <button
                    type="button"
                    data-testid="cue-conflict-keep-draft"
                    disabled={saving}
                    onClick={() => void saveCue(conflict.latest!.revision)}
                    className="inline-flex h-7 items-center rounded-md bg-[var(--primary)] px-2.5 text-[11px] font-medium text-[var(--primary-foreground)] disabled:opacity-40"
                  >
                    {videoText("cue_conflict_keep_draft")}
                  </button>
                )}
                {conflict.latest && (
                  <button
                    type="button"
                    data-testid="cue-conflict-use-saved"
                    disabled={saving}
                    onClick={() => {
                      const latest = conflict.latest!;
                      setDetail(latest);
                      setDraft(latest.text);
                      draftTargetRef.current = `${materialId}:${locator}`;
                      setConflict(null);
                      onSaved(latest);
                    }}
                    className="inline-flex h-7 items-center rounded-md border border-[var(--border)] bg-[var(--background)] px-2.5 text-[11px] font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
                  >
                    {videoText("cue_conflict_use_saved")}
                  </button>
                )}
                {!conflict.latest && (
                  <button
                    type="button"
                    onClick={() => void refreshAfterLock()}
                    className="inline-flex h-7 items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--background)] px-2.5 text-[11px] font-medium hover:bg-[var(--muted)]"
                  >
                    <RotateCw size={11} aria-hidden="true" />
                    <span>{videoText("cue_refresh")}</span>
                  </button>
                )}
              </div>
            </div>
          )}

          {conflict &&
            (conflict.code === "transcription_in_progress" ||
              conflict.code === "material_busy") && (
              <div
                role="alert"
                data-testid="cue-conflict-busy"
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-500/40 bg-amber-500/5 p-3"
              >
                <p className="min-w-0 flex-1 leading-relaxed text-[var(--foreground)]">
                  {videoText(
                    conflict.code === "transcription_in_progress"
                      ? "cue_conflict_transcribing"
                      : "cue_conflict_busy",
                  )}
                </p>
                <button
                  type="button"
                  onClick={() => void refreshAfterLock()}
                  className="inline-flex h-7 shrink-0 items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--background)] px-2.5 text-[11px] font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
                >
                  <RotateCw size={11} aria-hidden="true" />
                  <span>{videoText("cue_refresh")}</span>
                </button>
              </div>
            )}

          {savedRevision !== null && (
            <p role="status" className="text-[11px] text-[var(--primary)]">
              {videoText("cue_saved", { revision: savedRevision })}
            </p>
          )}

          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-[10.5px] text-[var(--muted-foreground)]">
              {videoText("cue_edit_cost_note")}
            </span>
            <button
              type="button"
              data-testid="cue-save-btn"
              disabled={saving}
              onClick={() => void saveCue()}
              className="inline-flex h-8 items-center rounded-lg bg-[var(--primary)] px-3 text-[11.5px] font-medium text-[var(--primary-foreground)] disabled:opacity-40"
            >
              {saving ? videoText("cue_saving") : videoText("cue_save")}
            </button>
          </div>
        </div>
      )}

      {detail && activeMode === "history" && (
        <div className="mt-3 space-y-2.5" data-testid="cue-history-view">
          <div className="rounded-lg border border-[var(--border)] bg-[var(--background)] p-2.5">
            <p className="text-[10.5px] font-semibold text-[var(--muted-foreground)]">
              {videoText("cue_history_current")} ·{" "}
              {videoText("cue_revision_badge", { revision: detail.revision })} ·{" "}
              {videoText(sourceKey(detail.source))}
            </p>
            <p className="mt-1 text-[12px] leading-relaxed text-[var(--foreground)]">
              {detail.text}
            </p>
          </div>

          {detail.previous_text !== null &&
          detail.previous_text !== undefined ? (
            <div className="rounded-lg border border-[var(--border)] bg-muted/35 p-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-[10.5px] font-semibold text-[var(--muted-foreground)]">
                  {videoText("cue_history_previous", {
                    revision: detail.previous_revision ?? Math.max(1, detail.revision - 1),
                    source: videoText(
                      sourceKey(
                        detail.previous_source ?? detail.transcript_source,
                      ),
                    ),
                  })}
                </p>
                {typeof detail.previous_revision === "number" && (
                  <button
                    type="button"
                    data-testid="cue-inspect-previous-rev"
                    onClick={() =>
                      void inspectRevisionSnapshot(detail.previous_revision!)
                    }
                    className="text-[10.5px] font-medium text-[var(--primary)] underline underline-offset-2"
                  >
                    {videoText("cue_view_revision", {
                      revision: detail.previous_revision,
                    })}
                  </button>
                )}
              </div>
              <p className="mt-1 text-[12px] leading-relaxed text-[var(--foreground)]">
                {detail.previous_text}
              </p>
            </div>
          ) : (
            <p className="text-[11px] text-[var(--muted-foreground)]">
              {videoText("cue_history_empty")}
            </p>
          )}

          {historicalSnapshot && (
            <div
              data-testid="cue-historical-snapshot"
              className="rounded-lg border border-dashed border-[var(--border)] bg-[var(--background)] p-2.5"
            >
              <p className="text-[10.5px] font-semibold text-[var(--muted-foreground)]">
                {videoText("cue_snapshot_label", {
                  revision: historicalSnapshot.revision,
                })}{" "}
                · {videoText(sourceKey(historicalSnapshot.source))}
              </p>
              <p className="mt-1 text-[12px] leading-relaxed text-[var(--foreground)]">
                {historicalSnapshot.text}
              </p>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
