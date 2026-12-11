import { spawn } from 'node:child_process';
import { createCipheriv, createDecipheriv, createHash, randomBytes, scrypt } from 'node:crypto';
import path from 'node:path';
import { promisify } from 'node:util';
import { privateDirectory, privateFile } from './private-paths.mjs';

const derive = promisify(scrypt);
const kdf = Object.freeze({ alg: 'scrypt', n: 32768, r: 8, p: 1 });

export function withoutVaultEnv(base) {
  return Object.fromEntries(Object.entries(base).filter(([key]) =>
    !/^(?:(?:LUCERN|DEEPTUTOR)_VAULT(?:_|$)|LUCERN_ALLOW_INSECURE_PLAINTEXT_VAULT$|DEEPTUTOR_DESKTOP_INSTANCE$)/i.test(key)));
}

export function vaultKeyId(key) {
  return createHash('sha256').update('lucern-kek-id:v1:').update(key).digest('hex').slice(0, 8);
}

function availableBackend(storage, platform) {
  try {
    if (!storage?.isEncryptionAvailable()) return null;
    if (platform === 'win32') return 'dpapi';
    if (platform === 'darwin') return 'keychain';
    const backend = storage.getSelectedStorageBackend();
    return ['gnome_libsecret', 'kwallet', 'kwallet5', 'kwallet6'].includes(backend) ? backend : null;
  } catch { return null; }
}

function validPassphrase(passphrase) {
  const length = typeof passphrase === 'string' ? Array.from(passphrase).length : 0;
  if (length < 8 || length > 4096) throw new Error('Passphrase must contain 8 to 4096 characters.');
}

function decode(value, length) {
  if (typeof value !== 'string' || value.length > 90000) throw new Error('Invalid key slot.');
  const bytes = Buffer.from(value, 'base64');
  if (!bytes.length || bytes.toString('base64') !== value || (length && bytes.length !== length)) {
    bytes.fill(0);
    throw new Error('Invalid key slot.');
  }
  return bytes;
}

async function passphraseKey(passphrase, salt) {
  validPassphrase(passphrase);
  return derive(passphrase, salt, 32, { N: kdf.n, r: kdf.r, p: kdf.p, maxmem: 64 * 1024 * 1024 });
}

export async function wrapPassphrase(key, passphrase) {
  const salt = randomBytes(16), nonce = randomBytes(12);
  const derived = await passphraseKey(passphrase, salt);
  try {
    const cipher = createCipheriv('aes-256-gcm', derived, nonce);
    cipher.setAAD(Buffer.from('lucern-kek-wrap:v1:' + vaultKeyId(key)));
    const blob = Buffer.concat([cipher.update(key), cipher.final(), cipher.getAuthTag()]);
    return { kdf: { ...kdf, salt_b64: salt.toString('base64') }, nonce_b64: nonce.toString('base64'),
      wrapped_kek_b64: blob.toString('base64') };
  } finally { derived.fill(0); }
}

export async function unwrapPassphrase(envelope, passphrase) {
  const slot = envelope?.slots?.passphrase;
  if (!slot || !Object.entries(kdf).every(([key, value]) => slot.kdf?.[key] === value)) throw new Error('Invalid passphrase slot.');
  const derived = await passphraseKey(passphrase, decode(slot.kdf.salt_b64, 16));
  try {
    const blob = decode(slot.wrapped_kek_b64, 48);
    const cipher = createDecipheriv('aes-256-gcm', derived, decode(slot.nonce_b64, 12));
    cipher.setAAD(Buffer.from('lucern-kek-wrap:v1:' + envelope.kid));
    cipher.setAuthTag(blob.subarray(32));
    const plain = cipher.update(blob.subarray(0, 32));
    try {
      cipher.final();
      if (vaultKeyId(plain) !== envelope.kid) throw new Error();
      return plain;
    } catch { plain.fill(0); throw new Error('The passphrase could not unlock the vault.'); }
  } finally { derived.fill(0); }
}

export function envelopeHelper(config, file) {
  return (command, request) => new Promise((resolve, reject) => {
    const child = spawn(config.pythonPath, ['-m', 'deeptutor.utils.secrets_vault', command, '--path', file], {
      cwd: config.sourcePath, windowsHide: true, shell: false, stdio: ['pipe', 'pipe', 'ignore'],
      env: { ...withoutVaultEnv(process.env), PYTHONHOME: undefined, PYTHONPATH: config.sourcePath,
        PYTHONUTF8: '1', DEEPTUTOR_HOME: config.runtimeHome, DEEPTUTOR_DATA_DIR: path.join(config.runtimeHome, 'data') },
    });
    const parts = [];
    let size = 0;
    const timeout = setTimeout(() => child.kill(), 15000);
    const fail = () => reject(new Error('The vault helper is unavailable.'));
    child.once('error', fail);
    child.stdin.on('error', fail);
    child.stdout.on('data', part => {
      size += part.length;
      if (size > 80000) { part.fill(0); child.kill(); }
      else parts.push(part);
    });
    child.once('close', code => {
      clearTimeout(timeout);
      const body = Buffer.concat(parts);
      try {
        const result = JSON.parse(body.toString('utf8'));
        if (size <= 80000 && ((code === 0 && result.ok === true) || (code === 3 && result.reason === 'conflict'))) resolve(result);
        else fail();
      } catch { fail(); }
      finally { body.fill(0); for (const part of parts) part.fill(0); }
    });
    const frame = request ? Buffer.from(JSON.stringify(request) + '\n') : Buffer.alloc(0);
    child.stdin.end(frame, () => frame.fill(0));
  });
}

export class DesktopVault {
  #key;
  #envelope;
  #source;
  #reason = 'unconfigured';
  #busy = Promise.resolve();

  constructor({ file, safeStorage, platform = process.platform, helper, harden = true }) {
    Object.assign(this, { file, safeStorage, platform, helper, harden });
  }

  // Serialize IPC actions within this shell; the Python publisher serializes
  // cross-process mutations against CLI/other desktop writers as well.
  perform(fn) {
    const task = this.#busy.then(fn);
    this.#busy = task.catch(() => {});
    return task;
  }

  status() {
    return { status: this.#key ? 'unlocked' : this.#reason === 'unconfigured' ? 'unconfigured' : 'locked',
      kid: this.#envelope?.kid ?? null, slots: Object.keys(this.#envelope?.slots ?? {}).sort(),
      reason: this.#reason, issues: [] };
  }

  bootstrap() {
    const { status, kid, reason } = this.status();
    return this.#key ? { status, kid, source: this.#source, kek_b64: this.#key.toString('base64') } : { status, kid, reason };
  }

  dispose() { this.#key?.fill(0); this.#key = undefined; }

  async #read() {
    const { envelope } = await this.helper('read-envelope');
    if (envelope !== null && (envelope?.schema !== 1 || !/^[a-f0-9]{8}$/.test(envelope.kid) || !envelope.slots)) {
      throw new Error('Invalid vault envelope.');
    }
    if (envelope && this.harden) {
      await privateDirectory(path.dirname(this.file));
      await privateFile(this.file);
    }
    if (this.#key && (!envelope || vaultKeyId(this.#key) !== envelope.kid)) {
      this.dispose();
      this.#reason = envelope ? 'vault_locked' : 'unconfigured';
    }
    this.#envelope = envelope;
    return envelope;
  }

  async #publish(expected, envelope) {
    const result = await this.helper('write-envelope', { expected, envelope });
    if (!result.ok) {
      await this.#read();
      throw new Error('The vault changed. Retry the operation.');
    }
    this.#envelope = envelope;
    if (this.#key && vaultKeyId(this.#key) !== envelope.kid) {
      this.dispose();
      this.#reason = 'vault_locked';
    }
    // The Python CAS already published an owner-only file. Check the native
    // desktop access policy before handing this newly persisted key to the core.
    if (this.harden) {
      await privateDirectory(path.dirname(this.file));
      await privateFile(this.file);
    }
  }

  #install(key, source) {
    if (key.length !== 32 || vaultKeyId(key) !== this.#envelope?.kid) {
      key.fill(0);
      throw new Error('The vault key does not match the stored envelope.');
    }
    this.dispose();
    this.#key = key;
    this.#source = source;
    this.#reason = null;
    return this.status();
  }

  #wrapKeychain(key, backend) {
    return { backend_hint: backend, wrapped_kek_b64: this.safeStorage.encryptString(key.toString('base64')).toString('base64') };
  }

  async #create(expected, passphrase) {
    const backend = availableBackend(this.safeStorage, this.platform);
    const key = randomBytes(32);
    try {
      let primary, slot;
      if (passphrase !== undefined) {
        primary = 'passphrase';
        slot = await wrapPassphrase(key, passphrase);
      } else {
        if (!backend) throw new Error('The OS keychain is unavailable.');
        primary = 'electron_safestorage';
        slot = this.#wrapKeychain(key, backend);
      }
      await this.#publish(expected, { schema: 1, kid: vaultKeyId(key), created_at: new Date().toISOString(),
        primary_slot: primary, slots: { [primary]: slot } });
      return this.#install(Buffer.from(key), primary);
    } finally { key.fill(0); }
  }

  async resolveDesktopVault({ preferKeychain = false } = {}) {
    try {
      const env = await this.#read();
      if (this.#key) return this.status();
      this.#reason = 'vault_locked';
      const backend = availableBackend(this.safeStorage, this.platform);
      if (!env) {
        this.#reason = 'unconfigured';
        if (!backend) return this.status();
        try { return await this.#create(null); }
        catch { if (!this.#envelope) return this.status(); }
      }
      const current = this.#envelope;
      this.#reason = 'vault_locked';
      if (!preferKeychain && current.primary_slot === 'passphrase') return this.status();
      if (backend && current.slots.electron_safestorage) {
        const wrapped = decode(current.slots.electron_safestorage.wrapped_kek_b64);
        return this.#install(decode(this.safeStorage.decryptString(wrapped), 32), 'electron_safestorage');
      }
      if (this.platform === 'win32' && current.slots.windows_dpapi) {
        const result = await this.helper('unwrap-windows');
        if (result.kid === current.kid) return this.#install(decode(result.kek_b64, 32), 'windows_dpapi');
      }
    } catch { this.dispose(); this.#reason = 'vault_locked'; }
    return this.status();
  }

  async publicKid() {
    return (await this.#read())?.kid ?? null;
  }

  async retryKeychain() { return this.resolveDesktopVault({ preferKeychain: true }); }

  async unlockWithPassphrase(passphrase) {
    const current = await this.#read();
    return this.#install(await unwrapPassphrase(current, passphrase), 'passphrase');
  }

  async addPassphraseSlot(passphrase) {
    const current = await this.#read();
    if (!current) return this.#create(null, passphrase);
    if (!this.#key) throw new Error('Unlock the vault before changing its passphrase.');
    const slot = await wrapPassphrase(this.#key, passphrase);
    await this.#publish(current, { ...current, slots: { ...current.slots, passphrase: slot } });
    return this.status();
  }

  async resetVault({ confirmed, expected_kid: expectedKid, passphrase } = {}) {
    const current = await this.#read();
    if (confirmed !== true || !current || current.kid !== expectedKid) throw new Error('Confirm the current vault before resetting it.');
    return this.#create(current, passphrase);
  }
}

export function vaultIpcGate({ getOrigin, assertTrustedContent, now = Date.now }) {
  let attempts = [];
  return async (event, action, run) => {
    assertTrustedContent(event);
    const origin = new URL(getOrigin());
    if (origin.protocol !== 'http:' || origin.hostname !== '127.0.0.1' || !origin.port || origin.username || origin.password) {
      throw new Error('Untrusted desktop vault origin.');
    }
    const statusURL = origin.origin + '/api/settings/vault/status';
    const response = await event.sender.session.fetch(statusURL, {
      method: 'GET', credentials: 'include', redirect: 'error', cache: 'no-store',
      headers: { Accept: 'application/json' }, signal: AbortSignal.timeout(6000),
    });
    if (response.status !== 200 || response.url !== statusURL || !/^application\/json\b/i.test(response.headers.get('content-type') ?? '')) {
      throw new Error('Desktop vault administrator access is required.');
    }
    const status = await response.json();
    if (!['unconfigured', 'locked', 'unlocked'].includes(status?.status) ||
        !(status.kid === null || (typeof status.kid === 'string' && /^[a-f0-9]{8}$/.test(status.kid))) ||
        !Array.isArray(status.slots) || !Array.isArray(status.issues) ||
        !(status.reason === null || typeof status.reason === 'string')) throw new Error('Invalid vault authorization response.');
    assertTrustedContent(event);
    if (getOrigin() !== origin.origin) throw new Error('Desktop origin changed.');
    if (action === 'vault-status') return status;
    const time = now();
    attempts = attempts.filter(previous => time - previous < 60000);
    if (attempts.length >= 8) throw new Error('Too many vault requests. Try again later.');
    attempts.push(time);
    return run();
  };
}
