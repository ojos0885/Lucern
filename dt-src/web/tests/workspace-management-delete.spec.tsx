import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import WorkspaceSettingsSection from '@/features/settings/sections/WorkspaceSettingsSection'
import { WorkspaceChoiceList } from '@/components/sidebar/WorkspaceMenu'
import type { ChatWorkspaceRegistration, WorkspaceCatalog } from '@/lib/workspaces-api'

const fixtures = vi.hoisted(() => ({
  catalog: vi.fn<() => Promise<WorkspaceCatalog>>(),
  saveWorkspace: vi.fn(),
  deleteWorkspace: vi.fn(),
  batchDeleteWorkspaces: vi.fn(),
  batchArchiveWorkspaces: vi.fn(),
  migrateWorkspace: vi.fn(),
  choices: [] as Array<{ workspace_id: string; display_name: string }>,
  choose: vi.fn(),
}))

vi.mock('@/lib/workspaces-api', () => ({
  inheritedWorkspaceResources: () => ({ skills: null, mcp: null, knowledge_bases: null }),
  getWorkspaceResources: async () => ({ skills: [], mcp: [], knowledge_bases: [] }),
  getWorkspaceCatalog: fixtures.catalog,
  saveWorkspace: fixtures.saveWorkspace,
  deleteWorkspace: fixtures.deleteWorkspace,
  batchDeleteWorkspaces: fixtures.batchDeleteWorkspaces,
  batchArchiveWorkspaces: fixtures.batchArchiveWorkspaces,
  migrateWorkspace: fixtures.migrateWorkspace,
  getSystemWorkspaceSnapshot: vi.fn(),
  workspaceChatHref: (id: string) => `/chat?dt_workspace=${id}`,
}))

vi.mock('@/components/workspaces/useWorkspaceChoices', () => ({
  useWorkspaceChoices: () => ({
    active: '',
    currentName: 'General workspace',
    choices: fixtures.choices,
    choose: fixtures.choose,
  }),
}))

vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (key: string, params?: Record<string, string | number>) => {
      if (!params) return key
      return Object.entries(params).reduce(
        (acc, [paramKey, value]) => acc.replaceAll(`{{${paramKey}}}`, String(value)),
        key
      )
    },
    i18n: { language: 'en' },
  }),
}))

const baseRows: ChatWorkspaceRegistration[] = [
  {
    workspace_id: 'system',
    kind: 'system',
    follows_root: true,
    display_name: 'System workspace',
    path: '/root/system',
    archived: false,
    created_at: '2026-10-01T00:00:00Z',
    status: 'ready',
    error: '',
  },
  {
    workspace_id: 'general',
    kind: 'general',
    follows_root: true,
    display_name: 'General workspace',
    path: '/root/general',
    archived: false,
    created_at: '2026-10-01T00:00:00Z',
    status: 'ready',
    error: '',
  },
  {
    workspace_id: 'ws_rag_1',
    kind: 'workspace',
    follows_root: true,
    display_name: 'Deploy Check RAG A12',
    path: '/root/ws_rag_1',
    archived: false,
    created_at: '2026-10-30T00:00:00Z',
    status: 'ready',
    error: '',
  },
  {
    workspace_id: 'ws_rag_2',
    kind: 'workspace',
    follows_root: true,
    display_name: 'Deploy Check RAG B04',
    path: '/root/ws_rag_2',
    archived: true,
    created_at: '2026-10-30T01:00:00Z',
    status: 'ready',
    error: '',
  },
  {
    workspace_id: 'ws_external',
    kind: 'workspace',
    follows_root: false,
    display_name: 'External Research Folder',
    path: '/Users/demo/research',
    archived: false,
    created_at: '2026-11-01T00:00:00Z',
    status: 'ready',
    error: '',
  },
]

describe('Workspace management permanent delete & batch cleanup', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    let currentRows = [...baseRows]
    fixtures.catalog.mockImplementation(async () => ({
      root: '/root',
      workspaces: currentRows,
    }))
    fixtures.deleteWorkspace.mockImplementation(async (workspaceId: string) => {
      currentRows = currentRows.filter(row => row.workspace_id !== workspaceId)
      return { workspace_id: workspaceId, deleted: true, files_deleted: true }
    })
    fixtures.batchDeleteWorkspaces.mockImplementation(async (workspaceIds: string[]) => {
      const removed = new Set(workspaceIds)
      currentRows = currentRows.filter(row => !removed.has(row.workspace_id))
      return { succeeded: workspaceIds, failed: [] }
    })
    fixtures.batchArchiveWorkspaces.mockResolvedValue({ succeeded: [], failed: [] })
  })

  afterEach(() => {
    cleanup()
  })

  it('deletes a single managed workspace with optional disk cleanup and protects built-ins and external folders', async () => {
    render(<WorkspaceSettingsSection />)
    await screen.findByText('Deploy Check RAG A12')

    const builtInSystem = screen.getByRole('article', { name: 'System workspace' })
    expect(within(builtInSystem).queryByRole('button', { name: 'Delete workspace' })).toBeNull()
    expect(within(builtInSystem).queryByRole('checkbox')).toBeNull()

    const builtInGeneral = screen.getByRole('article', { name: 'Default workspace' })
    expect(within(builtInGeneral).queryByRole('button', { name: 'Delete workspace' })).toBeNull()

    const externalRow = screen.getByRole('article', { name: 'External Research Folder' })
    fireEvent.click(within(externalRow).getByRole('button', { name: 'Delete workspace' }))
    expect(
      within(externalRow).getByText(
        'This workspace uses a custom folder outside the managed root. Its files on disk will not be deleted.'
      )
    ).toBeTruthy()
    expect(
      within(externalRow).queryByLabelText(/Also delete the managed workspace folder on disk/i)
    ).toBeNull()
    fireEvent.click(within(externalRow).getByRole('button', { name: 'Cancel' }))

    const managedRow = screen.getByRole('article', { name: 'Deploy Check RAG A12' })
    fireEvent.click(within(managedRow).getByRole('button', { name: 'Delete workspace' }))
    const deleteDiskCheckbox = within(managedRow).getByLabelText(
      /Also delete the managed workspace folder on disk/i
    )
    fireEvent.click(deleteDiskCheckbox)
    fireEvent.click(within(managedRow).getByRole('button', { name: 'Delete permanently' }))

    await waitFor(() => {
      expect(fixtures.deleteWorkspace).toHaveBeenCalledWith('ws_rag_1', { deleteFiles: true })
    })
    await waitFor(() => {
      expect(screen.queryByRole('article', { name: 'Deploy Check RAG A12' })).toBeNull()
    })
  })

  it('filters workspaces by search query, selects all filtered items, and batch deletes them', async () => {
    render(<WorkspaceSettingsSection />)
    await screen.findByText('Deploy Check RAG A12')

    const searchInput = screen.getByPlaceholderText('Search workspaces…')
    fireEvent.change(searchInput, { target: { value: 'RAG' } })

    expect(screen.getByRole('article', { name: 'Deploy Check RAG A12' })).toBeTruthy()
    expect(screen.getByRole('article', { name: 'Deploy Check RAG B04' })).toBeTruthy()
    expect(screen.queryByRole('article', { name: 'External Research Folder' })).toBeNull()

    fireEvent.click(screen.getByLabelText('Select all'))
    expect(screen.getByText('2 selected')).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: 'Delete selected (2)' }))
    const batchRegion = screen.getByRole('region', { name: 'Delete selected (2)' })
    fireEvent.click(within(batchRegion).getByLabelText(/Also delete managed workspace folders on disk/i))
    fireEvent.click(within(batchRegion).getByRole('button', { name: 'Delete 2 workspaces' }))

    await waitFor(() => {
      expect(fixtures.batchDeleteWorkspaces).toHaveBeenCalledWith(['ws_rag_1', 'ws_rag_2'], {
        deleteFiles: true,
      })
    })
    await waitFor(() => {
      expect(screen.getByText('Deleted 2 workspaces.')).toBeTruthy()
    })
  })

  it('renders WorkspaceChoiceList inside a bounded scrollable container with pinned manage link', () => {
    fixtures.choices = [
      { workspace_id: '', display_name: 'General workspace' },
      ...Array.from({ length: 16 }, (_, idx) => ({
        workspace_id: `ws_${idx + 1}`,
        display_name: `Test Workspace ${idx + 1}`,
      })),
    ]

    const { container } = render(<WorkspaceChoiceList />)
    const scrollBox = container.querySelector('[data-workspace-choice-scroll="true"]')
    expect(scrollBox).not.toBeNull()
    expect(scrollBox?.className).toContain('overflow-y-auto')
    expect(scrollBox?.querySelectorAll('[role="menuitem"]').length).toBe(17)

    const manageLink = screen.getByRole('menuitem', { name: 'Manage workspaces' })
    expect(scrollBox?.contains(manageLink)).toBe(false)
  })
})
