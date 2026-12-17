'use client'

import { useState } from 'react'
import Markdown from '@/components/common/MarkdownRenderer'
import { IsomorphicTransferCard } from '../IsomorphicTransferCard'
import { TargetedMicroRemediationCard } from '../TargetedMicroRemediationCard'
import { WorkedExampleLadderCard } from '../WorkedExampleLadderCard'
import Link from 'next/link'
import { scopedUrl } from '@/lib/workspace-scope'
import { AlertTriangle, ArrowRight, BookOpen, ChevronDown, GitBranch, Layers, PauseCircle, Play, Sparkles } from 'lucide-react'
import { type AppealReason } from '@/lib/practice-api'
import {
  buildVideoTimestampJumpHref,
  formatVideoClock,
  parseVideoTimestampSectionId,
} from '@/lib/video-segment-hints'
import {
  inferClientAssessmentModality,
  type AssessmentModality,
} from '@/lib/practice-source-clean'
import { type PracticeTurnState } from './usePracticeTurn'
import { FeynmanTriggerButton } from '@/features/feynman/FeynmanTriggerButton'
import dynamic from 'next/dynamic'

const SymPyIsomorphicVariantPanel = dynamic(
  () => import('../SymPyIsomorphicVariantPanel').then(module => module.SymPyIsomorphicVariantPanel),
  { ssr: false },
)

const LazyMistakeTriageQuickBar = dynamic(
  () =>
    import('@/features/mistake-triage/components/MistakeTriageQuickBar').then(
      module => module.MistakeTriageQuickBar,
    ),
  { ssr: false },
)

const LazyTasteFeedbackPills = dynamic(
  () =>
    import('@/features/mistake-triage/components/TasteFeedbackPills').then(
      module => module.TasteFeedbackPills,
    ),
  { ssr: false },
)

const LazyWebAiRelayModal = dynamic(
  () =>
    import('@/features/mistake-triage/components/WebAiRelayModal').then(
      module => module.WebAiRelayModal,
    ),
  { ssr: false },
)

const LazyExamVariantPreviewCard = dynamic(
  () =>
    import('../../ExamVariantPreviewCard').then(
      module => module.ExamVariantPreviewCard,
    ),
  { ssr: false },
)

function inferExamVariantDiscipline(
  subjectId?: string | null,
  topic?: string | null,
): 'math' | 'physics' | 'chemistry' | 'biology' {
  const hay = `${subjectId ?? ''} ${topic ?? ''}`.toLowerCase()
  if (/(phys|物理|力学|电磁|光学|电路|热力学|波)/.test(hay)) return 'physics'
  if (/(chem|化学|反应|平衡|氧化|摩尔|有机)/.test(hay)) return 'chemistry'
  if (/(bio|生物|基因|细胞|遗传|生态|酶)/.test(hay)) return 'biology'
  return 'math'
}

export function ReviewFeedback({
  activeRemediation,
  answer,
  answerInputRef,
  appealBusy,
  appealNote,
  appealOpen,
  appealReason,
  appealSaved,
  assessmentModality,
  busy,
  checkMisconception,
  checkModality,
  checkPrereqRootCause,
  confidence,
  correct,
  entry,
  error,
  handleSuspendLeech,
  i18n,
  id,
  ladderCleared,
  language,
  leechSuspending,
  multi,
  pyodideSandboxReport,
  question,
  reference,
  setActiveRemediation,
  setAppealNote,
  setAppealOpen,
  setAppealReason,
  setCorrect,
  setLadderCleared,
  setRevealed,
  setTransferVerdict,
  sourceMaterialHref,
  submitAppeal,
  t,
  workspaceId,
}: Pick<PracticeTurnState, 'activeRemediation' | 'answer' | 'answerInputRef' | 'appealBusy' | 'appealNote' | 'appealOpen' | 'appealReason' | 'appealSaved' | 'busy' | 'checkMisconception' | 'checkModality' | 'checkPrereqRootCause' | 'confidence' | 'correct' | 'error' | 'handleSuspendLeech' | 'i18n' | 'id' | 'ladderCleared' | 'language' | 'leechSuspending' | 'multi' | 'pyodideSandboxReport' | 'question' | 'reference' | 'setActiveRemediation' | 'setAppealNote' | 'setAppealOpen' | 'setAppealReason' | 'setCorrect' | 'setLadderCleared' | 'setRevealed' | 'setTransferVerdict' | 'sourceMaterialHref' | 'submitAppeal' | 't' | 'workspaceId'> & {
  entry: NonNullable<PracticeTurnState['entry']>
  assessmentModality?: PracticeTurnState['assessmentModality']
}) {
  const effectiveModality: AssessmentModality =
    checkModality ??
    assessmentModality ??
    (question?.assessment_modality as AssessmentModality | undefined) ??
    inferClientAssessmentModality(entry)
  const isStemSymbolic = effectiveModality === 'stem_symbolic'
  const [relayOpen, setRelayOpen] = useState(false)
  const resolvedEntryId = entry.id ?? id
  const parsedLocator =
    entry.section_id && /^\d+$/.test(entry.section_id.trim())
      ? Number.parseInt(entry.section_id.trim(), 10)
      : null
  const parsedVideoTimestampSec = parseVideoTimestampSectionId(entry.section_id)
  const rawVideoTimestampHref =
    parsedVideoTimestampSec !== null
      ? buildVideoTimestampJumpHref(
          sourceMaterialHref,
          entry.material_id,
          parsedVideoTimestampSec,
        )
      : ''
  const videoTimestampHref = rawVideoTimestampHref
    ? rawVideoTimestampHref.includes('dt_workspace=')
      ? rawVideoTimestampHref
      : scopedUrl(rawVideoTimestampHref, workspaceId)
    : ''
  const effectiveSourceHref = videoTimestampHref || sourceMaterialHref
  return (
    <>
      {/* Compact 0-ms deterministic feedback banners (Pyodide counterexample, CBM & misconception hint) */}
      {pyodideSandboxReport && (() => {
        const pyPassed = pyodideSandboxReport.passed === true;
        const pyFailed = pyodideSandboxReport.passed === false && pyodideSandboxReport.testsRun > 0;
        const pyUnavailable = !pyPassed && !pyFailed;
        return (
        <div
          data-testid="pyodide-counterexample-card"
          data-status={pyPassed ? 'passed' : pyFailed ? 'failed' : 'unavailable'}
          className={`rounded-xl border px-3.5 py-2.5 text-xs ${
            pyPassed
              ? 'border-success/35 bg-success-surface text-success-foreground'
              : pyFailed
                ? 'border-warning/40 bg-warning-surface text-warning-foreground'
                : 'border-border bg-muted/40 text-muted-foreground'
          }`}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="font-semibold">
              {pyPassed
                ? t('pyodide.sandboxPassedTitle', {
                    count: pyodideSandboxReport.testsRun,
                    defaultValue: `浏览器隔离沙盒单元测试通过（${pyodideSandboxReport.testsRun} 组用例）`,
                  })
                : pyFailed
                  ? t('pyodide.sandboxFailedTitle', {
                      count: pyodideSandboxReport.testsRun,
                      defaultValue: `浏览器隔离沙盒捕获最小反例（已运行 ${pyodideSandboxReport.testsRun} 组用例）`,
                    })
                  : t('pyodide.sandboxUnavailableTitle', {
                      defaultValue: '本地代码沙盒暂未启动，已跳过本次自动反例检验',
                    })}
            </p>
            {!pyPassed && (
              <button
                type="button"
                data-testid="pyodide-retry-counterexample-btn"
                onClick={() => {
                  setRevealed(false)
                  setCorrect(null)
                  window.setTimeout(() => answerInputRef.current?.focus(), 0)
                }}
                className={`rounded-lg border px-2.5 py-1 text-[11px] font-semibold text-foreground transition hover:bg-muted ${
                  pyUnavailable ? 'border-border bg-background' : 'border-warning/40 bg-background'
                }`}
              >
                {pyUnavailable
                  ? t('pyodide.retrySandboxRun', { defaultValue: '重试本地校验' })
                  : t('pyodide.retryWithCounterexample', { defaultValue: '按反例修改重测' })}
              </button>
            )}
          </div>
          {pyFailed && pyodideSandboxReport.counterexample && (
            <dl className="mt-2 grid gap-1 font-mono text-[11px] text-foreground/90 sm:grid-cols-3">
              <div className="rounded-lg bg-background/75 px-2 py-1">
                <dt className="text-[10px] text-muted-foreground">{t('Input', { defaultValue: '输入' })}</dt>
                <dd className="break-all">{pyodideSandboxReport.counterexample.input}</dd>
              </div>
              <div className="rounded-lg bg-background/75 px-2 py-1">
                <dt className="text-[10px] text-muted-foreground">{t('Expected', { defaultValue: '期望输出' })}</dt>
                <dd className="break-all text-success-foreground">
                  {pyodideSandboxReport.counterexample.expected}
                </dd>
              </div>
              <div className="rounded-lg bg-background/75 px-2 py-1">
                <dt className="text-[10px] text-muted-foreground">{t('Actual', { defaultValue: '实际输出' })}</dt>
                <dd className="break-all text-destructive">
                  {pyodideSandboxReport.counterexample.actual}
                </dd>
              </div>
            </dl>
          )}
        </div>
        );
      })()}
      {correct === false && confidence === 'certain' && (
        <div
          data-testid="cbm-hypercorrection-banner"
          className="rounded-xl border border-destructive/35 bg-destructive/10 px-3.5 py-2.5 text-xs text-destructive"
        >
          <p className="font-semibold">{t('closedLoop.cbmHypercorrectionTitle')}</p>
          <p className="mt-0.5 text-foreground/85">
            {t('closedLoop.cbmHypercorrectionBody')}
          </p>
        </div>
      )}
      {correct === true && confidence === 'guess' && (
        <div
          data-testid="cbm-lucky-guess-banner"
          className="rounded-xl border border-warning/35 bg-warning-surface px-3.5 py-2.5 text-xs text-warning-foreground"
        >
          <p className="font-semibold">{t('closedLoop.cbmLuckyGuessTitle')}</p>
          <p className="mt-0.5 text-foreground/85">
            {t('closedLoop.cbmLuckyGuessBody')}
          </p>
        </div>
      )}
      {correct === false && checkMisconception && (
        <div
          data-testid="deterministic-misconception-bridge"
          className="rounded-xl border border-warning/35 bg-warning-surface px-3.5 py-2.5 text-xs"
        >
          <p className="font-semibold text-warning-foreground">
            {checkMisconception.tag}
          </p>
          {checkMisconception.reason && (
            <div className="mt-1 text-foreground/85 [&_p]:mb-0">
              <Markdown learningTextSize={14} variant="compact" content={checkMisconception.reason} allowHtml={false} />
            </div>
          )}
          {checkMisconception.bridge && (
            <div className="mt-1.5 rounded-lg bg-background/80 px-2.5 py-1.5 text-foreground">
              <Markdown learningTextSize={14} variant="compact" content={checkMisconception.bridge} allowHtml={false} />
            </div>
          )}
        </div>
      )}
      {/* 1-second 3-dim mistake triage quick bar on wrong answers */}
      {correct === false && Number.isFinite(resolvedEntryId) && resolvedEntryId > 0 && (
        <LazyMistakeTriageQuickBar
          entryId={resolvedEntryId}
          kcId={entry.knowledge_point_id ?? ''}
          materialId={entry.material_id ?? ''}
          chapterKey={entry.section_title ?? ''}
          workspaceId={workspaceId}
          compact
        />
      )}
      {/* Wave 2: 1-click wrong-answer isomorphic transfer on surface (above deep-diagnosis fold) */}
      {correct === false && (() => {
        const isStubbornMiss = (question?.state?.lapses ?? 0) >= 2 || confidence === 'certain'
        const effectiveTool =
          activeRemediation !== 'none'
            ? activeRemediation
            : isStubbornMiss
              ? 'ladder'
              : 'none'
        const shouldAutoOpen = Boolean(
          isStubbornMiss ||
            checkPrereqRootCause ||
            (question?.state?.lapses ?? 0) >= 4 ||
            activeRemediation === 'ladder' ||
            activeRemediation === 'micro',
        )
        const transferOpen = effectiveTool === 'transfer'
        return (
          <div className="space-y-2.5">
            <div
              data-testid="wrong-answer-quick-transfer-bar"
              className="flex flex-wrap items-center gap-2 text-xs"
            >
              <button
                type="button"
                data-testid="open-isomorphic-transfer-btn"
                aria-expanded={transferOpen}
                onClick={() => setActiveRemediation(transferOpen ? 'none' : 'transfer')}
                className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 font-medium transition-colors ${
                  transferOpen
                    ? 'border-primary bg-primary/10 text-primary'
                    : 'border-primary/35 bg-primary/10 text-foreground hover:border-primary hover:text-primary'
                }`}
              >
                <Sparkles size={13} className="text-primary" aria-hidden="true" />
                <span>{t('closedLoop.remediationTransferBtn')}</span>
              </button>
              {ladderCleared && (
                <span className="rounded-full bg-success-surface px-2 py-0.5 text-xs font-medium text-success-foreground">
                  {t('closedLoop.ladderClearedPill')}
                </span>
              )}
            </div>
            {transferOpen && (
              <div data-testid="wrong-answer-isomorphic-panel">
                <SymPyIsomorphicVariantPanel
                  key={`transfer-${id}`}
                  entryId={id}
                  misconceptionCode={checkMisconception?.code}
                  assessmentModality={effectiveModality}
                  workspaceId={workspaceId}
                  language={i18n.language}
                  onVerdictChange={setTransferVerdict}
                />
              </div>
            )}
            <details
              data-testid="deep-diagnosis-drawer"
              open={shouldAutoOpen ? true : undefined}
              className="group rounded-xl border border-border/80 bg-muted/20"
            >
              <summary className="flex cursor-pointer list-none items-center justify-between gap-2 px-3.5 py-2.5 text-xs font-medium text-muted-foreground hover:text-foreground">
                <span>{t('r80.deepDiagnosisTitle')}</span>
                <ChevronDown size={14} aria-hidden="true" className="transition group-open:rotate-180" />
              </summary>
              <div className="space-y-3 border-t border-border/60 p-3.5">
                {/* Upstream prerequisite root-cause diagnosis */}
                {checkPrereqRootCause && (
                  <div
                    data-testid="prereq-root-cause-banner"
                    className="flex flex-wrap items-start justify-between gap-3 rounded-xl border border-info/35 bg-info-surface px-3.5 py-2.5 text-xs"
                  >
                    <div className="min-w-0 flex-1 space-y-1">
                      <p className="flex items-center gap-1.5 font-semibold text-info-foreground">
                        <GitBranch size={13.5} aria-hidden="true" />
                        <span>
                          {t('closedLoop.prereqRootCauseTitle', {
                            prereq: checkPrereqRootCause.prereq_kp_name,
                            pct: Math.round(checkPrereqRootCause.prereq_mastery * 100),
                          })}
                        </span>
                      </p>
                      <div className="text-foreground/85 [&_p]:mb-0">
                        <Markdown learningTextSize={14} variant="compact" content={checkPrereqRootCause.causal_bridge} allowHtml={false} />
                      </div>
                    </div>
                    <Link
                      href={scopedUrl(`/learning/mastery/${encodeURIComponent(checkPrereqRootCause.path_id)}`, workspaceId)}
                      data-testid="prereq-root-cause-link"
                      className="inline-flex shrink-0 items-center gap-1 rounded-lg bg-primary px-3 py-1.5 text-xs font-semibold text-primary-foreground hover:opacity-95"
                    >
                      <span>{t('closedLoop.prereqRootCausePatchBtn')}</span>
                      <ArrowRight size={11.5} aria-hidden="true" />
                    </Link>
                  </div>
                )}
                {/* Anki V3 Leech Scalpel (lapses >= 4) */}
                {(question?.state?.lapses ?? 0) >= 4 && (
                  <div
                    data-testid="leech-scalpel-banner"
                    className="flex flex-wrap items-center justify-between gap-2.5 rounded-xl border border-destructive/35 bg-destructive/10 px-3.5 py-2.5 text-xs"
                  >
                    <div className="flex min-w-0 flex-1 items-start gap-2">
                      <AlertTriangle size={14} className="mt-0.5 shrink-0 text-destructive" aria-hidden="true" />
                      <div className="min-w-0">
                        <p className="font-semibold text-destructive">
                          {t('closedLoop.leechAlertTitle', { count: question?.state?.lapses ?? 4 })}
                        </p>
                        <p className="mt-0.5 text-muted-foreground">
                          {t('closedLoop.leechAlertBody')}
                        </p>
                      </div>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      {effectiveSourceHref && (
                        <Link
                          href={effectiveSourceHref}
                          className="inline-flex items-center gap-1 rounded-lg border border-border bg-background px-2.5 py-1 text-xs font-medium text-foreground hover:bg-muted"
                        >
                          {parsedVideoTimestampSec !== null ? (
                            <Play size={11.5} aria-hidden="true" />
                          ) : (
                            <BookOpen size={11.5} aria-hidden="true" />
                          )}
                          <span>
                            {parsedVideoTimestampSec !== null
                              ? `${t('video.jumpBackToMoment')} (${formatVideoClock(parsedVideoTimestampSec)})`
                              : t('closedLoop.leechRereadSourceBtn')}
                          </span>
                        </Link>
                      )}
                      <button
                        type="button"
                        data-testid="leech-suspend-btn"
                        disabled={busy || leechSuspending}
                        onClick={() => void handleSuspendLeech()}
                        className="inline-flex items-center gap-1 rounded-lg border border-destructive/35 bg-background px-2.5 py-1 text-xs font-medium text-destructive hover:bg-destructive/10 disabled:opacity-45"
                      >
                        <PauseCircle size={11.5} aria-hidden="true" />
                        <span>{t('closedLoop.leechSuspendBtn')}</span>
                      </button>
                    </div>
                  </div>
                )}
                {/* Tiered single-focus scaffolding */}
                <div className="space-y-2.5" data-testid="tiered-remediation-zone">
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <button
                      type="button"
                      data-testid="open-stepdown-ladder-btn"
                      onClick={() => setActiveRemediation(effectiveTool === 'ladder' ? 'none' : 'ladder')}
                      className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 font-medium transition ${
                        effectiveTool === 'ladder'
                          ? 'border-primary bg-primary/10 text-primary'
                          : 'border-border bg-background text-muted-foreground hover:bg-muted hover:text-foreground'
                      }`}
                    >
                      <Layers size={12.5} aria-hidden="true" />
                      <span>
                        {isStemSymbolic
                          ? t('closedLoop.remediationStepDownBtn')
                          : t('closedLoop.remediationReasoningBreakdownBtn')}
                      </span>
                    </button>
                    <button
                      type="button"
                      data-testid="open-micro-remediation-btn"
                      onClick={() => setActiveRemediation(effectiveTool === 'micro' ? 'none' : 'micro')}
                      className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 font-medium transition ${
                        effectiveTool === 'micro'
                          ? 'border-primary bg-primary/10 text-primary'
                          : 'border-border bg-background text-muted-foreground hover:bg-muted hover:text-foreground'
                      }`}
                    >
                      <Sparkles size={12.5} aria-hidden="true" />
                      <span>{t('closedLoop.remediationMicroBtn')}</span>
                    </button>
                  </div>
                  {effectiveTool === 'ladder' && (
                    <div data-testid="stubborn-stepdown-ladder">
                      <WorkedExampleLadderCard
                        key={`ladder-${id}`}
                        userPrompt={entry.question}
                        assistantAnswer={reference?.explanation || reference?.correct_answer || ''}
                        kcId={entry.knowledge_point_id || ''}
                        kcLabel={entry.knowledge_point_id || entry.section_title || ''}
                        materialId={entry.material_id || ''}
                        assessmentModality={effectiveModality}
                        autoStart
                        onClose={() => setActiveRemediation('none')}
                        onCompleted={() => setLadderCleared(true)}
                      />
                    </div>
                  )}
                  {effectiveTool === 'micro' && (
                    <TargetedMicroRemediationCard
                      key={`remed-${id}`}
                      entryId={id}
                      wrongAnswer={answer}
                      workspaceId={workspaceId}
                      autoStart
                    />
                  )}
                </div>
              </div>
            </details>
          </div>
        )
      })()}
      {/* Lucky guess verification: single-focus isomorphic check */}
      {correct === true && confidence === 'guess' && (
        <IsomorphicTransferCard
          key={`transfer-guess-${id}`}
          entryId={id}
          userAnswer={answer}
          wasCorrect={true}
          workspaceId={workspaceId}
          isRepeatMistake={true}
          autoStart
          onVerdictChange={setTransferVerdict}
        />
      )}
      {/* v1.3.0: Post-pass examiner twists preview (collapsed 1-row bar by default) */}
      {correct === true && confidence !== 'guess' && (
        <div data-testid="review-exam-variant-preview">
          <LazyExamVariantPreviewCard
            topic={
              entry.section_title?.trim() ||
              (entry.question ? entry.question.trim().slice(0, 48) : undefined)
            }
            discipline={inferExamVariantDiscipline(
              entry.subject_id,
              entry.section_title ?? entry.question,
            )}
            language={language}
            defaultExpanded={false}
          />
        </div>
      )}
      {/* T15 appeal: only a learner who saw the verdict can dispute it,
          and the verdict stays on screen — nothing is overwritten. */}
      <div className="space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2.5">
          <div className="flex flex-wrap items-center gap-2.5">
            {!appealSaved ? (
              !appealOpen ? (
                <button
                  type="button"
                  data-appeal-open="1"
                  onClick={() => setAppealOpen(true)}
                  className="text-xs text-muted-foreground underline"
                >
                  {t('I think this was graded wrong')}
                </button>
              ) : null
            ) : (
              <p
                role="status"
                data-appeal-saved={appealSaved.status}
                className="text-xs text-muted-foreground"
              >
                {t('Appeal saved — the original answer and verdict are kept.')}
              </p>
            )}

            {parsedVideoTimestampSec !== null && videoTimestampHref && (
              <Link
                href={videoTimestampHref}
                data-testid="review-video-timestamp-jump"
                data-timestamp-seconds={parsedVideoTimestampSec}
                className="inline-flex min-h-8 items-center gap-1.5 rounded-lg border border-primary/40 bg-primary/10 px-2.5 py-1 text-xs font-semibold tabular-nums text-primary transition-colors hover:bg-primary/15"
              >
                <Play size={12} aria-hidden="true" />
                <span>{formatVideoClock(parsedVideoTimestampSec)}</span>
                <span className="font-medium">
                  · {t('video.jumpBackToMoment')}
                </span>
              </Link>
            )}

            <button
              type="button"
              data-testid="review-open-web-ai-relay-btn"
              onClick={() => setRelayOpen(true)}
              className="inline-flex min-h-8 items-center gap-1.5 rounded-lg border border-border bg-background px-2.5 py-1 text-xs font-medium text-muted-foreground transition-colors hover:border-primary/40 hover:text-foreground"
            >
              <Sparkles size={12.5} aria-hidden="true" />
              <span>
                {t('v1_1_triage.relay.openTriggerBtn', {
                  defaultValue: '免 Key 网页 AI 接力',
                })}
              </span>
            </button>
            <FeynmanTriggerButton testId="review-feynman-rubric-btn" detail={{ conceptTitle: entry.section_title?.trim() || (entry.question ? entry.question.trim().slice(0, 80) : t('feynmanRubric.defaultMistakeConcept')), conceptSummary: reference?.explanation || reference?.correct_answer || '', sourceContext: entry.question ?? '', entryId: Number.isFinite(resolvedEntryId) && resolvedEntryId > 0 ? resolvedEntryId : undefined, kcId: entry.knowledge_point_id || undefined, materialId: entry.material_id || undefined, workspaceId, entrySource: 'mistake_review' }} />
          </div>

          <LazyTasteFeedbackPills
            entryId={Number.isFinite(resolvedEntryId) && resolvedEntryId > 0 ? resolvedEntryId : null}
            questionId={entry.question_id ?? ''}
            questionText={entry.question ?? ''}
            subjectId={entry.subject_id ?? ''}
            kcId={entry.knowledge_point_id ?? ''}
            workspaceId={workspaceId}
          />
        </div>

        {!appealSaved && appealOpen && (
          <div
            data-appeal-panel="1"
            className="space-y-2 rounded-xl border border-border p-3 text-sm"
          >
            <p className="font-medium">{t('What went wrong with the judgment?')}</p>
            <div className="flex flex-wrap gap-2">
              {(
                [
                  ['condition_missing', 'Condition missing'],
                  ['calculation_error', 'Calculation error'],
                  ['proof_gap', 'Proof gap'],
                  ['other', 'Something else'],
                ] as [AppealReason, string][]
              ).map(([value, label]) => (
                <label
                  key={value}
                  className={`cursor-pointer rounded-lg border px-2.5 py-1 text-xs ${
                    appealReason === value
                      ? 'border-primary bg-primary/5'
                      : 'border-border'
                  }`}
                >
                  <input
                    type="radio"
                    name={`appeal-reason-${id}`}
                    className="sr-only"
                    checked={appealReason === value}
                    onChange={() => setAppealReason(value)}
                  />
                  {t(label)}
                </label>
              ))}
            </div>
            <textarea
              value={appealNote}
              onChange={event => setAppealNote(event.target.value)}
              rows={2}
              maxLength={2000}
              placeholder={t('Why is the judgment wrong? (optional)')}
              className="block w-full resize-y rounded-lg border border-border bg-background p-2 text-sm outline-none focus:border-primary"
            />
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={appealBusy}
                onClick={() => void submitAppeal()}
                className="rounded-lg bg-primary px-3 py-1.5 text-xs text-primary-foreground disabled:opacity-50"
              >
                {appealBusy ? t('Saving…') : t('Submit appeal')}
              </button>
              <button
                type="button"
                disabled={appealBusy}
                onClick={() => setAppealOpen(false)}
                className="text-xs text-muted-foreground underline"
              >
                {t('Cancel')}
              </button>
            </div>
          </div>
        )}
      </div>

      {relayOpen && (
        <LazyWebAiRelayModal
          isOpen={relayOpen}
          onClose={() => setRelayOpen(false)}
          entryId={Number.isFinite(resolvedEntryId) && resolvedEntryId > 0 ? resolvedEntryId : null}
          kcId={entry.knowledge_point_id ?? ''}
          materialId={entry.material_id ?? ''}
          locator={parsedLocator}
          question={entry.question ?? ''}
          userAnswer={answer}
          workspaceId={workspaceId}
        />
      )}
    </>
  )
}
