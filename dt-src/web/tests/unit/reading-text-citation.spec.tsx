import { afterEach, expect, it, vi } from 'vitest'
import { render } from '@testing-library/react'
import { InlineMathText } from '@/shared/ui/InlineMathText'
import { reflowQuoteRange, markReflowQuote } from '@/lib/reading-text-citation'

afterEach(() => vi.unstubAllGlobals())

it('marks the cited occurrence across inline formatting using Unicode code point offsets', () => {
  const text = '𠀀 先做。随后先做。'
  const { container } = render(
    <article>
      𠀀 先做。随后<strong>先</strong>做。
    </article>
  )
  expect(reflowQuoteRange(container, text, '先做。')).toBeNull()
  const second = reflowQuoteRange(container, text, '先做。', 7)
  expect(second?.toString()).toBe('先做。')
  expect(second?.startContainer.parentElement?.tagName).toBe('STRONG')
  expect(reflowQuoteRange(container, text, '先做。', 8)).toBeNull()
})

it('does not soften missing math signs, an omitted condition or a partial match', () => {
  const text = 'Only when x > 0, y = −2x.'
  const { container } = render(<p>{text}</p>)
  expect(reflowQuoteRange(container, text, 'y = 2x.')).toBeNull()
  expect(reflowQuoteRange(container, text, 'Only when x > 0, y = −2x + 1.')).toBeNull()
  expect(reflowQuoteRange(container, text, 'x > 0')?.toString()).toBe('x > 0')
})

it('anchors inline TeX to the visible formula without counting accessibility spans twice', () => {
  const text = String.raw`取 $t_n=n/f_s$，令 $n$ 为整数。`
  const { container } = render(<InlineMathText text={text} />)
  const range = reflowQuoteRange(container, text, '$t_n=n/f_s$，令 $n$', 2)
  expect(range?.cloneContents().querySelectorAll('.katex')).toHaveLength(2)
  expect(reflowQuoteRange(container, text, '$t_n=n f_s$')).toBeNull()
  expect(reflowQuoteRange(container, text, 't_n')).toBeNull()
})

it('keeps sibling readers marked and removes exactly the owned ranges on cleanup', () => {
  const highlights = new Map<string, Set<Range>>()
  vi.stubGlobal('CSS', { highlights })
  vi.stubGlobal('Highlight', Set)
  const { container } = render(<p>甲乙丙丁</p>)
  const a = reflowQuoteRange(container, '甲乙丙丁', '甲乙')!
  const b = reflowQuoteRange(container, '甲乙丙丁', '丙丁')!
  const end = markReflowQuote(a),
    second = markReflowQuote(b)
  expect(highlights.get('dt-reader-flash')?.size).toBe(2)
  second?.()
  expect(highlights.get('dt-reader-flash')?.has(a)).toBe(true)
  end?.()
  expect(highlights.size).toBe(0)
  expect(container.querySelector('p')?.childElementCount).toBe(0)
})
