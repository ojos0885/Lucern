import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import test from "node:test";

const WEB = process.cwd();

function source(file: string): string {
  return readFileSync(path.join(WEB, file), "utf8");
}

test("draft extensions retain the document parsing and enabled-tool destinations", () => {
  const endpoints = source("lib/settings-extensions.ts");
  assert.match(endpoints, /"document-parsing": "\/api\/settings\/document-parsing"/);
  assert.match(endpoints, /tools: "\/api\/settings\/enabled-tools"/);
});
