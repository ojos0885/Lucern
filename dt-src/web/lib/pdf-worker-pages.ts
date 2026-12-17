import type { PdfDocument, PdfPageProxy } from "./pdfjs-loader";

export class PdfWorkerPages {
  private pages = new Map<number, Promise<PdfPageProxy>>();
  private pins = new Map<number, number>();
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
    if (this.pages.size > 8) {
      for (const candidate of this.pages.keys()) {
        if ((this.pins.get(candidate) ?? 0) === 0) {
          this.evict(candidate);
          break;
        }
      }
      if (this.pages.size > 12) this.evict(this.pages.keys().next().value!);
    }
    return page;
  }

  /** Ref-count a page across split panes so one pane unmounting never cleans up the other's live proxy. */
  pin(locator: number) {
    this.pins.set(locator, (this.pins.get(locator) ?? 0) + 1);
  }

  unpin(locator: number) {
    const next = (this.pins.get(locator) ?? 0) - 1;
    if (next > 0) {
      this.pins.set(locator, next);
      return;
    }
    this.pins.delete(locator);
    this.evict(locator);
  }

  /** Evict an unpinned cached page proxy (used by LRU, unpin, and background trim). */
  evict(locator: number) {
    if ((this.pins.get(locator) ?? 0) > 0) return;
    this.cleanupEntry(locator);
  }

  /**
   * Release a cached page proxy (including explicit error/context-lost recovery).
   * Allows self-recovery when at most one pane pins the page (`pins <= 1`) while
   * still protecting a second live split pane (`pins > 1`).
   */
  release(locator: number) {
    if ((this.pins.get(locator) ?? 0) > 1) return;
    this.cleanupEntry(locator);
  }

  private cleanupEntry(locator: number) {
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
    for (const key of [...this.pages.keys()]) {
      if (key !== locator && (this.pins.get(key) ?? 0) === 0) this.evict(key);
    }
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
