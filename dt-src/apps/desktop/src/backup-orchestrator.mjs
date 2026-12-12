import { createHash, randomUUID } from 'node:crypto';
import { createReadStream } from 'node:fs';
import { privateDirectory, checkedDirectory } from './private-paths.mjs';
import { lstat, mkdir, open, readdir, readFile, rename, rm } from 'node:fs/promises';
import path from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';

const PRESERVED = ['user/runtime', 'parse_cache', 'user/logs', 'electron-profile'];
const validId = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/;
// The single-instance Electron main process owns both the restore and GC.
const liveOperations = new Map();
function keyFor(dir) {
  const key = path.resolve(dir);
  return process.platform === 'win32' ? key.toLowerCase() : key;
}

async function withLease(dir, operation, run) {
  const key = keyFor(dir);
  if (liveOperations.has(key)) {
    if (operation === 'gc') return { removed: [], skipped: 'transaction_active' };
    throw new Error('A restore or cleanup is already in progress.');
  }
  liveOperations.set(key, operation);
  try {
    return await run();
  } finally {
    liveOperations.delete(key);
  }
}

async function inspect(file) {
  try {
    const stat = await lstat(file);
    if (stat.isSymbolicLink()) throw new Error('A backup path was redirected.');
    return stat;
  } catch (error) {
    if (error.code === 'ENOENT') return null;
    throw error;
  }
}
async function syncDirectory(dir) {
  let handle;
  try {
    handle = await open(dir, 'r');
    await handle.sync();
  } catch (error) {
    if (process.platform !== 'win32' || !['EISDIR', 'EINVAL', 'EPERM', 'EACCES'].includes(error.code))
      throw error;
  } finally {
    await handle?.close();
  }
}
async function move(a, b) {
  if (await inspect(b)) throw new Error('A restore destination already exists.');
  await rename(a, b);
  await syncDirectory(path.dirname(b));
}
async function tryMove(a, b) {
  const deadline = Date.now() + 5000;
  let pause = 30;
  for (;;) {
    try {
      return await move(a, b);
    } catch (error) {
      if (!['EBUSY', 'EACCES', 'EPERM'].includes(error.code) || Date.now() >= deadline) throw error;
      await delay(pause);
      pause = Math.min(500, pause * 2);
    }
  }
}
async function ensureSafeAncestors(root, relative) {
  let current = root;
  if (!(await inspect(current))?.isDirectory()) throw new Error('Missing restore root.');
  for (const part of relative.split('/').slice(0, -1)) {
    current = path.join(current, part);
    await inspect(current);
  }
}
async function localOwners(root) {
  const users = path.join(root, 'users');
  if (!(await inspect(users))?.isDirectory()) return [''];
  const owners = [''];
  for (const name of await readdir(users)) {
    if ((await inspect(path.join(users, name)))?.isDirectory()) owners.push('users/' + name + '/');
  }
  return owners.sort();
}

async function registryStamp(root) {
  const hash = createHash('sha256').update(JSON.stringify(await localOwners(root)));
  for (const name of ['system/auth/users.json', 'user/auth_users.json']) {
    await ensureSafeAncestors(root, name);
    const file = path.join(root, name);
    if ((await inspect(file))?.isFile()) {
      hash.update(name);
      for await (const bytes of createReadStream(file)) hash.update(bytes);
    }
  }
  return hash.digest('hex');
}

// Only locally enumerated fixed store names may move. Never accept paths
// supplied by an archive, read the credential payload, or copy a KEK.
async function transferPrivate(from, to, restoring = false) {
  if (!(await inspect(from))?.isDirectory()) return;
  for (const owner of await localOwners(from)) {
    for (const store of ['user-secrets', 'user-mcp']) {
      const relative = owner + 'system/' + store;
      await ensureSafeAncestors(from, relative);
      const source = path.join(from, relative);
      if (!(await inspect(source))?.isDirectory()) continue;
      const target = path.join(to, relative);
      await checkedDirectory(path.dirname(target));
      if (restoring && await inspect(target)) continue;
      await mkdir(path.dirname(target), { recursive: true, mode: 0o700 });
      await move(source, target);
    }
  }
}

async function transferRuntime(from, to) {
  for (const rel of PRESERVED) {
    await ensureSafeAncestors(from, rel);
    await ensureSafeAncestors(to, rel);
    const source = path.join(from, rel),
      target = path.join(to, rel);
    if (await inspect(source)) {
      const parent = path.dirname(target);
      if (parent !== to && !(await inspect(parent))) await mkdir(parent);
      await move(source, target);
    }
  }
}

async function checkFamilyRegistry(root, summary) {
  if (summary.family_profiles_sha256 === undefined) return;
  const rel = 'system/family_profiles.json';
  await ensureSafeAncestors(root, rel);
  const file = path.join(root, rel);
  if (!(await inspect(file))?.isFile() ||
      createHash('sha256').update(await readFile(file)).digest('hex') !== summary.family_profiles_sha256) {
    throw new Error('Restored family profile registry is missing or changed.');
  }
}

// Bind confirmation to the validated, path-rewritten image. Never buffer a book in memory.
async function stageDigest(root, summary) {
  const hash = createHash('sha256');
  const files = new Set();
  async function visit(dir) {
    if (!(await inspect(dir))?.isDirectory()) throw new Error('Missing restore stage.');
    for (const name of (await readdir(dir)).sort()) {
      const file = path.join(dir, name);
      const info = await inspect(file);
      if (info?.isDirectory()) {
        await visit(file);
      } else {
        if (!info?.isFile()) throw new Error('Unexpected restore entry.');
        const rel = path.relative(root, file).split(path.sep).join('/');
        files.add(rel);
        hash.update(JSON.stringify([rel, info.size]));
        for await (const bytes of createReadStream(file)) hash.update(bytes);
      }
    }
  }
  await visit(root);
  await checkFamilyRegistry(root, summary);
  if (files.size !== summary.files || (summary.required_databases ?? []).some(db => !files.has(db))) {
    throw new Error('Restore stage does not match its manifest.');
  }
  return hash.digest('hex');
}

const DAY_MS = 24 * 60 * 60 * 1000;
const LOW_DISK_BYTES = 5 * 1024 * 1024 * 1024;

/**
 * Sweep orphaned restore staging/failed/aged previous directories (ADR-A2 §3.2 #5).
 */
export async function sweepStaleRestoreDirs(
  parentDir,
  journalPath,
  { now = Date.now(), freeBytes = Infinity } = {},
) {
  return withRestoreGcLease(parentDir, journalPath, sweep => sweep({ now, freeBytes }));
}

export async function withRestoreGcLease(parentDir, journalPath, collect) {
  return withLease(parentDir, 'gc', async () => {
    if (await inspect(journalPath)) return { removed: [], skipped: 'transaction_active' };
    return collect(({ now, freeBytes }) => sweepOrphans(parentDir, journalPath, now, freeBytes));
  });
}

async function sweepOrphans(parentDir, journalPath, now, freeBytes) {
  const removed = [];
  if (await inspect(journalPath)) return { removed, skipped: 'transaction_active' };
  const entries = await readdir(parentDir, { withFileTypes: true }).catch(() => []);
  const previous = [];
  for (const ent of entries) {
    if (!ent.isDirectory()) continue;
    const full = path.join(parentDir, ent.name);
    const info = await inspect(full).catch(() => null);
    if (!info) continue;
    if (ent.name.startsWith('data.restore-stage-')) {
      if (!validId.test(ent.name.slice('data.restore-stage-'.length)) || now - info.mtimeMs < DAY_MS) continue;
      if (liveOperations.get(keyFor(parentDir)) !== 'gc' || await inspect(journalPath)) {
        return { removed, skipped: 'transaction_active' };
      }
      await rm(full, { recursive: true, force: true });
      removed.push(ent.name);
    } else if (ent.name.startsWith('data.restore-failed-')) {
      if (now - info.mtimeMs >= 72 * 3600 * 1000 || freeBytes < LOW_DISK_BYTES) {
        await rm(full, { recursive: true, force: true });
        removed.push(ent.name);
      }
    } else if (ent.name.startsWith('data.restore-previous-')) {
      previous.push({ name: ent.name, full, mtimeMs: info.mtimeMs });
    }
  }
  previous.sort((a, b) => b.mtimeMs - a.mtimeMs);
  for (let i = 0; i < previous.length; i += 1) {
    const stale = previous[i];
    if (i >= 1 || now - stale.mtimeMs >= 7 * DAY_MS || freeBytes < LOW_DISK_BYTES) {
      await rm(stale.full, { recursive: true, force: true });
      removed.push(stale.name);
    }
  }
  return { removed };
}

/** The host owns Electron views, process handles, the authenticated local server and native dialogs. */
export class BackupOrchestrator {
  constructor(host) {
    this.host = host;
    this.generation = 0;
    this.data = path.resolve(host.dataDir);
    if (path.basename(this.data) !== 'data') throw new Error('Expected the managed data directory.');
    this.parent = path.dirname(this.data);
    this.journal = path.resolve(host.profileDir, 'restore-transaction.json');
    if (this.journal.startsWith(this.data + path.sep)) throw new Error('The journal must survive the swap.');
  }
  paths(id) {
    if (!validId.test(id)) throw new Error('Invalid restore transaction ID.');
    return Object.fromEntries(
      ['stage', 'previous', 'failed'].map((kind) => [
        kind,
        path.join(this.parent, 'data.restore-' + kind + '-' + id),
      ])
    );
  }
  async journalPhase(tx, phase) {
    tx.phase = phase;
    const tmp = this.journal + '.' + randomUUID() + '.tmp';
    await mkdir(path.dirname(this.journal), { recursive: true, mode: 0o700 });
    const file = await open(tmp, 'wx', 0o600);
    try {
      await file.writeFile(JSON.stringify(tx));
      await file.sync();
    } finally {
      await file.close();
    }
    try {
      await rename(tmp, this.journal);
      await syncDirectory(path.dirname(this.journal));
    } finally {
      await rm(tmp, { force: true });
    }
  }
  async complete(tx, phase) {
    await this.journalPhase(tx, phase);
    if (phase === 'committed') {
      if (!tx.preservePrivate && tx.summary.private_impact?.local_stores?.length) {
        const isolation = path.join(this.host.profileDir, 'isolated-private', tx.id);
        await privateDirectory(isolation);
        await transferPrivate(this.paths(tx.id).previous, isolation);
      }
      const entries = await readdir(this.parent, { withFileTypes: true });
      const old = [];
      for (const ent of entries) {
        const id = ent.name.replace(/^data\.restore-previous-/, '');
        if (ent.isDirectory() && ent.name !== id && validId.test(id)) {
          const dir = this.paths(id).previous;
          old.push({ dir, timestamp: (await inspect(dir)).mtimeMs, current: id === tx.id });
        }
      }
      old.sort((a, b) => Number(b.current) - Number(a.current) || b.timestamp - a.timestamp);
      // ADR-A2 §0 Trap #7: keep strictly 1 previous copy (never 2x 15GB = 30GB!) and clean failed-*.
      for (const { dir } of old.slice(1)) await rm(dir, { recursive: true, force: true });
      for (const ent of entries) {
        const failedId = ent.name.replace(/^data\.restore-failed-/, '');
        if (ent.isDirectory() && ent.name !== failedId && validId.test(failedId)) {
          await rm(this.paths(failedId).failed, { recursive: true, force: true });
        }
      }
      if (tx.summary.rebuild_fts) await this.host.scheduleIndexRebuild();
      if (tx.summary.refill_fields?.length) await this.host.showCredentialNotice(tx.summary.refill_fields);
    } else if (phase === 'rolled_back') {
      await rm(this.paths(tx.id).failed, { recursive: true, force: true });
    }
    await rm(this.journal, { force: true });
    await syncDirectory(path.dirname(this.journal));
  }
  async rollback(tx, locations) {
    await this.journalPhase(tx, 'rolling_back');
    await this.host.detach();
    await this.host.stop();
    await this.host.assertIdle?.();
    if (await inspect(locations.previous)) {
      if (await inspect(this.data)) await tryMove(this.data, locations.failed);
      if (tx.summary.profile === 'full' && (await inspect(locations.failed)))
        await transferRuntime(locations.failed, locations.previous);
      if (tx.summary.profile === 'full' && (await inspect(locations.stage)))
        await transferRuntime(locations.stage, locations.previous);
      if (tx.preservePrivate) {
        await transferPrivate(locations.failed, locations.previous, true);
        await transferPrivate(locations.stage, locations.previous, true);
      }
      await tryMove(locations.previous, this.data);
    }
    await this.restartRecoveredHost();
    await rm(locations.stage, { force: true, recursive: true });
    await this.complete(tx, 'rolled_back');
  }
  async restartRecoveredHost() {
    try {
      await this.launchAndVerify();
    } catch (error) {
      await this.host.detach();
      await this.host.stop();
      await this.host.assertIdle?.();
      throw error;
    }
  }
  async launchAndVerify(expected = 0) {
    const generation = ++this.generation;
    const controller = new AbortController();
    const { signal } = controller;
    const check = () => {
      signal.throwIfAborted();
      if (generation !== this.generation) throw new Error('Restore launch superseded');
    };
    let timer;
    const operation = (async () => {
      check();
      await this.host.start(signal);
      check();
      const health = await this.host.checkHealth(signal, expected);
      check();
      if (expected && (!health?.ok || !Number.isSafeInteger(health.databases) || health.databases < expected)) {
        throw new Error('Restored database count is below the expected minimum.');
      }
      await this.host.attach(signal);
      check();
    })();
    const deadline = new Promise((_, reject) => {
      timer = setTimeout(() => {
        this.generation++;
        const reason = new Error('Restore startup timed out');
        controller.abort(reason);
        reject(reason);
      }, this.host.startTimeoutMs ?? 30000);
    });
    try { await Promise.race([operation, deadline]); }
    catch (error) {
      controller.abort(error);
      // Never begin rollback while the previous owner can still fork.
      let drainTimer;
      try {
        await Promise.race([operation.catch(() => {}), new Promise((_, reject) => {
          drainTimer = setTimeout(() => reject(Object.assign(
            new Error('Restore startup cancellation unconfirmed. Recovery journal retained.'),
            { pendingLaunch: true },
          )), this.host.drainTimeoutMs ?? 5000);
        })]);
      } finally { clearTimeout(drainTimer); }
      throw error;
    } finally { clearTimeout(timer); }
  }

  async verifyBoot(tx, locations, recovering = false) {
    await this.journalPhase(tx, 'verifying_boot');
    try {
      // On crash recovery an empty directory must not get a chance to
      // manufacture fresh databases during startup and pass the count.
      if (!(await inspect(this.data))?.isDirectory()) throw new Error('Missing restored data.');
      await checkFamilyRegistry(this.data, tx.summary);
      for (const rel of tx.summary.required_databases ?? []) {
        if (typeof rel !== 'string' || rel.split('/').some(p => !p || p === '.' || p === '..' || /[\\:]/.test(p))) {
          throw new Error('Invalid restore manifest path.');
        }
        await ensureSafeAncestors(this.data, rel);
        if (!(await inspect(path.join(this.data, rel)))?.isFile()) throw new Error('Missing restored database.');
      }
      const expected = Math.max(tx.summary.files > 0 ? 1 : 0, tx.summary.required_databases?.length ?? 0);
      await this.launchAndVerify(expected);
    } catch (error) {
      if (error.pendingLaunch) {
        await this.host.stop();
        throw error;
      }
      await this.rollback(tx, locations);
      if (recovering) return;
      throw error;
    }
    await this.complete(tx, 'committed');
  }
  async restore() {
    return withLease(this.parent, 'restore', () => this.restoreLocked());
  }
  async restoreLocked() {
    const id = randomUUID(),
      locations = this.paths(id);
    const tx = { id, summary: null };
    try {
      if (await inspect(this.journal)) throw new Error('A restore is already in progress.');
      const file = await this.host.chooseArchive();
      if (!file) return { canceled: true };
      await this.journalPhase(tx, 'preparing');
      const before = await registryStamp(this.data);
      const summary = await this.host.prepare(file, locations.stage);
      tx.summary = summary;
      const digest = await stageDigest(locations.stage, summary);
      const choice = await this.host.confirm(summary);
      if (!choice) return { canceled: true };
      tx.preservePrivate = choice === 'preserve' && summary.private_impact?.can_preserve === true;
      if (!(await inspect(locations.stage))?.isDirectory()) throw new Error('Missing restore stage.');
      await this.journalPhase(tx, 'draining');
      try {
        await this.host.detach();
        await this.host.stop();
        await this.host.assertIdle?.();
        if ((await stageDigest(locations.stage, summary)) !== digest) throw new Error('Restore stage changed.');
        if (tx.preservePrivate) {
          await this.host.checkBinding();
          if (await registryStamp(this.data) !== before) throw new Error('Account registry changed during restore');
        }
        await this.journalPhase(tx, 'swapping');
        await tryMove(this.data, locations.previous);
        if (summary.profile === 'full') await transferRuntime(locations.previous, locations.stage);
        if (tx.preservePrivate) await transferPrivate(locations.previous, locations.stage);
        await tryMove(locations.stage, this.data);
        await this.journalPhase(tx, 'swapped');
      } catch (error) {
        await this.rollback(tx, locations);
        throw error;
      }
      await this.verifyBoot(tx, locations);
      return { restored: true, summary };
    } finally {
      if (tx.phase === 'preparing') {
        await rm(locations.stage, { recursive: true, force: true });
        await this.complete(tx, 'aborted');
      }
    }
  }
  async recover() {
    return withLease(this.parent, 'recover', () => this.recoverLocked());
  }
  async recoverLocked() {
    if (!(await inspect(this.journal))) return false;
    const tx = JSON.parse(await readFile(this.journal, 'utf8'));
    const locations = this.paths(tx.id);
    switch (tx.phase) {
      case 'preparing':
      case 'draining':
      case 'rolled_back':
      case 'aborted':
        await rm(locations.stage, { recursive: true, force: true });
        await this.complete(tx, 'rolled_back');
        return false;
      case 'rolling_back':
        await this.rollback(tx, locations);
        return true;
      case 'swapping':
        // A crash after the second rename can precede the phase write.
        if (
          (await inspect(this.data)) &&
          (await inspect(locations.previous)) &&
          !(await inspect(locations.stage))
        ) {
          await this.verifyBoot(tx, locations, true);
        } else {
          await this.rollback(tx, locations);
        }
        return true;
      case 'swapped':
      case 'verifying_boot':
        await this.verifyBoot(tx, locations, true);
        return true;
      case 'committed':
        await this.restartRecoveredHost();
        await this.complete(tx, 'committed');
        return true;
      default:
        throw new Error('Unknown restore transaction phase.');
    }
  }
}
