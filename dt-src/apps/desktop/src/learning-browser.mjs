import { BrowserWindow, WebContentsView, ipcMain, session, app } from 'electron';
import { readFileSync, writeFileSync, renameSync, mkdirSync } from 'node:fs';
import { createHash } from 'node:crypto';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { captureVideoAudio } from './learning-audio.mjs';
import { discardResponse, resetConnectionsOnResume, runPressureCleanup } from './response-cleanup.mjs';
import { createAutoBoardWatcher, rgbaOrBgraToGray } from './learning-board-watcher.mjs';
import { applyFocusMode } from './learning-focus-css.mjs';
import { CrashLoopBreaker } from './crash-breaker.mjs';
import {
  DOMESTIC_DIRECT_BYPASS_RULES,
  cleanBrowserInputUrl,
  clipBounds,
  clipCaptureRect,
  isBlockedShortsUrl,
  isDomesticLearningUrl,
  isP2pMcdnUrl,
  isSsoAuthLikeUrl,
  learningSite,
  matchCampusIntranetSite,
  normalizeCampusIntranetOrigin,
  normalizeTrustedSiteHost,
  publicRequest,
  committedVideo,
} from './learning-browser-policy.mjs';

const GUEST_PRELOAD_PATH = fileURLToPath(new URL('./learning-guest-preload.cjs', import.meta.url));
const MAX_TRUSTED_SITES = 50;
const MAX_TELEMETRY_BYTES = 8192;
const EPHEMERAL_AUTH_TTL_MS = 180_000;
const EPHEMERAL_AUTH_MAX_HOPS = 6;

const RETENTION_BY_GUARD_LEVEL = {
  NORMAL: 10 * 60_000,   // C5: 10 minutes hot retention on NORMAL
  PRESSURE: 60_000,      // C5: 60 seconds on PRESSURE
  CRITICAL: 15_000,      // C5: 15 seconds on CRITICAL + clearCache
  SUSPENDED: 60_000,
};

function cleanChromeUserAgent(rawUa) {
  // Defensively strip legacy Electron/Lucern/TARN tokens so Bilibili/MOOC handshakes see standard Chromium UA.
  return String(rawUa || '')
    .replace(/\s(?:Electron|Lucern|lucern|TARN|tarn|OpenDeepTutor|open-deeptutor)\/[^\s]+/g, '')
    .replace(/\s{2,}/g, ' ')
    .trim();
}

// Main-frame transport, proxy, DNS, and TLS stall failures for which a refreshed route can recover.
const transientErrors = new Set([
  -7, -21, -100, -101, -102, -105, -106, -107, -109, -111, -113, -118, -127, -130, -320, -324, -336,
]);

// Cross-frame probe script: traverses document + open shadow roots to score visible <video> elements.
function probePrimaryVideo(withElement = false) {
  const seen = new Set();
  const videos = [];
  const walk = (root) => {
    if (!root || seen.has(root)) return;
    seen.add(root);
    const list = root.querySelectorAll ? root.querySelectorAll('video') : [];
    for (let i = 0; i < list.length; i += 1) videos.push(list[i]);
    const all = root.querySelectorAll ? root.querySelectorAll('*') : [];
    for (let i = 0; i < all.length && seen.size < 200; i += 1) {
      if (all[i] && all[i].shadowRoot) walk(all[i].shadowRoot);
    }
  };
  walk(document);
  const vw = window.innerWidth || 1;
  const vh = window.innerHeight || 1;
  let best = null;
  for (let i = 0; i < videos.length; i += 1) {
    const v = videos[i];
    const r = v.getBoundingClientRect();
    if (!r || r.width < 120 || r.height < 90) continue;
    const cs = getComputedStyle(v);
    if (cs.visibility === 'hidden' || cs.display === 'none' || cs.opacity === '0') continue;
    const ix = Math.max(0, Math.min(vw, r.right) - Math.max(0, r.left));
    const iy = Math.max(0, Math.min(vh, r.bottom) - Math.max(0, r.top));
    const area = r.width * r.height;
    const inViewportRatio = area > 0 ? (ix * iy) / area : 0;
    const duration = Number(v.duration) || 0;
    const score =
      inViewportRatio * 120 +
      (Math.min(area, 1920 * 1080) / 10000) * 3 +
      (!v.paused ? 500 : 0) +
      (v.readyState >= 2 ? 120 : 0) +
      (duration > 60 ? 80 : 0) +
      (v.muted ? -60 : 40);
    if (!best || score > best.score) {
      let cx = r.left, cy = r.top, cw = r.width, ch = r.height;
      if (v.videoWidth > 0 && v.videoHeight > 0 && cw > 0 && ch > 0) {
        const videoAspect = v.videoWidth / v.videoHeight;
        const boxAspect = cw / ch;
        if (Math.abs(videoAspect - boxAspect) > 0.03) {
          if (boxAspect > videoAspect) {
            const realW = ch * videoAspect;
            cx += (cw - realW) / 2;
            cw = realW;
          } else {
            const realH = cw / videoAspect;
            cy += (ch - realH) / 2;
            ch = realH;
          }
        }
      }
      best = {
        index: i,
        score,
        playing: !v.paused,
        currentTime: Number.isFinite(v.currentTime) ? v.currentTime : null,
        duration,
        playbackRate: Number(v.playbackRate) || 1,
        readyState: Number(v.readyState) || 0,
        rect: { x: cx, y: cy, width: cw, height: ch },
      };
    }
  }
  const biliSub = Array.from(document.querySelectorAll('.bpx-player-subtitle-panel-text')).map(n => n.textContent?.trim() || '').filter(Boolean).join(' ');
  const ytSub = Array.from(document.querySelectorAll('.ytp-caption-segment')).map(n => n.textContent?.trim() || '').filter(Boolean).join(' ');
  const genericSub = Array.from(document.querySelectorAll('.vjs-text-track-display, .ux-video-subtitle, [class*="subtitle-text"]')).map(n => n.textContent?.trim() || '').filter(Boolean).join(' ');
  let trackCue = '';
  if (best && videos[best.index] && videos[best.index].textTracks) {
    const tracks = videos[best.index].textTracks;
    for (let i = 0; i < tracks.length; i += 1) {
      const cues = tracks[i]?.activeCues;
      if (cues && cues.length) {
        trackCue = Array.from(cues).map(c => String(c.text || '').trim()).filter(Boolean).join(' ');
        if (trackCue) break;
      }
    }
  }
  return {
    best,
    ...(withElement && best ? { element: videos[best.index] } : {}),
    subtitleText: (biliSub || ytSub || trackCue || genericSub || '').slice(0, 360),
    scrollY: Number(window.scrollY) || 0,
  };
}

const FRAME_VIDEO_PROBE_SCRIPT = '(' + probePrimaryVideo.toString() + ')()';

// This whole function runs in one frame. Never reacquire a different <video>
// for verification, even when the primary video is inside a shadow root.
export function seekPrimaryVideo(probe, seconds, relative, waitMs) {
  const video = probe(true)?.element;
  if (!video) return Promise.resolve({ ok: false, reason: 'not_ready' });
  const page = location.href;
  let source = video.currentSrc;
  let applied = false, accepted = false, finished = false, timer, check;
  const current = () => video.isConnected && location.href === page &&
    (!source || video.currentSrc === source) && probe(true)?.element === video;
  const measured = () => Number.isFinite(video.currentTime) ? video.currentTime : undefined;
  return new Promise((resolve) => {
    const finish = (reason) => {
      if (finished) return;
      finished = true;
      clearTimeout(timer);
      clearTimeout(check);
      video.removeEventListener('loadedmetadata', apply);
      video.removeEventListener('canplay', apply);
      window.removeEventListener('pagehide', changed);
      resolve({ ok: !reason, ...(reason ? { reason } : {}), seconds: measured() });
    };
    const changed = () => finish('target_changed');
    const apply = () => {
      if (applied || finished) return;
      if (!current()) return changed();
      if (video.readyState < 1 || measured() == null) return;
      applied = true;
      source = video.currentSrc;
      const target = Math.max(0, relative ? measured() + seconds : seconds);
      try {
        video.currentTime = target;
        void video.play?.()?.catch(() => {});
      } catch {
        return finish('not_ready');
      }
      const close = () => measured() != null && Math.abs(measured() - target) <= 1.5;
      accepted = close();
      const verify = () => {
        if (!current()) return changed();
        if (!video.seeking && close()) return finish();
        if (accepted && !close()) return finish('user_scrubbed');
        accepted ||= close();
        check = setTimeout(verify, 80);
      };
      check = setTimeout(verify, 250);
    };
    timer = setTimeout(() => finish(!current() ? 'target_changed' : applied ? 'timeout' : 'not_ready'), waitMs);
    window.addEventListener('pagehide', changed);
    video.addEventListener('loadedmetadata', apply);
    video.addEventListener('canplay', apply);
    apply();
  });
}

export async function seekInView(resolveFrame, isCurrent, seconds, waitMs, relative = false) {
  const deadline = Date.now() + waitMs;
  let timer;
  const changed = { ok: false, reason: 'target_changed' };
  const work = async () => {
    const { frame, probe } = await resolveFrame();
    if (!isCurrent()) return changed;
    if (!frame || !probe?.best || !Number.isFinite(seconds)) return { ok: false, reason: 'not_ready' };
    const remaining = deadline - Date.now();
    if (remaining <= 0) return { ok: false, reason: 'timeout' };
    const script = '(' + seekPrimaryVideo.toString() + ')(' + probePrimaryVideo.toString() +
      ', ' + seconds + ', ' + Boolean(relative) + ', ' + remaining + ')';
    const result = await frame.executeJavaScript(script, true);
    if (!isCurrent() || frame.isDestroyed?.()) return changed;
    if (!result?.ok) return result || { ok: false, reason: 'not_ready' };
    return Number.isFinite(result.seconds) ? result : { ok: false, reason: 'not_ready' };
  };
  try {
    return await Promise.race([work(), new Promise((resolve) => {
      timer = setTimeout(() => resolve(isCurrent() ? { ok: false, reason: 'timeout' } : changed), waitMs + 100);
    })]);
  } catch {
    return isCurrent() ? { ok: false, reason: 'not_ready' } : changed;
  } finally {
    clearTimeout(timer);
  }
}

// The session is shared by windows. Only the most recent installer owns its handler.
const displayHandlers = new WeakMap();

export function createCaptureScope(target) {
  let grant = null;
  let boundSession = null;
  let handler = null;
  function clear() {
    grant = null;
    if (boundSession && displayHandlers.get(boundSession) === handler) {
      displayHandlers.delete(boundSession);
      boundSession.setDisplayMediaRequestHandler(null);
    }
    boundSession = null;
  }
  function consume(request, callback, token) {
    if (grant !== token) return callback({});
    const arm = grant;
    grant = null;
    const { owner, guest, navigationId, visible } = target();
    if (!arm || !visible || Date.now() >= arm.expiresAt ||
        displayHandlers.get(boundSession) !== handler ||
        owner !== arm.owner || owner.isDestroyed() || owner.session !== boundSession ||
        request.frame !== arm.frame || owner.mainFrame !== arm.frame ||
        guest !== arm.guest || guest.isDestroyed() || guest.mainFrame !== arm.video ||
        navigationId !== arm.navigationId) return callback({});
    if (arm.mode === 'loopback') return callback({ video: arm.video, audio: 'loopback' });
    callback({ video: arm.video, audio: arm.video, enableLocalEcho: true });
  }
  function arm(options) {
    clear();
    const { owner, guest, navigationId, visible } = target();
    if (!visible || !owner || owner.isDestroyed() || !guest || guest.isDestroyed() ||
        !owner.mainFrame || !guest.mainFrame || !owner.session?.setDisplayMediaRequestHandler) return null;
    const mode = options?.mode === 'loopback' && options.confirmedLoopback === true ? 'loopback' : 'tab';
    boundSession = owner.session;
    const token = { mode, owner, guest, navigationId, frame: owner.mainFrame, video: guest.mainFrame,
      expiresAt: Date.now() + 5000 };
    grant = token;
    handler = (request, callback) => consume(request, callback, token);
    boundSession.setDisplayMediaRequestHandler(handler);
    displayHandlers.set(boundSession, handler);
    return mode;
  }
  return { arm, clear };
}

const previousMute = new WeakMap();
export function setVisibilityMute(wc, hidden) {
  if (!wc || wc.isDestroyed()) return;
  if (hidden) {
    if (!previousMute.has(wc)) previousMute.set(wc, wc.isAudioMuted());
    wc.setAudioMuted(true);
  } else if (previousMute.has(wc)) {
    wc.setAudioMuted(previousMute.get(wc));
    previousMute.delete(wc);
  }
}

export function sampledSeconds(best) {
  return best?.readyState >= 1 && Number.isFinite(best.currentTime) && best.currentTime >= 0
    ? best.currentTime : undefined;
}

// Electron partitions outlive their windows. Keep their callbacks outside the
// view closure so neither native permissions nor requests pin a retired window.
function activateStudyPolicy(ses, sites) {
  let guard = ses.__learningRequestGuard;
  if (!guard) {
    guard = {};
    const allowedPerms = new Set(['fullscreen', 'mediaKeySystem', 'clipboard-sanitized-write']);
    const permitted = (_wc, permission) => Boolean(guard.active?.sites && allowedPerms.has(permission));
    ses.setPermissionCheckHandler(permitted);
    ses.setPermissionRequestHandler((wc, permission, done) => done(permitted(wc, permission)));
    ses.webRequest.onBeforeRequest({ urls: ['<all_urls>'] }, (details, done) => {
      const current = guard.active?.sites;
      if (!current || isP2pMcdnUrl(details.url)) return done({ cancel: true });
      if (publicRequest(details.url)) return done({ cancel: false });
      // Only explicitly confirmed campus origins. Loopback and metadata stay blocked.
      done({ cancel: !matchCampusIntranetSite(details.url, current) });
    });
    ses.on('will-download', (event) => event.preventDefault());
    ses.__learningRequestGuard = guard;
  }
  guard.active = { sites };
  return guard.active;
}

/** Only the app-owned learning route can operate this sandboxed, account-specific view. */
export function attachLearningBrowser(window, getOwner, { header = 0, onWebContents } = {}) {
  let view, account, rect, shown = false, hiddenSince = 0, suspendTimer, statsTimer, generation = 0, proxyAuth, opening = Promise.resolve();
  let routeKey, requestedURL = '', failedURL = '';
  let resourceGuardLevel = 'NORMAL';
  let editableFocusState = { editable: false, composing: false };
  let ephemeralAuthPass = null; // { allowedHosts: Set<string>, returnOrigin: string, expiresAt: number, remainingHops: number }
  let pendingSsoHost = '';
  let pendingSsoUrl = '';
  let cachedPrimaryFrame = null; // { frame, expiresAt }
  let qrAuthWindow = null;
  let powerSuspended = false;
  let closed = false;
  let lastHideGeneration = 0;
  let routeProbe;
  let statusProbe;
  let restartTimer;
  let sessionPolicy;
  const captureScope = createCaptureScope(() => ({
    owner: getOwner(), guest: view?.webContents, navigationId,
    visible: shown && surfaceVisible && !powerSuspended && !navigating && !window.isDestroyed() &&
      !window.isMinimized() && resourceGuardLevel !== 'SUSPENDED' && onRoute(),
  }));

  const videoBreaker = new CrashLoopBreaker({
    windowMs: 120_000,
    maxFailures: 2,
    backoffsMs: [1500],
    fastExitMs: 0,
    maxConsecutiveFastExits: 0,
  });

  let state = {
    url: '',
    title: '',
    loading: false,
    canGoBack: false,
    canGoForward: false,
    error: '',
    errorDetail: '',
    network: '',
    activeRoute: '',
    activePort: null,
    fallbackActive: false,
    video: null,
    focusMode: true,
    focusAutoFallback: false,
    resourceGuardLevel: 'NORMAL',
    intranetActive: false,
    pendingSsoHost: '',
    pendingSsoUrl: '',
    trustedSites: [],
    campusIntranetSites: [],
    autoBoardEnabled: true,
  };

  let navigationId = 0;
  let boardGeneration = 0;
  let navigating = false;
  let surfaceVisible = false;

  function currentVideo(seconds = 0) {
    const wc = view?.webContents;
    if (!wc || wc.isDestroyed() || failedURL || navigating) return null;
    const video = committedVideo(wc.getURL(), seconds, policyOpts());
    return video && { ...video, lectureKey: video.url, navigationId, boardGeneration };
  }

  function invalidateBoard() {
    boardGeneration++;
    autoBoardWatcher.stop();
    if (state.video) state = { ...state, video: { ...state.video, boardGeneration } };
  }

  function beginNavigation() {
    captureScope.clear();
    navigating = true;
    navigationId++;
    cachedPrimaryFrame = null;
    invalidateBoard();
    state = { ...state, video: null };
  }

  function commitNavigation() {
    captureScope.clear();
    // A new document may have the same URL (reload, history traversal).
    navigationId++;
    navigating = false;
    cachedPrimaryFrame = null;
    const key = currentVideo()?.url || '';
    autoBoardWatcher.resetLecture(key);
  }

  function acceptsBoard(wc, identity) {
    return identity && wc === view?.webContents && !wc.isDestroyed() &&
      identity.navigationId === navigationId && identity.boardGeneration === boardGeneration &&
      shown && surfaceVisible && !window.isDestroyed() && !window.isMinimized() && onRoute() &&
      resourceGuardLevel === 'NORMAL' && state.autoBoardEnabled &&
      currentVideo()?.url === identity.lectureKey;
  }

  const autoBoardWatcher = createAutoBoardWatcher({
    getContext: async () => {
      const wc = view?.webContents;
      const identity = currentVideo();
      const isCurrent = () => acceptsBoard(wc, identity);
      if (!isCurrent()) return null;
      const { probe } = await resolvePrimaryVideoFrame(wc);
      if (!isCurrent()) return null;
      return {
        ...identity, webContents: wc, isCurrent, visible: true, minimized: false,
        playing: Boolean(probe?.best?.playing), resourceGuardLevel,
      };
    },
    captureCoarseGray: async ({ webContents, isCurrent }) => {
      if (!isCurrent()) return null;
      const captured = await webContents.capturePage().catch(() => null);
      if (!isCurrent() || !captured || captured.isEmpty()) return null;
      const small = captured.resize({ width: 96, height: 54 });
      const size = small.getSize();
      const bmp = small.toBitmap();
      return { gray: rgbaOrBgraToGray(bmp, size.width, size.height, { bgra: true }), width: size.width, height: size.height };
    },
    captureFullBoard: ({ webContents, isCurrent }) => captureCleanBoardFrame(webContents, isCurrent),
    onBoardCaptured: (frame) => {
      if (!acceptsBoard(view?.webContents, frame)) return false;
      const { lectureKey, navigationId, boardGeneration } = frame;
      emitEvent({ type: 'auto-board-frame', lectureKey, navigationId, boardGeneration, frame });
      return true;
    },
  });

  const defaults = { focusMode: true };
  let filters = { ...defaults }, reveal = false;
  let trustedSites = [];
  let campusIntranetSites = [];

  const allowShorts = () => reveal || !filters.focusMode;

  function activeEphemeralHosts() {
    if (!ephemeralAuthPass) return [];
    if (Date.now() > ephemeralAuthPass.expiresAt || ephemeralAuthPass.remainingHops <= 0) {
      ephemeralAuthPass = null;
      return [];
    }
    return [...ephemeralAuthPass.allowedHosts];
  }

  function policyOpts() {
    return {
      allowShorts: allowShorts(),
      trustedSites,
      campusIntranetSites,
      ephemeralAuthHosts: activeEphemeralHosts(),
    };
  }

  function preferenceFile() {
    return path.join(app.getPath('userData'), 'learning-focus-' + account + '.json');
  }

  function trustedSitesFile() {
    return path.join(app.getPath('userData'), 'learning-trusted-sites.json');
  }

  function loadTrustedSiteSettings() {
    try {
      const raw = JSON.parse(readFileSync(trustedSitesFile(), 'utf8'));
      const rawTrusted = Array.isArray(raw?.trustedSites) ? raw.trustedSites : [];
      const rawIntranet = Array.isArray(raw?.campusIntranetSites) ? raw.campusIntranetSites : [];
      trustedSites = rawTrusted
        .map((item) => {
          const host = normalizeTrustedSiteHost(typeof item === 'string' ? item : item?.host);
          if (!host) return null;
          const routing = ['auto', 'direct', 'follow'].includes(item?.routing) ? item.routing : 'auto';
          return { host, routing };
        })
        .filter(Boolean)
        .slice(0, MAX_TRUSTED_SITES);
      campusIntranetSites = rawIntranet
        .map((item) => normalizeCampusIntranetOrigin(typeof item === 'string' ? item : item?.origin))
        .filter(Boolean)
        .slice(0, 20);
    } catch {
      trustedSites = [];
      campusIntranetSites = [];
    }
  }

  function saveTrustedSiteSettings() {
    try {
      const file = trustedSitesFile();
      mkdirSync(path.dirname(file), { recursive: true });
      const payload = JSON.stringify({ version: 1, trustedSites, campusIntranetSites }, null, 2);
      writeFileSync(file + '.tmp', payload, 'utf8');
      renameSync(file + '.tmp', file);
    } catch {
      // Ignore disk write issues on read-only environments.
    }
  }

  loadTrustedSiteSettings();

  function emit() {
    const owner = getOwner();
    if (owner && !owner.isDestroyed()) {
      owner.send('learning-browser:state', {
        ...state,
        resourceGuardLevel,
        pendingSsoHost,
        pendingSsoUrl,
        trustedSites,
        campusIntranetSites,
      });
    }
  }

  function emitEvent(payload) {
    const owner = getOwner();
    if (owner && !owner.isDestroyed()) owner.send('learning-browser:event', payload);
  }

  function emitShortcut(payload) {
    const owner = getOwner();
    if (owner && !owner.isDestroyed()) owner.send('learning-browser:shortcut', payload);
  }

  function applyFocus() {
    if (!view || view.webContents.isDestroyed()) return;
    let hostname = '';
    try {
      hostname = new URL(view.webContents.getURL()).hostname;
    } catch {}
    const settings = { focusMode: Boolean(filters.focusMode), reveal: Boolean(reveal), hostname };
    void view.webContents
      .executeJavaScriptInIsolatedWorld(1010, [
        { code: '(' + applyFocusMode.toString() + ')(' + JSON.stringify(settings) + ')' },
      ])
      .then((res) => {
        if (res && res.autoFallback) {
          state = { ...state, focusMode: false, focusAutoFallback: true };
          emit();
          emitEvent({ type: 'focus-auto-fallback', hostname });
        }
      })
      .catch(() => {});
  }

  const ownerURL = () => {
    try {
      return new URL(getOwner()?.getURL());
    } catch {
      return null;
    }
  };

  // Unified route guard: only active on /learning/video-browser or /learning/watching?tab=browser (or ?url=...)
  const onRoute = () => {
    if (closed) return false;
    const u = ownerURL();
    if (!u) return false;
    const p = u.pathname || '';
    if (p === '/learning/video-browser') return true;
    if (p === '/learning/watching') {
      const tab = u.searchParams.get('tab');
      return tab === 'browser' || (u.searchParams.has('url') && tab !== 'library');
    }
    return false;
  };
  const onReadingRoute = () => Boolean(ownerURL()?.pathname?.startsWith('/learning/reading'));

  function trusted(event, { allowReading = false } = {}) {
    const owner = getOwner(), url = ownerURL();
    const routeAllowed = onRoute() || (allowReading && onReadingRoute());
    if (
      !owner ||
      event.sender !== owner ||
      event.senderFrame !== owner.mainFrame ||
      !url ||
      url.protocol !== 'http:' ||
      !['127.0.0.1', 'localhost'].includes(url.hostname) ||
      !routeAllowed
    ) {
      throw new Error('browser_untrusted');
    }
  }

  function runInStudyWorld(code) {
    return view.webContents.executeJavaScriptInIsolatedWorld(1010, [{ code }]);
  }

  async function resolvePrimaryVideoFrame(wc) {
    const now = Date.now();
    if (cachedPrimaryFrame && cachedPrimaryFrame.expiresAt > now) {
      const f = cachedPrimaryFrame.frame;
      if (f && !f.isDestroyed?.()) {
        try {
          const probe = await f.executeJavaScript(FRAME_VIDEO_PROBE_SCRIPT, false);
          if (probe?.best) return { frame: f, probe };
        } catch {}
      }
      cachedPrimaryFrame = null;
    }
    const frames = [];
    try {
      const subtree = wc.mainFrame?.framesInSubtree || [wc.mainFrame];
      for (const f of subtree) {
        if (!f || f.isDestroyed?.()) continue;
        const furl = String(f.url || '');
        if (!furl || furl.startsWith('https:') || furl.startsWith('http:') || furl.startsWith('blob:') || furl === 'about:blank') {
          frames.push(f);
        }
      }
    } catch {
      if (wc.mainFrame) frames.push(wc.mainFrame);
    }
    const results = await Promise.all(
      frames.map(async (f) => {
        try {
          const probe = await f.executeJavaScript(FRAME_VIDEO_PROBE_SCRIPT, false);
          return { frame: f, probe };
        } catch {
          return { frame: f, probe: null };
        }
      }),
    );
    let winner = null;
    for (const item of results) {
      if (!item.probe?.best) continue;
      if (!winner || item.probe.best.score > winner.probe.best.score) {
        winner = item;
      }
    }
    if (winner) {
      cachedPrimaryFrame = { frame: winner.frame, expiresAt: now + 3000 };
      return winner;
    }
    const mainRes = results.find((r) => r.frame === wc.mainFrame) || { frame: wc.mainFrame, probe: null };
    return mainRes;
  }

  async function computeAbsoluteVideoRect(wc, targetFrame, localRect) {
    if (!localRect) return null;
    let x = localRect.x;
    let y = localRect.y;
    let w = localRect.width;
    let h = localRect.height;
    let cur = targetFrame;
    let guard = 0;
    while (cur && cur !== wc.mainFrame && cur.parent && guard < 6) {
      guard += 1;
      const childUrl = cur.url || '';
      const childName = cur.name || '';
      try {
        const offset = await cur.parent.executeJavaScript(
          `(() => {
            const iframes = Array.from(document.querySelectorAll('iframe'));
            const targetUrl = ${JSON.stringify(childUrl)};
            const targetName = ${JSON.stringify(childName)};
            let match = iframes.find(el => (targetName && el.name === targetName) || (targetUrl && el.src && targetUrl.startsWith(el.src.split('#')[0])));
            if (!match) {
              match = iframes.sort((a, b) => {
                const ra = a.getBoundingClientRect();
                const rb = b.getBoundingClientRect();
                return (rb.width * rb.height) - (ra.width * ra.height);
              })[0];
            }
            if (!match) return null;
            const r = match.getBoundingClientRect();
            const cs = getComputedStyle(match);
            const bl = parseFloat(cs.borderLeftWidth) || 0;
            const bt = parseFloat(cs.borderTopWidth) || 0;
            const pl = parseFloat(cs.paddingLeft) || 0;
            const pt = parseFloat(cs.paddingTop) || 0;
            return { x: r.left + bl + pl, y: r.top + bt + pt, vw: window.innerWidth || 0, vh: window.innerHeight || 0 };
          })()`,
          false,
        );
        if (offset) {
          x += offset.x;
          y += offset.y;
        }
      } catch {}
      cur = cur.parent;
    }
    return { x, y, width: w, height: h };
  }

  async function verifiedSeek(wc, seconds, waitMs = 10000, relative = false) {
    const epoch = navigationId;
    const isCurrent = () => wc === view?.webContents && !wc.isDestroyed() && shown &&
      !navigating && epoch === navigationId;
    return seekInView(() => resolvePrimaryVideoFrame(wc), isCurrent, Number(seconds), waitMs, relative);
  }

  function layout() {
    if (!view || window.isDestroyed()) return;
    const box = clipBounds(rect, window.getContentBounds(), getOwner()?.getZoomFactor() || 1, header);
    const visible = !!box && shown && !failedURL && onRoute() && !window.isMinimized();
    if (!visible && surfaceVisible) {
      captureScope.clear();
      invalidateBoard();
      emit();
    }
    surfaceVisible = visible;
    view.setVisible(visible);
    if (visible && !powerSuspended && resourceGuardLevel !== 'SUSPENDED') {
      setVisibilityMute(view.webContents, false);
    }
    if (visible) {
      view.setBounds(box);
      if (!navigating && resourceGuardLevel === 'NORMAL' && autoBoardWatcher.isEnabled()) {
        autoBoardWatcher.start();
      }
    }
  }

  function update(next = {}) {
    if (view && !view.webContents.isDestroyed()) {
      const wc = view.webContents;
      const curUrl = wc.getURL();
      const opts = policyOpts();
      const url = failedURL || learningSite(curUrl, opts) || requestedURL;
      const intranetActive = Boolean(matchCampusIntranetSite(curUrl, campusIntranetSites));
      state = {
        ...state,
        url,
        title: wc.getTitle().slice(0, 160),
        loading: wc.isLoading(),
        canGoBack: wc.navigationHistory.canGoBack(),
        canGoForward: wc.navigationHistory.canGoForward(),
        video: currentVideo(),
        intranetActive,
        ...next,
      };
    } else {
      state = { ...state, ...next };
    }
    layout();
    emit();
  }

  function closeQrWindow() {
    if (qrAuthWindow && !qrAuthWindow.isDestroyed()) {
      try {
        qrAuthWindow.close();
      } catch {}
    }
    qrAuthWindow = null;
  }

  function disposeView() {
    statusProbe?.abort();
    clearTimeout(restartTimer);
    if (sessionPolicy) sessionPolicy.sites = null;
    sessionPolicy = undefined;
    beginNavigation();
    surfaceVisible = false;
    autoBoardWatcher.resetLecture('');
    clearTimeout(statsTimer);
    clearTimeout(suspendTimer);
    cachedPrimaryFrame = null;
    editableFocusState = { editable: false, composing: false };
    ephemeralAuthPass = null;
    pendingSsoHost = '';
    pendingSsoUrl = '';
    closeQrWindow();
    proxyAuth = undefined;
    routeKey = undefined;
    requestedURL = '';
    failedURL = '';
    if (view) {
      const retiring = view;
      try {
        if (!window.isDestroyed()) window.contentView.removeChildView(retiring);
      } catch (error) {
        if (!closed) throw error;
        // The parent may already be gone. Its child still needs closing.
      }
      const contents = retiring.webContents;
      // The native child may already be gone, or close synchronously below.
      view = undefined;
      try {
        if (contents && !contents.isDestroyed()) contents.close();
      } catch (error) {
        if (!closed) {
          view ??= retiring;
          throw error;
        }
        // Retry once outside the native window's close callback. Do not
        // restore a detached child or block the rest of shutdown on it.
        setImmediate(() => {
          try { if (!contents.isDestroyed()) contents.close(); } catch { /* Native teardown. */ }
        });
      }
    }
  }

  const reclaimCache = () => runPressureCleanup(() => session.fromPartition('persist:learning-video-' + account).clearCache());

  function scheduleRetentionDispose() {
    clearTimeout(suspendTimer);
    if (!view || shown) return;
    const limitMs = RETENTION_BY_GUARD_LEVEL[resourceGuardLevel] ?? RETENTION_BY_GUARD_LEVEL.NORMAL;
    const elapsed = hiddenSince > 0 ? Date.now() - hiddenSince : 0;
    const remaining = Math.max(0, limitMs - elapsed);
    suspendTimer = setTimeout(() => {
      if (shown) return;
      disposeView();
      if (resourceGuardLevel === 'CRITICAL' && account) void reclaimCache();
    }, remaining);
    suspendTimer.unref?.();
  }

  function hide() {
    clearTimeout(restartTimer);
    captureScope.clear();
    lastHideGeneration = ++generation;
    statusProbe?.abort();
    routeProbe?.abort();
    shown = false;
    surfaceVisible = false;
    invalidateBoard();
    emit();
    hiddenSince = Date.now();
    rect = null;
    clearTimeout(suspendTimer);
    clearTimeout(statsTimer);
    if (view?.webContents && !view.webContents.isDestroyed()) {
      view.setVisible(false);
      setVisibilityMute(view.webContents, true);
      void runInStudyWorld('document.querySelectorAll("video,audio").forEach(media=>media.pause())').catch(() => {});
      scheduleRetentionDispose();
    }
  }

  async function handleMemoryCritical() {
    resourceGuardLevel = 'CRITICAL';
    emitEvent({ type: 'resource-guard-level', level: 'CRITICAL' });
    if (view && !shown && hiddenSince > 0 && Date.now() - hiddenSince >= RETENTION_BY_GUARD_LEVEL.CRITICAL) {
      disposeView();
    } else if (view && !shown) {
      scheduleRetentionDispose();
    }
    if (account) await reclaimCache();
    emit();
  }

  function onResourceGuardLevel(level) {
    const normalized = String(level || 'NORMAL').toUpperCase();
    if (!['NORMAL', 'PRESSURE', 'CRITICAL', 'SUSPENDED'].includes(normalized)) return;
    const changed = normalized !== resourceGuardLevel;
    resourceGuardLevel = normalized;
    if (normalized === 'SUSPENDED') {
      captureScope.clear();
      setVisibilityMute(view?.webContents, true);
    } else if (!powerSuspended && surfaceVisible) {
      setVisibilityMute(view?.webContents, false);
    }
    if (normalized !== 'NORMAL') {
      invalidateBoard();
    } else if (autoBoardWatcher.isEnabled() && surfaceVisible) {
      autoBoardWatcher.start();
    }
    if (normalized === 'CRITICAL') {
      void handleMemoryCritical();
      return;
    }
    if (!shown && view) {
      scheduleRetentionDispose();
    }
    if (changed) {
      emitEvent({ type: 'resource-guard-level', level: normalized });
      emit();
    }
  }

  function onPowerSuspend() {
    powerSuspended = true;
    captureScope.clear();
    if (view && !view.webContents.isDestroyed()) {
      setVisibilityMute(view.webContents, true);
      void runInStudyWorld('document.querySelectorAll("video,audio").forEach(media=>media.pause())').catch(() => {});
    }
    emitEvent({ type: 'power-suspend' });
  }

  function onPowerResume() {
    powerSuspended = false;
    layout();
    if (account) {
      void resetConnectionsOnResume(() => session.fromPartition('persist:learning-video-' + account));
    }
    emitEvent({ type: 'power-resume' });
  }

  async function localJSON(apiPath, { method = 'GET', body, timeoutMs = 15000, signal } = {}) {
    const owner = getOwner(), url = ownerURL();
    if (!owner || !url || !onRoute()) throw new Error('browser_untrusted');
    const headers = body !== undefined ? { 'Content-Type': 'application/json' } : undefined;
    const deadline = AbortSignal.timeout(timeoutMs);
    const response = await owner.session.fetch(new URL(apiPath, url.origin).href, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      credentials: 'include',
      redirect: 'error',
      signal: signal ? AbortSignal.any([signal, deadline]) : deadline,
    });
    if (!response.ok) {
      void discardResponse(response);
      throw new Error('browser_connection_failed');
    }
    return response.json();
  }

  function handleShortcutInput(wc, event, input) {
    if (input.type !== 'keyDown' || !input.alt || input.control || input.meta) return;
    if (editableFocusState.editable || editableFocusState.composing) return;
    const code = String(input.code || '');
    const key = String(input.key || '').toLowerCase();
    const isRepeat = Boolean(input.isAutoRepeat);

    if (code === 'KeyP' && !input.shift) {
      if (isRepeat) return;
      event.preventDefault();
      void commandFromShortcut(wc, 'toggle-play');
      return;
    }
    if (code === 'KeyS') {
      if (isRepeat) return;
      event.preventDefault();
      emitShortcut({ action: input.shift ? 'crop-board-frame' : 'capture-board-frame' });
      return;
    }
    if (code === 'KeyJ' || code === 'KeyL') {
      event.preventDefault();
      const delta = (code === 'KeyJ' ? -1 : 1) * (input.shift ? 15 : 5);
      void commandFromShortcut(wc, 'seek-delta', { delta });
      return;
    }
    if ((code === 'BracketLeft' || code === 'BracketRight' || key === '[' || key === ']') && !input.shift) {
      if (isRepeat) return;
      event.preventDefault();
      const deltaRate = code === 'BracketLeft' || key === '[' ? -0.25 : 0.25;
      void commandFromShortcut(wc, 'adjust-rate', { delta: deltaRate });
      return;
    }
    if (code === 'KeyN' && !input.shift) {
      if (isRepeat) return;
      event.preventDefault();
      emitShortcut({ action: 'focus-note' });
    }
  }

  async function commandFromShortcut(wc, action, payload = {}) {
    if (!view || view.webContents !== wc || wc.isDestroyed()) return;
    const { frame } = await resolvePrimaryVideoFrame(wc);
    if (!frame) return;
    if (action === 'toggle-play') {
      const res = await frame
        .executeJavaScript(
          `(() => {
            const v = document.querySelector('video');
            if (!v) return null;
            if (v.paused) void v.play?.().catch(() => {}); else v.pause?.();
            return { playing: !v.paused, currentTime: Number(v.currentTime) || 0, duration: Number(v.duration) || 0 };
          })()`,
          true,
        )
        .catch(() => null);
      emitShortcut({ action: 'toggle-play', player: res });
    } else if (action === 'seek-delta') {
      const delta = Number(payload.delta);
      const res = await verifiedSeek(wc, delta, 10000, true);
      emitShortcut({ action: 'seek-delta', delta, ...res });
    } else if (action === 'adjust-rate') {
      const delta = Number(payload.delta) || 0;
      const res = await frame
        .executeJavaScript(
          `(() => {
            const v = document.querySelector('video');
            if (!v) return null;
            const next = Math.max(0.5, Math.min(3.0, Math.round(((Number(v.playbackRate) || 1) + ${delta}) * 4) / 4));
            v.playbackRate = next;
            return { playbackRate: next };
          })()`,
          true,
        )
        .catch(() => null);
      emitShortcut({ action: 'set-rate', rate: res?.playbackRate ?? 1 });
    }
  }

  async function captureCleanBoardFrame(wc, isCurrent = () => true) {
    if (!isCurrent()) return null;
    const viewBounds = view.getBounds();
    const zoom = wc.getZoomFactor() || 1;
    const { frame, probe } = await resolvePrimaryVideoFrame(wc);
    if (!isCurrent()) return null;
    let absRect = null;
    let cropMode = 'viewport';
    if (probe?.best?.rect) {
      absRect = await computeAbsoluteVideoRect(wc, frame, probe.best.rect);
      if (absRect) cropMode = 'video';
    }
    if (!absRect && frame && frame !== wc.mainFrame) {
      absRect = await computeAbsoluteVideoRect(wc, frame, { x: 0, y: 0, width: 640, height: 360 });
      if (absRect) cropMode = 'iframe';
    }

    // Transient clean-snap (<35ms): hide danmaku & player overlays, wait 1 rAF, capture, restore in finally
    const framesToClean = [wc.mainFrame, ...(frame && frame !== wc.mainFrame ? [frame] : [])].filter(Boolean);
    const setSnapFlag = async (on) => {
      await Promise.all(
        framesToClean.map((f) =>
          f
            .executeJavaScript(
              on
                ? `new Promise(r => { document.documentElement?.setAttribute('data-lucern-clean-snap', '1'); requestAnimationFrame(() => r(true)); })`
                : `(() => { document.documentElement?.removeAttribute('data-lucern-clean-snap'); })()`,
              false,
            )
            .catch(() => {}),
        ),
      );
    };

    let captured;
    try {
      if (!isCurrent()) return null;
      await setSnapFlag(true);
      if (!isCurrent()) return null;
      // T-08: Strictly view-relative (0, 0) DIP rect — NEVER add viewBounds.x/y!
      const dipRect = absRect ? clipCaptureRect(absRect, viewBounds, zoom) : null;
      if (dipRect) {
        captured = await wc.capturePage(dipRect);
      } else {
        cropMode = 'viewport';
        captured = await wc.capturePage();
      }
    } finally {
      await setSnapFlag(false);
    }

    if (!isCurrent() || !captured || captured.isEmpty()) return null;
    const size = captured.getSize();
    const scaled = size.width > 1280 ? captured.resize({ width: 1280 }) : captured;
    const jpeg = scaled.toJPEG(86);
    const base64 = jpeg.toString('base64');
    const seconds = Math.max(0, Math.floor(Number(probe?.best?.currentTime) || 0));
    const subtitleText = String(probe?.subtitleText || '');
    return {
      base64,
      mimeType: 'image/jpeg',
      dataUrl: 'data:image/jpeg;base64,' + base64,
      seconds,
      subtitleText,
      cropMode,
    };
  }

  function trackPage() {
    const owner = getOwner();
    const frame = owner?.mainFrame;
    return () => !closed && owner && owner === getOwner() && !owner.isDestroyed() &&
      frame === owner.mainFrame && onRoute();
  }

  function queueOpen(url, options) {
    const queuedAt = generation;
    const samePage = trackPage();
    opening = opening.catch(() => {}).then(() => {
      // Preserve ordered opens from the same page, including rapid clicks.
      if (queuedAt < lastHideGeneration || !samePage()) return;
      // A manual open may already be in flight when the previous renderer dies.
      if (options?.restart && (view || !shown || failedURL !== url ||
          powerSuspended || resourceGuardLevel === 'SUSPENDED')) return;
      return open(url, options);
    });
    return opening;
  }

  async function open(rawUrl, { force = false, recover = true, refresh = false } = {}) {
    const samePage = trackPage();
    const url = cleanBrowserInputUrl(rawUrl);
    if (!allowShorts() && isBlockedShortsUrl(url)) {
      update({ error: 'browser_shorts_blocked', errorDetail: '' });
      return state;
    }
    const opts = policyOpts();
    const target = learningSite(url, opts);
    if (!target) throw new Error('browser_unsupported_site');
    const domesticTarget = isDomesticLearningUrl(target, opts);
    clearTimeout(restartTimer);
    const version = ++generation;
    const current = () => version === generation && samePage();
    statusProbe?.abort();
    routeProbe?.abort();
    const probe = new AbortController();
    routeProbe = probe;
    let auth, route;
    try {
      const qs = new URLSearchParams();
      if (refresh) qs.set('refresh', 'true');
      qs.set('target_url', target);
      const connPath = `/api/reading/browser-connection?${qs.toString()}`;
      [auth, route] = await Promise.all([
        localJSON('/api/auth/status', { timeoutMs: 6000, signal: probe.signal }),
        localJSON(connPath, { timeoutMs: 14000, signal: probe.signal }),
      ]);
    } catch (error) {
      // Abort the sibling fetch before retrying or leaving the route.
      probe.abort();
      if (!current()) return;
      requestedURL = target;
      failedURL = target;
      update({ url: target, video: null, loading: false, error: 'browser_connection_failed', errorDetail: 'backend_route_error' });
      if (recover && error.message !== 'browser_untrusted') {
        await new Promise((resolve) => setTimeout(resolve, 350));
        if (current()) return open(target, { force: true, recover: false, refresh: true });
      }
      throw error;
    } finally {
      if (routeProbe === probe) routeProbe = undefined;
    }
    if (!current()) return;
    if (!auth.authenticated || !auth.user_id) throw new Error('browser_sign_in');
    const identity = createHash('sha256').update(String(auth.user_id)).digest('hex').slice(0, 24);
    if (account !== identity) {
      disposeView();
      account = identity;
      filters = { ...defaults };
      reveal = false;
      try {
        const saved = JSON.parse(readFileSync(preferenceFile(), 'utf8'));
        for (const key of Object.keys(defaults)) {
          if (typeof saved[key] === 'boolean') filters[key] = saved[key];
        }
      } catch {}
    }
    if (!allowShorts() && isBlockedShortsUrl(target)) {
      update({ error: 'browser_shorts_blocked', errorDetail: '' });
      return state;
    }
    state = {
      ...state,
      focusMode: Boolean(filters.focusMode && !reveal),
      focusAutoFallback: false,
      filters: { focusMode: Boolean(filters.focusMode), reveal },
    };
    const ses = session.fromPartition('persist:learning-video-' + identity);
    // Strip Electron/Lucern/TARN tokens before creating WebContentsView so Bilibili/MOOC handshakes see authentic Chromium UA.
    if (!ses.__learningCleanUaApplied) {
      ses.setUserAgent(cleanChromeUserAgent(ses.getUserAgent()));
      ses.__learningCleanUaApplied = true;
    }
    // T-07: Register zero-bridge sandboxed guest frame preload once per session.
    if (!ses.__learningGuestPreloadRegistered && typeof ses.registerPreloadScript === 'function') {
      try {
        ses.registerPreloadScript({
          type: 'frame',
          id: 'lucern-learning-guest',
          filePath: GUEST_PRELOAD_PATH,
        });
        ses.__learningGuestPreloadRegistered = true;
      } catch {
        // Fallback when running under older test mocks.
      }
    }

    const nextKey = createHash('sha256')
      .update(JSON.stringify([route.mode, route.proxy_url || '', domesticTarget]))
      .digest('hex');
    const resetRoute = refresh || routeKey !== nextKey;
    let nextAuth;
    if (resetRoute) {
      let config;
      if (route.mode === 'proxy') {
        const proxy = new URL(route.proxy_url);
        if (!['http:', 'https:', 'socks5:'].includes(proxy.protocol)) throw new Error('browser_connection_failed');
        nextAuth = {
          host: proxy.hostname,
          port: Number(proxy.port || (proxy.protocol === 'https:' ? 443 : proxy.protocol === 'http:' ? 80 : 1080)),
          username: decodeURIComponent(proxy.username),
          password: decodeURIComponent(proxy.password),
        };
        if (proxy.protocol === 'socks5:' && nextAuth.username) throw new Error('browser_connection_failed');
        proxy.username = '';
        proxy.password = '';
        config = {
          mode: 'fixed_servers',
          proxyRules: proxy.href.replace(/\/$/, ''),
          proxyBypassRules: DOMESTIC_DIRECT_BYPASS_RULES,
        };
      } else {
        config = { mode: route.mode === 'direct' ? 'direct' : 'system' };
      }
      // Chromium may already have switched before a later reset fails.
      // Don't reuse the old route or answer challenges until all steps pass.
      routeKey = undefined;
      proxyAuth = undefined;
      await ses.setProxy(config);
      await ses.clearAuthCache();
      await ses.clearHostResolverCache?.();
      await ses.closeAllConnections();
    }
    if (!current()) return;
    if (resetRoute) {
      routeKey = nextKey;
      proxyAuth = nextAuth;
    }

    sessionPolicy = activateStudyPolicy(ses, campusIntranetSites);

    clearTimeout(suspendTimer);
    shown = true;
    if (!view) {
      // T-07: nodeIntegrationInSubFrames: true strictly paired with sandbox: true, contextIsolation: true,
      // nodeIntegration: false, webSecurity: true + zero-bridge guest preload.
      view = new WebContentsView({
        webPreferences: {
          session: ses,
          contextIsolation: true,
          sandbox: true,
          nodeIntegration: false,
          nodeIntegrationInSubFrames: true,
          webSecurity: true,
          backgroundThrottling: true,
          spellcheck: false,
        },
      });
      view.setVisible(false);
      window.contentView.addChildView(view);
      const wc = view.webContents;
      const attached = view;
      wc.once('destroyed', () => {
        if (view === attached) disposeView();
      });
      onWebContents?.(wc);
      wc.setUserAgent(cleanChromeUserAgent(wc.getUserAgent()));
      wc.on('will-attach-webview', (event) => event.preventDefault());
      wc.on('before-input-event', (event, input) => handleShortcutInput(wc, event, input));

      for (const name of ['will-navigate', 'will-redirect']) {
        wc.on(name, (event, next) => {
          const targetUrl = event.url || next;
          if (event.isMainFrame !== false) {
            if (!allowShorts() && isBlockedShortsUrl(targetUrl)) {
              event.preventDefault();
              update({ error: 'browser_shorts_blocked', errorDetail: '' });
              return;
            }
            const curOpts = policyOpts();
            if (learningSite(targetUrl, curOpts)) {
              if (ephemeralAuthPass) {
                try {
                  const destOrigin = new URL(targetUrl).origin;
                  if (destOrigin === ephemeralAuthPass.returnOrigin) {
                    ephemeralAuthPass = null;
                    pendingSsoHost = '';
                    pendingSsoUrl = '';
                  } else {
                    ephemeralAuthPass.remainingHops -= 1;
                  }
                } catch {}
              }
              return;
            }
            // C4: Offer 1-time 180s Ephemeral Auth Pass if redirecting from a trusted learning site to a public HTTPS SSO page
            if (isSsoAuthLikeUrl(targetUrl) && learningSite(wc.getURL(), curOpts)) {
              event.preventDefault();
              try {
                pendingSsoHost = new URL(targetUrl).hostname;
                pendingSsoUrl = targetUrl;
              } catch {}
              update({ error: '', errorDetail: '' });
              emitEvent({ type: 'sso-approval-needed', host: pendingSsoHost, url: pendingSsoUrl });
              return;
            }
            event.preventDefault();
            update({ error: 'browser_unsupported_site', errorDetail: '' });
          }
        });
      }

      wc.setWindowOpenHandler(({ url: next }) => {
        if (!allowShorts() && isBlockedShortsUrl(next)) {
          update({ error: 'browser_shorts_blocked', errorDetail: '' });
          return { action: 'deny' };
        }
        const curOpts = policyOpts();
        if (learningSite(next, curOpts)) {
          // If it's a QR/auth popup (e.g. WeChat qrconnect), open a sandboxed 180s temporary child window
          if (isSsoAuthLikeUrl(next) && /qrconnect|passport|login|oauth/i.test(next)) {
            closeQrWindow();
            qrAuthWindow = new BrowserWindow({
              parent: window,
              width: 520,
              height: 640,
              autoHideMenuBar: true,
              webPreferences: {
                session: ses,
                contextIsolation: true,
                sandbox: true,
                nodeIntegration: false,
                webSecurity: true,
              },
            });
            void qrAuthWindow.loadURL(next).catch(() => {});
            const qrTimer = setTimeout(closeQrWindow, EPHEMERAL_AUTH_TTL_MS);
            qrTimer.unref?.();
            qrAuthWindow.once('closed', () => {
              clearTimeout(qrTimer);
              qrAuthWindow = null;
            });
            return { action: 'deny' };
          }
          void open(next).catch(() => update({ error: 'browser_connection_failed' }));
        } else if (isSsoAuthLikeUrl(next)) {
          try {
            pendingSsoHost = new URL(next).hostname;
            pendingSsoUrl = next;
          } catch {}
          emit();
          emitEvent({ type: 'sso-approval-needed', host: pendingSsoHost, url: pendingSsoUrl });
        } else {
          update({ error: 'browser_unsupported_site', errorDetail: '' });
        }
        return { action: 'deny' };
      });

      wc.on('login', (event, _details, info, callback) => {
        event.preventDefault();
        // An old partition may still deliver a challenge after account switch.
        if (closed || view?.webContents !== wc || account !== identity || wc.isDestroyed()) {
          callback();
          return;
        }
        const p = proxyAuth;
        if (info.isProxy && p && info.host === p.host && Number(info.port) === p.port) {
          callback(p.username, p.password);
        } else {
          callback();
        }
      });

      wc.on('did-start-navigation', (event, _url, _inPlace, isMainFrame) => {
        if (wc !== view?.webContents || (event.isMainFrame ?? isMainFrame) === false) return;
        beginNavigation();
        update();
      });
      for (const name of ['did-start-loading', 'did-stop-loading', 'page-title-updated']) {
        wc.on(name, () => {
          if (wc !== view?.webContents) return;
          if (name === 'did-stop-loading' && navigating && !failedURL && !wc.isLoadingMainFrame()) {
            commitNavigation();
          }
          cachedPrimaryFrame = null;
          update();
        });
      }
      wc.on('dom-ready', applyFocus);
      wc.on('did-navigate-in-page', (_event, navUrl, isMainFrame) => {
        if (wc !== view?.webContents || isMainFrame === false) return;
        commitNavigation();
        update();
        if (!allowShorts() && isBlockedShortsUrl(navUrl)) {
          if (wc.navigationHistory.canGoBack()) wc.navigationHistory.goBack();
          else void wc.loadURL('https://www.youtube.com/').catch(() => {});
          update({ error: 'browser_shorts_blocked', errorDetail: '' });
          return;
        }
        applyFocus();
      });
      wc.on('did-navigate', (_event, navUrl, status) => {
        if (wc !== view?.webContents) return;
        const curOpts = policyOpts();
        const isHardFail = status >= 500 && !isDomesticLearningUrl(navUrl, curOpts);
        failedURL = isHardFail ? learningSite(navUrl, curOpts) || requestedURL : '';
        requestedURL = learningSite(navUrl, curOpts) || requestedURL;
        commitNavigation();
        update({
          error: failedURL ? 'browser_load_failed' : '',
          errorDetail: isHardFail ? `HTTP ${status}` : '',
        });
      });
      wc.on('did-fail-load', (_event, code, description, failUrl, main) => {
        if (!main || code === -3 || wc !== view?.webContents) return;
        failedURL = learningSite(failUrl, policyOpts()) || requestedURL;
        update({
          loading: false,
          error: transientErrors.has(code) ? 'browser_connection_failed' : 'browser_load_failed',
          errorDetail: `${description || 'ERR_FAILED'} (${code})`,
        });
      });
      wc.on('render-process-gone', (_event, details) => {
        if (wc !== view?.webContents) return;
        let previous;
        try { previous = wc.getURL(); } catch { /* Already destroyed. */ }
        const targetUrl = learningSite(previous, policyOpts()) || requestedURL;
        const reason = details?.reason || 'renderer_gone';
        if (reason === 'oom' && account) void reclaimCache();
        const decision = videoBreaker.recordFailure();
        disposeView();
        failedURL = targetUrl;
        update({ loading: false, error: 'browser_load_failed', errorDetail: reason });
        if (decision.allowRestart && targetUrl && shown && onRoute()) {
          restartTimer = setTimeout(() => {
            restartTimer = undefined;
            if (samePage()) {
              void queueOpen(targetUrl, { force: true, recover: false, restart: true }).catch(() => {});
            }
          }, decision.delayMs);
          restartTimer.unref?.();
        }
      });
      wc.on('enter-html-full-screen', () =>
        view?.setBounds({
          x: 0,
          y: 0,
          width: window.getContentBounds().width,
          height: window.getContentBounds().height,
        }),
      );
      wc.on('leave-html-full-screen', layout);
    }

    const wc = view.webContents;
    const navigate = force || !!failedURL || wc.getURL() !== target;
    requestedURL = target;
    if (navigate) {
      failedURL = '';
      beginNavigation();
    }
    update({
      network: route.mode,
      activeRoute: route.active_route || route.mode || '',
      activePort: route.active_port || null,
      fallbackActive: Boolean(route.fallback_active),
      ...(navigate ? { error: '', errorDetail: '', loading: true } : {}),
    });
    if (navigate) {
      try {
        await wc.loadURL(target);
      } catch (error) {
        if (!current() || wc !== view?.webContents || error.errno === -3 || error.code === 'ERR_ABORTED') {
          return state;
        }
        failedURL = target;
        const transient = transientErrors.has(error.errno);
        update({
          loading: false,
          error: transient ? 'browser_connection_failed' : 'browser_load_failed',
          errorDetail: `${error.code || 'ERR_LOAD'} (${error.errno ?? ''})`.trim(),
        });
        if (recover) {
          await new Promise((resolve) => setTimeout(resolve, 350));
          if (current()) {
            return open(target, { force: true, recover: false, refresh: true });
          }
        }
      }
    }
    return state;
  }

  // T-07: Strict sender & senderFrame validation for zero-bridge guest telemetry
  const handleGuestTelemetry = (event, payload) => {
    if (!view || view.webContents.isDestroyed() || event.sender !== view.webContents) return;
    const subtree = view.webContents.mainFrame?.framesInSubtree || [];
    if (!event.senderFrame || !subtree.includes(event.senderFrame)) return;
    if (!payload || typeof payload !== 'object') return;
    try {
      if (Buffer.byteLength(JSON.stringify(payload), 'utf8') > MAX_TELEMETRY_BYTES) return;
    } catch {
      return;
    }
    if (payload.kind === 'focus') {
      editableFocusState = {
        editable: Boolean(payload.editable),
        composing: Boolean(payload.composing),
      };
    } else if (payload.kind === 'subtitle' && typeof payload.text === 'string' && payload.text.trim()) {
      const identity = currentVideo();
      if (!identity || !shown || identity.url !== state.video?.url) return;
      emitEvent({
        type: 'subtitle-cue',
        lectureKey: identity.url,
        navigationId: identity.navigationId,
        text: payload.text.trim().slice(0, 360),
        seconds: Math.max(0, Math.floor(Number(payload.seconds) || 0)),
        source: String(payload.source || 'cc').slice(0, 16),
      });
    }
  };
  ipcMain.on('lucern-guest:telemetry', handleGuestTelemetry);

  async function command(event, action, payload) {
    try {
      if (action === 'capture-player-frame') {
        trusted(event, { allowReading: true });
        const owner = getOwner();
        if (!owner || owner.isDestroyed() || window.isDestroyed()) throw new Error('browser_not_open');
        const box = clipBounds(payload, window.getContentBounds(), owner.getZoomFactor() || 1, 0);
        if (!box) throw new Error('browser_not_open');
        const captured = await owner.capturePage(box);
        if (captured.isEmpty()) throw new Error('browser_not_open');
        const size = captured.getSize();
        const scaled = size.width > 1280 ? captured.resize({ width: 1280 }) : captured;
        const jpeg = scaled.toJPEG(86);
        const base64 = jpeg.toString('base64');
        return { ok: true, frame: { base64, mimeType: 'image/jpeg', dataUrl: 'data:image/jpeg;base64,' + base64 } };
      }

      trusted(event);

      if (action === 'state') {
        statusProbe?.abort();
        const probe = new AbortController();
        statusProbe = probe;
        let auth;
        try {
          auth = await localJSON('/api/auth/status', { timeoutMs: 6000, signal: probe.signal });
        } catch (error) {
          if (!probe.signal.aborted) throw error;
        } finally {
          if (statusProbe === probe) statusProbe = undefined;
        }
        // A retired page must neither see the new account nor log it out.
        if (probe.signal.aborted) return { ok: true };
        trusted(event);
        const identity =
          auth.authenticated && auth.user_id
            ? createHash('sha256').update(String(auth.user_id)).digest('hex').slice(0, 24)
            : null;
        if (account && account !== identity) {
          hide();
          disposeView();
          account = undefined;
          state = {
            ...state,
            url: '',
            title: '',
            loading: false,
            canGoBack: false,
            canGoForward: false,
            error: '',
            errorDetail: '',
            network: '',
            activeRoute: '',
            activePort: null,
            fallbackActive: false,
            video: null,
            intranetActive: false,
          };
        }
        return {
          ok: true,
          state: { ...state, resourceGuardLevel, trustedSites, campusIntranetSites, pendingSsoHost, pendingSsoUrl },
        };
      }

      // D-VID-2 / D-VID-2b: Trusted learning site & Campus Intranet Exemption management
      if (action === 'trust-site') {
        const host = normalizeTrustedSiteHost(payload?.url || payload?.host);
        if (!host) throw new Error('browser_unsupported_site');
        const routing = ['auto', 'direct', 'follow'].includes(payload?.routing) ? payload.routing : 'auto';
        const existingIdx = trustedSites.findIndex((s) => s.host === host);
        if (existingIdx >= 0) trustedSites[existingIdx] = { host, routing };
        else if (trustedSites.length < MAX_TRUSTED_SITES) trustedSites.push({ host, routing });
        saveTrustedSiteSettings();
        emit();
        return { ok: true, state: { ...state, trustedSites, campusIntranetSites } };
      }
      if (action === 'untrust-site') {
        const host = normalizeTrustedSiteHost(payload?.host || payload?.url);
        trustedSites = trustedSites.filter((s) => s.host !== host);
        saveTrustedSiteSettings();
        emit();
        return { ok: true, state: { ...state, trustedSites, campusIntranetSites } };
      }
      if (action === 'trust-campus-intranet') {
        if (payload?.confirmed !== true) throw new Error('browser_untrusted');
        const norm = normalizeCampusIntranetOrigin(payload?.origin || payload?.url);
        if (!norm) throw new Error('browser_unsupported_site');
        if (!campusIntranetSites.some((s) => s.origin === norm.origin) && campusIntranetSites.length < 20) {
          campusIntranetSites.push(norm);
        }
        saveTrustedSiteSettings();
        emit();
        return { ok: true, state: { ...state, trustedSites, campusIntranetSites } };
      }
      if (action === 'untrust-campus-intranet') {
        const norm = normalizeCampusIntranetOrigin(payload?.origin || payload?.url);
        campusIntranetSites = campusIntranetSites.filter((s) => !norm || s.origin !== norm.origin);
        if (sessionPolicy) sessionPolicy.sites = campusIntranetSites;
        saveTrustedSiteSettings();
        emit();
        return { ok: true, state: { ...state, trustedSites, campusIntranetSites } };
      }
      if (action === 'approve-ephemeral-auth') {
        const targetUrl = String(payload?.url || pendingSsoUrl || '');
        if (!isSsoAuthLikeUrl(targetUrl)) throw new Error('browser_unsupported_site');
        const authHost = new URL(targetUrl).hostname.toLowerCase();
        const returnOrigin = state.url ? new URL(state.url).origin : '';
        ephemeralAuthPass = {
          allowedHosts: new Set([authHost]),
          returnOrigin,
          expiresAt: Date.now() + EPHEMERAL_AUTH_TTL_MS,
          remainingHops: EPHEMERAL_AUTH_MAX_HOPS,
        };
        pendingSsoHost = '';
        pendingSsoUrl = '';
        await queueOpen(targetUrl, { force: true });
        return { ok: true, state };
      }
      if (action === 'dismiss-ephemeral-auth') {
        pendingSsoHost = '';
        pendingSsoUrl = '';
        emit();
        return { ok: true, state };
      }

      if (action === 'diagnose') {
        const opts = policyOpts();
        const target = learningSite(payload?.url || state.url || requestedURL, opts);
        const query = new URLSearchParams({
          refresh: String(payload?.refresh !== false),
          target_url: target ? new URL(target).origin : '',
        });
        const diagnostics = await localJSON('/api/reading/browser-diagnostics?' + query, { timeoutMs: 18000 });
        return { ok: true, state, diagnostics };
      }
      if (action === 'repair') {
        const version = generation;
        const owner = getOwner();
        const current = () => version === generation && owner === getOwner() && onRoute();
        const opts = policyOpts();
        const prevTarget =
          learningSite(payload?.url, opts) ||
          failedURL ||
          learningSite(view?.webContents.getURL(), opts) ||
          requestedURL ||
          'https://www.youtube.com/';
        const repairBody = { target_url: new URL(prevTarget).origin };
        if (typeof payload?.strategy === 'string') repairBody.strategy = payload.strategy;
        if (typeof payload?.localPort === 'number') repairBody.local_port = payload.localPort;
        const repair = await localJSON('/api/reading/browser-repair', {
          method: 'POST',
          body: repairBody,
          timeoutMs: 22000,
        });
        // A completed repair belongs to its caller. Never dispose a newer view.
        if (!current()) return { ok: true, state, repair };
        const ses = account ? session.fromPartition('persist:learning-video-' + account) : undefined;
        disposeView();
        if (ses) {
          await ses.clearAuthCache();
          await ses.clearHostResolverCache?.();
          await ses.closeAllConnections();
        }
        if (current() && repair?.repaired !== false && prevTarget) {
          await queueOpen(prevTarget, { force: true, recover: false, refresh: false });
        }
        return { ok: true, state, repair };
      }
      if (action === 'hide') {
        hide();
        return { ok: true };
      }
      if (action === 'bounds') {
        rect = payload;
        shown = true;
        layout();
        return { ok: true };
      }
      if (action === 'open') {
        await queueOpen(payload?.url);
        trusted(event);
        return { ok: true, state };
      }
      if (action === 'clear') {
        hide();
        const ses = account ? session.fromPartition('persist:learning-video-' + account) : undefined;
        disposeView();
        if (ses) {
          await ses.clearStorageData();
          await ses.clearCache();
        }
        state = { ...state, url: '', title: '', error: '', errorDetail: '', video: null, intranetActive: false };
        emit();
        return { ok: true };
      }
      if (action === 'reload') {
        const target = failedURL || learningSite(view?.webContents.getURL(), policyOpts()) || requestedURL;
        if (!target) throw new Error('browser_not_open');
        const shouldRefresh = Boolean(failedURL || state.error);
        await queueOpen(target, { force: true, refresh: shouldRefresh });
        trusted(event);
        return { ok: true, state };
      }
      if (!view) throw new Error('browser_not_open');

      if (action === 'topics' || action === 'focus') {
        if (!account) throw new Error('browser_sign_in');
        const next = { ...filters };
        if (typeof payload?.focusMode === 'boolean') next.focusMode = payload.focusMode;
        else if (typeof payload?.entertainment === 'boolean') next.focusMode = payload.entertainment;
        if (next.focusMode !== filters.focusMode) {
          const file = preferenceFile();
          writeFileSync(file + '.tmp', JSON.stringify(next));
          renameSync(file + '.tmp', file);
          filters = next;
        }
        if (typeof payload?.reveal === 'boolean') reveal = payload.reveal;
        applyFocus();
        update({
          focusMode: Boolean(filters.focusMode && !reveal),
          focusAutoFallback: false,
          filters: { focusMode: Boolean(filters.focusMode), reveal },
          error: state.error === 'browser_shorts_blocked' && allowShorts() ? '' : state.error,
        });
        return { ok: true, state };
      }

      if (action === 'back' && view.webContents.navigationHistory.canGoBack()) {
        view.webContents.navigationHistory.goBack();
      } else if (action === 'forward' && view.webContents.navigationHistory.canGoForward()) {
        view.webContents.navigationHistory.goForward();
      } else if (action === 'stop') {
        view.webContents.stop();
      } else if (action === 'capture') {
        if (failedURL) throw new Error('browser_load_failed');
        const current = view.webContents.getURL();
        const { probe } = await resolvePrimaryVideoFrame(view.webContents);
        const seconds = Number(probe?.best?.currentTime) || 0;
        const video = currentVideo(seconds);
        if (!video) throw new Error('browser_select_video');
        if (view.webContents.getURL() !== current) throw new Error('browser_video_changed');
        return { ok: true, video: { ...video, title: state.error ? '' : view.webContents.getTitle().slice(0, 120) } };
      } else if (action === 'toggle-play') {
        const { frame } = await resolvePrimaryVideoFrame(view.webContents);
        const res = frame
          ? await frame
              .executeJavaScript(
                `(() => {
                  const v = document.querySelector('video');
                  if (!v) return { ok: false, playing: false, currentTime: 0, duration: 0 };
                  if (v.paused) { void v.play?.().catch(() => {}); } else { v.pause?.(); }
                  return { ok: true, playing: !v.paused, currentTime: Number(v.currentTime) || 0, duration: Number(v.duration) || 0 };
                })()`,
                true,
              )
              .catch(() => ({ ok: false, playing: false, currentTime: 0, duration: 0 }))
          : { ok: false, playing: false, currentTime: 0, duration: 0 };
        return { ok: true, player: res, state };
      } else if (action === 'seek' || action === 'seek-delta') {
        const relative = action === 'seek-delta';
        const res = await verifiedSeek(
          view.webContents, relative ? payload?.delta : payload?.seconds,
          Math.min(15000, Math.max(1000, Number(payload?.maxWaitMs) || 10000)), relative,
        );
        return { ...res, state };
      } else if (action === 'set-rate') {
        const rate = Math.max(0.5, Math.min(3.0, Number(payload?.rate) || 1.0));
        const { frame } = await resolvePrimaryVideoFrame(view.webContents);
        if (frame) {
          await frame
            .executeJavaScript(`(() => { const v = document.querySelector('video'); if (v) v.playbackRate = ${rate}; })()`, true)
            .catch(() => {});
        }
        return { ok: true, rate, state };
      } else if (action === 'read-player-state') {
        const epoch = navigationId;
        const { probe } = await resolvePrimaryVideoFrame(view.webContents);
        if (epoch !== navigationId || navigating) throw new Error('browser_video_changed');
        const seconds = sampledSeconds(probe?.best);
        if (seconds == null) return { ok: false, reason: 'not_ready', state };
        const player = {
          playing: Boolean(probe.best.playing),
          currentTime: seconds,
          duration: Number(probe?.best?.duration) || 0,
          playbackRate: Number(probe?.best?.playbackRate) || 1,
          subtitleText: String(probe?.subtitleText || ''),
          scrollY: Number(probe?.scrollY) || 0,
        };
        return {
          ok: true,
          player,
          video: currentVideo(player.currentTime),
          title: view.webContents.getTitle().slice(0, 120),
          state,
        };
      } else if (action === 'set-auto-board') {
        const nextEnabled = payload?.enabled !== false;
        if (!nextEnabled) invalidateBoard();
        autoBoardWatcher.setEnabled(nextEnabled);
        state = { ...state, autoBoardEnabled: nextEnabled };
        emit();
        return { ok: true, state };
      } else if (action === 'arm-audio-capture') {
        const mode = captureScope.arm(payload);
        if (!mode) return { ok: false, error: 'browser_not_open', state };
        return { ok: true, mode, state };
      } else if (action === 'capture-audio-chunk') {
        const epoch = navigationId;
        const durationMs = Math.max(3000, Math.min(25000, Number(payload?.durationMs) || 12000));
        const code = '(' + captureVideoAudio.toString() + ')(' + JSON.stringify(durationMs) + ')';
        const chunk = await runInStudyWorld(code).catch(() => ({ ok: false, error: 'audio_capture_failed' }));
        if (epoch !== navigationId || navigating) throw new Error('browser_video_changed');
        if (!chunk?.ok) return { ok: false, error: chunk?.error || 'audio_capture_failed' };
        return {
          ok: true,
          audio: chunk,
          video: currentVideo(chunk.startSeconds),
          title: view.webContents.getTitle().slice(0, 120),
        };
      } else if (action === 'capture-board-frame' || action === 'capture-view-frame') {
        const wc = view.webContents;
        const epoch = navigationId;
        const board = boardGeneration;
        const isCurrent = () => wc === view?.webContents && epoch === navigationId &&
          board === boardGeneration && shown && !navigating && !wc.isDestroyed();
        const frameData = await captureCleanBoardFrame(wc, isCurrent);
        if (!isCurrent()) throw new Error('browser_video_changed');
        if (!frameData) return { ok: false, error: 'browser_not_open' };
        return {
          ok: true,
          frame: frameData,
          video: currentVideo(frameData.seconds),
          title: view.webContents.getTitle().slice(0, 120),
        };
      } else if (action === 'snapshot-backdrop') {
        const captured = await view.webContents.capturePage();
        if (captured.isEmpty()) return { ok: false, error: 'browser_not_open' };
        const size = captured.getSize();
        const scaled = size.width > 1100 ? captured.resize({ width: 1100 }) : captured;
        const base64 = scaled.toJPEG(72).toString('base64');
        return {
          ok: true,
          frame: { base64, mimeType: 'image/jpeg', dataUrl: 'data:image/jpeg;base64,' + base64, seconds: 0, subtitleText: '' },
          video: currentVideo(),
          title: view.webContents.getTitle().slice(0, 120),
        };
      }
      return { ok: true, state };
    } catch (error) {
      return {
        ok: false,
        error: /^browser_/.test(error.message) ? error.message : 'browser_connection_failed',
      };
    }
  }

  ipcMain.handle('learning-browser:command', command);
  window.on('resize', layout);
  window.on('minimize', () => {
    captureScope.clear();
    invalidateBoard();
    surfaceVisible = false;
    emit();
    if (view) view.setVisible(false);
  });
  window.on('restore', layout);
  const timer = setInterval(() => {
    if (shown && !onRoute()) hide();
  }, 400);
  timer.unref();
  window.once('closed', () => {
    closed = true;
    routeProbe?.abort();
    clearInterval(timer);
    clearTimeout(suspendTimer);
    clearTimeout(statsTimer);
    ipcMain.removeHandler('learning-browser:command');
    ipcMain.removeListener('lucern-guest:telemetry', handleGuestTelemetry);
    disposeView();
  });

  return {
    hide,
    handleMemoryCritical,
    onResourceGuardLevel,
    onPowerSuspend,
    onPowerResume,
  };
}
