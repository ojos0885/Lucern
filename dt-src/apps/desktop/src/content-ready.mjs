export const DESKTOP_USABLE_SELECTOR = [
  'textarea',
  '[contenteditable="true"]',
  'input[type="password"]',
  '[data-testid="wizard-skip-to-app-btn"]',
  '[data-testid="first-run-model-wizard"] button',
  '[data-app-ready="true"] nav a[href]',
  'main.dt-app-main :is(button, a[href], input)',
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

// WebContentsView can have a visible learning control before Windows supplies
// a display surface. Request a real Chromium composited frame in that case.
export async function captureControlPixels(contents, rect, decode) {
  try {
    return (await contents.capturePage(rect)).toBitmap();
  } catch (error) {
    const debuggerSession = contents.debugger;
    if (!debuggerSession || debuggerSession.isAttached() || contents.isDevToolsOpened()) throw error;
    debuggerSession.attach('1.3');
    try {
      const { cssVisualViewport } = await debuggerSession.sendCommand('Page.getLayoutMetrics');
      const clip = { ...rect, x: rect.x + cssVisualViewport.pageX, y: rect.y + cssVisualViewport.pageY, scale: 1 };
      const { data } = await debuggerSession.sendCommand('Page.captureScreenshot', {
        format: 'png', fromSurface: true, captureBeyondViewport: false, clip,
      });
      if (!data || data.length > 524288) throw new Error('Invalid startup control frame');
      const png = Buffer.from(data, 'base64');
      if (decode) return decode(png);
      const { nativeImage } = await import('electron');
      return nativeImage.createFromBuffer(png).toBitmap();
    } finally {
      if (debuggerSession.isAttached()) debuggerSession.detach();
    }
  }
}

export function isControlRect(rect) {
  return rect && [rect.x, rect.y, rect.width, rect.height].every(Number.isInteger) &&
    rect.x >= 0 && rect.y >= 0 && rect.width >= 1 && rect.width <= 256 && rect.height >= 1 && rect.height <= 96;
}

export async function hasControlPixels(contents, rect) {
  if (!isControlRect(rect) || contents.isDestroyed()) return false;
  // At fractional display scales the outermost device pixels may belong to
  // the page background. Sample inside the control on both paint paths.
  const dx = rect.width >= 6 ? 2 : 0;
  const dy = rect.height >= 6 ? 2 : 0;
  const bitmap = await captureControlPixels(contents, {
    x: rect.x + dx, y: rect.y + dy, width: rect.width - 2 * dx, height: rect.height - 2 * dy,
  });
  let first;
  for (let i = 0; i + 3 < bitmap.length; i += 4) {
    if (!bitmap[i + 3]) continue;
    const rgb = (bitmap[i] << 16) | (bitmap[i + 1] << 8) | bitmap[i + 2];
    if (first === undefined) first = rgb;
    else if (first !== rgb) return true;
  }
  return false;
}

// Runs in the renderer. A minimized window may have a zero-sized viewport.
// For visible documents only a hit-tested, viewport-clipped control qualifies.
function usableControl(selector, settlingSelector) {
  if (document.querySelector?.(settlingSelector)) return null;
  for (const el of document.querySelectorAll(selector)) {
    if (el.disabled || el.readOnly || el.closest(':disabled, [inert], [aria-disabled="true"], [aria-hidden="true"]')) continue;
    const style = getComputedStyle(el);
    if (style.display === 'none' || style.visibility !== 'visible' || style.opacity === '0') continue;
    if (document.hidden && (!innerWidth || !innerHeight)) return 'hidden';
    const rect = el.getBoundingClientRect();
    if (!(rect.width > 0 && rect.height > 0)) continue;
    if (document.hidden) return 'hidden';
    const left = Math.max(0, rect.left), right = Math.min(innerWidth, rect.right);
    const top = Math.max(0, rect.top), bottom = Math.min(innerHeight, rect.bottom);
    if (right <= left || bottom <= top || el.checkVisibility?.({ opacityProperty: true }) === false ||
        !el.contains(document.elementFromPoint((left + right) / 2, (top + bottom) / 2))) continue;
    const x = Math.floor(left), y = Math.floor(top);
    return { x, y, width: Math.min(256, Math.ceil(right) - x), height: Math.min(96, Math.ceil(bottom) - y) };
  }
  return null;
}

export async function afterDesktopContentPaint(contents, timeout = 4000) {
  if (contents.isDestroyed()) return false;
  const inspect = `(${usableControl})(${JSON.stringify(DESKTOP_USABLE_SELECTOR)}, ${JSON.stringify(DESKTOP_SETTLING_SELECTOR)})`;
  let expired = false;
  let watchdog, frameTimer;
  const deadline = new Promise(resolve => {
    watchdog = setTimeout(() => { expired = true; resolve(false); }, timeout);
  });
  const live = () => !expired && !contents.isDestroyed();
  const waitForControl = () => contents.executeJavaScript(`new Promise(resolve => {
    let hiddenTimer;
    const finish = result => {
      observer.disconnect();
      document.removeEventListener?.('visibilitychange', check);
      clearTimeout(hiddenTimer);
      clearTimeout(timer);
      resolve(result);
    };
    const check = () => {
      const control = ${inspect};
      if (control === 'hidden') {
        hiddenTimer ??= setTimeout(() => {
          hiddenTimer = undefined;
          if (${inspect} === 'hidden') finish(true);
        }, Math.min(120, Math.max(0, ${JSON.stringify(timeout)} - 10)));
        return;
      }
      clearTimeout(hiddenTimer);
      hiddenTimer = undefined;
      if (control) finish(control);
    };
    const observer = new MutationObserver(check);
    const timer = setTimeout(() => finish(false), ${JSON.stringify(timeout)});
    observer.observe(document.documentElement, { childList: true, subtree: true, attributes: true });
    document.addEventListener?.('visibilitychange', check);
    check();
  })`);
  const verify = async () => {
    let frames;
    while (live()) {
      const control = await waitForControl();
      if (!live() || !control) return false;
      if (control === true) return true; // Rechecked while hidden.
      // Windows can park a visible child's rAF under an opacity-zero parent.
      // Time it in the host; keep at most one outstanding frame pair per page.
      frames ??= contents.executeJavaScript(`new Promise(resolve => requestAnimationFrame(() =>
        requestAnimationFrame(() => resolve(!document.hidden && Boolean(${inspect})))))`);
      const painted = await Promise.race([frames, new Promise(resolve => {
        frameTimer = setTimeout(() => resolve(null), 300);
      })]);
      clearTimeout(frameTimer);
      if (!live()) return false;
      if (painted !== null) {
        if (painted === true) return true;
        frames = undefined;
        continue;
      }
      const rect = await contents.executeJavaScript(inspect);
      if (!live() || !isControlRect(rect)) continue;
      if (!await hasControlPixels(contents, rect).catch(() => false) || !live()) continue;
      // A gate or an overlay may have replaced the control during capture.
      const current = await contents.executeJavaScript(inspect);
      if (isControlRect(current) && ['x', 'y', 'width', 'height'].every(key => current[key] === rect[key])) return true;
    }
    return false;
  };
  try { return await Promise.race([verify().catch(() => false), deadline]) === true && live(); }
  finally { expired = true; clearTimeout(watchdog); clearTimeout(frameTimer); }
}
