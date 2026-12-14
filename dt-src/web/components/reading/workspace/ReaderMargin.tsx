"use client";

import { type FormEvent, useEffect, useMemo, useState, useSyncExternalStore } from "react";
import { Check, Loader2, NotebookPen, PenLine } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useReading } from "@/context/ReadingContext";
import { getUnitText } from "@/lib/reading-api";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import type { BriefSession } from "./brief-session";

type Preview = { title: string; passage: string };

/** Prefer complete, verbatim lines. Skip page furniture and isolated plot
 * labels instead of making a sentence out of unrelated axis fragments. */
export function marginExcerpt(text: string): Preview {
  const lines = text.slice(0, 3200).split(/\r?\n/).map(row => row.trim())
    .filter(row => row && !/^(?:\d+$|[-_*]{3,}$|[!|]|\[\[|<|\$\$|\\(?:begin|end)\b)/.test(row))
    .filter(row => row.length <= 260 && (row.match(/\$/g)?.length ?? 0) % 2 === 0);
  const head = lines[0] ?? "";
  const title = head.length <= 66 && /[\p{L}]/u.test(head) &&
      (/^#/.test(head) || !/[.。？！!?；;，,]$/.test(head))
    ? head.replace(/^#{1,6}\s+/, "").replace(/^\*\*(.+)\*\*$/, "$1")
    : "";
  const passage = lines.slice(title ? 1 : 0).find(row =>
    !row.startsWith("#") && !row.includes("**") &&
    (/[\p{Script=Han}]/u.test(row) ? row.length >= 9 : row.split(/\s+/).length >= 4),
  ) ?? "";
  return { title, passage };
}

type MarginProps = {
  materialId: string;
  page: number;
  isSection: boolean;
};

export function PageExcerpt({ materialId, page, isSection }: MarginProps) {
  const { t } = useTranslation();
  const [summary, setSummary] = useState<Preview | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const request = new AbortController();
    // A fling across a large PDF must not request every intervening page.
    const timer = window.setTimeout(() => {
      void getUnitText(materialId, page, request.signal).then(unit => {
        if (request.signal.aborted) return;
        if (unit.locator !== page) { setFailed(true); return; }
        setSummary(marginExcerpt(unit.text));
      }).catch(() => { if (!request.signal.aborted) setFailed(true); });
    }, 220);
    return () => { window.clearTimeout(timer); request.abort(); };
  }, [attempt, materialId, page]);
  if (failed) {
    return <p role="alert" className="text-sm text-muted-foreground">
      {t("reader.margin.loadFailed")}{" "}
      <button type="button" className="min-h-11 text-primary hover:underline"
        onClick={() => { setFailed(false); setAttempt(n => n + 1); }}>{t("Retry")}</button>
    </p>;
  }
  if (!summary) return <div className="min-h-20" role="status" aria-label={t("Loading...")} />;
  return (
    <div data-testid="reader-margin-excerpt" className="space-y-3 [overflow-wrap:anywhere]">
      <h3 className="font-serif text-xl font-semibold leading-snug text-foreground [text-wrap:balance]">
        <InlineMathText text={summary.title || t(isSection ? "reader.margin.section" : "reader.margin.page", { page })} />
      </h3>
      {summary.passage ? (
        <blockquote className="border-l-2 border-primary/55 pl-3.5 font-serif text-base leading-relaxed text-foreground [text-autospace:normal]">
          <InlineMathText text={summary.passage} />
        </blockquote>
      ) : (
        <p className="text-sm leading-relaxed text-muted-foreground">{t("reader.margin.noText")}</p>
      )}
    </div>
  );
}

function createPageNote(page: number, note: string, materialRevision?: number) {
  const now = Date.now() / 1000;
  const draft = {
    locator: page, kind: "note" as const, note, color: "yellow", quote: "",
    source_anchor: "", rects: [],
  };
  const pending = {
    ...draft, annotation_id: "pending-" + crypto.randomUUID(),
    material_revision: materialRevision, author: "user" as const, created_at: now, updated_at: now,
  };
  return { draft, pending };
}

/** Writes through the reader's existing annotation flow. An unsubmitted
 * draft stays with the originating page even when the panel unmounts. */
export function MarginNotes({ materialId, page, isSection, session, identity }: MarginProps & {
  session: BriefSession;
  identity: string;
}) {
  const { t } = useTranslation();
  const { material, annotations, saveMark } = useReading();
  const entry = useMemo(() => session(identity), [session, identity]);
  const { note, savingNote, noteFailed } = useSyncExternalStore(entry.subscribe, entry.read, entry.read);
  const [focused, setFocused] = useState(false);
  if (material?.material_id !== materialId) return null;
  const notes = annotations.filter(row => row.locator === page && row.note.trim() &&
    row.author === "user" && !row.annotation_id.startsWith("pending-") &&
    (!row.resolution || row.resolution === "resolved"));
  const title = t(isSection ? "reader.margin.sectionNotes" : "reader.margin.notes");
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const value = note.trim();
    if (!value || entry.read().savingNote) return;
    if (notes.some(item => item.note === value)) {
      entry.update({ note: "", noteFailed: false });
      return;
    }
    entry.update({ savingNote: true, noteFailed: false });
    const { draft, pending } = createPageNote(page, value, material.revision);
    const saved = await saveMark(draft, pending).catch(() => false);
    entry.update({ note: saved ? "" : value, noteFailed: !saved, savingNote: false });
    if (saved) setFocused(false);
  };
  return (
    <section className="mt-5 border-t border-border pt-5" aria-label={title} data-testid="reader-margin-notes">
      <h4 className="flex items-center gap-2 text-sm font-semibold text-foreground">
        <NotebookPen size={16} aria-hidden className="text-muted-foreground" />{title}
      </h4>
      {notes.map(item => (
        <p key={item.annotation_id} className="mt-3 whitespace-pre-wrap [text-wrap:pretty] text-sm leading-relaxed [overflow-wrap:anywhere]">
          <InlineMathText text={item.note} />
        </p>
      ))}
      <form className="mt-3" onSubmit={submit}
        onBlur={event => { if (!event.currentTarget.contains(event.relatedTarget)) setFocused(false); }}>
        <textarea rows={focused || note ? 4 : 2} value={note} maxLength={2000} aria-label={title}
          disabled={savingNote} onFocus={() => setFocused(true)}
          className="block min-h-11 w-full resize-y rounded-lg border border-border bg-background px-3 py-2.5 text-sm leading-relaxed text-foreground placeholder:text-muted-foreground focus-visible:border-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
          placeholder={t("reader.margin.placeholder")}
          onChange={event => entry.update({ note: event.target.value, noteFailed: false })}
          onKeyDown={event => {
            if (event.nativeEvent.isComposing) return;
            if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
              event.preventDefault();
              event.currentTarget.form?.requestSubmit();
            } else if (event.key === "Escape") {
              event.stopPropagation();
              event.currentTarget.blur();
            }
          }} />
        {(focused || note) && <div className="mt-1 flex flex-wrap items-center justify-between gap-1">
          <span className="text-xs text-muted-foreground">{t("reader.margin.shortcut")}</span>
          <button type="submit" className="inline-flex min-h-11 items-center gap-1.5 text-sm font-medium text-primary disabled:text-muted-foreground"
            disabled={savingNote || !note.trim()}>
            {savingNote ? <Loader2 size={14} className="animate-spin motion-reduce:animate-none" aria-hidden />
              : notes.length ? <PenLine size={14} aria-hidden /> : <Check size={14} aria-hidden />}
            {t("reader.margin.save")}
          </button>
        </div>}
        {noteFailed && <p role="alert" className="text-sm text-destructive">{t("reader.margin.failed")}</p>}
      </form>
    </section>
  );
}
