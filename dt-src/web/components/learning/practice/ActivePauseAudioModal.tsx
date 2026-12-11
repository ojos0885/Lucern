"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  CheckCircle2,
  Loader2,
  MessageSquarePlus,
  Pause,
  Play,
  RefreshCw,
  Square,
  Volume2,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { Dialog } from "@/shared/ui/Dialog";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { StatusChip } from "@/shared/ui/StatusChip";
import { getLocale } from "@/lib/datetime";
import { setPendingPrompt } from "@/lib/pending-prompt";
import { notify } from "@/lib/notifications";
import {
  audioBriefCacheKey,
  getCachedAudioBrief,
  markAudioBriefModalOpen,
  startAudioBriefSynthesis,
} from "@/lib/audio-brief-tasks";
import {
  generateAudioBrief,
  type AudioBriefResponse,
} from "@/lib/r83-batch4-api";
import { getPracticeQuestion, savePracticeReview } from "@/lib/practice-api";
import {
  AudioOverviewPlayer,
} from "@/components/voice/AudioOverviewPlayer";
import {
  buildSocraticSegmentPrompt,
  type EpisodeManifest,
  type EpisodeSegment,
} from "@/components/voice/audio-player-types";
import {
  chunkSpeechForBrowser,
  claimActivePlayback,
  releaseActivePlayback,
} from "@/components/voice/SpeechButton";

export interface ActivePauseAudioModalProps {
  open: boolean;
  mode: "daily_mistakes" | "paper";
  materialId?: string;
  entryIds?: number[];
  examDate?: string;
  cramOnly?: boolean;
  onClose: () => void;
  onAskSegment?: (prompt: string) => void;
}

/**
 * 3-Minute Pimsleur Active-Pause Audio Brief Player (R83-B1 + ADR-AUDIO-2.0 Phase 3).
 *
 * - Mounted inside `@/shared/ui/Dialog` (Portal `modal(100)` + `overlay-stack`) with
 *   pure warm-paper semantic tokens (`>= 12px`, zero hardcoded color palettes or `dark:`).
 * - Plays server-stitched 24kHz WAV (with real 3.5s digital silence) via `AudioOverviewPlayer`
 *   when available, or falls back to interactive Web Speech API with a real 3.5s countdown.
 * - Preserves FSRS `Good`/`Again` self-rating controls cleanly isolated from audio playback.
 */
export default function ActivePauseAudioModal({
  open,
  mode,
  materialId = "",
  entryIds,
  examDate = "",
  cramOnly = false,
  onClose,
  onAskSegment,
}: ActivePauseAudioModalProps) {
  const { t, i18n } = useTranslation();
  const tRef = useRef(t);
  tRef.current = t;
  const lang: "zh" | "en" = (i18n.language || "zh").toLowerCase().startsWith("zh") ? "zh" : "en";

  const [loading, setLoading] = useState(false);
  const [synthUpgrading, setSynthUpgrading] = useState(false);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [error, setError] = useState("");
  const [brief, setBrief] = useState<AudioBriefResponse | null>(null);

  const [playingIdx, setPlayingIdx] = useState<number>(-1);
  const [pauseRemaining, setPauseRemaining] = useState<number>(0);
  const [speechPlaying, setSpeechPlaying] = useState(false);
  const [ratedEntries, setRatedEntries] = useState<Record<number, "good" | "again">>({});
  const [ratingBusyId, setRatingBusyId] = useState<number | null>(null);

  const cancelledRef = useRef(false);
  const loadSeqRef = useRef(0);
  const timerRef = useRef<number | null>(null);
  const watchdogRef = useRef<number | null>(null);
  const activeUtteranceRef = useRef<SpeechSynthesisUtterance | null>(null);
  const playbackOwnerRef = useRef<object>({});

  const handleAudioFsrsRate = useCallback(
    async (entryId: number, rating: "good" | "again") => {
      if (!entryId || ratingBusyId === entryId) return;
      setRatingBusyId(entryId);
      try {
        const q = await getPracticeQuestion(entryId);
        const reqId =
          typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
            ? crypto.randomUUID()
            : `audio-${entryId}-${Date.now()}`;
        await savePracticeReview(entryId, {
          request_id: reqId,
          version: q.state.version,
          rating,
          answer: rating === "good" ? "[audio_pimsleur_recalled]" : "[audio_pimsleur_missed]",
          self_report: true,
          language: lang,
        });
        setRatedEntries((prev) => ({ ...prev, [entryId]: rating }));
      } catch {
        /* non-blocking: leave button retryable on transient network error */
      } finally {
        setRatingBusyId(null);
      }
    },
    [lang, ratingBusyId],
  );

  const stopWebSpeech = useCallback(() => {
    cancelledRef.current = true;
    if (timerRef.current !== null) {
      window.clearInterval(timerRef.current);
      timerRef.current = null;
    }
    if (watchdogRef.current !== null) {
      window.clearTimeout(watchdogRef.current);
      watchdogRef.current = null;
    }
    activeUtteranceRef.current = null;
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      try {
        window.speechSynthesis.cancel();
      } catch {
        /* ignore */
      }
    }
    setSpeechPlaying(false);
    setPlayingIdx(-1);
    setPauseRemaining(0);
    releaseActivePlayback(playbackOwnerRef.current);
  }, []);

  const entryIdsKey = entryIds?.join(",") ?? "";
  const briefPayload = useMemo(
    () => ({
      mode,
      material_id: materialId,
      language: lang,
      ...(entryIds && entryIds.length > 0 ? { entry_ids: entryIds } : {}),
      ...(examDate ? { exam_date: examDate } : {}),
      ...(cramOnly ? { cram_only: true } : {}),
    }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [cramOnly, entryIdsKey, examDate, lang, materialId, mode],
  );
  const briefKey = useMemo(() => audioBriefCacheKey(briefPayload), [briefPayload]);

  useEffect(() => {
    markAudioBriefModalOpen(briefKey, open);
    return () => {
      markAudioBriefModalOpen(briefKey, false);
    };
  }, [briefKey, open]);

  useEffect(() => {
    if (!loading && !synthUpgrading) {
      setElapsedSec(0);
      return;
    }
    const started = Date.now();
    setElapsedSec(0);
    const id = window.setInterval(() => {
      setElapsedSec(Math.max(0, Math.floor((Date.now() - started) / 1000)));
    }, 500);
    return () => window.clearInterval(id);
  }, [loading, synthUpgrading]);

  const loadBrief = useCallback(async () => {
    const seq = ++loadSeqRef.current;
    setLoading(true);
    setSynthUpgrading(false);
    setError("");
    stopWebSpeech();

    const cachedBrief = getCachedAudioBrief(briefPayload);
    if (cachedBrief && cachedBrief.audio_available && cachedBrief.audio_url) {
      setBrief(cachedBrief);
      setLoading(false);
      return;
    }

    try {
      // Stage 1: instant structured Pimsleur script (+ cached WAV if already on disk).
      const fastRes = await generateAudioBrief({
        ...briefPayload,
        synthesize_audio: false,
      });
      if (loadSeqRef.current !== seq || !fastRes) return;
      setBrief(fastRes);
      setLoading(false);

      // Stage 2: detached background TTS upgrade that survives modal close and notifies on completion.
      if (!fastRes.audio_available && fastRes.item_count > 0) {
        setSynthUpgrading(true);
        const returnHref =
          typeof window !== "undefined"
            ? `${window.location.pathname}${window.location.search}`
            : mode === "paper"
              ? "/learning/reading/materials"
              : "/learning/practice";
        try {
          const richRes = await startAudioBriefSynthesis(briefPayload, {
            title:
              fastRes.title ||
              tRef.current("audioPlayer.defaultTitle", { defaultValue: "3-Minute Audio Brief" }),
            returnHref,
          });
          if (loadSeqRef.current === seq && richRes?.audio_available && richRes.audio_url) {
            setBrief(richRes);
          }
        } catch {
          // Graceful degradation: Stage 1 interactive Web Speech script remains fully playable.
        } finally {
          if (loadSeqRef.current === seq) {
            setSynthUpgrading(false);
          }
        }
      }
    } catch (err) {
      if (loadSeqRef.current !== seq) return;
      setError(err instanceof Error ? err.message : String(err));
      setLoading(false);
      setSynthUpgrading(false);
    }
  }, [briefPayload, mode, stopWebSpeech]);

  useEffect(() => {
    if (!open) {
      loadSeqRef.current += 1;
      setSynthUpgrading(false);
      stopWebSpeech();
      return;
    }
    void loadBrief();
    return () => {
      loadSeqRef.current += 1;
      stopWebSpeech();
    };
  }, [loadBrief, open, stopWebSpeech]);

  const handleDispatchAskPrompt = useCallback(
    (prompt: string) => {
      stopWebSpeech();
      if (onAskSegment) {
        onAskSegment(prompt);
        return;
      }
      setPendingPrompt(prompt, "chat");
      notify(t("audioPlayer.askQueuedNotice"), { tone: "info" });
    },
    [onAskSegment, stopWebSpeech, t],
  );

  const speakSegmentSequence = useCallback(
    (startIdx: number) => {
      if (!brief || startIdx < 0 || startIdx >= brief.segments.length) {
        stopWebSpeech();
        return;
      }
      claimActivePlayback(playbackOwnerRef.current, stopWebSpeech);
      cancelledRef.current = false;
      setSpeechPlaying(true);

      const runStep = (idx: number) => {
        if (cancelledRef.current || !brief || idx >= brief.segments.length) {
          stopWebSpeech();
          return;
        }
        const seg = brief.segments[idx];
        setPlayingIdx(idx);
        setPauseRemaining(0);

        const advanceAfterPause = () => {
          if (cancelledRef.current) return;
          const waitSec = Number(seg.pause_seconds || 0);
          if (waitSec <= 0.2) {
            runStep(idx + 1);
            return;
          }
          const endAt = Date.now() + Math.round(waitSec * 1000);
          setPauseRemaining(waitSec);
          timerRef.current = window.setInterval(() => {
            if (cancelledRef.current) {
              if (timerRef.current !== null) window.clearInterval(timerRef.current);
              return;
            }
            const left = Math.max(0, (endAt - Date.now()) / 1000);
            setPauseRemaining(Number(left.toFixed(1)));
            if (left <= 0) {
              if (timerRef.current !== null) {
                window.clearInterval(timerRef.current);
                timerRef.current = null;
              }
              runStep(idx + 1);
            }
          }, 100);
        };

        if (
          typeof window !== "undefined" &&
          "speechSynthesis" in window &&
          typeof SpeechSynthesisUtterance !== "undefined"
        ) {
          const chunks = chunkSpeechForBrowser(seg.text || "", 140);
          const speakChunk = (cIdx: number) => {
            if (cancelledRef.current) return;
            if (cIdx >= chunks.length) {
              advanceAfterPause();
              return;
            }
            const chunk = chunks[cIdx];
            try {
              window.speechSynthesis.cancel();
              const utter = new SpeechSynthesisUtterance(chunk);
              utter.lang = getLocale(brief.language === "zh" ? "zh" : "en");
              utter.rate = 1.02;
              activeUtteranceRef.current = utter;
              let settled = false;
              const done = () => {
                if (settled) return;
                settled = true;
                if (watchdogRef.current !== null) {
                  window.clearTimeout(watchdogRef.current);
                  watchdogRef.current = null;
                }
                activeUtteranceRef.current = null;
                speakChunk(cIdx + 1);
              };
              utter.onend = done;
              utter.onerror = done;
              watchdogRef.current = window.setTimeout(
                done,
                Math.max(12_000, chunk.length * 140),
              );
              window.speechSynthesis.speak(utter);
            } catch {
              advanceAfterPause();
            }
          };

          speakChunk(0);
          return;
        }
        window.setTimeout(() => advanceAfterPause(), 2200);
      };

      runStep(startIdx);
    },
    [brief, stopWebSpeech],
  );

  // Build EpisodeManifest projection from brief segments when server audio is available
  const briefManifest = useMemo<EpisodeManifest | null>(() => {
    if (!brief) return null;
    let cursorMs = 0;
    const charsPerSec = brief.language === "zh" ? 4.2 : 13.5;
    const segments: EpisodeSegment[] = brief.segments.map((seg, idx) => {
      const estSpeechMs = Math.max(
        1500,
        Math.round(((seg.text || "").length / charsPerSec) * 1000),
      );
      const pauseMs = Math.max(0, Math.round(Number(seg.pause_seconds || 0) * 1000));
      const startMs = cursorMs;
      const endMs = startMs + estSpeechMs;
      cursorMs = endMs + pauseMs;
      return {
        index: idx,
        id: seg.id || `brief_${idx}`,
        speaker: seg.kind === "reveal" ? "expert" : "host",
        kind: seg.kind === "prompt" ? "drill_prompt" : seg.kind === "reveal" ? "drill_answer" : "monologue",
        start_ms: startMs,
        end_ms: endMs,
        pause_after_ms: pauseMs,
        display_text: seg.text,
        entry_id: typeof seg.entry_id === "number" ? seg.entry_id : null,
      };
    });
    return {
      schema_version: 1,
      episode_id: brief.brief_id || "brief",
      title: brief.title || t("r83.audio.modalTitle"),
      language: brief.language,
      pedagogy_mode: "exam_drill",
      source_kind: mode === "paper" ? "reading_range" : "fsrs_review",
      duration_ms: Math.max(cursorMs, (brief.estimated_seconds || 0) * 1000),
      voice_engine: brief.voice_tier || undefined,
      segments,
    };
  }, [brief, mode, t]);

  const renderFsrsFooter = useCallback(
    (entryId: number | null | undefined, isReveal: boolean) => {
      if (
        cramOnly ||
        brief?.cram_only ||
        !isReveal ||
        typeof entryId !== "number" ||
        entryId <= 0
      ) {
        return null;
      }
      return (
        <div
          className="mt-2 flex flex-wrap items-center justify-end gap-2 border-t border-[var(--border)] pt-2"
          onClick={(e) => e.stopPropagation()}
        >
          {ratedEntries[entryId] ? (
            <StatusChip
              tone={ratedEntries[entryId] === "good" ? "success" : "warning"}
              data-testid={`audio-fsrs-rated-${entryId}`}
            >
              {ratedEntries[entryId] === "good"
                ? t("r83.audio.fsrsRatedGood")
                : t("r83.audio.fsrsRatedAgain")}
            </StatusChip>
          ) : (
            <>
              <button
                type="button"
                data-testid={`audio-fsrs-rate-again-${entryId}`}
                disabled={ratingBusyId === entryId}
                onClick={() => void handleAudioFsrsRate(entryId, "again")}
                className="min-h-[32px] rounded-lg border border-[var(--destructive)] bg-[var(--background)] px-2.5 py-1 text-xs font-medium text-[var(--danger-text)] transition-colors hover:bg-[var(--secondary)] disabled:opacity-50"
              >
                {t("r83.audio.rateAgainBtn")}
              </button>
              <button
                type="button"
                data-testid={`audio-fsrs-rate-good-${entryId}`}
                disabled={ratingBusyId === entryId}
                onClick={() => void handleAudioFsrsRate(entryId, "good")}
                className="min-h-[32px] rounded-lg border border-[var(--success)] bg-[var(--success-surface)] px-2.5 py-1 text-xs font-semibold text-[var(--success-foreground)] transition-colors hover:opacity-90 disabled:opacity-50"
              >
                {t("r83.audio.rateGoodBtn")}
              </button>
            </>
          )}
        </div>
      );
    },
    [brief?.cram_only, cramOnly, handleAudioFsrsRate, ratedEntries, ratingBusyId, t],
  );

  const modalTitle = brief?.title || t("r83.audio.modalTitle");
  const modalDescription = brief
    ? t("r83.audio.metaLine", {
        count: brief.item_count,
        seconds: brief.estimated_seconds,
      })
    : undefined;

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={modalTitle}
      description={modalDescription}
      closeLabel={t("Close")}
      size="lg"
    >
      <div data-testid="active-pause-audio-modal" className="space-y-3">
        {!loading && (
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              {(cramOnly || brief?.cram_only) && (
                <StatusChip tone="warning">{t("r83.audio.cramOnlyBadge")}</StatusChip>
              )}
              {brief && !cramOnly && !brief.cram_only && (
                <StatusChip tone="neutral">
                  {brief.voice_tier === "browser_web_speech"
                    ? t("r83.audio.webSpeechModeLabel")
                    : t("r83.audio.interactiveModeLabel")}
                </StatusChip>
              )}
            </div>
            <button
              type="button"
              onClick={() => void loadBrief()}
              aria-label={t("r83.audio.refreshBtn")}
              className="inline-flex min-h-[32px] items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-xs font-medium text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)]"
            >
              <RefreshCw size={13} aria-hidden="true" />
              <span>{t("r83.audio.refreshBtn")}</span>
            </button>
          </div>
        )}

        {loading ? (
          <div
            data-testid="audio-brief-progress-card"
            role="status"
            aria-live="polite"
            className="mx-auto max-w-md space-y-3 rounded-2xl border border-[var(--border)] bg-[var(--background)] p-5"
          >
            <div className="flex items-center justify-between gap-3">
              <div className="flex items-center gap-2 text-sm font-medium text-[var(--foreground)]">
                <Volume2 size={16} aria-hidden="true" className="text-[var(--primary)]" />
                <span>{t("r83.audio.buildingBrief")}</span>
              </div>
              <span
                data-testid="audio-brief-elapsed"
                className="shrink-0 font-mono text-xs tabular-nums text-[var(--muted-foreground)]"
              >
                {t("r83.audio.elapsedSeconds", { seconds: elapsedSec })}
              </span>
            </div>
            <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--secondary)]">
              <div
                className="h-full rounded-full bg-[var(--primary)] transition-[width] duration-500 ease-out"
                style={{ width: `${Math.min(90, 22 + elapsedSec * 12)}%` }}
              />
            </div>
            <ol className="space-y-1.5 text-xs text-[var(--muted-foreground)]">
              <li className="flex items-center gap-2">
                {elapsedSec >= 1 ? (
                  <CheckCircle2 size={13} aria-hidden="true" className="shrink-0 text-[var(--success)]" />
                ) : (
                  <Loader2 size={13} aria-hidden="true" className="shrink-0 animate-spin text-[var(--primary)]" />
                )}
                <span>{t("r83.audio.stepExtractScript")}</span>
              </li>
              <li className="flex items-center gap-2">
                <Loader2
                  size={13}
                  aria-hidden="true"
                  className={`shrink-0 ${elapsedSec >= 1 ? "animate-spin text-[var(--primary)]" : "opacity-40"}`}
                />
                <span>{t("r83.audio.stepBuildPauses")}</span>
              </li>
            </ol>
          </div>
        ) : error ? (
          <div
            role="alert"
            className="space-y-2 rounded-xl border border-[var(--destructive)] bg-[var(--background)] p-3.5 text-xs text-[var(--danger-text)]"
          >
            <p>{error}</p>
            <p className="text-[var(--muted-foreground)]">{t("r83.audio.retryHint")}</p>
          </div>
        ) : brief ? (
          <>
            {synthUpgrading && !brief.audio_available && (
              <div
                data-testid="audio-brief-synth-progress"
                role="status"
                aria-live="polite"
                className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--border)] bg-secondary/60 px-3 py-2 text-xs text-[var(--muted-foreground)]"
              >
                <span className="inline-flex items-center gap-1.5">
                  <Loader2 size={12} aria-hidden="true" className="animate-spin text-[var(--primary)]" />
                  <span>{t("r83.audio.synthesizingBackground")}</span>
                </span>
                <span className="font-mono tabular-nums">
                  {t("r83.audio.elapsedSeconds", { seconds: elapsedSec })}
                </span>
              </div>
            )}
            {/* Server-stitched 24kHz WAV via unified AudioOverviewPlayer */}
            {brief.audio_available && brief.audio_url && briefManifest ? (
              <AudioOverviewPlayer
                audioUrl={brief.audio_url}
                manifest={briefManifest}
                title={brief.title}
                exportBundleUrl={null}
                scopeKey={`brief:${brief.brief_id}`}
                audioTestId="audio-brief-element"
                onAskSegment={(prompt) => handleDispatchAskPrompt(prompt)}
                renderSegmentFooter={(seg) =>
                  renderFsrsFooter(seg.entry_id, seg.kind === "drill_answer")
                }
              />
            ) : null}

            {/* Interactive Pimsleur Active-Pause Web Speech fallback + 3.5s countdown */}
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--border)] bg-[var(--background)] px-3 py-2.5 text-xs">
              <div className="flex flex-wrap items-center gap-2">
                {!speechPlaying ? (
                  <button
                    type="button"
                    data-testid="audio-brief-play-pimsleur-btn"
                    onClick={() => speakSegmentSequence(0)}
                    className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 py-1.5 text-xs font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-90"
                  >
                    <Play size={13} aria-hidden="true" />
                    <span>{t("r83.audio.playActivePauseBtn")}</span>
                  </button>
                ) : (
                  <button
                    type="button"
                    data-testid="audio-brief-stop-pimsleur-btn"
                    onClick={stopWebSpeech}
                    className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg border border-[var(--destructive)] bg-[var(--card)] px-3 py-1.5 text-xs font-semibold text-[var(--danger-text)]"
                  >
                    <Square size={12} aria-hidden="true" />
                    <span>{t("r83.audio.stopBtn")}</span>
                  </button>
                )}
                {pauseRemaining > 0 && (
                  <span
                    data-testid="audio-brief-pause-badge"
                    aria-live="off"
                    className="inline-flex items-center gap-1 rounded-full bg-[var(--warning-surface)] px-2.5 py-1 font-mono text-xs font-semibold tabular-nums text-[var(--warning-foreground)]"
                  >
                    <Pause size={12} aria-hidden="true" />
                    <span>
                      {t("r83.audio.thinkPauseCountdown", { seconds: pauseRemaining })}
                    </span>
                  </span>
                )}
              </div>
              {brief.audio_available && (
                <span className="text-xs text-[var(--muted-foreground)]">
                  {t("r83.audio.serverAudioReady")}
                </span>
              )}
            </div>

            {/* Structured timed Pimsleur cards when server audio is unavailable */}
            {(!brief.audio_available || !brief.audio_url) && (
              <div className="space-y-2">
                {brief.segments.map((seg, idx) => {
                  const active = idx === playingIdx;
                  const isPrompt = seg.kind === "prompt";
                  const isReveal = seg.kind === "reveal";
                  return (
                    <div
                      key={seg.id}
                      onClick={() => speakSegmentSequence(idx)}
                      className={`cursor-pointer rounded-xl border p-3 text-xs transition-colors ${
                        active
                          ? "border-[var(--primary)] bg-[var(--accent)]"
                          : "border-[var(--border)] bg-[var(--background)] hover:border-[var(--primary)]"
                      }`}
                    >
                      <div className="mb-1.5 flex items-center justify-between gap-2 text-xs">
                        <span
                          className={`font-semibold ${
                            isPrompt
                              ? "text-[var(--primary)]"
                              : isReveal
                                ? "text-[var(--success-foreground)]"
                                : "text-[var(--muted-foreground)]"
                          }`}
                        >
                          {isPrompt
                            ? t("r83.audio.segmentPrompt")
                            : isReveal
                              ? t("r83.audio.segmentReveal")
                              : t("r83.audio.segmentNote")}
                        </span>
                        <div className="flex items-center gap-1.5">
                          {seg.pause_seconds >= 2.0 && (
                            <span className="rounded-full bg-[var(--secondary)] px-2 py-0.5 font-mono text-xs tabular-nums text-[var(--muted-foreground)]">
                              {t("r83.audio.pauseGapBadge", { seconds: seg.pause_seconds })}
                            </span>
                          )}
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              const promptText = buildSocraticSegmentPrompt({
                                episodeTitle: modalTitle,
                                segment: {
                                  index: idx,
                                  id: seg.id,
                                  speaker: isReveal ? "expert" : "host",
                                  start_ms: 0,
                                  end_ms: 0,
                                  pause_after_ms: Math.round((seg.pause_seconds || 0) * 1000),
                                  display_text: seg.text,
                                },
                                t,
                              });
                              handleDispatchAskPrompt(promptText);
                            }}
                            aria-label={t("audioPlayer.pauseAndAsk")}
                            className="inline-flex min-h-[28px] items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--card)] px-2 py-0.5 text-xs font-medium text-[var(--foreground)] hover:border-[var(--primary)] hover:text-[var(--primary)]"
                          >
                            <MessageSquarePlus size={12} aria-hidden="true" />
                            <span>{t("audioPlayer.askShort")}</span>
                          </button>
                        </div>
                      </div>
                      <p className="text-sm leading-relaxed text-[var(--foreground)]">
                        <InlineMathText text={seg.text} />
                      </p>
                      {renderFsrsFooter(seg.entry_id, isReveal)}
                    </div>
                  );
                })}
              </div>
            )}
          </>
        ) : null}
      </div>
    </Dialog>
  );
}
