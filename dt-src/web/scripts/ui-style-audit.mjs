import fs from 'node:fs'
import path from 'node:path'
import postcss from 'postcss'
import ts from 'typescript'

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
  literalCssMs: /(?<![\w.-])(?:\d+(?:\.\d+)?|\.\d+)ms\b/g,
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

function countEmojiUiChrome(file, source) {
  if (!emojiChromeRe.test(source)) return 0
  emojiChromeRe.lastIndex = 0
  const ast = ts.createSourceFile(
    file,
    source,
    ts.ScriptTarget.Latest,
    true,
    file.endsWith('x') ? ts.ScriptKind.TSX : ts.ScriptKind.TS
  )
  let count = 0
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
        if (!excluded) count += hits.length
      }
    }
    ts.forEachChild(node, visit)
  }
  visit(ast)
  return count
}

function countUnguardedPulseAnim(cleanBody) {
  if (!pulseAnimRe.test(cleanBody)) return 0
  pulseAnimRe.lastIndex = 0
  let count = 0
  for (const line of cleanBody.split(/\r?\n/)) {
    const hits = [...line.matchAll(pulseAnimRe)]
    if (hits.length > 0 && !line.includes('motion-reduce:animate-none')) {
      count += hits.length
    }
  }
  return count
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
 * @returns {{ debt: Record<string, number>, violations: string[] }}
 */
export function auditStyles(web) {
  const files = []
  for (const root of sourceRoots) walk(path.join(web, root), files)
  const keyframes = new Map(),
    emitted = new Map(),
    consumed = new Set()
  const violations = [],
    debt = {
      ...Object.fromEntries(Object.keys(metrics).map(k => [k, 0])),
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
    for (const [key, rule] of Object.entries(metrics)) {
      if (
        (key === 'literalCssMs' && !css) ||
        (css && !['staticWillChange', 'literalCssMs'].includes(key))
      )
        continue
      const target =
        !css && ['aiSlopPurple', 'arbitraryRgbaShadow', 'aiSlopCopy'].includes(key)
          ? jsCleanBody
          : body
      debt[key] += [...target.matchAll(rule)].length
    }
    if (!css) {
      debt.emojiUiChrome += countEmojiUiChrome(file, source)
      debt.unguardedPulseAnim += countUnguardedPulseAnim(jsCleanBody)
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
    if (css) {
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
      const sheet = postcss.parse(source, { from: file })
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
