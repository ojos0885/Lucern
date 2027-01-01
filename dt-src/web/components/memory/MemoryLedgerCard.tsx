import { useState, type FormEvent } from "react";
import { Check, Pencil, Plus, SlidersHorizontal, Trash2, UserRound, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import { isImeComposing } from "@/lib/ime";
import { memoryRequest, type LedgerName, type LineRowDTO } from "@/lib/memory-hub-api";
import { useMemoryHubData } from "./useMemoryHubData";

export function MemoryLedgerCard({ kind, epoch, onError }: {
  kind: LedgerName; epoch: number; onError: (message: string | null) => void;
}) {
  const { t } = useTranslation();
  const isProfile = kind === "profile";
  const idPrefix = isProfile ? "profile" : "pref";
  const Icon = isProfile ? UserRound : SlidersHorizontal;
  const root = "doc/L3/" + kind;
  const slice = useMemoryHubData<{ lines: LineRowDTO[] }>(root + "/lines", epoch);
  const lines = (slice.data?.lines ?? []).filter(line => line.kind === "bullet" && line.entry_id);
  const [draft, setDraft] = useState("");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editingText, setEditingText] = useState("");
  const [busy, setBusy] = useState(false);
  async function change(method: string, entryId: string, body?: unknown) {
    if (busy) return false;
    onError(null);
    setBusy(true);
    try {
      await memoryRequest(root + "/entry" + (entryId ? "/" + encodeURIComponent(entryId) : ""), method, body);
      await slice.reload();
      return true;
    } catch (reason) {
      onError(reason instanceof Error ? reason.message : t("Action failed"));
      return false;
    } finally { setBusy(false); }
  }
  async function add(event: FormEvent) {
    event.preventDefault();
    const text = draft.trim();
    if (text && await change("POST", "", { text, section: isProfile ? "Profile" : "Preferences" })) setDraft("");
  }
  async function saveEdit(id: string) {
    const text = editingText.trim();
    if (text && await change("PATCH", id, { text })) setEditingId(null);
  }
  const remove = (id: string) => change("DELETE", id);
  return (
<section
          data-testid={`memory-${kind}-ledger`}
          className="flex flex-col gap-3 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-5"
        >
          {slice.error && <p role="alert">{slice.error}</p>}
          <div className="flex items-center gap-2">
            <span className="grid h-8 w-8 place-items-center rounded-lg bg-primary/10 text-[var(--primary)]">
              <Icon className="h-4 w-4" />
            </span>
            <div>
              <h2 className="text-sm font-semibold text-[var(--foreground)]">
                {(isProfile ? t("Learning profile & goals") : t("Preferences ledger"))}
              </h2>
              <p className="text-xs text-[var(--muted-foreground)]">
                {(isProfile ? t("Background facts, exam targets, and current courses your tutor keeps in mind.") : t("Explicit habits and style rules the tutor follows across sessions."))}
              </p>
            </div>
          </div>

          <ul className="space-y-1.5">
            {lines.length === 0 ? (
              <li className="py-2 text-xs leading-relaxed text-[var(--muted-foreground)]">
                {(isProfile ? t("No background notes yet. Add your exam target, major, or current course below.") : t("No preferences saved yet. Add a clear study habit below (e.g. 'Explain with step-by-step LaTeX')."))}
              </li>
            ) : (
              lines.map((line) => {
                const eid = line.entry_id || "";
                const isEditing = editingId === eid;
                // Older servers may append the line's edit anchor to its text.
                // Strip only matching suffixes, leaving human citations intact.
                const marker = "[^" + eid + "]";
                let cleanText = line.text.replace(/^\s*-\s+/, "").trim();
                while (eid.startsWith("m_") && cleanText.endsWith(marker)) {
                  cleanText = cleanText.slice(0, -marker.length).trimEnd();
                }
                return (
                  <li
                    key={eid}
                    data-testid={`${idPrefix}-entry-${eid}`}
                    className="flex items-start justify-between gap-2 rounded-xl border border-border/60 bg-background/60 px-3 py-2 text-xs"
                  >
                    {isEditing ? (
                      <div className="flex min-w-0 flex-1 items-center gap-1.5">
                        <input
                          aria-label={t("Edit")}
                          value={editingText}
                          onChange={(e) => setEditingText(e.target.value)}
                          onKeyDown={(e) => {
                            if (isImeComposing(e)) return;
                            if (e.key === "Enter") void saveEdit(eid);
                            if (e.key === "Escape") setEditingId(null);
                          }}
                          className="min-w-0 flex-1 rounded-md border border-primary/50 bg-[var(--background)] px-2 py-1 text-xs outline-none"
                        />
                        <button
                          type="button"
                          aria-label={t("Save")}
                          disabled={busy}
                          onClick={() => void saveEdit(eid)}
                          className="rounded-md border border-primary/35 bg-[var(--accent)] p-1 text-[var(--accent-foreground)]"
                        >
                          <Check className="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          aria-label={t("Cancel")}
                          onClick={() => setEditingId(null)}
                          className="rounded-md p-1 text-[var(--muted-foreground)] hover:bg-[var(--muted)]"
                        >
                          <X className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    ) : (
                      <>
                        <span className="min-w-0 flex-1 leading-relaxed text-[var(--foreground)]">
                          {cleanText}
                        </span>
                        <div className="flex shrink-0 items-center gap-1">
                          <button
                            type="button"
                            aria-label={t("Edit")}
                            onClick={() => {
                              setEditingId(eid);
                              setEditingText(cleanText);
                            }}
                            className="rounded-md p-1 text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
                          >
                            <Pencil className="h-3 w-3" />
                          </button>
                          <button
                            type="button"
                            aria-label={t("Delete")}
                            disabled={busy}
                            onClick={() => void remove(eid)}
                            className="rounded-md p-1 text-[var(--muted-foreground)] hover:bg-destructive/10 hover:text-[var(--destructive)]"
                          >
                            <Trash2 className="h-3 w-3" />
                          </button>
                        </div>
                      </>
                    )}
                  </li>
                );
              })
            )}
          </ul>

          <form
            onSubmit={(e) => void add(e)}
            className="mt-auto flex items-center gap-2 pt-1"
          >
            <input
              aria-label={isProfile ? t("Add note") : t("Preferences")}
              data-testid={`memory-${idPrefix}-add-input`}
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              placeholder={(isProfile ? t("Add background note (e.g. Preparing for 2027 Math I & CS 408)…") : t("Add a preference (e.g. Always verify boundary conditions first)…"))}
              className="h-9 min-w-0 flex-1 rounded-xl border border-[var(--border)] bg-[var(--background)] px-3 text-xs outline-none focus:border-primary/60"
            />
            <button
              type="submit"
              data-testid={`memory-${idPrefix}-add-btn`}
              disabled={!draft.trim() || busy}
              className="inline-flex h-9 shrink-0 items-center gap-1 rounded-xl border border-[var(--border)] bg-[var(--secondary)] px-3 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:bg-[var(--accent)] disabled:opacity-45"
            >
              <Plus className="h-3.5 w-3.5" />
              <span>{t("Add")}</span>
            </button>
          </form>
        </section>
  );
}
