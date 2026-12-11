import test from "node:test";
import assert from "node:assert/strict";
import {
  cropLayout,
  imageBoxesFromOperatorList,
  inkBoxFromPixels,
} from "../lib/pdf-page-geometry";
import { canvasPixelRatio, cropsPageMargins } from "../lib/reading-zoom";

test("image boxes come from the operator list transformation matrix", () => {
  const ops = {
    save: 10,
    restore: 11,
    transform: 12,
    paintFormXObjectBegin: 13,
    paintFormXObjectEnd: 14,
    paintImageXObject: 85,
    paintInlineImageXObject: 86,
    paintImageMaskXObject: 87,
  };
  const viewport = {
    width: 600,
    height: 800,
    transform: [1, 0, 0, -1, 0, 800],
  };
  const boxes = imageBoxesFromOperatorList(
    {
      fnArray: [ops.transform, ops.paintImageXObject],
      argsArray: [[300, 0, 0, 400, 150, 200], ["img", 10, 10]],
    },
    ops,
    viewport,
  );
  assert.equal(boxes.length, 1);
  const [box] = boxes;
  assert.ok(Math.abs(box.x0 - 0.25) < 0.001, `x0 was ${box.x0}`);
  assert.ok(Math.abs(box.y0 - 0.25) < 0.001, `y0 was ${box.y0}`);
  assert.ok(Math.abs(box.x1 - 0.75) < 0.001, `x1 was ${box.x1}`);
  assert.ok(Math.abs(box.y1 - 0.75) < 0.001, `y1 was ${box.y1}`);
});

test("a page-filling picture is not a click target", () => {
  const ops = { transform: 12, paintImageXObject: 85 };
  const viewport = { width: 600, height: 800, transform: [1, 0, 0, -1, 0, 800] };
  const boxes = imageBoxesFromOperatorList(
    {
      fnArray: [ops.transform, ops.paintImageXObject],
      argsArray: [[600, 0, 0, 800, 0, 0], ["scan", 10, 10]],
    },
    ops,
    viewport,
  );
  assert.deepEqual(boxes, []);

  const partial = imageBoxesFromOperatorList(
    {
      fnArray: [ops.transform, ops.paintImageXObject],
      argsArray: [[600, 0, 0, 500, 0, 0], ["figure", 10, 10]],
    },
    ops,
    viewport,
  );
  assert.equal(partial.length, 1);
});

test("pictures inside an annotation stream are not page-space targets", () => {
  const ops = {
    transform: 12,
    paintImageXObject: 85,
    beginAnnotation: 80,
    endAnnotation: 81,
  };
  const viewport = { width: 600, height: 800, transform: [1, 0, 0, -1, 0, 800] };
  const boxes = imageBoxesFromOperatorList(
    {
      fnArray: [
        ops.beginAnnotation,
        ops.transform,
        ops.paintImageXObject,
        ops.endAnnotation,
      ],
      argsArray: [
        [],
        [100, 0, 0, 100, 10, 10],
        ["stamp", 10, 10],
        [],
      ],
    },
    ops,
    viewport,
  );
  assert.deepEqual(boxes, []);
});

test("restoring the matrix keeps pictures where they belong", () => {
  const ops = {
    save: 10,
    restore: 11,
    transform: 12,
    paintImageXObject: 85,
  };
  const viewport = {
    width: 600,
    height: 800,
    transform: [1, 0, 0, -1, 0, 800],
  };
  const boxes = imageBoxesFromOperatorList(
    {
      fnArray: [
        ops.save,
        ops.transform,
        ops.paintImageXObject,
        ops.restore,
        ops.transform,
        ops.paintImageXObject,
      ],
      argsArray: [
        [],
        [300, 0, 0, 400, 0, 0],
        ["left", 10, 10],
        [],
        [200, 0, 0, 200, 300, 400],
        ["right", 10, 10],
      ],
    },
    ops,
    viewport,
  );
  assert.deepEqual(
    boxes.map((box) => [
      Number(box.x0.toFixed(3)),
      Number(box.y0.toFixed(3)),
      Number(box.x1.toFixed(3)),
      Number(box.y1.toFixed(3)),
    ]),
    [
      [0, 0.5, 0.5, 1],
      [0.5, 0.25, 0.833, 0.5],
    ],
  );
});

test("inkBoxFromPixels trims generous margins and ignores blank pages", () => {
  const w = 100;
  const h = 100;
  const blank = new Uint8ClampedArray(w * h * 4).fill(255);
  assert.equal(inkBoxFromPixels(blank, w, h), null);

  const bordered = new Uint8ClampedArray(w * h * 4).fill(255);
  for (let y = 20; y < 80; y += 1) {
    for (let x = 25; x < 75; x += 1) {
      const idx = (y * w + x) * 4;
      bordered[idx] = 20;
      bordered[idx + 1] = 20;
      bordered[idx + 2] = 20;
    }
  }
  const box = inkBoxFromPixels(bordered, w, h);
  assert.ok(box);
  assert.ok(box.x0 > 0.2 && box.x0 < 0.26);
  assert.ok(box.x1 > 0.74 && box.x1 < 0.8);
  assert.ok(box.y0 > 0.16 && box.y0 < 0.21);
  assert.ok(box.y1 > 0.79 && box.y1 < 0.85);
});

test("cropLayout expands fullWidth proportionally to trimmed horizontal span", () => {
  const uncropped = cropLayout(600, 1.5, { x0: 0.2, y0: 0.1, x1: 0.7, y1: 0.8 }, false);
  assert.equal(uncropped.width, 600);
  assert.equal(uncropped.fullWidth, 600);
  assert.equal(uncropped.offsetX, 0);

  const cropped = cropLayout(600, 1.5, { x0: 0.2, y0: 0.1, x1: 0.7, y1: 0.8 }, true);
  assert.equal(cropped.width, 600);
  assert.equal(cropped.fullWidth, 1200);
  assert.equal(cropped.fullHeight, 1800);
  assert.equal(cropped.offsetX, -240);
  assert.equal(cropped.offsetY, -180);
  assert.equal(cropped.height, 1260);
  assert.equal(cropsPageMargins("fit-text"), true);
  assert.equal(cropsPageMargins("fit-page"), false);
  assert.ok(canvasPixelRatio(12000, 12000, 2) < 1);
});
