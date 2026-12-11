import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import { auditStyles } from "@/scripts/ui-style-audit.mjs";

const WEB_ROOT = process.cwd();
const REPO_ROOT = path.resolve(WEB_ROOT, "..", "..");

const tempDirs: string[] = [];

function makeTempWebFixture(files: Record<string, string>): string {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "lucern-x3-audit-"));
  tempDirs.push(dir);
  for (const [rel, content] of Object.entries(files)) {
    const target = path.join(dir, rel);
    fs.mkdirSync(path.dirname(target), { recursive: true });
    fs.writeFileSync(target, content, "utf8");
  }
  return dir;
}

afterEach(() => {
  while (tempDirs.length > 0) {
    const dir = tempDirs.pop()!;
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

describe("X3 Hallmark + Unslop U1-U7 & License Firewall Invariants", () => {
  it("passes U5b, U6, U7, and ratchet bounds on the real dt-src/web repository", () => {
    const result = auditStyles(WEB_ROOT);
    expect(result.violations).toEqual([]);

    const ratchetPath = path.join(WEB_ROOT, "scripts/ui-debt-ratchet.json");
    const ratchet = JSON.parse(fs.readFileSync(ratchetPath, "utf8")) as {
      limits: Record<string, number>;
    };

    const expectedKeys = [
      "palette",
      "dark",
      "mutedOpacity",
      "mutedOpacity40to70",
      "tinyInteger",
      "tinyIncludingDecimal",
      "transitionAll",
      "staticWillChange",
      "literalCssMs",
      "aiSlopPurple",
      "arbitraryRgbaShadow",
      "emojiUiChrome",
      "unguardedPulseAnim",
      "aiSlopCopy",
    ];
    for (const key of expectedKeys) {
      expect(Number.isInteger(ratchet.limits[key])).toBe(true);
      expect(result.debt[key]).toBeLessThanOrEqual(ratchet.limits[key]);
    }
  });

  it("enforces study.css --dt-paper-grain (0.032), --shadow-subtle, and prefers-reduced-transparency (U5b/U6)", () => {
    const studyCss = fs.readFileSync(
      path.join(WEB_ROOT, "app/study.css"),
      "utf8",
    );
    expect(studyCss).toContain("--dt-paper-grain");
    expect(studyCss).toContain("0.032");
    expect(studyCss).toContain("--shadow-subtle");
    expect(studyCss).toContain("color-mix(in srgb, var(--foreground) 4%, transparent)");
    expect(studyCss).toMatch(/@media\s*\(\s*prefers-reduced-transparency:\s*reduce\s*\)/);
    expect(studyCss).toContain("backdrop-filter: none !important;");
  });

  it("enforces no-forbidden-heavy-media-engines in .dependency-cruiser.cjs", () => {
    const depCruise = fs.readFileSync(
      path.join(WEB_ROOT, ".dependency-cruiser.cjs"),
      "utf8",
    );
    expect(depCruise).toContain("no-forbidden-heavy-media-engines");
    expect(depCruise).toContain('severity: "error"');
    expect(depCruise).toContain("remotion|@remotion/|three|@react-three/|@ffmpeg/");
  });

  it("preserves backend topic emblem keys in TopicWizardSteps.tsx and CreateTopicWizard.tsx without false U3 triggers", () => {
    const wizardSteps = fs.readFileSync(
      path.join(WEB_ROOT, "components/space/learning/TopicWizardSteps.tsx"),
      "utf8",
    );
    const createWizard = fs.readFileSync(
      path.join(WEB_ROOT, "components/space/learning/CreateTopicWizard.tsx"),
      "utf8",
    );
    expect(wizardSteps).toContain("value: '🧭'");
    expect(createWizard).toContain('useState("🧭")');

    // Isolate the exact real files (wizard emblems + string inspection probes) to prove 0 U3 hits
    const quizJudge = fs.readFileSync(
      path.join(WEB_ROOT, "lib/quiz-judge.ts"),
      "utf8",
    );
    const stepScaffold = fs.readFileSync(
      path.join(WEB_ROOT, "components/space/learning/StepScaffoldCard.tsx"),
      "utf8",
    );
    const studioDomains = fs.readFileSync(
      path.join(WEB_ROOT, "lib/studio-domains.ts"),
      "utf8",
    );
    const dir = makeTempWebFixture({
      "components/space/learning/TopicWizardSteps.tsx": wizardSteps,
      "components/space/learning/CreateTopicWizard.tsx": createWizard,
      "lib/quiz-judge.ts": quizJudge,
      "components/space/learning/StepScaffoldCard.tsx": stepScaffold,
      "lib/studio-domains.ts": studioDomains,
    });
    const res = auditStyles(dir);
    expect(res.debt.emojiUiChrome).toBe(0);
    expect(res.violations).toEqual([]);
  });

  it("handles minimal temp-dir fixtures without lib/iframe-html.ts, app/study.css, or package.json (no ENOENT)", () => {
    const dir = makeTempWebFixture({
      "components/CleanCard.tsx": `
        export function CleanCard() {
          return <div className="rounded-lg border border-[var(--border)] bg-[var(--card)]">OK</div>;
        }
      `,
    });
    const res = auditStyles(dir);
    expect(res.violations).toEqual([]);
    expect(res.debt.aiSlopPurple).toBe(0);
    expect(res.debt.arbitraryRgbaShadow).toBe(0);
    expect(res.debt.emojiUiChrome).toBe(0);
    expect(res.debt.unguardedPulseAnim).toBe(0);
    expect(res.debt.aiSlopCopy).toBe(0);
  });

  it("catches U1 (aiSlopPurple), U2 (arbitraryRgbaShadow), U4 (aiSlopCopy), and U5a (unguardedPulseAnim) negative fixtures", () => {
    const dir = makeTempWebFixture({
      "components/SlopCard.tsx": `
        export function SlopCard() {
          return (
            <div className="bg-violet-500 text-indigo-600 border-purple-200 ring-fuchsia-400 shadow-[0_1px_2px_rgba(0,0,0,0.04)]">
              <span className="animate-pulse">loading</span>
              <span className="animate-spin">spinning</span>
              <span className="animate-pulse motion-reduce:animate-none">guarded</span>
              <p>Unlock your full potential and supercharge your study!</p>
            </div>
          );
        }
      `,
      "lib/CommentedOut.ts": `
        // unlock your potential bg-violet-500 animate-pulse
        /* shadow-[0_1px_2px_rgba(0,0,0,0.04)] */
        export const SAFE = true;
      `,
    });
    const res = auditStyles(dir);
    expect(res.debt.aiSlopPurple).toBe(4);
    expect(res.debt.palette).toBe(5);
    expect(res.debt.arbitraryRgbaShadow).toBe(1);
    expect(res.debt.unguardedPulseAnim).toBe(2);
    expect(res.debt.aiSlopCopy).toBe(2);
  });

  it("catches U3 (emojiUiChrome) on raw UI chrome while ignoring comments, regex probes, emblems, and string probes", () => {
    const dir = makeTempWebFixture({
      "components/SetupCredentialCard.tsx": `
        export function SetupCredentialCard() {
          return <div>🔑</div>;
        }
      `,
      "features/ChatMessageList.tsx": `
        const t = (_k: string, opts: { defaultValue: string }) => opts.defaultValue;
        export const actions = [
          t("Use direct", { defaultValue: "⚡ 设为直连并重试" }),
          t("Use proxy", { defaultValue: "🌐 一键连本机代理重试" }),
          t("Update key", { defaultValue: "🔑 原地去换 API Key" }),
        ];
      `,
      "components/SafeProbesAndEmblems.tsx": `
        // 🔑 comment emoji should be ignored
        /* 🚀 block comment emoji should be ignored */
        const EMBLEMS = [{ value: '🧭', Icon: () => null }, { value: '🧠', Icon: () => null }];
        const regexProbe = /[\\u{1F300}-\\u{1FAFF}]/u;
        const verdictRe = /✅|⚠️|❌/;
        export function check(line: string, emoji: string) {
          const cfg = { defaultEmoji: "🧭" };
          if (emoji === "🧭") return cfg.defaultEmoji;
          if (line.includes("✅") || line.indexOf("⚠️") >= 0) return "warn";
          return regexProbe.test(line) || verdictRe.test(line) ? EMBLEMS[0].value : emoji;
        }
      `,
    });
    const res = auditStyles(dir);
    expect(res.debt.emojiUiChrome).toBe(4);
  });

  it("rejects missing @media (prefers-reduced-transparency: reduce) in app/study.css (U5b)", () => {
    const dir = makeTempWebFixture({
      "app/study.css": `
        :root { --shadow-subtle: none; }
        /* @media (prefers-reduced-transparency: reduce) { backdrop-filter: none; } */
      `,
    });
    const res = auditStyles(dir);
    expect(res.violations.some((v) => v.includes("U5b"))).toBe(true);
  });

  it("rejects feTurbulence outside app/study.css and feColorMatrix alpha > 0.035 (U6)", () => {
    const outsideDir = makeTempWebFixture({
      "components/NoiseOverlay.tsx": `
        export function NoiseOverlay() {
          return <svg><filter id="n"><feTurbulence type="fractalNoise" /></filter></svg>;
        }
      `,
      "app/study.css": `
        @media (prefers-reduced-transparency: reduce) {
          .dt-app-frame [class*="backdrop-blur"] { backdrop-filter: none !important; }
        }
      `,
    });
    const outsideRes = auditStyles(outsideDir);
    expect(outsideRes.violations.some((v) => v.includes("U6"))).toBe(true);

    const highAlphaDir = makeTempWebFixture({
      "app/study.css": `
        :root {
          --dt-paper-grain: url("data:image/svg+xml,%3Csvg%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise'/%3E%3CfeColorMatrix type='matrix' values='0 0 0 0 0.24 0 0 0 0 0.21 0 0 0 0 0.16 0 0 0 0.08 0'/%3E%3C/filter%3E%3C/svg%3E");
        }
        @media (prefers-reduced-transparency: reduce) {
          .dt-app-frame [class*="backdrop-blur"] { backdrop-filter: none !important; }
        }
      `,
    });
    const highAlphaRes = auditStyles(highAlphaDir);
    expect(highAlphaRes.violations.some((v) => v.includes("U6"))).toBe(true);
  });

  it("blocks remotion, three, and @ffmpeg imports in source and package.json (U7)", () => {
    const dir = makeTempWebFixture({
      "features/BadMediaEngine.tsx": `
        import { Player } from "@remotion/player";
        export * from "remotion";
        const THREE = require("three");
        export async function load() {
          const fiber = await import("@react-three/fiber");
          const ff = await import("@ffmpeg/ffmpeg");
          return { Player, THREE, fiber, ff };
        }
      `,
      "package.json": JSON.stringify({
        name: "bad-fixture",
        dependencies: {
          remotion: "^4.0.0",
          three: "^0.170.0",
        },
        devDependencies: {
          "@ffmpeg/ffmpeg": "^0.12.0",
        },
      }),
    });
    const res = auditStyles(dir);
    const u7 = res.violations.filter((v) => v.includes("U7"));
    expect(u7.length).toBe(8);
  });
});
