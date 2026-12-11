import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import ts from 'typescript'

const web = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const app = path.dirname(web)
const verbs = new Set(['get', 'put', 'post', 'delete', 'options', 'head', 'patch', 'trace'])
const fetchNames = new Set(['fetch', 'fetchImpl', 'apiFetch', 'nativeJson', 'apiUrl'])
const ignoreDirectories = new Set([
  '.next',
  'node_modules',
  'tests',
  'test',
  'scripts',
  'public',
  'dist',
  'build',
  'contracts',
  'coverage',
  'test-results',
  'playwright-report',
])

function walkFiles(root) {
  return fs.readdirSync(root, { withFileTypes: true }).flatMap(entry => {
    const full = path.join(root, entry.name)
    if (entry.isDirectory())
      return ignoreDirectories.has(entry.name) || entry.name.startsWith('.') ? [] : walkFiles(full)
    return entry.isFile() && /\.[cm]?[jt]sx?$/.test(entry.name) && !entry.name.endsWith('.d.ts')
      ? [full]
      : []
  })
}

const UNKNOWN = '{}'
function combine(left, right) {
  return [...new Set(left.flatMap(prefix => right.map(suffix => prefix + suffix)))]
}

function patterns(node, bindings, seen = new Set()) {
  if (!node || seen.has(node)) return [UNKNOWN]
  const nested = child => patterns(child, bindings, new Set([...seen, node]))
  if (ts.isStringLiteralLike(node)) return [node.text]
  if (ts.isConditionalExpression(node)) return [...nested(node.whenTrue), ...nested(node.whenFalse)]
  if (ts.isParenthesizedExpression(node) || ts.isAsExpression(node) || ts.isNonNullExpression(node))
    return nested(node.expression)
  if (ts.isBinaryExpression(node) && node.operatorToken.kind === ts.SyntaxKind.PlusToken) {
    return combine(nested(node.left), nested(node.right))
  }
  if (ts.isTemplateExpression(node)) {
    return node.templateSpans.reduce(
      (values, span) => combine(values, nested(span.expression)).map(s => s + span.literal.text),
      [node.head.text]
    )
  }
  if (ts.isIdentifier(node) && bindings.has(node.text)) return nested(bindings.get(node.text))
  if (
    ts.isCallExpression(node) &&
    ['apiUrl', 'scopedUrl', 'withWorkspace'].includes(node.expression.getText())
  )
    return nested(node.arguments[0])
  if (ts.isNewExpression(node) && node.expression.getText() === 'URL')
    return nested(node.arguments?.[0])
  return [UNKNOWN]
}

function routeShape(input) {
  // Desktop and the browser extension prefix templates with their configured origin.
  const relative = input.replace(/^\{\}(?=\/api\/)/, '')
  if (!relative.startsWith('/api/')) return null
  return relative.split(/[?#]/, 1)[0].replace(/\/$/, '')
}

function segmentsMatch(candidate, declared) {
  const actual = candidate.split('/')
  const expected = declared.split('/')
  if (actual.length !== expected.length) return false
  return actual.every((part, index) => {
    const spec = expected[index]
    if (part === UNKNOWN || /^\{[^}]+\}$/.test(spec)) return true
    if (part.includes(UNKNOWN)) {
      const fragments = part.split(UNKNOWN)
      return spec.startsWith(fragments[0]) && spec.endsWith(fragments.at(-1))
    }
    return spec === part
  })
}

function collectsBindings(scope) {
  const bindings = new Map()
  const collect = node => {
    if (node !== scope && ts.isFunctionLike(node)) return
    if (ts.isVariableDeclaration(node) && ts.isIdentifier(node.name) && node.initializer) {
      bindings.set(node.name.text, node.initializer)
    }
    ts.forEachChild(node, collect)
  }
  collect(scope)
  return bindings
}

function parse(file) {
  return ts.createSourceFile(file, fs.readFileSync(file, 'utf8'), ts.ScriptTarget.Latest, true)
}

function callName(expr) {
  return ts.isPropertyAccessExpression(expr) ? expr.name.text : expr.getText()
}

function wrappedApiUrl(node) {
  const outer = node.parent
  return (
    callName(node.expression) === 'apiUrl' &&
    ts.isCallExpression(outer) &&
    outer.arguments[0] === node &&
    fetchNames.has(callName(outer.expression))
  )
}

function requestMethod(name, opts) {
  if (name === 'apiUrl') return null
  if (!opts) return 'get'
  if (!ts.isObjectLiteralExpression(opts)) return null
  const method = opts.properties.find(
    prop => prop.name?.getText().replace(/['"]/g, '') === 'method'
  )
  if (!method) return opts.properties.some(ts.isSpreadAssignment) ? null : 'get'
  return ts.isPropertyAssignment(method) && ts.isStringLiteralLike(method.initializer)
    ? method.initializer.text.toLowerCase()
    : null
}

const ARG = '@route-arg@'
const moduleKey = file => path.resolve(file).replace(/\.[cm]?[jt]sx?$/, '')

// Discover thin request helpers once. Qualify names by source module so a helper called
// "request" in the desktop client cannot supply a prefix to an unrelated web helper.
function wrappersFor(source) {
  const found = new Map()
  const globals = collectsBindings(source)
  for (const fn of source.statements) {
    if (!ts.isFunctionDeclaration(fn) || !fn.name || !fn.body) continue
    const first = fn.parameters[0]?.name
    if (!first || !ts.isIdentifier(first)) continue
    const bindings = new Map([...globals, ...collectsBindings(fn)])
    const marker = ts.factory.createStringLiteral(ARG)
    bindings.set(first.text, marker)
    const templates = []
    const optionIndex = fn.parameters.findIndex(param => param.type?.getText() === 'RequestInit')
    const optionsName = optionIndex >= 0 ? fn.parameters[optionIndex].name.getText() : ''
    let passesOptions = false
    function visit(node) {
      if (ts.isFunctionLike(node)) return
      if (
        ts.isCallExpression(node) &&
        fetchNames.has(callName(node.expression)) &&
        !wrappedApiUrl(node)
      ) {
        const options = node.arguments[1]
        passesOptions = Boolean(
          optionsName &&
          options &&
          ((ts.isIdentifier(options) && options.text === optionsName) ||
            (ts.isObjectLiteralExpression(options) &&
              options.properties.some(
                prop => ts.isSpreadAssignment(prop) && prop.expression.getText() === optionsName
              ) &&
              !options.properties.some(prop => prop.name?.getText() === 'method')))
        )
        const shapes = patterns(node.arguments[0], bindings)
        for (const shape of shapes) if (shape.includes(ARG)) templates.push(shape)
      }
      ts.forEachChild(node, visit)
    }
    visit(fn.body)
    if (templates.length && templates.every(item => item === templates[0])) {
      found.set(fn.name.text, {
        template: templates[0],
        optionIndex: passesOptions ? optionIndex : -1,
      })
    }
  }
  return found
}

function visibleWrappers(source, catalog) {
  const visible = new Map(catalog.get(moduleKey(source.fileName)))
  for (const stmt of source.statements) {
    if (!ts.isImportDeclaration(stmt) || !ts.isStringLiteral(stmt.moduleSpecifier)) continue
    const spec = stmt.moduleSpecifier.text
    const origin = spec.startsWith('@/')
      ? path.resolve(web, spec.slice(2))
      : spec.startsWith('.')
        ? path.resolve(path.dirname(source.fileName), spec)
        : null
    const names = stmt.importClause?.namedBindings
    if (!origin || !names || !ts.isNamedImports(names)) continue
    const helpers = catalog.get(moduleKey(origin)) || catalog.get(path.join(origin, 'index'))
    for (const item of names.elements) {
      const template = helpers?.get((item.propertyName ?? item.name).text)
      if (template) visible.set(item.name.text, template)
    }
  }
  return visible
}

function inspect(file, routes, catalog) {
  const source = parse(file)
  const wrappers = visibleWrappers(source, catalog)
  const checked = new Set()
  const issues = new Set()
  let unresolved = 0
  function visit(node, bindings) {
    if (ts.isFunctionLike(node)) {
      bindings = new Map([...bindings, ...collectsBindings(node)])
      for (const param of node.parameters)
        if (ts.isIdentifier(param.name)) bindings.delete(param.name.text)
    }
    if (ts.isCallExpression(node)) {
      const name = callName(node.expression)
      const typed = name === 'apiRequest'
      const transport = typed || fetchNames.has(name)
      const wrapper = !transport && ts.isIdentifier(node.expression) && wrappers.get(name)
      if ((transport || wrapper) && node.arguments.length && !wrappedApiUrl(node)) {
        const httpMethod = typed
          ? ts.isStringLiteralLike(node.arguments[0]) ? node.arguments[0].text : null
          : transport
          ? requestMethod(name, node.arguments[1])
          : wrapper.optionIndex >= 0
            ? requestMethod(name, node.arguments[wrapper.optionIndex])
            : null
        for (const pattern of patterns(node.arguments[typed ? 1 : 0], bindings)) {
          const raw = wrapper ? wrapper.template.replaceAll(ARG, () => pattern) : pattern
          const route = routeShape(raw)
          if (!route) {
            if (raw === UNKNOWN) unresolved++
            continue
          }
          // A generic request helper may append an entire caller-provided suffix.
          // Its static prefix still has to belong to a declared family.
          const dynamicSuffix = /[^/]\{\}$/.test(route)
          if (transport && dynamicSuffix) {
            const owner = ts.findAncestor(node, ts.isFunctionLike)
            if (owner?.name && wrappers.has(owner.name.getText())) continue
          }
          const matches = dynamicSuffix
            ? routes.filter(([spec]) => spec.startsWith(route.slice(0, -2)))
            : routes.filter(([spec]) => segmentsMatch(route, spec))
          const line = source.getLineAndCharacterOfPosition(node.getStart()).line + 1
          checked.add(`${line} ${httpMethod ?? '*'} ${route}`)
          if (!matches.some(([, methods]) => !httpMethod || methods.has(httpMethod))) {
            issues.add(
              `${path.relative(app, file)}:${line} ${httpMethod?.toUpperCase() ?? '*'} ${route}`
            )
          }
        }
      }
    }
    ts.forEachChild(node, child => visit(child, bindings))
  }
  visit(source, collectsBindings(source))
  return { checked: checked.size, unresolved, issues }
}

export function checkFiles(files, paths) {
  const routes = Object.entries(paths).map(([route, ops]) => [
    route,
    new Set(Object.keys(ops).filter(method => verbs.has(method))),
  ])
  const catalog = new Map(files.map(file => [moduleKey(file), wrappersFor(parse(file))]))
  const issues = new Set()
  let checked = 0
  let unresolved = 0
  for (const file of files) {
    const result = inspect(file, routes, catalog)
    checked += result.checked
    unresolved += result.unresolved
    for (const issue of result.issues) issues.add(issue)
  }
  return { checked, unresolved, issues: [...issues].sort() }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const schema = JSON.parse(
    fs.readFileSync(path.join(web, 'contracts/schema/openapi.json'), 'utf8')
  )
  const files = [
    web,
    path.join(app, 'apps/desktop/src'),
    path.join(app, 'apps/browser-clipper'),
  ].flatMap(walkFiles)
  const result = checkFiles(files, schema.paths)
  console.log(
    `API route contracts: ${result.checked} static request templates in ${files.length} source files; ${result.unresolved} dynamic call sites.`
  )
  for (const issue of result.issues) console.error(issue)
  if (!result.checked || result.issues.length) process.exitCode = 1
}
