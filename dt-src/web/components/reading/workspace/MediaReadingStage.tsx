"use client";

import {
  BookOpen,
  Camera,
  Captions,
  ChevronDown,
  ChevronUp,
  ChevronsDown,
  ExternalLink,
  FileAudio,
  FileText,
  Film,
  Gauge,
  ListChecks,
  Maximize2,
  Minimize2,
  Minus,
  Pencil,
  Play,
  Plus,
  RotateCw,
  Search,
  Sparkles,
  Square,
  StickyNote,
  Trash2,
  X,
} from "lucide-react";
import dynamic from "next/dynamic";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import Link from "next/link";
import {
  type AnnotationItem,
  type UnitReference,
  getReadingPosition,
  rawMaterialUrl,
  saveReadingPosition,
} from "@/lib/reading-api";
import {
  type ReadingMediaController,
  html5ReadingController,
} from "@/lib/reading-media-controller";
import { WATCHING_PLAYBACK_RATES } from "@/lib/video-player-controller";
import { mediaTimeFromHref } from "@/lib/reading-media-citations";
import {
  READER_ACTION_EVENT,
  type ReaderActionPayload,
} from "@/lib/reading-reader-action";
import { setReadingViewport } from "@/lib/reading-turn-state";
import Tooltip from "@/shared/ui/Tooltip";
import { browserStorage } from "@/shared/storage";
import { useReading } from "@/context/ReadingContext";
import {
  bilibiliEpisodeUrl,
  bilibiliVideoIdAndPart,
  youtubeEntryTime,
  youtubeVideoId,
} from "@/lib/reading-video-sources";
import {
  getSubtitleCueDetail,
  getVideoSeries,
  openVideoStudy,
  type ReadingLibraryMaterial,
  type SubtitleCueDetail,
  type VideoSeries,
} from "@/lib/reading-workspace-api";
import { videoStudyRoute } from "@/lib/learning-routes";
import {
  detectVideoHighDensityHints,
  sanitizeSttText,
} from "@/lib/video-segment-hints";
import {
  createTranscriptSearchIndex,
  stepTranscriptMatch,
  transcriptMatchIndexesFromIndex,
} from "@/lib/transcript-search";
import {
  ESTIMATED_CUE_HEIGHT,
  VIRTUALIZE_THRESHOLD,
  centeredScrollTopForIndex,
  computeTranscriptWindow,
  findTimedLocatorAtTime,
} from "@/lib/transcript-virtual";
import { transcriptFollowScrollTop } from "@/lib/transcript-follow";
import { TranscriptCueRow } from "./media/TranscriptCueRow";
import { useMediaPlaybackClock } from "./media/useMediaPlaybackClock";
import { YouTubeReadingPlayer } from "./YouTubeReadingPlayer";
import { formatMediaTime, timeFromSourceHref } from "@/lib/reading-media-time";
import { READER_ASK_EVENT } from "@/components/reading/ReaderPane";
import { useReadingStudioCopy } from "@/hooks/useReadingStudioCopy";
import type { TranscriptRow } from "./types";
import { SLIDE_FILMSTRIP_COPY } from "./slide-filmstrip-copy";
import { browserRoute } from "@/lib/learning-browser";
import { useVideoLearningText } from "@/hooks/useVideoLearningText";
import { readVideoAutoPauseOnNote } from "@/lib/video-study-prefs";
import {
  captureVideoFrame,
  VIDEO_FREEZE_FRAME_EVENT,
} from "@/lib/video-frame-capture";
import {
  buildIllustratedArticlePrompt,
  buildKeyframeFreezeFrameFromDataUrl,
  fetchKeyframeFreezeFrame,
  fetchVideoKeyframes,
  resolveKeyframeImageUrl,
  saveCapturedVideoKeyframe,
  type VideoKeyframeItem,
} from "@/lib/video-keyframes-api";

// V2-P1 §1.3: Code-split all non-initial heavy tabs & popovers to reduce /learning/reading/... first-load JS
const VideoCourseTools = dynamic(
  () => import("./VideoCourseTools").then((m) => m.VideoCourseTools),
  { ssr: false },
);
const VideoClipActions = dynamic(
  () => import("./VideoClipActions").then((m) => m.VideoClipActions),
  { ssr: false },
);
const VideoStudyResults = dynamic(
  () => import("./VideoStudyResults").then((m) => m.VideoStudyResults),
  { ssr: false },
);
const VideoLearningTools = dynamic(
  () => import("./VideoLearningTools").then((m) => m.VideoLearningTools),
  { ssr: false },
);
const SubtitleCuePanel = dynamic(
  () => import("./SubtitleCuePanel").then((m) => m.SubtitleCuePanel),
  { ssr: false },
);
const VideoSlideFilmstrip = dynamic(
  () => import("./VideoSlideFilmstrip").then((m) => m.VideoSlideFilmstrip),
  { ssr: false },
);

export type MediaWorkbenchTab = "transcript" | "slides" | "sources" | "notes" | "ai";

const MEDIA_PLAYER_HEIGHT_KEY = "dt.media.playerHeight";
const MEDIA_PLAYER_DEFAULT_HEIGHT = 420;
const MEDIA_PLAYER_MIN_HEIGHT = 220;
const MEDIA_PLAYER_MAX_HEIGHT = 680;
const MEDIA_PLAYER_HEIGHT_STEP = 60;

function clampMediaPlayerHeight(value: number): number {
  if (!Number.isFinite(value)) return MEDIA_PLAYER_DEFAULT_HEIGHT;
  return Math.round(
    Math.min(MEDIA_PLAYER_MAX_HEIGHT, Math.max(MEDIA_PLAYER_MIN_HEIGHT, value)),
  );
}

function readStoredMediaPlayerHeight(): number {
  const raw = browserStorage.readRaw("local", MEDIA_PLAYER_HEIGHT_KEY);
  if (!raw) return MEDIA_PLAYER_DEFAULT_HEIGHT;
  return clampMediaPlayerHeight(Number(raw));
}

export function MediaReadingStage({
  material,
  title,
  refs,
  transcript,
  transcriptUnavailable,
  chaptersOnly,
  activeLocator,
  onLocatorChange,
  revision,
  onRefresh,
  workspaceId,
  linkedSessionIds,
  transcriptProgress,
  ensureTranscriptRange,
  subtitleEditable = true,
  onSubtitleCueSaved,
  onNavigateEpisode,
}: {
  material: ReadingLibraryMaterial;
  title: string;
  refs: UnitReference[];
  transcript: TranscriptRow[];
  transcriptUnavailable: boolean;
  chaptersOnly: boolean;
  activeLocator: number;
  onLocatorChange: (locator: number) => void;
  revision: number;
  onRefresh: () => Promise<unknown>;
  workspaceId?: string;
  linkedSessionIds?: string[];
  transcriptProgress?: { loaded: number; total: number; loadingMore: boolean };
  ensureTranscriptRange?: (firstLocator: number, count?: number) => unknown;
  subtitleEditable?: boolean;
  onSubtitleCueSaved?: (saved: SubtitleCueDetail) => void;
  onNavigateEpisode?: (href: string) => void;
}) {
  const { t, i18n } = useTranslation();
  const videoText = useVideoLearningText();
  const studioCopy = useReadingStudioCopy();
  const browserPositionApplied = useRef(false);
  const [playerAttempt, setPlayerAttempt] = useState(0);
  const [activeTab, setActiveTab] = useState<MediaWorkbenchTab>("transcript");
  const [playbackRate, setPlaybackRate] = useState<number>(1);
  const { annotations, saveMark, removeMark } = useReading();
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const playerBoxRef = useRef<HTMLDivElement | null>(null);
  const controllerRef = useRef<ReadingMediaController | null>(null);
  const scrollStageRef = useRef<HTMLDivElement | null>(null);
  const mediaStageRef = useRef<HTMLDivElement | null>(null);
  const transcriptListRef = useRef<HTMLDivElement | null>(null);
  const programmaticScrollRef = useRef(false);
  const programmaticScrollTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const listScrollFrame = useRef<number | null>(null);
  const reviewReturnRef = useRef<{
    element: HTMLElement | null;
    scrollTop: number;
    scrollLeft: number;
  } | null>(null);
  const [listScrollTop, setListScrollTop] = useState(0);
  const [listViewportHeight, setListViewportHeight] = useState(380);
  const onLocatorChangeRef = useRef(onLocatorChange);
  const activeLocatorRef = useRef(activeLocator);
  const playbackLocatorRef = useRef(0);
  const stateRef = useRef({ time: 0, duration: 0 });
  const lastSavedRef = useRef(-1);
  const hydrated = useRef(false);
  const resumePoint = useRef<number | null>(null);
  const pendingSeek = useRef<number | null>(null);
  const [reviewOrigin, setReviewOrigin] = useState<number | null>(null);
  const [citationNotice, setCitationNotice] = useState("");
  const keyframeFetchAbortRef = useRef<AbortController | null>(null);
  const writeQueue = useRef(Promise.resolve());
  const refsLive = useRef(refs);
  refsLive.current = refs;
  const youtubeId = youtubeVideoId(material.source_url);
  const biliParts = useMemo(
    () => bilibiliVideoIdAndPart(material.source_url),
    [material.source_url],
  );
  const remoteSidecarLecture =
    Boolean(material.source_url) &&
    !youtubeId &&
    (material.source_kind === "bilibili" ||
      Boolean(biliParts) ||
      material.material_id.startsWith("bili_") ||
      material.material_id.startsWith("lec_"));
  const archived = false;
  const sourceEntryTime = youtubeEntryTime(material.source_url);
  const { time, duration, setTime, sample } = useMediaPlaybackClock(material.duration_seconds || 0);
  const [startSeconds, setStartSeconds] = useState(sourceEntryTime);
  const [readyMaterialId, setReadyMaterialId] = useState<string | null>(null);
  const positionReady = readyMaterialId === material.material_id;
  const [playerError, setPlayerError] = useState("");
  const [followTranscript, setFollowTranscript] = useState(true);
  const [slideKeyframes, setSlideKeyframes] = useState<VideoKeyframeItem[]>([]);
  const [canExtractLocalSlides, setCanExtractLocalSlides] = useState(false);
  const [highlightedSlideId, setHighlightedSlideId] = useState<string | null>(null);
  const [topSeries, setTopSeries] = useState<VideoSeries | null>(null);
  const [switchingEpisodeId, setSwitchingEpisodeId] = useState<string | null>(null);

  useEffect(() => {
    if (material.render_mode === "audio") return;
    const ctrl = new AbortController();
    void fetchVideoKeyframes(material.material_id, ctrl.signal)
      .then((res) => {
        if (!ctrl.signal.aborted) {
          setSlideKeyframes(res.items ?? []);
          setCanExtractLocalSlides(Boolean(res.can_extract_local_video));
        }
      })
      .catch(() => {});
    return () => ctrl.abort();
  }, [material.material_id, material.render_mode]);

  useEffect(() => {
    if (!youtubeId && !biliParts) {
      setTopSeries(null);
      return;
    }
    const ctrl = new AbortController();
    const listParam =
      typeof window !== "undefined"
        ? new URLSearchParams(window.location.search).get("list") || ""
        : "";
    void getVideoSeries(material.material_id, listParam, false, ctrl.signal)
      .then((res) => {
        if (!ctrl.signal.aborted) {
          setTopSeries(res);
        }
      })
      .catch(() => {
        if (!ctrl.signal.aborted) setTopSeries(null);
      });
    return () => ctrl.abort();
  }, [biliParts, material.material_id, youtubeId]);
  const [transcriptQuery, setTranscriptQuery] = useState("");
  const [selectedTranscriptMatch, setSelectedTranscriptMatch] = useState(-1);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [playerHeight, setPlayerHeight] = useState<number>(() =>
    readStoredMediaPlayerHeight(),
  );
  const playerResizeDragRef = useRef<{
    pointerId: number;
    startY: number;
    startHeight: number;
  } | null>(null);
  const hasVideoPlayer =
    (material.source_kind === "youtube" && Boolean(youtubeId)) ||
    (!remoteSidecarLecture && material.render_mode !== "audio");
  const updatePlayerHeight = useCallback((nextHeight: number) => {
    const clamped = clampMediaPlayerHeight(nextHeight);
    setPlayerHeight(clamped);
    browserStorage.writeRaw("local", MEDIA_PLAYER_HEIGHT_KEY, String(clamped));
  }, []);
  const playerZoomPercent = Math.round(
    (playerHeight / MEDIA_PLAYER_DEFAULT_HEIGHT) * 100,
  );
  const playerMaxWidth = Math.round(playerHeight * (16 / 9));
  const [noteDraft, setNoteDraft] = useState("");
  const [noteSaving, setNoteSaving] = useState(false);
  const [noteError, setNoteError] = useState("");
  const [autoPausedByNote, setAutoPausedByNote] = useState(false);
  const noteRevision = useRef(0);
  const noteTarget = useRef<{
    materialId: string;
    locator: number;
    quote: string;
    seconds: number;
    annotation?: AnnotationItem;
  } | null>(null);
  const [editingNoteId, setEditingNoteId] = useState("");
  const [noteEditorOpen, setNoteEditorOpen] = useState(false);
  const [cuePanel, setCuePanel] = useState<{
    locator: number;
    mode: "edit" | "history";
  } | null>(null);
  const [replayBanner, setReplayBanner] = useState<{
    locator: number;
    startSeconds: number;
    hasEnd: boolean;
  } | null>(null);
  const replayAbortRef = useRef<AbortController | null>(null);
  const replayStateRef = useRef<{
    locator: number;
    startSeconds: number;
    endSeconds: number | null;
    originTime: number;
    originLocator: number;
  } | null>(null);
  const [localCueState, setLocalCueState] = useState<{
    materialId: string;
    revision: number;
    texts: Record<number, string>;
  }>({ materialId: material.material_id, revision, texts: {} });

  const effectiveRevision =
    localCueState.materialId === material.material_id &&
    localCueState.revision > revision
      ? localCueState.revision
      : revision;

  const effectiveTranscript = useMemo(() => {
    if (
      localCueState.materialId !== material.material_id ||
      Object.keys(localCueState.texts).length === 0
    ) {
      return transcript;
    }
    return transcript.map((row) =>
      localCueState.texts[row.locator] !== undefined
        ? { ...row, text: localCueState.texts[row.locator] }
        : row,
    );
  }, [localCueState, material.material_id, transcript]);

  const locatorIndexMap = useMemo(() => {
    const map = new Map<number, number>();
    for (let i = 0; i < effectiveTranscript.length; i += 1) {
      map.set(effectiveTranscript[i].locator, i);
    }
    return map;
  }, [effectiveTranscript]);

  const refByLocator = useMemo(() => {
    const map = new Map<number, UnitReference>();
    for (const ref of refs) map.set(ref.locator, ref);
    return map;
  }, [refs]);

  const activeRef = refByLocator.get(activeLocator);
  const normalizedTranscriptQuery = transcriptQuery.trim();
  const transcriptSearchIndex = useMemo(
    () => createTranscriptSearchIndex(effectiveTranscript),
    [effectiveTranscript],
  );
  const transcriptMatches = useMemo(
    () => transcriptMatchIndexesFromIndex(transcriptSearchIndex, normalizedTranscriptQuery),
    [transcriptSearchIndex, normalizedTranscriptQuery],
  );
  const activeTranscriptIndex = locatorIndexMap.get(activeLocator) ?? -1;
  const activeCue = activeTranscriptIndex >= 0 ? effectiveTranscript[activeTranscriptIndex] : null;
  const activeNotes = useMemo(
    () => annotations.filter((row) => row.locator === activeLocator && row.kind === "note"),
    [annotations, activeLocator],
  );
  const allVideoNotes = useMemo(
    () =>
      annotations
        .filter((row) => row.kind === "note")
        .slice()
        .sort((a, b) => {
          const tA = timeFromSourceHref(a.source_anchor) ?? a.locator;
          const tB = timeFromSourceHref(b.source_anchor) ?? b.locator;
          return tA - tB;
        }),
    [annotations],
  );

  const nextCue =
    activeTranscriptIndex >= 0 ? effectiveTranscript[activeTranscriptIndex + 1] : null;
  const timedRefs = useMemo(
    () =>
      refs
        .map((row) => ({ ...row, time: timeFromSourceHref(row.source_href) }))
        .filter((row) => row.time !== null)
        .sort((left, right) => Number(left.time) - Number(right.time)),
    [refs],
  );

  useEffect(() => {
    onLocatorChangeRef.current = onLocatorChange;
  }, [onLocatorChange]);

  const notifyLocator = useCallback((locator: number) => {
    onLocatorChangeRef.current(locator);
  }, []);

  useEffect(() => {
    activeLocatorRef.current = activeLocator;
  }, [activeLocator]);

  useEffect(() => {
    const onFullscreenChange = () =>
      setIsFullscreen(document.fullscreenElement === mediaStageRef.current);
    document.addEventListener("fullscreenchange", onFullscreenChange);
    return () =>
      document.removeEventListener("fullscreenchange", onFullscreenChange);
  }, []);

  useEffect(() => {
    const onAskEvent = (event: Event) => {
      const detail = (event as CustomEvent<{ videoTask?: string }>).detail;
      if (detail?.videoTask === "points" || detail?.videoTask === "article") {
        setActiveTab("ai");
      }
    };
    window.addEventListener(READER_ASK_EVENT, onAskEvent);
    return () => window.removeEventListener(READER_ASK_EVENT, onAskEvent);
  }, []);

  const toggleFullscreen = useCallback(() => {
    const node = mediaStageRef.current;
    if (!node) return;
    if (document.fullscreenElement === node) {
      void document.exitFullscreen().catch(() => undefined);
      return;
    }
    const request = node.requestFullscreen();
    if (request) {
      request.catch(() =>
        setPlayerError(t("Fullscreen is unavailable for this player.")),
      );
    }
  }, [t]);

  const handleSpeedChange = useCallback((nextRate: number) => {
    setPlaybackRate(nextRate);
    controllerRef.current?.setPlaybackRate?.(nextRate);
  }, []);

  const startNote = useCallback(() => {
    if (!activeCue) return;
    const shouldPause = readVideoAutoPauseOnNote();
    if (shouldPause) {
      controllerRef.current?.pause?.();
      setAutoPausedByNote(true);
    } else {
      setAutoPausedByNote(false);
    }
    noteRevision.current += 1;
    noteTarget.current = {
      materialId: material.material_id,
      locator: activeCue.locator,
      quote: activeCue.text,
      seconds: Math.max(
        timeFromSourceHref(activeCue.sourceHref) ?? 0,
        stateRef.current.time,
      ),
    };
    setEditingNoteId("");
    setNoteDraft("");
    setNoteError("");
    setNoteEditorOpen(true);
  }, [activeCue, material.material_id]);

  const editNote = useCallback(
    (annotation: AnnotationItem) => {
      noteRevision.current += 1;
      noteTarget.current = {
        materialId: material.material_id,
        locator: annotation.locator,
        quote: annotation.quote,
        seconds: timeFromSourceHref(annotation.source_anchor) ?? 0,
        annotation,
      };
      setAutoPausedByNote(false);
      setEditingNoteId(annotation.annotation_id);
      setNoteDraft(annotation.note);
      setNoteError("");
      setNoteEditorOpen(true);
    },
    [material.material_id],
  );

  const cancelNote = useCallback(() => {
    noteRevision.current += 1;
    noteTarget.current = null;
    setNoteDraft("");
    setEditingNoteId("");
    setNoteError("");
    setAutoPausedByNote(false);
    setNoteEditorOpen(false);
  }, []);

  useEffect(() => {
    cancelNote();
    replayAbortRef.current?.abort();
    replayAbortRef.current = null;
    replayStateRef.current = null;
    setReplayBanner(null);
    setCuePanel(null);
  }, [material.material_id, cancelNote]);

  useEffect(() => () => { replayAbortRef.current?.abort(); }, []);

  const saveNoteInternal = useCallback(
    async (resumeAfterSave: boolean) => {
      const target = noteTarget.current;
      if (
        !target ||
        target.materialId !== material.material_id ||
        !noteDraft.trim() ||
        noteSaving
      )
        return;
      const rev = noteRevision.current;
      const editing = target.annotation;
      const now = Date.now() / 1000;
      const draft = {
        annotation_id: editing?.annotation_id,
        locator: target.locator,
        kind: "note" as const,
        quote: target.quote,
        note: noteDraft.trim(),
        source_anchor: `#t=${target.seconds}`,
      };
      const optimistic: AnnotationItem = {
        ...draft,
        annotation_id: editing?.annotation_id || `pending-${Date.now()}`,
        material_revision: editing?.material_revision ?? 1,
        color: editing?.color || "yellow",
        rects: [],
        selectors: [],
        author: editing?.author || "user",
        created_at: editing?.created_at || now,
        updated_at: now,
      };
      setNoteSaving(true);
      setNoteError("");
      try {
        const saved = await saveMark(draft, optimistic);
        if (rev !== noteRevision.current) return;
        if (saved) {
          cancelNote();
          if (resumeAfterSave) controllerRef.current?.play?.();
        } else {
          setNoteError(t("That annotation could not be saved."));
        }
      } catch {
        if (rev === noteRevision.current) {
          setNoteError(t("That annotation could not be saved."));
        }
      } finally {
        setNoteSaving(false);
      }
    },
    [material.material_id, noteDraft, noteSaving, saveMark, cancelNote, t],
  );

  const handleFreezeAsk = useCallback(() => {
    controllerRef.current?.pause?.();
    const seconds = Math.max(0, Math.floor(stateRef.current.time || time));
    const timeLabel = formatMediaTime(seconds);
    const quote = `[${timeLabel}] ${activeCue?.text || activeRef?.title || title}`.trim();
    window.dispatchEvent(
      new CustomEvent(READER_ASK_EVENT, {
        detail: { quote, locator: activeLocator, unit: "segment" },
      }),
    );
    if (material.render_mode !== "audio" && !archived) {
      void captureVideoFrame({
        videoEl: videoRef.current,
        playerBoxEl: playerBoxRef.current,
        seconds,
        timeLabel,
        allowTabCapture: true,
      }).then((frame) => {
        if (frame) {
          window.dispatchEvent(
            new CustomEvent(VIDEO_FREEZE_FRAME_EVENT, { detail: frame }),
          );
          void saveCapturedVideoKeyframe(material.material_id, {
            seconds,
            base64_data: frame.base64,
            locator: activeLocator,
            caption: quote,
          })
            .then((res) => {
              setSlideKeyframes(res.items ?? []);
            })
            .catch(() => {});
        }
      });
    }
  }, [activeCue, activeLocator, activeRef?.title, archived, material.material_id, material.render_mode, time, title]);

  const handleCaptureCurrentSlide = useCallback(async () => {
    if (material.render_mode === "audio" || archived) return;
    const seconds = Math.max(0, stateRef.current.time || time || 0);
    const timeLabel = formatMediaTime(seconds);
    const frame = await captureVideoFrame({
      videoEl: videoRef.current,
      playerBoxEl: playerBoxRef.current,
      seconds,
      timeLabel,
      allowTabCapture: true,
    });
    if (!frame) return;
    const res = await saveCapturedVideoKeyframe(material.material_id, {
      seconds,
      base64_data: frame.base64,
      locator: activeLocator,
      caption: activeCue?.text || title,
    });
    setSlideKeyframes(res.items ?? []);
  }, [activeCue?.text, activeLocator, archived, material.material_id, material.render_mode, time, title]);

  const triggerAiTask = useCallback(
    (kind: "points" | "article") => {
      if (transcriptUnavailable || chaptersOnly || effectiveTranscript.length === 0) return;
      setActiveTab("ai");
      const basePrompt = videoText(kind);
      const isZh = String(i18n?.language || "en").toLowerCase().startsWith("zh");
      const enrichedPrompt =
        kind === "article"
          ? buildIllustratedArticlePrompt(basePrompt, slideKeyframes, isZh)
          : basePrompt;
      window.dispatchEvent(
        new CustomEvent(READER_ASK_EVENT, {
          detail: {
            quote: effectiveTranscript[0].text,
            locator: effectiveTranscript[0].locator,
            unit: "segment",
            prompt: enrichedPrompt,
            videoTask: kind,
          },
        }),
      );
    },
    [chaptersOnly, effectiveTranscript, i18n?.language, slideKeyframes, transcriptUnavailable, videoText],
  );

  const previousJumpTimeRef = useRef<number | null>(null);

  const selectCue = useCallback((row: TranscriptRow) => {
    const seconds = timeFromSourceHref(row.sourceHref);
    if (seconds !== null) {
      const prevTime = stateRef.current.time;
      if (Number.isFinite(prevTime) && Math.abs(prevTime - seconds) > 3) {
        previousJumpTimeRef.current = prevTime;
      }
      controllerRef.current?.seek(seconds);
      setReadingViewport({ locator: row.locator, timeSeconds: seconds });
    }
    onLocatorChangeRef.current(row.locator);
  }, []);

  // Issue #2 V07 + D-VID-5: Alt+ArrowLeft jumps back to pre-citation timestamp;
  // Alt+J / Alt+L (+Shift ±15s) seek uniformly across Reading & Learning Browser.
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.defaultPrevented || !event.altKey || event.ctrlKey || event.metaKey) return;
      const target = event.target;
      if (
        target instanceof Element &&
        target.closest("input, textarea, select, [contenteditable='true'], [contenteditable='']")
      ) {
        return;
      }
      if (event.code === "KeyJ" || event.code === "KeyL") {
        const delta = (event.code === "KeyJ" ? -1 : 1) * (event.shiftKey ? 15 : 5);
        const cur = Number.isFinite(stateRef.current.time) ? stateRef.current.time : 0;
        const maxDur = Number.isFinite(stateRef.current.duration) && stateRef.current.duration > 0 ? stateRef.current.duration : 14400;
        const nextSec = Math.max(0, Math.min(maxDur, cur + delta));
        event.preventDefault();
        controllerRef.current?.seek(nextSec);
        setReadingViewport({ timeSeconds: nextSec });
        return;
      }
      if (event.key !== "ArrowLeft") return;
      const prev = previousJumpTimeRef.current;
      if (prev === null || !Number.isFinite(prev)) return;
      event.preventDefault();
      const current = stateRef.current.time;
      previousJumpTimeRef.current = Number.isFinite(current) ? current : null;
      controllerRef.current?.seek(prev);
      setReadingViewport({ timeSeconds: prev });
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const visibleTranscriptIndexes = useMemo(
    () =>
      normalizedTranscriptQuery
        ? transcriptMatches
        : effectiveTranscript.map((_, index) => index),
    [normalizedTranscriptQuery, effectiveTranscript, transcriptMatches],
  );

  const visiblePositionByIndex = useMemo(() => {
    if (!normalizedTranscriptQuery) return null;
    const map = new Map<number, number>();
    transcriptMatches.forEach((cueIndex, pos) => map.set(cueIndex, pos));
    return map;
  }, [normalizedTranscriptQuery, transcriptMatches]);

  const transcriptWindow = useMemo(
    () =>
      computeTranscriptWindow({
        total: visibleTranscriptIndexes.length,
        scrollTop: listScrollTop,
        viewportHeight: listViewportHeight,
        rowHeight: ESTIMATED_CUE_HEIGHT,
        overscan: 16,
      }),
    [listScrollTop, listViewportHeight, visibleTranscriptIndexes.length],
  );

  const mountedTranscriptSlice = useMemo(
    () =>
      transcriptWindow.virtualized
        ? visibleTranscriptIndexes.slice(transcriptWindow.start, transcriptWindow.end)
        : visibleTranscriptIndexes,
    [
      transcriptWindow.end,
      transcriptWindow.start,
      transcriptWindow.virtualized,
      visibleTranscriptIndexes,
    ],
  );

  useEffect(() => {
    if (activeTab !== "transcript" || !ensureTranscriptRange || !transcriptWindow.virtualized || normalizedTranscriptQuery)
      return;
    const startIdx = transcriptWindow.start;
    const endIdx = transcriptWindow.end;
    let firstMissing = -1;
    for (let i = startIdx; i < endIdx; i += 1) {
      const idx = visibleTranscriptIndexes[i];
      if (idx !== undefined && effectiveTranscript[idx]?.loaded === false) {
        firstMissing = effectiveTranscript[idx].locator;
        break;
      }
    }
    if (firstMissing > 0) {
      void ensureTranscriptRange(firstMissing, Math.max(100, endIdx - startIdx + 40));
    }
  }, [
    activeTab,
    ensureTranscriptRange,
    normalizedTranscriptQuery,
    effectiveTranscript,
    transcriptWindow.end,
    transcriptWindow.start,
    transcriptWindow.virtualized,
    visibleTranscriptIndexes,
  ]);

  useEffect(
    () => () => {
      if (programmaticScrollTimer.current) clearTimeout(programmaticScrollTimer.current);
      if (listScrollFrame.current !== null)
        window.cancelAnimationFrame(listScrollFrame.current);
    },
    [],
  );

  const scheduleProgrammaticScrollFlag = useCallback(() => {
    programmaticScrollRef.current = true;
    if (programmaticScrollTimer.current) clearTimeout(programmaticScrollTimer.current);
    programmaticScrollTimer.current = setTimeout(() => {
      programmaticScrollRef.current = false;
    }, 150);
  }, []);

  const moveTranscriptMatch = useCallback(
    (direction: 1 | -1) => {
      if (!transcriptMatches.length) return;
      const next = stepTranscriptMatch(
        selectedTranscriptMatch,
        transcriptMatches.length,
        direction,
      );
      const cueIdx = transcriptMatches[next];
      const row = effectiveTranscript[cueIdx];
      if (!row) return;
      setFollowTranscript(false);
      setSelectedTranscriptMatch(next);
      selectCue(row);
      const list = transcriptListRef.current;
      if (list && transcriptMatches.length > VIRTUALIZE_THRESHOLD) {
        const nextTop = centeredScrollTopForIndex(
          next,
          list.clientHeight || listViewportHeight,
          transcriptMatches.length,
        );
        scheduleProgrammaticScrollFlag();
        setListScrollTop(nextTop);
        list.scrollTo?.({ top: nextTop, behavior: "instant" });
      }
      window.requestAnimationFrame(() => {
        transcriptListRef.current
          ?.querySelector<HTMLElement>(`[data-transcript-cue="${cueIdx}"]`)
          ?.scrollIntoView?.({ block: "center" });
      });
    },
    [
      effectiveTranscript,
      listViewportHeight,
      scheduleProgrammaticScrollFlag,
      selectCue,
      selectedTranscriptMatch,
      transcriptMatches,
    ],
  );

  useEffect(() => {
    if (!followTranscript || !activeCue || activeTab !== "transcript") return;
    const list = transcriptListRef.current;
    if (!list) return;
    const prefersReducedMotion = window.matchMedia(
      "(prefers-reduced-motion: reduce)",
    ).matches;
    const activeRow = list.querySelector<HTMLButtonElement>(
      '[data-active-cue="true"]',
    );
    if (activeRow) {
      const targetTop = transcriptFollowScrollTop({
        rowOffset:
          activeRow.getBoundingClientRect().top -
          list.getBoundingClientRect().top +
          list.scrollTop,
        rowHeight: activeRow.clientHeight,
        viewportHeight: list.clientHeight,
        contentHeight: list.scrollHeight,
        currentScrollTop: list.scrollTop,
      });
      if (Math.abs(targetTop - list.scrollTop) < 1) return;
      scheduleProgrammaticScrollFlag();
      list.scrollTo({
        top: targetTop,
        behavior: prefersReducedMotion ? "instant" : "smooth",
      });
      return;
    }
    const visibleIdx = visiblePositionByIndex
      ? visiblePositionByIndex.get(activeTranscriptIndex) ?? -1
      : activeTranscriptIndex;
    if (visibleIdx < 0) return;
    const viewportH = list.clientHeight || listViewportHeight;
    const contentH = visibleTranscriptIndexes.length * ESTIMATED_CUE_HEIGHT;
    const targetTop = transcriptFollowScrollTop({
      rowOffset: visibleIdx * ESTIMATED_CUE_HEIGHT,
      rowHeight: ESTIMATED_CUE_HEIGHT,
      viewportHeight: viewportH,
      contentHeight: contentH,
      currentScrollTop: list.scrollTop,
    });
    if (Math.abs(targetTop - list.scrollTop) < 1) return;
    scheduleProgrammaticScrollFlag();
    setListScrollTop(targetTop);
    list.scrollTo({
      top: targetTop,
      behavior: prefersReducedMotion ? "instant" : "smooth",
    });
  }, [
    activeCue,
    activeTab,
    activeTranscriptIndex,
    followTranscript,
    listViewportHeight,
    scheduleProgrammaticScrollFlag,
    visiblePositionByIndex,
    visibleTranscriptIndexes.length,
  ]);

  const locatorAtTime = useCallback(
    (seconds: number) => findTimedLocatorAtTime(timedRefs, seconds),
    [timedRefs],
  );

  const persist = useCallback(() => {
    const current = stateRef.current;
    if (
      !hydrated.current ||
      resumePoint.current !== null ||
      pendingSeek.current !== null ||
      current.time < 0 ||
      !refsLive.current.length ||
      Math.floor(current.time) === Math.floor(lastSavedRef.current)
    )
      return;
    const locator = Math.max(1, activeLocatorRef.current || 1);
    const snapshot = {
      locator,
      source_anchor: `#t=${Math.floor(current.time)}`,
      percentage:
        current.duration > 0
          ? Math.min(1, Math.max(0, current.time / current.duration))
          : 0,
    };
    lastSavedRef.current = current.time;
    writeQueue.current = writeQueue.current
      .then(() => saveReadingPosition(material.material_id, snapshot))
      .then(() => undefined)
      .catch(() => {
        lastSavedRef.current = -1;
      });
  }, [material.material_id]);

  const stopCueReplay = useCallback(() => {
    replayAbortRef.current?.abort();
    replayAbortRef.current = null;
    const activeReplay = replayStateRef.current;
    if (!activeReplay) return;
    replayStateRef.current = null;
    setReplayBanner(null);
    controllerRef.current?.pause?.();
    pendingSeek.current = activeReplay.originTime;
    stateRef.current.time = activeReplay.originTime;
    playbackLocatorRef.current = activeReplay.originLocator;
    activeLocatorRef.current = activeReplay.originLocator;
    setTime(activeReplay.originTime);
    controllerRef.current?.seek(activeReplay.originTime);
    notifyLocator(activeReplay.originLocator);
    setReadingViewport({
      locator: activeReplay.originLocator,
      timeSeconds: activeReplay.originTime,
    });
  }, [notifyLocator, setTime]);

  const startCueReplay = useCallback(
    (row: TranscriptRow, explicitDetail?: SubtitleCueDetail) => {
      replayAbortRef.current?.abort();
      replayAbortRef.current = null;
      const existingReplay = replayStateRef.current;
      const originTime = existingReplay
        ? existingReplay.originTime
        : stateRef.current.time;
      const originLocator = existingReplay
        ? existingReplay.originLocator
        : activeLocatorRef.current;
      const fallbackStart = timeFromSourceHref(row.sourceHref) ?? 0;
      const startSec = explicitDetail ? explicitDetail.start_seconds : fallbackStart;
      const endSec = explicitDetail ? explicitDetail.end_seconds : null;

      replayStateRef.current = {
        locator: row.locator,
        startSeconds: startSec,
        endSeconds: endSec,
        originTime,
        originLocator,
      };
      setReplayBanner({
        locator: row.locator,
        startSeconds: startSec,
        hasEnd: endSec !== null,
      });
      pendingSeek.current = startSec;
      controllerRef.current?.seek(startSec);
      controllerRef.current?.play?.();

      if (!explicitDetail) {
        const controller = new AbortController();
        replayAbortRef.current = controller;
        void getSubtitleCueDetail(material.material_id, row.locator, {
          signal: controller.signal,
        })
          .then((fetched) => {
            if (controller.signal.aborted) return;
            const currentReplay = replayStateRef.current;
            if (!currentReplay || currentReplay.locator !== row.locator) return;
            currentReplay.startSeconds = fetched.start_seconds;
            currentReplay.endSeconds = fetched.end_seconds;
            setReplayBanner({
              locator: row.locator,
              startSeconds: fetched.start_seconds,
              hasEnd: fetched.end_seconds !== null,
            });
            if (Math.abs(fetched.start_seconds - startSec) > 0.25) {
              pendingSeek.current = fetched.start_seconds;
              controllerRef.current?.seek(fetched.start_seconds);
            }
          })
          .catch(() => undefined);
      }
    },
    [material.material_id],
  );

  const handleSelectCueRow = useCallback(
    (row: TranscriptRow) => {
      setFollowTranscript(false);
      selectCue(row);
    },
    [selectCue],
  );

  const handleToggleReplayCue = useCallback(
    (row: TranscriptRow, replaying: boolean) => {
      if (replaying) stopCueReplay();
      else startCueReplay(row);
    },
    [startCueReplay, stopCueReplay],
  );

  const handleOpenCuePanel = useCallback(
    (locator: number, mode: "edit" | "history") => {
      setCuePanel({ locator, mode });
    },
    [],
  );

  const handleSubtitleSaved = useCallback(
    (saved: SubtitleCueDetail) => {
      if (replayStateRef.current) {
        stopCueReplay();
      }
      setLocalCueState((prev) => {
        const sameMat = prev.materialId === saved.material_id;
        return {
          materialId: saved.material_id,
          revision: sameMat
            ? Math.max(prev.revision, saved.revision)
            : saved.revision,
          texts: {
            ...(sameMat ? prev.texts : {}),
            [saved.locator]: saved.text,
          },
        };
      });
      onSubtitleCueSaved?.(saved);
    },
    [onSubtitleCueSaved, stopCueReplay],
  );

  const handleTime = useCallback(
    (nextTime: number, nextDuration: number) => {
      if (!hydrated.current || !Number.isFinite(nextTime)) return;
      const activeReplay = replayStateRef.current;
      if (pendingSeek.current !== null) {
        const withinActiveCueWindow =
          activeReplay !== null &&
          activeReplay.endSeconds !== null &&
          nextTime >= activeReplay.startSeconds - 0.5 &&
          nextTime <= activeReplay.endSeconds + 2 &&
          Math.abs(nextTime - activeReplay.originTime) > 1;
        if (!withinActiveCueWindow && Math.abs(nextTime - pendingSeek.current) > 2.5)
          return;
        pendingSeek.current = null;
      }
      stateRef.current = { time: nextTime, duration: nextDuration };
      sample(nextTime, nextDuration);
      if (activeReplay) {
        if (activeReplay.endSeconds !== null && nextTime >= activeReplay.endSeconds) {
          stopCueReplay();
        }
        return;
      }
      setReadingViewport({ timeSeconds: nextTime });
      const locator = locatorAtTime(nextTime);
      if (locator && locator !== activeLocatorRef.current) {
        playbackLocatorRef.current = locator;
        activeLocatorRef.current = locator;
        notifyLocator(locator);
      }
      if (Math.abs(nextTime - lastSavedRef.current) >= 5) persist();
    },
    [locatorAtTime, notifyLocator, persist, sample, stopCueReplay],
  );

  const [untrackedPlayback, setUntrackedPlayback] = useState(false);

  const handleController = useCallback(
    (controller: ReadingMediaController | null) => {
      controllerRef.current = controller;
      if (controller && pendingSeek.current !== null)
        controller.seek(pendingSeek.current);
      if (controller && playbackRate !== 1) {
        controller.setPlaybackRate?.(playbackRate);
      }
      setUntrackedPlayback(controller ? !controller.tracksPosition : false);
    },
    [playbackRate],
  );

  const handlePlayerError = useCallback(
    (error: number | string) => {
      if (error === 101 || error === 150) {
        setPlayerError(
          t(
            "This video's owner disabled embedded playback. Open it on YouTube; Lucern can still use captions when they are available.",
          ),
        );
      } else if (error === 153) {
        setPlayerError(
          t(
            "YouTube could not verify this embedded player. Open the official video, or check the browser's referrer policy.",
          ),
        );
      } else if (typeof error === "number") {
        setPlayerError(t("YouTube playback failed ({{code}}).", { code: error }));
      } else {
        setPlayerError(error);
      }
    },
    [t],
  );

  const handleUnplayable = useCallback(() => {
    setPlayerError(
      t(
        "Your browser cannot play this file's format. The transcript and the companion still work — open the original to watch it elsewhere.",
      ),
    );
  }, [t]);

  useEffect(() => {
    let cancelled = false;
    void getReadingPosition(material.material_id)
      .then((position) => {
        if (cancelled) return;
        const savedTime = timeFromSourceHref(position.source_anchor);
        const entry = youtubeEntryTime(material.source_url);
        const browserStart = new URLSearchParams(window.location.search).get(
          "videoStart",
        );
        const handoff =
          !browserPositionApplied.current &&
          browserStart !== null &&
          /^\d{1,5}$/.test(browserStart) &&
          Number(browserStart) <= 14400
            ? Number(browserStart)
            : undefined;
        const nextStart = handoff ?? savedTime ?? entry;
        if (handoff !== undefined) browserPositionApplied.current = true;
        setStartSeconds(nextStart);
        if (
          position.locator > 0 &&
          refsLive.current.some((row) => row.locator === position.locator)
        ) {
          activeLocatorRef.current = position.locator;
          playbackLocatorRef.current = position.locator;
          notifyLocator(position.locator);
        }
        stateRef.current.time = nextStart;
        hydrated.current = true;
        lastSavedRef.current = savedTime ?? -1;
        pendingSeek.current = nextStart > 0 ? nextStart : null;
        setTime(nextStart);
        setReadyMaterialId(material.material_id);
        if (nextStart > 0) controllerRef.current?.seek(nextStart);
        window.dispatchEvent(new Event("reading:position-ready"));
      })
      .catch(() => {
        if (!cancelled) {
          setReadyMaterialId(material.material_id);
          setCitationNotice("position_unavailable");
        }
      });
    return () => {
      cancelled = true;
    };
  }, [
    material.material_id,
    material.source_kind,
    material.source_url,
    notifyLocator,
    setTime,
  ]);

  useEffect(() => {
    if (
      material.source_kind === "youtube" ||
      material.source_kind === "bilibili"
    )
      return;
    const node =
      material.render_mode === "audio" ? audioRef.current : videoRef.current;
    if (!node) return;
    const controller = html5ReadingController(node);
    controllerRef.current = controller;
    if (playbackRate !== 1) controller.setPlaybackRate(playbackRate);
    const report = () =>
      handleTime(controller.currentTime(), controller.duration());
    const ready = () => {
      if (startSeconds > 0) controller.seek(startSeconds);
      report();
    };
    node.addEventListener("loadedmetadata", ready);
    node.addEventListener("timeupdate", report);
    node.addEventListener("pause", persist);
    node.addEventListener("ended", persist);
    return () => {
      node.removeEventListener("loadedmetadata", ready);
      node.removeEventListener("timeupdate", report);
      node.removeEventListener("pause", persist);
      node.removeEventListener("ended", persist);
      if (controllerRef.current === controller) controllerRef.current = null;
      controller.destroy();
    };
  }, [
    handleTime,
    material.render_mode,
    material.source_kind,
    persist,
    playbackRate,
    startSeconds,
  ]);

  useEffect(() => {
    if (playbackLocatorRef.current === activeLocator) {
      return;
    }
    if (!hydrated.current || !timedRefs.length) return;
    const target = timedRefs.find((row) => row.locator === activeLocator);
    if (target?.time !== null && target?.time !== undefined) {
      controllerRef.current?.seek(Number(target.time));
      setReadingViewport({
        locator: activeLocator,
        timeSeconds: Number(target.time),
      });
    }
  }, [activeLocator, timedRefs]);

  useEffect(() => {
    const onReaderAction = (event: Event) => {
      const detail = (event as CustomEvent<ReaderActionPayload>).detail;
      if (!detail || detail.material_id !== material.material_id) return;
      const locator = Number(detail.locator || 0);
      if (locator >= 1) notifyLocator(locator);
    };
    window.addEventListener(READER_ACTION_EVENT, onReaderAction);
    return () =>
      window.removeEventListener(READER_ACTION_EVENT, onReaderAction);
  }, [material.material_id, notifyLocator]);

  const seekHere = useCallback(
    (seconds: number, cue?: number) => {
      const locator = cue || locatorAtTime(seconds);
      pendingSeek.current = seconds;
      stateRef.current.time = seconds;
      playbackLocatorRef.current = locator;
      activeLocatorRef.current = locator;
      setTime(seconds);
      notifyLocator(locator);
      setReadingViewport({ locator, timeSeconds: seconds });
      controllerRef.current?.seek(seconds);
    },
    [locatorAtTime, notifyLocator, setTime],
  );

  const timedRefLocatorSet = useMemo(() => {
    const set = new Set<number>();
    for (const row of timedRefs) set.add(row.locator);
    return set;
  }, [timedRefs]);

  const review = useCallback(
    (seconds: number, sourceRevision?: number, cue?: number) => {
      if (!hydrated.current || !timedRefs.length) return false;
      if (
        !Number.isFinite(seconds) ||
        seconds < 0 ||
        (sourceRevision && sourceRevision !== revision) ||
        (material.duration_seconds > 0 && seconds > material.duration_seconds) ||
        (cue && !timedRefLocatorSet.has(cue))
      ) {
        setCitationNotice("citation_unavailable");
        return true;
      }
      const activeElement =
        typeof document !== "undefined" &&
        document.activeElement instanceof HTMLElement
          ? document.activeElement
          : null;
      reviewReturnRef.current = {
        element: activeElement,
        scrollTop: scrollStageRef.current?.scrollTop ?? 0,
        scrollLeft: scrollStageRef.current?.scrollLeft ?? 0,
      };
      if (
        resumePoint.current === null &&
        Math.abs(stateRef.current.time - seconds) >= 1.5
      ) {
        persist();
        resumePoint.current = stateRef.current.time;
        setReviewOrigin(resumePoint.current);
      }
      setCitationNotice("");
      seekHere(seconds, cue);
      mediaStageRef.current?.scrollIntoView?.({ block: "nearest" });
      return true;
    },
    [
      material.duration_seconds,
      persist,
      revision,
      seekHere,
      timedRefLocatorSet,
      timedRefs.length,
    ],
  );

  const returnToStudy = useCallback(() => {
    if (resumePoint.current === null) return;
    seekHere(resumePoint.current);
    resumePoint.current = null;
    setReviewOrigin(null);
    const savedReturn = reviewReturnRef.current;
    reviewReturnRef.current = null;
    if (savedReturn) {
      if (scrollStageRef.current) {
        scrollStageRef.current.scrollTop = savedReturn.scrollTop;
        scrollStageRef.current.scrollLeft = savedReturn.scrollLeft;
      }
      if (savedReturn.element && savedReturn.element.isConnected) {
        window.requestAnimationFrame(() => {
          savedReturn.element?.focus?.({ preventScroll: true });
        });
      }
    }
  }, [seekHere]);

  useEffect(() => {
    if (reviewOrigin === null) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      const target = event.target as HTMLElement | null;
      if (target && ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName))
        return;
      event.preventDefault();
      returnToStudy();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [returnToStudy, reviewOrigin]);

  useEffect(() => {
    const open = (url: URL) => {
      const q = url.searchParams;
      if (
        q.get("material") !== material.material_id ||
        !/^\d+(?:\.\d{1,3})?$/.test(q.get("at") ?? "")
      )
        return false;
      return review(
        Number(q.get("at")),
        Number(q.get("rev")),
        Number(q.get("cue")),
      );
    };
    const acceptLocation = () => {
      const url = new URL(window.location.href);
      if (open(url)) {
        for (const key of ["at", "rev", "cue"]) url.searchParams.delete(key);
        window.history.replaceState(window.history.state, "", url);
      }
    };
    acceptLocation();
    window.addEventListener("reading:position-ready", acceptLocation);
    const onClick = (event: MouseEvent) => {
      if (
        event.button ||
        event.ctrlKey ||
        event.metaKey ||
        event.altKey ||
        event.shiftKey
      )
        return;
      const anchor = (event.target as Element)?.closest?.(
        "a[href]",
      ) as HTMLAnchorElement | null;
      if (!anchor) return;
      const seconds = mediaTimeFromHref(anchor.getAttribute("href"));
      const url = new URL(anchor.href);
      if (
        seconds !== null
          ? review(seconds)
          : url.origin === location.origin &&
            url.pathname === location.pathname &&
            open(url)
      ) {
        event.preventDefault();
        event.stopPropagation();
      }
    };
    const note = (event: Event) => {
      const { materialId, annotation } = (
        event as CustomEvent<{ materialId: string; annotation: AnnotationItem }>
      ).detail;
      if (materialId !== material.material_id) return;
      const seconds =
        timeFromSourceHref(annotation.source_anchor) ??
        timedRefs.find((row) => row.locator === annotation.locator)?.time;
      if (seconds != null)
        review(seconds, annotation.material_revision, annotation.locator);
    };
    window.addEventListener("reading:review-note", note);
    document.addEventListener("click", onClick, true);
    return () => {
      window.removeEventListener("reading:position-ready", acceptLocation);
      window.removeEventListener("reading:review-note", note);
      document.removeEventListener("click", onClick, true);
    };
  }, [review, material.material_id, timedRefs]);

  useEffect(() => {
    const onVisibility = () => {
      if (document.visibilityState === "hidden") persist();
    };
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      document.removeEventListener("visibilitychange", onVisibility);
      persist();
      setReadingViewport({ timeSeconds: null });
    };
  }, [persist]);

  const officialUrl = youtubeId
    ? `https://youtu.be/${youtubeId}?t=${Math.floor(time)}`
    : biliParts
      ? bilibiliEpisodeUrl(biliParts.bvid, biliParts.part)
      : "";
  const provider = archived
    ? t("Archived video")
    : youtubeId
      ? "YouTube"
      : biliParts || material.source_kind === "bilibili"
        ? "Bilibili"
        : t("Native media");
  const aiReady = !transcriptUnavailable && !chaptersOnly && effectiveTranscript.length > 0;
  const highDensityHints = useMemo(
    () =>
      transcriptUnavailable || chaptersOnly
        ? []
        : detectVideoHighDensityHints(effectiveTranscript, 4, 45),
    [chaptersOnly, effectiveTranscript, transcriptUnavailable],
  );
  const currentEpisodeId = biliParts ? biliParts.episodeId : youtubeId || "";
  const isBilibiliSeries = Boolean(
    biliParts ||
      (topSeries?.id && /^BV/i.test(topSeries.id)) ||
      material.source_kind === "bilibili",
  );
  const switchTopSeriesEpisode = useCallback(
    async (episodeId: string, position: number, episodeTitle: string) => {
      if (switchingEpisodeId || episodeId === currentEpisodeId) return;
      const episodeHref = isBilibiliSeries
        ? bilibiliEpisodeUrl(
            biliParts?.bvid || topSeries?.id || episodeId.split("?")[0],
            position,
          )
        : `https://www.youtube.com/watch?v=${episodeId}`;
      setSwitchingEpisodeId(episodeId);
      try {
        const target = await openVideoStudy(episodeHref, episodeTitle);
        const route = videoStudyRoute(target, 0, undefined, topSeries?.id || "");
        if (onNavigateEpisode) {
          onNavigateEpisode(route);
        } else if (typeof window !== "undefined") {
          window.location.assign(route);
        }
      } catch {
        // Keep current episode active if switching fails.
      } finally {
        setSwitchingEpisodeId(null);
      }
    },
    [
      biliParts?.bvid,
      currentEpisodeId,
      isBilibiliSeries,
      onNavigateEpisode,
      switchingEpisodeId,
      topSeries?.id,
    ],
  );

  const findSlideIdForTime = useCallback(
    (seconds: number): string | null => {
      if (!slideKeyframes.length) return null;
      let best = slideKeyframes[0];
      let bestDist = Math.abs(slideKeyframes[0].timestamp - seconds);
      for (let i = 0; i < slideKeyframes.length; i += 1) {
        const cur = slideKeyframes[i];
        const nextTs = slideKeyframes[i + 1]?.timestamp ?? Infinity;
        if (seconds >= cur.timestamp - 1 && seconds < nextTs - 0.5) {
          return cur.id;
        }
        const d = Math.abs(cur.timestamp - seconds);
        if (d < bestDist) {
          best = cur;
          bestDist = d;
        }
      }
      return best.id;
    },
    [slideKeyframes],
  );

  useEffect(() => {
    return () => {
      keyframeFetchAbortRef.current?.abort();
      keyframeFetchAbortRef.current = null;
    };
  }, []);

  const handleAskSlideWithKeyframe = useCallback(
    (item: VideoKeyframeItem) => {
      seekHere(item.timestamp, item.locator);
      setHighlightedSlideId(item.id);
      const safeCaption = sanitizeSttText(item.caption);
      const resolvedUrl = resolveKeyframeImageUrl(item.image_url);
      const quote = safeCaption
        ? `[${item.time_label}] ${safeCaption}`
        : `[${item.time_label}]`;
      window.dispatchEvent(
        new CustomEvent(READER_ASK_EVENT, {
          detail: {
            quote,
            locator: item.locator,
            unit: "segment",
            prefillOnly: true,
            ...(resolvedUrl ? { keyframeUrl: resolvedUrl } : {}),
          },
        }),
      );
      keyframeFetchAbortRef.current?.abort();
      keyframeFetchAbortRef.current = null;
      if (!resolvedUrl) return;
      if (resolvedUrl.startsWith("data:image/")) {
        const frame = buildKeyframeFreezeFrameFromDataUrl(
          resolvedUrl,
          item.timestamp,
          item.time_label,
        );
        if (frame) {
          window.dispatchEvent(
            new CustomEvent(VIDEO_FREEZE_FRAME_EVENT, { detail: frame }),
          );
        }
        return;
      }
      const controller = new AbortController();
      keyframeFetchAbortRef.current = controller;
      void fetchKeyframeFreezeFrame(item, controller.signal)
        .then((frame) => {
          if (controller.signal.aborted || !frame) return;
          window.dispatchEvent(
            new CustomEvent(VIDEO_FREEZE_FRAME_EVENT, { detail: frame }),
          );
        })
        .catch(() => {});
    },
    [seekHere],
  );

  return (
    <div className="flex h-full min-h-0 flex-col">
      {/* Top Header Strip */}
      <div className="flex h-10 shrink-0 items-center justify-between gap-2 border-b border-border/50 px-3">
        <div className="min-w-0">
          <p className="truncate dt-caption font-semibold">{title}</p>
          <p className="truncate dt-caption text-[var(--muted-foreground)]">
            {provider} · {activeRef?.title || t("Transcript")}
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-1.5">
          {hasVideoPlayer && !archived && (
            <div
              data-testid="media-player-zoom-controls"
              className="inline-flex items-center rounded-md border border-border/70 bg-card/75 p-0.5 dt-caption"
            >
              <button
                type="button"
                data-testid="media-player-zoom-out"
                aria-label={t("Zoom out")}
                disabled={playerHeight <= MEDIA_PLAYER_MIN_HEIGHT}
                onClick={() => updatePlayerHeight(playerHeight - MEDIA_PLAYER_HEIGHT_STEP)}
                className="inline-flex h-5 w-5 items-center justify-center rounded text-[var(--muted-foreground)] transition hover:bg-[var(--muted)] hover:text-[var(--foreground)] disabled:opacity-35"
              >
                <Minus size={11} aria-hidden="true" />
              </button>
              <button
                type="button"
                data-testid="media-player-zoom-reset"
                aria-label={t("Reset zoom")}
                onClick={() => updatePlayerHeight(MEDIA_PLAYER_DEFAULT_HEIGHT)}
                className="min-w-[38px] rounded px-1 text-center font-medium tabular-nums text-[var(--foreground)] transition hover:bg-[var(--muted)]"
              >
                {playerZoomPercent}%
              </button>
              <button
                type="button"
                data-testid="media-player-zoom-in"
                aria-label={t("Zoom in")}
                disabled={playerHeight >= MEDIA_PLAYER_MAX_HEIGHT}
                onClick={() => updatePlayerHeight(playerHeight + MEDIA_PLAYER_HEIGHT_STEP)}
                className="inline-flex h-5 w-5 items-center justify-center rounded text-[var(--muted-foreground)] transition hover:bg-[var(--muted)] hover:text-[var(--foreground)] disabled:opacity-35"
              >
                <Plus size={11} aria-hidden="true" />
              </button>
            </div>
          )}
          {!archived && (
            <label className="inline-flex items-center gap-1 rounded-md border border-border/70 bg-card/75 px-1.5 py-0.5 dt-caption text-[var(--muted-foreground)]">
              <Gauge size={11} aria-hidden="true" />
              <select
                aria-label={videoText("playback_speed")}
                value={String(playbackRate)}
                onChange={(e) => handleSpeedChange(Number(e.target.value))}
                className="bg-transparent font-medium tabular-nums text-[var(--foreground)] outline-none"
              >
                {WATCHING_PLAYBACK_RATES.map((rate) => (
                  <option key={rate} value={String(rate)}>
                    {`${rate}x`}
                  </option>
                ))}
              </select>
            </label>
          )}
          <button
            type="button"
            onClick={toggleFullscreen}
            aria-label={
              isFullscreen ? t("Exit fullscreen") : t("Enter fullscreen")
            }
            aria-pressed={isFullscreen}
            className="rounded-md p-1.5 text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--primary)]"
          >
            {isFullscreen ? <Minimize2 size={12} /> : <Maximize2 size={12} />}
          </button>
          {officialUrl && (
            <Link
              href={browserRoute(officialUrl)}
              className="hidden min-h-8 items-center rounded-md px-2 dt-caption font-medium hover:bg-[var(--muted)] sm:inline-flex"
            >
              {videoText("browser_watch")}
            </Link>
          )}
          {officialUrl && (
            <a
              href={officialUrl}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 dt-caption text-[var(--primary)] hover:underline"
            >
              {t("Open official")}
              <ExternalLink size={9} />
            </a>
          )}
        </div>
      </div>

      {/* Top Multi-P / Course Episode Switcher (Bilibili ?p=N & YouTube playlists) */}
      {Array.isArray(topSeries?.items) && topSeries.items.length > 1 && (
        <div
          data-testid="video-series-top-switcher"
          className="flex shrink-0 items-center gap-1.5 overflow-x-auto border-b border-border/50 bg-card/70 px-3 py-1.5 dt-caption"
        >
          <span className="shrink-0 font-semibold text-[var(--muted-foreground)]">
            {isBilibiliSeries
              ? t("video.multiPartBadge", { count: topSeries.items.length })
              : t("video.seriesEpisodesBadge", { count: topSeries.items.length })}
          </span>
          <div className="flex items-center gap-1">
            {topSeries.items.map((row) => {
              const isActive =
                row.id === currentEpisodeId ||
                (isBilibiliSeries && biliParts?.part === row.position);
              return (
                <Tooltip key={`${row.position}-${row.id}`} label={row.title}>
                  <button
                    type="button"
                    data-testid={`video-series-ep-${row.position}`}
                    aria-label={`${isBilibiliSeries ? `P${row.position}` : `#${row.position}`} ${row.title}`}
                    aria-current={isActive ? "true" : undefined}
                    disabled={!row.available || Boolean(switchingEpisodeId) || isActive}
                    onClick={() =>
                      void switchTopSeriesEpisode(row.id, row.position, row.title)
                    }
                    className={`inline-flex max-w-[180px] shrink-0 items-center gap-1 rounded-md border px-2 py-0.5 text-xs transition ${
                      isActive
                        ? "border-[var(--primary)] bg-[color-mix(in_srgb,var(--primary)_12%,transparent)] font-semibold text-[var(--primary)]"
                        : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground)] hover:border-primary/50 hover:bg-[var(--muted)] disabled:opacity-50"
                    }`}
                  >
                    <span className="shrink-0 font-mono text-xs tabular-nums">
                      {isBilibiliSeries ? `P${row.position}` : `#${row.position}`}
                    </span>
                    <span className="truncate">{row.title}</span>
                  </button>
                </Tooltip>
              );
            })}
          </div>
        </div>
      )}

      {/* Anchored Sticky Player + High-Frequency Study Bar */}
      <div className="shrink-0 border-b border-border/65 bg-background/95 px-3 pb-2.5 pt-2.5 lg:px-5">
        <div className="mx-auto max-w-[min(1280px,100%)] space-y-2">
          {reviewOrigin !== null && (
            <div
              className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-[var(--muted)] px-3 py-1.5 text-xs"
              data-video-review
            >
              <span>{videoText("reviewing_clip")}</span>
              <button
                type="button"
                data-video-return-btn
                className="rounded-md px-2 py-0.5 font-semibold text-[var(--primary)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
                onClick={returnToStudy}
              >
                {videoText("return_progress")} · {formatMediaTime(reviewOrigin)}
              </button>
            </div>
          )}
          {citationNotice && (
            <p role="status" className="text-xs text-[var(--muted-foreground)]">
              {videoText(citationNotice)}
            </p>
          )}

          <div
            ref={mediaStageRef}
            data-fullscreen={isFullscreen || undefined}
            className={`relative flex flex-col gap-2 ${
              isFullscreen ? "min-h-0 flex-1 bg-black p-3 sm:p-5" : ""
            }`}
          >
            {isFullscreen && (
              <button
                type="button"
                onClick={toggleFullscreen}
                aria-label={t("Exit fullscreen")}
                className="absolute right-3 top-3 z-10 rounded-md bg-black/60 p-2 text-white hover:bg-black/80"
              >
                <Minimize2 size={13} />
              </button>
            )}

            {material.source_kind === "youtube" && youtubeId ? (
              <div
                ref={playerBoxRef}
                data-testid="media-video-frame"
                style={
                  isFullscreen
                    ? undefined
                    : { maxWidth: `${playerMaxWidth}px` }
                }
                className={`relative mx-auto aspect-video w-full overflow-hidden bg-black ${
                  isFullscreen
                    ? "max-h-[calc(100vh-136px)] max-w-full rounded-lg"
                    : "rounded-xl"
                }`}
              >
                <YouTubeReadingPlayer
                  key={`${youtubeId}-${playerAttempt}`}
                  videoId={youtubeId}
                  startSeconds={startSeconds}
                  positionReady={positionReady}
                  onController={handleController}
                  onTime={handleTime}
                  onPersist={persist}
                  onError={handlePlayerError}
                />
              </div>
            ) : remoteSidecarLecture ? (
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[var(--border)] bg-[var(--card)] px-4 py-3 text-xs leading-6">
                <span className="text-[var(--muted-foreground)]">
                  {t(
                    "Reviewing saved transcript, board captures, notes, and AI Q&A. Resume video playback in Desktop Learning Browser or source site.",
                  )}
                </span>
                {material.source_url && (
                  <div className="flex items-center gap-2">
                    <Link
                      href={`/learning/reading/materials?view=video&tab=browser&url=${encodeURIComponent(material.source_url)}&sidecar=1`}
                      className="inline-flex min-h-8 items-center rounded-lg bg-[var(--primary)] px-3 py-1 text-xs font-medium text-[var(--primary-foreground)] hover:opacity-90"
                    >
                      {t("Continue in Learning Browser")}
                    </Link>
                  </div>
                )}
              </div>
            ) : material.render_mode === "audio" ? (
              <div className="flex flex-col items-center justify-center rounded-xl border border-border/60 bg-[var(--card)] px-6 py-4">
                <div className="mb-2.5 flex items-center gap-2.5">
                  <span className="flex size-9 items-center justify-center rounded-full bg-[var(--muted)] text-[var(--primary)]">
                    <FileAudio size={18} />
                  </span>
                  <p className="max-w-md truncate font-serif text-sm font-medium">
                    {title}
                  </p>
                </div>
                <audio
                  ref={audioRef}
                  controls
                  preload="metadata"
                  src={rawMaterialUrl(material.material_id)}
                  onError={handleUnplayable}
                  className="h-9 w-full max-w-xl"
                />
              </div>
            ) : (
              <div
                ref={playerBoxRef}
                data-testid="media-video-frame"
                style={
                  isFullscreen
                    ? undefined
                    : { maxWidth: `${playerMaxWidth}px` }
                }
                className={`mx-auto aspect-video w-full overflow-hidden bg-black ${
                  isFullscreen ? "max-h-[calc(100vh-136px)] max-w-full rounded-lg" : "rounded-xl"
                }`}
              >
                <video
                  ref={videoRef}
                  controls
                  preload="metadata"
                  poster={material.cover_url || undefined}
                  src={rawMaterialUrl(material.material_id)}
                  onError={handleUnplayable}
                  className="h-full w-full bg-black object-contain"
                />
              </div>
            )}

            {hasVideoPlayer && !isFullscreen && (
              <div
                role="separator"
                tabIndex={0}
                data-testid="media-player-resize-handle"
                aria-orientation="horizontal"
                aria-label={t("Reset zoom")}
                aria-valuemin={MEDIA_PLAYER_MIN_HEIGHT}
                aria-valuemax={MEDIA_PLAYER_MAX_HEIGHT}
                aria-valuenow={playerHeight}
                onDoubleClick={() => updatePlayerHeight(MEDIA_PLAYER_DEFAULT_HEIGHT)}
                onKeyDown={(event) => {
                  if (event.key === "ArrowUp") {
                    event.preventDefault();
                    updatePlayerHeight(playerHeight - MEDIA_PLAYER_HEIGHT_STEP);
                  } else if (event.key === "ArrowDown") {
                    event.preventDefault();
                    updatePlayerHeight(playerHeight + MEDIA_PLAYER_HEIGHT_STEP);
                  } else if (event.key === "Home") {
                    event.preventDefault();
                    updatePlayerHeight(MEDIA_PLAYER_DEFAULT_HEIGHT);
                  }
                }}
                onPointerDown={(event) => {
                  if (event.button !== 0) return;
                  event.preventDefault();
                  event.currentTarget.setPointerCapture?.(event.pointerId);
                  playerResizeDragRef.current = {
                    pointerId: event.pointerId,
                    startY: event.clientY,
                    startHeight: playerHeight,
                  };
                }}
                onPointerMove={(event) => {
                  const drag = playerResizeDragRef.current;
                  if (!drag || drag.pointerId !== event.pointerId) return;
                  updatePlayerHeight(drag.startHeight + (event.clientY - drag.startY));
                }}
                onPointerUp={(event) => {
                  const drag = playerResizeDragRef.current;
                  if (!drag || drag.pointerId !== event.pointerId) return;
                  playerResizeDragRef.current = null;
                  if (event.currentTarget.hasPointerCapture?.(event.pointerId)) {
                    event.currentTarget.releasePointerCapture(event.pointerId);
                  }
                }}
                onPointerCancel={(event) => {
                  const drag = playerResizeDragRef.current;
                  if (!drag || drag.pointerId !== event.pointerId) return;
                  playerResizeDragRef.current = null;
                }}
                className="group mx-auto flex h-3 w-full max-w-[240px] cursor-ns-resize touch-none items-center justify-center rounded-full focus-visible:outline-2 focus-visible:outline-[var(--primary)]"
              >
                <span className="h-1 w-12 rounded-full bg-border/85 transition-colors group-hover:bg-[var(--primary)] group-active:bg-[var(--primary)]" />
              </div>
            )}

            {/* Non-interruptive High-Density Segment Light Hints (zero STT gibberish) */}
            {highDensityHints.length > 0 && (
              <div
                data-testid="video-high-density-hints"
                className="flex flex-wrap items-center gap-1.5 rounded-lg border border-border/55 bg-muted/35 px-2.5 py-1 dt-caption"
              >
                <span className="inline-flex shrink-0 items-center gap-1 text-xs font-medium text-[var(--muted-foreground)]">
                  <Sparkles size={11} className="text-[var(--primary)]" aria-hidden="true" />
                  <span>{t("video.highDensityHintsLabel")}</span>
                </span>
                {highDensityHints.map((hint) => (
                  <Tooltip
                    key={`${hint.locator}-${hint.timestampSeconds}`}
                    label={`${hint.timeLabel} · ${hint.label}`}
                  >
                    <button
                      type="button"
                      data-testid="video-high-density-hint"
                      data-timestamp-seconds={hint.timestampSeconds}
                      aria-label={`${hint.timeLabel} ${hint.label}`}
                      onClick={() => seekHere(hint.timestampSeconds, hint.locator)}
                      className="inline-flex max-w-[210px] items-center gap-1 rounded-full border border-border/75 bg-[var(--card)] px-2 py-0.5 text-xs text-[var(--foreground)] transition hover:border-primary/50 hover:text-[var(--primary)]"
                    >
                      <span className="shrink-0 font-mono text-xs font-semibold tabular-nums text-[var(--primary)]">
                        {hint.timeLabel}
                      </span>
                      <span className="truncate">
                        {hint.reason === "formula"
                          ? t("video.highDensityFormulaTag")
                          : t("video.highDensityConceptTag")}
                      </span>
                    </button>
                  </Tooltip>
                ))}
              </div>
            )}

            {/* Live 2-Line Subtitle Strip */}
            <div
              aria-live="polite"
              className="grid shrink-0 grid-cols-1 gap-0.5 rounded-xl border border-border/60 bg-[var(--card)] px-3 py-1.5 dt-caption leading-[1.5]"
            >
              {[activeCue, nextCue].map((row, index) =>
                row ? (
                  <button
                    key={`${row.locator}-${index}`}
                    type="button"
                    data-testid={`media-caption-${index === 0 ? "current" : "next"}`}
                    onClick={() => selectCue(row)}
                    className={`flex min-w-0 items-baseline gap-2 rounded-md px-1 py-0.5 text-left ${
                      index === 0
                        ? "font-medium text-[var(--foreground)]"
                        : "text-[var(--muted-foreground)] hover:bg-[var(--muted)]"
                    }`}
                  >
                    <span className="w-10 shrink-0 text-right dt-caption tabular-nums text-[var(--muted-foreground)]">
                      {formatMediaTime(timeFromSourceHref(row.sourceHref) || 0)}
                    </span>
                    <span className="line-clamp-1 min-w-0">{row.text}</span>
                  </button>
                ) : index === 0 ? (
                  <p
                    key="caption-current-empty"
                    className="truncate px-1 py-0.5 text-[var(--muted-foreground)]"
                  >
                    {transcriptUnavailable
                      ? t("No transcript available")
                      : t("Beginning")}
                  </p>
                ) : null,
              )}
            </div>
          </div>

          {(playerError || transcriptUnavailable) && (
            <div
              data-player-recovery="true"
              className="flex flex-wrap items-center gap-2 rounded-xl border border-border/60 bg-[var(--card)] px-3.5 py-2 dt-caption leading-relaxed text-[var(--muted-foreground)]"
            >
              <span className="min-w-0 flex-1">
                {playerError ||
                  (chaptersOnly
                    ? t(
                        "Only chapter markers are available for this video. You can navigate by chapter, but the companion will not treat them as a spoken transcript.",
                      )
                    : t(
                        "This video has no accessible transcript. Playback works, but the companion cannot ground explanations in its spoken content.",
                      ))}
              </span>
              {playerError && (
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={() => {
                      const resumeAt = pendingSeek.current ?? stateRef.current.time;
                      pendingSeek.current = resumeAt;
                      setStartSeconds(resumeAt);
                      setPlayerError("");
                      setPlayerAttempt((n) => n + 1);
                    }}
                    className="inline-flex items-center gap-1 rounded-md border border-[var(--border)] px-2 py-1 text-[var(--foreground)] hover:bg-[var(--muted)]"
                  >
                    <RotateCw size={10} />
                    {videoText("retry")}
                  </button>
                  {officialUrl && (
                    <>
                      <Link
                        href={browserRoute(officialUrl)}
                        className="inline-flex items-center gap-1 text-[var(--primary)] hover:underline"
                      >
                        {videoText("browser_watch")}
                      </Link>
                      <a
                        href={officialUrl}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 text-[var(--primary)] hover:underline"
                      >
                        {t("Open official")}
                        <ExternalLink size={9} />
                      </a>
                    </>
                  )}
                  {!officialUrl && (
                    <a
                      href={rawMaterialUrl(material.material_id)}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 text-[var(--primary)] hover:underline"
                    >
                      {t("Open the original file")}
                      <ExternalLink size={9} />
                    </a>
                  )}
                </div>
              )}
            </div>
          )}

          {/* Compact Single-Row High-Frequency Action Strip */}
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border/60 bg-[var(--card)] px-3 py-1.5">
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-2">
                <span className="dt-caption font-semibold text-[var(--primary)]">
                  {t("Current passage")}
                </span>
                <span className="truncate dt-caption font-medium tabular-nums text-[var(--foreground)]">
                  {activeRef?.title || t("Beginning")}
                </span>
              </div>
              {untrackedPlayback && (
                <p className="mt-0.5 truncate dt-caption text-[var(--muted-foreground)]">
                  {t(
                    "This player does not report playback position, so the passage follows the controls below rather than the video.",
                  )}
                </p>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-1">
              <Tooltip label={studioCopy("freeze_ask")}>
                <button
                  type="button"
                  data-testid="media-freeze-ask"
                  onClick={handleFreezeAsk}
                  aria-label={studioCopy("freeze_ask")}
                  className="inline-flex h-7 items-center gap-1 rounded-lg border border-primary/25 bg-primary/10 px-2.5 dt-caption font-medium text-[var(--primary)] transition-colors hover:bg-primary/15"
                >
                  <Camera size={12} aria-hidden="true" />
                  <span className="hidden sm:inline">
                    {videoText("freeze_ask_action")}
                  </span>
                </button>
              </Tooltip>

              <Tooltip label={studioCopy("clip_note")}>
                <button
                  type="button"
                  onClick={startNote}
                  disabled={!activeCue}
                  aria-label={t("Add segment note")}
                  className="inline-flex h-7 items-center gap-1 rounded-lg border border-border/75 bg-background/70 px-2.5 dt-caption font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)] disabled:opacity-40"
                >
                  <StickyNote size={12} aria-hidden="true" />
                  <span className="hidden md:inline">{t("Add segment note")}</span>
                </button>
              </Tooltip>

              <button
                type="button"
                onClick={() => onLocatorChange(Math.max(1, activeLocator - 1))}
                disabled={activeLocator <= 1}
                className="rounded-lg px-2 py-1 dt-caption text-[var(--muted-foreground)] hover:bg-[var(--muted)] disabled:opacity-30"
              >
                {videoText("previous_segment")}
              </button>
              <button
                type="button"
                onClick={() =>
                  onLocatorChange(Math.min(refs.length, activeLocator + 1))
                }
                disabled={activeLocator >= refs.length}
                className="rounded-lg px-2 py-1 dt-caption text-[var(--muted-foreground)] hover:bg-[var(--muted)] disabled:opacity-30"
              >
                {videoText("next_segment")}
              </button>
            </div>
          </div>

          {/* Inline Active-Timestamp Note Composer / Current-Segment Note Chip */}
          {(noteEditorOpen || activeNotes.length > 0) && (
            <div className="overflow-hidden rounded-xl border border-border/65 bg-[var(--card)]">
              {noteEditorOpen && (
                <div className="bg-muted/35 p-2.5">
                  <label className="block dt-caption font-semibold text-[var(--muted-foreground)]">
                    {editingNoteId ? t("Edit note") : t("New note")}
                  </label>
                  <textarea
                    aria-label={editingNoteId ? t("Edit note") : t("New note")}
                    value={noteDraft}
                    data-testid="media-note-input"
                    onChange={(event) => {
                      noteRevision.current += 1;
                      setNoteDraft(event.target.value);
                    }}
                    onKeyDown={(event) => {
                      if (event.key === "Escape") {
                        event.preventDefault();
                        cancelNote();
                      }
                    }}
                    rows={2}
                    className="dt-soft-input mt-1.5 w-full resize-y rounded-lg bg-[var(--background)] p-2 dt-caption leading-relaxed outline-none"
                  />
                  {noteError && (
                    <p role="alert" className="mt-1.5 text-xs text-destructive">
                      {noteError}
                    </p>
                  )}
                  <div className="mt-2 flex flex-wrap justify-end gap-1.5">
                    <button
                      type="button"
                      onClick={cancelNote}
                      className="inline-flex items-center gap-1 rounded-lg px-2 py-1 dt-caption text-[var(--muted-foreground)] hover:bg-[var(--muted)]"
                    >
                      <X size={11} />
                      {t("Cancel")}
                    </button>
                    {autoPausedByNote && !editingNoteId && (
                      <button
                        type="button"
                        onClick={() => void saveNoteInternal(true)}
                        disabled={!noteDraft.trim() || noteSaving}
                        className="inline-flex items-center gap-1 rounded-lg border border-primary/35 bg-primary/10 px-2.5 py-1 dt-caption font-medium text-[var(--primary)] hover:bg-primary/15 disabled:opacity-40"
                      >
                        <Play size={10} />
                        {videoText("autopause_resumed")}
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => void saveNoteInternal(false)}
                      disabled={!noteDraft.trim() || noteSaving}
                      data-testid="media-note-save"
                      className="inline-flex items-center gap-1 rounded-lg bg-[var(--primary)] px-2.5 py-1 dt-caption font-medium text-[var(--primary-foreground)] disabled:opacity-40"
                    >
                      <StickyNote size={11} />
                      {t("Save note")}
                    </button>
                  </div>
                </div>
              )}

              {activeNotes.length > 0 && (
                <ul className="divide-y divide-[var(--border)]">
                  {activeNotes.map((annotation) => (
                    <li
                      key={annotation.annotation_id}
                      className="flex items-start gap-2.5 px-3 py-2"
                    >
                      <StickyNote
                        size={12}
                        className="mt-0.5 shrink-0 text-[var(--primary)]"
                      />
                      <div className="min-w-0 flex-1">
                        <p
                          data-testid="media-note-body"
                          className="dt-caption leading-relaxed"
                        >
                          {annotation.note}
                        </p>
                        <p className="mt-0.5 line-clamp-1 dt-caption text-[var(--muted-foreground)]">
                          {annotation.quote}
                        </p>
                        {!archived && (
                          <button
                            type="button"
                            className="mt-0.5 dt-caption font-medium text-[var(--primary)] hover:underline"
                            onClick={() =>
                              review(
                                timeFromSourceHref(annotation.source_anchor) ?? time,
                                annotation.material_revision,
                                annotation.locator,
                              )
                            }
                          >
                            {videoText("watch_clip")} ·{" "}
                            {formatMediaTime(
                              timeFromSourceHref(annotation.source_anchor) ?? time,
                            )}
                          </button>
                        )}
                      </div>
                      <div className="flex shrink-0 items-center gap-1">
                        <Tooltip label={t("Edit note")}>
                          <button
                            type="button"
                            onClick={() => editNote(annotation)}
                            aria-label={t("Edit note")}
                            className="rounded-md p-1 text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--primary)]"
                          >
                            <Pencil size={11} />
                          </button>
                        </Tooltip>
                        <Tooltip label={t("Delete note")}>
                          <button
                            type="button"
                            onClick={() => void removeMark(annotation)}
                            aria-label={t("Delete note")}
                            className="rounded-md p-1 text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--destructive)]"
                          >
                            <Trash2 size={11} />
                          </button>
                        </Tooltip>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>
      </div>

      {/* 4-Tab Study Workbench Underneath Player */}
      <div className="flex min-h-0 flex-1 flex-col overflow-hidden px-3 pb-3 pt-2 lg:px-5">
        <div className="mx-auto flex min-h-0 w-full max-w-[960px] flex-1 flex-col overflow-hidden rounded-xl border border-border/65 bg-[var(--card)]">
          <div
            role="tablist"
            aria-label={videoText("tools")}
            className="flex shrink-0 items-center gap-1 overflow-x-auto border-b border-border/60 bg-muted/25 px-2.5 py-1.5"
          >
            {(
              [
                {
                  id: "transcript" as const,
                  label: videoText("tab_transcript"),
                  icon: BookOpen,
                  badge: effectiveTranscript.length || undefined,
                },
                ...(material.render_mode !== "audio"
                  ? [
                      {
                        id: "slides" as const,
                        label:
                          SLIDE_FILMSTRIP_COPY[
                            String(i18n?.language || "en")
                              .toLowerCase()
                              .startsWith("zh")
                              ? "zh"
                              : "en"
                          ].tabLabel,
                        icon: Film,
                        badge: slideKeyframes.length || undefined,
                      },
                    ]
                  : []),
                {
                  id: "sources" as const,
                  label: videoText("tab_sources"),
                  icon: Captions,
                  badge: undefined,
                },
                {
                  id: "notes" as const,
                  label: videoText("tab_notes"),
                  icon: StickyNote,
                  badge: allVideoNotes.length || undefined,
                },
                {
                  id: "ai" as const,
                  label: videoText("tab_ai"),
                  icon: Sparkles,
                  badge: undefined,
                },
              ]
            ).map((tab) => {
              const Icon = tab.icon;
              const selected = activeTab === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  role="tab"
                  aria-selected={selected}
                  data-testid={`media-workbench-tab-${tab.id}`}
                  onClick={() => setActiveTab(tab.id)}
                  className={`inline-flex h-8 shrink-0 items-center gap-1.5 rounded-lg px-3 text-xs font-medium transition-colors ${
                    selected
                      ? "bg-[var(--background)] text-[var(--primary)] shadow-sm ring-1 ring-border/70"
                      : "text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
                  }`}
                >
                  <Icon size={13} aria-hidden="true" />
                  <span>{tab.label}</span>
                  {tab.badge !== undefined && (
                    <span className="rounded-full bg-primary/10 px-1.5 py-0.2 dt-caption tabular-nums text-[var(--primary)]">
                      {tab.badge}
                    </span>
                  )}
                </button>
              );
            })}
          </div>

          {/* Tab 1: Transcript */}
          {/* Keep an open subtitle editor and its unsaved draft alive when switching tabs. */}
          {(activeTab === "transcript" || cuePanel) && (<div role="tabpanel" hidden={activeTab !== "transcript"} className={activeTab === "transcript" ? "flex min-h-0 flex-1 flex-col overflow-hidden" : "hidden"}>
            <div className="flex shrink-0 flex-wrap items-center gap-2 border-b border-border/50 px-3 py-2">
              <label className="relative min-w-[180px] flex-1">
                <span className="sr-only">{t("Search transcript")}</span>
                <Search
                  size={11}
                  className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-[var(--muted-foreground)]"
                />
                <input
                  type="search"
                  value={transcriptQuery}
                  aria-label={t("Search transcript")}
                  placeholder={t("Search transcript")}
                  onChange={(event) => {
                    const next = event.target.value;
                    setTranscriptQuery(next);
                    setSelectedTranscriptMatch(-1);
                    if (next.trim()) setFollowTranscript(false);
                  }}
                  onKeyDown={(event) => {
                    if (event.nativeEvent.isComposing || event.keyCode === 229) return;
                    if (event.key === "Escape") {
                      event.preventDefault();
                      setTranscriptQuery("");
                      setSelectedTranscriptMatch(-1);
                      return;
                    }
                    if (event.key === "Enter") {
                      event.preventDefault();
                      moveTranscriptMatch(event.shiftKey ? -1 : 1);
                    }
                  }}
                  className="h-8 w-full rounded-lg bg-muted/60 pl-8 pr-2 dt-caption outline-none transition-colors focus:bg-[var(--background)] focus:ring-1 focus:ring-ring/50"
                />
              </label>
              {!!normalizedTranscriptQuery && (
                <span
                  aria-live="polite"
                  className="dt-caption tabular-nums text-[var(--muted-foreground)]"
                >
                  {t("{{count}} transcript matches", {
                    count: transcriptMatches.length,
                  })}
                </span>
              )}
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  disabled={!transcriptMatches.length}
                  aria-label={t("Previous transcript match")}
                  onClick={() => moveTranscriptMatch(-1)}
                  className="rounded-md p-1.5 text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)] disabled:opacity-40"
                >
                  <ChevronUp size={11} />
                </button>
                <button
                  type="button"
                  disabled={!transcriptMatches.length}
                  aria-label={t("Next transcript match")}
                  onClick={() => moveTranscriptMatch(1)}
                  className="rounded-md p-1.5 text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)] disabled:opacity-40"
                >
                  <ChevronDown size={11} />
                </button>
                <button
                  type="button"
                  onClick={() => setFollowTranscript((current) => !current)}
                  disabled={Boolean(normalizedTranscriptQuery)}
                  aria-pressed={followTranscript}
                  className={`inline-flex items-center gap-1 rounded-lg px-2 py-1 dt-caption font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-40 ${
                    followTranscript
                      ? "bg-primary/10 text-[var(--primary)]"
                      : "text-[var(--muted-foreground)] hover:bg-[var(--muted)]"
                  }`}
                >
                  <ChevronsDown size={11} />
                  {t("Follow playback")}
                </button>
              </div>
            </div>

            {replayBanner && (
              <div
                role="status"
                data-testid="cue-replay-banner"
                className="mx-3 mt-2 flex shrink-0 flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--border)] bg-muted/50 px-3 py-1.5 dt-caption text-[var(--foreground)]"
              >
                <span>
                  {videoText(
                    replayBanner.hasEnd
                      ? "cue_replay_notice"
                      : "cue_replay_no_end",
                    {
                      locator: replayBanner.locator,
                      start: formatMediaTime(replayBanner.startSeconds),
                    },
                  )}
                </span>
                <button
                  type="button"
                  data-testid="cue-stop-replay-btn"
                  onClick={stopCueReplay}
                  className="inline-flex h-6 items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--card)] px-2 dt-caption font-medium hover:bg-[var(--muted)]"
                >
                  <Square size={10} aria-hidden="true" />
                  <span>{videoText("cue_stop_replay")}</span>
                </button>
              </div>
            )}

            {cuePanel && (
              <div className="shrink-0 px-3">
                <SubtitleCuePanel
                  materialId={material.material_id}
                  locator={cuePanel.locator}
                  mode={cuePanel.mode}
                  canEdit={subtitleEditable}
                  replayActive={replayBanner?.locator === cuePanel.locator}
                  onModeChange={(nextMode) =>
                    setCuePanel((prev) =>
                      prev ? { ...prev, mode: nextMode } : null,
                    )
                  }
                  onReplay={(detail) => {
                    const fallbackRow =
                      effectiveTranscript.find(
                        (item) => item.locator === detail.locator,
                      ) ?? {
                        locator: detail.locator,
                        title: formatMediaTime(detail.start_seconds),
                        text: detail.text,
                        sourceHref: `#t=${detail.start_seconds}`,
                      };
                    startCueReplay(fallbackRow, detail);
                  }}
                  onStopReplay={stopCueReplay}
                  onSaved={handleSubtitleSaved}
                  onSyncRevision={onRefresh}
                  onClose={() => setCuePanel(null)}
                />
              </div>
            )}

            <div
              ref={transcriptListRef}
              data-testid="reading-media-transcript-list"
              data-virtualized={transcriptWindow.virtualized ? "true" : undefined}
              className="min-h-[160px] flex-1 overflow-y-auto p-2"
              onScroll={(event) => {
                const node = event.currentTarget;
                if (
                  !programmaticScrollRef.current &&
                  Math.abs(node.scrollTop - listScrollTop) > 2
                ) {
                  setFollowTranscript(false);
                }
                if (listScrollFrame.current !== null) return;
                listScrollFrame.current = window.requestAnimationFrame(() => {
                  listScrollFrame.current = null;
                  setListScrollTop(node.scrollTop);
                  if (node.clientHeight > 0) setListViewportHeight(node.clientHeight);
                });
              }}
              onWheel={() => setFollowTranscript(false)}
              onTouchMove={() => setFollowTranscript(false)}
              onPointerDown={(event) => {
                if (event.target === event.currentTarget)
                  setFollowTranscript(false);
              }}
              onKeyDown={(event) => {
                if (
                  [
                    "ArrowDown",
                    "ArrowUp",
                    "PageDown",
                    "PageUp",
                    "Home",
                    "End",
                  ].includes(event.key)
                )
                  setFollowTranscript(false);
              }}
            >
              {transcriptUnavailable ? (
                <p className="p-3 dt-caption text-[var(--muted-foreground)]">
                  {chaptersOnly
                    ? t("Only chapter markers are available for this video.")
                    : t("No transcript cues available.")}
                </p>
              ) : normalizedTranscriptQuery && transcriptMatches.length === 0 ? (
                <p className="p-3 dt-caption text-[var(--muted-foreground)]">
                  {t("No transcript matches.")}
                </p>
              ) : effectiveTranscript.length === 0 ? (
                <p className="p-3 dt-caption text-[var(--muted-foreground)]">
                  {t("No transcript cues available.")}
                </p>
              ) : (
                <div
                  className="space-y-0.5"
                  style={
                    transcriptWindow.virtualized
                      ? {
                          paddingTop: transcriptWindow.topPadding,
                          paddingBottom: transcriptWindow.bottomPadding,
                        }
                      : undefined
                  }
                >
                  {mountedTranscriptSlice.map((index) => {
                    const row = effectiveTranscript[index];
                    if (!row) return null;
                    const active = row.locator === activeLocator;
                    const selectedMatch =
                      Boolean(normalizedTranscriptQuery) &&
                      transcriptMatches[selectedTranscriptMatch] === index;
                    const cueText =
                      row.loaded === false && !row.text
                        ? videoText("transcript_cue_unloaded")
                        : row.text;
                    const replayingThis = replayBanner?.locator === row.locator;
                    const panelMode =
                      cuePanel?.locator === row.locator ? cuePanel.mode : null;
                    return (
                      <TranscriptCueRow
                        key={`${row.locator}-${row.sourceHref}`}
                        row={row}
                        index={index}
                        cueText={cueText}
                        active={active}
                        selectedMatch={selectedMatch}
                        showActions={row.loaded !== false && !transcriptUnavailable}
                        subtitleEditable={subtitleEditable}
                        replayingThis={replayingThis}
                        panelMode={panelMode}
                        replayLabel={videoText("cue_replay")}
                        stopReplayLabel={videoText("cue_stop_replay")}
                        proofreadLabel={videoText("cue_proofread")}
                        historyLabel={videoText("cue_history")}
                        onSelectCue={handleSelectCueRow}
                        onToggleReplay={handleToggleReplayCue}
                        onOpenPanel={handleOpenCuePanel}
                      />
                    );
                  })}
                </div>
              )}
              {transcriptProgress?.loadingMore && (
                <p
                  role="status"
                  className="px-2 pt-2 dt-caption tabular-nums text-[var(--muted-foreground)]"
                >
                  {videoText("transcript_loading_more", {
                    loaded: transcriptProgress.loaded,
                    total: transcriptProgress.total,
                  })}
                </p>
              )}
            </div>
          </div>)}

          {/* Tab 1.5: Lecture Slide & Milestone Filmstrip */}
          {material.render_mode !== "audio" && activeTab === "slides" && (
            <div role="tabpanel" className="min-h-0 min-w-0 flex-1 overflow-y-auto overscroll-contain p-3.5">
              <VideoSlideFilmstrip
                materialId={material.material_id}
                canExtractLocalVideo={canExtractLocalSlides}
                items={slideKeyframes}
                activeTime={time}
                canCaptureLive={!archived && !youtubeId}
                notes={allVideoNotes}
                highlightedSlideId={highlightedSlideId}
                onHighlightSlideChange={setHighlightedSlideId}
                onItemsUpdated={(items, canLocal) => {
                  setSlideKeyframes(items);
                  setCanExtractLocalSlides(canLocal);
                }}
                onSeek={(seconds, loc) => seekHere(seconds, loc)}
                onCaptureCurrent={handleCaptureCurrentSlide}
                onAskSlide={handleAskSlideWithKeyframe}
              />
            </div>
          )}

          {/* Tab 2: Course Playlist & Subtitle / Whisper Tools */}
          {activeTab === "sources" && (<div role="tabpanel" className="min-h-0 flex-1 space-y-3 overflow-y-auto p-3.5">
            {youtubeId || biliParts ? (
              <VideoCourseTools
                key={material.material_id + ":" + effectiveRevision}
                id={material.material_id}
                video={biliParts ? biliParts.episodeId : youtubeId!}
                revision={effectiveRevision}
                time={time}
                locator={activeLocator}
                source={activeCue?.text ?? ""}
              />
            ) : (
              <p className="rounded-lg bg-muted/45 px-3 py-2 text-xs text-[var(--muted-foreground)]">
                {videoText("sources_local_hint")}
              </p>
            )}
            {!archived && (
              <VideoLearningTools
                materialId={material.material_id}
                revision={effectiveRevision}
                transcript={effectiveTranscript}
                unavailable={transcriptUnavailable || chaptersOnly}
                onRefresh={onRefresh}
              />
            )}
          </div>)}

          {/* Tab 3: All Video Notes & AB Clip Range Destinations */}
          {activeTab === "notes" && (<div role="tabpanel" className="min-h-0 flex-1 space-y-3 overflow-y-auto p-3.5">
            {positionReady && timedRefs.length > 0 && (
              <VideoClipActions
                key={`clip-${material.material_id}:${effectiveRevision}`}
                materialId={material.material_id}
                materialTitle={title}
                revision={effectiveRevision}
                workspaceId={workspaceId}
                activeLocator={activeLocator}
                maxLocator={Math.max(refs.length, effectiveTranscript.length)}
                archived={archived}
              />
            )}

            {activeTab === "notes" && (
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-semibold text-[var(--foreground)]">
                  {videoText("all_video_notes")}
                </h3>
                <button
                  type="button"
                  onClick={startNote}
                  disabled={!activeCue}
                  className="inline-flex items-center gap-1 rounded-lg border border-border/75 px-2.5 py-1 dt-caption font-medium text-[var(--foreground)] hover:bg-[var(--muted)] disabled:opacity-40"
                >
                  <StickyNote size={11} />
                  {t("Add a note for this segment")}
                </button>
              </div>

              {allVideoNotes.length > 0 ? (
                <ul className="divide-y divide-[var(--border)] rounded-xl border border-border/65 bg-background/60">
                  {allVideoNotes.map((annotation) => {
                    const noteSec =
                      timeFromSourceHref(annotation.source_anchor) ?? 0;
                    const matchedSlideId = findSlideIdForTime(noteSec);
                    const isSyncedWithSlide = Boolean(
                      highlightedSlideId && matchedSlideId === highlightedSlideId,
                    );
                    return (
                      <li
                        key={annotation.annotation_id}
                        data-note-linked-highlight={isSyncedWithSlide ? "true" : undefined}
                        className={`flex items-start gap-3 px-3 py-2.5 transition-colors ${
                          isSyncedWithSlide ? "bg-primary/10" : ""
                        }`}
                      >
                        <button
                          type="button"
                          onClick={() => {
                            if (matchedSlideId) {
                              setHighlightedSlideId(matchedSlideId);
                            }
                            review(
                              noteSec,
                              annotation.material_revision,
                              annotation.locator,
                            );
                          }}
                          className="mt-0.5 shrink-0 rounded-md bg-primary/10 px-1.5 py-0.5 dt-caption font-semibold tabular-nums text-[var(--primary)] hover:bg-primary/15"
                        >
                          {formatMediaTime(noteSec)}
                        </button>
                        <div className="min-w-0 flex-1">
                          <p className="text-xs leading-relaxed text-[var(--foreground)]">
                            {annotation.note}
                          </p>
                          {annotation.quote && (
                            <p className="mt-1 line-clamp-2 dt-caption text-[var(--muted-foreground)]">
                              {annotation.quote}
                            </p>
                          )}
                        </div>
                        <div className="flex shrink-0 items-center gap-1">
                          <button
                            type="button"
                            onClick={() => editNote(annotation)}
                            aria-label={t("Edit note")}
                            className="rounded-md p-1 text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--primary)]"
                          >
                            <Pencil size={11} />
                          </button>
                          <button
                            type="button"
                            onClick={() => void removeMark(annotation)}
                            aria-label={t("Delete note")}
                            className="rounded-md p-1 text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--destructive)]"
                          >
                            <Trash2 size={11} />
                          </button>
                        </div>
                      </li>
                    );
                  })}
                </ul>
              ) : (
                <p className="rounded-xl border border-dashed border-border/70 p-5 text-center text-xs text-[var(--muted-foreground)]">
                  {videoText("no_video_notes_yet")}
                </p>
              )}
            </div>
            )}
          </div>)}

          {/* Tab 4: AI Study Results */}
          {activeTab === "ai" && (<div role="tabpanel" ref={scrollStageRef} className="min-h-0 flex-1 space-y-3 overflow-y-auto p-3.5">
            {!archived && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border/60 bg-muted/30 p-3">
                <div className="min-w-0">
                  <p className="text-xs font-semibold text-[var(--foreground)]">
                    {videoText("ai_tab_empty_title")}
                  </p>
                  <p className="mt-0.5 dt-caption text-[var(--muted-foreground)]">
                    {videoText("ai_tab_empty_body")}
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    disabled={!aiReady}
                    onClick={() => triggerAiTask("points")}
                    className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 text-xs font-medium text-[var(--primary-foreground)] disabled:opacity-40"
                  >
                    <ListChecks size={13} aria-hidden="true" />
                    {videoText("points")}
                  </button>
                  <button
                    type="button"
                    disabled={!aiReady}
                    onClick={() => triggerAiTask("article")}
                    className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-border/80 bg-[var(--background)] px-3 text-xs font-medium text-[var(--foreground)] hover:bg-[var(--muted)] disabled:opacity-40"
                  >
                    <FileText size={13} aria-hidden="true" />
                    {videoText("article")}
                  </button>
                </div>
              </div>
            )}

            {!archived && (
              <VideoStudyResults
                materialId={material.material_id}
                linkedSessionIds={linkedSessionIds}
                currentRevision={effectiveRevision}
              />
            )}
          </div>)}
        </div>
      </div>
    </div>
  );
}
