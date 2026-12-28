import { readFileSync, readdirSync } from 'node:fs'
import path from 'node:path'
import ts from 'typescript'
import { expect, it } from 'vitest'
import { requestedReadingUnit } from '@/lib/learning-routes'

it('recognizes all page keys emitted by built-in desktop reading links', () => {
  const used = ['unit', 'page', 'locator']
  for (const key of used) {
    expect(requestedReadingUnit(new URLSearchParams([[key, '340']]))).toBe('340')
  }
  expect(requestedReadingUnit(new URLSearchParams('page=3&locator=1&unit=5'))).toBe('5')
  expect(requestedReadingUnit(new URLSearchParams('page=12&locator=1'))).toBe('12')
  expect(requestedReadingUnit(new URLSearchParams('unit=&page=&locator=7'))).toBe('7')
  expect(requestedReadingUnit(new URLSearchParams('material=book'))).toBe('')
})

it('measures the course workspace separately from the existing reader without raising its cap', () => {
  const budgets = readFileSync('scripts/route_budgets.mjs', 'utf8')
  for (const [route, limit] of [
    ['/learning/study/[courseId]', 340],
    ['/learning/reading/[workspaceId]/sessions/[sessionId]', 1220],
  ] as const) {
    const entry = budgets.split(`route: "${route}"`)[1]?.split('}')[0]
    expect(entry).toContain('requestPath:')
    const budget = Number(entry?.match(/budgetKb:\s*([\d_]+)/)?.[1]?.replaceAll('_', ''))
    expect(budget).toBeGreaterThan(0)
    expect(budget).toBeLessThanOrEqual(limit)
  }
})

it('keeps PDF.js and its renderer out of static imports on every desktop surface', () => {
  const bad: string[] = []
  for (const root of ['app', 'components', 'features', 'lib', 'shared', 'hooks', 'context']) {
    for (const relative of readdirSync(root, { recursive: true, encoding: 'utf8' })) {
      if (!/\.[jt]sx?$/.test(relative) || relative.endsWith('.d.ts')) continue
      const file = path.join(root, relative)
      const code = readFileSync(file, 'utf8')
      if (!/(?:pdfjs-dist|PdfDocumentView)/.test(code)) continue
      const source = ts.createSourceFile(file, code, ts.ScriptTarget.Latest, false)
      for (const node of source.statements) {
        if (!ts.isImportDeclaration(node) && !ts.isExportDeclaration(node)) continue
        if (ts.isImportDeclaration(node) ? node.importClause?.isTypeOnly : node.isTypeOnly) continue
        const spec = node.moduleSpecifier
        if (!spec || !ts.isStringLiteral(spec)) continue
        if (/^(?:pdfjs-dist(?:\/.*)?|.*\/PdfDocumentView(?:\.tsx)?)$/.test(spec.text)) {
          bad.push(file)
        }
      }
    }
  }
  expect(bad).toEqual([])
})
