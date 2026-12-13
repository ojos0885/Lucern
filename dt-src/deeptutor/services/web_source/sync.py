"""Stage a complete web-source generation and publish it under a fenced KB lock."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import shutil
import tempfile
from typing import Any

from deeptutor.knowledge.add_documents import DEFAULT_BASE_DIR, PartialIndex
from deeptutor.knowledge.staging import content_hash
from deeptutor.reading.material_lock import material_lock
from deeptutor.services.doc_hub.ingest import _publish, begin_publication, read_publication
from deeptutor.services.file_io import atomic_write_json
from deeptutor.services.web_source.crawler import (
    DEFAULT_MAX_DEPTH,
    DEFAULT_MAX_PAGES,
    CrawlDiff,
    _contained_path,
    crawl_and_diff,
)
from deeptutor.services.web_source.repository import (
    SQLiteWebSourceSyncRepository,
    StalePublication,
    WebSourceSyncJob,
)

logger = logging.getLogger(__name__)

WEB_SYNC_INTERVAL_HOURS = 24


@dataclass
class WebSyncResult:
    """Outcome of a single ``sync_source()`` invocation."""

    ok: bool
    pages_added: int = 0
    pages_updated: int = 0
    pages_removed: int = 0
    pages_unchanged: int = 0
    error: str = ""
    bilingual_pairs_count: int = 0
    partial: bool = False
    warnings: list[str] = field(default_factory=list)
    outcomes: dict[str, str] = field(default_factory=dict)

    @property
    def total_changes(self) -> int:
        return self.pages_added + self.pages_updated + self.pages_removed


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _url_to_filename(url: str, base_path_prefix: str) -> str:
    """Stable ``.md`` filename derived from a page URL."""
    from deeptutor.services.web_source.crawler import _to_filename

    return _to_filename(url, base_path_prefix)


@contextmanager
def _publication_lock(kb_dir: Path):
    """Share the provider's nonblocking lock with manual and scheduled publishers."""
    with (kb_dir / ".indexing.lock").open("a+b") as handle:
        try:
            if os.name == "nt":
                import msvcrt

                if not handle.tell():
                    handle.write(b"\0")
                    handle.flush()
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise StalePublication("Knowledge base is already being published") from exc
        yield


def _source(metadata: dict, source_id: str) -> dict:
    for item in metadata.get("web_sources", []):
        if item.get("id") == source_id:
            return item
    raise StalePublication("Web source was removed")


def _snapshot(raw: Path) -> dict[str, str]:
    from deeptutor.utils.file_types import FileTypeRouter

    files = FileTypeRouter.collect_supported_files(raw, recursive=True)
    result = {}
    for path in files:
        key = path.relative_to(raw).as_posix()
        if _contained_path(raw, key) != path.absolute():
            raise ValueError(f"Invalid source path: {key}")
        result[key] = content_hash(path)
    return result


async def _stage_index(
    kb: Path,
    candidate: Path,
    diff: CrawlDiff,
    snapshot: dict[str, str],
) -> tuple[dict[str, str], int]:
    """Build against an isolated raw tree so no provider sees a half-applied deletion."""
    from deeptutor.knowledge.add_documents import add_documents

    if not diff.changed_names and not diff.pages_removed:
        return {}, 0
    raw = candidate / "raw"
    replaced = {os.path.normcase(k) for k in diff.pages_removed + diff.changed_names}
    expected = {key: diff.saved_hashes[key] for key in diff.changed_names}
    for key, digest in snapshot.items():
        if os.path.normcase(key) in replaced:
            continue
        expected[key] = digest
        dest = raw / key
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(kb / "raw" / key, dest)

    files = _snapshot(raw)
    if files != expected:
        raise RuntimeError("Candidate snapshot changed before indexing")
    if not files:
        # Removing the final page must also withdraw its published receipt.
        _publish(candidate, set(), replace=True)
        return {}, 0
    # Reserve the previous high-water mark so versioned providers allocate
    # a fresh generation instead of overwriting version-1.
    versions = [int(p.name[8:]) for p in kb.glob("version-*") if p.name[8:].isdigit()]
    if versions:
        (candidate / f"version-{max(versions)}").mkdir()
    indexed = await add_documents(
        kb_name=kb.name,
        source_files=[str(raw / name) for name in files],
        base_dir=str(candidate.parent),
        staged_rebuild=True,
    )
    if indexed != len(files) or set(diff.pages_removed).intersection(files):
        raise PartialIndex(files, (), "coverage mismatch")
    if _snapshot(raw) != files:
        raise RuntimeError("Incomplete index or changed candidate files")
    return files, indexed


def _manifest(
    candidate: Path,
    source_id: str,
    diff: CrawlDiff,
    files: dict[str, str],
    confirmed_count: int,
    depth: int,
    limit: int,
) -> None:
    path = candidate / "metadata.json"
    metadata = json.loads(path.read_bytes())
    source = _source(metadata, source_id)
    source.pop("pending_index", None)
    source.update(
        page_documents={key: digest[:16] for key, digest in diff.saved_hashes.items()},
        page_hashes=diff.page_hashes,
        saved_hashes=diff.saved_hashes,
        page_urls=diff.page_urls,
        page_count=diff.page_count,
        last_synced_at=_utcnow_iso(),
        last_sync_status="partial" if diff.warnings else "success",
        last_sync_error="; ".join(diff.warnings) or None,
        last_crawl_outcomes=diff.outcomes,
        last_crawl_exhausted=not diff.warnings,
        navigation=diff.navigation,
        bilingual_pairings=diff.pairings,
    )
    if not diff.warnings:
        source.update(crawl_depth=depth, crawl_pages=limit)
    hashes = metadata.setdefault("file_hashes", {})
    for key in diff.pages_removed:
        hashes.pop(key, None)
        for field_name in ("document_roles", "document_role_sources"):
            metadata.get(field_name, {}).pop(key, None)
    if diff.pages_removed and not files:
        for name in (
            "readiness_state",
            "searchable_text_ratio",
            "scan_ocr_required",
            "outline_count",
        ):
            metadata.pop(name, None)
    hashes.update(files)
    if diff.changed_names or diff.pages_removed:
        # Existing mounts can be reused without running the book vector worker.
        # The web rebuild cannot certify those outstanding batches.
        live_docs = {digest[:16] for digest in files.values()}
        vector_incomplete = any(
            doc in live_docs and state.get("mode") == "partial"
            for doc, state in metadata.get("vector_status", {}).items()
        )
        metadata.update(
            last_updated=source["last_synced_at"],
            last_indexed_at=source["last_synced_at"],
            last_indexed_count=confirmed_count,
            last_indexed_action="rebuild",
            needs_reindex=vector_incomplete,
        )
    atomic_write_json(path, metadata)
    if json.loads(path.read_bytes()) != metadata:
        raise RuntimeError("Staged manifest verification failed")


def _switch(kb: Path, candidate: Path, diff: CrawlDiff, undo: ExitStack) -> None:
    """Keep displaced artifacts on-volume until both the manifest and SQLite commit."""
    backup = Path(tempfile.mkdtemp(dir=candidate.parent, prefix=".previous-"))
    plan = []
    retained = {os.path.normcase(key) for key in diff.page_hashes}
    for key in diff.changed_names + diff.pages_removed:
        if key in diff.pages_removed and os.path.normcase(key) in retained:
            # A legacy case alias can name the same live file on Windows.
            continue
        path = _contained_path(kb / "raw", key)
        if not key or Path(key).anchor or path != kb / "raw" / key or path.suffix != ".md":
            raise ValueError(f"Unsafe page path: {key}")
        plan.append((Path("raw") / key, key in diff.pages_removed))
    for version in candidate.glob("version-*"):
        if any(version.iterdir()):
            if (kb / version.name).exists():
                raise StalePublication("Index generation changed")
            plan.append((Path(version.name), False))
    for name in (
        "visual_assets",
        ".doc-ir-confirmed.json",
        "doc-ir-index.json",
        ".indexing-run.json",
        "metadata.json",
    ):
        if (candidate / name).exists():
            plan.append((Path(name), False))
        elif name == ".indexing-run.json" and (candidate / "doc-ir-index.json").exists():
            plan.append((Path(name), True))

    for relative, remove in plan:
        _install(kb / relative, candidate / relative, backup / relative, remove, undo)


def _install(dest: Path, staged: Path, old: Path, remove: bool, undo: ExitStack) -> None:
    """Register undo before each destructive operation, including a lost rename reply."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    exists = dest.exists()
    move_aside = remove or dest.is_dir()

    def restore() -> None:
        if move_aside:
            if old.exists():
                if dest.exists():
                    os.replace(dest, staged)
                os.replace(old, dest)
        elif not staged.exists():
            if exists:
                os.replace(old, dest)
            elif dest.exists():
                os.replace(dest, staged)

    if exists:
        old.parent.mkdir(parents=True, exist_ok=True)
        if not move_aside:
            shutil.copy2(dest, old)
    undo.callback(restore)
    if exists and move_aside:
        os.replace(dest, old)
    if not remove:
        os.replace(staged, dest)


async def sync_source(
    kb_name: str,
    source: dict[str, Any],
    *,
    base_dir: str = DEFAULT_BASE_DIR,
    max_depth: int | None = None,
    max_pages: int | None = None,
    repository: SQLiteWebSourceSyncRepository | None = None,
    lease: WebSourceSyncJob | None = None,
    check_cancelled: Callable[[], None] | None = None,
) -> WebSyncResult:
    """A manual sync uses the same snapshot and publication guard as a scheduled run."""
    from deeptutor.knowledge.add_documents import bind_staged_documents
    from deeptutor.multi_user.context import get_current_user
    from deeptutor.services.rag.provider_binding import resolve_bound_provider
    from deeptutor.services.web_source.scheduler import get_web_source_sync_scheduler

    kb = (Path(base_dir) / kb_name).resolve()
    raw = kb / "raw"
    path = kb / "metadata.json"
    repo = repository or get_web_source_sync_scheduler().repo
    key = (get_current_user().id, kb_name, source["id"])
    if lease is not None and repo.key(lease) != key:
        return WebSyncResult(ok=False, error="Web synchronization lease mismatch")

    def check() -> None:
        task = asyncio.current_task()
        if task and task.cancelling():
            raise asyncio.CancelledError
        if check_cancelled:
            check_cancelled()

    def verify() -> None:
        if path.read_bytes() != original or read_publication(kb) != initial_publication:
            raise StalePublication("Knowledge base changed during web synchronization")

    original = None
    diff = None
    phase = "Crawl"
    try:
        initial_publication = read_publication(kb).writable()
        original = path.read_bytes()
        metadata = json.loads(original)
        current = _source(metadata, source["id"])
        if any(current.get(k) != source.get(k) for k in ("url", "added_at", "last_synced_at")):
            raise StalePublication("Web source revision changed")
        if not current.get("enabled", True) or (
            lease and not current.get("auto_sync_enabled", True)
        ):
            raise StalePublication("Web source is disabled")
        with repo.publication(lease, check_cancelled=check):
            verify()
        depth = max_depth if max_depth is not None else current.get("max_depth", DEFAULT_MAX_DEPTH)
        limit = max_pages if max_pages is not None else current.get("max_pages", DEFAULT_MAX_PAGES)
        from deeptutor.services.storage.sqlite_conn import checkpoint_and_close_sqlite_pool

        with (
            tempfile.TemporaryDirectory(dir=kb, prefix=".web-") as workspace,
            ExitStack() as cleanup,
        ):
            cleanup.callback(checkpoint_and_close_sqlite_pool, workspace)
            candidate = Path(workspace) / kb.name
            (candidate / "raw").mkdir(parents=True)
            diff = await crawl_and_diff(
                source, raw, max_depth=depth, max_pages=limit, stage_dir=candidate / "raw"
            )
            if not diff.ok:
                raise RuntimeError(diff.error)
            with repo.publication(lease, check_cancelled=check):
                verify()

            phase = "Indexing"
            if diff.changed_names or diff.pages_removed:
                metadata["rag_provider"] = resolve_bound_provider(base_dir, kb_name)
            atomic_write_json(candidate / "metadata.json", metadata)
            snapshot = _snapshot(raw) if diff.changed_names or diff.pages_removed else {}
            files, confirmed = await _stage_index(kb, candidate, diff, snapshot)
            _manifest(candidate, source["id"], diff, files, confirmed, depth, limit)

            phase = "Publication"
            with _publication_lock(kb):
                with (
                    material_lock(kb, "doc-ir-publish"),
                    repo.publication(lease, check_cancelled=check),
                ):
                    verify()
                    if (
                        initial_publication.state == "missing"
                        and (candidate / "doc-ir-index.json").is_file()
                    ):
                        # Hide first-generation attachments until the snapshot switch commits.
                        begin_publication(kb)
                        initial_publication = read_publication(kb).writable()
                if (diff.changed_names or diff.pages_removed) and _snapshot(raw) != snapshot:
                    raise StalePublication("Raw documents changed during indexing")
                async with bind_staged_documents(kb, candidate, files):
                    with material_lock(kb, "doc-ir-publish"), ExitStack() as undo:
                        with repo.publication(lease, check_cancelled=check) as connection:
                            verify()
                            repo.replace_pairings(connection, key, diff.pairings)
                            _switch(kb, candidate, diff, undo)
                        undo.pop_all()

        return WebSyncResult(
            ok=True,
            pages_added=len(diff.pages_added),
            pages_updated=len(diff.pages_updated),
            pages_removed=len(diff.pages_removed),
            pages_unchanged=len(diff.pages_unchanged),
            bilingual_pairs_count=len(diff.pairings),
            partial=bool(diff.warnings),
            warnings=diff.warnings,
            outcomes=diff.outcomes,
            error="; ".join(diff.warnings),
        )
    except StalePublication as exc:
        return WebSyncResult(ok=False, error=str(exc))
    except Exception as exc:
        partial = isinstance(exc, PartialIndex)
        error = f"{phase} failed: {exc}"
        logger.warning("Web source %s: %s", source["id"], error)
        if original:
            try:
                failure = json.loads(original)
                state = _source(failure, source["id"])
                state.update(
                    last_synced_at=_utcnow_iso(),
                    last_sync_status="partial" if partial else "error",
                    last_sync_error=error,
                )
                if partial and diff:
                    state["pending_index"] = {
                        **exc.details,
                        "changed": diff.changed_names,
                        "removed": diff.pages_removed,
                    }
                if diff:
                    state.update(last_crawl_outcomes=diff.outcomes, last_crawl_exhausted=False)
                with tempfile.TemporaryDirectory(dir=kb, prefix=".web-") as tmp:
                    staged = Path(tmp) / "error.json"
                    atomic_write_json(staged, failure)
                    with (
                        _publication_lock(kb),
                        material_lock(kb, "doc-ir-publish"),
                        ExitStack() as undo,
                    ):
                        with repo.publication(lease, check_cancelled=check):
                            verify()
                            _install(path, staged, Path(tmp) / "old.json", False, undo)
                        undo.pop_all()
            except StalePublication:
                pass
            except Exception:
                logger.exception("Failed to persist web-source sync failure state")
        return WebSyncResult(
            ok=False,
            partial=partial,
            error=error,
            warnings=[error] if partial else [],
            outcomes=diff.outcomes if diff else {},
        )


# Navigation helpers live in navigation.py now.
# These aliases keep backward compatibility for existing imports/tests.
from deeptutor.services.web_source.navigation import (  # noqa: F401, E402
    build_navigation_manifest as _build_navigation_manifest_impl,
)
from deeptutor.services.web_source.navigation import (
    flat_to_tree as _flat_to_tree_impl,
)


def _build_navigation_manifest(
    nav_links: list[dict],
    nav_kind: str,
    page_urls: dict[str, str],
    base_path_prefix: str = "",
) -> dict:
    """Backward-compatible wrapper around navigation.build_navigation_manifest."""
    return _build_navigation_manifest_impl(nav_links, nav_kind, page_urls)


def _flat_to_tree(
    links: list[dict],
    url_to_file: dict[str, str],
) -> list[dict]:
    """Backward-compatible alias for navigation.flat_to_tree."""
    return _flat_to_tree_impl(links, url_to_file)
