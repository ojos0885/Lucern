import assert from "node:assert/strict";
import test from "node:test";
import {
  resolveCelebrationConfig,
  triggerCelebrationBurst,
} from "@/lib/celebration-particles";

test("resolveCelebrationConfig returns themed palettes and safe no-op outside browser", () => {
  const boss = resolveCelebrationConfig("boss_defeat");
  assert.ok(boss.particleCount >= 40);
  assert.ok(boss.colors.length >= 4);

  const seal = resolveCelebrationConfig("daily_seal");
  assert.ok(seal.colors.includes("#b91c1c"));

  // In Node test environment without DOM/window, returns false safely without throwing
  assert.equal(triggerCelebrationBurst("level_up"), false);
});
