import { execFile } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import { constants, realpathSync } from 'node:fs';
import { copyFile, cp, lstat, mkdir, open, readFile, readdir, realpath, rename, rm, unlink, chmod } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';

// Standard Microsoft SDDL two-letter trustee aliases -> numeric SIDs for `icacls /remove`.
const SDDL_WELL_KNOWN_SIDS = Object.freeze({
  WD: 'S-1-1-0', CO: 'S-1-3-0', CG: 'S-1-3-1', OW: 'S-1-3-4', NU: 'S-1-5-2', IU: 'S-1-5-4',
  SU: 'S-1-5-6', AN: 'S-1-5-7', ED: 'S-1-5-9', PS: 'S-1-5-10', AU: 'S-1-5-11', RC: 'S-1-5-12',
  SY: 'S-1-5-18', LS: 'S-1-5-19', NS: 'S-1-5-20', WR: 'S-1-5-33', AC: 'S-1-15-2-1',
  BA: 'S-1-5-32-544', BU: 'S-1-5-32-545', BG: 'S-1-5-32-546', PU: 'S-1-5-32-547',
  AO: 'S-1-5-32-548', SO: 'S-1-5-32-549', PO: 'S-1-5-32-550', BO: 'S-1-5-32-551',
  RU: 'S-1-5-32-554', RD: 'S-1-5-32-555', NO: 'S-1-5-32-556', MU: 'S-1-5-32-558',
  LU: 'S-1-5-32-559', ER: 'S-1-5-32-573', RM: 'S-1-5-32-580',
});

function execute(file, args, options) {
  return new Promise((resolve, reject) => {
    const child = execFile(file, args, options, (error, stdout, stderr) => {
      if (error) reject(error);
      else resolve({ stdout, stderr });
    });
    child.stdin?.end();
  });
}
let tools;

async function aclTools() {
  if (!tools) {
    const directory = path.join(process.env.SystemRoot, 'System32');
    const baseEnv = { SystemRoot: process.env.SystemRoot };
    if (process.env.WINDIR) baseEnv.WINDIR = process.env.WINDIR;
    const psEnv = { ...baseEnv };
    for (const key of ['SystemDrive', 'TEMP', 'TMP', 'LOCALAPPDATA', 'USERPROFILE', 'APPDATA', 'ProgramData']) {
      if (process.env[key]) psEnv[key] = process.env[key];
    }
    const options = { windowsHide: true, timeout: 15000, env: baseEnv };
    const psOptions = { windowsHide: true, timeout: 60000, env: psEnv };
    const { stdout } = await execute(path.join(directory, 'whoami.exe'), ['/user', '/fo', 'csv', '/nh'], options);
    const sid = stdout.match(/\bS-1-(?:\d+-)*\d+\b/)?.[0];
    if (!sid) throw new Error('Cannot resolve the Windows account.');
    tools = {
      icacls: path.join(directory, 'icacls.exe'),
      powershell: path.join(directory, 'WindowsPowerShell', 'v1.0', 'powershell.exe'),
      sid,
      options,
      psOptions,
    };
  }
  return tools;
}

async function hardenWithIcacls(icacls, file, directory, sid, options) {
  const saveFile = path.join(os.tmpdir(), `lucern-acl-${randomUUID()}.txt`);
  const machinePrefix = /^(S-1-5-21-\d+-\d+-\d+)-\d+$/i.exec(sid)?.[1] ?? null;
  try {
    await execute(icacls, [file, '/save', saveFile, '/q'], options);
    const raw = (await readFile(saveFile)).toString('utf16le');
    // Extract only the D: (DACL) section, stopping before any S: (SACL / mandatory label) section.
    const daclMatch = /D:.*?(?=(?:S:|\r|\n|$))/.exec(raw);
    if (!daclMatch) return false;
    const foreignSids = new Set();
    for (const match of daclMatch[0].matchAll(/\(([^()]+)\)/g)) {
      const parts = match[1].split(';');
      if (parts.length < 6) return false;
      const [aceType, aceFlags, , , , trustee] = parts;
      if (aceFlags.includes('ID')) continue; // Inherited ACE removed by /inheritance:r
      const upper = trustee.toUpperCase();
      let resolved = /^S-1-(?:\d+-)*\d+$/i.test(trustee) ? trustee : SDDL_WELL_KNOWN_SIDS[upper];
      if (!resolved && machinePrefix) {
        if (upper === 'LA') resolved = `${machinePrefix}-500`;
        else if (upper === 'LG') resolved = `${machinePrefix}-501`;
      }
      if (!resolved) return false;
      if (resolved.toUpperCase() === sid.toUpperCase()) {
        if (aceType !== 'A') return false; // Exotic DENY/audit ACE on current user -> PowerShell fallback
        continue;
      }
      foreignSids.add(resolved);
    }
    const args = [file, '/inheritance:r', '/grant:r', '*' + sid + (directory ? ':(OI)(CI)(F)' : ':(F)')];
    for (const other of foreignSids) args.push('/remove', '*' + other);
    await execute(icacls, args, options);
    return true;
  } finally {
    await unlink(saveFile).catch(error => { if (error.code !== 'ENOENT') throw error; });
  }
}

async function harden(file, directory) {
  if (process.platform !== 'win32') return chmod(file, directory ? 0o700 : 0o600);
  const { icacls, powershell, sid, options, psOptions } = await aclTools();
  // Fast native Win32 path: inspect explicit ACEs via `icacls /save` SDDL and strip
  // inheritance + all foreign explicit SIDs (including process default DACL ACEs)
  // in one `icacls` call without spawning CLR/PowerShell.
  try {
    if (await hardenWithIcacls(icacls, file, directory, sid, options)) return;
  } catch {
    // Fall through to PowerShell DACL replacement for any unusual ACE shape.
  }
  // Fallback: persist only the DACL on an existing object via .NET SetAccessControl.
  const script = [
    "$ErrorActionPreference='Stop'",
    "$folder=$env:LUCERN_ACL_KIND -eq 'directory'",
    "$acl=if($folder){New-Object System.Security.AccessControl.DirectorySecurity}else{New-Object System.Security.AccessControl.FileSecurity}",
    "$acl.SetAccessRuleProtection($true,$false)",
    "$identity=[System.Security.Principal.SecurityIdentifier]::new($env:LUCERN_ACL_SID)",
    "$flags=if($folder){[System.Security.AccessControl.InheritanceFlags]3}else{[System.Security.AccessControl.InheritanceFlags]0}",
    "$rule=[System.Security.AccessControl.FileSystemAccessRule]::new($identity,'FullControl',$flags,'None','Allow')",
    "$acl.SetAccessRule($rule)",
    "if($folder){[IO.Directory]::SetAccessControl($env:LUCERN_ACL_TARGET,$acl)}else{[IO.File]::SetAccessControl($env:LUCERN_ACL_TARGET,$acl)}",
  ].join(';');
  try {
    await execute(powershell, ['-NoProfile', '-NonInteractive', '-InputFormat', 'None', '-Command', script], {
      ...psOptions, env: { ...psOptions.env, LUCERN_ACL_KIND: directory ? 'directory' : 'file', LUCERN_ACL_SID: sid, LUCERN_ACL_TARGET: file },
    });
  } catch { throw new Error('Cannot restrict the private file or directory.'); }
}

async function pathInfo(file) {
  return lstat(file).catch(error => { if (error.code !== 'ENOENT') throw error; return null; });
}

export async function checkedDirectory(directory) {
  const absolute = path.resolve(directory);
  const items = [];
  for (let current = absolute; current !== path.dirname(current); current = path.dirname(current)) items.unshift(current);
  for (const item of items) {
    const info = await pathInfo(item);
    if (process.platform === 'darwin' && ['/tmp', '/var'].includes(item) && info?.uid === 0 &&
        await realpath(item) === '/private' + item) continue;
    if (info && (!info.isDirectory() || info.isSymbolicLink())) throw new Error('Private directory contains a link.');
  }
  return absolute;
}

export async function privateDirectory(directory) {
  const absolute = await checkedDirectory(directory);
  if (absolute === path.parse(absolute).root || absolute === path.resolve(os.tmpdir())) throw new Error('Use a private directory.');
  await mkdir(absolute, { recursive: true, mode: 0o700 });
  await harden(absolute, true);
}

export async function privateFile(file, { create = false } = {}) {
  const info = await pathInfo(file);
  if (!info) {
    if (!create) return;
    const handle = await open(file, 'ax', 0o600).catch(error => { if (error.code !== 'EEXIST') throw error; });
    await handle?.close();
  }
  const actual = await lstat(file);
  if (!actual.isFile() || actual.isSymbolicLink() || actual.nlink !== 1) throw new Error('Invalid private file.');
  await harden(file, false);
}

const TRANSIENT_RENAME_CODES = new Set(['EBUSY', 'EPERM', 'EACCES']);

function waitMs(ms) {
  return new Promise(resolve => setTimeout(resolve, ms));
}

function stripWin32ExtendedPrefix(value) {
  return value.replace(/^\\\\\?\\(?=[A-Za-z]:\\)/, '');
}

async function resolveNativePath(target) {
  try {
    const resolved = typeof realpathSync.native === 'function'
      ? realpathSync.native(target)
      : await realpath(target);
    return process.platform === 'win32' ? stripWin32ExtendedPrefix(resolved) : resolved;
  } catch {
    return null;
  }
}

/**
 * Move a directory reliably across Windows MSIX AppContainer VFS boundaries and
 * transient antivirus/indexer locks without weakening symlink/junction checks.
 *
 * 1. Fast path: atomic `rename(source, destination)` with brief Windows retries
 *    for transient `EBUSY`/`EPERM`/`EACCES`.
 * 2. MSIX VFS fast path: on `EXDEV`, resolve `source` and `dirname(destination)`
 *    to their native physical NTFS paths (e.g. `Packages\...\LocalCache\Local`),
 *    re-verify `checkedDirectory`, and retry atomic `rename()` on the physical volume.
 * 3. Guaranteed fallback: recursively copy into `destination`, writing any
 *    `commitFile` (e.g. `installed.json` or `backup-manifest.json`) strictly last
 *    so an interrupted copy never leaves a sealed-looking partial tree.
 */
export async function moveDirectory(
  source,
  destination,
  {
    commitFile = '',
    renameFn = rename,
    cpFn = cp,
    copyFileFn = copyFile,
    rmFn = rm,
    resolveNativeFn = resolveNativePath,
    retryDelaysMs = process.platform === 'win32' ? [100, 200, 400, 800] : [],
  } = {},
) {
  const srcAbs = await checkedDirectory(source);
  const dstAbs = await checkedDirectory(destination);

  async function tryRenameWithRetry(from, to) {
    let lastError;
    for (let attempt = 0; attempt <= retryDelaysMs.length; attempt += 1) {
      try {
        await renameFn(from, to);
        return;
      } catch (error) {
        lastError = error;
        if (!TRANSIENT_RENAME_CODES.has(error?.code) || attempt === retryDelaysMs.length) {
          throw error;
        }
        await waitMs(retryDelaysMs[attempt]);
      }
    }
    throw lastError;
  }

  try {
    await tryRenameWithRetry(srcAbs, dstAbs);
    return { method: 'rename' };
  } catch (error) {
    if (error?.code !== 'EXDEV') throw error;
  }

  const nativeSrc = await resolveNativeFn(srcAbs);
  const nativeDstParent = await resolveNativeFn(path.dirname(dstAbs));
  if (nativeSrc && nativeDstParent) {
    const nativeDst = path.join(nativeDstParent, path.basename(dstAbs));
    if (nativeSrc !== srcAbs || nativeDst !== dstAbs) {
      try {
        await checkedDirectory(nativeSrc);
        await checkedDirectory(nativeDst);
        await tryRenameWithRetry(nativeSrc, nativeDst);
        return { method: 'native-rename' };
      } catch (nativeError) {
        if (nativeError?.code !== 'EXDEV') throw nativeError;
      }
    }
  }

  const commitSrc = commitFile ? path.join(srcAbs, commitFile) : '';
  const commitDst = commitFile ? path.join(dstAbs, commitFile) : '';
  const commitKey = commitSrc
    ? (process.platform === 'win32' ? path.resolve(commitSrc).toLowerCase() : path.resolve(commitSrc))
    : '';
  // Claim the destination before cleanup is allowed. A different installer
  // can take over either name during a long copy.
  const srcInfo = await lstat(await checkedDirectory(srcAbs), { bigint: true });
  await checkedDirectory(path.dirname(dstAbs));
  await mkdir(path.dirname(dstAbs), { recursive: true, mode: 0o700 });
  await mkdir(dstAbs, { mode: 0o700 });
  const dstInfo = await lstat(await checkedDirectory(dstAbs), { bigint: true });
  async function unchanged(directory, expected) {
    await checkedDirectory(directory);
    const current = await lstat(directory, { bigint: true });
    if (!current.isDirectory() || current.dev !== expected.dev || current.ino !== expected.ino) {
      throw new Error('Directory changed during cross-device copy.');
    }
  }
  try {
    const include = item => !commitKey || (process.platform === 'win32'
      ? path.resolve(item).toLowerCase()
      : path.resolve(item)) !== commitKey;
    // With errorOnExist the claimed root is itself a conflict on some Node versions.
    for (const name of await readdir(srcAbs)) {
      const item = path.join(srcAbs, name);
      if (!include(item)) continue;
      await cpFn(item, path.join(dstAbs, name), {
        recursive: true,
        force: false,
        errorOnExist: true,
        verbatimSymlinks: true,
        ...(commitKey ? { filter: include } : {}),
      });
    }
    await unchanged(srcAbs, srcInfo);
    await unchanged(dstAbs, dstInfo);
    if (commitSrc && await pathInfo(commitSrc)) {
      await copyFileFn(commitSrc, commitDst, constants.COPYFILE_EXCL);
      await unchanged(srcAbs, srcInfo);
      await unchanged(dstAbs, dstInfo);
    }
  } catch (copyError) {
    await unchanged(dstAbs, dstInfo)
      .then(() => rmFn(dstAbs, { recursive: true, force: true, maxRetries: 3 }))
      .catch(() => {});
    throw copyError;
  }
  await rmFn(srcAbs, { recursive: true, force: true, maxRetries: 3 });
  return { method: 'copy-fallback' };
}
