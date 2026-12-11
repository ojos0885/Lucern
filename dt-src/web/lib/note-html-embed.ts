const NOTE_RAW_TEXT_TAGS = new Set(['script', 'style', 'textarea', 'title'])
const NOTE_NAMED_ENTITIES: Record<string, string> = {
  colon: ':',
  tab: '\t',
  newline: '\n',
  apos: "'",
  quot: '"',
  amp: '&',
  sol: '/',
  period: '.',
  plus: '+',
  comma: ',',
  semi: ';',
  equals: '=',
  num: '#',
  quest: '?',
  excl: '!',
  lpar: '(',
  rpar: ')',
  lsqb: '[',
  rsqb: ']',
  lcub: '{',
  rcub: '}',
  lt: '<',
  gt: '>',
  bsol: '\\',
  lowbar: '_',
  hyphen: '-',
  dash: '-',
  ast: '*',
  percnt: '%',
  commat: '@',
  dollar: '$',
}

function decodeNoteEntities(raw: string): string {
  return raw
    .replace(/&#(\d+);?/g, (_, dec: string) => {
      const code = Number.parseInt(dec, 10)
      return Number.isFinite(code) && code > 0 && code <= 0x10ffff
        ? String.fromCodePoint(code)
        : ''
    })
    .replace(/&#x([0-9a-f]+);?/gi, (_, hex: string) => {
      const code = Number.parseInt(hex, 16)
      return Number.isFinite(code) && code > 0 && code <= 0x10ffff
        ? String.fromCodePoint(code)
        : ''
    })
    .replace(/&([a-z]+);/gi, (full, name: string) => {
      const key = name.toLowerCase()
      return Object.prototype.hasOwnProperty.call(NOTE_NAMED_ENTITIES, key)
        ? NOTE_NAMED_ENTITIES[key]
        : full
    })
}

function findNoteHtmlCommentEnd(html: string, lt: number): number {
  if (html.startsWith('<!-->', lt)) return lt + 5
  if (html.startsWith('<!--->', lt)) return lt + 6
  const searchFrom = lt + 4
  const endStd = html.indexOf('-->', searchFrom)
  const endBang = html.indexOf('--!>', searchFrom)
  if (endStd === -1 && endBang === -1) return html.length
  if (endStd === -1) return endBang + 4
  if (endBang === -1) return endStd + 3
  return endStd < endBang ? endStd + 3 : endBang + 4
}

function scanNoteHtmlTagEnd(html: string, start: number): { gt: number; selfClosing: boolean } {
  const n = html.length
  let i = start + 1
  if (i < n && html[i] === '/') i += 1
  let state = 0
  let quote = ''
  let slashPending = false
  while (i < n) {
    const ch = html[i]
    if (state === 0) {
      if (ch === '>') return { gt: i, selfClosing: slashPending }
      if (ch === '/') {
        slashPending = true
        state = 1
      } else if (/\s/.test(ch)) {
        slashPending = false
        state = 1
      } else {
        slashPending = false
      }
    } else if (state === 1) {
      if (ch === '>') return { gt: i, selfClosing: slashPending }
      if (ch === '/') {
        slashPending = true
      } else if (/\s/.test(ch)) {
        slashPending = false
      } else {
        slashPending = false
        state = 2
      }
    } else if (state === 2) {
      if (ch === '>') return { gt: i, selfClosing: slashPending }
      if (ch === '=') {
        slashPending = false
        state = 4
      } else if (ch === '/') {
        slashPending = true
        state = 1
      } else if (/\s/.test(ch)) {
        slashPending = false
        state = 3
      } else {
        slashPending = false
      }
    } else if (state === 3) {
      if (ch === '>') return { gt: i, selfClosing: slashPending }
      if (ch === '=') {
        slashPending = false
        state = 4
      } else if (ch === '/') {
        slashPending = true
        state = 1
      } else if (!/\s/.test(ch)) {
        slashPending = false
        state = 2
      }
    } else if (state === 4) {
      if (ch === '>') return { gt: i, selfClosing: false }
      if (ch === '"' || ch === "'") {
        quote = ch
        slashPending = false
        state = 5
      } else if (!/\s/.test(ch)) {
        slashPending = false
        state = 6
      }
    } else if (state === 5) {
      slashPending = false
      if (ch === quote) state = 1
    } else if (state === 6) {
      slashPending = false
      if (ch === '>') return { gt: i, selfClosing: false }
      if (/\s/.test(ch)) state = 1
    }
    i += 1
  }
  return { gt: -1, selfClosing: false }
}

function findNoteRawTextCloseTag(
  html: string,
  tag: string,
  from: number,
): { bodyEnd: number; closeEnd: number } | null {
  const re = new RegExp(`</${tag}(?=[\\s/>])`, 'gi')
  re.lastIndex = from
  const m = re.exec(html)
  if (!m) return null
  const { gt } = scanNoteHtmlTagEnd(html, m.index)
  if (gt === -1) return null
  return { bodyEnd: m.index, closeEnd: gt + 1 }
}

function parseNoteTagAttrs(attrRegion: string): Record<string, string> {
  const attrs: Record<string, string> = Object.create(null)
  let i = 0
  const n = attrRegion.length
  while (i < n) {
    while (i < n && (/\s/.test(attrRegion[i]) || attrRegion[i] === '/')) i += 1
    if (i >= n) break
    const nameStart = i
    while (i < n && !/[\s=/>]/.test(attrRegion[i])) i += 1
    const lowerName = attrRegion.slice(nameStart, i).toLowerCase()
    while (i < n && /\s/.test(attrRegion[i])) i += 1
    let val = ''
    if (i < n && attrRegion[i] === '=') {
      i += 1
      while (i < n && /\s/.test(attrRegion[i])) i += 1
      if (i < n && (attrRegion[i] === '"' || attrRegion[i] === "'")) {
        const q = attrRegion[i]
        const endQ = attrRegion.indexOf(q, i + 1)
        if (endQ !== -1) {
          val = attrRegion.slice(i + 1, endQ)
          i = endQ + 1
        } else {
          val = attrRegion.slice(i + 1)
          i = n
        }
      } else {
        const valStart = i
        while (i < n && !/\s/.test(attrRegion[i])) i += 1
        val = attrRegion.slice(valStart, i)
      }
    }
    if (lowerName && !Object.prototype.hasOwnProperty.call(attrs, lowerName)) {
      attrs[lowerName] = val
    }
  }
  return attrs
}

function stripNoteRefreshAndBase(source: string): string {
  const chunks: string[] = []
  const n = source.length
  let pos = 0
  let foreignDepth = 0
  const tagHeadRe = /^<\/?([A-Za-z][A-Za-z0-9:-]*)/

  while (pos < n) {
    const lt = source.indexOf('<', pos)
    if (lt === -1) {
      chunks.push(source.slice(pos))
      break
    }
    if (lt > pos) chunks.push(source.slice(pos, lt))
    if (source.startsWith('<!--', lt)) {
      const endPos = findNoteHtmlCommentEnd(source, lt)
      chunks.push(source.slice(lt, endPos))
      pos = endPos
      continue
    }
    if (source[lt + 1] === '!' || source[lt + 1] === '?') {
      const gt = source.indexOf('>', lt + 2)
      const endPos = gt !== -1 ? gt + 1 : n
      chunks.push(source.slice(lt, endPos))
      pos = endPos
      continue
    }
    const m = tagHeadRe.exec(source.slice(lt, lt + 64))
    if (!m) {
      chunks.push('<')
      pos = lt + 1
      continue
    }
    const afterName = lt + m[0].length
    if (afterName < n && !/\s/.test(source[afterName]) && source[afterName] !== '>' && source[afterName] !== '/') {
      chunks.push('<')
      pos = lt + 1
      continue
    }
    const { gt, selfClosing } = scanNoteHtmlTagEnd(source, lt)
    if (gt === -1) {
      chunks.push('<')
      pos = lt + 1
      continue
    }
    const isClose = m[0].startsWith('</')
    const tag = m[1].toLowerCase()
    const attrRegion = source.slice(afterName, gt)
    pos = gt + 1

    if (!isClose && tag === 'base') continue
    if (!isClose && tag === 'meta') {
      const attrs = parseNoteTagAttrs(attrRegion)
      const httpEquiv = decodeNoteEntities(attrs['http-equiv'] ?? '').trim().toLowerCase()
      if (httpEquiv === 'refresh') continue
    }

    chunks.push(source.slice(lt, pos))
    if (isClose) {
      if ((tag === 'svg' || tag === 'math') && foreignDepth > 0) foreignDepth -= 1
      continue
    }
    if ((tag === 'svg' || tag === 'math') && !selfClosing) {
      foreignDepth += 1
      continue
    }
    if (foreignDepth === 0 && NOTE_RAW_TEXT_TAGS.has(tag)) {
      const closeInfo = findNoteRawTextCloseTag(source, tag, pos)
      if (closeInfo) {
        chunks.push(source.slice(pos, closeInfo.closeEnd))
        pos = closeInfo.closeEnd
      } else {
        chunks.push(source.slice(pos))
        pos = n
      }
    }
  }
  return chunks.join('')
}

function maskNoteHtmlForTagSearch(html: string): string {
  const n = html.length
  const chars = html.split('')
  let pos = 0
  let foreignDepth = 0
  const tagHeadRe = /^<\/?([A-Za-z][A-Za-z0-9:-]*)/

  const mask = (start: number, end: number) => {
    for (let k = start; k < end; k++) {
      if (chars[k] !== '\n') chars[k] = ' '
    }
  }

  const maskQuoted = (start: number, gt: number) => {
    let state = 1
    let quote = ''
    for (let k = start; k < gt; k++) {
      const ch = html[k]
      if (state === 1) {
        if (!/\s/.test(ch) && ch !== '/') state = 2
      } else if (state === 2) {
        if (ch === '=') state = 4
        else if (ch === '/') state = 1
        else if (/\s/.test(ch)) state = 3
      } else if (state === 3) {
        if (ch === '=') state = 4
        else if (ch === '/') state = 1
        else if (!/\s/.test(ch)) state = 2
      } else if (state === 4) {
        if (ch === '"' || ch === "'") {
          quote = ch
          state = 5
        } else if (!/\s/.test(ch)) {
          state = 6
        }
      } else if (state === 5) {
        if (ch === quote) state = 1
        else if (chars[k] !== '\n') chars[k] = ' '
      } else if (state === 6) {
        if (/\s/.test(ch)) state = 1
      }
    }
  }

  while (pos < n) {
    const lt = html.indexOf('<', pos)
    if (lt === -1) break
    if (html.startsWith('<!--', lt)) {
      const endPos = findNoteHtmlCommentEnd(html, lt)
      mask(lt, endPos)
      pos = endPos
      continue
    }
    if (html[lt + 1] === '!' || html[lt + 1] === '?') {
      const gt = html.indexOf('>', lt + 2)
      pos = gt !== -1 ? gt + 1 : n
      continue
    }
    const m = tagHeadRe.exec(html.slice(lt, lt + 64))
    if (!m) {
      pos = lt + 1
      continue
    }
    const afterName = lt + m[0].length
    if (afterName < n && !/\s/.test(html[afterName]) && html[afterName] !== '>' && html[afterName] !== '/') {
      pos = lt + 1
      continue
    }
    const { gt, selfClosing } = scanNoteHtmlTagEnd(html, lt)
    if (gt === -1) {
      pos = lt + 1
      continue
    }
    maskQuoted(afterName, gt)
    const isClose = m[0].startsWith('</')
    const tag = m[1].toLowerCase()
    pos = gt + 1
    if (isClose) {
      if ((tag === 'svg' || tag === 'math') && foreignDepth > 0) foreignDepth -= 1
      continue
    }
    if ((tag === 'svg' || tag === 'math') && !selfClosing) {
      foreignDepth += 1
      continue
    }
    if (foreignDepth === 0 && NOTE_RAW_TEXT_TAGS.has(tag)) {
      const closeInfo = findNoteRawTextCloseTag(html, tag, pos)
      if (closeInfo) {
        mask(pos, closeInfo.bodyEnd)
        pos = closeInfo.closeEnd
      } else {
        mask(pos, n)
        pos = n
      }
    }
  }
  return chars.join('')
}

export function buildNoteHtmlEmbedSrcDoc(
  source: string,
  mode: 'light' | 'dark' = 'light',
): string {
  const cleaned = stripNoteRefreshAndBase(source || '')
  const masked = maskNoteHtmlForTagSearch(cleaned)
  const bg = mode === 'dark' ? '#181614' : '#f7f5f0'
  const fg = mode === 'dark' ? '#ede9e2' : '#1e1b18'
  const headInject =
    `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src 'self' data: blob:; style-src 'unsafe-inline';">` +
    `<style>body{font:15px system-ui;line-height:1.6;padding:16px;overflow-wrap:anywhere;background:${bg};color:${fg};margin:0}</style>`
  const headM = /<head\b[^>]*>/i.exec(masked)
  if (headM) {
    const idx = headM.index + headM[0].length
    return cleaned.slice(0, idx) + headInject + cleaned.slice(idx)
  }
  const htmlM = /<html\b[^>]*>/i.exec(masked)
  if (htmlM) {
    const idx = htmlM.index + htmlM[0].length
    return cleaned.slice(0, idx) + `<head>${headInject}</head>` + cleaned.slice(idx)
  }
  const doctypeM = /<!doctype\b[^>]*>/i.exec(masked)
  if (doctypeM) {
    const idx = doctypeM.index + doctypeM[0].length
    return cleaned.slice(0, idx) + `<html><head>${headInject}</head>` + cleaned.slice(idx)
  }
  return `<!doctype html><html><head>${headInject}</head><body>${cleaned}</body></html>`
}
