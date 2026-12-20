"""Release invariants for Lucern's PDF stack, optional tools and legal notices."""

import ast
from pathlib import Path, PurePosixPath
import subprocess

import pytest
import yaml

SRC = Path(__file__).resolve().parents[2]
RETIRED = {"fitz", "pymupdf", "pymupdf4llm", "pyte", "edge_tts", "telegram", "gsap"}
PDF_LIBRARIES = {"pypdfium2", "pdfplumber"}
# Offline evaluation dependencies. These exact paths are stripped at the U4 orphan cut.
OFFLINE_FILES = {
    "scripts/dev_forge/build_forge_f.py",
    "tests/scripts/test_flywheel_wave1.py",
    "tests/scripts/test_flywheel_wave2.py",
}
OFFLINE_DIRECTORY = "scripts/colab_gpu/"


def forbidden_imports(path: str, source: bytes) -> list[str]:
    if path in OFFLINE_FILES or path.startswith(OFFLINE_DIRECTORY):
        return []
    forbidden = set(RETIRED)
    if not path.startswith("deeptutor/services/pdf_backend/"):
        forbidden.update(PDF_LIBRARIES)
        if (
            path.startswith(("deeptutor/", "deeptutor_cli/"))
            and "tests" not in PurePosixPath(path).parts
        ):
            forbidden.add("pypdf")
    tree = ast.parse(source, filename=path)
    loaders = {"__import__"}
    modules = {"importlib", "builtins"}
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.append((node.lineno, alias.name))
                if alias.name in {"importlib", "builtins"}:
                    modules.add(alias.asname or alias.name)
        elif isinstance(node, ast.ImportFrom) and not node.level:
            found.append((node.lineno, node.module or ""))
            if node.module in {"importlib", "builtins"}:
                loaders.update(
                    a.asname or a.name
                    for a in node.names
                    if a.name in {"import_module", "__import__"}
                )
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        is_loader = isinstance(fn, ast.Name) and fn.id in loaders
        if isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name):
            is_loader |= fn.value.id in modules and fn.attr in {"import_module", "__import__"}
        target = (
            node.args[0]
            if node.args
            else next((k.value for k in node.keywords if k.arg == "name"), None)
        )
        if is_loader and isinstance(target, ast.Constant) and isinstance(target.value, str):
            found.append((node.lineno, target.value))
    return [
        f"{path}:{line} imports {name}"
        for line, name in found
        if name.split(".", 1)[0] in forbidden
    ]


def test_python_imports_respect_release_boundary():
    # Git's path selection avoids virtual environments, generated packages and evaluation data.
    output = subprocess.check_output(
        [
            "git",
            "ls-files",
            "-co",
            "--exclude-standard",
            "-z",
            "--",
            "*.py",
            ":(exclude)web-v2/**",
            ":(exclude,icase,glob)**/*holdout*/**",
            ":(exclude)dev/**",
            ":(exclude)scripts/colab_gpu/**",
            *[f":(exclude){p}" for p in sorted(OFFLINE_FILES)],
        ],
        cwd=SRC,
    )
    failures = []
    for path in sorted(set(output.decode("utf-8").split("\0")) - {""}):
        file = SRC / path
        if file.is_file():
            failures.extend(forbidden_imports(path, file.read_bytes()))
    assert not failures, "\n" + "\n".join(failures)


@pytest.mark.parametrize(
    ("path", "statement", "blocked"),
    [
        ("deeptutor/reading/extract.py", "import fitz as pdf", True),
        ("deeptutor/reading/export.py", "from pypdf import PdfWriter", True),
        ("deeptutor/services/pdf_backend/reader.py", "from pypdfium2 import raw", False),
        ("deeptutor/services/pdf_backend/reader.py", "from pymupdf import Page", True),
        ("scripts/dev_forge/new.py", "import pymupdf", True),
        ("scripts/dev_forge/build_forge_f.py", "import pymupdf", False),
        ("tests/scripts/test_flywheel_wave1_extra.py", "import pymupdf", True),
        ("tests/scripts/test_flywheel_wave2.py", "import pymupdf", False),
        ("scripts/colab_gpu/prepare.py", "import fitz", False),
        (
            "deeptutor/services/voice/plugin.py",
            "from importlib import import_module as load\nload('edge_tts')",
            True,
        ),
        (
            "deeptutor/utils/input.py",
            "import importlib as libs\nlibs.import_module(name='pdfplumber.page')",
            True,
        ),
        ("tests/example.py", "from pypdf import PdfWriter", False),
    ],
)
def test_boundary_is_exact(path, statement, blocked):
    assert bool(forbidden_imports(path, statement.encode())) == blocked


@pytest.mark.parametrize("name", ["LICENSE", "NOTICE", "THIRD_PARTY_NOTICES.md"])
def test_distributed_legal_files_match_the_repository_bytes(name):
    text = (SRC / name).read_bytes()
    assert text.strip() and text == (SRC.parent / name).read_bytes()


def test_required_ci_gate_and_signed_release_use_the_reviewed_artifact():
    workflows = SRC.parent / ".github/workflows"
    ci = yaml.safe_load((workflows / "ci-pr.yml").read_bytes())["jobs"]
    assert "license-compliance" in ci["ci-gate"]["needs"]
    review = [step.get("run", "") for step in ci["license-compliance"]["steps"]]
    assert any("test_license_and_pdf_boundary.py" in cmd for cmd in review)
    assert any("scripts/check_licenses.py" in cmd and "--sbom-dir" in cmd for cmd in review)
    assert any("emit-desktop-shell-sbom.mjs" in cmd and "--merged-output" in cmd for cmd in review)
    release = yaml.safe_load((workflows / "desktop-release.yml").read_bytes())["jobs"]["build"]
    steps = release["steps"]
    inventory = next(i for i, s in enumerate(steps) if s.get("id") == "inventory")
    attempts = [
        i
        for i, s in enumerate(steps)
        if s.get("uses") == "actions/attest@v4" and s.get("id", "").startswith("attest_sbom_")
    ]
    assert len(attempts) == 3
    attest = attempts[0]
    assert not steps[attempts[-1]].get("continue-on-error", False)
    for index in attempts:
        assert "steps.inventory.outputs.name" in steps[index]["with"]["sbom-path"]
        assert "*-Setup.exe" in steps[index]["with"]["subject-path"]
    upload = next(i for i, s in enumerate(steps) if "gh release upload" in s.get("run", ""))
    assert inventory < attest <= attempts[-1] < upload
    assert "--verify-binary --electron-binary" in steps[inventory]["run"]
    assert "steps.inventory.outputs.name" in steps[attest]["with"]["sbom-path"]
    assert steps[attest]["if"] == steps[upload]["if"] == "env.PUBLISH == 'true'"
    assert release["permissions"]["attestations"] == "write"
