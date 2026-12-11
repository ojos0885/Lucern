import test from 'node:test';
import assert from 'node:assert/strict';
import { applyFocusMode, FOCUS_STYLE_ID } from '../src/learning-focus-css.mjs';

function createFakeDom({ videoRect } = {}) {
  const nodes = new Map();
  const attrs = new Map();
  const head = {
    appendChild(el) {
      nodes.set(el.id, el);
      return el;
    },
  };
  const documentElement = {
    setAttribute(name, value) {
      attrs.set(name, String(value));
    },
    getAttribute(name) {
      return attrs.get(name) ?? null;
    },
    removeAttribute(name) {
      attrs.delete(name);
    },
    appendChild(el) {
      nodes.set(el.id, el);
      return el;
    },
  };
  let rectCall = 0;
  const fakeVideo = videoRect
    ? {
        getBoundingClientRect() {
          rectCall += 1;
          return typeof videoRect === 'function' ? videoRect(rectCall) : videoRect;
        },
      }
    : null;
  const doc = {
    documentElement,
    head,
    getElementById(id) {
      return nodes.get(id) ?? null;
    },
    querySelectorAll(sel) {
      if (sel === 'video' && fakeVideo) return [fakeVideo];
      return [];
    },
    createElement(tag) {
      const el = {
        tagName: tag.toUpperCase(),
        id: '',
        textContent: '',
        remove() {
          nodes.delete(this.id);
        },
      };
      return el;
    },
  };
  return { doc, nodes, attrs };
}

test('Focus Mode 2.0 injects domain-bucketed lucern-* rules and restores cleanly on toggle off', () => {
  assert.equal(FOCUS_STYLE_ID, 'lucern-focus-mode-style');
  const { doc, nodes, attrs } = createFakeDom();
  const prevDoc = globalThis.document;
  const prevWin = globalThis.window;
  globalThis.document = doc;
  globalThis.window = {};
  try {
    // YouTube bucket
    const ytRes = applyFocusMode({ focusMode: true, reveal: false, hostname: 'www.youtube.com' });
    assert.deepEqual(ytRes, { focusMode: true });
    assert.equal(attrs.get('data-lucern-focus-mode'), 'on');
    const ytStyle = nodes.get(FOCUS_STYLE_ID);
    assert.ok(ytStyle, 'style node injected');
    assert.match(ytStyle.textContent, /#comments/);
    assert.match(ytStyle.textContent, /data-lucern-clean-snap="1"/);
    assert.doesNotMatch(ytStyle.textContent, /\.recommend-list-v1/);

    // Bilibili bucket (preserves .video-pod and #multi_page)
    const biliRes = applyFocusMode({ focusMode: true, reveal: false, hostname: 'www.bilibili.com' });
    assert.deepEqual(biliRes, { focusMode: true });
    const biliStyle = nodes.get(FOCUS_STYLE_ID);
    assert.match(biliStyle.textContent, /\.recommend-list-v1/);
    assert.match(biliStyle.textContent, /bili-comments/);
    assert.doesNotMatch(biliStyle.textContent, /\.video-pod|#multi_page/);

    // MOOC bucket
    applyFocusMode({ focusMode: true, reveal: false, hostname: 'www.icourse163.org' });
    assert.match(nodes.get(FOCUS_STYLE_ID).textContent, /\.j-course-recommend/);

    // Unknown trusted site receives only clean-snap rules without aggressive hiding
    applyFocusMode({ focusMode: true, reveal: false, hostname: 'lectures.example.edu' });
    const unknownCss = nodes.get(FOCUS_STYLE_ID).textContent;
    assert.match(unknownCss, /data-lucern-clean-snap="1"/);
    assert.doesNotMatch(unknownCss, /#comments|\.recommend-list-v1/);

    const revealResult = applyFocusMode({ focusMode: true, reveal: true, hostname: 'www.youtube.com' });
    assert.deepEqual(revealResult, { focusMode: false });
    assert.equal(nodes.has(FOCUS_STYLE_ID), false);
    assert.equal(attrs.has('data-lucern-focus-mode'), false);
  } finally {
    globalThis.document = prevDoc;
    globalThis.window = prevWin;
  }
});

test('Focus Mode 2.0 auto-falls back if CSS collapses the active <video>', () => {
  const { doc, nodes, attrs } = createFakeDom({
    videoRect: (call) => (call === 1 ? { width: 960, height: 540 } : { width: 0, height: 0 }),
  });
  const prevDoc = globalThis.document;
  const prevWin = globalThis.window;
  globalThis.document = doc;
  globalThis.window = {};
  try {
    const res = applyFocusMode({ focusMode: true, reveal: false, hostname: 'www.bilibili.com' });
    assert.deepEqual(res, { focusMode: false, autoFallback: true });
    assert.equal(nodes.has(FOCUS_STYLE_ID), false);
    assert.equal(attrs.has('data-lucern-focus-mode'), false);
  } finally {
    globalThis.document = prevDoc;
    globalThis.window = prevWin;
  }
});

test('applyFocusMode.toString() stays self-contained for Electron isolated world injection', () => {
  const src = applyFocusMode.toString();
  assert.doesNotMatch(src, /FOCUS_STYLE_ID/);
  assert.doesNotMatch(src, /politics|entertainment|keyword/i);
  const { doc } = createFakeDom();
  const prevDoc = globalThis.document;
  const prevWin = globalThis.window;
  globalThis.document = doc;
  globalThis.window = {};
  try {
    const fn = new Function(`return (${src});`)();
    assert.deepEqual(fn({ focusMode: true }), { focusMode: true });
    assert.deepEqual(fn({ focusMode: false }), { focusMode: false });
  } finally {
    globalThis.document = prevDoc;
    globalThis.window = prevWin;
  }
});
