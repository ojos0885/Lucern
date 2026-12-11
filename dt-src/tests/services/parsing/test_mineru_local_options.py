"""Effective local options must agree with invocation, cache, and scan handling."""

from contextlib import contextmanager
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from deeptutor.services.parsing import cache
from deeptutor.services.parsing.engines.mineru import backend, local
from deeptutor.services.parsing.engines.mineru.config import MinerUConfig, MinerUError
from deeptutor.services.parsing.engines.mineru.engine import MinerUParser
from deeptutor.services.parsing.engines.mineru.local_options import resolve_local_options
from deeptutor.services.parsing.signature import ParserSignature


@pytest.fixture(autouse=True)
def no_backend_override(monkeypatch):
    monkeypatch.delenv("DEEPTUTOR_MINERU_BACKEND", raising=False)


def test_saved_defaults_keep_scanned_pdf_auto_detection():
    options = resolve_local_options(MinerUConfig())
    assert options.cli_args() == [
        "--backend",
        "pipeline",
        "--method",
        "auto",
        "--lang",
        "ch",
        "--formula",
        "true",
        "--table",
        "true",
    ]


@pytest.mark.parametrize("language", ["auto", "ch", "en", "japan", "chinese_cht", "latin"])
def test_cli_language_aliases_share_the_actual_multilingual_model(language):
    parser = MinerUParser()
    cfg = MinerUConfig(language=language)
    assert resolve_local_options(cfg).language == "ch"
    assert parser.signature(cfg) == parser.signature(MinerUConfig(language="ch"))


@pytest.mark.parametrize(
    "changes",
    [
        {"is_ocr": True},
        {"enable_formula": False},
        {"enable_table": False},
        {"language": "korean"},
    ],
)
def test_output_affecting_choices_change_cache_identity(changes):
    assert MinerUParser().signature(MinerUConfig(**changes)).hash() != (
        MinerUParser().signature(MinerUConfig()).hash()
    )


def test_override_is_frozen_for_one_config_and_recorded_as_effective_backend(monkeypatch):
    monkeypatch.setenv("DEEPTUTOR_MINERU_BACKEND", "pipeline")
    config = MinerUConfig(model_version="vlm")
    signature = MinerUParser().signature(config)
    monkeypatch.setenv("DEEPTUTOR_MINERU_BACKEND", "vlm-engine")
    assert resolve_local_options(config).backend == "pipeline"
    assert MinerUParser().signature(config) == signature
    assert dict(signature.params)["backend"] == "pipeline"
    with pytest.raises(MinerUError, match="not supported"):
        resolve_local_options(MinerUConfig())


@pytest.mark.parametrize("model", ["vlm", "unexpected-model"])
def test_unverified_local_model_is_rejected_before_a_subprocess(model, tmp_path, monkeypatch):
    monkeypatch.setattr(
        backend, "parse_document_with_mineru_result", lambda *a, **k: pytest.fail("CLI started")
    )
    with pytest.raises(MinerUError) as caught:
        backend.parse_pdf_to_workdir(
            tmp_path / "sample.pdf", tmp_path / "out", config=MinerUConfig(model_version=model)
        )
    assert caught.value.code == "unsupported_local_backend"


def test_unknown_local_language_is_not_silently_ignored():
    with pytest.raises(MinerUError) as caught:
        resolve_local_options(MinerUConfig(language="unknown-language"))
    assert caught.value.code == "unsupported_local_language"


def test_cloud_signature_is_unchanged_and_does_not_apply_local_policy(monkeypatch):
    monkeypatch.setenv("DEEPTUTOR_MINERU_BACKEND", "unknown-local-backend")
    config = MinerUConfig(mode="cloud", model_version="vlm", language="en", is_ocr=True)
    expected = ParserSignature.build(
        "mineru",
        "cloud:https://mineru.net",
        {
            "mode": "cloud",
            "model_version": "vlm",
            "language": "en",
            "enable_formula": True,
            "enable_table": True,
            "is_ocr": True,
            "segmentation": "source-pages-v1",
            "max_pages_per_part": 180,
        },
    )
    assert MinerUParser().signature(config) == expected


def test_new_signature_preserves_old_ready_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "deeptutor.services.parsing.engines.mineru.engine.package_version", lambda _: "3.4.5"
    )
    old = ParserSignature.build(
        "mineru",
        "3.4.5",
        {
            "mode": "local",
            "model_version": "pipeline",
            "language": "auto",
            "enable_formula": True,
            "enable_table": True,
            "is_ocr": False,
        },
    ).hash()
    old_dir = cache.reserve(tmp_path, "sourcehash", old)
    (old_dir / "book.md").write_text("prior verified parse", encoding="utf-8")
    cache.write_manifest(old_dir, {"signature": old})
    original = {p.relative_to(old_dir): p.read_bytes() for p in old_dir.rglob("*") if p.is_file()}
    new = MinerUParser().signature(MinerUConfig()).hash()
    assert old != new
    assert cache.lookup(tmp_path, "sourcehash", new) is None
    cache.reserve(tmp_path, "sourcehash", new)
    assert cache.lookup(tmp_path, "sourcehash", old) == old_dir
    assert original == {
        p.relative_to(old_dir): p.read_bytes() for p in old_dir.rglob("*") if p.is_file()
    }


def test_backend_forwards_config_options_to_actual_cli_and_writes_effective_metadata(
    tmp_path, monkeypatch
):
    source = tmp_path / "book.pdf"
    source.write_bytes(b"%PDF-1.4")
    seen = {}

    @contextmanager
    def fake_cli(cmd, log_path, env):
        seen.update(cmd=cmd, env=env)
        folder = Path(cmd[cmd.index("-o") + 1]) / "book" / "ocr"
        folder.mkdir(parents=True)
        (folder / "book.md").write_text("# actual CLI fixture", encoding="utf-8")
        log_path.write_text("Processing pages: 100%|x| 2/2", encoding="utf-8")
        yield SimpleNamespace(poll=lambda: 0)

    monkeypatch.setattr(backend, "local_cli_probe", lambda *a: {"found": True, "path": "mineru"})
    monkeypatch.setattr(local, "cli_process", fake_cli)
    monkeypatch.setattr(
        "deeptutor.services.parsing.engines.mineru.models.render_env_overrides",
        lambda: {"MINERU_PDF_RENDER_THREADS": "1"},
    )
    config = MinerUConfig(is_ocr=True, language="korean", enable_formula=False, enable_table=False)
    folder = backend.parse_pdf_to_workdir(source, tmp_path / "out", config=config)
    assert seen["cmd"][5:] == resolve_local_options(config).cli_args()
    assert seen["env"]["MINERU_PDF_RENDER_THREADS"] == "1"
    metadata = json.loads((folder / "deeptutor-local-options.json").read_bytes())
    assert metadata["effective_options"] == resolve_local_options(config).signature_params()
    assert "api_token" not in metadata and "runtime_package_version" in metadata


def test_final_real_progress_line_is_forwarded_despite_throttle(tmp_path, monkeypatch):
    source = tmp_path / "book.pdf"
    source.write_bytes(b"%PDF-1.4")
    seen = []

    @contextmanager
    def fake_cli(cmd, log_path, env):
        folder = Path(cmd[cmd.index("-o") + 1])
        (folder / "book.md").write_text("# parsed", encoding="utf-8")
        log_path.write_bytes(b"Processing pages: 50%|x| 1/2\rProcessing pages: 100%|x| 2/2\r")
        yield SimpleNamespace(poll=lambda: 0)

    monkeypatch.setattr(local, "cli_process", fake_cli)
    result = local.parse_document_with_mineru_result(
        source, tmp_path / "out", cli_command="mineru", on_output=seen.append
    )
    assert result.ok
    assert seen == ["Processing pages: 50%|x| 1/2", "Processing pages: 100%|x| 2/2"]


def test_legacy_pdf_cli_is_rejected_explicitly_without_invalid_flags(tmp_path, monkeypatch):
    source = tmp_path / "book.pdf"
    source.write_bytes(b"%PDF-1.4")
    monkeypatch.setattr(local, "cli_process", lambda *a, **k: pytest.fail("legacy CLI started"))
    result = local.parse_document_with_mineru_result(
        source, tmp_path / "out", cli_command="magic-pdf.exe"
    )
    assert not result.ok and result.reason is local.LocalParseReason.CONFIGURATION
    assert "legacy magic-pdf" in result.detail
    assert not (tmp_path / "out").exists()
