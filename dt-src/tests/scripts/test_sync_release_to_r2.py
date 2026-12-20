from __future__ import annotations

import hashlib
import importlib.util
from io import BytesIO
import json
from pathlib import Path
import sys

import pytest

from deeptutor.services import app_update

_SCRIPT_PATH = Path(__file__).resolve().parents[2] / "scripts" / "sync_release_to_r2.py"
_SPEC = importlib.util.spec_from_file_location("sync_release_to_r2", _SCRIPT_PATH)
assert _SPEC is not None and _SPEC.loader is not None
sync_mod = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(sync_mod)


class _FakeR2S3Client:
    def __init__(self, initial_latest: dict | None = None) -> None:
        self.calls: list[tuple[str, str, dict]] = []
        self.objects: dict[str, bytes] = {}
        if initial_latest is not None:
            self.objects["latest.json"] = json.dumps(initial_latest).encode("utf-8")

    def get_object(self, *, Bucket: str, Key: str) -> dict:
        if Key not in self.objects:
            raise KeyError(Key)
        return {"Body": BytesIO(self.objects[Key])}

    def upload_file(self, filename: str, bucket: str, key: str, ExtraArgs: dict | None = None) -> None:
        self.objects[key] = Path(filename).read_bytes()
        self.calls.append(("upload_file", key, dict(ExtraArgs or {})))

    def put_object(self, *, Bucket: str, Key: str, Body: bytes, **kwargs) -> None:
        self.objects[Key] = Body
        self.calls.append(("put_object", Key, dict(kwargs)))


def _seed_windows_release_out(out_dir: Path, tag: str = "v1.2.5") -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    ver = tag.removeprefix("v")
    setup_name = f"Lucern-Windows-{tag}-Setup.exe"
    portable_name = f"Lucern-Windows-{tag}-Portable.zip"
    archive_name = f"open-deeptutor-core-{ver}-abcdef123-x64.tar.gz"
    manifest_name = f"Lucern-Runtime-{tag}-windows-x64.manifest.json"
    sbom_name = f"Lucern-{tag}-windows-x64.cdx.json"

    files = {
        setup_name: b"MZ-setup-payload",
        portable_name: b"PK-portable-payload",
        archive_name: b"\x1f\x8b-runtime-archive",
        manifest_name: json.dumps({"formatVersion": 1, "protocolVersion": 1}).encode("utf-8"),
        sbom_name: json.dumps({"bomFormat": "CycloneDX"}).encode("utf-8"),
    }
    sums_lines = []
    for name, data in files.items():
        (out_dir / name).write_bytes(data)
        sums_lines.append(f"{hashlib.sha256(data).hexdigest()}  {name}\n")
    (out_dir / "SHA256SUMS.txt").write_text("".join(sums_lines), encoding="utf-8")

    latest_dir = out_dir / "latest"
    latest_dir.mkdir(parents=True, exist_ok=True)
    (latest_dir / "Lucern-Windows-Setup.exe").write_bytes(files[setup_name])
    (latest_dir / "Lucern-Windows-Portable.zip").write_bytes(files[portable_name])


def test_sync_release_to_r2_uploads_atomically_and_builds_valid_latest_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(app_update, "_current_desktop_target", lambda: ("windows-x64", "win32", "x64"))
    out_dir = tmp_path / "out"
    _seed_windows_release_out(out_dir, tag="v1.2.5")

    fake_s3 = _FakeR2S3Client(
        initial_latest={
            "tag_name": "v1.2.5",
            "assets": [
                {
                    "name": "Lucern-MacOS-Apple-Silicon-v1.2.5.dmg",
                    "browser_download_url": "https://releases.lucern.cc/releases/v1.2.5/Lucern-MacOS-Apple-Silicon-v1.2.5.dmg",
                    "size": 999,
                    "state": "uploaded",
                }
            ],
        }
    )
    commit_sha = "c" * 40
    result = sync_mod.sync_release_to_r2(
        tag="v1.2.5",
        out_dir=out_dir,
        commit_sha=commit_sha,
        release_name="Lucern v1.2.5",
        published_at="2026-12-14T14:00:00Z",
        body="## Highlights\n- R2 release mirror",
        s3_client=fake_s3,
    )

    keys = [key for _, key, _ in fake_s3.calls]
    # Atomic publish guarantee: latest.json MUST be uploaded strictly last!
    assert keys[-1] == "latest.json"
    assert "releases/v1.2.5/Lucern-Windows-v1.2.5-Setup.exe" in keys[:-1]
    assert "releases/v1.2.5/SHA256SUMS.txt" in keys[:-1]
    assert "releases/v1.2.5/Lucern-Runtime-v1.2.5-windows-x64.manifest.json" in keys[:-1]
    assert "latest/Lucern-Windows-Setup.exe" in keys[:-1]
    assert "latest/Lucern-Windows-Portable.zip" in keys[:-1]

    # latest.json cache control is short while versioned binaries are immutable
    latest_call = fake_s3.calls[-1]
    assert latest_call[2]["CacheControl"] == "public, max-age=60"
    setup_call = next(c for c in fake_s3.calls if c[1].endswith("Lucern-Windows-v1.2.5-Setup.exe"))
    assert "immutable" in setup_call[2]["CacheControl"]

    # latest.json parses cleanly through app_update._release_from_payload and preserves same-tag macOS asset
    manifest = json.loads(fake_s3.objects["latest.json"].decode("utf-8"))
    assert manifest["commit_sha"] == commit_sha
    assert manifest["r2_base_url"] == "https://releases.lucern.cc"
    asset_names = {a["name"] for a in manifest["assets"]}
    assert "Lucern-MacOS-Apple-Silicon-v1.2.5.dmg" in asset_names
    assert "Lucern-Windows-v1.2.5-Setup.exe" in asset_names
    assert "SHA256SUMS.txt" in asset_names

    parsed = app_update._release_from_payload(manifest)
    assert parsed.version == "1.2.5"
    assert parsed.installer_ready is True
    assert parsed.runtime_ready is True
    assert parsed.installer_url == "https://releases.lucern.cc/releases/v1.2.5/Lucern-Windows-v1.2.5-Setup.exe"
    assert parsed.checksums_url == "https://releases.lucern.cc/releases/v1.2.5/SHA256SUMS.txt"
    assert result["asset_count"] == len(manifest["assets"])


def test_sync_release_to_r2_mirrors_store_msix_without_polluting_latest_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(app_update, "_current_desktop_target", lambda: ("windows-x64", "win32", "x64"))
    out_dir = tmp_path / "out"
    _seed_windows_release_out(out_dir, tag="v1.4.1")
    (out_dir / "Lucern-Windows-v1.4.1-Store.msix").write_bytes(b"PK-msix-store-payload")

    fake_s3 = _FakeR2S3Client()
    result = sync_mod.sync_release_to_r2(
        tag="v1.4.1",
        out_dir=out_dir,
        commit_sha="a" * 40,
        s3_client=fake_s3,
    )
    assert "store-submissions/v1.4.1/Lucern-Windows-v1.4.1-Store.msix" in result["uploaded_keys"]
    latest_names = {a["name"] for a in result["latest_manifest"]["assets"]}
    assert "Lucern-Windows-v1.4.1-Store.msix" not in latest_names


def test_release_mirror_checks_all_subjects_before_any_upload_and_isolates_latest(
    tmp_path, monkeypatch
):
    out = tmp_path / "out"
    _seed_windows_release_out(out)
    folder = out / "curriculum"
    folder.mkdir()
    catalog = json.loads(sync_mod._PACK_CATALOG.read_text(encoding="utf-8"))
    for row in catalog["packs"]:
        content = row["subject_id"].encode()
        row.update(size_bytes=len(content), sha256=hashlib.sha256(content).hexdigest())
        (folder / row["filename"]).write_bytes(content)
    pinned = tmp_path / "catalog.json"
    pinned.write_text(json.dumps(catalog))
    monkeypatch.setattr(sync_mod, "_PACK_CATALOG", pinned)
    client = _FakeR2S3Client()
    options = dict(tag="v1.2.5", out_dir=out, s3_client=client, curriculum_dir=folder)
    last = folder / catalog["packs"][-1]["filename"]
    last.write_bytes(b"x" * len(content))
    with pytest.raises(ValueError, match="mismatched curriculum"):
        sync_mod.sync_release_to_r2(**options)
    assert not client.calls
    last.write_bytes(content)
    (folder / "unlisted.tar.zst").write_bytes(b"not part of this release")
    result = sync_mod.sync_release_to_r2(**options)
    uploads = [k for k in result["uploaded_keys"] if k.startswith("packs/")]
    assert len(uploads) == 10
    assert all("unlisted" not in k for k in uploads)
    assert result["uploaded_keys"][-1] == "latest.json"
    assert b".tar.zst" not in client.objects["latest.json"]
