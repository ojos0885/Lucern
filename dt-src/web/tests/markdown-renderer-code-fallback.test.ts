import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const source = (file: string) => readFileSync(file, "utf8");
const shared = source("components/common/markdown-components.tsx");
const simple = source("components/common/SimpleMarkdownRenderer.tsx");
const rich = source("components/common/RichMarkdownRenderer.tsx");

test("the simple path can render code without importing highlighting or theme assets", () => {
  assert.match(simple, /createMarkdownComponents/);
  assert.doesNotMatch(simple + shared, /(?:from|import\()\s*["'][^"']*(?:code-block-themes|RichCodeBlock|syntax-highlighter)/);
  assert.doesNotMatch(shared + simple, /showLineNumbers=|wrapLongLines=/);
});

test("the rich path shares the static fallback while highlighting is disabled or loading", () => {
  assert.match(rich, /const fallback = <MarkdownCodeFallback/);
  assert.match(rich, /if \(!enableCode\) return fallback/);
  assert.match(rich, /Suspense fallback=\{fallback\}/);
  assert.doesNotMatch(shared + simple + rich, /#1f2937|#e5e7eb/i);
});

test("both fallbacks use the adaptive palette without forced descendant colors", () => {
  const globals = source("app/globals.css");
  assert.match(globals, /\.md-code-block\s*\{[^}]*--dt-code-paper:\s*#f2eee5;[^}]*background:\s*var\(--dt-code-paper\)/s);
  assert.match(globals, /\.dark \.md-code-block\s*\{[^}]*--dt-code-paper:\s*#1d1a17;/s);
  assert.doesNotMatch(globals, /\.md-code-block[^{}]*\{[^{}]*!important/);
});
