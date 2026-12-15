"""Track 1 tests: asset_path_resolver, Tier-3 local_packs, TarSlip guard, opus lookup, and hygiene gates."""

from __future__ import annotations

import ast
import asyncio
import hashlib
import io
import json
from pathlib import Path
import sys
import tarfile
from types import SimpleNamespace

import pytest

from deeptutor.api.routers import voice as voice_router
from deeptutor.services import asset_path_resolver
from deeptutor.services.voice import local_packs

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPTS_DIR = REPO_ROOT / "dt-src" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import check_repo_hygiene  # noqa: E402
import sync_cloud_assets  # noqa: E402


def test_asset_path_resolver_is_strictly_headless() -> None:
    src = Path(asset_path_resolver.__file__).read_text(encoding="utf-8")
    tree = ast.parse(src, filename=asset_path_resolver.__file__)
    forbidden: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                mod = alias.name
                if mod == "deeptutor.api" or mod.startswith("deeptutor.api.") or mod.split(".")[0] in {"fastapi", "electron"}:
                    forbidden.append(mod)
        elif isinstance(node, ast.ImportFrom) and node.module:
            mod = node.module
            if mod == "deeptutor.api" or mod.startswith("deeptutor.api.") or mod.split(".")[0] in {"fastapi", "electron"}:
                forbidden.append(mod)
    assert forbidden == []


def test_asset_path_resolver_traversal_guard_and_priorities(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    forge_root = tmp_path / "forge"
    runtime_home = tmp_path / "runtime"
    (forge_root / "s2e_multimodal_v3_and_classroom").mkdir(parents=True)
    (runtime_home / "model_cache" / "whiteboard_audio" / "v1").mkdir(parents=True)

    forge_file = forge_root / "s2e_multimodal_v3_and_classroom" / "manifest.json"
    forge_file.write_text('{"ok": true}', encoding="utf-8")
    cache_file = runtime_home / "model_cache" / "whiteboard_audio" / "v1" / "clip.opus"
    cache_file.write_bytes(b"OggS")

    # 1. Traversal / null byte / absolute path guards
    for bad in (
        "../secret.gguf",
        "sub/../../secret.gguf",
        "bad\x00path.opus",
        "/etc/passwd",
        "C:\\Windows\\System32\\cmd.exe",
    ):
        with pytest.raises(ValueError):
            asset_path_resolver.resolve_asset_path(
                "whiteboard-audio-1212",
                forge_relpath=bad,
                install_dir_rel="model_cache/whiteboard_audio/v1",
                runtime_home=runtime_home,
            )
        with pytest.raises(ValueError):
            asset_path_resolver.resolve_asset_path(
                "whiteboard-audio-1212",
                forge_relpath="s2e_multimodal_v3_and_classroom/manifest.json",
                install_dir_rel=bad,
                runtime_home=runtime_home,
            )
        with pytest.raises(ValueError):
            asset_path_resolver.resolve_asset_path(
                "whiteboard-audio-1212",
                forge_relpath="s2e_multimodal_v3_and_classroom",
                install_dir_rel="model_cache/whiteboard_audio/v1",
                relpath=bad,
                runtime_home=runtime_home,
            )

    # 2. Priority 1: LUCERN_DEV_FORGE_ROOT direct mount (readonly, 0 copy)
    monkeypatch.setenv("LUCERN_DEV_FORGE_ROOT", str(forge_root))
    res_forge = asset_path_resolver.resolve_asset_path(
        "whiteboard-audio-1212",
        forge_relpath="s2e_multimodal_v3_and_classroom/manifest.json",
        install_dir_rel="model_cache/whiteboard_audio/v1",
        runtime_home=runtime_home,
    )
    assert res_forge["resolved"] is True
    assert res_forge["source"] == "forge_direct_mount"
    assert res_forge["path"] == forge_file.resolve()
    assert res_forge["readonly"] is True
    assert res_forge["copy_performed"] is False
    assert res_forge["download_hint"] is None

    # 3. Priority 2: Runtime cache fallback when forge does not contain the asset
    res_cache = asset_path_resolver.resolve_asset_path(
        "whiteboard-audio-1212",
        forge_relpath="missing_in_forge",
        install_dir_rel="model_cache/whiteboard_audio/v1",
        relpath="clip.opus",
        runtime_home=runtime_home,
    )
    assert res_cache["resolved"] is True
    assert res_cache["source"] == "runtime_cache"
    assert res_cache["path"] == cache_file.resolve()
    assert res_cache["readonly"] is False
    assert res_cache["copy_performed"] is False

    # 4. Priority 2 via %LOCALAPPDATA%\Lucern when runtime_home arg omitted
    local_app = tmp_path / "LocalAppData"
    lucern_cache = local_app / "Lucern" / "model_cache" / "llm" / "lucern-tutor-4b-v2"
    lucern_cache.mkdir(parents=True)
    gguf_stub = lucern_cache / "model.gguf"
    gguf_stub.write_bytes(b"GGUF")
    monkeypatch.delenv("LUCERN_DEV_FORGE_ROOT", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(local_app))
    res_localappdata = asset_path_resolver.resolve_asset_path(
        "lucern-tutor-4b-v2-q4km",
        forge_relpath="nonexistent",
        install_dir_rel="model_cache/llm/lucern-tutor-4b-v2",
        relpath="model.gguf",
    )
    assert res_localappdata["resolved"] is True
    assert res_localappdata["source"] == "runtime_cache"
    assert res_localappdata["path"] == gguf_stub.resolve()

    # 5. Priority 3: Structured miss
    res_miss = asset_path_resolver.resolve_asset_path(
        "lucern-vl-8b-v2-q4km",
        forge_relpath="nonexistent",
        install_dir_rel="model_cache/vlm/lucern-vl-8b-v2",
        runtime_home=runtime_home,
        download_hint="Mount LUCERN_DEV_FORGE_ROOT or download from Drive.",
    )
    assert res_miss == {
        "resolved": False,
        "source": "missing",
        "path": None,
        "readonly": False,
        "copy_performed": False,
        "install_pack_id": "lucern-vl-8b-v2-q4km",
        "download_hint": "Mount LUCERN_DEV_FORGE_ROOT or download from Drive.",
    }


def test_local_packs_catalog_tier3_entries_and_voice_schema_validation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LUCERN_VOICE_PACK_CACHE_DIR", str(tmp_path))
    local_packs._load_pack_catalog.cache_clear()
    local_packs._RUNTIME_STATES.clear()

    packs = local_packs.list_local_voice_packs()
    by_id = {p["pack_id"]: p for p in packs}

    assert packs[0]["pack_id"] == "kokoro-v1.1-zh-q8"
    expected_totals = {
        "audio-briefings-v1": 117575680,
        "audio-briefings-v2": 56944640,
        "whiteboard-audio-1212": 131932160,
        "lucern-tutor-4b-v2-q4km": 2497280704,
        "lucern-vl-8b-v1-q4km": 6186815008,
    }
    for pid, expected_bytes in expected_totals.items():
        assert pid in by_id, f"Missing registered Tier-3 pack {pid}"
        assert by_id[pid]["total_bytes"] == expected_bytes
        assert by_id[pid]["license_spdx"] == "Apache-2.0"
        assert by_id[pid]["gpl_free_verified"] is True
        # Must validate strictly against voice router's extra="forbid" Pydantic models
        model = voice_router._to_pack_model(by_id[pid])
        assert model.pack_id == pid

    # Empty mirrors must return [] and never construct bogus HF resolve/0000... URLs
    monkeypatch.setenv("HF_ENDPOINT", "https://hf-mirror.com")
    assert local_packs._mirror_bases(by_id["whiteboard-audio-1212"]) == []
    assert local_packs._mirror_bases(by_id["lucern-vl-8b-v1-q4km"]) == []


@pytest.mark.asyncio
async def test_pack_install_dir_install_dir_rel_and_manual_drive_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("LUCERN_VOICE_PACK_CACHE_DIR", raising=False)
    local_packs._load_pack_catalog.cache_clear()
    local_packs._RUNTIME_STATES.clear()

    import deeptutor.multi_user.paths as paths_mod

    monkeypatch.setattr(
        paths_mod,
        "get_admin_path_service",
        lambda: SimpleNamespace(workspace_root=tmp_path),
    )

    wb_dir = local_packs.pack_install_dir("whiteboard-audio-1212")
    assert wb_dir == (tmp_path / "model_cache" / "whiteboard_audio" / "v1").resolve()

    await local_packs._run_install("whiteboard-audio-1212", asyncio.Event())
    status = local_packs.get_pack_status("whiteboard-audio-1212")["runtime_state"]
    assert status["status"] == "not_installed"
    assert status["error_code"] == "forge_or_drive_pack_manual"


def _make_tar_bytes(entries: list[tuple[str, bytes]]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        for name, data in entries:
            info = tarfile.TarInfo(name=name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def test_safe_extract_tar_blocks_tarslip_and_symlinks(tmp_path: Path) -> None:
    dest = tmp_path / "extract_dest"
    dest.mkdir()

    # 1. Valid archive extracts cleanly
    good_tar = tmp_path / "good.tar"
    good_tar.write_bytes(
        _make_tar_bytes([("h_bio/h_bio.u01.t01_f1_zh.opus", b"OggS-good")])
    )
    extracted = local_packs.safe_extract_tar(good_tar, dest)
    assert len(extracted) == 1
    assert (dest / "h_bio" / "h_bio.u01.t01_f1_zh.opus").read_bytes() == b"OggS-good"

    # 2. Traversal ../ escape
    bad_rel_tar = tmp_path / "bad_rel.tar"
    bad_rel_tar.write_bytes(_make_tar_bytes([("../escaped.opus", b"evil")]))
    with pytest.raises(ValueError):
        local_packs.safe_extract_tar(bad_rel_tar, dest)
    assert not (tmp_path / "escaped.opus").exists()

    # 3. Absolute path
    bad_abs_tar = tmp_path / "bad_abs.tar"
    bad_abs_tar.write_bytes(_make_tar_bytes([("/etc/passwd", b"evil")]))
    with pytest.raises(ValueError):
        local_packs.safe_extract_tar(bad_abs_tar, dest)

    # 4. Symlink member
    bad_sym_tar = tmp_path / "bad_sym.tar"
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        sym = tarfile.TarInfo(name="link.opus")
        sym.type = tarfile.SYMTYPE
        sym.linkname = "/etc/passwd"
        tf.addfile(sym)
    bad_sym_tar.write_bytes(buf.getvalue())
    with pytest.raises(ValueError):
        local_packs.safe_extract_tar(bad_sym_tar, dest)


def test_post_extraction_tar_readiness_and_multi_rule_opus_resolution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tar_payload = _make_tar_bytes(
        [
            ("h_bio_h_bio.u01.t01_zh.opus", b"OggS-1"),
            ("h_bio/h_bio.u01.t01_f2_zh.opus", b"OggS-2"),
            ("intl/intl_ap_calc_bc/intl_ap_calc_bc.u01.k01_f1_en.opus", b"OggS-3"),
            ("u_calc.u01_zh.opus", b"OggS-4"),
        ]
    )
    tar_sha = hashlib.sha256(tar_payload).hexdigest()
    pack_id = "synthetic-audio-pack"
    spec = {
        "schema_version": 1,
        "asset_domain": "whiteboard_audio",
        "pack_id": pack_id,
        "display_name": {"zh": "test", "en": "test"},
        "engine": "prebaked_opus",
        "license_spdx": "Apache-2.0",
        "gpl_free_verified": True,
        "revision": "1" * 40,
        "source_repo": "lucern-ai/test-audio",
        "mirrors": [],
        "total_bytes": len(tar_payload),
        "min_ram_gb": 4,
        "sample_rate": 24000,
        "languages": ["zh", "en"],
        "voices": [],
        "files": [
            {
                "relative_path": "shard.tar",
                "size_bytes": len(tar_payload),
                "sha256": tar_sha,
            }
        ],
        "install_dir_rel": "model_cache/whiteboard_audio/test",
    }

    monkeypatch.delenv("LUCERN_VOICE_PACK_CACHE_DIR", raising=False)
    monkeypatch.setattr(local_packs, "_load_pack_catalog", lambda: {pack_id: spec})
    monkeypatch.setattr(local_packs, "_RUNTIME_STATES", {})
    import deeptutor.multi_user.paths as paths_mod

    monkeypatch.setattr(
        paths_mod,
        "get_admin_path_service",
        lambda: SimpleNamespace(workspace_root=tmp_path),
    )

    pack_dir = local_packs.pack_install_dir(pack_id)
    pack_dir.mkdir(parents=True, exist_ok=True)
    tar_path = pack_dir / "shard.tar"
    tar_path.write_bytes(tar_payload)

    extracted = local_packs.extract_tar_pack(pack_id, remove_tars=True)
    assert len(extracted) == 4
    assert not tar_path.exists()
    assert local_packs.is_local_voice_pack_ready(pack_id) is True
    assert local_packs.verify_local_voice_pack(pack_id) == (True, None)

    # All 4 opus naming conventions resolve cleanly
    p1 = local_packs.resolve_audio_clip_path(
        pack_dir, subject_id="h_bio", topic_id="h_bio.u01.t01", lang="zh"
    )
    assert p1 == (pack_dir / "h_bio_h_bio.u01.t01_zh.opus").resolve()

    p2 = local_packs.resolve_audio_clip_path(
        pack_dir, subject_id="h_bio", topic_id="h_bio.u01.t01", frame_index=2, lang="zh"
    )
    assert p2 == (pack_dir / "h_bio" / "h_bio.u01.t01_f2_zh.opus").resolve()

    p3 = local_packs.resolve_audio_clip_path(
        pack_dir,
        course_id="intl_ap_calc_bc",
        kc_id="intl_ap_calc_bc.u01.k01",
        frame_index=1,
        lang="en",
    )
    assert p3 == (pack_dir / "intl" / "intl_ap_calc_bc" / "intl_ap_calc_bc.u01.k01_f1_en.opus").resolve()

    p4 = local_packs.resolve_audio_clip_path(pack_dir, unit_id="u_calc.u01", lang="zh")
    assert p4 == (pack_dir / "u_calc.u01_zh.opus").resolve()

    # Removing extracted .opus files invalidates readiness
    for f in extracted:
        f.unlink()
    assert local_packs.is_local_voice_pack_ready(pack_id) is False


def test_sync_cloud_assets_latex_braces_and_hygiene_gates(tmp_path: Path) -> None:
    # Nested LaTeX subscript/superscript braces like E_{p\text{弹}} must pass
    valid_row = {
        "sub_kc_id": "h_phys.u05.t03.s2",
        "param_keys": ["p"],
        "sample_params_0": {"p": "2m"},
        "diagram_svg": (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 360 220">'
            "<text>W_{\\text{弹}}=-Δ E_{p\\text{弹}} {p}</text></svg>"
        ),
    }
    sync_cloud_assets._validate_diagram_v2_row(valid_row, asset_id="test", row_idx=0)

    # Genuine unresolved placeholder still fails
    bad_row = {
        "sub_kc_id": "h_phys.u05.t03.s2",
        "diagram_svg": '<svg xmlns="http://www.w3.org/2000/svg"><text>{missing_var}</text></svg>',
    }
    with pytest.raises(sync_cloud_assets.AssetSyncError) as exc_info:
        sync_cloud_assets._validate_diagram_v2_row(bad_row, asset_id="test", row_idx=0)
    assert exc_info.value.code == 5

    # Binary blocking in sync_cloud_assets & check_repo_hygiene
    for ext in (".gguf", ".opus", ".bin", ".safetensors"):
        bad_dir = tmp_path / f"dir_{ext}"
        bad_dir.mkdir()
        (bad_dir / f"weight{ext}").write_bytes(b"0")
        with pytest.raises(sync_cloud_assets.AssetSyncError) as bin_exc:
            sync_cloud_assets._scan_hygiene_no_binaries(bad_dir)
        assert bin_exc.value.code == 6
        assert check_repo_hygiene.violation(f"dt-src/model{ext}") is not None
        assert check_repo_hygiene.violation(f"dt-src/model{ext.upper()}") is not None

    # .gitignore rules
    gitignore_text = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
    for token in ("*.gguf", "*.opus", "*.bin", "*.safetensors", "model_cache/"):
        assert token in gitignore_text

    # Hydrated Tier-2 shards must all exist and stay <= MAX_SHARD_BYTES (retired intl dir absent)
    packs_root = REPO_ROOT / "dt-src" / "deeptutor" / "learning" / "atlas" / "offline_packs"
    for subdir in ("diagrams_v2", "whiteboard_frames", "kaoyan_packs"):
        shards = sorted((packs_root / subdir).glob("*.jsonl.gz"))
        assert shards, f"Expected hydrated shards in {subdir}"
        for shard in shards:
            assert shard.stat().st_size <= sync_cloud_assets.MAX_SHARD_BYTES
    intl_dir = packs_root / "international_bilingual"
    assert not (intl_dir.is_dir() and list(intl_dir.glob("*.jsonl.gz")))


def test_offline_tutor_store_diagrams_v2_all_1007_rows_render_cleanly() -> None:
    import gzip

    from deeptutor.learning.atlas import offline_tutor_store as store

    store.clear_caches()
    # Direct regression for nested LaTeX braces (W_{\text{弹}}=-Δ E_{p\text{弹}})
    phys_diag = store.get_diagram_v2("h_phys.u05.t03.s2", require_visual_quality=False)
    assert phys_diag is not None
    assert "<svg" in phys_diag["rendered_svg"].lower()

    diagrams_dir = (
        REPO_ROOT / "dt-src" / "deeptutor" / "learning" / "atlas" / "offline_packs" / "diagrams_v2"
    )
    rendered_count = 0
    for shard in sorted(diagrams_dir.glob("*.jsonl.gz")):
        with gzip.open(shard, "rt", encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                row = json.loads(line)
                kc_id = str(row.get("sub_kc_id") or row.get("atlas_kc_id") or row.get("kc_id") or "").strip()
                assert kc_id, f"Missing kc_id in {shard.name}"
                rec = store.get_diagram_v2(kc_id, require_visual_quality=False)
                assert rec is not None, f"get_diagram_v2 returned None for {kc_id}"
                assert "<svg" in rec["rendered_svg"].lower(), f"Invalid rendered_svg for {kc_id}"
                rendered_count += 1
    assert rendered_count >= 1137
