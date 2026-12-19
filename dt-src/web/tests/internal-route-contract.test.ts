import assert from "node:assert/strict";
import { existsSync, readFileSync, readdirSync, statSync } from "node:fs";
import path from "node:path";
import test from "node:test";
import { isPagePath, isPublicDocument } from "./helpers/app-pages";

const ROOT = process.cwd();
const APP_ROOT = path.join(ROOT, "app");
const SOURCE_ROOTS = ["app", "components", "context", "features", "hooks", "lib", "shared"];

function walk(directory: string): string[] {
  return readdirSync(directory).flatMap((name) => {
    const absolute = path.join(directory, name);
    return statSync(absolute).isDirectory() ? walk(absolute) : [absolute];
  });
}

function literalNavigationTargets(file: string): string[] {
  const source = readFileSync(file, "utf8");
  const targets: string[] = [];
  const patterns = [
    /\bhref\s*[:=]\s*["'`]([^"'`]+)["'`]/g,
    /\b(?:router\.(?:push|replace)|redirect|permanentRedirect)\(\s*["'`]([^"'`]+)["'`]/g,
  ];
  for (const pattern of patterns) {
    for (const match of source.matchAll(pattern)) {
      const target = match[1];
      if (target.startsWith("/") && !target.includes("${")) targets.push(target);
    }
  }
  return targets;
}

function scopedNavigationTargets(file: string): string[] {
  const source = readFileSync(file, "utf8");
  const targets: string[] = [];
  const patterns = [
    /\bhref\s*=\s*\{\s*scopedUrl\(\s*["'`]([^"'`]+)["'`]\s*(?:,|\))/g,
    /\b(?:router\.(?:push|replace)|redirect|permanentRedirect)\(\s*scopedUrl\(\s*["'`]([^"'`]+)["'`]\s*(?:,|\))/g,
  ];
  for (const pattern of patterns) {
    for (const match of source.matchAll(pattern)) {
      const target = match[1];
      if (target.startsWith("/") && !target.includes("${")) targets.push(target);
    }
  }
  return targets;
}

function proxyRedirectPaths(): Set<string> {
  const proxySource = readFileSync(path.join(ROOT, "proxy.ts"), "utf8");
  const exactBlock = proxySource.match(/const PROXY_EXACT_REDIRECTS[^=]*=\s*\{([\s\S]*?)\n\};/);
  const routes = new Set<string>();
  if (exactBlock) {
    for (const match of exactBlock[1].matchAll(/^\s*"(\/[^"]+)":/gm)) {
      routes.add(match[1]);
    }
  }
  return routes;
}

test("literal frontend navigation targets resolve to real pages", () => {
  const failures: string[] = [];
  for (const root of SOURCE_ROOTS) {
    for (const file of walk(path.join(ROOT, root))) {
      if (!/\.(?:ts|tsx|js|jsx)$/.test(file) || file.includes(`${path.sep}generated${path.sep}`)) {
        continue;
      }
      for (const target of literalNavigationTargets(file)) {
        if (
          target.startsWith("/api/") ||
          target.startsWith("/ws/") ||
          target.startsWith("/files/") ||
          /\.(?:png|jpe?g|gif|svg|ico|webp|woff2?)(?:[?#]|$)/i.test(target)
        ) {
          continue;
        }
        if (!isPagePath(target) && !isPublicDocument(target)) {
          failures.push(`${path.relative(ROOT, file)} -> ${target}`);
        }
      }
    }
  }
  assert.deepEqual(failures, []);
});

test("scopedUrl navigation targets resolve to real pages or proxy redirects", () => {
  const redirects = proxyRedirectPaths();
  const failures: string[] = [];
  for (const root of SOURCE_ROOTS) {
    for (const file of walk(path.join(ROOT, root))) {
      if (!/\.(?:ts|tsx|js|jsx)$/.test(file) || file.includes(`${path.sep}generated${path.sep}`)) {
        continue;
      }
      for (const target of scopedNavigationTargets(file)) {
        if (
          target.startsWith("/api/") ||
          target.startsWith("/ws/") ||
          target.startsWith("/files/") ||
          /\.(?:png|jpe?g|gif|svg|ico|webp|woff2?)(?:[?#]|$)/i.test(target)
        ) {
          continue;
        }
        const pathname = target.split(/[?#]/, 1)[0] || "/";
        if (!isPagePath(target) && !isPublicDocument(target) && !redirects.has(pathname)) {
          failures.push(`${path.relative(ROOT, file)} -> ${target}`);
        }
      }
    }
  }
  assert.deepEqual(failures, []);
  assert.equal(redirects.has("/learning/study"), true);
  const heroSource = readFileSync(path.join(ROOT, "components", "learning", "HomeWarmHero.tsx"), "utf8");
  assert.doesNotMatch(heroSource, /scopedUrl\(\s*["'`]\/learning\/study["'`]\s*\)/);
});

test("public document links must point to a real bundled file", () => {
  assert.equal(isPublicDocument("/fonts/LongCang-OFL.txt"), true);
  assert.equal(isPublicDocument("/notices/missing-document.txt"), false);
  assert.equal(isPublicDocument("/../../README.md"), false);
});

test("session URLs accept zero or one session id, never extra segments", () => {
  for (const [indexPath, sessionPath, invalidPath] of [
    ["/chat", "/chat/session-1", "/chat/session-1/extra"],
    [
      "/learning/mastery/path-1/sessions",
      "/learning/mastery/path-1/sessions/session-1",
      "/learning/mastery/path-1/sessions/session-1/extra",
    ],
    [
      "/learning/reading/workspace-1/sessions",
      "/learning/reading/workspace-1/sessions/session-1",
      "/learning/reading/workspace-1/sessions/session-1/extra",
    ],
  ]) {
    assert.equal(isPagePath(indexPath), true, indexPath);
    assert.equal(isPagePath(sessionPath), true, sessionPath);
    assert.equal(isPagePath(invalidPath), false, invalidPath);
  }
});

test("retired bookmark compatibility routes stay removed", () => {
  assert.equal(
    existsSync(path.join(APP_ROOT, "(workspace)/partners/groups/page.tsx")),
    false,
  );
  const config = readFileSync(path.join(ROOT, "next.config.js"), "utf8");
  assert.doesNotMatch(config, /\/space\/learning/);

});
