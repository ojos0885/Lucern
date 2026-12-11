import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import {
  STUDIO_DOMAINS,
  studioDomainForPath,
  visibleStudioDomains,
} from "../lib/studio-domains";

test("maps routes across the 3 converged core workbenches (Read & Ask, Recall & Master, Write & Cite)", () => {
  assert.equal(studioDomainForPath("/chat"), "reading");
  assert.equal(studioDomainForPath("/chat/abc-123"), "reading");
  assert.equal(studioDomainForPath("/learning/reading/materials"), "reading");
  assert.equal(studioDomainForPath("/learning/watching/v1"), "reading");
  assert.equal(studioDomainForPath("/knowledge-bases"), "reading");

  assert.equal(studioDomainForPath("/learning/practice"), "practice");
  assert.equal(studioDomainForPath("/learning"), "practice");
  assert.equal(studioDomainForPath("/learning/mastery/m1"), "practice");
  assert.equal(studioDomainForPath("/learning/lab"), "practice");

  assert.equal(studioDomainForPath("/notebooks"), "knowledge");
  assert.equal(studioDomainForPath("/learning/outcomes"), "knowledge");
  assert.equal(studioDomainForPath("/space"), "knowledge");
  assert.equal(studioDomainForPath("/personalization"), "knowledge");
});

test("converges default sidebar strictly to 3 non-empty core workbenches and isolates Labs behind opt-in toggle", () => {
  const defaultVisible = visibleStudioDomains({
    allowedSurfaces: null,
    studyStyle: "pure",
  });
  assert.deepEqual(
    defaultVisible.map((domain) => domain.id),
    ["reading", "practice", "knowledge"],
  );
  for (const domain of defaultVisible) {
    assert.ok(domain.visibleEntries.length >= 1, `${domain.id} should have at least 1 core entry`);
  }
  const defaultHrefs = defaultVisible.flatMap((d) => d.visibleEntries.map((e) => e.href));
  assert.deepEqual(defaultHrefs, [
    "/chat",
    "/learning/reading/materials",
    "/learning/mastery",
    "/learning/practice",
    "/notebooks",
  ]);
  for (const hiddenHref of [
    "/learning/watching",
    "/learning",
    "/co-writer",
    "/space",
    "/learning/lab",
    "/learning/outcomes",
    "/memory",
    "/personalization",
    "/partners",
    "/agents",
    "/calendar",
    "/kanban",
  ]) {
    assert.ok(!defaultHrefs.includes(hiddenHref), `${hiddenHref} should be hidden by default`);
  }

  const withLabs = visibleStudioDomains({
    allowedSurfaces: null,
    studyStyle: "pure",
    labsExtensions: true,
  });
  assert.equal(withLabs.length, STUDIO_DOMAINS.length);
  const labHrefs = withLabs.flatMap((d) => d.visibleEntries.map((e) => e.href));
  assert.ok(labHrefs.includes("/learning/watching"));
  assert.ok(labHrefs.includes("/learning/mastery"));
  assert.ok(labHrefs.includes("/learning/lab"));
  assert.ok(labHrefs.includes("/space"));
  assert.ok(!labHrefs.includes("/agents"));
  assert.ok(!labHrefs.includes("/partners"));
});

test("filters domain entries strictly when learning policy restricts surfaces", () => {
  const readingOnly = visibleStudioDomains({
    allowedSurfaces: ["reading"],
  });
  assert.deepEqual(
    readingOnly.map((domain) => domain.id),
    ["reading"],
  );
  assert.deepEqual(
    readingOnly[0]?.visibleEntries.map((entry) => entry.href),
    ["/learning/reading/materials"],
  );
});

test("every Studio domain and entry label has a Chinese translation in app.json", () => {
  const zhAppPath = path.join(process.cwd(), "locales", "zh", "app.json");
  const zhApp = JSON.parse(fs.readFileSync(zhAppPath, "utf8")) as Record<string, string>;
  const keys = STUDIO_DOMAINS.flatMap((domain) => [
    domain.labelKey,
    domain.actionLabelKey,
    ...domain.entries.map((entry) => entry.labelKey),
  ]);
  for (const key of keys) {
    const value = zhApp[key];
    assert.ok(value, `Missing zh translation for Studio key "${key}"`);
    assert.match(value, /[\u4e00-\u9fff]/, `Studio key "${key}" is not localized in zh (${value})`);
  }
});
