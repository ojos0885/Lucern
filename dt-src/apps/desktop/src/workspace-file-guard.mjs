/**
 * Upstream #3652: Strict workspace filesystem boundary guard for Electron shell
 * file operations (`shell.openPath`, `shell.showItemInFolder`, PDF handoff, etc.).
 *
 * Security invariants:
 * - Rejects null bytes, control characters, device/UNC escape paths, and `..` traversal.
 * - Resolves symlinks / directory junctions via `realpathSync` on both target and roots
 *   so symlink escapes cannot reach outside allowed roots.
 * - Blocks opening executable / script extensions via `shell.openPath`.
 * - Dynamically includes registered Lucern workspace roots while staying fail-closed.
 */

import fs from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';

const require = createRequire(import.meta.url);
let cachedSqliteModule;
function getNodeSqlite() {
  if (cachedSqliteModule !== undefined) return cachedSqliteModule;
  try {
    cachedSqliteModule = require('node:sqlite');
  } catch {
    cachedSqliteModule = null;
  }
  return cachedSqliteModule;
}

const DEFAULT_MAX_PDF_BYTES = 200 * 1024 * 1024; // 200 MiB (matches backend MAX_BOOK_BYTES)
const DEFAULT_MAX_PNG_BYTES = 50 * 1024 * 1024; // 50 MiB max approved capture screenshot
const PNG_MAGIC = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);
const WIN32_RESERVED_DEVICE_RE = /^(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)/i;

export const BLOCKED_OPEN_EXTENSIONS = new Set([
  '.exe', '.bat', '.cmd', '.com', '.msi', '.msp', '.msu', '.msix', '.appx',
  '.ps1', '.psm1', '.psd1', '.vbs', '.vbe', '.js', '.jse',
  '.wsf', '.wsh', '.scr', '.pif', '.cpl', '.msc', '.hta', '.chm', '.diagcab',
  '.lnk', '.url', '.reg', '.dll', '.sys', '.drv', '.ocx',
  '.sh', '.bash', '.zsh', '.command', '.app', '.dmg', '.pkg',
  '.jar', '.jnlp', '.py', '.pyw', '.pyc', '.rb', '.pl', '.php',
  '.inf', '.scf', '.settingcontent-ms', '.appref-ms', '.library-ms', '.searchconnector-ms',
]);

function realpathCanonical(targetPath, fsOps, platform = process.platform) {
  const fn = platform === 'win32' && typeof fsOps?.realpathSync?.native === 'function'
    ? fsOps.realpathSync.native
    : fsOps.realpathSync;
  return fn(targetPath).replace(/^\\\\\?\\(?=[A-Za-z]:\\)/, '');
}

function normalizeComparePath(rawPath, platform = process.platform) {
  const resolved = path.resolve(rawPath);
  const trimmed = resolved.replace(/[\\/]+$/, '');
  const rootMatch = platform === 'win32' && /^[A-Za-z]:$/.test(trimmed);
  const normalized = rootMatch ? `${trimmed}\\` : (trimmed || resolved);
  return platform === 'win32' ? normalized.toLowerCase() : normalized;
}

export function hasUnsafePathSyntax(rawPath) {
  if (typeof rawPath !== 'string') return true;
  const trimmed = rawPath.trim();
  if (!trimmed || trimmed.length > 4096) return true;
  // Block ASCII control characters (null bytes, CR, LF, tabs, escape sequences)
  if (/[\x00-\x1f\x7f]/.test(trimmed)) return true;
  // Block Windows Win32 device namespace prefixes (\\.\, \\?\) AND UNC/SMB shares (\\, //, \/, /\)
  if (/^[\\/]{2}/.test(trimmed)) return true;
  // Block Windows NTFS Alternate Data Streams (any ':' after an optional drive-letter prefix like C:)
  const afterDrive = /^[A-Za-z]:/.test(trimmed) ? trimmed.slice(2) : trimmed;
  if (afterDrive.includes(':')) return true;
  // Reject explicit traversal segments, trailing-dot/space Win32 spoofing, and Win32 reserved device names
  const segments = trimmed.split(/[\\/]+/);
  for (let i = 0; i < segments.length; i += 1) {
    const seg = segments[i];
    if (seg === '..') return true;
    if (i > 0 && seg && seg !== '.' && (/[.\s]$/.test(seg) || WIN32_RESERVED_DEVICE_RE.test(seg))) {
      return true;
    }
  }
  return false;
}

export function isPathInsideRoot(candidatePath, rootPath, platform = process.platform) {
  if (!candidatePath || !rootPath) return false;
  const target = normalizeComparePath(candidatePath, platform);
  const root = normalizeComparePath(rootPath, platform);
  if (target === root) return true;
  const rel = path.relative(root, target);
  if (!rel) return true;
  if (rel === '..' || rel.startsWith(`..${path.sep}`) || rel.startsWith('../') || path.isAbsolute(rel)) {
    return false;
  }
  return true;
}

function collectExistingUserDataBases(runtimeHome, fsOps) {
  const bases = [path.join(runtimeHome, 'data', 'user')];
  const usersDir = path.join(runtimeHome, 'data', 'users');
  try {
    if (fsOps.existsSync(usersDir) && typeof fsOps.readdirSync === 'function') {
      for (const entry of fsOps.readdirSync(usersDir, { withFileTypes: true })) {
        if (entry?.isDirectory?.() && entry.name && !entry.name.startsWith('.')) {
          bases.push(path.join(usersDir, entry.name, 'user'));
        }
      }
    }
  } catch {
    // Best-effort multi-user discovery; fail closed on permission/IO errors.
  }
  return bases;
}

function addValidatedWorkspaceRoot(rawDir, fsOps, seen, roots, platform = process.platform) {
  if (typeof rawDir !== 'string' || !rawDir.trim() || hasUnsafePathSyntax(rawDir)) return;
  const cleaned = rawDir.trim();
  if (!path.isAbsolute(cleaned)) return;
  try {
    const realDir = realpathCanonical(cleaned, fsOps, platform);
    if (!fsOps.statSync(realDir).isDirectory()) return;
    const key = normalizeComparePath(realDir, platform);
    if (!seen.has(key)) {
      seen.add(key);
      roots.push(realDir);
    }
  } catch {
    // Ignore stale or unreadable workspace roots.
  }
}

/**
 * Read registered workspace root paths from Lucern's persistent workspace catalog:
 * 1. `<runtimeHome>/data/user/.runtime/workspaces.sqlite3` (and multi-user `data/users/<id>/user/.runtime/workspaces.sqlite3`)
 * 2. `<runtimeHome>/data/user/settings/content_workspace.json` (and multi-user equivalents)
 * 3. Legacy/override `registry.json` manifests
 *
 * Strictly read-only and fail-closed on malformed/unreadable stores.
 */
export function readRegisteredWorkspaceRoots(runtimeHome, fsOps = fs) {
  if (!runtimeHome || typeof runtimeHome !== 'string') return [];
  const roots = [];
  const seen = new Set();
  const userBases = collectExistingUserDataBases(runtimeHome, fsOps);

  // 1. Primary Lucern backend SQLite workspace catalog (`workspaces.sqlite3`)
  for (const userBase of userBases) {
    const dbPath = path.join(userBase, '.runtime', 'workspaces.sqlite3');
    try {
      if (!fsOps.existsSync(dbPath)) continue;
      const sqliteMod = getNodeSqlite();
      if (!sqliteMod?.DatabaseSync) break;
      const db = new sqliteMod.DatabaseSync(dbPath, { readOnly: true });
      try {
        const rows = db.prepare('SELECT payload FROM workspaces').all();
        for (const row of rows) {
          try {
            const payload = typeof row?.payload === 'string' ? JSON.parse(row.payload) : null;
            const rawDir = payload?.path ?? payload?.root_path ?? payload?.root ?? '';
            addValidatedWorkspaceRoot(rawDir, fsOps, seen, roots);
          } catch {
            // Skip malformed row.
          }
        }
      } finally {
        try { db.close(); } catch {}
      }
    } catch {
      // Unreadable or locked SQLite catalog fails closed for that file.
    }
  }

  // 2. ContentWorkspaceService settings (`content_workspace.json`)
  for (const userBase of userBases) {
    const settingsFile = path.join(userBase, 'settings', 'content_workspace.json');
    try {
      if (!fsOps.existsSync(settingsFile)) continue;
      const parsed = JSON.parse(fsOps.readFileSync(settingsFile, 'utf8'));
      const bindings = Array.isArray(parsed?.bindings) ? parsed.bindings : [];
      for (const binding of bindings) {
        const rawDir = binding?.path ?? binding?.root_path ?? binding?.root ?? '';
        addValidatedWorkspaceRoot(rawDir, fsOps, seen, roots);
      }
    } catch {
      // Malformed settings fails closed.
    }
  }

  // 3. Legacy/override JSON registry manifests
  const jsonCandidates = [
    path.join(runtimeHome, 'data', 'user', 'workspaces', 'registry.json'),
    path.join(runtimeHome, 'data', 'workspaces', 'registry.json'),
  ];
  for (const regFile of jsonCandidates) {
    try {
      if (!fsOps.existsSync(regFile)) continue;
      const parsed = JSON.parse(fsOps.readFileSync(regFile, 'utf8'));
      const list = Array.isArray(parsed)
        ? parsed
        : Array.isArray(parsed?.workspaces)
          ? parsed.workspaces
          : Object.values(parsed?.workspaces || {});
      for (const item of list) {
        const rawDir = item?.root_path ?? item?.path ?? item?.root ?? '';
        addValidatedWorkspaceRoot(rawDir, fsOps, seen, roots);
      }
    } catch {
      // Malformed registry fails closed (contributes no extra roots).
    }
  }
  return roots;
}

/**
 * Validate a local `.pdf` file path received from OS file association (`process.argv`,
 * `second-instance`, `open-file`) or user selection.
 */
export function validatePdfHandoffPath(rawPath, options = {}) {
  const fsOps = options.fsOps ?? fs;
  const maxBytes = Number.isFinite(options.maxBytes) ? options.maxBytes : DEFAULT_MAX_PDF_BYTES;
  const requirePdfMagic = options.requirePdfMagic !== false;

  if (typeof rawPath !== 'string') return { ok: false, reason: 'invalid_type' };
  const cleaned = rawPath.trim().replace(/^"(.*)"$/, '$1').trim();
  if (!cleaned || hasUnsafePathSyntax(cleaned)) {
    return { ok: false, reason: 'unsafe_path' };
  }
  if (!path.isAbsolute(cleaned)) {
    return { ok: false, reason: 'not_absolute' };
  }
  if (path.extname(cleaned).toLowerCase() !== '.pdf') {
    return { ok: false, reason: 'not_pdf_extension' };
  }

  let realPath;
  let stat;
  try {
    // Reject dangling symlinks and resolve real target path
    fsOps.lstatSync(cleaned);
    realPath = realpathCanonical(cleaned, fsOps, options.platform ?? process.platform);
    stat = fsOps.statSync(realPath);
  } catch {
    return { ok: false, reason: 'not_found' };
  }

  if (!stat.isFile()) {
    return { ok: false, reason: 'not_regular_file' };
  }
  if (path.extname(realPath).toLowerCase() !== '.pdf') {
    return { ok: false, reason: 'symlink_target_not_pdf' };
  }
  if (stat.size <= 0) {
    return { ok: false, reason: 'empty_file' };
  }
  if (stat.size > maxBytes) {
    return { ok: false, reason: 'file_too_large' };
  }

  if (requirePdfMagic) {
    let fd;
    try {
      fd = fsOps.openSync(realPath, 'r');
      const header = Buffer.alloc(Math.min(1024, stat.size));
      const bytesRead = fsOps.readSync(fd, header, 0, header.length, 0);
      const snippet = header.subarray(0, bytesRead).toString('latin1');
      if (!snippet.includes('%PDF-')) {
        return { ok: false, reason: 'invalid_pdf_header' };
      }
    } catch {
      return { ok: false, reason: 'unreadable' };
    } finally {
      if (fd !== undefined) {
        try { fsOps.closeSync(fd); } catch {}
      }
    }
  }

  return {
    ok: true,
    path: realPath,
    fileName: path.basename(realPath),
    sizeBytes: stat.size,
  };
}

function resolveRealOrAncestor(rawPath, fsOps, platform = process.platform) {
  const normalized = path.resolve(rawPath);
  try {
    return realpathCanonical(normalized, fsOps, platform);
  } catch {
    // Walk up to the closest existing ancestor and resolve symlinks there before re-attaching tail segments.
    let current = normalized;
    const tail = [];
    while (true) {
      const parent = path.dirname(current);
      if (!parent || parent === current) return normalized;
      tail.unshift(path.basename(current));
      current = parent;
      try {
        const realAncestor = realpathCanonical(current, fsOps, platform);
        return path.join(realAncestor, ...tail);
      } catch {
        // Keep walking up.
      }
    }
  }
}

function hasValidPngSignature(filePath, fsOps) {
  if (typeof fsOps.openSync !== 'function' || typeof fsOps.readSync !== 'function' || typeof fsOps.closeSync !== 'function') {
    return false;
  }
  let fd;
  try {
    fd = fsOps.openSync(filePath, 'r');
    const header = Buffer.alloc(PNG_MAGIC.length);
    const bytesRead = fsOps.readSync(fd, header, 0, PNG_MAGIC.length, 0);
    return bytesRead === PNG_MAGIC.length && header.equals(PNG_MAGIC);
  } catch {
    return false;
  } finally {
    if (fd !== undefined) {
      try { fsOps.closeSync(fd); } catch {}
    }
  }
}

/**
 * Create a scoped workspace filesystem guard for `shell.openPath` and `shell.showItemInFolder`.
 */
export function createWorkspaceFileGuard({
  allowedRoots = [],
  getDynamicRoots = () => [],
  fsOps = fs,
  platform = process.platform,
  maxApprovedFiles = 64,
} = {}) {
  const approvedFiles = new Set();

  function resolveEffectiveRoots() {
    const rawList = [
      ...(Array.isArray(allowedRoots) ? allowedRoots : []),
      ...(typeof getDynamicRoots === 'function' ? (getDynamicRoots() || []) : []),
    ];
    const resolved = [];
    const seen = new Set();
    for (const candidate of rawList) {
      if (typeof candidate !== 'string' || !candidate.trim() || hasUnsafePathSyntax(candidate)) continue;
      if (!path.isAbsolute(candidate.trim())) continue;
      const real = resolveRealOrAncestor(candidate.trim(), fsOps, platform);
      const key = normalizeComparePath(real, platform);
      if (!seen.has(key)) {
        seen.add(key);
        resolved.push(real);
      }
    }
    return resolved;
  }

  function approveFile(rawFilePath) {
    if (typeof rawFilePath !== 'string') return false;
    const cleaned = rawFilePath.trim().replace(/^"(.*)"$/, '$1').trim();
    if (!cleaned || hasUnsafePathSyntax(cleaned) || !path.isAbsolute(cleaned)) {
      return false;
    }
    const rawExt = path.extname(cleaned).toLowerCase();
    let realPath;

    if (rawExt === '.pdf') {
      const checked = validatePdfHandoffPath(cleaned, { fsOps, platform });
      if (!checked.ok) return false;
      realPath = checked.path;
    } else if (rawExt === '.png') {
      let stat;
      try {
        fsOps.lstatSync(cleaned);
        realPath = realpathCanonical(cleaned, fsOps, platform);
        stat = fsOps.statSync(realPath);
      } catch {
        return false;
      }
      if (!stat.isFile() || stat.size < PNG_MAGIC.length || stat.size > DEFAULT_MAX_PNG_BYTES) {
        return false;
      }
      const realExt = path.extname(realPath).toLowerCase();
      if (realExt !== '.png' || BLOCKED_OPEN_EXTENSIONS.has(realExt)) {
        return false;
      }
      if (!hasValidPngSignature(realPath, fsOps)) {
        return false;
      }
    } else {
      return false;
    }

    const key = normalizeComparePath(realPath, platform);
    if (approvedFiles.size >= maxApprovedFiles) {
      const oldest = approvedFiles.values().next().value;
      if (oldest) approvedFiles.delete(oldest);
    }
    approvedFiles.add(key);
    return true;
  }

  function isApprovedFile(realPath) {
    return approvedFiles.has(normalizeComparePath(realPath, platform));
  }

  function validateTarget(rawPath, { allowDirectories = true, allowFiles = true, mode = 'openPath' } = {}) {
    if (typeof rawPath !== 'string') return { ok: false, reason: 'invalid_path' };
    const cleaned = rawPath.trim();
    if (!cleaned || hasUnsafePathSyntax(cleaned)) {
      return { ok: false, reason: 'unsafe_path_syntax' };
    }
    if (!path.isAbsolute(cleaned)) {
      return { ok: false, reason: 'path_must_be_absolute' };
    }

    let realTarget;
    let stat;
    try {
      fsOps.lstatSync(cleaned);
      realTarget = realpathCanonical(cleaned, fsOps, platform);
      stat = fsOps.statSync(realTarget);
    } catch {
      return { ok: false, reason: 'target_not_found' };
    }

    const roots = resolveEffectiveRoots();
    const insideRoot = roots.some(root => isPathInsideRoot(realTarget, root, platform));
    const approvedFile = !insideRoot && stat.isFile() && isApprovedFile(realTarget);

    if (!insideRoot && !approvedFile) {
      return { ok: false, reason: 'outside_allowed_workspace' };
    }

    if (stat.isDirectory()) {
      if (!allowDirectories) return { ok: false, reason: 'directory_not_allowed' };
      return { ok: true, path: realTarget, kind: 'directory' };
    }

    if (!stat.isFile()) {
      return { ok: false, reason: 'unsupported_file_type' };
    }
    if (!allowFiles) {
      return { ok: false, reason: 'file_not_allowed' };
    }

    const ext = path.extname(realTarget).toLowerCase();
    if (mode === 'openPath' && BLOCKED_OPEN_EXTENSIONS.has(ext)) {
      return { ok: false, reason: 'blocked_executable_extension' };
    }

    return { ok: true, path: realTarget, kind: 'file' };
  }

  async function safeOpenPath(shellApi, rawPath, options = {}) {
    const check = validateTarget(rawPath, { ...options, mode: 'openPath' });
    if (!check.ok) {
      return { ok: false, reason: check.reason };
    }
    if (!shellApi || typeof shellApi.openPath !== 'function') {
      return { ok: false, reason: 'shell_unavailable' };
    }
    try {
      const errMsg = await shellApi.openPath(check.path);
      if (typeof errMsg === 'string' && errMsg.trim()) {
        return { ok: false, reason: 'shell_open_failed', detail: errMsg.trim() };
      }
      return { ok: true, path: check.path, kind: check.kind };
    } catch (error) {
      return { ok: false, reason: 'shell_open_threw', detail: error?.message || String(error) };
    }
  }

  function safeShowItemInFolder(shellApi, rawPath, options = {}) {
    const check = validateTarget(rawPath, { ...options, mode: 'showInFolder' });
    if (!check.ok) {
      return { ok: false, reason: check.reason };
    }
    if (!shellApi || typeof shellApi.showItemInFolder !== 'function') {
      return { ok: false, reason: 'shell_unavailable' };
    }
    try {
      shellApi.showItemInFolder(check.path);
      return { ok: true, path: check.path, kind: check.kind };
    } catch (error) {
      return { ok: false, reason: 'shell_show_threw', detail: error?.message || String(error) };
    }
  }

  return {
    approveFile,
    isApprovedFile,
    resolveEffectiveRoots,
    validateTarget,
    validatePdfHandoffPath: (p, opts) => validatePdfHandoffPath(p, { fsOps, platform, ...opts }),
    safeOpenPath,
    safeShowItemInFolder,
  };
}
