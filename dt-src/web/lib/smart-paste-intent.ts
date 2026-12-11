/**
 * R84.1: 0-Token deterministic paste/input intent detector for academic identifiers.
 * Fails closed on normal prose/search keywords so zero-click shortcuts never false-fire.
 */

export type AcademicPasteIntent =
  | { kind: "paper"; value: string }
  | { kind: "bib"; value: string };

const BIBTEX_RE =
  /@(?:article|inproceedings|proceedings|book|incollection|inbook|phdthesis|mastersthesis|techreport|misc|unpublished)\s*\{/i;
const ARXIV_URL_RE = /^https?:\/\/(?:www\.)?arxiv\.org\/(?:abs|pdf|html)\/[A-Za-z0-9._/-]+/i;
const ARXIV_ID_RE = /^(?:arXiv:)?\d{4}\.\d{4,5}(?:v\d+)?$/i;
const DOI_URL_RE = /^https?:\/\/(?:dx\.)?doi\.org\/10\.\d{4,9}\/[^\s]+$/i;
const DOI_BARE_RE = /^(?:doi:\s*)?10\.\d{4,9}\/[^\s]+$/i;

export function detectAcademicPasteIntent(raw: string): AcademicPasteIntent | null {
  const trimmed = (raw || "").trim();
  if (!trimmed || trimmed.length > 50_000) return null;

  if (BIBTEX_RE.test(trimmed)) {
    return { kind: "bib", value: trimmed };
  }

  // Single-line identifier check for arXiv URL/ID or DOI
  if (!trimmed.includes("\n") && trimmed.length <= 240) {
    if (
      ARXIV_URL_RE.test(trimmed) ||
      ARXIV_ID_RE.test(trimmed) ||
      DOI_URL_RE.test(trimmed) ||
      DOI_BARE_RE.test(trimmed)
    ) {
      return { kind: "paper", value: trimmed };
    }
  }

  return null;
}
