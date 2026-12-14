"use client";

import { useEffect, useState } from "react";
import { ChevronDown } from "lucide-react";
import { useTranslation } from "react-i18next";
import { WarmSelect } from "@/shared/ui/WarmSelect";
import { nativeJson } from "@/lib/native-json";

type Chapter = { node_id: string; title: string; start_locator: number; end_locator: number };
const tiers = ["L0_overview", "L1_pass60", "L2_solid80", "L3_high90", "L4_mastery95"] as const;
type Tier = (typeof tiers)[number];
type Target = { tier: Tier | null; exam_date: string | null };

export function GoalGradedRoadmapPanel({ materialId, currentLocator, onJumpToLocator }: {
  materialId: string; materialTitle?: string; currentLocator?: number; onJumpToLocator?: (page: number) => void;
}) {
  const { t, i18n } = useTranslation();
  const zh = i18n.language.startsWith("zh");
  const [open, setOpen] = useState(false);
  const [chapters, setChapters] = useState<Chapter[]>([]);
  const [tier, setTier] = useState<Tier>("L1_pass60");
  const [date, setDate] = useState("");
  const [busy, setBusy] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [saveError, setSaveError] = useState("");
  const [saved, setSaved] = useState(false);
  const [retry, setRetry] = useState(0);
  const material = encodeURIComponent(materialId);
  const targetUrl = `/api/practice/materials/${material}/study-target`;
  useEffect(() => {
    if (!open) return;
    const abort = new AbortController();
    const options = { signal: abort.signal };
    setBusy(true);
    setSaveError("");
    setSaved(false);
    setError("");
    Promise.all([
      nativeJson<{ chapters: Chapter[] }>(`/api/reading/materials/${material}/study-chapters?language=${zh ? "zh" : "en"}`, options),
      nativeJson<Target>(targetUrl, options),
    ]).then(([book, target]) => {
      if (abort.signal.aborted) return;
      setChapters(book.chapters); setTier(target.tier || "L1_pass60"); setDate(target.exam_date || "");
    }).catch((err: Error) => { if (!abort.signal.aborted) setError(err.message); })
      .finally(() => { if (!abort.signal.aborted) setBusy(false); });
    return () => abort.abort();
  }, [open, material, targetUrl, zh, retry]);
  async function save() {
    if (saving) return;
    setSaving(true); setSaveError(""); setSaved(false);
    try {
      await nativeJson<Target>(targetUrl, {method: "PUT", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({ tier, exam_date: date || null })});
      setSaved(true);
    } catch (err) { setSaveError(err instanceof Error ? err.message : t("Failed to save.")); }
    finally { setSaving(false); }
  }
  const labels: Record<Tier, string> = {
    L0_overview: t("goalPlan.tier.L0.label"),
    L1_pass60: t("goalPlan.tier.L1.label"),
    L2_solid80: t("goalPlan.tier.L2.label"),
    L3_high90: t("goalPlan.tier.L3.label"),
    L4_mastery95: t("goalPlan.tier.L4.label"),
  };
  const choices = tiers.map(value => ({ value, label: labels[value] }));
  return <section data-testid="goal-graded-roadmap-panel" className="space-y-3 border-t border-border pt-2">
    <button type="button" className="flex min-h-11 w-full items-center justify-between gap-2 text-left text-sm font-medium text-foreground hover:text-primary"
      data-testid="goal-plan-toggle-btn" aria-expanded={open} disabled={saving}
      onClick={() => setOpen(!open)}>
      {t("Chapters and study target")}
      <ChevronDown size={15} className={open ? "rotate-180" : ""} aria-hidden />
    </button>
    {open && <div className="space-y-3">
      {busy && <p role="status">{t("Loading...")}</p>}
      {error && <p role="alert">{error} <button type="button" onClick={() => setRetry(retry + 1)}>{t("Retry")}</button></p>}
      {!busy && !error && <>
      <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
        <span>{t("Target")}</span>
        <WarmSelect ariaLabel={t("Target")} value={tier} options={choices} disabled={saving}
          onChange={value => {
            const choice = choices.find(item => item.value === value);
            if (choice) setTier(choice.value);
            setSaved(false);
            setSaveError("");
          }} />
      </div>
      <label className="flex flex-wrap items-center justify-between gap-2 text-sm">
        {t("Exam date")}
        <input type="date" value={date} disabled={saving}
          className="min-h-11 rounded-lg border border-border bg-card px-2 tabular-nums"
          onChange={e => { setDate(e.target.value); setSaved(false); setSaveError(""); }} />
      </label>
      {saveError && <p role="alert" className="text-sm text-[var(--danger-text)]">{saveError}</p>}
      <button type="button" className="min-h-11 rounded-lg bg-primary px-3 text-sm text-primary-foreground"
        disabled={saving} onClick={() => void save()}>{saveError ? t("Retry") : t("Save")}</button>
      {saved && <span role="status">{t("Saved")}</span>}
        <ol>{chapters.map(chapter => <li key={chapter.node_id}><button type="button" className="min-h-11 text-left text-sm hover:text-primary" aria-current={currentLocator && currentLocator >= chapter.start_locator && currentLocator <= chapter.end_locator ? "location" : undefined} onClick={() => onJumpToLocator?.(chapter.start_locator)}>{chapter.title} · {chapter.start_locator}–{chapter.end_locator}</button></li>)}</ol>
      </>}
    </div>}
  </section>;
}
