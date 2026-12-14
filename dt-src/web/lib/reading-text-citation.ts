import { collectTextNodes } from './reading-quote-locator'

type Piece = { node: Text | Element; start: number; end: number }

// Reflowed text is already real Unicode. The PDF fuzzy passes would also
// accept a missing sign or an incomplete quotation. Keep all non-space
// characters here, and count occurrences before using an offset as a hint.
const compact = (text: string) => text.replace(/\s+/g, '')

function positions(text: string, needle: string) {
  const found: number[] = []
  for (let i = text.indexOf(needle); i !== -1; i = text.indexOf(needle, i + needle.length))
    found.push(i)
  return found
}

function boundary(piece: Piece, index: number) {
  const raw = piece.node.textContent ?? ''
  let emitted = 0
  for (let i = 0; i < raw.length; i++) {
    if (/\s/.test(raw[i])) continue
    if (emitted === index - piece.start) return i
    emitted++
  }
  return raw.length
}

export function reflowQuoteRange(article: Element, source: string, quote: string, offset?: number) {
  const key = compact(quote)
  if (!key) return null
  let occurrence = 0
  const raw = positions(source, quote)
  if (offset !== undefined) {
    // The server counts Unicode code points. DOM Range and indexOf use UTF-16.
    let utf16 = 0
    let count = 0
    for (const scalar of source) {
      if (count++ >= offset) break
      utf16 += scalar.length
    }
    occurrence = raw.indexOf(utf16)
    if (occurrence < 0) return null
  } else if (raw.length > 1) return null
  let visible = ''
  const pieces: Piece[] = []
  const renderedMath = new Set<Element>()
  for (const text of collectTextNodes(article)) {
    const parent = text.parentElement
    if (!parent || parent.closest('button,script,style,.sr-only,.r6o-span-highlight-layer'))
      continue
    const formula = parent.closest('.katex')
    let node: Text | Element = text
    let value = text.data
    if (formula) {
      if (renderedMath.has(formula)) continue
      renderedMath.add(formula)
      const tex = formula.querySelector('annotation[encoding="application/x-tex"]')?.textContent
      const display = formula.closest('.katex-display')
      const delimiter = display ? '$$' : '$'
      // Unavailable TeX must never join unrelated pieces on either side.
      value = tex ? delimiter + tex + delimiter : '\ufffc'
      node = display ?? formula
    } else if (parent.closest('[aria-hidden="true"]')) continue
    const start = visible.length
    visible += compact(value)
    if (start < visible.length) pieces.push({ node, start, end: visible.length })
  }
  const locations = positions(visible, key)
  if (locations.length !== Math.max(1, raw.length)) return null
  const start = locations[occurrence]
  const end = start + key.length
  const first = pieces.find(p => p.start <= start && p.end > start)
  const last = pieces.find(p => p.start < end && p.end >= end)
  if (!first || !last) return null
  const range = article.ownerDocument.createRange()
  if (first.node.nodeType === Node.TEXT_NODE) range.setStart(first.node, boundary(first, start))
  else if (start === first.start) range.setStartBefore(first.node)
  else return null
  if (last.node.nodeType === Node.TEXT_NODE) range.setEnd(last.node, boundary(last, end - 1) + 1)
  else if (end === last.end) range.setEndAfter(last.node)
  else return null
  return range.collapsed ? null : range
}

// Share one named highlight without wrapping or mutating React/Recogito nodes.
// Removing one reader must not clear a citation open in another pane.
export function markReflowQuote(range: Range) {
  if (typeof Highlight === 'undefined' || typeof CSS === 'undefined' || !CSS.highlights) return
  const name = 'dt-reader-flash'
  const marks = CSS.highlights.get(name) ?? new Highlight()
  marks.add(range)
  CSS.highlights.set(name, marks)
  return () => {
    marks.delete(range)
    if (!marks.size && CSS.highlights.get(name) === marks) CSS.highlights.delete(name)
  }
}
