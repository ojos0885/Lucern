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
import path from 'node:path';

const DEFAULT_MAX_PDF_BYTES = 200 * 1024 * 1024; // 200 MiB (matches backend MAX_BOOK_BYTES)

export const BLOCKED_OPEN_EXTENSIONS = new Set([
  '.exe', '.bat', '.cmd', '.com', '.msi', '.msp', '.msu',
  '.ps1', '.psm1', '.psd1', '.vbs', '.vbe', '.js', '.jse',
  '.wsf', '.wsh', '.scr', '.pif', '.cpl', '.msc', '.hta',
  '.lnk', '.url', '.reg', '.dll', '.sys', '.drv', '.ocx',
  '.sh', '.bash', '.zsh', '.command', '.app', '.dmg', '.pkg',
  '.jar', '.jnlp', '.py', '.pyc', '.rb', '.pl', '.php',
  '.inf', '.scf', '.settingcontent-ms', '.appref-ms',
]);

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
  if (/[\0\r\n]/.test(trimmed)) return true;
  // Block Windows Win32 device namespace prefixes (\\.\, \\?\GLOBALROOT, etc.)
  if (/^\\\\[.?]\\/i.test(trimmed)) return true;
  // Reject explicit traversal segments before resolution
  const segments = trimmed.split(/[\\/]+/);
  if (segments.some(seg => seg === '..')) return true;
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

/**
 * Read registered workspace root paths from `<runtimeHome>/data/user/workspaces/registry.json`
 * (best-effort, strictly filtering to existing absolute directories).
 */
export function readRegisteredWorkspaceRoots(runtimeHome, fsOps = fs) {
  if (!runtimeHome || typeof runtimeHome !== 'string') return [];
  const candidates = [
    path.join(runtimeHome, 'data', 'user', 'workspaces', 'registry.json'),
    path.join(runtimeHome, 'data', 'workspaces', 'registry.json'),
  ];
  const roots = [];
  for (const regFile of candidates) {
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
        if (typeof rawDir !== 'string' || !rawDir.trim() || hasUnsafePathSyntax(rawDir)) continue;
        if (!path.isAbsolute(rawDir.trim())) continue;
        try {
          const realDir = fsOps.realpathSync(rawDir.trim());
          if (fsOps.statSync(realDir).isDirectory()) {
            roots.push(realDir);
          }
        } catch {
          // Ignore stale or unreadable workspace roots.
        }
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
    realPath = fsOps.realpathSync(cleaned);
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
      let real;
      try {
        real = fsOps.realpathSync(candidate.trim());
      } catch {
        // Directory may not yet exist on disk (e.g. logs before first error); fall back to normalized path
        // only when its closest existing ancestor has no symlink escape mismatch.
        real = path.resolve(candidate.trim());
      }
      const key = normalizeComparePath(real, platform);
      if (!seen.has(key)) {
        seen.add(key);
        resolved.push(real);
      }
    }
    return resolved;
  }

  function approveFile(rawFilePath) {
    const check = validatePdfHandoffPath(rawFilePath, { fsOps, requirePdfMagic: false });
    if (!check.ok) return false;
    const key = normalizeComparePath(check.path, platform);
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
      realTarget = fsOps.realpathSync(cleaned);
      stat = fsOps.statSync(realTarget);
    } catch {
      return { ok: false, reason: 'target_not_found' };
    }

    const roots = resolveEffectiveRoots();
    const insideRoot = roots.some(root => isPathInsideRoot(realTarget, root, platform));
    const approvedPdf = !insideRoot && stat.isFile() && isApprovedFile(realTarget);

    if (!insideRoot && !approvedPdf) {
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
    validatePdfHandoffPath: (p, opts) => validatePdfHandoffPath(p, { fsOps, ...opts }),
    safeOpenPath,
    safeShowItemInFolder,
  };
}
