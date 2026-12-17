import assert from 'node:assert/strict';
import { access, mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { createPdfHandoffBridge, extractPdfArgPath } from '../src/pdf-handoff.mjs';
import { repackSignedWindowsArtifacts } from '../scripts/repack-signed-windows.mjs';
import { computeSha256 } from '../scripts/sign-windows.mjs';

const desktopRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const repoRoot = path.resolve(desktopRoot, '../../..');

async function exists(p) {
  try {
    await access(p);
    return true;
  } catch {
    return false;
  }
}

test('extractPdfArgPath validates real PDF files in Chinese+space paths and rejects disguised/traversal files', async t => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'lucern-boost5-pdf 测试 '));
  t.after(() => rm(dir, { recursive: true, force: true }));

  const validPdf = path.join(dir, '高等数学讲义.pdf');
  const fakePdf = path.join(dir, 'disguised.pdf');
  const emptyPdf = path.join(dir, 'empty.pdf');
  const exeFile = path.join(dir, 'tool.exe');

  await writeFile(validPdf, '%PDF-1.7\n1 0 obj\n<<>>\nendobj\n%%EOF\n', 'utf8');
  await writeFile(fakePdf, 'MZ-not-actually-a-pdf', 'utf8');
  await writeFile(emptyPdf, '', 'utf8');
  await writeFile(exeFile, 'MZ-binary', 'utf8');

  const extracted = extractPdfArgPath(['Lucern.exe', '--flag', validPdf]);
  assert.ok(extracted);
  assert.equal(extracted.fileName, '高等数学讲义.pdf');
  assert.ok(extracted.sizeBytes > 0);

  assert.equal(extractPdfArgPath(['Lucern.exe', fakePdf]), null);
  assert.equal(extractPdfArgPath(['Lucern.exe', emptyPdf]), null);
  assert.equal(extractPdfArgPath(['Lucern.exe', exeFile]), null);
  assert.equal(extractPdfArgPath(['Lucern.exe', path.join(dir, '..', 'escape.pdf')]), null);
  assert.equal(extractPdfArgPath(['Lucern.exe', 'lucern://setup?v=1&d=abc']), null);
});

test('createPdfHandoffBridge handles cold-start process.argv and warm second-instance PDF upload to reading desk', async t => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'lucern-boost5-pdf-bridge-'));
  t.after(() => rm(dir, { recursive: true, force: true }));

  const pdfA = path.join(dir, 'linear-algebra.pdf');
  const pdfB = path.join(dir, 'quantum-notes.pdf');
  await writeFile(pdfA, '%PDF-1.5\nhello\n%%EOF', 'utf8');
  await writeFile(pdfB, '%PDF-1.5\nworld\n%%EOF', 'utf8');

  let loadHandler = null;
  let loading = true;
  const sent = [];
  const navigated = [];
  const approved = [];
  let focusCalls = 0;
  let uploadCount = 0;

  const mockContents = {
    isDestroyed: () => false,
    isLoading: () => loading,
    on: (ev, fn) => { if (ev === 'did-finish-load') loadHandler = fn; },
    send: (ch, payload) => sent.push({ ch, payload }),
  };

  const bridge = createPdfHandoffBridge({
    approvePdfFile: p => approved.push(p),
    getTargetWebContents: () => mockContents,
    getBackendOrigin: () => 'http://127.0.0.1:8001',
    getFetchImpl: () => async (url, init) => {
      uploadCount += 1;
      assert.match(url, /\/api\/reading\/materials\?reuse=true$/);
      assert.equal(init.method, 'POST');
      return {
        ok: true,
        status: 200,
        json: async () => ({ material_id: `mat_${uploadCount}` }),
      };
    },
    focusWindow: () => { focusCalls += 1; },
    navigateMainWindow: route => navigated.push(route),
  });

  bridge.attachWebContents(mockContents);

  // Cold start capture while page is still loading
  const capturedCold = bridge.capturePdf(['Lucern.exe', pdfA]);
  assert.ok(capturedCold);
  assert.equal(approved.length, 1);
  assert.equal(focusCalls, 1);
  assert.equal(uploadCount, 0);

  // Page finishes loading -> flushes upload & navigates to reading desk
  loading = false;
  assert.equal(typeof loadHandler, 'function');
  loadHandler();
  await new Promise(r => setTimeout(r, 25));

  assert.equal(uploadCount, 1);
  assert.deepEqual(navigated, ['/learning/reading/mat_1']);
  assert.equal(sent.length, 1);
  assert.equal(sent[0].ch, 'desktop:pdf-handoff');
  assert.equal(sent[0].payload.materialId, 'mat_1');
  assert.equal(bridge.consumePendingPdf().materialId, 'mat_1');
  assert.equal(bridge.consumePendingPdf(), null);

  // Warm second-instance capture dispatches immediately
  bridge.capturePdf(['Lucern.exe', pdfB]);
  await new Promise(r => setTimeout(r, 25));
  assert.equal(uploadCount, 2);
  assert.deepEqual(navigated, ['/learning/reading/mat_1', '/learning/reading/mat_2']);
});

test('NSIS is formally retired, desktop hosts wire Boost #5 IPC, and desktop-release.yml covers N6 SignPath inner+outer binaries', async () => {
  // Legacy NSIS script is removed
  assert.equal(await exists(path.join(desktopRoot, 'platforms/windows-x64/installer.nsi')), false);

  const workflow = await readFile(path.join(repoRoot, '.github/workflows/desktop-release.yml'), 'utf8');
  assert.doesNotMatch(workflow, /choco install nsis/i);
  assert.match(workflow, /LUCERN_SIGNPATH_PREPARE_INNER/);
  assert.match(workflow, /signpath-inner\/Lucern\.exe/);
  assert.match(workflow, /signpath-inner\/Uninstall Lucern\.exe/);
  assert.match(workflow, /repack-signed-windows\.mjs/);
  assert.match(workflow, /windows-unsigned-setup-/);

  const preload = await readFile(path.join(desktopRoot, 'src/learning-browser-preload.cjs'), 'utf8');
  for (const token of [
    'lucernDesktop',
    'desktop:popout-open',
    'desktop:popout-focus',
    'desktop:popout-merge-all',
    'desktop:capture-trigger',
    'desktop:capture-shortcut-set',
    'desktop:pdf-handoff',
    'desktop:open-workspace-path',
    'desktop:show-in-folder',
  ]) {
    assert.ok(preload.includes(token), `preload missing ${token}`);
  }

  for (const hostFile of ['src/main.mjs', 'src/attached.mjs']) {
    const src = await readFile(path.join(desktopRoot, hostFile), 'utf8');
    for (const token of [
      'createWorkspaceFileGuard',
      'createCaptureShortcutManager',
      'createCaptureManager',
      'createPopoutManager',
      'createPdfHandoffBridge',
      'createTrayQuickReviewPoller',
      'pdfHandoff.capturePdf(process.argv)',
      'pdfHandoff.capturePdf(argv)',
      "app.on('open-file'",
    ]) {
      assert.ok(src.includes(token), `${hostFile} missing ${token}`);
    }
  }
});

test('repackSignedWindowsArtifacts injects SignPath-signed inner Lucern.exe & Uninstall Lucern.exe into Portable.zip, Setup.exe, and SHA256SUMS.txt', async t => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'lucern-boost5-n6-'));
  t.after(() => rm(dir, { recursive: true, force: true }));

  const outDir = path.join(dir, 'out');
  const builtDir = path.join(outDir, 'Lucern-win32-x64');
  const signedInnerDir = path.join(outDir, 'signed-inner');
  await mkdir(builtDir, { recursive: true });
  await mkdir(signedInnerDir, { recursive: true });

  await writeFile(path.join(builtDir, 'Lucern.exe'), 'UNSIGNED-LUCERN-EXE', 'utf8');
  await writeFile(path.join(signedInnerDir, 'Lucern.exe'), 'SIGNPATH-SIGNED-LUCERN-EXE', 'utf8');
  await writeFile(path.join(signedInnerDir, 'Uninstall Lucern.exe'), 'SIGNPATH-SIGNED-UNINSTALLER-EXE', 'utf8');

  const metaPath = path.join(dir, 'repack-meta.json');
  const portable = path.join(outDir, 'Lucern-Windows-v1.3.2-Portable.zip');
  const installer = path.join(outDir, 'Lucern-Windows-v1.3.2-Setup.exe');
  await writeFile(metaPath, JSON.stringify({
    version: '1.3.2',
    fileVersion: '1.3.2.0',
    builtDir,
    portable,
    installer,
  }), 'utf8');

  let receivedPrebuiltUninstaller = null;
  const result = await repackSignedWindowsArtifacts({
    metaPath,
    signedInnerDir,
    rebuildInstaller: async opts => {
      receivedPrebuiltUninstaller = opts.prebuiltUninstallerPath;
      assert.equal(opts.signUninstaller, false);
      const innerExe = await readFile(path.join(opts.sourceDir, 'Lucern.exe'), 'utf8');
      const innerUninst = await readFile(opts.prebuiltUninstallerPath, 'utf8');
      await writeFile(opts.outFile, `SFX:${innerExe}+${innerUninst}`, 'utf8');
    },
  });

  assert.equal(receivedPrebuiltUninstaller, path.join(signedInnerDir, 'Uninstall Lucern.exe'));
  assert.equal(await readFile(path.join(builtDir, 'Lucern.exe'), 'utf8'), 'SIGNPATH-SIGNED-LUCERN-EXE');
  assert.equal(await exists(path.join(builtDir, 'lucern.portable')), false, 'lucern.portable sentinel must be cleaned');
  assert.equal(await readFile(installer, 'utf8'), 'SFX:SIGNPATH-SIGNED-LUCERN-EXE+SIGNPATH-SIGNED-UNINSTALLER-EXE');

  const sums = await readFile(result.sha256Sums, 'utf8');
  const installerHash = await computeSha256(installer);
  const portableHash = await computeSha256(portable);
  assert.ok(sums.includes(`${installerHash}  Lucern-Windows-v1.3.2-Setup.exe`));
  assert.ok(sums.includes(`${portableHash}  Lucern-Windows-v1.3.2-Portable.zip`));
});
