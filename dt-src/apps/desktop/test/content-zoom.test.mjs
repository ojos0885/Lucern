import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import test from 'node:test';
import { createContentZoom } from '../src/content-zoom.mjs';

function makeContents() {
  const emitter = new EventEmitter();
  let factor = 1;
  let mode = '';
  let destroyed = false;
  return Object.assign(emitter, {
    getMode() { return mode; },
    setZoomMode(next) { mode = next; },
    getZoomFactor() { return factor; },
    setZoomFactor(next) { factor = next; },
    isDestroyed() { return destroyed; },
    destroy() { destroyed = true; },
  });
}

test('createContentZoom restores saved factor, handles Ctrl+/- /0 & wheel zoom, and persists changes', () => {
  const saved = [];
  const zoom = createContentZoom(1.24, factor => saved.push(factor));
  assert.equal(zoom.factor, 1.25);

  const contents = makeContents();
  zoom.attach(contents);
  assert.equal(contents.getMode(), 'isolated');

  // Step before did-finish-load is ignored (prevents scaling before page mounts).
  zoom.step(1);
  assert.deepEqual(saved, []);

  contents.emit('did-finish-load');
  assert.equal(contents.getZoomFactor(), 1.25);

  // Ctrl+= (Windows menu-less zoom-in)
  let prevented = false;
  contents.emit('before-input-event', { preventDefault: () => { prevented = true; } }, {
    type: 'keyDown', control: true, shift: false, alt: false, key: '=', code: 'Equal',
  });
  assert.equal(prevented, true);
  assert.equal(contents.getZoomFactor(), 1.5);
  assert.equal(zoom.factor, 1.5);

  // Ctrl+Shift++ zoom-in clamps at 1.75
  contents.emit('before-input-event', { preventDefault: () => {} }, {
    type: 'keyDown', control: true, shift: true, alt: false, key: '+', code: 'Equal',
  });
  assert.equal(contents.getZoomFactor(), 1.75);
  contents.emit('before-input-event', { preventDefault: () => {} }, {
    type: 'keyDown', control: true, shift: false, alt: false, key: '+', code: 'NumpadAdd',
  });
  assert.equal(contents.getZoomFactor(), 1.75);

  // Ctrl+- zoom-out
  contents.emit('before-input-event', { preventDefault: () => {} }, {
    type: 'keyDown', control: true, shift: false, alt: false, key: '-', code: 'Minus',
  });
  assert.equal(contents.getZoomFactor(), 1.5);

  // Wheel zoom-changed event
  contents.emit('zoom-changed', {}, 'out');
  assert.equal(contents.getZoomFactor(), 1.25);

  // Ctrl+0 resets to 1.0
  contents.emit('before-input-event', { preventDefault: () => {} }, {
    type: 'keyDown', control: true, shift: false, alt: false, key: '0', code: 'Digit0',
  });
  assert.equal(contents.getZoomFactor(), 1);
  assert.deepEqual(saved, [1.5, 1.75, 1.75, 1.5, 1.25, 1]);

  // Reload reapplies current factor
  contents.setZoomFactor(0.5);
  contents.emit('did-finish-load');
  assert.equal(contents.getZoomFactor(), 1);
});

test('createContentZoom ignores invalid saved values and stale detached views', () => {
  const saved = [];
  const zoom = createContentZoom(Number.NaN, factor => saved.push(factor));
  assert.equal(zoom.factor, 1);

  const first = makeContents();
  const second = makeContents();
  zoom.attach(first);
  first.emit('did-finish-load');
  zoom.attach(second);
  second.emit('did-finish-load');

  // Stale first view cannot change zoom after second view attached.
  first.emit('zoom-changed', {}, 'in');
  assert.deepEqual(saved, []);
  assert.equal(second.getZoomFactor(), 1);

  // Destroyed view is ignored safely.
  second.destroy();
  zoom.step(1);
  assert.deepEqual(saved, []);
});
