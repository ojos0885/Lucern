"use client";

import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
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
  const [saved, setSaved] = useState(false);
  const [retry, setRetry] = useState(0);
  const material = encodeURIComponent(materialId);
  const targetUrl = `/api/practice/materials/${material}/study-target`;
  useEffect(() => {
    if (!open) return;
    const abort = new AbortController();
    const options = { signal: abort.signal };
    setBusy(true);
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
    setSaving(true); setError(""); setSaved(false);
    try {
      await nativeJson<Target>(targetUrl, {method: "PUT", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({ tier, exam_date: date || null })});
      setSaved(true);
    } catch (err) { setError(err instanceof Error ? err.message : String(err)); }
    finally { setSaving(false); }
  }
  const labels = zh ? ["概览", "及格", "扎实理解", "高分", "精通"] : ["Overview", "Pass", "Solid understanding", "High score", "Mastery"];
  return <section data-testid="goal-graded-roadmap-panel" className="space-y-3">
    <button type="button" data-testid="goal-plan-toggle-btn" aria-expanded={open} onClick={() => setOpen(!open)}>{zh ? "章节与学习目标" : t("Chapters and study target")}</button>
    {open && <div className="space-y-3">
      {busy && <p role="status">{t("Loading...")}</p>}
      {error && <p role="alert">{error} <button type="button" onClick={() => setRetry(retry + 1)}>{t("Retry")}</button></p>}
      {!busy && !error && <>
        <label className="flex items-center gap-2">{zh ? "目标" : t("Target")}<select value={tier} onChange={e => {setTier(e.target.value as Tier); setSaved(false);}}>{tiers.map((id, i) => <option key={id} value={id}>L{i} · {labels[i]}</option>)}</select></label>
        <label className="flex items-center gap-2">{zh ? "考试日期" : t("Exam date")}<input type="date" value={date} onChange={e => {setDate(e.target.value); setSaved(false);}} /></label>
        <button type="button" disabled={saving} onClick={() => void save()}>{t("Save")}</button> {saved && <span role="status">{t("Saved")}</span>}
        <ol>{chapters.map(chapter => <li key={chapter.node_id}><button type="button" aria-current={currentLocator && currentLocator >= chapter.start_locator && currentLocator <= chapter.end_locator ? "location" : undefined} onClick={() => onJumpToLocator?.(chapter.start_locator)}>{chapter.title} · {chapter.start_locator}–{chapter.end_locator}</button></li>)}</ol>
      </>}
    </div>}
  </section>;
}
