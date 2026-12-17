"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  ArrowRight,
  ArrowUpRight,
  Compass,
  Loader2,
  PlayCircle,
  Search,
  Upload,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import QuietLoading from "@/components/common/QuietLoading";
import {
  LearningEmptyState,
  LearningErrorState,
  LearningShell,
  LearningSkeleton,
} from "@/components/learning/LearningShell";
const InvidiousAccountFeedback = dynamic(
  () => import("@/components/reading/library/InvidiousAccountFeedback"),
  { ssr: false },
);
import {
  displayUrl,
  formatDuration,
  MaterialGlyph,
  relativeDate,
  sourceKindKey,
} from "@/components/reading/library/shared";
import { useVideoLearningText } from "@/hooks/useVideoLearningText";
import { learningLibrary } from "@/lib/learning-library";
import {
  readingCollectionRoute,
  READING_MATERIALS,
  videoStudyRoute,
} from "@/lib/learning-routes";
import {
  openVideoStudy,
  type ReadingLibraryMaterial,
  type ReadingWorkspace,
} from "@/lib/reading-workspace-api";
import { openOrReuseReadingWorkspace } from "@/lib/reading-workspace-reuse";
import {
  youtubeEntryTime,
  youtubeVideoId,
} from "@/lib/reading-video-sources";
import { useActiveWorkspaceId } from "@/hooks/useActiveWorkspaceId";
import { useDesktopLearningBrowser } from "@/hooks/useDesktopLearningBrowser";

const AddVideo = dynamic(
  () =>
    import("@/components/reading/library/AddMaterialsDialog").then(
      (module) => module.AddMaterialsDialog,
    ),
  { loading: () => <QuietLoading /> },
);

const EmbeddedLearningBrowser = dynamic(
  () => import("@/components/reading/library/LearningBrowser"),
  { ssr: false, loading: () => <QuietLoading /> },
);

function isVideoOrAudioMaterial(material: ReadingLibraryMaterial): boolean {
  return (
    material.source_kind === "youtube" ||
    material.source_kind === "video" ||
    material.source_kind === "bilibili" ||
    material.source_kind === "audio" ||
    material.render_mode === "video" ||
    material.render_mode === "audio"
  );
}

const BROWSER_LECTURE_HOST_SUFFIXES = [
  "b23.tv",
  "bilibili.com",
  "icourse163.org",
  "study.163.com",
  "open.163.com",
  "pan.baidu.com",
  "yun.baidu.com",
  "pan.quark.cn",
  "drive.quark.cn",
  "xuetangx.com",
  "chaoxing.com",
  "yuketang.cn",
  "rainclassroom.com",
  "smartedu.cn",
  "coursera.org",
  "edx.org",
  "ocw.mit.edu",
] as const;

function extractBrowserLectureQuickUrl(raw: string): string {
  const trimmed = raw.trim();
  if (!trimmed) return "";
  const urlMatch = trimmed.match(/https?:\/\/[^\s"'<>）)】【]+/i);
  if (urlMatch) {
    try {
      const parsed = new URL(urlMatch[0]);
      const host = parsed.hostname.toLowerCase();
      if (
        BROWSER_LECTURE_HOST_SUFFIXES.some(
          (suffix) => host === suffix || host.endsWith(`.${suffix}`),
        )
      ) {
        return parsed.toString();
      }
    } catch {
      // Ignore malformed candidate
    }
  }
  const bvMatch = trimmed.match(/\b(BV[0-9A-Za-z]{10})\b/);
  if (bvMatch) {
    return `https://www.bilibili.com/video/${bvMatch[1]}/`;
  }
  return "";
}

export function VideoLearningHub() {
  const { t, i18n } = useTranslation();
  const videoText = useVideoLearningText();
  const { t: entryText } = useTranslation();
  const router = useRouter();
  const params = useSearchParams();
  const workspaceId = useActiveWorkspaceId();

  const [opened, setOpened] = useState(false);
  const [materials, setMaterials] = useState<ReadingLibraryMaterial[]>([]);
  const [collections, setCollections] = useState<ReadingWorkspace[]>([]);
  const [search, setSearch] = useState("");
  const [quickUrl, setQuickUrl] = useState("");
  const [quickBusy, setQuickBusy] = useState(false);
  const [quickError, setQuickError] = useState("");
  const [openingMaterialId, setOpeningMaterialId] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const desktopBrowserCapable = useDesktopLearningBrowser();
  const handoffAttemptedRef = useRef("");

  const requested = params.get("video") === "1";
  const handoffMaterialId = (params.get("material") || "").trim();
  const handoffTimestamp = (params.get("at") || params.get("videoStart") || "").trim();
  const tabParam = params.get("tab");
  const hasBrowserUrl = Boolean(params.get("url"));
  const activeTab: "library" | "browser" =
    tabParam === "browser" || (hasBrowserUrl && tabParam !== "library")
      ? "browser"
      : "library";


  const switchTab = useCallback(
    (nextTab: "library" | "browser") => {
      const next = new URLSearchParams(params.toString());
      next.set("view", "video");
      if (nextTab === "browser") {
        next.set("tab", "browser");
      } else {
        next.delete("tab");
        next.delete("url");
        next.delete("t");
        next.delete("sidecar");
      }
      const qs = next.toString();
      router.replace(`/learning/reading/materials${qs ? `?${qs}` : ""}`, {
        scroll: false,
      });
    },
    [params, router],
  );

  const closeDialog = useCallback(() => {
    setOpened(false);
    if (requested) {
      const next = new URLSearchParams(params.toString());
      next.set("view", "video");
      next.delete("video");
      const qs = next.toString();
      router.replace(`/learning/reading/materials${qs ? `?${qs}` : ""}`, {
        scroll: false,
      });
    }
  }, [params, requested, router]);

  const refresh = useCallback(async () => {
    setError("");
    try {
      const [library, collectionRows] = await Promise.all([
        learningLibrary<ReadingLibraryMaterial>("materials"),
        learningLibrary<ReadingWorkspace>("reading"),
      ]);
      const items = Array.isArray(library?.items) ? library.items : [];
      const cols = Array.isArray(collectionRows?.items)
        ? collectionRows.items
        : [];
      setMaterials(items.filter(isVideoOrAudioMaterial));
      setCollections(cols);
    } catch (caught) {
      setError(
        caught instanceof Error
          ? caught.message
          : t("Could not load your video materials."),
      );
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void refresh();
  }, [refresh, workspaceId]);

  useEffect(() => {
    if (loading || !handoffMaterialId || activeTab === "browser") return;
    const key = `${handoffMaterialId}:${handoffTimestamp}`;
    if (handoffAttemptedRef.current === key) return;
    const matchedMaterial = materials.find(
      (item) => item.material_id === handoffMaterialId,
    );
    if (!matchedMaterial) return;
    handoffAttemptedRef.current = key;
    const secMatch = /^\d+(?:\.\d{1,3})?$/.test(handoffTimestamp)
      ? Math.floor(Number(handoffTimestamp))
      : null;
    const buildTargetUrl = (wsId: string, contentWsId?: string) => {
      const base = readingCollectionRoute(wsId, contentWsId ?? "");
      const [pathname, queryStr] = base.split("?", 2);
      const q = new URLSearchParams(queryStr || "");
      q.set("material", matchedMaterial.material_id);
      if (secMatch !== null) {
        q.set("at", String(secMatch));
        q.set("videoStart", String(secMatch));
      }
      return `${pathname}?${q.toString()}`;
    };
    const owningCollection = collections.find((col) =>
      col.tabs?.some((tab) => tab.material.material_id === matchedMaterial.material_id),
    );
    if (owningCollection) {
      router.replace(
        buildTargetUrl(
          owningCollection.workspace_id,
          matchedMaterial.content_workspace_id ?? "",
        ),
      );
      return;
    }
    void openOrReuseReadingWorkspace(
      {
        title: matchedMaterial.title || matchedMaterial.filename || t("Video"),
        material_ids: [matchedMaterial.material_id],
      },
      matchedMaterial.content_workspace_id || undefined,
    )
      .then((ws) => {
        router.replace(
          buildTargetUrl(ws.workspace_id, matchedMaterial.content_workspace_id ?? ""),
        );
      })
      .catch(() => {
        // Stay on VideoLearningHub library view if workspace opening fails.
      });
  }, [
    activeTab,
    collections,
    handoffMaterialId,
    handoffTimestamp,
    loading,
    materials,
    router,
    t,
  ]);

  const collectionMap = useMemo(() => {
    const map = new Map<string, ReadingWorkspace>();
    for (const col of collections) {
      map.set(col.workspace_id, col);
    }
    return map;
  }, [collections]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return materials
      .filter(
        (row) =>
          !q ||
          `${row.title} ${row.source_url ?? ""} ${row.filename ?? ""}`
            .toLowerCase()
            .includes(q),
      )
      .sort((a, b) => (b.updated_at ?? 0) - (a.updated_at ?? 0));
  }, [materials, search]);

  const handleQuickSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const raw = quickUrl.trim();
    if (!raw || quickBusy) return;
    const browserTarget = extractBrowserLectureQuickUrl(raw);
    if (browserTarget) {
      setQuickError("");
      router.push(`/learning/reading/materials?view=video&tab=browser&url=${encodeURIComponent(browserTarget)}&sidecar=1`);
      return;
    }
    const normalized = /^https?:\/\//i.test(raw) ? raw : `https://${raw}`;
    if (!youtubeVideoId(normalized)) {
      setQuickError(videoText("hub_invalid_video_url"));
      return;
    }
    setQuickBusy(true);
    setQuickError("");
    try {
      const target = await openVideoStudy(normalized);
      let listId = "";
      try {
        listId = new URL(normalized).searchParams.get("list") || "";
      } catch {
        listId = "";
      }
      router.push(
        videoStudyRoute(target, youtubeEntryTime(normalized), undefined, listId),
      );
    } catch {
      setQuickError(videoText("browser_import_failed"));
    } finally {
      setQuickBusy(false);
    }
  };

  const handleOpenUnassigned = async (material: ReadingLibraryMaterial) => {
    if (openingMaterialId) return;
    setOpeningMaterialId(material.material_id);
    try {
      if (material.source_kind === "youtube" && material.source_url) {
        const target = await openVideoStudy(
          material.source_url,
          material.title || "",
        );
        router.push(videoStudyRoute(target));
        return;
      }
      const ws = await openOrReuseReadingWorkspace(
        {
          title: material.title || material.filename || t("Video"),
          material_ids: [material.material_id],
        },
        material.content_workspace_id || undefined,
      );
      const base = readingCollectionRoute(
        ws.workspace_id,
        material.content_workspace_id ?? "",
      );
      router.push(
        `${base}${base.includes("?") ? "&" : "?"}material=${encodeURIComponent(material.material_id)}`,
      );
    } catch {
      router.push(
        `${READING_MATERIALS}?assign=${encodeURIComponent(material.material_id)}`,
      );
    } finally {
      setOpeningMaterialId("");
    }
  };

  if (activeTab === "browser") {
    return (
      <div className="flex h-full min-h-0 flex-col" data-unified-video-hub="browser">
        <EmbeddedLearningBrowser
          embedded
          onSwitchToLibrary={() => switchTab("library")}
        />
      </div>
    );
  }

  return (
    <LearningShell
      back={false}
      icon={PlayCircle}
      title={entryText("Video learning")}
      subtitle={t("v1_1_polish_a.trackD.watchingSubtitle", {
        defaultValue:
          "Watch Bilibili, YouTube, or local audio/video lessons, ask about subtitles, and save notes.",
      })}
      action={
        <div className="flex shrink-0 items-center gap-1.5 whitespace-nowrap">
          {desktopBrowserCapable && (
            <button
              type="button"
              data-testid="video-hub-open-browser-tab"
              onClick={() => switchTab("browser")}
              className="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 text-xs font-medium whitespace-nowrap text-[var(--foreground)] transition-colors hover:bg-[var(--muted)]"
            >
              <Compass size={13.5} className="shrink-0" aria-hidden="true" />
              <span>{videoText("browser_title")}</span>
            </button>
          )}
          <button
            type="button"
            onClick={() => setOpened(true)}
            className="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 text-xs font-medium whitespace-nowrap text-[var(--foreground)] transition-colors hover:bg-[var(--muted)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
          >
            <Upload size={13.5} className="shrink-0" aria-hidden="true" />
            <span>{entryText("Add video")}</span>
          </button>
        </div>
      }
    >
      <section
        data-video-learning
        className="mb-6 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-4 sm:p-5"
      >
        <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-xs font-semibold tracking-wide text-[var(--foreground)]">
            {videoText("hub_quick_title")}
          </h2>
          <details className="text-xs text-[var(--muted-foreground)]">
            <summary className="cursor-pointer select-none font-medium hover:text-[var(--foreground)]">
              {entryText("How video learning works")}
            </summary>
            <ol className="mt-2 max-w-2xl list-decimal space-y-1 rounded-xl border border-border/60 bg-muted/35 p-3 pl-7 leading-relaxed">
              <li>
                {t("v1_1_polish_a.trackD.watchingStep1", {
                  defaultValue:
                    "Paste a Bilibili or YouTube link, upload local audio/video, or pick a lecture in the learning browser.",
                })}
              </li>
              <li>
                {entryText(
                  "If captions are unavailable, import an SRT or VTT file or transcribe the video locally when audio is available.",
                )}
              </li>
              <li>
                {entryText(
                  "Select a subtitle passage to ask for an explanation. Use timestamps to revisit the source and save useful notes.",
                )}
              </li>
            </ol>
          </details>
        </div>

        <form
          data-testid="video-hub-instant-form"
          onSubmit={(e) => void handleQuickSubmit(e)}
          className="flex flex-col gap-2 sm:flex-row sm:items-center"
        >
          <label className="flex h-10 min-w-0 flex-1 items-center gap-2 rounded-xl border border-[var(--border)] bg-[var(--background)] px-3 focus-within:border-ring/70">
            <PlayCircle
              size={16}
              className="shrink-0 text-[var(--primary)]"
              aria-hidden="true"
            />
            <input
              type="text"
              value={quickUrl}
              aria-label={videoText("hub_quick_placeholder")}
              placeholder={videoText("hub_quick_placeholder")}
              onChange={(e) => {
                setQuickUrl(e.target.value);
                if (quickError) setQuickError("");
              }}
              spellCheck={false}
              className="min-w-0 flex-1 bg-transparent text-xs outline-none placeholder:text-[var(--muted-foreground)] sm:text-sm"
            />
          </label>
          <div className="flex shrink-0 flex-wrap items-center gap-2">
            <button
              type="submit"
              disabled={!quickUrl.trim() || quickBusy}
              className="inline-flex h-10 items-center justify-center gap-1.5 rounded-xl bg-[var(--primary)] px-4 text-xs font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:opacity-45"
            >
              {quickBusy ? (
                <Loader2 size={14} className="animate-spin" />
              ) : (
                <ArrowRight size={14} aria-hidden="true" />
              )}
              <span>
                {quickBusy
                  ? videoText("hub_quick_starting")
                  : videoText("hub_quick_start")}
              </span>
            </button>
          </div>
        </form>

        {quickError && (
          <p role="alert" className="mt-2 text-xs text-[var(--destructive)]">
            {quickError}
          </p>
        )}
      </section>

      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <label className="flex h-9 min-w-0 flex-1 items-center gap-2 rounded-xl border border-[var(--border)] bg-[var(--card)] px-3 sm:max-w-[320px]">
          <Search
            size={14}
            className="shrink-0 text-[var(--muted-foreground)]"
          />
          <input
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder={t("Search saved videos or audio…")}
            className="min-w-0 flex-1 bg-transparent text-xs outline-none placeholder:text-[var(--muted-foreground)]"
          />
        </label>
        <Link
          href={READING_MATERIALS}
          className="text-xs font-medium text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)]"
        >
          {t("Open full material library →")}
        </Link>
      </div>

      {error ? (
        <LearningErrorState message={error} onRetry={() => void refresh()} />
      ) : loading ? (
        <LearningSkeleton count={3} />
      ) : filtered.length === 0 ? (
        <LearningEmptyState
          icon={<PlayCircle size={28} />}
          title={
            search.trim()
              ? t("No matching video or audio materials")
              : t("No video lessons saved yet")
          }
          description={t("v1_1_polish_a.trackD.watchingEmptyDesc", {
            defaultValue:
              "Paste a Bilibili or YouTube link, upload local audio/video, or pick a lecture in the built-in Video Learning Browser.",
          })}
          action={
            <div className="flex flex-wrap items-center justify-center gap-2.5">
              <button
                type="button"
                onClick={() => setOpened(true)}
                className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-4 text-xs font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)]"
              >
                <Upload size={15} aria-hidden="true" />
                {videoText("hub_upload_local")}
              </button>
              {desktopBrowserCapable && (
                <Link
                  href="/learning/reading/materials?view=video&tab=browser"
                  className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-4 text-xs font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)]"
                >
                  <Compass size={15} aria-hidden="true" />
                  {videoText("browser_title")}
                </Link>
              )}
            </div>
          }
        />
      ) : (
        <div className="grid gap-3 sm:grid-cols-2">
          {filtered.map((material) => {
            const firstCollection = material.collections?.[0];
            const firstWorkspaceId = firstCollection?.workspace_id ?? "";
            const ownerCollection = firstWorkspaceId
              ? collectionMap.get(firstWorkspaceId)
              : undefined;
            const duration = formatDuration(material.duration_seconds);
            const cardInner = (
              <>
                <div className="flex items-start gap-3">
                  <span className="mt-0.5 inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-[var(--primary)]">
                    <MaterialGlyph material={material} size={17} />
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center justify-between gap-2">
                      <h3 className="truncate text-sm font-semibold text-[var(--foreground)] group-hover:text-[var(--primary)]">
                        {material.title || material.filename || t("Video")}
                      </h3>
                      {openingMaterialId === material.material_id ? (
                        <Loader2
                          size={14}
                          className="shrink-0 animate-spin text-[var(--primary)]"
                        />
                      ) : (
                        <ArrowUpRight
                          size={14}
                          className="shrink-0 text-[var(--muted-foreground)] opacity-60 transition-transform group-hover:translate-x-0.5 group-hover:-translate-y-0.5 group-hover:text-[var(--primary)] group-hover:opacity-100"
                        />
                      )}
                    </div>
                    <p className="mt-1 truncate text-xs text-[var(--muted-foreground)]">
                      {[
                        t(sourceKindKey[material.source_kind] ?? "Video"),
                        duration,
                        material.source_url ? displayUrl(material.source_url) : "",
                      ]
                        .filter(Boolean)
                        .join(" · ")}
                    </p>
                  </div>
                </div>
                <div className="flex items-center justify-between gap-2 border-t border-border/55 pt-2.5 text-xs text-[var(--muted-foreground)]">
                  <span className="truncate">
                    {ownerCollection?.title ||
                      firstCollection?.title ||
                      (firstWorkspaceId
                        ? t("In reading collection")
                        : videoText("hub_open_unassigned"))}
                  </span>
                  {material.updated_at ? (
                    <span className="shrink-0">
                      {relativeDate(material.updated_at, i18n.language)}
                    </span>
                  ) : null}
                </div>
              </>
            );

            if (
              desktopBrowserCapable &&
              material.source_url &&
              (material.material_id.startsWith("bili_") || material.material_id.startsWith("lec_"))
            ) {
              const splitHref = `/learning/reading/materials?view=video&tab=browser&url=${encodeURIComponent(material.source_url)}&sidecar=1`;
              return (
                <Link
                  key={`${material.content_workspace_id ?? ""}:${material.material_id}`}
                  href={splitHref}
                  className="group flex flex-col justify-between gap-3 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-4 transition-colors hover:border-ring/55 hover:bg-secondary/35"
                >
                  {cardInner}
                </Link>
              );
            }

            if (firstWorkspaceId) {
              const colRoute = readingCollectionRoute(
                firstWorkspaceId,
                material.content_workspace_id ?? "",
              );
              const targetHref = `${colRoute}${colRoute.includes("?") ? "&" : "?"}material=${encodeURIComponent(material.material_id)}`;
              return (
                <Link
                  key={`${material.content_workspace_id ?? ""}:${material.material_id}`}
                  href={targetHref}
                  className="group flex flex-col justify-between gap-3 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-4 transition-colors hover:border-ring/55 hover:bg-secondary/35"
                >
                  {cardInner}
                </Link>
              );
            }

            return (
              <button
                key={`${material.content_workspace_id ?? ""}:${material.material_id}`}
                type="button"
                disabled={Boolean(openingMaterialId)}
                onClick={() => void handleOpenUnassigned(material)}
                className="group flex flex-col justify-between gap-3 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-4 text-left transition-colors hover:border-ring/55 hover:bg-secondary/35 disabled:opacity-60"
              >
                {cardInner}
              </button>
            );
          })}
        </div>
      )}

      <details className="mt-6 rounded-xl border border-border/60 bg-muted/20 px-3.5 py-2.5 text-xs text-[var(--muted-foreground)]">
        <summary className="cursor-pointer select-none font-medium hover:text-[var(--foreground)]">
          {videoText("hub_advanced_settings_summary")}
        </summary>
        <div className="mt-2.5 space-y-2">
          <InvidiousAccountFeedback />
          <Link
            href="/settings/video"
            className="inline-flex items-center gap-1 font-medium text-[var(--primary)] hover:underline"
          >
            {videoText("hub_open_video_settings")}
          </Link>
        </div>
      </details>

      {(opened || requested) && (
        <AddVideo
          mode="create"
          videoOnly
          onClose={closeDialog}
          onDone={({ workspace, videoRoute }) => {
            setOpened(false);
            if (videoRoute) router.push(videoRoute);
            else if (workspace)
              router.push(readingCollectionRoute(workspace.workspace_id));
            else {
              closeDialog();
              void refresh();
            }
          }}
        />
      )}
    </LearningShell>
  );
}
