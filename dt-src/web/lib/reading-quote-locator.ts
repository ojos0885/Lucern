/**
 * Find a quote inside a rendered text layer, tolerantly.
 *
 * This is what turns "the model cited this sentence" into a highlight on the
 * page. It cannot be a plain `indexOf`: a pdf.js text layer splits a line into
 * many spans and preserves the PDF's own hard wraps, so the quote the model
 * copied out of the *extracted text* rarely matches the DOM text character for
 * character.
 *
 * The approach is to build a whitespace-collapsed projection of the layer's text
 * together with a map back to (segment, offset) positions, search in the
 * projection, then translate the hit back. Punctuation is softened the same way
 * the backend's matcher softens it, so curly quotes and dashes do not break a
 * match that a human would call identical.
 *
 * Pure over an array of segment strings, so the search is testable without a
 * DOM; the caller supplies the segments and maps the result back onto nodes.
 */

export interface QuotePosition {
  /** Index into the segments array. */
  segment: number;
  /** Character offset within that segment. */
  offset: number;
}

export interface QuoteRange {
  start: QuotePosition;
  end: QuotePosition;
  /**
   * Which matching pass found it — callers may want to warn on "loose".
   * "window" means no contiguous quote run was found and the best-aligned
   * middle of the quote was used instead.
   */
  mode: "exact" | "collapsed" | "softened" | "window";
}

/** Punctuation that commonly differs between a PDF and a copied quote. */
const SOFT_CHARS = new Set([
  "‘",
  "’",
  "“",
  "”",
  "–",
  "—",
  "-",
  "_",
  "'",
  '"',
  "`",
  ",",
  "，",
  "、",
  ";",
  "；",
  ":",
  "：",
  ".",
  "。",
  "!",
  "！",
  "?",
  "？",
  "(",
  ")",
  "（",
  "）",
  "[",
  "]",
  "【",
  "】",
]);

interface ProjectionOrigin extends QuotePosition {
  /** Exclusive UTF-16 end offset in the source segment (2 for surrogate pairs). */
  endOffset: number;
}

interface Projection {
  text: string;
  /** For each character in `text`, where it came from. */
  origin: ProjectionOrigin[];
}

interface ProjectOptions {
  soften: boolean;
  /**
   * Treat each segment boundary as whitespace.
   *
   * pdf.js splits a line into spans at visual breaks, and a span usually does
   * NOT end with a space — so `"…explicitly. Sinusoidal"` followed by
   * `"positional encodings…"` concatenates to `"Sinusoidalpositional"` and a
   * quote containing the space between them can never match. Inserting the
   * boundary space fixes Latin text; for CJK, which has no inter-word spaces,
   * the inserted space is what *breaks* a match. Neither choice is right for
   * both scripts, so both projections are tried.
   */
  joinWithSpace: boolean;
  /** Drop TeX sigils (`$`, `\`, braces) so flattened formulas can match. */
  stripMath?: boolean;
}

/**
 * Invisible C0/C1 control characters that PDF text extraction leaves behind.
 *
 * MinerU's text in this install carries U+0001 (and occasionally U+0004) as a
 * separator artifact — visible nowhere on the page, but present in both the
 * chunk excerpt and the pdf.js text layer at *different* positions. Keeping
 * them makes a quote that a reader can plainly see on the page fail every
 * matching pass, so they are dropped from the projection entirely.
 */
function isControlNoise(char: string): boolean {
  const code = char.charCodeAt(0);
  return code < 0x20 || (code >= 0x7f && code <= 0x9f);
}

/**
 * TeX sigils that carry no meaning once a formula has been flattened to text.
 *
 * MinerU transcribes formulas as LaTeX while pdf.js only ever sees the printed
 * glyphs, so `$f _ { j } = j ^ { 2 }$` and `fj D j 2:` have to meet somewhere.
 * Dropping the sigils keeps the letters and digits (which match) and discards
 * the punctuation that cannot.
 */
const MATH_SIGILS = new Set(["$", "\\", "{", "}", "^", "~", "&"]);

function project(segments: string[], options: ProjectOptions): Projection {
  const { soften, joinWithSpace, stripMath = false } = options;
  let text = "";
  const origin: ProjectionOrigin[] = [];
  let pendingSpace = false;

  for (let segment = 0; segment < segments.length; segment += 1) {
    if (joinWithSpace && segment > 0 && text.length > 0) pendingSpace = true;
    const value = segments[segment] ?? "";
    for (let offset = 0; offset < value.length; ) {
      const codePoint = value.codePointAt(offset);
      const charLen = codePoint !== undefined && codePoint > 0xffff ? 2 : 1;
      const char = value.slice(offset, offset + charLen);
      const endOffset = offset + charLen;
      // NFKC expands ligatures (ﬁ → fi), astral mathematical variants (𝑥 → x),
      // and compatibility forms that PDF text extraction and LLM transcription
      // disagree about. Every output UTF-16 unit maps back to the full source
      // code point [offset, endOffset) so expanding case folds (e.g. İ → i\u0307)
      // or surrogate pairs never shift downstream offsets (#3445).
      const normalized = char.normalize("NFKC").toLowerCase();
      for (let pieceIndex = 0; pieceIndex < normalized.length; pieceIndex += 1) {
        const piece = normalized[pieceIndex];
        if (/\s/.test(piece)) {
          // Collapse any whitespace run to a single space, emitted lazily so a
          // trailing run never appears in the projection.
          if (text.length > 0) pendingSpace = true;
          continue;
        }
        if (isControlNoise(piece)) continue;
        if (soften && SOFT_CHARS.has(piece)) continue;
        if (stripMath && MATH_SIGILS.has(piece)) continue;
        if (pendingSpace) {
          text += " ";
          origin.push({ segment, offset, endOffset });
          pendingSpace = false;
        }
        text += piece;
        origin.push({ segment, offset, endOffset });
      }
      offset = endOffset;
    }
  }
  return { text, origin };
}

function projectQuote(quote: string, options: ProjectOptions): string {
  return project([quote], options).text;
}

function rangeFrom(
  projection: Projection,
  index: number,
  length: number,
  mode: QuoteRange["mode"],
): QuoteRange | null {
  const start = projection.origin[index];
  const lastChar = projection.origin[index + length - 1];
  if (!start || !lastChar) return null;
  return {
    start: { segment: start.segment, offset: start.offset },
    // End offsets are exclusive, matching DOM Range semantics, and always land
    // on a complete UTF-16 code point boundary (#3445).
    end: { segment: lastChar.segment, offset: lastChar.endOffset },
    mode,
  };
}

/**
 * Locate *quote* within *segments*.
 *
 * Escalates through three passes and reports which one matched, so a caller can
 * treat a softened hit as lower-confidence. Returns null when even the softened
 * pass fails — better no highlight than a highlight on the wrong sentence.
 */
export function findQuoteRange(
  segments: string[],
  quote: string,
): QuoteRange | null {
  const needleRaw = (quote || "").trim();
  if (!needleRaw || !segments.length) return null;

  // Escalate cheapest-first, and try both boundary treatments at each strength
  // before loosening further: a Latin quote needs the joining space, a CJK one
  // needs its absence, and getting a strict match under either beats a loose
  // match under the other.
  const passes: Array<{
    soften: boolean;
    joinWithSpace: boolean;
    mode: QuoteRange["mode"];
  }> = [
    { soften: false, joinWithSpace: true, mode: "collapsed" },
    { soften: false, joinWithSpace: false, mode: "collapsed" },
    { soften: true, joinWithSpace: true, mode: "softened" },
    { soften: true, joinWithSpace: false, mode: "softened" },
  ];

  for (const pass of passes) {
    const haystack = project(segments, pass);
    const needle = projectQuote(needleRaw, pass);
    if (!needle) continue;
    const at = haystack.text.indexOf(needle);
    if (at >= 0) return rangeFrom(haystack, at, needle.length, pass.mode);
  }

  // Last resort: the longest prefix of the quote that does appear. A model often
  // quotes a sentence and then keeps writing its own words, so the head is the
  // reliable part — but a *fixed* head length is not, because it may itself run
  // past where the document stops matching. Binary search works because prefix
  // matching is monotonic: if a prefix of length L is present, so is every
  // shorter one.
  for (const joinWithSpace of [true, false]) {
    const haystack = project(segments, { soften: true, joinWithSpace });
    const needle = projectQuote(needleRaw, { soften: true, joinWithSpace });
    const longest = longestPrefixMatch(haystack.text, needle);
    if (longest) {
      return rangeFrom(haystack, longest.at, longest.length, "softened");
    }
  }

  // A LaTeX transcription of a formula-heavy question can lose every contiguous
  // run (MinerU writes `$f _ { j } = j ^ { 2 }$`, the page prints `fj D j 2:`),
  // but the words and numbers still line up in order. Align quote tokens against
  // the best window of page tokens and only accept a dense, local alignment.
  for (const stripMath of [true, false]) {
    const options = { soften: true, joinWithSpace: true, stripMath };
    const haystack = project(segments, options);
    const needle = projectQuote(needleRaw, options);
    const matched = windowMatch(haystack, needle);
    if (matched) {
      return rangeFrom(haystack, matched.at, matched.length, "window");
    }
  }
  return null;
}

/** Shortest prefix worth highlighting, and the share of the quote it must cover. */
const MIN_PREFIX_CHARS = 12;
const MIN_PREFIX_SHARE = 0.25;

function longestPrefixMatch(
  haystack: string,
  needle: string,
): { at: number; length: number } | null {
  const floor = Math.max(
    MIN_PREFIX_CHARS,
    Math.ceil(needle.length * MIN_PREFIX_SHARE),
  );
  if (needle.length < floor) return null;

  let low = floor;
  let high = needle.length;
  let best: { at: number; length: number } | null = null;
  while (low <= high) {
    const mid = (low + high) >> 1;
    const at = haystack.indexOf(needle.slice(0, mid));
    if (at >= 0) {
      best = { at, length: mid };
      low = mid + 1;
    } else {
      high = mid - 1;
    }
  }
  return best;
}

/** One word/number run in a projection, with its character offsets. */
interface MatchToken {
  start: number;
  end: number;
  text: string;
}

const TOKEN_PATTERN = /[\p{L}\p{N}]+/gu;

function tokensOf(text: string): MatchToken[] {
  const tokens: MatchToken[] = [];
  TOKEN_PATTERN.lastIndex = 0;
  let match: RegExpExecArray | null;
  while ((match = TOKEN_PATTERN.exec(text))) {
    tokens.push({
      start: match.index,
      end: match.index + match[0].length,
      text: match[0],
    });
  }
  return tokens;
}

/** At most this many adjacent tokens may fuse into one on either side. */
const MAX_MERGED_TOKENS = 4;
/** Quote tokens outside the dense alignment floor are never highlighted. */
const WINDOW_MIN_QUOTE_TOKENS = 8;
const WINDOW_MIN_COVERED_TOKENS = 10;
const WINDOW_MIN_COVERAGE = 0.6;
/** Tokens of slack on each side of the quote when scanning a page. */
const WINDOW_SLACK_TOKENS = 2;

interface TokenAlignment {
  /** Quote tokens the alignment explains (not just the exact matches). */
  covered: number;
  /** First/last page-token indexes touched by the alignment. */
  first: number;
  last: number;
}

/**
 * Order-preserving alignment of quote tokens against a page window.
 *
 * Exact token equality is too strict for OCR: `135` on the page is `1 3 5` in
 * the quote, and `fj` is `f j`. A page token may therefore consume up to
 * {@link MAX_MERGED_TOKENS} adjacent quote tokens when their concatenation is
 * equal, and vice versa. Only tokens that take part in a match count toward the
 * score, so inserted noise (`mathrm`, `quad`, a stray equals sign) is free.
 */
function alignTokens(quote: string[], page: string[]): TokenAlignment | null {
  const n = quote.length;
  const m = page.length;
  if (!n || !m) return null;
  // dp[i][j] = covered quote tokens for quote[i..] against page[j..].
  const dp: Int32Array[] = Array.from({ length: n + 1 }, () => new Int32Array(m + 1));
  // 0 = skip quote token, 1 = skip page token, 2.. = page token covers k quote
  // tokens (k = action - 1), 2 + MAX_MERGED_TOKENS.. = quote token covers k page
  // tokens (k = action - 1 - MAX_MERGED_TOKENS).
  const action: Int8Array[] = Array.from({ length: n + 1 }, () => new Int8Array(m + 1));

  for (let i = n - 1; i >= 0; i -= 1) {
    for (let j = m - 1; j >= 0; j -= 1) {
      let best = dp[i + 1][j];
      let act = 0;
      if (dp[i][j + 1] > best) {
        best = dp[i][j + 1];
        act = 1;
      }
      for (let k = 1; k <= MAX_MERGED_TOKENS && i + k <= n; k += 1) {
        let joined = "";
        for (let q = 0; q < k; q += 1) joined += quote[i + q];
        if (joined !== page[j]) continue;
        const value = k + dp[i + k][j + 1];
        if (value > best) {
          best = value;
          act = 1 + k;
        }
      }
      for (let k = 2; k <= MAX_MERGED_TOKENS && j + k <= m; k += 1) {
        let joined = "";
        for (let p = 0; p < k; p += 1) joined += page[j + p];
        if (joined !== quote[i]) continue;
        const value = 1 + dp[i + 1][j + k];
        if (value > best) {
          best = value;
          act = 1 + MAX_MERGED_TOKENS + k;
        }
      }
      dp[i][j] = best;
      action[i][j] = act;
    }
  }

  if (dp[0][0] <= 0) return null;
  let i = 0;
  let j = 0;
  let first = -1;
  let last = -1;
  while (i < n && j < m) {
    const act = action[i][j];
    if (act === 0) {
      i += 1;
      continue;
    }
    if (act === 1) {
      j += 1;
      continue;
    }
    if (act <= 1 + MAX_MERGED_TOKENS) {
      if (first < 0) first = j;
      last = j;
      i += act - 1;
      j += 1;
      continue;
    }
    const k = act - 1 - MAX_MERGED_TOKENS;
    if (first < 0) first = j;
    last = j + k - 1;
    i += 1;
    j += k;
  }
  if (first < 0) return null;
  return { covered: dp[0][0], first, last };
}

/**
 * Best token-aligned run of *quote* inside *haystack*.
 *
 * Returns character offsets into the projection, or null when even the best
 * window is too thin to be credible. The scan is deliberately narrow (a window
 * the length of the quote) so a common word cannot pull the highlight across
 * half the page.
 */
function windowMatch(
  haystack: Projection,
  quoteText: string,
): { at: number; length: number } | null {
  const pageTokens = tokensOf(haystack.text);
  const quoteTokens = tokensOf(quoteText);
  if (
    quoteTokens.length < WINDOW_MIN_QUOTE_TOKENS ||
    pageTokens.length < WINDOW_MIN_QUOTE_TOKENS
  ) {
    return null;
  }
  const quote = quoteTokens.map((token) => token.text);
  const width = Math.min(pageTokens.length, quoteTokens.length + WINDOW_SLACK_TOKENS);
  if (width < 4) return null;

  const starts: number[] = [];
  const step = Math.max(1, Math.floor(width / 4));
  for (let start = 0; start + width <= pageTokens.length; start += step) {
    starts.push(start);
  }
  const tail = pageTokens.length - width;
  if (tail >= 0 && starts[starts.length - 1] !== tail) starts.push(tail);

  let best: (TokenAlignment & { start: number }) | null = null;
  for (const start of starts) {
    const page = pageTokens.slice(start, start + width).map((token) => token.text);
    const aligned = alignTokens(quote, page);
    if (!aligned) continue;
    if (!best || aligned.covered > best.covered) best = { ...aligned, start };
    if (best.covered === quote.length) break;
  }
  if (!best) return null;

  const required = Math.max(
    WINDOW_MIN_COVERED_TOKENS,
    Math.ceil(quote.length * WINDOW_MIN_COVERAGE),
  );
  if (best.covered < required) return null;

  const first = pageTokens[best.start + best.first];
  const last = pageTokens[best.start + best.last];
  if (!first || !last) return null;
  const length = last.end - first.start;
  // A credible run is local: words scattered over a page are not a citation.
  if (length <= 0 || length > Math.max(320, quoteText.length * 6)) return null;
  return { at: first.start, length };
}

/**
 * Split plain unit text into marked and unmarked runs.
 *
 * Used by the text view (non-PDF materials), where highlights cannot be
 * geometric: the text reflows with the pane width, so a stored rectangle would
 * drift. Anchoring on the quote instead makes a mark reflow-proof — and it is
 * the same anchor the Markdown export uses, so the two always agree.
 *
 * Overlapping marks are resolved by taking the earliest, longest one and
 * skipping any that would intersect it; a nested highlight would otherwise
 * produce nested `<mark>` runs whose colours multiply into mud.
 */
/**
 * Case-fold with an explicit origin map back to UTF-16 offsets in `value` (#3445).
 *
 * Letters such as Turkish `İ` (`U+0130`) expand from 1 UTF-16 unit to 2 (`i\u0307`)
 * under `toLowerCase()`, and astral symbols occupy 2 UTF-16 units. Tracking
 * `(startOffset, endOffset)` per folded code unit guarantees matched ranges
 * always slice `value` at exact original character boundaries without drift.
 */
interface FoldedIndex {
  text: string;
  starts: number[];
  ends: number[];
}

function foldWithOrigin(value: string): FoldedIndex {
  let text = "";
  const starts: number[] = [];
  const ends: number[] = [];
  for (let offset = 0; offset < value.length; ) {
    const codePoint = value.codePointAt(offset);
    const charLen = codePoint !== undefined && codePoint > 0xffff ? 2 : 1;
    const endOffset = offset + charLen;
    const lower = value.slice(offset, endOffset).toLowerCase();
    for (let i = 0; i < lower.length; i += 1) {
      text += lower[i];
      starts.push(offset);
      ends.push(endOffset);
    }
    offset = endOffset;
  }
  return { text, starts, ends };
}

export function segmentTextByQuotes<T extends { quote: string }>(
  text: string,
  marks: T[],
): Array<{ text: string; mark: T | null }> {
  if (!text) return [];
  const found: Array<{ start: number; end: number; mark: T }> = [];
  const haystack = foldWithOrigin(text);
  let collapsedHaystack: Projection | null = null;

  for (const mark of marks) {
    const rawQuote = (mark.quote || "").trim();
    if (!rawQuote) continue;
    const needle = rawQuote.toLowerCase();
    const at = haystack.text.indexOf(needle);
    if (at >= 0) {
      const start = haystack.starts[at];
      const end = haystack.ends[at + needle.length - 1];
      if (start !== undefined && end !== undefined && end > start) {
        found.push({ start, end, mark });
        continue;
      }
    }

    // Fall back to whitespace-collapsed & NFKC-normalized projection while
    // preserving exact source UTF-16 offsets via the projection origin table.
    collapsedHaystack ??= project([text], { soften: false, joinWithSpace: false });
    const collapsedNeedle = projectQuote(rawQuote, { soften: false, joinWithSpace: false });
    if (!collapsedNeedle) continue;
    const collapsedAt = collapsedHaystack.text.indexOf(collapsedNeedle);
    if (collapsedAt < 0) continue;
    const mapped = rangeFrom(collapsedHaystack, collapsedAt, collapsedNeedle.length, "collapsed");
    if (mapped && mapped.end.offset > mapped.start.offset) {
      found.push({ start: mapped.start.offset, end: mapped.end.offset, mark });
    }
  }

  found.sort((a, b) => a.start - b.start || b.end - a.end);
  const kept: typeof found = [];
  for (const candidate of found) {
    if (kept.some((k) => candidate.start < k.end && candidate.end > k.start)) {
      continue;
    }
    kept.push(candidate);
  }

  const runs: Array<{ text: string; mark: T | null }> = [];
  let cursor = 0;
  for (const range of kept) {
    if (range.start > cursor) {
      runs.push({ text: text.slice(cursor, range.start), mark: null });
    }
    runs.push({ text: text.slice(range.start, range.end), mark: range.mark });
    cursor = range.end;
  }
  if (cursor < text.length) {
    runs.push({ text: text.slice(cursor), mark: null });
  }
  return runs;
}

/** Collect the text nodes of a rendered layer, in document order. */
export function collectTextNodes(container: Element): Text[] {
  const walker = document.createTreeWalker(container, NodeFilter.SHOW_TEXT);
  const nodes: Text[] = [];
  let current = walker.nextNode();
  while (current) {
    nodes.push(current as Text);
    current = walker.nextNode();
  }
  return nodes;
}

/**
 * Build a DOM Range for *quote* inside *container*, or null.
 *
 * Kept separate from {@link findQuoteRange} so the search logic stays pure and
 * this adapter stays trivial enough to eyeball.
 */
export interface QuoteMatch {
  range: Range;
  /** Which pass found it, so the caller can label the highlight. */
  mode: QuoteRange["mode"];
}

export function domMatchForQuote(
  container: Element,
  quote: string,
): QuoteMatch | null {
  const nodes = collectTextNodes(container);
  if (!nodes.length) return null;
  const found = findQuoteRange(
    nodes.map((node) => node.textContent ?? ""),
    quote,
  );
  if (!found) return null;

  const startNode = nodes[found.start.segment];
  const endNode = nodes[found.end.segment];
  if (!startNode || !endNode) return null;

  const range = document.createRange();
  try {
    range.setStart(startNode, Math.min(found.start.offset, startNode.length));
    range.setEnd(endNode, Math.min(found.end.offset, endNode.length));
  } catch {
    return null;
  }
  return range.collapsed ? null : { range, mode: found.mode };
}

export function domRangeForQuote(
  container: Element,
  quote: string,
): Range | null {
  return domMatchForQuote(container, quote)?.range ?? null;
}
