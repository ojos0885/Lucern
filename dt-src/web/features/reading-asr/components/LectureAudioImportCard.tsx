"use client";

import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type DragEvent,
} from "react";
import {
  BookMarked,
  Check,
  ChevronDown,
  ChevronUp,
  FileAudio,
  Loader2,
  Play,
  Sparkles,
  Upload,
  X,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { timeFromSourceHref } from "@/lib/reading-media-time";
import { notify } from "@/lib/notifications";
import {
  LECTURE_AUDIO_ACCEPT,
  cancelLocalTranscription,
  getLectureTranscript,
  getLocalTranscriptionStatus,
  importLectureAudioWithWorker,
  ingestLectureSegmentToWiki,
  isSupportedLectureAudioFile,
  type AsrLanguage,
  type AsrUploadProgress,
  type LectureTranscriptSegment,
} from "../transport/asr-upload-client";

export interface LectureAudioImportCardProps {
  onImported?: (materialId: string) => void;
  initialMaterialId?: string;
  initialSegments?: LectureTranscriptSegment[];
  defaultExpanded?: boolean;
}

function formatMmSs(totalSeconds: number): string {
  const safe = Math.max(0, Math.floor(Number.isFinite(totalSeconds) ? totalSeconds : 0));
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

function resolveSegmentSeconds(seg: LectureTranscriptSegment): number {
  if (typeof seg.start_sec === "number" && Number.isFinite(seg.start_sec) && seg.start_sec >= 0) {
    return seg.start_sec;
  }
  const parsed = timeFromSourceHref(seg.source_href || "");
  return parsed ?? 0;
}

export function LectureAudioImportCard({
  onImported,
  initialMaterialId = "",
  initialSegments = [],
  defaultExpanded = false,
}: LectureAudioImportCardProps) {
  const { t } = useTranslation();
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const jobRef = useRef<{ materialId: string; jobId: string; receiving?: boolean } | null>(null);
  const releaseJob = () => {
    const job = jobRef.current;
    jobRef.current = null;
    return job;
  };
  const [pollJob, setPollJob] = useState<typeof jobRef.current>(null);
  const [cancelling, setCancelling] = useState(false);
  const cancelFailedRef = useRef("");
  cancelFailedRef.current = t("reading.asr.cancelFailed");
  const onImportedRef = useRef(onImported);
  onImportedRef.current = onImported;

  const [expanded, setExpanded] = useState(
    defaultExpanded || initialSegments.length > 0,
  );
  const [dragging, setDragging] = useState(false);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [audioPreviewUrl, setAudioPreviewUrl] = useState<string>("");
  const [language, setLanguage] = useState<AsrLanguage>("auto");
  const [working, setWorking] = useState(false);
  const [progress, setProgress] = useState<AsrUploadProgress | null>(null);
  const [error, setError] = useState<string>("");
  const [materialId, setMaterialId] = useState<string>(initialMaterialId);
  const [segments, setSegments] = useState<LectureTranscriptSegment[]>(initialSegments);
  const [activeTimestampSec, setActiveTimestampSec] = useState<number | null>(null);
  const [confirmedDrafts, setConfirmedDrafts] = useState<Record<string, boolean>>({});
  const [wikiSavedByLocator, setWikiSavedByLocator] = useState<Record<number, string>>({});
  const [wikiSavingLocator, setWikiSavingLocator] = useState<number | null>(null);

  useEffect(() => {
    if (!selectedFile || typeof URL === "undefined" || typeof URL.createObjectURL !== "function") {
      setAudioPreviewUrl("");
      return;
    }
    const url = URL.createObjectURL(selectedFile);
    setAudioPreviewUrl(url);
    return () => {
      URL.revokeObjectURL(url);
    };
  }, [selectedFile]);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
      const job = releaseJob();
      if (job?.receiving) {
        void cancelLocalTranscription(job.materialId, job.jobId).catch(() => {
          notify(cancelFailedRef.current, { tone: "error" });
        });
      }
    };
  }, []);

  const failureMessage = useCallback((code?: string | null) => {
    switch (code) {
      case "asr_pack_not_installed": return t("reading.asr.installPack");
      case "onnxruntime_not_installed": return t("reading.asr.installRuntime");
      case "asr_job_changed": return t("reading.asr.jobChanged");
      case "video_components_missing":
      case "video_worker_start_failed":
      case "asr_start_failed":
      case "asr_worker_start_failed": return t("reading.asr.startFailed");
      default: return t("reading.asr.transcriptionFailed");
    }
  }, [t]);

  // Only the acknowledged job can finish this import. Schedule after settlement
  // so slow status/transcript reads never overlap or publish a superseded result.
  useEffect(() => {
    if (!pollJob) return;
    const controller = new AbortController();
    const { signal } = controller;
    const current = () => !signal.aborted && jobRef.current === pollJob;
    let failures = 0;
    let timer: number;
    const stop = () => {
      jobRef.current = null;
      setPollJob(null);
      setWorking(false);
    };
    const poll = async () => {
      if (!current()) return;
      try {
        const { job } = await getLocalTranscriptionStatus(pollJob.materialId, signal);
        if (!current()) return;
        if (!job?.id || !job.state) throw new Error("missing_job");
        if (job.id !== pollJob.jobId) {
          stop();
          setProgress(null);
          setError(failureMessage("asr_job_changed"));
          return;
        }
        if (job.state === "completed") {
          const transcript = await getLectureTranscript(pollJob.materialId, signal);
          if (!current()) return;
          stop();
          setError("");
          setSegments(transcript.segments ?? []);
          setProgress((prev) =>
            prev ? { ...prev, phase: "completed", percent: 100, jobStatus: "completed" } : prev,
          );
          onImportedRef.current?.(pollJob.materialId);
          return;
        }
        if (["failed", "cancelled", "interrupted"].includes(job.state)) {
          stop();
          if (job.state === "cancelled") {
            setProgress((prev) => prev && { ...prev, phase: "cancelled" });
            setError("");
          } else {
            setProgress(null);
            setError(failureMessage(job.error));
          }
          return;
        }
        if (failures >= 3) setError("");
        failures = 0;
      } catch {
        if (!current()) return;
        failures += 1;
        if (failures >= 3) setError(t("reading.asr.pollFailed"));
      }
      if (current()) timer = window.setTimeout(poll, 1500 * 2 ** Math.min(3, failures));
    };
    timer = window.setTimeout(poll, 1500);
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [failureMessage, pollJob, t]);

  const handleFilePicked = useCallback(
    (file: File | null) => {
      if (!file || working) return;
      if (!isSupportedLectureAudioFile(file.name)) {
        setError(
          t("reading.asr.unsupportedFormat", {
            defaultValue:
              "Unsupported audio format. Choose .wav, .mp3, .m4a, .opus, .ogg, or .webm.",
          }),
        );
        return;
      }
      setError("");
      setExpanded(true);
      setSelectedFile(file);
    },
    [t, working],
  );

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setDragging(false);
    const file = event.dataTransfer.files?.[0] ?? null;
    handleFilePicked(file);
  };

  const handleStartImport = async () => {
    if (!selectedFile || working) return;
    setError("");
    setWorking(true);
    jobRef.current = null;
    setPollJob(null);
    setSegments([]);
    setWikiSavedByLocator({});
    const controller = new AbortController();
    abortRef.current = controller;

    try {
      const result = await importLectureAudioWithWorker({
        file: selectedFile,
        language,
        signal: controller.signal,
        onJob: (mid, id, state) => {
          if (!controller.signal.aborted) {
            jobRef.current = { materialId: mid, jobId: id, receiving: state === "receiving" };
          }
        },
        onProgress: (next) => {
          if (!controller.signal.aborted) setProgress(next);
        },
      });
      if (controller.signal.aborted) return;
      setMaterialId(result.materialId);
      if (result.status === "completed") {
        jobRef.current = null;
        setSegments(result.segments);
        setWorking(false);
        onImported?.(result.materialId);
      } else {
        if (!result.jobId) throw new Error("asr_start_failed");
        const job = { materialId: result.materialId, jobId: result.jobId };
        jobRef.current = job;
        setPollJob(job);
        setProgress((prev) => ({
          phase: "transcribing",
          decodeMode: result.decodeMode,
          chunkIndex: Math.max(0, result.uploadedChunks - 1),
          totalChunks: result.uploadedChunks || null,
          uploadedChunks: result.uploadedChunks,
          percent: 100,
          peakHeapBytes: prev?.peakHeapBytes ?? 0,
          jobStatus: result.status,
        }));
      }
    } catch (err) {
      if (controller.signal.aborted) return;
      const unfinished = releaseJob();
      if (unfinished?.receiving) {
        try {
          await cancelLocalTranscription(unfinished.materialId, unfinished.jobId);
        } catch {
          if (controller.signal.aborted) return;
          jobRef.current = unfinished;
          setPollJob(unfinished);
          setError(t("reading.asr.cancelFailed"));
          return;
        }
      }
      if (controller.signal.aborted) return;
      setWorking(false);
      if (err instanceof DOMException && err.name === "AbortError") {
        setProgress((prev) =>
          prev ? { ...prev, phase: "cancelled" } : null,
        );
        return;
      }
      setProgress(null);
      const code = err instanceof Error ? err.message : "";
      setError(code.startsWith("asr_") || code.startsWith("video_") || code === "onnxruntime_not_installed"
        ? failureMessage(code)
        : code || t("reading.asr.importFailed"));
    } finally {
      if (abortRef.current === controller) {
        abortRef.current = null;
      }
    }
  };

  const handleCancel = async () => {
    if (cancelling) return;
    abortRef.current?.abort();
    const job = releaseJob();
    setPollJob(null);
    setCancelling(true);
    try {
      if (job) await cancelLocalTranscription(job.materialId, job.jobId);
      setWorking(false);
      setError("");
      setProgress((prev) => prev && { ...prev, phase: "cancelled" });
    } catch {
      setError(t("reading.asr.cancelFailed"));
      jobRef.current = job;
      setPollJob(job);
    } finally {
      setCancelling(false);
    }
  };

  const handleJumpToTime = (sec: number) => {
    setActiveTimestampSec(sec);
    if (audioRef.current) {
      audioRef.current.currentTime = sec;
      void audioRef.current.play().catch(() => undefined);
    }
  };

  const toggleFormulaDraft = (locator: number, draftIdx: number) => {
    const key = `${locator}:${draftIdx}`;
    setConfirmedDrafts((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  const buildSegmentMarkdown = (seg: LectureTranscriptSegment): string => {
    const raw = seg.raw_text || seg.text;
    const drafts = seg.formula_drafts ?? [];
    const confirmedLatex = drafts
      .map((d, idx) =>
        (confirmedDrafts[`${seg.locator}:${idx}`] ?? Boolean(d.confirmed))
          ? d.latex
          : null,
      )
      .filter((v): v is string => Boolean(v));
    if (confirmedLatex.length === 0) return raw;
    return `${raw}\n\n${confirmedLatex.map((tex) => `$$${tex}$$`).join("\n")}`;
  };

  const handleSaveToWiki = async (seg: LectureTranscriptSegment) => {
    const targetMaterialId = materialId || "lecture-local";
    const sec = resolveSegmentSeconds(seg);
    setWikiSavingLocator(seg.locator);
    try {
      const res = await ingestLectureSegmentToWiki({
        materialId: targetMaterialId,
        title: `${selectedFile?.name || t("reading.asr.lectureTitle", { defaultValue: "Lecture transcript" })} #t=${formatMmSs(sec)}`,
        excerptMarkdown: buildSegmentMarkdown(seg),
        audioTimestampSec: sec,
      });
      setWikiSavedByLocator((prev) => ({ ...prev, [seg.locator]: res.ingest_id }));
      notify(
        t("reading.asr.wikiSavedToast", {
          defaultValue: "Saved lecture excerpt to Personal Wiki.",
        }),
        { tone: "success" },
      );
    } catch {
      notify(
        t("reading.asr.wikiSaveFailed", {
          defaultValue: "Could not save excerpt to Personal Wiki.",
        }),
        { tone: "error" },
      );
    } finally {
      setWikiSavingLocator(null);
    }
  };

  const progressPercent = useMemo(() => {
    if (!progress) return 0;
    return Math.min(100, Math.max(0, progress.percent));
  }, [progress]);

  return (
    <section
      data-testid="lecture-audio-import-card"
      className="mt-4 rounded-xl border border-[var(--border)] bg-[var(--card)] p-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <div className="flex size-8 items-center justify-center rounded-lg bg-[var(--accent)] text-[var(--primary)]">
            <FileAudio size={16} aria-hidden="true" />
          </div>
          <div>
            <h2 className="text-sm font-semibold text-[var(--foreground)]">
              {t("reading.asr.cardTitle", {
                defaultValue: "Offline Lecture Audio Transcription",
              })}
            </h2>
            <p className="text-xs text-[var(--muted-foreground)]">
              {t("reading.asr.cardSubtitle", {
                defaultValue:
                  "Stream long lectures in 120s chunks into offline SenseVoice + Silero VAD without cloud audio upload.",
              })}
            </p>
          </div>
        </div>

        <button
          type="button"
          data-testid="lecture-asr-toggle-btn"
          aria-expanded={expanded}
          onClick={() => setExpanded((cur) => !cur)}
          className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-1 text-xs font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--secondary)]"
        >
          <span>
            {expanded
              ? t("reading.asr.collapse", { defaultValue: "Hide" })
              : t("reading.asr.openImporter", { defaultValue: "Import lecture audio" })}
          </span>
          {expanded ? (
            <ChevronUp size={14} aria-hidden="true" />
          ) : (
            <ChevronDown size={14} aria-hidden="true" />
          )}
        </button>
      </div>

      {expanded && (
        <div className="mt-4 space-y-4">
          <input
            ref={fileInputRef}
            data-testid="lecture-asr-file-input"
            type="file"
            accept={LECTURE_AUDIO_ACCEPT}
            className="hidden"
            onChange={(ev) => {
              handleFilePicked(ev.target.files?.[0] ?? null);
              ev.target.value = "";
            }}
          />

          <div
            data-testid="lecture-asr-dropzone"
            onDragOver={(ev) => {
              ev.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={handleDrop}
            className={`rounded-xl border border-dashed px-4 py-5 text-center transition-colors ${
              dragging
                ? "border-[var(--primary)] bg-[var(--accent)]"
                : "border-[var(--border)] bg-[var(--background)]"
            }`}
          >
            <button
              type="button"
              data-testid="lecture-asr-pick-btn"
              disabled={working}
              onClick={() => fileInputRef.current?.click()}
              className="inline-flex flex-col items-center gap-1.5"
            >
              <Upload size={18} aria-hidden="true" className="text-[var(--primary)]" />
              <span className="text-xs font-semibold text-[var(--foreground)]">
                {selectedFile
                  ? selectedFile.name
                  : t("reading.asr.dropPrompt", {
                      defaultValue: "Drop or choose a lecture audio file",
                    })}
              </span>
              <span className="text-xs text-[var(--muted-foreground)]">
                {t("reading.asr.supportedFormatsHint", {
                  defaultValue: "Supports .wav, .mp3, .m4a, .opus, .ogg, .webm",
                })}
              </span>
            </button>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3">
            <label className="flex items-center gap-2 text-xs text-[var(--muted-foreground)]">
              <span>
                {t("reading.asr.languageLabel", { defaultValue: "Spoken language" })}
              </span>
              <select
                data-testid="lecture-asr-language-select"
                value={language}
                disabled={working}
                onChange={(ev) => setLanguage(ev.target.value as AsrLanguage)}
                className="rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 py-1.5 text-xs text-[var(--foreground)]"
              >
                <option value="auto">
                  {t("reading.asr.langAuto", { defaultValue: "Auto detect" })}
                </option>
                <option value="zh">
                  {t("reading.asr.langZh", { defaultValue: "Chinese (zh)" })}
                </option>
                <option value="en">
                  {t("reading.asr.langEn", { defaultValue: "English (en)" })}
                </option>
              </select>
            </label>

            <div className="flex items-center gap-2">
              {working ? (
                <button
                  type="button"
                  data-testid="lecture-asr-cancel-btn"
                  disabled={cancelling}
                  onClick={handleCancel}
                  className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-1.5 text-xs font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--secondary)]"
                >
                  <X size={14} aria-hidden="true" />
                  <span>{t("reading.asr.cancel", { defaultValue: "Cancel" })}</span>
                </button>
              ) : (
                <button
                  type="button"
                  data-testid="lecture-asr-start-btn"
                  disabled={!selectedFile}
                  onClick={() => void handleStartImport()}
                  className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--secondary)] px-3.5 py-1.5 text-xs font-semibold text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:bg-[var(--accent)] disabled:opacity-50"
                >
                  <Sparkles size={14} aria-hidden="true" />
                  <span>
                    {t("reading.asr.startTranscribe", {
                      defaultValue: "Start offline transcription",
                    })}
                  </span>
                </button>
              )}
            </div>
          </div>

          {progress && (
            <div
              data-testid="lecture-asr-progress"
              className="space-y-1.5 rounded-lg border border-[var(--border)] bg-[var(--background)] p-3"
            >
              <div className="flex items-center justify-between gap-2 text-xs">
                <span className="flex items-center gap-1.5 font-medium text-[var(--foreground)]">
                  {working && <Loader2 size={13} className="animate-spin text-[var(--primary)]" />}
                  {progress.phase === "fallback_direct_upload"
                    ? t("reading.asr.phaseFallback", {
                        defaultValue: "Uploading audio directly for local transcription…",
                      })
                    : progress.phase === "transcribing"
                      ? t("reading.asr.phaseTranscribing", {
                          defaultValue: "Transcribing lecture segments offline…",
                        })
                      : progress.phase === "completed"
                        ? t("reading.asr.phaseCompleted", {
                            defaultValue: "Transcription complete",
                          })
                        : progress.phase === "cancelled"
                          ? t("reading.asr.phaseCancelled", {
                              defaultValue: "Cancelled",
                            })
                          : t("reading.asr.phaseStreaming", {
                              defaultValue: "Streaming 120s audio chunks ({{uploaded}}/{{total}})…",
                              uploaded: progress.uploadedChunks,
                              total: progress.totalChunks ?? "?",
                            })}
                </span>
                <span className="font-mono text-xs tabular-nums text-[var(--muted-foreground)]">
                  {progressPercent}%
                </span>
              </div>
              <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--secondary)]">
                <div
                  className="h-full bg-[var(--primary)] transition-[width]"
                  style={{ width: `${progressPercent}%` }}
                />
              </div>
            </div>
          )}

          {error && (
            <p
              role="alert"
              data-testid="lecture-asr-error"
              className="text-xs leading-relaxed text-[var(--danger-text)]"
            >
              {error}
            </p>
          )}

          {audioPreviewUrl && (
            <audio
              ref={audioRef}
              controls
              src={audioPreviewUrl}
              className="w-full"
            />
          )}

          {segments.length > 0 && (
            <div data-testid="lecture-asr-segments" className="space-y-2.5">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-semibold text-[var(--foreground)]">
                  {t("reading.asr.segmentsHeading", {
                    defaultValue: "Transcript segments ({{count}})",
                    count: segments.length,
                  })}
                </h3>
                {activeTimestampSec !== null && (
                  <span className="font-mono text-xs text-[var(--primary)]">
                    {`#t=${formatMmSs(activeTimestampSec)}`}
                  </span>
                )}
              </div>

              <ul className="space-y-2">
                {segments.map((seg) => {
                  const sec = resolveSegmentSeconds(seg);
                  const mmss = formatMmSs(sec);
                  const drafts = seg.formula_drafts ?? [];
                  const savedIngestId = wikiSavedByLocator[seg.locator];
                  const isSavingWiki = wikiSavingLocator === seg.locator;

                  return (
                    <li
                      key={seg.locator}
                      data-testid={`lecture-segment-${seg.locator}`}
                      className="rounded-lg border border-[var(--border)] bg-[var(--background)] p-3"
                    >
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <a
                          href={`#t=${mmss}`}
                          data-testid={`lecture-segment-jump-${seg.locator}`}
                          onClick={(ev) => {
                            ev.preventDefault();
                            handleJumpToTime(sec);
                          }}
                          className="inline-flex items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--secondary)] px-2 py-0.5 font-mono text-xs font-medium text-[var(--primary)] hover:border-[var(--primary)]"
                        >
                          <Play size={11} aria-hidden="true" />
                          <span>{`#t=${mmss}`}</span>
                        </a>

                        <button
                          type="button"
                          data-testid={`lecture-save-wiki-${seg.locator}`}
                          disabled={isSavingWiki}
                          onClick={() => void handleSaveToWiki(seg)}
                          className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)] disabled:opacity-50"
                        >
                          {savedIngestId ? (
                            <Check size={12} aria-hidden="true" className="text-[var(--success)]" />
                          ) : (
                            <BookMarked size={12} aria-hidden="true" />
                          )}
                          <span>
                            {savedIngestId
                              ? t("reading.asr.savedToWiki", { defaultValue: "Saved to Wiki" })
                              : t("reading.asr.saveToWiki", {
                                  defaultValue: "Save to Personal Wiki",
                                })}
                          </span>
                        </button>
                      </div>

                      <p
                        data-testid={`lecture-segment-raw-${seg.locator}`}
                        className="mt-2 text-xs leading-relaxed text-[var(--foreground)]"
                      >
                        {seg.raw_text || seg.text}
                      </p>

                      {drafts.length > 0 && (
                        <div className="mt-2 space-y-1.5 border-t border-[var(--border)] pt-2">
                          {drafts.map((draft, idx) => {
                            const draftKey = `${seg.locator}:${idx}`;
                            const isConfirmed =
                              confirmedDrafts[draftKey] ?? Boolean(draft.confirmed);
                            return (
                              <div
                                key={draft.draft_id || draftKey}
                                data-testid={`lecture-formula-draft-${seg.locator}-${idx}`}
                                className={`flex flex-wrap items-center justify-between gap-2 rounded-md border px-2.5 py-1.5 ${
                                  isConfirmed
                                    ? "border-[var(--success)] bg-[var(--success-surface)]"
                                    : "border-[var(--border)] bg-[var(--card)]"
                                }`}
                              >
                                <div className="min-w-0 flex-1 space-y-0.5">
                                  <div className="flex items-center gap-2">
                                    <span className="text-xs font-medium text-[var(--muted-foreground)]">
                                      {isConfirmed
                                        ? t("reading.asr.formulaConfirmedBadge", {
                                            defaultValue: "Confirmed formula",
                                          })
                                        : t("reading.asr.formulaDraftBadge", {
                                            defaultValue: "Formula draft (preview)",
                                          })}
                                    </span>
                                  </div>
                                  <div
                                    data-testid={`lecture-formula-katex-${seg.locator}-${idx}`}
                                    className="text-sm text-[var(--foreground)]"
                                  >
                                    <InlineMathText text={`$${draft.latex}$`} />
                                  </div>
                                </div>

                                <button
                                  type="button"
                                  data-testid={`lecture-formula-toggle-${seg.locator}-${idx}`}
                                  aria-pressed={isConfirmed}
                                  onClick={() => toggleFormulaDraft(seg.locator, idx)}
                                  className="inline-flex min-h-[30px] items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-xs font-medium text-[var(--foreground)] hover:border-[var(--primary)]"
                                >
                                  {isConfirmed
                                    ? t("reading.asr.keepRawText", {
                                        defaultValue: "Keep raw text",
                                      })
                                    : t("reading.asr.confirmFormula", {
                                        defaultValue: "Confirm formula",
                                      })}
                                </button>
                              </div>
                            );
                          })}
                        </div>
                      )}
                    </li>
                  );
                })}
              </ul>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
