import fs from "node:fs";
import path from "node:path";
import React from "react";
import { cleanup, fireEvent, render } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import SimpleMarkdownRenderer from "@/components/common/SimpleMarkdownRenderer";
import RichMarkdownRenderer from "@/components/common/RichMarkdownRenderer";
import {
  detectPresetFromApiKey,
  QUICK_PRESETS,
} from "@/components/chat/home/onboarding/provider-presets";
import { initI18n } from "@/i18n/init";

initI18n("zh");

afterEach(() => {
  cleanup();
});

const webRoot = process.cwd();
const repoRoot = path.resolve(webRoot, "..", "..");

function readWeb(rel: string): string {
  return fs.readFileSync(path.join(webRoot, rel), "utf8");
}

function readRepo(rel: string): string {
  return fs.readFileSync(path.join(repoRoot, rel), "utf8");
}

function walkSourceFiles(dirs: string[]): string[] {
  const out: string[] = [];
  for (const rel of dirs) {
    const start = path.join(webRoot, rel);
    if (!fs.existsSync(start)) continue;
    const stack = [start];
    while (stack.length > 0) {
      const cur = stack.pop()!;
      for (const ent of fs.readdirSync(cur, { withFileTypes: true })) {
        if (ent.name === "node_modules" || ent.name === ".next" || ent.name === "tests") continue;
        const full = path.join(cur, ent.name);
        if (ent.isDirectory()) {
          stack.push(full);
        } else if (ent.isFile() && /\.(ts|tsx)$/.test(ent.name)) {
          out.push(full);
        }
      }
    }
  }
  return out;
}

describe("Whole-Repo Purification, Streamlined Settings & Editorial Typography Invariants", () => {
  it("walks ALL active UI source files ensuring zero stripped companion, Aqi, GROWTH_HOME 404, 问伴读, or old brand leaks", () => {
    const files = walkSourceFiles(["app", "components", "features", "lib"]);
    const violations: string[] = [];

    // Archived / unmounted legacy helper directories that are not linked from any live route
    const legacyExcluded = (rel: string) =>
      rel.startsWith("components/partners/") ||
      rel.startsWith("components/learning/growth/") ||
      rel === "lib/learning-routes.ts" ||
      rel === "lib/growth-api.ts" ||
      rel === "lib/feedback-experience.ts";

    const forbiddenPatterns: Array<[RegExp, string]> = [
      [/STORYBOOK_COMPANION_PRESETS/, "STORYBOOK_COMPANION_PRESETS"],
      [/Teach Aqi|Convince Aqi|defuse Aqi/, "Aqi stripped companion"],
      [/问伴读|手机伴学|局域网伴学/, "stripped companion copy (问伴读/伴学)"],
      [/TARN Pocket|TARN · Spaced Review|TARN · A4|your-tarn-pocket/, "old TARN UI brand"],
      [/href=\{[^}]*\/learning\/growth|href=["']\/learning\/growth|href=\{[^}]*GROWTH_HOME/, "404 GROWTH_HOME link"],
      [/Tarn Growth Passport|Lucern Growth Passport/, "retired Growth Passport"],
    ];

    for (const full of files) {
      const rel = path.relative(webRoot, full).replace(/\\/g, "/");
      if (legacyExcluded(rel)) continue;
      const src = fs.readFileSync(full, "utf8");
      for (const [re, label] of forbiddenPatterns) {
        if (re.test(src)) {
          violations.push(`${rel} -> ${label}`);
        }
      }
    }

    expect(violations).toEqual([]);

    // Active Practice/Cockpit/Profile must never mount EditorialPartnerAvatar
    for (const rel of [
      "app/(utility)/profile/page.tsx",
      "components/learning/practice/PracticeSession.tsx",
      "components/learning/practice/FeynmanDefuseChallenge.tsx",
      "components/learning/practice/RewardPulseBanner.tsx",
    ]) {
      expect(readWeb(rel)).not.toContain("EditorialPartnerAvatar");
    }

    // Whole-locales value purity scan across locales/**/*.json
    const localeViolations: string[] = [];
    const localesRoot = path.join(webRoot, "locales");
    const forbiddenLocaleValues: Array<[RegExp, string]> = [
      [/阿奇|Teach Aqi|Convince Aqi|defuse Aqi/, "Aqi stripped companion"],
      [/方塘/, "legacy 方塘 brand"],
      [/双栏伴学|问伴读|手机伴学|局域网伴学|开看伴学|向学伴|学伴/, "stripped companion copy"],
      [/ojos0885\/Sdeeptutor/i, "legacy repository URL"],
      [
        /TARN Pocket|<vault>\/TARN\/Papers|Tarn Growth Passport|TARN · Spaced|TARN · A4|your-tarn-pocket|Tarn Companion/,
        "legacy TARN brand",
      ],
      [/Partner Bond|Growth Passport|Growth XP/, "retired gamification/partner copy"],
    ];

    const walkJsonStrings = (obj: unknown, prefix: string, relFile: string) => {
      if (typeof obj === "string") {
        for (const [re, label] of forbiddenLocaleValues) {
          if (re.test(obj)) {
            localeViolations.push(`${relFile}:${prefix} -> ${label}`);
          }
        }
      } else if (Array.isArray(obj)) {
        obj.forEach((v, idx) => walkJsonStrings(v, `${prefix}[${idx}]`, relFile));
      } else if (obj && typeof obj === "object") {
        for (const [k, v] of Object.entries(obj)) {
          walkJsonStrings(v, prefix ? `${prefix}.${k}` : k, relFile);
        }
      }
    };

    const localeStack = [localesRoot];
    while (localeStack.length > 0) {
      const cur = localeStack.pop()!;
      for (const ent of fs.readdirSync(cur, { withFileTypes: true })) {
        const full = path.join(cur, ent.name);
        if (ent.isDirectory()) {
          localeStack.push(full);
        } else if (ent.isFile() && ent.name.endsWith(".json")) {
          const relFile = path.relative(webRoot, full).replace(/\\/g, "/");
          const parsed = JSON.parse(fs.readFileSync(full, "utf8")) as unknown;
          walkJsonStrings(parsed, "", relFile);
        }
      }
    }

    expect(localeViolations).toEqual([]);
  });

  it("enforces streamlined 30-second Model API onboarding and unified honest Settings UX", () => {
    const silicon = QUICK_PRESETS.find((p) => p.id === "siliconflow");
    expect(silicon?.defaultModel).toBe("deepseek-ai/DeepSeek-V4.1-Flash");

    expect(detectPresetFromApiKey("AIzaSyA1234567890123456789012345")).toBe("gemini");
    expect(detectPresetFromApiKey("sk-proj-" + "abcdefghijklmnopqrstuvwxyz1234")).toBe("openai");
    expect(
      detectPresetFromApiKey("0123456789abcdef0123456789abcdef.AbCdEfGhIjKlMnOp"),
    ).toBe("zhipu");

    const wizardSrc = readWeb("components/chat/home/onboarding/CloudProviderOptions.tsx");
    expect(wizardSrc).toContain('data-testid="wizard-advanced-options"');

    const toolbarSrc = readWeb("components/settings/SettingsToolbar.tsx");
    expect(toolbarSrc).not.toContain("Save draft");

    const overviewSrc = readWeb("components/settings/SettingsOverview.tsx");
    expect(overviewSrc).not.toContain("TARN");
    expect(overviewSrc).toContain("general-inline-theme-shelf");

    const appearanceSrc = readWeb("features/settings/sections/AppearanceSettingsSection.tsx");
    expect(appearanceSrc).not.toContain("stay in this preview until you apply them");

    const llmSrc = readWeb("features/settings/sections/models/LlmSettingsSection.tsx");
    expect(llmSrc).toContain("FirstRunModelWizard");

    // R3-MED-02 & R3-MED-03: WebDAV presets must default to "Lucern" (never "TARN"), and Trace fallback uses "Lucern"
    const syncSrc = readWeb("features/settings/sections/mobile-sync/WebDavSettings.tsx");
    expect(syncSrc).not.toContain('remote_folder: "TARN"');
    expect(syncSrc).toContain('remote_folder: "Lucern"');

    const traceSrc = readWeb("features/chat/trace/TracePresentation.tsx");
    expect(traceSrc).not.toContain('agentName?.trim() || "TARN"');
  });

  it("enforces CJK font stack, 740px golden measure, zero-flash first-frame KaTeX, ZH+EN clickable citation pills & Lucern prompt voice", () => {
    const layoutSrc = readWeb("app/layout.tsx");
    expect(layoutSrc).not.toContain("next/font/google");
    const typography = readWeb("app/globals.css");
    const locks = JSON.parse(readWeb("package-lock.json")).packages;
    const notices = readRepo("dt-src/THIRD_PARTY_NOTICES.md");
    for (const [slug, family, role] of [
      ["geist", "Geist", "sans"],
      ["lora", "Lora", "serif"],
      ["noto-sans-sc", "Noto Sans SC", "sans-sc"],
      ["noto-serif-sc", "Noto Serif SC", "serif-sc"],
    ]) {
      const name = "@fontsource-variable/" + slug;
      expect(layoutSrc).toContain('import "' + name + '/index.css"');
      expect(typography).toContain('--font-' + role + ': "' + family + ' Variable"');
      const lock = locks["node_modules/" + name];
      expect(lock.version).toBe(locks[""].dependencies[name]);
      expect(lock.license).toBe("OFL-1.1");
      expect(lock.integrity).toMatch(/^sha512-/);
      const fontCss = readWeb("node_modules/" + name + "/index.css");
      expect(fontCss).toContain("font-family: '" + family + " Variable'");
      expect(fontCss).toContain("unicode-range:");
      expect(fontCss).not.toMatch(/url\(\s*["']?https?:/i);
      expect(notices).toContain(name);
      const license = readWeb("node_modules/" + name + "/LICENSE").replace(/\r\n/g, "\n").trim();
      const split = license.indexOf("\n\n");
      expect(split).toBeGreaterThan(0);
      expect(notices).toContain(license.slice(0, split));
      expect(notices).toContain(license.slice(split).trim());
    }

    const i18nSrc = readWeb("i18n/I18nProvider.tsx");
    expect(i18nSrc).toContain('"zh-CN"');

    const typographyCss = readWeb("app/learning-typography.css");
    expect(typographyCss).toContain("max-inline-size: min(100%, 740px)");
    expect(typographyCss).toContain(".dt-cite-pill");
    expect(typographyCss).not.toMatch(/> :not\(:first-child\):is\(h2\)/);

    // Zero-flash synchronous first-frame KaTeX rendering in RichMarkdownRenderer
    const { container: mathContainer } = render(
      <RichMarkdownRenderer content={"Euler identity: $e^{i\\pi} + 1 = 0$"} enableMath variant="prose" />,
    );
    expect(mathContainer.querySelector(".katex")).not.toBeNull();
    expect(mathContainer.textContent).not.toContain("$e^{i\\pi}");

    // Both Chinese and English citation pills match and dispatch click-to-jump events
    const jumped: Array<{ source: string; page: number }> = [];
    const listener = (ev: Event) => {
      jumped.push((ev as CustomEvent<{ source: string; page: number }>).detail);
    };
    window.addEventListener("dt:citation-jump", listener);
    try {
      const { container: zhCite } = render(
        <SimpleMarkdownRenderer
          content="特征值分解要求矩阵满足对角化条件（Linear Algebra Done Right, 4th ed.pdf，PDF物理页 19）。"
          variant="prose"
        />,
      );
      const zhPill = zhCite.querySelector("button.dt-cite-pill");
      expect(zhPill).toBeTruthy();
      expect(zhPill?.textContent).toBe("p.19");
      expect(zhPill?.getAttribute("aria-label")).toContain("Linear Algebra Done Right");
      fireEvent.click(zhPill!);

      const { container: enCite } = render(
        <SimpleMarkdownRenderer
          content="Bayes' theorem updates prior beliefs (Intro to Probability, PDF physical page 42)."
          variant="prose"
        />,
      );
      const enPill = enCite.querySelector("button.dt-cite-pill");
      expect(enPill).toBeTruthy();
      expect(enPill?.textContent).toBe("p.42");
      expect(enPill?.getAttribute("aria-label")).toContain("Intro to Probability");
      fireEvent.click(enPill!);
    } finally {
      window.removeEventListener("dt:citation-jump", listener);
    }

    expect(jumped).toEqual([
      expect.objectContaining({ page: 19 }),
      expect.objectContaining({ page: 42 }),
    ]);

    const zhPrompt = readRepo("dt-src/deeptutor/agents/chat/prompts/zh/agentic_chat.yaml");
    const enPrompt = readRepo("dt-src/deeptutor/agents/chat/prompts/en/agentic_chat.yaml");
    expect(zhPrompt).toContain("Lucern（澄灯）");
    expect(zhPrompt).not.toContain("DeepTutor");
    expect(zhPrompt).not.toContain("专属伙伴");
    expect(enPrompt).toContain("You are Lucern");
    expect(enPrompt).not.toContain("DeepTutor");
    expect(enPrompt).not.toContain("companion created by the user");
  });
});
