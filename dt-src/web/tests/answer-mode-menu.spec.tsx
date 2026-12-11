import { fireEvent, render, screen } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import AnswerModeMenu from '@/components/chat/home/AnswerModeMenu'

vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: (key: string) => key, i18n: { language: "en" } }) }))
vi.mock('@/lib/personas-api', () => ({ listPersonas: async () => [] }))
vi.mock('next/link', () => ({
  default: ({ href, children, ...props }: { href: string; children: React.ReactNode }) => (
    <a href={href} {...props}>
      {children}
    </a>
  ),
}))

it('restores the default response style in the composer', () => {
  const onChange = vi.fn()
  render(<AnswerModeMenu placement="down" persona={{ value: 'teacher', onChange }} />)
  fireEvent.click(screen.getByRole('button', { name: /Preferences/ }))
  fireEvent.click(screen.getByRole('option', { name: /Default/ }))
  expect(onChange).toHaveBeenCalledWith('')
})
