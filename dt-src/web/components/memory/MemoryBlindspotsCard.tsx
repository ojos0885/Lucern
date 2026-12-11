import { useState } from "react";
import { CheckCircle2, RotateCcw } from "lucide-react";
import { useTranslation } from "react-i18next";
import { apiFetch, apiUrl, asJsonOrThrow } from "@/lib/api";
import { memoryRequest, type BlindspotItem, type DismissedBlindspotItem, type MemoryAuditItem } from "@/lib/memory-hub-api";
import { useMemoryHubData } from "./useMemoryHubData";

export function MemoryBlindspotsCard({ epoch, setActionError }: {
  epoch: number; setActionError: (message: string | null) => void;
}) {
  const { t } = useTranslation();
  const slice = useMemoryHubData<{ active: BlindspotItem[]; dismissed: DismissedBlindspotItem[]; memory_audits?: MemoryAuditItem[] }>("blindspots", epoch);
  const [edit, setEdit] = useState<{ id: string; text: string } | null>(null);
  const [saving, setSaving] = useState(false);
  const audits = slice.data?.memory_audits ?? [];
  async function saveAudit(item: MemoryAuditItem) {
    if (!edit?.text.trim() || saving) return;
    setSaving(true);
    try {
      await memoryRequest("doc/L3/" + item.key + "/entry/" + encodeURIComponent(item.entry_id), "PATCH", { text: edit.text.trim() });
      await slice.reload();
      setEdit(null);
    } catch (error) {
      setActionError(error instanceof Error ? error.message : t("Action failed"));
    } finally {
      setSaving(false);
    }
  }
  const activeBlindspots = (slice.data?.active ?? []).slice(0, 12);
  const dismissedBlindspots = (slice.data?.dismissed ?? []).slice(0, 12);
  const [blindspotBusy, setBlindspotBusy] = useState<string | null>(null);
  const handleDismissBlindspot = async (tag: string) => {
    if (blindspotBusy) return;
    setBlindspotBusy(tag);
    setActionError(null);
    try {
      const res = await apiFetch(apiUrl("/api/memory/blindspots/dismiss"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ tag, reason: "mastered" }),
      });
      await asJsonOrThrow(res);
      await slice.reload();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : t("Action failed"));
    } finally {
      setBlindspotBusy(null);
    }
  };

  const handleRestoreBlindspot = async (tag: string) => {
    if (blindspotBusy) return;
    setBlindspotBusy(tag);
    setActionError(null);
    try {
      const res = await apiFetch(apiUrl("/api/memory/blindspots/restore"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ tag }),
      });
      await asJsonOrThrow(res);
      await slice.reload();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : t("Action failed"));
    } finally {
      setBlindspotBusy(null);
    }
  };

  return (
<section
          data-testid="memory-blindspots-ledger"
          className="flex flex-col gap-3 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-5"
        >
          {audits.map(item => (
            <div key={item.entry_id} className="grid gap-2 rounded-lg border border-[var(--border)] p-3">
              <span className="text-xs font-semibold">{item.status === "superseded_by_decay"
                ? t("Review evidence changed") : t("Breakthrough verified")}</span>
              {edit?.id === item.entry_id ? (
                <form onSubmit={event => { event.preventDefault(); void saveAudit(item); }} className="grid gap-2">
                  <textarea aria-label={t("Edit memory")} maxLength={240} value={edit.text}
                    onChange={event => setEdit({ id: item.entry_id, text: event.target.value })} />
                  <div className="flex gap-3"><button disabled={saving || !edit.text.trim()}>{t("Save")}</button>
                    <button type="button" disabled={saving} onClick={() => setEdit(null)}>{t("Cancel")}</button></div>
                </form>
              ) : (
                <div><p>{item.text}</p><button type="button" onClick={() => setEdit({ id: item.entry_id, text: item.text })}>{t("Edit memory")}</button></div>
              )}
            </div>
          ))}
          {slice.error && <p role="alert">{slice.error}</p>}
          <div className="flex items-center gap-2">
            <span className="grid h-8 w-8 place-items-center rounded-lg bg-[var(--success-surface)] text-[var(--success-foreground)]">
              <CheckCircle2 className="h-4 w-4" />
            </span>
            <div>
              <h2 className="text-sm font-semibold text-[var(--foreground)]">
                {t("Active blindspots")}
              </h2>
              <p className="text-xs text-[var(--muted-foreground)]">
                {t(
                  "Mark conquered blindspots as mastered without altering your spaced-review schedule.",
                )}
              </p>
            </div>
          </div>

          <div className="space-y-1.5">
            {activeBlindspots.length === 0 ? (
              <p className="py-2 text-xs leading-relaxed text-[var(--muted-foreground)]">
                {t(
                  "No active blindspots right now. Repeated mistakes from practice appear here automatically.",
                )}
              </p>
            ) : (
              activeBlindspots.map((bs) => (
                <div
                  key={bs.tag}
                  className="flex items-center justify-between gap-2 rounded-xl border border-border/60 bg-background/60 px-3 py-2 text-xs"
                >
                  <div className="min-w-0 flex-1">
                    <p className="truncate font-medium text-[var(--foreground)]">
                      {bs.tag}
                    </p>
                    {bs.source ? (
                      <p className="truncate text-xs text-[var(--muted-foreground)]">
                        {bs.source}
                      </p>
                    ) : null}
                  </div>
                  <button
                    type="button"
                    disabled={blindspotBusy === bs.tag}
                    onClick={() => void handleDismissBlindspot(bs.tag)}
                    className="shrink-0 rounded-lg border border-success/35 bg-[var(--success-surface)] px-2.5 py-1 text-xs font-medium text-[var(--success-foreground)] hover:opacity-90 disabled:opacity-50"
                  >
                    {t("Mark mastered")}
                  </button>
                </div>
              ))
            )}
          </div>

          {dismissedBlindspots.length > 0 && (
            <div className="mt-1 border-t border-border/60 pt-2.5">
              <p className="mb-1.5 text-xs font-medium text-[var(--muted-foreground)]">
                {t("Dismissed blindspots ({{count}})", {
                  count: dismissedBlindspots.length,
                })}
              </p>
              <div className="flex flex-wrap gap-1.5">
                {dismissedBlindspots.map((item) => (
                  <span
                    key={item.tag_key}
                    className="inline-flex items-center gap-1 rounded-full border border-border bg-muted/40 px-2.5 py-0.5 text-xs text-[var(--muted-foreground)]"
                  >
                    <span>{item.tag}</span>
                    <button
                      type="button"
                      aria-label={t("Restore")}
                      disabled={blindspotBusy === item.tag}
                      onClick={() => void handleRestoreBlindspot(item.tag)}
                      className="rounded-full p-0.5 hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
                    >
                      <RotateCcw className="h-3 w-3" />
                    </button>
                  </span>
                ))}
              </div>
            </div>
          )}
        </section>
  );
}
