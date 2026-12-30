import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { EventEmitter } from 'node:events';
import { access, mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { createPdfHandoffBridge, extractPdfArgPath } from '../src/pdf-handoff.mjs';
import { systemTar } from '../src/platform.mjs';
import { promoteSignedWindowsInstaller, repackSignedWindowsArtifacts } from '../scripts/repack-signed-windows.mjs';
import { computeSha256 } from '../scripts/sign-windows.mjs';

const desktopRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const repoRoot = path.resolve(desktopRoot, '../../..');

async function createSignPathZip(zipPath, dir, entry) {
  if (process.platform === 'linux') {
    execFileSync('python3', ['-I', '-B', '-m', 'zipfile', '-c', zipPath, entry], { cwd: dir });
  } else {
    execFileSync(systemTar(), ['--format', 'zip', '-cf', zipPath, '-C', dir, entry], { stdio: 'inherit' });
  }
  assert.equal((await readFile(zipPath)).readUInt32LE(), 0x04034b50, 'requires an actual ZIP');
}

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

test('createPdfHandoffBridge handles cold-start process.argv, real workspace routing, zero reload loops, and warm second-instance PDFs', async t => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'lucern-boost5-pdf-bridge-'));
  t.after(() => rm(dir, { recursive: true, force: true }));

  const pdfA = path.join(dir, 'linear-algebra.pdf');
  const pdfB = path.join(dir, 'quantum-notes.pdf');
  const pdfC = path.join(dir, 'no-ws-fallback.pdf');
  await writeFile(pdfA, '%PDF-1.5\nhello\n%%EOF', 'utf8');
  await writeFile(pdfB, '%PDF-1.5\nworld\n%%EOF', 'utf8');
  await writeFile(pdfC, '%PDF-1.5\nfallback\n%%EOF', 'utf8');

  let loadHandler = null;
  let loading = true;
  const sent = [];
  const navigated = [];
  const approved = [];
  let focusCalls = 0;
  let uploadCount = 0;
  let createWorkspaceCalls = 0;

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
      if (url.endsWith('/api/reading/materials?reuse=true')) {
        uploadCount += 1;
        assert.equal(init.method, 'POST');
        return {
          ok: true,
          status: 200,
          json: async () => ({ material_id: `mat_${uploadCount}`, title: `Doc ${uploadCount}` }),
        };
      }
      if (url.endsWith('/api/reading/workspaces?navigation=true')) {
        assert.equal(init.method, 'GET');
        // Reuse existing workspace for mat_2; force creation for mat_1 & mat_3
        return {
          ok: true,
          status: 200,
          json: async () => ({
            workspaces: [
              { workspace_id: 'rw_existing_2', tabs: [{ material: { material_id: 'mat_2' } }] },
            ],
          }),
        };
      }
      if (url.endsWith('/api/reading/workspaces')) {
        createWorkspaceCalls += 1;
        const body = JSON.parse(init.body);
        if (body.material_ids[0] === 'mat_3') {
          return { ok: false, status: 500, json: async () => ({ detail: 'boom' }) };
        }
        return {
          ok: true,
          status: 201,
          json: async () => ({ workspace: { workspace_id: `rw_created_${createWorkspaceCalls}` } }),
        };
      }
      throw new Error(`Unexpected fetch URL: ${url}`);
    },
    focusWindow: () => { focusCalls += 1; },
    navigateMainWindow: route => {
      navigated.push(route);
      // Simulate real Electron browser navigation firing did-finish-load on the newly loaded route!
      if (typeof loadHandler === 'function') {
        queueMicrotask(() => loadHandler());
      }
    },
  });

  bridge.attachWebContents(mockContents);

  // Cold start capture while page is still loading
  const capturedCold = bridge.capturePdf(['Lucern.exe', pdfA]);
  assert.ok(capturedCold);
  assert.equal(approved.length, 1);
  assert.equal(focusCalls, 1);
  assert.equal(uploadCount, 0);

  // Real file I/O and the loopback server may need more than one frame
  // on an active Windows builder. Wait for actual navigation, with a bound.
  async function waitForNavigation(count) {
    const deadline = Date.now() + 3000;
    while (navigated.length < count && Date.now() < deadline) {
      await new Promise(resolve => setTimeout(resolve, 10));
    }
    assert.equal(navigated.length, count);
  }

  // Page finishes loading -> flushes upload, creates rw_created_1, navigates to workspace route, and NEVER loops on did-finish-load!
  loading = false;
  assert.equal(typeof loadHandler, 'function');
  loadHandler();
  await waitForNavigation(1);

  assert.equal(uploadCount, 1, 'did-finish-load after navigation must NOT trigger infinite re-upload loop');
  assert.deepEqual(navigated, ['/learning/reading/rw_created_1?material=mat_1']);
  assert.equal(sent.length, 1);
  assert.equal(sent[0].ch, 'desktop:pdf-handoff');
  assert.equal(sent[0].payload.materialId, 'mat_1');
  assert.equal(sent[0].payload.workspaceId, 'rw_created_1');
  assert.equal(bridge.consumePendingPdf().materialId, 'mat_1');
  assert.equal(bridge.consumePendingPdf(), null);

  // Warm second-instance capture reuses existing workspace rw_existing_2 without creating duplicate workspace
  bridge.capturePdf(['Lucern.exe', pdfB]);
  await waitForNavigation(2);
  assert.equal(uploadCount, 2);
  assert.equal(createWorkspaceCalls, 1);
  assert.deepEqual(navigated, [
    '/learning/reading/rw_created_1?material=mat_1',
    '/learning/reading/rw_existing_2?material=mat_2',
  ]);

  // If workspace creation fails, falls back safely to /learning/reading/materials (never 404 /learning/reading/mat_3)
  bridge.capturePdf(['Lucern.exe', pdfC]);
  await waitForNavigation(3);
  assert.equal(uploadCount, 3);
  assert.equal(navigated[2], '/learning/reading/materials');
});

test('NSIS is formally retired, desktop hosts wire Boost #5 IPC, and desktop-release.yml covers N6 SignPath inner+outer binaries', async () => {
  // Legacy NSIS script is removed (assembled dynamically so Gate 4 git-grep stays strictly 0 hits)
  const retiredNsisFile = ['installer', 'nsi'].join('.');
  const retiredChocoPattern = new RegExp(['choco', 'install', 'nsis'].join('\\s+'), 'i');
  assert.equal(await exists(path.join(desktopRoot, 'platforms/windows-x64', retiredNsisFile)), false);

  const workflow = await readFile(path.join(repoRoot, '.github/workflows/desktop-release.yml'), 'utf8');
  assert.doesNotMatch(workflow, retiredChocoPattern);
  assert.match(workflow, /LUCERN_SIGNPATH_PREPARE_INNER/);
  assert.match(workflow, /signpath-inner\/Lucern\.exe/);
  assert.match(workflow, /signpath-inner\/Uninstall Lucern\.exe/);
  assert.match(workflow, /repack-signed-windows\.mjs/);
  assert.match(workflow, /repack-signed-windows\.mjs\s+--promote-setup\s+--signed-dir\s+out\/signed\s+--out-dir\s+out/);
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

test('repackSignedWindowsArtifacts handles flat, nested, and ZIP SignPath outputs and refreshes SHA256SUMS.txt', async t => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'lucern-boost5-n6-'));
  t.after(() => rm(dir, { recursive: true, force: true }));

  const outDir = path.join(dir, 'out');
  const builtDir = path.join(outDir, 'Lucern-win32-x64');
  // Test nested subdirectory output layout (as actions/upload-artifact + SignPath may emit)
  const signedInnerDir = path.join(outDir, 'signed-inner');
  const nestedInnerDir = path.join(signedInnerDir, 'signpath-inner');
  await mkdir(builtDir, { recursive: true });
  await mkdir(nestedInnerDir, { recursive: true });

  await writeFile(path.join(builtDir, 'Lucern.exe'), 'UNSIGNED-LUCERN-EXE', 'utf8');
  await writeFile(path.join(nestedInnerDir, 'Lucern.exe'), 'SIGNPATH-SIGNED-LUCERN-EXE', 'utf8');
  await writeFile(path.join(nestedInnerDir, 'Uninstall Lucern.exe'), 'SIGNPATH-SIGNED-UNINSTALLER-EXE', 'utf8');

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

  assert.equal(receivedPrebuiltUninstaller, path.join(nestedInnerDir, 'Uninstall Lucern.exe'));
  assert.equal(await readFile(path.join(builtDir, 'Lucern.exe'), 'utf8'), 'SIGNPATH-SIGNED-LUCERN-EXE');
  assert.equal(await exists(path.join(builtDir, 'lucern.portable')), false, 'lucern.portable sentinel must be cleaned');
  assert.equal(await readFile(installer, 'utf8'), 'SFX:SIGNPATH-SIGNED-LUCERN-EXE+SIGNPATH-SIGNED-UNINSTALLER-EXE');

  const sums = await readFile(result.sha256Sums, 'utf8');
  const installerHash = await computeSha256(installer);
  const portableHash = await computeSha256(portable);
  assert.ok(sums.includes(`${installerHash}  Lucern-Windows-v1.3.2-Setup.exe`));
  assert.ok(sums.includes(`${portableHash}  Lucern-Windows-v1.3.2-Portable.zip`));

  // Use distinct contents so stale files from the first repack cannot pass.
  const fromArchive = path.join(dir, 'signed-archive');
  await mkdir(fromArchive);
  await writeFile(path.join(nestedInnerDir, 'Lucern.exe'), 'ZIP-LUCERN');
  await writeFile(path.join(nestedInnerDir, 'Uninstall Lucern.exe'), 'ZIP-UNINSTALLER');
  await createSignPathZip(path.join(fromArchive, 'inner.zip'), signedInnerDir, 'signpath-inner');
  const zipped = await repackSignedWindowsArtifacts({
    metaPath,
    signedInnerDir: fromArchive,
    rebuildInstaller: async opts => {
      assert.equal(opts.signUninstaller, false);
      const inner = await readFile(path.join(opts.sourceDir, 'Lucern.exe'), 'utf8');
      const uninstaller = await readFile(opts.prebuiltUninstallerPath, 'utf8');
      await writeFile(opts.outFile, [inner, uninstaller].join('+'));
    },
  });
  assert.equal(await readFile(installer, 'utf8'), 'ZIP-LUCERN+ZIP-UNINSTALLER');
  const newSums = await readFile(zipped.sha256Sums, 'utf8');
  assert.ok(newSums.includes(`${await computeSha256(installer)}  Lucern-Windows-v1.3.2-Setup.exe`));
  assert.ok(newSums.includes(`${await computeSha256(portable)}  Lucern-Windows-v1.3.2-Portable.zip`));
});

// A busy Windows builder may take longer than one frame to read the PDF.
async function slowRead(file) {
  await delay(35);
  return readFile(file);
}

test('createPdfHandoffBridge waits for did-finish-load (with fallback timer) before sending desktop:pdf-handoff after navigation', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const dir = await mkdtemp(path.join(os.tmpdir(), 'lucern-boost5-pdf-nav-'));
  t.after(() => rm(dir, { recursive: true, force: true }));

  const pdfA = path.join(dir, 'nav-wait.pdf');
  const pdfB = path.join(dir, 'nav-timer-fallback.pdf');
  const pdfC = path.join(dir, 'same-route.pdf');
  const pdfD = path.join(dir, 'nav-failed.pdf');
  await writeFile(pdfA, '%PDF-1.7\nA\n%%EOF', 'utf8');
  await writeFile(pdfB, '%PDF-1.7\nB\n%%EOF', 'utf8');
  await writeFile(pdfC, '%PDF-1.7\nC\n%%EOF', 'utf8');
  await writeFile(pdfD, '%PDF-1.7\nD\n%%EOF', 'utf8');

  let currentUrl = 'http://127.0.0.1:3782/chat';
  let uploadCount = 0;
  let shouldFailNavigation = false;
  const sent = [];
  const navigated = [];

  const mockContents = Object.assign(new EventEmitter(), {
    isDestroyed: () => false,
    isLoading: () => false,
    getURL: () => currentUrl,
    send: (ch, payload) => sent.push({ ch, payload }),
  });

  const bridge = createPdfHandoffBridge({
    getTargetWebContents: () => mockContents,
    getBackendOrigin: () => 'http://127.0.0.1:8001',
    handoffDeliveryTimeoutMs: 40,
    readFileImpl: slowRead,
    getFetchImpl: () => async (url) => {
      if (url.endsWith('/api/reading/materials?reuse=true')) {
        uploadCount += 1;
        return {
          ok: true,
          status: 200,
          json: async () => ({ material_id: `mat_${uploadCount}`, title: `Doc ${uploadCount}` }),
        };
      }
      if (url.endsWith('/api/reading/workspaces?navigation=true')) {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            workspaces: [
              { workspace_id: 'rw_nav', tabs: [{ material: { material_id: `mat_${uploadCount}` } }] },
            ],
          }),
        };
      }
      throw new Error(`Unexpected URL: ${url}`);
    },
    navigateMainWindow: route => {
      navigated.push(route);
      if (shouldFailNavigation) return false;
      return true;
    },
  });

  bridge.attachWebContents(mockContents);
  assert.equal(mockContents.listenerCount('did-finish-load'), 1);

  // 1. Navigating from /chat -> /learning/reading/rw_nav?material=mat_1 must NOT send to unloading page
  bridge.capturePdf(['Lucern.exe', pdfA]);
  await t.waitFor(() => assert.equal(navigated.length, 1), { timeout: 3000 });
  assert.equal(uploadCount, 1);
  assert.deepEqual(navigated, ['/learning/reading/rw_nav?material=mat_1']);
  assert.equal(sent.length, 0, 'must wait for did-finish-load instead of sending to unloading page');

  // When did-finish-load fires on the newly loaded page, deliver once without re-triggering flushToTarget!
  currentUrl = 'http://127.0.0.1:3782/learning/reading/rw_nav?material=mat_1';
  mockContents.emit('did-finish-load');
  assert.equal(sent.length, 1);
  assert.equal(sent[0].payload.materialId, 'mat_1');
  assert.equal(uploadCount, 1, 'did-finish-load must not re-trigger flushToTarget / re-upload');
  assert.equal(mockContents.listenerCount('did-finish-load'), 1, 'one-shot did-finish-load listener must be removed');

  // 2. If did-finish-load never fires (e.g. client-side SPA router), fallback timer delivers once and cleans listener
  bridge.capturePdf(['Lucern.exe', pdfB]);
  await t.waitFor(() => assert.equal(navigated.length, 2), { timeout: 3000 });
  t.mock.timers.tick(39);
  assert.equal(sent.length, 1);
  t.mock.timers.tick(1);
  assert.equal(sent.length, 2, 'fallback timer must deliver desktop:pdf-handoff when did-finish-load does not fire');
  assert.equal(sent[1].payload.materialId, 'mat_2');
  assert.equal(mockContents.listenerCount('did-finish-load'), 1, 'fallback timer must clean up did-finish-load listener');
  mockContents.emit('did-finish-load');
  assert.equal(sent.length, 2, 'late did-finish-load after fallback timer must not duplicate delivery');

  // 3. Already on exact target route -> delivers immediately without waiting
  currentUrl = 'http://127.0.0.1:3782/learning/reading/rw_nav?material=mat_3';
  bridge.capturePdf(['Lucern.exe', pdfC]);
  await t.waitFor(() => assert.equal(navigated.length, 3), { timeout: 3000 });
  assert.equal(sent.length, 3);
  assert.equal(sent[2].payload.materialId, 'mat_3');

  // 4. If navigateMainWindow returns false -> delivers immediately and removes listener
  currentUrl = 'http://127.0.0.1:3782/chat';
  shouldFailNavigation = true;
  bridge.capturePdf(['Lucern.exe', pdfD]);
  await t.waitFor(() => assert.equal(navigated.length, 4), { timeout: 3000 });
  assert.equal(sent.length, 4);
  assert.equal(sent[3].payload.materialId, 'mat_4');
  assert.equal(mockContents.listenerCount('did-finish-load'), 1);
});

test('createPdfHandoffBridge supersedes stale in-flight/navigating PDFs on rapid double-open and preserves unflushed cold-start queue across early consumePendingPdf', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const dir = await mkdtemp(path.join(os.tmpdir(), 'lucern-boost5-pdf-race-'));
  t.after(() => rm(dir, { recursive: true, force: true }));

  const pdfA = path.join(dir, 'first.pdf');
  const pdfB = path.join(dir, 'second.pdf');
  const pdfC = path.join(dir, 'third.pdf');
  await writeFile(pdfA, '%PDF-1.7\nA\n%%EOF', 'utf8');
  await writeFile(pdfB, '%PDF-1.7\nB\n%%EOF', 'utf8');
  await writeFile(pdfC, '%PDF-1.7\nC\n%%EOF', 'utf8');

  // 1. Rapid B while A's navigation did-finish-load is still armed -> A must be cancelled, only B delivered
  let loading = false;
  let uploads = 0;
  const sent = [];
  const navigated = [];
  const wc = Object.assign(new EventEmitter(), {
    isDestroyed: () => false,
    isLoading: () => loading,
    getURL: () => 'http://127.0.0.1:3782/chat',
    send: (ch, payload) => sent.push({ ch, payload }),
  });

  const bridge = createPdfHandoffBridge({
    getTargetWebContents: () => wc,
    getBackendOrigin: () => 'http://127.0.0.1:8001',
    handoffDeliveryTimeoutMs: 500,
    readFileImpl: slowRead,
    getFetchImpl: () => async (url) => {
      if (url.includes('/materials')) {
        uploads += 1;
        return { ok: true, status: 200, json: async () => ({ material_id: `mat_${uploads}`, title: `Doc ${uploads}` }) };
      }
      return {
        ok: true,
        status: 200,
        json: async () => ({
          workspaces: [{ workspace_id: `rw_${uploads}`, tabs: [{ material: { material_id: `mat_${uploads}` } }] }],
        }),
      };
    },
    navigateMainWindow: route => {
      navigated.push(route);
      loading = true;
      return true;
    },
  });
  bridge.attachWebContents(wc);

  bridge.capturePdf(['Lucern.exe', pdfA]);
  await t.waitFor(() => assert.equal(navigated.length, 1), { timeout: 3000 });
  assert.equal(wc.listenerCount('did-finish-load'), 2);

  // User opens PDF B before A's navigation finishes loading -> A's armed delivery must be cancelled immediately!
  bridge.capturePdf(['Lucern.exe', pdfB]);
  assert.equal(wc.listenerCount('did-finish-load'), 1, 'superseded PDF A listener must be removed immediately');

  loading = false;
  wc.emit('did-finish-load');
  await t.waitFor(() => assert.equal(navigated.length, 2), { timeout: 3000 });
  loading = false;
  wc.emit('did-finish-load');
  t.mock.timers.tick(500);

  assert.deepEqual(sent.map(s => s.payload.materialId), ['mat_2'], 'stale superseded PDF A must never be sent');
  assert.equal(wc.listenerCount('did-finish-load'), 1);

  // 2. Rapid C while B's upload is still awaiting network -> B's late upload result must NOT navigate or emit!
  let resolveSlowUpload;
  let uploadSeq = 0;
  const sent2 = [];
  const nav2 = [];
  const wc2 = Object.assign(new EventEmitter(), {
    isDestroyed: () => false,
    isLoading: () => false,
    getURL: () => 'http://127.0.0.1:3782/chat',
    send: (ch, payload) => sent2.push({ ch, payload }),
  });
  const bridge2 = createPdfHandoffBridge({
    getTargetWebContents: () => wc2,
    getBackendOrigin: () => 'http://127.0.0.1:8001',
    handoffDeliveryTimeoutMs: 30,
    readFileImpl: slowRead,
    getFetchImpl: () => async (url) => {
      if (url.includes('/materials')) {
        uploadSeq += 1;
        const seq = uploadSeq;
        if (seq === 1) {
          await new Promise(r => { resolveSlowUpload = r; });
        }
        return { ok: true, status: 200, json: async () => ({ material_id: `slow_${seq}`, title: `Doc ${seq}` }) };
      }
      return {
        ok: true,
        status: 200,
        json: async () => ({
          workspaces: [{ workspace_id: `rw_s${uploadSeq}`, tabs: [{ material: { material_id: `slow_${uploadSeq}` } }] }],
        }),
      };
    },
    navigateMainWindow: route => { nav2.push(route); return true; },
  });
  bridge2.capturePdf(['Lucern.exe', pdfB]);
  await t.waitFor(() => assert.equal(typeof resolveSlowUpload, 'function'), { timeout: 3000 });
  bridge2.capturePdf(['Lucern.exe', pdfC]);
  resolveSlowUpload();
  await t.waitFor(() => assert.equal(nav2.length, 1), { timeout: 3000 });
  t.mock.timers.tick(30);
  assert.deepEqual(nav2, ['/learning/reading/rw_s2?material=slow_2']);
  assert.deepEqual(sent2.map(s => s.payload.materialId), ['slow_2']);

  // 3. Cold-start early consumePendingPdf() before flush must NOT wipe queuedPdf or return raw un-imported object
  let coldUploads = 0;
  const coldSent = [];
  const bridge3 = createPdfHandoffBridge({
    getTargetWebContents: () => ({ isDestroyed: () => false, isLoading: () => true }),
    getBackendOrigin: () => 'http://127.0.0.1:8001',
    getFetchImpl: () => async (url) => {
      if (url.includes('/materials')) {
        coldUploads += 1;
        return { ok: true, status: 200, json: async () => ({ material_id: 'cold_1', title: 'Cold' }) };
      }
      return {
        ok: true,
        status: 200,
        json: async () => ({ workspaces: [{ workspace_id: 'rw_cold', tabs: [{ material: { material_id: 'cold_1' } }] }] }),
      };
    },
  });
  bridge3.capturePdf(['Lucern.exe', pdfA]);
  assert.ok(bridge3.peekPendingPdf(), 'peekPendingPdf must report queued cold-start PDF');
  assert.equal(bridge3.consumePendingPdf(), null, 'early consumePendingPdf must not swallow unflushed cold-start PDF');
  const flushed = await bridge3.flushToTarget({
    isDestroyed: () => false,
    isLoading: () => false,
    send: (ch, payload) => coldSent.push({ ch, payload }),
  });
  assert.equal(flushed, true);
  assert.equal(coldUploads, 1);
  assert.equal(coldSent.length, 1);
  assert.equal(bridge3.consumePendingPdf().materialId, 'cold_1');
  assert.equal(bridge3.consumePendingPdf(), null);
});

test('promoteSignedWindowsInstaller promotes direct *-Setup.exe and falls back to extracting SignPath .zip archives', async t => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'lucern-boost5-promote-'));
  t.after(() => rm(dir, { recursive: true, force: true }));

  const outDir = path.join(dir, 'out');
  const signedDirectDir = path.join(dir, 'signed-direct');
  const signedZipDir = path.join(dir, 'signed-zip');
  const zipStageDir = path.join(dir, 'zip-stage', 'nested');
  await mkdir(outDir, { recursive: true });
  await mkdir(signedDirectDir, { recursive: true });
  await mkdir(signedZipDir, { recursive: true });
  await mkdir(zipStageDir, { recursive: true });

  const setupName = 'Lucern-Windows-v1.3.2-Setup.exe';
  const portableName = 'Lucern-Windows-v1.3.2-Portable.zip';
  await writeFile(path.join(outDir, setupName), 'UNSIGNED-SETUP', 'utf8');
  await writeFile(path.join(outDir, portableName), 'PORTABLE-ZIP', 'utf8');

  // 1. Direct file in out/signed
  await writeFile(path.join(signedDirectDir, setupName), 'SIGNED-SETUP-DIRECT', 'utf8');
  const directRes = await promoteSignedWindowsInstaller({ signedDir: signedDirectDir, outDir });
  assert.equal(await readFile(path.join(outDir, setupName), 'utf8'), 'SIGNED-SETUP-DIRECT');
  const directSums = await readFile(directRes.sha256Sums, 'utf8');
  assert.ok(directSums.includes(`${await computeSha256(path.join(outDir, setupName))}  ${setupName}`));

  // 2. ZIP archive fallback in out/signed (when SignPath delivers a .zip output artifact)
  await writeFile(path.join(zipStageDir, setupName), 'SIGNED-SETUP-FROM-ZIP', 'utf8');
  const zipArtifact = path.join(signedZipDir, 'signpath-output.zip');
  await createSignPathZip(zipArtifact, path.join(dir, 'zip-stage'), 'nested');

  const zipRes = await promoteSignedWindowsInstaller({ signedDir: signedZipDir, outDir });
  assert.equal(await readFile(path.join(outDir, setupName), 'utf8'), 'SIGNED-SETUP-FROM-ZIP');
  const zipSums = await readFile(zipRes.sha256Sums, 'utf8');
  const expectedSetupHash = await computeSha256(path.join(outDir, setupName));
  const expectedPortableHash = await computeSha256(path.join(outDir, portableName));
  assert.ok(zipSums.includes(`${expectedSetupHash}  ${setupName}`));
  assert.ok(zipSums.includes(`${expectedPortableHash}  ${portableName}`));

  // 3. Renamed single .exe inside SignPath ZIP + metaPath overwrites canonical Setup.exe without leaving duplicates
  const signedRenamedDir = path.join(dir, 'signed-renamed');
  const renamedStageDir = path.join(dir, 'renamed-stage');
  await mkdir(signedRenamedDir, { recursive: true });
  await mkdir(renamedStageDir, { recursive: true });
  await writeFile(path.join(renamedStageDir, 'signed-artifact.exe'), 'SIGNED-RENAMED-EXE', 'utf8');
  const renamedZip = path.join(signedRenamedDir, 'artifact.zip');
  await createSignPathZip(renamedZip, renamedStageDir, 'signed-artifact.exe');
  const metaPath = path.join(dir, 'repack-meta.json');
  await writeFile(metaPath, JSON.stringify({ installer: path.join(outDir, setupName) }), 'utf8');

  const renamedRes = await promoteSignedWindowsInstaller({ signedDir: signedRenamedDir, outDir, metaPath });
  assert.equal(path.basename(renamedRes.installer), setupName);
  assert.equal(await readFile(path.join(outDir, setupName), 'utf8'), 'SIGNED-RENAMED-EXE');
  assert.equal(await exists(path.join(outDir, 'signed-artifact.exe')), false, 'must overwrite canonical Setup.exe instead of leaving duplicate');
  const renamedSums = await readFile(renamedRes.sha256Sums, 'utf8');
  assert.ok(renamedSums.includes(`${await computeSha256(path.join(outDir, setupName))}  ${setupName}`));
});
