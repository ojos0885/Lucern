import { readdirSync, readFileSync } from 'node:fs'
import path from 'node:path'
import ts from 'typescript'
import { expect, it } from 'vitest'

// Chromium applies a button's default action after the click handler and its
// microtasks. React can reuse that exact element as a submit button when a
// pending request is cancelled. Distinct keys detach the original control.
function scan(source: string, file: string) {
  const collisions: string[] = []
  const tree = ts.createSourceFile(file, source, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX)
  const report = (node: ts.Node) => {
    const { line } = tree.getLineAndCharacterOfPosition(node.getStart(tree))
    collisions.push(`${file}:${line + 1}`)
  }
  function native(node: ts.Expression) {
    while (ts.isParenthesizedExpression(node)) node = node.expression
    if (!ts.isJsxElement(node) && !ts.isJsxSelfClosingElement(node)) return
    const el = ts.isJsxElement(node) ? node.openingElement : node
    if (el.tagName.getText(tree) !== 'button') return
    const attr = (name: string) =>
      el.attributes.properties.find(
        (a): a is ts.JsxAttribute => ts.isJsxAttribute(a) && a.name.getText(tree) === name
      )?.initializer
    const kind = attr('type'),
      key = attr('key')
    if (!kind && !el.getText(tree).includes('type=')) {
      let parent: ts.Node | undefined = el.parent
      while (
        parent &&
        !(ts.isJsxElement(parent) && parent.openingElement.tagName.getText(tree) === 'form')
      )
        parent = parent.parent
      if (!parent) return
    }
    return {
      type: kind && ts.isStringLiteral(kind) ? kind.text : kind ? undefined : 'submit',
      key: key && ts.isStringLiteral(key) ? key.text : undefined,
    }
  }
  function visit(node: ts.Node) {
    if (ts.isConditionalExpression(node)) {
      const yes = native(node.whenTrue),
        no = native(node.whenFalse)
      if (
        yes &&
        no &&
        yes.key === no.key &&
        yes.type &&
        no.type &&
        (yes.type === 'submit') !== (no.type === 'submit')
      )
        report(node)
      if (
        ts.isJsxExpression(node.parent) &&
        ts.isJsxAttribute(node.parent.parent) &&
        node.parent.parent.name.getText(tree) === 'type' &&
        (ts.isJsxOpeningElement(node.parent.parent.parent.parent) ||
          ts.isJsxSelfClosingElement(node.parent.parent.parent.parent)) &&
        node.parent.parent.parent.parent.tagName.getText(tree) === 'button' &&
        [node.whenTrue, node.whenFalse].every(ts.isStringLiteral) &&
        [node.whenTrue, node.whenFalse].filter(x => ts.isStringLiteral(x) && x.text === 'submit')
          .length === 1
      )
        report(node)
    }
    ts.forEachChild(node, visit)
  }
  visit(tree)
  return collisions
}

it('detects submit buttons that reuse the cancel element across a conditional', () => {
  for (const source of [
    '<form>{busy?<button type="button"/>:<button type="submit"/>}</form>',
    '<form>{busy?(<button type="button"/>):(<button>Run</button>)}</form>',
    '<button type={active?"submit":"button"} />',
  ])
    expect(scan(source, 'fixture.tsx')).toEqual(['fixture.tsx:1'])
  expect(
    scan(
      '<form>{busy?<button key="cancel" type="button"/>:<button key="send" type="submit"/>}</form>',
      'ok.tsx'
    )
  ).toEqual([])
})

it('keeps form actions distinct across desktop screens', () => {
  const collisions: string[] = []
  function walk(dir: string) {
    for (const row of readdirSync(dir, { withFileTypes: true })) {
      const file = path.join(dir, row.name)
      if (row.isDirectory() && !['node_modules', 'tests', '__tests__'].includes(row.name))
        walk(file)
      if (!row.isFile() || !file.endsWith('.tsx') || /\.(spec|test)\./.test(file)) continue
      const source = readFileSync(file, 'utf8')
      if (source.includes('<button') && (source.includes('submit') || source.includes('<form')))
        collisions.push(...scan(source, file))
    }
  }
  for (const dir of ['app', 'components', 'context', 'features', 'hooks', 'lib', 'shared'])
    walk(dir)
  expect(collisions).toEqual([])
}, 30000)
