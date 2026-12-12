"use client";

import { useCallback, useEffect, useImperativeHandle, useMemo, useRef, useState, type Ref } from "react";
import Link from "next/link";
import { BookOpen, CornerUpLeft, FilePlus2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import type { JumpRequest } from "@/components/reading/PdfDocumentView";
import type { Lesson, Material, Mode, Note, Scope, Selection, StudyView } from "./api";
import { readerUrl, selection, sourceKey, sourceTitle } from "./core";
import AskPane from "./AskPane";
import { NoteList, ReceiptList } from "./References";
import SourceReader from "./SourceReader";
import StudyDialog from "./StudyDialog";
import { readingContext, useQuestions } from "./useQuestions";

export type ReadingHandle = { openSource: (target: Selection) => void };

type Props = {
  ref: Ref<ReadingHandle>;
  view: StudyView;
  scope: Scope;
  mode: Mode;
  lesson: Lesson | null;
  compact: boolean;
  marginOpen: boolean;
  openMargin: () => void;
  closeMargin: () => void;
  onNote: (note: Note) => void;
  onRefresh: () => Promise<void>;
  onManage: () => void;
};
type Place = {
  material: string;
  locator: number;
  zoom: number;
  jump: JumpRequest;
};
type Panel = "question" | "notes" | "usage";
const tabs: Panel[] = ["question", "notes", "usage"];
const first = (item: Material): Place => ({
  material: item.material_id, locator: 1, zoom: 1, jump: { nonce: 1, locator: 1 },
});

export default function ReadingRoom({
  ref, scope, view, mode, lesson, compact, marginOpen, openMargin, closeMargin, onNote, onRefresh, onManage,
}: Props) {
  const { t } = useTranslation();
  const materials = useMemo(() => view.materials.filter(item => item.status === "ready"), [view.materials]);
  const [locations, setLocations] = useState(() => ({
    reading: first(materials.find(item => item.role === "lecture" || item.role === "textbook") ?? materials[0]),
    exam: first(materials.find(item => item.role === "paper") ?? materials[0]),
  }));
  const [panel, setPanel] = useState<Panel>("question");
  const [back, setBack] = useState<Selection | null>(null);
  const [fixed, setFixed] = useState<Selection | null>(null);
  const previous = useRef(new Map<string, Place>());
  const { forContext, selectPassage } = useQuestions(scope, onNote);
  const current = locations[mode];
  const file = materials.find(item => item.material_id === current.material) ?? materials[0];
  const here = selection(file, current.locator);
  const anchor = fixed ?? here;
  const questions = forContext(readingContext(anchor));
  const context = materials.find(item => item.material_id === anchor.material_id);
  const trackPage = useCallback((n: number) => {
    setLocations(all => all[mode].locator === n ? all : { ...all, [mode]: { ...all[mode], locator: n } });
  }, [mode]);
  const zoom = useCallback((value: number) => {
    setLocations(all => ({ ...all, [mode]: { ...all[mode], zoom: value } }));
  }, [mode]);

  const navigate = useCallback((target: Selection, destination: Mode) => {
    const match = materials.find(item => item.material_id === target.material_id && item.revision === target.revision);
    if (!match) return;
    const prior = previous.current.get(`${destination}:${match.material_id}`);
    setLocations(all => {
      const from = all[destination];
      const last = from.material === match.material_id ? from : prior;
      const n = Math.min(match.unit_count, Math.max(1, target.locator ?? last?.locator ?? 1));
      return {
        ...all,
        [destination]: {
          material: match.material_id, locator: n, zoom: last?.zoom ?? 1,
          jump: { locator: n, nonce: from.jump.nonce + 1, quote: target.quote || undefined },
        },
      };
    });
  }, [materials]);

  useEffect(() => {
    previous.current.set(`${mode}:${current.material}`, current);
  }, [current, mode]);

  useImperativeHandle(ref, () => ({
    openSource(target) {
      navigate(target, "reading");
      setBack(null);
      setFixed(null);
    },
  }), [navigate]);

  function turn(n: number) {
    navigate(selection(file, n), mode);
  }

  const quote = useCallback((target: Selection) => {
    setPanel("question");
    setFixed(null);
    const place = selection(target, target.locator ?? 1);
    trackPage(place.locator ?? 1);
    selectPassage(readingContext(place), target);
    openMargin();
  }, [selectPassage, openMargin, trackPage]);

  function inspect(target: Selection) {
    if (!back) setBack(here);
    setFixed(anchor);
    navigate(target, mode);
    if (compact) closeMargin();
  }
  function go(target: Selection) {
    setBack(null);
    setFixed(null);
    navigate(target, mode);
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
      </div>
      <section key={panel === "question" ? sourceKey(anchor) : panel}
        aria-label={t(`study.tab.${panel}`)} className="study-scroll flex-1 px-5 pt-2">
        {panel === "notes" ? <NoteList notes={view.notes ?? []} {...refs} /> : panel === "usage" ?
          <ReceiptList receipts={view.receipts} /> : (
            <>
              {fixed && context && <div className="study-meta flex flex-wrap items-center justify-between gap-x-2">
                {t("study.pinned", { name: context.title, location: sourceTitle(t, context, anchor.locator ?? 1) })}
                <button type="button" className="study-action text-primary"
                  onClick={() => { setFixed(null); setBack(null); }}>{t("study.follow")}</button>
              </div>}
              <AskPane questions={questions} anchor={anchor} {...refs} onReturn={go} />
            </>
          )}
      </section>
    </>
  );

  const hasPaper = materials.some(row => row.role === "paper");
  return (
    <div className="study-grid" data-folded={!marginOpen || compact}>
      <section className="flex min-h-0 min-w-0 flex-col" aria-label={t("study.original")}>
        {mode === "exam" && !hasPaper && <p className="study-meta flex flex-wrap items-center gap-2 px-4">
          {t("study.noPaper")}<button type="button" className="study-action text-primary" onClick={onManage}>
            <FilePlus2 size={16} aria-hidden />{t("study.choosePaper")}</button>
        </p>}
        {mode === "reading" && lesson && <p className="study-meta px-4 py-2">{lesson.title}
          {!lesson.source && <span> · {t("study.goalOnly")}</span>}</p>}
        <div className="min-h-0 min-w-0 flex-1">
          <SourceReader key={`${mode}:${file.material_id}:${file.revision}`} file={file} workspaceId={scope.workspaceId}
            titleBar={
        <div className="flex min-h-11 min-w-44 flex-1 items-center gap-x-2">
          <span className="study-meta hidden xl:inline">{t(`study.role.${file.role}`)}</span>
          <select className="h-11 min-w-0 max-w-full flex-1 truncate bg-card font-semibold"
            aria-label={t("study.switchSource")} value={file.material_id}
            onChange={e => {
              const next = materials.find(item => item.material_id === e.target.value);
              if (next) go(selection(next));
            }}>
            {materials.map(row => <option key={row.material_id} value={row.material_id}>{row.title}</option>)}
          </select>
          {file.format !== "pdf" && <Link href={readerUrl(here, scope.workspaceId)} className="study-action" prefetch={false}>
            <BookOpen size={16} aria-hidden />{t("study.fullReader")}
          </Link>}
          {back && <button type="button" className="study-action text-primary" onClick={() => go(back)}>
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
