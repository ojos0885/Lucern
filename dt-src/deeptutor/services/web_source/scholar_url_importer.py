"""Direct academic paper URL recognizer, SSRF-hardened normalizer, and metadata importer.

Supports four canonical scholarly link/identifier families:
1. **arXiv** (`arxiv.org/abs/...`, `arxiv.org/pdf/...`, `arxiv.org/html/...`, `arXiv:...`, bare ID)
2. **OpenReview** (`openreview.net/forum?id=...`, `openreview.net/pdf?id=...`)
3. **DOI** (`doi.org/10....`, `dx.doi.org/10....`, `doi:10....`, bare `10..../...`)
4. **PubMed** (`pubmed.ncbi.nlm.nih.gov/<pmid>/`, `ncbi.nlm.nih.gov/pubmed/<pmid>`, `PMID:<pmid>`)

Security contract:
- Strictly reuses ``deeptutor.utils.net_guard.validate_outbound_url`` and
  ``deeptutor.utils.pinned_http.routed_public_client`` on every user URL, every
  metadata API endpoint, every redirect hop, and every extracted ``pdf_url``.
- Blocks all private, loopback, link-local, cloud metadata, wildcard-DNS, and
  non-HTTP(S) schemes with zero exceptions.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import html
import ipaddress
import re
from typing import Any, Literal
from urllib.parse import parse_qs, quote, urljoin, urlparse
import xml.etree.ElementTree as ET

import httpx

from deeptutor.utils.net_guard import validate_outbound_url
from deeptutor.utils.pinned_http import DestinationRejected, routed_public_client

ScholarProvider = Literal["arxiv", "openreview", "doi", "pubmed"]

MAX_RESPONSE_BYTES = 4 * 1024 * 1024
MAX_REDIRECT_HOPS = 3
DEFAULT_TIMEOUT_SECONDS = 12.0

_ARXIV_HOSTS = frozenset({"arxiv.org", "www.arxiv.org", "export.arxiv.org"})
_OPENREVIEW_HOSTS = frozenset({"openreview.net", "www.openreview.net"})
_DOI_HOSTS = frozenset({"doi.org", "dx.doi.org", "www.doi.org"})
_PUBMED_HOSTS = frozenset({"pubmed.ncbi.nlm.nih.gov", "www.ncbi.nlm.nih.gov", "ncbi.nlm.nih.gov"})

_ARXIV_MODERN_ID_RE = re.compile(r"^([0-9]{4}\.[0-9]{4,5}(?:v[0-9]+)?)$", re.IGNORECASE)
_ARXIV_LEGACY_ID_RE = re.compile(
    r"^([a-z-]+(?:\.[A-Z]{2})?/[0-9]{7}(?:v[0-9]+)?)$",
    re.IGNORECASE,
)
_ARXIV_PREFIX_RE = re.compile(r"^arxiv\s*:\s*(\S+)$", re.IGNORECASE)
_OPENREVIEW_ID_RE = re.compile(r"^[A-Za-z0-9_-]{4,64}$")
_DOI_RE = re.compile(r"^(10\.[0-9]{4,9}/[^\s<>\"'{}|\\^`]+)$")
_DOI_PREFIX_RE = re.compile(r"^doi\s*:\s*(\S+)$", re.IGNORECASE)
_PMID_RE = re.compile(r"^([0-9]{4,10})$")
_PMID_PREFIX_RE = re.compile(r"^pmid\s*:\s*([0-9]{4,10})$", re.IGNORECASE)
_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*://")
_UNSAFE_SCHEME_PREFIX_RE = re.compile(r"^(?:file|ftp|ftps|gopher|javascript|data|dict|ldap|sftp|ssh|ws|wss):", re.IGNORECASE)
_HTML_TAG_RE = re.compile(r"<[^>]+>")


class ScholarImportError(ValueError):
    """Base error for academic URL recognition and import."""

    def __init__(self, message: str, *, code: str = "scholar_import_error") -> None:
        super().__init__(message)
        self.code = code


class ScholarSSRFBlockedError(ScholarImportError):
    """Raised when an input or discovered URL is rejected by SSRF defenses."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="ssrf_blocked")


class ScholarUnsupportedUrlError(ScholarImportError):
    """Raised when input is not a recognized arXiv/OpenReview/DOI/PubMed reference."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="unsupported_scholar_url")


@dataclass(frozen=True, slots=True)
class NormalizedScholarRef:
    provider: ScholarProvider
    identifier: str
    canonical_url: str
    pdf_url: str | None
    metadata_url: str
    raw_input: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "identifier": self.identifier,
            "canonical_url": self.canonical_url,
            "pdf_url": self.pdf_url,
            "metadata_url": self.metadata_url,
            "raw_input": self.raw_input,
        }


@dataclass(frozen=True, slots=True)
class ScholarPaperMetadata:
    provider: ScholarProvider
    identifier: str
    canonical_url: str
    title: str
    authors: tuple[str, ...] = ()
    year: int | None = None
    abstract: str = ""
    pdf_url: str | None = None
    venue: str = ""
    doi: str | None = None
    source_url: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "identifier": self.identifier,
            "canonical_url": self.canonical_url,
            "title": self.title,
            "authors": list(self.authors),
            "year": self.year,
            "abstract": self.abstract,
            "pdf_url": self.pdf_url,
            "venue": self.venue,
            "doi": self.doi,
            "source_url": self.source_url,
            "extra": dict(self.extra),
        }


def _clean_text(raw: str) -> str:
    stripped = _HTML_TAG_RE.sub(" ", html.unescape(str(raw or "")))
    return re.sub(r"\s+", " ", stripped).strip()


def _enforce_ssrf_url(
    url: str,
    *,
    resolve_dns: bool = False,
    fail_closed_dns: bool = True,
    context: str = "Scholar import URL",
) -> str:
    """Strictly validate an outbound URL with Lucern's unified ``net_guard`` SSRF gate."""
    try:
        return validate_outbound_url(
            url,
            allowed_schemes=("http", "https"),
            allow_private=False,
            allow_fake_ip=False,
            lan_whitelist=(),
            resolve_dns=resolve_dns,
            fail_closed_dns=fail_closed_dns,
            context=context,
        )
    except ValueError as exc:
        raise ScholarSSRFBlockedError(str(exc)) from exc


def _looks_like_host_or_ip_probe(raw: str) -> bool:
    """Detect bare host/IP SSRF probes lacking a scheme (e.g. ``127.0.0.1/abs/1`` or ``localhost:8000``)."""
    lowered = raw.lower()
    if _UNSAFE_SCHEME_PREFIX_RE.match(lowered) or lowered.startswith("//"):
        return True
    first = raw.split("/", 1)[0].split("?", 1)[0].strip()
    if "@" in first:
        return True
    host_only = first.split(":", 1)[0].strip("[]").lower()
    if host_only in {"localhost", "169.254.169.254", "metadata.google.internal", "100.100.100.200"}:
        return True
    if host_only.endswith((".local", ".internal", ".lan", ".localhost", ".nip.io", ".sslip.io")):
        return True
    try:
        ipaddress.ip_address(host_only)
        return True
    except ValueError:
        return False


def _extract_arxiv_id(raw_id: str) -> str | None:
    cleaned = raw_id.strip().removesuffix(".pdf").strip("/")
    m_mod = _ARXIV_MODERN_ID_RE.fullmatch(cleaned)
    if m_mod:
        return m_mod.group(1)
    m_leg = _ARXIV_LEGACY_ID_RE.fullmatch(cleaned)
    if m_leg:
        return m_leg.group(1)
    return None


def _build_arxiv_ref(arxiv_id: str, raw_input: str) -> NormalizedScholarRef:
    canonical = f"https://arxiv.org/abs/{arxiv_id}"
    pdf_url = f"https://arxiv.org/pdf/{arxiv_id}.pdf"
    meta_url = f"https://export.arxiv.org/api/query?id_list={quote(arxiv_id, safe='/')}"
    return NormalizedScholarRef(
        provider="arxiv",
        identifier=arxiv_id,
        canonical_url=canonical,
        pdf_url=pdf_url,
        metadata_url=meta_url,
        raw_input=raw_input,
    )


def _build_openreview_ref(forum_id: str, raw_input: str) -> NormalizedScholarRef:
    canonical = f"https://openreview.net/forum?id={quote(forum_id, safe='')}"
    pdf_url = f"https://openreview.net/pdf?id={quote(forum_id, safe='')}"
    meta_url = f"https://api2.openreview.net/notes?id={quote(forum_id, safe='')}"
    return NormalizedScholarRef(
        provider="openreview",
        identifier=forum_id,
        canonical_url=canonical,
        pdf_url=pdf_url,
        metadata_url=meta_url,
        raw_input=raw_input,
    )


def _build_doi_ref(doi: str, raw_input: str) -> NormalizedScholarRef:
    clean_doi = doi.strip().rstrip(".,;)")
    canonical = f"https://doi.org/{clean_doi}"
    meta_url = f"https://api.crossref.org/works/{quote(clean_doi, safe='')}"
    return NormalizedScholarRef(
        provider="doi",
        identifier=clean_doi,
        canonical_url=canonical,
        pdf_url=None,
        metadata_url=meta_url,
        raw_input=raw_input,
    )


def _build_pubmed_ref(pmid: str, raw_input: str) -> NormalizedScholarRef:
    canonical = f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/"
    meta_url = (
        f"https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi"
        f"?db=pubmed&id={pmid}&retmode=json"
    )
    return NormalizedScholarRef(
        provider="pubmed",
        identifier=pmid,
        canonical_url=canonical,
        pdf_url=None,
        metadata_url=meta_url,
        raw_input=raw_input,
    )


def normalize_scholar_input(
    raw_input: str,
    *,
    resolve_dns: bool = False,
    fail_closed_dns: bool = True,
) -> NormalizedScholarRef:
    """Recognize, SSRF-validate, and normalize an arXiv, OpenReview, DOI, or PubMed link/ID."""
    text = str(raw_input or "").strip()
    if not text:
        raise ScholarUnsupportedUrlError("Scholar URL or identifier is required.")
    if any(ch in text for ch in ("\r", "\n", "\x00")):
        raise ScholarSSRFBlockedError("Control characters are not allowed in Scholar URL.")

    # 1. Explicit URL or scheme/host SSRF probe -> validate FIRST via net_guard!
    if _SCHEME_RE.match(text) or _looks_like_host_or_ip_probe(text):
        probe_url = text if _SCHEME_RE.match(text) else (f"https:{text}" if text.startswith("//") else text)
        validated_url = _enforce_ssrf_url(
            probe_url,
            resolve_dns=resolve_dns,
            fail_closed_dns=fail_closed_dns,
            context="Scholar import URL",
        )
        parsed = urlparse(validated_url)
        host = (parsed.hostname or "").strip().rstrip(".").lower()
        path = parsed.path or ""

        if host in _ARXIV_HOSTS:
            m_path = re.match(r"^/(?:abs|pdf|html)/(.+?)/?$", path, re.IGNORECASE)
            if m_path:
                aid = _extract_arxiv_id(m_path.group(1))
                if aid:
                    return _build_arxiv_ref(aid, text)
            raise ScholarUnsupportedUrlError(f"Unrecognized arXiv paper URL path: {path!r}")

        if host in _OPENREVIEW_HOSTS:
            qs = parse_qs(parsed.query)
            forum_id = (qs.get("id") or [""])[0].strip()
            if path.rstrip("/") in {"/forum", "/pdf", "/notes"} and _OPENREVIEW_ID_RE.fullmatch(forum_id):
                return _build_openreview_ref(forum_id, text)
            raise ScholarUnsupportedUrlError("OpenReview URL must specify a valid ?id= parameter on /forum or /pdf.")

        if host in _DOI_HOSTS:
            candidate_doi = path.lstrip("/").strip()
            if _DOI_RE.fullmatch(candidate_doi):
                return _build_doi_ref(candidate_doi, text)
            raise ScholarUnsupportedUrlError(f"Unrecognized DOI path: {candidate_doi!r}")

        if host in _PUBMED_HOSTS:
            m_pm = re.match(r"^/(?:pubmed/)?([0-9]{4,10})/?$", path, re.IGNORECASE)
            if m_pm:
                return _build_pubmed_ref(m_pm.group(1), text)
            raise ScholarUnsupportedUrlError(f"Unrecognized PubMed URL path: {path!r}")

        raise ScholarUnsupportedUrlError(
            f"Unsupported academic host {host!r}. Supported providers: arXiv, OpenReview, DOI, PubMed."
        )

    # 2. Bare canonical scholarly identifiers (no raw network host supplied by user)
    m_arxiv_pref = _ARXIV_PREFIX_RE.fullmatch(text)
    if m_arxiv_pref:
        aid = _extract_arxiv_id(m_arxiv_pref.group(1))
        if aid:
            return _build_arxiv_ref(aid, text)
    bare_arxiv = _extract_arxiv_id(text)
    if bare_arxiv and not text.startswith("10."):
        return _build_arxiv_ref(bare_arxiv, text)

    m_doi_pref = _DOI_PREFIX_RE.fullmatch(text)
    if m_doi_pref and _DOI_RE.fullmatch(m_doi_pref.group(1).rstrip(".,;)")):
        return _build_doi_ref(m_doi_pref.group(1), text)
    if _DOI_RE.fullmatch(text.rstrip(".,;)")):
        return _build_doi_ref(text, text)

    m_pmid_pref = _PMID_PREFIX_RE.fullmatch(text)
    if m_pmid_pref:
        return _build_pubmed_ref(m_pmid_pref.group(1), text)

    raise ScholarUnsupportedUrlError(
        "Unsupported scholarly reference. Provide an arXiv, OpenReview, DOI, or PubMed URL or identifier."
    )


def _safe_optional_pdf_url(candidate: str | None, *, resolve_dns: bool = False) -> str | None:
    if not candidate or not isinstance(candidate, str):
        return None
    cleaned = candidate.strip()
    if not cleaned:
        return None
    try:
        return _enforce_ssrf_url(
            cleaned,
            resolve_dns=resolve_dns,
            fail_closed_dns=False,
            context="Scholar discovered PDF URL",
        )
    except ScholarSSRFBlockedError:
        return None


def _parse_arxiv_atom(xml_text: str, ref: NormalizedScholarRef) -> ScholarPaperMetadata:
    if "<!DOCTYPE" in xml_text.upper() or "<!ENTITY" in xml_text.upper():
        raise ScholarImportError("Rejected XML payload containing DOCTYPE/ENTITY declarations.", code="unsafe_xml")
    ns = {"atom": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}
    root = ET.fromstring(xml_text)
    entry = root.find("atom:entry", ns)
    if entry is None:
        raise ScholarImportError(f"arXiv metadata entry not found for {ref.identifier}", code="metadata_not_found")
    title = _clean_text(entry.findtext("atom:title", default="", namespaces=ns))
    abstract = _clean_text(entry.findtext("atom:summary", default="", namespaces=ns))
    authors = tuple(
        _clean_text(a.findtext("atom:name", default="", namespaces=ns))
        for a in entry.findall("atom:author", ns)
        if _clean_text(a.findtext("atom:name", default="", namespaces=ns))
    )
    published = (entry.findtext("atom:published", default="", namespaces=ns) or "").strip()
    year = int(published[:4]) if len(published) >= 4 and published[:4].isdigit() else None
    doi_text = _clean_text(entry.findtext("arxiv:doi", default="", namespaces=ns)) or None
    journal_ref = _clean_text(entry.findtext("arxiv:journal_ref", default="", namespaces=ns))
    pdf_url = ref.pdf_url
    for link in entry.findall("atom:link", ns):
        if link.attrib.get("title") == "pdf" or link.attrib.get("type") == "application/pdf":
            candidate = _safe_optional_pdf_url(link.attrib.get("href"))
            if candidate:
                pdf_url = candidate
                break
    return ScholarPaperMetadata(
        provider="arxiv",
        identifier=ref.identifier,
        canonical_url=ref.canonical_url,
        title=title or f"arXiv:{ref.identifier}",
        authors=authors,
        year=year,
        abstract=abstract,
        pdf_url=pdf_url,
        venue=journal_ref or "arXiv",
        doi=doi_text,
        source_url=ref.raw_input,
    )


def _openreview_field(content: dict[str, Any], key: str) -> Any:
    val = content.get(key)
    if isinstance(val, dict) and "value" in val:
        return val["value"]
    return val


def _parse_openreview_json(payload: dict[str, Any], ref: NormalizedScholarRef) -> ScholarPaperMetadata:
    notes = payload.get("notes")
    note = notes[0] if isinstance(notes, list) and notes else payload
    if not isinstance(note, dict):
        raise ScholarImportError("Invalid OpenReview API response.", code="metadata_parse_error")
    content = note.get("content") if isinstance(note.get("content"), dict) else {}
    title = _clean_text(str(_openreview_field(content, "title") or ""))
    abstract = _clean_text(str(_openreview_field(content, "abstract") or ""))
    raw_authors = _openreview_field(content, "authors") or []
    authors = tuple(_clean_text(str(a)) for a in raw_authors if str(a).strip()) if isinstance(raw_authors, list) else ()
    venue = _clean_text(str(_openreview_field(content, "venue") or _openreview_field(content, "venueid") or "OpenReview"))
    year: int | None = None
    cdate = note.get("pdate") or note.get("cdate") or note.get("tcdate")
    if isinstance(cdate, (int, float)) and cdate > 1_000_000_000:
        from datetime import datetime, timezone

        ts = cdate / 1000.0 if cdate > 10_000_000_000 else float(cdate)
        year = datetime.fromtimestamp(ts, tz=timezone.utc).year
    elif m_yr := re.search(r"\b(19[89]\d|20[0-3]\d)\b", venue):
        year = int(m_yr.group(1))

    pdf_field = _openreview_field(content, "pdf")
    if isinstance(pdf_field, str) and pdf_field.startswith("/"):
        pdf_candidate = f"https://openreview.net{pdf_field}"
    elif isinstance(pdf_field, str) and pdf_field.startswith("http"):
        pdf_candidate = pdf_field
    else:
        pdf_candidate = ref.pdf_url

    return ScholarPaperMetadata(
        provider="openreview",
        identifier=ref.identifier,
        canonical_url=ref.canonical_url,
        title=title or f"OpenReview:{ref.identifier}",
        authors=authors,
        year=year,
        abstract=abstract,
        pdf_url=_safe_optional_pdf_url(pdf_candidate),
        venue=venue,
        doi=None,
        source_url=ref.raw_input,
    )


def _parse_crossref_json(payload: dict[str, Any], ref: NormalizedScholarRef) -> ScholarPaperMetadata:
    msg = payload.get("message") if isinstance(payload.get("message"), dict) else payload
    if not isinstance(msg, dict):
        raise ScholarImportError("Invalid Crossref DOI response.", code="metadata_parse_error")
    titles = msg.get("title") or []
    title = _clean_text(titles[0] if isinstance(titles, list) and titles else str(titles or ""))
    authors_list: list[str] = []
    for item in msg.get("author") or []:
        if not isinstance(item, dict):
            continue
        name = " ".join(
            part for part in (str(item.get("given") or "").strip(), str(item.get("family") or "").strip()) if part
        ) or str(item.get("name") or "").strip()
        if name:
            authors_list.append(_clean_text(name))
    year: int | None = None
    for key in ("published-print", "published-online", "issued", "created"):
        part = msg.get(key)
        if isinstance(part, dict):
            date_parts = part.get("date-parts")
            if isinstance(date_parts, list) and date_parts and isinstance(date_parts[0], list) and date_parts[0]:
                if isinstance(date_parts[0][0], int):
                    year = date_parts[0][0]
                    break
    abstract = _clean_text(str(msg.get("abstract") or ""))
    containers = msg.get("container-title") or []
    venue = _clean_text(containers[0] if isinstance(containers, list) and containers else str(containers or ""))
    pdf_url: str | None = None
    for link in msg.get("link") or []:
        if isinstance(link, dict) and "pdf" in str(link.get("content-type") or "").lower():
            pdf_url = _safe_optional_pdf_url(link.get("URL"))
            if pdf_url:
                break
    return ScholarPaperMetadata(
        provider="doi",
        identifier=ref.identifier,
        canonical_url=ref.canonical_url,
        title=title or f"DOI:{ref.identifier}",
        authors=tuple(authors_list),
        year=year,
        abstract=abstract,
        pdf_url=pdf_url,
        venue=venue,
        doi=ref.identifier,
        source_url=ref.raw_input,
    )


def _parse_pubmed_json(payload: dict[str, Any], ref: NormalizedScholarRef, abstract_text: str = "") -> ScholarPaperMetadata:
    result = payload.get("result") if isinstance(payload.get("result"), dict) else {}
    entry = result.get(ref.identifier)
    if not isinstance(entry, dict):
        raise ScholarImportError(f"PubMed record not found for PMID {ref.identifier}", code="metadata_not_found")
    title = _clean_text(str(entry.get("title") or "")).rstrip(".")
    authors = tuple(
        _clean_text(str(a.get("name") or ""))
        for a in (entry.get("authors") or [])
        if isinstance(a, dict) and str(a.get("name") or "").strip()
    )
    pubdate = str(entry.get("pubdate") or entry.get("epubdate") or "")
    m_year = re.search(r"\b(19\d{2}|20\d{2})\b", pubdate)
    year = int(m_year.group(1)) if m_year else None
    venue = _clean_text(str(entry.get("fulljournalname") or entry.get("source") or "PubMed"))
    doi_val: str | None = None
    pmc_id: str | None = None
    for aid in entry.get("articleids") or []:
        if not isinstance(aid, dict):
            continue
        idtype = str(aid.get("idtype") or "").lower()
        val = str(aid.get("value") or "").strip()
        if idtype == "doi" and val:
            doi_val = val
        elif idtype == "pmc" and val:
            pmc_id = val
    pdf_url = (
        _safe_optional_pdf_url(f"https://pmc.ncbi.nlm.nih.gov/articles/{pmc_id}/pdf/")
        if pmc_id
        else None
    )
    return ScholarPaperMetadata(
        provider="pubmed",
        identifier=ref.identifier,
        canonical_url=ref.canonical_url,
        title=title or f"PMID:{ref.identifier}",
        authors=authors,
        year=year,
        abstract=_clean_text(abstract_text),
        pdf_url=pdf_url,
        venue=venue,
        doi=doi_val,
        source_url=ref.raw_input,
    )


class ScholarUrlImporter:
    """SSRF-hardened scholarly paper resolver supporting arXiv, OpenReview, DOI, and PubMed."""

    def __init__(
        self,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        resolve_dns: bool = False,
    ) -> None:
        self._transport = transport
        self._timeout = timeout
        self._resolve_dns = resolve_dns

    async def _safe_get(self, url: str, *, accept: str = "application/json, application/xml, text/xml") -> httpx.Response:
        current_url = _enforce_ssrf_url(
            url,
            resolve_dns=self._resolve_dns,
            fail_closed_dns=self._resolve_dns,
            context="Scholar metadata fetch",
        )
        headers = {
            "User-Agent": "Lucern-ScholarImporter/1.4 (+https://lucern.cc)",
            "Accept": accept,
        }
        async with routed_public_client(timeout=self._timeout, transport=self._transport) as client:
            for _hop in range(MAX_REDIRECT_HOPS + 1):
                try:
                    resp = await client.get(current_url, headers=headers)
                except DestinationRejected as exc:
                    raise ScholarSSRFBlockedError(str(exc)) from exc
                except httpx.HTTPError as exc:
                    raise ScholarImportError(f"Failed fetching scholar metadata: {exc}", code="upstream_fetch_error") from exc

                if resp.status_code in {301, 302, 303, 307, 308}:
                    location = resp.headers.get("location")
                    if not location:
                        break
                    next_url = urljoin(current_url, location)
                    current_url = _enforce_ssrf_url(
                        next_url,
                        resolve_dns=self._resolve_dns,
                        fail_closed_dns=self._resolve_dns,
                        context="Scholar redirect target",
                    )
                    continue

                if len(resp.content) > MAX_RESPONSE_BYTES:
                    raise ScholarImportError("Upstream metadata response exceeded size cap.", code="response_too_large")
                if resp.status_code >= 400:
                    raise ScholarImportError(
                        f"Upstream metadata server returned HTTP {resp.status_code}",
                        code="upstream_http_error",
                    )
                return resp

        raise ScholarImportError("Too many redirects while resolving scholarly metadata.", code="too_many_redirects")

    async def resolve(
        self,
        raw_url: str,
        *,
        fetch_metadata: bool = True,
    ) -> tuple[NormalizedScholarRef, ScholarPaperMetadata]:
        """Validate, normalize, and optionally fetch structured metadata for a scholarly link."""
        ref = normalize_scholar_input(
            raw_url,
            resolve_dns=self._resolve_dns,
            fail_closed_dns=self._resolve_dns,
        )

        if not fetch_metadata:
            stub = ScholarPaperMetadata(
                provider=ref.provider,
                identifier=ref.identifier,
                canonical_url=ref.canonical_url,
                title=f"{ref.provider.upper()}:{ref.identifier}",
                pdf_url=ref.pdf_url,
                doi=ref.identifier if ref.provider == "doi" else None,
                source_url=ref.raw_input,
            )
            return ref, stub

        if ref.provider == "arxiv":
            resp = await self._safe_get(ref.metadata_url, accept="application/atom+xml, application/xml")
            return ref, _parse_arxiv_atom(resp.text, ref)

        if ref.provider == "openreview":
            resp = await self._safe_get(ref.metadata_url, accept="application/json")
            return ref, _parse_openreview_json(resp.json(), ref)

        if ref.provider == "doi":
            resp = await self._safe_get(ref.metadata_url, accept="application/json")
            return ref, _parse_crossref_json(resp.json(), ref)

        if ref.provider == "pubmed":
            resp = await self._safe_get(ref.metadata_url, accept="application/json")
            abstract_text = ""
            # Optional best-effort efetch abstract retrieval
            efetch_url = (
                f"https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
                f"?db=pubmed&id={ref.identifier}&retmode=xml"
            )
            try:
                efetch_resp = await self._safe_get(efetch_url, accept="application/xml, text/xml")
                if "<!DOCTYPE" not in efetch_resp.text.upper() and "<!ENTITY" not in efetch_resp.text.upper():
                    xml_root = ET.fromstring(efetch_resp.text)
                    parts = ["".join(el.itertext()).strip() for el in xml_root.findall(".//AbstractText")]
                    abstract_text = " ".join(p for p in parts if p)
            except (ScholarImportError, ET.ParseError):
                abstract_text = ""
            return ref, _parse_pubmed_json(resp.json(), ref, abstract_text=abstract_text)

        raise ScholarUnsupportedUrlError(f"Unsupported provider: {ref.provider}")


__all__ = [
    "NormalizedScholarRef",
    "ScholarImportError",
    "ScholarPaperMetadata",
    "ScholarProvider",
    "ScholarSSRFBlockedError",
    "ScholarUnsupportedUrlError",
    "ScholarUrlImporter",
    "normalize_scholar_input",
]
