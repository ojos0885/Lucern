"""On an offline desktop a missing temporary cache must not truncate learner preferences."""

import hashlib
from pathlib import Path

import pytest

from deeptutor.services.cognition import local_tokenizer as local


def test_windows_cache_normalizes_line_endings_and_still_requires_the_digest(monkeypatch, tmp_path):
    first, second = tuple(local._tables(tmp_path))[:2]
    monkeypatch.setenv("TIKTOKEN_CACHE_DIR", "")
    monkeypatch.setattr(local, "_SHA256", hashlib.sha256(b"IQ== 0\n").hexdigest())
    first.parent.mkdir(parents=True)
    first.write_bytes(b"IQ== 0\r\n")
    assert local._verified_table(tmp_path) == b"IQ== 0\n"
    assert first.read_bytes() == b"IQ== 0\r\n"
    first.write_bytes(b"IQ== 1\r\n")
    assert local._verified_table(tmp_path) is None
    second.parent.mkdir(parents=True)
    second.write_bytes(b"IQ== 0\n")
    assert local._verified_table(tmp_path) == b"IQ== 0\n"


def test_unverified_tokenizer_never_fetches_or_builds_an_encoding(monkeypatch, tmp_path):
    from types import SimpleNamespace

    monkeypatch.setenv("TIKTOKEN_CACHE_DIR", str(tmp_path / "absent"))
    stub = SimpleNamespace(__file__=str(tmp_path / "tiktoken" / "__init__.py"))
    assert local.ordinary_encoding(stub) is None
    assert not (tmp_path / "absent").exists()


def test_ordinary_token_count_uses_local_ranks_and_works_without_network(monkeypatch):
    tiktoken = pytest.importorskip("tiktoken")
    if local._verified_table(Path(tiktoken.__file__).parent.parent) is None:
        pytest.skip("No packaged cl100k table in the minimal SDK")
    monkeypatch.setattr(
        tiktoken, "get_encoding", lambda *_: pytest.fail("unexpected external loader")
    )
    enc = local.ordinary_encoding(tiktoken)
    assert enc.encode_ordinary("hello world") == [15339, 1917]
    assert enc.encode_ordinary("你好") == [57668, 53901]
    assert (
        enc.decode(enc.encode_ordinary("−3x > 15，除以 −3。\nWhat's easy to miss?"))
        == "−3x > 15，除以 −3。\nWhat's easy to miss?"
    )
