import { randomUUID } from 'node:crypto';
import { lstat, mkdir, open, readdir, readFile, rename, rm } from 'node:fs/promises';
import path from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';

const PRESERVED = ['user/runtime', 'parse_cache', 'user/logs', 'electron-profile'];
const validId = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/;
const liveOperations = new Set();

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
  await inspect(current);
  for (const part of relative.split('/').slice(0, -1)) {
    current = path.join(current, part);
    await inspect(current);
  }
}
async function transferRuntime(from, to) {
  for (const rel of PRESERVED) {
    await ensureSafeAncestors(from, rel);
    await ensureSafeAncestors(to, rel);
    const source = path.join(from, rel),
      target = path.join(to, rel);
    if (await inspect(source)) {
      await mkdir(path.dirname(target), { recursive: true });
      await move(source, target);
    }
  }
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
    if (await inspect(locations.previous)) {
      if (await inspect(this.data)) await tryMove(this.data, locations.failed);
      if (tx.summary.profile === 'full' && (await inspect(locations.failed)))
        await transferRuntime(locations.failed, locations.previous);
      if (tx.summary.profile === 'full' && (await inspect(locations.stage)))
        await transferRuntime(locations.stage, locations.previous);
      await tryMove(locations.previous, this.data);
    }
    await this.host.start();
    await this.host.checkHealth();
    await this.host.attach();
    await rm(locations.stage, { force: true, recursive: true });
    await this.complete(tx, 'rolled_back');
  }
  async verifyBoot(tx, locations, recovering = false) {
    await this.journalPhase(tx, 'verifying_boot');
    try {
      const controller = new AbortController();
      let timer;
      try {
        await Promise.race([
          (async () => {
            await this.host.start(controller.signal);
            controller.signal.throwIfAborted();
            await this.host.checkHealth(controller.signal);
          })(),
          new Promise((_, reject) => {
            timer = setTimeout(() => {
              const reason = new Error('Restored host did not become ready in 30 seconds.');
              controller.abort(reason);
              reject(reason);
            }, 30000);
          }),
        ]);
      } finally {
        clearTimeout(timer);
      }
      await this.host.attach();
    } catch (error) {
      await this.rollback(tx, locations);
      if (recovering) return;
      throw error;
    }
    await this.complete(tx, 'committed');
  }
  async restore() {
    if (liveOperations.has(this.journal)) throw new Error('A restore is already in progress.');
    liveOperations.add(this.journal);
    const id = randomUUID(),
      locations = this.paths(id);
    let tx;
    try {
      if (await inspect(this.journal)) throw new Error('A restore is already in progress.');
      const file = await this.host.chooseArchive();
      if (!file) return { canceled: true };
      const summary = await this.host.prepare(file, locations.stage);
      if (!(await this.host.confirm(summary))) return { canceled: true };
      tx = { id, phase: 'draining', summary };
      await this.journalPhase(tx, 'draining');
      try {
        await this.host.detach();
        await this.host.stop();
        await this.journalPhase(tx, 'swapping');
        await tryMove(this.data, locations.previous);
        if (summary.profile === 'full') await transferRuntime(locations.previous, locations.stage);
        await tryMove(locations.stage, this.data);
        await this.journalPhase(tx, 'swapped');
      } catch (error) {
        await this.rollback(tx, locations);
        throw error;
      }
      await this.verifyBoot(tx, locations);
      return { restored: true, summary };
    } finally {
      liveOperations.delete(this.journal);
      if (!(await inspect(this.journal))) await rm(locations.stage, { recursive: true, force: true });
    }
  }
  async recover() {
    if (!(await inspect(this.journal))) return false;
    const tx = JSON.parse(await readFile(this.journal, 'utf8'));
    const locations = this.paths(tx.id);
    switch (tx.phase) {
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
        await this.host.start();
        await this.host.checkHealth();
        await this.host.attach();
        await this.complete(tx, 'committed');
        return true;
      default:
        throw new Error('Unknown restore transaction phase.');
    }
  }
}
