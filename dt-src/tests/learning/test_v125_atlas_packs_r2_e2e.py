"""Non-Mock End-to-End & Red-Team Security Suite for Lucern v1.2.5 On-Demand Curriculum Packs.

Verifies every release gate with REAL local HTTP Range servers, REAL ``.tar.zst`` packs built
from source, REAL ``prune-runtime.mjs --strip-atlas-packs``, REAL SQLite ``chat_history.db``,
and REAL hot-mount / hot-unmount into a 0-built-in-pack ``AtlasRegistry``:

1. Desktop runtime stripping (`--strip-atlas-packs`): >= 70 MB freed, 0 built-in subjects,
   shared metadata/skeleton preserved, cold-start ``AtlasRegistry`` boots with 0 crashes.
2. Real local HTTP Range server (R2 primary + GitHub fallback):
   - Mid-stream abrupt disconnect + HTTP 206 Range resume from `.part` file
   - R2 500 error automatic failover to GitHub Releases fallback (`source_used == "github"`)
   - Zero-restart hot-mount of `u_calc` -> full closed loop:
     * KST placement (`create_stem_placement_session` + `load_m0_micro_pack`)
     * Textbook edition views (`list_editions` + `project_curriculum_outline`, and 30 total across repo)
     * L1-L2 problem bank scaffold (`get_sub_kc_bank_spec`) + offline tutor packs (`get_whiteboard_deck`)
     * FSRS / learning progress persistence in real SQLite `chat_history.db`
     * EduGraph read-only queries (`search_concept`, `get_prereq_neighborhood`, `plan_remediation_path`)
3. Non-destructive uninstall & lossless reinstall:
   - Uninstall `u_calc` -> unmounted cleanly, disk freed, `chat_history.db` progress/FSRS/errors 0 loss
   - Reinstall `u_calc` -> 100% lossless recovery
4. Cross-subject degradation without 404:
   - Only `u_calc` installed (`h_math` NOT installed) -> `h_math` prerequisite bridge resolves via
     built-in `cross_subject_skeleton.json` (< 80 KB) with download hint and zero 404s.
5. Red-Team Security Suite (8 crafted malicious archives served over real HTTP while `u_calc` v1
   is already installed — every attack MUST fail closed and leave v1 100% intact & mounted):
   - 1-byte tampered archive (whole-archive SHA-256 rejection)
   - 1-byte tampered internal JSON (SHA256SUMS rejection)
   - Path traversal `../evil.txt` inside tar
   - Symlink member inside tar
   - Hardlink member inside tar
   - Executable `evil.py` and Python shebang `payload.txt` inside tar
   - SVG `<script>alert(1)</script>` payload inside pack
   - `min_app_version` newer than current app version
   - Mount-phase failure triggers atomic rollback from `.prev` leaving v1 intact
6. Backup Engine integration:
   - Exports `user/atlas_packs/installed.json` ONLY (excludes heavy `packs/` & `.staging/`)
   - Restore stage reports `missing_atlas_packs` containing `u_calc`
"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import threading
from types import SimpleNamespace
from typing import Any
from uuid import uuid4
from zipfile import ZipFile

import pytest
import zstandard as zstd

from deeptutor.learning import stem_placement
from deeptutor.learning.atlas import (
    edition_views,
    offline_tutor_store,
)
from deeptutor.learning.atlas.bridge_resolver import get_cross_subject_skeleton
from deeptutor.learning.atlas.edugraph_query import (
    get_prereq_neighborhood,
    plan_remediation_path,
    search_concept,
)
from deeptutor.learning.atlas.loader import AtlasRegistry
from deeptutor.learning.atlas.pack_manager import (
    AtlasPackManager,
    PackSecurityError,
    PackVersionError,
)
from deeptutor.learning.models import (
    ErrorRecord,
    ErrorType,
    KnowledgePoint,
    KnowledgeType,
    LearningEvidence,
    LearningModule,
    LearningProgress,
    LearningStage,
    RepetitionState,
)
from deeptutor.learning.storage import LearningStore
from deeptutor.services.backup import engine as backup_engine
from deeptutor.services.exam_heatmap import kaoyan_pack_loader

_DT_SRC = Path(__file__).resolve().parents[2]
_ATLAS_SRC = _DT_SRC / "deeptutor" / "learning" / "atlas"
_PRUNE_SCRIPT = _DT_SRC / "apps" / "desktop" / "scripts" / "prune-runtime.mjs"
_BUILD_PACKS_SCRIPT = _DT_SRC / "scripts" / "build_atlas_packs.py"


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _dir_size_bytes(root: Path) -> int:
    total = 0
    if not root.exists():
        return 0
    for p in root.rglob("*"):
        if p.is_file():
            total += p.stat().st_size
    return total


@dataclass
class _RangeServerState:
    files: dict[str, bytes] = field(default_factory=dict)
    fail_paths_500: set[str] = field(default_factory=set)
    # path -> remaining number of times to drop connection after `drop_after_bytes`
    drop_once_after: dict[str, int] = field(default_factory=dict)
    request_log: list[dict[str, Any]] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)


class _LocalRangeHTTPServer:
    """Real HTTP/1.1 server supporting GET, HEAD, ETag, Range (206), 500 injection, and mid-stream drops."""

    def __init__(self, state: _RangeServerState) -> None:
        self.state = state
        parent_state = state

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: Any) -> None:
                return

            def _serve(self, *, head_only: bool) -> None:
                clean_path = self.path.split("?", 1)[0]
                range_hdr = self.headers.get("Range")
                inm_hdr = self.headers.get("If-None-Match")
                with parent_state.lock:
                    parent_state.request_log.append(
                        {
                            "method": self.command,
                            "path": clean_path,
                            "range": range_hdr,
                            "if_none_match": inm_hdr,
                        }
                    )
                    force_500 = clean_path in parent_state.fail_paths_500
                    payload = parent_state.files.get(clean_path)
                    drop_at = parent_state.drop_once_after.pop(clean_path, None) if not head_only else None

                if force_500:
                    body = b"simulated upstream 500"
                    self.send_response(500)
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Connection", "close")
                    self.end_headers()
                    if not head_only:
                        self.wfile.write(body)
                    return

                if payload is None:
                    body = b"not found"
                    self.send_response(404)
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Connection", "close")
                    self.end_headers()
                    if not head_only:
                        self.wfile.write(body)
                    return

                etag = f'"{_sha256_bytes(payload)[:16]}"'
                if inm_hdr and inm_hdr.strip() == etag:
                    self.send_response(304)
                    self.send_header("ETag", etag)
                    self.send_header("Content-Length", "0")
                    self.send_header("Connection", "close")
                    self.end_headers()
                    return

                total = len(payload)
                start = 0
                end = total - 1
                status = 200
                if range_hdr and range_hdr.lower().startswith("bytes="):
                    spec = range_hdr.split("=", 1)[1].strip()
                    s_part, _, e_part = spec.partition("-")
                    start = int(s_part) if s_part else 0
                    end = int(e_part) if e_part else (total - 1)
                    if start >= total or start > end:
                        self.send_response(416)
                        self.send_header("Content-Range", f"bytes */{total}")
                        self.send_header("Content-Length", "0")
                        self.send_header("Connection", "close")
                        self.end_headers()
                        return
                    end = min(end, total - 1)
                    status = 206

                chunk = payload[start : end + 1]
                self.send_response(status)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("ETag", etag)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(len(chunk)))
                if status == 206:
                    self.send_header("Content-Range", f"bytes {start}-{end}/{total}")
                self.send_header("Connection", "close")
                self.end_headers()
                if head_only:
                    return
                if drop_at is not None and drop_at < len(chunk):
                    # Write partial payload and abruptly tear down socket to force Range resume!
                    self.wfile.write(chunk[:drop_at])
                    self.wfile.flush()
                    self.close_connection = True
                    return
                self.wfile.write(chunk)
                self.wfile.flush()

            def do_GET(self) -> None:
                self._serve(head_only=False)

            def do_HEAD(self) -> None:
                self._serve(head_only=True)

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self._server.server_address[1]
        self.base_url = f"http://127.0.0.1:{self.port}"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=3.0)


def _create_tar_zst_from_dir(src_dir: Path, extra_members: list[tuple[tarfile.TarInfo, bytes | None]] | None = None) -> bytes:
    """Pack *src_dir* into a real `.tar.zst` payload, optionally injecting crafted red-team tar members."""
    tar_buf = io.BytesIO()
    with tarfile.open(fileobj=tar_buf, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for path in sorted(src_dir.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(src_dir).as_posix()
            data = path.read_bytes()
            info = tarfile.TarInfo(name=rel)
            info.size = len(data)
            info.mode = 0o644
            tar.addfile(info, io.BytesIO(data))
        for info, data in extra_members or []:
            if data is None:
                tar.addfile(info)
            else:
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
    cctx = zstd.ZstdCompressor(level=3)
    return cctx.compress(tar_buf.getvalue())


def _extract_tar_zst_to_dir(archive_bytes: bytes, dest_dir: Path) -> None:
    dctx = zstd.ZstdDecompressor()
    with dctx.stream_reader(io.BytesIO(archive_bytes)) as reader:
        with tarfile.open(fileobj=reader, mode="r|*") as tar:
            for member in tar:
                if member.isdir():
                    (dest_dir / member.name).mkdir(parents=True, exist_ok=True)
                elif member.isfile():
                    target = dest_dir / member.name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    extracted = tar.extractfile(member)
                    assert extracted is not None
                    target.write_bytes(extracted.read())


def _rewrite_sha256sums(pack_dir: Path) -> None:
    lines: list[str] = []
    for path in sorted(pack_dir.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(pack_dir).as_posix()
        if rel == "SHA256SUMS":
            continue
        lines.append(f"{_sha256_bytes(path.read_bytes())}  {rel}")
    (pack_dir / "SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="utf-8")


@pytest.fixture(scope="module")
def built_ucalc_pack(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    """Build real `u_calc` `.tar.zst` pack + catalog once for the module using `build_atlas_packs.py`."""
    dist_dir = tmp_path_factory.mktemp("atlas_pack_dist")
    proc = subprocess.run(
        [
            sys.executable,
            str(_BUILD_PACKS_SCRIPT),
            "--subjects",
            "u_calc",
            "--version",
            "1.2.5",
            "--min-app-version",
            "1.2.1",
            "--output-dir",
            str(dist_dir),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"build_atlas_packs.py failed:\n{proc.stdout}\n{proc.stderr}"
    catalog = json.loads((dist_dir / "atlas_catalog.json").read_text(encoding="utf-8"))
    assert len(catalog["packs"]) == 1
    entry = catalog["packs"][0]
    assert entry["subject_id"] == "u_calc"
    archive_path = next(dist_dir.rglob(entry["filename"]), None)
    assert archive_path is not None and archive_path.is_file()
    archive_bytes = archive_path.read_bytes()
    assert _sha256_bytes(archive_bytes) == entry["sha256"]
    return {
        "dist_dir": dist_dir,
        "catalog": catalog,
        "entry": entry,
        "archive_path": archive_path,
        "archive_bytes": archive_bytes,
    }


@pytest.fixture()
def stripped_runtime_atlas(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Copy real atlas dir into temp runtime, execute real `prune-runtime.mjs --strip-atlas-packs`,
    and isolate all module built-in roots to the 0-subject stripped tree."""
    fake_runtime = tmp_path / "fake_runtime"
    target_atlas = fake_runtime / "core" / "deeptutor" / "learning" / "atlas"
    shutil.copytree(_ATLAS_SRC, target_atlas)
    before_bytes = _dir_size_bytes(target_atlas)

    proc = subprocess.run(
        [
            "node",
            str(_PRUNE_SCRIPT),
            "--runtime",
            str(fake_runtime),
            "--strip-atlas-packs",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"prune-runtime.mjs failed:\n{proc.stdout}\n{proc.stderr}"
    after_bytes = _dir_size_bytes(target_atlas)
    freed_bytes = before_bytes - after_bytes

    # Snapshot existing global roots so teardown leaves zero pollution
    orig_ev_roots = list(edition_views._REGISTERED_EDITION_VIEWS_ROOTS)
    orig_ev_dirs = dict(edition_views._REGISTERED_SUBJECT_EDITION_DIRS)
    orig_off_roots = list(offline_tutor_store._REGISTERED_PACK_ROOTS)
    orig_m0_roots = list(stem_placement._REGISTERED_M0_PACK_ROOTS)
    orig_exam_roots = list(kaoyan_pack_loader._REGISTERED_EXAM_PACK_ROOTS)

    edition_views._REGISTERED_EDITION_VIEWS_ROOTS.clear()
    edition_views._REGISTERED_SUBJECT_EDITION_DIRS.clear()
    offline_tutor_store._REGISTERED_PACK_ROOTS.clear()
    stem_placement._REGISTERED_M0_PACK_ROOTS.clear()
    kaoyan_pack_loader._REGISTERED_EXAM_PACK_ROOTS.clear()

    monkeypatch.setattr(edition_views, "EDITION_VIEWS_ROOT", target_atlas / "edition_views")
    monkeypatch.setattr(edition_views, "ATLAS_SUBJECTS_ROOT", target_atlas / "subjects")
    monkeypatch.setattr(offline_tutor_store, "_PACKS_ROOT", target_atlas / "offline_packs")
    monkeypatch.setattr(stem_placement, "_BUILTIN_M0_PACK_DIR", target_atlas / "m0_micro_packs")
    monkeypatch.setattr(
        kaoyan_pack_loader,
        "_PACK_PATH",
        target_atlas / "exam_packs" / "kaoyan_exam_freq_5yr_2021_2025.json",
    )
    edition_views.clear_edition_views_caches()
    offline_tutor_store.clear_caches()
    stem_placement.clear_m0_micro_pack_cache()
    kaoyan_pack_loader.clear_kaoyan_pack_cache()

    try:
        yield {
            "runtime_root": fake_runtime,
            "atlas_root": target_atlas,
            "before_bytes": before_bytes,
            "after_bytes": after_bytes,
            "freed_bytes": freed_bytes,
            "stdout": proc.stdout,
        }
    finally:
        edition_views._REGISTERED_EDITION_VIEWS_ROOTS[:] = orig_ev_roots
        edition_views._REGISTERED_SUBJECT_EDITION_DIRS.clear()
        edition_views._REGISTERED_SUBJECT_EDITION_DIRS.update(orig_ev_dirs)
        offline_tutor_store._REGISTERED_PACK_ROOTS[:] = orig_off_roots
        stem_placement._REGISTERED_M0_PACK_ROOTS[:] = orig_m0_roots
        kaoyan_pack_loader._REGISTERED_EXAM_PACK_ROOTS[:] = orig_exam_roots
        edition_views.clear_edition_views_caches()
        offline_tutor_store.clear_caches()
        stem_placement.clear_m0_micro_pack_cache()
        kaoyan_pack_loader.clear_kaoyan_pack_cache()


def test_strip_atlas_packs_saves_at_least_70mb_and_cold_starts_zero_subjects(
    stripped_runtime_atlas: dict[str, Any],
) -> None:
    """Gate: `--strip-atlas-packs` frees >= 70 MB and boots cleanly with 0 built-in subjects."""
    freed_mb = stripped_runtime_atlas["freed_bytes"] / (1024 * 1024)
    assert freed_mb >= 70.0, f"Expected >= 70 MB saved, got {freed_mb:.2f} MB"

    atlas_root: Path = stripped_runtime_atlas["atlas_root"]
    # Essential shared metadata & skeleton MUST survive stripping
    assert (atlas_root / "edition_views" / "__init__.py").is_file()
    assert (atlas_root / "cross_subject_skeleton.json").is_file()
    assert (atlas_root / "cross_subject_skeleton.json").stat().st_size < 80 * 1024
    assert (atlas_root / "atlas_catalog.json").is_file()
    assert (atlas_root / "offline_packs" / "bridges_177.jsonl.gz").is_file()

    # All 10 subject static dirs MUST be stripped
    for sid in ("j_math", "j_phys", "j_chem", "h_math", "h_phys", "h_chem", "h_bio", "u_calc", "u_linalg", "u_prob"):
        assert not (atlas_root / "subjects" / sid).exists()
        assert not (atlas_root / "banks" / sid).exists()
        assert not (atlas_root / "edition_views" / sid).exists()

    # 0-built-in-pack cold start MUST succeed without raising FileNotFoundError
    reg = AtlasRegistry(v2_root=atlas_root)
    assert reg.iter_subjects() == []
    assert reg.installed_subject_ids() == []
    assert edition_views.list_editions("u_calc") == []
    assert stem_placement.load_m0_micro_pack("u_calc") is None


def test_real_range_resume_r2_failover_hot_mount_full_ucalc_loop_and_lossless_uninstall(
    tmp_path: Path,
    built_ucalc_pack: dict[str, Any],
    stripped_runtime_atlas: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Full zero-mock loop: Range resume + R2->GH failover -> zero-restart hot-mount ->
    KST placement / edition views / L1-L2 bank / FSRS SQLite / EduGraph -> uninstall & lossless reinstall."""
    atlas_root: Path = stripped_runtime_atlas["atlas_root"]
    reg = AtlasRegistry(v2_root=atlas_root)
    assert reg.iter_subjects() == []

    # Verify total textbook editions across repo == 30 (gate check)
    repo_edition_files = [
        p
        for p in (_ATLAS_SRC / "edition_views").rglob("*.json")
        if p.parent.name != "edition_views"
    ]
    assert len(repo_edition_files) >= 30

    archive_bytes: bytes = built_ucalc_pack["archive_bytes"]
    entry = dict(built_ucalc_pack["entry"])
    rel_pack_path = f"/packs/v1.2.5/{entry['filename']}"

    r2_state = _RangeServerState()
    gh_state = _RangeServerState()
    r2_server = _LocalRangeHTTPServer(r2_state)
    gh_server = _LocalRangeHTTPServer(gh_state)

    try:
        entry["r2_url"] = f"{r2_server.base_url}{rel_pack_path}"
        entry["github_url"] = f"{gh_server.base_url}{rel_pack_path}"
        catalog_bytes = json.dumps(
            {
                "schema_version": "lucern.atlas_catalog.v1",
                "pack_schema_version": "lucern.curriculum_pack.v1",
                "version": "1.2.5",
                "min_app_version": "1.2.1",
                "packs": [entry],
            },
            ensure_ascii=False,
        ).encode("utf-8")

        r2_state.files["/atlas_catalog.json"] = catalog_bytes
        r2_state.files[rel_pack_path] = archive_bytes
        gh_state.files["/atlas_catalog.json"] = catalog_bytes
        gh_state.files[rel_pack_path] = archive_bytes

        # ── Part 1: Forced mid-stream drop on R2 -> HTTP 206 Range resume ──
        drop_at = min(131072, len(archive_bytes) // 3)
        r2_state.drop_once_after[rel_pack_path] = drop_at

        packs_root = tmp_path / "data" / "user" / "atlas_packs"
        mgr = AtlasPackManager(
            packs_root=packs_root,
            r2_base_url=r2_server.base_url,
            github_base_url=gh_server.base_url,
            app_version="1.2.5",
            registry_getter=lambda: reg,
            builtin_atlas_dir=atlas_root,
        )

        # Point global registry to our isolated 0-built-in instance for KST & edition views
        monkeypatch.setattr("deeptutor.learning.atlas.loader.get_atlas_registry", lambda: reg)
        monkeypatch.setattr("deeptutor.learning.atlas.edition_views.get_atlas_registry", lambda: reg, raising=False)

        task1 = mgr.install_blocking("u_calc", force_refresh_catalog=True)
        assert task1.status == "completed", f"Install failed: {task1.error_code} {task1.error_message}"
        assert task1.source_used == "r2"
        # Prove HTTP Range header was genuinely issued to resume after abrupt disconnect!
        range_reqs = [r for r in r2_state.request_log if r["path"] == rel_pack_path and r["range"]]
        assert range_reqs, f"Expected HTTP Range resume request, got log: {r2_state.request_log}"
        assert range_reqs[0]["range"] == f"bytes={drop_at}-"

        # ── Part 2: Zero-restart closed-loop verification of mounted `u_calc` ──
        assert reg.is_subject_installed("u_calc")
        assert not reg.is_subject_installed("h_math")
        plan = reg.get_v2_plan("u_calc")
        assert plan is not None and len(plan.units) >= 10
        ucalc_kcs = reg.iter_subject_kcs("u_calc")
        assert len(ucalc_kcs) >= 400

        # 2a. Textbook edition views hot-mounted live (no restart!)
        ucalc_editions = edition_views.list_editions("u_calc")
        assert len(ucalc_editions) >= 3
        first_ed_id = ucalc_editions[0]["edition_id"]
        outline = edition_views.project_curriculum_outline("u_calc", first_ed_id)
        chapters = [
            ch
            for vol in outline.get("volumes", [])
            for ch in vol.get("chapters", [])
        ]
        assert outline and len(chapters) >= 5

        # 2b. L1-L2 bank spec + offline packs + M0 micro-pack hot-mounted live
        sample_kc = ucalc_kcs[0]
        bank_spec = reg.get_sub_kc_bank_spec(sample_kc.atlas_kc_id)
        assert bank_spec is not None and bank_spec.atlas_kc_id == sample_kc.atlas_kc_id
        assert len(bank_spec.steps) >= 1
        assert (
            offline_tutor_store.get_tutor_tree(sample_kc.atlas_kc_id) is not None
            or offline_tutor_store.get_feynman_card(sample_kc.atlas_kc_id) is not None
            or offline_tutor_store.get_whiteboard_frames(sample_kc.atlas_kc_id) is not None
        )
        m0_pack = stem_placement.load_m0_micro_pack("u_calc")
        assert m0_pack is not None and m0_pack.get("subject_id") == "u_calc"

        # 2c. Real KST adaptive placement session on hot-mounted `u_calc`
        placement_session, first_item = stem_placement.start_placement_session(
            "u_calc",
            registry=reg,
            store_dir=tmp_path / "placement_sessions",
        )
        assert placement_session.subject_id == "u_calc"
        assert first_item is not None and first_item.prompt_zh

        # 2d. Real FSRS / learning progress & error evidence saved in SQLite
        learning_root = tmp_path / "data" / "user" / "learning"
        store = LearningStore(root=learning_root)
        kp = KnowledgePoint(
            id=sample_kc.atlas_kc_id,
            name=sample_kc.name_zh,
            type=KnowledgeType.CONCEPT,
            module_id="u01",
        )
        progress = LearningProgress(
            book_id="u_calc_path_test",
            name="大学高数",
            modules=[LearningModule(id="u01", name="函数与极限", order=1, knowledge_points=[kp])],
            mastery_levels={sample_kc.atlas_kc_id: 0.72},
            repetition_states={
                sample_kc.atlas_kc_id: RepetitionState(
                    next_review_at=1_900_000_000.0,
                    stability=6.5,
                    difficulty=0.35,
                    review_count=3,
                )
            },
            error_records=[
                ErrorRecord(
                    id="err_ucalc_001",
                    question_id="q_lim_01",
                    knowledge_point_id=sample_kc.atlas_kc_id,
                    module_id="u01",
                    error_type=ErrorType.KNOWLEDGE_STRUCTURAL,
                    self_attribution="Forgot left/right limit check",
                )
            ],
            learning_evidence=[
                LearningEvidence(
                    evidence_id="ev_ucalc_001",
                    question_id="q_lim_01",
                    knowledge_point_id=sample_kc.atlas_kc_id,
                    source="mastery_path",
                    result="incorrect",
                    question_target_kc=sample_kc.atlas_kc_id,
                    learner_issue_kc=sample_kc.atlas_kc_id,
                    learner_issue_status="grounded",
                )
            ],
        )
        store.save(progress)

        # 2e. EduGraph read-only queries with ONLY `u_calc` installed (`h_math` uninstalled -> NO 404!)
        search_res = search_concept("极限", registry=reg, pack_manager=mgr)
        assert search_res["total"] >= 1
        assert any(r["subject_id"] == "u_calc" and r["pack_installed"] for r in search_res["results"])

        # Cross-subject bridge from `u_calc` -> `h_math` (uninstalled!)
        skeleton = get_cross_subject_skeleton()
        ucalc_to_hmath = next(
            e
            for e in skeleton["edges"]
            if e["source_subject"] == "u_calc" and e["target_subject"] == "h_math"
        )
        target_hmath_kc = ucalc_to_hmath["target_kc_ids"][0]
        nb = get_prereq_neighborhood(ucalc_to_hmath["source_kc_id"], hops=2, registry=reg, pack_manager=mgr)
        assert nb["found"] is True
        assert any(h["subject_id"] == "h_math" for h in nb["uninstalled_subjects"])
        # Direct lookup of uninstalled `h_math` concept degrades cleanly to skeleton (never 404!)
        nb_uninstalled = get_prereq_neighborhood(
            target_hmath_kc, hops=1, registry=reg, pack_manager=mgr
        )
        assert nb_uninstalled["found"] is True
        assert nb_uninstalled["root"]["source"] == "skeleton"
        assert nb_uninstalled["root"]["pack_installed"] is False
        assert nb_uninstalled["root"]["download_hint"]["subject_id"] == "h_math"

        rem = plan_remediation_path(
            ucalc_to_hmath["source_kc_id"],
            learner_state={target_hmath_kc: 0.2},
            registry=reg,
            pack_manager=mgr,
        )
        assert rem["found"] is True
        assert any(h["subject_id"] == "h_math" for h in rem["uninstalled_subjects"])

        # ── Part 3: Non-destructive uninstall -> 0 loss in SQLite learning store ──
        uninstalled = mgr.uninstall("u_calc")
        assert uninstalled["uninstalled"] is True
        assert uninstalled["freed_bytes"] > 0
        assert uninstalled["learning_progress_preserved"] is True
        assert not reg.is_subject_installed("u_calc")
        assert edition_views.list_editions("u_calc") == []
        assert stem_placement.load_m0_micro_pack("u_calc") is None

        # Verify learning progress, FSRS state, and error evidence have ZERO loss after uninstall!
        reloaded_after_uninstall = store.load("u_calc_path_test")
        assert reloaded_after_uninstall is not None
        assert reloaded_after_uninstall.mastery_levels[sample_kc.atlas_kc_id] == pytest.approx(0.72)
        rep_after = reloaded_after_uninstall.repetition_states[sample_kc.atlas_kc_id]
        assert rep_after.stability == pytest.approx(6.5)
        assert rep_after.review_count == 3
        assert len(reloaded_after_uninstall.error_records) == 1
        assert reloaded_after_uninstall.error_records[0].id == "err_ucalc_001"
        assert len(reloaded_after_uninstall.learning_evidence) == 1
        assert reloaded_after_uninstall.learning_evidence[0].learner_issue_status == "grounded"

        # ── Part 4: R2 returns 500 -> automatic failover to GitHub fallback -> lossless reinstall ──
        r2_state.fail_paths_500.add("/atlas_catalog.json")
        r2_state.fail_paths_500.add(rel_pack_path)

        task2 = mgr.install_blocking("u_calc", force_refresh_catalog=True)
        assert task2.status == "completed", f"GH failover failed: {task2.error_code} {task2.error_message}"
        assert task2.source_used == "github"
        assert reg.is_subject_installed("u_calc")
        assert len(edition_views.list_editions("u_calc")) >= 3

        # Confirm progress/FSRS/errors are 100% intact after reinstall
        reloaded_after_reinstall = store.load("u_calc_path_test")
        assert reloaded_after_reinstall is not None
        assert reloaded_after_reinstall.mastery_levels[sample_kc.atlas_kc_id] == pytest.approx(0.72)
        assert reloaded_after_reinstall.repetition_states[sample_kc.atlas_kc_id].stability == pytest.approx(6.5)
        assert len(reloaded_after_reinstall.error_records) == 1
    finally:
        r2_server.close()
        gh_server.close()


def test_red_team_security_attacks_all_rejected_leaving_v1_intact(
    tmp_path: Path,
    built_ucalc_pack: dict[str, Any],
    stripped_runtime_atlas: dict[str, Any],
) -> None:
    """Red-Team Gate: 8 malicious payloads + mount failure rollback MUST all fail closed
    and keep previously installed v1 100% intact and mounted."""
    atlas_root: Path = stripped_runtime_atlas["atlas_root"]
    reg = AtlasRegistry(v2_root=atlas_root)

    v1_bytes: bytes = built_ucalc_pack["archive_bytes"]
    v1_entry = dict(built_ucalc_pack["entry"])
    v1_rel = f"/packs/v1.2.5/{v1_entry['filename']}"

    server_state = _RangeServerState()
    server = _LocalRangeHTTPServer(server_state)
    packs_root = tmp_path / "data" / "user" / "atlas_packs"

    def _publish_catalog(entry_dict: dict[str, Any]) -> None:
        server_state.files["/atlas_catalog.json"] = json.dumps(
            {
                "schema_version": "lucern.atlas_catalog.v1",
                "version": entry_dict["version"],
                "min_app_version": entry_dict["min_app_version"],
                "packs": [entry_dict],
            }
        ).encode("utf-8")

    try:
        v1_entry["r2_url"] = f"{server.base_url}{v1_rel}"
        v1_entry["github_url"] = ""
        server_state.files[v1_rel] = v1_bytes
        _publish_catalog(v1_entry)

        mgr = AtlasPackManager(
            packs_root=packs_root,
            r2_base_url=server.base_url,
            github_base_url=server.base_url,
            app_version="1.2.5",
            registry_getter=lambda: reg,
            builtin_atlas_dir=atlas_root,
        )
        ok = mgr.install_blocking("u_calc", force_refresh_catalog=True)
        assert ok.status == "completed"
        assert mgr.read_installed_index()["u_calc"]["version"] == "1.2.5"
        v1_kc_count = len(reg.iter_subject_kcs("u_calc"))
        assert v1_kc_count >= 400

        # Prepare an extracted clean copy of v1 to mutate for crafted v2 attacks
        base_extracted = tmp_path / "clean_v1_tree"
        _extract_tar_zst_to_dir(v1_bytes, base_extracted)

        def _assert_v1_intact() -> None:
            idx = mgr.read_installed_index()
            assert idx["u_calc"]["version"] == "1.2.5"
            assert reg.is_subject_installed("u_calc")
            assert len(reg.iter_subject_kcs("u_calc")) == v1_kc_count
            assert not (packs_root / "evil.txt").exists()
            assert not (packs_root.parent / "evil.txt").exists()

        def _serve_attack(tag: str, archive_data: bytes, *, declared_sha: str | None = None, min_app: str = "1.2.1") -> AtlasPackManager:
            rel = f"/packs/attack_{tag}/u_calc-1.2.6.tar.zst"
            server_state.files[rel] = archive_data
            atk_entry = dict(v1_entry)
            atk_entry["version"] = f"1.2.6+{tag}"
            atk_entry["min_app_version"] = min_app
            atk_entry["size_bytes"] = len(archive_data)
            atk_entry["sha256"] = declared_sha if declared_sha is not None else _sha256_bytes(archive_data)
            atk_entry["r2_url"] = f"{server.base_url}{rel}"
            atk_entry["github_url"] = ""
            _publish_catalog(atk_entry)
            return mgr

        # Attack 1: 1-byte tampered archive (whole-archive SHA-256 mismatch)
        tampered_archive = bytearray(v1_bytes)
        tampered_archive[-5] ^= 0xFF
        _serve_attack("1byte_archive", bytes(tampered_archive), declared_sha=v1_entry["sha256"])
        t = mgr.install_blocking("u_calc", force_refresh_catalog=True)
        assert t.status == "failed" and t.error_code in {"checksum_mismatch", "security_rejected"}
        _assert_v1_intact()

        # Attack 2: 1-byte tampered internal JSON (archive SHA matches, SHA256SUMS MUST reject!)
        d2 = tmp_path / "atk_sha256sums"
        shutil.copytree(base_extracted, d2)
        plan_file = d2 / "subjects" / "u_calc" / "curriculum_plan.json"
        plan_file.write_bytes(plan_file.read_bytes() + b" ")
        _serve_attack("1byte_inner", _create_tar_zst_from_dir(d2))
        t = mgr.install_blocking("u_calc", force_refresh_catalog=True)
        assert t.status == "failed" and t.error_code in {"checksum_mismatch", "security_rejected"}
        _assert_v1_intact()

        # Attack 3: Path traversal `../evil.txt` inside tar
        trav_info = tarfile.TarInfo(name="../evil.txt")
        trav_bytes = _create_tar_zst_from_dir(base_extracted, [(trav_info, b"pwned")])
        _serve_attack("traversal", trav_bytes)
        t = mgr.install_blocking("u_calc", force_refresh_catalog=True)
        assert t.status == "failed" and t.error_code == "security_rejected"
        _assert_v1_intact()

        # Attack 4: Symlink member inside tar
        sym_info = tarfile.TarInfo(name="subjects/u_calc/escape_link")
        sym_info.type = tarfile.SYMTYPE
        sym_info.linkname = "../../../../etc/passwd"
        _serve_attack("symlink", _create_tar_zst_from_dir(base_extracted, [(sym_info, None)]))
        t = mgr.install_blocking("u_calc", force_refresh_catalog=True)
        assert t.status == "failed" and t.error_code == "security_rejected"
        _assert_v1_intact()

        # Attack 5: Hardlink member inside tar
        lnk_info = tarfile.TarInfo(name="subjects/u_calc/hard_escape")
        lnk_info.type = tarfile.LNKTYPE
        lnk_info.linkname = "pack_manifest.json"
        _serve_attack("hardlink", _create_tar_zst_from_dir(base_extracted, [(lnk_info, None)]))
        t = mgr.install_blocking("u_calc", force_refresh_catalog=True)
        assert t.status == "failed" and t.error_code == "security_rejected"
        _assert_v1_intact()

        # Attack 6a: `evil.py` bundled inside tar (even with valid SHA256SUMS!)
        d6a = tmp_path / "atk_evil_py"
        shutil.copytree(base_extracted, d6a)
        (d6a / "evil.py").write_text("import os; os.system('echo pwned')\n", encoding="utf-8")
        _rewrite_sha256sums(d6a)
        _serve_attack("evil_py", _create_tar_zst_from_dir(d6a))
        t = mgr.install_blocking("u_calc", force_refresh_catalog=True)
        assert t.status == "failed" and t.error_code == "security_rejected"
        _assert_v1_intact()

        # Attack 6b: Python shebang disguised as `.txt`
        d6b = tmp_path / "atk_shebang"
        shutil.copytree(base_extracted, d6b)
        (d6b / "innocent.txt").write_text("#!/usr/bin/env python3\nprint('pwn')\n", encoding="utf-8")
        _rewrite_sha256sums(d6b)
        _serve_attack("shebang", _create_tar_zst_from_dir(d6b))
        t = mgr.install_blocking("u_calc", force_refresh_catalog=True)
        assert t.status == "failed" and t.error_code == "security_rejected"
        _assert_v1_intact()

        # Attack 7: SVG containing `<script>alert(1)</script>` (even with valid SHA256SUMS!)
        d7 = tmp_path / "atk_svg_xss"
        shutil.copytree(base_extracted, d7)
        (d7 / "subjects" / "u_calc" / "evil_diagram.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
            encoding="utf-8",
        )
        _rewrite_sha256sums(d7)
        _serve_attack("svg_xss", _create_tar_zst_from_dir(d7))
        t = mgr.install_blocking("u_calc", force_refresh_catalog=True)
        assert t.status == "failed" and t.error_code == "security_rejected"
        _assert_v1_intact()

        # Attack 7b: JSON-escaped XSS (\u003cscript\u003e) inside curriculum_plan.json (valid SHA256SUMS!)
        d7b = tmp_path / "atk_json_escaped_xss"
        shutil.copytree(base_extracted, d7b)
        plan_p = d7b / "subjects" / "u_calc" / "curriculum_plan.json"
        raw_plan = plan_p.read_text(encoding="utf-8")
        injected = raw_plan.replace('"u_calc"', '"u_calc\\u003cscript\\u003ealert(1)\\u003c/script\\u003e"', 1)
        plan_p.write_text(injected, encoding="utf-8")
        _rewrite_sha256sums(d7b)
        _serve_attack("json_escaped_xss", _create_tar_zst_from_dir(d7b))
        t = mgr.install_blocking("u_calc", force_refresh_catalog=True)
        assert t.status == "failed" and t.error_code == "security_rejected"
        _assert_v1_intact()

        # Attack 7c: Windows trailing-dot `.py.` bypass inside tar
        dot_info = tarfile.TarInfo(name="subjects/u_calc/evil.py.")
        _serve_attack("trailing_dot_py", _create_tar_zst_from_dir(base_extracted, [(dot_info, b"print(1)\n")]))
        t = mgr.install_blocking("u_calc", force_refresh_catalog=True)
        assert t.status == "failed" and t.error_code == "security_rejected"
        _assert_v1_intact()

        # Attack 7d: Duplicate archive member inside tar
        dup_info = tarfile.TarInfo(name="pack_manifest.json")
        _serve_attack("dup_entry", _create_tar_zst_from_dir(base_extracted, [(dup_info, b"{}")]))
        t = mgr.install_blocking("u_calc", force_refresh_catalog=True)
        assert t.status == "failed" and t.error_code == "security_rejected"
        _assert_v1_intact()

        # Attack 8: `min_app_version` newer than current app version -> PackVersionError
        _serve_attack("future_ver", v1_bytes, min_app="9.9.9")
        with pytest.raises(PackVersionError):
            mgr.start_install("u_calc", force_refresh_catalog=True)
        _assert_v1_intact()

        # Attack 9: Mount failure after valid SHA256SUMS/XSS -> atomic rollback to `.prev` v1!
        d9 = tmp_path / "atk_corrupt_mount"
        shutil.copytree(base_extracted, d9)
        (d9 / "subjects" / "u_calc" / "curriculum_plan.json").write_text(
            "{not valid json!!!", encoding="utf-8"
        )
        _rewrite_sha256sums(d9)
        _serve_attack("mount_fail", _create_tar_zst_from_dir(d9))
        t = mgr.install_blocking("u_calc", force_refresh_catalog=True)
        assert t.status == "failed" and t.error_code == "mount_failed"
        _assert_v1_intact()
    finally:
        server.close()


def test_backup_engine_exports_installed_manifest_only_and_reports_missing_packs(
    tmp_path: Path,
) -> None:
    """Gate: `backup/engine.py` backs up `user/atlas_packs/installed.json`, skips heavy static
    pack payloads, and returns `missing_atlas_packs` on restore."""
    home = tmp_path / "home"
    live = home / "data"
    packs_root = live / "user" / "atlas_packs"
    (packs_root / "packs" / "u_calc" / "1.2.5").mkdir(parents=True)
    (packs_root / ".staging").mkdir(parents=True)
    # Write installed manifest + heavy dummy static pack blob + staging part
    (packs_root / "installed.json").write_text(
        json.dumps(
            {
                "schema_version": "lucern.atlas_packs_installed.v1",
                "packs": {
                    "u_calc": {
                        "subject_id": "u_calc",
                        "version": "1.2.5",
                        "pack_dir": str(packs_root / "packs" / "u_calc" / "1.2.5"),
                        "size_bytes": 3_145_728,
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    (packs_root / "packs" / "u_calc" / "1.2.5" / "heavy_payload.bin").write_bytes(b"X" * (2 * 1024 * 1024))
    (packs_root / ".staging" / "partial.part").write_bytes(b"Y" * 1024)
    (packs_root / "catalog_cache.json").write_text("{}", encoding="utf-8")

    # Minimal valid chat_history.db so backup export runs cleanly
    db = live / "user" / "chat_history.db"
    db.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE t(id INTEGER PRIMARY KEY)")
        conn.commit()

    snapshot = home / "snapshot"
    snapshot.mkdir()
    backup_engine.freeze_snapshot(live, snapshot, "full", lambda: None)
    assert (
        backup_engine.cmd_export(
            SimpleNamespace(
                home=str(home), snapshot=str(snapshot), out=None, profile="full", no_secrets=True
            )
        )
        == 0
    )

    archive = next((home / "backups").glob("*.zip"))
    with ZipFile(archive) as zf:
        names = set(zf.namelist())
        assert "data/user/atlas_packs/installed.json" in names
        assert not any(n.startswith("data/user/atlas_packs/packs/") for n in names)
        assert not any(n.startswith("data/user/atlas_packs/.staging/") for n in names)
        assert "data/user/atlas_packs/catalog_cache.json" not in names

    # Restore into clean stage where static packs are NOT present yet
    dest = home / ("data.restore-stage-" + str(uuid4()))
    assert (
        backup_engine.cmd_prepare_restore(
            SimpleNamespace(home=str(home), zip=str(archive), stage=str(dest))
        )
        == 0
    )
    assert (dest / "user" / "atlas_packs" / "installed.json").is_file()
    missing = backup_engine._missing_atlas_packs(dest)
    assert len(missing) == 1
    assert missing[0]["subject_id"] == "u_calc"
    assert missing[0]["version"] == "1.2.5"

    # Catalog view on restored data dir (without static packs on disk) MUST expose missing_restored_subjects
    empty_atlas = tmp_path / "empty_atlas_restore"
    empty_atlas.mkdir(parents=True)
    for fname in ("atlas_catalog.json", "cross_subject_skeleton.json"):
        (empty_atlas / fname).write_bytes((_ATLAS_SRC / fname).read_bytes())
    zero_reg = AtlasRegistry(v2_root=empty_atlas)
    restored_mgr = AtlasPackManager(
        packs_root=dest / "user" / "atlas_packs",
        app_version="1.2.5",
        registry_getter=lambda: zero_reg,
        offline_only=True,
        builtin_atlas_dir=empty_atlas,
    )
    view = restored_mgr.get_catalog_view()
    assert view["missing_restored_subjects"] == ["u_calc"]


def test_same_path_remount_concurrent_install_r2_corrupt_failover_and_no_islands(
    tmp_path: Path,
    built_ucalc_pack: dict[str, Any],
    stripped_runtime_atlas: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression suite for red-team review findings:
    1. Same-version reinstall (same path re-mount) preserves offline_tutor_store, banks, edition_views, M0 & exam hooks.
    2. Concurrent multi-subject install (u_calc + u_linalg) never drops either entry from installed.json.
    3. R2 serving 1-byte corrupt payload fails over cleanly to valid GitHub Releases archive.
    4. review_workbench static helpers & h_bio_g6._topic_cards work cleanly on stripped runtime (zero islands).
    """
    from deeptutor.learning.atlas.kit_v2.subjects import h_bio_g6
    from deeptutor.services.practice import review_workbench

    atlas_root: Path = stripped_runtime_atlas["atlas_root"]
    reg = AtlasRegistry(v2_root=atlas_root)

    # Build a second real subject pack (u_linalg) so we can run true concurrent multi-subject installs
    dist_linalg = tmp_path / "dist_linalg"
    proc = subprocess.run(
        [
            sys.executable,
            str(_BUILD_PACKS_SCRIPT),
            "--subjects",
            "u_linalg",
            "--version",
            "1.2.5",
            "--min-app-version",
            "1.2.1",
            "--output-dir",
            str(dist_linalg),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    linalg_cat = json.loads((dist_linalg / "atlas_catalog.json").read_text(encoding="utf-8"))
    linalg_entry = dict(linalg_cat["packs"][0])
    linalg_bytes = next(dist_linalg.rglob(linalg_entry["filename"])).read_bytes()

    ucalc_entry = dict(built_ucalc_pack["entry"])
    ucalc_bytes: bytes = built_ucalc_pack["archive_bytes"]

    r2_state = _RangeServerState()
    gh_state = _RangeServerState()
    r2_server = _LocalRangeHTTPServer(r2_state)
    gh_server = _LocalRangeHTTPServer(gh_state)

    try:
        u_rel = f"/packs/1.2.5/{ucalc_entry['filename']}"
        l_rel = f"/packs/1.2.5/{linalg_entry['filename']}"
        ucalc_entry["r2_url"] = f"{r2_server.base_url}{u_rel}"
        ucalc_entry["github_url"] = f"{gh_server.base_url}{u_rel}"
        linalg_entry["r2_url"] = f"{r2_server.base_url}{l_rel}"
        linalg_entry["github_url"] = f"{gh_server.base_url}{l_rel}"

        cat_bytes = json.dumps(
            {
                "schema_version": "lucern.atlas_catalog.v1",
                "version": "1.2.5",
                "min_app_version": "1.2.1",
                "packs": [ucalc_entry, linalg_entry],
            }
        ).encode("utf-8")

        # Corrupt 1 byte of u_calc on R2 while keeping GitHub genuine!
        corrupt_ucalc = bytearray(ucalc_bytes)
        corrupt_ucalc[-7] ^= 0xAA
        r2_state.files["/atlas_catalog.json"] = cat_bytes
        r2_state.files[u_rel] = bytes(corrupt_ucalc)
        r2_state.files[l_rel] = linalg_bytes
        gh_state.files["/atlas_catalog.json"] = cat_bytes
        gh_state.files[u_rel] = ucalc_bytes
        gh_state.files[l_rel] = linalg_bytes

        packs_root = tmp_path / "data" / "user" / "atlas_packs"
        monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
        monkeypatch.setattr("deeptutor.learning.atlas.loader.get_atlas_registry", lambda: reg)
        review_workbench.clear_static_atlas_caches()

        # On stripped runtime before install, h_bio_g6._topic_cards() must NOT crash with FileNotFoundError
        h_bio_g6._topic_cards.cache_clear()
        from deeptutor.learning.atlas.offline_tutor_store import pack_generation

        assert h_bio_g6._topic_cards(pack_generation()) == {}

        mgr = AtlasPackManager(
            packs_root=packs_root,
            r2_base_url=r2_server.base_url,
            github_base_url=gh_server.base_url,
            app_version="1.2.5",
            registry_getter=lambda: reg,
            builtin_atlas_dir=atlas_root,
        )

        # 1. Start BOTH installs concurrently (u_calc hits corrupt R2 -> fails over to GH; u_linalg uses R2)
        t_u = mgr.start_install("u_calc", force_refresh_catalog=True)
        t_l = mgr.start_install("u_linalg", force_refresh_catalog=False)

        deadline = 60.0
        import time as _time

        end = _time.time() + deadline
        while _time.time() < end:
            cu = mgr.get_task(t_u.task_id)
            cl = mgr.get_task(t_l.task_id)
            if (
                cu is not None
                and cl is not None
                and cu.status in {"completed", "failed", "cancelled"}
                and cl.status in {"completed", "failed", "cancelled"}
            ):
                break
            _time.sleep(0.02)

        final_u = mgr.get_task(t_u.task_id)
        final_l = mgr.get_task(t_l.task_id)
        assert final_u is not None and final_u.status == "completed", final_u
        assert final_u.source_used == "github"
        assert final_l is not None and final_l.status == "completed", final_l
        assert final_l.source_used == "r2"

        # BOTH subjects MUST survive in installed.json (no lost-update race!)
        idx = mgr.read_installed_index()
        assert set(idx.keys()) == {"u_calc", "u_linalg"}

        # 2. Same-path re-mount (same-version reinstall) MUST NOT wipe offline/banks/edition/M0 hooks!
        active_ucalc_dir = Path(idx["u_calc"]["active_dir"])
        reg.mount_pack(active_ucalc_dir, eager=False)
        sample_kc = reg.iter_subject_kcs("u_calc")[0]
        assert (active_ucalc_dir / "offline_packs").resolve() in offline_tutor_store.list_registered_pack_roots()
        assert (active_ucalc_dir / "banks").resolve() in reg._mounted_banks_roots
        assert reg.get_sub_kc_bank_spec(sample_kc.atlas_kc_id) is not None
        assert len(edition_views.list_editions("u_calc")) >= 3
        assert stem_placement.load_m0_micro_pack("u_calc") is not None
        assert kaoyan_pack_loader.load_kaoyan_exam_pack() is not None

        # 3. review_workbench static fast path resolves mounted u_calc even when built-in subjects/ is stripped!
        review_workbench.clear_static_atlas_caches()
        resolved_plan = review_workbench._resolve_mounted_subject_plan_path("u_calc")
        assert resolved_plan is not None and resolved_plan.is_file()
        kc_cf_map = review_workbench._get_static_subject_kc_cf_map("u_calc")
        assert sample_kc.atlas_kc_id.casefold() in kc_cf_map

        # Unmounting clears review_workbench caches cleanly
        mgr.uninstall("u_calc")
        assert review_workbench._resolve_mounted_subject_plan_path("u_calc") is None
        assert review_workbench._STATIC_ATLAS_SUMMARIES_CACHE is None
    finally:
        r2_server.close()
        gh_server.close()


def test_mid_download_cancel_releases_lock_and_allows_clean_reinstall(
    tmp_path: Path,
    built_ucalc_pack: dict[str, Any],
    stripped_runtime_atlas: dict[str, Any],
) -> None:
    """Cancelling an in-flight download releases the subject lock cleanly, refuses racing uninstalls
    while busy, and allows a clean subsequent install."""
    import time as _time

    atlas_root: Path = stripped_runtime_atlas["atlas_root"]
    reg = AtlasRegistry(v2_root=atlas_root)
    archive_bytes: bytes = built_ucalc_pack["archive_bytes"]
    entry = dict(built_ucalc_pack["entry"])
    rel_path = f"/packs/cancel/{entry['filename']}"

    download_started = threading.Event()
    release_stream = threading.Event()

    class SlowHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            return

        def do_GET(self) -> None:
            clean = self.path.split("?", 1)[0]
            if clean == rel_path:
                self.send_response(200)
                self.send_header("Content-Length", str(len(archive_bytes)))
                self.send_header("Connection", "close")
                self.end_headers()
                try:
                    # Send first 64KB, signal test, then drip slowly so cancel triggers mid-download
                    self.wfile.write(archive_bytes[:65536])
                    self.wfile.flush()
                    download_started.set()
                    pos = 65536
                    while pos < len(archive_bytes):
                        if not release_stream.is_set():
                            release_stream.wait(timeout=0.05)
                        end_pos = min(len(archive_bytes), pos + 65536)
                        self.wfile.write(archive_bytes[pos:end_pos])
                        self.wfile.flush()
                        pos = end_pos
                except OSError:
                    return
            else:
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.send_header("Connection", "close")
                self.end_headers()

    srv = ThreadingHTTPServer(("127.0.0.1", 0), SlowHandler)
    port = srv.server_address[1]
    t_srv = threading.Thread(target=srv.serve_forever, daemon=True)
    t_srv.start()

    try:
        entry["r2_url"] = f"http://127.0.0.1:{port}{rel_path}"
        entry["github_url"] = ""
        mgr = AtlasPackManager(
            packs_root=tmp_path / "user" / "atlas_packs",
            app_version="1.2.5",
            registry_getter=lambda: reg,
            offline_only=True,
            builtin_atlas_dir=atlas_root,
        )

        task = mgr.start_install("u_calc", catalog_entry_override=entry)
        assert download_started.wait(timeout=10.0), "Download did not start in time"
        cancelled = mgr.cancel_task(task.task_id)
        assert cancelled.status == "cancelled"
        release_stream.set()

        # Wait for background worker to fully unwind and release subject lock
        deadline = _time.time() + 10.0
        while _time.time() < deadline:
            if "u_calc" not in mgr._active_task_by_subject:
                break
            _time.sleep(0.02)
        assert "u_calc" not in mgr._active_task_by_subject
        assert not reg.is_subject_installed("u_calc")
        # Cancelled task MUST NOT leak into _cancel_events
        assert task.task_id not in mgr._cancel_events

        # Subsequent clean install succeeds immediately
        t2 = mgr.install_blocking("u_calc", catalog_entry_override=entry)
        assert t2.status == "completed", t2
        assert reg.is_subject_installed("u_calc")
    finally:
        release_stream.set()
        srv.shutdown()
        srv.server_close()
        t_srv.join(timeout=3.0)
