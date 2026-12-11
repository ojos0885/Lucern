import type { PdfDocument, PdfPageProxy } from "./pdfjs-loader";

export class PdfWorkerPages {
  private pages = new Map<number, Promise<PdfPageProxy>>();
  constructor(private readonly doc: PdfDocument) {}

  get(locator: number): Promise<PdfPageProxy> {
    const known = this.pages.get(locator);
    if (known) {
      this.pages.delete(locator);
      this.pages.set(locator, known);
      return known;
    }
    const page = this.doc.getPage(locator);
    this.pages.set(locator, page);
    void page.catch(() => {
      if (this.pages.get(locator) === page) this.pages.delete(locator);
    });
    if (this.pages.size > 8) this.release(this.pages.keys().next().value!);
    return page;
  }

  release(locator: number) {
    const page = this.pages.get(locator);
    if (!page) return;
    this.pages.delete(locator);
    void page
      .then(proxy => {
        if (!this.pages.has(locator)) proxy.cleanup();
      })
      .catch(() => {});
  }

  retainOnly(locator: number) {
    for (const key of this.pages.keys()) if (key !== locator) this.release(key);
  }
}

const documents = new WeakMap<PdfDocument, PdfWorkerPages>();
export function pdfPageCache(doc: PdfDocument): PdfWorkerPages {
  let cache = documents.get(doc);
  if (!cache) {
    cache = new PdfWorkerPages(doc);
    documents.set(doc, cache);
  }
  return cache;
}
