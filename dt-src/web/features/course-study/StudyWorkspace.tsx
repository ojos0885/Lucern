"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslation } from "react-i18next";
import { ArrowLeft, BookMarked, Files, ListTree, PanelRight, RefreshCw, SlidersHorizontal } from "lucide-react";
import { readSubjectFocusScope } from "@/hooks/useSubjectFocusScope";
import { recoveryPrincipal } from "@/lib/recovery-principal";
import { rememberCourse } from "./pointer";
import { invalidateClientCache } from "@/lib/client-cache";
import { scopedUrl } from "@/lib/workspace-scope";
import { SegmentedChoice } from "@/shared/ui/SegmentedChoice";
import { getStudy, type Lesson, type Mode, type Note, type Scope, type StudyView } from "./api";
import { studyError } from "./core";
import ReadingRoom, { type ReadingHandle } from "./ReadingRoom";
import StudyDialog from "./StudyDialog";
import LessonStart from "./LessonStart";
import { attemptKey, type Target } from "./attempts";
import { useProgress } from "./useProgress";
import { useQuestions } from "./useQuestions";
import "./study.css";

const PracticeRoom = dynamic(() => import("./PracticeRoom"), { ssr: false });
const ExamRoom = dynamic(() => import("./ExamRoom"), { ssr: false });
const ExamPlaybookRoom = dynamic(() => import("./ExamPlaybookRoom"), { ssr: false });

const CourseMaterials = dynamic(() => import("./CourseMaterials"), { ssr: false });
const CourseOutline = dynamic(() => import("./CourseOutline"), { ssr: false });

function Retry({ error, retry }: { error: string; retry: () => void }) {
  const { t } = useTranslation();
  return <div role="alert" className="flex flex-wrap items-center gap-2 px-5 py-2">
    {t(error)}<button type="button" className="study-action" onClick={retry}><RefreshCw size={16} aria-hidden />{t("Retry")}</button>
  </div>;
}

export default function StudyWorkspace({ courseId, workspaceId, startMode, resume }: Scope & { startMode: Mode; resume?: string }) {
  const { t } = useTranslation();
  const scope = useMemo(() => ({ courseId, workspaceId }), [courseId, workspaceId]);
  const [openedUnder] = useState(() => readSubjectFocusScope(workspaceId));
  const [view, setView] = useState<StudyView>();
  const [error, setError] = useState("");
  const [dialog, setDialog] = useState<"materials" | "outline" | null>(null);
  const [dirty, setDirty] = useState(false);
  const router = useRouter();
  const [discard, setDiscard] = useState<Mode | "course" | "settings" | null>(null);
  const [mode, setMode] = useState<Mode>(startMode);
  const returnModeRef = useRef<Mode>(startMode === "playbook" ? "playbook" : "exam");
  const [lesson, setLesson] = useState<Lesson | null>();
  const [pendingLink, setPendingLink] = useState<Lesson>();
  const [margin, setMargin] = useState<boolean | null>(null);
  const [compact, setCompact] = useState(false);
  const room = useRef<ReadingHandle>(null);
  const main = useRef<HTMLDivElement>(null);
  const request = useRef<AbortController | null>(null);
  const [refreshing, setRefreshing] = useState(false);

  const refresh = useCallback(async () => {
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setRefreshing(true);
    try {
      const next = await getStudy(scope, controller.signal);
      if (controller.signal.aborted) return;
      setView(next);
      setError("");
    } catch (reason) {
      if (!controller.signal.aborted) {
        setView(undefined);
        setDialog(null);
        setError(studyError(reason, "study.loadFailed"));
      }
    } finally {
      if (!controller.signal.aborted) setRefreshing(false);
    }
  }, [scope]);

  useEffect(() => {
    void refresh();
    return () => request.current?.abort();
  }, [refresh]);

  useEffect(() => {
    if (!main.current) return;
    let prior: boolean | undefined;
    const observer = new ResizeObserver(entries => {
      const narrow = entries[0].contentRect.width < 880;
      if (prior !== undefined && prior !== narrow) setMargin(null);
      prior = narrow;
      setCompact(narrow);
    });
    observer.observe(main.current);
    return () => observer.disconnect();
  }, []);

  function updateView(next: StudyView) {
    request.current?.abort();
    setView(next);
    setRefreshing(false);
    setError("");
    setDialog(null);
    setPendingLink(undefined);
    setLesson(next.outline.lessons?.find(row=>row.id===lesson?.id) ?? (lesson===null ? null : undefined));
  }

  const addNote = useCallback((note: Note, reviewOnly = false) => {
    setView(prev => {
      if (!prev || prev.active_attempt_id || prev.strict) return prev;
      const notes = prev.notes ?? [];
      if (note.unavailable || note.citations.some(source => !prev.materials.some(item =>
        item.material_id === source.material_id && item.revision === source.revision &&
        item.status === "ready" && item.role === source.role))) return prev;
      if (!reviewOnly) return { ...prev, notes: [note, ...notes.filter(row => row.note_id !== note.note_id)] };
      // Late responses must not reinsert a removed or inaccessible excerpt.
      return { ...prev, notes: notes.map(row => note.recall && !row.unavailable &&
        note.recall.card_id === row.recall?.card_id && (note.recall.version ?? 0) >= (row.recall.version ?? 0)
        ? { ...row, recall: note.recall } : row) };
    });
  }, []);
  const showMaterials = useCallback(() => setDialog("materials"), []);
  const showOutline = useCallback(() => setDialog("outline"), []);
  const openMargin = useCallback(() => setMargin(true), []);
  const closeMargin = useCallback(() => setMargin(false), []);
  const marginOpen = margin ?? !compact;
  const [target, setTarget] = useState<Target | undefined>(() => resume ? { id: resume } : undefined);
  const questions = useQuestions(scope, addNote);
  const active = view?.active_attempt_id;
  const recovery = active && !view?.materials.length;
  const attempt = useMemo(() => recovery && active ? { id: active } : target, [target,active,recovery]);
  const locked = view?.strict || !!attempt;
  function openPractice(next: Target) {
    questions.stopAll();
    returnModeRef.current = mode === "playbook" ? "playbook" : "exam";
    if(active) setView(prev => prev && ({...prev, active_attempt_id: null}));
    setTarget(next);
  }
  function returnToPapers() {
    questions.stopAll();
    setTarget(undefined);
    const backMode = returnModeRef.current;
    setMode(backMode);
    if (resume) {
      const url = new URL(window.location.href);
      url.searchParams.delete("resume");
      url.searchParams.set("mode", backMode);
      window.history.replaceState(window.history.state,"",url.pathname+url.search+url.hash);
    }
    if(!view?.materials.length)setView(undefined);
    void refresh();
  }
  const coursesHubUrl = scopedUrl("/learning/mastery?view=courses", workspaceId);
  const courseSettingsUrl = scopedUrl(`/courses/${encodeURIComponent(courseId)}`, workspaceId);
  function changeMode(value: Mode) {
    if (value === mode) return;
    if (dirty) return setDiscard(value);
    if (value !== "reading") room.current?.pause();
    setMode(value);
  }
  const planned = mode === "reading" && !view?.materials.length && !view?.outline.held && view?.outline.lessons?.length
    ? view.outline.lessons : null;
  const ready = view?.materials.some(file => file.status === "ready");
  const progress = useProgress(scope,view?.version,!!ready && !locked);
  const mayRemember = view?.course_id === courseId && !view.strict && (!!ready || !!active);
  useEffect(() => {
    const owner = recoveryPrincipal();
    if (owner && mayRemember) rememberCourse(owner, scope, openedUnder);
  }, [mayRemember, scope, openedUnder]);
  const [restores,setRestores] = useState(0);
  function restore() {
    setLesson(undefined);
    setRestores(value=>value+1);
    progress.reset();
  }

  return (
    <div ref={main} className="dt-study flex h-full min-h-0 flex-col" data-course-study="">
      {(!attempt || view?.strict) && <header className="flex min-h-14 flex-wrap items-center gap-x-3 border-b border-border bg-card px-3 py-1">
        <Link prefetch={false} href={coursesHubUrl} onClick={event => { if (dirty) { event.preventDefault(); setDiscard("course"); } }} className="study-action min-w-0 max-w-[40%]">
          <ArrowLeft size={16} aria-hidden className="shrink-0" />
          <h1 className="truncate font-semibold">{view?.name ?? t("Courses")}</h1>
        </Link>
        {view && !locked && <>
          <SegmentedChoice<Mode> label={t("study.purpose")} value={mode} onChange={changeMode}
            options={[
              { value: "reading", label: t("study.reading") },
              { value: "playbook", label: t("v130Playbook.modeTab") },
              { value: "exam", label: t("study.exam") },
            ]} />
          <div className="ml-auto flex flex-wrap items-center gap-1">
            <button type="button" className="study-action" disabled={dirty} onClick={showMaterials}>
              <Files size={16} aria-hidden />{t("study.materials")}
              <span className="study-meta">{view.materials.length}</span>
            </button>
            <button type="button" className="study-action" disabled={dirty} onClick={showOutline}>
              <ListTree size={16} aria-hidden />{t("study.outline")}
            </button>
            <Link
              prefetch={false}
              href={courseSettingsUrl}
              onClick={event => {
                if (dirty) {
                  event.preventDefault();
                  setDiscard("settings");
                }
              }}
              className="study-tool"
              aria-label={t("Course settings")}
            >
              <SlidersHorizontal size={16} aria-hidden />
            </Link>
            {mode === "reading" && ready && <button type="button" className="study-tool"
              aria-label={t(marginOpen ? "study.hideMargin" : "study.showMargin")}
              aria-expanded={marginOpen} onClick={marginOpen ? closeMargin : openMargin}>
              <PanelRight size={17} className={marginOpen ? "text-primary" : ""} aria-hidden />
            </button>}
          </div>
        </>}
      </header>}
      {error && <Retry error={error} retry={() => void refresh()} />}
      {refreshing && !view && <p role="status" className="study-meta p-6">{t("Loading course")}</p>}
      {view && attempt && !view.strict && <PracticeRoom key={attemptKey(attempt)} scope={scope}
        target={attempt} course={view} onStart={openPractice} onBack={returnToPapers} questions={questions} />}
      {view && (view.strict ? (
        <Retry error="study.locked" retry={() => void refresh()} />
      ) : !ready ? (attempt ? null : planned ? (
        <LessonStart lessons={planned} current={lesson} onChoose={setLesson} onMaterials={showMaterials} />
      ) :
        <div className="study-scroll flex flex-1 items-center">
          <section className="mx-auto w-full max-w-2xl px-8 py-10">
            <BookMarked size={28} strokeWidth={1.6} className="mb-6 text-primary" aria-hidden />
            <h2 className="study-heading">{t(view.materials.length ? "study.needsAccess" :
              mode === "exam" ? "study.firstExam" : "study.start")}</h2>
            <p className="study-prose dt-learning-prose mt-3">
              {t(view.materials.length ? "study.accessHint" : "study.startHint")}
            </p>
            {lesson && <p className="study-margin mt-4">{lesson.title} · {t("study.goalOnly")}</p>}
            <div className="mt-6 flex flex-wrap items-center gap-3">
              <button className="study-primary" type="button" onClick={showMaterials}>{t("study.chooseMaterials")}</button>
              <button className="study-action" type="button" onClick={showOutline}>
                {t(view.outline.lessons?.length ? "study.outline" : "study.startGoal")}</button>
            </div>
          </section>
        </div>
      ) : (
        <>
        {mode === "reading" && !attempt && progress.error && <Retry error={progress.error} retry={restore}/>}
        {mode === "reading" && !attempt && !progress.data && progress.busy &&
          <p role="status" className="study-meta p-6">{t("study.restoring")}</p>}
        {(progress.data || (!progress.busy && progress.error)) && <ReadingRoom ref={room} key={`read-${view.version}-${restores}`}
          scope={scope} view={view} lesson={lesson} progress={progress.data} onRestore={restore}
          onLesson={setLesson} onLink={item=>{setPendingLink(item);setDialog("outline");}}
          compact={compact} marginOpen={marginOpen} openMargin={openMargin} closeMargin={closeMargin}
          onNote={addNote} onRefresh={refresh} active={mode === "reading" && !attempt} />}
        {mode === "playbook" && !attempt && <ExamPlaybookRoom key={`playbook-${view.version}`}
          scope={scope} view={view} progress={progress} questions={questions}
          onStart={openPractice} onOpenExam={() => changeMode("exam")} />}
        {mode === "exam" && !attempt && <ExamRoom onStart={openPractice} key={view.version} {...{ scope, view, progress }}
          onManage={showMaterials} onBusy={setDirty} onOpenPlaybook={() => changeMode("playbook")} />}
        </>
      ))}
      {discard && dirty && <StudyDialog title={t("study.action.discard")} onClose={() => setDiscard(null)}
        footer={<>
          <button type="button" className="study-action" onClick={() => setDiscard(null)}>{t("study.keepReviewing")}</button>
          <button type="button" className="study-primary" onClick={() => {
            const nextTarget = discard;
            setDiscard(null);
            setDirty(false);
            if (nextTarget === "course") router.push(coursesHubUrl);
            else if (nextTarget === "settings") router.push(courseSettingsUrl);
            else if (nextTarget) setMode(nextTarget);
          }}>{t("study.action.discard")}</button>
        </>}>
        <p>{t("study.policy.discard")}</p>
      </StudyDialog>}
      {view && !locked && dialog === "materials" && (
        <CourseMaterials scope={scope} view={view} onClose={() => setDialog(null)} onSaved={updateView} />
      )}
      {view && !locked && dialog === "outline" && (
        <CourseOutline view={view} scope={scope} link={pendingLink}
          onClose={() => {setDialog(null);setPendingLink(undefined);}}
          onOpen={item => {
            setDialog(null);
            setMode("reading");
            setLesson(item);
            setPendingLink(undefined);
            room.current?.openSource(item.source);
          }}
          onSaved={outline => {
            invalidateClientCache("courses:");
            updateView({ ...view, outline });
          }} />
      )}
    </div>
  );
}
