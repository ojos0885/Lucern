"""Knowledge Base API Router package (decomposed in R74 P1.4).

Submodules:
- ``shared``: schemas, manager/path accessors, upload & archive validation helpers.
- ``tasks``: background async workers (init, upload, resume, reindex).
- ``pipelines``: RAG provider/pipeline configs, model options & KB config routes.
- ``connectors``: external KB connectors (Obsidian, Linked Folder, LightRAG, WeKnora, IMA, Kiwix).
- ``files``: KB CRUD, raw file ops, visual assets, source pages & file upload routes.
- ``indexing_and_sources``: reindex/retry/progress/WebSocket, linked folder sync, GitHub & Web sources.
"""

from __future__ import annotations

from fastapi import APIRouter

from deeptutor.tarn_core._facade import export_submodule_symbols, install_facade_module

from . import connectors, files, indexing_and_sources, pipelines, shared, tasks

router = APIRouter()
for _route_mod in (pipelines, connectors, files, indexing_and_sources):
    router.routes.extend(_route_mod.router.routes)
if hasattr(router, "_mark_routes_changed"):
    router._mark_routes_changed()

ws_router = APIRouter()
ws_router.routes.extend(indexing_and_sources.ws_router.routes)
if hasattr(ws_router, "_mark_routes_changed"):
    ws_router._mark_routes_changed()

_SUBMODULES = (shared, tasks, pipelines, connectors, files, indexing_and_sources)
__all__ = [
    "router",
    "ws_router",
    *export_submodule_symbols(globals(), _SUBMODULES, skip=frozenset({"router", "ws_router"})),
]
install_facade_module(__name__, _SUBMODULES)
