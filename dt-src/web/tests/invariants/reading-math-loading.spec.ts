import { expect, it, vi } from "vitest";

// The shared test setup preloads every next/dynamic import. Keep the actual
// split points cold here so an accidental eager import fails this test.
vi.mock("next/dynamic", () => ({ default: () => () => null }));
const loadMath = vi.hoisted(() => vi.fn());
vi.mock("@/lib/katex-config", async (loadOriginal) => {
  loadMath();
  return loadOriginal();
});

it("keeps formula rendering out of the workspace and idle reading tools", async () => {
  const { ReadingWorkspacePage } = await import("@/components/reading/workspace/ReadingWorkspace");
  const { FastAskThread } = await import("@/components/reading/workspace/FastAskThread");
  const { FormulaAnatomyHost } = await import("@/features/formula-anatomy/components/FormulaAnatomyHost");

  expect(ReadingWorkspacePage).toBeTypeOf("function");
  expect(FastAskThread).toBeTypeOf("function");
  expect(FormulaAnatomyHost).toBeTypeOf("function");
  expect(loadMath).not.toHaveBeenCalled();
});
