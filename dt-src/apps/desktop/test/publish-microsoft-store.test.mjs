import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { writeFileSync } from 'node:fs';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import {
  extractChangelogSection,
  extractJsonObject,
  formatStoreReleaseNotes,
  parseSha256Sums,
  patchSubmissionReleaseNotes,
  prepareManualStoreSubmission,
  publishToMicrosoftStore,
} from '../scripts/publish-microsoft-store.mjs';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(__dirname, '../../../..');

test('extractChangelogSection & formatStoreReleaseNotes parse real CHANGELOG.md within 1500-char Store cap', async () => {
  const md = await readFile(path.join(repoRoot, 'CHANGELOG.md'), 'utf8');
  const section = extractChangelogSection(md, 'v1.4.0');
  assert.ok(section.includes('Motion Scene DSL v2'), 'should extract v1.4.0 highlights');
  assert.ok(!section.includes('## [v1.3.5]'), 'must stop before previous release');

  const formatted = formatStoreReleaseNotes(section, 'v1.4.0');
  assert.ok(formatted.startsWith('Lucern v1.4.0 更新亮点：'));
  assert.ok(formatted.length <= 1500, `expected <= 1500 chars, got ${formatted.length}`);
  assert.ok(!formatted.includes('**'), 'should strip raw markdown bold markers');
  assert.ok(!formatted.includes('`'), 'should strip raw markdown backticks');

  const longSection = `### 超长测试\n${'- 这是一条用于测试超长截断边界的中文更新说明。'.repeat(80)}`;
  const truncated = formatStoreReleaseNotes(longSection, '1.4.1', 1500);
  assert.ok(truncated.length <= 1500);
  assert.ok(truncated.includes('v1.4.1'));
});

test('extractJsonObject tolerates Spectre.Console banners and ANSI escapes', () => {
  const noisy = '\u001b[32m✓ Connected to Partner Center\u001b[0m\nFetching draft...\n{\n  "id": "sub_123",\n  "listings": { "zh-cn": { "baseListing": { "releaseNotes": "old" } } }\n}\nDone.';
  const parsed = extractJsonObject(noisy);
  assert.equal(parsed.id, 'sub_123');
  assert.equal(parsed.listings['zh-cn'].baseListing.releaseNotes, 'old');
});

test('patchSubmissionReleaseNotes updates zh & en locales preserving key casing and other fields', () => {
  const camelDraft = {
    pricing: { priceId: 'Free' },
    notesForCertification: 'Keep untouched',
    listings: {
      'zh-cn': { baseListing: { title: 'Lucern', releaseNotes: 'old zh' } },
      'en-us': { baseListing: { title: 'Lucern', releaseNotes: 'old en' } },
    },
  };
  const r1 = patchSubmissionReleaseNotes(camelDraft, { zhNotes: 'new zh', enNotes: 'new en' });
  assert.deepEqual(r1.updatedLocales, ['zh-cn', 'en-us']);
  assert.equal(camelDraft.listings['zh-cn'].baseListing.releaseNotes, 'new zh');
  assert.equal(camelDraft.listings['en-us'].baseListing.releaseNotes, 'new en');
  assert.equal(camelDraft.pricing.priceId, 'Free');
  assert.equal(camelDraft.notesForCertification, 'Keep untouched');

  const pascalDraft = {
    Listings: {
      'zh-Hans': { BaseListing: { ReleaseNotes: 'old' } },
    },
  };
  const r2 = patchSubmissionReleaseNotes(pascalDraft, { zhNotes: '新中文说明', enNotes: 'en' });
  assert.deepEqual(r2.updatedLocales, ['zh-Hans']);
  assert.equal(pascalDraft.Listings['zh-Hans'].BaseListing.ReleaseNotes, '新中文说明');
});

test('publishToMicrosoftStore runs reconfigure -> publish(--noCommit --replacePackages) -> update -> publish', async () => {
  const calls = [];
  const logs = [];
  let capturedUpdatedJson = null;

  const mockExec = (cmd, args) => {
    calls.push([cmd, ...args]);
    if (args[0] === 'submission' && args[1] === 'get') {
      return JSON.stringify({
        id: 'draft-2',
        listings: {
          'zh-cn': { baseListing: { title: 'Lucern', releaseNotes: 'old' } },
        },
      });
    }
    if (args[0] === 'submission' && args[1] === 'update') {
      capturedUpdatedJson = args[3];
    }
    return '';
  };

  const res = await publishToMicrosoftStore({
    msixPath: 'D:/fake/Lucern-Windows-v1.4.1-Store.msix',
    tag: 'v1.4.1',
    changelogPath: path.join(repoRoot, 'CHANGELOG.md'),
    tenantId: 't-secret-1',
    sellerId: 's-secret-2',
    clientId: 'c-secret-3',
    clientSecret: 'p-secret-4',
    commit: true,
    execRunner: mockExec,
    log: msg => logs.push(msg),
  });

  assert.equal(res.committed, true);
  assert.deepEqual(res.updatedLocales, ['zh-cn']);
  assert.equal(calls.length, 5);
  assert.equal(calls[0][1], 'reconfigure');
  assert.equal(calls[1][1], 'publish');
  assert.ok(calls[1].includes('--appId') && calls[1].includes('9N7ZX955WHC1'));
  assert.ok(calls[1].includes('--replacePackages'));
  assert.ok(calls[1].includes('--noCommit'));
  assert.ok(calls[1].includes('--uploadTimeout') && calls[1].includes('900'));
  assert.deepEqual(calls[2].slice(1), ['submission', 'get', '9N7ZX955WHC1']);
  assert.equal(calls[3][1], 'submission');
  assert.equal(calls[3][2], 'update');
  assert.ok(capturedUpdatedJson && capturedUpdatedJson.endsWith('submission-updated.json'));
  assert.deepEqual(calls[4].slice(1), ['submission', 'publish', '9N7ZX955WHC1']);

  const joinedLogs = logs.join('\n');
  for (const secret of ['t-secret-1', 's-secret-2', 'c-secret-3', 'p-secret-4']) {
    assert.ok(!joinedLogs.includes(secret), 'must never log credential values');
  }
});

test('publishToMicrosoftStore supports draft-only mode (commit=false) without calling submission publish', async () => {
  const calls = [];
  const mockExec = (_cmd, args) => {
    calls.push(args);
    if (args[0] === 'submission' && args[1] === 'get') {
      return '{"listings":{}}';
    }
    return '';
  };

  const res = await publishToMicrosoftStore({
    msixPath: 'D:/fake/Lucern-Windows-v1.4.1-Store.msix',
    tag: 'v1.4.1',
    tenantId: 't',
    sellerId: 's',
    clientId: 'c',
    clientSecret: 'p',
    commit: false,
    execRunner: mockExec,
    log: () => {},
  });

  assert.equal(res.committed, false);
  assert.ok(!calls.some(a => a[0] === 'submission' && a[1] === 'publish'));
});

test('desktop-release.yml wires optional Microsoft Store auto-publish job safely', async () => {
  const yml = await readFile(path.join(repoRoot, '.github/workflows/desktop-release.yml'), 'utf8');
  assert.ok(yml.includes('publish-microsoft-store:'));
  assert.ok(yml.includes('microsoft/microsoft-store-apppublisher@v1.4'));
  assert.ok(yml.includes('publish-microsoft-store.mjs'));
  for (const secretName of ['MSSTORE_TENANT_ID', 'MSSTORE_SELLER_ID', 'MSSTORE_CLIENT_ID', 'MSSTORE_CLIENT_SECRET']) {
    assert.ok(yml.includes(secretName), `workflow must wire secret ${secretName}`);
  }
});

test('prepareManualStoreSubmission verifies SHA-256 against SHA256SUMS.txt and writes Chinese release notes', async () => {
  const payload = Buffer.from('PK-fake-v140-msix-bytes');
  const expectedSha = createHash('sha256').update(payload).digest('hex');
  assert.equal(parseSha256Sums(`${expectedSha}  Lucern-Windows-v1.4.0-Store.msix\n`, 'Lucern-Windows-v1.4.0-Store.msix'), expectedSha);

  const tmpOut = await mkdtemp(path.join(os.tmpdir(), 'lucern-manual-prep-'));
  try {
    const mockExec = (_cmd, args) => {
      if (args.some(a => a.endsWith('SHA256SUMS.txt'))) {
        return `${expectedSha}  Lucern-Windows-v1.4.0-Store.msix\n`;
      }
      const oIdx = args.indexOf('-o');
      if (oIdx >= 0) {
        writeFileSync(args[oIdx + 1], payload);
      }
      return '';
    };
    const res = await prepareManualStoreSubmission({
      tag: 'v1.4.0',
      outDir: tmpOut,
      changelogPath: path.join(repoRoot, 'CHANGELOG.md'),
      execRunner: mockExec,
      log: () => {},
    });
    assert.equal(res.sha256, expectedSha);
    assert.equal(res.verified, true);
    const notes = await readFile(res.notesFile, 'utf8');
    assert.ok(notes.includes('Lucern v1.4.0'));
    assert.ok(notes.length <= 1505);
  } finally {
    await rm(tmpOut, { recursive: true, force: true });
  }
});

test('a Windows downloads-only release cannot auto-submit to Store or expand the build matrix', async () => {
  const workflow = await readFile(path.join(repoRoot, '.github/workflows/desktop-release.yml'), 'utf8');
  const [plan, store] = workflow.split('  publish-microsoft-store:');
  const flag = "contains(github.event.release.body, '<!-- lucern:windows-downloads-only -->')";
  assert.ok(plan.includes("github.event_name == 'release' && " + flag));
  assert.match(plan, /if \[ "\$WINDOWS_DOWNLOADS_ONLY" = "true" \]; then\s+MATRIX="\[\$WIN\]"\s+TARGETS="windows-x64"/);
  assert.ok(store.includes("&& !" + flag));
  assert.ok(store.includes("inputs.publish && inputs.publish_store"));
  const upload = plan.split("- name: Upload Microsoft Store MSIX package artifact")[1].split("- name:")[0];
  assert.ok(upload.includes("&& !" + flag));
  assert.ok(upload.includes("inputs.publish && inputs.publish_store"));
  // A validation branch can contain '/', which is invalid in an artifact name.
  assert.ok(!upload.includes("github.ref_name"));
  const artifact = "name: windows-store-msix-${{ github.run_id }}";
  assert.ok(upload.includes(artifact) && store.includes(artifact));
});

test('Windows downloads are attached only after checking the companion course archives', async () => {
  const workflow = await readFile(path.join(repoRoot, '.github/workflows/desktop-release.yml'), 'utf8');
  const download = workflow.indexOf('gh release download "atlas-packs-v$pack_version"');
  const verify = workflow.indexOf('release["verified_curriculum_assets"]');
  const publish = workflow.indexOf('gh release upload "$RELEASE_TAG"');
  assert.ok(download > 0 && download < verify && verify < publish);
});
