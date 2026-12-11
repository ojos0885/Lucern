import json
from types import SimpleNamespace

from deeptutor.services.embedding.current_projection import current_configuration


def test_projection_reads_existing_catalog_without_saving_or_exposing_secrets(
    tmp_path, monkeypatch
):
    from deeptutor.services.config.model_catalog import ModelCatalogService
    from deeptutor.services.embedding import config

    path = tmp_path / "catalog.json"
    payload = {"services": {"embedding": {"secret": "HIDDEN"}}}
    path.write_text(json.dumps(payload), encoding="utf-8")
    before = path.read_bytes()
    calls = []

    def resolve(*, catalog):
        calls.append(catalog)
        return SimpleNamespace(
            model="qwen3-embedding-0.6b",
            dim=1024,
            batch_size=16,
            provider_mode="local",
            api_key="SECRET",
            base_url="http://SECRET.invalid",
        )

    def forbidden(*args, **kwargs):
        raise AssertionError("Read-only projection must not load/migrate/save catalog")

    monkeypatch.setattr(config, "get_embedding_config", resolve)
    monkeypatch.setattr(ModelCatalogService, "load", forbidden)
    monkeypatch.setattr(ModelCatalogService, "save", forbidden)
    result = current_configuration(path)
    assert calls == [payload]
    assert path.read_bytes() == before
    assert result["embedding"] == {
        "model": "qwen3-embedding-0.6b",
        "dimensions": 1024,
        "batch_size": 16,
        "provider_mode": "local",
    }
    assert "SECRET" not in json.dumps(result)
    assert "HIDDEN" not in json.dumps(result)


def test_missing_or_invalid_catalog_is_unknown_without_creating_files(tmp_path):
    path = tmp_path / "catalog.json"
    assert current_configuration(path)["status"] == "unknown"
    assert not path.exists()
    path.write_text("bad JSON", encoding="utf-8")
    assert current_configuration(path)["status"] == "unknown"
    assert path.read_text(encoding="utf-8") == "bad JSON"


def test_cli_registry_returns_versioned_json_without_probing(monkeypatch, capsys):
    from deeptutor.services.hardware import __main__ as cli

    def forbidden(*args, **kwargs):
        raise AssertionError("Registry listing must not inspect device or settings")

    monkeypatch.setattr(cli, "get_model_recommendations", forbidden)
    monkeypatch.setattr("sys.argv", ["hardware", "--registry"])
    cli.main()
    result = json.loads(capsys.readouterr().out)
    assert result["schema_version"] == 1
    assert result["automatic_configuration_change"] is False
    assert len(result["profiles"]) >= 5
