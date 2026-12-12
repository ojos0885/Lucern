import type { Origin } from './papers'
import { sourceId, type Task } from './progress'

type Omission = { chapter: number; keepShared: boolean }

function chapterNumber(raw: string): number | undefined {
  // Only explicit course labels, never a page, question number or array index.
  if (/^[1-9]\d{0,2}$/.test(raw)) return Number(raw)
  const digit = (c: string) => '一二三四五六七八九'.indexOf(c) + 1
  if (/^[一二三四五六七八九]$/.test(raw)) return digit(raw)
  const tens = /^([一二三四五六七八九])?十([一二三四五六七八九])?$/.exec(raw)
  return tens ? 10 * (tens[1] ? digit(tens[1]) : 1) + (tens[2] ? digit(tens[2]) : 0) : undefined
}

export function chapterOf(label: string) {
  const raw = label.normalize('NFKC').trim()
  const tag =
    /^(?:第\s*([一二三四五六七八九十\d]{1,3})\s*章|chapter\s+(\d{1,3}))(?=$|[\s·:：—-])/i.exec(raw)
  if (tag) return chapterNumber(tag[1] || tag[2])
}

// A small, anchored grammar keeps the preview local. Do not silently drop
// qualifiers, ranges or exceptions that the editor cannot represent.
export function parseOmission(text: string): Omission | undefined {
  const command = text
    .normalize('NFKC')
    .trim()
    .replace(/[。.！!]$/u, '')
    .toLowerCase()
  const zh =
    /^(?:今年|这次|本次)?(?:考试)?(?:不考|不复习|排除|去掉|跳过|略过|移除)(第[一二三四五六七八九十\d]{1,3}章)(,?(?:但)?保留(?:那道|所有)?跨章题)?$/.exec(
      command.replace(/\s+/g, '')
    )
  const en =
    /^(?:skip|exclude|omit|remove) (chapter \d{1,3})(,? (?:but )?keep (?:the )?cross[- ]chapter questions?)?$/.exec(
      command.replace(/\s+/g, ' ')
    )
  const match = zh ?? en
  const chapter = match && chapterOf(match[1])
  return chapter ? { chapter, keepShared: !!match?.[2] } : undefined
}

export function previewOmission(
  change: Omission,
  selected: readonly Task[],
  origins: ReadonlyMap<string, Origin>
) {
  const removed = new Set<string>()
  const retained = new Set<string>()
  let unknown = 0
  for (const task of selected) {
    const row = origins.get(sourceId(task.source))
    const labels = new Set(row?.concepts.map(chapterOf).filter(n => n !== undefined))
    if (!labels.size) unknown++
    if (!labels.has(change.chapter)) continue
    if (change.keepShared && labels.size > 1) retained.add(task.identity)
    else removed.add(task.identity)
  }
  return { removed, retained, unknown, next: selected.filter(task => !removed.has(task.identity)) }
}
