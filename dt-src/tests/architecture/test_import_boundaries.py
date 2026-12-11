from __future__ import annotations

from pathlib import Path
import subprocess
import sys


def test_architecture_boundaries() -> None:
    root = Path(__file__).resolve().parents[2]
    result = subprocess.run(
        [sys.executable, str(root / "scripts" / "check_architecture.py"), "--root", str(root)],
        cwd=root,
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


def test_evaluation_is_an_outer_consumer(tmp_path: Path) -> None:
    from scripts.check_architecture import architecture_violations

    package = tmp_path / "deeptutor"
    for name in ("eval", "services"):
        (package / name).mkdir(parents=True)
    (package / "eval/probe.py").write_text("from deeptutor.api.main import app")
    assert not architecture_violations(tmp_path)

    (package / "services/feature.py").write_text("from deeptutor import eval")
    assert any(
        "must not depend on the evaluation harness" in v for v in architecture_violations(tmp_path)
    )
    (package / "services/feature.py").write_text("from deeptutor.api.main import app")
    assert any("must not depend on API adapters" in v for v in architecture_violations(tmp_path))
