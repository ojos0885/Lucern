import { describe, expect, it } from "vitest";
import {
  imageBoxesFromOperatorList,
  pageImageBoxes,
} from "@/lib/pdf-page-geometry";

describe("picture hotspots", () => {
  it("comes from the operator list transformation matrix", () => {
    const ops = {
      save: 10,
      restore: 11,
      transform: 12,
      paintImageXObject: 85,
      paintInlineImageXObject: 86,
      paintImageMaskXObject: 87,
    };
    const list = {
      fnArray: [ops.transform, ops.paintImageXObject],
      argsArray: [[100, 0, 0, 50, 20, 30], ["img1", 100, 50]],
    };
    const boxes = imageBoxesFromOperatorList(list, ops, {
      width: 200,
      height: 100,
      transform: [1, 0, 0, -1, 0, 100],
    });
    expect(boxes.length).toBeGreaterThan(0);
    for (const box of boxes) {
      expect(box.x0).toBeGreaterThanOrEqual(0);
      expect(box.x1).toBeLessThanOrEqual(1);
      expect(box.y0).toBeGreaterThanOrEqual(0);
      expect(box.y1).toBeLessThanOrEqual(1);
    }
  });

  it("returns nothing for a page with no pictures", () => {
    const boxes = imageBoxesFromOperatorList(
      { fnArray: [10], argsArray: [[]] },
      { paintImageXObject: 85 },
      { width: 200, height: 100, transform: [1, 0, 0, -1, 0, 100] },
    );
    expect(boxes).toEqual([]);
  });

  it("keeps a form's pictures when the form omits its Matrix", async () => {
    const ops = {
      save: 10,
      restore: 11,
      transform: 12,
      paintFormXObjectBegin: 13,
      paintFormXObjectEnd: 14,
      paintImageXObject: 85,
    };
    const list = {
      fnArray: [
        ops.paintFormXObjectBegin,
        ops.transform,
        ops.paintImageXObject,
        ops.paintFormXObjectEnd,
        ops.transform,
        ops.paintImageXObject,
      ],
      argsArray: [
        [null, [0, 0, 200, 100]],
        [100, 0, 0, 50, 20, 30],
        ["inside"],
        [],
        [100, 0, 0, 50, 100, 40],
        ["outside"],
      ],
    };
    const viewport = { width: 200, height: 100, transform: [1, 0, 0, -1, 0, 100] };

    expect(() =>
      imageBoxesFromOperatorList(list, ops, viewport),
    ).not.toThrow();

    const page = {
      getViewport: () => viewport,
      getOperatorList: async () => list,
    };
    const boxes = await pageImageBoxes(page, ops);
    expect(boxes).toHaveLength(2);
    const inside = boxes.find((box) => box.x0 < 0.25 && box.x1 < 0.7);
    const outside = boxes.find((box) => box.x0 >= 0.5);
    expect(inside).toBeDefined();
    expect(outside).toBeDefined();
    expect(inside!.x0).toBeCloseTo(0.1, 2);
    expect(inside!.x1).toBeCloseTo(0.6, 2);
    expect(outside!.x0).toBeCloseTo(0.5, 2);
    expect(outside!.x1).toBeCloseTo(1, 2);
  });
});
