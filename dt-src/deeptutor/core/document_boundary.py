"""Format externally sourced text for learner-facing agents."""

import html
import re
import secrets

from deeptutor.core.untrusted_content import clean_text

_BOUNDARY_TAG_RE = re.compile(r"<\s*(/?)\s*untrusted_document\b([^>]*)>", re.IGNORECASE)


def wrap_untrusted_document(
    content: str,
    *,
    source: str = "",
    page: int | str | None = None,
    nonce: str | None = None,
) -> str:
    """Wrap untrusted retrieved document text safely inside nonced `<untrusted_document>` boundaries."""
    cleaned = clean_text(str(content or ""))
    body = _BOUNDARY_TAG_RE.sub(
        lambda m: f"&lt;{m.group(1)}untrusted_document{m.group(2)}&gt;",
        cleaned,
    )
    tok = html.escape(str(nonce or secrets.token_hex(8)), quote=True)
    attrs: list[str] = [f'nonce="{tok}"']
    clean_source = html.escape(clean_text(str(source or "")).strip()[:160], quote=True)
    if clean_source:
        attrs.append(f'source="{clean_source}"')
    if page is not None and str(page).strip():
        clean_page = html.escape(clean_text(str(page)).strip()[:32], quote=True)
        attrs.append(f'page="{clean_page}"')
    attr_str = " " + " ".join(attrs)
    return f"<untrusted_document{attr_str}>\n{body}\n</untrusted_document>"
