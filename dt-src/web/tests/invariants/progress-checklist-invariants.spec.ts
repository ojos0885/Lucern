import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { REGISTERED_TOOL_CATALOG_NAMES } from "@/lib/trace-tool-catalog";

const WEB_ROOT = path.resolve(__dirname, "..", "..");
const REPO_DT_SRC = path.resolve(WEB_ROOT, "..");

function readWeb(relPath: string): string {
  return fs.readFileSync(path.join(WEB_ROOT, relPath), "utf8");
}

function collectBackendToolNames(dir: string, out: Set<string>): void {
  if (!fs.existsSync(dir)) return;
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      if (entry.name === "tests" || entry.name === "__pycache__") continue;
      collectBackendToolNames(full, out);
      continue;
    }
    if (!entry.name.endsWith(".py")) continue;
    const src = fs.readFileSync(full, "utf8");
    if (
      !src.includes("BaseTool") &&
      !src.includes("ToolSpec") &&
      !src.includes("(Tool)")
    ) {
      continue;
    }
    for (const m of src.matchAll(
      /class\s+\w+\([^)]*(?:BaseTool|Tool)\b[^)]*\):[\s\S]{0,600}?\bname\s*(?::\s*str\s*)?=\s*["']([a-z][a-z0-9_]+)["']/g,
    )) {
      if (m[1] !== "my_tool") out.add(m[1]);
    }
    for (const m of src.matchAll(
      /class\s+\w+\([^)]*(?:BaseTool|Tool)\b[^)]*\):[\s\S]{0,600}?def\s+name\s*\(\s*self\s*\)\s*(?:->\s*str)?\s*:\s*\r?\n\s+return\s+["']([a-z][a-z0-9_]+)["']/g,
    )) {
      if (m[1] !== "my_tool") out.add(m[1]);
    }
    for (const m of src.matchAll(/ToolSpec\(\s*name\s*=\s*["']([a-z][a-z0-9_]+)["']/g)) {
      if (m[1] !== "my_tool") out.add(m[1]);
    }
  }
}

describe("LiveProgressChecklist Phase 0 structural invariants", () => {
  it("eliminates hardcoded cobalt blue and legacy destructive tokens from status indicators", () => {
    for (const rel of [
      "components/activity/StatusDot.tsx",
      "components/activity/ActivityMark.tsx",
      "components/sidebar/SessionAvatar.tsx",
    ]) {
      const src = readWeb(rel);
      expect(src, `${rel} must not use cobalt blue Tailwind palette`).not.toMatch(
        /\b(?:bg|text)-blue-(?:400|500|600)\b/,
      );
      expect(src, `${rel} must not use legacy var(--destructive)`).not.toContain(
        "var(--destructive)",
      );
    }
  });

  it("zero-mounts ActivityOrb canvas in sidebar SessionAvatar and ActivityMark", () => {
    for (const rel of [
      "components/sidebar/SessionAvatar.tsx",
      "components/activity/ActivityMark.tsx",
    ]) {
      const src = readWeb(rel);
      expect(src, `${rel} must not mount ActivityOrb`).not.toContain("ActivityOrb");
    }
  });

  it("physically deletes PaperSynthesisModal", () => {
    const synthesisPath = path.join(
      WEB_ROOT,
      "components/reading/library/PaperSynthesisModal.tsx",
    );
    expect(fs.existsSync(synthesisPath)).toBe(false);
  });

  it("physically deletes LevelUpCelebration and ResearchStagePanel", () => {
    const celebrationPath = path.join(
      WEB_ROOT,
      "components/space/learning/LevelUpCelebration.tsx",
    );
    expect(fs.existsSync(celebrationPath)).toBe(false);

    const masteryStudy = readWeb("components/space/learning/MasteryStudy.tsx");
    expect(masteryStudy).not.toContain("LevelUpCelebration");

    const tracePresentation = readWeb("features/chat/trace/TracePresentation.tsx");
    expect(tracePresentation).not.toContain("ResearchStagePanel");
    expect(tracePresentation).not.toContain("DeepTutor responded.");
  });

  it("covers 100% of registered backend tools in trace-tool-catalog.ts", () => {
    const backendTools = new Set<string>();
    collectBackendToolNames(path.join(REPO_DT_SRC, "deeptutor"), backendTools);
    expect(backendTools.size).toBeGreaterThan(50);

    const coreManifest = JSON.parse(
      fs.readFileSync(path.join(REPO_DT_SRC, "deeptutor/modules/manifests/core.json"), "utf8"),
    ) as { tools?: Record<string, { legacy_paper_studio?: boolean }> };
    const legacyGatedTools = new Set(
      Object.entries(coreManifest.tools ?? {})
        .filter(([, meta]) => Boolean(meta?.legacy_paper_studio))
        .map(([name]) => name),
    );

    const catalog = new Set(REGISTERED_TOOL_CATALOG_NAMES);
    const missing = [...backendTools]
      .filter((name) => !legacyGatedTools.has(name) && !catalog.has(name))
      .sort();
    expect(missing).toEqual([]);
  });
});
