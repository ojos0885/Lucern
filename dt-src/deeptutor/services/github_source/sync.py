"""Core sync logic: pull Markdown from a GitHub repo into a KB's raw/ dir."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit, urlunsplit

from deeptutor.knowledge import lifecycle
from deeptutor.knowledge.add_documents import DEFAULT_BASE_DIR
from deeptutor.services.file_io import read_text
from deeptutor.services.github_source.client import GitHubClient

logger = logging.getLogger(__name__)

SYNC_INTERVAL_HOURS = 24
MARKDOWN_EXTENSIONS = (".md", ".markdown")


@dataclass
class SyncResult:
    ok: bool
    skipped: bool = False
    files_added: int = 0
    files_updated: int = 0
    files_removed: int = 0
    error: str = ""


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def redact_sync_error(exc: Exception) -> str:
    """Return a bounded sync error without credential-shaped values."""
    message = str(exc).strip() or type(exc).__name__

    def redact_url(match: re.Match[str]) -> str:
        try:
            parsed = urlsplit(match.group(0))
            host = parsed.hostname or ""
            if parsed.port is not None:
                host = f"{host}:{parsed.port}"
            return urlunsplit((parsed.scheme, host, parsed.path, "", ""))
        except ValueError:
            # Error strings are untrusted input too. A malformed bracket or port
            # must not make credential redaction mask the original sync failure.
            return "[redacted-url]"

    message = re.sub(r"https?://[^\s,;]+", redact_url, message)
    message = re.sub(r"\bsk-[A-Za-z0-9_-]{4,}\b", "[redacted]", message)
    message = re.sub(
        r"(?i)((?:api[_-]?key|authorization|token|password)\s*[:=]\s*)[^\s,;]+",
        r"\1[redacted]",
        message,
    )
    return message[:1000]


def _record_sync_failure(kb_name: str, source: dict, base_dir: str, error: str) -> None:
    try:
        from deeptutor.knowledge.manager import KnowledgeBaseManager

        KnowledgeBaseManager(base_dir=base_dir).update_github_source_state(
            kb_name=kb_name,
            source_id=source["id"],
            last_sync_status="error",
            last_sync_error=error,
        )
    except Exception:
        logger.warning("Could not persist GitHub sync failure status for '%s'", kb_name)


def _record_sync_success(
    kb_name: str,
    source: dict,
    base_dir: str,
    *,
    sha: str,
    files_synced: int | None = None,
) -> None:
    """Persist "GitHub was checked and the source is current".

    A same-SHA check is a successful sync that had nothing to transfer, so it
    owes the same freshness stamp as one that did: without it the hourly
    service read the source as stale forever and re-queried GitHub every
    cycle, and an error left by an earlier transient failure stayed on the
    source after a later check had confirmed it current (#1489). ``files_synced``
    is omitted on that path so the last real transfer's count survives.
    """
    from deeptutor.knowledge.manager import KnowledgeBaseManager

    fields: dict = {} if files_synced is None else {"files_synced": files_synced}
    KnowledgeBaseManager(base_dir=base_dir).update_github_source_state(
        kb_name=kb_name,
        source_id=source["id"],
        last_synced_sha=sha,
        last_synced_at=_utcnow_iso(),
        last_sync_status="success",
        last_sync_error=None,
        **fields,
    )


def _is_markdown(path: str) -> bool:
    return path.lower().endswith(MARKDOWN_EXTENSIONS)


def _raw_rel_path(github_path: str, path_prefix: str) -> str:
    prefix = path_prefix.strip("/")
    if prefix and github_path.startswith(prefix + "/"):
        return github_path[len(prefix) + 1 :]
    return github_path


def _contained_dest(raw_dir: Path, rel: str) -> Path | None:
    """Resolve *rel* under *raw_dir*, or ``None`` if it escapes.

    ``rel`` comes from the GitHub API's tree/compare response, so it is remote
    input. Two shapes would otherwise write outside the KB: a ``..`` segment,
    and — more quietly — an absolute path, because ``Path("/kb") / "/etc/x"``
    is ``/etc/x``, silently discarding the base. git rejects both in tree
    entries today, but a downloader must not depend on the remote to enforce
    where it writes.
    """
    candidate = (raw_dir / rel).resolve()
    root = raw_dir.resolve()
    if candidate != root and root not in candidate.parents:
        logger.warning("GitHub sync: refusing path outside the KB raw dir: %s", rel)
        return None
    return candidate


def _filter_markdown_changes(changes, path_prefix, glob):
    from fnmatch import fnmatch

    prefix = path_prefix.strip("/")
    result = []
    for ch in changes:
        p = ch.path
        if prefix and not p.startswith(prefix + "/") and p != prefix:
            continue
        if not (_is_markdown(p) and (fnmatch(p, glob) or fnmatch(p.rsplit("/", 1)[-1], glob))):
            continue
        result.append(ch)
    return result


def _filter_markdown_entries(entries, path_prefix, glob):
    from fnmatch import fnmatch

    prefix = path_prefix.strip("/")
    result = []
    for e in entries:
        p = e.path
        if prefix and not p.startswith(prefix + "/") and p != prefix:
            continue
        if not (_is_markdown(p) and (fnmatch(p, glob) or fnmatch(p.rsplit("/", 1)[-1], glob))):
            continue
        result.append(e)
    return result


def _revision(source):
    return tuple(source.get(field) for field in (
        "id", "repo", "branch", "path", "glob", "enabled", "added_at", "config_version",
    ))


def _current_source(kb, epoch, source):
    lifecycle.assert_current(kb, epoch)
    try:
        metadata = json.loads(read_text(kb / "metadata.json"))
    except FileNotFoundError:
        metadata = {}
    for row in metadata.get("github_sources", []):
        if _revision(row) == _revision(source) and row.get("enabled", True):
            return row
    raise lifecycle.IndexingCancelled("GitHub source was removed, disabled or changed. Refresh and retry.")


@asynccontextmanager
async def _source_lease(kb, source_id):
    # One file lock for both API and scheduler, even on different event loops.
    key = hashlib.sha256(source_id.encode()).hexdigest()[:24]
    path = lifecycle.control(kb).with_suffix(f".github-{key}")
    deadline = asyncio.get_running_loop().time() + 30
    while True:
        lock = lifecycle.try_lease(path)
        try:
            lock.__enter__()
            break
        except lifecycle.IndexingBusyError:
            if asyncio.get_running_loop().time() >= deadline:
                raise
            await asyncio.sleep(0.05)
    try:
        yield
    finally:
        lock.__exit__(None, None, None)


async def sync_source(kb_name, source, *, base_dir=DEFAULT_BASE_DIR, client=None):
    kb = Path(base_dir) / kb_name
    epoch = lifecycle.generation(kb)
    source = dict(source)

    def validate():
        return _current_source(kb, epoch, source)

    try:
        validate()
        async with _source_lease(kb, source["id"]):
            try:
                current = validate()
                old_sha = current.get("last_synced_sha") or ""
                # A competing sync already published while we waited.
                if old_sha and old_sha != (source.get("last_synced_sha") or ""):
                    return SyncResult(ok=True, skipped=True)
                client = client or GitHubClient()
                repo = current["repo"]
                branch = current.get("branch") or "main"
                sha = await client.get_latest_commit_sha(repo, branch)
                validate()
                if not sha:
                    raise ValueError("Missing GitHub commit")
                if old_sha == sha:
                    with lifecycle.writer(kb, epoch):
                        validate()
                        _record_sync_success(kb_name, source, base_dir, sha=sha)
                    return SyncResult(ok=True, skipped=True)

                def publish(result):
                    validate()
                    _record_sync_success(
                        kb_name, source, base_dir, sha=sha,
                        files_synced=result.files_added + result.files_updated,
                    )

                args = (client, kb_name, kb / "raw", repo, branch,
                        current.get("path") or "", current.get("glob") or "*.md")
                options = dict(validate=validate, publish=publish)
                if old_sha:
                    return await _incremental_sync(*args, old_sha, sha, base_dir, **options)
                return await _full_sync(*args, sha, base_dir, **options)
            except (lifecycle.IndexingCancelled, lifecycle.IndexingBusyError):
                raise
            except Exception as exc:
                error = redact_sync_error(exc) or type(exc).__name__
                with lifecycle.writer(kb, epoch):
                    validate()
                    _record_sync_failure(kb_name, source, base_dir, error)
                return SyncResult(ok=False, error=error)
    except Exception as exc:
        return SyncResult(ok=False, error=redact_sync_error(exc) or type(exc).__name__)


def _copy_or_link(src, dest):
    # Unchanged local and other-source files keep their data. Replaced files
    # are always installed by rename, never by writing through a hard link.
    try:
        os.link(src, dest)
    except OSError:
        shutil.copy2(src, dest)


def _prepare_mirror(raw, candidate, downloads, removals):
    if raw.is_symlink():
        raise ValueError("Cannot replace a linked raw directory")
    if raw.exists():
        shutil.copytree(raw, candidate, symlinks=True, copy_function=_copy_or_link)
    else:
        candidate.mkdir()
    removed = []
    for rel in removals:
        dest = _contained_dest(candidate, rel)
        if dest and dest.is_file():
            dest.unlink()
            removed.append(rel)
    for rel, part in downloads.items():
        dest = _contained_dest(candidate, rel)
        if not dest:
            raise ValueError("Invalid GitHub destination")
        dest.parent.mkdir(parents=True, exist_ok=True)
        os.replace(part, dest)
    return removed


async def _stage_commit(client, kb_name, raw, repo, prefix, sha, entries, base_dir,
                        *, validate, publish, accepted_indexing_snapshot):
    kb = raw.parent
    epoch = lifecycle.generation(kb)
    validate()
    downloads, removals = {}, []
    seen = set()
    with TemporaryDirectory(prefix=".github-sync-", dir=kb.parent) as scratch:
        root = Path(scratch)
        for item in entries:
            rel = _raw_rel_path(item.path, prefix)
            target = _contained_dest(raw, rel)
            if not target:
                continue
            if target in seen:
                raise ValueError("Overlapping GitHub destinations")
            seen.add(target)
            if getattr(item, "status", "") == "removed":
                removals.append(rel)
                continue
            content = await client.download_file(repo, item.path, sha)
            validate()
            blob_id = getattr(item, "sha", "")
            if not re.fullmatch(r"[0-9a-fA-F]{40}", blob_id or ""):
                raise ValueError("Missing or invalid GitHub blob identifier")
            actual = hashlib.sha1(
                f"blob {len(content)}\0".encode() + content, usedforsecurity=False
            ).hexdigest()
            if actual != blob_id.lower():
                raise ValueError("GitHub blob failed integrity verification")
            part = root / str(len(downloads))
            if part.write_bytes(content) != len(content):
                raise OSError("Incomplete staging write")
            downloads[rel] = part

        # Source removal remains possible throughout downloads. Only the final
        # publication and indexing interval excludes other writers/removal.
        with lifecycle.writer(kb, epoch):
            validate()
            if not downloads and not removals:
                result = SyncResult(ok=True)
                if publish:
                    publish(result)
                return result
            candidate = root / "candidate"
            # Keep the recovery copy outside automatic cleanup if Windows
            # refuses a rollback (e.g. a newly opened file handle).
            backup = root.with_name(root.name + "-previous")
            prepare = asyncio.create_task(asyncio.to_thread(
                _prepare_mirror, raw, candidate, downloads, removals
            ))
            try:
                removed = await asyncio.shield(prepare)
            except asyncio.CancelledError:
                await prepare
                raise
            with lifecycle.commit_guard(kb, epoch):
                validate()
                had_raw = raw.exists()
                if had_raw:
                    os.replace(raw, backup)
                try:
                    os.replace(candidate, raw)
                except BaseException:
                    if had_raw:
                        os.replace(backup, raw)
                    raise
            try:
                validate()
                if downloads:
                    options = ({"accepted_indexing_snapshot": accepted_indexing_snapshot}
                               if accepted_indexing_snapshot is not None else {})
                    await _index_files(kb_name, [str(raw / rel) for rel in downloads], base_dir, **options)
                    validate()
                if removed:
                    from deeptutor.knowledge.add_documents import remove_raw_document

                    for rel in removed:
                        validate()
                        remove_raw_document(kb, raw / rel)
                updated = sum(getattr(e, "status", "") == "modified" for e in entries
                              if _raw_rel_path(e.path, prefix) in downloads)
                result = SyncResult(ok=True, files_added=len(downloads) - updated,
                                    files_updated=updated, files_removed=len(removed))
                if publish:
                    publish(result)
            except BaseException:
                os.replace(raw, candidate)
                if had_raw:
                    os.replace(backup, raw)
                raise
            if had_raw:
                await asyncio.to_thread(shutil.rmtree, backup)
            return result


async def _full_sync(client, kb_name, raw_dir, repo, branch, path_prefix, glob,
                     latest_sha, base_dir, *, accepted_indexing_snapshot=None,
                     validate=None, publish=None):
    epoch = lifecycle.generation(raw_dir.parent)
    check = validate or (lambda: lifecycle.assert_current(raw_dir.parent, epoch))
    tree = await client.get_tree(repo, latest_sha, path_prefix=path_prefix, glob=glob)
    check()
    return await _stage_commit(
        client, kb_name, raw_dir, repo, path_prefix, latest_sha,
        _filter_markdown_entries(tree, path_prefix, glob), base_dir,
        validate=check, publish=publish, accepted_indexing_snapshot=accepted_indexing_snapshot,
    )


async def _incremental_sync(client, kb_name, raw_dir, repo, branch, path_prefix, glob,
                            old_sha, new_sha, base_dir, *, accepted_indexing_snapshot=None,
                            validate=None, publish=None):
    epoch = lifecycle.generation(raw_dir.parent)
    check = validate or (lambda: lifecycle.assert_current(raw_dir.parent, epoch))
    changes = await client.compare_commits(repo, old_sha, new_sha)
    check()
    return await _stage_commit(
        client, kb_name, raw_dir, repo, path_prefix, new_sha,
        _filter_markdown_changes(changes, path_prefix, glob), base_dir,
        validate=check, publish=publish, accepted_indexing_snapshot=accepted_indexing_snapshot,
    )


async def _index_files(kb_name, file_paths, base_dir, *, accepted_indexing_snapshot=None):
    if not file_paths:
        return 0
    from deeptutor.knowledge.add_documents import add_documents

    count = await add_documents(
        kb_name=kb_name,
        source_files=file_paths,
        base_dir=base_dir,
        allow_duplicates=False,
        **(
            {"accepted_indexing_snapshot": accepted_indexing_snapshot}
            if accepted_indexing_snapshot is not None
            else {}
        ),
    )
    return count or 0
