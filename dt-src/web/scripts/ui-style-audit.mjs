import { spawnSync } from 'node:child_process'
import { fileURLToPath, pathToFileURL } from 'node:url'
import fs from 'node:fs'
import path from 'node:path'
import postcss from 'postcss'
import ts from 'typescript'
import { ratchetAgainstGit } from './ui-ratchet.mjs'

const sourceRoots = ['app', 'components', 'features', 'shared', 'lib', 'hooks', 'context']
const palettes =
  /\b(?:bg|text|border|ring|fill|stroke|from|via|to|divide|outline|shadow)-(?:slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose)-\d{2,3}\b/g
const metrics = {
  palette: palettes,
  dark: /\bdark:/g,
  mutedOpacity: /\btext-muted-foreground\/(?:[0-6]?\d|7[0-5])\b/g,
  mutedOpacity40to70: /\btext-muted-foreground\/(?:[4-6]\d|70)\b/g,
  tinyInteger: /\btext-\[(?:9|10|11)px\]/g,
  tinyIncludingDecimal: /\btext-\[(?:9|10|11)(?:\.\d+)?px\]/g,
  transitionAll: /\btransition-all\b/g,
  staticWillChange:
    /\bwill-change\s*:\s*(?!auto\b)[\w,-]+|\bwill-change-(?:transform|opacity|scroll|contents|\[)/g,
  aiSlopPurple:
    /\b(?:bg|text|border|ring|fill|stroke|from|via|to|divide|outline|shadow)-(?:violet|indigo|purple|fuchsia)-\d{2,3}\b/g,
  arbitraryRgbaShadow: /\bshadow-\[[^\]]*rgba\(/g,
  aiSlopCopy:
    /\b(?:unlock your|supercharge your|revolutionize|game[- ]changing|seamless(?:ly)? unlock|next[- ]gen AI|elevate your learning)\b/gi,
}

const emojiChromeRe =
  /[\u{1F300}-\u{1FAFF}\u{26A0}-\u{26A1}\u{2705}\u{2728}\u{274C}\u{274E}\u{2753}-\u{2755}\u{2757}\u{2795}-\u{2797}\u{2B50}\u{2B55}\u{231A}-\u{231B}\u{23E9}-\u{23F3}\u{23F8}-\u{23FA}]/gu
const pulseAnimRe = /\banimate-(?:pulse|bounce|ping|spin)\b/g
const forbiddenMediaEngineRe = /^(?:remotion|@remotion\/|three(?:\/|$)|@react-three\/|@ffmpeg\/)/

function stripJsComments(source) {
  let out = ''
  let i = 0
  const n = source.length
  while (i < n) {
    const ch = source[i]
    const next = source[i + 1]
    if (ch === '/' && next === '/') {
      i += 2
      while (i < n && source[i] !== '\n') i++
      continue
    }
    if (ch === '/' && next === '*') {
      i += 2
      while (i < n && !(source[i] === '*' && source[i + 1] === '/')) {
        if (source[i] === '\n') out += '\n'
        i++
      }
      i += 2
      continue
    }
    if (ch === "'" || ch === '"' || ch === '`') {
      const quote = ch
      out += ch
      i++
      while (i < n) {
        const c = source[i]
        out += c
        i++
        if (c === '\\' && i < n) {
          out += source[i]
          i++
        } else if (c === quote) {
          break
        }
      }
      continue
    }
    out += ch
    i++
  }
  return out
}

function collectEmojiUiChrome(file, source, findings) {
  if (!emojiChromeRe.test(source)) return
  emojiChromeRe.lastIndex = 0
  const ast = ts.createSourceFile(
    file,
    source,
    ts.ScriptTarget.Latest,
    true,
    file.endsWith('x') ? ts.ScriptKind.TSX : ts.ScriptKind.TS
  )
  const visit = node => {
    if (ts.isVariableDeclaration(node) && node.name.getText(ast) === 'EMBLEMS') return
    if (ts.isRegularExpressionLiteral(node)) return
    if (
      ts.isStringLiteral(node) ||
      ts.isNoSubstitutionTemplateLiteral(node) ||
      ts.isTemplateHead(node) ||
      ts.isTemplateMiddle(node) ||
      ts.isTemplateTail(node) ||
      ts.isJsxText(node)
    ) {
      const text = ts.isJsxText(node) ? node.getText(ast) : node.text
      const hits = [...text.matchAll(emojiChromeRe)]
      if (hits.length > 0) {
        const parent = node.parent
        let excluded = false
        if (parent && ts.isPropertyAssignment(parent)) {
          const propName = parent.name.getText(ast).replace(/['"]/g, '')
          if (propName === 'emoji' || propName === 'defaultEmoji') excluded = true
        } else if (
          parent &&
          ts.isBinaryExpression(parent) &&
          /\bemoji\b|defaultEmoji/i.test(parent.getText(ast))
        ) {
          excluded = true
        } else if (parent && ts.isCallExpression(parent) && parent.arguments.includes(node)) {
          const callee = parent.expression
          if (
            ts.isPropertyAccessExpression(callee) &&
            ['includes', 'indexOf', 'lastIndexOf', 'startsWith', 'endsWith'].includes(
              callee.name.text
            )
          ) {
            excluded = true
          } else {
            const calleeText = callee.getText(ast)
            if (calleeText === 'setEmoji' || calleeText.endsWith('.setEmoji')) {
              excluded = true
            } else if (
              calleeText === 'useState' &&
              parent.parent &&
              ts.isVariableDeclaration(parent.parent) &&
              /\bemoji\b/i.test(parent.parent.name.getText(ast))
            ) {
              excluded = true
            }
          }
        }
        if (!excluded) {
          const line = ast.getLineAndCharacterOfPosition(node.getStart(ast)).line + 1
          for (const [token] of hits) findings.push({ metric: 'emojiUiChrome', token, line })
        }
      }
    }
    ts.forEachChild(node, visit)
  }
  visit(ast)
}

// Read declaration values, so selector IDs, comments, quoted content and SVG
// fragments such as url(#abc) cannot be mistaken for colors or durations.
function cssDebt(rel, sheet) {
  const hits = []
  sheet.walkDecls(decl => {
    const prop = decl.prop.toLowerCase()
    // Only the generator owns these definitions. A consumer (even in this
    // file), or an identically named module elsewhere, still gets checked.
    if (rel === 'app/design-tokens.css' && prop.startsWith('--')) return
    const value = decl.value.replace(
      /url\((?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[^)])*\)|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\/\*[\s\S]*?\*\//gi,
      ' '
    )
    const add = (metric, token) => hits.push({
      metric, token, line: decl.source.start.line,
      owner: (decl.parent.selector ?? '') + ' ' + prop,
    })
    if (/^(?:font(?:-size)?|--.*(?:font-size|text-size)|--dt-text-[\w-]+)$/.test(prop)) {
      // A font shorthand can also include a line-height after the slash.
      const size = prop === 'font' ? value.split('/')[0] : value
      for (const [token, number, unit] of size.matchAll(/(?<![\w.-])(\d*\.?\d+)(px|rem)\b/gi)) {
        if (Number(number) < (unit.toLowerCase() === 'px' ? 12 : 0.75)) add('cssTinyFont', token)
      }
    }
    for (const [token] of value.matchAll(/#(?:[\da-f]{8}|[\da-f]{6}|[\da-f]{3,4})(?![\w-])/gi))
      add('cssHexColor', token)
    for (const [token, unit] of value.matchAll(/(?<![\w.-])[+-]?\d*\.?\d+(ms|s)\b/gi))
      add(unit.toLowerCase() === 'ms' ? 'literalCssMs' : 'literalCssSeconds', token)
    if (prop.includes('shadow') || (prop === 'filter' && /drop-shadow\(/i.test(value))) {
      for (const [token] of value.matchAll(/\brgba?\(\s*[\d.][^)]*\)/gi))
        add('cssRgbaShadow', token)
    }
    if (prop === 'will-change' && !/^auto\b/i.test(value)) add('staticWillChange', value)
    if (/^transition(?:-property)?$/.test(prop) && /\ball\b/i.test(value)) add('transitionAll', 'all')
  })
  return hits
}

function scriptDebt(file, source, clean) {
  const hits = []
  for (const [metric, rule] of Object.entries(metrics)) {
    const target = ['aiSlopPurple', 'arbitraryRgbaShadow', 'aiSlopCopy'].includes(metric)
      ? clean
      : source
    for (const match of target.matchAll(rule)) {
      hits.push({ metric, token: match[0], line: target.slice(0, match.index).split('\n').length })
    }
  }
  collectEmojiUiChrome(file, source, hits)
  if (/\banimate-/.test(clean)) {
    clean.split(/\r?\n/).forEach((line, i) => {
      if (line.includes('motion-reduce:animate-none')) return
      for (const [token] of line.matchAll(pulseAnimRe))
        hits.push({ metric: 'unguardedPulseAnim', token, line: i + 1 })
    })
  }
  return hits
}

// Match per file and occurrence, independent of line numbers. Removing debt
// in another file or changing one hardcoded color to another buys no credit.
function addedStyleDebt(previous, current) {
  const key = hit => JSON.stringify([hit.metric, hit.owner, hit.token])
  const counts = new Map()
  for (const hit of previous) counts.set(key(hit), (counts.get(key(hit)) ?? 0) + 1)
  return current.filter(hit => {
    const id = key(hit)
    const remaining = counts.get(id)
    if (!remaining) return true
    counts.set(id, remaining - 1)
    return false
  })
}

// Include unstaged, staged and untracked files. CI can supply the merge base
// through UI_BASE_SHA. Source archives without Git still run the full ratchet.
function changedSources(web, base) {
  const run = (...args) => spawnSync('git', ['--no-optional-locks', ...args], {
    cwd: web, encoding: 'utf8', windowsHide: true, maxBuffer: 32 * 1024 * 1024,
  })
  const prefix = run('rev-parse', '--show-prefix')
  if (prefix.status !== 0) {
    if (base) throw Error('Unavailable UI comparison revision: ' + base)
    return new Map()
  }
  const git = (...args) => {
    const result = run(...args)
    if (result.status !== 0) throw Error('UI comparison failed: ' + (result.stderr || result.error))
    return result.stdout
  }
  const rev = git('rev-parse', '--verify', '--end-of-options', (base || 'HEAD') + '^{commit}').trim()
  const paths = git('diff', '--relative', '--name-status', '-z', '--diff-filter=AMT',
    '--no-renames', rev, '--', ...sourceRoots).split('\0')
  const changed = new Map()
  for (let i = 0; i + 1 < paths.length; i += 2) {
    const rel = paths[i + 1]
    if (!/\.(?:[cm]?[jt]sx?|css)$/.test(rel)) continue
    changed.set(rel, paths[i] === 'A' ? '' : git('show', rev + ':' + prefix.stdout.trim() + rel))
  }
  const others = git('ls-files', '--others', '--exclude-standard', '-z', '--', ...sourceRoots)
  for (const rel of others.split('\0')) if (rel) changed.set(rel, '')
  return changed
}

function walk(root, files) {
  if (!fs.existsSync(root)) return
  for (const item of fs.readdirSync(root, { withFileTypes: true })) {
    const file = path.join(root, item.name)
    if (item.isDirectory()) walk(file, files)
    else if (/\.(?:[cm]?[jt]sx?|css)$/.test(item.name)) files.push(file)
  }
}

/**
 * @param {string} web
 * @param {{base?: string, previous?: Map<string, string>}} options
 * @returns {{ debt: Record<string, number>, violations: string[] }}
 */
export function auditStyles(web, { base, previous } = {}) {
  const changed = previous ?? (base || fs.existsSync(path.join(web, 'scripts/ui-debt-ratchet.json'))
    ? changedSources(web, base || process.env.UI_BASE_SHA)
    : new Map())
  const files = []
  for (const root of sourceRoots) walk(path.join(web, root), files)
  const keyframes = new Map(),
    emitted = new Map(),
    consumed = new Set()
  const violations = [],
    debt = {
      ...Object.fromEntries(Object.keys(metrics).map(k => [k, 0])),
      cssTinyFont: 0,
      cssHexColor: 0,
      cssRgbaShadow: 0,
      literalCssMs: 0,
      literalCssSeconds: 0,
      emojiUiChrome: 0,
      unguardedPulseAnim: 0,
    }
  const at = (file, line) => path.relative(web, file).replaceAll('\\', '/') + ':' + line
  for (const file of files) {
    const source = fs.readFileSync(file, 'utf8'),
      css = file.endsWith('.css'),
      rel = path.relative(web, file).replaceAll('\\', '/')
    const body = css ? source.replace(/\/\*[\s\S]*?\*\//g, '') : source
    const jsCleanBody = css ? body : stripJsComments(source)
    const sheet = css ? postcss.parse(source, { from: file }) : null
    const hits = sheet ? cssDebt(rel, sheet) : scriptDebt(rel, source, jsCleanBody)
    for (const { metric } of hits) debt[metric]++
    if (changed.has(rel)) {
      const before = changed.get(rel)
      const oldHits = css
        ? cssDebt(rel, postcss.parse(before, { from: file }))
        : scriptDebt(rel, before, stripJsComments(before))
      for (const { metric, token, line } of addedStyleDebt(oldHits, hits))
        violations.push(at(file, line) + ' new ' + metric + ': ' + token)
    }
    if (!css) {
      if (/feTurbulence/i.test(jsCleanBody)) {
        violations.push(at(file, 1) + ' feTurbulence is only allowed in app/study.css (U6)')
      }
      if (/(?:remotion|three|@ffmpeg)/i.test(source)) {
        const pre = ts.preProcessFile(source, true, true)
        for (const imp of pre.importedFiles) {
          if (forbiddenMediaEngineRe.test(imp.fileName)) {
            const line = source.slice(0, imp.pos).split('\n').length
            violations.push(
              at(file, line) + ' forbidden heavy media engine import "' + imp.fileName + '" (U7)'
            )
          }
        }
      }
    }
    for (const match of body.matchAll(/\[(data-liquid-[\w-]+)/g)) consumed.add(match[1])
    for (const match of body.matchAll(/(?:dataset\.|dataset\[['"])(liquid[A-Z]\w*)/g))
      consumed.add('data-' + match[1].replace(/[A-Z]/g, c => '-' + c.toLowerCase()))
    if (/var\(\s*--font-geist-/.test(body))
      violations.push(at(file, 1) + ' undefined font variable')
    if (css && /var\(\s*--font-mono\b/.test(body))
      violations.push(at(file, 1) + ' undefined --font-mono variable (use --dt-font-mono)')
    if (css && /\b(?:SimSun|Microsoft YaHei|Microsoft JhengHei|PMingLiU|STSong)\b/.test(body))
      violations.push(at(file, 1) + ' forbidden legacy CJK font fallback (RL-4)')
    if (sheet) {
      if (rel !== 'app/study.css' && /feTurbulence/i.test(body)) {
        violations.push(at(file, 1) + ' feTurbulence is only allowed in app/study.css (U6)')
      }
      if (rel === 'app/study.css') {
        const decoded = body.replace(/%[0-9A-Fa-f]{2}/g, m => {
          try {
            return decodeURIComponent(m)
          } catch {
            return m
          }
        })
        for (const tag of decoded.matchAll(/<feColorMatrix\b[^>]*>/gi)) {
          const valMatch = tag[0].match(/values\s*=\s*(['"])([^'"]+)\1/i)
          if (!valMatch) continue
          const nums = valMatch[2].trim().split(/[\s,]+/).map(Number)
          if (nums.length === 20) {
            const alpha = nums[18]
            if (!Number.isFinite(alpha) || alpha < 0 || alpha > 0.035) {
              violations.push(
                at(file, 1) + ' feColorMatrix alpha ' + alpha + ' exceeds 0.035 (U6)'
              )
            }
          }
        }
      }
      sheet.walkAtRules('keyframes', r => {
        const previous = keyframes.get(r.params)
        if (previous)
          violations.push(
            at(file, r.source.start.line) +
              ' duplicate @keyframes ' +
              r.params +
              ' also ' +
              previous
          )
        keyframes.set(r.params, at(file, r.source.start.line))
      })
      sheet.walkAtRules('media', r => {
        if (!r.params.includes('prefers-reduced-motion')) return
        r.walkRules(node => {
          if (
            node.selectors?.some(sel => /^\*(?:::{0,1}(?:before|after))?$/.test(sel.trim())) &&
            node.nodes.some(d => d.type === 'decl' && /^(?:animation|transition)/.test(d.prop))
          )
            violations.push(at(file, node.source.start.line) + ' universal reduced-motion override')
        })
      })
      continue
    }
    if (!file.endsWith('tsx') || !/data-liquid-|liquid-(?:button|primary)|active:scale-/.test(source)) continue
    const ast = ts.createSourceFile(file, source, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX)
    const visit = n => {
      if (ts.isJsxOpeningElement(n) || ts.isJsxSelfClosingElement(n)) {
        const props = n.attributes.properties.filter(ts.isJsxAttribute)
        let pressed = false,
          cls = null
        for (const prop of props) {
          const name = prop.name.getText(ast)
          if (name === 'className') cls = prop
          if (!name.startsWith('data-liquid-')) continue
          if (!emitted.has(name)) emitted.set(name, [])
          emitted
            .get(name)
            .push(at(file, ast.getLineAndCharacterOfPosition(prop.getStart(ast)).line + 1))
          if (
            name === 'data-liquid-control' &&
            /["'](?:button|primary|icon|tab)["']/.test(prop.initializer?.getText(ast) ?? '')
          )
            pressed = true
        }
        if (cls && (pressed || /(?:^|[^\w-])liquid-(?:button|primary)\b/.test(cls.getText(ast)))) {
          const text = cls.getText(ast)
          for (const hit of text.matchAll(/(?<![\w-])active:scale-(?:\[[^\]]+\]|\d+(?:\.\d+)?)/g)) {
            const start = cls.getStart(ast) + hit.index
            violations.push(
              at(file, ast.getLineAndCharacterOfPosition(start).line + 1) +
                ' double press transform'
            )
          }
        }
      }
      ts.forEachChild(n, visit)
    }
    visit(ast)
  }
  for (const [name, rows] of emitted)
    if (!consumed.has(name)) {
      for (const location of rows) violations.push(location + ' unused ' + name)
    }
  const studyCssPath = path.join(web, 'app/study.css')
  if (fs.existsSync(studyCssPath)) {
    const studySheet = postcss.parse(fs.readFileSync(studyCssPath, 'utf8'), { from: studyCssPath })
    let hasReducedTransparency = false
    studySheet.walkAtRules('media', r => {
      if (!/prefers-reduced-transparency\s*:\s*reduce/i.test(r.params)) return
      r.walkDecls('backdrop-filter', d => {
        if (/^none\b/i.test(d.value.trim())) hasReducedTransparency = true
      })
    })
    if (!hasReducedTransparency) {
      violations.push(
        'app/study.css: missing @media (prefers-reduced-transparency: reduce) with backdrop-filter: none (U5b)'
      )
    }
  }
  const pkgPath = path.join(web, 'package.json')
  if (fs.existsSync(pkgPath)) {
    const pkg = JSON.parse(fs.readFileSync(pkgPath, 'utf8'))
    const deps = { ...(pkg.dependencies ?? {}), ...(pkg.devDependencies ?? {}) }
    for (const dep of Object.keys(deps)) {
      if (forbiddenMediaEngineRe.test(dep)) {
        violations.push('package.json: forbidden heavy media engine dependency "' + dep + '" (U7)')
      }
    }
  }
  const iframePath = path.join(web, 'lib/iframe-html.ts')
  if (fs.existsSync(iframePath)) {
    const iframe = fs.readFileSync(iframePath, 'utf8')
    if (
      /https?:\/\/(?:cdn\.jsdelivr\.net|unpkg\.com)|["'](?:gemini|snow|glacier)["']|#2563eb/i.test(
        iframe
      )
    )
      violations.push(
        'lib/iframe-html.ts: inline frame must use local assets and active theme tokens'
      )
  }
  return { debt, violations }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const web = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
  const args = process.argv.slice(2)
  if (args.length && (args.length !== 2 || args[0] !== '--base' || !args[1]))
    throw Error('Usage: node scripts/ui-style-audit.mjs [--base <revision>]')
  const base = args[1] || process.env.UI_BASE_SHA
  const { debt, violations } = auditStyles(web, { base })
  const baseline = JSON.parse(fs.readFileSync(path.join(web, 'scripts/ui-debt-ratchet.json'), 'utf8'))
  violations.push(...ratchetAgainstGit(web, baseline, base))
  for (const [name, count] of Object.entries(debt)) {
    const cap = baseline.limits[name]
    if (!Number.isInteger(cap) || count > cap)
      violations.push(name + ' debt grew to ' + count + ' (limit ' + cap + ')')
  }
  console.log(JSON.stringify({ debt, violations }, null, 2))
  if (violations.length) process.exitCode = 1
}
