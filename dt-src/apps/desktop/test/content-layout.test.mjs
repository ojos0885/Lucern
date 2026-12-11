import test from 'node:test';
import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { attachContentLayout } from '../src/content-layout.mjs';

const tick = () => new Promise(resolve => setImmediate(resolve));
function fixture() {
  const win = new EventEmitter();
  win.minimized = true;
  win.bounds = { width: 0, height: 0 };
  win.destroyed = false;
  win.isMinimized = () => win.minimized;
  win.isDestroyed = () => win.destroyed;
  win.getContentBounds = () => win.bounds;
  const rects = [];
  let view = { setBounds: rect => rects.push(rect) };
  const layout = attachContentLayout(win, () => view, 44);
  return { win, rects, layout, replaceView: next => { view = next; } };
}
test('restoring a view attached while minimized lays it out without resize', async () => {
  const {win,rects,layout}=fixture();
  layout(); assert.equal(rects.length,0);
  win.minimized=false;
  win.emit('restore');
  win.bounds={width:1360,height:860};
  await tick();
  assert.deepEqual(rects.at(-1),{x:0,y:44,width:1360,height:816});
});
test('tray show uses current view and valid bounds, not a stale view', async () => {
  const {win,rects,layout,replaceView}=fixture();
  win.minimized=false; win.bounds={width:900,height:620};layout();
  const next=[];replaceView({setBounds:r=>next.push(r)});
  win.emit('show'); await tick();
  assert.equal(rects.length,1);
  assert.deepEqual(next.at(-1),{x:0,y:44,width:900,height:576});
});
test('destroyed windows and pending reveal callbacks do not mutate a view', async () => {
  const {win,rects}=fixture();
  win.emit('restore');win.destroyed=true;win.emit('closed');
  await tick();
  assert.equal(rects.length,0);assert.equal(win.listenerCount('show'),0);
});
