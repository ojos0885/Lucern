---
name: deeptutor-reader
description: Diagnose DeepTutor PDF page labels, evidence rectangles, highlights and return-to-source. Use for PDF 跳页、印刷页错位、视觉切片和高亮偏移.
---

# Verify the exact page and highlight

Follow the [source page identity](../../../deeptutor/services/rag/source_pages.py) into [citation cards](../../../web/lib/citation-sources.ts) and the [reader projection](../../../web/components/reading/PdfDocumentView.tsx). The physical page is one-based. Raw PDF indices start at zero. A Roman or repeated printed label is display metadata; it cannot identify a physical page by itself.

Run `python .agents/skills/deeptutor-reader/scripts/check_page_offset.py --json` from `dt-src` with Node 22.6+ available. Set `NODE_BINARY` to an alternate executable when necessary. The probe calls the production TypeScript projection, then checks against a known page count. `--input` accepts an array of cases with `id, sources, total, expected`; each expected card is `[physical, displayed, additionalPrinted]`.

- [ ] Explicit labels outrank legacy fallback. The offset of 13 belongs to the named legacy Strang source. Include a second book, front matter and two physical pages with one label.
- [ ] Record the unit and rectangle shape before comparing with a viewport. Normalised visual slices use a 0–1000 grid. The same x=697 is valid on that grid and outside a 612-point page. Use the actual rotated/cropped viewport for a screenshot.
- [ ] Verify a text quote and a visual-only citation with the actual reader. Check the material digest, final page, a nonempty highlight where expected, and restoration to the original answer. The offline probe does not render a PDF.

Codex owns source semantics. Gemini owns the visible jump, focus and return action.
