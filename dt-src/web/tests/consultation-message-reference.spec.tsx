import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { UserMessage } from '@/features/chat/messages/ChatMessageList'
import { initI18n } from '@/i18n/init'

initI18n('en')
vi.mock('@/hooks/useConnectedAgentKinds', () => ({ useConnectedAgentKinds: () => ({ Codex: 'codex' }) }))
afterEach(cleanup)

it.each([
  ['consult_partner_id', 'partner-1', 'Ask partner', 'partner-1'],
  ['partner_discussion_group_id', 'group-1', 'Organize partner discussion', 'group-1'],
])('renders the selected %s underneath a sent message', async (key, id, kind, name) => {
  render(<UserMessage index={0} msg={{
    id: 1, role: 'user', content: 'What is an agent?',
    requestSnapshot: {
      content: 'What is an agent?', enabledTools: [], knowledgeBases: [], language: 'en',
      config: { [key]: id },
    },
  }} />)
  expect(await screen.findByText(kind, {}, { timeout: 5000 })).toBeVisible()
  expect(await screen.findByText(name, {}, { timeout: 5000 })).toBeVisible()
})

it('keeps an imported knowledge source visible in the reference tree', async () => {
  render(<UserMessage index={0} msg={{
    role: 'user', content: 'Check this', requestSnapshot: {
      content: 'Check this', enabledTools: [], knowledgeBases: ['Codex'], language: 'en',
    },
  }} />)
  expect(await screen.findByText('Knowledge', {}, { timeout: 5000 })).toBeVisible()
  expect(screen.getByText('Codex')).toBeVisible()
})

it('does not add consultation references to an ordinary message', () => {
  render(<UserMessage index={0} msg={{ role: 'user', content: 'Hello' }} />)
  expect(screen.queryByText('Ask partner')).toBeNull()
  expect(screen.queryByText('Organize partner discussion')).toBeNull()
})
