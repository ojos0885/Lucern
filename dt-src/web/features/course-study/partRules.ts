import { randomUuid } from '@/lib/random-uuid'
import type { Index, Origin, Part, Region } from './papers'

type Dependency = NonNullable<Part['dependencies']>[number]
export type RefIssue =
  | 'unchecked'
  | 'unclear_text'
  | 'missing_text'
  | 'missing_figure'
  | 'method'
  | 'marks'
  | 'shared'
  | 'prerequisite'
  | 'duplicate'
  | 'missing_number'
  | 'difficulty'
  | 'invalid_marks'
  | 'tags'

export function partPath(row: Part, items: readonly Part[]) {
  const path = [row]
  while (row.parent_id) {
    const id = row.parent_id
    const parent = items.find(part => part.item_id === id)
    if (!parent || path.includes(parent)) break
    path.push(parent)
    row = parent
  }
  return path.reverse()
}

export function partLabel(row: Part, items: readonly Part[]) {
  const [root, ...rest] = partPath(row, items)
  return root.number + rest.map(r => ` (${r.number})`).join('')
}

export function newPart(page: number, parent?: string | null): Part {
  return {
    item_id: randomUuid(),
    parent_id: parent ?? null,
    number: '',
    prompt: '',
    regions: [{ page, box: [0, 0, 1, 1], kind: 'question' }],
    checked: false,
  }
}

export function issuesFor(items: readonly Part[]) {
  const ids = new Map<string, number>()
  const key = (row: Part) => JSON.stringify([row.parent_id ?? '', row.number.trim().toLowerCase()])
  const groups = new Map<string, Part[]>()
  for (const row of items) {
    ids.set(key(row), (ids.get(key(row)) ?? 0) + 1)
    if (row.parent_id) {
      const siblings = groups.get(row.parent_id) ?? []
      siblings.push(row)
      groups.set(row.parent_id, siblings)
    }
  }
  const scores = new Map<string, number>()
  for (const row of [...items].reverse()) {
    const kids = groups.get(row.item_id)
    if (row.marks != null) scores.set(row.item_id, row.marks)
    else if (kids?.every(k => scores.has(k.item_id))) {
      scores.set(
        row.item_id,
        kids.reduce((sum, k) => sum + scores.get(k.item_id)!, 0)
      )
    }
  }
  const issues = new Map<string, RefIssue[]>()
  const blockers: Part[] = []
  let ready = 0
  for (const row of items) {
    const kids = groups.get(row.item_id)
    const reasons: RefIssue[] = []
    // Invalid inputs block saving. A part that still lacks a diagram may be
    // saved as pending, without keeping unrelated parts out of practice.
    if (!row.number.trim()) reasons.push('missing_number')
    else if (ids.get(key(row)) !== 1) reasons.push('duplicate')
    if (row.level && !row.level_reason?.trim()) reasons.push('difficulty')
    if (row.marks != null && (!(row.marks > 0) || row.marks > 1000)) reasons.push('invalid_marks')
    if ((row.concepts?.length ?? 0) > 16 || row.concepts?.some(tag => tag.length > 160))
      reasons.push('tags')
    if (reasons.length) blockers.push(row)
    if (!row.prompt.trim()) reasons.push('missing_text')
    if (
      Array.from(row.prompt).some(
        c => c === '\ufffd' || (c.charCodeAt(0) < 32 && !'\t\n\r'.includes(c))
      )
    ) {
      reasons.push('unclear_text')
    }
    if (!kids && !row.method?.trim()) reasons.push('method')
    if (row.needs_figure && !row.regions.some(r => r.kind === 'figure' || r.kind === 'table'))
      reasons.push('missing_figure')
    if (row.parent_id && issues.get(row.parent_id)?.length) reasons.push('shared')
    if (row.dependencies?.some(edge => issues.get(edge.item_id)?.length))
      reasons.push('prerequisite')
    if (kids && row.marks) {
      const sum = kids.reduce((n, i) => n + (scores.get(i.item_id) ?? 0), 0)
      if (
        sum > row.marks + 1e-6 ||
        (kids.every(i => scores.has(i.item_id)) && Math.abs(row.marks - sum) > 1e-6)
      )
        reasons.push('marks')
    }
    if (!row.checked) reasons.push('unchecked')
    if (!reasons.length && !kids) ready++
    issues.set(row.item_id, reasons)
  }
  return { issues, blockers, groups, ready, leaves: items.length - groups.size }
}

// The order is topological, so a change can only invalidate later
// children and explicit dependants. A label correction on another branch
// leaves reviewed problems alone.
export function recheckRelated(items: readonly Part[], id: string) {
  const revised = new Set([id])
  return items.map(row => {
    if (
      (row.parent_id && revised.has(row.parent_id)) ||
      row.dependencies?.some(edge => revised.has(edge.item_id))
    ) {
      revised.add(row.item_id)
    }
    return row.checked && revised.has(row.item_id) ? { ...row, checked: false } : row
  })
}

export function changedItems(before: readonly Part[], next: readonly Part[]) {
  const old = new Map(before.map(i => [i.item_id, i]))
  const changed: { prior?: Part; item?: Part }[] = []
  for (const item of next) {
    const prior = old.get(item.item_id)
    if (prior !== item) changed.push({ prior, item })
    old.delete(item.item_id)
  }
  for (const prior of old.values()) changed.push({ prior })
  return changed
}

export function splitPart(items: readonly Part[], at: number, offset: number, page: number) {
  const prev = items[at]
  const first = prev.prompt.slice(0, offset).trim()
  const last = prev.prompt.slice(offset).trim()
  if (!first || !last) return
  // Do not guess the split of marks, graphics, dependencies, or a teaching key.
  // Keep them on the original for explicit recheck.
  const next = { ...newPart(page, prev.parent_id), prompt: last }
  return recheckRelated(
    [
      ...items.slice(0, at),
      { ...prev, prompt: first, checked: false },
      next,
      ...items.slice(at + 1),
    ],
    prev.item_id
  )
}

export function mergeParts(items: readonly Part[], at: number) {
  const first = items[at],
    second = items[at + 1]
  if (
    !second ||
    (first.parent_id ?? null) !== (second.parent_id ?? null) ||
    items.some(
      row =>
        row.parent_id === second.item_id ||
        row.dependencies?.some(d => d.item_id === second.item_id)
    ) ||
    second.marks ||
    second.solution ||
    second.rubric ||
    second.level ||
    second.dependencies?.length ||
    first.regions.length + second.regions.length > 48 ||
    (first.concepts?.length ?? 0) + (second.concepts?.length ?? 0) > 16 ||
    first.prompt.length + second.prompt.length >= 16_000 ||
    (first.conditions?.length ?? 0) + (second.conditions?.length ?? 0) >= 1500
  )
    return
  const merged = {
    ...first,
    checked: false,
    prompt: [first.prompt, second.prompt].filter(Boolean).join('\n'),
    conditions: [first.conditions, second.conditions].filter(Boolean).join('\n'),
    needs_figure: first.needs_figure || second.needs_figure,
    regions: [...first.regions, ...second.regions],
    concepts: Array.from(new Set([...(first.concepts ?? []), ...(second.concepts ?? [])])),
    method: first.method || second.method,
  }
  return recheckRelated([...items.slice(0, at), merged, ...items.slice(at + 2)], first.item_id)
}

export function withDependency(row: Part, id: string, use: Dependency['use'] | '') {
  const dependencies = (row.dependencies ?? []).filter(item => item.item_id !== id)
  if (use) dependencies.push({ item_id: id, use })
  return dependencies
}

export function methodGroups(index: Index) {
  const methods = new Map<string, Origin[]>()
  for (const paper of index.papers) {
    if (paper.duplicate_of || paper.available === false) continue
    for (const origin of paper.origins ?? []) {
      if (!origin.method) continue
      const list = methods.get(origin.method) ?? []
      list.push(origin)
      methods.set(origin.method, list)
    }
  }
  return [...methods.entries()]
}

export function validBox(box: Region['box']) {
  const [x, y, x1, y1] = box
  return x >= 0 && y >= 0 && x1 <= 1 && y1 <= 1 && x1 - x >= 0.005 && y1 - y >= 0.005
}
