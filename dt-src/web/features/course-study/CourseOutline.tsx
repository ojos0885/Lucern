"use client";

import { useEffect, useRef, useState } from "react";
import { ArrowDown, ArrowUp, Check, Minus, Plus } from "lucide-react";
import { useTranslation } from "react-i18next";
import { randomUuid } from "@/lib/random-uuid";
import { confirmOutline, previewOutline, type Lesson, type Scope, type Selection, type StudyView } from "./api";
import { selection, studyError } from "./core";
import StudyDialog from "./StudyDialog";
import { PageChoice, LessonSource } from "./LessonSources"
import { addLessons, validLesson, validSpan, shortLecture, spanFor, linkedFile, type LessonSpan } from "./lessonPlan"

export default function CourseOutline({ view, scope, onClose, onSaved, onOpen, link }: {
  link?: Lesson;
  view: StudyView; scope: Scope;
  onClose: () => void; onSaved: (outline: StudyView["outline"]) => void;
  onOpen: (lesson: Lesson) => void;
}) {
  const { t, i18n } = useTranslation();
  const { outline } = view;
  const [goal, setGoal] = useState("");
  const [sources, setSources] = useState<Selection[]>([]);
  const [draft, setDraft] = useState<Lesson[] | null>(()=>link && outline.lessons?.some(l=>l.id===link.id) && !outline.held?
    outline.lessons.map(l=>l.id===link.id?link:l):null);
  const [busy, setBusy] = useState<"preview" | "save" | null>(null);
  const [error, setError] = useState("");
  const pending = useRef<AbortController | null>(null);
  const token = useRef({ key: "", id: "" });
  const editor = useRef<HTMLElement | null>(null);
  const linked = view.materials.filter(row => row.status === "ready" && ["lecture", "textbook"].includes(row.role));
  const current = outline.lessons ?? [];
  const [span,setSpan]=useState<LessonSpan|null>(null)
  const selectedFile=sources.length===1?linkedFile(linked,sources[0]):null
  const room=Math.max(0,100-current.length-(goal.trim()?3:0))
  const canPropose=!!(goal.trim()||sources.length) && (!span||(!!selectedFile&&validSpan(selectedFile,span,room)))
  function choose(next:Selection[]){
    setSources(next)
    const file=next.length===1?linkedFile(linked,next[0]):null
    setSpan(file&&shortLecture(file)?spanFor(file,room):null)
    setError("")
  }
  const held = !!outline.held || current.length > 100;
  const removed = draft && current.filter(row => !draft.some(item => item.id === row.id));
  const canConfirm = !!draft?.length && draft.length <= 100 && draft.every(row => validLesson(row,view.materials));
  useEffect(() => () => pending.current?.abort(), []);
  useEffect(()=>{
    if(!link)return
    const frame=requestAnimationFrame(()=>editor.current?.querySelector<HTMLElement>('[data-linked-lesson]')?.scrollIntoView({block:'center'}))
    return ()=>window.cancelAnimationFrame(frame)
  },[link])

  function edit(rows: Lesson[]) {
    setDraft(rows);
    setError("");
    requestAnimationFrame(() => editor.current?.focus());
  }

  async function propose() {
    if (busy || !canPropose) return;
    setError("");
    setBusy("preview");
    const controller = new AbortController();
    pending.current = controller;
    try {
      const result = await previewOutline(scope, {
        goal, sources, ...(span?{page_range:{first:Number(span.first),last:Number(span.last)}}:{}), language: i18n.language.startsWith("zh") ? "zh" : "en",
      }, controller.signal);
      if(controller.signal.aborted) return
      if (result.syllabus_version !== outline.syllabus_version || result.version !== outline.version) {
        setError("study.conflict");
        return;
      }
      if (!result.lessons?.length) return setError("study.noHeadings");
      const added = addLessons(current,result.lessons)
      if(!added.length) return setError("study.inOutline")
      edit([...current,...added]);
    } catch (reason) {
      if (!controller.signal.aborted) setError(studyError(reason));
    } finally {
      pending.current = null;
      setBusy(null);
    }
  }

  async function confirm() {
    if (!canConfirm || busy || !draft) return;
    const payload = { lessons: draft, syllabus_version: outline.syllabus_version ?? "", base_version: outline.version ?? 0 };
    const key = JSON.stringify(payload);
    if (key !== token.current.key) token.current = { key, id: randomUuid() };
    setBusy("save");
    try {
      onSaved(await confirmOutline(scope, { ...payload, request_id: token.current.id }));
    } catch (reason) {
      setError(studyError(reason));
    } finally {
      setBusy(null);
    }
  }

  function move(index: number, offset: number) {
    if (!draft || !draft[index + offset]) return;
    const rows = [...draft];
    [rows[index], rows[index + offset]] = [rows[index + offset], rows[index]];
    setDraft(rows);
  }

  return (
    <StudyDialog title={t("study.outline")} onClose={onClose} busy={busy === "save"}
      footer={<>
        {error && <p role="alert" className="basis-full text-destructive">{t(error)}</p>}
        {draft && <p className="study-meta mr-auto">{t("study.draftCount", { n: draft.length })}</p>}
        {busy === "preview" ? (
          <button type="button" className="study-action" onClick={() => pending.current?.abort()}>{t("study.stop")}</button>
        ) : (
          <button type="button" className="study-action" disabled={!!busy}
            onClick={() => { if (draft) { setDraft(null); setError(""); } else onClose(); }}>
            {t(draft ? "study.cancelDraft" : "Close")}
          </button>
        )}
        {draft ? <button type="button" className="study-primary" disabled={!!busy || !canConfirm}
          onClick={() => void confirm()}><Check size={16} aria-hidden />{t("study.confirmOutline")}</button>
          : !held && <button type="button" className="study-primary" disabled={!!busy || !canPropose}
            onClick={() => void propose()}>{t(busy ? "study.previewing" : "study.propose")}</button>}
      </>}>
      {draft ? (
        <section ref={editor} tabIndex={-1}>
          <p className="study-margin">{t(linked.length ? "study.lessonEditor" : "study.unlinkedEditor")}</p>
          {removed && removed.length > 0 && <p role="status" className="mt-2 text-destructive">
            {t("study.willRemove", { names: removed.map(row => row.title).join(" / ") })}</p>}
          {draft.length > 100 && <p role="alert" className="text-destructive">{t("study.tooMany")}</p>}
          <ol className="mt-3">
            {draft.map((row, i) => {
              return <li key={row.id} data-linked-lesson={row.id===link?.id?'':undefined} className="study-list-row">
                {row.id===link?.id && <p className="study-meta ml-8">{t("study.anchorPage")}</p>}
                <div className="flex items-center gap-1">
                  <span className="study-meta w-7">{i + 1}</span>
                  <input maxLength={160} value={row.title} disabled={!!busy} className="study-field min-w-0 flex-1"
                    aria-label={t("study.lessonName", { n: i + 1 })}
                    onChange={e => setDraft(draft.map((item, index) => index === i ? { ...item, title: e.target.value } : item))} />
                  <button className="study-tool" type="button" disabled={!!busy || i === 0} onClick={() => move(i, -1)}
                    aria-label={t("study.up", { n: i + 1 })}><ArrowUp size={16} aria-hidden /></button>
                  <button className="study-tool" type="button" disabled={!!busy || i === draft.length - 1} onClick={() => move(i, 1)}
                    aria-label={t("study.down", { n: i + 1 })}><ArrowDown size={16} aria-hidden /></button>
                  <button className="study-tool" type="button" disabled={!!busy} onClick={() => setDraft(draft.filter((_, index) => i !== index))}
                    aria-label={t("study.drop", { n: i + 1 })}><Minus size={16} aria-hidden /></button>
                </div>
                <LessonSource materials={view.materials} row={row} n={i+1} disabled={!!busy}
                  onChange={source=>setDraft(draft.map((item,index)=>index===i?{...item,source}:item))}/>
                {!validLesson(row,view.materials)&&<p className="study-meta ml-8" role="alert">{t("study.fixLesson")}</p>}
              </li>;
            })}
          </ol>
          <button type="button" className="study-action mt-2" disabled={!!busy || draft.length >= 100}
            onClick={() => setDraft([...draft, { id: randomUuid(), title: "" }])}>
            <Plus size={16} aria-hidden />{t("study.addLesson")}
          </button>
        </section>
      ) : (
        <>
          {current.length > 0 && (
            <section className="mb-5">
              <div className="flex items-center justify-between">
                <h3 className="font-semibold">{t("study.coverage", { n: current.filter(row => row.covered).length, total: current.length })}</h3>
                {!held && <button type="button" className="study-action" onClick={() => edit([...current])}>{t("study.editOutline")}</button>}
              </div>
              <ol className="max-h-[34dvh] overflow-y-auto">
                {current.map((row, i) => <li key={row.id} className="border-b border-border">
                  <button type="button" className="flex min-h-11 w-full items-center gap-3 py-2 text-left hover:text-primary"
                    onClick={() => onOpen(row)}>
                    <span className="study-meta w-6">{i + 1}</span>
                    <span className="min-w-0 flex-1 break-words">{row.title}</span>
                    <span className="study-meta">{t(row.covered ? "study.covered" : !row.source ? "study.setSource" : row.source.locator ? "study.openSource" : "study.wholeFile")}</span>
                  </button>
                </li>)}
              </ol>
            </section>
          )}
          {held ? <p role="status">{t(outline.held ? "study.outlineHeld" : "study.legacyOutline")}</p> : (
            <fieldset disabled={!!busy}>
              <legend className="font-semibold">{t("study.goalTitle")}</legend>
              <p className="study-meta mt-1">{t("study.goalHint")}</p>
              <textarea maxLength={400} rows={2} data-modal-initial-focus value={goal}
                aria-label={t("study.goalTitle")} onChange={e => setGoal(e.target.value)}
                className="study-field mt-3 w-full resize-y" placeholder={t("study.goalExample")} />
              {linked.map(file => {
                const selected = sources.some(s => s.material_id === file.material_id);
                return (
                  <label key={file.material_id} className="flex min-h-11 cursor-pointer items-center gap-3">
                    <input type="checkbox" className="study-check" checked={selected} disabled={!selected && sources.length >= 8}
                      onChange={() => choose(selected ? sources.filter(s => s.material_id !== file.material_id)
                        : [...sources, selection(file)])} />{file.title}
                  </label>
                );
              })}
              {selectedFile && <PageChoice file={selectedFile} span={span} room={room} onChange={setSpan}/>}
            </fieldset>
          )}
        </>
      )}
    </StudyDialog>
  );
}
