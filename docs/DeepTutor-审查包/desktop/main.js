// DeepTutor desktop shell.
//
// Boot sequence:
//   1. show a local splash immediately (no white screen, no browser chrome)
//   2. make sure the local service is running (silent-start.cmd, hidden)
//   3. stream real warm-up progress from /api/warmup into the splash
//   4. when the warm-up reports ready AND the frontend answers, swap the same
//      window over to the app — the animation ends exactly when the app can be
//      used, so the first click is never met with a frozen UI.

const { app, BrowserWindow, Menu, ipcMain, shell } = require('electron');
const { spawn } = require('child_process');
const http = require('http');
const path = require('path');

const HOME = path.resolve(__dirname, '..');
const HOST = '127.0.0.1';
const BACKEND_PORT = 8001;
const FRONTEND_PORT = 3782;
const BACKEND = `http://${HOST}:${BACKEND_PORT}`;
const FRONTEND = `http://${HOST}:${FRONTEND_PORT}`;

const SPLASH_SIZE = { width: 520, height: 400 };
const APP_SIZE = { width: 1280, height: 860 };

const fs = require('fs');

function logLine(message) {
  try {
    const dir = path.join(HOME, 'data');
    fs.mkdirSync(dir, { recursive: true });
    fs.appendFileSync(path.join(dir, 'electron.log'), `[${new Date().toISOString()}] ${message}
`);
  } catch {
    /* logging must never break the shell */
  }
}

let win = null;
let spawning = false;
let navigated = false;
let pollTimer = null;
let splashShownAt = 0;
const MIN_SPLASH_MS = 1200; // no flicker when everything is already warm

/** GET a local JSON endpoint; resolves null when it is not reachable yet. */
function getJson(url, timeout = 900) {
  return new Promise((resolve) => {
    const req = http.get(url, { timeout }, (res) => {
      let body = '';
      res.setEncoding('utf8');
      res.on('data', (chunk) => { body += chunk; });
      res.on('end', () => {
        try {
          resolve(JSON.parse(body));
        } catch {
          resolve(null);
        }
      });
    });
    req.on('timeout', () => { req.destroy(); resolve(null); });
    req.on('error', () => resolve(null));
  });
}

function portOpen(port, timeout = 400) {
  return new Promise((resolve) => {
    const socket = new (require('net').Socket)();
    const finish = (ok) => { socket.destroy(); resolve(ok); };
    socket.setTimeout(timeout);
    socket.once('connect', () => finish(true));
    socket.once('timeout', () => finish(false));
    socket.once('error', () => finish(false));
    socket.connect(port, HOST);
  });
}

function startService() {
  if (spawning) return;
  spawning = true;
  // silent-start.cmd starts the launcher detached and exits; keep it invisible.
  const child = spawn('cmd', ['/c', path.join(HOME, 'silent-start.cmd')], {
    cwd: HOME,
    detached: true,
    stdio: 'ignore',
    windowsHide: true,
  });
  child.unref();
}

function send(payload) {
  if (win && !win.isDestroyed()) win.webContents.send('boot-progress', payload);
}

async function enterApp() {
  if (navigated || !win || win.isDestroyed()) return;
  navigated = true;
  // Keep the animation coherent: never flash the splash for a few frames.
  const elapsed = Date.now() - splashShownAt;
  const wait = Math.max(320, MIN_SPLASH_MS - elapsed);
  send({ stage: '准备完成，正在进入…', progress: 100, done: true });
  await new Promise((resolve) => setTimeout(resolve, wait));
  logLine(`entering app -> ${FRONTEND}/chat`);
  win.setContentSize(APP_SIZE.width, APP_SIZE.height);
  win.center();
  win.loadURL(`${FRONTEND}/chat`);
}

async function tick() {
  if (!win || win.isDestroyed()) return;

  const frontendUp = await portOpen(FRONTEND_PORT);
  const state = await getJson(`${BACKEND}/api/warmup`);

  if (state === null) {
    send({
      stage: spawning ? '正在启动本地服务…' : '正在启动本地服务…',
      progress: 4,
      indeterminate: true,
      frontendReady: frontendUp,
    });
    if (!spawning) startService();
    return;
  }

  const progress = typeof state.progress === 'number' ? state.progress : 6;
  send({
    stage: state.stage || '正在准备…',
    progress,
    status: state.status,
    error: state.error || '',
    frontendReady: frontendUp,
  });

  if (state.status === 'ready' && frontendUp) {
    await enterApp();
    return;
  }
  if ((state.status === 'skipped' || state.status === 'error') && frontendUp) {
    await enterApp();
  }
}

function startPolling() {
  if (pollTimer) clearInterval(pollTimer);
  pollTimer = setInterval(() => { tick().catch(() => {}); }, 600);
  tick().catch(() => {});
}

function createWindow() {
  win = new BrowserWindow({
    ...SPLASH_SIZE,
    show: false,
    resizable: false,
    backgroundColor: '#0e1116',
    icon: path.join(HOME, 'deeptutor-v3.ico'),
    title: 'DeepTutor',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });

  splashShownAt = Date.now();
  win.webContents.on('did-fail-load', (_event, code, description, url) => {
    logLine(`did-fail-load ${code} ${description} ${url}`);
  });
  win.webContents.on('render-process-gone', (_event, details) => {
    logLine(`render-process-gone ${JSON.stringify(details)}`);
  });
  // Show only after the splash document has finished loading: `ready-to-show`
  // can fire before the first frame is painted, which shows up as a black
  // rectangle on some GPUs (exactly the flash the user reported).
  win.webContents.once('did-finish-load', () => {
    if (!win || win.isDestroyed()) return;
    logLine('splash did-finish-load, showing window');
    win.show();
  });
  // Fallback: if ready-to-show never fires (compositor quirk), still show up so
  // the user is not left staring at nothing.
  const showTimer = setTimeout(() => {
    if (win && !win.isDestroyed() && !win.isVisible()) {
      logLine('splash shown by timeout');
      win.show();
    }
  }, 4000);
  win.once('closed', () => clearTimeout(showTimer));
  logLine('loading splash.html');
  win.loadFile(path.join(__dirname, 'splash.html'));

  // External links open in the system browser, not inside the shell.
  win.webContents.setWindowOpenHandler(({ url }) => {
    shell.openExternal(url);
    return { action: 'deny' };
  });
  win.webContents.on('will-navigate', (event, url) => {
    if (url.startsWith(BACKEND) || url.startsWith(FRONTEND) || url.startsWith('file://')) return;
    event.preventDefault();
    shell.openExternal(url);
  });

  // Once the app is loaded, make the window a normal resizable app window.
  win.webContents.on('did-finish-load', () => {
    const url = win.webContents.getURL();
    if (url.startsWith(FRONTEND)) {
      win.setResizable(true);
      win.setMinimumSize(960, 640);
    }
  });
}

ipcMain.handle('boot:ready', () => navigated);

const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on('second-instance', () => {
    if (win) {
      if (win.isMinimized()) win.restore();
      win.focus();
    }
  });

  app.whenReady().then(() => {
    logLine('app ready');
    Menu.setApplicationMenu(null);
    createWindow();
    startPolling();
  });

  app.on('window-all-closed', () => app.quit());
  app.on('before-quit', () => { if (pollTimer) clearInterval(pollTimer); });
}
