"use client";

import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import dynamic from "next/dynamic";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import {
  Activity,
  ArrowLeft,
  ArrowRight,
  ArrowUpRight,
  BookOpen,
  Globe,
  GraduationCap,
  HelpCircle,
  Loader2,
  PanelRight,
  RotateCw,
  ShieldCheck,
  SlidersHorizontal,
  Video,
  X,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import Tooltip from "@/shared/ui/Tooltip";
import { useVideoLearningText } from "@/hooks/useVideoLearningText";
import { NavigationHistoryButtons } from "@/components/layout/NavigationHistoryButtons";
import {
  BrowserSessionTabs,
} from "@/features/video-study/browser/BrowserSessionTabs";
import {
  deleteLectureCheckpoint,
  fetchLectureCheckpoints,
  upsertLectureCheckpoint,
  type LectureCheckpoint,
} from "@/features/video-study/api";
import { openVideoStudy, videoStudyLookup } from "@/lib/reading-workspace-api";
import { videoStudyRoute } from "@/lib/learning-routes";
import {
  cleanBrowserAddressInput,
  fetchBrowserDiagnostics,
  isSplitScreenOnlyProvider,
  runBrowserRepair,
  type BrowserDiagnostics,
  type BrowserStrategy,
  type LearningBrowserState,
  type LearningBrowserResult,
} from "@/lib/learning-browser";
import { youtubeVideoId } from "@/lib/reading-video-sources";

const BrowserDoctorPanel = dynamic(
  () => import("@/components/reading/library/BrowserDoctorPanel").then((m) => m.BrowserDoctorPanel),
  { ssr: false },
);

const BrowserStudySidecar = dynamic(
  () => import("@/components/reading/library/BrowserStudySidecar").then((m) => m.BrowserStudySidecar),
  { ssr: false },
);

const BILIBILI_CHANNELS = [
  { id: "bili-home", label: "B站公开课", url: "https://www.bilibili.com/c/knowledge/" },
  { id: "bili-songhao", label: "宋浩高数", url: "https://search.bilibili.com/all?keyword=%E5%AE%8B%E6%B5%A9+%E9%AB%98%E7%AD%89%E6%95%B0%E5%AD%A6" },
  { id: "bili-3b1b", label: "3B1B B站", url: "https://space.bilibili.com/88461692" },
  { id: "bili-cs", label: "408 / CS", url: "https://search.bilibili.com/all?keyword=%E8%AE%A1%E7%AE%97%E6%9C%BA+408+%E5%85%AC%E5%BC%80%E8%AF%BE" },
] as const;

const DOMESTIC_LECTURE_PLATFORMS = [
  { id: "mooc", label: "中国大学 MOOC", url: "https://www.icourse163.org/" },
  { id: "baidu-pan", label: "百度网盘", url: "https://pan.baidu.com/" },
  { id: "quark-pan", label: "夸克网盘", url: "https://pan.quark.cn/" },
  { id: "xuetangx", label: "学堂在线", url: "https://www.xuetangx.com/" },
  { id: "chaoxing", label: "超星学习通", url: "https://i.chaoxing.com/" },
  { id: "yuketang", label: "雨课堂", url: "https://www.yuketang.cn/" },
  { id: "open163", label: "网易公开课", url: "https://open.163.com/" },
  { id: "smartedu", label: "国家智慧教育", url: "https://www.smartedu.cn/" },
] as const;

const ACADEMIC_CHANNELS = [
  { id: "mit", label: "MIT OCW", url: "https://ocw.mit.edu/" },
  { id: "coursera", label: "Coursera", url: "https://www.coursera.org/" },
  { id: "edx", label: "edX", url: "https://www.edx.org/" },
  { id: "stanford", label: "Stanford Online", url: "https://www.youtube.com/@stanfordonline/videos" },
  { id: "3b1b", label: "3Blue1Brown", url: "https://www.youtube.com/@3blue1brown/videos" },
] as const;

const toolbarBtn =
  "inline-flex min-h-8 items-center justify-center gap-1.5 rounded-lg px-2.5 text-xs font-medium transition-colors hover:bg-[var(--muted)] disabled:cursor-not-allowed disabled:opacity-40 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]";

export default function LearningBrowserPage({
  embedded = false,
  onSwitchToLibrary,
}: {
  embedded?: boolean;
  onSwitchToLibrary?: () => void;
} = {}) {
  const { t } = useTranslation();
  const text = useVideoLearningText();
  const router = useRouter();
  const params = useSearchParams();

  const [available, setAvailable] = useState<boolean | null>(null);
  const [hasOverlay, setHasOverlay] = useState(false);
  const [address, setAddress] = useState("");
  const [state, setState] = useState<LearningBrowserState | null>(null);
  const [saved, setSaved] = useState(false);
  const [options, setOptions] = useState(false);
  const [help, setHelp] = useState(false);
  const [doctorOpen, setDoctorOpen] = useState(false);
  const [sidecarOpen, setSidecarOpen] = useState(() => params.get("sidecar") === "1");
  const [snapshotBackdrop, setSnapshotBackdrop] = useState<string>("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [shortcutSignal, setShortcutSignal] = useState<{ seq: number; action: string } | null>(null);
  const [campusInput, setCampusInput] = useState("");
  const [campusConfirmed, setCampusConfirmed] = useState(false);
  const [checkpoints, setCheckpoints] = useState<LectureCheckpoint[]>([]);

  const [diagnostics, setDiagnostics] = useState<BrowserDiagnostics | null>(null);
  const [checking, setChecking] = useState(false);
  const [repairing, setRepairing] = useState(false);
  const [repairBanner, setRepairBanner] = useState<{
    tone: "ok" | "warn" | "error";
    message: string;
  } | null>(null);

  const frame = useRef<HTMLDivElement>(null);
  const initial = useRef(params.get("url") || "");
  const initialSeekSec = useRef(Math.max(0, Number(params.get("t") || 0) || 0));
  const seekAppliedRef = useRef(false);
  const initialSeekUrl = useRef("");
  const initialNavigation = useRef<string | null>(null);
  const [selection, setSelection] = useState(0);
  const [seekWarning, setSeekWarning] = useState("");
  const activeStudy = useRef<LearningBrowserState | null>(null);
  const seekGeneration = useRef(0);
  const seeking = useRef(false);
  const lastSave = useRef<number | null>(null);
  const delayedSample = useRef<Parameters<typeof upsertLectureCheckpoint>[0] | null>(null);
  const writeQueue = useRef(Promise.resolve());
  const captureBusy = useRef(false);
  const mounted = useRef(true);
  const editingAddress = useRef(false);
  const autoCheckedErrorRef = useRef("");
  const dismissedUrlsRef = useRef<Set<string>>(new Set());

  const activeError = error || state?.error || "";
  const isNetworkLoadError =
    activeError === "browser_load_failed" || activeError === "browser_connection_failed";

  const flushProgress = useCallback(() => {
    const sample = delayedSample.current;
    delayedSample.current = null;
    if (!sample || dismissedUrlsRef.current.has(sample.canonical_url)) return;
    lastSave.current = Date.now();
    writeQueue.current = writeQueue.current.then(async () => {
      if (dismissedUrlsRef.current.has(sample.canonical_url)) return;
      const saved = await upsertLectureCheckpoint(sample);
      if (!saved || !mounted.current || dismissedUrlsRef.current.has(sample.canonical_url)) return;
      setCheckpoints(prev => [saved, ...prev.filter(item => item.tab_id !== saved.tab_id)].slice(0, 6));
    }).catch(() => {});
  }, []);

  const rememberPosition = useCallback((seconds: number | undefined, verifiedSeek: boolean) => {
    const live = activeStudy.current;
    const video = live?.video;
    if (!video || live.loading || seconds == null || !Number.isFinite(seconds) || seconds < 0 ||
        (seconds === 0 && !verifiedSeek) || dismissedUrlsRef.current.has(video.url)) return;
    delayedSample.current = {
      canonical_url: video.url, title: live.title || video.url, provider: video.provider,
      episode: video.episode, current_seconds: seconds, position_verified: verifiedSeek,
    };
    if (verifiedSeek || lastSave.current === null || Date.now() - lastSave.current >= 5000) flushProgress();
  }, [flushProgress]);

  useLayoutEffect(() => {
    activeStudy.current = state;
  }, [state]);

  const finishNavigation = useCallback(() => {
    seekGeneration.current++;
    seeking.current = false;
    flushProgress();
  }, [flushProgress]);

  useLayoutEffect(() => {
    lastSave.current = null;
    return finishNavigation;
  }, [finishNavigation, state?.video?.navigationId, state?.video?.url, state?.video?.episode]);

  const send = useCallback(async (action: string, payload?: unknown): Promise<LearningBrowserResult | undefined> => {
    const bridge = window.learningBrowser;
    if (!bridge) return;
    const isSeek = action === "seek" || action === "seek-delta";
    const isSample = action === "read-player-state";
    if (isSample && seeking.current) return;
    const epoch = isSeek ? ++seekGeneration.current : seekGeneration.current;
    if (isSeek) seeking.current = true;
    try {
      const result = await bridge.command(action, payload);
      if (!mounted.current) return;
      if (isSeek || isSample) {
        const video = activeStudy.current?.video;
        const sampled = result.video ?? result.state?.video;
        if (epoch !== seekGeneration.current || (sampled &&
            (sampled.navigationId !== video?.navigationId || sampled.url !== video?.url))) {
          return { ok: false, reason: "target_changed" as const };
        }
        if (result.ok) rememberPosition(isSeek ? result.seconds : result.player?.currentTime, isSeek);
        return result;
      }
      if (!result.ok) {
        setError(result.error || "browser_connection_failed");
      } else {
        setError("");
        if (result.state) setState(result.state);
      }
      return result;
    } catch (error) {
      if (isSeek || isSample) return { ok: false, reason: "not_ready" as const };
      throw error;
    } finally {
      if (isSeek && epoch === seekGeneration.current) seeking.current = false;
    }
  }, [rememberPosition]);

  const runCheck = useCallback(async () => {
    setChecking(true);
    try {
      const next = await fetchBrowserDiagnostics(true, state?.url || address);
      if (mounted.current) {
        setDiagnostics(next);
      }
    } catch {
      // Keep existing diagnostics or allow manual retry in panel.
    } finally {
      if (mounted.current) {
        setChecking(false);
      }
    }
  }, [address, state?.url]);

  const handleRepair = useCallback(
    async (opts?: { strategy?: BrowserStrategy; localPort?: number }) => {
      setRepairing(true);
      setRepairBanner(null);
      const targetUrl =
        state?.url ||
        (address
          ? address.startsWith("https://")
            ? address
            : "https://" + address
          : "https://www.youtube.com/");
      try {
        const { repair, state: repairedState } = await runBrowserRepair({
          strategy: opts?.strategy,
          localPort: opts?.localPort,
          url: targetUrl,
        });
        if (!mounted.current) return;
        setDiagnostics(repair.diagnostics);
        if (repairedState) {
          setState(repairedState);
          if (!repairedState.error) setError("");
        } else if (repair.repaired) {
          setError("");
        }

        if (repair.repaired) {
          const ms = repair.diagnostics.latency_ms ?? 1;
          setRepairBanner({
            tone: repair.diagnostics.fallback_active ? "warn" : "ok",
            message: text(
              repair.diagnostics.fallback_active ? "doctor_repaired_fallback" : "doctor_repaired_ok",
              { ms },
            ),
          });
          if (!repairedState?.error) {
            setDoctorOpen(false);
          }
        } else {
          setRepairBanner({
            tone: "error",
            message: text("doctor_repair_failed"),
          });
        }
      } catch {
        if (mounted.current) {
          setRepairBanner({
            tone: "error",
            message: text("doctor_repair_failed"),
          });
        }
      } finally {
        if (mounted.current) {
          setRepairing(false);
        }
      }
    },
    [address, state?.url, text],
  );

  const handleResetCache = useCallback(async () => {
    setRepairBanner(null);
    const targetUrl = state?.url || "https://www.youtube.com/";
    await send("clear");
    await send("open", { url: targetUrl });
  }, [send, state?.url]);

  const videoId = youtubeVideoId(state?.video?.url || "");
  useEffect(() => {
    setSaved(false);
    if (!videoId) return;
    const abort = new AbortController();
    void videoStudyLookup(videoId, abort.signal)
      .then((row) => {
        if (!abort.signal.aborted) setSaved(row.saved);
      })
      .catch(() => {});
    return () => abort.abort();
  }, [videoId]);

  useEffect(() => {
    const desktop = (window as Window & { deeptutorDesktop?: { hasTitleBarOverlay?: boolean } })
      .deeptutorDesktop;
    setHasOverlay(
      Boolean(
        desktop?.hasTitleBarOverlay ||
          document.documentElement.getAttribute("data-desktop-overlay") === "true",
      ),
    );
  }, []);

  // Automatically trigger one background diagnostic probe when a network/load failure occurs.
  useEffect(() => {
    if (!isNetworkLoadError) {
      autoCheckedErrorRef.current = "";
      return;
    }
    const sig = `${activeError}:${state?.url || address}`;
    if (autoCheckedErrorRef.current === sig) return;
    autoCheckedErrorRef.current = sig;
    void runCheck();
  }, [activeError, address, isNetworkLoadError, runCheck, state?.url]);

  useEffect(() => {
    mounted.current = true;
    const bridge = window.learningBrowser;
    setAvailable(!!bridge);
    if (!bridge) return;
    const off = bridge.onState((next) => {
      setState(next);
      if (!editingAddress.current) setAddress(next.url);
    });
    let active = true;
    let shortcutSeq = 0;
    const offShortcut = bridge.onShortcut?.((evt) => {
      if (evt.action === "seek-delta" && evt.ok) rememberPosition(evt.seconds, true);
      if (evt.action === "capture-board-frame" || evt.action === "crop-board-frame" || evt.action === "focus-note") {
        setSidecarOpen(true);
        setShortcutSignal({ seq: ++shortcutSeq, action: evt.action });
      }
    });
    void (async () => {
      const result = await send("state");
      if (!active) return;
      // R73/R77: When opened with no URL yet, show the Multi-Platform Lecture Study
      // Launchpad (Bilibili / MOOC / Netdisk / YouTube) instead of auto-stalling on a network site.
      const url = initial.current || result?.state?.url || "";
      if (url) {
        setAddress(url);
        const opened = await send("open", { url });
        if (active && opened?.ok && initialSeekSec.current > 0 && !initialSeekUrl.current) {
          // The initial state can still describe the previous page. Only a
          // completed open may authorize the launch-time playback request.
          initialSeekUrl.current = opened.state?.video?.url ?? "";
          setSelection(previous => previous + 1);
        }
      }
    })();
    return () => {
      active = false;
      mounted.current = false;
      off();
      offShortcut?.();
      void bridge.command("hide");
    };
  }, [rememberPosition, send]);

  // C5: Load recent-6 lightweight lecture checkpoints (single active WebContentsView)
  useEffect(() => {
    let active = true;
    void fetchLectureCheckpoints(6)
      .then((rows) => {
        if (active && rows.length > 0) setCheckpoints(rows);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);

  // The open sidecar already polls the player. Keep sampling without it,
  // independently of title changes or the default zero in browser state.
  useEffect(() => {
    if (!state?.video?.url || state.loading || sidecarOpen) return;
    const tick = () => {
      if (!document.hidden) void send("read-player-state");
    };
    const timer = window.setInterval(tick, 5000);
    return () => window.clearInterval(timer);
  }, [send, sidecarOpen, state?.loading, state?.video?.url, state?.video?.navigationId]);

  const handleSelectCheckpoint = useCallback(
    (ckpt: LectureCheckpoint) => {
      if (!ckpt.canonical_url) return;
      dismissedUrlsRef.current.delete(ckpt.canonical_url);
      editingAddress.current = false;
      setDoctorOpen(false);
      setAddress(ckpt.canonical_url);
      initialSeekSec.current = ckpt.current_seconds;
      initialSeekUrl.current = ckpt.canonical_url;
      initialNavigation.current = null;
      seekAppliedRef.current = false;
      setSelection(previous => previous + 1);
      void send("open", { url: ckpt.canonical_url });
    },
    [send],
  );

  const handleCloseCheckpoint = useCallback(
    (ckpt: LectureCheckpoint) => {
      dismissedUrlsRef.current.add(ckpt.canonical_url);
      const currentActiveUrl = state?.video?.url || state?.url || "";
      const closingActive = Boolean(currentActiveUrl && currentActiveUrl === ckpt.canonical_url);
      const remaining = checkpoints.filter((item) => item.tab_id !== ckpt.tab_id);
      setCheckpoints(remaining);
      void deleteLectureCheckpoint(ckpt.tab_id);

      if (closingActive) {
        if (remaining.length > 0) {
          handleSelectCheckpoint(remaining[0]);
        } else {
          editingAddress.current = false;
          setAddress("");
          setSidecarOpen(false);
          setState((prev) =>
            prev ? { ...prev, url: "", title: "", error: "", video: null } : prev,
          );
          void send("hide");
        }
      }
    },
    [checkpoints, handleSelectCheckpoint, send, state?.url, state?.video?.url],
  );

  // V2-P0 C1: Verified 10s jitter-resistant auto-seek when launched from a Practice card jump-back (`?url=...&t=125`)
  const seekVideoUrl = state?.video?.url;
  const seekKey = JSON.stringify([seekVideoUrl, state?.video?.navigationId, state?.video?.episode]);
  useEffect(() => {
    if (!selection || seekAppliedRef.current || initialSeekSec.current <= 0 || !seekVideoUrl || state?.loading) return;
    if (initialSeekUrl.current && seekVideoUrl !== initialSeekUrl.current) return;
    initialNavigation.current ??= seekKey;
    if (initialNavigation.current !== seekKey) return;
    const target = initialSeekSec.current;
    let active = true;
    let timer: number | undefined;
    const apply = async (retries: number) => {
      const result = await send("seek", { seconds: target, verify: true, maxWaitMs: 10000 });
      if (!active) return;
      if (result?.ok && Number.isFinite(result.seconds)) {
        seekAppliedRef.current = true;
        setSeekWarning("");
      } else if (result?.reason === "not_ready" && retries > 0) {
        timer = window.setTimeout(() => void apply(retries - 1), 1200);
      } else {
        if (result?.reason === "user_scrubbed" || result?.reason === "target_changed") {
          initialSeekSec.current = 0;
        }
        setSeekWarning(result?.reason === "user_scrubbed" ? "moved" : "failed");
      }
    };
    void apply(2);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [send, selection, state?.loading, seekVideoUrl, seekKey]);

  // Keep native WebContentsView bounds synchronized and tuck it with a snapshot backdrop
  // whenever an error surface, Command Palette (⌘K), or dialog covers the viewport.
  useEffect(() => {
    const bridge = window.learningBrowser;
    if (!bridge) return;
    let raf = 0;
    let last = "";
    let wasCovered = false;
    let coverSeq = 0;
    const bounds = () => {
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(() => {
        if (!frame.current) return;
        const dialogCovered = Array.from(
          document.querySelectorAll('[role="dialog"], [aria-modal="true"]'),
        ).some((node) => (node as HTMLElement).offsetHeight > 0);
        const covered = document.hidden || doctorOpen || isNetworkLoadError || dialogCovered;
        const r = frame.current.getBoundingClientRect();
        const box = covered ? null : { x: r.x, y: r.y, width: r.width, height: r.height };
        const key = JSON.stringify(box);
        if (key === last) return;
        last = key;
        const seq = ++coverSeq;
        if (covered && !wasCovered && state?.url && !isNetworkLoadError) {
          wasCovered = true;
          void bridge
            .command("snapshot-backdrop")
            .then((snap) => {
              if (mounted.current && seq === coverSeq && snap?.ok && snap.frame?.dataUrl) {
                setSnapshotBackdrop(snap.frame.dataUrl);
              }
            })
            .finally(() => {
              if (seq === coverSeq) {
                void bridge.command("bounds", null);
              }
            });
          return;
        }
        wasCovered = covered;
        if (!covered) setSnapshotBackdrop("");
        void bridge.command("bounds", box);
      });
    };
    const resize = new ResizeObserver(bounds);
    if (frame.current) resize.observe(frame.current);
    const mutations = new MutationObserver(bounds);
    mutations.observe(document.body, {
      childList: true,
      subtree: true,
      attributes: true,
      attributeFilter: ["aria-modal", "role", "hidden"],
    });
    window.addEventListener("resize", bounds);
    window.addEventListener("scroll", bounds, true);
    document.addEventListener("visibilitychange", bounds);
    bounds();
    return () => {
      resize.disconnect();
      mutations.disconnect();
      cancelAnimationFrame(raf);
      window.removeEventListener("resize", bounds);
      window.removeEventListener("scroll", bounds, true);
      document.removeEventListener("visibilitychange", bounds);
    };
  }, [doctorOpen, isNetworkLoadError, options, help, sidecarOpen, state?.url]);

  async function open(rawUrl: string) {
    const clean = cleanBrowserAddressInput(rawUrl);
    if (!clean) return;
    dismissedUrlsRef.current.delete(clean);
    editingAddress.current = false;
    setDoctorOpen(false);
    setAddress(clean);
    await send("open", { url: clean });
  }

  async function learn() {
    if (!state?.video) return;
    // R73/R77: Bilibili and authenticated domestic lecture platforms (MOOC, Baidu/Quark
    // Netdisk, XuetangX, Chaoxing) stay in-place inside the native WebContentsView and
    // open the right Split-Screen Lecture Workbench without scraping/downloading streams.
    if (isSplitScreenOnlyProvider(state.video.provider)) {
      setSidecarOpen(true);
      return;
    }
    if (captureBusy.current) return;
    captureBusy.current = true;
    setBusy(true);
    setError("");
    try {
      const captured = await send("capture");
      if (!captured?.ok || !captured.video) return;
      const video = captured.video;
      if (isSplitScreenOnlyProvider(video.provider)) {
        setSidecarOpen(true);
        return;
      }
      const target = await openVideoStudy(video.url, video.title);
      await send("hide");
      router.push(
        videoStudyRoute(
          target,
          video.seconds,
          undefined,
          new URL(video.url).searchParams.get("list") || "",
        ),
      );
    } catch {
      setError("browser_import_failed");
    } finally {
      captureBusy.current = false;
      if (mounted.current) setBusy(false);
    }
  }

  const focusModeEnabled =
    state?.focusMode ??
    (state?.filters?.focusMode !== false && !state?.filters?.reveal);
  const shieldPaused = !focusModeEnabled;
  const shieldLabel = focusModeEnabled
    ? t("Focus mode")
    : text("shield_badge_paused");

  const fallbackActive = Boolean(state?.fallbackActive || diagnostics?.fallback_active);
  const doctorTone = isNetworkLoadError ? "error" : fallbackActive ? "warn" : "ok";
  const doctorLabel = isNetworkLoadError
    ? text("doctor_trigger_issue")
    : fallbackActive
      ? text("doctor_trigger_fallback")
      : text("doctor_trigger");

  return (
    <div
      className="flex h-full min-h-0 flex-col bg-[var(--background)] text-[var(--foreground)]"
      data-learning-browser
    >
      <div
        data-browser-chrome
        className="shrink-0 border-b border-[var(--border)] bg-[var(--background)]"
      >
        <h1 className="sr-only">{text("browser_title")}</h1>

        {/* Row 1: Top Titlebar-Safe Navigation & Persistent Self-Check Controls (reserves 144px right inset on Windows overlay) */}
        <form
          data-desktop-titlebar="true"
          data-window-drag="true"
          className={`flex min-h-[44px] min-w-0 items-center gap-1 px-3 py-1.5 sm:pl-4 ${
            hasOverlay ? "pr-[144px]" : "sm:pr-4"
          }`}
          onSubmit={(e) => {
            e.preventDefault();
            void open(address);
          }}
        >
          <div data-no-drag="true" className="flex shrink-0 items-center gap-1">
            <NavigationHistoryButtons
              pathname="/learning/video-browser"
              fallbackHref="/learning/watching"
            />
            <span aria-hidden="true" className="mx-0.5 h-4 w-px shrink-0 bg-[var(--border)]" />
            {embedded && onSwitchToLibrary ? (
              <button
                type="button"
                onClick={onSwitchToLibrary}
                className="inline-flex min-h-8 shrink-0 items-center gap-1.5 rounded-lg px-2 text-xs font-semibold hover:bg-[var(--muted)]"
                aria-label={text("browser_library")}
              >
                <BookOpen size={15} aria-hidden="true" />
                <span>{text("browser_library")}</span>
              </button>
            ) : (
              <Link
                href="/learning/watching"
                className="inline-flex min-h-8 shrink-0 items-center gap-1.5 rounded-lg px-2 text-xs font-semibold hover:bg-[var(--muted)]"
                aria-label={text("browser_library")}
              >
                <BookOpen size={15} aria-hidden="true" />
                <span>{text("browser_library")}</span>
              </Link>
            )}
            <span aria-hidden="true" className="mx-0.5 h-4 w-px shrink-0 bg-[var(--border)]" />
            <div className="flex shrink-0 items-center gap-0.5 rounded-lg bg-secondary/45 px-1 py-0.5">
              <Globe
                size={13}
                aria-hidden="true"
                className="mx-1 hidden shrink-0 text-[var(--muted-foreground)] sm:block"
              />
              <Tooltip label={text("browser_back")} side="bottom" suppressed={!state?.canGoBack}>
                <button
                  type="button"
                  data-testid="learning-browser-web-back"
                  className="size-7 shrink-0 rounded-md hover:bg-[var(--muted)] disabled:opacity-35"
                  aria-label={text("browser_back")}
                  disabled={!state?.canGoBack}
                  onClick={() => void send("back")}
                >
                  <ArrowLeft size={14} className="mx-auto" aria-hidden="true" />
                </button>
              </Tooltip>
              <Tooltip label={text("browser_forward")} side="bottom" suppressed={!state?.canGoForward}>
                <button
                  type="button"
                  data-testid="learning-browser-web-forward"
                  className="hidden size-7 shrink-0 rounded-md hover:bg-[var(--muted)] disabled:opacity-35 sm:block"
                  aria-label={text("browser_forward")}
                  disabled={!state?.canGoForward}
                  onClick={() => void send("forward")}
                >
                  <ArrowRight size={14} className="mx-auto" aria-hidden="true" />
                </button>
              </Tooltip>
              <Tooltip
                label={text(state?.loading ? "browser_stop" : "browser_reload")}
                side="bottom"
                suppressed={!state?.url}
              >
                <button
                  type="button"
                  data-testid="learning-browser-web-reload"
                  className="size-7 shrink-0 rounded-md hover:bg-[var(--muted)] disabled:opacity-35"
                  aria-label={text(state?.loading ? "browser_stop" : "browser_reload")}
                  disabled={!state?.url}
                  onClick={() => void send(state?.loading ? "stop" : "reload")}
                >
                  {state?.loading ? (
                    <X size={14} className="mx-auto" aria-hidden="true" />
                  ) : (
                    <RotateCw size={14} className="mx-auto" aria-hidden="true" />
                  )}
                </button>
              </Tooltip>
            </div>
          </div>

          <label
            data-no-drag="true"
            className="flex min-w-[140px] flex-1 items-center rounded-lg border border-[var(--border)] bg-[var(--card)] px-2 focus-within:border-[var(--muted-foreground)]"
          >
            <input
              aria-label={text("browser_address")}
              className="h-8 min-w-0 flex-1 bg-transparent px-1 text-[13px] outline-none"
              value={address}
              onFocus={() => {
                editingAddress.current = true;
              }}
              onBlur={() => {
                editingAddress.current = false;
              }}
              onChange={(e) => setAddress(e.target.value)}
              placeholder={text("browser_address")}
              spellCheck={false}
            />
            <button
              type="submit"
              aria-label={text("browser_go")}
              className="rounded p-1.5 hover:bg-[var(--muted)] disabled:opacity-40"
              disabled={!available}
            >
              <ArrowUpRight size={14} />
            </button>
          </label>

          {/* Right Action Cluster — safely left of Windows native window caption buttons */}
          <div data-no-drag="true" className="flex shrink-0 items-center gap-1">
            <button
              type="button"
              data-testid="learning-browser-shield-pill"
              aria-expanded={options}
              onClick={() => {
                setOptions(!options);
                setHelp(false);
                setDoctorOpen(false);
              }}
              className={`hidden shrink-0 items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-medium transition-colors lg:inline-flex ${
                shieldPaused
                  ? "border-[var(--border)] bg-[var(--muted)] text-[var(--muted-foreground)]"
                  : "border-primary/30 bg-primary/10 text-[var(--primary)] hover:bg-primary/15"
              }`}
            >
              <ShieldCheck size={13.5} aria-hidden="true" />
              <span className="whitespace-nowrap">{shieldLabel}</span>
            </button>

            {/* Always-Resident Browser Self-Check & 1-Click Auto-Repair Trigger */}
            <button
              type="button"
              data-testid="browser-doctor-trigger"
              aria-expanded={doctorOpen}
              aria-haspopup="dialog"
              onClick={() => {
                const next = !doctorOpen;
                setDoctorOpen(next);
                if (next) {
                  setOptions(false);
                  setHelp(false);
                  void runCheck();
                }
              }}
              className={`inline-flex min-h-8 shrink-0 items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-medium transition-colors ${
                doctorTone === "error"
                  ? "border-destructive/40 bg-destructive/10 text-[var(--destructive)] hover:bg-destructive/15"
                  : doctorTone === "warn"
                    ? "border-amber-500/35 bg-amber-500/10 text-amber-700 hover:bg-amber-500/15 dark:text-amber-300"
                    : doctorOpen
                      ? "border-primary/40 bg-primary/12 text-[var(--primary)]"
                      : "border-[var(--border)] bg-secondary/45 text-[var(--foreground)] hover:bg-[var(--muted)]"
              }`}
            >
              <span
                aria-hidden="true"
                className={`size-2 shrink-0 rounded-full ${
                  doctorTone === "error"
                    ? "animate-pulse bg-[var(--destructive)]"
                    : doctorTone === "warn"
                      ? "bg-amber-500"
                      : "bg-emerald-500"
                }`}
              />
              <Activity size={13.5} className="hidden sm:block" aria-hidden="true" />
              <span className="whitespace-nowrap">{doctorLabel}</span>
            </button>

            <button
              type="button"
              className="inline-flex size-8 shrink-0 items-center justify-center rounded-lg hover:bg-[var(--muted)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
              aria-expanded={options}
              aria-label={text("browse_options")}
              onClick={() => {
                setOptions(!options);
                setHelp(false);
                setDoctorOpen(false);
              }}
            >
              <SlidersHorizontal size={15} />
            </button>
          </div>
        </form>

        {/* Row 2: Academic Quick-Channels + Clean Left-Aligned Video Study Handoff */}
        <div className="flex min-w-0 items-center justify-between gap-3 border-t border-border/60 px-3 py-1.5 sm:px-4">
          <div className="flex min-w-0 flex-1 items-center gap-1 overflow-x-auto">
            <span className="inline-flex shrink-0 items-center gap-1 pr-1 text-[11px] font-medium text-[var(--muted-foreground)]">
              <GraduationCap size={13} className="text-[var(--primary)]" aria-hidden="true" />
              <span>{text("academic_quick_channels")}</span>
            </span>
            {BILIBILI_CHANNELS.map((channel) => (
              <button
                key={channel.id}
                type="button"
                disabled={!available}
                onClick={() => void open(channel.url)}
                className="shrink-0 whitespace-nowrap rounded-md border border-primary/30 bg-primary/8 px-2 py-0.5 text-[11px] font-medium text-[var(--primary)] transition-colors hover:bg-primary/14 disabled:opacity-40"
              >
                {channel.label}
              </button>
            ))}
            {DOMESTIC_LECTURE_PLATFORMS.map((platform) => (
              <button
                key={platform.id}
                type="button"
                disabled={!available}
                onClick={() => void open(platform.url)}
                className="shrink-0 whitespace-nowrap rounded-md border border-emerald-500/30 bg-emerald-500/8 px-2 py-0.5 text-[11px] font-medium text-emerald-700 transition-colors hover:bg-emerald-500/14 disabled:opacity-40 dark:text-emerald-300"
              >
                {platform.label}
              </button>
            ))}
            {ACADEMIC_CHANNELS.map((channel) => (
              <button
                key={channel.id}
                type="button"
                disabled={!available}
                onClick={() => void open(channel.url)}
                className="shrink-0 whitespace-nowrap rounded-md border border-border/65 bg-secondary/40 px-2 py-0.5 text-[11px] font-medium text-[var(--foreground)] transition-colors hover:border-ring/50 hover:bg-[var(--muted)] disabled:opacity-40"
              >
                {channel.label}
              </button>
            ))}
            <button
              type="button"
              disabled={!available}
              onClick={() => void open("https://www.youtube.com/")}
              className="shrink-0 whitespace-nowrap rounded-md px-2 py-0.5 text-[11px] text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)] disabled:opacity-40"
            >
              {text("youtube_home")}
            </button>
          </div>

          <div
            data-video-handoff
            className="flex shrink-0 items-center gap-2.5 border-l border-border/60 pl-3"
          >
            <Video
              size={15}
              aria-hidden="true"
              className="hidden shrink-0 text-[var(--primary)] md:block"
            />
            <div className="hidden min-w-0 max-w-[200px] text-left md:block xl:max-w-[280px]">
              <p className="truncate text-xs font-semibold">
                {state?.video ? state.title || text("current_video") : text("choose_video")}
              </p>
              <p className="hidden truncate text-[11px] text-[var(--muted-foreground)] 2xl:block">
                {text(state?.video ? "watch_study_hint" : "choose_video_hint")}
              </p>
            </div>
            <button
              type="button"
              data-testid="learning-browser-sidecar-toggle"
              disabled={!available}
              onClick={() => setSidecarOpen((prev) => !prev)}
              className={`inline-flex min-h-8 shrink-0 items-center justify-center gap-1.5 rounded-lg border px-2.5 text-xs font-medium transition disabled:opacity-40 ${
                sidecarOpen
                  ? "border-primary/40 bg-primary/12 text-[var(--primary)]"
                  : "border-border bg-secondary/45 text-[var(--foreground)] hover:bg-[var(--muted)]"
              }`}
            >
              <PanelRight size={14} aria-hidden="true" />
              <span className="whitespace-nowrap">
                {sidecarOpen ? t("Immersive full left") : t("Split-screen study")}
              </span>
            </button>
            <button
              type="button"
              className="inline-flex min-h-8 shrink-0 items-center justify-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 text-xs font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-95 disabled:bg-[var(--muted)] disabled:text-[var(--muted-foreground)]"
              aria-label={text(saved ? "continue_video" : "browser_learn")}
              disabled={!state?.video || busy || !available}
              onClick={() => void learn()}
            >
              {busy ? (
                <Loader2 size={14} className="animate-spin motion-reduce:animate-none" />
              ) : (
                <BookOpen size={14} />
              )}
              <span className="whitespace-nowrap">
                {isSplitScreenOnlyProvider(state?.video?.provider)
                  ? t("Study beside 1080P")
                  : text(saved ? "continue_video" : "browser_learn")}
              </span>
            </button>
          </div>
        </div>

        {seekWarning && (
          <div role="status" className="px-3 py-1 text-xs text-[var(--muted-foreground)]">
            {seekWarning === "moved" ? t("lecture.sidecar.seekMoved") : t("lecture.sidecar.seekFailed")}
          </div>
        )}
        {/* C5: Single-active-view recent-6 lightweight lecture checkpoint switcher */}
        <BrowserSessionTabs
          checkpoints={checkpoints}
          activeUrl={state?.video?.url || state?.url}
          onSelect={handleSelectCheckpoint}
          onClose={handleCloseCheckpoint}
        />

        {/* Collapsible Pure-CSS Focus Mode & Connection Options */}
        {options && (
          <div
            className="space-y-1.5 border-t border-[var(--border)] px-3 py-2 text-xs sm:px-4"
            data-browser-options
          >
            <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
              <label className="flex min-h-7 cursor-pointer items-center gap-2 font-medium text-[var(--foreground)]">
                <input
                  type="checkbox"
                  data-testid="browser-focus-mode-toggle"
                  disabled={!available}
                  checked={focusModeEnabled}
                  onChange={(event) =>
                    void send("focus", {
                      focusMode: event.target.checked,
                      reveal: !event.target.checked,
                    })
                  }
                />
                <span>{t("Focus mode")}</span>
              </label>
              <span className="text-[11px] text-[var(--muted-foreground)]">
                {t("Hide recommendation sidebars and comment sections using pure CSS without filtering any video topics.")}
              </span>
              <Link
                className="text-[var(--muted-foreground)] underline underline-offset-4 hover:text-[var(--foreground)]"
                href="/settings/network#integrated-connection"
              >
                {text("browser_network_settings")}
              </Link>
              <button
                type="button"
                className={toolbarBtn}
                aria-expanded={help}
                onClick={() => setHelp(!help)}
              >
                <HelpCircle size={14} />
                {text("browser_help")}
              </button>
            </div>
            {/* D-VID-2b: Advanced Campus Intranet Lecture Capture Exemption (exact host:port, non-loopback) */}
            <details className="pt-1 text-[11px] text-[var(--muted-foreground)]">
              <summary className="cursor-pointer select-none font-medium text-[var(--foreground)]">
                {t("Campus Intranet Lecture Capture Exemption")}
              </summary>
              <div className="mt-1.5 flex flex-wrap items-center gap-2">
                <input
                  type="text"
                  value={campusInput}
                  onChange={(e) => setCampusInput(e.target.value)}
                  placeholder={t("browser.campusIntranetPlaceholder")}
                  className="h-7 min-w-[200px] rounded-md border border-[var(--border)] bg-[var(--background)] px-2 text-xs text-[var(--foreground)]"
                />
                <label className="flex cursor-pointer items-center gap-1.5">
                  <input
                    type="checkbox"
                    checked={campusConfirmed}
                    onChange={(e) => setCampusConfirmed(e.target.checked)}
                  />
                  <span>{t("I confirm this is a trusted campus lecture server (downloads stay disabled)")}</span>
                </label>
                <button
                  type="button"
                  disabled={!campusConfirmed || !campusInput.trim()}
                  onClick={() => {
                    const target = campusInput.trim();
                    void send("trust-campus-intranet", { origin: target, confirmed: true }).then((res) => {
                      if (res?.ok) {
                        setCampusInput("");
                        setCampusConfirmed(false);
                        void open(target);
                      }
                    });
                  }}
                  className="rounded-md border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-xs font-medium text-[var(--foreground)] disabled:opacity-50"
                >
                  {t("Allow campus host")}
                </button>
              </div>
            </details>
          </div>
        )}

        {/* D-VID-2b: Persistent unencrypted campus-intranet notice */}
        {state?.intranetActive && (
          <div
            role="status"
            data-testid="browser-intranet-banner"
            className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--warning)] bg-[var(--warning-surface)] px-3 py-1.5 text-xs text-[var(--warning-foreground)] sm:px-4"
          >
            <span>
              {t("Campus intranet lecture mode active — downloads disabled; backend SSRF protection remains enforced.")}
            </span>
          </div>
        )}

        {/* C4: 1-time 180s Ephemeral Auth Pass confirmation bar */}
        {state?.pendingSsoHost && state?.pendingSsoUrl && (
          <div
            role="status"
            data-testid="browser-sso-approval-banner"
            className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border)] bg-[var(--card)] px-3 py-1.5 text-xs sm:px-4"
          >
            <span className="text-[var(--foreground)]">
              {t("Allow one-time sign-in redirect to {{host}} (expires in 3 minutes)?", {
                host: state.pendingSsoHost,
              })}
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => void send("approve-ephemeral-auth", { url: state.pendingSsoUrl })}
                className="rounded-md bg-[var(--primary)] px-2.5 py-1 text-xs font-medium text-[var(--primary-foreground)]"
              >
                {t("Allow once")}
              </button>
              <button
                type="button"
                onClick={() => void send("dismiss-ephemeral-auth")}
                className="rounded-md border border-[var(--border)] px-2.5 py-1 text-xs text-[var(--muted-foreground)]"
              >
                {t("Dismiss")}
              </button>
            </div>
          </div>
        )}

        {/* C6: Focus Mode 2.0 auto-fallback gentle notice */}
        {state?.focusAutoFallback && (
          <div
            role="status"
            className="border-t border-[var(--border)] bg-[var(--muted)] px-3 py-1.5 text-xs text-[var(--muted-foreground)] sm:px-4"
          >
            {t("Site layout changed — Focus Mode paused automatically so your video stays visible.")}
          </div>
        )}

        {help && (
          <div className="max-w-[70ch] space-y-1.5 border-t border-border/60 px-3 py-2 text-xs leading-6 text-[var(--muted-foreground)] sm:px-4">
            <p>{text("browser_guide")}</p>
            <p>{text("browser_privacy")}</p>
            <p>{text("browser_limits")}</p>
            <button
              type="button"
              className="underline underline-offset-4"
              onClick={() => void send("clear")}
            >
              {text("browser_clear")}
            </button>
          </div>
        )}

        {/* Accessible alert banner for import/policy/load notices */}
        {activeError && (
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-destructive/20 bg-destructive/6 px-3 py-1.5 sm:px-4">
            <p role="alert" className="text-xs leading-5 text-[var(--destructive)]">
              {text(activeError)}
            </p>
            {!isNetworkLoadError && activeError === "browser_shorts_blocked" && (
              <button
                type="button"
                onClick={() => void send("topics", { reveal: true })}
                className="text-xs font-medium text-[var(--primary)] underline underline-offset-4"
              >
                {text("show_temporarily")}
              </button>
            )}
          </div>
        )}
      </div>

      {/* Main Split-Screen Area: Left 1080P Native WebContentsView + Right In-Place Study Workbench */}
      <div className="flex min-h-0 flex-1 overflow-hidden">
        <div
          ref={frame}
          className="relative min-h-0 flex-1 overflow-y-auto bg-[var(--muted)]"
          data-browser-viewport
        >
          {/* Snapshot backdrop prevents white-hole flash when Command Palette / Doctor hides native view */}
          {snapshotBackdrop && !isNetworkLoadError && (
            /* eslint-disable-next-line @next/next/no-img-element */
            <img
              src={snapshotBackdrop}
              alt=""
              aria-hidden="true"
              className="pointer-events-none absolute inset-0 h-full w-full object-cover opacity-90"
            />
          )}

          {/* Floating Resident Self-Check & Auto-Repair Panel (when opened manually via toolbar) */}
          {doctorOpen && !isNetworkLoadError && (
            <div className="relative z-10 flex justify-end p-3 sm:p-4">
              <BrowserDoctorPanel
                variant="popover"
                available={available}
                targetUrl={state?.url || address || "https://www.youtube.com/"}
                errorDetail={state?.errorDetail}
                diagnostics={diagnostics}
                checking={checking}
                repairing={repairing}
                repairBanner={repairBanner}
                onRunCheck={() => void runCheck()}
                onRunRepair={(opts) => void handleRepair(opts)}
                onResetCache={() => void handleResetCache()}
                onClose={() => setDoctorOpen(false)}
              />
            </div>
          )}

          {/* Automatic Inline Diagnostic & 1-Click Auto-Repair Card when page fails to load */}
          {isNetworkLoadError ? (
            <div className="flex min-h-full items-center justify-center p-4 sm:p-8">
              <BrowserDoctorPanel
                variant="inline"
                available={available}
                targetUrl={state?.url || address || "https://www.youtube.com/"}
                errorKey={activeError}
                errorDetail={state?.errorDetail}
                diagnostics={diagnostics}
                checking={checking}
                repairing={repairing}
                repairBanner={repairBanner}
                onRunCheck={() => void runCheck()}
                onRunRepair={(opts) => void handleRepair(opts)}
                onResetCache={() => void handleResetCache()}
              />
            </div>
          ) : (
            !state?.url &&
            !doctorOpen && (
              <div
                data-testid="dual-platform-launchpad"
                className="mx-auto flex h-full max-w-3xl flex-col justify-center px-8 py-10"
              >
                <h2 className="text-xl font-semibold text-[var(--foreground)]">
                  {t("Multi-Platform Lecture Study Launchpad")}
                </h2>
                <p className="mt-2 text-sm leading-relaxed text-[var(--muted-foreground)]">
                  {available === false
                    ? text("browser_desktop_only")
                    : t("Sign in to your own Bilibili, MOOC, Baidu/Quark Netdisk, XuetangX, or YouTube courses locally — zero stream downloading, full live transcription, blackboard OCR, and review card generation.")}
                </p>
                {available !== false ? (
                  <div className="mt-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                    <div className="rounded-2xl border border-primary/25 bg-[var(--card)] p-4">
                      <p className="text-sm font-semibold text-[var(--foreground)]">
                        {t("Bilibili Open Courses (Direct 1080P)")}
                      </p>
                      <p className="mt-1 text-xs text-[var(--muted-foreground)]">
                        {t("Direct domestic connection · Multi-P preserved · Alt+S snaps blackboard")}
                      </p>
                      <div className="mt-3 flex flex-wrap gap-1.5">
                        {BILIBILI_CHANNELS.map((ch) => (
                          <button
                            key={ch.id}
                            type="button"
                            onClick={() => void open(ch.url)}
                            className="rounded-lg border border-primary/30 bg-primary/10 px-2.5 py-1 text-xs font-medium text-[var(--primary)] hover:bg-primary/15"
                          >
                            {ch.label}
                          </button>
                        ))}
                      </div>
                    </div>
                    <div className="rounded-2xl border border-emerald-500/25 bg-[var(--card)] p-4">
                      <p className="text-sm font-semibold text-[var(--foreground)]">
                        {t("MOOC & Cloud Drive Courses")}
                      </p>
                      <p className="mt-1 text-xs text-[var(--muted-foreground)]">
                        {t("Sign in locally inside the browser · Live tab-audio ASR + chapter concept map")}
                      </p>
                      <div className="mt-3 flex flex-wrap gap-1.5">
                        {DOMESTIC_LECTURE_PLATFORMS.map((platform) => (
                          <button
                            key={platform.id}
                            type="button"
                            data-testid={`launchpad-platform-${platform.id}`}
                            onClick={() => void open(platform.url)}
                            className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1 text-xs font-medium text-emerald-700 hover:bg-emerald-500/15 dark:text-emerald-300"
                          >
                            {platform.label}
                          </button>
                        ))}
                      </div>
                    </div>
                    <div className="rounded-2xl border border-border bg-[var(--card)] p-4">
                      <p className="text-sm font-semibold text-[var(--foreground)]">
                        {t("YouTube Academic Courses")}
                      </p>
                      <p className="mt-1 text-xs text-[var(--muted-foreground)]">
                        {t("Smart local proxy auto-routing · Focus shield active")}
                      </p>
                      <div className="mt-3 flex flex-wrap gap-1.5">
                        {ACADEMIC_CHANNELS.map((ch) => (
                          <button
                            key={ch.id}
                            type="button"
                            onClick={() => void open(ch.url)}
                            className="rounded-lg border border-border bg-secondary/50 px-2.5 py-1 text-xs font-medium text-[var(--foreground)] hover:bg-secondary"
                          >
                            {ch.label}
                          </button>
                        ))}
                      </div>
                    </div>
                  </div>
                ) : (
                  <div className="mt-5 flex flex-wrap items-center gap-2.5">
                    {embedded && onSwitchToLibrary ? (
                      <button
                        type="button"
                        onClick={onSwitchToLibrary}
                        className="inline-flex h-9 items-center gap-1.5 rounded-xl bg-[var(--primary)] px-4 text-xs font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-90"
                      >
                        <ArrowLeft size={14} aria-hidden="true" />
                        <span>{t("Back to video learning", { defaultValue: "返回视频学习（粘贴链接 / 上传视频）" })}</span>
                      </button>
                    ) : (
                      <Link
                        href="/learning/watching"
                        className="inline-flex h-9 items-center gap-1.5 rounded-xl bg-[var(--primary)] px-4 text-xs font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-90"
                      >
                        <ArrowLeft size={14} aria-hidden="true" />
                        <span>{t("Back to video learning", { defaultValue: "返回视频学习（粘贴链接 / 上传视频）" })}</span>
                      </Link>
                    )}
                    <Link
                      href="/learning"
                      className="inline-flex h-9 items-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--card)] px-3.5 text-xs font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)]"
                    >
                      <BookOpen size={14} aria-hidden="true" />
                      <span>{t("Back to learning hub", { defaultValue: "返回学习中心" })}</span>
                    </Link>
                  </div>
                )}
              </div>
            )
          )}
        </div>

        {sidecarOpen && available !== false && (
          <BrowserStudySidecar
            key={JSON.stringify([state?.video?.navigationId, state?.video?.provider, state?.video?.url, state?.video?.episode])}
            video={state?.video ?? null}
            boardEnabled={state?.autoBoardEnabled}
            title={state?.title || ""}
            onCommand={send}
            shortcutSignal={shortcutSignal}
            onShortcutConsumed={(seq) => setShortcutSignal(current => current?.seq === seq ? null : current)}
            onCollapseImmersive={() => setSidecarOpen(false)}
          />
        )}
      </div>
    </div>
  );
}
