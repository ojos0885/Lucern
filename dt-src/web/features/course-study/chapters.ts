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

export type NaturalPlanCommand = {
  instruction: string
  skippedChapters: number[]
  skippedKeywords: string[]
  boostedChapters: number[]
  boostedKeywords: string[]
  daysLimit?: number
  dailyMinutes?: number
}

function parseLooseInt(raw: string): number | undefined {
  const clean = raw.normalize('NFKC').trim()
  if (clean === '两') return 2
  return chapterNumber(clean)
}

function extractChaptersLoose(clause: string): number[] {
  const norm = clause.normalize('NFKC')
  const out: number[] = []
  for (const m of norm.matchAll(
    /第\s*([一二三四五六七八九十\d]{1,3}(?:\s*[、,，和与及]\s*[一二三四五六七八九十\d]{1,3})*)\s*章/g
  )) {
    for (const tok of m[1].split(/[、,，和与及\s]+/)) {
      const n = parseLooseInt(tok)
      if (n && !out.includes(n)) out.push(n)
    }
  }
  for (const m of norm.matchAll(/\bchapters?\s+(\d{1,3}(?:\s*(?:,|and|&)\s*\d{1,3})*)\b/gi)) {
    for (const tok of m[1].match(/\d{1,3}/g) ?? []) {
      const n = parseLooseInt(tok)
      if (n && !out.includes(n)) out.push(n)
    }
  }
  return out
}

const SKIP_CUE_RE =
  /(?:都会了|已掌握|会了|不考|不复习|跳过|略过|排除|去掉|移除|\bskip\b|\bomit\b|\bexclude\b|\balready know\b|\bmastered\b)/i
const BOOST_CUE_RE =
  /(?:把重心放到|重心放到|重心放在|重心放|重点(?:复习|放在|放|看|练|攻克|突破)?|优先(?:复习|看|练)?|加权|主攻|多练|集中(?:在|于)?|\bfocus on\b|\bprioritize\b|\bemphasize\b|\bweight\b)/i
const DAYS_CUE_RE =
  /(?:只有|还剩|剩(?:下|余)?|冲刺|还有|仅剩|within|only|left|for)?\s*([一二三四五六七八九十两\d]{1,3})\s*(?:天|日|days?)(?:\s*(?:时间|冲刺|复习|left|remaining))?/i
const MINS_CUE_RE = /(?:每天|每日|daily|per day)?\s*(\d{2,3})\s*(?:分钟|mins?|minutes?)/i
const HOURS_CUE_RE = /(?:每天|每日|daily|per day)\s*([一二三四五六七八九十两\d](?:\.\d)?)\s*(?:个?小时|h|hours?)/i
const NOISE_RE =
  /(?:我都会了|都会了|已掌握|会了|不考|不复习|跳过|略过|排除|去掉|移除|把重心放到|重心放到|重心放在|重心放|重点复习|重点放在|重点放|重点看|重点练|重点攻克|重点突破|重点|优先复习|优先看|优先练|优先|加权|主攻|多练|集中在|集中于|放到前面|放前面|靠前|只看|只有|还剩|还有|仅剩|冲刺|时间|\bskip\b|\bomit\b|\bexclude\b|\balready know\b|\bmastered\b|\bfocus on\b|\bprioritize\b|\bemphasize\b|\bonly\b|\bleft\b|\bremaining\b|\bthe\b)/gi

function extractTopicKeywords(clause: string): string[] {
  const cleaned = clause
    .replace(/第\s*[一二三四五六七八九十\d]{1,3}\s*章/g, ' ')
    .replace(/\bchapters?\s+\d{1,3}\b/gi, ' ')
    .replace(DAYS_CUE_RE, ' ')
    .replace(MINS_CUE_RE, ' ')
    .replace(HOURS_CUE_RE, ' ')
    .replace(NOISE_RE, ' ')
  const items: string[] = []
  for (const raw of cleaned.split(/[、,，和与及/]|(?:\band\b)|&/i)) {
    const token = raw.trim().replace(/^[的了把给在到对将请要]+|[的了呢吧啊呀。！!？?]+$/g, '').trim()
    if (token.length >= 2 && !items.includes(token)) items.push(token.slice(0, 48))
  }
  return items
}

export function parseNaturalPlanCommand(text: string): NaturalPlanCommand | undefined {
  const instruction = text.normalize('NFKC').trim()
  if (!instruction) return undefined
  const skippedChapters: number[] = []
  const skippedKeywords: string[] = []
  const boostedChapters: number[] = []
  const boostedKeywords: string[] = []
  let daysLimit: number | undefined
  let dailyMinutes: number | undefined

  for (const clause of instruction.split(/[，,。；;\n]+/).map(s => s.trim()).filter(Boolean)) {
    const dm = DAYS_CUE_RE.exec(clause)
    if (dm) {
      const n = parseLooseInt(dm[1])
      if (n && n >= 1 && n <= 365) daysLimit = n
    }
    const mm = MINS_CUE_RE.exec(clause)
    if (mm) {
      const n = Number(mm[1])
      if (n >= 10 && n <= 720) dailyMinutes = n
    } else {
      const hm = HOURS_CUE_RE.exec(clause)
      if (hm) {
        const hrs = /^\d+(?:\.\d)?$/.test(hm[1]) ? Number(hm[1]) : (parseLooseInt(hm[1]) ?? 0)
        const mins = Math.round(hrs * 60)
        if (mins >= 10 && mins <= 720) dailyMinutes = mins
      }
    }
    const hasSkip = SKIP_CUE_RE.test(clause)
    const hasBoost = BOOST_CUE_RE.test(clause)
    const chapters = extractChaptersLoose(clause)
    const keywords = extractTopicKeywords(clause)
    if (hasBoost && !hasSkip) {
      for (const n of chapters) if (!boostedChapters.includes(n)) boostedChapters.push(n)
      for (const kw of keywords) if (!boostedKeywords.includes(kw)) boostedKeywords.push(kw)
    } else if (hasSkip && !hasBoost) {
      for (const n of chapters) if (!skippedChapters.includes(n)) skippedChapters.push(n)
      for (const kw of keywords) if (!skippedKeywords.includes(kw)) skippedKeywords.push(kw)
    }
  }

  if (
    !skippedChapters.length &&
    !skippedKeywords.length &&
    !boostedChapters.length &&
    !boostedKeywords.length &&
    daysLimit === undefined &&
    dailyMinutes === undefined
  ) {
    return undefined
  }
  return {
    instruction,
    skippedChapters,
    skippedKeywords,
    boostedChapters,
    boostedKeywords,
    daysLimit,
    dailyMinutes,
  }
}

export function previewNaturalPlan(
  command: NaturalPlanCommand,
  rows: readonly Task[],
  origins: ReadonlyMap<string, Origin>
) {
  const skipped = new Set<string>()
  const boosted = new Set<string>()
  const matches = (task: Task, chapters: number[], keywords: string[]) => {
    const origin = origins.get(sourceId(task.source))
    if (!origin) return false
    const nums = new Set(origin.concepts.map(chapterOf).filter((n): n is number => n !== undefined))
    if (chapters.some(ch => nums.has(ch))) return true
    if (!keywords.length) return false
    const text = [origin.method, ...origin.concepts, origin.prompt_excerpt ?? ''].join(' ').toLowerCase()
    return keywords.some(kw => text.includes(kw.toLowerCase()))
  }
  for (const task of rows) {
    if (matches(task, command.boostedChapters, command.boostedKeywords)) {
      boosted.add(task.identity)
    } else if (matches(task, command.skippedChapters, command.skippedKeywords)) {
      skipped.add(task.identity)
    }
  }
  const active = rows.filter(task => !skipped.has(task.identity))
  const ordered = [
    ...active.filter(task => boosted.has(task.identity)),
    ...active.filter(task => !boosted.has(task.identity)),
    ...rows.filter(task => skipped.has(task.identity)),
  ]
  const nextChecked = new Set((active.length ? active : rows).map(task => task.identity))
  return { skipped, boosted, ordered, nextChecked, active }
}
