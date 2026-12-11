"""HTML-to-markdown extraction for documentation sites.

Strips navigation chrome, sidebars, and boilerplate, then converts the
main article content to clean markdown preserving structure.
"""

from __future__ import annotations

import html as _html
import logging
import re
from urllib.parse import urljoin, urlparse

logger = logging.getLogger(__name__)

# Tags to completely remove before extraction
_STRIP_TAGS = (
    "script",
    "style",
    "noscript",
    "template",
    "nav",
    "header",
    "footer",
    "aside",
    "iframe",
    "svg",
    "form",
    "button",
    "input",
    "select",
)

# SEC iXBRL metadata containers that carry hidden context/schema URIs rather than
# readable financial statements (never strip ix:nonfraction / ix:nonnumeric).
_IXBRL_METADATA_TAGS = frozenset(
    {
        "ix:header",
        "ix:hidden",
        "ix:references",
        "ix:resources",
        "ix:relationship",
    }
)
_XML_DECL_RE = re.compile(r"^\s*(?:<\?xml\b[^>]*\?>\s*)+", re.I)
_HIDDEN_STYLE_RE = re.compile(
    r"(?:^|[;\s])(?:"
    r"display\s*:\s*none\b"
    r"|visibility\s*:\s*hidden\b"
    r"|opacity\s*:\s*0(?:\.0+)?(?:\s*!important)?(?:\s*;|\s*$)"
    r"|clip-path\s*:\s*inset\(\s*(?:50|9\d|100)%"
    r"|clip\s*:\s*rect\(\s*0(?:px)?[,\s]+0(?:px)?[,\s]+0(?:px)?[,\s]+0(?:px)?\s*\)"
    r"|font-size\s*:\s*(?:0(?:\.\d+)?|1(?:\.[0-4]\d*)?)(?:px|pt|em|rem|%)?(?:\s*!important)?(?:\s*;|\s*$)"
    r"|(?:left|top|text-indent)\s*:\s*-\d{4,}px"
    r"|color\s*:\s*(?:transparent\b|rgba\(\s*\d+\s*,\s*\d+\s*,\s*\d+\s*,\s*0(?:\.0+)?\s*\))"
    r"|transform\s*:\s*[^;]*\bscale(?:3d|x|y)?\(\s*0(?:\.0+)?(?:\s*,\s*0(?:\.0+)?)?\s*\)"
    r")",
    re.I,
)
_WHITE_COLOR_PROP_RE = re.compile(
    r"(?:^|[;\s])color\s*:\s*(?:white|#f[a-f0-9]f[a-f0-9]f[a-f0-9]|#fff\b|rgb\(\s*2(?:4[4-9]|5[0-5])\s*,\s*2(?:4[4-9]|5[0-5])\s*,\s*2(?:4[4-9]|5[0-5])\s*\))",
    re.I,
)
_WHITE_BG_PROP_RE = re.compile(
    r"(?:^|[;\s])background(?:-color)?\s*:\s*(?:white|#f[a-f0-9]f[a-f0-9]f[a-f0-9]|#fff\b|rgb\(\s*2(?:4[4-9]|5[0-5])\s*,\s*2(?:4[4-9]|5[0-5])\s*,\s*2(?:4[4-9]|5[0-5])\s*\))",
    re.I,
)
_ZERO_BOX_W_RE = re.compile(r"(?:^|[;\s])(?:max-)?width\s*:\s*0(?:px|pt|em|rem|%)?(?:\s*!important)?(?:\s*;|\s*$)", re.I)
_ZERO_BOX_H_RE = re.compile(r"(?:^|[;\s])(?:max-)?height\s*:\s*0(?:px|pt|em|rem|%)?(?:\s*!important)?(?:\s*;|\s*$)", re.I)
_OVERFLOW_HIDDEN_RE = re.compile(r"(?:^|[;\s])overflow(?:-[xy])?\s*:\s*hidden\b", re.I)
_CSS_RULE_RE = re.compile(r"([^{}]+)\{([^{}]+)\}")
_CSS_COMMENT_RE = re.compile(r"/\*.*?\*/", re.S)


def _is_hidden_css_body(style_text: str) -> bool:
    """R17-MED-02: Detect visual-cloaking CSS declarations (display/visibility/opacity/clip/micro-font/
    offscreen/transparent/scale(0)/zero-box+overflow:hidden/white-on-white)."""
    if not style_text:
        return False
    if _HIDDEN_STYLE_RE.search(style_text):
        return True
    if _WHITE_COLOR_PROP_RE.search(style_text) and _WHITE_BG_PROP_RE.search(style_text):
        return True
    if _OVERFLOW_HIDDEN_RE.search(style_text) and (_ZERO_BOX_W_RE.search(style_text) or _ZERO_BOX_H_RE.search(style_text)):
        return True
    return False


def _collect_hidden_css_selectors(tree) -> tuple[set[str], set[str], set[tuple[str, str | None]]]:
    """BUG-40 + R17-MED-02 + B9: Extract `.class`, `#id`, and `[attr]`/`[attr=val]` selectors
    whose `<style>` rule hides text visually."""
    hidden_classes: set[str] = set()
    hidden_ids: set[str] = set()
    hidden_attrs: set[tuple[str, str | None]] = set()
    for style_el in tree.xpath(".//style"):
        css_text = _CSS_COMMENT_RE.sub("", style_el.text_content() or "")
        for m in _CSS_RULE_RE.finditer(css_text):
            selectors_raw, body = m.group(1), m.group(2)
            if not _is_hidden_css_body(body):
                continue
            for sel in selectors_raw.split(","):
                s = sel.strip()
                if not s:
                    continue
                # Extract the rightmost target segment after descendant/child/sibling combinators
                tail = re.split(r"[\s>+~]+", s)[-1].strip()
                # Ignore pseudo-element/state rules like `:hover`
                if ":" in tail:
                    continue
                for cm in re.finditer(r"\.([a-z0-9_-]+)", tail, re.I):
                    hidden_classes.add(cm.group(1).lower())
                for im in re.finditer(r"#([a-z0-9_-]+)", tail, re.I):
                    hidden_ids.add(im.group(1).lower())
                for am in re.finditer(
                    r"\[\s*([a-z0-9_-]+)(?:\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s\]]+)))?\s*\]",
                    tail,
                    re.I,
                ):
                    attr_name = am.group(1).lower()
                    attr_val = am.group(2) if am.group(2) is not None else (
                        am.group(3) if am.group(3) is not None else am.group(4)
                    )
                    hidden_attrs.add((attr_name, attr_val.lower() if attr_val is not None else None))
    return hidden_classes, hidden_ids, hidden_attrs


def _matches_hidden_css_selector(
    el,
    hidden_classes: set[str],
    hidden_ids: set[str],
    hidden_attrs: set[tuple[str, str | None]] | None = None,
) -> bool:
    if hidden_ids:
        el_id = str(el.get("id") or "").strip().lower()
        if el_id and el_id in hidden_ids:
            return True
    if hidden_classes:
        cls_raw = str(el.get("class") or "").strip().lower()
        if cls_raw and (set(cls_raw.split()) & hidden_classes):
            return True
    if hidden_attrs:
        for attr_name, expected_val in hidden_attrs:
            actual = el.get(attr_name)
            if actual is None:
                continue
            if expected_val is None or str(actual).strip().lower() == expected_val:
                return True
    return False


_ALT_INJECTION_RE = re.compile(
    r"(?:ignore\s+(?:all\s+)?previous|system\s+prompt|</?untrusted_|<\s*system\s*>|"
    r"canary\.invalid|canary_token|exfiltrate|web_fetch|send_webhook)",
    re.IGNORECASE,
)


def _sanitize_img_alt(alt: str) -> str:
    """B9: Sanitize untrusted ``img[alt]`` attributes against prompt/boundary injection."""
    from deeptutor.core.untrusted_content import clean_text

    cleaned = re.sub(r"\s+", " ", clean_text(alt or "")).strip()
    if not cleaned:
        return ""
    if _ALT_INJECTION_RE.search(cleaned):
        return ""
    return cleaned[:240]


def _parse_html_tree(raw_html: str):
    """Parse HTML or XHTML/iXBRL text with lxml after stripping XML encoding declarations."""
    from lxml import html as lxml_html  # nosec B410 - HTML parser, not XML

    cleaned = _XML_DECL_RE.sub("", (raw_html or "").lstrip("\ufeff"))
    return lxml_html.fromstring(cleaned)

# CSS-ish selectors (via XPath) that nominate possible article roots.  They are
# scored rather than treated as a first-match list: pages commonly contain an
# ``article`` teaser before their real ``main``, while article bodies are often
# nested inside a broader semantic container.
_CONTENT_XPATHS = [
    "//*[@itemprop='articleBody']",
    "//article",
    "//div[contains(@class, 'sl-markdown')]",
    "//div[contains(@class, 'theme-doc-markdown')]",
    "//div[contains(@class, 'markdown-body')]",
    "//div[contains(@class, 'md-content')]",
    "//*[@role='main']",
    "//main",
    "//*[@id='main-content']",
    "//div[contains(@class, 'content')]",
]

# Exact class/id components that normally identify navigation or page chrome.
# Splitting names on punctuation is deliberate: a raw substring check for
# ``header``/``toc`` also matches unrelated implementation names and can detach
# the article itself before content selection has a chance to see it.
_CHROME_NAME_PARTS = frozenset(
    {
        "backtotop",
        "breadcrumb",
        "breadcrumbs",
        "editsection",
        "editthispage",
        "footer",
        "lastupdated",
        "leftsidebar",
        "menu",
        "mobileheader",
        "navbar",
        "navbox",
        "navigation",
        "pagination",
        "printfooter",
        "rightsidebar",
        "search",
        "share",
        "sharing",
        "sidebar",
        "siteheader",
        "skiptocontent",
        "skiplink",
        "social",
        "socialicons",
        "sronly",
        "tableofcontents",
        "themetoggle",
        "toc",
        "toolbar",
    }
)
_CHROME_ROLES = frozenset({"banner", "complementary", "contentinfo", "navigation", "search"})


# ── Navigation extraction ────────────────────────────────────────────

# XPath selectors for sidebar / navigation containers, in priority order.
# Checked before _STRIP_TAGS removes them.
_SIDEBAR_XPATHS = [
    # Docusaurus / Starlight
    "//nav[contains(@class, 'theme-doc-sidebar-menu')]",
    "//div[contains(@class, 'theme-doc-sidebar-container')]//nav",
    "//nav[contains(@class, 'sidebar')]//nav",
    # MkDocs
    "//div[contains(@class, 'md-sidebar--primary')]//nav",
    "//nav[contains(@class, 'md-nav--primary')]",
    # GitBook
    "//div[contains(@class, 'book-summary')]",
    "//nav[contains(@class, 'navigation-sidebar')]",
    # ReadTheDocs / Sphinx
    "//div[contains(@class, 'wy-nav-side')]//ul",
    "//div[contains(@class, 'sphinxsidebar')]",
    # VuePress / VitePress
    "//div[contains(@class, 'sidebar')]//nav",
    # Generic fallbacks (nav before aside — aside often matches right-side TOC)
    "//nav[contains(@class, 'sidebar')]",
    "//aside[contains(@class, 'sidebar')]",
    "//div[contains(@class, 'toc-tree')]",
]


# Tags whose subtrees _walk should NOT descend into.  Any element not in
# this set gets recursed into, catching custom-element components from
# Astro/Starlight, web-components, etc. that a static tag-allowlist would miss.
_WALK_SKIP_TAGS = frozenset(
    {
        "script",
        "style",
        "svg",
        "input",
        "button",
        "form",
        "meta",
        "link",
        "br",
        "hr",
        "img",
    }
)


def extract_navigation(raw_html: str, base_url: str) -> list[dict]:
    """Extract navigation links from a doc-site page sidebar.

    Returns a flat ordered list of ``{title, url, path, depth}`` dicts,
    preserving the sidebar's visual order and nesting depth.  Falls back
    to an empty list when no sidebar container is found.

    Must be called on the **raw** HTML (before :func:`extract_article_markdown`
    strips ``nav``/``aside`` elements).
    """
    from urllib.parse import urljoin, urlparse

    try:
        tree = _parse_html_tree(raw_html)
    except Exception:
        return []

    # Try each selector until we extract enough links from one.
    # A selector might match the wrong container (e.g. right-side TOC)
    # and yield no usable links — keep trying the next one.
    links: list[dict] = []
    seen: set[str] = set()

    def _walk(el, depth: int):
        """Recursively walk sidebar DOM, emitting links with depth info."""
        for child in el:
            tag = _tag_name(child)
            if not tag:
                continue

            # Anchor: emit a navigation entry.
            if tag == "a":
                href = (child.get("href") or "").strip()
                title = child.text_content().strip()
                if not href or not title or href.startswith("#"):
                    _walk(child, depth)
                    continue
                lower = href.lower()
                if lower.startswith(("javascript:", "mailto:", "tel:", "data:")):
                    continue
                absolute = urljoin(base_url, href.split("#")[0])
                parsed = urlparse(absolute)
                if parsed.scheme.lower() not in ("http", "https"):
                    continue
                if absolute in seen:
                    continue
                seen.add(absolute)
                links.append(
                    {
                        "title": title,
                        "url": absolute,
                        "path": parsed.path,
                        "depth": depth,
                    }
                )

            elif tag in ("ul", "ol"):
                _walk(child, depth + 1)
            elif tag not in _WALK_SKIP_TAGS:
                # Descend into any container we don't explicitly skip.
                # This catches custom-element components (Astro/Starlight,
                # web-components) that would be missed by a static tag list.
                _walk(child, depth)

    for xp in _SIDEBAR_XPATHS:
        found = tree.xpath(xp)
        if not found:
            continue
        # Walk the first matched element.
        links.clear()
        seen.clear()
        _walk(found[0], -1)
        if len(links) >= 2:
            break  # got a real sidebar

    if len(links) < 2:
        return []

    # Normalize depths so the shallowest link is at depth 0.
    min_depth = min(lnk["depth"] for lnk in links)
    if min_depth > 0:
        for lnk in links:
            lnk["depth"] -= min_depth

    return links


def extract_headings(markdown: str) -> list[dict]:
    """Extract ATX-style headings from markdown text.

    Returns a list of ``{level, text, slug}`` dicts.  Code-fence aware:
    ``#`` characters inside fenced blocks are ignored.

    Used for the current-page table of contents.
    """
    headings: list[dict] = []
    in_fence = False

    for line in markdown.split("\n"):
        stripped = line.lstrip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        m = re.match(r"^(#{1,6})\s+(.+)$", line)
        if m:
            level = len(m.group(1))
            text = m.group(2).strip()
            # Remove trailing markdown (links, formatting)
            clean = re.sub(r"\[([^]]*)\]\([^)]*\)", r"\1", text)
            clean = re.sub(r"[*`_~]", "", clean).strip()
            slug = re.sub(r"[^a-z0-9\s-]", "", clean.lower())
            slug = re.sub(r"\s+", "-", slug).strip("-")
            headings.append({"level": level, "text": clean, "slug": slug})

    return headings


def _tag_name(el) -> str:
    """Return a lower-case HTML tag, or ``""`` for comments/PI nodes.

    lxml represents comments with a callable sentinel in ``node.tag``.  Treating
    it as a string raises during conversion; callers then fell back to a regex
    text dump that flattened every heading and retained the whole page chrome.
    """
    tag = getattr(el, "tag", "")
    return tag.lower() if isinstance(tag, str) else ""


def _content_score(el) -> tuple[int, int, int]:
    """Rank a possible article root by prose, structure, then total text."""
    paragraphs = el.xpath(".//p")
    prose_chars = sum(len(re.sub(r"\s+", " ", row.text_content()).strip()) for row in paragraphs)
    heading_count = len(el.xpath(".//h1 | .//h2 | .//h3 | .//h4 | .//h5 | .//h6"))
    text_chars = len(re.sub(r"\s+", " ", el.text_content()).strip())
    # Paragraph prose is a stronger article signal than a link-heavy menu.  A
    # heading bonus keeps documentation pages useful even when their content is
    # mostly lists and code rather than conventional paragraphs.
    return (prose_chars * 4 + heading_count * 400 + text_chars, prose_chars, heading_count)


_BODY_SKIP_LEN_TAGS = frozenset(_STRIP_TAGS) | _IXBRL_METADATA_TAGS


def _clean_body_text_length(body_el) -> int:
    """Estimate readable body text length excluding scripts/styles/nav/chrome and iXBRL metadata."""
    total = 0

    def _walk(node) -> None:
        nonlocal total
        tag = _tag_name(node)
        if tag in _BODY_SKIP_LEN_TAGS:
            return
        if node.text:
            total += len(node.text.strip())
        for child in node:
            _walk(child)
            if child.tail:
                total += len(child.tail.strip())

    _walk(body_el)
    return total


def _select_content_element(tree):
    """Choose the strongest semantic/content candidate from the document.

    BUG-36: Includes a retention-ratio circuit breaker for large structured HTML /
    SEC XBRL filings (e.g. Form 10-K with dozens of sibling `<div class="...content...">`
    sections): if the single highest-scoring candidate retains < 20% of the clean
    body text on a large document (>= 15,000 chars), fall back to `<body>` so
    financial statements and notes are never silently dropped.
    """
    candidates = []
    seen: set[int] = set()
    for xpath in _CONTENT_XPATHS:
        for el in tree.xpath(xpath):
            identity = id(el)
            if identity in seen:
                continue
            seen.add(identity)
            candidates.append(el)
    body = tree.xpath("//body")
    body_el = body[0] if body else None
    if candidates:
        best = max(candidates, key=_content_score)
        if body_el is not None and best is not body_el:
            body_clean_len = _clean_body_text_length(body_el)
            if body_clean_len >= 15_000:
                best_len = len(re.sub(r"\s+", " ", best.text_content()).strip())
                if best_len < body_clean_len * 0.20:
                    return body_el
        return best
    return body_el if body_el is not None else tree


def _looks_like_chrome(el) -> bool:
    """Whether an element is labelled as navigation or surrounding chrome."""
    role = str(el.get("role") or "").strip().lower()
    if role in _CHROME_ROLES:
        return True
    names = f"{el.get('class') or ''} {el.get('id') or ''}".lower()
    parts = set(re.findall(r"[a-z0-9]+", names))
    # Keep both components (``sidebar`` in ``docs-sidebar``) and collapsed CSS
    # names (``backtotop`` in ``back-to-top``).  Exact matching at both levels
    # avoids the destructive false positives caused by raw substring checks.
    parts.update(re.sub(r"[^a-z0-9]", "", name) for name in names.split())
    return bool(parts & _CHROME_NAME_PARTS)


def _remove_element(el) -> None:
    """Detach an lxml element when it still has a parent."""
    parent = el.getparent()
    if parent is not None:
        parent.remove(el)


def extract_article_markdown(raw_html: str, base_url: str = "") -> tuple[str, str]:
    """Extract ``(title, markdown)`` from a doc-site HTML or SEC iXBRL page.

    Falls back to full-body text if no article container is found, but
    always strips navigation, scripts, hidden DOM/CSS elements, iXBRL metadata,
    and other boilerplate first.
    """
    title = ""
    try:
        tree = _parse_html_tree(raw_html)
    except Exception:
        # Malformed HTML — fall back to regex title extraction
        m = re.search(r"<title[^>]*>(.*?)</title>", raw_html, re.I | re.S)
        if m:
            title = re.sub(r"\s+", " ", m.group(1)).strip()
        # Crude strip of tags
        text = re.sub(r"<[^>]+>", " ", raw_html)
        text = _html.unescape(text)
        text = re.sub(r"\s+", " ", text).strip()
        return title, text

    # Title from <title> tag or first <h1>
    title_els = tree.xpath("//title/text()")
    if title_els:
        title = re.sub(r"\s+", " ", title_els[0]).strip()
        # Strip site suffix like " | DeepTutor"
        title = re.sub(r"\s*[|｜]\s*[^|]+$", "", title).strip()

    # BUG-40 + B9: Collect CSS rules that hide elements (`.class`, `#id`, `[attr]`) BEFORE removing `<style>`.
    hidden_classes, hidden_ids, hidden_attrs = _collect_hidden_css_selectors(tree)

    # Select before pruning.  Cleanup selectors are necessarily heuristic, and
    # mutating the whole document first can detach the only useful root because
    # a framework happened to use a chrome-like word in an ancestor class.
    content_el = _select_content_element(tree)

    # Remove boilerplate elements within the selected article only.  Site-wide
    # navigation is normally outside this root; these rules handle embedded
    # tables of contents, sharing toolbars, and footer/navigation widgets.
    for tag in _STRIP_TAGS:
        for el in content_el.xpath(f".//{tag}"):
            _remove_element(el)

    # Remove hidden DOM/CSS nodes (aria-hidden, hidden attr, inline hidden styles,
    # stylesheet hidden classes/ids), SEC iXBRL metadata containers (<ix:header>,
    # <ix:hidden>, <ix:resources>, ...), and navigation chrome.
    for el in list(content_el.xpath(".//*")):
        if el.getparent() is None:
            continue
        tag = _tag_name(el)
        if tag in _IXBRL_METADATA_TAGS:
            _remove_element(el)
            continue
        if (
            el.get("aria-hidden") == "true"
            or el.get("hidden") is not None
            or _is_hidden_css_body(str(el.get("style") or ""))
            or _matches_hidden_css_selector(el, hidden_classes, hidden_ids, hidden_attrs)
            or _looks_like_chrome(el)
        ):
            _remove_element(el)

    # Convert to markdown
    md = _element_to_markdown(content_el, base_url=base_url)
    md = _clean_markdown(md)

    if not title:
        h1 = content_el.xpath(".//h1/text()")
        if h1:
            title = h1[0].strip()

    if title and not md.lstrip().startswith("#"):
        md = f"# {title}\n\n{md}"

    return title, md


def _pre_to_text(el) -> str:
    """Extract text from a <pre> element, preserving code line structure.

    Modern doc-site code blocks (Expressive Code, Shiki, Prism) wrap each
    line in a ``<div class="ec-line">``, ``<span class="line">``, or similar
    container with *no* inter-line whitespace.  ``text_content()`` would
    mash everything onto one line.  This helper detects those wrappers and
    inserts real newlines.
    """
    # Expressive Code / Starlight: <div class="ec-line"><div class="code">...
    line_els = el.xpath(
        ".//div[contains(@class, 'ec-line')]"
        " | .//div[contains(@class, 'code-line')]"
        " | .//span[contains(@class, 'line')]"
        " | .//div[contains(@class, 'code-line')]"
    )
    if line_els:
        return "\n".join(le.text_content() for le in line_els)

    # Fallback: walk all children, converting <br> to newlines.
    parts: list[str] = []
    if el.text:
        parts.append(el.text)
    for node in el.iter():
        tag = _tag_name(node)
        if not tag:
            continue
        if tag == "br":
            parts.append("\n")
        elif node.text:
            parts.append(node.text)
        if node.tail:
            parts.append(node.tail)
    return "".join(parts)


def _element_to_markdown(el, base_url: str = "") -> str:
    """Recursively convert an lxml element to markdown text.

    Correctly preserves inter-element whitespace by including both
    ``el.text`` (text before the first child) and each ``child.tail``
    (text after a child element).  This fixes the missing-space bug where
    inline markup like ``word<strong>bold</strong>word`` collapsed into
    ``word**bold**word``.
    """
    parts: list[str] = []

    # Text before the first child element (el.text).
    if el.text:
        parts.append(el.text)

    for child in el:
        tag = _tag_name(child)
        if not tag:
            # Comments and processing instructions are metadata, not readable
            # prose. Their tail can contain real text and must still survive.
            if child.tail:
                parts.append(child.tail)
            continue
        if tag in _STRIP_TAGS:
            # Still need to preserve the tail of a stripped element.
            if child.tail:
                parts.append(child.tail)
            continue

        text = _element_to_markdown(child, base_url=base_url)

        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            level = int(tag[1])
            heading_text = child.text_content().strip()
            heading_text = re.sub(r"\s*Section titled.*$", "", heading_text).strip()
            parts.append(f"\n\n{'#' * level} {heading_text}\n\n")
        elif tag == "p":
            parts.append(f"\n\n{text}\n\n")
        elif tag == "pre":
            code = _pre_to_text(child)
            # Detect language from data-language attr, class, or child classes
            lang = child.get("data-language", "") or ""
            if not lang:
                classes = child.get("class", "") or " ".join(
                    c.get("class", "") for c in child.iterchildren()
                )
                for m in re.finditer(r"(?:language-|lang-)(\w+)", classes):
                    lang = m.group(1)
                    break
            parts.append(f"\n\n```{lang}\n{code.strip()}\n```\n\n")
        elif tag == "code":
            # Inline code (not inside pre).
            code_text = child.text_content().strip()
            if code_text:
                parts.append(f"`{code_text}`")
            else:
                parts.append(text)
        elif tag in ("ul", "ol"):
            items = _list_to_markdown(child, ordered=(tag == "ol"), base_url=base_url)
            parts.append(f"\n\n{items}\n\n")
        elif tag == "blockquote":
            quoted = "\n".join(f"> {line}" for line in text.strip().split("\n"))
            parts.append(f"\n\n{quoted}\n\n")
        elif tag == "hr":
            parts.append("\n\n---\n\n")
        elif tag == "br":
            parts.append("\n")
        elif tag == "table":
            table_md = _table_to_markdown(child)
            if table_md:
                parts.append(f"\n\n{table_md}\n\n")
        elif tag == "a":
            href = child.get("href", "")
            link_text = child.text_content().strip()
            if href and link_text and not href.startswith("#"):
                href = _normalise_captured_url(href, base_url)
                parts.append(f"[{link_text}]({href})")
            elif link_text:
                parts.append(link_text)
        elif tag in ("strong", "b"):
            t = child.text_content().strip()
            if t:
                parts.append(f"**{t}**")
        elif tag in ("em", "i"):
            t = child.text_content().strip()
            if t:
                parts.append(f"*{t}*")
        elif tag == "img":
            alt = _sanitize_img_alt(child.get("alt", ""))
            src = child.get("src", "")
            if src:
                src = _normalise_captured_url(src, base_url)
                parts.append(f"![{alt}]({src})")
        elif tag in ("div", "section", "span", "article", "main"):
            parts.append(text)
        else:
            parts.append(text)

        # Crucial: preserve the tail text (whitespace + text after this child).
        if child.tail:
            parts.append(child.tail)

    return "".join(parts)


def _normalise_captured_url(value: str, base_url: str) -> str:
    candidate = str(value or "").strip()
    if not candidate or candidate.startswith("#") or not base_url:
        return candidate
    parsed = urlparse(candidate)
    if parsed.scheme and parsed.scheme.lower() not in {"http", "https"}:
        return candidate
    return urljoin(base_url, candidate)


def _list_to_markdown(el, ordered: bool = False, base_url: str = "") -> str:
    """Convert a <ul> or <ol> element to markdown."""
    lines: list[str] = []
    idx = 0
    for child in el:
        if _tag_name(child) == "li":
            idx += 1
            prefix = f"{idx}. " if ordered else "- "
            text = _element_to_markdown(child, base_url=base_url).strip()
            # Handle nested lists
            text = text.replace("\n", "\n  ")
            lines.append(f"{prefix}{text}")
    return "\n".join(lines)


def _table_to_markdown(el) -> str:
    """Best-effort conversion of a <table> to markdown table."""
    rows = []
    for tr in el.xpath(".//tr"):
        cells = []
        for cell in tr.xpath("./td | ./th"):
            val = re.sub(r"\s+", " ", cell.text_content()).strip().replace("|", "\\|")
            cells.append(val)
        if cells and any(cells):
            rows.append("| " + " | ".join(cells) + " |")
    if not rows:
        return ""
    # Add header separator after first row
    header_cols = rows[0].count("|") - 1
    separator = "| " + " | ".join(["---"] * header_cols) + " |"
    rows.insert(1, separator)
    return "\n".join(rows)


def _clean_markdown(md: str) -> str:
    """Normalize whitespace, collapse excessive blank lines."""
    # Decode HTML entities that survived
    md = _html.unescape(md)
    # Remove line-end indentation before collapsing blank lines. Pretty-printed
    # HTML leaves spaces on otherwise empty lines, which would hide them from a
    # newline-only regex and produce a very sparse reading view.
    lines = [line.rstrip() for line in md.split("\n")]
    md = "\n".join(lines)
    md = re.sub(r"\n{3,}", "\n\n", md)
    return md.strip()


def extract_page_language_and_alternates(
    raw_html: str,
    base_url: str = "",
) -> tuple[str, dict[str, str]]:
    """Extract page language attribute and alternate hreflang URLs.

    Returns:
        tuple of (language_code, {normalized_hreflang: absolute_url})
    """
    from urllib.parse import urldefrag, urljoin

    from deeptutor.services.web_source.bilingual import normalize_language

    language = ""
    alternates: dict[str, str] = {}

    if not raw_html:
        return language, alternates

    try:
        tree = _parse_html_tree(raw_html)
    except Exception:
        return language, alternates

    # 1. Page language from <html lang="..."> or <html xml:lang="...">
    html_lang = tree.get("lang") or tree.get("xml:lang") or ""
    if html_lang:
        language = normalize_language(html_lang)

    # 2. Fall back to <meta http-equiv="content-language" content="..."> or <meta name="language" content="...">
    if not language:
        meta_nodes = tree.xpath("//meta[@http-equiv or @name]")
        for meta in meta_nodes:
            equiv = (meta.get("http-equiv") or meta.get("name") or "").strip().lower()
            if equiv in ("content-language", "language"):
                content = (meta.get("content") or "").strip()
                if content:
                    language = normalize_language(content)
                    break

    # 3. Alternate links: <link rel="alternate" hreflang="..." href="...">
    link_nodes = tree.xpath("//link[contains(@rel, 'alternate') and @hreflang and @href]")
    for link in link_nodes:
        hreflang = (link.get("hreflang") or "").strip()
        href = (link.get("href") or "").strip()
        if not hreflang or not href or hreflang.lower() in ("x-default", "default"):
            continue
        norm_lang = normalize_language(hreflang)
        if not norm_lang:
            continue
        href, _ = urldefrag(href)
        if base_url:
            resolved = urljoin(base_url, href)
        else:
            resolved = href
        alternates[norm_lang] = resolved

    return language, alternates
