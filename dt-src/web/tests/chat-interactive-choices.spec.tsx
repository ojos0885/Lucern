import fs from 'node:fs'
import path from 'node:path'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { ensureLanguage, initI18n } from '@/i18n/init'
import ChatChoiceBar from '@/components/common/ChatChoiceBar'
import { extractInteractivePrompt } from '@/lib/chat-interactive-choices'

initI18n('zh')

beforeEach(() => {
  localStorage.clear()
})

afterEach(() => {
  cleanup()
})

const SCREENSHOT_SAMPLE = `> [!KEY] 核心结论
> 先别急着算——破绽只有一处。

题（30 秒）：求 $f(x) = \\frac{x^2 + 1}{x + 1}$ 在全体实数上的最小值。

1. 设 $y = f(x)$，交叉相乘整理。
2. 因 $x$ 为实数，判别式须非负。
3. 又 $x^2 + 1 > 0$；当 $x > -1$ 时分母大于零。
4. 合并得值域下界，故最小值为 $y_{\\min}$。

**选项：哪一步是破绽？**
- **A.** 步骤 1：交叉相乘不合法
- **B.** 步骤 2：判别式条件写错
- **C.** 步骤 3：换了论域
- **D.** 步骤 4：由下界直接说“最小值”
`

it('extracts A/B/C/D options from mixed numbered steps + choice list without false step matches', () => {
  const spec = extractInteractivePrompt(SCREENSHOT_SAMPLE)
  expect(spec).not.toBeNull()
  expect(spec?.kind).toBe('options')
  expect(spec?.multiple).toBe(false)
  expect(spec?.items.map((x) => x.key)).toEqual(['A', 'B', 'C', 'D'])
  expect(spec?.items[2].text).toContain('换了论域')
})

it('renders clickable choice buttons, supports fill-reasoning and instant send toggle', () => {
  const onSend = vi.fn()
  const onFillInput = vi.fn()
  render(<ChatChoiceBar content={SCREENSHOT_SAMPLE} active onSend={onSend} onFillInput={onFillInput} />)

  const optionC = screen.getByRole('button', { name: /C\s*步骤 3：换了论域/ })
  fireEvent.click(optionC)
  expect(optionC).toHaveAttribute('aria-pressed', 'true')

  fireEvent.click(screen.getByRole('button', { name: /Add reasoning|填入理由再发/ }))
  expect(onFillInput).toHaveBeenCalledWith(expect.stringContaining('C'))

  fireEvent.click(screen.getByRole('button', { name: /Send choice \(C\)|发送选择 \(C\)/ }))
  expect(onSend).toHaveBeenCalledWith(expect.stringContaining('C'))
})

it.each([['en', ', '], ['zh', '，']] as const)('uses %s punctuation for editable reasoning', async (language, separator) => {
  initI18n(language)
  await ensureLanguage(language)
  const fill = vi.fn()
  render(<ChatChoiceBar content={SCREENSHOT_SAMPLE} onFillInput={fill} onSend={vi.fn()} />)
  fireEvent.click(screen.getByRole('button', { name: /B\s*步骤 2/ }))
  fireEvent.click(screen.getByRole('button', { name: /Add reasoning|填入理由再发/ }))
  expect(fill.mock.calls[0][0].endsWith(separator)).toBe(true)
})

it('renders the math in an option but keeps the original choice in the editable reply', async () => {
  const onFillInput = vi.fn()
  const { container } = render(<ChatChoiceBar content={'Which expression?\nA. Square $x^2$\nB. Cube $x^3$'} onFillInput={onFillInput} onSend={vi.fn()} />)
  await waitFor(() => expect(container.querySelectorAll('button .katex')).toHaveLength(2), { timeout: 5000 })
  const option = container.querySelector('.katex')!.closest('button')!
  expect(option).toHaveTextContent('Square')
  fireEvent.click(option)
  fireEvent.click(screen.getByText(/Add reasoning|填入理由再发/))
  expect(onFillInput).toHaveBeenCalledWith(expect.stringContaining('A'))
})

it('keeps image descriptions readable without fetching images in choice labels', async () => {
  const { container } = render(<ChatChoiceBar content={'Which diagram?\nA. ![Graph](https://example.invalid/plot.png)\nB. Table'} onSend={vi.fn()} />)
  await waitFor(() => expect(screen.getByRole('button', { name: /A\s*Graph/ })).toBeInTheDocument())
  expect(container.querySelector('img')).toBeNull()
})

it('supports instant-send toggle, multi-select mode, step_fault extraction, and verdict checks', () => {
  const onSend = vi.fn()
  render(<ChatChoiceBar content={SCREENSHOT_SAMPLE} active onSend={onSend} />)

  fireEvent.click(screen.getByRole('checkbox', { name: /Instant send on click|点选即发/ }))
  fireEvent.click(screen.getByRole('button', { name: /B\s*步骤 2：判别式条件写错/ }))
  expect(onSend).toHaveBeenCalledWith(expect.stringContaining('B'))

  const stepOnly = extractInteractivePrompt(
    '推导过程：\n1. 两边同除以 x。\n2. 得到 x = 1。\n3. 所以原方程只有一解。\n请问哪一步有漏解风险？',
  )
  expect(stepOnly?.kind).toBe('step_fault')
  expect(stepOnly?.items.map((x) => x.key)).toEqual(['1', '2', '3'])

  const verdictOnly = extractInteractivePrompt(
    '如果 $f$ 在闭区间连续，就一定处处可导。\n这个说法成立吗？',
  )
  expect(verdictOnly?.kind).toBe('verdict')
  expect(verdictOnly?.items.map((x) => x.key)).toEqual(['valid', 'flawed'])
})

it('removes horizontal scrollbar rule from inline .katex formulas and keeps search label nowrap', () => {
  const typoCss = fs.readFileSync(path.resolve(process.cwd(), 'app/learning-typography.css'), 'utf8')
  expect(typoCss).toMatch(/\.md-renderer\[data-md-variant\]\s+\.katex\s*\{[^}]*overflow:\s*visible;/)
  expect(typoCss).not.toMatch(/\.md-renderer\[data-md-variant\]\s+\.katex\s*\{[^}]*overflow-x:\s*auto;/)

  const inline = typoCss.match(/\.md-renderer\[data-md-variant\]\s+\.katex:not\(\.katex-display > \.katex\)\s*\{([^}]*)\}/)?.[1]
  expect(inline).toContain('display: inline-block;')
  expect(inline).not.toContain('white-space: nowrap;')
  const shellCss = fs.readFileSync(path.resolve(process.cwd(), 'app/studio-shell.css'), 'utf8')
  expect(shellCss).toMatch(/\.dt-studio-header-btn\s*\{[^}]*white-space:\s*nowrap;/)
})
