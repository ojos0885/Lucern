"""Keep the release used by a fresh desktop in sync with all bundled course links."""

import json
from pathlib import Path

from deeptutor.learning.atlas import pack_manager as manager
from scripts import build_atlas_packs as builder

_ROOT = Path(manager.__file__).parent
_OFFICIAL = "https://github.com/ojos0885/Lucern/releases/download/atlas-packs-v"


def test_every_course_matches_the_desktop_release(tmp_path, monkeypatch):
    raw = json.loads((_ROOT / "atlas_catalog.json").read_text(encoding="utf-8"))
    version = raw["version"]
    base = _OFFICIAL + version
    assert raw["github_base_url"] == base
    assert len(raw["packs"]) == 10
    for pack in raw["packs"]:
        assert pack["version"] == version
        assert pack["github_url"] == f"{base}/{pack['filename']}"
        assert pack["r2_url"] == f"{raw['r2_base_url']}/packs/{version}/{pack['filename']}"
    monkeypatch.delenv("LUCERN_ATLAS_GH_BASE_URL", raising=False)
    monkeypatch.delenv("LUCERN_ATLAS_R2_BASE_URL", raising=False)
    client = manager.AtlasPackManager(packs_root=tmp_path)
    assert client._official_sources
    assert client._github_base_url == base


def test_builder_defaults_to_the_checked_in_curriculum():
    catalog = json.loads((_ROOT / "atlas_catalog.json").read_text(encoding="utf-8"))
    assert builder.DEFAULT_VERSION == catalog["version"]


def test_github_mirror_priority_and_independent_versioning(tmp_path, monkeypatch):
    mirror = "https://school.invalid/term-1"
    monkeypatch.setenv("LUCERN_ATLAS_GH_BASE_URL", mirror + "/")
    env = manager.AtlasPackManager(packs_root=tmp_path)
    assert env._github_base_url == mirror
    assert not env._official_sources
    other = "https://school.invalid/term-2"
    custom = manager.AtlasPackManager(packs_root=tmp_path, github_base_url=other + "/")
    assert custom._github_base_url == other
    assert not custom._official_sources


def test_next_release_needs_no_python_version_bump(tmp_path, monkeypatch):
    from deeptutor.learning.atlas import pack_manifest

    monkeypatch.setattr(pack_manifest, "_ATLAS_ROOT", tmp_path)
    path = tmp_path / "atlas_catalog.json"
    recovery = pack_manifest.bundled_pack_version()
    for damage in (b"\xff", b"{", b"[]", b'{"version":"4/path","packs":[]}'):
        path.write_bytes(damage)
        assert pack_manifest.bundled_pack_version() == recovery
    next_version = recovery + ".1"
    path.write_text(json.dumps({"version": next_version, "packs": []}), encoding="utf-8")
    assert pack_manifest.bundled_pack_version() == next_version


def test_damaged_descriptor_keeps_a_consistent_empty_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr(manager, "_BUNDLED_CATALOG_PATH", tmp_path / "unavailable.json")
    fallback = manager._load_bundled_catalog()
    assert not fallback["packs"]
    assert fallback["version"] == builder.DEFAULT_VERSION
    assert fallback["github_base_url"] == _OFFICIAL + fallback["version"]
