const $ = id => document.getElementById(id);
const root = document.documentElement;
const searchParams = new URLSearchParams(window.location.search);
const initialTheme = searchParams.get('theme');
const initialLang = searchParams.get('lang');
if (window.desktop?.platform) root.dataset.platform = window.desktop.platform;
if (initialTheme === 'dark' || initialTheme === 'light') root.dataset.theme = initialTheme;
if (initialLang) root.lang = initialLang;

let domReady = false;
let latestStatus;

function render(view) {
  if (!view) return;
  root.lang = view.language;
  root.dataset.theme = view.theme;
  root.dataset.phase = view.phase;
  const retryEl = $('retry');
  const logsEl = $('logs');
  if (retryEl) retryEl.textContent = view.retry;
  if (logsEl) logsEl.textContent = view.logs;
  const problem = view.phase === 'error' || view.phase === 'stopped';
  const problemEl = $('problem');
  if (problemEl) problemEl.hidden = !problem;
  const footerEl = $('splash-footer');
  if (footerEl) footerEl.hidden = problem;
  const statusEl = $('status-text');
  if (statusEl) statusEl.textContent = problem ? '' : (view.message || '');
  const titleEl = $('problem-title');
  const bodyEl = $('problem-body');
  const detailEl = $('problem-detail');
  if (titleEl) titleEl.textContent = view.title;
  if (bodyEl) bodyEl.textContent = view.message;
  if (detailEl) detailEl.textContent = view.detail;
}

window.desktop?.onStatus(state => {
  latestStatus = state;
  if (domReady) render(state);
});

function init() {
  domReady = true;
  if (latestStatus) render(latestStatus);
  window.desktop?.status().then(render);
  $('retry')?.addEventListener('click', () => window.desktop?.restart());
  $('logs')?.addEventListener('click', () => window.desktop?.logs());
  $('splash-close')?.addEventListener('click', () => window.close());
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', init, { once: true });
} else {
  init();
}
