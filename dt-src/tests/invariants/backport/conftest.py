from pathlib import Path

import pytest

from deeptutor.learning import storage
from deeptutor.services.path_service import PathService


@pytest.fixture(autouse=True)
def private_learning_store(monkeypatch, tmp_path: Path):
    root = tmp_path / "learning-data"
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(root))
    monkeypatch.setattr(storage, "get_path_service", lambda: PathService(root))
