import { execFile } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import { mkdir, readFile, rename, stat, unlink, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { parseArgs, promisify } from 'node:util';

const run = promisify(execFile);
const desktopRoot = fileURLToPath(new URL('../', import.meta.url));

// Each pair is recorded in the upstream release notes. Updating the lock requires
// reviewing the new pair, even on a machine without an Electron installation.
const chromiumByElectron = new Map([['45.3.2', '156.0.8078.100']]);
const runtimeTargets = new Map([
  ['macos-arm64', 'darwin-arm64'], ['macos-x64', 'darwin-x64'], ['windows-x64', 'win32-x64'],
]);
const chromiumNotice = 'LICENSES.chromium.html';
const buildPackages = new Set([
  '@electron/packager', '@electron/rebuild', '@electron/get', '@electron-forge/cli',
  'electron-builder', 'electron-packager', 'pyinstaller', 'pyinstaller-hooks-contrib',
  'cyclonedx-bom', '@cyclonedx/cyclonedx-npm',
]);

function requireValue(condition, message) {
  if (!condition) throw new Error(message);
}

function nonempty(value) {
  return typeof value === 'string' && value.trim().length > 0;
}

function documentFor(component, components, dependencies, properties = []) {
  return {
    $schema: 'http://cyclonedx.org/schema/bom-1.5.schema.json',
    bomFormat: 'CycloneDX', specVersion: '1.5', serialNumber: 'urn:uuid:' + randomUUID(), version: 1,
    metadata: { component, properties }, components, dependencies,
  };
}

function component(type, name, version, ref) {
  return { type, name, version, 'bom-ref': ref };
}

export function lockedShell(manifest, lock) {
  const version = lock.packages?.['node_modules/electron']?.version;
  requireValue(nonempty(version) && version === manifest.devDependencies?.electron &&
    version === lock.packages?.['']?.devDependencies?.electron,
  'Electron must have the same exact version in the desktop manifest and lock');
  const chromium = chromiumByElectron.get(version);
  requireValue(chromium, 'No reviewed upstream Chromium mapping for Electron ' + version);
  requireValue(nonempty(manifest.version), 'Missing desktop app version');
  return { electron: version, chromium };
}

async function nonemptyFile(filename) {
  try {
    const info = await stat(filename);
    return info.isFile() && info.size > 0;
  } catch (error) {
    if (error.code !== 'ENOENT' && error.code !== 'ENOTDIR') throw error;
    return false;
  }
}

async function installedElectron(root) {
  const packageRoot = path.join(root, 'node_modules', 'electron');
  let relative;
  try {
    relative = (await readFile(path.join(packageRoot, 'path.txt'), 'utf8')).trim();
  } catch (error) {
    if (error.code === 'ENOENT') return null;
    throw error;
  }
  const distribution = path.join(packageRoot, 'dist');
  const binary = path.resolve(distribution, relative);
  const inside = path.relative(distribution, binary);
  requireValue(relative && inside && !inside.startsWith('..') && !path.isAbsolute(inside),
    'Invalid installed Electron executable path');
  return binary;
}

async function readVersions(binary) {
  const expression = 'JSON.stringify({electron:process.versions.electron,chromium:process.versions.chrome,platform:process.platform,arch:process.arch})';
  const { stdout } = await run(binary, ['-p', expression], {
    env: { ...process.env, ELECTRON_RUN_AS_NODE: '1', NODE_OPTIONS: '' },
    windowsHide: true, timeout: 15000, maxBuffer: 1024 * 128,
  });
  return JSON.parse(stdout.trim());
}

export async function verifyRuntime(binary, expected, target, probe = readVersions) {
  requireValue(await nonemptyFile(binary), 'Missing or empty Electron binary: ' + binary);
  const executableDir = path.dirname(binary);
  const notices = [path.join(executableDir, chromiumNotice)];
  // The official macOS distribution carries notices alongside Electron.app.
  if (path.basename(executableDir) === 'MacOS' && path.basename(path.dirname(executableDir)) === 'Contents') {
    notices.push(path.resolve(executableDir, '../../..', chromiumNotice));
    notices.push(path.resolve(executableDir, '../Resources', chromiumNotice));
  }
  let hasNotice = false;
  for (const notice of notices) {
    if (await nonemptyFile(notice)) {
      hasNotice = true;
      break;
    }
  }
  requireValue(hasNotice, 'Missing or empty Chromium license ' + chromiumNotice + ' for ' + binary);
  const versions = await probe(binary);
  requireValue(versions?.electron === expected.electron && versions?.chromium === expected.chromium,
    'Electron binary versions differ from the lock and upstream Chromium mapping: ' + JSON.stringify(versions));
  const expectedTarget = runtimeTargets.get(target);
  requireValue(!expectedTarget || expectedTarget === versions.platform + '-' + versions.arch,
    'Electron binary platform/architecture differs from target ' + target);
}

export function shellBom(manifest, locked, verified) {
  const root = component('application', 'Lucern Desktop', manifest.version, 'lucern-desktop');
  root.licenses = [{ license: { id: manifest.license } }];
  const electron = component('framework', 'electron', locked.electron, 'pkg:npm/electron@' + locked.electron);
  const chromium = component('framework', 'chromium', locked.chromium, 'pkg:generic/chromium@' + locked.chromium);
  const release = 'https://releases.electronjs.org/release/v' + locked.electron;
  electron.purl = electron['bom-ref'];
  electron.licenses = [{ license: { id: 'MIT' } }];
  electron.externalReferences = [{ type: 'release-notes', url: release }];
  chromium.purl = chromium['bom-ref'];
  chromium.licenses = [{ license: { id: 'BSD-3-Clause' } }];
  chromium.externalReferences = [
    { type: 'release-notes', url: release },
    { type: 'license', url: 'https://chromium.googlesource.com/chromium/src/+/refs/tags/' + locked.chromium + '/LICENSE' },
  ];
  chromium.properties = [{ name: 'lucern:distributed-license-file', value: chromiumNotice }];
  return documentFor(root, [electron, chromium], [
    { ref: root['bom-ref'], dependsOn: [electron['bom-ref']] },
    { ref: electron['bom-ref'], dependsOn: [chromium['bom-ref']] },
    { ref: chromium['bom-ref'], dependsOn: [] },
  ], [{ name: 'lucern:electron-version-evidence', value: verified ? 'installed-binary-and-upstream' : 'lock-and-upstream' }]);
}

const scopes = {
  python: { rootRef: 'lucern-python', expectedPurl: 'pkg:pypi/' },
  web: { rootRef: 'lucern-web', expectedPurl: 'pkg:npm/' },
  desktop: { rootRef: 'lucern-desktop', expectedPurl: 'pkg:npm/electron@' },
};
const componentTypes = new Set([
  'application', 'framework', 'library', 'container', 'platform', 'operating-system',
  'device', 'device-driver', 'firmware', 'file', 'machine-learning-model', 'data',
]);

function hasArtifactEvidence(entry, scope, properties) {
  const artifact = properties.find(p => p?.name === 'lucern:inventory-artifact')?.value;
  if (!nonempty(artifact) || /[:\\]/.test(artifact) ||
      artifact.split('/').some(part => !part || part === '.' || part === '..')) return false;
  if (scope === 'web') return /(?:^|\/)node_modules\/(?:@[^/]+\/)?[^/]+\/package\.json$/.test(artifact);
  if (scope !== 'python') return false;
  if (entry.purl.startsWith('pkg:pypi/')) return /(?:^|\/)[^/]+\.dist-info\/METADATA$/.test(artifact);
  if (!entry.purl.startsWith('pkg:generic/') || !/\.(?:dll|dylib|pyd|so(?:\.\d+)*)$/i.test(artifact)) return false;
  return entry.hashes?.some(h => h.alg === 'SHA-256' && /^[a-f0-9]{64}$/i.test(h.content)) ||
    properties.some(p => p?.name === 'lucern:inventory-source' && /\bsha256:[a-f0-9]{64}\b/i.test(p.value));
}

function validateInventory(bom, scope) {
  requireValue(bom?.bomFormat === 'CycloneDX' && bom.specVersion === '1.5' &&
    Number.isInteger(bom.version) && bom.version >= 1, scope + ': expected a CycloneDX 1.5 document');
  const root = bom.metadata?.component;
  const rootRef = root?.['bom-ref'];
  requireValue(root?.type === 'application' && rootRef === scopes[scope].rootRef,
    scope + ': invalid section root identity');
  requireValue(Array.isArray(bom.components) && bom.components.length > 0, scope + ': empty component inventory');
  const refs = new Set();
  const inventoryOnly = new Set();
  const registryPurls = [];
  function register(entry, isRoot = false) {
    const ref = entry?.['bom-ref'];
    requireValue(componentTypes.has(entry?.type) && nonempty(entry.name) && nonempty(entry.version) && nonempty(ref),
      scope + ': invalid component identity/version');
    requireValue(!refs.has(ref), scope + ': duplicate component ref ' + ref);
    refs.add(ref);
    if (!isRoot) {
      const parsed = typeof entry.purl === 'string' &&
        /^pkg:([a-z][a-z0-9.+-]*)\/([^@\s?#]+)@([^@\s?#]+)(?:[?#]\S+)?$/.exec(entry.purl);
      requireValue(parsed && ref === entry.purl && decodeURIComponent(parsed[3]) === entry.version,
        scope + ': malformed component purl, version, or ref ' + ref);
      registryPurls.push(entry.purl);
      const packageName = decodeURIComponent(parsed[2]);
      const scopedName = [entry.group, entry.name].filter(Boolean).join('/');
      requireValue(![packageName, scopedName, entry.name].some(name => buildPackages.has(name.toLowerCase())),
        scope + ': build tool in distributed inventory: ' + entry.name);
      const evidence = entry.properties ?? [];
      requireValue(Array.isArray(evidence), scope + ': invalid component properties');
      if (evidence.some(p => p?.name === 'lucern:relationship' && p.value === 'inventory-only')) {
        requireValue(hasArtifactEvidence(entry, scope, evidence),
          scope + ': inventory-only component lacks artifact evidence ' + ref);
        inventoryOnly.add(ref);
      }
    }
    if (entry.components !== undefined) {
      requireValue(Array.isArray(entry.components), scope + ': invalid nested components');
      for (const child of entry.components) register(child);
    }
  }
  register(root, true);
  for (const entry of bom.components) register(entry);
  requireValue(registryPurls.some(purl => purl.startsWith(scopes[scope].expectedPurl)), scope + ': wrong component ecosystem');
  requireValue(Array.isArray(bom.dependencies), scope + ': missing dependency inventory');
  const edges = new Map();
  for (const row of bom.dependencies) {
    requireValue(refs.has(row?.ref) && !edges.has(row.ref) && Array.isArray(row.dependsOn),
      scope + ': unknown or duplicate dependency row');
    requireValue(row.dependsOn.every(ref => refs.has(ref)) && new Set(row.dependsOn).size === row.dependsOn.length,
      scope + ': unknown or duplicate dependency target');
    edges.set(row.ref, row.dependsOn);
  }
  const reachable = new Set();
  const pending = [rootRef];
  while (pending.length) {
    const next = pending.pop();
    if (reachable.has(next)) continue;
    reachable.add(next);
    for (const child of edges.get(next) ?? []) pending.push(child);
  }
  requireValue(reachable.size > 1 && [...refs].every(ref => reachable.has(ref) || inventoryOnly.has(ref)),
    scope + ': disconnected section inventory');
  return refs;
}

export function mergeBoms(sections, releaseTag, target) {
  requireValue(nonempty(releaseTag) && nonempty(target), 'Missing release or target identity');
  const root = component('application', 'Lucern', releaseTag,
    'urn:lucern:release:' + encodeURIComponent(releaseTag) + ':' + encodeURIComponent(target));
  const seen = new Set([root['bom-ref']]);
  const components = [];
  const dependencies = [];
  const sectionRoots = [];
  for (const scope of ['python', 'web', 'desktop']) {
    const section = sections[scope];
    for (const ref of validateInventory(section, scope)) {
      requireValue(!seen.has(ref), 'Ambiguous ref across sections: ' + ref);
      seen.add(ref);
    }
    const sectionRoot = { ...section.metadata.component };
    const properties = [...(sectionRoot.properties ?? []), ...(section.metadata.properties ?? [])];
    if (properties.length) sectionRoot.properties = properties;
    components.push(sectionRoot, ...section.components);
    dependencies.push(...section.dependencies);
    sectionRoots.push(sectionRoot['bom-ref']);
  }
  dependencies.unshift({ ref: root['bom-ref'], dependsOn: sectionRoots });
  return documentFor(root, components, dependencies, [
    { name: 'lucern:release', value: releaseTag }, { name: 'lucern:target', value: target },
  ]);
}

const readJson = async file => JSON.parse(await readFile(file, 'utf8'));

async function emit(filename, value) {
  const destination = path.resolve(filename);
  await mkdir(path.dirname(destination), { recursive: true });
  const temp = destination + '.' + randomUUID() + '.tmp';
  try {
    await writeFile(temp, JSON.stringify(value, null, 2) + '\n', { flag: 'wx' });
    await rename(temp, destination);
  } finally {
    await unlink(temp).catch(error => { if (error.code !== 'ENOENT') throw error; });
  }
}

export async function generate(options, root = desktopRoot) {
  requireValue(nonempty(options.output), '--output is required');
  const [manifest, lock] = await Promise.all([
    readJson(path.join(root, 'package.json')), readJson(path.join(root, 'package-lock.json')),
  ]);
  const locked = lockedShell(manifest, lock);
  const binary = options['electron-binary'] ? path.resolve(options['electron-binary']) : await installedElectron(root);
  requireValue(binary || !options['verify-binary'], '--verify-binary requires an installed Electron binary');
  if (binary) await verifyRuntime(binary, locked, options.target);
  const shell = shellBom(manifest, locked, Boolean(binary));
  validateInventory(shell, 'desktop');
  const mergedOutput = options['merged-output'];
  if (options.python || options.web || mergedOutput) {
    requireValue([options.python, options.web, mergedOutput].every(nonempty),
      '--python, --web and --merged-output must be supplied together');
    const files = [options.python, options.web, options.output, mergedOutput].map(file => {
      const absolute = path.resolve(file);
      return process.platform === 'win32' ? absolute.toLowerCase() : absolute;
    });
    requireValue(new Set(files).size === files.length, 'SBOM input and output paths must be distinct');
    const [python, web] = await Promise.all([readJson(options.python), readJson(options.web)]);
    const releaseTag = [options['release-tag'], process.env.RELEASE_TAG, manifest.version].find(nonempty);
    const target = [options.target, process.platform + '-' + process.arch].find(nonempty);
    const merged = mergeBoms({ python, web, desktop: shell }, releaseTag, target);
    await emit(options.output, shell);
    await emit(mergedOutput, merged);
  } else {
    await emit(options.output, shell);
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href) {
  try {
    const { values } = parseArgs({ options: {
      output: { type: 'string' }, python: { type: 'string' }, web: { type: 'string' },
      'merged-output': { type: 'string' }, 'release-tag': { type: 'string' },
      target: { type: 'string' }, 'electron-binary': { type: 'string' }, 'verify-binary': { type: 'boolean' },
    } });
    await generate(values);
  } catch (error) {
    console.error(error.message);
    process.exitCode = 1;
  }
}
