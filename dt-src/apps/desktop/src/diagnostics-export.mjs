import { randomUUID } from 'node:crypto';
import { constants } from 'node:fs';
import { lstat, open, rename, unlink } from 'node:fs/promises';
import path from 'node:path';
import { redactText } from './log-redactor.mjs';
import { checkedDirectory, privateFile } from './private-paths.mjs';
import { discardResponse } from './response-cleanup.mjs';

const maxTail = 256 * 1024;

export async function desktopLogTail(file) {
  await checkedDirectory(path.dirname(file));
  let before;
  try { before = await lstat(file); }
  catch (error) { if (error.code === 'ENOENT') return null; throw error; }
  if (!before.isFile() || before.isSymbolicLink() || before.nlink !== 1) throw new Error('Invalid desktop log.');
  const handle = await open(file, constants.O_RDONLY | (constants.O_NOFOLLOW ?? 0));
  try {
    const info = await handle.stat();
    if (before.dev !== info.dev || before.ino !== info.ino || !info.isFile() || info.nlink !== 1) throw new Error('Desktop log changed.');
    const length = Math.min(maxTail, info.size);
    const buffer = Buffer.alloc(length);
    const { bytesRead } = await handle.read(buffer, 0, length, info.size - length);
    let text = buffer.toString('utf8', 0, bytesRead);
    buffer.fill(0);
    if (info.size > length) {
      const first = text.indexOf('\n');
      text = first < 0 ? '' : text.slice(first + 1);
      // A legacy log may begin inside a PEM that started before the byte window.
      const end = /-----END (?:[A-Z0-9 -]+ )?PRIVATE KEY-----/.exec(text);
      if (end && !/-----BEGIN (?:[A-Z0-9 -]+ )?PRIVATE KEY-----/.test(text.slice(0, end.index))) {
        text = text.slice(end.index + end[0].length);
      }
      text = text.replace(/^[A-Za-z0-9+/=]{40,}\r?$/gm, '[REDACTED]');
    }
    // Redact before selecting lines, so a PEM spanning the 500-line boundary
    // cannot lose its BEGIN marker while keeping its body.
    const lines = redactText(text).split(/\r?\n/);
    if (lines.at(-1) === '') lines.pop();
    const selected = [];
    let bytes = 0;
    for (let i = lines.length - 1; i >= Math.max(0, lines.length - 500); i--) {
      bytes += Buffer.byteLength(lines[i]) + (selected.length ? 1 : 0);
      if (bytes > maxTail) break;
      selected.push(lines[i]);
    }
    return selected.reverse().join('\n');
  } finally { await handle.close(); }
}

export function attachedDiagnosticsOrigin(services, message = 'The local diagnostics service is unavailable.') {
  const port = services?.backend;
  if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error(message);
  return 'http://127.0.0.1:' + port;
}

export async function exportDesktopDiagnostics({ origin, session, logPath, memoryTail, chooseFile, assertTrusted = () => {} }, options = {}) {
  assertTrusted();
  if (!options || typeof options !== 'object' || Array.isArray(options) ||
      Object.keys(options).some(key => !['include_beta_telemetry', 'include_logs'].includes(key) || typeof options[key] !== 'boolean')) {
    throw new Error('Invalid diagnostics options.');
  }
  if (typeof origin !== 'string' || !origin) {
    throw new Error('The local diagnostics service is unavailable.');
  }
  let local;
  try { local = new URL(origin); }
  catch { throw new Error('The local diagnostics service is unavailable.'); }
  if (local.protocol !== 'http:' || local.hostname !== '127.0.0.1' || !local.port || local.origin !== origin) {
    throw new Error('The local diagnostics service is unavailable.');
  }
  const api = origin + '/api/settings/diagnostics/bundle/';
  const fetchOptions = { credentials: 'include', cache: 'no-store', redirect: 'error' };
  const previewURL = api + 'preview?include_beta_telemetry=false&include_logs=false';
  const preview = await session.fetch(previewURL, { ...fetchOptions, headers: { Accept: 'application/json' },
    signal: AbortSignal.timeout(30000) });
  if (preview.status !== 200 || preview.url !== previewURL || !/^application\/json\b/i.test(preview.headers.get('content-type') ?? '')) {
    void discardResponse(preview);
    throw new Error('Diagnostics export requires a local administrator.');
  }
  const gate = (await preview.json())?.redaction_gate;
  if (gate?.passed !== true || gate.zero_leak_verified !== true || gate.pass2_findings !== 0) throw new Error('Diagnostics privacy checks failed.');
  assertTrusted();
  const includeLogs = options.include_logs ?? true;
  const body = { include_beta_telemetry: options.include_beta_telemetry ?? true, include_logs: includeLogs };
  if (includeLogs && logPath) {
    const tail = await memoryTail?.();
    body.desktop_log_tail = tail ? redactText(tail) : await desktopLogTail(logPath);
  }
  const url = api + 'export';
  const response = await session.fetch(url, { ...fetchOptions, method: 'POST', headers: { 'Content-Type': 'application/json', Accept: 'application/zip' },
    body: JSON.stringify(body), signal: AbortSignal.timeout(60000) });
  if (response.status !== 200 || response.url !== url || !/^application\/zip(?:;|$)/i.test(response.headers.get('content-type') ?? '')) {
    void discardResponse(response);
    throw new Error('Diagnostics privacy checks failed.');
  }
  const disposition = response.headers.get('content-disposition') ?? '';
  const name = /\bfilename="?((?:lucern-diagnostics-)\d{8}\.zip)"?(?:;|$)/i.exec(disposition)?.[1];
  if (!name) {
    void discardResponse(response);
    throw new Error('Invalid diagnostics filename.');
  }
  const archive = Buffer.from(await response.arrayBuffer());
  try {
    if (archive.length < 22 || archive.readUInt32LE(0) !== 0x04034b50) throw new Error('Invalid diagnostics archive.');
    assertTrusted();
    const chosen = await chooseFile(name);
    if (chosen.canceled || !chosen.filePath) return { canceled: true };
    assertTrusted();
    const tmp = path.join(path.dirname(chosen.filePath), '.lucern-diagnostics-' + randomUUID() + '.tmp');
    const handle = await open(tmp, 'wx', 0o600);
    try {
      try {
        await privateFile(tmp);
        await handle.writeFile(archive);
        await handle.sync();
      } finally { await handle.close(); }
      await rename(tmp, chosen.filePath);
    } finally {
      await unlink(tmp).catch(error => { if (error.code !== 'ENOENT') throw error; });
    }
    return { canceled: false };
  } finally { archive.fill(0); }
}
