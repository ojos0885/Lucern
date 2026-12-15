"use client";

import { useEffect, useRef, useState } from "react";
import { BookmarkPlus, Check, ChevronDown, Quote, Search, Send, Sparkles, Square, Tag, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import { PageExcerpt } from "@/components/reading/workspace/ReaderMargin";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import type { Selection } from "./api";
import { selection, sourceKey, sourceTitle } from "./core";
import { Meter, References, type ReferenceProps } from "./References";
import type { Questions } from "./useQuestions";
import type { GuideTab } from "./practiceContext";

type AskProps = ReferenceProps & {
  questions: Questions; anchor: Selection;
  onReturn?: (target: Selection) => void;
  contextLabel?: string;
  lessonTitle?:string;
  guidance?: { step?: string; reason?: string; tab: GuideTab };
  tutorMode?: "default" | "four_step";
  knowledgePoint?: string;
  anchorLabel?: string;
};

function ScopePicker({ materials, anchor, questions, contextLabel, tutorMode }: Omit<AskProps, "onJump">) {
  const { t } = useTranslation();
  const { sources, patch, entry } = questions;
  const [open, setOpen] = useState(false);
  const chosen = sources.find(row => row.material_id === anchor.material_id);
  const active = materials.find(row => row.material_id === anchor.material_id);
  const current = active && anchor.locator && sourceTitle(t, active, anchor.locator);
  const activeStyle = entry.responseStyle ?? tutorMode ?? "default";
  const update = (next: readonly Selection[]) => patch({
    sources: next, retry: undefined, explain: activeStyle === "four_step", error: "",
  });
  const hasQuote = !!chosen?.quote;
  return (
    <section>
      <button className="flex min-h-11 w-full items-center gap-2 text-left" type="button"
        onClick={() => setOpen(prev => !prev)} aria-expanded={open}>
        <span className="flex-1 font-semibold">{t("study.queryScope")}</span>
        <span className="study-meta">{sources.length === 1 && chosen && current && chosen.locator
          ? hasQuote ? t("study.selectionAt", { location: current }) : current
          : t("study.nFiles", { n: sources.length })}</span>
        <ChevronDown size={16} className={open ? "rotate-180" : ""} aria-hidden />
      </button>
      {contextLabel && <p className="study-meta mb-2">{contextLabel}</p>}
      {hasQuote && <div className="mb-3 flex items-start gap-1 border-l-2 border-primary pl-3">
        <p className="study-margin line-clamp-4 min-w-0 flex-1" title={chosen.quote}>{chosen.quote}</p>
        <button type="button" className="study-tool" disabled={!!entry.pending} aria-label={t("study.removePassage")}
          onClick={() => update(sources.map(row => row === chosen ? selection(row, row.locator ?? undefined) : row))}>
          <X size={16} aria-hidden />
        </button>
      </div>}
      {open && (
        <fieldset disabled={!!entry.pending} className="mb-3 border-b border-border pb-3">
          <legend className="study-meta">{t("study.scopeHint")}</legend>
          {materials.map(item => {
            const isHere = item.material_id === anchor.material_id;
            const selected = sources.find(row => row.material_id === item.material_id);
            return <div key={item.material_id} className="flex flex-wrap items-center gap-x-3">
              <label className="flex min-h-11 min-w-36 flex-1 cursor-pointer items-center gap-2">
                <input type="checkbox" className="study-check" checked={!!selected}
                  disabled={item.status !== "ready" || (!selected && sources.length >= 8)}
                  onChange={() => update(selected ? sources.filter(row => row !== selected)
                    : [...sources, isHere ? anchor : selection(item)])} />
                <span className="break-words">{item.title || t("study.blockedSource")}
                  <span className="study-meta block">{t(`study.role.${item.role}`)}</span>
                </span>
              </label>
              {isHere && selected && !selected.quote && <button type="button" className="study-action"
                onClick={() => update(sources.map(row => row === selected ? (row.locator ? selection(item) : anchor) : row))}>
                {t(selected.locator ? "study.entire" : "study.onlyHere")}
              </button>}
              {isHere && selected && <p className="study-meta w-full pl-6">
                {selected.locator ? current : t("study.entireSelected")}
              </p>}
            </div>;
          })}
        </fieldset>
      )}
    </section>
  );
}

function Result({ questions, materials, onJump }: Pick<AskProps, "questions" | "materials" | "onJump">) {
  const { t } = useTranslation();
  const { entry, patch } = questions;
  if (!entry.reply) return null;
  const reply = entry.reply;
  const { request, response: result, saved } = reply;
  const cited = new Set(result.citations.map(c => c.material_id));
  const rest = result.matches.filter(c => !cited.has(c.material_id));
  const asked = result.searched.map(item => {
    const file = materials.find(row => row.material_id === item.material_id);
    return file && item.locator ? `${file.title} · ${sourceTitle(t, file, item.locator)}` : file?.title;
  });
  return (
    <section aria-label={t("study.lookup")} className="study-margin border-t border-border pt-4">
      <p className="study-meta">{t("study.searched", { names: asked.filter(Boolean).join(" / ") })}</p>
      <h3 className="my-2 font-semibold"><InlineMathText text={request.question} /></h3>
      <p role="status" className="study-meta">{t(result.stopped_by ? `study.stop.${result.stopped_by}` : `study.status.${result.status}`)}</p>
      {result.explanation && <div className="mt-2 whitespace-pre-wrap"><InlineMathText text={result.explanation} /></div>}
      {result.citations.length > 0 && <>
        <h4 className="mt-4 font-semibold">{t("study.cited")}</h4>
        <References entries={result.citations} materials={materials} onJump={onJump} />
      </>}
      {rest.length > 0 && <>
        {cited.size > 0 && <h4 className="mt-3 font-semibold">{t("study.otherMatches")}</h4>}
        <References entries={rest} materials={materials} onJump={onJump} />
      </>}
      {request.explain && result.status !== "no_match" && <Meter usage={result.usage} complete={result.metering_complete} stopped={result.stopped_by} />}
      {result.matches.length > 0 && <div className="mt-3">
        {saved ? <div className="flex flex-wrap items-center gap-x-2">
          <p role="status" className="flex min-h-11 items-center gap-2 text-primary">
            <Check size={16} aria-hidden />{t("study.saved")}</p>
          <button type="button" className="study-action" onClick={() => patch({reply:{...reply, saved:false},note:reply.savedText??""})}>
            {t("study.anotherNote")}
          </button>
        </div> : (
          <>
            <textarea rows={2} className="study-field w-full resize-y" aria-label={t("study.myNote")}
              placeholder={t("study.myNote")} value={entry.note ?? ""} maxLength={4000} disabled={entry.saving}
              onChange={e => patch({ note: e.target.value })} />
            <button className="study-action" type="button" disabled={entry.saving || !!entry.pending}
              onClick={() => void questions.remember()}>
              <BookmarkPlus size={16} aria-hidden />{t(entry.saving ? "study.saving" : "study.keep")}
            </button>
            {reply.savedText!=null && <button className="study-action" type="button" disabled={entry.saving}
              onClick={() => patch({reply:{...reply, saved:true},note:""})}>{t("Cancel")}</button>}
          </>
        )}
      </div>}
    </section>
  );
}

export default function AskPane(props: AskProps) {
  const { t, i18n } = useTranslation();
  const { questions, materials, anchor, onReturn, guidance, tutorMode, knowledgePoint, anchorLabel } = props;
  const { sources, entry, patch } = questions;
  const canSend = !!entry.text?.trim() && !entry.pending && sources.length > 0 && !entry.saving && !entry.note?.trim();
  const lang = i18n.language.startsWith("zh") ? "zh" : "en";
  const box = useRef<HTMLTextAreaElement>(null);
  const chosen = sources.find(row => row.material_id === anchor.material_id);
  const quote = chosen?.quote;
  const playbookQuote = entry.playbookQuote;
  const activeStyle = entry.responseStyle ?? tutorMode ?? "default";
  const isPlaybookTutor = tutorMode === "four_step";
  const explainOn = entry.explain ?? (isPlaybookTutor && activeStyle === "four_step");
  const attached = chosen?.revision === anchor.revision && (!chosen.locator || chosen.locator === anchor.locator) && !quote;
  const starters = guidance?.tab === "figure" ? ["study.starterLab"] :
    guidance?.tab === "short" ? ["study.starterCompact"] : ["study.starterWhy", "study.starterVerify"];
  const playbookStarters = [
    "v130Playbook.tutorQuickSteps",
    "v130Playbook.tutorQuickWhy",
    "v130Playbook.tutorQuickPitfall",
  ] as const;
  useEffect(() => {
    if (quote || playbookQuote?.text) box.current?.focus({ preventScroll: true });
  }, [quote, playbookQuote?.text]);

  return (
    <div className={props.guidance ? "study-margin flex flex-auto flex-col" : "study-margin flex min-h-full flex-col"}>
      {isPlaybookTutor && (
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2 border-b border-border py-2">
          <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-primary">
            <Sparkles size={14} aria-hidden />
            {t(activeStyle === "four_step" ? "v130Playbook.tutorModeFourStep" : "v130Playbook.tutorModeStandard")}
          </span>
          <button
            type="button"
            className="study-action text-xs"
            disabled={!!entry.pending}
            onClick={() => {
              const nextStyle = activeStyle === "four_step" ? "default" : "four_step";
              patch({
                responseStyle: nextStyle,
                explain: nextStyle === "four_step",
                retry: undefined,
              });
            }}
          >
            {t(activeStyle === "four_step" ? "v130Playbook.tutorModeStandard" : "v130Playbook.tutorModeFourStep")}
          </button>
        </div>
      )}
      <ScopePicker {...props} />
      {playbookQuote?.text && (
        <div
          data-playbook-quote=""
          className="mb-3 rounded-lg border border-primary/40 bg-info-surface p-3"
        >
          <div className="flex items-start gap-2">
            <Quote size={14} className="mt-1 shrink-0 text-info-foreground" aria-hidden />
            <div className="min-w-0 flex-1">
              <p className="text-xs font-medium text-info-foreground">
                {t("v130Playbook.tutorQuotedFrom")}
              </p>
              <p className="mt-1 line-clamp-4 text-sm text-foreground">
                <InlineMathText text={playbookQuote.text} />
              </p>
            </div>
            <button
              type="button"
              className="study-tool shrink-0"
              disabled={!!entry.pending}
              aria-label={t("v130Playbook.tutorClearQuote")}
              onClick={() => questions.quotePlaybook(null)}
            >
              <X size={15} aria-hidden />
            </button>
          </div>
        </div>
      )}
      {isPlaybookTutor && !entry.pending && !entry.text && (
        <div className="mb-2.5 flex flex-col items-start gap-0.5">
          {playbookStarters.map(key => (
            <button
              key={key}
              type="button"
              className="study-action min-h-9 py-1 text-left text-xs text-primary"
              onClick={() => {
                patch({ text: t(key), explain: true, responseStyle: "four_step", retry: undefined, error: "" });
                box.current?.focus();
              }}
            >
              {t(key)}
            </button>
          ))}
        </div>
      )}
      {!entry.reply && !quote && !playbookQuote?.text && !isPlaybookTutor && !props.contextLabel && anchor.locator && sources.some(row =>
        row.material_id === anchor.material_id && row.locator === anchor.locator) && (
        <div className="mb-6 mt-4">
          <PageExcerpt key={sourceKey(anchor)} materialId={anchor.material_id} page={anchor.locator}
            isSection={materials.find(row => row.material_id === anchor.material_id)?.unit !== "page"} />
        </div>
      )}
      {guidance && !entry.reply && (attached ? (
        <section className="mt-3 border-t border-border pt-4" aria-label={t("study.askHere")}>
          {guidance.step && <p className="font-medium"><InlineMathText text={guidance.step} /></p>}
          {guidance.reason && (
            <div className="mt-6">
              <h3 className="study-meta mb-1">{t("study.reasonHere")}</h3>
              <p><InlineMathText text={guidance.reason} /></p>
            </div>
          )}
          {!entry.text && !entry.pending && <div className="-ml-2 mb-5 mt-4 flex flex-col items-start">
            {starters.map(key => <button key={key} type="button" className="study-action text-left text-primary"
              onClick={() => {
                patch({ text: t(key), retry: undefined, error: "" });
                box.current?.focus();
              }}>{t(key)}</button>)}
          </div>}
        </section>
      ) : <p className="study-meta mb-4">{t("study.stepDetached")}</p>)}
      <Result {...props} />
      {questions.elsewhere.length > 0 && onReturn && (
        <div className="mb-2 flex flex-wrap gap-1">
          {questions.elsewhere.map(target => {
            const file = materials.find(item => item.material_id === target.material_id);
            return file && <button key={sourceKey(target)} type="button" className="study-action text-left text-primary"
              onClick={() => onReturn(target)}>
              {t("study.returnDraft", { name: file.title, location: sourceTitle(t, file, target.locator ?? 1) })}
            </button>;
          })}
        </div>
      )}
      <form className="mt-auto border-t border-border bg-card pb-4 pt-4" onSubmit={e => { e.preventDefault(); if (canSend) void questions.ask(lang); }}>
        {props.lessonTitle && !entry.text && !entry.pending && !entry.reply && !quote && chosen?.locator===anchor.locator &&
          <button className="study-action mb-1 text-left text-primary" type="button" onClick={()=>{
            patch({text:t("study.lessonPrompt",{name:props.lessonTitle}),retry:undefined,error:""});
            box.current?.focus()
          }}>{t("study.askLesson")}</button>}
        <textarea ref={box} data-study-question rows={3} maxLength={1000}
          value={entry.text ?? ""} disabled={!!entry.pending}
          aria-label={t("study.ask")} placeholder={t(quote ? "study.askPassage" : guidance && attached ? "study.askHere" : "study.askExample")}
          onChange={e => patch({ text: e.target.value, retry: undefined, error: "" })}
          onKeyDown={e => {
            if ((e.ctrlKey || e.metaKey) && e.key === "Enter" && !e.nativeEvent.isComposing) {
              e.preventDefault();
              if (canSend) void questions.ask(lang);
            }
          }}
          className="study-field w-full resize-y" />
        <div className="mt-1 flex flex-wrap items-center justify-between gap-x-3">
          <label className="flex min-h-11 cursor-pointer items-center gap-2">
            <input type="checkbox" className="study-check" checked={explainOn} disabled={!!entry.pending}
              onChange={e => patch({ explain: e.target.checked, retry: undefined })} />
            {t("study.withModel")}
          </label>
          {entry.pending ? (
            <button key="stop" type="button" className="study-action" onClick={event=>{event.preventDefault();questions.stop()}}>
              <Square size={14} aria-hidden />{t("study.stop")}
            </button>
          ) : (
            <button key="send" type="submit" className={canSend ? "study-primary" : "study-action"} disabled={!canSend}>
              {explainOn ? <Send size={16} aria-hidden /> : <Search size={16} aria-hidden />}
              {t(explainOn ? "study.explain" : "study.find")}
            </button>
          )}
        </div>
        <p className="study-meta mt-2" role="status">
          {t(entry.pending ? "study.looking" : entry.note?.trim() ? "study.noteFirst" : !sources.length ?
            "study.chooseSource" : explainOn ? "study.modelPolicy" : "study.localOnly")}
        </p>
        {entry.error && <div role="alert" className="mt-3 text-destructive">
          {t(entry.error)}
          {entry.retry && <button type="button" className="study-action" disabled={!!entry.pending}
            onClick={() => void questions.ask(lang, true)}>{t("study.recoverRequest")}</button>}
        </div>}
        {(knowledgePoint || playbookQuote?.knowledgePoint || anchorLabel || playbookQuote?.anchorLabel) && (
          <div
            data-tutor-capsules=""
            className="mt-3 flex flex-wrap items-center gap-2 border-t border-border pt-2.5"
          >
            {(playbookQuote?.knowledgePoint || knowledgePoint) && (
              <span className="inline-flex max-w-full items-center gap-1 rounded-full bg-secondary px-2.5 py-1 text-xs font-medium text-secondary-foreground">
                <Tag size={12} className="shrink-0" aria-hidden />
                <span className="truncate">
                  {t("v130Playbook.tutorFooterKc")}: {playbookQuote?.knowledgePoint || knowledgePoint}
                </span>
              </span>
            )}
            {(playbookQuote?.anchorLabel || anchorLabel) && (
              <span className="inline-flex max-w-full items-center gap-1 rounded-full bg-info-surface px-2.5 py-1 text-xs font-medium text-info-foreground">
                <Quote size={12} className="shrink-0" aria-hidden />
                <span className="truncate">
                  {t("v130Playbook.tutorFooterCite")}: {playbookQuote?.anchorLabel || anchorLabel}
                </span>
              </span>
            )}
          </div>
        )}
      </form>
    </div>
  );
}
