export const DESKTOP_USABLE_SELECTOR = [
  'textarea',
  '[contenteditable="true"]',
  'input[type="password"]',
  '[data-testid="wizard-skip-to-app-btn"]',
  '[data-testid="first-run-model-wizard"] button',
  '[data-app-ready="true"] nav a[href]',
  '.dt-app-main main :is(button, a[href], input)',
  '[data-reading-workspace] :is(button, a[href], input)',
  '[data-settings-shell] :is(button, a[href], input)',
].join(', ');

export const DESKTOP_SETTLING_SELECTOR = [
  '[data-workspace-gate-pending="true"]',
  '[data-llm-setup-pending="true"]',
  '[data-onboarding-loading="true"]',
  '[data-onboarding-chrome-pending="true"]',
].join(', ');

export async function afterDesktopContentPaint(contents, timeout = 4000) {
  if (contents.isDestroyed()) return false;
  const selectorJson = JSON.stringify(DESKTOP_USABLE_SELECTOR);
  const settlingJson = JSON.stringify(DESKTOP_SETTLING_SELECTOR);
  let watchdog;
  const deadline = new Promise(resolve => { watchdog = setTimeout(() => resolve(false), timeout); });
  const renderer = contents.executeJavaScript(`new Promise(resolve => {
    const settling = () => Boolean(document.querySelector?.(${settlingJson}));
    const usable = () => !document.hidden && !settling() && [...document.querySelectorAll(${selectorJson})].some(el => {
      const rect = el.getBoundingClientRect();
      const style = getComputedStyle(el);
      const x = (Math.max(0, rect.left) + Math.min(innerWidth, rect.right)) / 2;
      const y = (Math.max(0, rect.top) + Math.min(innerHeight, rect.bottom)) / 2;
      return el.contains(document.elementFromPoint(x, y)) && !el.disabled && !el.readOnly && !el.closest('[inert], [aria-hidden="true"]') &&
        style.visibility === 'visible' && style.opacity !== '0' && rect.width > 0 && rect.height > 0 &&
        rect.right > 0 && rect.bottom > 0 && rect.left < innerWidth && rect.top < innerHeight;
    });
    let finished = false;
    const finish = painted => {
      if (finished) return;
      finished = true;
      observer.disconnect();
      clearTimeout(timer);
      resolve(painted);
    };
    let scheduled = false;
    const check = () => {
      if (scheduled || !usable()) return;
      scheduled = true;
      requestAnimationFrame(() => requestAnimationFrame(() => {
        scheduled = false;
        if (usable()) finish(true);
      }));
    };
    const observer = new MutationObserver(check);
    const timer = setTimeout(() => finish(false), ${JSON.stringify(timeout)});
    observer.observe(document.documentElement, { childList: true, subtree: true, attributes: true });
    check();
  })`).catch(() => false);
  try { return await Promise.race([renderer, deadline]) === true && !contents.isDestroyed(); }
  finally { clearTimeout(watchdog); }
}
