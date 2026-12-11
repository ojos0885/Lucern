import { fireEvent, render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { learningHistory, learningLibrary, type LearningSources } from '@/lib/learning-dashboard'
import { LearningSupportPanel } from '@/components/learning/LearningSupportPanel'
import { LearningCard } from '@/components/learning/LearningCard'

const { apiRequestMock, createReadingWorkspaceMock } = vi.hoisted(() => ({
  apiRequestMock: vi.fn(),
  createReadingWorkspaceMock: vi.fn(),
}))

vi.mock('@/shared/api/typed-client', () => ({
  apiRequest: (...args: unknown[]) => apiRequestMock(...args),
}))

vi.mock('@/lib/reading-workspace-api', () => ({
  createReadingWorkspace: (...args: unknown[]) => createReadingWorkspaceMock(...args),
}))

import { openOrReuseReadingWorkspace } from '@/lib/reading-workspace-reuse'

beforeEach(() => {
  apiRequestMock.mockReset()
  createReadingWorkspaceMock.mockReset()
})

it('keeps retained materials out of empty history and dates study by saved progress', () => {
  const sources = { books: [], mastery: [], practice: [], watching: [], reading: [
    { workspace_id: 'import-only', title: 'Retained textbook', updated_at: 900, created_at: 900, tabs: [] },
    { workspace_id: 'studied', title: 'Saved lesson', updated_at: 800, created_at: 800, last_studied_at: 1200, tabs: [] },
  ] } as unknown as LearningSources
  expect(learningLibrary(sources)).toHaveLength(2)
  expect(learningHistory(sources).map(row => [row.title, row.updatedAt])).toEqual([['Saved lesson', 1200]])
  sources.reading[1].last_studied_at = 0
  expect(learningHistory(sources)).toEqual([])
  expect(learningLibrary(sources)).toHaveLength(2)
})

it('defers optional panels until requested and retains their content on reopening', async () => {
  render(<LearningSupportPanel title="Review"><input aria-label="Answer" /></LearningSupportPanel>)
  expect(screen.queryByLabelText('Answer')).not.toBeInTheDocument()
  const details = screen.getByText('Review').closest('details')!
  details.open = true; fireEvent(details, new Event('toggle'))
  const input = await screen.findByLabelText('Answer')
  fireEvent.change(input, {target: {value: 'saved draft'}})
  details.open = false; fireEvent(details, new Event('toggle'))
  details.open = true; fireEvent(details, new Event('toggle'))
  expect(screen.getByLabelText('Answer')).toHaveValue('saved draft')
})

function makeWorkspace(overrides: Record<string, unknown>) {
  return {
    workspace_id: 'rw_default',
    title: 'Untitled',
    description: '',
    active_material_id: null,
    created_at: 100,
    updated_at: 100,
    last_studied_at: 0,
    tabs: [],
    ...overrides,
  }
}

describe('learning history deduplication and disambiguation', () => {
  it('merges duplicate reading workspaces sharing material and normalized title while keeping separate courses', () => {
    const sharedTab = {
      material: {
        material_id: 'mat-prob',
        content_id: 'sha-prob',
        filename: '概率论与数理统计(浙大四版).pdf',
        title: '概率论与数理统计(浙大四版).pdf',
      },
      tab_order: 0,
      pinned: false,
      opened: true,
      added_at: 100,
    }
    const sources = {
      books: [],
      mastery: [],
      practice: [],
      watching: [],
      reading: [
        makeWorkspace({
          workspace_id: 'rw_1',
          title: '概率论与数理统计(浙大四版).pdf',
          updated_at: 200,
          last_studied_at: 500,
          active_material_id: 'mat-prob',
          tabs: [sharedTab],
        }),
        makeWorkspace({
          workspace_id: 'rw_2',
          title: '概率论与数理统计(浙大四版)',
          updated_at: 150,
          last_studied_at: 500,
          tabs: [sharedTab],
        }),
        makeWorkspace({
          workspace_id: 'rw_3',
          title: '概率论与数理统计(浙大四版).PDF',
          updated_at: 120,
          last_studied_at: 500,
          tabs: [sharedTab],
        }),
        makeWorkspace({
          workspace_id: 'rw_sep',
          title: 'Separate course',
          updated_at: 180,
          last_studied_at: 400,
          active_material_id: 'mat-prob',
          tabs: [sharedTab],
        }),
      ],
    } as unknown as LearningSources

    const library = learningLibrary(sources)
    expect(library.map(item => [item.key, item.title, item.subtitleDetail])).toEqual([
      ['reading::rw_1', '概率论与数理统计(浙大四版).pdf', undefined],
      ['reading::rw_sep', 'Separate course', '概率论与数理统计(浙大四版).pdf'],
    ])

    const history = learningHistory(sources)
    expect(history.map(item => [item.key, item.updatedAt])).toEqual([
      ['reading::rw_1', 500],
      ['reading::rw_sep', 400],
    ])
  })

  it('preserves cross-workspace items and disambiguates genuinely distinct colliding titles', () => {
    const sources = {
      books: [],
      mastery: [],
      practice: [],
      watching: [],
      reading: [
        makeWorkspace({
          workspace_id: 'rw_general',
          title: 'Linear Algebra',
          content_workspace_id: '',
          content_workspace_name: '',
          updated_at: 200,
          last_studied_at: 200,
          active_material_id: 'm1',
          tabs: [{ material: { material_id: 'm1', content_id: 'c1', title: 'Linear Algebra.pdf' } }],
        }),
        makeWorkspace({
          workspace_id: 'rw_phys',
          title: 'Linear Algebra',
          content_workspace_id: 'ws_phys',
          content_workspace_name: 'Physics',
          updated_at: 300,
          last_studied_at: 300,
          active_material_id: 'm1',
          tabs: [{ material: { material_id: 'm1', content_id: 'c1', title: 'Linear Algebra.pdf' } }],
        }),
      ],
    } as unknown as LearningSources

    const history = learningHistory(sources)
    expect(history).toHaveLength(2)
    expect(history.map(item => item.subtitleDetail)).toEqual([
      'Physics · Linear Algebra.pdf',
      'Linear Algebra.pdf',
    ])

    render(
      <LearningCard
        href={history[0].href}
        title={history[0].title}
        subtitle={`Immersive Reading · ${history[0].subtitleDetail}`}
        icon={<span />}
      />,
    )
    expect(screen.getByText('Immersive Reading · Physics · Linear Algebra.pdf')).toBeInTheDocument()
  })

  it('reuses matching reading workspace and activates tab instead of creating duplicates', async () => {
    apiRequestMock
      .mockResolvedValueOnce({
        workspaces: [
          makeWorkspace({
            workspace_id: 'rw_multi',
            active_material_id: 'mat-other',
            last_studied_at: 900,
            updated_at: 900,
            tabs: [
              { material: { material_id: 'mat-other' } },
              { material: { material_id: 'mat-1' } },
            ],
          }),
          makeWorkspace({
            workspace_id: 'rw_single',
            active_material_id: 'mat-other',
            last_studied_at: 100,
            updated_at: 100,
            tabs: [{ material: { material_id: 'mat-1' } }],
          }),
        ],
      })
      .mockResolvedValueOnce({
        workspace: makeWorkspace({
          workspace_id: 'rw_single',
          active_material_id: 'mat-1',
          tabs: [{ material: { material_id: 'mat-1' } }],
        }),
      })

    const reused = await openOrReuseReadingWorkspace(
      { title: 'Book', material_ids: ['mat-1'] },
      'ws_a',
    )

    expect(reused.workspace_id).toBe('rw_single')
    expect(createReadingWorkspaceMock).not.toHaveBeenCalled()
    expect(apiRequestMock).toHaveBeenNthCalledWith(1, 'get', '/api/reading/workspaces', {
      query: { navigation: true },
      workspaceId: 'ws_a',
      cache: 'no-store',
      signal: undefined,
    })
    expect(apiRequestMock).toHaveBeenNthCalledWith(
      2,
      'put',
      '/api/reading/workspaces/{workspace_id}/materials/{material_id}/active',
      {
        path: { workspace_id: 'rw_single', material_id: 'mat-1' },
        workspaceId: 'ws_a',
        cache: 'no-store',
        signal: undefined,
      },
    )
  })

  it('creates a new reading workspace only when no matching workspace exists in scope', async () => {
    apiRequestMock.mockResolvedValueOnce({ workspaces: [] })
    createReadingWorkspaceMock.mockResolvedValueOnce(
      makeWorkspace({ workspace_id: 'rw_new', active_material_id: 'mat-9' }),
    )

    const created = await openOrReuseReadingWorkspace(
      { title: 'Fresh Book', material_ids: ['mat-9'] },
      'ws_b',
    )

    expect(created.workspace_id).toBe('rw_new')
    expect(createReadingWorkspaceMock).toHaveBeenCalledWith(
      { title: 'Fresh Book', material_ids: ['mat-9'] },
      'ws_b',
      undefined,
    )
  })
})
