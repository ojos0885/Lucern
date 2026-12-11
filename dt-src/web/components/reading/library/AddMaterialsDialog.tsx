"use client";

import {
  Check,
  Library,
  Link2,
  Loader2,
  Rss,
  Search,
  Upload,
  X,
} from "lucide-react";
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type DragEvent,
} from "react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useVideoLearningText } from "@/hooks/useVideoLearningText";
import { useTranslation } from "react-i18next";

const WatchingBrowser = dynamic(
  () => import("@/components/watching/WatchingBrowser").then((m) => m.WatchingBrowser),
  { ssr: false },
);
import { uploadMaterial } from "@/lib/reading-api";
import {
  ingestUnifiedBook,
  invalidateKnowledgeCaches,
} from "@/features/knowledge/api/catalog";
import { invalidateLearningLibraryCache } from "@/lib/learning-library";
import { youtubeEntryTime, youtubeVideoId } from "@/lib/reading-video-sources";
import { videoStudyRoute } from "@/lib/learning-routes";
import { parseMultiSiteVideoLinks } from "@/lib/video-learning-input";
import { useDesktopLearningBrowser } from "@/hooks/useDesktopLearningBrowser";
import { useModalDialog } from "@/hooks/useModalDialog";
import {
  openVideoStudy,
  addReadingWorkspaceMaterial,
  checkReadingDuplicates,
  createReadingWorkspace,
  importReadingUrls,
  listReadingLibraryMaterials,
  readingContentId,
  type ReadingDuplicateMatch,
  type ReadingLibraryMaterial,
  type ReadingWorkspace,
} from "@/lib/reading-workspace-api";

import {
  formatBytes,
  MaterialGlyph,
  materialDetail,
  sourceKindKey,
} from "./shared";

const ACCEPT =
  ".pdf,.epub,.ppt,.pptx,.doc,.docx,.txt,.md,.html,.htm,.mp3,.wav,.m4a,.aac,.ogg,.mp4,.mov,.m4v,.webm,.mkv";
const UNIFIED_BOOK_DOC_EXT_RE =
  /\.(pdf|epub|ppt|pptx|doc|docx|txt|md|markdown|html|htm)$/i;

const ADD_VIDEO_QUICK_PLATFORMS = [
  { id: "bilibili", label: "B站公开课", url: "https://www.bilibili.com/c/knowledge/" },
  { id: "mooc", label: "中国大学 MOOC", url: "https://www.icourse163.org/" },
  { id: "xuetangx", label: "学堂在线", url: "https://www.xuetangx.com/" },
  { id: "chaoxing", label: "超星学习通", url: "https://i.chaoxing.com/" },
  { id: "baidu-pan", label: "百度网盘", url: "https://pan.baidu.com/" },
  { id: "mit-ocw", label: "MIT OCW", url: "https://ocw.mit.edu/" },
  { id: "coursera", label: "Coursera", url: "https://www.coursera.org/" },
  { id: "youtube", label: "YouTube", url: "https://www.youtube.com/" },
] as const;

type PendingItem = {
  key: string;
  kind: "file" | "url" | "library";
  label: string;
  file?: File;
  url?: string;
  videoMode?: "youtube" | "browser";
  platformLabel?: string;
  material?: ReadingLibraryMaterial;
  sizeBytes?: number;
  contentId?: string;
  match?: ReadingDuplicateMatch;
  /** Only meaningful once `match` is set. */
  decision: "reuse" | "separate";
};

export type AddMaterialsMode = "create" | "add" | "upload";

/**
 * One dialog for every way material enters Immersive Reading: a new
 * collection, an existing collection, or the library on its own. Files and
 * links share a single drop area — asking the user to first classify what they
 * are holding is the system's problem, not theirs.
 */
export function AddMaterialsDialog({
  mode,
  workspaceId,
  onClose,
  onDone,
  videoOnly = false,
  initialMaterial,
}: {
  mode: AddMaterialsMode;
  workspaceId?: string;
  initialMaterial?: ReadingLibraryMaterial;
  onClose: () => void;
  onDone: (result: { workspace?: ReadingWorkspace; videoRoute?: string }) => void;
  videoOnly?: boolean;
}) {
  const { t } = useTranslation();
  const { t: entryText } = useTranslation();
  const fileInput = useRef<HTMLInputElement | null>(null);
  const [title, setTitle] = useState(initialMaterial?.title ?? "");
  const [items, setItems] = useState<PendingItem[]>(() => initialMaterial ? [{
    key: initialMaterial.material_id,
    kind: "library",
    material: initialMaterial,
    label: initialMaterial.title || initialMaterial.filename,
    decision: "reuse",
  }] : []);
  const [linkDraft, setLinkDraft] = useState("");
  const [uploadKind, setUploadKind] = useState<"auto" | "general">("auto");
  const [dragging, setDragging] = useState(false);
  const [checking, setChecking] = useState(false);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");
  const [showPicker, setShowPicker] = useState(false);
  const [showInvidious, setShowInvidious] = useState(false);
  const desktopBrowserCapable = useDesktopLearningBrowser();
  const videoText = useVideoLearningText();
  const dialogRef = useModalDialog(onClose, working);

  const heading =
    videoOnly ? entryText("Add video") : mode === "create"
      ? t("New collection")
      : mode === "add"
        ? t("Add material")
        : t("Upload material");

  const addFiles = useCallback((files: File[]) => {
    if (!files.length) return;
    setItems((current) => [
      ...current,
      ...files.map((file) => ({
        key: `file:${file.name}:${file.size}:${current.length}`,
        kind: "file" as const,
        label: file.name,
        file,
        sizeBytes: file.size,
        decision: "reuse" as const,
      })),
    ]);
  }, []);

  const addLink = useCallback(() => {
    if (!linkDraft.trim()) return;
    if (videoOnly) {
      const parsed = parseMultiSiteVideoLinks(linkDraft);
      if (parsed.error || !parsed.items.length) {
        setError(entryText("videoEntry.invalidMultiSiteLink"));
        return;
      }
      setError("");
      setItems((current) => [
        ...current,
        ...parsed.items
          .filter((entry) => {
            if (entry.mode === "youtube") {
              return !current.some(
                (item) => item.url && youtubeVideoId(item.url) === youtubeVideoId(entry.url),
              );
            }
            return !current.some((item) => item.url === entry.url);
          })
          .map((entry, index) => ({
            key: `url:${entry.url}:${current.length + index}`,
            kind: "url" as const,
            label: `${entry.platformLabel} · ${entry.url.replace(/^https?:\/\//, "")}`,
            url: entry.url,
            videoMode: entry.mode,
            platformLabel: entry.platformLabel,
            decision: "reuse" as const,
          })),
      ]);
      setLinkDraft("");
      return;
    }
    const urls = linkDraft
      .split(/[\s\n]+/)
      .map((value) => value.trim())
      .filter((value) => /^https?:\/\//i.test(value));
    if (!urls.length) return;
    setError("");
    setItems((current) => [
      ...current,
      ...urls.map((url, index) => ({
        key: `url:${url}:${current.length + index}`,
        kind: "url" as const,
        label: url.replace(/^https?:\/\//, ""),
        url,
        decision: "reuse" as const,
      })),
    ]);
    setLinkDraft("");
  }, [linkDraft, videoOnly, entryText]);

  const importInvidiousUrl = useCallback(
    async (url: string) => {
      if (working) return;
      setWorking(true);
      setError("");
      try {
        const label = url.replace(/^https?:\/\//, "").slice(0, 80);
        const imported =
          mode === "add" && workspaceId
            ? await importReadingUrls({ urls: [url], workspace_id: workspaceId })
            : await importReadingUrls({
                urls: [url],
                workspace_title:
                  mode === "create" && title.trim() ? title.trim() : label,
              });
        const workspace = imported.workspace;
        invalidateLearningLibraryCache();
      invalidateKnowledgeCaches();
      onDone({ workspace });
      } catch (caught) {
        setError(caught instanceof Error ? caught.message : t("Import failed."));
      } finally {
        setWorking(false);
      }
    },
    [mode, onDone, t, title, workspaceId, working],
  );

  // Hash new files in the browser and ask the server what it already holds, so
  // a duplicate is surfaced while the user can still decide — not after the
  // upload silently collapsed onto an existing row.
  useEffect(() => {
    const unchecked = items.filter(
      (item) => item.kind !== "library" && item.match === undefined,
    );
    if (!unchecked.length) return;
    let alive = true;
    void (async () => {
      setChecking(true);
      try {
        const files = await Promise.all(
          unchecked
            .filter((item) => item.file)
            .map(async (item) => ({
              key: item.key,
              filename: item.file!.name,
              size_bytes: item.file!.size,
              content_id: await readingContentId(item.file!),
            })),
        );
        const urls = unchecked
          .filter((item) => item.url)
          .map((item) => item.url as string);
        const matches = await checkReadingDuplicates({
          files: files.map(({ key: _key, ...rest }) => rest),
          urls,
        });
        if (!alive) return;
        setItems((current) =>
          current.map((item) => {
            if (item.kind === "library" || item.match !== undefined)
              return item;
            const hashed = files.find((row) => row.key === item.key);
            const match = matches.find((row) =>
              item.url
                ? row.query.url === item.url
                : row.query.filename === item.file?.name,
            );
            return {
              ...item,
              contentId: hashed?.content_id,
              match: match ?? ({} as ReadingDuplicateMatch),
            };
          }),
        );
      } catch {
        // Duplicate detection is an assist, never a gate: on failure every item
        // just uploads as new.
        if (alive) {
          setItems((current) =>
            current.map((item) =>
              item.match === undefined
                ? { ...item, match: {} as ReadingDuplicateMatch }
                : item,
            ),
          );
        }
      } finally {
        if (alive) setChecking(false);
      }
    })();
    return () => {
      alive = false;
    };
  }, [items]);

  const onDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setDragging(false);
    const dropped = Array.from(event.dataTransfer.files ?? []);
    if (dropped.length) {
      if (videoOnly) { setError(entryText("Paste a link to a single YouTube video.")); return; }
      addFiles(dropped);
      return;
    }
    const text = event.dataTransfer.getData("text/plain").trim();
    if (/^https?:\/\//i.test(text)) setLinkDraft(text);
  };

  const removeItem = (key: string) =>
    setItems((current) => current.filter((item) => item.key !== key));

  const setDecision = (key: string, decision: "reuse" | "separate") =>
    setItems((current) =>
      current.map((item) => (item.key === key ? { ...item, decision } : item)),
    );

  const pickLibrary = (material: ReadingLibraryMaterial) => {
    setShowPicker(false);
    setItems((current) =>
      current.some(
        (item) => item.material?.material_id === material.material_id,
      )
        ? current
        : [
            ...current,
            {
              key: `library:${material.material_id}`,
              kind: "library" as const,
              label: material.title,
              material,
              decision: "reuse" as const,
            },
          ],
    );
  };

  const submit = async () => {
    if (working) return;
    let effectiveItems = items;
    if (!effectiveItems.length && videoOnly && linkDraft.trim()) {
      const parsed = parseMultiSiteVideoLinks(linkDraft);
      if (parsed.error || !parsed.items.length) {
        setError(entryText("videoEntry.invalidMultiSiteLink"));
        return;
      }
      effectiveItems = parsed.items.map((entry, index) => ({
        key: `url:${entry.url}:${index}`,
        kind: "url" as const,
        label: `${entry.platformLabel} · ${entry.url.replace(/^https?:\/\//, "")}`,
        url: entry.url,
        videoMode: entry.mode,
        platformLabel: entry.platformLabel,
        decision: "reuse" as const,
      }));
      setItems(effectiveItems);
      setLinkDraft("");
    }
    if (!effectiveItems.length) return;
    setWorking(true);
    setError("");
    try {
      const single = effectiveItems[0];
      if (videoOnly && effectiveItems.length === 1 && single.url) {
        if (single.videoMode === "browser" || !youtubeVideoId(single.url)) {
          onDone({
            videoRoute: `/learning/video-browser?url=${encodeURIComponent(single.url)}&sidecar=1`,
          });
          return;
        }
        const target = await openVideoStudy(single.url, single.match?.material?.title || "", single.decision === "separate");
        onDone({ videoRoute: videoStudyRoute(target, youtubeEntryTime(single.url), undefined, new URL(single.url).searchParams.get("list") || "") });
        return;
      }
      const materialIds: string[] = [];
      const urlsToImport: string[] = [];

      for (const item of effectiveItems) {
        if (item.kind === "library" && item.material) {
          materialIds.push(item.material.material_id);
          continue;
        }
        const matched = item.match?.material;
        if (matched && item.decision === "reuse") {
          materialIds.push(matched.material_id);
          continue;
        }
        if (item.url) {
          urlsToImport.push(item.url);
          continue;
        }
        if (item.file) {
          const isUnifiedDoc =
            !videoOnly &&
            item.decision !== "separate" &&
            UNIFIED_BOOK_DOC_EXT_RE.test(item.file.name);
          if (isUnifiedDoc) {
            const ingested = await ingestUnifiedBook(item.file, {
              reuse: true,
            });
            materialIds.push(ingested.material_id);
          } else {
            const uploaded = await uploadMaterial(item.file, {
              reuse: item.decision === "reuse",
              materialKind: uploadKind,
            });
            materialIds.push(uploaded.material_id);
          }
        }
      }

      let workspace: ReadingWorkspace | undefined;
      if (mode === "create") {
        const name =
          title.trim() || items[0].label.replace(/\.[^.]+$/, "").slice(0, 80);
        if (urlsToImport.length) {
          const imported = await importReadingUrls({
            urls: urlsToImport,
            workspace_title: name,
          });
          workspace = imported.workspace;
          for (const materialId of materialIds) {
            workspace = await addReadingWorkspaceMaterial(
              workspace.workspace_id,
              materialId,
            );
          }
        } else {
          workspace = await createReadingWorkspace({
            title: name,
            material_ids: materialIds,
          });
        }
      } else if (mode === "add" && workspaceId) {
        if (urlsToImport.length) {
          const imported = await importReadingUrls({
            urls: urlsToImport,
            workspace_id: workspaceId,
          });
          workspace = imported.workspace;
        }
        for (const materialId of materialIds) {
          workspace = await addReadingWorkspaceMaterial(
            workspaceId,
            materialId,
            true,
          );
        }
      } else if (urlsToImport.length) {
        // Library-only upload: the URL importer always lands in a collection,
        // so a plain upload of links makes one named after the first link.
        await importReadingUrls({
          urls: urlsToImport,
          workspace_title: items[0].label.slice(0, 80),
        });
      }

      invalidateLearningLibraryCache();
      invalidateKnowledgeCaches();
      onDone({ workspace });
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : t("Import failed."));
    } finally {
      setWorking(false);
    }
  };

  return (
    <div className="fixed inset-0 z-[100] flex items-center justify-center bg-[var(--overlay)] p-4">
      <div ref={videoOnly ? dialogRef : undefined} role={videoOnly ? "dialog" : undefined} aria-modal={videoOnly || undefined} aria-label={videoOnly ? heading : undefined} tabIndex={videoOnly ? -1 : undefined} className="flex max-h-[90vh] w-full max-w-xl flex-col overflow-hidden rounded-xl border border-[var(--border)] bg-[var(--popover)] shadow-lg">
        <div className="flex items-start justify-between border-b border-[var(--border)] px-5 py-4">
          <div>
            <h2 className="font-serif text-[18px] font-semibold">{heading}</h2>
            <p className="mt-1 text-[11px] text-[var(--muted-foreground)]">
              {videoOnly ? entryText("Add a video, prepare subtitles, then explore its ideas.") : mode === "create"
                ? t(
                    "A collection holds several materials you read and discuss together.",
                  )
                : mode === "add"
                  ? t("Files, links and materials already in your library.")
                  : t(
                      "Uploaded material stays in your library until you put it in a collection.",
                    )}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={working}
            aria-label={t("Close")}
            className="flex size-11 shrink-0 items-center justify-center rounded-lg text-[var(--muted-foreground)] hover:bg-[var(--muted)]"
          >
            <X size={14} />
          </button>
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4">
          {mode === "create" && !videoOnly && (
            <label className="block text-[11px] text-[var(--muted-foreground)]">
              {t("Collection name")}
              <input
                value={title}
                onChange={(event) => setTitle(event.target.value)}
                placeholder={t("Optional — taken from the first material")}
                className="mt-1.5 h-9 w-full rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 text-[12.5px] text-[var(--foreground)] outline-none focus:border-[var(--ring)]"
              />
            </label>
          )}

          {!videoOnly && (
            <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs text-[var(--muted-foreground)]">
                {t("materialCategory.uploadTypeLabel")}
              </span>
              <div
                role="radiogroup"
                aria-label={t("materialCategory.uploadTypeLabel")}
                data-testid="upload-material-kind-selector"
                className="inline-flex items-center rounded-lg border border-[var(--border)] bg-[var(--secondary)] p-0.5 text-xs"
              >
                {(
                  [
                    { id: "auto", label: t("materialCategory.uploadAuto") },
                    { id: "general", label: t("materialCategory.textbook") },
                  ] as const
                ).map((opt) => {
                  const selected = uploadKind === opt.id;
                  return (
                    <button
                      key={opt.id}
                      type="button"
                      role="radio"
                      aria-checked={selected}
                      data-testid={`upload-kind-${opt.id}`}
                      onClick={() => setUploadKind(opt.id)}
                      className={`rounded-md px-2.5 py-1 font-medium transition-[background-color,color] duration-[var(--dt-duration-short)] ease-[var(--dt-ease-standard)] focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[color:var(--ring)] motion-reduce:transition-none ${
                        selected
                          ? "bg-[var(--card)] text-[var(--foreground)] shadow-xs"
                          : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                      }`}
                    >
                      {opt.label}
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          {!videoOnly && <input
            ref={fileInput}
            type="file"
            multiple
            className="hidden"
            accept={ACCEPT}
            onChange={(event) => {
              addFiles(Array.from(event.target.files ?? []));
              event.target.value = "";
            }}
          />}
          <div
            onDragOver={(event) => {
              event.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={onDrop}
            className={`mt-4 rounded-xl border border-dashed px-5 py-6 text-center transition ${
              dragging
                ? "border-[var(--primary)] bg-[var(--muted)]"
                : "border-[var(--border)]"
            }`}
          >
            {videoOnly && (
              <p className="text-sm font-medium">
                {entryText("videoEntry.multiSiteLinkLabel")}
              </p>
            )}
            {!videoOnly && <button
              type="button"
              onClick={() => fileInput.current?.click()}
              className="flex w-full flex-col items-center"
            >
              {!videoOnly && <Upload size={18} className="text-[var(--primary)]" />}
              <span className="mt-2.5 text-[12.5px] font-semibold">
                {entryText("Drop PDF, EPUB, Word, slides, audio or video here")}
              </span>
              <span className="mt-1 text-[10.5px] text-[var(--muted-foreground)]">
                {entryText("or click to choose files")}
              </span>
            </button>}
            <div className="mx-auto mt-3.5 flex min-h-11 items-center gap-2 rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 focus-within:outline-2 focus-within:outline-[var(--ring)]">
              <Link2
                size={12}
                className="shrink-0 text-[var(--muted-foreground)]"
              />
              <input
                data-modal-initial-focus={videoOnly || undefined}
                aria-label={entryText(videoOnly ? "videoEntry.multiSiteLinkLabel" : "Material link")}
                value={linkDraft}
                onChange={(event) => setLinkDraft(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && !event.nativeEvent.isComposing) {
                    event.preventDefault();
                    addLink();
                  }
                }}
                onBlur={addLink}
                placeholder={videoOnly ? entryText("videoEntry.multiSiteLinkPlaceholder") : t("Paste a web page or YouTube link")}
                className="min-w-0 flex-1 bg-transparent text-sm outline-none placeholder:text-[var(--muted-foreground)]"
              />
              {!!linkDraft && (
                <button
                  type="button"
                  onClick={addLink}
                  className="min-h-11 shrink-0 px-2 text-sm font-semibold text-[var(--primary)]"
                >
                  {t("Add")}
                </button>
              )}
            </div>
            {videoOnly && (
              <div
                data-testid="add-video-platform-chips"
                className="mt-3.5 space-y-2 border-t border-border/70 pt-3 text-left"
              >
                <p className="text-[11px] font-medium text-[var(--muted-foreground)]">
                  {entryText("videoEntry.quickPlatformsLabel")}
                </p>
                <div className="flex flex-wrap gap-1.5">
                  {ADD_VIDEO_QUICK_PLATFORMS.map((site) => (
                    <button
                      key={site.id}
                      type="button"
                      data-testid={`add-video-site-${site.id}`}
                      onClick={() =>
                        onDone({
                          videoRoute: `/learning/video-browser?url=${encodeURIComponent(site.url)}&sidecar=1`,
                        })
                      }
                      className="rounded-lg border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-[11.5px] font-medium text-[var(--foreground)] transition hover:border-[var(--primary)] hover:text-[var(--primary)]"
                    >
                      {site.label}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>

          {videoOnly && <p className="mt-1 text-sm leading-6 text-[var(--muted-foreground)]">{entryText("If captions are unavailable, import an SRT or VTT file or transcribe the video locally when audio is available.")}</p>}
          {!videoOnly && <button
            type="button"
            onClick={() => setShowInvidious(true)}
            className="mt-3 flex w-full items-center gap-2 rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-2 text-[11.5px] text-[var(--muted-foreground)] transition hover:border-[var(--primary)] hover:text-[var(--primary)]"
          >
            <Rss size={13} />
            {t("Browse Invidious")}
          </button>}

          {!!items.length && (
            <ul className="mt-3.5 space-y-1.5">
              {items.map((item) => (
                <PendingRow
                  key={item.key}
                  item={item}
                  videoStudy={videoOnly && items.length === 1}
                  onRemove={() => removeItem(item.key)}
                  onDecide={(decision) => setDecision(item.key, decision)}
                />
              ))}
            </ul>
          )}

          {checking && (
            <p className="mt-2.5 flex items-center gap-1.5 text-[10.5px] text-[var(--muted-foreground)]">
              <Loader2 size={11} className="animate-spin" />
              {t("Checking your library for duplicates…")}
            </p>
          )}

          {videoOnly ? (
            desktopBrowserCapable ? (
              <Link href="/learning/video-browser" className="mt-4 inline-flex min-h-11 items-center gap-2 rounded-lg px-1 text-sm font-medium text-[var(--foreground)] hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]">
                <Link2 size={16} aria-hidden="true" />{videoText("browser_title")}
              </Link>
            ) : null
          ) : <button
            type="button"
            onClick={() => setShowPicker((current) => !current)}
            className="mt-4 flex w-full items-center gap-2 border-t border-[var(--border)] pt-3.5 text-[11.5px] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
          >
            <Library size={13} />
            {t("Choose from material you already uploaded")}
            <span className="ml-auto">{showPicker ? "−" : "›"}</span>
          </button>}
          {!videoOnly && showPicker && <LibraryPicker onPick={pickLibrary} />}

          {error && (
            <p role="alert" className="mt-3 text-sm leading-6 text-[var(--destructive)]">
              {error}
            </p>
          )}
        </div>

        <div className="flex items-center justify-end gap-2 border-t border-[var(--border)] px-5 py-3.5">
          <button
            type="button"
            onClick={onClose}
            disabled={working}
            className="min-h-11 rounded-lg px-3 text-sm text-[var(--muted-foreground)] hover:bg-[var(--muted)]"
          >
            {t("Cancel")}
          </button>
          <button
            type="button"
            onClick={() => void submit()}
            disabled={working || (!items.length && !(videoOnly && linkDraft.trim()))}
            className="inline-flex min-h-11 items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3.5 text-sm font-semibold text-[var(--primary-foreground)] disabled:opacity-50"
          >
            {working && <Loader2 size={12} className="animate-spin" />}
            {videoOnly
              ? items.length === 1 && items[0].videoMode === "browser"
                ? entryText("videoEntry.openInBrowserBtn")
                : items.length === 1 && items[0].match?.collections?.length && items[0].decision === "reuse"
                  ? videoText("resume_action")
                  : entryText("Import and start learning")
              : mode === "create"
              ? t("Create and start reading")
              : mode === "add"
                ? t("Add to a collection")
                : t("Upload")}
          </button>
        </div>
      </div>

      {showInvidious && (
        <WatchingBrowser
          canDismiss
          onSelectUrl={(url) => void importInvidiousUrl(url)}
          onDismiss={() => setShowInvidious(false)}
        />
      )}
    </div>
  );
}

function PendingRow({
  item,
  videoStudy,
  onRemove,
  onDecide,
}: {
  item: PendingItem;
  videoStudy: boolean;
  onRemove: () => void;
  onDecide: (decision: "reuse" | "separate") => void;
}) {
  const { t } = useTranslation();
  const videoText = useVideoLearningText();
  const matched = item.match?.material;
  const collections = item.match?.collections ?? [];
  const where = collections.map((row) => row.title).join("、");

  return (
    <li className="rounded-lg bg-[var(--muted)] px-3 py-2">
      <div className="flex items-center gap-2">
        {matched ? (
          <MaterialGlyph
            material={matched}
            size={13}
            className="shrink-0 text-[var(--muted-foreground)]"
          />
        ) : item.url ? (
          <Link2
            size={13}
            className="shrink-0 text-[var(--muted-foreground)]"
          />
        ) : (
          <Upload
            size={13}
            className="shrink-0 text-[var(--muted-foreground)]"
          />
        )}
        <span className="min-w-0 flex-1 truncate text-[11.5px]">
          {item.label}
        </span>
        {!!item.sizeBytes && (
          <span className="shrink-0 text-[10.5px] text-[var(--muted-foreground)]">
            {formatBytes(item.sizeBytes)}
          </span>
        )}
        <button
          type="button"
          onClick={onRemove}
          aria-label={t("Remove")}
          className="shrink-0 text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
        >
          <X size={12} />
        </button>
      </div>

      {matched && item.match?.kind === "same_content" && (
        <p className="mt-1.5 flex flex-wrap items-center gap-1.5 pl-5 text-[10.5px] leading-relaxed text-[var(--muted-foreground)]">
          <Check size={11} className="text-[var(--primary)]" />
          {/* Naming the match matters: the file the user picked and the copy
              already in the library often have different names. */}
          {videoStudy && where ? videoText(item.decision === "reuse" ? "resume_existing" : "new_collection_selected") : where
            ? t(
                "Already in your library as “{{title}}”, used by {{where}}. It will be reused, with its annotations.",
                { title: matched.title, where },
              )
            : t(
                "Already in your library as “{{title}}”. It will be reused, with its annotations.",
                { title: matched.title },
              )}
          <button
            type="button"
            onClick={() =>
              onDecide(item.decision === "reuse" ? "separate" : "reuse")
            }
            className="font-semibold text-[var(--primary)]"
          >
            {videoStudy ? videoText(item.decision === "reuse" ? "new_collection" : "resume_action") : item.decision === "reuse"
              ? t("Add a separate copy instead")
              : t("Reuse the existing one")}
          </button>
        </p>
      )}

      {matched && item.match?.kind === "same_name" && (
        <div className="mt-1.5 pl-5">
          <p className="text-[10.5px] leading-relaxed text-[var(--muted-foreground)]">
            {where
              ? t(
                  "A material with this name is already in {{where}}, but its content differs.",
                  {
                    where,
                  },
                )
              : t(
                  "A material with this name is already in your library, but its content differs.",
                )}
          </p>
          <div className="mt-1.5 flex gap-1.5">
            <DecisionChip
              active={item.decision === "reuse"}
              label={t("Reuse the existing one")}
              detail={[
                matched.title,
                formatBytes(matched.size_bytes),
                matched.unit_count
                  ? t("{{count}} pages", { count: matched.unit_count })
                  : "",
              ]
                .filter(Boolean)
                .join(" · ")}
              onClick={() => onDecide("reuse")}
            />
            <DecisionChip
              active={item.decision === "separate"}
              label={t("Upload as a new one")}
              detail={formatBytes(item.sizeBytes)}
              onClick={() => onDecide("separate")}
            />
          </div>
        </div>
      )}
    </li>
  );
}

function DecisionChip({
  active,
  label,
  detail,
  onClick,
}: {
  active: boolean;
  label: string;
  detail: string;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`min-w-0 flex-1 rounded-lg border px-2.5 py-1.5 text-left transition ${
        active
          ? "border-[var(--primary)] text-[var(--foreground)]"
          : "border-[var(--border)] text-[var(--muted-foreground)]"
      }`}
    >
      <span className="flex items-center gap-1.5 text-[10.5px] font-semibold">
        {active && <Check size={10} className="text-[var(--primary)]" />}
        {label}
      </span>
      {!!detail && (
        <span className="mt-0.5 block truncate text-[10px] text-[var(--muted-foreground)]">
          {detail}
        </span>
      )}
    </button>
  );
}

function LibraryPicker({
  onPick,
}: {
  onPick: (material: ReadingLibraryMaterial) => void;
}) {
  const { t } = useTranslation();
  const [query, setQuery] = useState("");
  const [rows, setRows] = useState<ReadingLibraryMaterial[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let alive = true;
    void listReadingLibraryMaterials()
      .then((payload) => {
        if (alive) setRows(payload.materials);
      })
      .catch(() => undefined)
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, []);

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (!needle) return rows;
    return rows.filter((row) =>
      `${row.title} ${row.filename} ${row.source_url}`
        .toLowerCase()
        .includes(needle),
    );
  }, [query, rows]);

  return (
    <div className="mt-2.5 rounded-lg border border-[var(--border)]">
      <label className="flex h-8 items-center gap-2 border-b border-[var(--border)] px-2.5">
        <Search size={12} className="shrink-0 text-[var(--muted-foreground)]" />
        <input
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder={t("Search your library")}
          className="min-w-0 flex-1 bg-transparent text-[11.5px] outline-none focus-visible:outline-none placeholder:text-[var(--muted-foreground)]"
        />
      </label>
      <div className="max-h-44 overflow-y-auto">
        {loading ? (
          <p className="px-3 py-3 text-[10.5px] text-[var(--muted-foreground)]">
            {t("Loading…")}
          </p>
        ) : !filtered.length ? (
          <p className="px-3 py-3 text-[10.5px] text-[var(--muted-foreground)]">
            {t("Nothing here yet.")}
          </p>
        ) : (
          filtered.map((material) => (
            <button
              key={material.material_id}
              type="button"
              onClick={() => onPick(material)}
              className="flex w-full items-center gap-2 px-3 py-2 text-left hover:bg-[var(--muted)]"
            >
              <MaterialGlyph
                material={material}
                size={13}
                className="shrink-0 text-[var(--muted-foreground)]"
              />
              <span className="min-w-0 flex-1">
                <span className="block truncate text-[11.5px]">
                  {material.title}
                </span>
                <span className="block truncate text-[10px] text-[var(--muted-foreground)]">
                  {materialDetail(material) ||
                    t(sourceKindKey[material.source_kind])}
                </span>
              </span>
            </button>
          ))
        )}
      </div>
    </div>
  );
}
