"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { BookOpen, CheckCircle2, Loader2, Sparkles, Trash2, X } from "lucide-react";
import { useRouter } from "next/navigation";
import { useTranslation } from "react-i18next";
import { browserStorage } from "@/shared/storage";
import { SampleWalkthroughPicker } from "@/components/chat/home/onboarding/SampleWalkthroughPicker";
import { notify } from "@/lib/notifications";
import {
  getSamplePacksStatus,
  installSamplePack,
  removeSamplePacks,
  type InstalledSamplePack,
  type SamplePackCatalogItem,
  type SamplePackId,
} from "@/lib/practice-export-api";
import { activeWorkspaceId, scopedUrl } from "@/lib/workspace-scope";
import { readingCollectionRoute } from "@/lib/learning-routes";
import { EXPERIENCE_CHAPTER_CARDS } from "@/components/reading/workspace/sample-material-helpers";

const FEATURED_E5P1_IDS = new Set([
  "kuttler-linalg-ch1-3",
]);

type ExtendedSamplePackItem = SamplePackCatalogItem & {
  source?: string;
  featured?: boolean;
  license_spdx?: string;
  chunks_count?: number;
};

const DISMISS_STORAGE_KEY = "dt.samplePackCard.dismissed.v1";

export interface QuickstartSamplePackCardProps {
  /** Compact variant used in `/chat` welcome stage; full card on empty `/learning`. */
  variant?: "chat" | "cockpit";
  /** When false on cockpit, card stays hidden unless a sample pack is actively installed. */
  showPickerWhenEmpty?: boolean;
  onChanged?: () => void;
}

export function QuickstartSamplePackCard({
  variant = "cockpit",
  showPickerWhenEmpty = true,
  onChanged,
}: QuickstartSamplePackCardProps) {
  const { t, i18n } = useTranslation();
  const router = useRouter();
  const lang = (i18n.language || "zh").toLowerCase().startsWith("zh") ? "zh" : "en";
  const [installed, setInstalled] = useState<InstalledSamplePack[]>([]);
  const [featuredPacks, setFeaturedPacks] = useState<ExtendedSamplePackItem[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [busyPack, setBusyPack] = useState<string | null>(null);
  const mountedRef = useRef(true);
  const [dismissed, setDismissed] = useState(
    () => browserStorage.readRaw("local", DISMISS_STORAGE_KEY) === "1",
  );

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const refresh = useCallback(async () => {
    try {
      const status = await getSamplePacksStatus(lang);
      if (!mountedRef.current) return;
      setInstalled(Array.isArray(status?.installed) ? status.installed : []);
      const allPacks = Array.isArray(status?.packs)
        ? (status.packs as ExtendedSamplePackItem[])
        : [];
      const featured = allPacks.filter(
        (p) => Boolean(p.featured) || FEATURED_E5P1_IDS.has(String(p.pack_id)),
      );
      setFeaturedPacks(featured.slice(0, 2));
      setLoaded(true);
    } catch {
      // Keep UI quiet when endpoint is unavailable in isolated unit tests.
      if (!mountedRef.current) return;
      setLoaded(false);
    }
  }, [lang]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const handleLaunchFeatured = async (packId: string) => {
    if (busyPack) return;
    setBusyPack(packId);
    try {
      const workspace = activeWorkspaceId();
      const res = await installSamplePack(
        packId as SamplePackId,
        lang,
        workspace,
      );
      let readHref = res?.read_href || "";
      if (!readHref && res?.workspace_id && res?.material_id) {
        const query = new URLSearchParams({ material: res.material_id, unit: "1" });
        readHref = `${readingCollectionRoute(res.workspace_id, "")}?${query}`;
      }
      onChanged?.();
      if (readHref) {
        router.push(scopedUrl(readHref, workspace));
      }
      void refresh();
    } catch (err) {
      notify(err instanceof Error ? err.message : String(err), { tone: "error" });
    } finally {
      setBusyPack(null);
    }
  };

  const handleRemoveAll = async () => {
    if (busyPack) return;
    setBusyPack("remove");
    try {
      await removeSamplePacks();
      await refresh();
      onChanged?.();
      notify(
        t("sample_pack_removed_notice", {
          defaultValue: "已一键无痕清空体验包教材与示例题（未改动你的真实学习资料）",
        }),
        { tone: "success" },
      );
    } catch (err) {
      notify(err instanceof Error ? err.message : String(err), { tone: "error" });
    } finally {
      setBusyPack(null);
    }
  };

  const handleDismiss = () => {
    setDismissed(true);
    browserStorage.writeRaw("local", DISMISS_STORAGE_KEY, "1");
  };

  if (!loaded && !showPickerWhenEmpty) return null;

  // Always show a compact cleanup/launch bar when a sample pack is actively installed
  if (installed.length > 0) {
    const primary = installed[0];
    return (
      <div className={variant === "chat" ? "mx-auto mt-1 w-full max-w-[960px] px-6" : ""}>
        <section
          data-testid="sample-pack-active-strip"
          className="flex flex-wrap items-center justify-between gap-2.5 rounded-xl border border-border/80 bg-secondary/45 px-4 py-2.5 text-xs"
        >
          <div className="flex min-w-0 items-center gap-2">
            <CheckCircle2 size={14} className="shrink-0 text-[var(--muted-foreground)]" aria-hidden="true" />
            <span className="truncate text-[var(--muted-foreground)]">
              {t("sample_pack_active_banner", {
                title: primary.title,
                count: primary.question_count,
                defaultValue: `当前已装载体验包：${primary.title}（${primary.question_count} 道示例题）`,
              })}
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Link
              href={scopedUrl(primary.read_href)}
              data-testid="sample-pack-open-reader"
              className="inline-flex items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-[11.5px] font-medium text-[var(--foreground)] transition hover:border-primary/40 hover:text-[var(--primary)]"
            >
              <BookOpen size={12.5} aria-hidden="true" />
              <span>{t("sample_pack_open_pdf", { defaultValue: "打开示例 PDF" })}</span>
            </Link>
            <Link
              href={scopedUrl(primary.practice_href)}
              data-testid="sample-pack-open-practice"
              className="inline-flex items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-[11.5px] font-medium text-[var(--foreground)] transition hover:bg-[var(--muted)]"
            >
              <span>{t("sample_pack_open_drills", { defaultValue: "去做配套自测题" })}</span>
            </Link>
            <button
              type="button"
              data-testid="sample-pack-cleanup-btn"
              disabled={busyPack !== null}
              onClick={() => void handleRemoveAll()}
              className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-xs font-medium text-[var(--muted-foreground)] transition-colors hover:bg-destructive/10 hover:text-[var(--destructive)] disabled:opacity-100 disabled:text-[var(--muted-foreground)]"
            >
              {busyPack === "remove" ? (
                <Loader2 size={12} className="animate-spin" />
              ) : (
                <Trash2 size={12} aria-hidden="true" />
              )}
              <span>{t("sample_pack_cleanup_btn", { defaultValue: "一键无痕清空" })}</span>
            </button>
          </div>
        </section>
      </div>
    );
  }

  if (dismissed || !showPickerWhenEmpty) return null;

  if (variant === "chat") {
    const visiblePills: Array<{ id: string; title: string }> =
      EXPERIENCE_CHAPTER_CARDS.map((card) => ({
        id: card.packId,
        title: `${t(card.tagKey)} · ${t(card.titleKey)}`,
      }));

    return (
      <section
        data-testid="quickstart-sample-pack-card"
        className="mx-auto mt-1.5 w-full max-w-[960px] px-6"
      >
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--border)] bg-[var(--card)] px-3.5 py-1.5">
          <div className="flex min-w-0 flex-wrap items-center gap-1.5">
            <span className="inline-flex items-center gap-1 text-xs font-medium text-[var(--muted-foreground)]">
              <Sparkles size={13} className="shrink-0 text-[var(--primary)]" aria-hidden="true" />
              <span>{t("v1_1_polish_a.trackB.samplePillsLabel", { defaultValue: "免配置试读：" })}</span>
            </span>
            <div data-testid="quickstart-chat-sample-pills" className="flex flex-wrap items-center gap-1.5">
              {visiblePills.map((pill) => {
                const isBusy = busyPack === pill.id;
                return (
                  <button
                    key={pill.id}
                    type="button"
                    data-testid={`quickstart-chat-pill-${pill.id}`}
                    disabled={busyPack !== null}
                    onClick={() => void handleLaunchFeatured(pill.id)}
                    className="inline-flex min-h-7 items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)] disabled:pointer-events-none disabled:opacity-100 disabled:bg-[var(--muted)] disabled:text-[var(--muted-foreground)]"
                  >
                    {isBusy ? (
                      <Loader2 size={12} aria-hidden="true" className="animate-spin motion-reduce:animate-none" />
                    ) : (
                      <BookOpen size={12} aria-hidden="true" className="shrink-0 text-[var(--primary)]" />
                    )}
                    <span>{pill.title}</span>
                  </button>
                );
              })}
            </div>
          </div>
          <button
            type="button"
            aria-label={t("Dismiss")}
            onClick={handleDismiss}
            className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-lg text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
          >
            <X size={14} />
          </button>
        </div>
      </section>
    );
  }

  return (
    <section
      data-testid="quickstart-sample-pack-card"
      className="rounded-2xl border border-[var(--border)] bg-[var(--card)] p-4"
    >
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="inline-flex items-center gap-1.5 rounded-full bg-[color-mix(in_srgb,var(--primary)_10%,transparent)] px-2.5 py-0.5 text-[11px] font-semibold text-[var(--primary)]">
            <Sparkles size={12} aria-hidden="true" />
            <span>{t("sample_pack_badge", { defaultValue: "离线样书" })}</span>
          </div>
          <h3 className="mt-1.5 text-sm font-semibold text-[var(--foreground)]">
            {t("sample_pack_heading", {
              defaultValue: "选一本样书试读",
            })}
          </h3>
          <p className="mt-0.5 text-[11.5px] text-[var(--muted-foreground)]">
            {t("sample_pack_sub", {
              defaultValue: "每本含三页导读与三道自测题。",
            })}
          </p>
        </div>
        <button
          type="button"
          aria-label={t("Dismiss")}
          onClick={handleDismiss}
          className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-lg text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
        >
          <X size={14} />
        </button>
      </div>

      <div
        data-testid="quickstart-experience-chapters"
        className="mt-3 space-y-2 rounded-xl border border-[var(--border)] bg-[var(--background)] p-3"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className="inline-flex items-center gap-1 text-xs font-semibold text-[var(--primary)]">
              <Sparkles size={12} aria-hidden="true" />
              <span>{t("readingSpeed.experience.badge")}</span>
            </div>
            <h4 className="mt-0.5 text-[13px] font-semibold text-[var(--foreground)]">
              {t("readingSpeed.experience.heading")}
            </h4>
            <p className="mt-0.5 text-xs text-[var(--muted-foreground)]">
              {t("readingSpeed.experience.sub")}
            </p>
          </div>
        </div>
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
          {EXPERIENCE_CHAPTER_CARDS.map((chapter) => {
            const isBusy = busyPack === chapter.packId;
            return (
              <div
                key={chapter.packId}
                data-testid={`quickstart-exp-card-${chapter.packId}`}
                className="flex flex-col justify-between gap-2 rounded-lg border border-[var(--border)] bg-[var(--card)] p-2.5"
              >
                <div className="space-y-1">
                  <span className="inline-flex rounded-full bg-[var(--secondary)] px-2 py-0.5 text-xs font-medium text-[var(--primary)]">
                    {t(chapter.tagKey)}
                  </span>
                  <div className="text-[13px] font-semibold leading-snug text-[var(--foreground)]">
                    {t(chapter.titleKey)}
                  </div>
                  <p className="line-clamp-2 text-xs leading-relaxed text-[var(--muted-foreground)]">
                    {t(chapter.summaryKey)}
                  </p>
                </div>
                <button
                  type="button"
                  data-testid={`quickstart-exp-launch-${chapter.packId}`}
                  disabled={busyPack !== null}
                  onClick={() => void handleLaunchFeatured(chapter.packId)}
                  className="inline-flex min-h-8 w-full items-center justify-center gap-1.5 rounded-lg bg-[var(--primary)] px-2.5 py-1.5 text-xs font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {isBusy ? (
                    <Loader2 size={12} aria-hidden="true" className="animate-spin motion-reduce:animate-none" />
                  ) : (
                    <BookOpen size={12} aria-hidden="true" />
                  )}
                  <span>
                    {isBusy
                      ? t("readingSpeed.experience.loadingBtn")
                      : t("readingSpeed.experience.launchBtn")}
                  </span>
                </button>
              </div>
            );
          })}
        </div>
      </div>

      <div className="mt-3">
        <SampleWalkthroughPicker
          language={lang}
          testIdPrefix="sample-pack"
          directLaunch
          onOpen={(readHref) => {
            onChanged?.();
            void refresh();
            router.push(scopedUrl(readHref));
          }}
        />
      </div>

      {featuredPacks.length > 0 && (
        <div
          data-testid="quickstart-dual-sample-strip"
          className="mt-3 border-t border-[var(--border)] pt-3"
        >
          <div className="mb-2">
            <h4 className="text-[13px] font-semibold text-[var(--foreground)]">
              {t("m9Flow.samples.dualTitle", {
                defaultValue: "60 秒双样板免等待试读",
              })}
            </h4>
            <p className="mt-0.5 text-[12.5px] text-[var(--muted-foreground)]">
              {t("m9Flow.samples.dualSubtitle", {
                defaultValue: "预索引开源理科教材，无需自备 PDF 即可体验。",
              })}
            </p>
          </div>
          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
            {featuredPacks.map((pack) => {
              const packId = String(pack.pack_id);
              const isBusy = busyPack === packId;
              const fallbackLabel = t("m9Flow.samples.textbookLabel", {
                defaultValue: "线性代数（第 1–3 章）",
              });
              const metaText = t("m9Flow.samples.textbookMeta", {
                pages: pack.page_count,
                defaultValue: `共 ${pack.page_count} 页`,
              });
              return (
                <div
                  key={packId}
                  data-testid={`quickstart-dual-card-${packId}`}
                  className="flex flex-col justify-between gap-2.5 rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--background)] p-3"
                >
                  <div>
                    <div className="text-[13px] font-semibold text-[var(--foreground)]">
                      {pack.title || fallbackLabel}
                    </div>
                    <p className="mt-1 text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
                      {metaText}
                    </p>
                  </div>
                  <div>
                    <button
                      type="button"
                      data-testid={`quickstart-dual-launch-${packId}`}
                      disabled={busyPack !== null}
                      onClick={() => void handleLaunchFeatured(packId)}
                      className="inline-flex min-h-[44px] items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--primary)] bg-[var(--background)] px-3 py-2 text-xs font-medium text-[var(--primary)] transition-colors hover:bg-[var(--accent)] disabled:opacity-100 disabled:bg-[var(--muted)] disabled:text-[var(--muted-foreground)] disabled:border-[var(--border)]"
                    >
                      {isBusy ? (
                        <Loader2 size={13} aria-hidden="true" className="motion-safe:animate-spin" />
                      ) : (
                        <BookOpen size={13} aria-hidden="true" />
                      )}
                      <span>
                        {isBusy
                          ? t("m9Flow.samples.loadingBtn", { defaultValue: "正在拉取样书…" })
                          : t("m9Flow.samples.launchBtn", { defaultValue: "一键试读" })}
                      </span>
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}
    </section>
  );
}
