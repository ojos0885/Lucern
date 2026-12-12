import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import test from 'node:test';
import vm from 'node:vm';

const mock = registerHooks({
  resolve(name, context, next) {
    if (name !== 'electron') return next(name, context);
    const exports = 'export const BrowserWindow={}, WebContentsView={}, ipcMain={}, session={}, app={};';
    return { shortCircuit: true, url: 'data:text/javascript,' + encodeURIComponent(exports) };
  },
});
const { createCaptureScope, setVisibilityMute, sampledSeconds, seekInView } =
  await import('../src/learning-browser.mjs');
mock.deregister();

function fixture() {
  const session = { setDisplayMediaRequestHandler(fn) { this.handler = fn; } };
  const contents = () => ({ session, mainFrame: {}, isDestroyed: () => false });
  const target = { owner: contents(), guest: contents(), navigationId: 1, visible: true };
  const scope = createCaptureScope(() => target);
  const request = (fn = session.handler, frame = target.owner.mainFrame) => {
    let answer;
    fn({ frame }, (value) => { answer = value; });
    return answer;
  };
  return { session, scope, target, request, contents };
}

test('five-second one-use arm is frame-bound and cannot silently escalate to loopback', (t) => {
  const { scope, target, request } = fixture();
  let now = 100;
  t.mock.method(Date, 'now', () => now);
  assert.equal(scope.arm({ mode: 'loopback' }), 'tab');
  assert.equal(request().audio, target.guest.mainFrame);
  assert.deepEqual(request(), {});
  scope.arm({ mode: 'loopback', confirmedLoopback: true });
  assert.equal(request().audio, 'loopback');
  scope.arm();
  now += 5000;
  assert.deepEqual(request(), {});
  scope.arm();
  assert.deepEqual(request(undefined, {}), {});
});

for (const change of ['owner', 'guest', 'navigation', 'hidden', 'dispose', 'suspend']) {
  test('revocation before capture on ' + change, () => {
    const { scope, target, session, request, contents } = fixture();
    scope.arm();
    const handler = session.handler;
    if (change === 'owner' || change === 'guest') target[change] = contents();
    else if (change === 'navigation') target.navigationId++;
    else if (change === 'hidden') target.visible = false;
    else scope.clear();
    assert.deepEqual(request(handler), {});
    scope.clear();
    assert.equal(session.handler, null);
  });
}

test('closing a previous owner cannot detach a newer window or consume a replacement grant', () => {
  const { scope, target, request, session } = fixture();
  scope.arm();
  const stale = session.handler;
  const replacement = createCaptureScope(() => target);
  replacement.arm();
  scope.clear();
  assert.deepEqual(request(stale), {});
  assert.equal(request().video, target.guest.mainFrame);
  replacement.arm();
  const previous = session.handler;
  replacement.arm();
  assert.deepEqual(request(previous), {});
  assert.equal(request().audio, target.guest.mainFrame);
});

test('repeated hide and suspend preserve manual mute on resume', () => {
  for (const muted of [true, false]) {
    let value = muted;
    const wc = { isDestroyed: () => false, isAudioMuted: () => value, setAudioMuted: next => { value = next; } };
    setVisibilityMute(wc, true);
    setVisibilityMute(wc, true);
    assert.equal(value, true);
    setVisibilityMute(wc, false);
    assert.equal(value, muted);
    value = !muted;
    setVisibilityMute(wc, false);
    assert.equal(value, !muted);
  }
});

test('title updates and missing probes do not produce placeholder zero, measured zero is real', () => {
  for (const sample of [null, { title: 'new', seconds: 0 }, { readyState: 0, currentTime: 0 },
    { readyState: 2, currentTime: NaN }, { readyState: 2, currentTime: null }]) {
    assert.equal(sampledSeconds(sample), undefined);
  }
  for (const currentTime of [0, 125]) assert.equal(sampledSeconds({ readyState: 2, currentTime }), currentTime);
});

function player() {
  const listeners = new Map();
  const make = (paused) => ({
    paused, currentTime: 2, duration: 300, readyState: 2, isConnected: true, currentSrc: 'video',
    getBoundingClientRect: () => ({ top: 0, left: 0, width: 640, height: 360, bottom: 360, right: 640 }),
    addEventListener: (name, callback) => listeners.set(name, callback),
    removeEventListener: (name) => listeners.delete(name),
  });
  const other = make(true);
  const active = make(false);
  const shadow = { querySelectorAll: selector => selector === 'video' ? [active] : [] };
  const document = { querySelectorAll: selector =>
    selector === 'video' ? [other] : selector === '*' ? [{ shadowRoot: shadow }] : [] };
  const window = { innerWidth: 800, innerHeight: 450, addEventListener() {}, removeEventListener() {} };
  const env = { window, document, location: { href: 'page' }, getComputedStyle: () => ({}), setTimeout, clearTimeout };
  const frame = { executeJavaScript: source => vm.runInNewContext(source, env) };
  let live = true;
  const seek = (seconds = 125, timeout = 600) =>
    seekInView(async () => ({ frame, probe: { best: {} } }), () => live, seconds, timeout);
  return { active, other, listeners, seek, navigate() { live = false; } };
}

test('no winning frame returns not_ready without fabricating requested seconds', async () => {
  const res = await seekInView(async () => ({}), () => true, 125, 30);
  assert.deepEqual(res, { ok: false, reason: 'not_ready' });
});

test('primary shadow video is both sought and measured, not the first video', async () => {
  const { active, other, seek } = player();
  const pending = seek();
  setTimeout(() => { active.currentTime = 125.6; }, 30);
  const result = await pending;
  assert.equal(result.ok, true);
  assert.equal(result.seconds, 125.6);
  assert.equal(other.currentTime, 2);
  const zero = await seek(0);
  assert.equal(zero.ok, true);
  assert.equal(zero.seconds, 0);
});

for (const reason of ['not_ready', 'timeout', 'target_changed', 'user_scrubbed', 'navigation']) {
  test('rejects unverified seek and removes listeners on ' + reason, async () => {
    const { active, seek, listeners, navigate } = player();
    if (reason === 'not_ready') active.readyState = 0;
    if (reason === 'timeout') active.seeking = true;
    const pending = seek(125, reason === 'not_ready' ? 60 : 350);
    setTimeout(() => {
      if (reason === 'navigation') navigate();
      if (reason === 'target_changed') active.currentSrc = 'replacement';
      if (reason === 'user_scrubbed') active.currentTime = 50;
    }, 20);
    const result = await pending;
    assert.equal(result.ok, false);
    assert.equal(result.reason, reason === 'navigation' ? 'target_changed' : reason);
    assert.equal(listeners.size, 0);
    if (reason === 'user_scrubbed') assert.equal(result.seconds, 50);
    if (reason === 'not_ready') assert.equal(active.currentTime, 2);
  });
}
