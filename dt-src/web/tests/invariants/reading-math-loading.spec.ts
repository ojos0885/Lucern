import { expect, it, vi } from "vitest";

// The shared test setup preloads every next/dynamic import. Keep the actual
// split points cold here so an accidental eager import fails this test.
vi.mock("next/dynamic", () => ({ default: () => () => null }));
const loadMath = vi.hoisted(() => vi.fn());
vi.mock("@/lib/katex-config", async (loadOriginal) => {
  loadMath();
  return loadOriginal();
});

const loadLab = vi.hoisted(() => vi.fn());
vi.mock("@/features/lab/components/LabWorkspaceShell", () => {
  loadLab();
  return { LabWorkspaceShell: () => null };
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

it("leaves the composer, quiz trigger and PDF overlays ready without a renderer", async () => {
  const { ReadingComposer } = await import("@/components/reading/workspace/ReadingComposer");
  const { OrbitMicroQuizBar } = await import("@/features/reading-orbit/components/OrbitMicroQuizBar");
  const { PdfRegionPatchOverlay } = await import("@/features/reading-patches/components/PdfRegionPatchOverlay");
  expect(ReadingComposer).toBeTypeOf("function");
  expect(OrbitMicroQuizBar).toBeTypeOf("function");
  expect(PdfRegionPatchOverlay).toBeTypeOf("function");
  expect(loadMath).not.toHaveBeenCalled();
});

it("can receive lab intents without importing the lab workspace", async () => {
  const { default: LabCompanionDrawer } = await import("@/features/lab/components/LabCompanionDrawer");
  expect(LabCompanionDrawer).toBeTypeOf("function");
  expect(loadLab).not.toHaveBeenCalled();
});
