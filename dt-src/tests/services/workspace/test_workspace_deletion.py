from __future__ import annotations

import os
from pathlib import Path

import pytest

from deeptutor.services.workspace import WorkspaceError
from tests.services.workspace.test_chat_workspaces import service as service


def test_delete_refuses_redirected_managed_folder_and_preserves_catalog(service):
    source = service.create_workspace("Delete this workspace")
    other = service.create_workspace("Keep this workspace")
    source_path, other_path = Path(source["path"]), Path(other["path"])
    keep = other_path / "keep.txt"
    keep.write_text("unrelated learning data", encoding="utf-8")
    source_path.rename(source_path.with_name(source_path.name + "-original"))
    if os.name == "nt":
        import _winapi

        _winapi.CreateJunction(str(other_path), str(source_path))
    else:
        source_path.symlink_to(other_path, target_is_directory=True)

    with pytest.raises(WorkspaceError):
        service.delete_workspace(source["workspace_id"], delete_files=True)

    assert keep.read_text(encoding="utf-8") == "unrelated learning data"
    assert service._registration(source["workspace_id"]) is not None
    assert service._registration(other["workspace_id"]) is not None


def test_delete_files_failure_does_not_forget_workspace(service, monkeypatch):
    from deeptutor.services.workspace import catalog

    row = service.create_workspace("Locked folder")
    keep = Path(row["path"]) / "locked.txt"
    keep.write_text("still present", encoding="utf-8")

    def locked(*args, **kwargs):
        raise PermissionError("File is in use")

    monkeypatch.setattr(catalog.shutil, "rmtree", locked)
    with pytest.raises(WorkspaceError):
        service.delete_workspace(row["workspace_id"], delete_files=True)
    assert service._registration(row["workspace_id"]) is not None
    assert keep.read_text(encoding="utf-8") == "still present"


def test_delete_legacy_workspace_does_not_reappear_on_refresh(service, tmp_path):
    folder = tmp_path / "legacy-folder"
    folder.mkdir()
    keep = folder / "keep.txt"
    keep.write_text("external data", encoding="utf-8")
    binding = service.set_workspace(folder)
    assert any(r["workspace_id"] == binding.workspace_id for r in service.list_workspaces())

    result = service.delete_workspace(binding.workspace_id)

    assert result["deleted"] is True
    assert all(r["workspace_id"] != binding.workspace_id for r in service.list_workspaces())
    assert service.current_binding().is_default
    assert keep.read_text(encoding="utf-8") == "external data"


def test_delete_foreign_registration_preserves_files(service, tmp_path):
    from deeptutor.multi_user.context import reset_current_user, set_current_user
    from deeptutor.multi_user.models import CurrentUser, UserScope

    row = service.create_workspace("Owner's workspace")
    token = set_current_user(CurrentUser("other", "Other", "admin", UserScope("admin", "other", tmp_path)))
    try:
        with pytest.raises(WorkspaceError, match="not found"):
            service.delete_workspace(row["workspace_id"], delete_files=True)
    finally:
        reset_current_user(token)
    assert Path(row["path"]).is_dir()
    assert service._registration(row["workspace_id"]) is not None
