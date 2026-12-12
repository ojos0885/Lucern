"use client";

import { useCallback, useEffect, useImperativeHandle, useMemo, useRef, useState, type Ref } from "react";
import Link from "next/link";
import { BookOpen, CornerUpLeft, Pin } from "lucide-react";
import { useTranslation } from "react-i18next";
import type { JumpRequest } from "@/components/reading/PdfDocumentView";
import type { Lesson, Material, Note, Scope, Selection, StudyView } from "./api";
import { readerUrl, selection, sourceKey, sourceTitle } from "./core";
import AskPane from "./AskPane";
import LessonBar from "./LessonBar";
import { NoteList, ReceiptList } from "./References";
import SourceReader from "./SourceReader";
import StudyDialog from "./StudyDialog";
import type { Progress } from "./progress";
import { useReadingPoint } from "./useProgress";
import { readingContext, useQuestions } from "./useQuestions";

export type ReadingHandle = { openSource: (target?: Selection | null) => void; pause: () => void };

type Props = {
  ref: Ref<ReadingHandle>;
  view: StudyView;
  scope: Scope;
  active: boolean;
  progress?: Progress;
  onRestore: () => void;
  lesson?: Lesson | null;
  onLesson?: (item: Lesson | null) => void;
  onLink?: (item: Lesson) => void;
  compact: boolean;
  marginOpen: boolean;
  openMargin: () => void;
  closeMargin: () => void;
  onNote: (note: Note) => void;
  onRefresh: () => Promise<void>;
};
type Place = {
  material: string;
  locator: number;
  zoom: number;
  jump: JumpRequest;
};
type Panel = "question" | "notes" | "usage";
const tabs: Panel[] = ["question", "notes", "usage"];
export function firstPage(materials: Material[], progress?: Progress, lesson?: Lesson | null): Place {
  const point = lesson?.source ?? progress?.reading;
  const match = point && materials.find(m => m.material_id === point.material_id && m.revision === point.revision);
  const file = match ?? materials.find(item => item.role === "lecture" || item.role === "textbook") ?? materials[0];
  const locator = match ? Math.max(1,Math.min(match.unit_count,point?.locator ?? 1)) : 1;
  return {
    material:file.material_id,locator,zoom:match && match.material_id===progress?.reading?.material_id && match.revision===progress?.reading?.revision ? progress?.reading?.zoom ?? 1 : 1,
    jump:{nonce:1,locator},
  };
}

export default function ReadingRoom({
  ref, scope, view, active, lesson: opened, progress, onRestore, onLesson, onLink, compact, marginOpen, openMargin, closeMargin, onNote, onRefresh,
}: Props) {
  const { t } = useTranslation();
  const materials = useMemo(() => view.materials.filter(item => item.status === "ready"), [view.materials]);
  const [current, setCurrent] = useState(() => firstPage(materials, progress, opened));
  const [restored] = useState(progress?.reading?.lesson_id);
  const lessons = view.outline.lessons ?? [];
  const lesson = lessons.find(row=>row.id === (opened === undefined ? restored : opened?.id));
  const [panel, setPanel] = useState<Panel>("question");
  const [back, setBack] = useState<Selection | null>(null);
  const [fixed, setFixed] = useState<Selection | null>(null);
  const previous = useRef(new Map<string, Place>());
  const { forContext, selectPassage, stopAll } = useQuestions(scope, onNote);
  const file = materials.find(item => item.material_id === current.material) ?? materials[0];
  const here = selection(file, current.locator);
  const savedPage = useReadingPoint(scope, progress, {
    material_id:file.material_id, revision:file.revision, locator:current.locator,
    zoom:current.zoom, lesson_id:lesson?.id,
  }, active);
  const flush = savedPage.flush;
  // A temporary citation visit and an explicit pin have different lifetimes.
  const anchor = fixed ?? back ?? here;
  const questions = forContext(readingContext(anchor));
  const context = materials.find(item => item.material_id === anchor.material_id);
  const trackPage = useCallback((n: number) => {
    setCurrent(prev => prev.locator === n ? prev : { ...prev, locator: n });
  }, []);
  const zoom = useCallback((value: number) => {
    setCurrent(prev => ({ ...prev, zoom: value }));
  }, []);

  const navigate = useCallback((target: Selection) => {
    const match = materials.find(item => item.material_id === target.material_id && item.revision === target.revision);
    if (!match) return;
    const prior = previous.current.get(match.material_id);
    setCurrent(from => {
      const last = from.material === match.material_id ? from : prior;
      const n = Math.min(match.unit_count, Math.max(1, target.locator ?? last?.locator ?? 1));
      return {
        material: match.material_id, locator: n, zoom: last?.zoom ?? 1,
        jump: {
          locator: n, nonce: from.jump.nonce + 1, quote: target.quote || undefined,
          quoteOffset: "offset" in target && typeof target.offset === "number" ? target.offset : undefined,
        },
      };
    });
  }, [materials]);

  useEffect(() => {
    previous.current.set(current.material, current);
  }, [current]);

  useImperativeHandle(ref, () => ({
    pause() {
      void flush?.();
      stopAll();
      setCurrent(prev => prev.locator === prev.jump.locator ? prev : {
        ...prev, jump: { locator: prev.locator, nonce: prev.jump.nonce + 1 },
      });
    },
    openSource(target) {
      if (target) navigate(target);
      setBack(null);
      setFixed(null);
    },
  }), [navigate, stopAll, flush]);

  function turn(n: number) {
    navigate(selection(file, n));
  }

  const quote = useCallback((target: Selection) => {
    setPanel("question");
    setBack(null);
    setFixed(null);
    const place = selection(target, target.locator ?? 1);
    trackPage(place.locator ?? 1);
    selectPassage(readingContext(place), target);
    openMargin();
  }, [selectPassage, openMargin, trackPage]);

  function inspect(target: Selection) {
    if (!back) setBack(here);
    navigate(target);
    if (compact) closeMargin();
  }
  function go(target: Selection, keepPin = false) {
    setBack(null);
    if (!keepPin) setFixed(null);
    navigate(target);
  }
  function openLesson(item:Lesson|null){
    setFixed(null);
    setBack(null);
    if (item?.source) navigate(item.source);
    onLesson?.(item);
  }
  function choose(tab: Panel) {
    setPanel(tab);
    if (tab !== "question") void onRefresh();
  }

  const refs = { materials: view.materials, onJump: inspect };
  const margin = (
    <>
      <div className="flex min-h-12 flex-wrap items-stretch gap-x-5 border-b border-border px-5">
        {tabs.map(tab => (
          <button key={tab} type="button" className="study-tab" aria-pressed={panel === tab} onClick={() => choose(tab)}>
            {t(`study.tab.${tab}`)}
          </button>
        ))}
        {panel === "question" && !fixed && <button
          type="button" className="study-action ml-auto text-primary"
          aria-label={t("study.pinDiscussion")} onClick={() => setFixed(anchor)}>
          <Pin size={15} aria-hidden />{t("study.pinShort")}
        </button>}
      </div>
      <section key={panel === "question" ? sourceKey(anchor) : panel}
        aria-label={t(`study.tab.${panel}`)} className="study-scroll flex-1 px-5 pt-2">
        {panel === "notes" ? <NoteList notes={view.notes ?? []} {...refs} /> : panel === "usage" ?
          <ReceiptList receipts={view.receipts} /> : (
            <>
              {(fixed || back) && context && <div className="study-meta flex flex-wrap items-center justify-between gap-x-2 border-b border-border">
                <span role="status" className="min-w-32 flex-1 break-words">
                  {fixed && <Pin className="mr-1 inline text-primary" size={14} aria-hidden />}
                  {t(fixed ? "study.holdDiscussion" : "study.pinned", { name: context.title, location: sourceTitle(t, context, anchor.locator ?? 1) })}
                </span>
                <button type="button" className="study-action text-primary"
                  onClick={() => { setFixed(null); setBack(null); }}>{t("study.follow")}</button>
              </div>}
              <AskPane questions={questions} anchor={anchor} {...refs} onReturn={go}
                lessonTitle={lesson?.source && sourceKey(lesson.source)===sourceKey(anchor) ? lesson.title : undefined} />
            </>
          )}
      </section>
    </>
  );

  if (!active) return null;
  return (
    <div className="study-grid" data-folded={!marginOpen || compact}>
      <section className="flex min-h-0 min-w-0 flex-col" aria-label={t("study.original")}>
        {savedPage.error && <div className="study-margin flex flex-wrap items-center justify-between gap-x-2 border-b border-border px-4" role="alert">
          <span>{t(savedPage.error)}</span>
          <button type="button" className="study-action text-primary" onClick={savedPage.error === "study.pageNotSaved" ? savedPage.retry : onRestore}>
            {t(savedPage.error === "study.pageNotSaved" ? "Retry" : "study.restoreSaved")}
          </button>
        </div>}
        {lesson && <LessonBar lessons={lessons} lesson={lesson} here={here} onOpen={openLesson}
          onReturn={go} onLink={["lecture","textbook"].includes(file.role) && !view.outline.held ? onLink : undefined} />}
        <div className="min-h-0 min-w-0 flex-1">
          <SourceReader key={`${file.material_id}:${file.revision}`} file={file} workspaceId={scope.workspaceId}
            titleBar={
        <div className="flex min-h-11 min-w-44 flex-1 items-center gap-x-2">
          <span className="study-meta hidden xl:inline">{t(`study.role.${file.role}`)}</span>
          <select className="h-11 min-w-0 max-w-full flex-1 truncate bg-card font-semibold"
            aria-label={t("study.switchSource")} value={file.material_id}
            onChange={e => {
              const next = materials.find(item => item.material_id === e.target.value);
              if (next) go(selection(next), true);
            }}>
            {materials.map(row => <option key={row.material_id} value={row.material_id}>{row.title}</option>)}
          </select>
          {file.format !== "pdf" && <Link href={readerUrl(here, scope.workspaceId)} className="study-action" prefetch={false}>
            <BookOpen size={16} aria-hidden />{t("study.fullReader")}
          </Link>}
          {back && <button type="button" className="study-action text-primary" onClick={() => go(back, true)}>
            <CornerUpLeft size={16} aria-hidden />{t("study.return")}
          </button>}
        </div>
            }
            jump={current.jump} onNavigate={turn} onPage={trackPage} onSelect={quote}
            zoom={current.zoom} onZoom={zoom} />
        </div>
      </section>
      {marginOpen && (compact ?
        <StudyDialog title={t("study.margin")} onClose={closeMargin}>{margin}</StudyDialog>
        : <aside aria-label={t("study.margin")} className="study-margin-pane">{margin}</aside>)}
    </div>
  );
}
