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

import asyncio
from dataclasses import dataclass, field
import html
import ipaddress
import re
from typing import Any, Literal
from urllib.parse import parse_qs, quote, unquote, urljoin, urlparse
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
_DOI_RE = re.compile(r"^(10\.[0-9]{4,9}/[^\s\x00-\x1f\x7f<>\"'{}|\\^`?#]+)$")
_DOI_PREFIX_RE = re.compile(r"^doi\s*:\s*(\S+)$", re.IGNORECASE)
_PMID_RE = re.compile(r"^([0-9]{4,10})$")
_PMID_PREFIX_RE = re.compile(r"^pmid\s*:\s*([0-9]{4,10})$", re.IGNORECASE)
_PMC_ID_RE = re.compile(r"^PMC[0-9]+$", re.IGNORECASE)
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


_HEX_OR_INT_IPV4_RE = re.compile(r"^(?:0x[0-9a-f]{1,8}|[0-9]{8,10}|[0-9]{1,3}\.[0-9]{1,3}(?:\.[0-9]{1,3})?)$", re.IGNORECASE)
_INTERNAL_DTD_RE = re.compile(r"<!DOCTYPE\b[^>]*\[", re.IGNORECASE | re.DOTALL)
_EXTERNAL_DOCTYPE_RE = re.compile(r"<!DOCTYPE\b[^>\[]*>", re.IGNORECASE | re.DOTALL)


def _is_valid_doi(candidate: str) -> bool:
    if not _DOI_RE.fullmatch(candidate):
        return False
    segments = candidate.split("/")
    return not any(seg in {".", ".."} for seg in segments)


def _has_control_chars(value: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in value)
def _strip_trailing_doi_punctuation(doi: str) -> str:
    cleaned = doi.strip()
    while cleaned and cleaned[-1] in ".,;":
        cleaned = cleaned[:-1]
    while cleaned.endswith(")") and cleaned.count(")") > cleaned.count("("):
        cleaned = cleaned[:-1]
    return cleaned


def _safe_parse_xml(xml_text: str, *, allow_external_doctype: bool = False) -> ET.Element:
    upper = xml_text.upper()
    if "<!ENTITY" in upper or _INTERNAL_DTD_RE.search(xml_text):
        raise ScholarImportError("Rejected XML payload containing DOCTYPE/ENTITY declarations.", code="unsafe_xml")
    if "<!DOCTYPE" in upper:
        if not allow_external_doctype:
            raise ScholarImportError("Rejected XML payload containing DOCTYPE/ENTITY declarations.", code="unsafe_xml")
        xml_text = _EXTERNAL_DOCTYPE_RE.sub("", xml_text)
    try:
        return ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise ScholarImportError(f"Malformed XML response from upstream scholar API: {exc}", code="metadata_parse_error") from exc


def _parse_json_object(resp: httpx.Response, *, provider: str) -> dict[str, Any]:
    try:
        payload = resp.json()
    except ValueError as exc:
        raise ScholarImportError(
            f"Malformed JSON response from upstream {provider} API.",
            code="metadata_parse_error",
        ) from exc
    if not isinstance(payload, dict):
        raise ScholarImportError(
            f"Unexpected non-object JSON payload from upstream {provider} API.",
            code="metadata_parse_error",
        )
    return payload


def _extract_probe_host(first_segment: str) -> str:
    if first_segment.startswith("["):
        end_bracket = first_segment.find("]")
        if end_bracket > 1:
            return first_segment[1:end_bracket].lower()
        return first_segment.strip("[]").lower()
    # Bare IPv6 address (contains multiple colons, e.g. "::1" or "fe80::1")
    if first_segment.count(":") >= 2:
        return first_segment.lower()
    return first_segment.split(":", 1)[0].lower()


def _looks_like_host_or_ip_probe(raw: str) -> bool:
    """Detect bare host/IP SSRF probes lacking a scheme (e.g. ``127.0.0.1/abs/1``, ``[::1]:8000/x``, ``localhost:8000``)."""
    lowered = raw.lower()
    if _UNSAFE_SCHEME_PREFIX_RE.match(lowered) or lowered.startswith("//"):
        return True
    # Do not mistake canonical scholarly prefixes for host:port probes
    if _ARXIV_PREFIX_RE.fullmatch(raw) or _DOI_PREFIX_RE.fullmatch(raw) or _PMID_PREFIX_RE.fullmatch(raw):
        return False
    first = raw.split("/", 1)[0].split("?", 1)[0].strip()
    if "@" in first:
        return True
    host_only = _extract_probe_host(first)
    if not host_only:
        return False
    if host_only in {"localhost", "169.254.169.254", "metadata.google.internal", "100.100.100.200"}:
        return True
    if host_only.endswith((".local", ".internal", ".lan", ".localhost", ".nip.io", ".sslip.io", ".rbndr.us", ".1u.ms", ".localtest.me")):
        return True
    try:
        ipaddress.ip_address(host_only)
        return True
    except ValueError:
        pass
    # Shorthand/hex/integer IPv4 probe with path or port (avoid flagging bare arXiv IDs like 2305.10601 or bare DOI 10.xxxx/...)
    if "/" in raw or ":" in first:
        if not raw.startswith("10.") and not _ARXIV_MODERN_ID_RE.fullmatch(first):
            if _HEX_OR_INT_IPV4_RE.fullmatch(host_only):
                return True
    return False


def _extract_arxiv_id(raw_id: str) -> str | None:
    cleaned = re.sub(r"\.pdf$", "", raw_id.strip(), flags=re.IGNORECASE).strip("/")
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
    clean_doi = _strip_trailing_doi_punctuation(doi)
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
    if _has_control_chars(text):
        raise ScholarSSRFBlockedError("Control characters are not allowed in Scholar URL.")

    # 1. Explicit URL or scheme/host SSRF probe -> validate FIRST via net_guard!
    if _SCHEME_RE.match(text) or _looks_like_host_or_ip_probe(text):
        if _SCHEME_RE.match(text):
            probe_url = text
        elif text.startswith("//"):
            probe_url = f"https:{text}"
        elif _UNSAFE_SCHEME_PREFIX_RE.match(text):
            probe_url = text
        else:
            # Wrap bare IPv6 literal (e.g. "::1/abs/1") in brackets so urlparse parses host cleanly
            first_seg = text.split("/", 1)[0].split("?", 1)[0]
            if first_seg.count(":") >= 2 and not first_seg.startswith("["):
                rest = text[len(first_seg) :]
                probe_url = f"http://[{first_seg}]{rest}"
            else:
                probe_url = f"http://{text}"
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
                aid = _extract_arxiv_id(unquote(m_path.group(1)))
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
            decoded_path = unquote(path)
            if _has_control_chars(decoded_path):
                raise ScholarSSRFBlockedError("Control characters are not allowed in Scholar URL.")
            candidate_doi = _strip_trailing_doi_punctuation(decoded_path.lstrip("/").strip())
            if _is_valid_doi(candidate_doi):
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
    if m_doi_pref:
        cand_doi = _strip_trailing_doi_punctuation(m_doi_pref.group(1))
        if _is_valid_doi(cand_doi):
            return _build_doi_ref(cand_doi, text)
    cand_bare_doi = _strip_trailing_doi_punctuation(text)
    if _is_valid_doi(cand_bare_doi):
        return _build_doi_ref(cand_bare_doi, text)

    m_pmid_pref = _PMID_PREFIX_RE.fullmatch(text)
    if m_pmid_pref:
        return _build_pubmed_ref(m_pmid_pref.group(1), text)

    raise ScholarUnsupportedUrlError(
        "Unsupported scholarly reference. Provide an arXiv, OpenReview, DOI, or PubMed URL or identifier."
    )


def _safe_optional_pdf_url(
    candidate: str | None,
    *,
    resolve_dns: bool = False,
    fail_closed_dns: bool | None = None,
) -> str | None:
    if not candidate or not isinstance(candidate, str):
        return None
    cleaned = candidate.strip()
    if not cleaned:
        return None
    try:
        return _enforce_ssrf_url(
            cleaned,
            resolve_dns=resolve_dns,
            fail_closed_dns=resolve_dns if fail_closed_dns is None else fail_closed_dns,
            context="Scholar discovered PDF URL",
        )
    except ScholarSSRFBlockedError:
        return None


def _parse_arxiv_atom(
    xml_text: str,
    ref: NormalizedScholarRef,
    *,
    resolve_dns: bool = False,
) -> ScholarPaperMetadata:
    ns = {"atom": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}
    root = _safe_parse_xml(xml_text, allow_external_doctype=False)
    entry = root.find("atom:entry", ns)
    if entry is None:
        raise ScholarImportError(f"arXiv metadata entry not found for {ref.identifier}", code="metadata_not_found")
    entry_id = (entry.findtext("atom:id", default="", namespaces=ns) or "").strip()
    title = _clean_text(entry.findtext("atom:title", default="", namespaces=ns))
    abstract = _clean_text(entry.findtext("atom:summary", default="", namespaces=ns))
    authors = tuple(
        _clean_text(a.findtext("atom:name", default="", namespaces=ns))
        for a in entry.findall("atom:author", ns)
        if _clean_text(a.findtext("atom:name", default="", namespaces=ns))
    )
    if "/api/errors" in entry_id.lower() or (title.lower() == "error" and not authors):
        raise ScholarImportError(
            f"arXiv returned an error entry for {ref.identifier}: {abstract or title}",
            code="metadata_not_found",
        )
    published = (entry.findtext("atom:published", default="", namespaces=ns) or "").strip()
    year = int(published[:4]) if len(published) >= 4 and published[:4].isdigit() else None
    doi_text = _clean_text(entry.findtext("arxiv:doi", default="", namespaces=ns)) or None
    journal_ref = _clean_text(entry.findtext("arxiv:journal_ref", default="", namespaces=ns))
    pdf_url = _safe_optional_pdf_url(ref.pdf_url, resolve_dns=resolve_dns)
    for link in entry.findall("atom:link", ns):
        if link.attrib.get("title") == "pdf" or link.attrib.get("type") == "application/pdf":
            candidate = _safe_optional_pdf_url(link.attrib.get("href"), resolve_dns=resolve_dns)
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


def _parse_openreview_json(
    payload: dict[str, Any],
    ref: NormalizedScholarRef,
    *,
    resolve_dns: bool = False,
) -> ScholarPaperMetadata:
    notes = payload.get("notes")
    if isinstance(notes, list):
        if not notes:
            raise ScholarImportError(f"OpenReview note not found for {ref.identifier}", code="metadata_not_found")
        note = notes[0]
    else:
        note = payload
    if not isinstance(note, dict) or not isinstance(note.get("content"), dict):
        raise ScholarImportError("Invalid OpenReview API response.", code="metadata_parse_error")
    content = note["content"]
    title = _clean_text(str(_openreview_field(content, "title") or ""))
    abstract = _clean_text(str(_openreview_field(content, "abstract") or ""))
    raw_authors = _openreview_field(content, "authors") or []
    authors = tuple(_clean_text(str(a)) for a in raw_authors if str(a).strip()) if isinstance(raw_authors, list) else ()
    venue = _clean_text(str(_openreview_field(content, "venue") or _openreview_field(content, "venueid") or "OpenReview"))
    year: int | None = None
    cdate = note.get("pdate") or note.get("cdate") or note.get("tcdate")
    if isinstance(cdate, (int, float)) and not isinstance(cdate, bool) and cdate > 1_000_000_000:
        from datetime import datetime, timezone

        ts = cdate / 1000.0 if cdate > 10_000_000_000 else float(cdate)
        try:
            year = datetime.fromtimestamp(ts, tz=timezone.utc).year
        except (OverflowError, OSError, ValueError):
            year = None
    if year is None and (m_yr := re.search(r"\b(19[89]\d|20[0-3]\d)\b", venue)):
        year = int(m_yr.group(1))

    pdf_field = _openreview_field(content, "pdf")
    if isinstance(pdf_field, str) and pdf_field.startswith("/") and not pdf_field.startswith("//"):
        pdf_candidate = f"https://openreview.net{pdf_field}"
    elif isinstance(pdf_field, str) and pdf_field.startswith(("http://", "https://")):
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
        pdf_url=_safe_optional_pdf_url(pdf_candidate, resolve_dns=resolve_dns),
        venue=venue,
        doi=None,
        source_url=ref.raw_input,
    )


def _parse_crossref_json(
    payload: dict[str, Any],
    ref: NormalizedScholarRef,
    *,
    resolve_dns: bool = False,
) -> ScholarPaperMetadata:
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
            pdf_url = _safe_optional_pdf_url(link.get("URL"), resolve_dns=resolve_dns)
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


def _parse_pubmed_json(
    payload: dict[str, Any],
    ref: NormalizedScholarRef,
    abstract_text: str = "",
    *,
    resolve_dns: bool = False,
) -> ScholarPaperMetadata:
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
        elif idtype == "pmc" and val and _PMC_ID_RE.fullmatch(val):
            pmc_id = val.upper()
    pdf_url = (
        _safe_optional_pdf_url(f"https://pmc.ncbi.nlm.nih.gov/articles/{pmc_id}/pdf/", resolve_dns=resolve_dns)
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

    @property
    def resolve_dns(self) -> bool:
        return self._resolve_dns

    async def _enforce_url_async(self, url: str, *, context: str) -> str:
        if self._resolve_dns:
            return await asyncio.to_thread(
                _enforce_ssrf_url,
                url,
                resolve_dns=True,
                fail_closed_dns=True,
                context=context,
            )
        return _enforce_ssrf_url(
            url,
            resolve_dns=False,
            fail_closed_dns=False,
            context=context,
        )

    async def _safe_get(self, url: str, *, accept: str = "application/json, application/xml, text/xml") -> httpx.Response:
        current_url = await self._enforce_url_async(url, context="Scholar metadata fetch")
        headers = {
            "User-Agent": "Lucern-ScholarImporter/1.4 (+https://lucern.cc)",
            "Accept": accept,
        }
        async with routed_public_client(timeout=self._timeout, transport=self._transport) as client:
            for _hop in range(MAX_REDIRECT_HOPS + 1):
                try:
                    async with client.stream("GET", current_url, headers=headers) as resp:
                        if resp.status_code in {301, 302, 303, 307, 308}:
                            location = resp.headers.get("location")
                            if not location:
                                raise ScholarImportError(
                                    f"Upstream metadata server returned HTTP {resp.status_code} without Location header",
                                    code="upstream_http_error",
                                )
                            next_url = urljoin(current_url, location)
                            current_url = await self._enforce_url_async(
                                next_url,
                                context="Scholar redirect target",
                            )
                            continue

                        if resp.status_code >= 400:
                            raise ScholarImportError(
                                f"Upstream metadata server returned HTTP {resp.status_code}",
                                code="upstream_http_error",
                            )

                        content_len_hdr = resp.headers.get("content-length")
                        if content_len_hdr and content_len_hdr.isdigit() and int(content_len_hdr) > MAX_RESPONSE_BYTES:
                            raise ScholarImportError("Upstream metadata response exceeded size cap.", code="response_too_large")

                        chunks: list[bytes] = []
                        total_bytes = 0
                        async for chunk in resp.aiter_bytes(chunk_size=65536):
                            total_bytes += len(chunk)
                            if total_bytes > MAX_RESPONSE_BYTES:
                                raise ScholarImportError(
                                    "Upstream metadata response exceeded size cap.",
                                    code="response_too_large",
                                )
                            chunks.append(chunk)

                        # aiter_bytes() already decodes Content-Encoding (gzip/deflate/br), so strip
                        # hop/encoding headers before materializing to avoid double-decompression crashes.
                        materialized_headers = httpx.Headers(
                            [
                                (k, v)
                                for k, v in resp.headers.multi_items()
                                if k.lower() not in {"content-encoding", "content-length", "transfer-encoding"}
                            ]
                        )
                        return httpx.Response(
                            status_code=resp.status_code,
                            headers=materialized_headers,
                            content=b"".join(chunks),
                            request=resp.request,
                        )
                except DestinationRejected as exc:
                    raise ScholarSSRFBlockedError(str(exc)) from exc
                except httpx.HTTPError as exc:
                    raise ScholarImportError(f"Failed fetching scholar metadata: {exc}", code="upstream_fetch_error") from exc

        raise ScholarImportError("Too many redirects while resolving scholarly metadata.", code="too_many_redirects")

    async def resolve(
        self,
        raw_url: str,
        *,
        fetch_metadata: bool = True,
    ) -> tuple[NormalizedScholarRef, ScholarPaperMetadata]:
        """Validate, normalize, and optionally fetch structured metadata for a scholarly link."""
        if self._resolve_dns:
            ref = await asyncio.to_thread(
                normalize_scholar_input,
                raw_url,
                resolve_dns=True,
                fail_closed_dns=True,
            )
        else:
            ref = normalize_scholar_input(raw_url, resolve_dns=False, fail_closed_dns=False)

        if not fetch_metadata:
            safe_pdf = (
                await asyncio.to_thread(_safe_optional_pdf_url, ref.pdf_url, resolve_dns=True)
                if self._resolve_dns
                else _safe_optional_pdf_url(ref.pdf_url, resolve_dns=False)
            )
            stub = ScholarPaperMetadata(
                provider=ref.provider,
                identifier=ref.identifier,
                canonical_url=ref.canonical_url,
                title=f"{ref.provider.upper()}:{ref.identifier}",
                pdf_url=safe_pdf,
                doi=ref.identifier if ref.provider == "doi" else None,
                source_url=ref.raw_input,
            )
            return ref, stub

        if ref.provider == "arxiv":
            resp = await self._safe_get(ref.metadata_url, accept="application/atom+xml, application/xml")
            meta = (
                await asyncio.to_thread(_parse_arxiv_atom, resp.text, ref, resolve_dns=True)
                if self._resolve_dns
                else _parse_arxiv_atom(resp.text, ref, resolve_dns=False)
            )
            return ref, meta

        if ref.provider == "openreview":
            # Try OpenReview API v2 first, then fall back to API v1 for legacy venues (e.g. ICLR 2017-2023).
            v1_url = f"https://api.openreview.net/notes?id={quote(ref.identifier, safe='')}"
            try:
                resp = await self._safe_get(ref.metadata_url, accept="application/json")
                payload = _parse_json_object(resp, provider="openreview")
                meta = (
                    await asyncio.to_thread(_parse_openreview_json, payload, ref, resolve_dns=True)
                    if self._resolve_dns
                    else _parse_openreview_json(payload, ref, resolve_dns=False)
                )
                return ref, meta
            except ScholarImportError as exc:
                if exc.code not in {"metadata_not_found", "upstream_http_error"}:
                    raise
                resp_v1 = await self._safe_get(v1_url, accept="application/json")
                payload_v1 = _parse_json_object(resp_v1, provider="openreview")
                meta_v1 = (
                    await asyncio.to_thread(_parse_openreview_json, payload_v1, ref, resolve_dns=True)
                    if self._resolve_dns
                    else _parse_openreview_json(payload_v1, ref, resolve_dns=False)
                )
                return ref, meta_v1

        if ref.provider == "doi":
            resp = await self._safe_get(ref.metadata_url, accept="application/json")
            payload = _parse_json_object(resp, provider="crossref")
            meta = (
                await asyncio.to_thread(_parse_crossref_json, payload, ref, resolve_dns=True)
                if self._resolve_dns
                else _parse_crossref_json(payload, ref, resolve_dns=False)
            )
            return ref, meta

        if ref.provider == "pubmed":
            resp = await self._safe_get(ref.metadata_url, accept="application/json")
            summary_payload = _parse_json_object(resp, provider="pubmed")
            abstract_text = ""
            # Optional best-effort efetch abstract retrieval (strip benign external NCBI DOCTYPE, block ENTITY/internal DTD)
            efetch_url = (
                f"https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
                f"?db=pubmed&id={ref.identifier}&retmode=xml"
            )
            try:
                efetch_resp = await self._safe_get(efetch_url, accept="application/xml, text/xml")
                xml_root = _safe_parse_xml(efetch_resp.text, allow_external_doctype=True)
                parts = ["".join(el.itertext()).strip() for el in xml_root.findall(".//AbstractText")]
                abstract_text = " ".join(p for p in parts if p)
            except ScholarSSRFBlockedError:
                raise
            except ScholarImportError:
                abstract_text = ""
            meta = (
                await asyncio.to_thread(
                    _parse_pubmed_json,
                    summary_payload,
                    ref,
                    abstract_text=abstract_text,
                    resolve_dns=True,
                )
                if self._resolve_dns
                else _parse_pubmed_json(
                    summary_payload,
                    ref,
                    abstract_text=abstract_text,
                    resolve_dns=False,
                )
            )
            return ref, meta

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
