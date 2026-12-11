"""Pytest plugin for exercising the PDF stack without the retired engines installed."""

from importlib.abc import MetaPathFinder
import sys

RETIRED = frozenset({"fitz", "pymupdf", "pymupdf4llm"})


class RetiredPdfImports(MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.partition(".")[0] in RETIRED:
            raise ModuleNotFoundError(f"Retired PDF engine blocked: {fullname}", name=fullname)
        return None


if RETIRED.intersection(sys.modules):
    raise RuntimeError("Load the PDF boundary plugin before importing application modules")
sys.meta_path.insert(0, RetiredPdfImports())
