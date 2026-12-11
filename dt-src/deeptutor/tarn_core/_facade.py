"""Reusable package-facade helper for modular decompositions.

When a large module ``pkg.py`` is decomposed into a package ``pkg/`` with cohesive
submodules, existing tests may still ``monkeypatch.setattr(pkg, "helper", ...)``.
Installing ``FacadeModule`` on ``pkg.__init__`` propagates attribute overrides
and deletions to every loaded submodule that holds that symbol, with zero
overhead on normal function calls.
"""

from __future__ import annotations

import sys
import types
from typing import Any, Iterable


class FacadeModule(types.ModuleType):
    """Module subclass that mirrors attribute patches onto registered submodules."""

    _facade_submodules: tuple[types.ModuleType, ...] = ()

    def __setattr__(self, name: str, value: Any) -> None:
        super().__setattr__(name, value)
        if name.startswith("__") and name.endswith("__"):
            return
        if name == "_facade_submodules":
            return
        submodules = self.__dict__.get("_facade_submodules", ())
        for sub in submodules:
            if name in sub.__dict__:
                sub.__dict__[name] = value

    def __delattr__(self, name: str) -> None:
        super().__delattr__(name)
        submodules = self.__dict__.get("_facade_submodules", ())
        for sub in submodules:
            if name in sub.__dict__:
                del sub.__dict__[name]


def install_facade_module(
    package_name: str,
    submodules: Iterable[types.ModuleType],
) -> FacadeModule:
    """Upgrade an already-imported package module in ``sys.modules`` to a ``FacadeModule``."""
    mod = sys.modules[package_name]
    subs = tuple(submodules)
    if not isinstance(mod, FacadeModule):
        mod.__class__ = FacadeModule
    object.__setattr__(mod, "_facade_submodules", subs)
    return mod  # type: ignore[return-value]


def export_submodule_symbols(
    target_globals: dict[str, Any],
    submodules: Iterable[types.ModuleType],
    *,
    skip: frozenset[str] = frozenset(),
) -> list[str]:
    """Re-export all non-dunder symbols from submodules onto a package facade."""
    exported: list[str] = []
    for sub in submodules:
        for name, value in sub.__dict__.items():
            if name.startswith("__") and name.endswith("__"):
                continue
            if name in skip:
                continue
            target_globals[name] = value
            if not name.startswith("_") and name not in exported:
                exported.append(name)
    return exported
