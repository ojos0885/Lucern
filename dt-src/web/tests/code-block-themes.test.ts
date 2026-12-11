import { test } from "node:test";
import { strict as assert } from "node:assert";
import { readFileSync } from "node:fs";
import path from "node:path";
import {
  lucernAuto,
  getCodeBlockTheme,
  getCodeBlockThemeBackground,
} from "../components/common/code-block-themes";

import { CODE_BLOCK_THEME_OPTIONS, DEFAULT_CODE_BLOCK_THEME_ID } from "../lib/code-block-theme-id";

test("code-block-themes: default uses the adaptive palette", () => {
  assert.equal(DEFAULT_CODE_BLOCK_THEME_ID, "lucernAuto");
});

test("code-block-themes: every option ID is unique", () => {
  const ids = CODE_BLOCK_THEME_OPTIONS.map((opt) => opt.id);
  const uniqueIds = new Set(ids);
  assert.equal(uniqueIds.size, ids.length, "All theme IDs should be unique");
});

test("code-block-themes: every option has a non-empty label", () => {
  for (const option of CODE_BLOCK_THEME_OPTIONS) {
    assert.ok(
      option.label && option.label.trim().length > 0,
      `Theme ${option.id} has an empty label`,
    );
  }
});

test("all 46 saved Prism choices load a theme with a usable background", async () => {
  for (const { id } of CODE_BLOCK_THEME_OPTIONS) {
    if (id === "lucernAuto") continue;
    const theme = await getCodeBlockTheme(id);
    assert.notStrictEqual(theme, lucernAuto, id);
    assert.ok(getCodeBlockThemeBackground(theme), id);
    assert.strictEqual(await getCodeBlockTheme(id), theme, id);
  }
});

test("unrecognized or absent selections fall back to Lucern Auto", async () => {
  for (const id of ["", "non-existent", "__proto__", "toString", DEFAULT_CODE_BLOCK_THEME_ID]) {
    assert.strictEqual(await getCodeBlockTheme(id), lucernAuto);
  }
});

test("code-block-themes: getCodeBlockThemeBackground returns undefined when no background", () => {
  const minimalStyle = {} as any;
  const background = getCodeBlockThemeBackground(minimalStyle);
  assert.strictEqual(background, undefined);
});

test("code-block-themes: getCodeBlockThemeBackground handles backgroundColor-only themes", () => {
  const backgroundColorOnlyStyle = {
    'pre[class*="language-"]': {
      backgroundColor: "#fdf6e3",
    },
  } as any;

  const background = getCodeBlockThemeBackground(backgroundColorOnlyStyle);
  assert.strictEqual(
    background,
    "#fdf6e3",
    "backgroundColor-only themes should return their backgroundColor",
  );
});

test("code-block-themes: getCodeBlockThemeBackground prefers backgroundColor over background", () => {
  const bothPropertiesStyle = {
    'pre[class*="language-"]': {
      backgroundColor: "#fdf6e3",
      background: "#1f2937",
    },
  } as any;

  const background = getCodeBlockThemeBackground(bothPropertiesStyle);
  assert.strictEqual(
    background,
    "#fdf6e3",
    "backgroundColor should take precedence over background",
  );
});

test("code-block-themes: registry matches the curated theme ID contract", () => {
  const expectedIds = [
    "lucernAuto",
    "a11yDark",
    "a11yOneLight",
    "atomDark",
    "base16AteliersulphurpoolLight",
    "cb",
    "coldarkCold",
    "coldarkDark",
    "coyWithoutShadows",
    "coy",
    "darcula",
    "dark",
    "dracula",
    "duotoneDark",
    "duotoneEarth",
    "duotoneForest",
    "duotoneLight",
    "duotoneSea",
    "duotoneSpace",
    "funky",
    "ghcolors",
    "gruvboxDark",
    "gruvboxLight",
    "holiTheme",
    "hopscotch",
    "lucario",
    "materialDark",
    "materialLight",
    "materialOceanic",
    "nightOwl",
    "nord",
    "okaidia",
    "oneDark",
    "oneLight",
    "pojoaque",
    "prism",
    "shadesOfPurple",
    "solarizedDarkAtom",
    "solarizedlight",
    "synthwave84",
    "tomorrow",
    "twilight",
    "vsDark",
    "vs",
    "vscDarkPlus",
    "xonokai",
    "zTouch",
  ];

  const actualIds = CODE_BLOCK_THEME_OPTIONS.map((opt) => opt.id).sort();
  assert.deepStrictEqual(
    actualIds,
    expectedIds.sort(),
    "Theme IDs should match expected list",
  );
});

test("app-shell-context: theme change subscription is registered exactly once", () => {
  const source = readFileSync(
    path.join(process.cwd(), "context", "AppShellContext.tsx"),
    "utf8",
  );
  const matches = source.match(/subscribeToThemeChanges\s*\(/g) ?? [];
  assert.equal(matches.length, 1);
});
