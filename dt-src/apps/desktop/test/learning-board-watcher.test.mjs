import test from 'node:test';
import assert from 'node:assert/strict';
import {
  computeDHash64FromGray,
  computeGridLumaDelta,
  computeLaplacianSharpness,
  createAutoBoardWatcher,
  hammingDistance64,
} from '../src/learning-board-watcher.mjs';

function makeSlideGray(width, height, variant = 0) {
  const gray = new Uint8Array(width * height);
  for (let y = 0; y < height; y += 1) {
    for (let x = 0; x < width; x += 1) {
      if (variant === 0) {
        // Left-aligned dense equation block on light slide
        const inLeftBlock = x >= 6 && x <= Math.floor(width * 0.55) && y % 5 < 2;
        gray[y * width + x] = inLeftBlock ? 20 : 235;
      } else if (variant === 1) {
        // Dark blackboard with right-side diagram & tilted gradient
        const inRightBox = x >= Math.floor(width * 0.45) && x <= width - 6 && y >= 8 && y <= height - 8;
        gray[y * width + x] = inRightBox ? 225 : (x + y) % 11 === 0 ? 180 : 30;
      } else {
        // Uniform gray
        gray[y * width + x] = 128;
      }
    }
  }
  return gray;
}

test('computeDHash64FromGray and computeGridLumaDelta detect real slide flips cleanly', () => {
  const slideA = makeSlideGray(96, 54, 0);
  const slideB = makeSlideGray(96, 54, 1);
  const hashA = computeDHash64FromGray(slideA, 96, 54);
  const hashB = computeDHash64FromGray(slideB, 96, 54);

  assert.equal(hammingDistance64(hashA, hashA), 0);
  assert.ok(hammingDistance64(hashA, hashB) >= 7, 'different slides should diverge in dHash');
  assert.ok(computeGridLumaDelta(slideA, slideB, 96, 54) >= 14, 'grid luma delta should spike on flip');
  assert.ok(computeLaplacianSharpness(slideA, 96, 54) > computeLaplacianSharpness(makeSlideGray(96, 54, 2), 96, 54));
});

test('AutoBoardWatcher captures on slide flip in NORMAL+playing and pauses on PRESSURE or static scene', async () => {
  const slideA = makeSlideGray(96, 54, 0);
  const slideB = makeSlideGray(96, 54, 1);
  let activeSlide = slideA;
  let guardLevel = 'NORMAL';
  let playing = true;
  const emitted = [];

  const watcher = createAutoBoardWatcher({
    getContext: () => ({
      visible: true,
      minimized: false,
      playing,
      resourceGuardLevel: guardLevel,
      lectureKey: 'bili:BV1xx:p1',
    }),
    captureCoarseGray: async () => ({ gray: activeSlide, width: 96, height: 54 }),
    captureFullBoard: async () => ({ base64: 'AAA=', mimeType: 'image/jpeg', seconds: 42 }),
    onBoardCaptured: (frame) => emitted.push(frame),
    settleMs: 0,
    cooldownMs: 0,
    maxFramesPerLecture: 60,
  });

  // 1. Initial slide captured
  const r1 = await watcher.tickOnce();
  assert.equal(r1.captured, true);
  assert.equal(emitted.length, 1);

  // 2. Same static slide skipped (0 redundant captures)
  const r2 = await watcher.tickOnce();
  assert.equal(r2.captured, false);
  assert.equal(r2.reason, 'static_scene');

  // 3. PRESSURE immediately pauses auto-board capture (D-VID-3)
  activeSlide = slideB;
  guardLevel = 'PRESSURE';
  const r3 = await watcher.tickOnce();
  assert.equal(r3.captured, false);
  assert.equal(r3.reason, 'resource_pressure');

  // 4. Back to NORMAL captures the new slide
  guardLevel = 'NORMAL';
  const r4 = await watcher.tickOnce();
  assert.equal(r4.captured, true);
  assert.equal(emitted.length, 2);

  // 5. Paused video skips cleanly
  playing = false;
  const r5 = await watcher.tickOnce();
  assert.equal(r5.captured, false);
  assert.equal(r5.reason, 'inactive');
});
