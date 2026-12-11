import { render } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import ReadingProgressLine from '@/components/reading/ReadingProgressLine'

it('applies the reduced-motion preference before the first scroll', () => {
  vi.stubGlobal('matchMedia', () => ({ matches: true }))
  try {
    const { container, unmount } = render(<ReadingProgressLine />)
    expect(container.querySelector('[aria-hidden] > div')).toHaveStyle({ transition: 'none' })
    unmount()
  } finally {
    vi.unstubAllGlobals()
  }
})
