/** Pure source projection shared by live and replayed citation cards. */

const PRINTED_PAGE_OFFSET: Record<string, number> = {
  "MIT微积分-Strang": 13,
};

export interface RawSource {
  type?: string;
  kb_name?: string;
  title?: string;
  source?: string;
  content?: string;
  evidence_text?: string;
  page?: number | string;
  locator?: number | string;
  page_label?: number | string;
  page_index?: number;
  physical_page?: number | null;
  locator_kind?: string;
  revision?: string | number;
  bbox?: number[];
  bbox_space?: string;
  caption?: string;
  visual_asset_id?: string;
  doc_id?: string;
  source_document_id?: string;
  source_digest?: string;
  document_key?: string;
  preview_url?: string;
}

export interface CitationEvent {
  type?: string;
  metadata?: {
    sources?: unknown;
    tool?: unknown;
    evidence_status?: unknown;
    fallback_reason?: unknown;
    empty_shell_short_circuit?: { short_circuited?: unknown; [key: string]: unknown };
    visual_on_hit_pages?: unknown;
    tool_metadata?: {
      evidence_status?: unknown;
      fallback_reason?: unknown;
      empty_shell_short_circuit?: { short_circuited?: unknown; [key: string]: unknown };
      visual_on_hit_pages?: unknown;
      [key: string]: unknown;
    };
    [key: string]: unknown;
  };
}

/**
 * Extract `<document_key>:<page>` keys that Visual-on-Hit actually inspected
 * during this turn's RAG/kb_files tool calls.
 */
export function extractVisualInspectedPages(events: CitationEvent[]): Set<string> {
  const seen = new Set<string>();
  for (const event of events) {
    if (event?.type !== "tool_result") continue;
    const rawList =
      event.metadata?.visual_on_hit_pages ??
      event.metadata?.tool_metadata?.visual_on_hit_pages;
    if (!Array.isArray(rawList)) continue;
    for (const item of rawList) {
      if (!item || typeof item !== "object") continue;
      const docKey = String((item as Record<string, unknown>).document_key || "").trim();
      const page = Number((item as Record<string, unknown>).page);
      if (docKey && Number.isSafeInteger(page) && page >= 1) {
        seen.add(`${docKey}:${page}`);
      }
    }
  }
  return seen;
}

/**
 * True ONLY when a RAG search actually ran on this turn and returned no
 * supporting passage (`evidence_status === "no_match"`). Casual chat turns
 * with no RAG tool call always return `false`.
 */
export function hasRagNoMatch(events: CitationEvent[]): boolean {
  let ranRag = false;
  let anyMatch = false;
  let sawNoMatch = false;
  for (const event of events) {
    if (event?.type === "sources" && Array.isArray(event.metadata?.sources) && event.metadata.sources.length > 0) {
      anyMatch = true;
    }
    if (event?.type !== "tool_result") continue;
    const rawVisualPages =
      event.metadata?.visual_on_hit_pages ??
      event.metadata?.tool_metadata?.visual_on_hit_pages;
    if (Array.isArray(rawVisualPages) && rawVisualPages.length > 0) {
      anyMatch = true;
    }
    const tool = String(event.metadata?.tool || "").trim().toLowerCase();
    if (tool && tool !== "rag" && tool !== "rag_search") continue;
    const fallbackReason = String(
      event.metadata?.fallback_reason ??
        event.metadata?.tool_metadata?.fallback_reason ??
        "",
    ).trim();
    const shortCircuited = Boolean(
      event.metadata?.empty_shell_short_circuit?.short_circuited ??
        event.metadata?.tool_metadata?.empty_shell_short_circuit?.short_circuited,
    );
    if (fallbackReason === "empty_shell_short_circuit" || shortCircuited) {
      continue;
    }
    const status = String(
      event.metadata?.evidence_status ??
        event.metadata?.tool_metadata?.evidence_status ??
        "",
    ).trim();
    if (status === "no_match") {
      ranRag = true;
      sawNoMatch = true;
    } else if (tool === "rag" || tool === "rag_search") {
      ranRag = true;
    }
  }
  return ranRag && sawNoMatch && !anyMatch;
}

export interface Citation {
  key: string;
  materialId: string;
  /** Source label; older sources may use the physical page here. */
  page: number | null;
  sectionLocator?: string;
  revision?: string | number;
  /** One-based physical PDF page used for navigation and identity. */
  readerPage: number | null;
  /** An additional printed label, when it differs from `page`. */
  printedPage: number | null;
  /** True when the source or a known document offset supplies a printed label. */
  hasPrintedPage: boolean;
  title: string;
  excerpt: string;
  quote: string;
  bbox?: number[];
  bboxSpace?: "normalised";
  locatorOnly: boolean;
  previewUrl?: string;
  kbName: string;
  documentKey: string;
  digest: string;
}

function positivePage(value: unknown): number | null {
  if (typeof value !== "number" && typeof value !== "string") return null;
  const number = Number(value);
  return Number.isSafeInteger(number) && number > 0 ? number : null;
}

interface CitationMentions {
  physical: Set<number>;
  printed: Set<number>;
  general: Set<number>;
}

const PAGE_NUMBER = String.raw`\d{1,4}(?!\d)`;
const PAGE_RANGE = String.raw`${PAGE_NUMBER}(?:\s*[-–—~～至到]\s*${PAGE_NUMBER})?`;
const PAGE_SERIES = String.raw`(${PAGE_RANGE}(?:\s*(?:[、,，和与及]|and)\s*${PAGE_RANGE})*)`;

function collectMatches(text: string, pattern: RegExp, target: Set<number>): string {
  return text.replace(pattern, (full, captured: string) => {
    for (const segment of captured.split(/\s*(?:[、,，和与及]|and)\s*/i)) {
      const [start, end = start] = segment.split(/\s*[-–—~～至到]\s*/).map(Number);
      if (start > 0 && end >= start) {
        for (let page = start; page <= end; page++) target.add(page);
      }
    }
    return " ".repeat(full.length);
  });
}

const PHYSICAL_PAGES = new RegExp(
  String.raw`(?:(?:PDF\s*)?物理(?:页码|页)?\s*第?\s*p?\s*|PDF\s*第\s*|\b(?:PDF\s+)?physical\s+(?:pages?|p\.?)\s*|\bPDF\s*pages?\s*)${PAGE_SERIES}\s*页?`, "gi",
);
const PRINTED_PAGES = new RegExp(
  String.raw`(?:印刷(?:版)?(?:页码|页)?\s*第?\s*p?\s*|\bprinted\s+(?:pages?|p\.?)\s*)${PAGE_SERIES}\s*页?`, "gi",
);
const GENERAL_CHINESE_PAGES = new RegExp(
  String.raw`第\s*${PAGE_SERIES}\s*页`, "g",
);
const GENERAL_ENGLISH_PAGES = new RegExp(
  String.raw`\b(?:pages?|pp?\.?)\s*${PAGE_SERIES}`, "gi",
);

function extractCitationMentions(answer: string): CitationMentions {
  const physical = new Set<number>();
  const printed = new Set<number>();
  const general = new Set<number>();
  const afterPhysical = collectMatches(answer, PHYSICAL_PAGES, physical);
  const afterPrinted = collectMatches(afterPhysical, PRINTED_PAGES, printed);
  const afterChinese = collectMatches(afterPrinted, GENERAL_CHINESE_PAGES, general);
  collectMatches(afterChinese, GENERAL_ENGLISH_PAGES, general);
  return { physical, printed, general };
}

export function citedPages(answer: string): Set<number> {
  const { physical, printed, general } = extractCitationMentions(answer);
  return new Set<number>([...physical, ...printed, ...general]);
}

function locatorQuote(content: string): string {
  const paragraphs = content
    .split(/\n{2,}/)
    .map(part => part.replace(/<[^>]*>/g, " ").replace(/\s+/g, " ").trim())
    .filter(Boolean);
  return (paragraphs.find(part => part.length >= 24) || paragraphs[0] || "").slice(0, 120);
}

function mergeCitation(previous: Citation, incoming: Citation): Citation {
  // Early retrieval can know only a page. A later tool can supply its text or
  // rect; enriching the existing card must not depend on event arrival order.
  const quote = previous.quote || incoming.quote;
  const bbox = previous.bbox || incoming.bbox;
  const sameBbox = previous.bbox && incoming.bbox &&
    previous.bbox.every((value, index) => value === incoming.bbox?.[index]);
  const bboxSpace = previous.bbox
    ? previous.bboxSpace || (sameBbox ? incoming.bboxSpace : undefined)
    : incoming.bboxSpace;
  // A real label takes precedence over a physical-page fallback from a thin
  // visual source. Both sources still identify the same physical PDF page.
  const useIncomingLabel = previous.page === previous.readerPage &&
    incoming.page !== incoming.readerPage;
  const page = useIncomingLabel ? incoming.page : previous.page;
  const printedPage = useIncomingLabel
    ? incoming.printedPage
    : previous.printedPage ?? incoming.printedPage;
  return {
    ...previous,
    page,
    printedPage: printedPage === page ? null : printedPage,
    hasPrintedPage: previous.hasPrintedPage || incoming.hasPrintedPage,
    title: previous.title === "教材" ? incoming.title : previous.title,
    quote,
    excerpt: previous.quote ? previous.excerpt : incoming.excerpt || previous.excerpt,
    bbox,
    bboxSpace,
    locatorOnly: !quote && !bbox,
    previewUrl: previous.previewUrl || incoming.previewUrl,
    kbName: previous.kbName || incoming.kbName,
    documentKey: previous.documentKey || incoming.documentKey,
    digest:
      (incoming.digest || "").length > (previous.digest || "").length
        ? incoming.digest
        : previous.digest,
  };
}

export function toCitations(events: readonly CitationEvent[]): Citation[] {
  const byPage = new Map<string, Citation>();
  for (const event of events) {
    if (event?.type !== "sources" || !Array.isArray(event.metadata?.sources)) continue;
    for (const raw of event.metadata.sources as RawSource[]) {
      if (!raw || typeof raw !== "object") continue;
      // Prefer the full 64-char file SHA-256 (`source_digest`) for `digest` so
      // `/api/knowledge-bases/{kb}/source-page?source_hash=...` matches the file
      // hash instead of sending a 16-char short ID that fails hash verification.
      const fullDigest =
        (typeof raw.source_digest === "string" && raw.source_digest.trim()) ||
        (typeof raw.source_document_id === "string" && raw.source_document_id.trim()) ||
        (typeof raw.doc_id === "string" && raw.doc_id.trim()) ||
        "";
      const materialId = (
        (typeof raw.source_document_id === "string" && raw.source_document_id.trim()) ||
        (typeof raw.doc_id === "string" && raw.doc_id.trim()) ||
        fullDigest
      ).slice(0, 16);
      const digest = fullDigest;
      const mapped = Number.isSafeInteger(raw.physical_page) && (raw.physical_page ?? 0) > 0
        ? raw.physical_page : null;
      // An explicit missing mapping wins over every legacy hint, even a preview URL.
      if (!mapped && (raw.physical_page !== undefined || raw.locator_kind === "section")) {
        const sectionLocator = String(raw.locator ?? "").trim();
        const quote = raw.evidence_text?.trim() || raw.content?.trim() || "";
        const documentKey = raw.document_key?.trim() || raw.source?.trim() || "";
        const identity = digest || documentKey || raw.title;
        if (!identity || (!sectionLocator && !quote)) continue;
        const key = JSON.stringify(["section", raw.kb_name, identity, raw.revision, sectionLocator, quote]);
        byPage.set(key, {
          key, materialId, documentKey, digest, revision: raw.revision,
          page: null, readerPage: null, sectionLocator,
          printedPage: null, hasPrintedPage: false, locatorOnly: !quote,
          title: raw.title || documentKey || raw.kb_name || "",
          kbName: raw.kb_name || "", quote, excerpt: quote.slice(0, 160),
        });
        continue;
      }
      const legacyIndex = raw.page_index;
      const physicalPage = mapped ?? (typeof legacyIndex === "number" &&
        Number.isSafeInteger(legacyIndex) && legacyIndex >= 0 && Number.isSafeInteger(legacyIndex + 1)
          ? legacyIndex + 1 : null);
      const page = positivePage(raw.page) || (mapped ? physicalPage : positivePage(raw.locator) || physicalPage);
      const readerPage = physicalPage || page;
      if (!page || !readerPage || (!materialId && !(raw.kb_name && raw.document_key))) continue;
      const key = `${materialId || raw.document_key}:${readerPage}`;
      const explicitLabel = positivePage(raw.page_label);
      // Preserve the legacy MIT display only when the source has no printed
      // label and its `page` really is the physical page. Never subtract the
      // offset a second time from a label already supplied by the backend.
      const offset = raw.kb_name ? PRINTED_PAGE_OFFSET[raw.kb_name] : undefined;
      const printedLabel = explicitLabel || (page !== readerPage ? page : null) ||
        (offset && readerPage > offset ? readerPage - offset : null);
      const rawText = raw.content || raw.evidence_text || "";
      const quote = locatorQuote(rawText);
      const bbox = Array.isArray(raw.bbox) && raw.bbox.length === 4 &&
        raw.bbox.every(value => Number.isFinite(value)) &&
        raw.bbox[0] !== raw.bbox[2] && raw.bbox[1] !== raw.bbox[3]
        ? raw.bbox : undefined;
      const fallbackSourceTitle = raw.source ? raw.source.replace(/\.[^/.]+$/, "") : "";
      const rawDocKey = String(raw.document_key || "").trim();
      const rawSourcePath = String(raw.source || "").trim();
      const resolvedDocumentKey =
        rawDocKey && rawDocKey.includes(".")
          ? rawDocKey
          : rawSourcePath && rawSourcePath.includes(".")
            ? rawSourcePath
            : rawDocKey || rawSourcePath;
      const citation: Citation = {
        key,
        materialId,
        page,
        readerPage,
        printedPage: printedLabel === page ? null : printedLabel,
        hasPrintedPage: printedLabel !== null,
        title: raw.title || fallbackSourceTitle || raw.kb_name || "教材",
        excerpt: (rawText || raw.caption || "").replace(/\s+/g, " ").trim().slice(0, 160),
        quote,
        bbox,
        bboxSpace: bbox && raw.bbox_space === "normalised" ? "normalised" : undefined,
        locatorOnly: !quote && !bbox,
        revision: raw.revision,
        previewUrl: typeof raw.preview_url === "string" && raw.preview_url.startsWith("/api/")
          ? raw.preview_url
          : raw.kb_name && resolvedDocumentKey && raw.source_digest
            ? `/api/knowledge-bases/${encodeURIComponent(raw.kb_name)}/source-page?${new URLSearchParams({
              source_path: resolvedDocumentKey,
              source_hash: raw.source_digest,
              page: String(readerPage),
            }).toString()}`
            : undefined,
        kbName: raw.kb_name || "",
        documentKey: resolvedDocumentKey,
        digest,
      };
      const previous = byPage.get(key);
      byPage.set(key, previous ? mergeCitation(previous, citation) : citation);
    }
  }
  return [...byPage.values()];
}

export function partitionCitations(citations: readonly Citation[], answer: string) {
  const mentions = extractCitationMentions(answer);
  const primary: Citation[] = [];
  const extra: Citation[] = [];
  for (const citation of citations) {
    if (citation.readerPage === null || citation.page === null) {
      primary.push(citation);
      continue;
    }
    const printedValue = citation.printedPage ?? citation.page;
    const mentioned =
      mentions.physical.has(citation.readerPage) ||
      (citation.hasPrintedPage && mentions.printed.has(printedValue)) ||
      mentions.general.has(citation.page) ||
      mentions.general.has(citation.readerPage) ||
      (citation.printedPage !== null && mentions.general.has(citation.printedPage));
    (mentioned ? primary : extra).push(citation);
  }
  return { primary, extra };
}
