"""Offline, streaming reader for the earlier per-user portable learning archive."""

from __future__ import annotations

from contextlib import contextmanager
import json
from pathlib import Path
import stat
import tempfile
import zipfile


def _destination(name):
    root_files = {
        "question_notebook.db",
        "question_notebook.sqlite3",
        "task_board.sqlite3",
        "chat_history.db",
        "chat.db",
        "assessment.db",
        "learning_journal.json",
        "deterministic_sync.sqlite3",
        "mastery.sqlite3",
        "library.db",
        "workspaces.sqlite3",
        "vision_ocr_cache.sqlite3",
        "paper_workbench.sqlite3",
        "paper_bilingual_cache.sqlite3",
        "paper_evidence_matrix.sqlite3",
        "paper_graph_cache.sqlite3",
        "usage.sqlite3",
        "beta_funnel_telemetry.sqlite3",
        "_outcomes.sqlite3",
    }
    for old, canonical in (
        ("canonical_memory/", "memory/"),
        ("canonical_learning_journal/", "learning_journal/"),
    ):
        if name.startswith(old):
            return "data/" + canonical + name[len(old) :]
    if name.startswith("root/"):
        name = name.removeprefix("root/")
        if "/" in name:
            raise ValueError("Invalid legacy root member")
    if name in {"reading_fts.sqlite3", "session_handoff.sqlite3"}:
        return None
    if (
        name in root_files
        or name == "workspace/practice_study_target.json"
        or name.startswith(
            (
                "workspace/learning/",
                "workspace/reading/",
                "workspace/memory/",
                "workspace/learning_journal/",
                "workspace/notebook/",
                "workspace/co-writer/",
                "memory/",
                "reading/",
                "partners/",
                "sync_blobs/",
            )
        )
    ):
        return "data/user/" + name
    raise ValueError("Unknown legacy learning archive member: " + name)


@contextmanager
def open_learning_archive(file: Path):
    from . import engine

    with zipfile.ZipFile(engine._no_links(file)) as archive:
        try:
            info = archive.getinfo("manifest.json")
        except KeyError as exc:
            raise engine.BackupValidationError("Missing manifest.json") from exc
        if info.file_size > engine.MAX_MANIFEST_BYTES:
            raise engine.BackupValidationError("Backup manifest is too large")
        raw = json.loads(archive.read(info), object_pairs_hook=engine._unique_object)
        if not isinstance(raw, dict) or raw.get("format") != "tarn-portable-v1":
            yield archive
            return
        infos = archive.infolist()
        entries = raw.get("files")
        if (
            len(infos) > engine.MAX_MEMBERS
            or sum(i.file_size for i in infos) > engine.MAX_TOTAL_BYTES
            or not isinstance(entries, list)
        ):
            raise engine.BackupValidationError("Invalid legacy archive manifest or size")
        by_name = {}
        for item in entries:
            if not isinstance(item, dict):
                raise engine.BackupValidationError("Invalid legacy file entry")
            key = engine._member_name(item.get("path"))
            if key in by_name or type(item.get("bytes")) is not int:
                raise engine.BackupValidationError("Invalid legacy member metadata")
            by_name[key] = item
        if len(infos) != len(by_name) + 1 or set(archive.namelist()) != set(by_name) | {
            "manifest.json"
        }:
            raise engine.BackupValidationError("Legacy archive and manifest disagree")
        files, seen = [], set()
        with tempfile.TemporaryFile() as temp:
            with zipfile.ZipFile(temp, "w", allowZip64=True) as output:
                for member in infos:
                    if member.file_size > 10 * 1024**2 and member.file_size > 100 * max(
                        1, member.compress_size
                    ):
                        raise engine.BackupValidationError(
                            "Legacy entry exceeds its compression ratio limit."
                        )
                    name = engine._member_name(member.orig_filename)
                    if (
                        member.filename != name
                        or member.flag_bits & 1
                        or member.external_attr & 0x400
                        or stat.S_IFMT(member.external_attr >> 16) not in {0, stat.S_IFREG}
                    ):
                        raise engine.BackupValidationError("Unsafe legacy archive entry")
                    if name == "manifest.json":
                        continue
                    meta = by_name[name]
                    dest = _destination(name)
                    if member.file_size != meta["bytes"]:
                        raise engine.BackupValidationError("Invalid legacy file size")
                    if dest is None:
                        digest = engine._hash_member(archive, member)
                    else:
                        key = engine._path_key(dest)
                        if key in seen:
                            raise engine.BackupValidationError("Colliding legacy destinations")
                        seen.add(key)
                        with output.open(dest, "w", force_zip64=True) as stream:
                            digest = engine._hash_member(archive, member, stream)
                        files.append({"path": dest, "size": member.file_size, "sha256": digest})
                    if digest != meta.get("sha256"):
                        raise engine.BackupValidationError("Legacy member hash mismatch")
                output.writestr(
                    "manifest.json",
                    json.dumps(
                        {
                            "tool": "dt-backup",
                            "schema": 1,
                            "legacy_portable": True,
                            "profile": "compact-learning",
                            "rebuild_fts_on_restore": True,
                            "app": {"data_root": "/legacy/lucern/data", "deeptutor": "unknown"},
                            "files": files,
                            "total_bytes": sum(i["size"] for i in files),
                            "minimum_data_reader": 1,
                        }
                    ),
                )
            temp.seek(0)
            with zipfile.ZipFile(temp) as converted:
                yield converted
