"""Practice workflow router package (decomposed in R74 P1.4).

Submodules:
- ``shared``: Pydantic request/response schemas & scoped PracticeStore helpers.
- ``core_routes``: summary, today, queue, analytics, hints, check, review & undo.
- ``growth_routes``: momentum, XP events, growth overview/actions, micro-games, import & gongkao.
- ``closed_loop_routes``: pedagogy, micro-check, transfer, placement, course bootstrap, checkpoints & KC.
- ``worksheet_routes``: A4 blank self-test worksheet return-grading & handwritten photo parsing.
- ``ecosystem_routes``: Anki/export, TARN Pocket, sample packs, Zotero/Obsidian & study packs.
"""

from __future__ import annotations

from fastapi import APIRouter

from deeptutor.tarn_core._facade import export_submodule_symbols, install_facade_module

from . import (
    analytics_routes,
    closed_loop_routes,
    core_routes,
    ecosystem_routes,
    growth_routes,
    review_workbench_routes,
    session_and_fsrs_routes,
    shared,
    worksheet_routes,
)

router = APIRouter()
for _route_mod in (
    core_routes,
    growth_routes,
    closed_loop_routes,
    worksheet_routes,
    ecosystem_routes,
    review_workbench_routes,
):
    router.routes.extend(_route_mod.router.routes)
if hasattr(router, "_mark_routes_changed"):
    router._mark_routes_changed()

_SUBMODULES = (
    analytics_routes,
    session_and_fsrs_routes,
    shared,
    core_routes,
    growth_routes,
    closed_loop_routes,
    worksheet_routes,
    ecosystem_routes,
    review_workbench_routes,
)
__all__ = ["router", *export_submodule_symbols(globals(), _SUBMODULES, skip=frozenset({"router"}))]
install_facade_module(__name__, _SUBMODULES)
