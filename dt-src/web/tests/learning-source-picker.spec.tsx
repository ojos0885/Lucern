import { useState } from 'react'
import { fireEvent, render, screen } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { SourcesStep } from '@/components/space/learning/TopicWizardSteps'
import type { SourceCandidate, SourceLibrary } from '@/hooks/useTopicSourceLibrary'
import { initI18n } from '@/i18n/init'

vi.mock('next/navigation', () => ({
  useSearchParams: () => new URLSearchParams(),
  useRouter: () => ({}),
  usePathname: () => '/learning/books',
}))
initI18n('en')
const source = (workspace: string, label: string): SourceCandidate => ({
  key: `${workspace}:notebook:1`,
  kind: 'notebook',
  sourceId: '1',
  label,
  detail: '',
  available: true,
  content_workspace_id: workspace,
  content_workspace_name: workspace || 'Default workspace',
})
const library: SourceLibrary = {
  books: [],
  notebooks: [source('', 'Original notebook'), source('Research', 'Research notebook')],
  knowledgeBases: [],
  chats: [],
  questionSets: [],
  drafts: [],
  failures: [],
}
function Picker() {
  const [selected, setSelected] = useState(new Set<string>())
  return (
    <SourcesStep
      library={library}
      loading={false}
      selected={selected}
      onToggle={key => setSelected(previous => new Set([...previous, key]))}
      childLists={{}}
      onExpand={vi.fn()}
    />
  )
}
it('preserves chosen sources while searching', () => {
  window.history.replaceState({}, '', '/learning/books?dt_workspace=destination')
  render(<Picker />)
  expect(screen.queryByLabelText('Filter by workspace')).toBeNull()
  fireEvent.click(screen.getByRole('tab', { name: /Favorites/ }))
  fireEvent.click(screen.getByRole('button', { name: /Original notebook/ }))
  fireEvent.click(screen.getByRole('button', { name: /Research notebook/ }))
  expect(screen.getByText('2 selected')).toBeInTheDocument()
  fireEvent.change(screen.getByLabelText('Search materials'), { target: { value: 'Original' } })
  expect(screen.queryByRole('button', { name: /Research notebook/ })).not.toBeInTheDocument()
  expect(screen.getByRole('button', { name: /Original notebook/ })).toHaveAttribute(
    'aria-pressed',
    'true'
  )
  expect(window.location.search).toBe('?dt_workspace=destination')
})
