"""Parse explicit physical page references for both reading chat transports."""

import re

_MENTIONED_EN_PAGE_RE = re.compile(
    r"(?<![A-Za-z0-9_])\[?(?:pp?\.|pages?)\s*"
    r"(\d{1,4}(?:\s*[-–—~～]\s*\d{1,4})?(?:\s*(?:,|\band\b)\s*\d{1,4}(?:\s*[-–—~～]\s*\d{1,4})?)*)\]?",
    re.IGNORECASE,
)
_MENTIONED_ZH_PAGE_RE = re.compile(
    r"第\s*(\d{1,4}(?:\s*[-–—~～至到]\s*\d{1,4})?(?:\s*[、,，和与及]\s*\d{1,4}(?:\s*[-–—~～至到]\s*\d{1,4})?)*)\s*页"
)


def extract_mentioned_pages(
    question: str,
    *,
    max_unit_count: int,
    page_window: tuple[int, int] | None = None,
    limit: int = 5,
) -> list[int]:
    """Extract explicitly mentioned 1-based physical pages/ranges from the learner's question."""
    if not question or max_unit_count < 1 or limit <= 0:
        return []
    lo_bound = max(1, page_window[0]) if page_window is not None else 1
    hi_bound = min(max_unit_count, page_window[1]) if page_window is not None else max_unit_count
    if lo_bound > hi_bound:
        return []
    pages: list[int] = []
    for pattern in (_MENTIONED_EN_PAGE_RE, _MENTIONED_ZH_PAGE_RE):
        for match in pattern.finditer(question):
            raw_series = match.group(1) or ""
            for seg in re.split(
                r"\s*(?:[、,，和与及]|\band\b)\s*", raw_series, flags=re.IGNORECASE
            ):
                piece = seg.strip()
                if not piece:
                    continue
                range_m = re.match(r"^(\d+)\s*[-–—~～至到]\s*(\d+)$", piece)
                if range_m:
                    a, b = int(range_m.group(1)), int(range_m.group(2))
                    if a > b:
                        a, b = b, a
                    for p in range(a, min(b, a + limit - 1) + 1):
                        if lo_bound <= p <= hi_bound and p not in pages:
                            pages.append(p)
                            if len(pages) >= limit:
                                return pages
                elif piece.isdigit():
                    p = int(piece)
                    if lo_bound <= p <= hi_bound and p not in pages:
                        pages.append(p)
                        if len(pages) >= limit:
                            return pages
    return pages
