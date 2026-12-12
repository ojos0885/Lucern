import { createWriteStream } from 'node:fs';
import { rename, stat, unlink } from 'node:fs/promises';
import path from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';

async function retrySharing(operation) {
  for (let retry = 0; ; retry++) {
    try { return await operation(); }
    catch (error) {
      if (retry >= 3 || !['EPERM', 'EBUSY'].includes(error.code)) throw error;
      await delay(25 * 2 ** retry);
    }
  }
}
import { redactText } from './log-redactor.mjs';
import { privateDirectory, privateFile } from './private-paths.mjs';

const DEFAULT_MAX_BYTES = 10 * 1024 * 1024;
const DEFAULT_MAX_FILES = 3;

/**
 * Bounded runtime log writer with live byte-count rotation (`runtime.log` -> `.1`..`.3`,
 * default 10 MiB x 4 = 40 MiB hard cap), owner-only ACL hardening, and A1 redaction hook.
 */
export class RotatingLogWriter {
  constructor(
    filePath,
    {
      maxBytes = DEFAULT_MAX_BYTES,
      maxFiles = DEFAULT_MAX_FILES,
      redact = redactText,
      renameFile = rename,
      hardenFile = privateFile,
      hardenDir = privateDirectory,
      onError = () => {},
    } = {},
  ) {
    this.filePath = path.resolve(filePath);
    this.maxBytes = Math.max(1024, Number(maxBytes) || DEFAULT_MAX_BYTES);
    this.maxFiles = Math.max(1, Number(maxFiles) || DEFAULT_MAX_FILES);
    this.redact = typeof redact === 'function' ? redact : (value => String(value ?? ''));
    this.renameFile = renameFile;
    this.hardenFile = hardenFile;
    this.hardenDir = hardenDir;
    this.onError = onError;
    this.stream = null;
    this.currentSize = 0;
    this.closed = false;
    this.degraded = false;
    this.tail = Buffer.alloc(0);
    this.queue = Promise.resolve();
  }

  _degrade(error) {
    if (this.degraded) return;
    this.degraded = true;
    this.onError(error);
  }

  _remember(safe) {
    const bytes = Buffer.concat([this.tail, Buffer.from(safe)]);
    this.tail = Buffer.from(bytes.subarray(-65536));
  }

  async open() {
    try { return await this._open(); }
    catch (error) { this._degrade(error); return this; }
  }

  async _open() {
    await this.hardenDir(path.dirname(this.filePath));
    await this.hardenFile(this.filePath, { create: true });
    this.currentSize = await stat(this.filePath).then(info => info.size).catch(() => 0);
    if (this.currentSize >= this.maxBytes) {
      await this._rotate();
    } else {
      this._openStream();
    }
    return this;
  }

  _openStream() {
    this.stream = createWriteStream(this.filePath, { flags: 'a', mode: 0o600 });
    this.stream.on('error', error => this._degrade(error));
  }

  async _closeStream() {
    const active = this.stream;
    this.stream = null;
    if (!active || active.destroyed) return;
    await new Promise(resolve => {
      active.once('close', resolve);
      active.end();
    });
  }

  async _rotate() {
    await this._closeStream();
    const oldest = `${this.filePath}.${this.maxFiles}`;
    await retrySharing(() => unlink(oldest)).catch(error => { if (error.code !== 'ENOENT') throw error; });
    for (let index = this.maxFiles - 1; index >= 1; index -= 1) {
      const from = `${this.filePath}.${index}`;
      const to = `${this.filePath}.${index + 1}`;
      await retrySharing(() => this.renameFile(from, to)).catch(error => { if (error.code !== 'ENOENT') throw error; });
    }
    await retrySharing(() => this.renameFile(this.filePath, `${this.filePath}.1`)).catch(error => {
      if (error.code !== 'ENOENT') throw error;
    });
    await this.hardenFile(this.filePath, { create: true });
    this.currentSize = 0;
    this._openStream();
  }

  write(chunk) {
    if (this.closed) return this.queue;
    const raw = Buffer.isBuffer(chunk) ? chunk.toString('utf8') : String(chunk ?? '');
    const safe = this.redact(raw);
    const bytes = Buffer.byteLength(safe, 'utf8');
    this.queue = this.queue
      .then(async () => {
        if (!this.degraded && !this.stream) await this.open();
        if (this.degraded) return this._remember(safe);
        if (this.currentSize > 0 && this.currentSize + bytes > this.maxBytes) {
          await this._rotate();
        }
        await new Promise((resolve, reject) => {
          this.stream.write(safe, 'utf8', error => (error ? reject(error) : resolve()));
        });
        this.currentSize += bytes;
        if (this.currentSize >= this.maxBytes) {
          await this._rotate();
        }
      })
      .catch(error => {
        this._degrade(error);
        this._remember(safe);
      });
    return this.queue;
  }

  async close() {
    this.closed = true;
    await this.queue.catch(() => {});
    await this._closeStream();
  }
}
