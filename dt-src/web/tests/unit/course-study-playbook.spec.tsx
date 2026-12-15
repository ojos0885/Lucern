import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import AskPane from '@/features/course-study/AskPane'
import type { Material, Scope, Selection as StudySelection, StudyView } from '@/features/course-study/api'
import type { Guide, Target } from '@/features/course-study/attempts'
import { parseNaturalPlanCommand, previewNaturalPlan } from '@/features/course-study/chapters'
import ChapterWeightBoard from '@/features/course-study/ChapterWeightBoard'
import { selection } from '@/features/course-study/core'
import ExamPlaybookRoom from '@/features/course-study/ExamPlaybookRoom'
import type { Index, PlaybookAnchor } from '@/features/course-study/papers'
import PracticeResult from '@/features/course-study/PracticeResult'
import { findOrigins, type Progress } from '@/features/course-study/progress'
import ReviewPlan from '@/features/course-study/ReviewPlan'
import StepZeroDrill from '@/features/course-study/StepZeroDrill'
import type { Practice } from '@/features/course-study/useAttempt'
import { readingContext, useQuestions } from '@/features/course-study/useQuestions'

const api = vi.hoisted(() => vi.fn())
vi.mock('@/shared/api/typed-client', () => ({ apiRequest: api }))
vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (key: string, params?: Record<string, unknown>) =>
      params ? `${key}:${JSON.stringify(params)}` : key,
    i18n: { language: 'zh' },
  }),
}))
vi.mock('@/shared/ui/InlineMathText', () => ({
  InlineMathText: ({ text }: { text: string }) => <span>{text}</span>,
  safeMathSlice: (text: string, maxLen: number) => text.slice(0, maxLen),
}))
vi.mock('@/components/reading/workspace/ReaderMargin', () => ({
  PageExcerpt: () => null,
}))
vi.mock('@/features/course-study/SourceReader', () => ({
  default: ({
    file,
    titleBar,
    jump,
    pageOverlay,
    onSelect,
  }: {
    file: Material
    titleBar?: React.ReactNode
    jump: { locator: number; nonce: number }
    pageOverlay?: (page: number) => React.ReactNode
    onSelect?: (sel: StudySelection) => void
  }) => (
    <div
      data-testid="mock-source-reader"
      data-material={file.material_id}
      data-locator={jump.locator}
      data-nonce={jump.nonce}
    >
      {titleBar}
      <button
        type="button"
        data-testid="mock-pdf-select"
        onClick={() =>
          onSelect?.({
            material_id: file.material_id,
            revision: file.revision,
            locator: jump.locator,
            quote: '从原卷选中的题干片段',
          })
        }
      >
        select-pdf
      </button>
      <div data-testid="mock-page-overlay">{pageOverlay?.(jump.locator)}</div>
    </div>
  ),
}))

const scope: Scope = { courseId: 'signals-101', workspaceId: 'ws-1' }

const paper2024: Material = {
  material_id: 'paper24',
  revision: 1,
  role: 'paper',
  year: 2024,
  title: '信号与系统 2024 真题',
  unit: 'page',
  unit_count: 4,
  format: 'pdf',
  status: 'ready',
}

const paper2023: Material = {
  material_id: 'paper23',
  revision: 1,
  role: 'paper',
  year: 2023,
  title: '信号与系统 2023 真题',
  unit: 'page',
  unit_count: 3,
  format: 'pdf',
  status: 'ready',
}

const anchorLaplace: PlaybookAnchor = {
  material_id: 'paper24',
  revision: 1,
  version: 1,
  item_id: 'item_lap1',
  paper_title: '信号与系统 2024 真题',
  year: 2024,
  number: '3',
  page: 2,
  region_box: [0.05, 0.2, 0.95, 0.55],
  marks: 32,
  prompt_excerpt: '已知因果 LTI 系统微分方程，求系统函数 H(s) 与收敛域 ROC',
}

const anchorFourier: PlaybookAnchor = {
  material_id: 'paper23',
  revision: 1,
  version: 1,
  item_id: 'item_fs1',
  paper_title: '信号与系统 2023 真题',
  year: 2023,
  number: '2',
  page: 3,
  region_box: [0.05, 0.1, 0.95, 0.45],
  marks: 18,
  prompt_excerpt: '求周期方波信号的指数形式傅里叶级数系数 a_k',
}

const mockIndex: Index = {
  paper_count: 2,
  dated_count: 2,
  years: [2023, 2024],
  ready_count: 3,
  unique_count: 3,
  held_count: 0,
  papers: [
    {
      material_id: 'paper24',
      revision: 1,
      role: 'paper',
      year: 2024,
      title: '信号与系统 2024 真题',
      version: 1,
      available: true,
      total_marks: 44,
      complete_marks: true,
      origins: [
        {
          material_id: 'paper24',
          revision: 1,
          version: 1,
          item_id: 'item_ch1',
          number: '1',
          page: 1,
          method: '判断最小周期',
          concepts: ['第 1 章'],
          identity: 'id_ch1',
          ready: true,
          issues: [],
          result_items: [],
          marks: 12,
          prompt_excerpt: '求周期信号最小正周期',
          region_box: [0.05, 0.1, 0.95, 0.3],
        },
        {
          material_id: 'paper24',
          revision: 1,
          version: 1,
          item_id: 'item_lap1',
          number: '3',
          page: 2,
          method: '拉普拉斯变换',
          concepts: ['第 3 章'],
          identity: 'id_lap1',
          ready: true,
          issues: [],
          result_items: [],
          marks: 32,
          prompt_excerpt: anchorLaplace.prompt_excerpt,
          region_box: anchorLaplace.region_box,
        },
      ],
    },
    {
      material_id: 'paper23',
      revision: 1,
      role: 'paper',
      year: 2023,
      title: '信号与系统 2023 真题',
      version: 1,
      available: true,
      total_marks: 18,
      complete_marks: true,
      origins: [
        {
          material_id: 'paper23',
          revision: 1,
          version: 1,
          item_id: 'item_fs1',
          number: '2',
          page: 3,
          method: '傅里叶级数',
          concepts: ['第 2 章'],
          identity: 'id_fs1',
          ready: true,
          issues: [],
          result_items: [],
          marks: 18,
          prompt_excerpt: anchorFourier.prompt_excerpt,
          region_box: anchorFourier.region_box,
        },
      ],
    },
  ],
  chapter_weights: [
    {
      chapter_id: 'ch-3',
      chapter_number: 3,
      label: '第 3 章 · 拉普拉斯变换',
      total_marks: 32,
      mark_share: 0.5161,
      question_count: 1,
      paper_occurrences: 1,
      priority: 'high',
      status: 'normal',
      weight_multiplier: 1,
      allocated_minutes: 180,
      allocated_days: 3,
      mother_questions: [
        {
          item_id: 'item_lap1',
          material_id: 'paper24',
          revision: 1,
          version: 1,
          paper_title: '信号与系统 2024 真题',
          year: 2024,
          number: '3',
          page: 2,
          region_box: anchorLaplace.region_box,
          method: '拉普拉斯变换与系统函数 $H(s)$',
          marks: 32,
          frequency: 2,
          prompt_excerpt: anchorLaplace.prompt_excerpt,
        },
      ],
    },
    {
      chapter_id: 'ch-2',
      chapter_number: 2,
      label: '第 2 章 · 傅里叶级数',
      total_marks: 18,
      mark_share: 0.2903,
      question_count: 1,
      paper_occurrences: 1,
      priority: 'high',
      status: 'normal',
      weight_multiplier: 1,
      allocated_minutes: 120,
      allocated_days: 2,
      mother_questions: [],
    },
    {
      chapter_id: 'ch-1',
      chapter_number: 1,
      label: '第 1 章 · 信号基础',
      total_marks: 12,
      mark_share: 0.1935,
      question_count: 1,
      paper_occurrences: 1,
      priority: 'medium',
      status: 'normal',
      weight_multiplier: 1,
      allocated_minutes: 60,
      allocated_days: 1,
      mother_questions: [],
    },
  ],
  diagnostic: {
    total_scored_marks: 62,
    scored_question_count: 3,
    unscored_question_count: 0,
    top_focus_chapters: ['第 3 章 · 拉普拉斯变换', '第 2 章 · 傅里叶级数'],
    priority_summary: '最高权重为第 3 章 · 拉普拉斯变换（32 分 / 占 52%）',
    adjustment_note: '',
    days_budget: 7,
    daily_minutes: 60,
  },
  playbook: {
    course_title: '信号与系统',
    total_marks: 62,
    chapter_count: 2,
    chapters: [
      {
        chapter_id: 'ch-3',
        chapter_number: 3,
        title: '第 3 章 · 拉普拉斯变换',
        total_marks: 32,
        mark_share: 0.5161,
        question_count: 1,
        priority: 'high',
        status: 'normal',
        allocated_minutes: 180,
        recognition_rules: [
          {
            rule_id: 'rule_lap1',
            pattern_name: '拉普拉斯变换与系统函数 $H(s)$',
            see_cue: '题干出现系统函数 $H(s)$ 或收敛域 ROC',
            do_action: '两边取单边拉普拉斯变换并拆部分分式',
            pitfall: '切勿漏写收敛域 ROC',
            frequency: 2,
            marks_total: 32,
            anchors: [anchorLaplace, anchorFourier],
          },
        ],
        sop_templates: [
          {
            template_id: 'sop_lap1',
            pattern_name: '拉普拉斯变换与系统函数 $H(s)$',
            core_principle: '拉普拉斯变换将微分方程化为复频域代数方程。',
            steps: [
              { step_number: 1, title: '列变换式', action: '两边取单边拉普拉斯变换', formula_hint: 'sY(s)-y(0^-)', checkpoint: '核对初值符号' },
              { step_number: 2, title: '求系统函数', action: '化简分式求极点', formula_hint: 'H(s)=Y(s)/X(s)', checkpoint: '检查公因子对消' },
              { step_number: 3, title: '标定收敛域', action: '依据因果性确定 ROC', formula_hint: 'Re(s)>max Re(p_k)', checkpoint: '检查虚轴位置' },
              { step_number: 4, title: '部分分式反变换', action: '留数法拆分回时域', formula_hint: 'A e^{pt} u(t)', checkpoint: '重极点乘 t' },
            ],
            worked_example: {
              anchor: anchorLaplace,
              question_stem: anchorLaplace.prompt_excerpt ?? '',
              step_walkthrough: [
                '审题抓线索 H(s) 与 ROC',
                '两边取单边变换',
                '检查极点位于左半平面',
                '部分分式写回时域',
              ],
              key_takeaway: '见 H(s) 和 ROC 立马走拉普拉斯四步 SOP',
            },
          },
        ],
      },
      {
        chapter_id: 'ch-2',
        chapter_number: 2,
        title: '第 2 章 · 傅里叶级数',
        total_marks: 18,
        mark_share: 0.2903,
        question_count: 1,
        priority: 'high',
        status: 'normal',
        allocated_minutes: 120,
        recognition_rules: [
          {
            rule_id: 'rule_fs1',
            pattern_name: '周期信号傅里叶级数展开',
            see_cue: '题干给出周期信号求系数 a_k',
            do_action: '先求基频并利用奇偶对称性',
            pitfall: '单独验算 k=0 直流分量',
            frequency: 1,
            marks_total: 18,
            anchors: [anchorFourier],
          },
        ],
        sop_templates: [],
      },
    ],
    triage_deck: [
      {
        drill_id: 'drill_lap1',
        anchor: anchorLaplace,
        chapter_label: '第 3 章 · 拉普拉斯变换',
        stem_preview: anchorLaplace.prompt_excerpt ?? '',
        marks: 32,
        weight_score: 84,
        recommended_seconds: 3,
        correct_pattern: '拉普拉斯变换与系统函数 $H(s)$',
        correct_first_move: '两边取单边拉普拉斯变换并拆部分分式',
        cue_highlight: '系统函数 H(s)',
        explanation: '核心线索命中拉普拉斯变换。',
        options: [
          {
            option_id: 'opt_ok',
            pattern_name: '拉普拉斯变换与系统函数 $H(s)$',
            first_move: '两边取单边拉普拉斯变换并拆部分分式',
            is_correct: true,
            distractor_reason: '',
          },
          {
            option_id: 'opt_bad',
            pattern_name: '周期信号傅里叶级数展开',
            first_move: '先求基频并利用奇偶对称性',
            is_correct: false,
            distractor_reason: '本题非周期展开。',
          },
        ],
      },
    ],
  },
}

const mockView: StudyView = {
  course_id: 'signals-101',
  name: '信号与系统',
  archived: false,
  version: 2,
  materials: [paper2024, paper2023],
  outline: { version: 1, lessons: [], held: 0, syllabus_version: 'v1' },
  strict: false,
  receipts: [],
  notes: [],
}

const mockProgress: Progress = {
  catalog_key: 'cat1',
  budget: { minutes: 60 },
  budget_version: 1,
  reading_version: 1,
  plan: { version: 1 },
  counts: { available: 3, opened: 1 },
  tasks: [
    {
      source: { material_id: 'paper24', revision: 1, version: 1, item_id: 'item_ch1' },
      identity: 'id_ch1',
      reason: 'start',
      minutes: 10,
      mode: 'guided',
      variant: 'original',
    },
    {
      source: { material_id: 'paper24', revision: 1, version: 1, item_id: 'item_lap1' },
      identity: 'id_lap1',
      reason: 'start',
      minutes: 15,
      mode: 'guided',
      variant: 'original',
    },
    {
      source: { material_id: 'paper23', revision: 1, version: 1, item_id: 'item_fs1' },
      identity: 'id_fs1',
      reason: 'start',
      minutes: 12,
      mode: 'guided',
      variant: 'original',
    },
  ],
  history: [],
  history_count: 0,
  today_minutes: 37,
  server_time: 1000,
  plan_adjustment_version: 0,
}

beforeEach(() => api.mockReset())
afterEach(() => vi.restoreAllMocks())

function PlaybookHarness({ onStart = vi.fn() }: { onStart?: (target: Target) => void }) {
  const questions = useQuestions(scope, vi.fn())
  const progress = {
    data: mockProgress,
    error: undefined,
    busy: false,
    apply: vi.fn(),
    refresh: vi.fn(),
    reset: vi.fn(),
  }
  return (
    <ExamPlaybookRoom
      scope={scope}
      view={mockView}
      progress={progress}
      questions={questions}
      onStart={onStart}
      onOpenExam={vi.fn()}
    />
  )
}

describe('v1.3.0 Exam Playbook workbench', () => {
  it('renders chapter score weight bars and previews/applies natural-language sprint plan adjustments', async () => {
    const onPlanUpdated = vi.fn()
    const directive = '第 1 章我都会了跳过，把重心放到拉普拉斯变换和傅里叶级数，只有 3 天时间'

    const parsed = parseNaturalPlanCommand(directive)
    expect(parsed).toMatchObject({
      skippedChapters: [1],
      boostedKeywords: ['拉普拉斯变换', '傅里叶级数'],
      daysLimit: 3,
    })

    api
      .mockResolvedValueOnce({
        version: 0,
        saved_at: 100,
        plan_adjustment: {
          instruction: directive,
          skipped_chapters: [1],
          skipped_keywords: [],
          boosted_chapters: [],
          boosted_keywords: ['拉普拉斯变换', '傅里叶级数'],
          days_limit: 3,
          chapter_plan: [
            { chapter_id: 'ch-3', chapter_number: 3, label: '第 3 章 · 拉普拉斯变换', status: 'focus', weight_multiplier: 1.8, mark_share: 0.52, allocated_minutes: 120, allocated_days: 2.0 },
            { chapter_id: 'ch-1', chapter_number: 1, label: '第 1 章 · 信号基础', status: 'skipped', weight_multiplier: 0, mark_share: 0.19, allocated_minutes: 0, allocated_days: 0 },
          ],
          reordered_task_sources: [],
          summary: '已跳过：第1章；已加权主攻：拉普拉斯变换、傅里叶级数；按 3 天冲刺重算时间预算。',
          updated_at: 100,
        },
      })
      .mockResolvedValueOnce({
        version: 1,
        saved_at: 101,
        plan_adjustment: {
          instruction: directive,
          skipped_chapters: [1],
          skipped_keywords: [],
          boosted_chapters: [],
          boosted_keywords: ['拉普拉斯变换', '傅里叶级数'],
          days_limit: 3,
          chapter_plan: [],
          reordered_task_sources: [],
          summary: '已跳过：第1章；已加权主攻：拉普拉斯变换、傅里叶级数；按 3 天冲刺重算时间预算。',
          updated_at: 101,
        },
      })

    render(
      <ChapterWeightBoard
        scope={scope}
        weights={mockIndex.chapter_weights!}
        diagnostic={mockIndex.diagnostic}
        activeChapterId="ch-3"
        adjustmentVersion={0}
        onSelectChapter={vi.fn()}
        onJumpAnchor={vi.fn()}
        onPlanUpdated={onPlanUpdated}
      />
    )

    expect(screen.getByText('第 3 章 · 拉普拉斯变换')).toBeTruthy()
    const input = screen.getByRole('textbox', { name: 'v130Playbook.nlAria' })
    fireEvent.change(input, { target: { value: directive } })
    fireEvent.click(screen.getByRole('button', { name: 'v130Playbook.nlPreview' }))

    await waitFor(() => expect(screen.getByText(/已跳过：第1章/)).toBeTruthy())
    expect(api.mock.calls[0][2].body.plan_adjustment).toMatchObject({
      instruction: directive,
      preview_only: true,
    })

    fireEvent.click(screen.getByRole('button', { name: 'v130Playbook.nlApply' }))
    await waitFor(() => expect(onPlanUpdated).toHaveBeenCalledOnce())
    expect(api.mock.calls[1][2].body.plan_adjustment).toMatchObject({
      instruction: directive,
      preview_only: false,
    })
  })

  it('supports compound natural-language plan adjustments directly inside ReviewPlan / ChapterAdjustment', () => {
    render(
      <ReviewPlan
        scope={scope}
        index={mockIndex}
        data={mockProgress}
        onClose={vi.fn()}
        onChange={vi.fn()}
      />
    )
    fireEvent.click(screen.getByText('study.adjustChapters'))
    fireEvent.change(screen.getByRole('textbox', { name: 'study.chapterInput' }), {
      target: { value: '第 1 章我都会了跳过，把重心放到拉普拉斯变换和傅里叶级数，只有 3 天时间' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'study.previewChanges' }))
    expect(screen.getByText('v130Playbook.nlPreviewHeading')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'v130Playbook.nlApplyToDraft' }))

    const checkboxes = screen.getAllByRole('checkbox') as HTMLInputElement[]
    // Laplace & Fourier remain checked; skipped Chapter 1 is unchecked and moved last
    expect(checkboxes.map(c => c.checked)).toEqual([true, true, false])
  })

  it('jumps and highlights left PDF pane from middle playbook anchor and quotes text selection to right AskPane', async () => {
    api.mockResolvedValueOnce(mockIndex)
    render(<PlaybookHarness />)

    await waitFor(() => expect(screen.getByText('v130Playbook.recognitionHeading')).toBeTruthy())

    // Recognition rule marks badge uses localized marksUnit instead of bare integer
    const ruleRow = document.querySelector('[data-recognition-rule="rule_lap1"]') as HTMLElement
    expect(ruleRow.textContent).toContain('×2 · v130Playbook.marksUnit:{"marks":32}')

    // Initial left reader shows paper24 p.2 with highlighted box for item_lap1
    const reader = screen.getByTestId('mock-source-reader')
    expect(reader.getAttribute('data-material')).toBe('paper24')
    expect(reader.getAttribute('data-locator')).toBe('2')
    expect(screen.getByTestId('mock-page-overlay').querySelector('[data-playbook-highlight="true"]')).toBeTruthy()

    // Click second exam anchor (paper23, page 3) inside middle table -> switches paper, jumps page, highlights region
    const jumpBtn = document.querySelector('[data-jump-anchor="item_fs1"]') as HTMLButtonElement
    expect(jumpBtn).toBeTruthy()
    fireEvent.click(jumpBtn)
    const switchedReader = screen.getByTestId('mock-source-reader')
    expect(switchedReader.getAttribute('data-material')).toBe('paper23')
    expect(switchedReader.getAttribute('data-locator')).toBe('3')
    const hl = screen.getByTestId('mock-page-overlay').querySelector('[data-highlight-item="item_fs1"]')
    expect(hl).toBeTruthy()

    // Select text inside middle handbook pane -> shows floating Quote button -> sends quote to right AskPane
    const handbook = document.querySelector('[data-playbook-handbook]') as HTMLElement
    const targetText = within(handbook).getByText('两边取单边拉普拉斯变换并拆部分分式')
    const domRange = document.createRange()
    domRange.selectNodeContents(targetText)
    vi.spyOn(window, 'getSelection').mockReturnValue({
      isCollapsed: false,
      anchorNode: targetText.firstChild,
      focusNode: targetText.firstChild,
      rangeCount: 1,
      toString: () => '两边取单边拉普拉斯变换并拆部分分式',
      getRangeAt: () => domRange,
    } as unknown as Selection)

    fireEvent.mouseUp(handbook)
    const selectionBar = document.querySelector('[data-playbook-selection-bar]') as HTMLElement
    expect(selectionBar).toBeTruthy()
    fireEvent.click(within(selectionBar).getByRole('button', { name: 'v130Playbook.quoteSelection' }))

    // Right pane AskPane displays quoted playbook block & bottom capsules, and sends four_step consult
    const quoteCard = document.querySelector('[data-playbook-quote]') as HTMLElement
    expect(quoteCard.textContent).toContain('两边取单边拉普拉斯变换并拆部分分式')
    expect(document.querySelector('[data-tutor-capsules]')?.textContent).toContain('第 3 章 · 拉普拉斯变换')

    api.mockResolvedValueOnce({
      lookup_id: 'lk-1',
      searched: [],
      matches: [],
      citations: [],
      status: 'explained',
      explanation: '【核心原理】代数化微分方程。\n步骤 1：取单边变换。',
      usage: [],
      metering_complete: true,
    })

    const textarea = screen.getByRole('textbox', { name: 'study.ask' })
    fireEvent.change(textarea, { target: { value: '请用四步拆解这步变换' } })
    // Four-step playbook tutor defaults to explain: true ('study.explain')
    fireEvent.click(screen.getByRole('button', { name: 'study.explain' }))

    await waitFor(() =>
      expect(api).toHaveBeenCalledWith(
        'post',
        '/api/courses/{course_id}/study/consult',
        expect.objectContaining({
          body: expect.objectContaining({
            explain: true,
            response_style: 'four_step',
            playbook_excerpt: '两边取单边拉普拉斯变换并拆部分分式',
            knowledge_point: '第 3 章 · 拉普拉斯变换',
          }),
        })
      )
    )

    // Clicking another exam anchor in the same chapter must NOT wipe out the right-pane quote or reply
    fireEvent.click(document.querySelector('[data-example-jump="item_lap1"]') as HTMLButtonElement)
    expect(document.querySelector('[data-playbook-quote]')?.textContent).toContain(
      '两边取单边拉普拉斯变换并拆部分分式'
    )
    expect(screen.getByText(/【核心原理】代数化微分方程/)).toBeTruthy()
  })

  it('handles adversarial NL directives (boost-before-skip, top-weighted chip, ranges, daily hours)', () => {
    const origins = findOrigins(mockIndex)
    const inv = parseNaturalPlanCommand('重点复习拉普拉斯变换但跳过第 1 章')
    expect(inv).toMatchObject({
      skippedChapters: [1],
      boostedKeywords: ['拉普拉斯变换'],
    })

    const topChip = parseNaturalPlanCommand('把重心放到最高分章节，每天两小时')
    expect(topChip).toMatchObject({
      boostTopChapter: true,
      dailyMinutes: 120,
    })
    const topPreview = previewNaturalPlan(topChip!, mockProgress.tasks, origins)
    expect(topPreview.boostedChapters).toEqual([3])
    expect(topPreview.ordered[0].identity).toBe('id_lap1')

    const rangeCmd = parseNaturalPlanCommand('跳过第 1-2 章，2 hours per day')
    expect(rangeCmd).toMatchObject({
      skippedChapters: [1, 2],
      dailyMinutes: 120,
    })
  })

  it('completes Step-0 3-second blind drill and hands off seamlessly to PracticeRoom', async () => {
    const onLaunchPractice = vi.fn()
    api.mockResolvedValueOnce({
      version: 1,
      saved_at: 200,
      recognition: {
        drill_id: 'drill_lap1',
        correct: true,
        within_target: true,
        expected_pattern: '拉普拉斯变换与系统函数 $H(s)$',
        expected_first_move: '两边取单边拉普拉斯变换并拆部分分式',
        cue_highlight: '系统函数 H(s)',
        feedback_reason: '耗时 1.8 秒（3 秒内闪电认题！）',
        ready_for_practice: true,
        streak: 1,
        total_checked: 1,
        total_correct: 1,
      },
    })

    render(
      <StepZeroDrill
        scope={scope}
        deck={mockIndex.playbook?.triage_deck ?? []}
        onBack={vi.fn()}
        onJumpPaper={vi.fn()}
        onLaunchPractice={onLaunchPractice}
      />
    )

    // Step-0 drill stem header uses localized marksUnit instead of bare integer
    expect(screen.getByText(/v130Playbook\.marksUnit:\{"marks":32\}/)).toBeTruthy()

    fireEvent.click(document.querySelector('[data-drill-option="opt_ok"]') as HTMLButtonElement)
    await waitFor(() => expect(screen.getByText('v130Playbook.drillCorrectFast')).toBeTruthy())
    expect(api.mock.calls[0][2].body.recognition).toMatchObject({
      drill_id: 'drill_lap1',
      selected_pattern: '拉普拉斯变换与系统函数 $H(s)$',
    })

    fireEvent.click(screen.getByRole('button', { name: 'v130Playbook.drillEnterPractice' }))
    expect(onLaunchPractice).toHaveBeenCalledWith(
      expect.objectContaining({
        start: expect.objectContaining({
          mode: 'guided',
          source: {
            material_id: 'paper24',
            revision: 1,
            version: 1,
            item_id: 'item_lap1',
          },
        }),
      })
    )
  })

  it('shows retry instead of passed CTA when Step-0 blind recognition answer is wrong', async () => {
    api.mockResolvedValueOnce({
      version: 1,
      saved_at: 201,
      recognition: {
        drill_id: 'drill_lap1',
        correct: false,
        within_target: false,
        expected_pattern: '拉普拉斯变换与系统函数 $H(s)$',
        expected_first_move: '两边取单边拉普拉斯变换并拆部分分式',
        cue_highlight: '系统函数 H(s)',
        feedback_reason: '本题线索指向拉普拉斯变换。',
        ready_for_practice: true,
        streak: 0,
        total_checked: 1,
        total_correct: 0,
      },
    })

    render(
      <StepZeroDrill
        scope={scope}
        deck={mockIndex.playbook?.triage_deck ?? []}
        onBack={vi.fn()}
        onJumpPaper={vi.fn()}
        onLaunchPractice={vi.fn()}
      />
    )

    fireEvent.click(document.querySelector('[data-drill-option="opt_bad"]') as HTMLButtonElement)
    await waitFor(() => expect(screen.getByText('v130Playbook.drillWrong')).toBeTruthy())
    expect(screen.queryByRole('button', { name: 'v130Playbook.drillEnterPractice' })).toBeNull()
    expect(screen.getByRole('button', { name: 'v130Playbook.drillRetry' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'v130Playbook.drillPracticeWithGuide' })).toBeTruthy()
  })

  it('mounts ExamVariantPreviewCard in PracticeResult after verified OR self-confirmed understood, never on revise', () => {
    const onAgain = vi.fn()
    const guide: Guide = {
      method: '拉普拉斯变换与系统函数',
      goal: '求 H(s)',
      distinguish: '看 ROC',
      principle: '代数化',
      steps: [{ step_id: 's1', prompt: '步骤1', hints: [] }],
      variants: ['original', 'sibling', 'reverse'],
    }
    const basePractice = (
      status: 'verified' | 'revise' | 'review',
      decision?: 'understood' | 'revisit' | 'dispute'
    ): Practice => ({
      view: {
        attempt_id: 'att-1',
        version: 2,
        source: { material_id: 'paper24', revision: 1, version: 1, item_id: 'item_lap1' },
        mode: 'independent',
        variant: 'original',
        status: 'submitted',
        updated_at: 100,
        question: { number: '3', page: 2, prompt: '求系统函数 H(s)', conditions: '', given: [], areas: [] },
        work: {},
        guide,
        result: {
          status,
          decision,
          checks: [],
          summary: 'ok',
          scope: 'scope',
          independent: true,
          first_exposure: true,
          help_count: 0,
        },
      },
      work: {},
      dirty: false,
      busy: false,
      error: '',
      edit: vi.fn(),
      flush: vi.fn(),
      retry: vi.fn(),
      send: vi.fn(),
    })

    const { rerender } = render(
      <PracticeResult practice={basePractice('revise')} guide={guide} onFocus={vi.fn()} onAgain={onAgain} />
    )
    expect(screen.queryByText(/考官换壳/)).toBeNull()

    // Unreviewed 'review' stays hidden until self-confirmed understood
    rerender(
      <PracticeResult practice={basePractice('review')} guide={guide} onFocus={vi.fn()} onAgain={onAgain} />
    )
    expect(screen.queryByText(/考官换壳/)).toBeNull()

    // Self-confirmed 'understood' unlocks ExamVariantPreviewCard for general university exam problems
    rerender(
      <PracticeResult
        practice={basePractice('review', 'understood')}
        guide={guide}
        onFocus={vi.fn()}
        onAgain={onAgain}
      />
    )
    expect(screen.getByText(/考官换壳/)).toBeTruthy()

    rerender(
      <PracticeResult practice={basePractice('verified')} guide={guide} onFocus={vi.fn()} onAgain={onAgain} />
    )
    expect(screen.getByText(/考官换壳/)).toBeTruthy()
    act(() => {
      fireEvent.click(screen.getByRole('button', { name: /演练此变式/ }))
    })
    expect(onAgain).toHaveBeenCalledWith('independent', 'sibling')
  })

  it('preserves explain: true in four_step tutor on left-pane PDF quote and scope toggles, while standard reading mode still resets explain: false', async () => {
    api.mockResolvedValueOnce(mockIndex)
    render(<PlaybookHarness />)
    await waitFor(() => expect(screen.getByText('v130Playbook.recognitionHeading')).toBeTruthy())

    const withModelCheckbox = () =>
      screen.getByRole('checkbox', { name: 'study.withModel' }) as HTMLInputElement

    // Playbook four_step tutor starts with explain enabled
    expect(withModelCheckbox().checked).toBe(true)

    // Selecting text in the left PDF pane keeps explain: true
    fireEvent.click(screen.getByTestId('mock-pdf-select'))
    expect(screen.getByText('从原卷选中的题干片段')).toBeTruthy()
    expect(withModelCheckbox().checked).toBe(true)

    // Toggling scope (adding another paper & removing PDF quote) keeps explain: true in four_step mode
    fireEvent.click(screen.getByRole('button', { name: /study\.queryScope/ }))
    const paper23Checkbox = screen.getByRole('checkbox', {
      name: /信号与系统 2023 真题/,
    }) as HTMLInputElement
    fireEvent.click(paper23Checkbox)
    expect(paper23Checkbox.checked).toBe(true)
    expect(withModelCheckbox().checked).toBe(true)

    fireEvent.click(screen.getByRole('button', { name: 'study.removePassage' }))
    expect(withModelCheckbox().checked).toBe(true)

    // Submitting a question sends explain: true + response_style: 'four_step'
    api.mockResolvedValueOnce({
      lookup_id: 'lk-2',
      searched: [],
      matches: [],
      citations: [],
      status: 'explained',
      explanation: '【核心原理】四步法保持开启。',
      usage: [],
      metering_complete: true,
    })
    fireEvent.change(screen.getByRole('textbox', { name: 'study.ask' }), {
      target: { value: '请解释这段原卷题干' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'study.explain' }))
    await waitFor(() =>
      expect(api).toHaveBeenCalledWith(
        'post',
        '/api/courses/{course_id}/study/consult',
        expect.objectContaining({
          body: expect.objectContaining({
            explain: true,
            response_style: 'four_step',
          }),
        })
      )
    )

    // Switching playbook tutor to Standard Mode disables explain and keeps it false on subsequent PDF quote / scope toggle
    fireEvent.click(screen.getByRole('button', { name: 'v130Playbook.tutorModeStandard' }))
    expect(withModelCheckbox().checked).toBe(false)
    fireEvent.click(screen.getByTestId('mock-pdf-select'))
    expect(withModelCheckbox().checked).toBe(false)

    // In Standard Mode, manually enabling withModel then quoting a playbook rule with a source override resets explain: false
    // and emits a localized study.page citation label rather than hardcoded "p.2"
    fireEvent.click(withModelCheckbox())
    expect(withModelCheckbox().checked).toBe(true)
    const ruleQuoteBtn = document.querySelector(
      '[data-recognition-rule="rule_lap1"] button'
    ) as HTMLButtonElement
    fireEvent.click(ruleQuoteBtn)
    expect(withModelCheckbox().checked).toBe(false)
    const capsules = document.querySelector('[data-tutor-capsules]') as HTMLElement
    expect(capsules.textContent).toContain('study.page:{"n":2}')
    expect(capsules.textContent).not.toContain('p.2')
  })

  it('omits marksUnit in StepZeroDrill when item.marks is 0 or null', () => {
    const zeroMarkItem = {
      ...(mockIndex.playbook!.triage_deck![0]!),
      drill_id: 'drill_zero',
      marks: 0,
    }
    render(
      <StepZeroDrill
        scope={scope}
        deck={[zeroMarkItem]}
        onBack={vi.fn()}
        onJumpPaper={vi.fn()}
        onLaunchPractice={vi.fn()}
      />
    )
    expect(screen.queryByText(/v130Playbook\.marksUnit/)).toBeNull()
  })

  it('keeps standard reading AskPane resetting explain: false on scope changes', () => {
    function ReadingAskHarness() {
      const questions = useQuestions(scope, vi.fn())
      const anchor = selection(paper2024, 1)
      const ctx = questions.forContext(readingContext(anchor))
      return (
        <AskPane
          anchor={anchor}
          materials={[paper2024, paper2023]}
          questions={ctx}
          onJump={vi.fn()}
        />
      )
    }

    render(<ReadingAskHarness />)
    const modelBox = screen.getByRole('checkbox', { name: 'study.withModel' }) as HTMLInputElement
    expect(modelBox.checked).toBe(false)
    fireEvent.click(modelBox)
    expect(modelBox.checked).toBe(true)

    fireEvent.click(screen.getByRole('button', { name: /study\.queryScope/ }))
    fireEvent.click(screen.getByRole('checkbox', { name: /信号与系统 2023 真题/ }))
    expect(modelBox.checked).toBe(false)
  })
})
