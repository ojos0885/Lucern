"""Published wheel ownership and dependency floors for the modular install."""

from pathlib import Path
import tomllib

import pytest

from build_metadata import optional_dependencies, project_version, source_optional_dependencies
from deeptutor.__version__ import __version__
from deeptutor.modules.catalog import manifests
from packaging.requirements import Requirement
from scripts.sync_module_requirements import generated

ROOT = Path(__file__).resolve().parents[1]


def project(path="pyproject.toml"):
    return tomllib.loads((ROOT / path).read_text(encoding="utf-8"))["project"]


def test_core_and_cli_have_one_code_owner():
    assert project()["dependencies"] == manifests()["core"]["requirements"]
    cli = tomllib.loads(
        (ROOT / "packaging/deeptutor-cli/pyproject.toml").read_text(encoding="utf-8")
    )
    assert set(cli["project"]["dynamic"]) == {"version", "dependencies"}
    assert project_version() == __version__
    assert cli["tool"]["setuptools"]["packages"] == []
    assert "scripts" not in cli["project"]
    for spec in (project(), cli["project"]):
        assert spec["requires-python"] == ">=3.11,<3.15"


def test_vault_crypto_is_a_core_dependency_with_the_intel_mac_wheel_floor():
    crypto = [
        Requirement(raw)
        for raw in project()["dependencies"]
        if Requirement(raw).name == "cryptography"
    ]
    assert [str(req.specifier) for req in crypto] == [">=42.0.0"]


def test_generated_source_dependency_files_are_current():
    for filename, content in generated().items():
        assert (ROOT / "requirements" / filename).read_text(encoding="utf-8") == content


def test_retired_dependencies_are_absent_from_published_packages():
    requirements = {
        Requirement(raw).name.lower()
        for module in manifests().values()
        for raw in module["requirements"]
    }
    assert requirements.isdisjoint({"pyte", "pymupdf4llm"})
    assert "parser-pymupdf4llm" not in manifests()
    assert "parse-pymupdf4llm" not in optional_dependencies()


def test_docling_parser_avoids_source_only_build_dependencies():
    """The official image has no compiler.

    ``format-video`` pulls ``resemblyzer`` -> ``webrtcvad``, which ships only an
    sdist. The document parser does not use Docling's video extras, so keep the
    one-click install runnable in the published image (#2327).
    """
    requirements = manifests()["parser-docling"]["requirements"]
    assert all("format-video" not in requirement for requirement in requirements)


@pytest.mark.parametrize(
    "module,requirement",
    [
        ("core", "typer>=0.9.0"),
        ("core", "tzdata>=2024.1"),
        ("core", "packaging>=24.2"),
        ("core", "loguru>=0.7.3,<1.0.0"),
        ("core", "json-repair>=0.57.0,<1.0.0"),
        ("core", "qrcode>=7.4.2"),
        ("core", "sympy>=1.12.0"),
        ("knowledge", "pageindex>=0.2.10,<0.3.0"),
        ("parsing", "pdfplumber>=0.11.0"),
        ("parsing", "reportlab>=4.0.0"),
        ("parser-markitdown", "markitdown[all]>=0.1.7"),
        ("parser-liteparse", "liteparse>=2.14.2"),
        ("parser-docling", "docling[xbrl]>=2.148.0"),
        ("parser-docling", "docling-slim[format-iwork,format-opendocument]>=2.148.0"),
    ],
)
def test_dependency_floor_belongs_to_its_module(module, requirement):
    assert manifests()[module]["requirements"].count(requirement) == 1
    if module != "core":
        assert requirement not in project()["dependencies"]


def test_default_knowledge_and_historical_reader_dependencies():
    knowledge = {Requirement(raw).name for raw in source_optional_dependencies()["knowledge"]}
    retired = {
        "bm25s",
        "llama-index",
        "llama-index-core",
        "llama-index-retrievers-bm25",
        "faiss-cpu",
        "llama-index-vector-stores-faiss",
        "sentence-transformers",
        "graphrag",
        "lightrag-hku",
    }
    assert knowledge.isdisjoint(retired)
    assert {Requirement(raw).name for raw in source_optional_dependencies()["full"]}.isdisjoint(
        retired
    )
    deleted_extras = {"graphrag", "rag-lightrag", "rag-legacy-faiss", "rag-eval", "rag-rerank"}
    assert deleted_extras.isdisjoint(optional_dependencies())
    assert deleted_extras.isdisjoint(source_optional_dependencies())


def test_windows_parser_worker_dependency_is_scoped():
    win32 = next(
        Requirement(r) for r in manifests()["parsing"]["requirements"] if r.startswith("pywin32")
    )
    assert win32.marker.evaluate({"sys_platform": "win32"})
    assert not win32.marker.evaluate({"sys_platform": "darwin"})
    assert any(r.startswith("psutil") for r in manifests()["core"]["requirements"])


def test_optional_sdk_constraints_remain_intact():
    extras = optional_dependencies()
    for removed in ("rag-lightrag", "graphrag", "rag-legacy-faiss", "rag-eval", "rag-rerank"):
        assert removed not in extras
    assert extras["distributed"] == ["redis>=5.0.0,<7.0.0"]


def test_next_release_pins_every_internal_dependency_to_the_new_version(tmp_path):
    import shutil

    shutil.copy(ROOT / "pyproject.toml", tmp_path)
    (tmp_path / "deeptutor").mkdir()
    (tmp_path / "deeptutor/__version__.py").write_text('__version__ = "9.8.7rc1"\n')
    extras = optional_dependencies(tmp_path)
    internal = [
        Requirement(raw)
        for rows in extras.values()
        for raw in rows
        if Requirement(raw).name.startswith("deeptutor")
    ]
    assert internal
    assert all(str(requirement.specifier) == "==9.8.7rc1" for requirement in internal)
    assert set(Requirement(raw).name for raw in extras["full"]) == {
        row["distribution"]
        for name, row in manifests().items()
        if name not in {"core", "renderer-manim"} and not name.startswith("parser-")
    }


def test_source_extras_install_dependencies_without_module_wheels():
    extras = source_optional_dependencies()
    assert not any(
        Requirement(raw).name.startswith("deeptutor") for rows in extras.values() for raw in rows
    )
    assert set(manifests()["knowledge"]["requirements"]) <= set(extras["knowledge"])
    assert set(manifests()["parsing"]["requirements"]) <= set(extras["parsing"])


@pytest.mark.parametrize("language", ["en", "zh"])
def test_context_summary_prompts_are_core_package_data(language: str) -> None:
    from setuptools import Distribution

    from build_support import CoreBuildPy, owner

    relative = f"deeptutor/agents/chat/prompts/{language}/context_summary_agent.yaml"
    distribution = Distribution()
    distribution.parse_config_files(filenames=[str(ROOT / "pyproject.toml")])
    command = CoreBuildPy(distribution)
    command.ensure_finalized()
    # Exercise package-data globs independently of any cached egg-info manifest.
    command.manifest_files = {}

    assert owner(relative) == "core"
    assert str(ROOT / relative) in command.find_data_files("deeptutor", str(ROOT / "deeptutor"))


def test_distributed_coordination_is_optional():
    from pathlib import Path
    import tomllib

    root = Path(__file__).resolve().parents[1]
    config = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    assert any(
        item.startswith("redis>=")
        for item in config["tool"]["deeptutor"]["optional-dependencies"]["distributed"]
    )
    dependencies = config["project"]["dependencies"]
    assert not any(
        item.lower().startswith(("redis>", "pocketbase", "aiosqlite", "mcp>"))
        for item in dependencies
    )
