"""Async documentation-site crawler.

Fetches pages from a base URL, extracts readable text + internal links,
and follows links BFS up to a configurable depth / page count.  Designed
for documentation sites (Docusaurus, MkDocs, GitBook, readthedocs, …)
where the content is in the server-rendered HTML.

Security: reuses the SSRF host-validation logic from ``web_fetch.py`` so
a malicious base URL can't be used to scan an internal network.

Output is a list of :class:`CrawledPage` objects — one per discovered
page with ``url``, ``title``, ``markdown``, and ``content_hash``.
"""

from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass, field
import hashlib
from html import unescape
import logging
from pathlib import Path
import posixpath
import re
import tempfile
from typing import Any
from urllib.parse import quote, unquote, urldefrag, urljoin, urlparse

import httpx

from deeptutor.services.web_source.markdown import strip_leading_snapshot_provenance
from deeptutor.services.web_source.robots import CrawlAccess

# Reuse the SSRF guard and HTML extraction from web_fetch
from deeptutor.tools.web_fetch import (
    DEFAULT_MAX_CHARS,
    DEFAULT_TIMEOUT_S,
    DEFAULT_USER_AGENT,
    MAX_RESPONSE_BYTES,
    _extract_readable,
    _invalid_destination,
    _is_disallowed_host,
    _limit_markdown,
    _read_limited,
    _text_digest,
)

logger = logging.getLogger(__name__)

DEFAULT_MAX_DEPTH = 3
DEFAULT_MAX_PAGES = 200
MAX_CRAWL_DEPTH = 5
MAX_CRAWL_PAGES = DEFAULT_MAX_PAGES
DEFAULT_CONCURRENCY = 8
MAX_REDIRECTS = 5


@dataclass(frozen=True)
class CrawledPage:
    """One crawled documentation page."""

    url: str
    title: str
    markdown: str
    content_hash: str
    headings: list[dict] = field(default_factory=list)
    language: str = ""
    alternate_links: dict[str, str] = field(default_factory=dict)
    saved_hash: str = ""
    bytes_truncated: bool = False
    chars_truncated: bool = False

    @property
    def truncated(self) -> bool:
        return self.bytes_truncated or self.chars_truncated


@dataclass
class CrawlResult:
    """Outcome of a single :func:`crawl_docs_site` invocation."""

    pages: list[CrawledPage] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    # Site-wide navigation extracted from sidebar elements.
    navigation_links: list[dict] = field(default_factory=list)
    # How navigation was obtained: "original", "inferred", or "" (none).
    navigation_kind: str = ""
    outcomes: dict[str, str] = field(default_factory=dict)
    exhausted: bool = True
    warnings: list[str] = field(default_factory=list)

    @property
    def partial(self) -> bool:
        return not self.exhausted or bool(self.errors or self.warnings)

    @property
    def ok(self) -> bool:
        return len(self.pages) > 0


# ── link extraction ──────────────────────────────────────────────────

_HREF_RE = re.compile(
    r'<a\s+[^>]*href=["\']([^"\']+)["\']',
    re.IGNORECASE,
)


def _extract_links(html: str) -> list[str]:
    """Extract all href values from ``<a>`` tags in *html*."""
    return _HREF_RE.findall(html)


def _normalise_link(base: str, href: str) -> str | None:
    """Resolve *href* against *base*, return absolute URL or ``None``.

    Returns ``None`` for non-http schemes, ``javascript:``, ``mailto:``,
    and other non-page links.
    """
    href = href.strip()
    if not href or href.startswith("#"):
        return None
    lower = href.lower()
    if lower.startswith(("javascript:", "mailto:", "tel:", "data:", "blob:")):
        return None
    # Defragment
    href, _frag = urldefrag(href)
    if not href:
        return None
    absolute = urljoin(base, href)
    parsed = urlparse(absolute)
    if parsed.scheme.lower() not in ("http", "https"):
        return None
    return _canonical_url(absolute)


def _canonical_url(url: str) -> str:
    parsed = urlparse(url)
    return parsed._replace(
        scheme=parsed.scheme.lower(),
        netloc=parsed.netloc.lower(),
        path=parsed.path or "/",
        fragment="",
    ).geturl()


def _is_internal(url: str, base_host: str, base_path_prefix: str) -> bool:
    """Return True if *url* belongs to the same site under the prefix."""
    parsed = urlparse(url)
    if parsed.hostname != base_host:
        return False
    path = posixpath.normpath(unquote(parsed.path).replace("\\", "/") or "/")
    prefix = posixpath.normpath(unquote(base_path_prefix) or "/")
    # Root prefix: every path on the host is internal.
    if prefix == "/":
        return True
    return path == prefix or path.startswith(prefix + "/")


def _to_filename(url: str, base_path_prefix: str) -> str:
    """Derive a stable ``.md`` filename from a page URL.

    Uses the full URL path (preserving directory structure) so pages from
    different sources sharing the same ``raw/`` directory never collide:

    ``/docs/getting-started/`` → ``docs/getting-started.md``
    ``/zh-cn/docs/intro``      → ``zh-cn/docs/intro.md``
    ``/``                      → ``index.md``

    ``base_path_prefix`` is accepted for signature compatibility but no
    longer stripped — the full path is what makes filenames unique.
    """
    parsed = urlparse(url)
    path = parsed.path.strip("/")
    if not path:
        filename = "index"
    else:
        # Decode one URL component at a time, then quote it back into one
        # filesystem-safe component. Encoded slashes and dot segments must
        # never turn into traversal below the KB's ``raw/`` directory.
        segments: list[str] = []
        for raw_segment in path.split("/"):
            if not raw_segment:
                continue
            decoded = unquote(raw_segment)
            safe = quote(decoded, safe="-_.~")
            if decoded in {".", ".."} or safe in {".", ".."}:
                safe = f"segment-{hashlib.sha256(raw_segment.encode()).hexdigest()[:10]}"
            segments.append(safe or "segment")
        filename = "/".join(segments) or "index"

    # Query-backed documentation routes may share a path while rendering
    # different pages. Keep them distinct without exposing raw query data.
    if parsed.query:
        filename += f"-q-{hashlib.sha256(parsed.query.encode()).hexdigest()[:10]}"
    return filename + ".md"


def _source_filename(source: dict, page_url: str, base_path_prefix: str) -> str:
    """Namespace a page so independent web sources cannot overwrite it."""
    identity = str(source.get("url") or source.get("id") or "")
    namespace = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16]
    return f"_web/{namespace}/{_to_filename(page_url, base_path_prefix)}"


def _contained_path(root: Path, relative: str) -> Path | None:
    """Resolve *relative* below *root*, rejecting legacy traversal metadata."""
    root_resolved = root.resolve()
    candidate = (root_resolved / relative).resolve()
    try:
        candidate.relative_to(root_resolved)
    except ValueError:
        return None
    return candidate


# Status codes worth retrying (transient server/infrastructure issues).
_RETRY_STATUS = {429, 500, 502, 503, 504}
_MAX_RETRIES = 2


async def _fetch_page(
    url: str,
    *,
    client: httpx.AsyncClient,
    access: CrawlAccess | None = None,
    scope: tuple[str, str] | None = None,
) -> tuple[str, str, bool] | None:
    """Fetch HTML, final URL and byte truncation status, checking each hop.

    Retries up to ``_MAX_RETRIES`` times on transient status codes (429,
    5xx) and network errors, with exponential backoff.
    """
    current_url = url
    redirects = 0
    attempt = 0
    while True:
        parsed = urlparse(current_url)
        host = (parsed.hostname or "").strip()
        if parsed.scheme.lower() not in ("http", "https") or not host:
            logger.warning("Crawl: redirect to invalid URL %s blocked", current_url)
            return None
        # Validate every redirect hop before sending its request. Automatic
        # redirects followed by a final-host check have already contacted a
        # private target by the time they can be rejected.
        if scope and not _is_internal(current_url, *scope):
            return None
        if _invalid_destination(current_url) or (
            not getattr(client, "pins_destinations", False) and _is_disallowed_host(host)
        ):
            logger.warning("Crawl: request to disallowed host %s blocked", host)
            return None
        if access is not None and not await access.permits_request(current_url):
            logger.warning("Crawl: robots.txt blocks %s", current_url)
            return None
        try:
            async with client.stream(
                "GET",
                current_url,
                headers={
                    "User-Agent": DEFAULT_USER_AGENT,
                    "Accept": "text/html,application/xhtml+xml,*/*;q=0.5",
                },
                follow_redirects=False,
            ) as response:
                if response.status_code in {301, 302, 303, 307, 308}:
                    location = response.headers.get("location", "").strip()
                    if not location or redirects >= MAX_REDIRECTS:
                        logger.warning("Crawl: invalid or excessive redirects for %s", url)
                        return None
                    current_url = urljoin(current_url, location)
                    redirects += 1
                    attempt = 0
                    continue

                final_url = str(response.url)
                final_host = (urlparse(final_url).hostname or "").strip()
                if (
                    not final_host
                    or (scope and not _is_internal(final_url, *scope))
                    or _invalid_destination(final_url)
                    or (
                        not getattr(client, "pins_destinations", False)
                        and _is_disallowed_host(final_host)
                    )
                ):
                    logger.warning("Crawl: response from disallowed host %s blocked", final_host)
                    return None

                if response.status_code in _RETRY_STATUS and attempt < _MAX_RETRIES:
                    backoff = 0.5 * (2**attempt)
                    logger.debug(
                        "Crawl: HTTP %d for %s, retrying in %.1fs",
                        response.status_code,
                        current_url,
                        backoff,
                    )
                    await asyncio.sleep(backoff)
                    attempt += 1
                    continue

                if response.status_code != 200:
                    response.raise_for_status()
                    return None

                html, cut = await _read_limited(response, MAX_RESPONSE_BYTES)
                return html, _canonical_url(final_url), cut

        except httpx.HTTPStatusError:
            raise
        except httpx.HTTPError as exc:
            if attempt < _MAX_RETRIES:
                backoff = 0.5 * (2**attempt)
                logger.debug(
                    "Crawl: network error for %s: %s, retrying in %.1fs",
                    current_url,
                    exc,
                    backoff,
                )
                await asyncio.sleep(backoff)
                attempt += 1
                continue
            raise


async def _process_page(
    url: str,
    depth: int,
    client: httpx.AsyncClient,
    sem: asyncio.Semaphore,
    *,
    base_host: str,
    base_path_prefix: str,
    access: CrawlAccess,
) -> dict | None:
    """Fetch and process a single page for concurrent crawling.

    Returns a dict with ``page``, ``links``, ``nav``, ``depth``, ``final_url``
    or ``None`` on fetch failure.
    """
    async with sem:
        fetched = await _fetch_page(
            url, client=client, access=access, scope=(base_host, base_path_prefix)
        )
    if fetched is None:
        return None
    html, final_url, byte_cut = fetched
    if depth == 0 and urlparse(final_url).path == urlparse(url).path + "/":
        base_path_prefix = urlparse(final_url).path

    from deeptutor.services.web_source.html_extractor import (
        extract_article_markdown,
        extract_headings,
        extract_navigation,
        extract_page_language_and_alternates,
    )

    try:
        title, body = extract_article_markdown(html, base_url=final_url or url)
    except Exception:
        title, body = _extract_readable(html, base_url=final_url)
    if not body.strip():
        return None
    content_hash = _text_digest(body)
    body = strip_leading_snapshot_provenance(body)
    title, body, char_cut = _limit_markdown(title, body, DEFAULT_MAX_CHARS, byte_cut)
    nav = (
        [
            item
            for item in extract_navigation(html, final_url)
            if _is_internal(item["url"], base_host, base_path_prefix)
        ]
        if depth <= 1
        else []
    )
    page_headings = extract_headings(body)
    lang, alternates = extract_page_language_and_alternates(html, final_url)

    page = CrawledPage(
        url=final_url,
        title=title,
        markdown=body,
        content_hash=content_hash,
        headings=page_headings,
        language=lang,
        alternate_links=alternates,
        bytes_truncated=byte_cut,
        chars_truncated=char_cut,
        saved_hash=_text_digest(body),
    )

    # Inspect the frontier even at the depth limit to distinguish a leaf
    # from an unexplored subtree. Never widen scope to a redirect's parent.
    links = []
    for href in _extract_links(html):
        link = _normalise_link(final_url, unescape(href))
        if link and _is_internal(link, base_host, base_path_prefix):
            links.append(link)
    return {"page": page, "links": links, "nav": nav, "prefix": base_path_prefix}


async def crawl_docs_site(
    base_url: str,
    *,
    max_depth: int = DEFAULT_MAX_DEPTH,
    max_pages: int = DEFAULT_MAX_PAGES,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    client_factory: Any = None,
) -> CrawlResult:
    """Crawl a documentation site starting from *base_url*.

    BFS traversal: fetch *base_url*, extract internal links under the same
    path prefix, follow them up to *max_depth* levels deep and *max_pages*
    total pages.

    Returns a :class:`CrawlResult` with all successfully fetched pages.
    """
    result = CrawlResult(exhausted=False)

    # Validate base URL
    try:
        max_depth = int(max_depth)
        max_pages = int(max_pages)
    except (TypeError, ValueError):
        result.errors.append("Crawl depth and page count must be integers")
        return result
    if not 0 <= max_depth <= MAX_CRAWL_DEPTH:
        result.errors.append(f"Crawl depth must be between 0 and {MAX_CRAWL_DEPTH}")
        return result
    if not 1 <= max_pages <= MAX_CRAWL_PAGES:
        result.errors.append(f"Crawl page count must be between 1 and {MAX_CRAWL_PAGES}")
        return result
    parsed = urlparse(base_url)
    if parsed.scheme.lower() not in ("http", "https"):
        result.errors.append(f"Invalid scheme: {parsed.scheme}")
        return result
    base_host = parsed.hostname or ""
    if not base_host:
        result.errors.append("Missing host in base URL")
        return result
    if _invalid_destination(base_url) or (client_factory and _is_disallowed_host(base_host)):
        result.errors.append(f"Disallowed host: {base_host}")
        return result

    # Scope the crawl to the seed's directory so sibling pages count as
    # internal: /intro/home seeds /intro/*, a root URL seeds the whole host.
    # Pure URL-path rules (not pathlib) — Path("/intro/").parent is "/", which
    # would silently widen a section seed to the entire host, and WindowsPath
    # renders separators as "\", breaking the prefix entirely.
    raw_path = parsed.path or "/"
    if raw_path.endswith("/"):
        # Directory index (or root): the directory itself is the scope.
        base_path_prefix = raw_path
    else:
        base_path_prefix = raw_path.rsplit("/", 1)[0] or "/"

    from deeptutor.services.network_gateway import application_http_options
    from deeptutor.utils.pinned_http import pinned_async_client

    factory = client_factory or (
        lambda: pinned_async_client(
            route=application_http_options,
            timeout=timeout_s,
            headers={"User-Agent": DEFAULT_USER_AGENT},
            max_redirects=5,
        )
    )

    base_url = _canonical_url(base_url)
    visited: set[str] = set()
    discovered: set[str] = {base_url}
    beyond_depth: set[str] = set()
    by_url: dict[str, CrawledPage] = {}
    attempted = 0
    queue: deque[tuple[str, int]] = deque([(base_url, 0)])
    concurrency = min(DEFAULT_CONCURRENCY, max_pages)
    sem = asyncio.Semaphore(concurrency)

    async with factory() as client:
        access = CrawlAccess(client)
        policy = await access.policy_for(base_url)
        if not policy.available:
            result.outcomes[base_url] = "robots unavailable"
            result.errors.append("robots.txt unavailable; crawl blocked")
            return result
        if not policy.permits(base_url):
            result.outcomes[base_url] = "robots denied"
            result.errors.append("robots.txt disallows the configured URL")
            return result
        while queue and attempted < max_pages:
            # Dequeue a batch of URLs to process concurrently.
            batch: list[tuple[str, int]] = []
            while queue and len(batch) < concurrency and attempted < max_pages:
                url, depth = queue.popleft()
                if url not in visited:
                    visited.add(url)
                    batch.append((url, depth))
                    attempted += 1

            if not batch:
                continue

            # Fetch and process all pages in the batch concurrently.
            tasks = [
                _process_page(
                    url,
                    depth,
                    client,
                    sem,
                    base_host=base_host,
                    base_path_prefix=base_path_prefix,
                    access=access,
                )
                for url, depth in batch
            ]
            outcomes = await asyncio.gather(*tasks, return_exceptions=True)

            for (url, depth), outcome in zip(batch, outcomes):
                if isinstance(outcome, asyncio.CancelledError):
                    raise outcome
                if isinstance(outcome, BaseException) or outcome is None:
                    status = type(outcome).__name__ if outcome else "blocked or empty"
                    if isinstance(outcome, httpx.HTTPStatusError):
                        status = str(outcome.response.status_code)
                    result.outcomes[url] = status
                    result.warnings.append(f"{url}: {status}")
                    continue

                page = outcome["page"]
                visited.add(page.url)
                by_url.setdefault(page.url, page)
                cuts = []
                if page.bytes_truncated:
                    cuts.append("bytes")
                if page.chars_truncated:
                    cuts.append("characters")
                status = "truncated " + " and ".join(cuts) if cuts else "ok"
                result.outcomes[url] = status
                if cuts:
                    result.warnings.append(f"{page.url}: {status}")
                if depth == 0:
                    base_path_prefix = outcome["prefix"]
                nav = outcome["nav"]
                if len(nav) > len(result.navigation_links):
                    result.navigation_links = nav
                    result.navigation_kind = "original"

                for link in outcome["links"]:
                    if link in visited or link in discovered:
                        continue
                    if depth >= max_depth:
                        beyond_depth.add(link)
                    else:
                        discovered.add(link)
                        queue.append((link, depth + 1))

    for link, _ in queue:
        if link not in visited:
            result.outcomes[link] = "page limit"
    for link in beyond_depth - visited:
        result.outcomes[link] = "depth limit"
    for limit in ("page limit", "depth limit"):
        if limit in result.outcomes.values():
            result.warnings.append(limit)
    result.pages = list(by_url.values())
    result.exhausted = not result.warnings

    # If no sidebar navigation was found, infer a simple hierarchy from
    # the URL paths of all crawled pages.
    if not result.navigation_links and result.pages:
        result.navigation_links = _infer_navigation(result.pages, base_url)
        result.navigation_kind = "inferred" if result.navigation_links else ""

    logger.info(
        "Crawled %s: %d pages (%d errors), nav=%s (%d links)",
        base_url,
        len(result.pages),
        len(result.errors),
        result.navigation_kind,
        len(result.navigation_links),
    )
    return result


def _infer_navigation(pages: list[CrawledPage], base_url: str) -> list[dict]:
    """Build a flat navigation list from crawled page URLs.

    Pages are sorted by URL path, and depth is inferred from the number
    of path segments.  This produces a usable (if not perfect) tree when
    the site has no detectable sidebar.
    """
    from urllib.parse import urlparse

    result: list[dict] = []
    seen: set[str] = set()

    for page in sorted(pages, key=lambda p: p.url):
        parsed = urlparse(page.url)
        path = parsed.path.rstrip("/")
        if not path:
            path = "/"
        if page.url in seen:
            continue
        seen.add(page.url)

        segments = [s for s in path.split("/") if s]
        # Depth: index page = 0, /docs/ = 1, /docs/intro = 2, etc.
        depth = len(segments)

        title = page.title or segments[-1] if segments else "Home"
        result.append(
            {
                "title": title,
                "url": page.url,
                "path": parsed.path,
                "depth": depth if depth > 0 else 0,
            }
        )

    return result


# ── shared crawl-diff-write pipeline ─────────────────────────────────


@dataclass
class CrawlDiff:
    """Result of crawling a source, diffing against stored hashes, and writing.

    :func:`sync_source` uses this to keep crawl, hash, diff, write, removal,
    and navigation behavior in one bounded implementation.
    """

    ok: bool = True
    error: str = ""
    url: str = ""
    page_hashes: dict[str, str] = field(default_factory=dict)
    saved_hashes: dict[str, str] = field(default_factory=dict)
    outcomes: dict[str, str] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    _stage: tempfile.TemporaryDirectory | None = field(default=None, repr=False)
    page_files: list[str] = field(default_factory=list)
    page_urls: dict[str, str] = field(default_factory=dict)
    pages_added: list[str] = field(default_factory=list)
    pages_updated: list[str] = field(default_factory=list)
    pages_unchanged: list[str] = field(default_factory=list)
    pages_removed: list[str] = field(default_factory=list)
    changed_paths: list[str] = field(default_factory=list)
    navigation: dict = field(default_factory=dict)
    pairings: list[dict] = field(default_factory=list)

    @property
    def page_count(self) -> int:
        return len(self.page_hashes)

    @property
    def changed_names(self) -> list[str]:
        return self.pages_added + self.pages_updated


def _navigation_nodes(nodes):
    for node in nodes:
        yield node
        yield from _navigation_nodes(node.get("children", []))


def _page_keys(source: dict, pages: dict[str, CrawledPage], diff: CrawlDiff) -> dict[str, str]:
    """Reserve old keys first, including legacy owners recoverable from navigation."""
    old = source.get("page_hashes", {})
    owners = dict(source.get("page_urls") or {})
    for node in _navigation_nodes((source.get("navigation") or {}).get("nodes", [])):
        if node.get("file_path") in old and node.get("url"):
            owners.setdefault(node["file_path"], node["url"])
    names = {}
    reserved = set()
    for key, url in sorted(owners.items()):
        if key in old and url and key.casefold() not in reserved:
            names[_canonical_url(url)] = key
            reserved.add(key.casefold())
    used = {key.casefold() for key in old}
    pending: dict[str, list[str]] = {}
    for url in sorted(set(pages) - names.keys()):
        key = _source_filename(source, url, "")
        pending.setdefault(key.casefold(), []).append(url)

    for folded, urls in pending.items():
        # A legacy key may predate the reverse map. Match by digest before
        # assigning any colliding URL. Keep ambiguous originals untouched.
        legacy = next((k for k in old if k.casefold() == folded and k not in owners), None)
        if legacy and folded not in reserved:
            match = [url for url in urls if pages[url].content_hash == old[legacy]]
            if len(match) == 1:
                names[match[0]] = legacy
            elif len(urls) == 1 and legacy == _source_filename(source, urls[0], ""):
                names[urls[0]] = legacy
            else:
                diff.warnings.append(f"Unresolved legacy page key: {legacy}")
        for url in urls:
            if url in names:
                continue
            key = _source_filename(source, url, "")
            stem = key[:-3]
            size = 12
            while key.casefold() in used:
                if size > 64:
                    raise ValueError("Exhausted page name disambiguators")
                key = f"{stem}-{_text_digest(url)[:size]}.md"
                size += 4
            names[url] = key
            used.add(key.casefold())
    return names


def _merge_navigation(previous: dict, fresh: dict, diff: CrawlDiff) -> dict:
    """Keep unseen subtrees and stable node IDs on incomplete traversals."""
    from copy import deepcopy

    by_url = {url: name for name, url in diff.page_urls.items()}
    removed = set(diff.pages_removed)
    result = deepcopy(previous)
    nodes = result.setdefault("nodes", [])

    def prune(items):
        for item in items:
            children = list(prune(item.get("children", [])))
            if item.get("file_path") in removed:
                yield from children
            else:
                item["children"] = children
                yield item

    nodes[:] = prune(nodes)
    known = {node.get("url"): node for node in _navigation_nodes(nodes)}
    for node in _navigation_nodes(fresh.get("nodes", [])):
        url = node["url"]
        if url in known:
            known[url].update(
                title=node["title"], file_path=by_url.get(url, known[url].get("file_path", ""))
            )
        elif url in by_url:
            added = dict(node, id=f"web-{_text_digest(url)[:16]}", children=[])
            nodes.append(added)
            known[url] = added
    return result


async def crawl_and_diff(
    source: dict,
    raw_dir: Path,
    *,
    max_depth: int | None = None,
    max_pages: int | None = None,
    stage_dir: Path | None = None,
) -> CrawlDiff:
    """Plan a merge against live bytes. Write candidates only, never the live raw files."""
    from deeptutor.knowledge.staging import content_hash
    from deeptutor.services.web_source.bilingual import detect_bilingual_pairings
    from deeptutor.services.web_source.navigation import build_navigation_manifest

    url = source["url"]
    depth = max_depth if max_depth is not None else source.get("max_depth", DEFAULT_MAX_DEPTH)
    limit = max_pages if max_pages is not None else source.get("max_pages", DEFAULT_MAX_PAGES)
    old = source.get("page_hashes", {})
    try:
        result = await crawl_docs_site(url, max_depth=depth, max_pages=limit)
    except Exception as exc:
        return CrawlDiff(ok=False, error=str(exc), url=url)

    gone = {_canonical_url(u) for u, status in result.outcomes.items() if status in {"404", "410"}}
    if not result.ok and not gone:
        reasons = "; ".join(result.errors + result.warnings)
        return CrawlDiff(
            ok=False,
            error=f"Crawl returned no pages from {url}: {reasons}",
            url=url,
            outcomes=result.outcomes,
            warnings=result.warnings,
        )

    diff = CrawlDiff(url=url, outcomes=result.outcomes, warnings=result.errors + result.warnings)
    if old and depth < source.get("crawl_depth", source.get("max_depth", DEFAULT_MAX_DEPTH)):
        diff.warnings.append("Reduced crawl depth")
    if old and limit < source.get("crawl_pages", source.get("max_pages", DEFAULT_MAX_PAGES)):
        diff.warnings.append("Reduced page limit")
    if (
        not result.exhausted or any(s != "ok" for s in result.outcomes.values())
    ) and not diff.warnings:
        diff.warnings.append("Traversal incomplete")

    pages = {_canonical_url(page.url): page for page in result.pages}
    names = _page_keys(source, pages, diff)
    if stage_dir is None:
        raw_dir.parent.mkdir(parents=True, exist_ok=True)
        diff._stage = tempfile.TemporaryDirectory(dir=raw_dir.parent, prefix=".web-pages-")
        stage_dir = Path(diff._stage.name)

    for address, page in pages.items():
        key = names[address]
        body = strip_leading_snapshot_provenance(page.markdown)
        saved = _text_digest(body)
        if page.truncated and not diff.warnings:
            diff.warnings.append(f"{address}: truncated")
        target = _contained_path(raw_dir, key)
        dest = _contained_path(stage_dir, key)
        if target is None or dest is None:
            raise ValueError(f"Unsafe page filename: {key}")
        # A byte-limited stream cannot prove a previously complete document
        # changed. Keep the verified copy until the source is readable again.
        if page.bytes_truncated and key in old and target.is_file():
            prior = source.get("saved_hashes", {}).get(key)
            if prior and content_hash(target) == prior:
                diff.page_hashes[key] = old[key]
                diff.saved_hashes[key] = prior
                diff.page_urls[key] = address
                diff.pages_unchanged.append(key)
                continue
        diff.page_hashes[key] = page.content_hash
        diff.saved_hashes[key] = saved
        diff.page_urls[key] = address
        if key not in old:
            diff.pages_added.append(key)
        elif old[key] == page.content_hash and target.is_file() and content_hash(target) == saved:
            diff.pages_unchanged.append(key)
            continue
        else:
            diff.pages_updated.append(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(body.encode("utf-8"))
        if content_hash(dest) != saved:
            raise OSError(f"Staged page verification failed: {key}")
        diff.changed_paths.append(str(dest))

    confirmed = {names[u] for u in gone if u in names}
    for key in sorted(old.keys() - diff.page_hashes.keys()):
        if not diff.warnings or key in confirmed:
            diff.pages_removed.append(key)
        else:
            diff.page_hashes[key] = old[key]
            if key in source.get("saved_hashes", {}):
                diff.saved_hashes[key] = source["saved_hashes"][key]
    diff.page_urls.update({k: u for u, k in names.items() if k in diff.page_hashes})
    diff.page_files = list(diff.page_hashes)
    diff.navigation = build_navigation_manifest(
        result.navigation_links, result.navigation_kind, diff.page_urls
    )
    diff.pairings = detect_bilingual_pairings(
        list(pages.values()), {page.url: names[u] for u, page in pages.items()}
    )
    if diff.warnings:
        if source.get("navigation"):
            diff.navigation = _merge_navigation(source["navigation"], diff.navigation, diff)
        paired = {p["pairing_id"] for p in diff.pairings}
        for pair in source.get("bilingual_pairings", []):
            if (
                pair["pairing_id"] not in paired
                and pair.get("source_file") in diff.page_hashes
                and pair.get("target_file") in diff.page_hashes
            ):
                diff.pairings.append(pair)
    return diff
