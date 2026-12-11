// The desktop ships a fixed Next standalone dependency tree. During packaging,
// record successful Node resolutions reached by its real server entry points.
// All other requests, custom conditions and changed builds use Node's resolver.
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');

const MANIFEST = '.desktop-module-resolutions.json';
const FORMAT = 1;

function identity(root) {
  return [
    FORMAT, process.versions.node, process.platform, process.arch,
    fs.readFileSync(path.join(root, '.next', 'BUILD_ID'), 'utf8').trim(),
    JSON.parse(fs.readFileSync(path.join(root, 'node_modules', 'next', 'package.json'), 'utf8')).version,
  ].join('/');
}

function eligible(request, parent, isMain, options, prefix) {
  return !isMain && options === undefined && typeof request === 'string' &&
    !path.isAbsolute(request) && parent?.filename?.startsWith(prefix);
}

function record(root) {
  const requireFromServer = Module.createRequire(path.join(root, 'server.js'));
  const prefix = root + path.sep;
  const resolutions = Object.create(null);
  const standard = Module._resolveFilename;
  Module._resolveFilename = function recordResolution(request, parent, isMain, options) {
    const resolved = Reflect.apply(standard, this, arguments);
    if (eligible(request, parent, isMain, options, prefix) && resolved.startsWith(prefix) && /\.(?:js|cjs|json)$/.test(resolved)) {
      const key = parent.filename.slice(prefix.length) + '\0' + request;
      resolutions[key] = resolved.slice(prefix.length);
    }
    return resolved;
  };
  // This process exits after collecting the build graph. Next may wrap the
  // resolver to apply its own aliases and those calls still reach the recorder.
  requireFromServer('next');
  requireFromServer('next/dist/server/lib/start-server');
  for (const target of ['next/dist/server/next-server', 'next/dist/server/route-modules/app-page/module.compiled']) {
    let resolved;
    try { resolved = requireFromServer.resolve(target); }
    catch (error) { if (error.code === 'MODULE_NOT_FOUND') continue; throw error; }
    requireFromServer(resolved);
  }
  const file = path.join(root, MANIFEST);
  const stage = file + '.' + process.pid + '.tmp';
  try {
    fs.writeFileSync(stage, JSON.stringify({ identity: identity(root), resolutions }));
    fs.renameSync(stage, file);
  } finally {
    fs.rmSync(stage, { force: true });
  }
}

function install(root) {
  const flags = [...process.execArgv, process.env.NODE_OPTIONS || ''].join(' ');
  if (/(?:^|\s)(?:-C|--(?:conditions|preserve-symlinks(?:-main)?|(?:experimental-)?loader))(?=[=\s]|$)/.test(flags)) return;
  const prefix = root + path.sep;
  let index;
  try {
    index = JSON.parse(fs.readFileSync(path.join(root, MANIFEST), 'utf8'));
    if (index.identity !== identity(root) || !index.resolutions || typeof index.resolutions !== 'object') return;
  } catch { return; }
  const standard = Module._resolveFilename;
  Module._resolveFilename = function resolveDesktopModule(request, parent, isMain, options) {
    if (eligible(request, parent, isMain, options, prefix)) {
      const key = parent.filename.slice(prefix.length) + '\0' + request;
      const cached = index.resolutions[key];
      if (typeof cached === 'string') {
        const candidate = path.resolve(root, cached);
        if (candidate.startsWith(prefix) && fs.existsSync(candidate)) return candidate;
      }
    }
    return Reflect.apply(standard, this, arguments);
  };
}

if (require.main === module) {
  process.env.NODE_ENV = 'production';
  record(fs.realpathSync(process.argv[2]));
}
module.exports = { install };
