import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { generateKeyPairSync, sign } from 'node:crypto';
import { EventEmitter } from 'node:events';
import { access, mkdir, mkdtemp, readFile, rm, utimes, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import {
  canonicalManifest, criticalPaths, resolveBootSelection, sha256, stageRuntimeUpdate,
  stagingErrorCode, STAGING_RUNTIME_FILE, verifyManifest, versionAbove,
} from '../src/bundles.mjs';
import { gcRuntimesAndCaches } from '../src/disk-gc.mjs';
import { systemTar } from '../src/platform.mjs';
import { bootOutcome, spawnInstaller, updateOutcome, verifyHandoff } from '../src/update-handoff.mjs';
import { MIN_SHELL_VERSION, sealRuntimeManifest, verifyReleaseManifest } from '../scripts/lib/runtime-compatibility.mjs';

const { publicKey, privateKey } = generateKeyPairSync('ed25519');
const target = { arch: process.arch, platform: process.platform };
const fields = {
  ...target, formatVersion: 1, protocolVersion: 1, coreVersion: '1.2.9',
  runtimeId: '1.2.9-abcdef-x64', archive: 'core.tar.gz', sha256: 'a'.repeat(64),
};
const seal = overrides => sealRuntimeManifest({ ...fields, ...overrides }, privateKey);
const json = (file, data) => writeFile(file, JSON.stringify(data));

async function fixture(t) {
  const userRoot = await mkdtemp(path.join(os.tmpdir(), 'lucern-更新-'));
  t.after(() => rm(userRoot, { recursive: true, force: true, maxRetries: 5 }));
  const downloads = path.join(userRoot, 'downloads');
  await mkdir(downloads);
  const manifestFile = path.join(downloads, 'runtime.json');
  const shellVersion = MIN_SHELL_VERSION;
  return {
    userRoot, downloads, publicKey, shellVersion, coreVersion: MIN_SHELL_VERSION,
    currentManifest: { coreVersion: shellVersion, runtimeId: 'old' },
    manifestFile, operationId: 'operation-a', runtimeId: fields.runtimeId,
    expectedVersion: fields.coreVersion,
    resolveTrustedUpdateDownloadPath(file) {
      assert.equal(path.dirname(file), downloads);
      return file;
    },
  };
}

test('only ordered newer stable versions can enter desktop staging', () => {
  for (const [candidate, current, expected] of [
    ['v1.0', '1.0.0', false], ['1.0.2', '1.0.3', false], ['1.0.4rc1', '1.0', false],
    ['1.0.4+local', '1.0', false], ['1.2.4', '1.2.3-dev', false], ['01.2.3', '1.0', false],
    ['1.10', '1.9.3', true], ['2.0.0', 'v1.10', true], ['1.0.3', '1.0.2', true],
  ]) assert.equal(versionAbove(candidate, current), expected, candidate);
});

test('release sealing signs the checked-in minimum shell, verifies platform and keeps legacy readers', async t => {
  const options = await fixture(t);
  const signed = seal({ minShellVersion: '0.1' });
  assert.equal(verifyReleaseManifest(signed, publicKey, target, '1.2.9').minShellVersion, MIN_SHELL_VERSION);
  const olderCheckout = seal({ coreVersion: '1.0.4', runtimeId: '1.0.4-abcdef-x64' });
  assert.equal(verifyReleaseManifest(olderCheckout, publicKey, target, '1.0.4').minShellVersion, '1.0.4');
  const unavailable = resolveBootSelection({ staged: signed, shellVersion: '1.2.7', publicKey });
  assert.equal(unavailable.clearStaging, true);
  assert.notEqual(unavailable.source, 'staged');
  const legacy = { ...fields, signature: sign(null, Buffer.from(canonicalManifest(fields)), privateKey).toString('base64') };
  assert.equal(verifyManifest(legacy, publicKey).runtimeId, fields.runtimeId);
  assert.throws(() => verifyReleaseManifest(legacy, publicKey, target, '1.2.9'), /minShellVersion/);
  assert.throws(() => verifyReleaseManifest(signed, publicKey, { ...target, arch: 'other' }, '1.2.9'));
  for (const [manifest, code] of [
    [signed, 'shell_incompatible'], [{ ...signed, minShellVersion: '3.0.0' }, 'signature_invalid'],
  ]) {
    await json(options.manifestFile, manifest);
    await assert.rejects(stageRuntimeUpdate({ ...options, manifestSha256: await sha256(options.manifestFile), shellVersion: '1.2.7' }), e => stagingErrorCode(e) === code);
  }
});

test('real extraction and post-rename barriers exclude GC and serialize publishers until pointer commit', async t => {
  const options = await fixture(t);
  const source = path.join(options.userRoot, 'source');
  for (const relative of criticalPaths()) {
    const file = path.join(source, relative);
    await mkdir(path.dirname(file), { recursive: true });
    await writeFile(file, 'test');
  }
  execFileSync(systemTar(), ['-czf', '../downloads/core.tar.gz', '.'], { cwd: source });
  const manifest = seal({ sha256: await sha256(path.join(options.downloads, fields.archive)) });
  await json(options.manifestFile, manifest);
  options.manifestSha256 = await sha256(options.manifestFile);
  const pointer = path.join(options.userRoot, STAGING_RUNTIME_FILE);
  await assert.rejects(stageRuntimeUpdate({ ...options, manifestSha256: undefined }), /Incomplete/);
  const otherFile = path.join(options.downloads, 'next.json');
  const otherManifest = seal({ coreVersion: '1.2.10', runtimeId: 'next', sha256: manifest.sha256 });
  await json(otherFile, otherManifest);
  const other = { ...options, manifestFile: otherFile, manifestSha256: await sha256(otherFile),
    runtimeId: otherManifest.runtimeId, expectedVersion: otherManifest.coreVersion, operationId: 'operation-b' };
  const barriers = [];
  const entered = Promise.withResolvers();
  const release = Promise.withResolvers();
  const first = stageRuntimeUpdate({ ...options, async progress(step, dir) {
    if (!['unpacking', 'publishing'].includes(step)) return;
    barriers.push(step);
    if (step === 'unpacking') {
      assert.match(path.basename(dir), /^\.install-/);
      entered.resolve();
      await release.promise;
    } else {
      assert.equal(path.basename(dir), manifest.runtimeId);
    }
    await assert.rejects(access(pointer), { code: 'ENOENT' });
    const gc = await gcRuntimesAndCaches(options.userRoot, { now: Date.now() + 2 * 86400000 });
    assert.equal(gc.skippedReason, 'runtime_in_progress');
    await access(dir);
  } });
  await Promise.race([entered.promise, first]);
  let otherEntered = false;
  const second = stageRuntimeUpdate({ ...options, canPublish: () => { otherEntered = true; return true; } });
  const conflict = assert.rejects(stageRuntimeUpdate(other),
    e => stagingErrorCode(e) === 'candidate_conflict');
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(otherEntered, false);
  release.resolve();
  await Promise.all([first, second, conflict]);
  assert.deepEqual(barriers, ['unpacking', 'publishing']);
  assert.equal(JSON.parse(await readFile(pointer)).operationId, options.operationId);
  assert.deepEqual((await gcRuntimesAndCaches(options.userRoot)).removedRuntimes, []);

  const identity = { mode: 'runtime', version: fields.coreVersion, runtimeId: fields.runtimeId,
    manifestSha256: options.manifestSha256, operationId: options.operationId };
  const verify = input => verifyHandoff({ ...options, input });
  const accepted = await verify(identity);
  assert.equal(accepted.runtimeId, fields.runtimeId);
  assert.ok(Object.isFrozen(accepted.manifest));
  await assert.rejects(verify({ mode: 'runtime', installerSha256: 'unrelated' }));
  await assert.rejects(verify({ ...identity, installerSha256: 'unrelated' }));
  assert.equal((await verify({ mode: 'runtime' })).ok, true);
  await assert.rejects(verify({ mode: 'runtime', operationId: options.operationId }));
  for (const key of Object.keys(identity)) await assert.rejects(verify({ ...identity, [key]: 'changed' }));
  const receipt = path.join(options.downloads, 'installer-handoff.json');
  await json(receipt, { name: 'Lucern.exe' });
  await assert.rejects(verify({ mode: 'runtime' }));
  await rm(receipt);
  assert.equal((await verify({ ...identity, abandon: true })).abandoned, true);
  await assert.rejects(access(pointer), { code: 'ENOENT' });
});

test('GC respects 24 hours for both temporary patterns and all three live pointers', async t => {
  const { userRoot } = await fixture(t);
  const now = Date.now();
  const stale = ['.install-stale', 'stale.installing'];
  for (const id of [...stale, '.install-now', 'new.installing', 'active', 'candidate', 'previous', 'pending']) {
    const dir = path.join(userRoot, 'runtimes', id);
    await mkdir(dir, { recursive: true });
    if (stale.includes(id)) await utimes(dir, new Date(0), new Date(now - 86400001));
  }
  await json(path.join(userRoot, 'active.json'), { runtimeId: 'active' });
  await json(path.join(userRoot, STAGING_RUNTIME_FILE), { stagingRuntimeId: 'pending' });
  await json(path.join(userRoot, 'upgrade.json'), {
    phase: 'complete', previous: { runtimeId: 'previous' }, candidate: { runtimeId: 'candidate' },
  });
  assert.deepEqual((await gcRuntimesAndCaches(userRoot, { now })).removedRuntimes.sort(), stale);
});

test('recovered candidates cannot be staged again or silently selected after a rollback', async t => {
  const options = await fixture(t);
  const candidate = seal();
  const previous = seal({ coreVersion: MIN_SHELL_VERSION, runtimeId: 'old' });
  const transaction = { phase: 'recovered', candidate, previous };
  await json(path.join(options.userRoot, 'upgrade.json'), transaction);
  await json(options.manifestFile, candidate);
  options.manifestSha256 = await sha256(options.manifestFile);
  await assert.rejects(stageRuntimeUpdate(options), e => stagingErrorCode(e) === 'runtime_quarantined');
  const boot = resolveBootSelection({ builtIn: previous, staged: candidate, transaction, publicKey });
  assert.equal(boot.manifest.runtimeId, previous.runtimeId);
  assert.equal(boot.clearStaging, true);
  const result = bootOutcome(transaction, undefined, previous.runtimeId);
  assert.deepEqual(updateOutcome(result), { expectedRuntimeId: candidate.runtimeId,
    actualRuntimeId: previous.runtimeId, fallbackReason: 'runtime_rollback' });
  assert.equal(bootOutcome(transaction, candidate.runtimeId, previous.runtimeId).fallbackReason, 'staged_unavailable');
});

test('a database preflight cannot quarantine a runtime that has not started', async t => {
  const { userRoot } = await fixture(t);
  const { prepareRuntimeTrial, finishUpgradeRecovery } = await import('../src/update-handoff.mjs');
  const transactionFile = path.join(userRoot, 'upgrade.json');
  const stagingFile = path.join(userRoot, STAGING_RUNTIME_FILE);
  const activeFile = path.join(userRoot, 'active.json');
  const pointers = { transactionFile, stagingFile, activeFile, writeJSON: json };
  const persist = value => json(transactionFile, value);
  const readRecord = async file => JSON.parse(await readFile(file, 'utf8'));
  const candidate = seal();
  const previous = seal({ coreVersion: MIN_SHELL_VERSION, runtimeId: 'old' });
  const knownFailure = { phase: 'recovered', candidate: { runtimeId: 'rejected' },
    quarantinedRuntimeId: 'rejected', fallbackReason: 'runtime_rollback' };
  const transaction = { phase: 'testing', candidate, previous, candidateSource: 'builtIn' };
  await json(activeFile, previous);
  await json(stagingFile, { manifest: candidate });
  await persist(knownFailure);

  const preflight = async () => {
    const record = await readRecord(transactionFile);
    assert.equal(record.phase, 'testing');
    assert.equal(record.candidate.runtimeId, candidate.runtimeId);
    throw new Error('database locked');
  };
  await assert.rejects(prepareRuntimeTrial({ transaction, previousTransaction: knownFailure,
    preflight, persist }), /database locked/);
  await finishUpgradeRecovery(await readRecord(transactionFile), pointers);
  assert.deepEqual(await readRecord(transactionFile), knownFailure);
  assert.deepEqual(await readRecord(activeFile), previous);
  assert.deepEqual(await readRecord(stagingFile), { manifest: candidate });
  assert.equal(resolveBootSelection({ builtIn: candidate, saved: previous,
    transaction: await readRecord(transactionFile), publicKey }).manifest.runtimeId, candidate.runtimeId);

  // A later launch really did enter testing. Reset only the failed candidate and its staging pointer.
  const options = { preflightDone: true, readonlySchema: true };
  assert.equal(await prepareRuntimeTrial({ transaction, previousTransaction: knownFailure, persist,
    preflight: async () => options }), options);
  assert.deepEqual(await readRecord(transactionFile), transaction);
  await finishUpgradeRecovery({ ...await readRecord(transactionFile), failed: true }, pointers);
  const failed = await readRecord(transactionFile);
  assert.equal(failed.quarantinedRuntimeId, candidate.runtimeId);
  assert.equal(failed.fallbackReason, 'runtime_rollback');
  assert.deepEqual(await readRecord(activeFile), previous);
  await assert.rejects(access(stagingFile), { code: 'ENOENT' });
});

test('cancelled first-install preflight restores an empty journal and keeps validation mandatory', async t => {
  const { userRoot } = await fixture(t);
  const { prepareRuntimeTrial, finishUpgradeRecovery } = await import('../src/update-handoff.mjs');
  const transactionFile = path.join(userRoot, 'upgrade.json');
  const pointers = { transactionFile, stagingFile: path.join(userRoot, STAGING_RUNTIME_FILE),
    activeFile: path.join(userRoot, 'active.json'), writeJSON: json };
  const transaction = { phase: 'testing', candidate: seal(), previous: null };
  const persist = value => json(transactionFile, value);
  const captured = async () => JSON.parse(await readFile(transactionFile, 'utf8'));
  const cancelled = await prepareRuntimeTrial({ transaction, previousTransaction: null, persist,
    preflight: async () => null });
  assert.equal(cancelled, null);
  await finishUpgradeRecovery(await captured(), pointers);
  await assert.rejects(access(transactionFile), { code: 'ENOENT' });
  await assert.rejects(access(pointers.activeFile), { code: 'ENOENT' });

  const { validatePreflightReport } = await import('../src/runtime.mjs');
  await assert.rejects(prepareRuntimeTrial({ transaction, previousTransaction: null, persist,
    preflight: () => validatePreflightReport({ status: 'busy_or_inaccessible', complete: false }) }),
  /SQLite preflight incomplete/);
  await finishUpgradeRecovery(await captured(), pointers);
  await assert.rejects(access(transactionFile), { code: 'ENOENT' });

  // A clean-shutdown fast path still arms rollback before the worker starts.
  assert.deepEqual(await prepareRuntimeTrial({ transaction, persist }), {});
  assert.deepEqual(await captured(), transaction);
  await finishUpgradeRecovery(await captured(), pointers);
  assert.equal((await captured()).fallbackReason, 'interrupted_upgrade');
  assert.equal((await captured()).quarantinedRuntimeId, transaction.candidate.runtimeId);
});

test('a failed trial write cannot turn an unfinished preflight into a runtime failure', async t => {
  const { userRoot } = await fixture(t);
  const { prepareRuntimeTrial, finishUpgradeRecovery } = await import('../src/update-handoff.mjs');
  const transactionFile = path.join(userRoot, 'upgrade.json');
  const transaction = { phase: 'testing', candidate: seal(), previous: null };
  const previousTransaction = { phase: 'complete', actualRuntimeId: 'unchanged' };
  const preflight = async () => ({ preflightDone: true });
  const persist = async record => {
    if (record === transaction) throw new Error('disk full');
    await json(transactionFile, record);
  };
  await assert.rejects(prepareRuntimeTrial({ transaction, previousTransaction, preflight, persist }), /disk full/);
  const checkpoint = JSON.parse(await readFile(transactionFile, 'utf8'));
  await finishUpgradeRecovery(checkpoint, { transactionFile, writeJSON: json });
  assert.deepEqual(JSON.parse(await readFile(transactionFile, 'utf8')), previousTransaction);
  await assert.rejects(prepareRuntimeTrial({ preflight: async () => { throw new Error('locked'); } }), /locked/);
});

test('installer requires intact receipt, version, path and final file hash before launch', async t => {
  const options = await fixture(t);
  const name = 'Lucern-Windows-v1.2.9-Setup.exe';
  const installerPath = path.join(options.downloads, name);
  await writeFile(installerPath, 'fixture only');
  const installerSha256 = await sha256(installerPath);
  const identity = { operationId: options.operationId, version: fields.coreVersion };
  const input = { mode: 'installer', installerPath, installerSha256, ...identity };
  const check = changes => verifyHandoff({ ...options, input: { ...input, ...changes } });
  await assert.rejects(check());
  await json(path.join(options.downloads, 'installer-handoff.json'), { name, sha256: installerSha256, ...identity });
  assert.equal((await check()).file, installerPath);
  for (const key of Object.keys(input)) await assert.rejects(check({ [key]: 'changed' }));
  await assert.rejects(verifyHandoff({ ...options, input, coreVersion: fields.coreVersion }));
  await writeFile(installerPath, 'altered');
  await assert.rejects(check());
});

test('an asynchronous child error leaves the app alive, only spawn commits quit', async () => {
  let quits = 0;
  const requestQuit = () => quits++;
  const spawn = event => (file, flags, options) => {
    assert.deepEqual(flags, ['/UPDATE', '/AUTOSTART']);
    assert.equal(options.windowsHide, false);
    assert.equal(options.shell, false);
    const child = new EventEmitter();
    child.unref = () => {};
    setImmediate(() => child.emit(event, new Error('launch failed')));
    return child;
  };
  await assert.rejects(spawnInstaller('fixture', spawn('error'), requestQuit), /launch failed/);
  assert.equal(quits, 0);
  const retry = spawnInstaller('fixture', spawn('spawn'), requestQuit);
  assert.equal(quits, 0);
  await retry;
  assert.equal(quits, 1);
});

test('Plan B WPF installer and uninstaller wait for exact exe, abort on timeout, and never kill the process tree', async () => {
  const setupSrc = await readFile(new URL('../platforms/windows-x64/setup-ui/LucernSetup.cs', import.meta.url), 'utf8');
  const uninstSrc = await readFile(new URL('../platforms/windows-x64/setup-ui/LucernUninstaller.cs', import.meta.url), 'utf8');
  for (const src of [setupSrc, uninstSrc]) {
    assert.doesNotMatch(src, /taskkill|Stop-Process|TerminateProcess|Process\.Kill/i);
    assert.match(src, /supports_quit_flag/);
    assert.match(src, /SupportsQuitFlag\(\)\s*\?\s*96\s*:\s*10/);
    assert.match(src, /psi\.Arguments\s*=\s*"--quit-if-running"/);
    assert.match(src, /NativeMethods\.CreateFileW\(\s*LongPath\(exePath\),\s*NativeMethods\.GENERIC_WRITE,\s*0,/);
  }
  assert.match(setupSrc, /failStep\s*=\s*"graceful_stop"[\s\S]*if \(!GracefulStopLucern\(installDir\)\)[\s\S]*return false;/);
  assert.match(uninstSrc, /if \(!GracefulStopLucern\(installDir,[\s\S]*return false;/);
});

test('Plan B WPF installer journals only packaged entries on the destination volume and rolls back in LIFO reverse order', async () => {
  const src = await readFile(new URL('../platforms/windows-x64/setup-ui/LucernSetup.cs', import.meta.url), 'utf8');
  assert.match(src, /AppContext\.SetSwitch\("Switch\.System\.IO\.UseLegacyPathHandling",\s*false\)/);
  assert.match(src, /AppContext\.SetSwitch\("Switch\.System\.IO\.BlockLongPaths",\s*false\)/);
  assert.match(src, /public static string LongPath\(string p\)/);
  assert.match(src, /public static bool IsProtectedWorkspacePath\(string candidatePath\)/);

  const runInstall = src.split('public static bool RunInstall(')[1];
  let pos = -1;
  for (const token of [
    'failStep = "protect_workspace";',
    'failStep = "stage_dir";',
    'failStep = "verify_payload";',
    'failStep = "extract_files";',
    'failStep = "check_payload_stage";',
    'failStep = "check_entry";',
    'failStep = "graceful_stop";',
    'failStep = "backup_entry";',
    'failStep = "publish_entry";',
    'failStep = "check_payload_inst";',
    'failStep = "shortcuts_and_reg";',
    'while (published.Count > 0)',
    'while (backedUp.Count > 0)',
    'if (opts.AutoStart && !autostartLaunched)',
    'SafeDeleteTree(stageDir);',
  ]) {
    const next = runInstall.indexOf(token, pos + 1);
    assert.ok(next > pos, `missing or out-of-order token: ${token}`);
    pos = next;
  }
  assert.match(runInstall, /Stack<string> backedUp = new Stack<string>\(\);/);
  assert.match(runInstall, /Stack<string> published = new Stack<string>\(\);/);
  assert.match(runInstall, /if \(!restoreFailed\)\s*\{\s*SafeDeleteTree\(backupDir\);/);
  assert.match(src, /if \(_opts\.UpdateMode\)\s*\{\s*Close\(\);/);
});

test('Windows Plan B packaging verifies signed release artifacts, retires legacy NSIS, and supplies clean UTF-8 copy', async () => {
  const setupBytes = await readFile(new URL('../platforms/windows-x64/setup-ui/LucernSetup.cs', import.meta.url));
  const uninstBytes = await readFile(new URL('../platforms/windows-x64/setup-ui/LucernUninstaller.cs', import.meta.url));
  for (const bytes of [setupBytes, uninstBytes]) {
    const text = new TextDecoder('utf-8', { fatal: true }).decode(bytes);
    assert.doesNotMatch(text, /\uFFFD|锟斤拷|Ã|Â|æœ/);
    assert.match(text, /[\u4e00-\u9fff]/);
  }
  const buildInstaller = await readFile(new URL('../platforms/windows-x64/setup-ui/build-installer.mjs', import.meta.url), 'utf8');
  assert.match(buildInstaller, /\/codepage:65001/);
  assert.match(buildInstaller, /Unexpected installer entry:/);
  const pkg = await readFile(new URL('../platforms/windows-x64/package.mjs', import.meta.url), 'utf8');
  assert.match(pkg, /await buildPlanBInstaller\(/);
  assert.doesNotMatch(pkg, /makensis|LUCERN_WIN_INSTALLER_ENGINE/i);
  assert.match(pkg, /verifyReleaseManifest[\s\S]*verifyReleaseManifest\(JSON\.parse\(await readFile\(runtimeManifest\)\)/);
  assert.match(pkg, /await sha256\(runtimeArchive\) !== seedManifest\.sha256/);
  const sealScript = await readFile(new URL('../scripts/seal-runtime.mjs', import.meta.url), 'utf8');
  assert.match(sealScript, /sealRuntimeManifest\(/);
});

test('successful builtIn and MSIX seed upgrades supersede the previous rollback outcome', async () => {
  const mainSrc = await readFile(new URL('../src/main.mjs', import.meta.url), 'utf8');
  assert.match(mainSrc, /candidateSource:\s*selection\.source/);
  assert.match(mainSrc, /shellVersion:\s*app\.getVersion\(\)/);
  assert.match(mainSrc, /selection\.source === 'builtIn' && Boolean\(transaction\)/);
  assert.match(mainSrc, /confirmedManifest\?\.runtimeId \?\? transaction\?\.candidate\.runtimeId/);

  const priorRollback = {
    phase: 'recovered',
    failed: true,
    candidate: { runtimeId: '1.2.8-cd9583837-x64' },
    quarantinedRuntimeId: '1.2.8-cd9583837-x64',
    fallbackReason: 'runtime_rollback',
  };
  const sameFallback = bootOutcome(priorRollback, undefined, '1.2.7-old-x64');
  assert.equal(sameFallback.quarantinedRuntimeId, priorRollback.candidate.runtimeId);
  assert.equal(sameFallback.fallbackReason, 'runtime_rollback');
  const upgraded = bootOutcome(priorRollback, '1.2.8-patched01-x64', '1.2.8-patched01-x64');
  assert.deepEqual(upgraded, {
    expectedRuntimeId: '1.2.8-patched01-x64',
    actualRuntimeId: '1.2.8-patched01-x64',
    fallbackReason: '',
  });
});
