import { describe, expect, it } from "vitest";

import {
  chapterPageRangeFromOutline,
  resolveSectionPageRange,
} from "@/lib/search-scope";
import type { OutlineRow } from "@/lib/reading-api";

function row(locator: number, level: number, title = ""): OutlineRow {
  return { locator, level, title, synthesised: false, source_href: "", source_anchor: "" };
}

// Chapter 1 starts at 21, its first section at 22; chapter 2 at 34 (section 35);
// chapter 3 at 48. This is the shape the accounting textbook's derived outline
// has: a chapter start page followed by section headings on later pages.
const OUTLINE: OutlineRow[] = [
  row(21, 1, "第一章 总论"),
  row(22, 2, "考点一"),
  row(30, 2, "考点四"),
  row(34, 1, "第二章 存货"),
  row(35, 2, "考点一"),
  row(48, 1, "第三章 固定资产"),
];

describe("chapter page range from the outline", () => {
  it("spans from the tapped chapter to the page before the next chapter", () => {
    expect(chapterPageRangeFromOutline(OUTLINE, 34, 582)).toEqual({
      pageFrom: 34,
      pageTo: 47,
    });
    expect(chapterPageRangeFromOutline(OUTLINE, 21, 582)).toEqual({
      pageFrom: 21,
      pageTo: 33,
    });
  });

  it("returns null away from a chapter start (the section rule owns those pages)", () => {
    expect(chapterPageRangeFromOutline(OUTLINE, 35, 582)).toBeNull();
    expect(chapterPageRangeFromOutline(OUTLINE, 1, 582)).toBeNull();
  });

  it("refuses to widen a final chapter past the last known boundary", () => {
    // No following chapter start: ending at the book's last page is the only
    // honest end, but 535 pages is not "this chapter" — unresolved instead.
    expect(chapterPageRangeFromOutline(OUTLINE, 48, 582)).toBeNull();
  });

  it("a tapped chapter wins over the section rule on the same page", () => {
    const chapterRange = chapterPageRangeFromOutline(OUTLINE, 34, 582);
    expect(
      resolveSectionPageRange({ outline: OUTLINE, locator: 34, unitCount: 582 }),
    ).toEqual({ pageFrom: 34, pageTo: 34 });
    expect(
      resolveSectionPageRange({
        outline: OUTLINE,
        locator: 34,
        unitCount: 582,
        chapterRange,
      }),
    ).toEqual({ pageFrom: 34, pageTo: 47 });
  });

  it("a mid-chapter page still resolves to its section", () => {
    expect(
      resolveSectionPageRange({ outline: OUTLINE, locator: 35, unitCount: 582 }),
    ).toEqual({ pageFrom: 35, pageTo: 47 });
  });
});
