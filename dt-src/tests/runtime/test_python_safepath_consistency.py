"""Cross-environment PYTHONSAFEPATH=1 consistency without introducing ModelGo."""

from __future__ import annotations

from pathlib import Path

from deeptutor.services.provider_registry import find_by_name
from deeptutor.utils.subprocess_env import build_sanitized_env


def test_sandbox_sanitized_env_preserves_python_safepath() -> None:
    env = build_sanitized_env(
        {"LANG": "en", "PYTHONSAFEPATH": "1", "PYTHONPATH": "/evil", "OPENAI_API_KEY": "sk-secret"},
        sandbox=True,
    )
    assert env == {"LANG": "en", "PYTHONSAFEPATH": "1"}


def test_launcher_sets_python_safepath_and_does_not_add_modelgo() -> None:
    launcher_src = (
        Path(__file__).resolve().parents[2] / "deeptutor" / "runtime" / "launcher.py"
    ).read_text(encoding="utf-8")
    assert 'common_env["PYTHONSAFEPATH"] = "1"' in launcher_src
    assert find_by_name("modelgo") is None
