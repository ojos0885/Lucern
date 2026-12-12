"""Bidirectional Obsidian Vault Write-Back & Zotero/BibTeX Import (R71 Batch C · C.1).

Design invariants:
1. Obsidian write-back ONLY creates/updates files under ``<vault>/TARN/Mistakes/``
   and ``<vault>/TARN/Materials/`` using idempotent ``<!-- tarn:start -->`` ...
   ``<!-- tarn:end -->`` fence blocks. Hand-written user notes anywhere outside
   those fences are strictly preserved untouched.
2. Local Zotero database ingestion NEVER opens the live ``zotero.sqlite`` directly
   for writing or holds locks on it: it copies ``zotero.sqlite`` to a temporary
   snapshot first and opens it with ``mode=ro``.
3. Standard ``.bib`` text parsing works with zero third-party packages.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile
from typing import Any
from urllib.parse import urlsplit

import yaml

from deeptutor.services.storage.sqlite_conn import open_sqlite

from .exporter import ExportScope, load_export_rows

logger = logging.getLogger(__name__)

TARN_FENCE_START = "<!-- tarn:start -->"
TARN_FENCE_END = "<!-- tarn:end -->"
# BUG-39: Raise default bibliography import batch size from 40 -> 500 (with 2000 hard cap)
# and expose explicit truncation metadata (`total_count`, `truncated`) whenever a caller cap hits.
MAX_BIB_IMPORT_ITEMS = 500
MAX_BIB_IMPORT_HARD_CAP = 2000


_DOI_RE = re.compile(r"(10\.\d{4,9}/[-._;()/:<>+#A-Za-z0-9]+)")
_DOI_LINEWRAP_RE = re.compile(
    r"(10\.\d{4,9}/[-._;()/:<>+#A-Za-z0-9]{0,80}(?:[-/_]|\.(?=[ \t]*[\r\n]+[ \t]*\d)))"
    r"[ \t]*[\r\n]+[ \t]*"
    r"(?!(?:January|February|March|April|May|June|July|August|September|October|November|December|"
    r"Editor|Editors|Published|Received|Accepted|Citation|Copyright|References|PMID|PMCID)\b)"
    r"([A-Za-z0-9][-._;()/:<>+#A-Za-z0-9]{1,80})"
)


def _normalize_doi(raw: str) -> str:
    """Normalize a raw DOI/doi.org URL while preserving balanced classic `<...>`/`(...)` segments."""
    s = str(raw or "").strip()
    if not s:
        return ""
    s = re.sub(r"^doi\s*[:：]\s*", "", s, flags=re.IGNORECASE).strip()
    if "://" in s:
        parsed = urlsplit(s)
        if parsed.hostname and parsed.hostname.casefold() in {"doi.org", "dx.doi.org"}:
            s = parsed.path.lstrip("/")
    s = _DOI_LINEWRAP_RE.sub(r"\1\2", s)
    m = _DOI_RE.search(s)
    if not m:
        return ""
    doi = m.group(1)
    while doi and doi[-1] in ".,;]}":
        doi = doi[:-1]
    while doi.endswith(")") and doi.count(")") > doi.count("("):
        doi = doi[:-1]
    while doi.endswith(">") and doi.count(">") > doi.count("<"):
        doi = doi[:-1]
    return doi.rstrip(".,;")


def _safe_slug(label: str, fallback: str = "notes") -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", (label or "").strip())
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    if not cleaned:
        return fallback
    if len(cleaned) <= 72:
        return cleaned
    # Append deterministic short hash so two long titles sharing a 72-char prefix never collide/overwrite.
    digest = hashlib.sha1(cleaned.encode("utf-8"), usedforsecurity=False).hexdigest()[:8]
    prefix = cleaned[:63].rstrip(" ._") or fallback
    return f"{prefix}-{digest}"


def _render_yaml_frontmatter(fields: dict[str, Any]) -> str:
    """Serialize Obsidian YAML frontmatter via ``yaml.safe_dump`` (immune to YAML injection)."""
    dumped = yaml.safe_dump(
        fields,
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
        width=1000,
    ).strip()
    return f"---\n{dumped}\n---"


def _atomic_write_text(target: Path, content: str) -> None:
    """Write UTF-8 text atomically via sibling temp file + ``os.replace``."""
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
            fh.flush()
            try:
                os.fsync(fh.fileno())
            except OSError:
                pass
        os.replace(tmp_path, target)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _format_wiki_kc(kc_tag: str) -> str:
    clean = (kc_tag or "").strip()
    if not clean:
        return ""
    return f"[[{clean}]]"


def _merge_fenced_markdown(existing_text: str | None, *, frontmatter: str, body: str) -> str:
    """Idempotently replace only ``<!-- tarn:start --> ... <!-- tarn:end -->``.

    If the file does not exist yet, writes YAML frontmatter + fenced TARN block.
    If the file exists with markers, replaces strictly the fenced interior.
    If the file exists without markers, appends the fenced block without touching
    a single character of the user's pre-existing note.
    """
    fenced_block = f"{TARN_FENCE_START}\n{body.strip()}\n{TARN_FENCE_END}"
    if existing_text is None:
        return f"{frontmatter.strip()}\n\n{fenced_block}\n"

    start_idx = existing_text.find(TARN_FENCE_START)
    end_idx = existing_text.find(TARN_FENCE_END)
    if start_idx != -1 and end_idx != -1 and end_idx > start_idx:
        before = existing_text[:start_idx]
        after = existing_text[end_idx + len(TARN_FENCE_END) :]
        return f"{before}{fenced_block}{after}"

    sep = "\n\n" if existing_text.endswith("\n") else "\n\n"
    return f"{existing_text.rstrip()}{sep}{fenced_block}\n"


def list_configured_obsidian_vaults() -> list[dict[str, Any]]:
    """Discover already-registered Obsidian Vault knowledge bases in TARN."""
    vaults: list[dict[str, Any]] = []
    try:
        from deeptutor.multi_user.knowledge_access import current_kb_manager

        mgr = current_kb_manager()
        kbs = (mgr.config or {}).get("knowledge_bases") or {}
        for name, entry in kbs.items():
            if not isinstance(entry, dict) or entry.get("type") != "obsidian":
                continue
            vpath = str(entry.get("vault_path") or "").strip()
            if not vpath:
                continue
            p = Path(vpath).expanduser()
            vaults.append(
                {
                    "name": str(name),
                    "vault_path": str(p),
                    "exists": p.is_dir(),
                }
            )
    except Exception as exc:  # noqa: BLE001
        logger.debug("Obsidian vault discovery skipped: %s", exc)
    return vaults


def _write_owned_note(
    directory: Path, label: str, identity: dict[str, str], fields: dict[str, Any],
    body: str, warnings: list[str],
) -> Path | None:
    # Hash the unescaped identity, not the filesystem slug or the mutable title.
    canonical = json.dumps(identity, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    slug = _safe_slug(label, fallback="lucern")
    owner = {"source": "Lucern", "lucern_source_id": digest, **identity}
    frontmatter = _render_yaml_frontmatter({**owner, **fields})
    for attempt in range(100):
        suffix = f"-{attempt}" if attempt else ""
        path = directory / f"{slug}-{digest[:12]}{suffix}.md"
        existing = None
        if path.is_symlink() or not path.resolve().is_relative_to(directory):
            warnings.append(f"Skipped linked destination {path.name}. Trying another name.")
            continue
        if path.exists():
            try:
                existing = path.read_text(encoding="utf-8")
                header, sep, _ = existing.partition("\n---\n")
                data = yaml.safe_load(header[4:]) if sep and header.startswith("---\n") else None
            except (OSError, UnicodeError, yaml.YAMLError):
                data = None
            if not (
                isinstance(data, dict)
                and all(data.get(k) == v for k, v in owner.items())
                and existing.count(TARN_FENCE_START) == existing.count(TARN_FENCE_END) == 1
                and existing.index(TARN_FENCE_START) < existing.index(TARN_FENCE_END)
            ):
                warnings.append(f"Preserved unrelated or damaged note {path.name}. Trying another name.")
                continue
        merged = _merge_fenced_markdown(existing, frontmatter=frontmatter, body=body)
        if existing != merged:
            _atomic_write_text(path, merged)
        return path
    warnings.append(f"No free destination for {slug}.")
    return None


def _validate_vault_dir(vault_path: str) -> Path:
    from deeptutor.services.rag.linked_kb import assert_path_allowed

    raw = (vault_path or "").strip()
    if not raw:
        raise ValueError("Please provide an Obsidian Vault directory path.")
    return assert_path_allowed(raw)


def sync_to_obsidian_vault(
    db_path: Path,
    *,
    vault_path: str,
    scope: ExportScope = "mistakes",
    entry_ids: list[int] | None = None,
    material_id: str = "",
    kc_tag: str = "",
    include_materials: bool = True,
    reading_store: Any | None = None,
    catalog: Any | None = None,
    limit: int = 200,
) -> dict[str, Any]:
    """Safely sync Lucern mistakes & reading highlights into ``<vault>/Lucern/``."""
    vault = _validate_vault_dir(vault_path)
    tarn_root = (vault / "Lucern").resolve()
    if not tarn_root.is_relative_to(vault) or tarn_root == vault:
        raise ValueError("Resolved Lucern folder escapes vault boundary.")

    mistakes_dir = tarn_root / "Mistakes"
    materials_dir = tarn_root / "Materials"
    mistakes_dir.mkdir(parents=True, exist_ok=True)
    mistakes_resolved = mistakes_dir.resolve()
    if not mistakes_resolved.is_relative_to(vault):
        raise ValueError("Resolved Mistakes folder escapes vault boundary.")

    now_iso = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    written_files: dict[str, None] = {}
    warnings: list[str] = []
    skipped: list[dict[str, str]] = []
    mistakes_synced = 0

    rows = load_export_rows(
        db_path,
        scope=scope,
        entry_ids=entry_ids,
        material_id=material_id,
        kc_tag=kc_tag,
        limit=limit,
    )

    # Group practice items by primary KC or material so Obsidian graph stays structured
    groups: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        key = (row.get("kc_tag") or "").strip() or (row.get("citation") or "").strip() or f"Lucern-{scope}"
        groups.setdefault(key, []).append(row)

    for group_key, items in groups.items():
        kc_links = sorted({_format_wiki_kc(it.get("kc_tag") or "") for it in items if it.get("kc_tag")})
        tags_list = ["lucern/mistakes"]
        if kc_tag:
            tags_list.append(f"lucern/kc/{_safe_slug(kc_tag, 'kc')}")
        body_lines: list[str] = [f"# Lucern 错题与复盘 · {group_key}", ""]
        if kc_links:
            body_lines.append(f"> 关联知识点：{' '.join(kc_links)}")
            body_lines.append("")

        for idx, item in enumerate(items, 1):
            cite = item.get("citation") or ""
            kc_wiki = _format_wiki_kc(item.get("kc_tag") or "")
            meta_bits = [bit for bit in (cite, kc_wiki) if bit]
            meta_suffix = f" ({' · '.join(meta_bits)})" if meta_bits else ""
            body_lines.append(f"## Q{idx}{meta_suffix}")
            body_lines.append("")
            body_lines.append(item["question"])
            opts = item.get("options") or {}
            if opts:
                body_lines.append("")
                for k, v in opts.items():
                    body_lines.append(f"- **{k}.** {v}")
            body_lines.append("")
            body_lines.append("> [!success]- 参考答案与解析")
            body_lines.append(f"> **答案**：{item.get('correct_answer') or '（待补充）'}")
            if item.get("explanation"):
                for exp_line in str(item["explanation"]).splitlines():
                    body_lines.append(f"> {exp_line}")
            body_lines.append("")

        group_owner = {"scope": str(scope), "topic": group_key}
        if material_id:
            group_owner["material_id"] = material_id
        target_path = _write_owned_note(
            mistakes_resolved, group_key, group_owner,
            {"synced_at": now_iso, "question_count": len(items), "tags": tags_list},
            "\n".join(body_lines), warnings,
        )
        if target_path is None:
            skipped.append({"topic": group_key, "reason": "destination_conflict"})
            continue
        mistakes_synced += len(items)
        written_files[target_path.relative_to(vault).as_posix()] = None

    materials_synced = 0
    if include_materials and reading_store is not None:
        materials_dir.mkdir(parents=True, exist_ok=True)
        materials_resolved = materials_dir.resolve()
        if not materials_resolved.is_relative_to(vault):
            raise ValueError("Resolved Materials folder escapes vault boundary.")
        try:
            mats = reading_store.list_materials()
        except Exception:  # noqa: BLE001
            skipped.append({"material_id": material_id, "reason": "list_materials_failed"})
            mats = []
        selected = {}
        for manifest in mats:
            mid = str(manifest.material_id)
            if material_id and mid != material_id:
                continue
            if mid in selected:
                skipped.append({"material_id": mid, "reason": "duplicate_material"})
                continue
            selected[mid] = manifest
        if material_id and not selected and not any(
            item["reason"] == "list_materials_failed" for item in skipped
        ):
            skipped.append({"material_id": material_id, "reason": "not_found"})
        for index, (mid, manifest) in enumerate(selected.items()):
            if index >= 50:
                skipped.append({"material_id": mid, "reason": "material_limit"})
                continue
            try:
                annotations = reading_store.annotations(mid)
            except Exception:  # noqa: BLE001
                skipped.append({"material_id": mid, "reason": "annotations_failed"})
                continue
            if not annotations:
                skipped.append({"material_id": mid, "reason": "no_annotations"})
                continue
            mat_title = manifest.title or manifest.filename
            lines = [f"# {mat_title}", ""]
            for ann in annotations:
                loc = getattr(ann, "locator", 1)
                quote = (getattr(ann, "quote", "") or "").strip()
                note = (getattr(ann, "note", "") or "").strip()
                lines.append(f"### p.{loc}")
                if quote:
                    lines.append(f"> {quote}")
                if note:
                    lines.append(f"\n{note}")
                lines.append("")
            target_path = _write_owned_note(
                materials_resolved, mat_title, {"material_id": mid},
                {"title": str(mat_title), "synced_at": now_iso, "tags": ["lucern/materials"]},
                "\n".join(lines), warnings,
            )
            if target_path is None:
                skipped.append({"material_id": mid, "reason": "destination_conflict"})
                continue
            written_files[target_path.relative_to(vault).as_posix()] = None
            materials_synced += 1

    return {
        "vault_path": str(vault),
        "tarn_folder": str(tarn_root),
        "written_files": list(written_files),
        "files_count": len(written_files),
        "skipped": skipped,
        "warnings": warnings,
        "mistakes_count": mistakes_synced,
        "materials_count": materials_synced,
    }


def _is_escaped(text: str, idx: int) -> bool:
    """Return True iff `text[idx]` is preceded by an odd number of backslashes."""
    bs = 0
    j = idx - 1
    while j >= 0 and text[j] == "\\":
        bs += 1
        j -= 1
    return (bs % 2) == 1


def _eval_bibtex_value_expr(
    fields_str: str,
    start: int,
    macros: dict[str, str],
) -> tuple[str, int]:
    """Parse one BibTeX field value expression (supporting `{...}`, `"..."`, bare `@string`
    macros, and `#` concatenation) and return ``(evaluated_value, next_index)``."""
    flen = len(fields_str)
    parts: list[str] = []
    pos = start
    while pos < flen:
        while pos < flen and fields_str[pos] in " \t\r\n":
            pos += 1
        if pos >= flen or fields_str[pos] in ",})":
            break
        ch = fields_str[pos]
        if ch == "{":
            d = 0
            k = pos
            while k < flen:
                if not _is_escaped(fields_str, k):
                    if fields_str[k] == "{":
                        d += 1
                    elif fields_str[k] == "}":
                        d -= 1
                        if d == 0:
                            break
                k += 1
            parts.append(fields_str[pos + 1 : k])
            pos = k + 1
        elif ch == '"':
            k = pos + 1
            brace_d = 0
            while k < flen:
                c = fields_str[k]
                if not _is_escaped(fields_str, k):
                    if c == "{":
                        brace_d += 1
                    elif c == "}" and brace_d > 0:
                        brace_d -= 1
                    elif c == '"' and brace_d == 0:
                        break
                k += 1
            parts.append(fields_str[pos + 1 : k])
            pos = k + 1
        else:
            k = pos
            while k < flen and fields_str[k] not in ",#\r\n}) \t":
                k += 1
            tok = fields_str[pos:k].strip()
            if tok:
                parts.append(macros.get(tok.lower(), tok))
            pos = k
        while pos < flen and fields_str[pos] in " \t\r\n":
            pos += 1
        if pos < flen and fields_str[pos] == "#":
            pos += 1
            continue
        break
    raw_val = "".join(parts)
    cleaned_val = re.sub(r"\s+", " ", raw_val.replace("{", "").replace("}", "")).strip()
    return cleaned_val, pos


def _parse_bibtex_entries_internal(
    bib_text: str,
    *,
    limit: int | None = None,
) -> tuple[list[dict[str, Any]], int, bool, list[dict[str, str]]]:
    """Zero-dependency BibTeX parser returning ``(entries, total_count, truncated, skipped)``.

    Codex v19 #06 + #07:
    - Supports BOTH `{...}` and `(...)` top-level entry delimiters (matching `bibtex_converter.py`).
    - Maintains a case-insensitive `@string` macro symbol table and evaluates `#` concatenations
      so journal macros like `jmlr`, `icml`, `siam` expand to full venue names instead of literals.
    - Reports skipped malformed entries explicitly instead of silently dropping them.
    """
    text = (bib_text or "").strip()
    if not text:
        return [], 0, False, []

    eff_limit = (
        MAX_BIB_IMPORT_HARD_CAP
        if limit is None
        else max(1, min(int(limit), MAX_BIB_IMPORT_HARD_CAP))
    )
    entries: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    macros: dict[str, str] = {}
    total_count = 0
    pos = 0
    n = len(text)
    entry_start_re = re.compile(r"@([A-Za-z][A-Za-z0-9_+.-]*)\s*([({])")
    close_for = {"{": "}", "(": ")"}

    while pos < n:
        # BUG-35: Skip whitespace and `%` comment lines between entries so `@word`
        # inside comments never pollutes the next entry's entry_type.
        while pos < n:
            ch = text[pos]
            if ch in " \t\r\n":
                pos += 1
            elif ch == "%":
                nl = text.find("\n", pos)
                pos = n if nl == -1 else nl + 1
            else:
                break
        if pos >= n:
            break
        m_start = entry_start_re.match(text, pos)
        if not m_start:
            # Advance past non-entry line/token until next newline or `@`
            nl = text.find("\n", pos)
            next_at = text.find("@", pos + 1)
            next_pct = text.find("%", pos + 1)
            candidates = [idx for idx in (nl + 1 if nl != -1 else n, next_at, next_pct) if idx != -1]
            pos = min(candidates) if candidates else n
            continue
        entry_type = m_start.group(1).strip().lower()
        open_delim = m_start.group(2)
        close_delim = close_for[open_delim]
        body_start = m_start.end()

        # Walk balanced delimiters (respecting inner `{...}`, `"..."` strings, and escaped
        # characters like LaTeX umlauts `M{\"u}ller` / `Schr{\"o}dinger`).
        # BUG-43: A `"` ONLY opens a quoted field value at the top level of an entry
        # (`outer_depth == 1` for `{...}` entries; `brace_depth == 0` for `(...)` entries)
        # and NEVER when backslash-escaped (`\"`) or inside nested braces.
        end = body_start
        outer_depth = 1
        brace_depth = 0
        in_quote = False
        while end < n and outer_depth > 0:
            ch = text[end]
            escaped = _is_escaped(text, end)
            if in_quote:
                if not escaped:
                    if ch == "{":
                        brace_depth += 1
                    elif ch == "}" and brace_depth > 0:
                        brace_depth -= 1
                    elif ch == '"' and brace_depth == 0:
                        in_quote = False
            elif not escaped:
                at_top_level = (outer_depth == 1) if open_delim == "{" else (brace_depth == 0)
                if ch == '"' and at_top_level:
                    in_quote = True
                    brace_depth = 0
                elif open_delim == "{":
                    if ch == "{":
                        outer_depth += 1
                    elif ch == "}":
                        outer_depth -= 1
                else:
                    # Top-level `(...)` entry: braces protect any `(` / `)` inside values
                    if ch == "{":
                        brace_depth += 1
                    elif ch == "}" and brace_depth > 0:
                        brace_depth -= 1
                    elif brace_depth == 0:
                        if ch == "(":
                            outer_depth += 1
                        elif ch == ")":
                            outer_depth -= 1
            if outer_depth == 0:
                break
            end += 1
        if outer_depth != 0:
            skipped.append({"entry_type": entry_type, "reason": "unterminated_entry"})
            break
        raw_body = text[body_start:end].strip()
        pos = end + 1

        if entry_type == "string":
            eq = raw_body.find("=")
            if eq != -1:
                m_key = raw_body[:eq].strip().lower()
                if m_key:
                    m_val, _ = _eval_bibtex_value_expr(raw_body, eq + 1, macros)
                    macros[m_key] = m_val
            continue
        if entry_type in {"comment", "preamble"} or not raw_body:
            continue

        comma = raw_body.find(",")
        if comma == -1:
            skipped.append({"entry_type": entry_type, "reason": "missing_citekey_comma"})
            continue
        total_count += 1
        if len(entries) >= eff_limit:
            continue
        citekey = raw_body[:comma].strip()
        fields_str = raw_body[comma + 1 :]

        fields: dict[str, str] = {}
        i = 0
        flen = len(fields_str)
        while i < flen:
            while i < flen and fields_str[i] in " \t\r\n,":
                i += 1
            if i >= flen:
                break
            eq = fields_str.find("=", i)
            if eq == -1:
                break
            key = fields_str[i:eq].strip().lower()
            cleaned_val, next_i = _eval_bibtex_value_expr(fields_str, eq + 1, macros)
            i = next_i
            if key:
                fields[key] = cleaned_val

        # Extract local PDF path from Zotero/JabRef `file` field (`desc:path:mime;...`)
        pdf_path = ""
        raw_file = fields.get("file") or ""
        if raw_file:
            for part in raw_file.split(";"):
                segs = part.split(":")
                candidates = [part.strip()]
                if len(segs) >= 2:
                    # Handle Windows drive letters like `C:\...` inside `desc:C\:/foo.pdf:application/pdf`
                    joined = ":".join(segs[1:-1]) if len(segs) >= 3 and "/" in segs[-1] else ":".join(segs[1:])
                    candidates.insert(0, joined.replace(r"\:", ":").strip())
                for cand in candidates:
                    if cand.lower().endswith(".pdf"):
                        pdf_path = cand
                        break
                if pdf_path:
                    break

        title = fields.get("title") or citekey
        # BUG-02: Preserve BibTeX `eprint` / `archivePrefix` / arXiv URL & normalize DOI
        eprint = (fields.get("eprint") or "").strip()
        archive_prefix = (fields.get("archiveprefix") or fields.get("eprinttype") or "").strip()
        url_val = fields.get("url") or ""
        inferred_arxiv = ""
        if eprint and (
            archive_prefix.lower() == "arxiv"
            or re.fullmatch(r"(?:\d{4}\.\d{4,5}|[A-Za-z][A-Za-z.-]+/\d{7})(?:v\d+)?", eprint)
        ):
            inferred_arxiv = eprint
        elif url_val and "arxiv.org" in url_val.lower():
            m_ax = re.search(r"arxiv\.org/(?:abs|pdf|html)/([^\s?#]+)", url_val, re.I)
            if m_ax:
                inferred_arxiv = m_ax.group(1).removesuffix(".pdf").rstrip("/")
        raw_year = fields.get("year") or ""
        yr_m = re.search(r"\b((?:19|20)\d{2})\b", raw_year)
        entries.append(
            {
                "citekey": citekey,
                "entry_type": entry_type,
                "title": title,
                "author": fields.get("author") or fields.get("editor") or "",
                "year": yr_m.group(1) if yr_m else raw_year,
                "venue": fields.get("journal") or fields.get("booktitle") or fields.get("publisher") or "",
                "doi": fields.get("doi") or "",
                "arxiv_id": inferred_arxiv,
                "eprint": eprint,
                "archive_prefix": archive_prefix,
                "url": url_val,
                "abstract": fields.get("abstract") or "",
                "pdf_path": pdf_path,
            }
        )
    return entries, total_count, total_count > len(entries), skipped


def parse_bibtex_entries_with_meta(
    bib_text: str,
    *,
    limit: int | None = None,
) -> dict[str, Any]:
    """BUG-39 + Codex v19 #06/#07: Parse BibTeX entries with truncation & skipped-entry metadata."""
    entries, total_count, truncated, skipped = _parse_bibtex_entries_internal(bib_text, limit=limit)
    return {
        "entries": entries,
        "returned_count": len(entries),
        "total_count": total_count,
        "truncated": truncated,
        "skipped_count": len(skipped),
        "skipped_reasons": skipped,
        "limit": limit if limit is not None else MAX_BIB_IMPORT_HARD_CAP,
    }


def parse_bibtex_entries(bib_text: str, *, limit: int | None = None) -> list[dict[str, Any]]:
    """Zero-dependency BibTeX parser extracting metadata + attached PDF paths (no silent 40-item cap)."""
    entries, _total, _trunc, _skipped = _parse_bibtex_entries_internal(bib_text, limit=limit)
    return entries


_TARN_FENCE_BLOCK_RE = re.compile(
    r"<!--\s*(?:tarn|lucern)(?::(?:compiled|user))?:start\b[^>]*-->.*?<!--\s*(?:tarn|lucern)(?::(?:compiled|user))?:end\s*-->",
    re.DOTALL | re.IGNORECASE,
)


def _without_code_fences(markdown: str) -> str:
    output = []
    active = ""
    for line in markdown.splitlines():
        marker = re.match(r"^ {0,3}(\x60{3,}|~{3,})(.*)$", line)
        if active:
            if marker and marker[1].startswith(active) and not marker[2].strip():
                active = ""
        elif marker:
            active = marker[1]
            output.append("")
        else:
            output.append(line)
    return "\n".join(output)


_HIGHLIGHT_RE = re.compile(r"==([^=\n]{2,120})==")
_INLINE_QA_RE = re.compile(r"^([^\n]{4,280}?)\s+::\s+([^\n]{1,400})$")


def parse_obsidian_markdown_cards(
    md_text: str,
    *,
    rel_path: str = "",
    include_highlights: bool = False,
) -> list[dict[str, Any]]:
    """Extract flashcards from an Obsidian note while preventing TARN write-back loops.

    Supported syntaxes:
    1. Single-line ``Question :: Answer``
    2. ``#card`` blocks (heading or question line containing ``#card``, followed by answer lines)
    3. ``==highlighted phrase==`` -> Cloze card (when ``include_highlights=True``)
    """
    cleaned = _TARN_FENCE_BLOCK_RE.sub("", md_text or "")
    from deeptutor.utils.text_material import clean_markdown

    cleaned = _without_code_fences(clean_markdown(cleaned))
    cards: list[dict[str, Any]] = []
    lines = cleaned.splitlines()
    i = 0
    n = len(lines)

    while i < n:
        raw_line = lines[i]
        line = raw_line.strip()
        syntax_line = re.sub(
            r"(\x60+).*?\1|\$\$[^$]*\$\$|(?<!\\)\$[^$\n]+\$", lambda m: " " * len(m[0]), line
        )
        if not line:
            i += 1
            continue

        # Syntax 2: `#card` block
        if re.search(r"(?:^|\s)#card(?:\b|/)", syntax_line, re.IGNORECASE):
            q_text = re.sub(r"^#{1,6}\s+", "", line)
            q_text = re.sub(r"(?:^|\s)#card(?:/[a-zA-Z0-9_-]+)?", "", q_text, flags=re.IGNORECASE).strip()
            ans_lines: list[str] = []
            j = i + 1
            while j < n:
                nxt = lines[j].strip()
                if not nxt:
                    if ans_lines:
                        break
                    j += 1
                    continue
                if nxt.startswith("#") or nxt == "---" or re.search(r"(?:^|\s)#card(?:\b|/)", nxt, re.IGNORECASE):
                    break
                ans_lines.append(nxt)
                j += 1
            ans_text = "\n".join(ans_lines).strip()
            if q_text and ans_text:
                cards.append(
                    {
                        "syntax": "card_block",
                        "question": q_text,
                        "correct_answer": ans_text,
                        "question_type": "short_answer",
                        "explanation": f"Imported from Obsidian ({rel_path})" if rel_path else "",
                    }
                )
            i = j
            continue

        # Syntax 1: Single-line `Q :: A`
        if not line.startswith("#") and not line.startswith("|") and "://" not in line:
            m_qa = _INLINE_QA_RE.match(syntax_line)
            if m_qa:
                q_part = re.sub(r"^[-*+]\s+", "", line[: m_qa.end(1)]).strip()
                a_part = line[m_qa.start(2) :].strip()
                if (
                    len(q_part) >= 3
                    and a_part
                    and not q_part.endswith(":")
                    and not re.fullmatch(r"[\w.-]+", q_part)
                ):
                    cards.append(
                        {
                            "syntax": "qa",
                            "question": q_part,
                            "correct_answer": a_part,
                            "question_type": "short_answer",
                            "explanation": f"Imported from Obsidian ({rel_path})" if rel_path else "",
                        }
                    )
                    i += 1
                    continue

        # Syntax 3: `==highlight==` Cloze card
        if include_highlights and "==" in syntax_line and not line.startswith("#"):
            plain_line = re.sub(r"^[-*+>\s]+", "", line).strip()
            matches = list(_HIGHLIGHT_RE.finditer(plain_line))
            for m_hl in matches[:2]:
                target_phrase = m_hl.group(1).strip()
                if len(target_phrase) < 2:
                    continue
                # Strip all `==` markers from context while blanking this highlight
                before = plain_line[: m_hl.start()].replace("==", "")
                after = plain_line[m_hl.end() :].replace("==", "")
                cloze_q = f"{before}_____{after}".strip()
                if len(cloze_q) >= 8:
                    cards.append(
                        {
                            "syntax": "cloze",
                            "question": cloze_q,
                            "correct_answer": target_phrase,
                            "question_type": "fill_blank",
                            "explanation": plain_line.replace("==", ""),
                        }
                    )

        i += 1

    return cards


def _scan_obsidian_vault_cards(
    db_path: Path,
    vault_path: str,
    *,
    subfolder: str = "",
    include_highlights: bool = False,
    limit: int = 100,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    vault = _validate_vault_dir(vault_path)

    scan_root = vault
    clean_sub = (subfolder or "").strip().strip("/\\")
    if clean_sub:
        candidate = (vault / clean_sub).resolve()
        if not candidate.is_relative_to(vault):
            raise ValueError("Subfolder must stay inside the selected Obsidian vault.")
        if not candidate.exists() or not candidate.is_dir():
            raise ValueError(f"Subfolder does not exist inside vault: {clean_sub}")
        scan_root = candidate

    capped = max(1, min(int(limit), 300))
    skip_dirs = {"lucern", "tarn", ".obsidian", ".trash", ".git", "node_modules"}

    existing_qids: set[str] = set()
    if db_path.exists():
        with open_sqlite(db_path, timeout=10) as conn:
            has_entries = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
            ).fetchone()
            if has_entries:
                for row in conn.execute(
                    "SELECT question_id FROM notebook_entries WHERE question_id LIKE 'obs_%'"
                ).fetchall():
                    if row[0]:
                        existing_qids.add(str(row[0]))

    files_scanned = 0
    skipped_duplicates = 0
    syntax_counts = {"qa": 0, "card_block": 0, "cloze": 0}
    seen_batch: set[str] = set()
    to_upsert: list[dict[str, Any]] = []

    for md_file in sorted(scan_root.rglob("*.md")):
        if len(to_upsert) >= capped:
            break
        try:
            resolved_md = md_file.resolve()
            if not resolved_md.is_relative_to(vault):
                continue
            rel_parts = resolved_md.relative_to(vault).parts
        except (OSError, ValueError):
            continue
        if any(part.lower() in skip_dirs for part in rel_parts[:-1]):
            continue
        if not resolved_md.is_file():
            continue
        try:
            raw_text = resolved_md.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        files_scanned += 1
        rel_posix = "/".join(rel_parts)
        kc_tag = resolved_md.stem[:80]
        parsed = parse_obsidian_markdown_cards(
            raw_text,
            rel_path=rel_posix,
            include_highlights=include_highlights,
        )
        for card in parsed:
            if len(to_upsert) >= capped:
                break
            digest = hashlib.sha256(
                f"{rel_posix}|{card['question']}|{card['correct_answer']}".encode("utf-8")
            ).hexdigest()[:16]
            qid = f"obs_{digest}"
            if qid in existing_qids or qid in seen_batch:
                skipped_duplicates += 1
                continue
            seen_batch.add(qid)
            syn = str(card.get("syntax") or "qa")
            if syn in syntax_counts:
                syntax_counts[syn] += 1
            to_upsert.append(
                {
                    "origin_type": "external_import",
                    "origin_ref": f"obsidian:{rel_posix}",
                    "question_id": qid,
                    "question": card["question"],
                    "question_type": card["question_type"],
                    "options": {},
                    "correct_answer": card["correct_answer"],
                    "explanation": card["explanation"],
                    "is_correct": False,
                    "result": "ungraded",
                    "source": "import",
                    "knowledge_point_id": kc_tag,
                }
            )

    summary = {
        "vault_path": str(vault),
        "subfolder": clean_sub,
        "files_scanned": files_scanned,
        "imported_count": len(to_upsert),
        "skipped_duplicates": skipped_duplicates,
        "syntax_counts": syntax_counts,
        "target_pool": "bank_paced_new",
    }
    return summary, to_upsert


async def import_from_obsidian_vault(
    db_path: Path,
    vault_path: str,
    *,
    subfolder: str = "",
    include_highlights: bool = False,
    preview_only: bool = False,
    limit: int = 100,
) -> dict[str, Any]:
    """R72 Batch 3.1: Reverse-import flashcards from user Obsidian notes into TARN New Pool.

    Strictly skips ``<vault>/TARN/`` and ``<!-- tarn:start/end -->`` fences so
    TARN write-backs never loop back as duplicate cards. Runs disk scanning off
    the event loop and enforces strict per-file symlink containment inside vault.
    """
    import asyncio
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    summary, to_upsert = await asyncio.to_thread(
        _scan_obsidian_vault_cards,
        db_path,
        vault_path,
        subfolder=subfolder,
        include_highlights=include_highlights,
        limit=limit,
    )
    if preview_only:
        return {
            **summary,
            "preview_only": True,
            "preview": [
                {
                    "question": card.get("question", ""),
                    "correct_answer": card.get("correct_answer", ""),
                }
                for card in to_upsert[:50]
            ],
        }
    if to_upsert:
        session_store = SQLiteSessionStore(db_path)
        await session_store.upsert_notebook_entries(None, to_upsert)
    return summary


def detect_local_zotero_databases(*, home_dir: Path | None = None) -> dict[str, Any]:
    """Auto-detect standard local Zotero SQLite databases (strictly read-only existence check)."""
    home = (home_dir or Path.home()).expanduser().resolve()
    probes = [
        home / "Zotero" / "zotero.sqlite",
        home / "Documents" / "Zotero" / "zotero.sqlite",
        home / "AppData" / "Roaming" / "Zotero" / "Zotero" / "Profiles",
        home / "Library" / "Application Support" / "Zotero" / "Profiles",
        home / ".zotero" / "zotero",
    ]
    found: list[str] = []
    seen: set[str] = set()

    def _add(p: Path) -> None:
        try:
            if p.is_file():
                resolved = str(p.resolve())
                if resolved not in seen:
                    seen.add(resolved)
                    found.append(resolved)
        except OSError:
            pass

    for probe in probes:
        if probe.name == "zotero.sqlite":
            _add(probe)
        elif probe.is_dir():
            try:
                for child in sorted(probe.iterdir()):
                    if child.is_dir():
                        _add(child / "zotero.sqlite")
            except OSError:
                pass

    return {
        "found": bool(found),
        "path": found[0] if found else "",
        "candidates": found,
    }


def _read_zotero_sqlite_snapshot_internal(
    sqlite_path: str | os.PathLike[str],
    *,
    collection_name: str = "",
    limit: int = MAX_BIB_IMPORT_ITEMS,
) -> tuple[list[dict[str, Any]], int, bool]:
    """Read local Zotero metadata & PDF paths via a safe read-only temp copy, returning
    ``(entries, total_available_count, truncated)``."""
    from deeptutor.services.rag.linked_kb import assert_file_path_allowed

    raw_src = Path(os.fspath(sqlite_path).strip() if sqlite_path else "").expanduser()
    if raw_src.is_dir():
        raw_src = raw_src / "zotero.sqlite"
    src = assert_file_path_allowed(str(raw_src))

    zotero_root = src.parent
    zotero_storage_root = (zotero_root / "storage").resolve()
    capped = max(1, min(int(limit), MAX_BIB_IMPORT_HARD_CAP))

    with tempfile.TemporaryDirectory(prefix="tarn-zotero-ro-") as tmpdir:
        snap = Path(tmpdir) / "zotero.sqlite"
        # WP-04: Prefer SQLite Online Backup API (read-only) so active Zotero WAL
        # transactions (`-wal` / `-shm`) are captured consistently without corrupt snapshots.
        backed_up = False
        try:
            src_uri = f"file:{src.as_posix()}?mode=ro"
            src_conn = sqlite3.connect(src_uri, uri=True, timeout=5)
            try:
                dst_conn = sqlite3.connect(str(snap), timeout=10)
                try:
                    src_conn.backup(dst_conn)
                    backed_up = True
                finally:
                    dst_conn.close()
            finally:
                src_conn.close()
        except sqlite3.Error:
            backed_up = False
        if not backed_up:
            shutil.copy2(src, snap)
            for sidecar in ("-wal", "-shm"):
                sc = Path(f"{src}{sidecar}")
                if sc.is_file():
                    try:
                        shutil.copy2(sc, Path(f"{snap}{sidecar}"))
                    except OSError:
                        pass
        uri = f"file:{snap.as_posix()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            tables = {
                r[0]
                for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            if not {"items", "itemData", "itemDataValues", "fields"}.issubset(tables):
                raise ValueError("Selected SQLite file does not look like a Zotero database.")

            filter_sql = ""
            params: list[Any] = []
            if collection_name.strip() and {"collections", "collectionItems"}.issubset(tables):
                filter_sql = """
                    AND i.itemID IN (
                        SELECT ci.itemID
                        FROM collectionItems ci
                        JOIN collections c ON c.collectionID = ci.collectionID
                        WHERE LOWER(c.collectionName) LIKE LOWER(?)
                    )
                """
                params.append(f"%{collection_name.strip()}%")

            has_deleted = "deletedItems" in tables
            deleted_clause = (
                "AND i.itemID NOT IN (SELECT itemID FROM deletedItems)" if has_deleted else ""
            )

            total_row = conn.execute(
                f"""
                SELECT COUNT(1)
                FROM items i
                WHERE i.itemTypeID NOT IN (
                    SELECT itemTypeID FROM itemTypes WHERE typeName IN ('attachment', 'note', 'annotation')
                )
                {deleted_clause}
                {filter_sql}
                """,
                params,
            ).fetchone()
            total_available = int(total_row[0] or 0) if total_row else 0

            item_cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(items)").fetchall()}
            order_clause = "i.dateModified DESC" if "dateModified" in item_cols else "i.itemID DESC"
            item_rows = conn.execute(
                # Only schema-selected order and filter clauses vary. The collection name is bound.
                f"""
                SELECT i.itemID, i.key
                FROM items i
                WHERE i.itemTypeID NOT IN (
                    SELECT itemTypeID FROM itemTypes WHERE typeName IN ('attachment', 'note', 'annotation')
                )
                {deleted_clause}
                {filter_sql}
                ORDER BY {order_clause}
                LIMIT ?
                """,  # nosec B608
                [*params, capped],
            ).fetchall()

            results: list[dict[str, Any]] = []
            for item_row in item_rows:
                item_id = int(item_row["itemID"])
                field_rows = conn.execute(
                    """
                    SELECT f.fieldName, v.value
                    FROM itemData d
                    JOIN fields f ON f.fieldID = d.fieldID
                    JOIN itemDataValues v ON v.valueID = d.valueID
                    WHERE d.itemID = ?
                    """,
                    (item_id,),
                ).fetchall()
                fmap = {str(r["fieldName"]): str(r["value"] or "") for r in field_rows}
                title = fmap.get("title", "").strip()
                if not title:
                    continue

                authors = ""
                authors_list: list[str] = []
                if {"itemCreators", "creators"}.issubset(tables):
                    c_rows = conn.execute(
                        """
                        SELECT c.firstName, c.lastName
                        FROM itemCreators ic
                        JOIN creators c ON c.creatorID = ic.creatorID
                        WHERE ic.itemID = ?
                        ORDER BY ic.orderIndex ASC
                        """,
                        (item_id,),
                    ).fetchall()
                    authors_list = [
                        full
                        for c in c_rows
                        for full in (
                            " ".join(
                                bit
                                for bit in (str(c["firstName"] or "").strip(), str(c["lastName"] or "").strip())
                                if bit
                            ),
                        )
                        if full
                    ]
                    authors = ", ".join(authors_list)

                pdf_path = ""
                if "itemAttachments" in tables:
                    att_rows = conn.execute(
                        """
                        SELECT ai.key AS attKey, ia.path, ia.contentType
                        FROM itemAttachments ia
                        JOIN items ai ON ai.itemID = ia.itemID
                        WHERE ia.parentItemID = ?
                        """,
                        (item_id,),
                    ).fetchall()
                    for att in att_rows:
                        raw_p = str(att["path"] or "").strip()
                        ctype = str(att["contentType"] or "").lower()
                        if not raw_p:
                            continue
                        if raw_p.startswith("storage:"):
                            fname = raw_p[len("storage:") :]
                            cand = (zotero_storage_root / str(att["attKey"]) / fname).resolve()
                            if (
                                cand.is_relative_to(zotero_storage_root)
                                and cand.is_file()
                                and (cand.suffix.lower() == ".pdf" or "pdf" in ctype)
                            ):
                                pdf_path = str(cand)
                                break
                        else:
                            try:
                                cand = assert_file_path_allowed(raw_p)
                            except ValueError:
                                continue
                            if cand.is_file() and (cand.suffix.lower() == ".pdf" or "pdf" in ctype):
                                pdf_path = str(cand)
                                break

                raw_date = str(fmap.get("date") or "")
                yr_match = re.search(r"\b((?:19|20)\d{2})\b", raw_date)
                zotero_year = yr_match.group(1) if yr_match else ""
                zotero_url = fmap.get("url") or ""
                zotero_extra = fmap.get("extra") or ""
                zotero_arxiv = ""
                for candidate_src in (zotero_extra, zotero_url, fmap.get("archiveID") or ""):
                    m_ax = re.search(
                        r"(?:arXiv\s*[:：]\s*|arxiv\.org/(?:abs|pdf|html)/)(\d{4}\.\d{4,5}(?:v\d+)?|[A-Za-z][A-Za-z.-]+/\d{7}(?:v\d+)?)",
                        candidate_src,
                        re.I,
                    )
                    if m_ax:
                        zotero_arxiv = m_ax.group(1)
                        break

                item_key = str(item_row["key"] or f"zotero_{item_id}")
                results.append(
                    {
                        "citekey": item_key,
                        "zotero_key": item_key,
                        "entry_type": "zotero",
                        "title": title,
                        "author": authors,
                        "authors": authors_list,
                        "year": zotero_year,
                        "venue": fmap.get("publicationTitle") or fmap.get("proceedingsTitle") or "",
                        "doi": fmap.get("DOI") or "",
                        "arxiv_id": zotero_arxiv,
                        "url": zotero_url,
                        "abstract": fmap.get("abstractNote") or "",
                        "pdf_path": pdf_path,
                    }
                )
            truncated = total_available > len(item_rows)
            return results, max(total_available, len(results)), truncated
        finally:
            conn.close()


def read_zotero_sqlite_snapshot_with_meta(
    sqlite_path: str | os.PathLike[str],
    *,
    collection_name: str = "",
    limit: int = MAX_BIB_IMPORT_ITEMS,
) -> dict[str, Any]:
    """BUG-39: Read local Zotero snapshot with explicit `total_count` and `truncated` metadata."""
    entries, total_count, truncated = _read_zotero_sqlite_snapshot_internal(
        sqlite_path, collection_name=collection_name, limit=limit
    )
    return {
        "entries": entries,
        "returned_count": len(entries),
        "total_count": total_count,
        "truncated": truncated,
        "limit": max(1, min(int(limit), MAX_BIB_IMPORT_HARD_CAP)),
    }


def read_zotero_sqlite_snapshot(
    sqlite_path: str | os.PathLike[str],
    *,
    collection_name: str = "",
    limit: int = MAX_BIB_IMPORT_ITEMS,
) -> list[dict[str, Any]]:
    """Read local Zotero metadata & PDF paths via a safe read-only temp copy (honors caller limit up to 2000)."""
    entries, _total, _trunc = _read_zotero_sqlite_snapshot_internal(
        sqlite_path, collection_name=collection_name, limit=limit
    )
    return entries


def import_bibliography_into_reading(
    *,
    reading_store: Any,
    catalog: Any,
    bib_text: str = "",
    zotero_sqlite_path: str | os.PathLike[str] = "",
    collection_title: str = "",
    zotero_collection_filter: str = "",
    limit: int = MAX_BIB_IMPORT_ITEMS,
    allow_local_pdf_ingest: bool | None = None,
) -> dict[str, Any]:
    """Import ``.bib`` entries or a local Zotero snapshot into a Reading Collection."""
    from deeptutor.services.rag.linked_kb import assert_file_path_allowed

    total_available_count = 0
    was_truncated = False
    skipped_count = 0
    skipped_reasons: list[dict[str, str]] = []
    zotero_path_str = os.fspath(zotero_sqlite_path).strip() if zotero_sqlite_path else ""
    if zotero_path_str:
        z_meta = read_zotero_sqlite_snapshot_with_meta(
            zotero_path_str,
            collection_name=zotero_collection_filter,
            limit=limit,
        )
        entries = z_meta["entries"]
        total_available_count = int(z_meta["total_count"])
        was_truncated = bool(z_meta["truncated"])
        default_col = (
            f"Zotero · {zotero_collection_filter.strip()}"
            if zotero_collection_filter.strip()
            else "Zotero 文献导入"
        )
        can_ingest_local_pdf = True if allow_local_pdf_ingest is None else bool(allow_local_pdf_ingest)
    elif bib_text.strip():
        b_meta = parse_bibtex_entries_with_meta(bib_text, limit=limit)
        entries = b_meta["entries"]
        total_available_count = int(b_meta["total_count"])
        was_truncated = bool(b_meta["truncated"])
        skipped_count = int(b_meta.get("skipped_count") or 0)
        skipped_reasons = list(b_meta.get("skipped_reasons") or [])
        default_col = "BibTeX 文献导入"
        # Plain pasted .bib text must NEVER arbitrarily ingest local server PDFs by default.
        can_ingest_local_pdf = False if allow_local_pdf_ingest is None else bool(allow_local_pdf_ingest)
    else:
        raise ValueError("Provide either BibTeX (.bib) content or a local zotero.sqlite path.")

    if not entries:
        raise ValueError("No valid bibliography entries were found to import.")

    imported_items: list[dict[str, Any]] = []
    material_ids: list[str] = []
    pdf_count = 0
    note_count = 0

    with tempfile.TemporaryDirectory(prefix="tarn-bib-import-") as tmpdir:
        tmp_root = Path(tmpdir)
        for idx, entry in enumerate(entries, 1):
            title = str(entry.get("title") or f"Reference {idx}").strip()
            # Codex v19 #08: Preserve structured author lists from Zotero SQLite verbatim (order & boundaries);
            # apply BibTeX ` and ` splitting ONLY to BibTeX string inputs.
            structured_authors = entry.get("authors")
            if isinstance(structured_authors, list) and structured_authors:
                author_list = [str(a).strip() for a in structured_authors if str(a).strip()][:12]
            else:
                raw_authors = str(entry.get("author") or "").strip()
                author_list = [
                    a.strip()
                    for a in re.split(r"\s+and\s+|;\s*", raw_authors, flags=re.IGNORECASE)
                    if a.strip()
                ][:12]
            yr_m = re.search(r"\b((?:19|20)\d{2})\b", str(entry.get("year") or ""))
            year_int = int(yr_m.group(1)) if yr_m else None
            clean_doi = _normalize_doi(str(entry.get("doi") or ""))
            clean_arxiv = str(entry.get("arxiv_id") or "").strip()
            paper_meta_payload: dict[str, Any] = {
                "title": title,
                "authors": author_list,
                "year": year_int,
                "venue": str(entry.get("venue") or "").strip(),
                "doi": clean_doi,
                "arxiv_id": clean_arxiv,
                "citekey": str(entry.get("citekey") or "").strip()[:64],
                "abstract": str(entry.get("abstract") or "").strip()[:4000],
                "pass_stage": 0,
                "verdict": "unread",
                "is_retracted": False,
                "integrity_status": "unverified",
            }
            pdf_candidate: Path | None = None
            if can_ingest_local_pdf and entry.get("pdf_path"):
                try:
                    cand = assert_file_path_allowed(str(entry["pdf_path"]))
                    if cand.suffix.lower() == ".pdf":
                        pdf_candidate = cand
                except ValueError:
                    pdf_candidate = None

            if pdf_candidate and pdf_candidate.is_file():
                manifest = reading_store.ingest(pdf_candidate, filename=pdf_candidate.name)
                manifest = reading_store.update_paper_meta(
                    manifest.material_id, paper_meta_payload, material_kind="paper"
                )
                catalog.register_manifest(manifest)
                try:
                    catalog.rename_material(manifest.material_id, title)
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Failed to rename imported material %s to %r: %s", manifest.material_id, title, exc)
                material_ids.append(manifest.material_id)
                pdf_count += 1
                imported_items.append(
                    {"title": title, "material_id": manifest.material_id, "kind": "pdf", "material_kind": "paper"}
                )
            else:
                md_lines = [f"# {title}", ""]
                if entry.get("author"):
                    md_lines.append(f"- **Authors**: {entry['author']}")
                if year_int:
                    md_lines.append(f"- **Year**: {year_int}")
                elif entry.get("year"):
                    md_lines.append(f"- **Year**: {entry['year']}")
                if entry.get("venue"):
                    md_lines.append(f"- **Venue**: {entry['venue']}")
                if clean_doi:
                    md_lines.append(f"- **DOI**: {clean_doi}")
                if clean_arxiv:
                    md_lines.append(f"- **arXiv**: {clean_arxiv}")
                if entry.get("url"):
                    md_lines.append(f"- **URL**: {entry['url']}")
                md_lines.append(f"- **Citation Key**: `{entry.get('citekey') or idx}`")
                md_lines.append("")
                if entry.get("abstract"):
                    md_lines.append("## Abstract")
                    md_lines.append("")
                    md_lines.append(str(entry["abstract"]))
                    md_lines.append("")
                slug = _safe_slug(title, fallback=f"ref_{idx}")
                md_path = tmp_root / f"{slug}.md"
                md_path.write_text("\n".join(md_lines), encoding="utf-8")
                manifest = reading_store.ingest(md_path, filename=md_path.name)
                # BUG-02: Mark reference notes as `material_kind="paper"` with structured paper_meta!
                manifest = reading_store.update_paper_meta(
                    manifest.material_id, paper_meta_payload, material_kind="paper"
                )
                catalog.register_manifest(manifest)
                try:
                    catalog.rename_material(manifest.material_id, title)
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Failed to rename imported material %s to %r: %s", manifest.material_id, title, exc)
                material_ids.append(manifest.material_id)
                note_count += 1
                imported_items.append(
                    {
                        "title": title,
                        "material_id": manifest.material_id,
                        "kind": "reference_note",
                        "material_kind": "paper",
                    }
                )

    final_col_title = collection_title.strip() or default_col
    workspace = catalog.create_workspace(final_col_title, material_ids)
    return {
        "collection_id": workspace.workspace_id,
        "collection_title": workspace.title,
        "imported_count": len(imported_items),
        "total_count": max(total_available_count, len(imported_items)),
        "skipped_count": skipped_count,
        "skipped_reasons": skipped_reasons,
        "truncated": was_truncated,
        "pdf_count": pdf_count,
        "note_count": note_count,
        "items": imported_items,
        "read_href": f"/learning/reading/{workspace.workspace_id}",
    }
