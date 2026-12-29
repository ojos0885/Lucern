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

it('coalesces resize and scroll, replaces the content and skips writes for an unchanged ratio', () => {
  vi.useFakeTimers()
  let resize!: () => void
  const observe = vi.fn()
  const disconnect = vi.fn()
  vi.stubGlobal('ResizeObserver', class {
    constructor(callback: () => void) { resize = callback }
    observe = observe
    disconnect = disconnect
  })
  const scroller = document.createElement('div')
  scroller.className = 'dt-reader-scroll'
  scroller.append(document.createElement('article'))
  document.body.append(scroller)
  let height = 400
  const readHeight = vi.fn(() => height)
  Object.defineProperties(scroller, {
    clientHeight: { value: 200 },
    scrollHeight: { get: readHeight },
  })
  scroller.scrollTop = 100
  const { container, unmount } = render(<ReadingProgressLine />)
  const bar = container.querySelector<HTMLElement>('[aria-hidden] > div')!
  try {
    vi.advanceTimersToNextFrame()
    expect(bar.style.transform).toBe('scaleX(0.5)')
    readHeight.mockClear()
    const next = document.createElement('article')
    scroller.replaceChildren(next)
    height = 600
    resize()
    scroller.dispatchEvent(new Event('scroll'))
    resize()
    expect(readHeight).not.toHaveBeenCalled()
    vi.advanceTimersToNextFrame()
    expect(readHeight).toHaveBeenCalledOnce()
    expect(observe).toHaveBeenCalledWith(next)
    expect(bar.style.transform).toBe('scaleX(0.25)')
    const changes = new MutationObserver(() => {})
    changes.observe(bar, { attributes: true })
    resize()
    vi.advanceTimersToNextFrame()
    expect(changes.takeRecords()).toHaveLength(0)
    changes.disconnect()
    resize()
  } finally {
    unmount()
    scroller.remove()
    vi.useRealTimers()
    vi.unstubAllGlobals()
  }
  expect(disconnect).toHaveBeenCalled()
})
