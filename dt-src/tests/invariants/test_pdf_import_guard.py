"""Exercise native handles and every refused import in a fresh interpreter."""

from pathlib import Path
import subprocess
import sys


def test_pdf_backend_works_with_all_retired_imports_blocked():
    root = Path(__file__).resolve().parents[2]
    subprocess.run(
        [
            sys.executable,
            "-c",
            """\
from importlib import import_module
from pathlib import Path
from tests._pdf_import_guard import RETIRED
from deeptutor.services.pdf_backend import open_pdf

for name in sorted(RETIRED):
    try:
        import_module(name)
    except ModuleNotFoundError as exc:
        assert exc.name == name and "blocked" in str(exc)
    else:
        raise AssertionError(f"Unexpectedly imported {name}")
with open_pdf(Path("tests/fixtures/lightrag_bridge/original.pdf")) as doc:
    assert doc.page_count == 1
    assert "Engine" in doc[0].extract_text()
    assert doc[0].render_png(dpi=36).startswith(b"\\x89PNG")
""",
        ],
        cwd=root,
        check=True,
    )
