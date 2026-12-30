import { expect, it, vi } from "vitest";
import { ReadingWorkspacePage } from "@/components/reading/workspace/ReadingWorkspace";
import { FastAskThread } from "@/components/reading/workspace/FastAskThread";
import { FormulaAnatomyHost } from "@/features/formula-anatomy/components/FormulaAnatomyHost";
import { ReadingComposer } from "@/components/reading/workspace/ReadingComposer";
import { OrbitMicroQuizBar } from "@/features/reading-orbit/components/OrbitMicroQuizBar";
import { PdfRegionPatchOverlay } from "@/features/reading-patches/components/PdfRegionPatchOverlay";
import LabCompanionDrawer from "@/features/lab/components/LabCompanionDrawer";
import { InstanceCrumb } from "@/components/layout/LocationCrumbs";
import { FeynmanHost } from "@/features/feynman/FeynmanHost";

// The shared test setup preloads every next/dynamic import. Keep the actual
// split points cold here so an accidental eager import fails this test.
vi.mock("next/dynamic", () => ({ default: () => () => null }));

// Track evaluation during module initialization, before Vitest clears mocks.
// Component imports belong to the suite setup, not to a timed user action.
const loaded = vi.hoisted(() => new Set<string>());
vi.mock("@/lib/katex-config", async (loadOriginal) => {
  loaded.add("KaTeX");
  return loadOriginal();
});
vi.mock("@/features/lab/components/LabWorkspaceShell", () => {
  loaded.add("LabWorkspaceShell");
  return { LabWorkspaceShell: () => null };
});

it("keeps formula rendering out of the workspace and idle reading tools", () => {
  expect(ReadingWorkspacePage).toBeTypeOf("function");
  expect(FastAskThread).toBeTypeOf("function");
  expect(FormulaAnatomyHost).toBeTypeOf("function");
  expect(loaded).not.toContain("KaTeX");
});

it("leaves the composer, quiz trigger and PDF overlays ready without a renderer", () => {
  expect(ReadingComposer).toBeTypeOf("function");
  expect(OrbitMicroQuizBar).toBeTypeOf("function");
  expect(PdfRegionPatchOverlay).toBeTypeOf("function");
  expect(loaded).not.toContain("KaTeX");
});

it("can receive lab intents without importing the lab workspace", () => {
  expect(LabCompanionDrawer).toBeTypeOf("function");
  expect(loaded).not.toContain("LabWorkspaceShell");
});

it("does not import the renderer for closed navigation and Feynman overlays", () => {
  expect(InstanceCrumb).toBeTypeOf("function");
  expect(FeynmanHost).toBeTypeOf("function");
  expect(loaded).not.toContain("KaTeX");
});