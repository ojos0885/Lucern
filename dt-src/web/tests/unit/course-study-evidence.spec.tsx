import { fireEvent, render, screen } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { References } from '@/features/course-study/References'
import type { Citation, Material } from '@/features/course-study/api'

vi.mock('react-i18next', () => ({
  useTranslation: () => ({ t: (key: string) => key, i18n: { language: 'en' } }),
}))
const file: Material = {
  material_id: 'signals',
  revision: 3,
  title: '采样',
  role: 'lecture',
  status: 'ready',
  unit: 'page',
  unit_count: 80,
  format: 'pdf',
}
const quote: Citation = {
  material_id: file.material_id,
  title: file.title,
  revision: file.revision,
  role: file.role,
  offset: 367,
  locator: 33,
  quote: String.raw`折回后的频率是 $|9-8|=1$ Hz。`,
}

it('renders quoted math on first paint and returns the exact passage offset', () => {
  const jump = vi.fn()
  const { container, rerender } = render(
    <References entries={[quote]} materials={[file]} onJump={jump} />
  )
  expect(container.querySelector('blockquote .katex')).toBeTruthy()
  expect(container.querySelector('blockquote')?.textContent).not.toContain('$')
  fireEvent.click(screen.getByRole('button'))
  expect(jump).toHaveBeenCalledWith(quote)
  const longer = {
    ...quote,
    quote: 'Given the following conditions. '.repeat(8) + String.raw`$$\frac{1}{f_s}$$`,
  }
  rerender(<References entries={[longer]} materials={[file]} onJump={jump} />)
  const control = screen.getByText('study.showQuote')
  expect(control.closest('summary')?.querySelector('button')).toBeNull()
  fireEvent.click(control)
  expect(container.querySelector('details[open] blockquote .katex-display')).toBeTruthy()
  rerender(
    <References entries={[longer]} materials={[{ ...file, status: 'unavailable' }]} onJump={jump} />
  )
  expect(container.querySelector('blockquote')).toBeNull()
  expect(container.textContent).not.toContain(file.title)
})
