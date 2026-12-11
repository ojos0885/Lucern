import { mkdtempSync, mkdirSync, writeFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { expect, it } from "vitest";
import { APP_LANGUAGES } from "../i18n/languages";

const audit = path.resolve("scripts/i18n_audit.mjs");

function runAudit(
  source: string,
  en: Record<string, string>,
  zh = en,
  registry?: { path: string; source: string },
) {
  const root = mkdtempSync(path.join(tmpdir(), "deeptutor-i18n-"));
  try {
    for (const [locale, entries] of Object.entries({
      ...Object.fromEntries(APP_LANGUAGES.map(({ code }) => {
        const entries = { ...en };
        for (const [key, value] of Object.entries(en)) {
          if (!key.endsWith("_other")) continue;
          for (const category of new Intl.PluralRules(code).resolvedOptions().pluralCategories) {
            entries[`${key.slice(0, -6)}_${category}`] ??= value;
          }
        }
        return [code, entries];
      })),
      en,
      zh,
    })) {
      mkdirSync(path.join(root, "locales", locale), { recursive: true });
      writeFileSync(path.join(root, "locales", locale, "app.json"), JSON.stringify(entries));
    }
    if (registry) {
      const file = path.join(root, registry.path);
      mkdirSync(path.dirname(file), { recursive: true });
      writeFileSync(file, registry.source);
    }
    mkdirSync(path.join(root, "hooks"));
    writeFileSync(path.join(root, "hooks", "sample.ts"), source);
    return spawnSync(process.execPath, [audit, "--show-missing"], { cwd: root, encoding: "utf8" });
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
}

it("fails for keys absent from both locales, including .ts and conditional calls", () => {
  const result = runAudit('t(active ? "Enabled" : "Disabled"); i18n.t("Missing");', { Enabled: "Enabled" });
  expect(result.status).toBe(1);
  expect(result.stdout).toContain('"Disabled"');
  expect(result.stdout).toContain('"Missing"');
});

it.each(["i18n/languages.ts", "lib/studio-domains.ts"])("audits navigation labels declared in %s", file => {
  const registry = { path: file, source: 'export const entries = [{ labelKey: "Language" }];' };
  expect(runAudit("", { Language: "Language" }, { Language: "语言" }, registry).status).toBe(0);
  expect(runAudit("", { Language: "Language" }, {}, registry).status).toBe(1);
});

it("decodes escaped and multiline keys and ignores comments and string contents", () => {
  const source = '// t("Not a call")\nconst example = \'t("Also not a call")\';\nt("Say \\\"hello\\\""); t(`First\nSecond`);';
  const result = runAudit(source, { 'Say "hello"': "Hello", "First\nSecond": "Two lines" });
  expect(result.status, result.stderr + result.stdout).toBe(0);
});

it("accepts complete locale-specific plural forms and rejects incomplete ones", () => {
  const source = 't("Items", { count: 2 });';
  const en = { Items_one: "One item", Items_other: "{{count}} items" };
  expect(runAudit(source, en, { Items_other: "{{count}} 项" }).status).toBe(0);
  expect(runAudit(source, { Items_one: "One item" }, { Items_other: "{{count}} 项" }).status).toBe(1);
});

it("strictly requires 100% key coverage across both en and zh locales", () => {
  const source = 't("One"); t("Two"); t("Three"); t("Four");';
  const en = { One: "One", Two: "Two", Three: "Three", Four: "Four" };
  const result = runAudit(source, en, { One: "一", Two: "二", Three: "三" });
  expect(result.status).toBe(1);
  expect(result.stderr).toContain("zh: 1 t() literals lack a locale entry");
});

it("fails on translated placeholder drift in zh", () => {
  const source = 't("Hello {{name}}");';
  const en = { "Hello {{name}}": "Hello {{name}}" };
  const result = runAudit(source, en, { "Hello {{name}}": "你好 {{person}}" });
  expect(result.status).toBe(1);
  expect(result.stderr).toContain("zh: 1 interpolation placeholder mismatches");
});
