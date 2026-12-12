"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  BookMarked,
  Camera,
  CheckCircle2,
  Clock,
  Crop,
  FileText,
  Images,
  Layers,
  Loader2,
  MessageSquare,
  Mic,
  MicOff,
  Network,
  NotebookPen,
  Pause,
  Play,
  Send,
  Sparkles,
  X,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { apiUrl } from "@/lib/api";
import { recordBetaEvent } from "@/lib/beta-telemetry";
import { learningLibrary } from "@/lib/learning-library";
import type { ReadingWorkspace } from "@/lib/reading-workspace-api";
import { batchDecideStagedCards, convertAnnotationToCard } from "@/lib/closed-loop-api";
import { isImeComposing } from "@/lib/ime";
import dynamic from "next/dynamic";
import { LectureNotes, LectureSubtitles } from "./sidecar/LectureNotes";
import { formatClock, type SidecarNote, type SubtitleLine } from "./sidecar/lecture-view";
import {
  appendMaterialTranscriptCues,
  askBrowserSidecarJson,
  autoCaptureMaterialKeyframe,
  fetchKeyframeAsDataUrl,
  fetchMaterialKeyframes,
  linkSidecarToWorkspace,
  listMaterialTranscriptCues,
  patchMaterialKeyframe,
  streamBrowserSidecarAsk,
  upsertLectureCheckpoint,
} from "@/features/video-study/api";
import { useLiveAudioAsr } from "@/features/video-study/hooks/useLiveAudioAsr";
import type { DualSourceCitation } from "@/features/video-study/citations";
import type { TimelineKeyframeItem } from "@/features/video-study/components/LectureTimelineView";
import type {
  SidecarAskMessage,
  SidecarRagMode,
  WorkspaceOption,
} from "@/features/video-study/components/SidecarAskPanel";
import type { ProgressStepItem } from "@/shared/ui/progress-checklist-types";

const LectureDigest = dynamic(
  () => import("./sidecar/LectureDigest").then((module) => module.LectureDigest),
  { ssr: false },
);
const SidecarAskPanel = dynamic(
  () => import("@/features/video-study/components/SidecarAskPanel").then((m) => m.SidecarAskPanel),
  { ssr: false },
);
const LectureTimelineView = dynamic(
  () => import("@/features/video-study/components/LectureTimelineView").then((m) => m.LectureTimelineView),
  { ssr: false },
);
const CardStagingPreview = dynamic(
  () => import("@/features/video-study/components/CardStagingPreview").then((m) => m.CardStagingPreview),
  { ssr: false },
);
const BoardRegionCropModal = dynamic(
  () => import("@/features/video-study/components/BoardRegionCropModal").then((m) => m.BoardRegionCropModal),
  { ssr: false },
);
import {
  buildLectureDigest,
  captureBlackboardToCard,
  generateLectureFsrsCards,
  loadLectureSidecarState,
  openBrowserSidecarStudy,
  saveLectureSidecarState,
  saveLectureToLibrary,
  transcribeLectureAudioChunk,
  type BrowserSidecarContext,
  type LearningBrowserAudioChunk,
  type LearningBrowserFrame,
  type LearningBrowserVideo,
  type LectureDigestResponse,
  type LectureGenerateCardsResponse,
  type LectureProvider,
} from "@/lib/learning-browser";

const PROVIDER_BADGE_KEY: Record<LectureProvider, string> = {
  bilibili: "Lecture Platform Bilibili",
  youtube: "Lecture Platform YouTube",
  mooc: "Lecture Platform MOOC",
  baidu_pan: "Lecture Platform Baidu Netdisk",
  quark_pan: "Lecture Platform Quark Netdisk",
  xuetangx: "Lecture Platform XuetangX",
  chaoxing: "Lecture Platform Chaoxing",
  coursera: "Lecture Platform Coursera",
  edx: "Lecture Platform edX",
  yuketang: "Lecture Platform Yuketang",
  ocw: "Lecture Platform MIT OCW",
  open163: "Lecture Platform Open163",
  smartedu: "Lecture Platform SmartEdu",
  trusted: "Lecture Platform Trusted",
  local: "Lecture Platform Local",
};

/**
 * R73/R77: BibiGPT-Class In-Place Split-Screen Lecture Workbench beside the
 * native WebContentsView (Bilibili, MOOC, Baidu/Quark Netdisk, XuetangX,
 * Chaoxing, and YouTube).
 * - Alt+P play/pause, Alt+S 15ms blackboard frame capture
 * - Live Tab-Audio ASR (capture-audio-chunk -> STT) + passive CC/HTML5 subtitles
 * - Digest & Concept Map: clickable time-anchored chapters, Mermaid graph, SRT/VTT import
 * - 1-click Blackboard OCR + 30s audio context -> FSRS card
 * - Batch FSRS recall cards + Reading Library Markdown ingestion for cross-material RAG
 */
export function BrowserStudySidecar({
  video,
  title,
  onCommand,
  shortcutSignal,
  onCollapseImmersive,
}: {
  video: LearningBrowserVideo | null;
  title: string;
  onCommand: (action: string, payload?: unknown) => Promise<
    | {
        ok: boolean;
        frame?: LearningBrowserFrame;
        audio?: LearningBrowserAudioChunk;
        player?: { playing: boolean; currentTime: number; duration: number; subtitleText?: string };
        error?: string;
      }
    | undefined
  >;
  shortcutSignal?: { seq: number; action: string } | null;
  onCollapseImmersive: () => void;
}) {
  const { t, i18n } = useTranslation();
  const router = useRouter();
  const [tab, setTab] = useState<"ask" | "boards" | "digest" | "notes" | "subtitles">("ask");
  const [ctx, setCtx] = useState<BrowserSidecarContext | null>(null);
  const [playing, setPlaying] = useState(false);
  const [currentSec, setCurrentSec] = useState(0);
  const [capturedFrame, setCapturedFrame] = useState<LearningBrowserFrame | null>(null);
  const [capturing, setCapturing] = useState(false);

  const [askInput, setAskInput] = useState("");
  const [askBusy, setAskBusy] = useState(false);
  const [messages, setMessages] = useState<SidecarAskMessage[]>([]);
  const [streamingSteps, setStreamingSteps] = useState<ProgressStepItem[]>([]);
  const [ragMode, setRagMode] = useState<SidecarRagMode>("workspace");
  const [workspaces, setWorkspaces] = useState<WorkspaceOption[]>([]);
  const [keyframes, setKeyframes] = useState<TimelineKeyframeItem[]>([]);
  const [autoBoardEnabled, setAutoBoardEnabled] = useState(true);
  const [autoOcrPinnedEnabled, setAutoOcrPinnedEnabled] = useState(false);
  const [batchOcrBusy, setBatchOcrBusy] = useState(false);
  const [cropTargetUrl, setCropTargetUrl] = useState<string | null>(null);
  const [cropTargetSec, setCropTargetSec] = useState<number>(0);

  const [noteInput, setNoteInput] = useState("");
  const [notes, setNotes] = useState<SidecarNote[]>([]);
  const [subtitles, setSubtitles] = useState<SubtitleLine[]>([]);
  const [cardBusyId, setCardBusyId] = useState<string | null>(null);
  const [statusBanner, setStatusBanner] = useState("");

  // R77 BibiGPT-Class Lecture Workbench state
  const [liveAsr, setLiveAsr] = useState(false);
  const [allowLoopbackAsr, setAllowLoopbackAsr] = useState(false);
  const [asrBusy, setAsrBusy] = useState(false);
  const [rawTranscript, setRawTranscript] = useState("");
  const [showImportBox, setShowImportBox] = useState(false);
  const [digest, setDigest] = useState<LectureDigestResponse | null>(null);
  const [digestBusy, setDigestBusy] = useState(false);
  const [batchCardsBusy, setBatchCardsBusy] = useState(false);
  const [batchCardsCount, setBatchCardsCount] = useState<number | null>(null);
  const [libraryBusy, setLibraryBusy] = useState(false);
  const [savedLibraryHref, setSavedLibraryHref] = useState("");
  const [blackboardCardBusy, setBlackboardCardBusy] = useState(false);

  const [cardPreviews, setCardPreviews] = useState<LectureGenerateCardsResponse["cards"]>([]);
  const restoring = useRef<Promise<void> | null>(null);
  const binding = useRef<Promise<BrowserSidecarContext> | null>(null);
  const lastSubRef = useRef("");
  const episodeSeqRef = useRef(0);
  const liveAsrRef = useRef(false);
  const hydratedKeyRef = useRef("");
  const currentSecRef = useRef(0);
  const messagesRef = useRef<SidecarAskMessage[]>([]);
  const askAbortRef = useRef<AbortController | null>(null);
  const lastAskPromptRef = useRef("");
  const pendingCuesRef = useRef<Array<{ start: number; end: number; text: string; source: string }>>([]);

  useEffect(() => {
    currentSecRef.current = currentSec;
  }, [currentSec]);

  useEffect(() => {
    messagesRef.current = messages;
  }, [messages]);

  // D-VID-4: Load learner reading workspaces for 1-click subject workspace association
  useEffect(() => {
    let active = true;
    void learningLibrary<ReadingWorkspace>("reading")
      .then((res) => {
        if (!active || !Array.isArray(res?.items)) return;
        setWorkspaces(
          res.items
            .filter((item) => item?.workspace_id && item?.title)
            .map((item) => ({ workspace_id: item.workspace_id, title: item.title })),
        );
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);

  const supportsDisplayMediaAsr =
    typeof navigator !== "undefined" &&
    typeof navigator.mediaDevices?.getDisplayMedia === "function" &&
    typeof window !== "undefined" &&
    Boolean(window.learningBrowser);

  const enqueueSubtitleCues = useCallback(
    (items: Array<{ seconds: number; endSeconds?: number; text: string; source: string }>, persist = true) => {
      const cleaned = items
        .map((item) => ({
          seconds: Math.max(0, Math.floor(item.seconds || 0)),
          endSeconds:
            typeof item.endSeconds === "number" && item.endSeconds >= item.seconds
              ? item.endSeconds
              : Math.max(0, Math.floor(item.seconds || 0)) + 2,
          text: String(item.text || "").trim(),
          source: item.source || "cc",
        }))
        .filter((item) => item.text.length > 0);
      if (cleaned.length === 0) return;
      const now = Date.now();
      setSubtitles((prev) => [
        ...prev,
        ...cleaned.map((item, idx) => ({
          id: `${item.source}_${now}_${idx}_${item.seconds}`,
          seconds: item.seconds,
          text: item.text,
          source: item.source,
        })),
      ]);
      if (!persist) return;
      for (const item of cleaned) {
        pendingCuesRef.current.push({
          start: item.seconds,
          end: item.endSeconds,
          text: item.text,
          source: item.source,
        });
      }
    },
    [],
  );

  const activeProvider: LectureProvider = video?.provider || ctx?.provider || "youtube";
  const videoKey = video ? `${activeProvider}:${video.url}` : "";

  // Bind current episode / lecture to a scoped study workspace & restore persisted SQLite state
  useEffect(() => {
    episodeSeqRef.current += 1;
    pendingCuesRef.current = [];
    liveAsrRef.current = false;
    hydratedKeyRef.current = "";
    binding.current = null;
    restoring.current = null;
    setCtx(null);
    setCardPreviews([]);
    if (!video) {
      return;
    }
    let active = true;
    setMessages([]);
    setNotes([]);
    setSubtitles([]);
    setCapturedFrame(null);
    setDigest(null);
    setRawTranscript("");
    setBatchCardsCount(null);
    setSavedLibraryHref("");
    setLiveAsr(false);
    setAskBusy(false);
    lastSubRef.current = "";
    restoring.current = openBrowserSidecarStudy({
      create: false,
      url: video.url,
      title: title || video.bvid || video.url,
      provider: video.provider || "youtube",
      bvid: video.bvid || "",
      episode: video.episode || 1,
    })
      .then(async (bound) => {
        if (!active || !bound) return;
        binding.current = Promise.resolve(bound);
        setCtx(bound);
        try {
          const [saved, persistedCues, persistedKeyframes] = await Promise.all([
            loadLectureSidecarState(bound.workspace_id, bound.material_id),
            listMaterialTranscriptCues(bound.material_id, { limit: 2000 }),
            fetchMaterialKeyframes(bound.material_id),
          ]);
          if (!active) return;
          if (saved?.found) {
            if (saved.notes?.length) setNotes(saved.notes);
            if (saved.messages?.length) setMessages(saved.messages);
            if (saved.digest) setDigest(saved.digest);
            if (saved.raw_transcript) setRawTranscript(saved.raw_transcript);
          }
          if (persistedKeyframes.length > 0) {
            setKeyframes(persistedKeyframes);
          }
          if (persistedCues.cues.length > 0) {
            setSubtitles(
              persistedCues.cues.map((cue) => ({
                id: `sql_${cue.seq}_${cue.start_ms}`,
                seconds: Math.max(0, Math.floor(cue.start_ms / 1000)),
                text: cue.text,
                source: cue.source || "live_asr",
              })),
            );
          } else if (saved?.found && saved.subtitles?.length) {
            setSubtitles(saved.subtitles);
          }
        } catch {
          // Non-fatal: keep clean memory state if persistence endpoint is unavailable
        } finally {
          if (active) {
            hydratedKeyRef.current = `${bound.workspace_id}:${bound.material_id}`;
          }
        }
      })
      .catch(() => {});
    return () => {
      active = false;
      liveAsrRef.current = false;
    };
  }, [videoKey]); // eslint-disable-line react-hooks/exhaustive-deps

  async function ensureStudyContext() {
    const sequence = episodeSeqRef.current;
    if (!video) throw new Error("No active lecture");
    await restoring.current;
    if (sequence !== episodeSeqRef.current) throw new Error("Episode changed");
    if (!binding.current) {
      binding.current = openBrowserSidecarStudy({
        url: video.url, provider: video.provider || "youtube",
        title: title || video.bvid || video.url, bvid: video.bvid, episode: video.episode,
      }).catch((error) => {
        if (episodeSeqRef.current === sequence) binding.current = null;
        throw error;
      });
    }
    const current = await binding.current;
    if (sequence !== episodeSeqRef.current) throw new Error("Episode changed");
    setCtx(current);
    hydratedKeyRef.current = current.workspace_id + ":" + current.material_id;
    return current;
  }

  // R78 Batch 78.3: Debounce-persist notes, subtitles, messages, and digest to SQLite
  useEffect(() => {
    if (!ctx?.workspace_id || !ctx?.material_id) return;
    const expectedKey = `${ctx.workspace_id}:${ctx.material_id}`;
    if (hydratedKeyRef.current !== expectedKey) return;
    if (
      notes.length === 0 &&
      subtitles.length === 0 &&
      messages.length === 0 &&
      !digest &&
      !rawTranscript.trim()
    ) {
      return;
    }
    const timer = window.setTimeout(() => {
      void saveLectureSidecarState({
        workspace_id: ctx.workspace_id,
        material_id: ctx.material_id,
        notes,
        subtitles: subtitles.slice(-240),
        messages,
        digest,
        raw_transcript: rawTranscript,
      }).catch(() => {});
    }, 800);
    return () => window.clearTimeout(timer);
  }, [ctx?.material_id, ctx?.workspace_id, digest, messages, notes, rawTranscript, subtitles]);

  // V2-P1: Flush unlimited subtitle/ASR cues into SQLite media_transcript_cues (zero 240-row truncation)
  useEffect(() => {
    if (!ctx?.material_id) return;
    const timer = window.setInterval(() => {
      if (pendingCuesRef.current.length === 0) return;
      const batch = pendingCuesRef.current.splice(0, 120);
      void appendMaterialTranscriptCues(ctx.material_id, batch, {
        stitch: true,
        title: ctx.title || title || "Video Lecture",
      }).catch(() => {});
    }, 1500);
    return () => window.clearInterval(timer);
  }, [ctx?.material_id, ctx?.title, title]);

  // V2-P1 & V2-P2: Event-driven subtitle & 0-Token auto-board frame listener from Electron main process
  useEffect(() => {
    if (!videoKey || typeof window === "undefined") return;
    const bridge = window.learningBrowser;
    if (!bridge?.onEvent) return;
    return bridge.onEvent((evt) => {
      if (evt.type === "subtitle-cue") {
        const sub = String(evt.text || "").trim();
        if (!sub || sub === lastSubRef.current) return;
        lastSubRef.current = sub;
        const sec = Math.max(0, Math.floor(evt.seconds ?? currentSecRef.current));
        enqueueSubtitleCues([{ seconds: sec, text: sub, source: evt.source || "cc" }]);
      } else if (evt.type === "auto-board-frame" && evt.frame?.base64 && ctx?.material_id) {
        const frameSec = Math.max(0, Math.floor(evt.frame.seconds ?? currentSecRef.current));
        void autoCaptureMaterialKeyframe(ctx.material_id, {
          seconds: frameSec,
          base64_data: evt.frame.dataUrl || evt.frame.base64,
        })
          .then((res) => {
            if (res.accepted && res.keyframe) {
              setKeyframes((prev) =>
                [...prev, res.keyframe!].sort((a, b) => a.timestamp - b.timestamp),
              );
            }
          })
          .catch(() => {});
      }
    });
  }, [ctx?.material_id, enqueueSubtitleCues, videoKey]);

  // Passive read-only subtitle & playback time polling (every 2.5s when visible)
  useEffect(() => {
    if (!videoKey) return;
    let active = true;
    const poll = () => {
      if (typeof document !== "undefined" && document.hidden) return;
      void onCommand("read-player-state")
        .then((res) => {
          if (!active || !res?.ok || !res.player) return;
          setPlaying(Boolean(res.player.playing));
          const sec = Math.max(0, Math.floor(res.player.currentTime || 0));
          setCurrentSec(sec);
          const sub = String(res.player.subtitleText || "").trim();
          if (sub && sub !== lastSubRef.current) {
            lastSubRef.current = sub;
            enqueueSubtitleCues([{ seconds: sec, text: sub, source: "cc" }]);
          }
        })
        .catch(() => {});
    };
    const timer = window.setInterval(poll, 2500);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [enqueueSubtitleCues, onCommand, videoKey]);

  // V2-P1: Continuous lossless 16 kHz mono PCM WAV Live ASR (Tier 1 single-tab default; Tier 2 loopback opt-in per D-VID-1)
  const armAudioCapture = useCallback(
    async (mode: "tab" | "loopback") => {
      const res = await onCommand("arm-audio-capture", {
        mode,
        confirmedLoopback: mode === "loopback" && allowLoopbackAsr,
      });
      return Boolean(res?.ok);
    },
    [allowLoopbackAsr, onCommand],
  );

  const handleWavAsrSegments = useCallback(
    (segments: Array<{ start: number; end?: number; text: string; source?: string }>) => {
      enqueueSubtitleCues(
        segments.map((seg) => ({
          seconds: Math.max(0, Math.floor(seg.start || 0)),
          endSeconds: typeof seg.end === "number" ? seg.end : undefined,
          text: seg.text,
          source: seg.source || "live_asr",
        })),
        !ctx?.material_id, // A material-bound WAV request has already committed its sub-second cues.
      );
      const lastSeg = segments[segments.length - 1];
      setStatusBanner(
        t("Live transcript updated at {{time}}.", {
          time: formatClock(Math.max(0, Math.floor(lastSeg?.end ?? lastSeg?.start ?? currentSecRef.current))),
        }),
      );
    },
    [ctx?.material_id, enqueueSubtitleCues, t],
  );

  const handleWavAsrStatus = useCallback(
    (status: string) => {
      if (status === "memory_critical") {
        setStatusBanner(t("System memory is under pressure — live local transcription paused automatically."));
        setLiveAsr(false);
        return;
      }
      if (status === "unconfigured") {
        setStatusBanner(t("Configure an STT provider in Settings to enable live transcription."));
        setLiveAsr(false);
        return;
      }
      if (status === "capture_unsupported" || status === "no_audio_track" || status === "audio_capture_failed") {
        setStatusBanner(t("Play the lecture with audio enabled to transcribe live speech."));
        setLiveAsr(false);
        return;
      }
      if (status && status !== "capture_not_armed") {
        setStatusBanner(status);
      }
    },
    [t],
  );

  const wavAsr = useLiveAudioAsr({
    enabled: liveAsr && supportsDisplayMediaAsr && Boolean(videoKey),
    allowLoopbackFallback: allowLoopbackAsr,
    language: i18n.language || "zh",
    workspaceId: ctx?.workspace_id,
    materialId: ctx?.material_id,
    playing,
    getCurrentSeconds: () => currentSecRef.current,
    armCapture: armAudioCapture,
    onSegments: handleWavAsrSegments,
    onStatus: handleWavAsrStatus,
  });

  // Fallback Live Tab-Audio ASR loop when getDisplayMedia is unavailable (web fallback / jsdom tests)
  useEffect(() => {
    liveAsrRef.current = liveAsr;
    if (!liveAsr || !videoKey || supportsDisplayMediaAsr) return;
    let cancelled = false;

    const runLoop = async () => {
      while (!cancelled && liveAsrRef.current) {
        setAsrBusy(true);
        try {
          const captured = await onCommand("capture-audio-chunk", { durationMs: 8000 });
          if (cancelled || !liveAsrRef.current) break;
          if (!captured?.ok || !captured.audio?.base64) {
            setStatusBanner(
              t("Play the lecture with audio enabled to transcribe live speech."),
            );
            setLiveAsr(false);
            break;
          }
          const result = await transcribeLectureAudioChunk({
            audio_base64: captured.audio.base64,
            mime_type: captured.audio.mimeType || "audio/webm",
            start_seconds: captured.audio.startSeconds ?? currentSec,
            language: i18n.language || "zh",
          });
          if (cancelled || !liveAsrRef.current) break;
          if (!result.ok) {
            setStatusBanner(result.message || t("Configure an STT provider in Settings to enable live transcription."));
            if (result.engine === "unconfigured") {
              setLiveAsr(false);
              break;
            }
          } else if (result.segments?.length) {
            enqueueSubtitleCues(
              result.segments.map((seg) => ({
                seconds: Math.max(0, Math.floor(seg.start || 0)),
                endSeconds: typeof seg.end === "number" ? seg.end : undefined,
                text: seg.text,
                source: "live_asr",
              })),
            );
            setStatusBanner(
              t("Live transcript updated at {{time}}.", {
                time: formatClock(captured.audio.endSeconds ?? currentSec),
              }),
            );
          }
        } catch {
          if (!cancelled) {
            setStatusBanner(t("Live transcription paused due to a connection interruption."));
            setLiveAsr(false);
          }
          break;
        } finally {
          if (!cancelled) setAsrBusy(false);
        }
      }
    };

    void runLoop();
    return () => {
      cancelled = true;
      liveAsrRef.current = false;
      setAsrBusy(false);
    };
  }, [liveAsr, supportsDisplayMediaAsr, videoKey]); // eslint-disable-line react-hooks/exhaustive-deps

  const handleTogglePlay = useCallback(async () => {
    const res = await onCommand("toggle-play");
    if (res?.ok && res.player) {
      setPlaying(Boolean(res.player.playing));
      setCurrentSec(Math.max(0, Math.floor(res.player.currentTime || 0)));
    }
  }, [onCommand]);

  const handleCaptureBoard = useCallback(async () => {
    if (capturing) return;
    setCapturing(true);
    try {
      const res = await onCommand("capture-board-frame");
      if (res?.ok && res.frame) {
        setCapturedFrame(res.frame);
        if (typeof res.frame.seconds === "number") setCurrentSec(res.frame.seconds);
        setTab("ask");
      }
    } finally {
      setCapturing(false);
    }
  }, [capturing, onCommand]);

  const handleSeek = useCallback(
    async (seconds: number) => {
      await onCommand("seek", { seconds, verify: true, maxWaitMs: 10000 });
      setCurrentSec(Math.max(0, Math.floor(seconds)));
    },
    [onCommand],
  );

  // V2-P0 C2 & V2-P2: Respond to main-process shortcuts (Alt+S snap, Alt+Shift+S ROI crop, Alt+N note)
  useEffect(() => {
    if (!shortcutSignal) return;
    if (shortcutSignal.action === "capture-board-frame") {
      void handleCaptureBoard();
    } else if (shortcutSignal.action === "crop-board-frame") {
      void onCommand("capture-board-frame").then((res) => {
        if (res?.ok && res.frame?.dataUrl) {
          setCropTargetSec(res.frame.seconds ?? currentSecRef.current);
          setCropTargetUrl(res.frame.dataUrl);
        }
      });
    } else if (shortcutSignal.action === "focus-note") {
      setTab("notes");
    }
  }, [handleCaptureBoard, onCommand, shortcutSignal]);

  // Global shortcuts: Alt+P play/pause, Alt+S net-screen board capture, Alt+J/L seek, Alt+N note
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.defaultPrevented || !event.altKey || event.ctrlKey || event.metaKey) return;
      const target = event.target;
      if (
        target instanceof Element &&
        target.closest("input, textarea, select, [contenteditable='true'], [contenteditable='']")
      ) {
        return;
      }
      const code = event.code;
      const key = event.key.toLowerCase();
      if (code === "KeyP" || key === "p") {
        event.preventDefault();
        void handleTogglePlay();
      } else if (code === "KeyS" || key === "s") {
        event.preventDefault();
        void handleCaptureBoard();
      } else if (code === "KeyJ" || code === "KeyL") {
        event.preventDefault();
        const delta = (code === "KeyJ" ? -1 : 1) * (event.shiftKey ? 15 : 5);
        void onCommand("seek-delta", { delta });
      } else if (code === "KeyN") {
        event.preventDefault();
        setTab("notes");
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [handleCaptureBoard, handleTogglePlay, onCommand]);

  const getSurroundingContext = useCallback(
    (anchorSec: number, windowSec = 30): string => {
      const nearby = subtitles.filter((s) => Math.abs(s.seconds - anchorSec) <= windowSec);
      const pool = nearby.length > 0 ? nearby : subtitles.slice(-5);
      return pool.map((s) => `[${formatClock(s.seconds)}] ${s.text}`).join("\n");
    },
    [subtitles],
  );

  const handleStopStream = useCallback(() => {
    askAbortRef.current?.abort();
    askAbortRef.current = null;
    setAskBusy(false);
  }, []);

  const handleOpenCitation = useCallback(
    (citation: DualSourceCitation) => {
      const targetWs = citation.workspace_id || ctx?.workspace_id || "";
      if (!targetWs || !citation.material_id) return;
      if (video?.url) {
        void upsertLectureCheckpoint({
          canonical_url: video.url,
          title: ctx?.title || title || video.url,
          provider: activeProvider,
          episode: video.episode ?? 1,
          current_seconds: currentSecRef.current,
          workspace_id: ctx?.workspace_id || "",
          material_id: ctx?.material_id || "",
        });
      }
      router.push(
        `/learning/reading/${encodeURIComponent(targetWs)}?material=${encodeURIComponent(citation.material_id)}&locator=${citation.locator}`,
      );
    },
    [activeProvider, ctx?.material_id, ctx?.title, ctx?.workspace_id, router, title, video?.episode, video?.url],
  );

  const handleLinkWorkspace = useCallback(
    async (targetWorkspaceId: string) => {
      try {
        const current = await ensureStudyContext();
        const res = await linkSidecarToWorkspace(current.material_id, targetWorkspaceId);
        if (res.ok) {
          setCtx((prev) => (prev ? { ...prev, workspace_id: res.workspace_id } : prev));
          setStatusBanner(
            t("Linked lecture to workspace {{title}} for cross-material RAG.", {
              title: res.workspace_title || res.workspace_id,
            }),
          );
        }
      } catch {
        setStatusBanner(t("Could not link workspace right now."));
      }
    },
    [t], // eslint-disable-line react-hooks/exhaustive-deps
  );

  async function handleAskSubmit(customPrompt?: string) {
    const prompt = (customPrompt ?? askInput).trim();
    if ((!prompt && !capturedFrame) || askBusy) return;
    const reqEpisodeSeq = episodeSeqRef.current;
    const sec = capturedFrame?.seconds ?? currentSecRef.current;
    const frameData = capturedFrame;
    const finalPrompt = prompt || t("Explain the derivation and key concepts on this blackboard frame.");
    lastAskPromptRef.current = finalPrompt;
    setAskInput("");
    setCapturedFrame(null);
    setAskBusy(true);
    setStreamingSteps([]);
    const userMsg: SidecarAskMessage = {
      id: `u_${Date.now()}`,
      role: "user",
      content: finalPrompt,
      seconds: sec,
      frameUrl: frameData?.dataUrl,
    };
    const assistantId = `a_${Date.now() + 1}`;
    const historySnapshot = messagesRef.current
      .slice(-8)
      .map(({ role, content }) => ({ role, content: content.slice(0, 2000) }));
    const controller = new AbortController();
    askAbortRef.current = controller;

    try {
      const current = await ensureStudyContext();
      setMessages((prev) => [
        ...prev,
        userMsg,
        { id: assistantId, role: "assistant", content: "", seconds: sec, citations: [] },
      ]);
      const recentSubs = getSurroundingContext(sec, 45);
      let streamedText = "";
      let streamErr = "";
      const streamed = await streamBrowserSidecarAsk(
        {
          title: title || current.title || "Video Lecture",
          timestamp_seconds: sec,
          question: finalPrompt,
          history: historySnapshot,
          recent_subtitles: recentSubs,
          image_base64: frameData?.dataUrl || "",
          language: i18n.language || "zh",
          workspace_id: current.workspace_id,
          material_id: current.material_id,
          rag_mode: ragMode,
          include_cognition: true,
        },
        {
          signal: controller.signal,
          onStepsSnapshot: (steps) => {
            if (reqEpisodeSeq !== episodeSeqRef.current) return;
            setStreamingSteps(
              steps.map((s) => ({
                id: s.id,
                title: s.title,
                status: s.status,
                detail: s.detail,
              })),
            );
          },
          onCitations: (sources) => {
            if (reqEpisodeSeq !== episodeSeqRef.current) return;
            setMessages((prev) =>
              prev.map((m) => (m.id === assistantId ? { ...m, citations: sources } : m)),
            );
          },
          onDelta: (chunk) => {
            if (reqEpisodeSeq !== episodeSeqRef.current) return;
            streamedText += chunk;
            const snapshot = streamedText;
            setMessages((prev) =>
              prev.map((m) => (m.id === assistantId ? { ...m, content: snapshot } : m)),
            );
          },
          onError: (err) => {
            streamErr = err.message || "";
          },
        },
      );

      if (reqEpisodeSeq !== episodeSeqRef.current) return;

      if (!streamed) {
        // Fallback to non-streaming endpoint if SSE stream is unavailable
        const res = await askBrowserSidecarJson({
          title: title || current.title || "Video Lecture",
          timestamp_seconds: sec,
          question: finalPrompt,
          history: historySnapshot,
          recent_subtitles: recentSubs,
          image_base64: frameData?.dataUrl || "",
          language: i18n.language || "zh",
        });
        if (reqEpisodeSeq !== episodeSeqRef.current) return;
        if (res.ok) {
          const reply =
            res.answer ||
            t("Captured frame noted. Review key steps and turn it into a flashcard below.");
          setMessages((prev) =>
            prev.map((m) => (m.id === assistantId ? { ...m, content: reply } : m)),
          );
        } else {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantId
                ? {
                    ...m,
                    content: t(
                      "Could not analyze frame right now. Check your Vision/LLM model settings or save it as a timestamped note.",
                    ),
                  }
                : m,
            ),
          );
        }
      } else if (!streamedText.trim() && streamErr) {
        setMessages((prev) =>
          prev.map((m) => (m.id === assistantId ? { ...m, content: streamErr } : m)),
        );
      }
    } catch (caught) {
      if (reqEpisodeSeq !== episodeSeqRef.current) return;
      const aborted = caught instanceof Error && caught.name === "AbortError";
      if (!aborted) {
        setMessages((prev) =>
          prev.map((m) =>
            m.id === assistantId && !m.content.trim()
              ? {
                  ...m,
                  content: t("Connection interrupted while analyzing the blackboard frame."),
                }
              : m,
          ),
        );
      }
    } finally {
      if (askAbortRef.current === controller) askAbortRef.current = null;
      if (reqEpisodeSeq === episodeSeqRef.current) setAskBusy(false);
    }
  }

  // R77: 1-Click Blackboard Frame OCR + 30s Audio Context -> FSRS Card
  async function handleBlackboardToFsrsCard() {
    if (!capturedFrame || blackboardCardBusy) return;
    setBlackboardCardBusy(true);
    setStatusBanner("");
    const sec = capturedFrame.seconds ?? currentSec;
    const frameRef = capturedFrame;
    try {
      const current = await ensureStudyContext();
      const res = await captureBlackboardToCard({
        title: title || ctx?.title || "Video Lecture",
        source_url: video?.url || ctx?.canonical_url || "",
        provider: activeProvider,
        material_id: current.material_id,
        timestamp_seconds: sec,
        image_base64: frameRef.dataUrl || frameRef.base64,
        context_transcript: getSurroundingContext(sec, 30),
        save_to_fsrs: true,
        language: i18n.language || "zh",
      });
      if (res.ok) {
        void recordBetaEvent("lecture_blackboard_captured", {
          statusCode: "ok",
          meta: { surface: "reading" },
        });
        setNotes((prev) => [
          {
            id: `bb_${Date.now()}`,
            seconds: sec,
            text: res.extracted_ocr || res.card?.correct_answer || t("Blackboard snapshot at {{time}}", { time: formatClock(sec) }),
            frameUrl: frameRef.dataUrl,
            cardSaved: res.saved,
          },
          ...prev,
        ]);
        setCapturedFrame(null);
        setStatusBanner(
          res.message || t("Blackboard OCR extracted and saved to spaced review at {{time}}.", { time: formatClock(sec) }),
        );
      } else {
        void recordBetaEvent("lecture_blackboard_captured", {
          statusCode: "unavailable",
          meta: { surface: "reading" },
        });
        setStatusBanner(
          res.message || t("Bind a Vision model in Settings to OCR blackboard formulas directly."),
        );
      }
    } catch {
      void recordBetaEvent("lecture_blackboard_captured", {
        statusCode: "network_error",
        meta: { surface: "reading" },
      });
      setStatusBanner(t("Could not OCR blackboard frame right now."));
    } finally {
      setBlackboardCardBusy(false);
    }
  }

  // R77: Build BibiGPT-class Chapters & Concept Map Digest
  async function handleBuildDigest() {
    if (digestBusy) return;
    setDigestBusy(true);
    setStatusBanner("");
    try {
      const current = await ensureStudyContext();
      const res = await buildLectureDigest({
        title: title || current.title || "Video Lecture",
        provider: activeProvider,
        material_id: current.material_id,
        board_timestamps: keyframes.map((k) => k.timestamp),
        segments: subtitles.map((s) => ({
          start: s.seconds,
          text: s.text,
          source: s.source || "subtitle",
        })),
        raw_transcript: rawTranscript,
        blackboard_notes: notes.map((n) => ({
          timestamp_seconds: n.seconds,
          text: n.text,
        })),
        language: i18n.language || "zh",
        enhance_with_llm: true,
      });
      setDigest(res);
      if (res.chapters.length === 0) {
        setStatusBanner(
          t("No subtitles or transcript yet. Enable Live ASR, turn on CC, or paste SRT/VTT subtitles below."),
        );
      } else {
        setStatusBanner(
          t("Generated {{count}} time-anchored chapters and concept map.", {
            count: res.chapters.length,
          }),
        );
      }
    } catch {
      setStatusBanner(t("Could not build lecture digest right now."));
    } finally {
      setDigestBusy(false);
    }
  }

  // R77: Batch Generate FSRS Cards from Digest + Blackboard Notes
  async function handleBatchGenerateCards() {
    if (batchCardsBusy) return;
    setBatchCardsBusy(true);
    setStatusBanner("");
    try {
      const current = await ensureStudyContext();
      const res = await generateLectureFsrsCards({
        title: title || ctx?.title || "Video Lecture",
        source_url: video?.url || ctx?.canonical_url || "",
        provider: activeProvider,
        material_id: current.material_id,
        chapters: digest?.chapters || [],
        segments: subtitles.map((s) => ({ start: s.seconds, text: s.text })),
        raw_transcript: rawTranscript,
        blackboard_notes: notes.map((n) => ({ timestamp_seconds: n.seconds, text: n.text })),
        limit: 8,
        language: i18n.language || "zh",
        use_llm: true,
      });
      setCardPreviews(res.cards);
      setBatchCardsCount(null);
      if (!res.cards.length) setStatusBanner(t("No cards were generated. Check the transcript and model settings."));
    } catch {
      setStatusBanner(t("Could not generate review cards right now."));
    } finally {
      setBatchCardsBusy(false);
    }
  }

  async function acceptPreviewIds(draftIds: string[]) {
    if (batchCardsBusy || !draftIds.length) return;
    const sequence = episodeSeqRef.current;
    setBatchCardsBusy(true);
    try {
      const result = await batchDecideStagedCards(draftIds, "accept");
      if (episodeSeqRef.current !== sequence) return;
      setBatchCardsCount(result.count);
      setCardPreviews((prev) => prev.filter((c) => !draftIds.includes(c.draft_id)));
    } catch {
      if (episodeSeqRef.current === sequence) setStatusBanner(t("Could not save flashcard right now."));
    } finally {
      if (episodeSeqRef.current === sequence) setBatchCardsBusy(false);
    }
  }

  async function rejectPreviewIds(draftIds: string[]) {
    if (batchCardsBusy || !draftIds.length) return;
    const sequence = episodeSeqRef.current;
    setBatchCardsBusy(true);
    try {
      await batchDecideStagedCards(draftIds, "discard");
      if (episodeSeqRef.current !== sequence) return;
      setCardPreviews((prev) => prev.filter((c) => !draftIds.includes(c.draft_id)));
    } catch {
      if (episodeSeqRef.current === sequence) setStatusBanner(t("Could not dismiss cards right now."));
    } finally {
      if (episodeSeqRef.current === sequence) setBatchCardsBusy(false);
    }
  }

  async function runSingleFrameOcr(item: TimelineKeyframeItem) {
    if (!ctx?.material_id) return;
    const src = item.full_image_url || item.image_url;
    if (!src) return;
    try {
      const dataUrl = await fetchKeyframeAsDataUrl(src);
      if (!dataUrl) return;
      const ocrRes = await captureBlackboardToCard({
        title: title || ctx.title || "Video Lecture",
        source_url: video?.url || ctx.canonical_url || "",
        provider: activeProvider,
        material_id: ctx.material_id,
        timestamp_seconds: Math.floor(item.timestamp),
        image_base64: dataUrl,
        context_transcript: getSurroundingContext(item.timestamp, 30),
        save_to_fsrs: false,
        language: i18n.language || "zh",
      });
      if (ocrRes.ok && ocrRes.extracted_ocr) {
        const updated = await patchMaterialKeyframe(ctx.material_id, item.id, {
          ocr_text: ocrRes.extracted_ocr,
        });
        if (updated.length > 0) setKeyframes(updated);
      }
    } catch {
      // Non-fatal on-demand OCR
    }
  }

  async function handleBatchOcrFrames(items: TimelineKeyframeItem[]) {
    if (batchOcrBusy || !items.length) return;
    setBatchOcrBusy(true);
    try {
      for (const item of items) {
        await runSingleFrameOcr(item);
      }
      setStatusBanner(t("Completed OCR on {{count}} board frames.", { count: items.length }));
    } finally {
      setBatchOcrBusy(false);
    }
  }

  // R77: Save Lecture Digest & Timestamped Transcript to Reading Library (RAG)
  async function handleSaveToLibrary() {
    if (libraryBusy) return;
    setLibraryBusy(true);
    setStatusBanner("");
    try {
      const current = await ensureStudyContext();
      const res = await saveLectureToLibrary({
        title: title || ctx?.title || "Video Lecture",
        source_url: video?.url || ctx?.canonical_url || "",
        provider: activeProvider,
        workspace_id: current.workspace_id,
        source_material_id: current.material_id,
        chapters: digest?.chapters || [],
        segments: subtitles.map((s) => ({ start: s.seconds, text: s.text })),
        raw_transcript: rawTranscript,
        blackboard_notes: notes.map((n) => ({ timestamp_seconds: n.seconds, text: n.text })),
        concept_map: digest?.concept_map || null,
        language: i18n.language || "zh",
      });
      if (res.ok) {
        setSavedLibraryHref(res.read_href);
        setStatusBanner(
          t("Saved timestamped lecture guide into your Reading Library for cross-material RAG."),
        );
      }
    } catch {
      setStatusBanner(t("Could not save lecture guide to library right now."));
    } finally {
      setLibraryBusy(false);
    }
  }

  async function handleAddNote() {
    const clean = noteInput.trim();
    if (!clean && !capturedFrame) return;
    try {
      await ensureStudyContext();
    } catch {
      setStatusBanner(t("Could not save the lecture note."));
      return;
    }
    const sec = capturedFrame?.seconds ?? currentSec;
    setNotes((prev) => [
      {
        id: `n_${Date.now()}`,
        seconds: sec,
        text: clean || t("Blackboard snapshot at {{time}}", { time: formatClock(sec) }),
        frameUrl: capturedFrame?.dataUrl,
      },
      ...prev,
    ]);
    setNoteInput("");
    setCapturedFrame(null);
    setTab("notes");
  }

  async function handleSaveToFsrs(noteId: string, text: string, seconds: number, frameUrl?: string) {
    if (cardBusyId) return;
    setCardBusyId(noteId);
    setStatusBanner("");
    try {
      const current = await ensureStudyContext();
      await convertAnnotationToCard({
        quote: text,
        material_id: current.material_id,
        material_title: ctx?.title || title || "Video Lecture",
        timestamp_seconds: seconds,
        source_kind: "video",
        image_url: frameUrl || "",
        language: i18n.language || "zh",
      });
      setNotes((prev) => prev.map((n) => (n.id === noteId ? { ...n, cardSaved: true } : n)));
      setStatusBanner(t("Saved as spaced-review flashcard at {{time}}.", { time: formatClock(seconds) }));
    } catch {
      setStatusBanner(t("Could not save flashcard right now."));
    } finally {
      setCardBusyId(null);
    }
  }

  const providerLabel = t(PROVIDER_BADGE_KEY[activeProvider] || "Lecture Platform Local");
  const headerTitle =
    ctx?.provider === "bilibili"
      ? `${t("Lecture Platform Bilibili")} P${ctx.episode} · ${ctx.title}`
      : `${providerLabel} · ${ctx?.title || title || t("In-Place Study Workbench")}`;

  return (
    <aside
      data-testid="browser-study-sidecar"
      className="flex h-full w-[395px] shrink-0 flex-col border-l border-[var(--border)] bg-[var(--background)] xl:w-[440px]"
    >
      {/* Top Sidecar Bar */}
      <div className="flex items-center justify-between gap-2 border-b border-[var(--border)] px-3 py-2">
        <div className="min-w-0 flex-1">
          <p className="truncate text-xs font-semibold text-[var(--foreground)]">{headerTitle}</p>
          <p className="text-[10.5px] text-[var(--muted-foreground)] tabular-nums">
            {formatClock(currentSec)} · Alt+P / Alt+S
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-1">
          <button
            type="button"
            aria-label={t("Play / Pause (Alt+P)")}
            onClick={() => void handleTogglePlay()}
            className="inline-flex size-7 items-center justify-center rounded-lg border border-border text-[var(--foreground)] hover:bg-[var(--muted)]"
          >
            {playing ? <Pause size={13} /> : <Play size={13} />}
          </button>
          <button
            type="button"
            data-testid="sidecar-live-asr-btn"
            disabled={!video}
            onClick={() => setLiveAsr((prev) => !prev)}
            aria-pressed={liveAsr}
            aria-label={t("Live tab-audio transcription")}
            className={`inline-flex h-7 items-center gap-1 rounded-lg border px-2 text-[11px] font-medium transition disabled:opacity-40 ${
              liveAsr
                ? "border-rose-500/40 bg-rose-500/12 text-rose-600 dark:text-rose-300"
                : "border-border bg-secondary/45 text-[var(--foreground)] hover:bg-[var(--muted)]"
            }`}
          >
            {liveAsr ? (
              <MicOff size={12} className={asrBusy || wavAsr.busy ? "animate-pulse" : ""} />
            ) : (
              <Mic size={12} />
            )}
            <span>{liveAsr ? t("Stop ASR") : t("Live ASR")}</span>
          </button>
          <button
            type="button"
            data-testid="sidecar-capture-board-btn"
            disabled={capturing || !video}
            onClick={() => void handleCaptureBoard()}
            className="inline-flex h-7 items-center gap-1 rounded-lg bg-primary/12 px-2 text-[11px] font-medium text-[var(--primary)] hover:bg-primary/18 disabled:opacity-40"
          >
            {capturing ? <Loader2 size={12} className="animate-spin" /> : <Camera size={12} />}
            <span>{t("Capture board")}</span>
          </button>
          <button
            type="button"
            data-testid="sidecar-immersive-toggle"
            onClick={onCollapseImmersive}
            aria-label={t("Expand full video view")}
            className="inline-flex size-7 items-center justify-center rounded-lg text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
          >
            <X size={14} />
          </button>
        </div>
      </div>

      {/* Mode Tabs */}
      <div className="grid grid-cols-5 gap-1 border-b border-[var(--border)] p-1.5 text-[11px]">
        {(
          [
            { id: "ask", icon: MessageSquare, label: t("Ask board") },
            { id: "boards", icon: Images, label: t("Boards ({{count}})", { count: keyframes.length }) },
            { id: "digest", icon: Network, label: t("Digest") },
            { id: "notes", icon: NotebookPen, label: t("Notes ({{count}})", { count: notes.length }) },
            { id: "subtitles", icon: Clock, label: t("Subtitles ({{count}})", { count: subtitles.length }) },
          ] as const
        ).map((item) => {
          const Icon = item.icon;
          const active = tab === item.id;
          return (
            <button
              key={item.id}
              type="button"
              data-testid={`sidecar-tab-${item.id}`}
              onClick={() => setTab(item.id)}
              className={`inline-flex items-center justify-center gap-1 rounded-lg px-1.5 py-1.5 font-medium transition ${
                active
                  ? "bg-primary/12 text-[var(--primary)]"
                  : "text-[var(--muted-foreground)] hover:bg-[var(--muted)]"
              }`}
            >
              <Icon size={12} aria-hidden="true" />
              <span className="truncate">{item.label}</span>
            </button>
          );
        })}
      </div>

      {/* D-VID-1: Tier 1 single-tab default & opt-in Tier 2 loopback fallback strip */}
      {(liveAsr || wavAsr.silentStreamWarning) && supportsDisplayMediaAsr && (
        <div
          data-testid="sidecar-audio-tier-strip"
          className="space-y-1 border-b border-[var(--border)] bg-[var(--card)] px-3 py-1.5 text-[11px]"
        >
          <div className="flex items-center justify-between gap-2">
            <span className="font-medium text-[var(--foreground)]">
              {wavAsr.captureTier === "tier2_loopback"
                ? t("Audio source: System loopback")
                : t("Audio source: Single lecture tab")}
            </span>
            <label className="inline-flex cursor-pointer items-center gap-1.5 text-[10.5px] text-[var(--muted-foreground)]">
              <input
                type="checkbox"
                data-testid="sidecar-loopback-optin"
                checked={allowLoopbackAsr}
                onChange={(e) => setAllowLoopbackAsr(e.target.checked)}
              />
              <span>{t("System loopback fallback")}</span>
            </label>
          </div>
          {allowLoopbackAsr && (
            <p className="rounded-md border border-[var(--warning)] bg-[var(--warning-surface)] px-2 py-1 text-[10.5px] text-[var(--warning-foreground)]">
              {t("System loopback captures all desktop audio (including notifications and music) while Live ASR is active.")}
            </p>
          )}
          {wavAsr.silentStreamWarning && !allowLoopbackAsr && (
            <p className="rounded-md border border-[var(--warning)] bg-[var(--warning-surface)] px-2 py-1 text-[10.5px] text-[var(--warning-foreground)]">
              {t("No audio signal detected while playing — unmute the player or opt into System loopback fallback above.")}
            </p>
          )}
        </div>
      )}

      {statusBanner && (
        <div
          role="status"
          data-testid="sidecar-status-banner"
          className="border-b border-emerald-500/20 bg-emerald-500/8 px-3 py-1.5 text-[11px] text-emerald-700 dark:text-emerald-300"
        >
          {statusBanner}
        </div>
      )}

      {/* Body */}
      <div className="min-h-0 flex-1 overflow-y-auto p-3">
        {tab === "ask" && (
          <SidecarAskPanel
            messages={messages}
            streamingSteps={streamingSteps}
            streamingActive={askBusy}
            ragMode={ragMode}
            onChangeRagMode={setRagMode}
            workspaces={workspaces}
            linkedWorkspaceId={ctx?.workspace_id}
            onLinkWorkspace={handleLinkWorkspace}
            hasVideo={Boolean(video)}
            cardBusyId={cardBusyId}
            currentSec={currentSec}
            onStopStream={handleStopStream}
            onRetryLastAsk={() => {
              if (lastAskPromptRef.current) void handleAskSubmit(lastAskPromptRef.current);
            }}
            onSeek={handleSeek}
            onOpenCitation={handleOpenCitation}
            onSaveToFsrs={handleSaveToFsrs}
            onCaptureBoard={handleCaptureBoard}
            onOpenDigestTab={() => setTab("digest")}
          />
        )}

        {tab === "boards" && (
          <LectureTimelineView
            keyframes={keyframes}
            autoBoardEnabled={autoBoardEnabled}
            autoOcrPinnedEnabled={autoOcrPinnedEnabled}
            onToggleAutoBoard={(next) => {
              setAutoBoardEnabled(next);
              void onCommand("set-auto-board", { enabled: next });
            }}
            onToggleAutoOcrPinned={setAutoOcrPinnedEnabled}
            onSeek={handleSeek}
            onTogglePin={async (item) => {
              if (!ctx?.material_id) return;
              const nextPinned = !item.pinned;
              const updated = await patchMaterialKeyframe(ctx.material_id, item.id, {
                pinned: nextPinned,
              });
              if (updated.length > 0) setKeyframes(updated);
              if (nextPinned && autoOcrPinnedEnabled && !item.ocr_text) {
                void runSingleFrameOcr(item);
              }
            }}
            onDeleteFrame={async (item) => {
              if (!ctx?.material_id) return;
              const updated = await patchMaterialKeyframe(ctx.material_id, item.id, {
                deleted: true,
              });
              setKeyframes(updated);
            }}
            onSaveCaption={async (item, caption) => {
              if (!ctx?.material_id) return;
              const updated = await patchMaterialKeyframe(ctx.material_id, item.id, { caption });
              if (updated.length > 0) setKeyframes(updated);
            }}
            onAskFrame={(item) => {
              const src = item.full_image_url || item.image_url;
              if (src) {
                setCapturedFrame({
                  base64: "",
                  mimeType: "image/jpeg",
                  dataUrl: apiUrl(src),
                  seconds: Math.floor(item.timestamp),
                });
              }
              setTab("ask");
            }}
            onCropFrame={(item) => {
              const src = item.full_image_url || item.image_url;
              if (src) {
                setCropTargetSec(Math.floor(item.timestamp));
                setCropTargetUrl(apiUrl(src));
              }
            }}
            onBatchOcrFrames={handleBatchOcrFrames}
            batchOcrBusy={batchOcrBusy}
          />
        )}

        {tab === "digest" && (
          <div data-testid="sidecar-digest-panel" className="space-y-3 text-xs">
            {/* Action Bar */}
            <div className="rounded-xl border border-border bg-[var(--card)] p-2.5 space-y-2">
              <div className="flex flex-wrap items-center gap-1.5">
                <button
                  type="button"
                  data-testid="sidecar-build-digest-btn"
                  disabled={digestBusy}
                  onClick={() => void handleBuildDigest()}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--primary)] px-2.5 py-1.5 text-[11px] font-semibold text-[var(--primary-foreground)] hover:opacity-95 disabled:opacity-45"
                >
                  {digestBusy ? (
                    <Loader2 size={12} className="animate-spin" />
                  ) : (
                    <Sparkles size={12} />
                  )}
                  <span>{t("Generate Chapters & Map")}</span>
                </button>
                <button
                  type="button"
                  data-testid="sidecar-toggle-import-btn"
                  onClick={() => setShowImportBox((prev) => !prev)}
                  className="inline-flex items-center gap-1 rounded-lg border border-border px-2 py-1.5 text-[11px] font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
                >
                  <FileText size={11} />
                  <span>{t("Paste SRT / Transcript")}</span>
                </button>
              </div>

              {showImportBox && (
                <div className="space-y-1.5 pt-1">
                  <textarea
                    data-testid="sidecar-transcript-textarea"
                    rows={4}
                    value={rawTranscript}
                    onChange={(e) => setRawTranscript(e.target.value)}
                    placeholder={t(
                      "Paste SRT, WebVTT, [mm:ss] timestamps, or lecture notes here...",
                    )}
                    className="w-full rounded-lg border border-border bg-[var(--background)] p-2 text-[11px] outline-none focus:border-primary"
                  />
                </div>
              )}

              {/* Downstream Knowledge Actions: Batch FSRS + Reading Library RAG */}
              <div className="flex flex-wrap items-center gap-1.5 border-t border-border/60 pt-2">
                <button
                  type="button"
                  data-testid="sidecar-batch-fsrs-btn"
                  disabled={batchCardsBusy}
                  onClick={() => void handleBatchGenerateCards()}
                  className="inline-flex items-center gap-1 rounded-lg border border-primary/30 bg-primary/10 px-2.5 py-1 text-[11px] font-medium text-[var(--primary)] hover:bg-primary/15 disabled:opacity-45"
                >
                  {batchCardsBusy ? (
                    <Loader2 size={11} className="animate-spin" />
                  ) : (
                    <Layers size={11} />
                  )}
                  <span>{t("Batch review cards")}</span>
                </button>
                <button
                  type="button"
                  data-testid="sidecar-save-library-btn"
                  disabled={libraryBusy}
                  onClick={() => void handleSaveToLibrary()}
                  className="inline-flex items-center gap-1 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1 text-[11px] font-medium text-emerald-700 hover:bg-emerald-500/15 disabled:opacity-45 dark:text-emerald-300"
                >
                  {libraryBusy ? (
                    <Loader2 size={11} className="animate-spin" />
                  ) : (
                    <BookMarked size={11} />
                  )}
                  <span>{t("Save to Library (RAG)")}</span>
                </button>
              </div>

              {cardPreviews.length > 0 && (
                <CardStagingPreview
                  cards={cardPreviews}
                  busy={batchCardsBusy}
                  onAcceptIds={acceptPreviewIds}
                  onRejectIds={rejectPreviewIds}
                />
              )}

              {(batchCardsCount !== null && batchCardsCount > 0) || savedLibraryHref ? (
                <div className="flex flex-wrap items-center gap-3 pt-0.5 text-[11px]">
                  {batchCardsCount !== null && batchCardsCount > 0 && (
                    <Link
                      href="/learning/practice"
                      className="inline-flex items-center gap-1 font-medium text-[var(--primary)] hover:underline"
                    >
                      <CheckCircle2 size={11} />
                      <span>
                        {t("Review {{count}} cards in Practice", { count: batchCardsCount })}
                      </span>
                    </Link>
                  )}
                  {savedLibraryHref && (
                    <Link
                      href={savedLibraryHref}
                      className="inline-flex items-center gap-1 font-medium text-emerald-700 hover:underline dark:text-emerald-300"
                    >
                      <BookMarked size={11} />
                      <span>{t("Open in Reading Library")}</span>
                    </Link>
                  )}
                </div>
              ) : null}
            </div>

            {/* Digest Results */}
            {digest ? <LectureDigest digest={digest} onSeek={handleSeek} /> : (
              <div className="rounded-xl border border-dashed border-border p-3 text-[var(--muted-foreground)] leading-relaxed">
                {t(
                  "Collect subtitles passively, turn on Live ASR, or paste SRT/VTT captions above, then click Generate Chapters & Map to build a clickable lecture outline, concept map, and spaced review deck.",
                )}
              </div>
            )}
          </div>
        )}

        {tab === "notes" && (
          <LectureNotes notes={notes} cardBusyId={cardBusyId} onSeek={handleSeek} onSave={handleSaveToFsrs} />
        )}

        {tab === "subtitles" && (
          <LectureSubtitles subtitles={subtitles} onSeek={handleSeek} onSave={handleSaveToFsrs} />
        )}
      </div>

      {/* Bottom Composer */}
      <div className="shrink-0 border-t border-[var(--border)] bg-[var(--card)] p-2.5">
        {capturedFrame && (
          <div className="mb-2 flex items-center gap-2 rounded-lg border border-primary/25 bg-primary/8 p-1.5">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={capturedFrame.dataUrl}
              alt={t("Captured blackboard")}
              className="h-9 w-16 shrink-0 rounded object-cover"
            />
            <span className="min-w-0 flex-1 truncate text-[11px] font-medium text-[var(--primary)]">
              {t("Blackboard {{time}}", {
                time: formatClock(capturedFrame.seconds ?? currentSec),
              })}
            </span>
            <button
              type="button"
              data-testid="sidecar-blackboard-to-card-btn"
              disabled={blackboardCardBusy}
              onClick={() => void handleBlackboardToFsrsCard()}
              className="inline-flex shrink-0 items-center gap-1 rounded-md bg-[var(--primary)] px-2 py-1 text-[10.5px] font-semibold text-[var(--primary-foreground)] hover:opacity-95 disabled:opacity-45"
            >
              {blackboardCardBusy ? (
                <Loader2 size={10} className="animate-spin" />
              ) : (
                <Sparkles size={10} />
              )}
              <span>{t("OCR -> spaced review")}</span>
            </button>
            <button
              type="button"
              aria-label={t("Crop blackboard region")}
              onClick={() => {
                setCropTargetSec(capturedFrame.seconds ?? currentSec);
                setCropTargetUrl(capturedFrame.dataUrl);
              }}
              className="rounded p-1 text-[var(--muted-foreground)] hover:bg-[var(--muted)]"
            >
              <Crop size={12} />
            </button>
            <button
              type="button"
              aria-label={t("Remove attachment")}
              onClick={() => setCapturedFrame(null)}
              className="rounded p-1 text-[var(--muted-foreground)] hover:bg-[var(--muted)]"
            >
              <X size={12} />
            </button>
          </div>
        )}
        <div className="flex items-end gap-1.5">
          <textarea
            rows={2}
            value={tab === "notes" ? noteInput : askInput}
            onChange={(e) =>
              tab === "notes" ? setNoteInput(e.target.value) : setAskInput(e.target.value)
            }
            onKeyDown={(e) => {
              if (isImeComposing(e)) return;
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                if (tab === "notes") handleAddNote();
                else void handleAskSubmit();
              }
            }}
            placeholder={
              tab === "notes"
                ? t("Record a timestamped note...")
                : t("Ask about the blackboard or concept...")
            }
            className="min-w-0 flex-1 resize-none rounded-lg border border-border bg-[var(--background)] px-2.5 py-1.5 text-xs outline-none focus:border-primary"
          />
          <button
            type="button"
            disabled={askBusy}
            onClick={() => (tab === "notes" ? handleAddNote() : void handleAskSubmit())}
            className="inline-flex h-8 shrink-0 items-center justify-center rounded-lg bg-[var(--primary)] px-2.5 text-xs font-semibold text-[var(--primary-foreground)] hover:opacity-95 disabled:opacity-45"
          >
            {askBusy ? <Loader2 size={13} className="animate-spin" /> : <Send size={13} />}
          </button>
        </div>
      </div>

      {cropTargetUrl && (
        <BoardRegionCropModal
          open
          imageDataUrl={cropTargetUrl}
          onClose={() => setCropTargetUrl(null)}
          onConfirm={(croppedDataUrl) => {
            const b64 = croppedDataUrl.includes(",") ? croppedDataUrl.split(",", 2)[1] : croppedDataUrl;
            setCapturedFrame({
              base64: b64,
              mimeType: "image/jpeg",
              dataUrl: croppedDataUrl,
              seconds: cropTargetSec,
            });
            setCropTargetUrl(null);
            setTab("ask");
          }}
        />
      )}
    </aside>
  );
}
