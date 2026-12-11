import { createHash } from 'node:crypto';
import { createReadStream } from 'node:fs';
import { access, mkdir, readdir, writeFile } from 'node:fs/promises';
import { execFileSync } from 'node:child_process';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const DEFAULT_TIMESTAMP_URL = 'http://timestamp.digicert.com';

async function fileExists(target) {
  try {
    await access(target);
    return true;
  } catch {
    return false;
  }
}

export function resolveSigningConfig(env = process.env) {
  const pfx = (env.WINDOWS_SIGN_PFX ?? '').trim();
  const password = (env.WINDOWS_SIGN_PASSWORD ?? '').trim();
  const thumbprint = (env.WINDOWS_SIGN_THUMBPRINT ?? '').trim();
  const azureEndpoint = (env.AZURE_SIGNING_ENDPOINT ?? '').trim();
  const azureAccount = (env.AZURE_SIGNING_ACCOUNT ?? '').trim();
  const azureProfile = (env.AZURE_SIGNING_PROFILE ?? '').trim();
  const timestampUrl = (env.WINDOWS_TIMESTAMP_URL ?? '').trim() || DEFAULT_TIMESTAMP_URL;

  if (azureEndpoint && azureAccount && azureProfile) {
    return {
      mode: 'azure-trusted-signing',
      azureEndpoint,
      azureAccount,
      azureProfile,
      timestampUrl,
    };
  }
  if (pfx && password) {
    return { mode: 'pfx', pfx, password, timestampUrl };
  }
  if (thumbprint) {
    return { mode: 'thumbprint', thumbprint, timestampUrl };
  }
  return null;
}

export function hasSigningCredentials(env = process.env) {
  return resolveSigningConfig(env) !== null;
}

async function findSignTool() {
  const sdkRoots = [
    path.join(process.env['ProgramFiles(x86)'] ?? 'C:\\Program Files (x86)', 'Windows Kits', '10', 'bin'),
    path.join(process.env.ProgramFiles ?? 'C:\\Program Files', 'Windows Kits', '10', 'bin'),
  ];
  for (const root of sdkRoots) {
    if (!(await fileExists(root))) continue;
    const versions = (await readdir(root, { withFileTypes: true }))
      .filter(entry => entry.isDirectory() && /^\d+\./.test(entry.name))
      .map(entry => entry.name)
      .sort()
      .reverse();
    for (const ver of versions) {
      const candidate = path.join(root, ver, 'x64', 'signtool.exe');
      if (await fileExists(candidate)) return candidate;
    }
    const direct = path.join(root, 'x64', 'signtool.exe');
    if (await fileExists(direct)) return direct;
  }
  return 'signtool.exe';
}

export async function signWindowsArtifact(filePath, env = process.env) {
  const resolved = path.resolve(filePath);
  const config = resolveSigningConfig(env);
  if (!config) {
    console.log(`[sign-windows] No signing credentials configured; skipping Authenticode (unsigned release mode): ${path.basename(resolved)}`);
    return { file: resolved, signed: false, skipped: true };
  }

  if (config.mode === 'azure-trusted-signing') {
    const args = [
      'sign',
      '-du', config.azureEndpoint,
      '-bs',
      '-tr', config.timestampUrl,
      '-td', 'sha256',
      '-fd', 'sha256',
      '-v',
      resolved,
    ];
    execFileSync(env.AZURE_SIGN_TOOL || 'AzureSignTool.exe', args, { stdio: 'inherit' });
    return { file: resolved, signed: true, skipped: false, mode: config.mode };
  }

  const signTool = (env.WINDOWS_SIGNTOOL ?? '').trim() || (await findSignTool());
  const args = ['sign', '/fd', 'sha256', '/tr', config.timestampUrl, '/td', 'sha256'];
  if (config.mode === 'pfx') {
    args.push('/f', config.pfx, '/p', config.password);
  } else {
    args.push('/sha1', config.thumbprint);
  }
  args.push(resolved);
  execFileSync(signTool, args, { stdio: 'inherit' });
  return { file: resolved, signed: true, skipped: false, mode: config.mode };
}

export async function computeSha256(filePath) {
  const hash = createHash('sha256');
  for await (const chunk of createReadStream(filePath)) {
    hash.update(chunk);
  }
  return hash.digest('hex');
}

export async function generateSha256Sums(files, outFile) {
  const resolvedOut = path.resolve(outFile);
  await mkdir(path.dirname(resolvedOut), { recursive: true });
  const lines = [];
  for (const file of files) {
    const resolved = path.resolve(file);
    if (!(await fileExists(resolved))) continue;
    const digest = await computeSha256(resolved);
    lines.push(`${digest}  ${path.basename(resolved)}`);
  }
  await writeFile(resolvedOut, lines.join('\n') + (lines.length ? '\n' : ''), 'utf8');
  return resolvedOut;
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const argv = process.argv.slice(2);
  let sha256SumsPath = '';
  const files = [];
  for (let i = 0; i < argv.length; i += 1) {
    if (argv[i] === '--sha256sums' && argv[i + 1]) {
      sha256SumsPath = argv[++i];
    } else if (!argv[i].startsWith('--')) {
      files.push(argv[i]);
    }
  }
  for (const file of files) {
    await signWindowsArtifact(file);
  }
  if (sha256SumsPath) {
    const written = await generateSha256Sums(files, sha256SumsPath);
    console.log(`[sign-windows] Wrote ${written}`);
  }
}
