import { describe, expect, it } from "vitest";
import { partitionCitations, toCitations, type CitationEvent, type RawSource } from "@/lib/citation-sources";

const digest = "0123456789abcdef0123456789abcdef";
const thin: RawSource = { source_digest: digest, kb_name: "会计", page: 44, page_index: 43 };
const event = (...sources: RawSource[]): CitationEvent => ({ type: "sources", metadata: { sources } });

describe("citation sources", () => {
  it.each([false, true])("keeps a later rect or quote when a page-only source arrives first (reverse=%s)", reverse => {
    const rect = { ...thin, bbox: [118, 595, 879, 897], bbox_space: "normalised", caption: "表2-13" };
    const text = { ...thin, content: "The complete source passage that appears on this page.", document_key: "book.pdf" };
    const events = [event(thin), event(rect), event(text)];
    if (reverse) events.reverse();
    const [citation] = toCitations(events);
    expect(toCitations(events)).toHaveLength(1);
    expect(citation).toMatchObject({ quote: text.content, bbox: rect.bbox, bboxSpace: "normalised", locatorOnly: false, documentKey: "book.pdf" });
  });

  it("merges a physical-page visual source with a labelled text source for the same page", () => {
    const cards = toCitations([
      event({ ...thin, page: 57, page_index: undefined }),
      event({ ...thin, page: "37", page_label: "37", page_index: 56, content: "An accounting passage with a printed page label." }),
    ]);
    expect(cards).toHaveLength(1);
    expect(cards[0]).toMatchObject({ page: 37, readerPage: 57, locatorOnly: false });
    expect(partitionCitations(cards, "Please see PDF page 57.").primary).toHaveLength(1);
    expect(partitionCitations(cards, "请看印刷页37。").primary).toHaveLength(1);
  });

  it("does not collapse different physical pages that share a printed label", () => {
    const cards = toCitations([event({ ...thin, page: 1, page_index: 0 }, { ...thin, page: 1, page_index: 8 })]);
    expect(cards.map(card => card.readerPage)).toEqual([1, 9]);
  });

  it("retains the current MIT fallback without subtracting from an explicit printed label", () => {
    const legacy = toCitations([event({ ...thin, kb_name: "MIT微积分-Strang", page: 70, page_index: 69 })]);
    expect(legacy[0]).toMatchObject({ page: 70, readerPage: 70, printedPage: 57 });
    expect(partitionCitations(legacy, "印刷57").primary).toHaveLength(1);
    const labelled = toCitations([event({ ...thin, kb_name: "MIT微积分-Strang", page: 57, page_label: "57", page_index: 69 })]);
    expect(labelled[0]).toMatchObject({ page: 57, readerPage: 70, printedPage: null });
    expect(partitionCitations(labelled, "PDF page 70").primary).toHaveLength(1);
    expect(partitionCitations(labelled, "page 44").primary).toHaveLength(0);
  });

  it("keeps unmentioned sources collapsed and rejects unusable rectangles", () => {
    const cards = toCitations([event({ ...thin, bbox: [0, 0, 0, 100] })]);
    expect(cards[0].locatorOnly).toBe(true);
    expect(partitionCitations(cards, "The answer has no page citation.")).toEqual({ primary: [], extra: cards });
  });

  it("matches Chinese PDF物理页/物理页 without confusing printed page 27 (B18) and honors physical_page (B19)", () => {
    const bookDigest = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    const physical27 = {
      source_digest: bookDigest,
      page_index: 26,
      page: "7",
      page_label: "7",
      title: "教材 A",
    };
    const printed27 = {
      source_digest: bookDigest,
      page_index: 46,
      page: "27",
      page_label: "27",
      title: "教材 A",
    };
    const extra34 = {
      source_digest: bookDigest,
      page_index: 33,
      page: "14",
      page_label: "14",
      title: "教材 A",
    };
    const cards = toCitations([event(physical27, printed27, extra34)]);
    expect(cards.map((c) => ({ page: c.page, readerPage: c.readerPage }))).toEqual([
      { page: 7, readerPage: 27 },
      { page: 27, readerPage: 47 },
      { page: 14, readerPage: 34 },
    ]);

    for (const answer of [
      "根据 PDF物理页 27 的定义",
      "见 PDF 物理页 27。",
      "请对照物理页 27。",
    ]) {
      const result = partitionCitations(cards, answer);
      expect(result.primary.map((c) => c.readerPage)).toEqual([27]);
      expect(result.extra.map((c) => c.readerPage)).toEqual([47, 34]);
    }

    const printedResult = partitionCitations(cards, "见印刷页 7。");
    expect(printedResult.primary.map((c) => c.readerPage)).toEqual([27]);

    const multi = partitionCitations(cards, "定义见 PDF 物理页 27，性质见第 34 页。");
    expect(multi.primary.map((c) => c.readerPage)).toEqual([27, 34]);
    expect(multi.extra.map((c) => c.readerPage)).toEqual([47]);

    const b19 = toCitations([
      event(
        { source_digest: bookDigest, physical_page: 28, page: "8", page_label: "8", page_index: 0, title: "教材 B" },
        { source_digest: bookDigest, physical_page: null, page: 9, page_index: 8, title: "教材 B" },
      ),
    ]);
    expect(b19.map((c) => ({ page: c.page, readerPage: c.readerPage }))).toEqual([
      { page: 8, readerPage: 28 },
    ]);
  });
  it("keeps PDF and printed ranges separate from unlabelled physical pages", () => {
    const cards = toCitations([event(
      { ...thin, page: 7, page_label: 7, page_index: 26 },
      { ...thin, page: 27, page_label: 27, page_index: 46 },
      { ...thin, page: 28, page_index: 27 },
      { ...thin, page: 29, page_index: 28 },
      { ...thin, page: 2700, page_index: 2699 },
    )]);
    const pages = (text: string) => partitionCitations(cards, text).primary.map(c => c.readerPage);
    expect(pages("PDF 第27页")).toEqual([27]);
    expect(pages("PDF page 27")).toEqual([27]);
    expect(pages("PDFpage27；PDF 物理页第 27 页")).toEqual([27]);
    expect(pages("印刷页第 27 页")).toEqual([47]);
    expect(pages("PDF物理页27–29")).toEqual([27,28,29]);
    expect(pages("PDF pages 27-28 and 47")).toEqual([27,47,28]);
    expect(pages("印刷页27")).toEqual([47]);
    expect(pages("印刷页28")).toEqual([]);
    expect(pages("PDF物理页27000")).toEqual([]);
  });
});

it("B-04 never upgrades a section hint to a page, including conflicting legacy fields", () => {
  const base = { ...thin, locator: 4, page_label: "8", source: "chapter-99.pdf", evidence_text: "Full passage", preview_url: "/api/unsafe-preview" };
  for (const fields of [{ physical_page: null }, { locator_kind: "section" }, { physical_page: 1.5 }, { physical_page: 0 }]) {
    const [card] = toCitations([event({ ...base, ...fields })]);
    expect(card).toMatchObject({ readerPage: null, sectionLocator: "4", quote: "Full passage" });
    expect(card.previewUrl).toBeUndefined();
  }
  const cards = toCitations([event({ ...base, physical_page: null }, { ...base, physical_page: 4 })]);
  expect(cards.map(c => c.readerPage)).toEqual([null, 4]);
});
