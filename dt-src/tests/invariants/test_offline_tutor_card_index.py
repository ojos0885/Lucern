"""Compare the on-demand tutor card index to all original course pack rows."""

import gzip
import json

import pytest

from deeptutor.learning.atlas import offline_tutor_store as store


@pytest.mark.parametrize("kind", ["trees", "feynman"])
def test_loaded_cards_match_every_shipped_knowledge_point(kind):
    paths = sorted((store._PACKS_ROOT / kind).glob("*.jsonl.gz"))
    assert paths
    for path in paths:
        sid = path.name.split(".")[0]
        with gzip.open(path, "rt", encoding="utf-8") as source:
            expected = [json.loads(line) for line in source if line.strip()]
        index = store._index_tutor_cards(kind, sid)
        assert len(index) == len(expected) > 0
        for row in expected:
            assert store._lookup_tutor_card(index, row["sub_kc_id"]) == row
        assert store._lookup_tutor_card(index, "not.present") is None


def test_mixed_layout_legacy_and_invalid_rows(tmp_path, monkeypatch):
    target = tmp_path / "test.jsonl.gz"
    monkeypatch.setattr(store, "_find_pack_file", lambda *args: target)
    with gzip.open(target, "wb") as fh:
        fh.write(b'{"sub_kc_id":"test.first","value":1}\n{"value":2,"kc_id":"test.other"}\n')
    index = store._index_tutor_cards("trees", "test")
    assert store._lookup_tutor_card(index, "test.first")["value"] == 1
    assert store._lookup_tutor_card(index, "test.other")["value"] == 2
    with gzip.open(target, "wb") as fh:
        fh.write(b'{"sub_kc_id":"test.bad","value":}\n')
        fh.write(b'{"sub_kc_id":"test.wrong","sub_kc_id":"test.other"}\n')
    index = store._index_tutor_cards("feynman", "test")
    assert store._lookup_tutor_card(index, "test.bad") is None
    assert store._lookup_tutor_card(index, "test.wrong") is None
    target.write_bytes(target.read_bytes()[:-6])
    assert not store._index_tutor_cards("feynman", "test")
