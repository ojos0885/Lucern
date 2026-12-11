import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import assert from "node:assert/strict";

const css = fs.readFileSync(path.resolve(process.cwd(), "app/design-tokens.css"), "utf8") + fs.readFileSync(
  path.resolve(process.cwd(), "app/globals.css"),
  "utf8",
);
const selectors = [":root", ".theme-light", ".dark"];
const requiredTokens = [
  "--background",
  "--foreground",
  "--card",
  "--primary",
  "--muted",
  "--destructive",
  "--success",
  "--success-surface",
  "--warning",
  "--warning-surface",
  "--info",
  "--info-surface",
  "--surface-raised",
  "--shadow-raised",
];

test("every visual theme publishes the complete semantic token contract", () => {
  for (const selector of selectors) {
    const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const block = [...css.matchAll(new RegExp(`${escaped}\\s*\\{([^}]+)\\}`, "g"))]
      .map((match) => match[1]).join("\n");
    assert.ok(block, `missing theme block ${selector}`);
    for (const token of requiredTokens) {
      assert.match(
        block,
        new RegExp(`${token}\\s*:`),
        `${selector} is missing ${token}`,
      );
    }
  }
});

test("reduced-motion and keyboard focus policies are global", () => {
  assert.match(css, /prefers-reduced-motion:\s*reduce/);
  assert.match(css, /:focus-visible/);
  for (const [name, value] of [["fast", 120], ["base", 200], ["slow", 280]] as const) {
    const declaration = css.match(new RegExp(`--motion-${name}:\\s*([^;]+)`))?.[1];
    assert.ok(declaration, `missing motion token ${name}`);
    if (declaration.startsWith("var(")) {
      const target = declaration.match(/var\((--[\w-]+)\)/)?.[1];
      assert.ok(target, `invalid alias for ${name}`);
      assert.match(css, new RegExp(`${target}:\\s*${value}ms`));
    } else {
      assert.equal(declaration.trim(), `${value}ms`);
    }
  }
});
