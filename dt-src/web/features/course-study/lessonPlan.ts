import type { Lesson, Material, Selection } from './api'
import { sourceKey } from './core'

export function linkedFile(links: readonly Material[], source?: Selection | null) {
  return (
    source &&
    links.find(
      file =>
        file.material_id === source.material_id &&
        file.revision === source.revision &&
        file.status === 'ready'
    )
  )
}

export function validLesson(row: Lesson, materials: readonly Material[]) {
  if (!row.title.trim()) return false
  const source = row.source
  if (!source) return true
  const file = linkedFile(materials, source)
  if (!file) return false
  const page = source.locator
  return page == null || (Number.isInteger(page) && page >= 1 && page <= file.unit_count)
}

export function addLessons(previous: readonly Lesson[], candidates: readonly Lesson[]) {
  const key = (item: Lesson) =>
    item.source
      ? JSON.stringify([sourceKey(item.source), item.source.quote ?? ''])
      : JSON.stringify([item.title.trim(), item.topics ?? []])
  const seen = new Set(previous.map(key))
  return candidates.filter(item => {
    if (seen.has(key(item))) return false
    seen.add(key(item))
    return true
  })
}
export type LessonSpan = { first: string; last: string }
export function shortLecture(file: Material | null | undefined) {
  return file?.role === 'lecture' && ['page', 'slide'].includes(file.unit) && file.unit_count <= 20
}
export function spanFor(file: Material, room: number): LessonSpan {
  return {
    first: '1',
    last: String(Math.max(1, Math.min(file.unit_count, room, shortLecture(file) ? 20 : 10))),
  }
}
export function validSpan(file: Material, span: LessonSpan, room: number) {
  const first = Number(span.first),
    last = Number(span.last)
  return (
    Number.isInteger(first) &&
    Number.isInteger(last) &&
    first >= 1 &&
    last <= file.unit_count &&
    last >= first &&
    last - first < room
  )
}
