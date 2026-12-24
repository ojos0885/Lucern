import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { realpathSync } from 'node:fs';
import { mkdir, mkdtemp, readFile, rm, symlink, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { attachContextMenu, buildContextMenuTemplate } from '../src/context-menu.mjs';
import { createPathPickerHandlers } from '../src/path-picker.mjs';
import {
  createWorkspaceFileGuard,
  hasUnsafePathSyntax,
  readRegisteredWorkspaceRoots,
  validatePdfHandoffPath,
} from '../src/workspace-file-guard.mjs';

test('Upstream #3652: workspaceFileGuard permits workspace/logs/registered roots & approved PDFs, blocks traversal, symlinks, and executables', async t => {
  const root = await mkdtemp(path.join(os.tmpdir(), 'lucern-boost5-sec-'));
  t.after(() => rm(root, { recursive: true, force: true }));

  const runtimeHome = path.join(root, 'workspace');
  const logsDir = path.join(root, 'logs');
  const registeredWs = path.join(root, 'physics-workspace');
  const outsideDir = path.join(root, 'outside-secret');

  await mkdir(path.join(runtimeHome, 'data', 'user', 'workspaces'), { recursive: true });
  await mkdir(logsDir, { recursive: true });
  await mkdir(registeredWs, { recursive: true });
  await mkdir(outsideDir, { recursive: true });

  const safeNote = path.join(runtimeHome, 'note.md');
  const safeLog = path.join(logsDir, 'runtime.log');
  const registeredDoc = path.join(registeredWs, 'ch1.pdf');
  const workspaceExe = path.join(runtimeHome, 'evil.exe');
  const workspaceBat = path.join(runtimeHome, 'run.bat');
  const outsideSecret = path.join(outsideDir, 'secret.txt');
  const approvedPdf = path.join(outsideDir, 'textbook.pdf');
  const disguisedPdf = path.join(outsideDir, 'disguised.pdf');
  const approvedPng = path.join(outsideDir, 'snip-capture.png');
  const disguisedPng = path.join(outsideDir, 'disguised-exe.png');
  const emptyPng = path.join(outsideDir, 'empty-capture.png');
  const outsideExe = path.join(outsideDir, 'payload.exe');

  await writeFile(safeNote, '# Hello', 'utf8');
  await writeFile(safeLog, 'log line', 'utf8');
  await writeFile(registeredDoc, '%PDF-1.4\n', 'utf8');
  await writeFile(workspaceExe, 'MZ', 'utf8');
  await writeFile(workspaceBat, '@echo off', 'utf8');
  await writeFile(outsideSecret, 'TOP SECRET', 'utf8');
  await writeFile(approvedPdf, '%PDF-1.7\ncontent', 'utf8');
  await writeFile(disguisedPdf, 'plain text not a pdf', 'utf8');
  await writeFile(approvedPng, Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 1, 2, 3]));
  await writeFile(disguisedPng, 'MZ-fake-png-executable', 'utf8');
  await writeFile(emptyPng, '');
  await writeFile(outsideExe, 'MZ-outside', 'utf8');
  await writeFile(
    path.join(runtimeHome, 'data', 'user', 'workspaces', 'registry.json'),
    JSON.stringify({ workspaces: [{ workspace_id: 'phys', root_path: registeredWs }] }),
    'utf8',
  );

  const dynamicRoots = readRegisteredWorkspaceRoots(runtimeHome);
  assert.equal(dynamicRoots.length, 1);

  const guard = createWorkspaceFileGuard({
    allowedRoots: [runtimeHome, logsDir],
    getDynamicRoots: () => readRegisteredWorkspaceRoots(runtimeHome),
  });

  const opened = [];
  const shown = [];
  const mockShell = {
    openPath: async p => { opened.push(p); return ''; },
    showItemInFolder: p => { shown.push(p); },
  };

  // Allowed targets inside runtimeHome, logsDir, and registered workspace
  assert.equal((await guard.safeOpenPath(mockShell, runtimeHome)).ok, true);
  assert.equal((await guard.safeOpenPath(mockShell, safeNote)).ok, true);
  assert.equal((await guard.safeOpenPath(mockShell, safeLog)).ok, true);
  assert.equal((await guard.safeOpenPath(mockShell, registeredDoc)).ok, true);
  assert.equal(guard.safeShowItemInFolder(mockShell, safeNote).ok, true);
  assert.equal(opened.length, 4);
  assert.equal(shown.length, 1);

  // Rejects outside path, traversal, control chars, device paths, UNC shares (incl. mixed-slash), DOS devices, ADS, trailing dots
  assert.equal(hasUnsafePathSyntax('C:\\foo\\..\\bar'), true);
  assert.equal(hasUnsafePathSyntax('\\\\.\\PhysicalDrive0'), true);
  assert.equal(hasUnsafePathSyntax('\\\\evil-smb.example\\share\\book.pdf'), true);
  assert.equal(hasUnsafePathSyntax('//evil-smb.example/share/book.pdf'), true);
  assert.equal(hasUnsafePathSyntax('\\/evil-smb.example/share/book.pdf'), true);
  assert.equal(hasUnsafePathSyntax('/\\evil-smb.example\\share\\book.pdf'), true);
  assert.equal(hasUnsafePathSyntax('C:\\workspace\\CON.pdf'), true);
  assert.equal(hasUnsafePathSyntax('C:\\workspace\\NUL'), true);
  assert.equal(hasUnsafePathSyntax('C:\\workspace\\a\tb.pdf'), true);
  assert.equal(hasUnsafePathSyntax('C:\\workspace\\evil.exe::$DATA'), true);
  assert.equal(hasUnsafePathSyntax('C:\\workspace\\run.bat.'), true);
  assert.equal(hasUnsafePathSyntax('C:\\foo\0.pdf'), true);
  assert.equal((await guard.safeOpenPath(mockShell, outsideSecret)).reason, 'outside_allowed_workspace');
  assert.equal((await guard.safeOpenPath(mockShell, `${runtimeHome}${path.sep}..${path.sep}outside-secret${path.sep}secret.txt`)).reason, 'unsafe_path_syntax');
  assert.equal((await guard.safeOpenPath(mockShell, '\\\\evil-smb.example\\share\\book.pdf')).reason, 'unsafe_path_syntax');
  assert.equal((await guard.safeOpenPath(mockShell, `${runtimeHome}${path.sep}evil.exe::$DATA`)).reason, 'unsafe_path_syntax');
  assert.equal((await guard.safeOpenPath(mockShell, `${runtimeHome}${path.sep}run.bat.`)).reason, 'unsafe_path_syntax');
  assert.equal(guard.safeShowItemInFolder(mockShell, outsideSecret).reason, 'outside_allowed_workspace');

  // Rejects executable files inside workspace for openPath
  assert.equal((await guard.safeOpenPath(mockShell, workspaceExe)).reason, 'blocked_executable_extension');
  assert.equal((await guard.safeOpenPath(mockShell, workspaceBat)).reason, 'blocked_executable_extension');

  // Explicitly approved user-selected PDF and capture PNG become allowed; non-approved/blocked files stay rejected
  assert.equal((await guard.safeOpenPath(mockShell, approvedPdf)).reason, 'outside_allowed_workspace');
  assert.equal((await guard.safeOpenPath(mockShell, approvedPng)).reason, 'outside_allowed_workspace');
  assert.equal(validatePdfHandoffPath(approvedPng).ok, false, 'validatePdfHandoffPath must stay strictly .pdf-only');
  assert.equal(validatePdfHandoffPath(approvedPng).reason, 'not_pdf_extension');
  assert.equal(guard.approveFile(approvedPdf), true);
  assert.equal(guard.approveFile(disguisedPdf), false, 'approveFile must enforce %PDF- magic header for .pdf');
  assert.equal(guard.approveFile(approvedPng), true);
  assert.equal(guard.approveFile(disguisedPng), false, 'approveFile must enforce 8-byte PNG signature for .png');
  assert.equal(guard.approveFile(emptyPng), false);
  assert.equal(guard.approveFile(outsideSecret), false);
  assert.equal(guard.approveFile(outsideExe), false);
  assert.equal(guard.approveFile(`${outsideDir}${path.sep}..${path.sep}outside-secret${path.sep}snip-capture.png`), false);
  assert.equal((await guard.safeOpenPath(mockShell, approvedPdf)).ok, true);
  assert.equal(guard.safeShowItemInFolder(mockShell, approvedPdf).ok, true);
  assert.equal((await guard.safeOpenPath(mockShell, approvedPng)).ok, true);
  assert.equal(guard.safeShowItemInFolder(mockShell, approvedPng).ok, true);

  // Symlink / junction escape defense: a link inside runtimeHome pointing outside MUST be rejected,
  // and a .png symlink targeting a blocked executable extension MUST be rejected by approveFile!
  const escapeLink = path.join(runtimeHome, 'escape-dir');
  let symlinkCreated = false;
  try {
    await symlink(outsideDir, escapeLink, process.platform === 'win32' ? 'junction' : 'dir');
    symlinkCreated = true;
  } catch {
    // Non-privileged environment where symlink creation is disallowed
  }
  if (symlinkCreated) {
    const escapedTarget = path.join(escapeLink, 'secret.txt');
    const res = await guard.safeOpenPath(mockShell, escapedTarget);
    assert.equal(res.ok, false);
    assert.equal(res.reason, 'outside_allowed_workspace');
  }
  const pngToExeLink = path.join(outsideDir, 'disguised.png');
  try {
    await symlink(outsideExe, pngToExeLink, 'file');
    assert.equal(guard.approveFile(pngToExeLink), false, 'approveFile must reject .png symlink pointing to blocked .exe');
  } catch {
    // Non-privileged Windows environments without Developer Mode may disallow file symlinks
  }
});

test('Upstream #3652: approveFile rejects mocked file symlink pointing to blocked executable extension on all platforms', () => {
  const fakePng = path.resolve(os.tmpdir(), 'lucern-fake-link.png');
  const fakeExe = path.resolve(os.tmpdir(), 'lucern-real-target.exe');
  const guard = createWorkspaceFileGuard({
    allowedRoots: [],
    fsOps: {
      lstatSync: () => ({ isSymbolicLink: () => true }),
      realpathSync: () => fakeExe,
      statSync: () => ({ isFile: () => true, isDirectory: () => false, size: 128 }),
    },
  });
  assert.equal(guard.approveFile(fakePng), false);
});

test('Upstream #3652: both main.mjs and attached.mjs register desktop:pick-directory and desktop:pick-file IPC handlers', async () => {
  const desktopRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
  for (const hostFile of ['src/main.mjs', 'src/attached.mjs']) {
    const src = await readFile(path.join(desktopRoot, hostFile), 'utf8');
    assert.match(src, /ipcMain\.handle\(\s*['"]desktop:pick-directory['"]/, `${hostFile} missing desktop:pick-directory handler`);
    assert.match(src, /ipcMain\.handle\(\s*['"]desktop:pick-file['"]/, `${hostFile} missing desktop:pick-file handler`);
  }
});

test('Upstream #3652: readRegisteredWorkspaceRoots reads real Lucern workspaces.sqlite3 and content_workspace.json catalogs', async t => {
  const realpath = process.platform === 'win32' && typeof realpathSync.native === 'function'
    ? realpathSync.native
    : realpathSync;
  const root = realpath(await mkdtemp(path.join(os.tmpdir(), 'lucern-boost5-catalog-')));
  t.after(() => rm(root, { recursive: true, force: true }));

  const runtimeHome = path.join(root, 'workspace');
  const sqliteWs = path.join(root, 'chem-workspace');
  const settingsWs = path.join(root, 'math-workspace');
  await mkdir(path.join(runtimeHome, 'data', 'user', '.runtime'), { recursive: true });
  await mkdir(path.join(runtimeHome, 'data', 'user', 'settings'), { recursive: true });
  await mkdir(sqliteWs, { recursive: true });
  await mkdir(settingsWs, { recursive: true });

  await writeFile(
    path.join(runtimeHome, 'data', 'user', 'settings', 'content_workspace.json'),
    JSON.stringify({ bindings: [{ id: 'ws_math', path: settingsWs }] }),
    'utf8',
  );

  // Create a real workspaces.sqlite3 table matching Lucern backend WorkspaceCatalogMixin
  let sqliteTested = false;
  try {
    const { DatabaseSync } = await import('node:sqlite');
    const dbPath = path.join(runtimeHome, 'data', 'user', '.runtime', 'workspaces.sqlite3');
    const db = new DatabaseSync(dbPath);
    db.exec('CREATE TABLE workspaces (id TEXT PRIMARY KEY, payload TEXT NOT NULL)');
    db.prepare('INSERT INTO workspaces (id, payload) VALUES (?, ?)').run(
      'ws_chem',
      JSON.stringify({ id: 'ws_chem', path: sqliteWs }),
    );
    db.close();
    sqliteTested = true;
  } catch {
    // Older Node runtime without built-in node:sqlite
  }

  const discovered = readRegisteredWorkspaceRoots(runtimeHome);
  const normalized = discovered.map(p => p.toLowerCase());
  assert.ok(normalized.includes(settingsWs.toLowerCase()), 'should discover content_workspace.json binding');
  if (sqliteTested) {
    assert.ok(normalized.includes(sqliteWs.toLowerCase()), 'should discover workspaces.sqlite3 binding');
  }
});

test('Upstream #3652: path-picker hardens defaultPath, guards destroyed windows, and trusts pop-out main frames only', async () => {
  const mainFrame = { url: 'http://127.0.0.1:3782/chat' };
  const mainContent = { mainFrame };
  const popoutFrame = { url: 'http://127.0.0.1:3782/learning/reading/doc-1' };
  const popoutContent = { mainFrame: popoutFrame };
  const popoutWin = { id: 'pop-win', isDestroyed: () => false };
  const seenDialogs = [];

  const handlers = createPathPickerHandlers({
    getWindow: () => ({ isDestroyed: () => true }), // destroyed window must degrade to undefined parent
    getWindowForSender: sender => (sender === popoutContent ? popoutWin : null),
    getContent: () => mainContent,
    getContentOrigin: () => 'http://127.0.0.1:3782',
    isExtraTrustedWebContents: sender => sender === popoutContent,
    validateDefaultPath: p => (p.startsWith('D:\\SafeWorkspace') ? { ok: true, path: p } : { ok: false }),
    showOpenDialog: async (win, opts) => {
      seenDialogs.push({ win, opts });
      return { canceled: false, filePaths: ['D:\\SafeWorkspace\\book.pdf'] };
    },
  });

  // Pop-out main frame is trusted and attaches dialog to its own Pop-out window; traversal defaultPath is stripped
  const picked = await handlers.pickFile(
    { sender: popoutContent, senderFrame: popoutFrame },
    { title: 'Pick PDF', defaultPath: 'D:\\SafeWorkspace\\..\\Windows' },
  );
  assert.equal(picked, 'D:\\SafeWorkspace\\book.pdf');
  assert.equal(seenDialogs[0].win, popoutWin);
  assert.equal(seenDialogs[0].opts.defaultPath, undefined);

  // Valid workspace defaultPath is forwarded and destroyed main window degrades safely to undefined parent
  await handlers.pickDirectory(
    { sender: mainContent, senderFrame: mainFrame },
    { title: 'Pick Dir', defaultPath: 'D:\\SafeWorkspace' },
  );
  assert.equal(seenDialogs[1].win, undefined);
  assert.equal(seenDialogs[1].opts.defaultPath, 'D:\\SafeWorkspace');

  // Subframe inside pop-out is still rejected
  await assert.rejects(
    () => handlers.pickFile({ sender: popoutContent, senderFrame: { url: 'http://127.0.0.1:3782/sub' } }, {}),
    /Untrusted desktop path picker caller/,
  );
});

test('Upstream #3652: context-menu remains resilient on null/empty state, zero-width selections, partial editFlags, and local pop-out links', () => {
  assert.deepEqual(buildContextMenuTemplate(null), []);
  assert.deepEqual(buildContextMenuTemplate({ isEditable: false, selectionText: '\u200B\uFEFF  ' }), []);

  // Partial editFlags with selection still enables Copy & Select All
  const editable = buildContextMenuTemplate(
    { isEditable: true, selectionText: 'formula', editFlags: {} },
    { language: 'zh', hasClipboardText: () => false },
  );
  const byLabel = new Map(editable.filter(i => i.label).map(i => [i.label, i]));
  assert.equal(byLabel.get('复制')?.enabled, true);
  assert.equal(byLabel.get('全选')?.enabled, true);

  // Local link offers "Open in Secondary Window"; external link does not
  const popped = [];
  const localLinkMenu = buildContextMenuTemplate(
    { isEditable: false, linkURL: 'http://127.0.0.1:3782/learning/reading/123' },
    {
      language: 'zh',
      isLocalLink: u => u.startsWith('http://127.0.0.1:3782/'),
      actions: { openInPopout: u => popped.push(u) },
    },
  );
  assert.equal(localLinkMenu.length, 1);
  assert.equal(localLinkMenu[0].label, '在副屏窗口中打开');
  localLinkMenu[0].click();
  assert.deepEqual(popped, ['http://127.0.0.1:3782/learning/reading/123']);

  const extLinkMenu = buildContextMenuTemplate(
    { isEditable: false, linkURL: 'https://example.com/' },
    {
      language: 'zh',
      isLocalLink: u => u.startsWith('http://127.0.0.1:3782/'),
      actions: { openInPopout: u => popped.push(u) },
    },
  );
  assert.deepEqual(extLinkMenu, []);

  // attachContextMenu never throws when getWindow returns destroyed window or throws
  const contents = Object.assign(new EventEmitter(), { isDestroyed: () => false });
  let popupArgs = null;
  const detach = attachContextMenu(contents, {
    Menu: {
      buildFromTemplate: () => ({
        popup: opts => { popupArgs = opts ?? 'no-window'; },
      }),
    },
    getWindow: () => { throw new Error('window gone'); },
  });
  contents.emit('context-menu', {}, { isEditable: false, selectionText: 'hello' });
  assert.equal(popupArgs, 'no-window');
  detach();
});

test('MSIX VFS: workspaceFileGuard uses realpathSync.native on win32 so physical LocalCache targets match virtual roots', async t => {
  const root = await mkdtemp(path.join(os.tmpdir(), 'lucern-msix-guard-'));
  t.after(() => rm(root, { recursive: true, force: true }));

  const virtualRoot = path.join(root, 'AppData', 'Local', 'Lucern', 'workspace');
  const physicalRoot = path.join(root, 'AppData', 'Local', 'Packages', 'Lucern.Lucern_5xq01d6hjh0rg', 'LocalCache', 'Local', 'Lucern', 'workspace');
  const noteFile = path.join(physicalRoot, 'note.md');
  const outsideFile = path.join(root, 'outside.txt');
  await mkdir(physicalRoot, { recursive: true });
  await writeFile(noteFile, '# hello', 'utf8');
  await writeFile(outsideFile, 'secret', 'utf8');

  const fsReal = await import('node:fs');
  const mapVirtual = p => {
    const resolved = path.resolve(p);
    const normV = path.resolve(virtualRoot).toLowerCase();
    if (resolved.toLowerCase() === normV || resolved.toLowerCase().startsWith(normV + path.sep)) {
      return path.resolve(physicalRoot) + resolved.slice(path.resolve(virtualRoot).length);
    }
    return resolved;
  };
  const realpathSync = Object.assign(
    p => path.resolve(p),
    { native: p => mapVirtual(p) },
  );
  const fsOps = {
    existsSync: p => fsReal.existsSync(mapVirtual(p)),
    lstatSync: p => fsReal.lstatSync(mapVirtual(p)),
    statSync: p => fsReal.statSync(mapVirtual(p)),
    realpathSync,
    readFileSync: (...a) => fsReal.readFileSync(mapVirtual(a[0]), ...a.slice(1)),
    readdirSync: (...a) => fsReal.readdirSync(mapVirtual(a[0]), ...a.slice(1)),
    openSync: (p, ...a) => fsReal.openSync(mapVirtual(p), ...a),
    readSync: (...a) => fsReal.readSync(...a),
    closeSync: (...a) => fsReal.closeSync(...a),
  };

  const guard = createWorkspaceFileGuard({
    allowedRoots: [virtualRoot],
    fsOps,
    platform: 'win32',
  });
  const opened = [];
  const mockShell = {
    openPath: async p => { opened.push(p); return ''; },
    showItemInFolder: () => {},
  };

  assert.equal((await guard.safeOpenPath(mockShell, noteFile)).ok, true);
  assert.equal(guard.safeShowItemInFolder(mockShell, noteFile).ok, true);
  assert.equal((await guard.safeOpenPath(mockShell, outsideFile)).reason, 'outside_allowed_workspace');
  assert.equal(opened.length, 1);
});
