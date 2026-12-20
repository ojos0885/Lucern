import { lstat, readFile } from 'node:fs/promises';
import path from 'node:path';
import { installBundle, verifyManifest, verifyRuntimeFiles } from '../../src/bundles.mjs';

// GitHub's Windows checkout can package CRLF where the local checkout
// contains LF. Compare every other byte and verify with the source key.
export function samePinnedPem(source, deployed) {
  const lf = pem => pem.toString('latin1').replaceAll('\r\n', '\n');
  return lf(source) === lf(deployed);
}

/** Use the same signed core the Windows shell sees, without repacking it for the test. */
export async function benchmarkRuntime(resources, root, publicKey) {
  const seed = path.join(resources, 'seed/runtime.json');
  const destination = path.join(resources, 'runtime');
  const info = await lstat(path.join(destination, 'BUILD_INFO.json')).catch(error => {
    if (error.code !== 'ENOENT') throw error;
    return null;
  });
  if (!info) {
    const installed = await installBundle(seed, root, publicKey, console.log);
    return { ...installed, layout: 'archive' };
  }
  if (!info.isFile() || !(await lstat(destination)).isDirectory())
    throw new Error('Invalid pre-expanded benchmark layout');
  const manifest = verifyManifest(JSON.parse(await readFile(seed, 'utf8')), publicKey, 'x64', 'win32');
  await verifyRuntimeFiles(destination, manifest.criticalFiles, 'win32', manifest);
  return { manifest, destination, layout: 'pre-expanded' };
}
