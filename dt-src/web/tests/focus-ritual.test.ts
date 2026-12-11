import assert from "node:assert/strict";
import test from "node:test";
import {
  captureDistractionNote,
  completeShutdownCeremony,
  computeRemainingSeconds,
  finishFocusRitual,
  getFocusRitualSnapshot,
  resetFocusRitualForTests,
  startFocusRitual,
  toggleDistractionResolved,
} from "@/lib/focus-ritual";

test("Focus ritual transitions cleanly through Start -> Flow + Distraction Park -> Shutdown -> Seal", () => {
  resetFocusRitualForTests();
  const started = startFocusRitual({
    goalTitle: "精读 Transformer 第 2 节",
    durationMin: 25,
    soundPresetId: "rainy_night",
  });
  assert.equal(started.phase, "focusing");
  assert.equal(started.durationMin, 25);
  assert.ok(started.startedAt && started.startedAt > 0);
  assert.equal(computeRemainingSeconds(started, started.startedAt + 60_000), 24 * 60);

  const parked = captureDistractionNote("晚饭后查一下论文附录 B");
  assert.equal(parked.distractions.length, 1);
  assert.equal(parked.distractions[0].resolved, false);

  const toggled = toggleDistractionResolved(parked.distractions[0].id);
  assert.equal(toggled.distractions[0].resolved, true);

  const finished = finishFocusRitual((started.startedAt ?? Date.now()) + 15 * 60_000);
  assert.equal(finished.phase, "shutdown");
  assert.equal(finished.completedSessions, 1);
  assert.ok(finished.totalFocusMinutes >= 15);

  const sealed = completeShutdownCeremony();
  assert.equal(sealed.phase, "idle");
  assert.equal(getFocusRitualSnapshot().completedSessions, 1);
});
