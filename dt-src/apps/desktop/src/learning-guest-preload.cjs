'use strict';

/**
 * Zero-bridge sandboxed guest frame preload for Lucern's Learning Browser (ADR-VID-200 T-07 + §2.2).
 *
 * Security invariants:
 * - Runs strictly under `sandbox: true, contextIsolation: true, nodeIntegration: false`.
 * - NEVER calls `contextBridge.exposeInMainWorld` (zero guest-visible globals).
 * - Reports only tiny focus/IME & event-driven subtitle telemetry (<= 2 KB) over
 *   `lucern-guest:telemetry` so main-process shortcuts never hijack input and subtitle
 *   capture avoids costly 2.5s full-DOM polling.
 */
const { ipcRenderer } = require('electron');

function getDeepActiveElement(root) {
  let el = root && root.activeElement ? root.activeElement : null;
  let guard = 0;
  while (el && el.shadowRoot && el.shadowRoot.activeElement && guard < 8) {
    el = el.shadowRoot.activeElement;
    guard += 1;
  }
  return el;
}

function isEditableElement(el) {
  if (!el || typeof el !== 'object') return false;
  const tag = String(el.tagName || '').toUpperCase();
  if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') {
    const type = String(el.type || '').toLowerCase();
    if (tag === 'INPUT' && (type === 'button' || type === 'submit' || type === 'reset' || type === 'checkbox' || type === 'radio' || type === 'range')) {
      return false;
    }
    return !el.disabled && !el.readOnly;
  }
  if (el.isContentEditable) return true;
  if (typeof el.getAttribute === 'function') {
    const ce = el.getAttribute('contenteditable');
    if (ce === '' || ce === 'true' || ce === 'plaintext-only') return true;
    const role = String(el.getAttribute('role') || '').toLowerCase();
    if (role === 'textbox' || role === 'searchbox' || role === 'combobox') return true;
  }
  return false;
}

let composing = false;
let lastSentKey = '';

function reportFocusState() {
  try {
    const active = getDeepActiveElement(document);
    const editable = Boolean(composing || isEditableElement(active));
    const key = `${editable ? 1 : 0}:${composing ? 1 : 0}`;
    if (key === lastSentKey) return;
    lastSentKey = key;
    ipcRenderer.send('lucern-guest:telemetry', {
      kind: 'focus',
      editable,
      composing,
    });
  } catch {
    // Guest frame may be tearing down.
  }
}

window.addEventListener('focusin', reportFocusState, true);
window.addEventListener('focusout', () => {
  setTimeout(reportFocusState, 0);
}, true);
window.addEventListener('compositionstart', () => {
  composing = true;
  reportFocusState();
}, true);
window.addEventListener('compositionend', () => {
  composing = false;
  reportFocusState();
}, true);
window.addEventListener('blur', () => {
  composing = false;
  lastSentKey = '';
  try {
    ipcRenderer.send('lucern-guest:telemetry', {
      kind: 'focus',
      editable: false,
      composing: false,
    });
  } catch {}
}, false);

// §2.2 Event-driven subtitle observation (TextTracks cuechange + targeted platform container MutationObserver)
const SUBTITLE_CONTAINER_SELECTORS = [
  '.bpx-player-subtitle-panel-text',
  '.bpx-player-subtitle-wrap',
  '.ytp-caption-window-container',
  '.ux-video-subtitle',
  '.vjs-text-track-display',
].join(', ');

const SUBTITLE_TEXT_SELECTORS = [
  '.bpx-player-subtitle-panel-text',
  '.ytp-caption-segment',
  '.ux-video-subtitle',
  '.vjs-text-track-display',
  '[class*="subtitle-text"]',
].join(', ');

let lastSubtitle = '';
let subDebounceTimer = null;
const boundVideos = new WeakSet();
const boundTracks = new WeakSet();
const observedContainers = new WeakSet();

function readCurrentVideoSeconds() {
  try {
    const v = document.querySelector('video');
    return v && Number.isFinite(v.currentTime) ? Math.max(0, Math.floor(v.currentTime)) : 0;
  } catch {
    return 0;
  }
}

function emitSubtitle(rawText, source) {
  const clean = String(rawText || '').replace(/\s+/g, ' ').trim().slice(0, 360);
  if (!clean || clean === lastSubtitle) return;
  lastSubtitle = clean;
  try {
    ipcRenderer.send('lucern-guest:telemetry', {
      kind: 'subtitle',
      text: clean,
      seconds: readCurrentVideoSeconds(),
      source: source || 'cc',
    });
  } catch {}
}

function scheduleDomSubtitleRead() {
  if (subDebounceTimer) clearTimeout(subDebounceTimer);
  subDebounceTimer = setTimeout(() => {
    subDebounceTimer = null;
    try {
      const nodes = document.querySelectorAll(SUBTITLE_TEXT_SELECTORS);
      const joined = Array.from(nodes)
        .map((n) => (n && n.textContent ? n.textContent.trim() : ''))
        .filter(Boolean)
        .join(' ');
      if (joined) emitSubtitle(joined, 'cc');
    } catch {}
  }, 180);
}

function bindTextTrack(track) {
  if (!track || boundTracks.has(track)) return;
  boundTracks.add(track);
  try {
    track.addEventListener('cuechange', () => {
      const cues = track.activeCues;
      if (!cues || !cues.length) return;
      const text = Array.from(cues)
        .map((c) => String(c && c.text ? c.text : '').trim())
        .filter(Boolean)
        .join(' ');
      if (text) emitSubtitle(text, 'cc');
    });
  } catch {}
}

function attachSubtitleObservers() {
  try {
    const videos = document.querySelectorAll('video');
    for (let i = 0; i < videos.length; i += 1) {
      const v = videos[i];
      if (!v || boundVideos.has(v)) continue;
      boundVideos.add(v);
      const tracks = v.textTracks;
      if (tracks) {
        for (let t = 0; t < tracks.length; t += 1) bindTextTrack(tracks[t]);
        tracks.addEventListener?.('addtrack', (ev) => {
          if (ev && ev.track) bindTextTrack(ev.track);
        });
      }
    }

    const containers = document.querySelectorAll(SUBTITLE_CONTAINER_SELECTORS);
    for (let i = 0; i < containers.length; i += 1) {
      const node = containers[i];
      if (!node || observedContainers.has(node)) continue;
      observedContainers.add(node);
      const obs = new MutationObserver(scheduleDomSubtitleRead);
      obs.observe(node, { childList: true, subtree: true, characterData: true });
    }
  } catch {}
}

window.addEventListener('DOMContentLoaded', attachSubtitleObservers, { once: true });
const discoverTimer = setInterval(attachSubtitleObservers, 4000);
window.addEventListener('pagehide', () => {
  clearInterval(discoverTimer);
  if (subDebounceTimer) clearTimeout(subDebounceTimer);
}, { once: true });
