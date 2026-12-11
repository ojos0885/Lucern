"""write_secret_text must never leave a secret readable by other users."""

from __future__ import annotations

import os
import stat

import pytest

from deeptutor.utils.secret_files import (
    SECRET_FILE_MODE,
    write_secret_text,
)

posix_only = pytest.mark.skipif(
    os.name != "posix", reason="POSIX permission bits are not modelled on Windows"
)


def test_writes_the_content(tmp_path):
    target = tmp_path / "secret.txt"
    write_secret_text(target, "token-value")
    assert target.read_text(encoding="utf-8") == "token-value"


def test_creates_missing_parent(tmp_path):
    target = tmp_path / "nested" / "deeper" / "secret.txt"
    write_secret_text(target, "token-value")
    assert target.exists()


@posix_only
def test_file_is_owner_only(tmp_path):
    target = tmp_path / "secret.txt"
    write_secret_text(target, "token-value")
    assert stat.S_IMODE(target.stat().st_mode) == SECRET_FILE_MODE


@posix_only
def test_replaces_a_wide_open_leftover(tmp_path):
    """O_CREAT does not narrow an existing file, so a leftover must be replaced."""
    target = tmp_path / "secret.txt"
    target.write_text("old", encoding="utf-8")
    target.chmod(0o644)

    write_secret_text(target, "new")

    assert target.read_text(encoding="utf-8") == "new"
    assert stat.S_IMODE(target.stat().st_mode) == SECRET_FILE_MODE


@posix_only
def test_never_widens_via_umask(tmp_path):
    previous = os.umask(0)
    try:
        target = tmp_path / "secret.txt"
        write_secret_text(target, "token-value")
        assert stat.S_IMODE(target.stat().st_mode) == SECRET_FILE_MODE
    finally:
        os.umask(previous)


def test_no_partial_file_when_writing_fails(tmp_path, monkeypatch):
    """A failed write must not leave a secret behind."""
    target = tmp_path / "secret.txt"

    real_fdopen = os.fdopen

    def exploding_fdopen(fd, *args, **kwargs):
        handle = real_fdopen(fd, *args, **kwargs)
        handle.close()
        raise OSError("disk full")

    monkeypatch.setattr(os, "fdopen", exploding_fdopen)

    with pytest.raises(OSError):
        write_secret_text(target, "token-value")
    assert not target.exists()


@pytest.mark.parametrize("failed_step", ["restrict_new_file", "fsync", "replace"])
def test_atomic_failure_preserves_previous_contents_and_cleans_staging(
    tmp_path, monkeypatch, failed_step
):
    from deeptutor.utils import secret_files

    target = tmp_path / "existing.txt"
    target.write_text("previous complete contents", encoding="utf-8")

    def fail(*args, **kwargs):
        raise OSError("simulated write interruption")

    module = secret_files if failed_step == "restrict_new_file" else os
    monkeypatch.setattr(module, failed_step, fail)
    with pytest.raises(OSError, match="simulated write interruption"):
        secret_files.write_private_text(target, "replacement")
    assert target.read_text(encoding="utf-8") == "previous complete contents"
    assert list(tmp_path.iterdir()) == [target]


@pytest.mark.skipif(os.name != "nt", reason="Requires a Windows filesystem with DACLs")
def test_private_windows_dacls_and_directory_identity_cache(tmp_path):
    import subprocess

    from deeptutor.utils import secret_files

    folder = tmp_path / "private"
    folder.mkdir()
    target = folder / "existing.txt"
    target.write_text("sample", encoding="utf-8")
    icacls, _ = secret_files._acl_tools()
    for path in (folder, target):
        # Emulate a historical explicit read grant on an isolated test fixture.
        subprocess.run(
            [str(icacls), str(path), "/grant:r", "*S-1-5-32-545:(R)"],
            check=True,
            capture_output=True,
        )
    secret_files.ensure_private_directory(folder)
    before = secret_files._private_windows_dir.cache_info()
    secret_files.ensure_private_directory(folder)
    assert secret_files._private_windows_dir.cache_info().hits == before.hits + 1
    secret_files.ensure_private_file(target)
    shell = icacls.parent / "WindowsPowerShell/v1.0/powershell.exe"
    script = """
$ErrorActionPreference = 'Stop'
$acl = Get-Acl -LiteralPath $env:LUCERN_TEST_ACL_TARGET
$rules = @($acl.GetAccessRules($true, $true, [System.Security.Principal.SecurityIdentifier]))
$user = [System.Security.Principal.WindowsIdentity]::GetCurrent().User
if (!$acl.AreAccessRulesProtected -or $rules.Count -ne 1 -or $rules[0].IdentityReference -ne $user) { exit 1 }
if ($rules[0].AccessControlType -ne 'Allow' -or $rules[0].FileSystemRights -ne 'FullControl') { exit 2 }
if ([int]$rules[0].InheritanceFlags -ne [int]$env:LUCERN_TEST_ACL_FLAGS) { exit 3 }
"""

    def check(path, flags):
        subprocess.run(
            [str(shell), "-NoProfile", "-NonInteractive", "-Command", script],
            env={
                "SystemRoot": os.environ["SystemRoot"],
                "LUCERN_TEST_ACL_TARGET": str(path),
                "LUCERN_TEST_ACL_FLAGS": str(flags),
            },
            check=True,
            capture_output=True,
            timeout=20,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )

    check(folder, 3)
    check(target, 0)
    secret_files.write_private_text(target, "updated")
    check(target, 0)
    folder.rename(tmp_path / "prior-folder")
    secret_files.ensure_private_directory(folder)
    check(folder, 3)


def test_shared_temp_root_is_never_hardened(tmp_path, monkeypatch):
    import tempfile

    from deeptutor.utils import secret_files

    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
    with pytest.raises(secret_files.PrivateFileError, match="dedicated private directory"):
        secret_files.write_private_text(tmp_path / "shared.txt", "never written")
    assert not list(tmp_path.iterdir())


def test_refuses_linked_ancestors_and_destination_before_touching_the_target(tmp_path):
    import subprocess

    from deeptutor.utils import secret_files

    # A junction is available to unprivileged Windows users. Its lstat mode
    # alone need not look like a symlink; the reparse attribute is essential.
    outside = tmp_path / "outside"
    outside.mkdir()
    link = tmp_path / "alias"
    if os.name == "nt":
        icacls, _ = secret_files._acl_tools()
        subprocess.run(
            [str(icacls.parent / "cmd.exe"), "/d", "/c", "mklink", "/j", str(link), str(outside)],
            check=True,
            capture_output=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    else:
        link.symlink_to(outside, target_is_directory=True)
    for target in (link, link / "missing-parent" / "value"):
        with pytest.raises(secret_files.PrivateFileError, match="link or reparse point"):
            secret_files.write_private_text(target, "never written")
    assert not list(outside.iterdir())
    assert link.is_dir()


def test_private_write_reuses_atomic_replace_retry(tmp_path, monkeypatch):
    from deeptutor.services import file_io
    from deeptutor.utils import secret_files

    target = tmp_path / "dedicated" / "value.txt"
    original = os.replace
    attempts = []

    def occasionally_locked(source, destination):
        attempts.append(destination)
        if len(attempts) == 1:
            raise PermissionError("simulated transient lock")
        return original(source, destination)

    monkeypatch.setattr(os, "replace", occasionally_locked)
    monkeypatch.setattr(file_io.time, "sleep", lambda delay: None)
    secret_files.write_private_text(target, "published")
    assert len(attempts) == 2
    assert target.read_text(encoding="utf-8") == "published"
