import { cp, lstat, readdir, realpath } from 'node:fs/promises';
import path from 'node:path';

export const legalFiles = ['LICENSE', 'NOTICE', 'THIRD_PARTY_NOTICES.md'];

// Offline tooling is not part of the application. The two historical tests
// have import-boundary exemptions solely for use in a developer checkout.
export const evaluationPaths = [
  'scripts/dev_forge', 'scripts/colab_gpu',
  'tests/scripts/test_flywheel_wave1.py', 'tests/scripts/test_flywheel_wave2.py',
];

// Repository README/release media excluded from packaged runtimes (already in .dockerignore).
// Keeps `assets/roster` intact.
export const nonRuntimeAssetPaths = [
  'assets/figs',
  'assets/README',
  'assets/releases',
];

export async function copyLegalFiles(source, destination) {
  for (const name of legalFiles) await cp(path.join(source, name), path.join(destination, name));
}

export function isRuntimeSource(root, source) {
  const relative = path.relative(root, source).split(path.sep).join('/');
  return !relative.split('/').includes('__pycache__') &&
    !evaluationPaths.some(item => relative === item || relative.startsWith(item + '/')) &&
    !nonRuntimeAssetPaths.some(item => relative === item || relative.startsWith(item + '/'));
}

export async function assertNoEvaluationFiles(core) {
  for (const name of evaluationPaths) {
    try {
      await lstat(path.join(core, name));
    } catch (error) {
      if (error.code === 'ENOENT') continue;
      throw error;
    }
    throw new Error(`Internal evaluation file in desktop runtime: ${name}`);
  }
}

export async function assertWebRuntimeLicenses(standalone) {
  const root = await realpath(standalone);
  const pending = [path.join(root, 'node_modules')];
  const visited = new Set();
  while (pending.length) {
    const directory = await realpath(pending.pop());
    const relative = path.relative(root, directory);
    if (relative === '..' || relative.startsWith('..' + path.sep) || path.isAbsolute(relative)) {
      throw new Error('Standalone runtime dependency resolves outside its package');
    }
    if (visited.has(directory)) continue;
    visited.add(directory);
    for (const entry of await readdir(directory, { withFileTypes: true })) {
      const location = path.join(directory, entry.name);
      const name = entry.name.toLowerCase();
      if (name === 'sharp' || (path.basename(directory) === '@img' && name.startsWith('sharp')) ||
          /^(?:lib)?vips(?:[.-]|$)/.test(name)) {
        throw new Error(`Image optimization dependency in standalone runtime: ${path.relative(root, location)}`);
      }
      if (entry.isDirectory()) pending.push(location);
      else if (entry.isSymbolicLink()) {
        const target = await realpath(location);
        const outside = path.relative(root, target);
        if (outside === '..' || outside.startsWith('..' + path.sep) || path.isAbsolute(outside)) {
          throw new Error(`Standalone dependency link leaves its package: ${path.relative(root, location)}`);
        }
        if ((await lstat(target)).isDirectory()) pending.push(target);
      }
    }
  }
}
