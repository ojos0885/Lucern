"use client";

import { useTranslation } from "react-i18next";
import { ArrowUpRight, ChevronDown } from "lucide-react";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import type { Citation, Material, Note, Schema, StudyView } from "./api";
import type { RecallPanel } from "./progress";
import { sourceTitle } from "./core";

export type ReferenceProps = {
  materials: readonly Material[];
  onJump: (citation: Citation) => void;
};

function Excerpt({ text }: { text: string }) {
  const { t } = useTranslation();
  const content = (
    <blockquote className="study-margin dt-learning-prose my-2 min-w-0 whitespace-pre-wrap break-words border-l-2 border-border pl-3">
      <InlineMathText text={text} />
    </blockquote>
  );
  if (text.length <= 180 && text.split("\n").length <= 5) return content;
  return (
    <details className="group pb-1">
      <summary className="study-meta flex min-h-11 cursor-pointer list-none items-center gap-2 hover:text-foreground">
        <ChevronDown size={15} className="group-open:rotate-180" aria-hidden />
        <span className="group-open:hidden">{t("study.showQuote")}</span>
        <span className="hidden group-open:inline">{t("study.hideQuote")}</span>
      </summary>
      {content}
    </details>
  );
}

export function References({ entries, materials, onJump }: ReferenceProps & {
  entries: readonly Citation[];
}) {
  const { t } = useTranslation();
  return (
    <ol className="divide-y divide-border">
      {entries.map(entry => {
        const file = materials.find(item => item.material_id === entry.material_id && item.revision === entry.revision);
        const ready = file?.status === "ready";
        return (
          <li key={JSON.stringify([entry.material_id, entry.revision, entry.locator, entry.offset, entry.quote.length])} className="py-1">
            {ready ? (
              <>
                <button className="group flex min-h-11 w-full items-center gap-2 text-left text-primary"
                  type="button" onClick={() => onJump(entry)}>
                  <span className="min-w-0 flex-1 break-words group-hover:underline">
                    {entry.title} · {sourceTitle(t, file, entry.locator)}
                  </span>
                  <ArrowUpRight aria-hidden size={16} className="shrink-0" />
                </button>
                <Excerpt text={entry.quote} />
              </>
            ) : <span className="study-meta">{t("study.blockedSource")}</span>}
          </li>
        );
      })}
    </ol>
  );
}

export function NoteList({ notes,onReview,...refs }: ReferenceProps & {
  notes: readonly Note[];
  onReview?:(note:Note, panel:RecallPanel)=>void;
}) {
  const { t, i18n } = useTranslation();
  const visible = new Map<string, Note[]>();
  for(const note of notes){
    const id=note.recall?.card_id ?? note.note_id;
    const copies=visible.get(id);
    if(copies) copies.push(note);
    else visible.set(id,[note]);
  }
  if (!notes.length) return <p className="study-margin py-3">{t("study.noNotes")}</p>;
  return (
    <ol className="study-margin">
      {Array.from(visible.values(),([note,...editions])=>{
        const review=note.recall;
        const latest=review?.recent?.[0];
        return <li key={note.note_id} className="study-list-row" data-reading-note="">
        <time className="study-meta">{new Date(note.saved_at * 1000).toLocaleString(i18n.language)}</time>
        {note.unavailable ? <p>{t("study.noteHeld")}</p> : (
          <>
            <h3 className="mt-2 break-words font-semibold"><InlineMathText text={note.question} /></h3>
            {review && onReview && <>
              <div className="study-meta mt-2 flex flex-wrap gap-x-3">
                {review.rating && <span>{t("study.previousRating",{rating:t(`study.rate.${review.rating}`)})}</span>}
                {latest && <span>{t(latest.matches?"study.matchesSource":"study.diffSource")}</span>}
              </div>
              <div className="-ml-2 flex flex-wrap items-center">
                <button type="button" className="study-action text-primary" onClick={()=>onReview(note,"card")}>{t("study.recallCard")}</button>
                {review.question && <button type="button" className="study-action text-primary"
                  onClick={()=>onReview(note,latest?"result":"quiz")}>{t(latest?"study.reviewChoice":"study.tryQuote")}</button>}
              </div>
            </>}
            {note.text && <p className="mt-1 whitespace-pre-wrap break-words"><InlineMathText text={note.text} /></p>}
            {editions.length>0 && <details>
              <summary className="study-meta min-h-11 cursor-pointer py-3">{t("study.sameReview")}</summary>
              {editions.map(old=><p className="mb-2 whitespace-pre-wrap break-words" key={old.note_id}><InlineMathText text={old.text||old.question}/></p>)}
            </details>}
            {note.explanation && (
              <details>
                <summary className="flex min-h-11 cursor-pointer items-center text-primary">{t("study.savedExplanation")}</summary>
                <p className="mb-2 whitespace-pre-wrap"><InlineMathText text={note.explanation} /></p>
              </details>
            )}
            <References entries={note.citations} {...refs} />
          </>
        )}
      </li>})}
    </ol>
  );
}

export function Meter({ usage, complete, stopped }: {
  usage?: readonly Schema["StudyUsage"][]; complete?: boolean; stopped?: Schema["StudyLookup"]["stopped_by"];
}) {
  const { t, i18n } = useTranslation();
  // Admission can stop a request before a single charge exists. If the
  // provider did record an earlier call, keep that evidence visible.
  if (stopped && !usage?.length) return null;
  const number = new Intl.NumberFormat(i18n.language, { maximumSignificantDigits: 8 });
  return (
    <div className="study-meta tabular-nums">
      {usage?.map((charge, index) => {
        const { currency, cost_low: low, cost_high: high, tokens } = charge;
        const cost = currency && low != null && high != null
          ? `${currency} ${number.format(low)}${high !== low ? `–${number.format(high)}` : ""}`
          : t(charge.has_price ? "study.costUnresolved" : "study.priceUnknown");
        return <p key={index} className="flex flex-wrap gap-x-3">
          {charge.local && <span>{t("study.localModel")}</span>}
          <span>{tokens == null ? t("study.tokensUnknown") : t(charge.estimated ? "study.estimated" : "study.tokens", { n: tokens.toLocaleString(i18n.language) })}</span>
          <span>{cost}</span>
        </p>;
      })}
      {(!usage?.length || !complete) && <p>{t("study.incomplete")}</p>}
    </div>
  );
}

export function ReceiptList({ receipts }: Pick<StudyView, "receipts">) {
  const { t, i18n } = useTranslation();
  return (
    <section className="study-margin">
      <p className="study-meta mt-2">{t("study.usageHint")}</p>
      {!receipts?.length && <p className="py-4">{t("study.noUsage")}</p>}
      <ol>
        {receipts?.map(receipt => <li className="study-list-row" key={receipt.lookup_id}>
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <time>{new Date(receipt.created_at * 1000).toLocaleString(i18n.language)}</time>
            <span className="font-medium">{t(receipt.stopped_by ? `study.stop.${receipt.stopped_by}` : `study.status.${receipt.status}`)}</span>
          </div>
          <Meter usage={receipt.usage} complete={receipt.metering_complete} stopped={receipt.stopped_by} />
        </li>)}
      </ol>
    </section>
  );
}
