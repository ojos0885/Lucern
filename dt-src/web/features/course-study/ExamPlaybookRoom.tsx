'use client'

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import {
  AlertTriangle,
  ArrowRight,
  BookOpen,
  ChevronDown,
  ChevronUp,
  Compass,
  FileSearch,
  ListChecks,
  Quote,
  RefreshCw,
  Sparkles,
  X,
  Zap,
} from 'lucide-react'
import type { JumpRequest } from '@/components/reading/PdfDocumentView'
import { randomUuid } from '@/lib/random-uuid'
import { textFromDomSelection } from '@/lib/selection-text'
import { InlineMathText } from '@/shared/ui/InlineMathText'
import type { Material, Scope, Selection, StudyView } from './api'
import AskPane from './AskPane'
import { questionLabel, type Target } from './attempts'
import ChapterWeightBoard from './ChapterWeightBoard'
import { selection, studyError } from './core'
import {
  listPapers,
  type Index,
  type PlaybookAnchor,
  type PlaybookChapter,
} from './papers'
import { validBox } from './partRules'
import SourceReader from './SourceReader'
import StepZeroDrill from './StepZeroDrill'
import type { ProgressFeed } from './useProgress'
import type { useQuestions } from './useQuestions'
import './playbook.css'

type PaneId = 'paper' | 'handbook' | 'tutor'

type Props = {
  scope: Scope
  view: StudyView
  progress: ProgressFeed
  questions: ReturnType<typeof useQuestions>
  onStart: (target: Target) => void
  onOpenExam: () => void
}

type PaperPlace = {
  materialId: string
  locator: number
  zoom: number
  jump: JumpRequest
}

export default function ExamPlaybookRoom({
  scope,
  view,
  progress,
  questions,
  onStart,
  onOpenExam,
}: Props) {
  const { t, i18n } = useTranslation()
  const lang = i18n.language.startsWith('zh') ? 'zh' : 'en'
  const [index, setIndex] = useState<Index>()
  const [busy, setBusy] = useState(true)
  const [error, setError] = useState('')
  const [showBoard, setShowBoard] = useState(true)
  const [drillOpen, setDrillOpen] = useState(false)
  const [activePane, setActivePane] = useState<PaneId>('handbook')
  const [selectedChapterId, setSelectedChapterId] = useState('')
  const [activeAnchor, setActiveAnchor] = useState<PlaybookAnchor | null>(null)
  const [selectionSnippet, setSelectionSnippet] = useState('')
  const handbookRef = useRef<HTMLDivElement>(null)
  const requestRef = useRef<AbortController | null>(null)

  const readyMaterials = useMemo(() => {
    const ready = view.materials.filter(m => m.status === 'ready')
    return [...ready].sort((a, b) => {
      const rank = (role: Material['role']) =>
        role === 'paper' ? 0 : role === 'assignment' ? 1 : 2
      return rank(a.role) - rank(b.role)
    })
  }, [view.materials])

  const [place, setPlace] = useState<PaperPlace>(() => {
    const first = readyMaterials[0]
    return {
      materialId: first?.material_id ?? '',
      locator: 1,
      zoom: 1,
      jump: { locator: 1, nonce: 1 },
    }
  })

  const load = useCallback(async () => {
    requestRef.current?.abort()
    const controller = new AbortController()
    requestRef.current = controller
    setBusy(true)
    setError('')
    try {
      const data = await listPapers(scope, controller.signal, lang)
      if (!controller.signal.aborted) {
        setIndex(data)
        const firstCh = data.playbook?.chapters?.[0]
        const firstAnchor =
          firstCh?.recognition_rules?.[0]?.anchors?.[0] ??
          firstCh?.sop_templates?.[0]?.worked_example.anchor ??
          null
        if (firstAnchor) {
          setActiveAnchor(prev => prev ?? firstAnchor)
          setPlace(prev =>
            prev.jump.nonce > 1
              ? prev
              : {
                  materialId: firstAnchor.material_id,
                  locator: firstAnchor.page,
                  zoom: prev.zoom,
                  jump: { locator: firstAnchor.page, nonce: prev.jump.nonce + 1 },
                }
          )
        }
      }
    } catch (reason) {
      if (!controller.signal.aborted) {
        setError(studyError(reason, 'study.papersFailed'))
      }
    } finally {
      if (!controller.signal.aborted) {
        setBusy(false)
      }
    }
  }, [scope, lang])

  useEffect(() => {
    void load()
    return () => requestRef.current?.abort()
  }, [load])

  const playbook = index?.playbook ?? null
  const chapters = useMemo(() => playbook?.chapters ?? [], [playbook])
  const weights = useMemo(() => index?.chapter_weights ?? [], [index])

  const activeChapter: PlaybookChapter | undefined = useMemo(() => {
    if (!chapters.length) return undefined
    return chapters.find(ch => ch.chapter_id === selectedChapterId) ?? chapters[0]
  }, [chapters, selectedChapterId])

  // Sync initial active anchor when playbook first loads
  useEffect(() => {
    if (!activeAnchor && activeChapter) {
      const firstAnchor =
        activeChapter.recognition_rules?.[0]?.anchors?.[0] ??
        activeChapter.sop_templates?.[0]?.worked_example.anchor ??
        null
      if (firstAnchor) {
        setActiveAnchor(firstAnchor)
        setPlace(prev => ({
          materialId: firstAnchor.material_id,
          locator: firstAnchor.page,
          zoom: prev.zoom,
          jump: { locator: firstAnchor.page, nonce: prev.jump.nonce + 1 },
        }))
      }
    }
  }, [activeAnchor, activeChapter])

  const activeFile = useMemo(
    () =>
      readyMaterials.find(m => m.material_id === place.materialId) ??
      readyMaterials[0],
    [readyMaterials, place.materialId]
  )

  const jumpToAnchor = useCallback(
    (anchor: PlaybookAnchor, switchPane = true) => {
      setActiveAnchor(anchor)
      setDrillOpen(false)
      const matched = readyMaterials.find(m => m.material_id === anchor.material_id)
      const targetLocator = matched
        ? Math.min(matched.unit_count, Math.max(1, anchor.page))
        : Math.max(1, anchor.page)
      setPlace(prev => ({
        materialId: anchor.material_id,
        locator: targetLocator,
        zoom: prev.zoom,
        jump: {
          locator: targetLocator,
          nonce: prev.jump.nonce + 1,
        },
      }))
      if (switchPane) setActivePane('paper')
    },
    [readyMaterials]
  )

  const jumpToSelection = useCallback(
    (target: Selection) => {
      const matched = readyMaterials.find(
        m => m.material_id === target.material_id && m.revision === target.revision
      )
      if (!matched) return
      const locator = Math.min(matched.unit_count, Math.max(1, target.locator ?? 1))
      setPlace(prev => ({
        materialId: matched.material_id,
        locator,
        zoom: prev.zoom,
        jump: {
          locator,
          nonce: prev.jump.nonce + 1,
          quote: target.quote || undefined,
        },
      }))
      setActivePane('paper')
    },
    [readyMaterials]
  )

  const currentSelection: Selection | null = activeFile
    ? selection(activeFile, place.locator)
    : null

  const activeAnchorLabel = activeAnchor
    ? `${activeAnchor.paper_title} · ${questionLabel(activeAnchor.number, t)} · ${t('study.page', { n: activeAnchor.page })}`
    : activeFile
      ? `${activeFile.title} · ${t('study.page', { n: place.locator })}`
      : ''

  const tutorContext = useMemo(() => {
    const fallbackSel: Selection = currentSelection ?? {
      material_id: activeFile?.material_id ?? 'paper',
      revision: activeFile?.revision ?? 1,
      locator: place.locator,
    }
    return {
      key: `playbook:${activeChapter?.chapter_id ?? 'all'}`,
      initial: fallbackSel,
      responseStyle: 'four_step' as const,
      knowledgePoint: activeChapter?.title ?? playbook?.course_title ?? view.name,
    }
  }, [currentSelection, activeFile, place.locator, activeChapter, playbook, view.name])

  const tutorQuestions = questions.forContext(tutorContext)

  const sendQuoteToTutor = useCallback(
    (text: string, knowledgePoint?: string, anchorLabel?: string, anchor?: PlaybookAnchor | null) => {
      const clean = text.trim()
      if (!clean) return
      const targetAnchor = anchor ?? activeAnchor
      const matchedFile = targetAnchor
        ? readyMaterials.find(
            m => m.material_id === targetAnchor.material_id && m.revision === targetAnchor.revision
          )
        : undefined
      const sourceOverride = matchedFile && targetAnchor
        ? selection(matchedFile, Math.min(matchedFile.unit_count, Math.max(1, targetAnchor.page)))
        : undefined
      tutorQuestions.quotePlaybook(
        {
          text: clean.slice(0, 1600),
          knowledgePoint: knowledgePoint || activeChapter?.title || view.name,
          anchorLabel: anchorLabel || activeAnchorLabel,
        },
        sourceOverride
      )
      setSelectionSnippet('')
      setActivePane('tutor')
    },
    [tutorQuestions, activeAnchor, readyMaterials, activeChapter, view.name, activeAnchorLabel]
  )

  const captureHandbookSelection = useCallback(() => {
    const sel = window.getSelection()
    const container = handbookRef.current
    if (!sel || sel.isCollapsed || !container || !sel.anchorNode || !sel.focusNode) {
      setSelectionSnippet('')
      return
    }
    if (!container.contains(sel.anchorNode) || !container.contains(sel.focusNode)) {
      setSelectionSnippet('')
      return
    }
    const text = textFromDomSelection(sel).trim()
    setSelectionSnippet(text.length >= 2 ? text.slice(0, 1600) : '')
  }, [])

  useEffect(() => {
    function handleSelectionChange() {
      const sel = window.getSelection()
      const container = handbookRef.current
      if (!sel || sel.isCollapsed || !container || !sel.anchorNode || !sel.focusNode) {
        setSelectionSnippet('')
        return
      }
      if (!container.contains(sel.anchorNode) || !container.contains(sel.focusNode)) {
        setSelectionSnippet('')
      }
    }
    document.addEventListener('selectionchange', handleSelectionChange)
    return () => document.removeEventListener('selectionchange', handleSelectionChange)
  }, [])

  const launchPracticeFromAnchor = useCallback(
    (anchor: PlaybookAnchor) => {
      onStart({
        start: {
          request_id: randomUuid(),
          mode: 'guided',
          variant: 'original',
          language: lang,
          source: {
            material_id: anchor.material_id,
            revision: anchor.revision,
            version: anchor.version ?? 1,
            item_id: anchor.item_id,
          },
        },
      })
    },
    [onStart, lang]
  )

  const renderPaperOverlay = useCallback(
    (page: number) => {
      if (
        !activeAnchor ||
        !activeFile ||
        activeAnchor.material_id !== activeFile.material_id ||
        activeAnchor.page !== page ||
        !activeAnchor.region_box ||
        !validBox(activeAnchor.region_box)
      ) {
        return null
      }
      const [x0, y0, x1, y1] = activeAnchor.region_box
      return (
        <div
          aria-label={t('v130Playbook.highlightLabel')}
          data-playbook-highlight="true"
          data-highlight-item={activeAnchor.item_id}
          data-highlight-page={page}
          className="playbook-highlight-frame"
          style={{
            left: `${x0 * 100}%`,
            top: `${y0 * 100}%`,
            width: `${(x1 - x0) * 100}%`,
            height: `${(y1 - y0) * 100}%`,
          }}
        />
      )
    },
    [activeAnchor, activeFile, t]
  )

  if (error) {
    return (
      <div role="alert" className="flex flex-wrap items-center gap-2 p-6">
        {t(error)}
        <button type="button" className="study-action" onClick={() => void load()}>
          <RefreshCw size={16} aria-hidden />
          {t('Retry')}
        </button>
      </div>
    )
  }

  if (busy && !index) {
    return (
      <p role="status" className="study-meta p-6">
        {t('study.loadingPapers')}
      </p>
    )
  }

  if (!playbook || !chapters.length) {
    return (
      <div className="study-scroll flex flex-1 items-center">
        <section className="mx-auto w-full max-w-2xl px-8 py-10">
          <Compass size={28} strokeWidth={1.6} className="mb-5 text-primary" aria-hidden />
          <h2 className="study-heading">{t('v130Playbook.emptyTitle')}</h2>
          <p className="study-prose dt-learning-prose mt-3">{t('v130Playbook.emptyHint')}</p>
          <button type="button" className="study-primary mt-6" onClick={onOpenExam}>
            <FileSearch size={16} aria-hidden />
            {t('v130Playbook.goToPapers')}
          </button>
        </section>
      </div>
    )
  }

  return (
    <div className="playbook-shell flex min-h-0 flex-1 flex-col" data-exam-playbook="">
      {/* Compact Playbook control bar */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border bg-card px-4 py-1.5">
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            className="study-action"
            aria-expanded={showBoard}
            onClick={() => setShowBoard(prev => !prev)}
          >
            {showBoard ? <ChevronUp size={15} aria-hidden /> : <ChevronDown size={15} aria-hidden />}
            {t('v130Playbook.diagnosticTitle')}
          </button>
          <div
            className="playbook-pane-switcher items-center gap-1"
            role="tablist"
            aria-label={t('v130Playbook.paneSwitchAria')}
          >
            {(['paper', 'handbook', 'tutor'] as const).map(pane => (
              <button
                key={pane}
                type="button"
                role="tab"
                aria-selected={activePane === pane}
                className="study-tab text-xs"
                onClick={() => {
                  setDrillOpen(false)
                  setActivePane(pane)
                }}
              >
                {t(`v130Playbook.pane.${pane}`)}
              </button>
            ))}
          </div>
        </div>

        <button
          type="button"
          className={drillOpen ? 'study-action text-primary' : 'study-primary'}
          onClick={() => setDrillOpen(prev => !prev)}
        >
          <Zap size={16} aria-hidden />
          {t(drillOpen ? 'v130Playbook.drillBack' : 'v130Playbook.drillLaunch')}
        </button>
      </div>

      {/* Pillar 1: Score Weight Diagnostic + Natural Language Plan Adjustment */}
      {showBoard && !drillOpen && (
        <ChapterWeightBoard
          scope={scope}
          weights={weights}
          diagnostic={index?.diagnostic}
          activeChapterId={activeChapter?.chapter_id ?? ''}
          adjustmentVersion={progress.data?.plan_adjustment_version ?? 0}
          activeAdjustment={progress.data?.plan_adjustment}
          onSelectChapter={chapterId => {
            setSelectedChapterId(chapterId)
            setActivePane('handbook')
          }}
          onJumpAnchor={anchor => jumpToAnchor(anchor, false)}
          onPlanUpdated={() => {
            void load()
            progress.refresh()
          }}
        />
      )}

      {/* Pillar 3: Step-0 3-Second Blind Recognition Trainer OR Pillar 2: Three-Pane Playbook */}
      {drillOpen ? (
        <StepZeroDrill
          scope={scope}
          deck={playbook.triage_deck ?? []}
          initialStats={progress.data?.recognition_stats}
          onBack={() => setDrillOpen(false)}
          onJumpPaper={anchor => jumpToAnchor(anchor, true)}
          onLaunchPractice={onStart}
          onStatsUpdated={progress.refresh}
        />
      ) : (
        <div className="playbook-grid" data-active-pane={activePane}>
          {/* LEFT PANE: Original Exam Paper with Dropdown Switcher & Highlight Jump */}
          <section
            className="playbook-pane playbook-pane-paper"
            aria-label={t('v130Playbook.pane.paper')}
          >
            {activeAnchor && (
              <div
                data-active-anchor=""
                className="flex items-center justify-between gap-2 border-b border-border bg-info-surface px-3 py-1.5 text-xs text-info-foreground"
              >
                <span className="truncate font-medium">
                  {t('v130Playbook.activeAnchor', {
                    part: questionLabel(activeAnchor.number, t),
                    page: activeAnchor.page,
                  })}
                </span>
                <span className="shrink-0 tabular-nums">{activeAnchor.paper_title}</span>
              </div>
            )}
            <div className="min-h-0 min-w-0 flex-1">
              {activeFile ? (
                <SourceReader
                  key={`${activeFile.material_id}:${activeFile.revision}`}
                  file={activeFile}
                  workspaceId={scope.workspaceId}
                  jump={place.jump}
                  zoom={place.zoom}
                  hideFullLink
                  pageOverlay={renderPaperOverlay}
                  onPage={locator =>
                    setPlace(prev => (prev.locator === locator ? prev : { ...prev, locator }))
                  }
                  onNavigate={locator =>
                    setPlace(prev => ({
                      ...prev,
                      locator,
                      jump: { locator, nonce: prev.jump.nonce + 1 },
                    }))
                  }
                  onZoom={zoom => setPlace(prev => ({ ...prev, zoom }))}
                  onSelect={sel => {
                    if (sel.quote) {
                      tutorQuestions.select(sel)
                      setActivePane('tutor')
                    }
                  }}
                  titleBar={
                    <div className="flex min-h-11 min-w-36 flex-1 items-center gap-2">
                      <span className="study-meta shrink-0 text-xs">
                        {t('v130Playbook.paperCompareLabel')}
                      </span>
                      <select
                        className="h-11 min-w-0 max-w-full flex-1 truncate bg-card text-sm font-semibold"
                        aria-label={t('v130Playbook.paperSelectAria')}
                        value={activeFile.material_id}
                        onChange={e => {
                          const next = readyMaterials.find(m => m.material_id === e.target.value)
                          if (next) {
                            setPlace(prev => ({
                              materialId: next.material_id,
                              locator: 1,
                              zoom: prev.zoom,
                              jump: { locator: 1, nonce: prev.jump.nonce + 1 },
                            }))
                          }
                        }}
                      >
                        {readyMaterials.map(m => (
                          <option key={m.material_id} value={m.material_id}>
                            {m.title}
                            {m.year ? ` (${m.year})` : ''}
                          </option>
                        ))}
                      </select>
                    </div>
                  }
                />
              ) : (
                <p className="study-meta p-5">{t('study.needsAccess')}</p>
              )}
            </div>
          </section>

          {/* CENTER PANE: Exam Playbook Content ('See X -> Do Y' Table + 4-Step SOPs) */}
          <section
            className="playbook-pane playbook-pane-handbook"
            aria-label={t('v130Playbook.pane.handbook')}
          >
            {/* Chapter tabs */}
            <div
              className="flex items-center gap-1.5 overflow-x-auto border-b border-border bg-card px-4 py-2"
              role="tablist"
              aria-label={t('v130Playbook.chapterListAria')}
            >
              {chapters.map(ch => {
                const isSelected = ch.chapter_id === activeChapter?.chapter_id
                const pct = Math.round((ch.mark_share ?? 0) * 100)
                return (
                  <button
                    key={ch.chapter_id}
                    type="button"
                    role="tab"
                    aria-selected={isSelected}
                    className={
                      isSelected
                        ? 'shrink-0 rounded-full border border-primary bg-primary/10 px-3 py-1.5 text-xs font-semibold text-primary'
                        : 'shrink-0 rounded-full border border-border bg-background px-3 py-1.5 text-xs font-medium text-muted-foreground hover:bg-muted hover:text-foreground'
                    }
                    onClick={() => setSelectedChapterId(ch.chapter_id)}
                  >
                    {ch.title} ({pct}%)
                  </button>
                )
              })}
            </div>

            {/* Scrollable Playbook body with text-selection capture */}
            <div
              ref={handbookRef}
              onMouseUp={captureHandbookSelection}
              onTouchEnd={captureHandbookSelection}
              onKeyUp={captureHandbookSelection}
              className="study-scroll flex-1 px-4 py-4"
              data-playbook-handbook=""
            >
              {activeChapter && (
                <div className="mx-auto max-w-4xl space-y-6 pb-16">
                  {/* Chapter header */}
                  <header className="flex flex-wrap items-baseline justify-between gap-2 border-b border-border pb-3">
                    <div>
                      <h2 className="study-heading">{activeChapter.title}</h2>
                      <p className="study-meta mt-1">
                        {t('v130Playbook.chapterShare', {
                          marks: activeChapter.total_marks ?? 0,
                          pct: Math.round((activeChapter.mark_share ?? 0) * 100),
                        })}{' '}
                        · {t('v130Playbook.recognitionCaption')}
                      </p>
                    </div>
                  </header>

                  {/* WEAPON 1: 'See X -> Do Y' Pattern Recognition & Method Selection Table */}
                  <section aria-labelledby="playbook-rec-heading">
                    <div className="mb-3 flex items-center gap-2">
                      <BookOpen size={18} className="text-primary" aria-hidden />
                      <h3 id="playbook-rec-heading" className="study-subhead">
                        {t('v130Playbook.recognitionHeading')}
                      </h3>
                    </div>

                    <div
                      className="playbook-table-region"
                      role="region"
                      tabIndex={0}
                      aria-labelledby="playbook-rec-heading"
                    >
                      <table className="playbook-table">
                        <thead>
                          <tr>
                            <th scope="col" className="w-[34%]">{t('v130Playbook.col.see')}</th>
                            <th scope="col" className="w-[38%]">{t('v130Playbook.col.do')}</th>
                            <th scope="col" className="w-[28%]">{t('v130Playbook.col.pitfall')}</th>
                          </tr>
                        </thead>
                        <tbody>
                          {(activeChapter.recognition_rules ?? []).map(rule => {
                            const anchors = rule.anchors ?? []
                            const marksTotal = rule.marks_total ?? 0
                            return (
                              <tr key={rule.rule_id} data-recognition-rule={rule.rule_id}>
                                <th scope="row">
                                  <div className="playbook-math-safe font-semibold text-foreground">
                                    <InlineMathText text={rule.pattern_name} />
                                  </div>
                                  <div className="playbook-math-safe mt-1 text-xs font-normal leading-relaxed text-muted-foreground">
                                    <InlineMathText text={rule.see_cue} />
                                  </div>
                                  <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                                    <span className="whitespace-nowrap rounded-md bg-secondary px-1.5 py-0.5 text-xs font-normal text-secondary-foreground tabular-nums">
                                      ×{rule.frequency ?? 1}
                                      {marksTotal > 0
                                        ? ` · ${t('v130Playbook.marksUnit', { marks: marksTotal })}`
                                        : ''}
                                    </span>
                                    <button
                                      type="button"
                                      className="inline-flex items-center gap-1 rounded-md border border-border bg-background px-2 py-0.5 text-xs font-medium text-primary hover:bg-muted"
                                      onClick={() => {
                                        const first = anchors[0]
                                        sendQuoteToTutor(
                                          `${rule.pattern_name} | ${rule.see_cue} -> ${rule.do_action}`,
                                          activeChapter.title,
                                          first
                                            ? `${first.paper_title} · ${questionLabel(first.number, t)} · ${t('study.page', { n: first.page })}`
                                            : activeAnchorLabel,
                                          first
                                        )
                                      }}
                                    >
                                      <Quote size={12} aria-hidden />
                                      {t('v130Playbook.quoteRule')}
                                    </button>
                                  </div>
                                </th>
                                <td data-col-label={t('v130Playbook.col.do')}>
                                  <div className="playbook-math-safe font-medium text-foreground">
                                    <InlineMathText text={rule.do_action} />
                                  </div>
                                  {anchors.length > 0 && (
                                    <div className="mt-2 flex flex-wrap gap-1.5">
                                      {anchors.map(anchor => (
                                        <button
                                          key={`${anchor.material_id}:${anchor.item_id}`}
                                          type="button"
                                          data-jump-anchor={anchor.item_id}
                                          className="inline-flex items-center gap-1 rounded-md border border-primary/40 bg-primary/10 px-2 py-0.5 text-xs font-medium text-primary transition-colors hover:bg-primary/20"
                                          onClick={() => jumpToAnchor(anchor, true)}
                                        >
                                          <FileSearch size={12} aria-hidden />
                                          <span>
                                            {anchor.year ? `${anchor.year} · ` : ''}
                                            {questionLabel(anchor.number, t)} ·{' '}
                                            {t('v130Playbook.jumpOriginal', { page: anchor.page })}
                                          </span>
                                        </button>
                                      ))}
                                    </div>
                                  )}
                                </td>
                                <td data-col-label={t('v130Playbook.col.pitfall')}>
                                  <div className="playbook-math-safe flex items-start gap-1.5 text-warning-foreground">
                                    <AlertTriangle size={14} className="mt-1 shrink-0" aria-hidden />
                                    <span>
                                      <InlineMathText text={rule.pitfall} />
                                    </span>
                                  </div>
                                </td>
                              </tr>
                            )
                          })}
                        </tbody>
                      </table>
                    </div>
                  </section>

                  {/* WEAPON 2: Universal 4-Step SOP Templates + Real Worked Examples */}
                  <section aria-labelledby="playbook-sop-heading" className="space-y-4">
                    <div className="flex items-center gap-2">
                      <ListChecks size={18} className="text-primary" aria-hidden />
                      <h3 id="playbook-sop-heading" className="study-subhead">
                        {t('v130Playbook.sopHeading')}
                      </h3>
                    </div>

                    {(activeChapter.sop_templates ?? []).map(sop => {
                      const ex = sop.worked_example
                      return (
                        <article
                          key={sop.template_id}
                          data-sop-template={sop.template_id}
                          className="rounded-xl border border-border bg-card p-5"
                        >
                          <div className="flex flex-wrap items-start justify-between gap-2">
                            <div>
                              <h4 className="text-base font-semibold text-foreground">
                                <InlineMathText text={sop.pattern_name} />
                              </h4>
                              <p className="mt-1.5 rounded-lg bg-info-surface px-3 py-2 text-sm text-info-foreground">
                                <strong className="font-semibold">
                                  {t('v130Playbook.corePrinciple')}:{' '}
                                </strong>
                                <InlineMathText text={sop.core_principle} />
                              </p>
                            </div>
                            <button
                              type="button"
                              className="study-action text-primary"
                              onClick={() =>
                                sendQuoteToTutor(
                                  `${sop.pattern_name}: ${sop.core_principle}`,
                                  activeChapter.title,
                                  `${ex.anchor.paper_title} · ${questionLabel(ex.anchor.number, t)} · ${t('study.page', { n: ex.anchor.page })}`,
                                  ex.anchor
                                )
                              }
                            >
                              <Quote size={15} aria-hidden />
                              {t('v130Playbook.quoteRule')}
                            </button>
                          </div>

                          {/* 4 Steps Grid */}
                          <ol className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-2">
                            {sop.steps.map(step => (
                              <li
                                key={step.step_number}
                                className="rounded-lg border border-border bg-background p-3.5"
                              >
                                <div className="flex items-center gap-2">
                                  <span className="rounded-md bg-primary px-2 py-0.5 text-xs font-semibold text-primary-foreground tabular-nums">
                                    {t('v130Playbook.stepBadge', { n: step.step_number })}
                                  </span>
                                  <span className="text-sm font-semibold text-foreground">
                                    <InlineMathText text={step.title} />
                                  </span>
                                </div>
                                <p className="mt-2 text-sm leading-relaxed text-foreground">
                                  <InlineMathText text={step.action} />
                                </p>
                                {step.formula_hint && (
                                  <div className="playbook-math-safe mt-2 rounded-md bg-card px-2.5 py-1.5 text-sm text-foreground">
                                    <InlineMathText text={step.formula_hint} />
                                  </div>
                                )}
                                {step.checkpoint && (
                                  <p className="study-meta mt-1.5 text-xs">
                                    {t('v130Playbook.checkpoint')}:{' '}
                                    <InlineMathText text={step.checkpoint} />
                                  </p>
                                )}
                              </li>
                            ))}
                          </ol>

                          {/* Real Exam Worked Example with Bidirectional Jump & Practice Launch */}
                          <div className="mt-4 rounded-xl border border-primary/30 bg-background p-4">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <span className="text-xs font-semibold text-primary">
                                {t('v130Playbook.workedExample')} · {ex.anchor.paper_title} ·{' '}
                                {questionLabel(ex.anchor.number, t)}
                              </span>
                              <div className="flex flex-wrap items-center gap-1.5">
                                <button
                                  type="button"
                                  data-example-jump={ex.anchor.item_id}
                                  className="study-action text-primary"
                                  onClick={() => jumpToAnchor(ex.anchor, true)}
                                >
                                  <FileSearch size={15} aria-hidden />
                                  {t('v130Playbook.jumpOriginal', { page: ex.anchor.page })}
                                </button>
                                <button
                                  type="button"
                                  className="study-primary"
                                  onClick={() => launchPracticeFromAnchor(ex.anchor)}
                                >
                                  {t('v130Playbook.startPractice')}
                                  <ArrowRight size={15} aria-hidden />
                                </button>
                              </div>
                            </div>
                            <div className="playbook-math-safe mt-2.5 text-sm leading-relaxed text-foreground">
                              <InlineMathText text={ex.question_stem} />
                            </div>
                            <ol className="mt-3 space-y-1.5 border-l-2 border-primary/40 pl-3 text-sm text-foreground">
                              {ex.step_walkthrough.map((line, idx) => (
                                <li key={idx} className="playbook-math-safe leading-relaxed">
                                  <span className="mr-1.5 font-semibold text-primary tabular-nums">
                                    {idx + 1}.
                                  </span>
                                  <InlineMathText text={line} />
                                </li>
                              ))}
                            </ol>
                            <p className="mt-3 rounded-md bg-success-surface px-3 py-2 text-xs font-medium text-success-foreground">
                              <strong>{t('v130Playbook.keyTakeaway')}: </strong>
                              <InlineMathText text={ex.key_takeaway} />
                            </p>
                          </div>
                        </article>
                      )
                    })}
                  </section>
                </div>
              )}
            </div>

            {/* Floating selection quote bar for center-pane text selection */}
            {selectionSnippet && (
              <div
                data-playbook-selection-bar=""
                className="absolute inset-x-4 bottom-4 z-20 mx-auto flex w-fit max-w-full items-center gap-2 rounded-lg border border-primary bg-card p-1.5 shadow-sm"
              >
                <button
                  type="button"
                  className="study-primary"
                  onMouseDown={e => e.preventDefault()}
                  onClick={() =>
                    sendQuoteToTutor(selectionSnippet, activeChapter?.title, activeAnchorLabel)
                  }
                >
                  <Quote size={15} aria-hidden />
                  {t('v130Playbook.quoteSelection')}
                </button>
                <button
                  type="button"
                  className="study-tool"
                  aria-label={t('Close')}
                  onClick={() => setSelectionSnippet('')}
                >
                  <X size={15} aria-hidden />
                </button>
              </div>
            )}
          </section>

          {/* RIGHT PANE: Rapid 4-Step Tutor (upgraded AskPane) */}
          <aside
            className="playbook-pane playbook-pane-tutor"
            aria-label={t('v130Playbook.pane.tutor')}
          >
            <h2 className="flex min-h-12 shrink-0 items-center gap-2 border-b border-border px-4 text-sm font-semibold text-foreground">
              <Sparkles size={16} className="text-primary" aria-hidden />
              {t('v130Playbook.tutorTitle')}
            </h2>
            <div className="study-scroll flex-1 px-4 pt-2">
              {currentSelection && (
                <AskPane
                  anchor={currentSelection}
                  materials={view.materials}
                  questions={tutorQuestions}
                  onJump={jumpToSelection}
                  tutorMode="four_step"
                  knowledgePoint={activeChapter?.title ?? playbook.course_title}
                  anchorLabel={activeAnchorLabel}
                />
              )}
            </div>
          </aside>
        </div>
      )}
    </div>
  )
}
