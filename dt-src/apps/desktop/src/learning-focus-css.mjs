/**
 * Focus Mode 2.0: Pure CSS domain-bucketed distraction shielding for the embedded
 * desktop learning browser (ADR-VID-200 C6).
 *
 * - Replaces legacy `tarn-*` identifiers with `lucern-*` (cleaning legacy nodes).
 * - Buckets CSS strictly by hostname (YouTube, Bilibili preserving `.video-pod` /
 *   `#multi_page`, MOOC, XuetangX, Chaoxing); unknown/trusted sites receive only
 *   transient clean-snap rules without aggressive element hiding.
 * - Built-in self-fallback guard: if an upstream layout change collapses the main
 *   `<video>` below 120x90, immediately removes the stylesheet and reports
 *   `{ focusMode: false, autoFallback: true }`.
 *
 * IMPORTANT: `applyFocusMode` must remain 100% self-contained (zero outer closure
 * references) because Electron injects `applyFocusMode.toString()` into the guest
 * isolated world.
 */

export const FOCUS_STYLE_ID = 'lucern-focus-mode-style';

export function applyFocusMode(options) {
  const STYLE_ID = 'lucern-focus-mode-style';
  const LEGACY_STYLE_ID = 'tarn-focus-mode-style';
  const enabled = Boolean(options && options.focusMode && !options.reveal);
  const root = document.documentElement;
  if (!root) return { focusMode: false };

  const legacyNode = document.getElementById(LEGACY_STYLE_ID);
  if (legacyNode) legacyNode.remove();
  root.removeAttribute('data-tarn-focus-mode');

  const existing = document.getElementById(STYLE_ID);
  if (!enabled) {
    if (existing) existing.remove();
    root.removeAttribute('data-lucern-focus-mode');
    window.__lucernFocusMode = { enabled: false };
    return { focusMode: false };
  }

  const host = String(
    (options && options.hostname) ||
      (typeof location !== 'undefined' && location && location.hostname) ||
      '',
  )
    .toLowerCase()
    .replace(/\.$/, '');

  const matchHost = (domain) => host === domain || host.endsWith('.' + domain);

  const CLEAN_SNAP_CSS = [
    '[data-lucern-clean-snap="1"] .bpx-player-dm-wrap,',
    '[data-lucern-clean-snap="1"] .b-danmaku,',
    '[data-lucern-clean-snap="1"] .danmaku-wrap,',
    '[data-lucern-clean-snap="1"] .bpx-player-control-wrap,',
    '[data-lucern-clean-snap="1"] .bpx-player-top-wrap,',
    '[data-lucern-clean-snap="1"] .ytp-chrome-top,',
    '[data-lucern-clean-snap="1"] .ytp-chrome-bottom,',
    '[data-lucern-clean-snap="1"] .ytp-ce-element,',
    '[data-lucern-clean-snap="1"] .vjs-control-bar {',
    '  opacity: 0 !important;',
    '  visibility: hidden !important;',
    '}',
  ].join('\n');

  const YT_CSS = [
    'ytd-watch-flexy #secondary #related,',
    'ytd-watch-flexy #comments,',
    'ytd-comments#comments,',
    'ytd-reel-shelf-renderer,',
    'ytd-rich-shelf-renderer[is-shorts],',
    'ytd-merch-shelf-renderer,',
    '.ytp-ce-element,',
    '.ytp-endscreen-content {',
    '  display: none !important;',
    '}',
  ].join('\n');

  const BILI_CSS = [
    /* Preserve episode lists (.video-pod, #multi_page) while hiding recommendations/comments */
    '.recommend-list-v1,',
    '.rec-list,',
    '#reco_list,',
    '.right-container .next-play,',
    '.right-container .recommend-list-container,',
    '#commentapp,',
    'bili-comments,',
    '.comment-m-v1,',
    '.reply-warp,',
    '.ad-report,',
    '.video-card-ad-small,',
    '.pop-live-small-mode,',
    '.bili-mini-mask {',
    '  display: none !important;',
    '}',
  ].join('\n');

  const MOOC_CSS = [
    '.u-course-footer-ad,',
    '.m-footer-banner,',
    '.j-course-recommend,',
    '.ux-mooc-app-download,',
    '.m-side-service {',
    '  display: none !important;',
    '}',
  ].join('\n');

  const XUETANGX_CSS = [
    '.xt-floating-service,',
    '.recommend-course-wrap,',
    '.course-promo-banner {',
    '  display: none !important;',
    '}',
  ].join('\n');

  const CHAOXING_CSS = [
    /* Preserve chapter outline tree & player iframe while hiding top/bottom promo banners */
    '.cx-promo-banner,',
    '.floating-app-banner,',
    '.adv-banner {',
    '  display: none !important;',
    '}',
  ].join('\n');

  const chunks = [CLEAN_SNAP_CSS];
  if (!host) {
    chunks.push(YT_CSS, BILI_CSS);
  } else if (matchHost('youtube.com') || matchHost('youtu.be')) {
    chunks.push(YT_CSS);
  } else if (matchHost('bilibili.com') || matchHost('b23.tv')) {
    chunks.push(BILI_CSS);
  } else if (matchHost('icourse163.org') || matchHost('study.163.com')) {
    chunks.push(MOOC_CSS);
  } else if (matchHost('xuetangx.com')) {
    chunks.push(XUETANGX_CSS);
  } else if (matchHost('chaoxing.com')) {
    chunks.push(CHAOXING_CSS);
  }

  const findHealthyVideo = () => {
    if (typeof document.querySelectorAll !== 'function') return null;
    const videos = document.querySelectorAll('video');
    for (let i = 0; i < videos.length; i += 1) {
      const v = videos[i];
      if (!v || typeof v.getBoundingClientRect !== 'function') continue;
      const r = v.getBoundingClientRect();
      if (r && r.width >= 120 && r.height >= 90) return v;
    }
    return null;
  };

  const preVideo = findHealthyVideo();
  const cssText = chunks.join('\n');
  let style = existing;
  if (!style) {
    style = document.createElement('style');
    style.id = STYLE_ID;
    (document.head || root).appendChild(style);
  }
  if (style.textContent !== cssText) {
    style.textContent = cssText;
  }

  // Self-fallback guard: if applying CSS collapsed a healthy main <video>, back out immediately
  if (preVideo) {
    const afterRect = preVideo.getBoundingClientRect();
    const cs = typeof getComputedStyle === 'function' ? getComputedStyle(preVideo) : null;
    const hidden =
      !afterRect ||
      afterRect.width < 120 ||
      afterRect.height < 90 ||
      (cs && (cs.display === 'none' || cs.visibility === 'hidden'));
    if (hidden) {
      style.remove();
      root.removeAttribute('data-lucern-focus-mode');
      window.__lucernFocusMode = { enabled: false, autoFallback: true };
      return { focusMode: false, autoFallback: true };
    }
  }

  root.setAttribute('data-lucern-focus-mode', 'on');
  window.__lucernFocusMode = { enabled: true, host };
  return { focusMode: true };
}
