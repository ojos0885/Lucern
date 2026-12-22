import { execFileSync } from 'node:child_process';
import { createReadStream, createWriteStream } from 'node:fs';
import { readdir, readFile, rm, stat, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { pipeline } from 'node:stream/promises';
import { fileURLToPath } from 'node:url';
import { createGzip } from 'node:zlib';

const removePath = target => rm(target, { recursive: true, force: true, maxRetries: 5, retryDelay: 150 });

export const KEEP_BOTOCORE_SERVICES = Object.freeze([
  'bedrock',
  'bedrock-runtime',
  'bedrock-agent',
  'bedrock-agent-runtime',
  's3',
  'sts',
]);

export const LITELLM_PROXY_KEEP_DIRS = Object.freeze([
  'common_utils',
  'auth',
  'hooks',
  'types_utils',
]);

// Runtime-verified allowlist of files under `litellm/proxy/` that are imported by
// non-proxy `litellm` core (`import litellm`, `Router`, `completion`, `acompletion`,
// `token_counter`, `get_llm_provider`, `pageindex`, and `agents.extensions.models.litellm_model`).
// Everything else under `litellm/proxy/` (UI/Swagger/DB/Prisma/management/enterprise/
// endpoints/_experimental/out) is stripped, saving ~10.7+ MiB on v1.4.1 / ~60+ MiB on fresh pip.
export const LITELLM_PROXY_KEEP_FILES = Object.freeze([
  '__init__.py',
  '_types.py',
  'utils.py',
  'common_request_processing.py',
  'litellm_pre_call_utils.py',
  'spend_tracking/savings.py',
  'spend_tracking/cold_storage_handler.py',
  'spend_tracking/budget_reservation.py',
  'spend_tracking/key_metadata_recovery.py',
  'spend_tracking/spend_tracking_utils.py',
  'pass_through_endpoints/streaming_handler.py',
  'pass_through_endpoints/success_handler.py',
  'pass_through_endpoints/llm_passthrough_endpoints.py',
  'pass_through_endpoints/jsonpath_extractor.py',
  'pass_through_endpoints/passthrough_guardrails.py',
  'pass_through_endpoints/llm_provider_handlers/typesafe_passthrough_logging_handler.py',
  'pass_through_endpoints/llm_provider_handlers/anthropic_passthrough_logging_handler.py',
  'pass_through_endpoints/llm_provider_handlers/openai_passthrough_logging_handler.py',
  'openai_files_endpoints/common_utils.py',
  'guardrails/anthropic_sse.py',
  'guardrails/auto_router_compression.py',
  'guardrails/exception_utils.py',
  'policy_engine/pipeline_executor.py',
  'roi_calculator/analytics.py',
  '_experimental/__init__.py',
  '_experimental/mcp_server/__init__.py',
  '_experimental/mcp_server/stdio_gate.py',
]);

async function pruneLitellmProxy(siteDir) {
  const proxyDir = path.join(siteDir, 'litellm', 'proxy');
  if (!(await exists(proxyDir))) return 0;

  const keepDirs = new Set(LITELLM_PROXY_KEEP_DIRS);
  const keepFiles = new Set(LITELLM_PROXY_KEEP_FILES);
  let removed = 0;

  async function walk(absDir, relPrefix) {
    const entries = await readdir(absDir, { withFileTypes: true });
    let remaining = 0;
    for (const entry of entries) {
      const full = path.join(absDir, entry.name);
      const rel = relPrefix ? `${relPrefix}/${entry.name}` : entry.name;
      const topSegment = rel.split('/', 1)[0];
      if (keepDirs.has(topSegment)) {
        remaining += 1;
        continue;
      }
      if (entry.isDirectory()) {
        const childRemaining = await walk(full, rel);
        if (childRemaining === 0) {
          await removePath(full);
          removed += 1;
        } else {
          remaining += 1;
        }
      } else if (keepFiles.has(rel)) {
        remaining += 1;
      } else {
        await removePath(full);
        removed += 1;
      }
    }
    return remaining;
  }

  await walk(proxyDir, '');
  return removed;
}

export const ZIPIMPORT_PURE_PYTHON_SDKS = Object.freeze(['openai', 'anthropic']);
const NATIVE_EXT_RE = /\.(?:pyd|dll|so|dylib|exe)$/i;

async function hasNativeBinary(dirPath) {
  const pending = [dirPath];
  while (pending.length > 0) {
    const dir = pending.pop();
    for (const entry of await readdir(dir, { withFileTypes: true })) {
      const full = path.join(dir, entry.name);
      if (entry.isDirectory()) {
        pending.push(full);
      } else if (NATIVE_EXT_RE.test(entry.name)) {
        return true;
      }
    }
  }
  return false;
}

function resolvePythonBinary(pythonDir) {
  const candidates = [
    path.join(pythonDir, 'python.exe'),
    path.join(pythonDir, 'bin', 'python3'),
    path.join(pythonDir, 'bin', 'python3.12'),
    'python3',
    'python',
  ];
  for (const candidate of candidates) {
    try {
      execFileSync(candidate, ['-c', 'import zipfile'], { stdio: 'ignore', windowsHide: true });
      return candidate;
    } catch {
      // try next
    }
  }
  return null;
}

/**
 * Bundle deep pure-Python SDKs (`openai`, `anthropic`) into a single read-only
 * `lucern_sdk_bundles.zip` mounted via `lucern_sdk_bundles.pth` while leaving
 * `.dist-info/` intact for `importlib.metadata` and license/SBOM audits.
 * Eliminates >4,000 tiny files and 164-char deep paths under Windows MAX_PATH.
 */
export async function bundlePurePythonSdks(
  siteDir,
  pythonDir,
  packageNames = ZIPIMPORT_PURE_PYTHON_SDKS,
) {
  const eligible = [];
  for (const pkg of packageNames) {
    const pkgDir = path.join(siteDir, pkg);
    if (!(await exists(pkgDir))) continue;
    if (await hasNativeBinary(pkgDir)) continue;
    eligible.push(pkg);
  }
  if (eligible.length === 0) return { bundled: [], removedDirs: 0 };

  const pyExe = resolvePythonBinary(pythonDir);
  if (!pyExe) return { bundled: [], removedDirs: 0 };

  const bundlePath = path.join(siteDir, 'lucern_sdk_bundles.zip');
  const pthPath = path.join(siteDir, 'lucern_sdk_bundles.pth');
  const pyCode = [
    'import os, sys, zipfile',
    'from pathlib import Path',
    'site_dir = Path(sys.argv[1])',
    'bundle = Path(sys.argv[2])',
    'pkgs = sorted(sys.argv[3:])',
    'FIXED_DT = (2024, 1, 1, 0, 0, 0)',
    'def write_det(zf, arcname, data):',
    '    zi = zipfile.ZipInfo(arcname, date_time=FIXED_DT)',
    '    zi.compress_type = zipfile.ZIP_DEFLATED',
    '    zi.external_attr = 0o644 << 16',
    '    zf.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=5)',
    'with zipfile.ZipFile(bundle, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=5) as zf:',
    '    for pkg in pkgs:',
    '        pkg_dir = site_dir / pkg',
    '        for root, dirs, files in os.walk(pkg_dir):',
    '            dirs[:] = sorted(d for d in dirs if d != "__pycache__")',
    '            rpath = Path(root)',
    '            py_files = [f for f in files if f.endswith(".py")]',
    '            if py_files and "__init__.py" not in files:',
    '                rel_init = (rpath / "__init__.py").relative_to(site_dir).as_posix()',
    '                write_det(zf, rel_init, b"")',
    '            for fn in sorted(files):',
    '                if fn.endswith(".pyc"):',
    '                    continue',
    '                fp = rpath / fn',
    '                write_det(zf, fp.relative_to(site_dir).as_posix(), fp.read_bytes())',
  ].join('\n');
  execFileSync(pyExe, ['-c', pyCode, siteDir, bundlePath, ...eligible], {
    stdio: 'ignore',
    windowsHide: true,
  });

  const info = await stat(bundlePath);
  if (info.size <= 0) {
    await removePath(bundlePath);
    return { bundled: [], removedDirs: 0 };
  }
  await writeFile(pthPath, 'lucern_sdk_bundles.zip\n', 'utf8');
  let removedDirs = 0;
  for (const pkg of eligible) {
    await removePath(path.join(siteDir, pkg));
    removedDirs += 1;
  }
  return { bundled: eligible, removedDirs };
}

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

  const keepBotocore = new Set(KEEP_BOTOCORE_SERVICES);
  const bundledSdks = [];

  // Strip unused pip CLI launcher wrappers (Windows Scripts/pip*.exe & POSIX bin/pip*)
  // alongside site-packages/pip below; desktop uses the frozen runtime and never invokes pip.
  for (const scriptSub of ['Scripts', 'bin']) {
    const scriptsDir = path.join(pythonDir, scriptSub);
    if (await exists(scriptsDir)) {
      for (const entry of await readdir(scriptsDir, { withFileTypes: true })) {
        if (!entry.isFile()) continue;
        if (/^pip(?:\d+(?:\.\d+)?)?(?:\.exe)?$/i.test(entry.name)) {
          await removePath(path.join(scriptsDir, entry.name));
          removed += 1;
        }
      }
    }
  }

  for (const siteDir of sitePackagesDirs) {
    // 1. Prune unused frozen-runtime bloat:
    //    - `pip` + `pip-*.dist-info` (~5.3 MiB): frozen desktop runtime never runs pip installs.
    //    - Unused `litellm/proxy` server/UI/endpoint/DB/enterprise/_experimental/out files (~10.7+ MiB
    //      on v1.4.1 / ~60+ MiB on fresh pip), using a runtime-verified allowlist (`pruneLitellmProxy`)
    //      that preserves every module imported by litellm core, Router, completion, and pageindex.
    //    - Optional `litellm/rust_bridge/_native.*` (~43.5 MiB, graceful pure-Python fallback).
    //    - Unused `PIL/_avif.*` (~7.5 MiB): Lucern uses PNG/JPEG/WebP/TIFF only; Pillow's
    //      AvifImagePlugin catches ImportError cleanly when `_avif` is absent.
    //    - Note on `primp` (`primp.pyd`, ~14.55 MiB): INTENTIONALLY RETAINED because `ddgs==9.16.1`
    //      depends on `primp` at runtime for Lucern's default DuckDuckGo fallback web search
    //      (`deeptutor/services/search/providers/duckduckgo.py`).
    const extraSitePruneTargets = [
      'pip',
      'sympy/testing',
      'sympy/parsing/autolev/test-examples',
      'sympy/physics/mechanics/tests',
      'numpy/f2py/tests',
      'youtube_transcript_api/test',
      'dashscope/examples',
      'dashscope/acli/examples',
    ];
    for (const rel of extraSitePruneTargets) {
      const target = path.join(siteDir, rel);
      if (await exists(target)) {
        await removePath(target);
        removed += 1;
      }
    }

    removed += await pruneLitellmProxy(siteDir);

    // Remove matching `pip-*.dist-info` so importlib.metadata & check_licenses.py stay consistent.
    for (const entry of await readdir(siteDir, { withFileTypes: true })) {
      if (entry.isDirectory() && /^pip-\d.*\.dist-info$/i.test(entry.name)) {
        await removePath(path.join(siteDir, entry.name));
        removed += 1;
      }
    }

    const litellmRustBridge = path.join(siteDir, 'litellm', 'rust_bridge');
    if (await exists(litellmRustBridge)) {
      for (const entry of await readdir(litellmRustBridge, { withFileTypes: true })) {
        if (!entry.isFile()) continue;
        if (/^_native.*\.(?:pyd|so|dylib)$/i.test(entry.name)) {
          await removePath(path.join(litellmRustBridge, entry.name));
          removed += 1;
        }
      }
    }

    const pilDir = path.join(siteDir, 'PIL');
    if (await exists(pilDir)) {
      for (const entry of await readdir(pilDir, { withFileTypes: true })) {
        if (!entry.isFile()) continue;
        if (/^_avif.*\.(?:pyd|pyi|so|dylib)$/i.test(entry.name)) {
          await removePath(path.join(pilDir, entry.name));
          removed += 1;
        }
      }
    }

    // 2. Selectively prune unused botocore/data AWS service schemas (~17 MB, ~1,900 files,
    //    eliminating all 469 `endpoint-rule-set-1.json.gz` paths) while retaining Bedrock/S3/STS
    //    plus top-level metadata files (`endpoints.json`, `partitions.json`, etc.).
    const botocoreData = path.join(siteDir, 'botocore', 'data');
    if (await exists(botocoreData)) {
      for (const entry of await readdir(botocoreData, { withFileTypes: true })) {
        if (!entry.isDirectory()) continue;
        if (keepBotocore.has(entry.name.toLowerCase())) continue;
        await removePath(path.join(botocoreData, entry.name));
        removed += 1;
      }
    }

    for (const pkg of await readdir(siteDir, { withFileTypes: true })) {
      if (!pkg.isDirectory()) continue;
      const testsDir = path.join(siteDir, pkg.name, 'tests');
      if (await exists(testsDir)) {
        await removePath(testsDir);
        removed += 1;
      }
    }

    // 3. Bundle pure-Python deep-path SDKs (`openai`, `anthropic`) into `lucern_sdk_bundles.zip`
    //    mounted via `.pth` (retaining `.dist-info/` for importlib.metadata & SBOM checks).
    const bundleResult = await bundlePurePythonSdks(siteDir, pythonDir);
    if (bundleResult.bundled.length > 0) {
      bundledSdks.push(...bundleResult.bundled);
      removed += bundleResult.removedDirs;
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

  return { removed, bundledSdks };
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

const ATLAS_OFFLINE_SUBJECT_SUBDIRS = [
  'boss',
  'diagrams_v2',
  'feynman',
  'kaoyan_packs',
  'scenes_v1',
  'source_slices',
  'trees',
  'variants',
  'whiteboard_frames',
];

async function dirSizeBytes(target) {
  if (!(await exists(target))) return 0;
  const info = await stat(target);
  if (!info.isDirectory()) return info.size;
  let total = 0;
  const pending = [target];
  while (pending.length > 0) {
    const dir = pending.pop();
    for (const entry of await readdir(dir, { withFileTypes: true })) {
      const full = path.join(dir, entry.name);
      if (entry.isDirectory()) {
        pending.push(full);
      } else if (entry.isFile()) {
        total += (await stat(full)).size;
      }
    }
  }
  return total;
}

/**
 * Strip heavy static per-subject curriculum assets from a desktop runtime image
 * so the installer ships with 0 built-in subject packs while keeping the shared
 * engine core, cross_subject_skeleton.json, atlas_catalog.json, and edition_views/__init__.py.
 */
export async function stripAtlasPacksFromRuntime(runtimeDir) {
  let atlasDir = path.join(runtimeDir, 'core', 'deeptutor', 'learning', 'atlas');
  if (!(await exists(atlasDir))) {
    atlasDir = path.join(runtimeDir, 'deeptutor', 'learning', 'atlas');
  }
  if (!(await exists(atlasDir))) return { removed: 0, bytesFreed: 0 };

  let removed = 0;
  let bytesFreed = 0;

  async function removeAndCount(target) {
    if (!(await exists(target))) return;
    bytesFreed += await dirSizeBytes(target);
    await removePath(target);
    removed += 1;
  }

  // 1. Strip banks/<sid> and subjects/<sid> directories (preserve any non-subject files)
  for (const bucket of ['banks', 'subjects']) {
    const bucketDir = path.join(atlasDir, bucket);
    if (!(await exists(bucketDir))) continue;
    for (const entry of await readdir(bucketDir, { withFileTypes: true })) {
      if (entry.isDirectory()) {
        await removeAndCount(path.join(bucketDir, entry.name));
      }
    }
  }

  // 2. Strip edition_views/<sid> directories while STRICTLY keeping edition_views/__init__.py
  const editionViewsDir = path.join(atlasDir, 'edition_views');
  if (await exists(editionViewsDir)) {
    for (const entry of await readdir(editionViewsDir, { withFileTypes: true })) {
      if (entry.isDirectory() && entry.name !== '__pycache__') {
        await removeAndCount(path.join(editionViewsDir, entry.name));
      }
    }
  }

  // 3. Strip per-subject offline_packs subdirectories while keeping bridges_177.jsonl.gz
  const offlineDir = path.join(atlasDir, 'offline_packs');
  if (await exists(offlineDir)) {
    for (const sub of ATLAS_OFFLINE_SUBJECT_SUBDIRS) {
      await removeAndCount(path.join(offlineDir, sub));
    }
  }

  // 4. Strip subject-specific m0_micro_packs and exam_packs data files
  for (const dataBucket of ['m0_micro_packs', 'exam_packs']) {
    const dir = path.join(atlasDir, dataBucket);
    if (!(await exists(dir))) continue;
    for (const entry of await readdir(dir, { withFileTypes: true })) {
      if (entry.isFile() && entry.name.endsWith('.json')) {
        await removeAndCount(path.join(dir, entry.name));
      }
    }
  }

  return { removed, bytesFreed };
}

async function pruneCoreDocsAssets(runtimeDir) {
  let removed = 0;
  for (const rel of ['core/assets/figs', 'core/assets/README', 'core/assets/releases']) {
    const target = path.join(runtimeDir, rel);
    if (await exists(target)) {
      await removePath(target);
      removed += 1;
    }
  }
  return { removed };
}

export async function pruneRuntime({
  runtimeDir,
  electronDir,
  compressBanks = false,
  stripAtlasPacks = false,
} = {}) {
  const summary = {
    nodeRemoved: 0,
    pythonRemoved: 0,
    coreAssetsRemoved: 0,
    bundledSdks: [],
    localesRemoved: 0,
    banksCompressed: 0,
    atlasPacksRemoved: 0,
    atlasBytesFreed: 0,
  };
  if (runtimeDir) {
    const resolvedRuntime = path.resolve(runtimeDir);
    const nodeResult = await pruneNode(path.join(resolvedRuntime, 'node'));
    summary.nodeRemoved = nodeResult.removed;
    const pythonResult = await prunePython(path.join(resolvedRuntime, 'python'));
    summary.pythonRemoved = pythonResult.removed;
    summary.bundledSdks = pythonResult.bundledSdks ?? [];
    const coreAssetsResult = await pruneCoreDocsAssets(resolvedRuntime);
    summary.coreAssetsRemoved = coreAssetsResult.removed;
    if (stripAtlasPacks) {
      const stripResult = await stripAtlasPacksFromRuntime(resolvedRuntime);
      summary.atlasPacksRemoved = stripResult.removed;
      summary.atlasBytesFreed = stripResult.bytesFreed;
    } else if (compressBanks) {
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
  const opts = { runtimeDir: '', electronDir: '', compressBanks: false, stripAtlasPacks: false };
  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (arg === '--runtime' && argv[i + 1]) {
      opts.runtimeDir = argv[++i];
    } else if (arg === '--electron-dir' && argv[i + 1]) {
      opts.electronDir = argv[++i];
    } else if (arg === '--compress-banks') {
      opts.compressBanks = true;
    } else if (arg === '--strip-atlas-packs') {
      opts.stripAtlasPacks = true;
    }
  }
  return opts;
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const opts = parseArgs(process.argv.slice(2));
  if (!opts.runtimeDir && !opts.electronDir) {
    console.error(
      'Usage: node prune-runtime.mjs [--runtime <dir>] [--electron-dir <dir>] [--compress-banks] [--strip-atlas-packs]',
    );
    process.exit(2);
  }
  const summary = await pruneRuntime(opts);
  console.log(`[prune-runtime] ${JSON.stringify(summary)}`);
}
