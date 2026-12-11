import { execFile } from 'node:child_process';
import { lstat, mkdir, open, realpath, chmod } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';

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
    const options = { windowsHide: true, timeout: 15000, env: baseEnv };
    const psOptions = { windowsHide: true, timeout: 30000, env: baseEnv };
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

async function harden(file, directory, fresh = false) {
  if (process.platform !== 'win32') return chmod(file, directory ? 0o700 : 0o600);
  const { icacls, powershell, sid, options, psOptions } = await aclTools();
  if (fresh) {
    // A new object has only the parent's inherited grants. Remove inheritance
    // before writing bytes, then grant the current SID full access.
    await execute(icacls, [file, '/inheritance:r', '/grant:r', '*' + sid + (directory ? ':(OI)(CI)(F)' : ':(F)')], options);
    return;
  }
  // /grant:r retains existing explicit grants to other SIDs. Persist only the
  // DACL on an existing object: replacing an owner or SACL would need privileges
  // that an ordinary desktop account does not hold.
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
  const created = await mkdir(absolute, { recursive: true, mode: 0o700 });
  await harden(absolute, true, created !== undefined);
}

export async function privateFile(file, { create = false } = {}) {
  const info = await pathInfo(file);
  let created = false;
  if (!info) {
    if (!create) return;
    const handle = await open(file, 'ax', 0o600).catch(error => { if (error.code !== 'EEXIST') throw error; });
    created = Boolean(handle);
    await handle?.close();
  }
  const actual = await lstat(file);
  if (!actual.isFile() || actual.isSymbolicLink() || actual.nlink !== 1) throw new Error('Invalid private file.');
  await harden(file, false, created);
}
