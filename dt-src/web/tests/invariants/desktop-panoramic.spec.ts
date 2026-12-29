import { readFileSync, readdirSync } from "node:fs";
import path from "node:path";
import { expect, it } from "vitest";

import { isPagePath } from "../helpers/app-pages";

// Check production callers as well as the components exercised by the interaction tests.
function desktopSources() {
  const sources = new Map<string, string>();
  for (const root of ["app", "components", "context", "features", "hooks", "lib", "shared"]) {
    for (const rel of readdirSync(root, { recursive: true, encoding: "utf8" })) {
      if (!/\.[jt]sx?$/.test(rel) || /\.(?:spec|test|d)\.tsx?$/.test(rel)) continue;
      const file = path.join(root, rel);
      const text = readFileSync(file, "utf8");
      if (/session\??\.title|readReadingAloudAudio|useReadAloudSpeech|mathPresetId|onSaveReply|leader_healthy|StarterSuggestions|TopbarSyncStatusPill/.test(text)) {
        sources.set(file, text);
      }
    }
  }
  return sources;
}

const sources = desktopSources();

it("never outputs raw session math in navigation text, tooltips or accessible names", () => {
  const raw: string[] = [];
  for (const [file, source] of sources) {
    // A draft, a search index or an input value may carry the original TeX.
    if (/(?:>\s*|(?:aria-label|label)=)\{\s*session\??\.title\s*(?:\}|\|\||\?\?)/.test(source)) {
      raw.push(file);
    }
  }
  expect([...sources.values()].some((code) => code.includes("session.title"))).toBe(true);
  expect(raw).toEqual([]);
});

it("allows absent leader health in every desktop status decoder", () => {
  let decoders = 0;
  for (const [file, source] of sources) {
    if (!/\.leader_healthy\b/.test(source)) continue;
    decoders++;
    expect(source, file).not.toMatch(/!!\w+\.leader_healthy|Boolean\(\w+\.leader_healthy\)|\.leader_healthy\s*(?:\?\?|\|\|)\s*false/);
  }
  expect(decoders).toBeGreaterThan(0);
});

it("cancels stored speech in each caller, including the secondary reader toolbar", () => {
  let calls = 0;
  let consumers = 0;
  for (const [file, source] of sources) {
    for (const call of source.matchAll(/(?<!function )\breadReadingAloudAudio\(([^)]*)\)/g)) {
      calls++;
      expect(call[1], file).toMatch(/\bsignal\b/);
    }
    if (!/=\s*useReadAloudSpeech\(\)/.test(source)) continue;
    consumers++;
    expect(source, file).toMatch(/\bstop\(\)/);
    expect(source, file).toMatch(/\[[^\]]*\blocator\b[^\]]*\bstopSpeaking\b[^\]]*\]/);
  }
  expect(calls).toBeGreaterThan(0);
  expect(consumers).toBeGreaterThanOrEqual(2);
});

it("restores each graph preset from its payload and never selects a fixed tab on mount", () => {
  const panels = [...sources].filter(([, src]) => /\[\s*mathPresetId\s*,/.test(src));
  expect(panels.length).toBeGreaterThan(0);
  for (const [file, source] of panels) {
    expect(source, file).toMatch(/\[\s*mathPresetId\s*,[^;]*matchBuiltinMathPresetId\(/);
  }
});

it("exposes a search page and clips only a visible answer from message actions", () => {
  expect(isPagePath("/search?q=limits")).toBe(true);
  const handlers = [...sources].filter(([, code]) => /\bonSaveReply\(/.test(code));
  expect(handlers.length).toBeGreaterThan(0);
  for (const [file, code] of handlers) {
    expect(code, file).not.toMatch(/\bonSaveReply\(\s*(?:msg|message)\.(?:content|reasoning)/);
    expect(code, file).toMatch(/\bonSaveReply\(\s*visibleAnswer\s*,\s*\w+\.id/);
  }
});

it("defers cancellable chat reads while full-screen onboarding is undecided", () => {
  let homes = 0;
  let badges = 0;
  for (const [file, source] of sources) {
    if (/\bsetFullscreenOnboarding\(/.test(source)) {
      for (const [panel] of source.matchAll(/<StarterSuggestions\b[^>]*>/g)) {
        homes++;
        expect(panel, file).toMatch(/\bdeferLoad=\{[^}]*[lL]oading\b/);
      }
    }
    if (/\bTopbarSyncStatusPill\b/.test(source) && /\bgetWebDavConfig\(/.test(source)) {
      badges++;
      expect(source, file).toMatch(/fullscreenOnboarding\b/);
      expect(source, file).toMatch(/===\s*null[^;]*return null/);
    }
  }
  expect(homes).toBeGreaterThan(0);
  expect(badges).toBeGreaterThan(0);
});
