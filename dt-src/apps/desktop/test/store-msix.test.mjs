import assert from 'node:assert/strict';
import { mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import {
  isStorePackage,
  resolveUpdateCapabilities,
  STORE_PACKAGE_IDENTITY,
  STORE_SENTINEL_FILE,
  STORE_UPDATES_URI,
  toMsixVersion,
} from '../src/store-channel.mjs';
import {
  buildAppxManifestXml,
  buildMappingFile,
  buildPriConfigXml,
} from '../platforms/windows-x64/build-msix.mjs';

test('isStorePackage detects Microsoft Store MSIX builds strictly on Windows', () => {
  assert.equal(
    isStorePackage({ platform: 'darwin', isPackaged: true, resourcesPath: '/app', windowsStore: true }),
    false,
  );
  assert.equal(
    isStorePackage({ platform: 'win32', isPackaged: true, resourcesPath: 'C:\\app', windowsStore: false, env: {}, exists: () => false }),
    false,
  );
  assert.equal(
    isStorePackage({ platform: 'win32', isPackaged: true, resourcesPath: 'C:\\app', windowsStore: true, env: {}, exists: () => false }),
    true,
  );
  assert.equal(
    isStorePackage({
      platform: 'win32',
      isPackaged: true,
      resourcesPath: 'C:\\Program Files\\WindowsApps\\Lucern\\app\\resources',
      windowsStore: false,
      env: {},
      exists: target => target.endsWith(STORE_SENTINEL_FILE),
    }),
    true,
  );
  assert.equal(
    isStorePackage({ platform: 'win32', isPackaged: false, resourcesPath: '', windowsStore: false, env: { LUCERN_STORE_MANAGED: '1' }, exists: () => false }),
    true,
  );
});

test('resolveUpdateCapabilities disables out-of-band self-updating only for Store builds', () => {
  const standardWin = resolveUpdateCapabilities({
    platform: 'win32',
    arch: 'x64',
    shellVersion: '1.3.1',
    coreVersion: '1.3.1',
    storeManaged: false,
  });
  assert.equal(standardWin.runtimeHotSwitch, true);
  assert.equal(standardWin.silentInstaller, true);
  assert.equal(standardWin.canDiscardUpdate, true);
  assert.equal(standardWin.storeManaged, false);
  assert.equal(standardWin.storeUpdatesUri, null);

  const storeWin = resolveUpdateCapabilities({
    platform: 'win32',
    arch: 'x64',
    shellVersion: '1.3.1',
    coreVersion: '1.3.1',
    storeManaged: true,
  });
  assert.equal(storeWin.runtimeHotSwitch, false);
  assert.equal(storeWin.silentInstaller, false);
  assert.equal(storeWin.canDiscardUpdate, false);
  assert.equal(storeWin.storeManaged, true);
  assert.equal(storeWin.storeUpdatesUri, STORE_UPDATES_URI);
  assert.equal(storeWin.storeUpdatesUri, 'ms-windows-store://downloadsandupdates');
});

test('toMsixVersion normalizes semver to Store-required 4-part version ending in .0', () => {
  assert.equal(toMsixVersion('1.3.1'), '1.3.1.0');
  assert.equal(toMsixVersion('v1.3.2'), '1.3.2.0');
  assert.equal(toMsixVersion('1.4'), '1.4.0.0');
  assert.equal(toMsixVersion('2.0.5rc1'), '2.0.5.0');
});

test('buildAppxManifestXml emits exact Partner Center identity, runFullTrust, and lucern protocol', () => {
  const xml = buildAppxManifestXml({ version: '1.3.1' });
  assert.match(xml, new RegExp(`Name="${STORE_PACKAGE_IDENTITY.name}"`));
  assert.match(xml, new RegExp(`Publisher="${STORE_PACKAGE_IDENTITY.publisher}"`));
  assert.match(xml, /Version="1\.3\.1\.0"/);
  assert.match(xml, /ProcessorArchitecture="x64"/);
  assert.match(xml, /<DisplayName>Lucern<\/DisplayName>/);
  assert.match(xml, /<PublisherDisplayName>Lucern<\/PublisherDisplayName>/);
  assert.match(xml, /Executable="app\\Lucern\.exe"/);
  assert.match(xml, /EntryPoint="Windows\.FullTrustApplication"/);
  assert.match(xml, /<rescap:Capability Name="runFullTrust" \/>/);
  assert.match(xml, /<Capability Name="internetClient" \/>/);
  assert.match(xml, /<uap:Protocol Name="lucern">/);
  assert.match(xml, /<uap:FileTypeAssociation Name="pdf">/);
  assert.match(xml, /<uap:FileType ContentType="application\/pdf">\.pdf<\/uap:FileType>/);
  assert.match(xml, /<Resource Language="zh-cn" \/>/);
  assert.match(xml, /<Resource Language="en-us" \/>/);

  const pri = buildPriConfigXml();
  assert.match(pri, /startIndexAt="\\"/);
  assert.doesNotMatch(pri, /autoResourcePackage/);
});

test('buildMappingFile maps sealed seed archive, injects store sentinel, and excludes pre-expanded runtime & portable sentinel', async t => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'lucern-msix-map-'));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const sourceDir = path.join(dir, 'built');
  const assetsDir = path.join(dir, 'Assets');
  await mkdir(path.join(sourceDir, 'resources', 'seed'), { recursive: true });
  await mkdir(path.join(sourceDir, 'resources', 'runtime', 'web', '[section]'), { recursive: true });
  await mkdir(assetsDir, { recursive: true });
  await writeFile(path.join(sourceDir, 'Lucern.exe'), 'exe');
  await writeFile(path.join(sourceDir, 'lucern.portable'), '{}');
  await writeFile(path.join(sourceDir, 'resources', 'seed', 'runtime.json'), '{}');
  await writeFile(path.join(sourceDir, 'resources', 'runtime', 'web', '[section]', 'page.js'), 'js');
  await writeFile(path.join(assetsDir, 'StoreLogo.scale-100.png'), 'png');
  const manifestPath = path.join(dir, 'AppxManifest.xml');
  const priPath = path.join(dir, 'resources.pri');
  const sentinelFile = path.join(dir, STORE_SENTINEL_FILE);
  const seedArchivePath = path.join(dir, 'open-deeptutor-core-1.3.1-test-x64.tar.gz');
  const mapFile = path.join(dir, 'mapping.txt');
  await writeFile(manifestPath, '<Package/>');
  await writeFile(priPath, 'pri');
  await writeFile(sentinelFile, '{"channel":"microsoft-store"}');
  await writeFile(seedArchivePath, 'tarball');

  const count = await buildMappingFile({
    manifestPath,
    priPath,
    assetsDir,
    sourceDir,
    sentinelFile,
    seedArchivePath,
    mapFile,
  });
  const text = await readFile(mapFile, 'utf8');
  assert.equal(count, 7);
  assert.match(text, /"AppxManifest\.xml"/);
  assert.match(text, /"resources\.pri"/);
  assert.match(text, /"Assets\\StoreLogo\.scale-100\.png"/);
  assert.match(text, /"app\\resources\\store-package\.json"/);
  assert.match(text, /"app\\resources\\seed\\open-deeptutor-core-1\.3\.1-test-x64\.tar\.gz"/);
  assert.match(text, /"app\\Lucern\.exe"/);
  assert.doesNotMatch(text, /lucern\.portable/i);
  assert.doesNotMatch(text, /resources\\runtime\\/i);
  assert.doesNotMatch(text, /\[section\]/i);
});

test('buildMappingFile with msixSeedDir maps fixed-name layered tars and excludes single-archive seed', async t => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'lucern-msix-layered-'));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const sourceDir = path.join(dir, 'built');
  const assetsDir = path.join(dir, 'Assets');
  const msixSeedDir = path.join(dir, 'seed-msix');
  await mkdir(path.join(sourceDir, 'resources', 'seed'), { recursive: true });
  await mkdir(path.join(sourceDir, 'resources', 'runtime', 'python'), { recursive: true });
  await mkdir(assetsDir, { recursive: true });
  await mkdir(msixSeedDir, { recursive: true });
  await writeFile(path.join(sourceDir, 'Lucern.exe'), 'exe');
  await writeFile(path.join(sourceDir, 'lucern.portable'), '{}');
  await writeFile(path.join(sourceDir, 'resources', 'seed', 'runtime.json'), '{"archive":"old.tar.gz"}');
  await writeFile(path.join(sourceDir, 'resources', 'runtime', 'python', 'python.exe'), 'py');
  await writeFile(path.join(assetsDir, 'StoreLogo.scale-100.png'), 'png');
  await writeFile(path.join(msixSeedDir, 'runtime.json'), '{"layers":[]}');
  await writeFile(path.join(msixSeedDir, 'runtime-base.dat'), 'base');
  await writeFile(path.join(msixSeedDir, 'app-payload.dat'), 'app');
  const manifestPath = path.join(dir, 'AppxManifest.xml');
  const priPath = path.join(dir, 'resources.pri');
  const sentinelFile = path.join(dir, STORE_SENTINEL_FILE);
  const mapFile = path.join(dir, 'mapping.txt');
  await writeFile(manifestPath, '<Package/>');
  await writeFile(priPath, 'pri');
  await writeFile(sentinelFile, '{"channel":"microsoft-store"}');

  const count = await buildMappingFile({
    manifestPath,
    priPath,
    assetsDir,
    sourceDir,
    sentinelFile,
    msixSeedDir,
    mapFile,
  });
  const text = await readFile(mapFile, 'utf8');
  assert.equal(count, 8);
  assert.match(text, /"app\\resources\\seed\\runtime\.json"/);
  assert.match(text, /"app\\resources\\seed\\runtime-base\.dat"/);
  assert.match(text, /"app\\resources\\seed\\app-payload\.dat"/);
  assert.equal((text.match(/"app\\resources\\seed\\runtime\.json"/g) ?? []).length, 1);
  assert.doesNotMatch(text, /built\\resources\\seed/i);
  assert.doesNotMatch(text, /resources\\runtime\\/i);
  assert.doesNotMatch(text, /lucern\.portable/i);
});
