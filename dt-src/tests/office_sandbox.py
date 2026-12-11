"""Test setup for workspace-local office dependencies and the opt-in native runner."""

from importlib.util import find_spec
from pathlib import Path
import shutil

from deeptutor.services import sandbox
from deeptutor.services.sandbox import service as sandbox_service
from deeptutor.services.sandbox.backends import RestrictedSubprocessBackend
from deeptutor.services.sandbox.config import SandboxSettings
from deeptutor.services.workspace.execution import prepare_workspace_execution_env


def select_native_sandbox(monkeypatch):
    monkeypatch.setattr(
        sandbox_service, "build_backend", lambda settings: RestrictedSubprocessBackend()
    )
    service = sandbox_service.SandboxService(SandboxSettings(allow_subprocess=True))
    monkeypatch.setattr(sandbox, "get_sandbox_service", lambda: service)


def prepare_office_environment(turn_dir: Path, workspace_root: Path, packages: tuple[str, ...]):
    """Install the declared imports offline into the same location as a turn-local pip install."""
    env = prepare_workspace_execution_env(turn_dir, workspace_root=workspace_root)
    target = Path(env["PIP_TARGET"])
    for name in packages:
        spec = find_spec(name)
        assert spec and spec.origin, f"Missing office test dependency {name}"
        if spec.submodule_search_locations:
            shutil.copytree(Path(spec.origin).parent, target / name)
        else:
            shutil.copy2(spec.origin, target)
    return env
