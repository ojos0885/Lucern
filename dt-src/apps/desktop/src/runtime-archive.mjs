import { createHash } from 'node:crypto';
import { mkdir, open, link, symlink } from 'node:fs/promises';
import { createGunzip } from 'node:zlib';
import { pipeline } from 'node:stream/promises';
import path from 'node:path';

const utf8 = new TextDecoder('utf-8', { fatal: true });
const invalid = () => { throw new Error('Unsafe or malformed runtime archive'); };
function field(bytes) {
  const end = bytes.indexOf(0);
  return utf8.decode(end < 0 ? bytes : bytes.subarray(0, end));
}
function octal(bytes) {
  const value = field(bytes).trim();
  if (!/^[0-7]+$/.test(value)) invalid();
  return parseInt(value, 8);
}

// One path interpreter for validation and extraction, including GNU and PAX overrides.
export function memberPath(name, base = '') {
  if (!name || /^[/\\]/.test(name) || /[\\:\x00-\x1f]/.test(name)) invalid();
  const parts = base ? base.split('/') : [];
  for (const part of name.split('/')) {
    if (!part || part === '.') continue;
    if (part === '..') {
      if (!base || !parts.pop()) invalid();
    } else {
      if (/[. ]$/.test(part) || /^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\.|$)/i.test(part)) invalid();
      parts.push(part);
    }
  }
  return parts.join('/');
}

function pax(bytes, overrides) {
  let offset = 0;
  while (offset < bytes.length) {
    const space = bytes.indexOf(32, offset);
    if (space <= offset) invalid();
    const end = offset + Number(field(bytes.subarray(offset, space)));
    if (!Number.isSafeInteger(end) || end <= space || end > bytes.length || bytes[end - 1] !== 10) invalid();
    const record = utf8.decode(bytes.subarray(space + 1, end - 1));
    const key = record.slice(0, record.indexOf('='));
    if (key === 'path' || key === 'linkpath') overrides[key] = record.slice(key.length + 1);
    if (key === 'size' || key.includes('sparse')) invalid();
    offset = end;
  }
}

async function unpack(chunks, root, critical, state) {
  const source = chunks[Symbol.asyncIterator]();
  let buffer = Buffer.alloc(0);
  async function take(size, consume) {
    const parts = [];
    while (size) {
      if (!buffer.length) {
        const next = await source.next();
        if (next.done) invalid();
        buffer = next.value;
      }
      const part = buffer.subarray(0, size);
      if (consume) await consume(part);
      else parts.push(part);
      size -= part.length;
      buffer = buffer.subarray(part.length);
    }
    if (!consume) return Buffer.concat(parts);
  }
  const { entries, links } = state;
  let extra = {};
  while (true) {
    const header = await take(512);
    if (header.every(b => b === 0)) break;
    const sum = octal(header.subarray(148, 156));
    header.fill(32, 148, 156);
    if (sum !== header.reduce((a, b) => a + b, 0)) invalid();
    const type = String.fromCharCode(header[156] || 48);
    const size = octal(header.subarray(124, 136));
    state.total += size;
    if (state.total > 32 * 1024 ** 3 || entries.size > 500000) invalid();
    if (['x', 'L', 'K'].includes(type)) {
      if (size > 65536) invalid();
      const payload = await take(size);
      if (type === 'x') pax(payload, extra);
      else extra[type === 'L' ? 'path' : 'linkpath'] = field(payload);
    } else {
      if (!['0', '1', '2', '5'].includes(type) || (type !== '0' && size)) invalid();
      const prefix = header[262] === 0 ? field(header.subarray(345, 500)) : '';
      const name = memberPath(extra.path ?? ((prefix ? prefix + '/' : '') + field(header.subarray(0, 100))));
      const target = extra.linkpath ?? field(header.subarray(157, 257));
      extra = {};
      if (!name && type === '5') continue;
      if (!name || entries.has(name) || /^(installed\.json|\.verified\.tar\.gz)$/i.test(name)) invalid();
      const file = root && path.join(root, name);
      if (file) await mkdir(type === '5' ? file : path.dirname(file), { recursive: true, mode: 0o700 });
      if (type === '0') {
        const digest = critical.has(name) ? createHash('sha256') : null;
        const mode = octal(header.subarray(100, 108)) & 0o111 ? 0o700 : 0o600;
        const out = file && await open(file, 'wx', mode);
        try {
          await take(size, async part => {
            digest?.update(part);
            if (out) await out.writeFile(part);
          });
        } finally { await out?.close(); }
        entries.set(name, digest?.digest('hex') ?? 'file');
      } else if (type === '5') entries.set(name, 'dir');
      else {
        const base = type === '2' ? name.split('/').slice(0, -1).join('/') : '';
        const resolved = memberPath(target, base);
        if (!resolved || critical.has(name)) invalid();
        entries.set(name, 'link');
        links.push({ type, name, resolved });
      }
    }
    await take((512 - size % 512) % 512);
  }
  if (buffer.some(Boolean)) invalid();
  for await (const chunk of source) if (chunk.some(Boolean)) invalid();
}

async function finalizeLinks(links, entries, root) {
  // Create links last across all layers, so writes can never follow a link from any layer.
  for (const { type, name, resolved } of links) {
    const kind = entries.get(resolved);
    if (!kind || kind === 'link' || (type === '1' && kind === 'dir')) invalid();
    if (!root) continue;
    const file = path.join(root, name);
    const target = path.join(root, resolved);
    if (type === '1') await link(target, file);
    else await symlink(path.relative(path.dirname(file), target), file, kind === 'dir' ? 'dir' : 'file');
  }
}

// Read the same private descriptor(s) for both passes. Rehash the exact archive
// stream consumed during extraction before allowing any staged tree to become active.
export async function inspectLayeredArchives(layers, root, critical, progress) {
  if (!Array.isArray(layers) || layers.length === 0) invalid();
  const makeStream = handle => handle.createReadStream({ start: 0, autoClose: false, highWaterMark: 256 * 1024 });
  for (const layer of layers) {
    const hash = createHash('sha256');
    for await (const chunk of makeStream(layer.handle)) hash.update(chunk);
    if (hash.digest('hex') !== layer.expected) throw new Error('The core bundle checksum does not match');
  }
  progress?.('firstLaunch');
  const criticalSet = new Set(critical);
  const state = { entries: new Map(), links: [], total: 0 };
  for (const layer of layers) {
    const used = createHash('sha256');
    const hashed = async function* (chunks) {
      for await (const chunk of chunks) { used.update(chunk); yield chunk; }
    };
    if (layer.compressed === false) {
      await pipeline(makeStream(layer.handle), hashed, chunks => unpack(chunks, root, criticalSet, state));
    } else {
      await pipeline(
        makeStream(layer.handle),
        hashed,
        createGunzip({ chunkSize: 256 * 1024 }),
        chunks => unpack(chunks, root, criticalSet, state),
      );
    }
    if (used.digest('hex') !== layer.expected) invalid();
  }
  await finalizeLinks(state.links, state.entries, root);
  return Object.fromEntries([...criticalSet].map(name => [name, state.entries.get(name)]));
}

export async function inspectArchive(handle, expected, root, critical, progress, { compressed = true } = {}) {
  return inspectLayeredArchives([{ handle, expected, compressed }], root, critical, progress);
}
