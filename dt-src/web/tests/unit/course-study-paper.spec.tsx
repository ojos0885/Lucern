import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import type { Part, Region } from '@/features/course-study/papers'
import {
  changedItems,
  issuesFor,
  mergeParts,
  newPart,
  partLabel,
  recheckRelated,
  splitPart,
  validBox,
  withDependency,
} from '@/features/course-study/partRules'
import { BoundsEditor } from '@/features/course-study/PaperRegionTool'

vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: (k: string) => k }) }))

const area: Region = { kind: 'question', page: 3, box: [0.1, 0.2, 0.9, 0.5] }
const root: Part = { ...newPart(1), number: '2', checked: true, prompt: 'Given f…', marks: 8 }
const a: Part = {
  ...newPart(2, root.item_id),
  number: 'i',
  prompt: 'Find the period',
  checked: true,
  method: 'Period',
  marks: 3,
}
const b: Part = {
  ...newPart(3, root.item_id),
  number: 'ii',
  prompt: 'Draw the graph',
  checked: true,
  method: 'Graph',
  needs_figure: true,
  marks: 5,
}
const c: Part = {
  ...newPart(4),
  number: '3',
  prompt: 'Unrelated',
  method: 'Compare',
  checked: true,
}

describe('source identities survive paper editing', () => {
  it('keeps a shared score distinct from child marks, flags one missing plot', () => {
    const rows = [root, a, b, c]
    const state = issuesFor(rows)
    expect(partLabel(b, rows)).toBe('2 (ii)')
    expect(state.issues.get(b.item_id)).toEqual(['missing_figure'])
    expect(state.ready).toBe(2)
    expect(state.leaves).toBe(3)
    expect(state.blockers).toHaveLength(0)
    expect(
      issuesFor([root, a, { ...b, regions: [area, { ...area, kind: 'figure' }] }, c]).ready
    ).toBe(3)
    const next = issuesFor([{ ...root, marks: 4 }, a, b, c])
    expect(next.ready).toBe(1)
    expect(next.issues.get(root.item_id)).toEqual(['marks'])
    expect(next.issues.get(a.item_id)).toEqual(['shared'])
  })

  it('holds parts with an unreadable sign, even after checking the box', () => {
    const state = issuesFor([root, { ...a, prompt: 'f(1\ufffd2t)' }, b, c])
    expect(state.issues.get(a.item_id)).toEqual(['unclear_text'])
    expect(state.ready).toBe(1)
  })

  it('propagates an unavailable prerequisite only to the part that needs it', () => {
    const given = withDependency(c, b.item_id, 'given')
    const result = withDependency({ ...c, dependencies: given }, b.item_id, 'result')
    expect(given).toEqual([{ item_id: b.item_id, use: 'given' }])
    expect(result).toEqual([{ item_id: b.item_id, use: 'result' }])
    expect(withDependency({ ...c, dependencies: result }, b.item_id, '')).toEqual([])
    const rows = [root, a, b, { ...c, dependencies: given }]
    expect(issuesFor(rows).issues.get(c.item_id)).toEqual(['prerequisite'])
    expect(issuesFor(rows).issues.get(a.item_id)).toEqual([])
  })

  it('blocks invalid inputs and ambiguous numbers within a parent, preserving independent siblings', () => {
    const other = { ...c, number: 'I' }
    expect(issuesFor([root, a, other]).blockers.length).toBe(0)
    const state = issuesFor([root, a, { ...b, number: 'I ' }, { ...other, level: 'basic' }])
    expect(state.blockers).toHaveLength(3)
    expect(state.issues.get(a.item_id)).toContain('duplicate')
    expect(state.issues.get(other.item_id)).toEqual(['difficulty'])
    expect(issuesFor([{ ...other, marks: 0, number: ' ' }]).issues.get(c.item_id)).toEqual([
      'missing_number',
      'invalid_marks',
    ])
  })

  it('splits only at a real boundary. A new part never inherits a key, official marks or a previous check', () => {
    const original = { ...a, solution: { material_id: 'key', revision: 2, locator: 2 } }
    expect(splitPart([original], 0, 0, 2)).toBeUndefined()
    const rows = splitPart([root, original], 1, 5, 2)!
    const [, first, second] = rows
    expect(first).toMatchObject({ item_id: a.item_id, prompt: 'Find', marks: 3, checked: false })
    expect(second).toMatchObject({ parent_id: root.item_id, prompt: 'the period', checked: false })
    expect(second.solution).toBeUndefined()
    expect(second.marks).toBeUndefined()
    expect(changedItems([root, original], rows)).toHaveLength(2)
    const merged = mergeParts(rows, 1)!
    expect(merged[1].prompt).toBe('Find\nthe period')
    expect(merged[1].regions).toHaveLength(2)
    expect(merged[1].solution).toEqual(original.solution)
    expect(original.prompt).toBe('Find the period')
  })

  it('does not silently drop evidence, other parents or dependent edges when merging', () => {
    expect(mergeParts([a, b], 0)).toBeUndefined()
    const free = { ...b, marks: null }
    expect(mergeParts([a, free], 0)).toHaveLength(1)
    expect(
      mergeParts([a, { ...free, level: 'advanced', level_reason: 'multi-step' }], 0)
    ).toBeUndefined()
    expect(mergeParts([a, { ...free, parent_id: null }], 0)).toBeUndefined()
    expect(
      mergeParts([a, free, { ...c, dependencies: withDependency(c, free.item_id, 'given') }], 0)
    ).toBeUndefined()
  })
})

it('allows a keyboard-only region correction, and prevents inverted, empty or out-of-page boxes', () => {
  expect(validBox([0, 0.2, 1, 1])).toBe(true)
  expect(validBox([0, 0.2, 1, 0.2])).toBe(false)
  expect(validBox([0, 0, 2, 1])).toBe(false)
  const apply = vi.fn()
  render(<BoundsEditor area={area} pages={5} onApply={apply} onCancel={vi.fn()} />)
  const left = screen.getByLabelText('study.edge.left')
  const save = screen.getByRole('button', { name: 'study.applyArea' })
  fireEvent.change(left, { target: { value: 95 } })
  fireEvent.click(save)
  expect(apply).not.toHaveBeenCalled()
  fireEvent.change(left, { target: { value: 12.5 } })
  fireEvent.change(screen.getByLabelText('study.regionPage'), { target: { value: 4 } })
  fireEvent.change(screen.getByLabelText('study.regionTitle', { selector: 'select' }), {
    target: { value: 'figure' },
  })
  fireEvent.click(save)
  expect(apply).toHaveBeenCalledWith({ page: 4, kind: 'figure', box: [0.125, 0.2, 0.9, 0.5] })
})

it('keeps the whole nested label and rolls up the score only when all children are accounted for', () => {
  const first = {
    ...newPart(4, b.item_id),
    number: 'i',
    prompt: 'Give a bound',
    checked: true,
    method: 'Bound',
    marks: 2,
  }
  const second = { ...first, item_id: 'independent', number: 'ii', marks: 3 }
  const rows = [root, a, { ...b, marks: null, needs_figure: false }, first, second]
  expect(partLabel(second, rows)).toBe('2 (ii) (ii)')
  expect(issuesFor(rows).ready).toBe(3)
  const wrong = issuesFor([{ ...root, marks: 9 }, ...rows.slice(1)])
  expect(wrong.issues.get(root.item_id)).toContain('marks')
  expect(wrong.issues.get(second.item_id)).toContain('shared')
})

it('requires fresh checks after a shared condition changes, including dependent parts', () => {
  const nested = { ...newPart(4, b.item_id), number: 'i', checked: true }
  const linked = {
    ...newPart(5),
    checked: true,
    dependencies: withDependency(c, nested.item_id, 'given'),
  }
  const rows = [root, a, b, nested, linked, c]
  const revised = recheckRelated(rows, b.item_id)
  expect(revised.map(row => row.checked)).toEqual([true, true, false, false, false, true])
  expect(rows.every(row => row.checked)).toBe(true)
  expect(splitPart(rows, 0, 3, 1)!.find(row => row === linked)).toBeUndefined()
})
