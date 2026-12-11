import type { TFunction } from 'i18next'
import { ensureLanguage, initI18n } from '@/i18n/init'
import lexicon from './mathspeak-lexicon.json'

type SpeechLanguage = 'en' | 'zh'

const operators: Record<string, readonly string[]> = {
  ...lexicon.unicode_operators,
  ...lexicon.greek,
  ...lexicon.functions,
}

const BIG_OPERATORS = new Set<string>(lexicon.big_operators)
const ACCENT_TEMPLATES: Record<string, readonly string[]> = lexicon.accents
const SUPERSCRIPT_TEMPLATES: Record<string, readonly string[]> = lexicon.superscripts

function speakAccent(base: string, rawAccent: string, zh: boolean): string | null {
  const pair = ACCENT_TEMPLATES[rawAccent.trim()]
  if (!pair) return null
  return pair[zh ? 1 : 0].replace('{base}', base)
}

function readMath(node: Element, language: SpeechLanguage, t: TFunction): string {
  const zh = language === 'zh'
  const rawChildren = Array.from(node.children).filter(child => child.localName !== 'annotation')
  const words = rawChildren.map(child => readMath(child, language, t))
  const [base = '', second = '', third = ''] = words
  const rawBase = rawChildren[0]?.textContent?.trim() || ''
  const rawSecond = rawChildren[1]?.textContent?.trim() || ''

  switch (node.localName) {
    case 'mi':
    case 'mn':
    case 'mo':
    case 'mtext': {
      const value = node.textContent?.trim() || ''
      if (/^[\u2061\u2062]$/.test(value)) return ''
      return operators[value]?.[zh ? 1 : 0] || value
    }
    case 'mfrac':
      return t('mathSpeech.fraction', { base, second })
    case 'msqrt': {
      const body = words.join(' ').trim()
      if (rawChildren.length === 1 && body.length <= 4) {
        return `${operators['√']?.[zh ? 1 : 0] ?? ''} ${body}`.trim()
      }
      return t('mathSpeech.squareRoot', { body })
    }
    case 'mroot':
      return t('mathSpeech.root', { base, second })
    case 'msub':
      if (rawBase === 'lim') {
        return t('mathSpeech.under', { base, second })
      }
      return t('mathSpeech.subscript', { base, second })
    case 'msup': {
      const cleanExp = rawSecond.replace(/\s+/g, '')
      if (cleanExp === '2') return t('mathSpeech.squared', { base })
      if (cleanExp === '3') return t('mathSpeech.cubed', { base })
      const supPair = SUPERSCRIPT_TEMPLATES[cleanExp]
      if (supPair) return supPair[zh ? 1 : 0].replace('{base}', base)
      return t('mathSpeech.power', { base, second })
    }
    case 'msubsup':
      if (BIG_OPERATORS.has(rawBase)) {
        return t('mathSpeech.limits', { base, second, third })
      }
      return t('mathSpeech.subSup', { base, second, third })
    case 'munder':
      return t('mathSpeech.under', { base, second })
    case 'mover': {
      const accented = speakAccent(base, rawSecond, zh)
      if (accented) return accented
      return t('mathSpeech.over', { base, second })
    }
    case 'munderover':
      return t('mathSpeech.limits', { base, second, third })
    case 'mtable':
      return t('mathSpeech.matrix', { rows: words.join(t('mathSpeech.nextRow')) })
    default:
      return words.filter(Boolean).join(' ')
  }
}

const islands =
  /(^ {0,3}(\x60{3,}|~{3,})[^\n]*\n[\s\S]*?^ {0,3}\2[ \t]*$)|(\x60+)([^\n]*?)\3|\\\(([\s\S]*?)\\\)|\\\[([\s\S]*?)\\\]|\$\$([\s\S]*?)\$\$|(?<![\\$])\$(?![\s$])((?:\\.|[^$\\\n])+?)(?<![\s\\])\$(?![\d$])|(\\begin\{(align|equation|gather|multline)\*?\}[\s\S]*?\\end\{\10\*?\})/gm

const TABLE_SEP_LINE = /^\s*\|?(?:\s*:?-{3,}:?\s*\|)+\s*:?-{3,}:?\s*\|?\s*$/

function stripMarkdownTables(text: string): string {
  if (!text.includes('|')) return text
  const lines = text.split('\n')
  const keep = new Array<boolean>(lines.length).fill(true)
  let i = 0
  while (i < lines.length) {
    if (TABLE_SEP_LINE.test(lines[i])) {
      keep[i] = false
      if (i > 0 && lines[i - 1].includes('|')) keep[i - 1] = false
      let j = i + 1
      while (j < lines.length && lines[j].trim() && lines[j].includes('|')) {
        keep[j] = false
        j += 1
      }
      i = j
      continue
    }
    i += 1
  }
  return lines.filter((_, idx) => keep[idx]).join('\n')
}

function proseText(text: string, language: SpeechLanguage): string {
  let out = stripMarkdownTables(text)
    .replace(/!?\[([^\]]+)\]\([^)]+\)/g, '$1')
    .replace(/https?:\/\/[^\s<>)\]]+/gi, ' ')
    .replace(/\[(?:S\d+|\d+(?:\s*,\s*\d+)*)\]/g, ' ')
    .replace(/^ {0,3}(?:#{1,6}|>|[-+*])\s+/gm, '')
    .replace(/(\*{1,2}|_{2}|~~)(.+?)\1/g, '$2')
  const langIdx = language === 'zh' ? 1 : 0
  for (const [sym, pair] of Object.entries(operators)) {
    if (sym.length === 1 && !/^[=+\-−<>]$/.test(sym) && out.includes(sym)) {
      out = out.split(sym).join(` ${pair[langIdx]} `)
    }
  }
  return out
}

export async function prepareBrowserSpeech(text: string, locale?: string) {
  const matches = Array.from(text.matchAll(islands))
  const prose = text.replace(islands, '')
  const letters = Array.from(prose.replace(/\s/g, '')).length
  const cjk = Array.from(prose.matchAll(/[\u3400-\u9fff]/gu)).length
  const hasCjkRun = /[\u3400-\u9fff]{2,}/.test(prose)
  const ratio = letters > 0 ? cjk / letters : 0
  const normalized = (locale || '').trim().toLowerCase()
  const language: SpeechLanguage =
    normalized.startsWith('zh') || normalized === 'chinese'
      ? 'zh'
      : normalized.startsWith('en') || normalized === 'english'
        ? 'en'
        : ratio >= 0.15 || (hasCjkRun && ratio >= 0.08)
          ? 'zh'
          : 'en'
  const parts: string[] = []
  let offset = 0
  for (const match of matches) {
    const index = match.index ?? 0
    parts.push(proseText(text.slice(offset, index), language))
    offset = index + match[0].length
    if (match[1]) {
      parts.push(' ')
      continue
    }
    if (match[3]) {
      parts.push(match[4])
      continue
    }
    const source = match[5] ?? match[6] ?? match[7] ?? match[8] ?? match[9]
    try {
      const { katex, createKatexOptions, normalizeExtendedLatex } = await import('./katex-config')
      const markup = katex.renderToString(
        normalizeExtendedLatex(source),
        createKatexOptions({ output: 'mathml', throwOnError: true })
      )
      const root = new DOMParser().parseFromString(markup, 'text/html').querySelector('math')
      if (!root) throw new Error('Missing math expression')
      const i18n = initI18n()
      await ensureLanguage(language)
      const t = i18n.getFixedT(language)
      let speech = readMath(root, language, t)
      if (/\\ce\s*\{/.test(source))
        speech = speech.replace(
          language === 'zh' ? /趋于/g : /\bto\b/g,
          t('mathSpeech.yields')
        )
      parts.push(' ', speech.replace(/\\/g, ' '), ' ')
    } catch {
      parts.push(' ', source.replace(/\\([A-Za-z]+)/g, '$1 ').replace(/[_^{}\\]/g, ' '), ' ')
    }
  }
  parts.push(proseText(text.slice(offset), language))
  return { language, text: parts.join('').replace(/\s+/g, ' ').trim() }
}
