import json
from pathlib import Path

import pytest

from deeptutor.api.router_index_fingerprint import router_source_fingerprint, validate_router_index


def test_stale_router_source_cannot_pass_release_guard(tmp_path):
    routers = tmp_path / 'routers'
    routers.mkdir()
    route = routers / 'fixture.py'
    route.write_text('route = 1', encoding='utf8')
    index = tmp_path / 'router_index.json'
    index.write_text(json.dumps({'fingerprint': router_source_fingerprint(tmp_path), 'routers': {'fixture:router': []}}))
    validate_router_index(tmp_path)
    route.write_text('route = 2', encoding='utf8')
    with pytest.raises(ValueError, match='stale'):
        validate_router_index(tmp_path)


def test_server_wheel_build_stops_before_creating_artifacts_with_stale_index(tmp_path, monkeypatch):
    import importlib.util

    source = Path(__file__).resolve().parents[2] / 'scripts/build_modules.py'
    spec = importlib.util.spec_from_file_location('release_builder_test', source)
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    def invalid(_root):
        raise ValueError('fixture stale index')
    monkeypatch.setattr(builder, 'validate_router_index', invalid)
    output = tmp_path / 'wheels'
    with pytest.raises(ValueError, match='stale'):
        builder.build(output, ['server'])
    assert not output.exists()


def test_fingerprint_matches_a_fresh_checkout_and_a_windows_overlay(tmp_path):
    from deeptutor.api.router_index_fingerprint import router_source_fingerprint

    routers = tmp_path / "routers"
    routers.mkdir()
    source = routers / "routes.py"
    original = b"def route():\n    return 1\n"
    source.write_bytes(original)
    expected = router_source_fingerprint(tmp_path)
    source.write_bytes(original.replace(b"\n", b"\r\n"))
    assert router_source_fingerprint(tmp_path) == expected
    source.write_bytes(original.replace(b"1", b"2"))
    assert router_source_fingerprint(tmp_path) != expected
