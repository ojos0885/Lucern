"""Exercise the checks on the final archive, including metadata-only wheels."""

import io
from pathlib import Path
import zipfile

import pytest

from scripts.build_modules import LEGAL_FILES, ROOT, check_wheel_contents


def _wheel(*, omit=None, altered=None, internal=None):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        metadata = "sample-0.0.dist-info"
        archive.writestr(f"{metadata}/METADATA", "Metadata-Version: 2.4\nName: sample\n")
        for name in LEGAL_FILES:
            if name != omit:
                archive.writestr(
                    f"{metadata}/licenses/{name}",
                    b"changed" if name == altered else (ROOT / name).read_bytes(),
                )
        if internal:
            archive.writestr(internal, b"")
    stream.seek(0)
    return zipfile.ZipFile(stream)


def test_metadata_only_wheel_contains_the_three_original_files():
    with _wheel() as archive:
        check_wheel_contents(archive, Path("sample.whl"))


@pytest.mark.parametrize("entry", [
    "scripts/colab_gpu/job.py",
    "scripts/dev_forge/job.py",
    "tests/scripts/test_flywheel_wave1.py",
    "tests/scripts/test_flywheel_wave2.py",
])
def test_offline_tooling_is_rejected_in_the_finished_wheel(entry):
    with _wheel(internal=entry) as archive, pytest.raises(RuntimeError, match="Internal evaluation"):
        check_wheel_contents(archive, Path("sample.whl"))


@pytest.mark.parametrize("changes", [{"omit": "NOTICE"}, {"altered": "LICENSE"}])
def test_missing_or_changed_legal_file_fails_the_finished_wheel(changes):
    with _wheel(**changes) as archive, pytest.raises(RuntimeError, match="Missing or modified"):
        check_wheel_contents(archive, Path("sample.whl"))
