"""Load the canonical academic math specification from source or an installed wheel."""

from functools import cache
import json
from pathlib import Path
from types import MappingProxyType


def _freeze(value):
    if isinstance(value, dict):
        return MappingProxyType({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, list):
        return tuple(map(_freeze, value))
    return value


@cache
def academic_spec():
    packaged = Path(__file__).with_name("academic-latex-spec.json")
    source = Path(__file__).resolve().parents[3] / "shared" / packaged.name
    with (packaged if packaged.is_file() else source).open(encoding="utf-8") as handle:
        return _freeze(json.load(handle))
