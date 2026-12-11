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


def _has_non_empty_content(sig_dir: Path, manifest: dict[str, Any]) -> bool:
    try:
        resolved_sig = sig_dir.resolve()
        content_dir = find_content_dir(sig_dir)
        if not content_dir.resolve().is_relative_to(resolved_sig):
            return False
    except (OSError, ValueError):
        return False

    json_files = list(content_dir.glob("*_content_list.json"))
    if not json_files:
        json_files = list(sig_dir.rglob("*_content_list.json"))

    expected_cl_sha = manifest.get("content_list_sha256")
    if expected_cl_sha:
        if len(json_files) != 1:
            return False
        try:
            if not json_files[0].resolve().is_relative_to(resolved_sig):
                return False
            if source_digest_from_path(json_files[0]) != expected_cl_sha:
                return False
        except OSError:
            return False

    for md_path in sorted(content_dir.glob("*.md")):
        try:
            if md_path.resolve().is_relative_to(resolved_sig) and md_path.read_text(encoding="utf-8").strip():
                return True
        except (OSError, UnicodeError):
            continue

    for cl_path in sorted(json_files):
        try:
            if not cl_path.resolve().is_relative_to(resolved_sig):
                continue
            loaded = json.loads(cl_path.read_bytes())
            if isinstance(loaded, list) and any(isinstance(b, dict) for b in loaded):
                return True
        except (OSError, ValueError, UnicodeError):
            continue
    return False


def lookup(cache_root: Path, source_hash: str, sig_hash: str) -> Optional[Path]:
    """Return a ready cache dir for the key, or ``None`` on miss."""
    target = signature_dir(cache_root, source_hash, sig_hash)
    return target if is_ready(target) else None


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
            if not _has_non_empty_content(sig_dir, manifest):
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
    files = list(find_content_dir(workdir).glob("*_content_list.json"))
    if len(files) == 1:
        payload["content_list_sha256"] = source_digest_from_path(files[0])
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


def load_ir(workdir: Path, *, source_pdf: Path | None = None) -> tuple[str, Optional[list[dict]], Optional[Path]]:
    """Load ``(markdown, blocks, asset_dir)`` from a parsed/cached dir.

    ``markdown`` is "" if no ``.md`` exists; ``blocks`` is the parsed
    ``*_content_list.json`` or ``None``; ``asset_dir`` is the ``images/`` dir if
    present.
    """
    content_dir = find_content_dir(workdir)

    markdown = ""
    md_files = list(content_dir.glob("*.md"))
    if md_files:
        markdown = md_files[0].read_text(encoding="utf-8")

    blocks: Optional[list[dict]] = None
    json_files = list(content_dir.glob("*_content_list.json"))
    stamp = workdir / MANIFEST_FILENAME
    expected = json.loads(stamp.read_bytes()).get("content_list_sha256") if stamp.is_file() else None
    if expected and len(json_files) != 1:
        raise ValueError("The completed parse is missing its verified page content list.")
    if json_files:
        try:
            raw = json_files[0].read_bytes()
            if expected and hashlib.sha256(raw).hexdigest() != expected:
                raise ValueError("The cached page content list has changed.")
            loaded = json.loads(raw)
            if isinstance(loaded, list):
                from .page_tables import open_page_pdf, page_local_tables

                if source_pdf is not None and source_pdf.suffix.casefold() == ".pdf":
                    loaded = page_local_tables(
                        loaded, json_files[0], open_pdf=lambda: open_page_pdf(source_pdf)
                    )
                blocks = _absolutize_img_paths(loaded, content_dir)
        except Exception as exc:
            if expected:
                raise ValueError("Invalid structured parse cache.") from exc
            logger.warning("Failed to read content_list %s: %s", json_files[0], exc)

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
