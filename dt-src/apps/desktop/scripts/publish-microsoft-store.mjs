import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { STORE_PACKAGE_IDENTITY } from '../src/store-channel.mjs';

const MAX_RELEASE_NOTES_CHARS = 1500;
const DEFAULT_UPLOAD_TIMEOUT_SEC = 900;
const DEFAULT_R2_BASE_URL = 'https://releases.lucern.cc';

const ANSI_ESCAPE_RE = /\u001b\[[0-9;?]*[ -/]*[@-~]/g;

/**
 * Extract the section for a specific release tag (e.g. "v1.4.0" or "1.4.0")
 * from CHANGELOG.md. Returns empty string if not found.
 */
export function extractChangelogSection(changelogText, tag) {
  const cleanTag = String(tag || '').trim().replace(/^v/i, '');
  if (!cleanTag || !changelogText) return '';
  const escaped = cleanTag.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const headingRe = new RegExp(`^##\\s+\\[?v?${escaped}\\]?\\b.*$`, 'im');
  const lines = String(changelogText).replace(/\r\n/g, '\n').split('\n');
  const startIdx = lines.findIndex(line => headingRe.test(line));
  if (startIdx < 0) return '';

  const collected = [];
  for (let i = startIdx + 1; i < lines.length; i += 1) {
    const line = lines[i];
    if (/^##\s+/.test(line) || /^---\s*$/.test(line)) break;
    collected.push(line);
  }
  return collected.join('\n').trim();
}

/**
 * Format a Markdown changelog section into plain, readable text suitable for
 * Microsoft Store's "What's new in this version" field (strictly <= 1500 chars).
 */
export function formatStoreReleaseNotes(sectionMarkdown, tag, maxChars = MAX_RELEASE_NOTES_CHARS) {
  const normalizedTag = String(tag || '').trim();
  const displayTag = normalizedTag.startsWith('v') ? normalizedTag : `v${normalizedTag}`;
  const raw = String(sectionMarkdown || '').trim();
  if (!raw) {
    return `Lucern ${displayTag} 稳定性与体验更新。`;
  }

  const cleanedLines = raw
    .replace(/\r\n/g, '\n')
    .split('\n')
    .map(line => {
      const trimmed = line.trim();
      if (!trimmed) return '';
      if (/^###\s+/.test(trimmed)) {
        return `\n【${trimmed.replace(/^###\s+/, '').trim()}】`;
      }
      let out = trimmed
        .replace(/^[-*]\s+/, '• ')
        .replace(/\[([^\]]+)\]\([^)]+\)/g, '$1')
        .replace(/\*\*([^*]+)\*\*/g, '$1')
        .replace(/`([^`]+)`/g, '$1')
        .replace(/\s+/g, ' ')
        .trim();
      return out;
    })
    .filter((line, idx, arr) => line !== '' || (idx > 0 && arr[idx - 1] !== ''));

  const header = `Lucern ${displayTag} 更新亮点：\n`;
  let body = cleanedLines.join('\n').replace(/^\n+/, '').replace(/\n{3,}/g, '\n\n').trim();
  let full = `${header}${body}`.trim();

  if (full.length <= maxChars) return full;

  const suffix = `\n…完整更新日志见 GitHub Release (${displayTag})`;
  const budget = Math.max(40, maxChars - suffix.length);
  const sliced = full.slice(0, budget);
  const lastBreak = Math.max(sliced.lastIndexOf('\n'), sliced.lastIndexOf('。'), sliced.lastIndexOf('. '));
  const safeCut = lastBreak > Math.floor(budget * 0.6) ? sliced.slice(0, lastBreak + 1).trimEnd() : sliced.trimEnd();
  return `${safeCut}${suffix}`.slice(0, maxChars);
}

/**
 * Extract the outermost JSON object from msstore CLI stdout, tolerating leading
 * or trailing Spectre.Console status lines and ANSI escape codes.
 */
export function extractJsonObject(stdout) {
  const clean = String(stdout || '').replace(ANSI_ESCAPE_RE, '').trim();
  const first = clean.indexOf('{');
  const last = clean.lastIndexOf('}');
  if (first < 0 || last <= first) {
    throw new Error('Could not locate JSON object in msstore submission output.');
  }
  return JSON.parse(clean.slice(first, last + 1));
}

function findCaseInsensitiveKey(obj, target) {
  if (!obj || typeof obj !== 'object') return null;
  const lower = target.toLowerCase();
  for (const key of Object.keys(obj)) {
    if (key.toLowerCase() === lower) return key;
  }
  return null;
}

/**
 * Patch release notes on an existing Partner Center submission JSON object in place,
 * preserving the original key casing (camelCase or PascalCase) and leaving pricing,
 * packages, and NotesForCertification untouched.
 */
export function patchSubmissionReleaseNotes(submission, { zhNotes, enNotes }) {
  if (!submission || typeof submission !== 'object') {
    return { updatedLocales: [] };
  }
  const listingsKey = findCaseInsensitiveKey(submission, 'listings');
  if (!listingsKey || !submission[listingsKey] || typeof submission[listingsKey] !== 'object') {
    return { updatedLocales: [] };
  }
  const listings = submission[listingsKey];
  const updatedLocales = [];

  for (const localeKey of Object.keys(listings)) {
    const entry = listings[localeKey];
    if (!entry || typeof entry !== 'object') continue;
    const baseKey = findCaseInsensitiveKey(entry, 'baseListing');
    if (!baseKey || !entry[baseKey] || typeof entry[baseKey] !== 'object') continue;
    const base = entry[baseKey];
    const notesKey = findCaseInsensitiveKey(base, 'releaseNotes') || (baseKey === 'BaseListing' ? 'ReleaseNotes' : 'releaseNotes');

    const lowerLocale = localeKey.toLowerCase();
    if (lowerLocale.startsWith('zh') && zhNotes) {
      base[notesKey] = zhNotes;
      updatedLocales.push(localeKey);
    } else if (lowerLocale.startsWith('en') && enNotes) {
      base[notesKey] = enNotes;
      updatedLocales.push(localeKey);
    }
  }
  return { updatedLocales };
}

function defaultExec(cmd, args, options = {}) {
  return execFileSync(cmd, args, {
    encoding: 'utf8',
    stdio: options.capture ? ['ignore', 'pipe', 'pipe'] : 'inherit',
    env: options.env ?? process.env,
  });
}

export async function publishToMicrosoftStore({
  msixPath,
  tag,
  changelogPath,
  appId = STORE_PACKAGE_IDENTITY.storeId,
  tenantId = process.env.MSSTORE_TENANT_ID,
  sellerId = process.env.MSSTORE_SELLER_ID,
  clientId = process.env.MSSTORE_CLIENT_ID,
  clientSecret = process.env.MSSTORE_CLIENT_SECRET,
  commit = true,
  uploadTimeout = DEFAULT_UPLOAD_TIMEOUT_SEC,
  execRunner = defaultExec,
  log = console.log,
} = {}) {
  if (!msixPath) throw new Error('msixPath is required.');
  if (!appId) throw new Error('appId (Microsoft Store ID) is required.');
  for (const [name, val] of [
    ['MSSTORE_TENANT_ID', tenantId],
    ['MSSTORE_SELLER_ID', sellerId],
    ['MSSTORE_CLIENT_ID', clientId],
    ['MSSTORE_CLIENT_SECRET', clientSecret],
  ]) {
    if (!String(val || '').trim()) {
      throw new Error(`Missing required credential: ${name}`);
    }
  }

  let zhNotes = '';
  if (changelogPath) {
    try {
      const md = await readFile(changelogPath, 'utf8');
      const section = extractChangelogSection(md, tag);
      zhNotes = formatStoreReleaseNotes(section, tag);
    } catch {
      zhNotes = formatStoreReleaseNotes('', tag);
    }
  } else {
    zhNotes = formatStoreReleaseNotes('', tag);
  }
  const normalizedTag = String(tag || '').trim().startsWith('v')
    ? String(tag).trim()
    : `v${String(tag || '').trim()}`;
  const enNotes = `Lucern ${normalizedTag} release with whiteboard, local SQLite Time Machine, and study flow improvements. Full release notes: https://github.com/ojos0885/Lucern/releases/tag/${normalizedTag}`;

  log(`[msstore] Configuring Partner Center credentials for Store ID ${appId}...`);
  execRunner('msstore', [
    'reconfigure',
    '--tenantId', String(tenantId).trim(),
    '--sellerId', String(sellerId).trim(),
    '--clientId', String(clientId).trim(),
    '--clientSecret', String(clientSecret).trim(),
  ]);

  log(`[msstore] Uploading ${path.basename(msixPath)} into fresh draft (--replacePackages --noCommit)...`);
  execRunner('msstore', [
    'publish',
    path.resolve(msixPath),
    '--appId', String(appId).trim(),
    '--replacePackages',
    '--uploadTimeout', String(uploadTimeout),
    '--noCommit',
  ]);

  let updatedLocales = [];
  const tmpDir = await mkdtemp(path.join(os.tmpdir(), 'lucern-msstore-'));
  try {
    log(`[msstore] Reading draft submission metadata to update release notes for ${normalizedTag}...`);
    const rawDraft = execRunner('msstore', ['submission', 'get', String(appId).trim()], { capture: true });
    const draft = extractJsonObject(rawDraft);
    const patched = patchSubmissionReleaseNotes(draft, { zhNotes, enNotes });
    updatedLocales = patched.updatedLocales;
    if (updatedLocales.length > 0) {
      const draftPath = path.join(tmpDir, 'submission-updated.json');
      await writeFile(draftPath, JSON.stringify(draft, null, 2), 'utf8');
      execRunner('msstore', ['submission', 'update', String(appId).trim(), draftPath]);
      log(`[msstore] Updated release notes for locales: ${updatedLocales.join(', ')}`);
    } else {
      log('[msstore] Warning: No zh/en listings found in draft JSON; keeping inherited release notes.');
    }
  } catch (err) {
    // Non-fatal: the MSIX upload already succeeded; keep inherited release notes rather than dropping the draft.
    log(`[msstore] Warning: Could not update release notes automatically (${err?.message || err}); continuing with uploaded MSIX draft.`);
  } finally {
    await rm(tmpDir, { recursive: true, force: true });
  }

  if (commit) {
    log(`[msstore] Submitting draft for Microsoft Store certification (${appId})...`);
    execRunner('msstore', ['submission', 'publish', String(appId).trim()]);
    log(`[msstore] Submitted Lucern ${normalizedTag} to Microsoft Store certification!`);
  } else {
    log(`[msstore] Draft created without committing (--commit=false). Review in Partner Center for ${appId}.`);
  }

  return { appId, tag: normalizedTag, committed: Boolean(commit), updatedLocales };
}

/**
 * Parse expected lowercase SHA-256 hex digest for *filename* from SHA256SUMS.txt.
 */
export function parseSha256Sums(sumsText, filename) {
  for (const line of String(sumsText || '').replace(/\r\n/g, '\n').split('\n')) {
    const match = line.trim().match(/^([0-9a-fA-F]{64})\s+\*?(.+)$/);
    if (match && match[2].trim() === filename) {
      return match[1].toLowerCase();
    }
  }
  return null;
}

/**
 * Fast manual fallback for Individual Partner Center accounts without Entra ID:
 * fetches the CI-built Store MSIX from Cloudflare R2 (~15s), verifies its SHA-256
 * against SHA256SUMS.txt, and writes ready-to-paste Chinese release notes.
 */
export async function prepareManualStoreSubmission({
  tag,
  outDir,
  changelogPath,
  r2BaseUrl = DEFAULT_R2_BASE_URL,
  proxyUrl = process.env.HTTPS_PROXY || process.env.HTTP_PROXY || '',
  execRunner = defaultExec,
  log = console.log,
} = {}) {
  const cleanTag = String(tag || '').trim();
  const normalizedTag = cleanTag.startsWith('v') ? cleanTag : `v${cleanTag}`;
  if (!/^v\d+\.\d+/.test(normalizedTag)) {
    throw new Error(`Invalid release tag for --prepare-manual: ${tag}`);
  }
  const targetDir = path.resolve(outDir || `D:\\Lucern-Store-Submission-${normalizedTag}`);
  await mkdir(targetDir, { recursive: true });

  const msixName = `Lucern-Windows-${normalizedTag}-Store.msix`;
  const base = String(r2BaseUrl || DEFAULT_R2_BASE_URL).replace(/\/+$/, '');
  const msixUrl = `${base}/store-submissions/${encodeURIComponent(normalizedTag)}/${msixName}`;
  const sumsUrl = `${base}/releases/${encodeURIComponent(normalizedTag)}/SHA256SUMS.txt`;
  const msixOut = path.join(targetDir, msixName);

  const curlBin = process.platform === 'win32' ? 'curl.exe' : 'curl';
  const proxyArgs = proxyUrl ? ['-x', proxyUrl] : [];

  log(`[msstore] Fetching SHA256SUMS.txt from ${sumsUrl}...`);
  const sumsText = execRunner(curlBin, ['--http1.1', ...proxyArgs, '-fSL', sumsUrl], { capture: true });
  const expectedSha = parseSha256Sums(sumsText, msixName);

  log(`[msstore] Downloading ${msixName} from Cloudflare R2 edge...`);
  execRunner(curlBin, ['--http1.1', ...proxyArgs, '-fSL', '--retry', '3', msixUrl, '-o', msixOut]);

  const actualSha = createHash('sha256').update(await readFile(msixOut)).digest('hex').toLowerCase();
  if (expectedSha && actualSha !== expectedSha) {
    await rm(msixOut, { force: true });
    throw new Error(`SHA-256 mismatch for ${msixName}: expected ${expectedSha}, got ${actualSha}`);
  }

  let zhNotes = formatStoreReleaseNotes('', normalizedTag);
  if (changelogPath) {
    try {
      const md = await readFile(changelogPath, 'utf8');
      zhNotes = formatStoreReleaseNotes(extractChangelogSection(md, normalizedTag), normalizedTag);
    } catch {
      /* keep default */
    }
  }
  const notesFile = path.join(targetDir, '此版本新增功能.txt');
  await writeFile(notesFile, `${zhNotes}\n`, 'utf8');

  log(`[msstore] Ready for Partner Center upload:\n  MSIX:  ${msixOut}\n  SHA256: ${actualSha}${expectedSha ? ' (MATCHED CI SHA256SUMS.txt)' : ''}\n  Notes: ${notesFile}`);
  return { msixPath: msixOut, sha256: actualSha, verified: Boolean(expectedSha), notesFile };
}

function parseCliArgs(argv) {
  const args = {};
  for (let i = 0; i < argv.length; i += 1) {
    const token = argv[i];
    if (!token.startsWith('--')) continue;
    const eqIdx = token.indexOf('=');
    if (eqIdx > 0) {
      args[token.slice(2, eqIdx)] = token.slice(eqIdx + 1);
    } else if (i + 1 < argv.length && !argv[i + 1].startsWith('--')) {
      args[token.slice(2)] = argv[i + 1];
      i += 1;
    } else {
      args[token.slice(2)] = 'true';
    }
  }
  return args;
}

const isMain = process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url);
if (isMain) {
  const cli = parseCliArgs(process.argv.slice(2));
  if (cli['prepare-manual']) {
    prepareManualStoreSubmission({
      tag: cli.tag || cli['prepare-manual'],
      outDir: cli.out,
      changelogPath: cli.changelog || 'CHANGELOG.md',
      proxyUrl: cli.proxy || process.env.HTTPS_PROXY || process.env.HTTP_PROXY || '',
    }).catch(err => {
      console.error(`[msstore] Manual prep failed: ${err?.message || err}`);
      process.exit(1);
    });
  } else {
    const commitFlag = cli.commit === undefined ? true : cli.commit !== 'false';
    publishToMicrosoftStore({
      msixPath: cli.msix,
      tag: cli.tag || process.env.RELEASE_TAG || '',
      changelogPath: cli.changelog,
      appId: cli['app-id'] || STORE_PACKAGE_IDENTITY.storeId,
      commit: commitFlag,
      uploadTimeout: cli['upload-timeout'] ? Number(cli['upload-timeout']) : DEFAULT_UPLOAD_TIMEOUT_SEC,
    }).catch(err => {
      console.error(`[msstore] Publish failed: ${err?.message || err}`);
      process.exit(1);
    });
  }
}
