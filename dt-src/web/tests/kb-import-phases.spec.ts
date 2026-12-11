import { describe, expect, it } from "vitest";

import { importPhaseSteps, IMPORT_PHASES, knownProgressPercent } from "@/lib/knowledge-helpers";

describe("import phase rail", () => {
  it("stays absent when the producer never reported phases", () => {
    expect(importPhaseSteps(null)).toBeNull();
    expect(importPhaseSteps({ stage: "processing_documents", percent: 40 })).toBeNull();
  });

  it("marks finished phases done, the running one current, the rest pending", () => {
    expect(
      importPhaseSteps({
        phase: "embedding",
        phase_started_at: 100,
        phase_seconds: { parsing: 1.2, chunking: 0.4 },
      }),
    ).toEqual([
      { phase: "parsing", state: "done", seconds: 1.2 },
      { phase: "chunking", state: "done", seconds: 0.4 },
      { phase: "embedding", state: "current" },
      { phase: "publishing", state: "pending" },
    ]);
  });

  it("shows every step done after completion (timings survive the last update)", () => {
    const steps = importPhaseSteps({
      phase_seconds: { parsing: 31.2, chunking: 0.6, embedding: 44.8, publishing: 1.3 },
    });
    expect(steps?.map((step) => step.state)).toEqual(["done", "done", "done", "done"]);
    expect(steps?.map((step) => step.seconds)).toEqual([31.2, 0.6, 44.8, 1.3]);
  });

  it("keeps the pipeline order as the single source", () => {
    expect(IMPORT_PHASES).toEqual(["parsing", "chunking", "embedding", "publishing"]);
  });

  it("a repeated active phase is current even when prior files contributed time", () => {
    expect(importPhaseSteps({ phase: "parsing", phase_seconds: { parsing: 20 } })?.[0])
      .toEqual({ phase: "parsing", state: "current", seconds: 20 });
  });

  it("does not display compatibility or stale percentages for explicit unknown totals", () => {
    expect(knownProgressPercent({ progress_known: false, progress_percent: 0 })).toBeUndefined();
    expect(knownProgressPercent({ progress_known: false, progress_percent: 100, current: 10, total: 10 })).toBeUndefined();
    expect(knownProgressPercent({})).toBeUndefined();
  });

  it("accepts measured zero and preserves valid historical percentages", () => {
    expect(knownProgressPercent({ progress_known: true, current: 0, total: 10 })).toBe(0);
    expect(knownProgressPercent({ progress_percent: 35 })).toBe(35);
    expect(knownProgressPercent({ current: 2, total: 5 })).toBe(40);
  });

  it("rejects invalid totals and invalid percentages", () => {
    expect(knownProgressPercent({ current: 10, total: 0 })).toBeUndefined();
    expect(knownProgressPercent({ current: 11, total: 10 })).toBeUndefined();
    expect(knownProgressPercent({ progress_percent: Number.NaN })).toBeUndefined();
    expect(knownProgressPercent({ progress_percent: 101 })).toBeUndefined();
  });
});
