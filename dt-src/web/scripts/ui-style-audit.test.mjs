import assert from 'node:assert/strict'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import test from 'node:test'
import { auditStyles } from './ui-style-audit.mjs'

function audit(t, files, previous = {}) {
  const web = fs.mkdtempSync(path.join(os.tmpdir(), 'lucern-style-'))
  t.after(() => fs.rmSync(web, { recursive: true, force: true }))
  for (const [rel, text] of Object.entries(files)) {
    const file = path.join(web, rel)
    fs.mkdirSync(path.dirname(file), { recursive: true })
    fs.writeFileSync(file, text)
  }
  return auditStyles(web, { previous: new Map(Object.entries(previous)) })
}

test('counts CSS font sizes, hex colors, shadows and both time units in declarations', t => {
  const { debt } = audit(t, {
    'app/mixed.css': [
      '.a { font-size: 8px; color: #abc; border: 1px solid #ABCd; }',
      '.b { font: 600 11.5px/15px sans-serif; background: linear-gradient(#abcdef, #12345678); }',
      '.c { font-size: .6875rem; transition: opacity .2s, color 120ms; }',
      '.d { animation: slide 1s -0.5s; --delay: 12.5ms; box-shadow: 0 1px rgba(0,0,0,.4); }',
    ].join('\n'),
  })
  assert.equal(debt.cssTinyFont, 3)
  assert.equal(debt.cssHexColor, 4)
  assert.equal(debt.literalCssMs, 2)
  assert.equal(debt.literalCssSeconds, 3)
  assert.equal(debt.cssRgbaShadow, 1)
})

test('ignores quoted text, URLs, IDs, comments, normal text and non-font lengths', t => {
  const { debt } = audit(t, {
    'components/Fine.module.css': [
      '/* font-size: 7px; color: #abc; animation: x 2s; */',
      '#abc { font: 500 12px/11px sans-serif; padding: 8px; mask: url(#abc); }',
      '.x { content: "#fff 1s 120ms"; color: var(--primary); font-size: var(--dt-text-caption); }',
      '.y { background: url("data:image/svg+xml,#fff"); animation: slide var(--dt-duration-short); }',
    ].join('\n'),
  })
  assert.deepEqual(Object.values(debt).filter(Boolean), [])
})

test('exempts only generated token definitions, never consumer declarations or lookalike files', t => {
  const tokens = ':root { --ink: #abc; --dt-text-small: 10px; --short: 120ms; --long: .4s; }'
  const { debt } = audit(t, {
    'app/design-tokens.css': tokens + ' .handwritten { color: #fff; }',
    'features/design-tokens.css': tokens,
  })
  assert.equal(debt.cssHexColor, 2)
  assert.equal(debt.cssTinyFont, 1)
  assert.equal(debt.literalCssMs, 1)
  assert.equal(debt.literalCssSeconds, 1)
})

test('checks additions by file, declaration and occurrence, even when project totals fall', t => {
  const previous = {
    'app/removed.css': '.old { color: #ccc; background: #fff; font-size: 9px; }',
    'app/edited.css': '.keep { color: #aaa; } .replace { color: #bbb; }',
    'app/new.css': '',
    'components/Card.tsx': 'const cls = "bg-slate-500"',
  }
  const { violations } = audit(t, {
    'app/removed.css': '',
    'app/edited.css': '\n.keep { color: #aaa; }\n.replace { color: #ccc; }',
    'app/new.css': '.new { font-size: 9px; }',
    'components/Card.tsx': 'const cls = "bg-slate-500 bg-slate-500"',
  }, previous)
  assert.deepEqual(violations.sort(), [
    'app/edited.css:3 new cssHexColor: #ccc',
    'app/new.css:1 new cssTinyFont: 9px',
    'components/Card.tsx:1 new palette: bg-slate-500',
  ])
})
