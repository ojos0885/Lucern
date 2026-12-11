import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import test from "node:test";

const read = (relative: string) =>
  readFileSync(path.resolve(process.cwd(), relative), "utf8");

test("provider edits stay in the shared draft until explicitly applied", () => {
  const editor = read("components/settings/ProvidersWorkspace.tsx");
  const toolbar = read("components/settings/SettingsToolbar.tsx");
  assert.match(editor, /mutateCatalog\(\(next\) =>/);
  assert.match(editor, /updateProvider\(next, source\.ref, field, value\)/);
  assert.doesNotMatch(editor, /applyCatalog|\/api\/settings\/apply/);
  assert.match(toolbar, /onClick=\{\(\) => void applyCatalog\(\)\}/);
});
