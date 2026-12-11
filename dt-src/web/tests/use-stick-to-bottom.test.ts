import assert from "node:assert/strict";
import test from "node:test";
import {
  computeMessageWindow,
  evaluateStickToBottom,
} from "@/lib/use-stick-to-bottom";

test("evaluateStickToBottom yields immediately when user scrolls upward past threshold", () => {
  const atBottom = evaluateStickToBottom(
    { scrollTop: 960, scrollHeight: 1500, clientHeight: 500 },
    48,
  );
  assert.equal(atBottom.isAtBottom, true);
  assert.equal(atBottom.distanceFromBottom, 40);

  const scrolledUp = evaluateStickToBottom(
    { scrollTop: 720, scrollHeight: 1500, clientHeight: 500 },
    48,
  );
  assert.equal(scrolledUp.isAtBottom, false);
  assert.equal(scrolledUp.distanceFromBottom, 280);
});

test("computeMessageWindow progressively windows threads exceeding initialWindow", () => {
  assert.deepEqual(computeMessageWindow(18, 0, 40), {
    startIndex: 0,
    hiddenCount: 0,
    isWindowed: false,
  });
  assert.deepEqual(computeMessageWindow(95, 0, 40), {
    startIndex: 55,
    hiddenCount: 55,
    isWindowed: true,
  });
  assert.deepEqual(computeMessageWindow(95, 40, 40), {
    startIndex: 15,
    hiddenCount: 15,
    isWindowed: true,
  });
});
