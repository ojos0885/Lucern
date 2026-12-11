import { readFile } from 'node:fs/promises'
import path from 'node:path'
import { createHash } from 'node:crypto'
import workbooks from '@/lib/sample-workbooks.json'

export const dynamic = 'force-static'
export const dynamicParams = false
const assets = new Map<string, string>(
  Object.entries(workbooks).flatMap(([id, langs]) =>
    Object.entries(langs).map(([lang, preview]) => [`${id}-${lang}.pdf`, preview.sha256] as const)
  )
)

export function generateStaticParams() {
  return Array.from(assets.keys(), asset => ({ asset }))
}

export async function GET(_request: Request, { params }: { params: Promise<{ asset: string }> }) {
  const { asset } = await params
  const sha256 = assets.get(asset)
  if (!sha256) return new Response(null, { status: 404 })
  const directory = path.resolve(process.cwd(), '../deeptutor/services/practice/assets')
  const pdf = await readFile(path.join(directory, asset))
  if (createHash('sha256').update(pdf).digest('hex') !== sha256)
    throw new Error('Sample PDF digest mismatch')
  return new Response(new Uint8Array(pdf), {
    headers: {
      'Content-Type': 'application/pdf',
      'Content-Disposition': `inline; filename="${asset}"`,
      'X-Content-Type-Options': 'nosniff',
      ETag: `"${sha256}"`,
    },
  })
}
