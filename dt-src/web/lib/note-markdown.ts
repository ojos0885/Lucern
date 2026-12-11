import { safeNoteUrl } from '@/shared/reading/safe-url'

export interface NoteBlock {
  id: string
  type: string
  props: Record<string, unknown>
  content?: unknown
  children?: NoteBlock[]
}

export interface ResolvedWorkspaceAssetMeta {
  assetId?: string
  revision?: number
  kind?: string
  stylePreset?: string
  caption?: string
  previewUrl?: string
  materialId?: string
  sourceLocator?: number | string
  integrityMode?: string
}

export interface ParseNoteMarkdownOptions {
  workspaceAssetIds?: Set<string> | ReadonlySet<string>
  resolveWorkspaceAsset?: (assetId: string) => ResolvedWorkspaceAssetMeta | null | undefined
}

const LUCERN_ASSET_COMMENT_RE = /^<!--\s*lucern-asset:([A-Za-z0-9_-]{1,64})(?:@(\d+))?\s*-->$/
const MD_IMAGE_ALLOW_EMPTY_RE = /^!\[([^\]]*)\]\(([^)]*?)(?:\s+"[^"]*")?\)$/

function safeAcademicPreviewUrl(raw: unknown): string {
  const safe = safeNoteUrl(raw)
  if (!safe || !safe.startsWith('/') || safe.startsWith('//')) return ''
  if (safe.split('/').includes('..')) return ''
  return safe
}

/** Keep editor.md math, diagram fences, and D6 academicAsset round-trips intact while migrating Markdown. */
export function parseNoteMarkdown(
  markdown: string,
  parse: (text: string) => NoteBlock[],
  options?: ParseNoteMarkdownOptions
): NoteBlock[] {
  const result: NoteBlock[] = []
  const lines = markdown.replace(/\r\n/g, '\n').replace(/\r/g, '\n').split('\n')
  let prose: string[] = []
  const flush = () => {
    if (prose.join('\n').trim()) result.push(...parse(prose.join('\n')))
    prose = []
  }
  for (let index = 0; index < lines.length; index++) {
    const line = lines[index]
    const assetMatch = LUCERN_ASSET_COMMENT_RE.exec(line.trim())
    if (assetMatch) {
      flush()
      const assetId = assetMatch[1]
      const rev = assetMatch[2] ? Math.max(1, Number(assetMatch[2]) || 1) : 1
      let caption = ''
      let imgUrl = ''
      let look = index + 1
      if (look < lines.length && !lines[look].trim()) {
        look++
      }
      if (look < lines.length) {
        const imgMatch = MD_IMAGE_ALLOW_EMPTY_RE.exec(lines[look].trim())
        if (imgMatch) {
          caption = imgMatch[1].trim()
          imgUrl = imgMatch[2].trim()
          index = look
        }
      }

      const hasWorkspaceMatch = Boolean(options?.workspaceAssetIds?.has(assetId))
      const resolved = options?.resolveWorkspaceAsset?.(assetId) ?? null
      const existsInWorkspace = options?.resolveWorkspaceAsset
        ? Boolean(resolved) && (!options.workspaceAssetIds || hasWorkspaceMatch)
        : hasWorkspaceMatch

      if (existsInWorkspace) {
        const meta: Record<string, unknown> = {}
        if (resolved?.materialId) meta.materialId = String(resolved.materialId)
        if (resolved?.sourceLocator !== undefined && resolved.sourceLocator !== '') {
          meta.sourceLocator = resolved.sourceLocator
        }
        if (resolved?.integrityMode) meta.integrityMode = String(resolved.integrityMode)
        const previewUrl =
          safeAcademicPreviewUrl(imgUrl) || safeAcademicPreviewUrl(resolved?.previewUrl)
        result.push({
          id: crypto.randomUUID(),
          type: 'academicAsset',
          props: {
            assetId,
            revision: Math.max(1, Number(resolved?.revision ?? rev) || 1),
            kind: String(resolved?.kind || 'schematic'),
            stylePreset: String(resolved?.stylePreset || 'nature_double'),
            caption: caption || String(resolved?.caption || assetId),
            previewUrl,
            metadata: JSON.stringify(meta),
          },
          children: [],
        })
      } else {
        result.push({
          id: crypto.randomUUID(),
          type: 'image',
          props: {
            url: safeNoteUrl(imgUrl) || '',
            caption: caption || assetId,
          },
          children: [],
        })
      }
      continue
    }
    const formula = /^\s*\$\$(.*?)\$\$\s*$/.exec(line)
    if (formula) {
      flush()
      result.push({
        id: crypto.randomUUID(),
        type: 'math',
        props: { formula: formula[1] },
        children: [],
      })
      continue
    }
    if (/^\s*\$\$\s*$/.test(line)) {
      const end = lines.findIndex((next, n) => n > index && /^\s*\$\$\s*$/.test(next))
      if (end > index) {
        flush()
        result.push({
          id: crypto.randomUUID(),
          type: 'math',
          props: { formula: lines.slice(index + 1, end).join('\n') },
          children: [],
        })
        index = end
        continue
      }
    }
    const fence = /^\s*(`{3,}|~{3,})(\S*)\s*$/.exec(line)
    if (fence) {
      let end = index + 1
      const close = new RegExp(`^\\s*${fence[1][0]}{${fence[1].length},}\\s*$`)
      while (end < lines.length && !close.test(lines[end])) end++
      if (end < lines.length && ['mermaid', 'flow', 'seq'].includes(fence[2])) {
        flush()
        result.push({
          id: crypto.randomUUID(),
          type: 'learning',
          props: {
            kind: fence[2] === 'mermaid' ? 'mermaid' : 'legacy_diagram',
            markdown: lines.slice(index, end + 1).join('\n'),
            prompt: '',
            data: '{}',
            sourceUrl: '',
          },
          children: [],
        })
      } else prose.push(...lines.slice(index, end + 1))
      index = end
      continue
    }
    prose.push(line)
  }
  flush()
  const inlineMath = (blocks: NoteBlock[]) =>
    blocks.forEach(block => {
      if (block.type !== 'codeBlock' && Array.isArray(block.content)) {
        block.content = block.content.flatMap(raw => {
          const item = raw as { type: string; text?: string; styles?: Record<string, unknown> }
          if (item.type !== 'text' || item.styles?.code || !item.text) return [raw]
          const out: unknown[] = []
          let cursor = 0
          for (const match of item.text.matchAll(/(?<![\\$])\$(?!\s)([^$\n]+?)(?<!\s)\$(?!\$)/g)) {
            const inner = match[1]
            const afterIdx = match.index! + match[0].length
            const nextChar = item.text[afterIdx] ?? ''
            // Respect academic-latex-spec currency guards (`$50 to $100`, `$5 and $10`, `价格是$50到$100`).
            const hasLatexCmd = /\\[a-zA-Z]+|[\^_]/.test(inner)
            const looksCurrency =
              (/\d/.test(nextChar) && !hasLatexCmd) ||
              (/^\d/.test(inner) &&
                !hasLatexCmd &&
                !/[=<>±×÷·]/.test(inner) &&
                (/\s/.test(inner) || /[\u4e00-\u9fff]/.test(inner) || /^[\d.,]+[-–—,/]$/.test(inner)))
            if (looksCurrency) continue
            if (match.index! > cursor)
              out.push({ ...item, text: item.text.slice(cursor, match.index) })
            out.push({ type: 'inlineMath', props: { formula: inner } })
            cursor = afterIdx
          }
          if (cursor < item.text.length) out.push({ ...item, text: item.text.slice(cursor) })
          return out
        })
      }
      if (block.children) inlineMath(block.children)
    })
  inlineMath(result)
  return result
}
