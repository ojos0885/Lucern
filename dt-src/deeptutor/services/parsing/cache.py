"""Content-addressed parse cache + canonical IR loader.

The cache is keyed by ``(source_hash, parser_signature)`` and shared across all
consumers (question extraction, RAG indexing). Re-parsing the same bytes with
the same engine config is a directory lookup; a different engine/version/knob
lands in a different signature dir and re-parses. Layout::

    parse_cache/<hash[:2]>/<source_hash>/<signature>/
        manifest.json              # atomically written last → completed
        <stem>.md
        <stem>_content_list.json   # optional (engines that emit structure)
        images/                    # optional

``load_ir`` turns such a dir back into ``(markdown, blocks, asset_dir)``,
mirroring the question extractor's loader but free of stdout side effects so
both it and the engines share one loader.
"""

from __future__ import annotations

from collections.abc import Sequence
from contextlib import contextmanager
from datetime import datetime, timezone
import errno
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import time
from typing import Any, Optional
from uuid import uuid4

from deeptutor.services.file_io import atomic_write_json

logger = logging.getLogger(__name__)

MANIFEST_FILENAME = "manifest.json"
_HASH_PREFIX = "sha256"
_READ_CHUNK = 1 << 20  # 1 MiB


def source_digest_from_path(path: Path) -> str:
    """Hash the *bytes* of ``path`` (not its name) so re-uploads of the same
    document under a random temp name still hit cache."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(_READ_CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def source_hash_from_path(path: Path) -> str:
    """The legacy cache directory key uses the first 16 hex characters."""
    return source_digest_from_path(path)[:16]


def signature_dir(cache_root: Path, source_hash: str, sig_hash: str) -> Path:
    return cache_root / source_hash[:2] / source_hash / sig_hash


@contextmanager
def entry_lock(entry: Path):
    """Keep another worker from quarantining an active parse of the same book."""
    from .progress import current_run

    entry.parent.mkdir(parents=True, exist_ok=True)
    # Keep the sibling file so waiters always lock the same inode. Closing the
    # handle releases the OS lock, including when the owning process exits.
    with entry.with_name(f".{entry.name}.lock").open("a+b") as handle:
        while True:
            try:
                if os.name == "nt":
                    import msvcrt

                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError as exc:
                if exc.errno not in {errno.EACCES, errno.EAGAIN, errno.EDEADLK}:
                    raise
                if run := current_run():
                    run.check()
                time.sleep(0.2)
        yield


def is_ready(workdir: Optional[Path]) -> bool:
    if workdir is None:
        return False
    try:
        manifest = json.loads((workdir / MANIFEST_FILENAME).read_text(encoding="utf-8"))
        return isinstance(manifest, dict) and bool(manifest.get("created_at"))
    except (OSError, ValueError):
        return False


_ENGINE_PRIORITY: dict[str, int] = {
    "mineru": 40,
    "docling": 30,
    "vision_ocr": 20,
    "rapidocr": 10,
    "markitdown": 5,
    "text_only": 1,
}
_HEX_RE = re.compile(r"^[0-9a-f]{16,64}$")


def _engine_priority(engine: Any) -> int:
    name = str(engine or "").strip().lower()
    if not name:
        return 0
    if name in _ENGINE_PRIORITY:
        return _ENGINE_PRIORITY[name]
    for prefix, rank in _ENGINE_PRIORITY.items():
        if name.startswith(prefix):
            return rank
    return 2


def read_manifest(workdir: Optional[Path]) -> dict[str, Any] | None:
    if workdir is None:
        return None
    try:
        manifest = json.loads((Path(workdir) / MANIFEST_FILENAME).read_text(encoding="utf-8"))
        if isinstance(manifest, dict) and bool(manifest.get("created_at")):
            return manifest
    except (OSError, ValueError):
        pass
    return None


def _has_non_empty_content(sig_dir: Path) -> bool:
    try:
        markdown, blocks, _ = load_ir(sig_dir)
        return bool(markdown.strip() or blocks)
    except (OSError, ValueError, UnicodeError):
        return False


def lookup(cache_root: Path, source_hash: str, sig_hash: str) -> Optional[Path]:
    """Return a ready cache dir for the key, or ``None`` on miss."""
    target = signature_dir(cache_root, source_hash, sig_hash)
    return target if is_ready(target) else None


def may_have_entry(doc_id: str) -> bool:
    """Cheap negative probe only. All reads still require lookup_best_ready."""
    from deeptutor.multi_user.paths import ADMIN_WORKSPACE_ROOT
    from deeptutor.services.path_service import get_account_parse_cache_root, get_path_service

    if not re.fullmatch("[0-9a-f]{16}", doc_id):
        return True
    roots = {
        get_path_service().get_parse_cache_root(),
        get_account_parse_cache_root(),
        ADMIN_WORKSPACE_ROOT / "parse_cache",
    }
    return any((root / doc_id[:2] / doc_id).is_dir() for root in roots)


def lookup_best_ready(
    source_digest: str,
    *,
    cache_roots: Sequence[Path] | None = None,
) -> Optional[Path]:
    """Scan workspace + global parse_cache roots and return the highest-fidelity ready dir.

    Validates ``manifest.json`` completeness, ``source_digest`` match, and
    non-empty parsed content, ranking ready candidates by engine priority:
    ``mineru > docling > vision_ocr > rapidocr``.
    """
    digest = str(source_digest or "").strip().lower()
    if not _HEX_RE.fullmatch(digest):
        return None
    source_hash = digest[:16]

    if cache_roots is None:
        from deeptutor.services.path_service import get_parse_cache_roots

        roots: Sequence[Path] = get_parse_cache_roots()
    else:
        roots = tuple(dict.fromkeys(Path(r).resolve() for r in cache_roots))

    best_score: tuple[int, int, str] | None = None
    best_dir: Path | None = None

    for root_idx, root in enumerate(roots):
        book_dir = Path(root) / source_hash[:2] / source_hash
        if not book_dir.is_dir():
            continue
        try:
            entries = sorted(book_dir.iterdir())
        except OSError:
            continue
        for sig_dir in entries:
            if not sig_dir.is_dir() or sig_dir.name.startswith("."):
                continue
            manifest = read_manifest(sig_dir)
            if manifest is None:
                continue
            manifest_hash = str(manifest.get("source_hash") or "").strip().lower()
            if manifest_hash and manifest_hash != source_hash:
                continue
            bound_digest = str(manifest.get("source_digest") or "").strip().lower()
            if bound_digest:
                if len(digest) == 64:
                    if bound_digest != digest:
                        continue
                elif not bound_digest.startswith(digest):
                    continue
            elif not manifest_hash or manifest_hash != source_hash:
                continue
            if not _has_non_empty_content(sig_dir):
                continue

            rank = _engine_priority(manifest.get("engine"))
            created_at = str(manifest.get("created_at") or "")
            score = (rank, -root_idx, created_at)
            if best_score is None or score > best_score:
                best_score = score
                best_dir = sig_dir

    return best_dir


def reserve(cache_root: Path, source_hash: str, sig_hash: str) -> Path:
    """Create (or reuse) the signature dir the engine writes its artifacts into.

    Incomplete attempts are retained beside the cache entry for diagnosis, but
    never reused as completed parser output (#1612).
    """
    target = signature_dir(cache_root, source_hash, sig_hash)
    if target.exists() and not is_ready(target):
        cleanup_failed(target)
        if target.exists():
            raise OSError(f"Could not retain incomplete parse output: {target}")
    target.mkdir(parents=True, exist_ok=True)
    return target


def write_manifest(workdir: Path, meta: dict[str, Any]) -> None:
    """Stamp the cache dir ready. Written last so a half-written dir never reads
    as a cache hit."""
    payload = {
        **meta,
        "created_at": datetime.now(timezone.utc).replace(tzinfo=None).isoformat() + "Z",
    }
    # Only sign bytes that passed the same validation as a warm read.
    if "content_mode" not in payload:
        load_ir(workdir, receipt=payload)
    files = list(workdir.rglob("*_content_list.json"))
    if payload["content_mode"] == "structured":
        if len(files) != 1 or source_digest_from_path(files[0]) != payload.get(
            "content_list_sha256"
        ):
            raise ValueError("Page content changed before cache publication.")
    elif files or "content_list_sha256" in payload:
        raise ValueError("Unexpected structure in a text-only cache entry.")
    atomic_write_json(workdir / MANIFEST_FILENAME, payload)


def cleanup_failed(workdir: Path) -> None:
    """Retain unfinished work outside the active signature directory."""
    try:
        if workdir.is_dir() and not is_ready(workdir):
            retained = workdir.with_name(f".{workdir.name}.failed-{uuid4().hex}")
            workdir.rename(retained)
            logger.warning("Retained incomplete parse output at %s", retained)
    except Exception as exc:  # pragma: no cover - best-effort
        logger.warning("Could not clean up failed parse dir %s: %s", workdir, exc)


def find_content_dir(workdir: Path) -> Path:
    """Locate the dir holding parsed markdown artifacts.

    Engines (MinerU especially) may nest output under ``auto/``/``hybrid_auto/``
    or a per-document subdir. Mirrors the question extractor's resolver.
    """
    candidate_dirs: list[Path] = []

    for preferred_name in ("auto", "hybrid_auto"):
        preferred = workdir / preferred_name
        if preferred.is_dir():
            candidate_dirs.append(preferred)

    for child in sorted(workdir.iterdir()) if workdir.is_dir() else []:
        if child.is_dir() and child not in candidate_dirs:
            candidate_dirs.append(child)

    structured = {artifact.parent for artifact in workdir.rglob("*_content_list.json")}
    nested = structured | {artifact.parent for artifact in workdir.rglob("*.md")}
    for artifact_dir in sorted(nested):
        if artifact_dir not in candidate_dirs:
            candidate_dirs.append(artifact_dir)

    for candidate in candidate_dirs:
        if any(candidate.glob("*.md")):
            return candidate

    if len(structured) == 1:
        return next(iter(structured))
    return candidate_dirs[0] if candidate_dirs else workdir


def _absolutize_img_paths(blocks: list[dict], content_dir: Path) -> list[dict]:
    """Anchor relative ``img_path`` entries at ``content_dir``.

    Engines (MinerU especially) emit ``img_path`` values like ``images/x.png``
    relative to the content-list file. Consumers such as LightRAG resolve
    them against their own working directory instead, so the images are never
    found (issue #624). The cached JSON stays relative — paths are rewritten
    only on load, keeping the cache dir relocatable.
    """
    for block in blocks:
        if not isinstance(block, dict):
            continue
        img_path = block.get("img_path")
        if not isinstance(img_path, str) or not img_path:
            continue
        p = Path(img_path)
        if p.is_absolute():
            continue
        if ".." in p.parts:
            logger.warning("Skipping traversal img_path in content_list: %s", img_path)
            continue
        block["img_path"] = str(content_dir / img_path)
    return blocks


def _read_blocks(path: Path, expected: str | None) -> tuple[list[dict], str]:
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if expected and digest != expected:
        raise ValueError("The cached page content list has changed.")
    items = json.loads(raw)
    if not isinstance(items, list):
        raise ValueError("Expected a list of page blocks.")
    blocks = [item for item in items if isinstance(item, dict) and item]
    if not any(
        any(
            isinstance(block.get(key), str) and block[key].strip()
            for key in ("text", "img_path", "table_body", "html", "latex", "content")
        )
        or isinstance(block.get("list_items"), list)
        and block["list_items"]
        for block in blocks
    ):
        raise ValueError("No usable page blocks.")
    return blocks, digest


def load_ir(
    workdir: Path,
    *,
    source_pdf: Path | None = None,
    receipt: dict[str, Any] | None = None,
) -> tuple[str, Optional[list[dict]], Optional[Path]]:
    """Read a cache entry. Only the parser holding the entry lock supplies a receipt."""
    content_dir = find_content_dir(workdir)
    root = workdir.resolve()
    md_files = sorted(content_dir.glob("*.md"))
    files = sorted(workdir.rglob("*_content_list.json"))
    if any(not path.resolve().is_relative_to(root) for path in md_files + files):
        raise ValueError("Parsed content outside the cache entry.")
    stamp = workdir / MANIFEST_FILENAME
    manifest = json.loads(stamp.read_bytes()) if stamp.is_file() else {}
    expected = manifest.get("content_list_sha256")
    md_bytes = md_files[0].read_bytes() if md_files else b""
    markdown = md_bytes.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    md_hash = hashlib.sha256(md_bytes).hexdigest()
    if manifest.get("markdown_sha256") and manifest["markdown_sha256"] != md_hash:
        raise ValueError("The cached Markdown has changed.")
    if expected and len(files) != 1:
        raise ValueError("The completed parse is missing its verified page content list.")
    if manifest.get("content_mode") == "text_only" and files:
        raise ValueError("Unexpected structure in a text-only cache entry.")

    blocks = None
    if files:
        try:
            if len(files) != 1:
                raise ValueError("Ambiguous page content lists.")
            blocks, digest = _read_blocks(files[0], expected)
        except (ValueError, UnicodeError) as exc:
            if expected or not markdown.strip():
                raise ValueError("Invalid structured parse cache.") from exc
            if receipt is not None:
                for path in files:
                    path.rename(path.with_name(f"{path.name}.invalid-{uuid4().hex}"))
                receipt["degraded_reason"] = "invalid_content_list"
            logger.warning("Using Markdown only for %s: %s", workdir, exc)
        else:
            if receipt is not None:
                receipt["content_list_sha256"] = digest
            if source_pdf is not None and source_pdf.suffix.casefold() == ".pdf":
                from .page_tables import open_page_pdf, page_local_tables

                blocks = page_local_tables(
                    blocks, files[0], open_pdf=lambda: open_page_pdf(source_pdf)
                )
            blocks = _absolutize_img_paths(blocks, files[0].parent)
    if receipt is not None:
        receipt["content_mode"] = "structured" if blocks else "text_only"
        if markdown:
            receipt["markdown_sha256"] = md_hash
    images_dir = content_dir / "images"
    asset_dir = images_dir if images_dir.is_dir() else None

    return markdown, blocks, asset_dir


__all__ = [
    "MANIFEST_FILENAME",
    "source_hash_from_path",
    "source_digest_from_path",
    "signature_dir",
    "is_ready",
    "read_manifest",
    "lookup",
    "lookup_best_ready",
    "reserve",
    "write_manifest",
    "cleanup_failed",
    "find_content_dir",
    "load_ir",
]
