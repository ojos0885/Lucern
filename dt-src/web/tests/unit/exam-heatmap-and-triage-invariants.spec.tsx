import {
  act,
  cleanup,
  fireEvent,
  render,
  renderHook,
  screen,
  waitFor,
} from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { QuadrantRoiMatrix } from '@/features/exam-heatmap/components/QuadrantRoiMatrix'
import { ExamProvenancePopover } from '@/features/exam-heatmap/components/ExamProvenancePopover'
import {
  buildExamEvidenceReaderUrl,
  openExamEvidenceInReader,
  type ExamKcHeatSummary,
} from '@/features/exam-heatmap/transport/exam-heatmap-api'
import { MistakeTriageQuickBar } from '@/features/mistake-triage/components/MistakeTriageQuickBar'
import {
  practicePrefetchQueue,
  readPrefetchedPracticeQuestion,
  useNextCardPrefetch,
} from '@/features/review/hooks/useNextCardPrefetch'
import type { PracticeQuestion } from '@/lib/practice-api'

const api = vi.hoisted(() => ({
  overlay: vi.fn(),
  sets: vi.fn(),
  material: vi.fn(),
  jump: vi.fn(),
  save: vi.fn(),
  target: vi.fn(),
}))

vi.mock('next/navigation', () => ({ useRouter: () => ({ push: api.jump }) }))
vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: (key: string) => key }) }))
vi.mock('@/lib/api', () => ({ apiFetch: api.material, apiUrl: (path: string) => path }))
vi.mock('@/lib/reader-target', () => ({ writeReaderTarget: api.target }))
vi.mock('@/features/exam-heatmap/transport/exam-heatmap-api', async original => ({
  ...(await original<typeof import('@/features/exam-heatmap/transport/exam-heatmap-api')>()),
  listExamPaperSets: api.sets,
  fetchExamHeatmapOverlay: api.overlay,
}))
vi.mock('@/features/mistake-triage/transport/mistake-triage-client', () => ({
  upsertMistakeTriage: api.save,
}))

function deferred() {
  let resolve!: (value: unknown) => void
  const promise = new Promise<unknown>(done => {
    resolve = done
  })
  return { resolve, promise }
}

const record = {
  pack_id: 'clean',
  evidence_id: 'official',
  exam_year: 2024,
  question_no: '3',
  question_type: 'fill',
  points: 5,
}
const anchor = {
  material_id: 'pdf',
  content_workspace_id: 'source',
  source_ref_id: 'user',
  page_1based: 3,
  bbox_norm: null,
  bbox_grid_1000: null,
}
const paper = {
  ...record,
  source_doc_id: 'pdf',
  evidence_id: 'user',
  filename: 'exam.pdf',
  page_1based: 3,
  points_source: 'explicit',
  mapping_confidence: 1,
  confidence_tier: 'high' as const,
  pdf_anchor: anchor,
}
function concept(id: string, points = 5): ExamKcHeatSummary {
  return {
    kc_id: id,
    unit_id: 'unit',
    kc_name: id,
    exam_weight: points ? 1 : 0,
    roi: points ? 0.7 : 0,
    quadrant: 'Q1_goldmine',
    honest_mastery: 0.3,
    heat_level: 4,
    honest_mastery_source_tier: 'self_claimed',
    fsrs_retrievability: 0.6,
    is_overconfident_cbm: false,
    official_evidence: [{ ...record, points }],
    user_evidence: [],
  }
}
function overlay(id: string, points = 5) {
  return {
    kc_heat: { [id]: concept(id, points), blank: { ...concept('blank'), official_evidence: [] } },
    quadrant_summary: {
      Q1_goldmine: 1,
      Q2_guard: 0,
      Q3_defer: 0,
      Q4_ballast: 0,
      weighted_readiness: 0,
    },
    unit_heat: {},
    mode: 'blended',
    weights: { alpha_official: 0.65, alpha_user: 0.35 },
  }
}

beforeEach(() => {
  vi.resetAllMocks()
  api.sets.mockResolvedValue({ sets: [{ set_id: 'a' }, { set_id: 'b' }] })
})
afterEach(cleanup)

describe('Exam recommendations and source pages', () => {
  it('does not promote either a zero-point record or a weighted KC without evidence', async () => {
    api.overlay.mockResolvedValue(overlay('zero', 0))
    render(<QuadrantRoiMatrix subjectId="u_calc" onStartTargeted={vi.fn()} />)
    expect(await screen.findByTestId('quadrant-roi-empty-card')).toBeTruthy()
    expect(screen.getByTestId('quadrant-empty-upload-btn')).toBeTruthy()
    expect(screen.queryByTestId(/roi-(practice-btn|kc-row)-/)).toBeNull()
  })

  it('ignores late overlays, clears the old dialog and labels official metadata as records', async () => {
    const old = deferred()
    api.overlay.mockReturnValueOnce(old.promise).mockResolvedValue(overlay('new'))
    const view = render(<QuadrantRoiMatrix subjectId="u_calc" workspaceId="w" selectedSetId="a" />)
    await waitFor(() => expect(api.overlay).toHaveBeenCalledTimes(1))
    view.rerender(<QuadrantRoiMatrix subjectId="u_calc" workspaceId="w" selectedSetId="b" />)
    const button = await screen.findByTestId('roi-provenance-btn-new')
    await act(async () => old.resolve(overlay('stale')))
    expect(screen.queryByTestId('roi-kc-row-stale')).toBeNull()
    expect(screen.queryByTestId('roi-kc-row-blank')).toBeNull()
    expect(button.textContent).toContain('examHeatmap.evidence.records')
    fireEvent.click(button)
    expect(await screen.findByText('examHeatmap.evidence.official')).toBeTruthy()
    expect(screen.queryByTestId(/exam-provenance-jump/)).toBeNull()
    view.rerender(<QuadrantRoiMatrix subjectId="u_calc" workspaceId="w2" selectedSetId="b" />)
    expect(screen.queryByRole('dialog')).toBeNull()
    await screen.findByTestId('roi-kc-row-new')
    expect(api.sets).toHaveBeenLastCalledWith(expect.anything(), 'w2')
  })

  it('guards both the set list and the overlay during track changes', async () => {
    const sets = deferred()
    const stale = deferred()
    api.sets.mockReturnValueOnce(sets.promise)
    api.overlay.mockReturnValueOnce(stale.promise).mockResolvedValue(overlay('latest'))
    render(<QuadrantRoiMatrix subjectId="u_calc" />)
    fireEvent.click(screen.getByText('M2'))
    await waitFor(() => expect(api.overlay).toHaveBeenCalledTimes(1))
    fireEvent.click(screen.getByText('M3'))
    await screen.findByTestId('roi-kc-row-latest')
    await act(async () => {
      sets.resolve({ sets: [{ set_id: 'old' }] })
      stale.resolve(overlay('stale'))
    })
    expect(api.overlay).toHaveBeenCalledTimes(2)
    expect(screen.getByTestId('roi-kc-row-latest')).toBeTruthy()
    expect(screen.queryByTestId('roi-kc-row-stale')).toBeNull()
  })

  it('checks the source workspace and opens a known page without a fabricated rectangle', async () => {
    api.material.mockResolvedValue({
      ok: true,
      json: async () => ({ material_id: 'pdf', has_raw_view: true, unit_count: 3 }),
    })
    const kc = { ...concept('k'), official_evidence: [], user_evidence: [paper] }
    render(<ExamProvenancePopover kcName="K" kcHeat={kc} onClose={vi.fn()} />)
    const btn = await screen.findByTestId('exam-provenance-jump-user')
    expect(btn.textContent).toContain('examHeatmap.evidence.open')
    expect(api.material.mock.calls[0][0]).toContain('dt_workspace=source')
    fireEvent.click(btn)
    const target = api.target.mock.calls[0][0]
    expect(target).toMatchObject({ contentWorkspaceId: 'source', page: 3, locatorOnly: true })
    expect(target.bbox).toBeUndefined()
    expect(buildExamEvidenceReaderUrl({ ...anchor, bbox_norm: [0, 0, 0, 1] })).not.toContain(
      'bbox='
    )
  })

  it.each([0, 2])(
    'does not navigate to a missing paper or past its last page (%i)',
    async count => {
      api.material.mockResolvedValue({
        ok: count > 0,
        json: async () => ({ material_id: 'pdf', has_raw_view: true, unit_count: count }),
      })
      const kc = { ...concept('k'), user_evidence: [paper] }
      render(<ExamProvenancePopover kcName="K" kcHeat={kc} onClose={vi.fn()} />)
      expect(await screen.findByText('examHeatmap.evidence.unavailable')).toBeTruthy()
      expect(screen.queryByTestId('exam-provenance-jump-user')).toBeNull()
      for (const invalid of [
        { ...anchor, material_id: '' },
        { ...anchor, page_1based: 0 },
      ]) {
        expect(openExamEvidenceInReader(invalid, api.jump)).toBe('')
        expect(buildExamEvidenceReaderUrl(invalid)).toBe('')
      }
      expect(api.target).not.toHaveBeenCalled()
      expect(api.jump).not.toHaveBeenCalled()
    }
  )
})

describe('Per-workspace review state', () => {
  it('resets saving on a new question and on the same id in a different workspace', async () => {
    const old = deferred()
    const second = deferred()
    api.save
      .mockReturnValueOnce(old.promise)
      .mockReturnValueOnce(second.promise)
      .mockResolvedValue({})
    const receipt = vi.fn()
    const bar = (entryId: number, workspaceId: string) => (
      <MistakeTriageQuickBar
        entryId={entryId}
        workspaceId={workspaceId}
        initialReasonDim="calculation_slip"
        initialNoteShort="review"
        onSynced={receipt}
      />
    )
    const view = render(bar(1, 'a'))
    const save = () => screen.getByTestId('triage-save-note-btn') as HTMLButtonElement
    fireEvent.click(save())
    expect(save().disabled).toBe(true)
    view.rerender(bar(2, 'a'))
    expect(api.save.mock.calls[0][2].signal.aborted).toBe(true)
    expect(save().disabled).toBe(false)
    fireEvent.click(save())
    view.rerender(bar(2, 'b'))
    expect(api.save.mock.calls[1][2].signal.aborted).toBe(true)
    expect(save().disabled).toBe(false)
    await act(async () => {
      old.resolve({})
      second.resolve({})
    })
    expect(receipt).not.toHaveBeenCalled()
    fireEvent.click(save())
    await waitFor(() => expect(receipt).toHaveBeenCalledTimes(1))
    expect(api.save.mock.calls[2][2].workspaceId).toBe('b')
  })

  it('prefetches same-number cards by source and skips unknown and duplicate references', async () => {
    const row = { kind: 'practice', id: '1823' }
    const queue = practicePrefetchQueue(
      [
        row,
        { ...row, content_workspace_id: 'left' },
        { ...row, content_workspace_id: 'left' },
        { ...row, content_workspace_id: 'right' },
      ],
      '*'
    )
    expect(queue.ids).toEqual([1823, 1823])
    const fetcher = vi.fn(
      async (id: number, source?: string) =>
        ({ entry: { id, question: source } }) as unknown as PracticeQuestion
    )
    renderHook(() =>
      useNextCardPrefetch({
        queueIds: queue.ids,
        resolveWorkspaceId: (_, index) => queue.workspaces[index],
        currentIndex: -1,
        includeAppeals: false,
        prefetchQuestion: fetcher,
      })
    )
    await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(2))
    for (const source of ['left', 'right']) {
      expect(readPrefetchedPracticeQuestion(1823, source)?.entry.question).toBe(source)
    }
    expect(readPrefetchedPracticeQuestion(1823)).toBeFalsy()
  })
})
