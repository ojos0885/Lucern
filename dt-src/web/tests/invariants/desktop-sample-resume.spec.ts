import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, it } from "vitest";
import { sampleResumeHref } from "@/lib/reading-location-history";

const entry = "http://localhost/learning/reading/rw_demo?material=paper&dt_workspace=course&unit=1";

it("consumes only a plain sample cover link for the active document", () => {
  expect(sampleResumeHref(entry, "paper")).toBe("/learning/reading/rw_demo?material=paper&dt_workspace=course");
  expect(sampleResumeHref(entry, "different")).toBeNull();
  expect(sampleResumeHref(entry.replace("unit=1", "unit=2"), "paper")).toBeNull();
  expect(sampleResumeHref(entry.replace("unit=1", "page=1"), "paper")).toBeNull();
  expect(sampleResumeHref(entry.replace("/learning/reading/", "/chat/"), "paper")).toBeNull();
});

it.each(["&from=chat", "&from=questions", "&quote=case", "&bbox=0,1,2,3", "&material=b", "&unit=2", "#page=1"])(
  "does not discard the target on a link with %s",
  (suffix) => expect(sampleResumeHref(entry + suffix, "paper")).toBeNull(),
);

it("accounts for every reader that saves a position, including independent EPUB and media locators", () => {
  const writers: string[] = [];
  function visit(dir: string) {
    for (const item of readdirSync(dir, { withFileTypes: true })) {
      const path = join(dir, item.name);
      if (item.isDirectory()) visit(path);
      else if (item.isFile() && /\.[cm]?[jt]sx?$/.test(item.name)) {
        const file = path.replaceAll("\\", "/");
        if (file === "lib/reading-api.ts") continue;
        const text = readFileSync(path, "utf8");
        if (/\bsaveReadingPosition\b/.test(text)) writers.push(file);
      }
    }
  }
  for (const dir of ["app", "components", "context", "features", "hooks", "i18n", "lib", "shared"]) visit(dir);
  expect(writers.sort()).toEqual([
    "components/reading/EpubDocumentView.tsx",
    "components/reading/ReaderPane.tsx",
    "components/reading/workspace/MediaReadingStage.tsx",
  ]);
});
