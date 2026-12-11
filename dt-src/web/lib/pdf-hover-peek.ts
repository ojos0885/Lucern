/**
 * R90 (RT-07 / RT-15): Zero-Token PDF Hover Peek Reference Parser & Gesture Yield Guard.
 *
 * Strictly matches explicit academic reference patterns (`[12]`, `[1, 2]`,
 * `(Author et al., 2023)`, `Eq. (3)`, `Fig. 2`, `Table 1`, `Theorem 2`) with
 * zero single-letter false fires, and yields unconditionally to Apple Pencil
 * (`pen`), touch, Ink Mode, and Area Snip Mode.
 */

export type HoverReferenceKind = "citation" | "equation" | "figure";

export interface HoverReferenceMatch {
  target: string;
  kind: HoverReferenceKind;
}

const NUMERIC_CITE_RE = /\[(\d{1,3}(?:\s*[,;\u2013\u2014-]\s*\d{1,3})*)\]/;
const AUTHOR_YEAR_RE =
  /\(([A-Z][A-Za-z\u00C0-\u024F'-]+(?:\s+(?:et\s+al\.|&\s+[A-Z][A-Za-z\u00C0-\u024F'-]+|and\s+[A-Z][A-Za-z\u00C0-\u024F'-]+))?,?\s*(?:19|20)\d{2}[a-z]?)\)/;
const EQUATION_REF_RE =
  /\b((?:Eq(?:uation)?s?\.?|Theorem|Lemma|Proposition|Corollary)\s*\(?\d+(?:\.\d+)?\)?)/i;
const FIGURE_TABLE_RE =
  /\b((?:Fig(?:ure)?s?\.?|Tab(?:le)?s?\.?|Algorithm)\s*\d+(?:\.\d+)?[a-z]?)/i;

/**
 * Extract an explicit academic reference token from a hovered `.textLayer` span.
 * Returns `null` for plain prose or single-letter math variables so hover peek
 * never spams popups while reading normally.
 */
export function extractHoverReferenceTarget(rawText: string): HoverReferenceMatch | null {
  const text = (rawText || "").replace(/\s+/g, " ").trim();
  if (!text || text.length > 260) return null;

  const numCite = text.match(NUMERIC_CITE_RE);
  if (numCite) {
    return { target: numCite[0], kind: "citation" };
  }

  const authorCite = text.match(AUTHOR_YEAR_RE);
  if (authorCite) {
    return { target: authorCite[0], kind: "citation" };
  }

  const eqRef = text.match(EQUATION_REF_RE);
  if (eqRef) {
    return { target: eqRef[1], kind: "equation" };
  }

  const figRef = text.match(FIGURE_TABLE_RE);
  if (figRef) {
    return { target: figRef[1], kind: "figure" };
  }

  return null;
}

/**
 * RT-15 Hard Gesture Priority Guard:
 * Hover Peek MUST yield unconditionally to Ink Mode, Area Snip Mode,
 * Apple Pencil (`pen`), and touch pointers. Only desktop `mouse` pointers
 * with Hover Peek enabled may arm the 350ms dwell timer.
 */
export function shouldAllowHoverPeek(params: {
  inkMode: boolean;
  snipMode: boolean;
  hoverPeekEnabled: boolean;
  pointerType: string;
  altKey?: boolean;
  snipActive?: boolean;
}): boolean {
  if (
    params.inkMode ||
    params.snipMode ||
    params.altKey ||
    params.snipActive ||
    !params.hoverPeekEnabled
  ) {
    return false;
  }
  return params.pointerType === "mouse";
}
