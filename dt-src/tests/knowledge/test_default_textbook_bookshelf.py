from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from deeptutor.knowledge import default_textbook


def test_default_textbook_supports_bookshelf_material_with_or_without_kb_link(
    tmp_path: Path, monkeypatch
) -> None:
    settings_dir = tmp_path / "settings"
    settings_dir.mkdir(parents=True)
    kb_root = tmp_path / "kbs"
    kb_root.mkdir(parents=True)

    interface_file = settings_dir / "interface.json"
    interface_file.write_text(
        json.dumps({"default_knowledge_base": "material:mat_calc_0001"}),
        encoding="utf-8",
    )

    fake_paths = SimpleNamespace(
        get_knowledge_bases_root=lambda: kb_root,
        get_settings_file=lambda name: interface_file,
    )
    monkeypatch.setattr(
        "deeptutor.services.path_service.get_path_service",
        lambda: fake_paths,
    )
    monkeypatch.setattr(
        default_textbook,
        "reading_material_available",
        lambda mid: mid == "mat_calc_0001",
    )

    # 1. Without a vector KB: still valid and grounds via material_id (page-level search)
    assert default_textbook.default_textbook_valid("material:mat_calc_0001") is True
    assert default_textbook.default_textbook_valid("material:missing_id") is False
    with patch("deeptutor.reading.kb_link.knowledge_base_for_material", return_value=None):
        grounding = default_textbook.resolve_default_textbook_grounding()
        assert grounding == {"knowledge_base": None, "material_id": "mat_calc_0001"}
        assert default_textbook.resolve_default_knowledge_base() is None

    # 2. Once indexed into a linked vector KB: mounts BOTH knowledge_base and material_id
    kb_dir = kb_root / "calculus_kb"
    ver_dir = kb_dir / "version-1"
    ver_dir.mkdir(parents=True)
    (kb_dir / "metadata.json").write_text("{}", encoding="utf-8")
    (ver_dir / "docstore.json").write_text("{}", encoding="utf-8")
    (ver_dir / "index_store.json").write_text("{}", encoding="utf-8")

    with patch(
        "deeptutor.reading.kb_link.knowledge_base_for_material",
        return_value="calculus_kb",
    ):
        grounding_linked = default_textbook.resolve_default_textbook_grounding()
        assert grounding_linked == {
            "knowledge_base": "calculus_kb",
            "material_id": "mat_calc_0001",
        }
        assert default_textbook.resolve_default_knowledge_base() == "calculus_kb"
