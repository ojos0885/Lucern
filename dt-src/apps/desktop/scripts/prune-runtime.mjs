import { createReadStream, createWriteStream } from 'node:fs';
import { readdir, readFile, rm, stat } from 'node:fs/promises';
import path from 'node:path';
import { pipeline } from 'node:stream/promises';
import { fileURLToPath } from 'node:url';
import { createGzip } from 'node:zlib';

const removePath = target => rm(target, { recursive: true, force: true, maxRetries: 5, retryDelay: 150 });

async function exists(target) {
  try {
    await stat(target);
    return true;
  } catch (error) {
    if (error?.code === 'ENOENT') return false;
    throw error;
  }
}

async function pruneNode(nodeDir) {
  if (!(await exists(nodeDir))) return { removed: 0 };
  let removed = 0;
  const winNode = path.join(nodeDir, 'node.exe');
  if (await exists(winNode)) {
    for (const entry of await readdir(nodeDir, { withFileTypes: true })) {
      if (entry.name.toLowerCase() === 'node.exe') continue;
      await removePath(path.join(nodeDir, entry.name));
      removed += 1;
    }
    return { removed };
  }
  const posixNode = path.join(nodeDir, 'bin', 'node');
  if (await exists(posixNode)) {
    for (const entry of await readdir(nodeDir, { withFileTypes: true })) {
      if (entry.name === 'bin') continue;
      await removePath(path.join(nodeDir, entry.name));
      removed += 1;
    }
    for (const entry of await readdir(path.join(nodeDir, 'bin'), { withFileTypes: true })) {
      if (entry.name === 'node') continue;
      await removePath(path.join(nodeDir, 'bin', entry.name));
      removed += 1;
    }
  }
  return { removed };
}

async function prunePython(pythonDir) {
  if (!(await exists(pythonDir))) return { removed: 0 };
  let removed = 0;

  const fixedTargets = [
    'Lib/test',
    'Lib/tkinter',
    'Lib/turtledemo',
    'Lib/idlelib',
    'Lib/ensurepip',
    'tcl',
    'Tools',
    'include',
    'libs',
    'Lib/site-packages/sympy/testing',
  ];

  for (const rel of fixedTargets) {
    const full = path.join(pythonDir, rel);
    if (await exists(full)) {
      await removePath(full);
      removed += 1;
    }
  }

  const sitePackagesDirs = [];
  const winSite = path.join(pythonDir, 'Lib', 'site-packages');
  if (await exists(winSite)) sitePackagesDirs.push(winSite);

  const posixLib = path.join(pythonDir, 'lib');
  if (await exists(posixLib)) {
    for (const entry of await readdir(posixLib, { withFileTypes: true })) {
      if (!entry.isDirectory()) continue;
      if (/^(?:tcl|tk)/i.test(entry.name)) {
        await removePath(path.join(posixLib, entry.name));
        removed += 1;
        continue;
      }
      if (/^python\d+\.\d+$/.test(entry.name)) {
        const pyLib = path.join(posixLib, entry.name);
        for (const sub of ['test', 'tkinter', 'turtledemo', 'idlelib', 'ensurepip']) {
          const full = path.join(pyLib, sub);
          if (await exists(full)) {
            await removePath(full);
            removed += 1;
          }
        }
        const posixSite = path.join(pyLib, 'site-packages');
        if (await exists(posixSite)) sitePackagesDirs.push(posixSite);
      }
    }
  }

  for (const siteDir of sitePackagesDirs) {
    const sympyTesting = path.join(siteDir, 'sympy', 'testing');
    if (await exists(sympyTesting)) {
      await removePath(sympyTesting);
      removed += 1;
    }
    for (const pkg of await readdir(siteDir, { withFileTypes: true })) {
      if (!pkg.isDirectory()) continue;
      const testsDir = path.join(siteDir, pkg.name, 'tests');
      if (await exists(testsDir)) {
        await removePath(testsDir);
        removed += 1;
      }
    }
  }

  // Strip debug symbols (*.pdb) and stale __pycache__ directories under python/.
  const pending = [pythonDir];
  while (pending.length > 0) {
    const dir = pending.pop();
    const entries = await readdir(dir, { withFileTypes: true });
    for (const entry of entries) {
      const full = path.join(dir, entry.name);
      if (entry.isDirectory()) {
        if (entry.name === '__pycache__') {
          await removePath(full);
          removed += 1;
        } else {
          pending.push(full);
        }
      } else if (entry.name.toLowerCase().endsWith('.pdb')) {
        await removePath(full);
        removed += 1;
      }
    }
  }

  return { removed };
}

export async function pruneElectronLocales(electronDir) {
  if (!electronDir) return { removed: 0 };
  const localesDir = path.join(electronDir, 'locales');
  if (!(await exists(localesDir))) return { removed: 0 };
  const keep = new Set(['zh-cn.pak', 'en-us.pak']);
  let removed = 0;
  for (const entry of await readdir(localesDir, { withFileTypes: true })) {
    if (keep.has(entry.name.toLowerCase())) continue;
    await removePath(path.join(localesDir, entry.name));
    removed += 1;
  }
  return { removed };
}

async function compressAtlasBanks(runtimeDir) {
  const banksDir = path.join(runtimeDir, 'core', 'deeptutor', 'learning', 'atlas', 'banks');
  if (!(await exists(banksDir))) return { compressed: 0 };
  let compressed = 0;
  for (const entry of await readdir(banksDir, { withFileTypes: true })) {
    if (!entry.isFile() || !entry.name.endsWith('.json')) continue;
    const src = path.join(banksDir, entry.name);
    const dst = `${src}.gz`;
    await pipeline(createReadStream(src), createGzip({ level: 9 }), createWriteStream(dst));
    // Sanity-check compressed output is non-empty before removing source.
    const info = await stat(dst);
    if (info.size > 0) {
      await removePath(src);
      compressed += 1;
    }
  }
  return { compressed };
}

export async function pruneRuntime({ runtimeDir, electronDir, compressBanks = false } = {}) {
  const summary = {
    nodeRemoved: 0,
    pythonRemoved: 0,
    localesRemoved: 0,
    banksCompressed: 0,
  };
  if (runtimeDir) {
    const resolvedRuntime = path.resolve(runtimeDir);
    const nodeResult = await pruneNode(path.join(resolvedRuntime, 'node'));
    summary.nodeRemoved = nodeResult.removed;
    const pythonResult = await prunePython(path.join(resolvedRuntime, 'python'));
    summary.pythonRemoved = pythonResult.removed;
    if (compressBanks) {
      const bankResult = await compressAtlasBanks(resolvedRuntime);
      summary.banksCompressed = bankResult.compressed;
    }
  }
  if (electronDir) {
    const locResult = await pruneElectronLocales(path.resolve(electronDir));
    summary.localesRemoved = locResult.removed;
  }
  return summary;
}

function parseArgs(argv) {
  const opts = { runtimeDir: '', electronDir: '', compressBanks: false };
  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (arg === '--runtime' && argv[i + 1]) {
      opts.runtimeDir = argv[++i];
    } else if (arg === '--electron-dir' && argv[i + 1]) {
      opts.electronDir = argv[++i];
    } else if (arg === '--compress-banks') {
      opts.compressBanks = true;
    }
  }
  return opts;
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const opts = parseArgs(process.argv.slice(2));
  if (!opts.runtimeDir && !opts.electronDir) {
    console.error('Usage: node prune-runtime.mjs [--runtime <dir>] [--electron-dir <dir>] [--compress-banks]');
    process.exit(2);
  }
  const summary = await pruneRuntime(opts);
  console.log(`[prune-runtime] ${JSON.stringify(summary)}`);
}
