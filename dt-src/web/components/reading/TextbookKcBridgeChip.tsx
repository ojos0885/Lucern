"use client";

import { controlName } from "@/shared/ui/control-name";
import Tooltip from "@/shared/ui/Tooltip";

import dynamic from "next/dynamic";
import { useRouter } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { readSubjectFocusScope } from "@/hooks/useSubjectFocusScope";
import { textbookSubject } from "./textbook-subject";
import type { AtlasPackCatalogItem } from "@/features/pedagogy/transport/atlas-packs-api";
import { ArrowUpRight, BookOpen, Link2, Loader2, Trash2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import type { StemSubjectCatalogItem } from "@/features/pedagogy/data/stem-atlas-catalog";
import type { AtlasSubjectOutlineResponse } from "@/features/pedagogy/transport/stem-atlas-api";
import type { TextbookKcLinkResponse } from "@/lib/learning-api";
import { stripMathDelimitersToPlainText } from "@/lib/math-plain-text";
import { activeWorkspaceId, scopedUrl } from "@/lib/workspace-scope";
import { normalizeWorkspaceId } from "@/shared/reading/pdf-precise-anchor";
import { LazyInlineMathText as InlineMathText } from "@/shared/ui/LazyInlineMathText";

const TextbookPackDownload = dynamic(
  () => import("./TextbookPackDownload").then((m) => m.TextbookPackDownload),
  { ssr: false },
);

const LazyDialog = dynamic(
  () => import("@/shared/ui/Dialog").then((m) => m.Dialog),
  { ssr: false },
);

export interface TextbookKcBridgeChipProps {
  materialId: string;
  currentLocator: number;
  materialTitle?: string;
  workspaceId?: string;
  onJumpToLocator?: (locator: number) => void;
  onNavigateToSubject?: (subjectId: string, kcId: string) => void;
}

export function TextbookKcBridgeChip({
  materialId,
  currentLocator,
  materialTitle,
  workspaceId,
  onJumpToLocator,
  onNavigateToSubject,
}: TextbookKcBridgeChipProps) {
  const { t, i18n } = useTranslation();
  const router = useRouter();
  const zh = !String(i18n?.language ?? "zh")
    .toLowerCase()
    .startsWith("en");

  const [open, setOpen] = useState(false);
  const [subjects, setSubjects] = useState<readonly StemSubjectCatalogItem[]>([]);
  const [links, setLinks] = useState<TextbookKcLinkResponse[]>([]);
  const [loadingLinks, setLoadingLinks] = useState(true);
  const [chosenSubject, setChosenSubject] = useState("");
  const [focus, setFocus] = useState("");
  const [outline, setOutline] = useState<AtlasSubjectOutlineResponse | null>(
    null,
  );
  const [loadingOutline, setLoadingOutline] = useState(false);
  const [unitId, setUnitId] = useState("");
  const [atlasKcId, setAtlasKcId] = useState("");
  const [label, setLabel] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [packs, setPacks] = useState<readonly AtlasPackCatalogItem[]>([]);
  const [attempt, retry] = useState(0);
  const [outlineFailed, setOutlineFailed] = useState(false);
  useEffect(() => {
    if (!open || !materialId) return;
    let cancelled = false;
    setLoadingLinks(true);
    setError(null);
    setOutlineFailed(false);
    // Course packs are optional desktop downloads. Never install one or request
    // a missing outline just because the reader opened the link dialog.
    void Promise.all([
      import("@/features/pedagogy/data/stem-atlas-catalog"),
      import("@/lib/learning-api").then((mod) => mod.listTextbookKcLinks(materialId, workspaceId)).catch(() => []),
      import("@/features/pedagogy/transport/atlas-packs-api").then((mod) => mod.fetchAtlasPackCatalog()).catch(() => null),
    ]).then(([catalog, items, installed]) => {
      if (cancelled) return;
      setSubjects(catalog.STEM_ATLAS_SUBJECTS);
      setLinks(items);
      setPacks(installed?.packs ?? []);
      setFocus(readSubjectFocusScope(workspaceId));
    }).catch(() => {
      if (!cancelled) setOutlineFailed(true);
    }).finally(() => {
      if (!cancelled) setLoadingLinks(false);
    });
    return () => { cancelled = true; };
  }, [open, materialId, workspaceId, attempt]);

  const subjectId = chosenSubject || textbookSubject(subjects, links, currentLocator, materialTitle ?? "", focus);
  const missingPack = packs.find((p) => p.subject_id === subjectId && !p.installed);
  useEffect(() => {
    if (!open || loadingLinks) return;
    setOutline(null);
    setUnitId("");
    setAtlasKcId("");
    setLoadingOutline(false);
    if (!subjectId || missingPack) return;
    setOutlineFailed(false);
    let cancelled = false;
    setLoadingOutline(true);
    void import("@/features/pedagogy/transport/stem-atlas-api")
      .then((mod) => mod.fetchStemSubjectOutline(subjectId, { workspaceId }))
      .then((res) => {
        if (cancelled) return;
        if (res.subject_id !== subjectId || !res.units?.length) {
          setOutlineFailed(true);
          return;
        }
        setOutline(res);
        const firstUnit = res.units[0];
        const firstKc = firstUnit?.topics?.[0]?.sub_kcs?.[0];
        setUnitId(firstUnit?.unit_id ?? "");
        setAtlasKcId(firstKc?.sub_kc_id ?? "");
      })
      .catch(() => {
        if (!cancelled) setOutlineFailed(true);
      })
      .finally(() => {
        if (!cancelled) setLoadingOutline(false);
      });
    return () => { cancelled = true; };
  }, [open, loadingLinks, subjectId, missingPack, workspaceId]);

  const activeUnit = outline?.units?.find((u) => u.unit_id === unitId);
  const unitKcs =
    activeUnit?.topics?.flatMap((topic) => topic.sub_kcs ?? []) ?? [];
  const selectedKc = unitKcs.find((k) => k.sub_kc_id === atlasKcId);

  const currentPageLinkCount = links.filter(
    (item) =>
      currentLocator >= item.locator_from && currentLocator <= item.locator_to,
  ).length;

  // Keep the existing loading line until the saved titles can render together.
  const loadingMessage = open && (
    <p className="text-[12.5px] text-[var(--muted-foreground)]">
      {t("Loading…")}
    </p>
  );

  const canBind = !saving && !loadingLinks && !loadingOutline && !missingPack && !outlineFailed &&
    !!materialId && !!subjectId && !!selectedKc && outline?.subject_id === subjectId;
  const handleSaveLink = async () => {
    if (!canBind) return;
    setSaving(true);
    setError(null);
    try {
      const { createTextbookKcLink } = await import("@/lib/learning-api");
      const created = await createTextbookKcLink(
        materialId,
        {
          material_id: materialId,
          subject_id: subjectId,
          unit_id: unitId,
          atlas_kc_id: atlasKcId,
          kc_name_zh: selectedKc?.name_zh ?? "",
          locator_from: currentLocator,
          locator_to: currentLocator,
          label:
            label.trim() ||
            (materialTitle
              ? `${materialTitle} p.${currentLocator}`
              : `p.${currentLocator}`),
        },
        workspaceId,
      );
      setLinks((prev) => [created, ...prev]);
      setLabel("");
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteLink = async (linkId: string) => {
    try {
      const { deleteTextbookKcLink } = await import("@/lib/learning-api");
      await deleteTextbookKcLink(materialId, linkId, workspaceId);
      setLinks((prev) => prev.filter((item) => item.link_id !== linkId));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const shortLabel = t("readingSpeed.chrome.atlasShort");
  const visibleLabel = currentPageLinkCount > 0 ? `${shortLabel} ${currentPageLinkCount}` : shortLabel;

  return (
    <>
      <Tooltip label={t("phase1_ui.textbookBridge.chipLabel")} suppressed={open}>
        <button
          type="button"
          data-testid="textbook-kc-bridge-trigger"
          aria-label={controlName(visibleLabel, t("phase1_ui.textbookBridge.chipLabel"))}
          onClick={() => {
            setLoadingLinks(true);
            setOpen(true);
          }}
          className={`inline-flex h-7 shrink-0 items-center gap-1 rounded-[var(--dt-radius-md)] border px-2 text-[12px] font-medium transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)] ${
            currentPageLinkCount > 0
              ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)]"
              : "border-[var(--border)] bg-[var(--card)] text-[var(--foreground-secondary)] hover:border-[var(--primary)] hover:text-[var(--foreground)]"
          }`}
        >
          <Link2 size={13} aria-hidden="true" />
          <span className="hidden lg:inline">
            {shortLabel}
          </span>
          {currentPageLinkCount > 0 ? (
            <span className="tabular-nums">{currentPageLinkCount}</span>
          ) : null}
        </button>
      </Tooltip>

      {open ? (
        <LazyDialog
          open={open}
          onClose={() => setOpen(false)}
          title={t("phase1_ui.textbookBridge.dialogTitle")}
          description={t("phase1_ui.textbookBridge.dialogDesc")}
          closeLabel={t("Close")}
          size="md"
        >
          <div data-testid="textbook-kc-bridge-popover" className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--dt-radius-md)] bg-[var(--info-surface)] px-3 py-2 text-[12.5px] text-[var(--info-foreground)]">
              <span className="font-medium tabular-nums">
                {t("phase1_ui.textbookBridge.currentPage", {
                  page: currentLocator,
                })}
              </span>
              <span>{t("phase1_ui.textbookBridge.noFsrsNotice")}</span>
            </div>

            {error ? (
              <div
                role="alert"
                className="rounded-[var(--dt-radius-md)] border border-[var(--destructive)] bg-[var(--background)] px-3 py-2 text-[13px] text-[var(--destructive)]"
              >
                {error}
              </div>
            ) : null}

            {missingPack && !loadingLinks ? (
              <TextbookPackDownload
                key={missingPack.subject_id}
                pack={missingPack}
                onInstalled={(id) => setPacks((rows) => rows.filter((p) => p.subject_id !== id))}
              />
            ) : outlineFailed && !loadingLinks ? (
              <button type="button" className="text-sm underline" onClick={() => retry((n) => n + 1)}>
                {t("phase1_ui.textbookBridge.retryOutline")}
              </button>
            ) : null}
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <label className="flex flex-col gap-1">
                <span className="text-[12.5px] font-medium text-[var(--foreground-secondary)]">
                  {t("phase1_ui.textbookBridge.subjectLabel")}
                </span>
                <select
                  data-testid="bridge-subject-select"
                  value={subjectId}
                  disabled={loadingLinks || saving}
                  onChange={(event) => {
                    setChosenSubject(event.target.value);
                    setError(null);
                  }}
                  className="min-h-[44px] rounded-[var(--dt-radius-md)] border border-[var(--input)] bg-[var(--background)] px-2.5 text-[13px] text-[var(--foreground)]"
                >
                  <option value="" disabled>{t("phase1_ui.textbookBridge.subjectLabel")}</option>
                  {subjects.map((subj) => (
                    <option key={subj.subjectId} value={subj.subjectId}>
                      {zh ? subj.nameZh : subj.nameEn}
                    </option>
                  ))}
                </select>
              </label>

              <label className="flex flex-col gap-1">
                <span className="text-[12.5px] font-medium text-[var(--foreground-secondary)]">
                  {t("phase1_ui.textbookBridge.unitLabel")}
                </span>
                <select
                  data-testid="bridge-unit-select"
                  disabled={loadingOutline || !outline?.units?.length}
                  value={unitId}
                  onChange={(event) => {
                    const nextUnitId = event.target.value;
                    setUnitId(nextUnitId);
                    const nextUnit = outline?.units?.find(
                      (u) => u.unit_id === nextUnitId,
                    );
                    const firstKc = nextUnit?.topics?.[0]?.sub_kcs?.[0];
                    setAtlasKcId(firstKc?.sub_kc_id ?? "");
                  }}
                  className="min-h-[44px] rounded-[var(--dt-radius-md)] border border-[var(--input)] bg-[var(--background)] px-2.5 text-[13px] text-[var(--foreground)]"
                >
                  {loadingOutline ? (
                    <option value="">
                      {t("phase1_ui.textbookBridge.loadingOutline")}
                    </option>
                  ) : (
                    (outline?.units ?? []).map((u) => (
                      <option key={u.unit_id} value={u.unit_id}>
                        {stripMathDelimitersToPlainText(u.name_zh)}
                      </option>
                    ))
                  )}
                </select>
              </label>
            </div>

            <label className="flex flex-col gap-1">
              <span className="text-[12.5px] font-medium text-[var(--foreground-secondary)]">
                {t("phase1_ui.textbookBridge.kcLabel")}
              </span>
              <select
                data-testid="bridge-kc-select"
                disabled={loadingOutline || unitKcs.length === 0}
                value={atlasKcId}
                onChange={(event) => setAtlasKcId(event.target.value)}
                className="min-h-[44px] rounded-[var(--dt-radius-md)] border border-[var(--input)] bg-[var(--background)] px-2.5 text-[13px] text-[var(--foreground)]"
              >
                {unitKcs.map((kc) => (
                  <option key={kc.sub_kc_id} value={kc.sub_kc_id}>
                    {stripMathDelimitersToPlainText(kc.name_zh)}
                  </option>
                ))}
              </select>
            </label>

            <label className="flex flex-col gap-1">
              <span className="text-[12.5px] font-medium text-[var(--foreground-secondary)]">
                {t("phase1_ui.textbookBridge.noteLabel")}
              </span>
              <input
                type="text"
                data-testid="bridge-label-input"
                value={label}
                onChange={(event) => setLabel(event.target.value)}
                placeholder={t("phase1_ui.textbookBridge.notePlaceholder")}
                className="min-h-[44px] rounded-[var(--dt-radius-md)] border border-[var(--input)] bg-[var(--background)] px-3 text-[13px] text-[var(--foreground)]"
              />
            </label>

            <div className="flex justify-end">
              <button
                type="button"
                data-testid="bridge-save-btn"
                disabled={!canBind}
                onClick={() => void handleSaveLink()}
                className="inline-flex min-h-[44px] items-center gap-2 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-4 text-[13px] font-semibold text-[var(--primary-foreground)] disabled:opacity-50"
              >
                {saving ? (
                  <Loader2
                    size={14}
                    className="animate-spin motion-reduce:animate-none"
                    aria-hidden="true"
                  />
                ) : null}
                <span>{t("phase1_ui.textbookBridge.saveBtn")}</span>
              </button>
            </div>

            <div className="space-y-2 border-t border-[var(--border)] pt-3">
              <h3 className="text-[13px] font-semibold text-[var(--foreground)]">
                {t("phase1_ui.textbookBridge.savedLinksTitle")}
              </h3>
              {loadingLinks ? loadingMessage : links.length === 0 ? (
                <p className="text-[12.5px] text-[var(--muted-foreground)]">
                  {t("phase1_ui.textbookBridge.noLinks")}
                </p>
              ) : (
                <Suspense fallback={loadingMessage}>
                  <ul className="divide-y divide-[var(--border)]">
                  {links.map((item) => {
                    const subj = subjects.find(
                      (s) => s.subjectId === item.subject_id,
                    );
                    const subjTitle = subj
                      ? zh
                        ? subj.nameZh
                        : subj.nameEn
                      : t("phase1_ui.textbookBridge.currentPage", {
                          page: item.locator_from,
                        });
                    return (
                    <li
                      key={item.link_id}
                      data-testid={`bridge-link-item-${item.link_id}`}
                      className="flex flex-wrap items-center justify-between gap-2 py-2 text-[13px]"
                    >
                      <div className="min-w-0 flex-1">
                        <div className="truncate font-medium text-[var(--foreground)]">
                          <InlineMathText
                            text={item.kc_name_zh || t("phase1_ui.textbookBridge.kcLabel")}
                            inlineDisplayMath
                          />
                        </div>
                        <div className="truncate text-[12.5px] text-[var(--muted-foreground)]">
                          {item.label || subjTitle}
                        </div>
                      </div>
                      <div className="flex shrink-0 items-center gap-1.5">
                        {onJumpToLocator ? (
                          <button
                            type="button"
                            data-testid={`bridge-jump-${item.link_id}`}
                            onClick={() => {
                              onJumpToLocator(item.locator_from);
                              setOpen(false);
                            }}
                            className="inline-flex min-h-[44px] items-center rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-2.5 text-[12.5px] font-medium tabular-nums text-[var(--primary)]"
                          >
                            {t("phase1_ui.textbookBridge.jumpBackBtn", {
                              page: item.locator_from,
                            })}
                          </button>
                        ) : null}
                        {onNavigateToSubject ? (
                          <button
                            type="button"
                            onClick={() =>
                              onNavigateToSubject(item.subject_id, item.atlas_kc_id)
                            }
                            aria-label={t("phase1_ui.textbookBridge.openStudyBtn")}
                            className="inline-flex min-h-[44px] min-w-[44px] items-center justify-center rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] text-[var(--foreground-secondary)] hover:text-[var(--primary)]"
                          >
                            <ArrowUpRight size={14} aria-hidden="true" />
                          </button>
                        ) : null}
                        <button
                          type="button"
                          data-testid={`bridge-open-wiki-${item.link_id}`}
                          onClick={() => {
                            const targetWs = normalizeWorkspaceId(
                              workspaceId ?? activeWorkspaceId(),
                            );
                            const href = scopedUrl(
                              `/notebooks?tab=wiki&kc=${encodeURIComponent(item.atlas_kc_id)}`,
                              targetWs,
                            );
                            setOpen(false);
                            router.push(href);
                          }}
                          aria-label={t("v1_1_wiki.bridge.openWikiBtn", {
                            defaultValue: "Open Wiki Page",
                          })}
                          className="inline-flex min-h-[44px] items-center gap-1 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-2.5 text-[12.5px] font-medium text-[var(--foreground)] hover:border-[var(--primary)] hover:text-[var(--primary)]"
                        >
                          <BookOpen size={13} aria-hidden="true" />
                          <span>
                            {t("v1_1_wiki.bridge.openWikiBtn", {
                              defaultValue: "Open Wiki Page",
                            })}
                          </span>
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleDeleteLink(item.link_id)}
                          aria-label={t("phase1_ui.textbookBridge.removeBtn")}
                          className="inline-flex min-h-[44px] min-w-[44px] items-center justify-center rounded-[var(--dt-radius-md)] text-[var(--muted-foreground)] hover:text-[var(--destructive)]"
                        >
                          <Trash2 size={14} aria-hidden="true" />
                        </button>
                      </div>
                    </li>
                    );
                  })}
                  </ul>
                </Suspense>
              )}
            </div>
          </div>
        </LazyDialog>
      ) : null}
    </>
  );
}
