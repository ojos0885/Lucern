from __future__ import annotations

from pathlib import Path
import re
from typing import Any

from deeptutor.reading.export_helpers import (
    latex_to_omml_xml_checked,
    mask_non_math_regions,
)
from deeptutor.utils.latex.scanner import extract_math_islands

_PAGE_CITE_RE = re.compile(
    r"(?:\[|\()(?:p\.?|page\s*|第)\s*(\d{1,4})(?:页)?(?:\]|\))", re.IGNORECASE
)


def audit_cowriter_docx_pre_export(
    markdown_text: str,
    *,
    fts_index: Any | None = None,
    reading_store: Any | None = None,
    material_id: str = "",
) -> dict[str, Any]:
    """SYN-19: Pre-export dual deterministic healthcheck: OMML formula fidelity + real local page citation audit.

    RL2 strict zero-fake-green invariant: NEVER marks an unchecked or out-of-bounds page (e.g. [p.9999])
    as `verified_pages`. Only pages genuinely verified against `ReadingStore` bounds or `ReadingFtsIndex`
    enter `verified_pages`.
    """
    text = markdown_text or ""

    masked_text = mask_non_math_regions(text)
    formula_spans = [
        span.body.strip() for span in extract_math_islands(masked_text) if span.body.strip()
    ]

    omml_ok = 0
    omml_fallbacks: list[dict[str, Any]] = []
    for idx, latex in enumerate(formula_spans, start=1):
        _xml, fell_back = latex_to_omml_xml_checked(latex)
        if fell_back:
            omml_fallbacks.append(
                {"index": idx, "latex": latex[:120], "reason": "degraded_to_plain_text_omml"}
            )
        else:
            omml_ok += 1

    # Verify page citations strictly against ReadingStore / ReadingFtsIndex (ZERO fake green lights!)
    cited_pages = sorted({int(m.group(1)) for m in _PAGE_CITE_RE.finditer(text)})
    verified_pages: list[int] = []
    unverified_pages: list[int] = []
    local_index_checked = bool(reading_store is not None or fts_index is not None)

    if cited_pages:
        if not local_index_checked:
            # Strict RL2 honesty: without a local index/store, cited pages are UNVERIFIED (never fake-verified!)
            unverified_pages = list(cited_pages)
        else:
            # Preload valid page ceiling from ReadingStore (specific material or max across allowed local library)
            allowed_mats: set[str] | None = getattr(fts_index, "allowed_material_ids", None)
            max_valid_page = 0
            specific_checked = False
            if reading_store is not None:
                try:
                    if (
                        material_id
                        and hasattr(reading_store, "exists")
                        and reading_store.exists(material_id)
                    ):
                        if allowed_mats is None or material_id in allowed_mats:
                            mf = reading_store.manifest(material_id)
                            max_valid_page = int(getattr(mf, "unit_count", 0) or 0)
                            specific_checked = True
                    elif not material_id and hasattr(reading_store, "list_materials"):
                        mats = reading_store.list_materials() or []
                        if allowed_mats is not None:
                            mats = [
                                m
                                for m in mats
                                if str(getattr(m, "material_id", "") or "") in allowed_mats
                            ]
                        if mats:
                            max_valid_page = max(
                                int(getattr(m, "unit_count", 0) or 0) for m in mats
                            )
                except Exception:
                    max_valid_page = 0

            for p in cited_pages:
                found = False
                if p >= 1 and max_valid_page >= p:
                    found = True
                elif not specific_checked and fts_index is not None:
                    try:
                        if hasattr(fts_index, "get_page_text"):
                            found = bool(fts_index.get_page_text(material_id, p))
                        elif (
                            allowed_mats is None
                            and hasattr(fts_index, "db_path")
                            and Path(fts_index.db_path).exists()
                        ):
                            from contextlib import closing as _cl
                            import sqlite3 as _sq

                            with _cl(_sq.connect(fts_index.db_path, timeout=3)) as _c:
                                has_tbl = _c.execute(
                                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='reading_units'"
                                ).fetchone()
                                if has_tbl:
                                    if material_id:
                                        row = _c.execute(
                                            "SELECT 1 FROM reading_units WHERE material_id = ? AND locator = ? LIMIT 1",
                                            (material_id, p),
                                        ).fetchone()
                                    else:
                                        row = _c.execute(
                                            "SELECT 1 FROM reading_units WHERE locator = ? LIMIT 1",
                                            (p,),
                                        ).fetchone()
                                    found = row is not None
                        elif hasattr(fts_index, "search"):
                            hits = fts_index.search(str(p), limit=5) or []
                            found = any(
                                int(h.get("locator") or h.get("page") or 0) == p for h in hits
                            )
                    except Exception:
                        found = False
                if found:
                    verified_pages.append(p)
                else:
                    unverified_pages.append(p)

    export_ready = len(omml_fallbacks) == 0 and len(unverified_pages) == 0
    return {
        "synergy_id": "SYN-19",
        "export_ready": export_ready,
        "formula_check": {
            "total_formulas": len(formula_spans),
            "native_omml_ok": omml_ok,
            "fallback_count": len(omml_fallbacks),
            "fallbacks": omml_fallbacks,
        },
        "citation_check": {
            "cited_pages": cited_pages,
            "verified_pages": verified_pages,
            "unverified_pages": unverified_pages,
            "local_index_checked": local_index_checked,
        },
    }
