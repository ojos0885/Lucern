"""Defer unrelated API schemas in the experimental native-engine profile.

The generated index contains only routing patterns. Authentication, dependency
injection and handlers always come from the original FastAPI router. A stale
index disables deferral; OpenAPI expands every router before schema generation.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterable
from concurrent.futures import Future
from copy import copy
from functools import cached_property
from importlib import import_module
import inspect
import json
import logging
from pathlib import Path
import threading
from typing import Any

from fastapi import APIRouter, FastAPI
from starlette._utils import get_route_path
from starlette.routing import BaseRoute, Match, Route, WebSocketRoute

from deeptutor.api.router_index_fingerprint import router_source_fingerprint
from deeptutor.services.file_io import read_text

INDEX_PATH = Path(__file__).with_name("router_index.json")
logger = logging.getLogger(__name__)


def source_fingerprint() -> str:
    return router_source_fingerprint(Path(__file__).parent)


async def _unreachable(*_args: Any) -> None:
    raise RuntimeError("Deferred routing pattern cannot execute a request")


def deferrable_lifespan(router: APIRouter) -> bool:
    """A composed router can defer only when every constituent lifespan is the FastAPI default."""
    if router.on_startup or router.on_shutdown:
        return False
    pending = [router.lifespan_context]
    while pending:
        context = pending.pop()
        if (
            type(context).__module__ in {"fastapi.routing", "starlette.routing"}
            and type(context).__name__ == "_DefaultLifespan"
        ):
            continue
        original = inspect.unwrap(context)
        if not inspect.isfunction(original) or (original.__module__, original.__qualname__) != (
            "fastapi.routing",
            "_merge_lifespan_context.<locals>.merged_lifespan",
        ):
            return False
        parts = inspect.getclosurevars(original).nonlocals
        if set(parts) != {"original_context", "nested_context"}:
            return False
        pending.extend(parts.values())
    return True


def _hidden(path: str, excluded: tuple[str, ...]) -> bool:
    return any(path == member or path.startswith(member + "/") for member in excluded)


def index_patterns(router: APIRouter) -> list[dict]:
    patterns = []
    for branch in router.routes:
        expand = getattr(branch, "effective_route_contexts", None)
        for candidate in expand() if callable(expand) else (branch,):
            route = getattr(candidate, "starlette_route", None) or candidate
            if not hasattr(route, "path") or not hasattr(route, "name"):
                raise ValueError(f"Unsupported route: {type(route).__name__}")
            original = getattr(candidate, "original_route", route)
            patterns.append(
                {
                    "path": route.path,
                    "name": route.name,
                    "kind": "websocket" if isinstance(original, WebSocketRoute) else "http",
                    "methods": sorted(getattr(route, "methods", None) or []),
                }
            )
    return patterns


def _visible_router(router: APIRouter, prefix: str, excluded: tuple[str, ...]) -> APIRouter:
    if not excluded:
        return router
    visible = copy(router)
    routes = []
    for route in router.routes:
        nested = getattr(route, "original_router", None)
        if nested is not None:
            child = _visible_router(nested, prefix + route.include_context.prefix, excluded)
            routes.append(type(route)(original_router=child, include_context=route.include_context))
        elif not _hidden(prefix + getattr(route, "path", ""), excluded):
            routes.append(route)
    visible.routes = routes
    return visible


class DeferredRouter(BaseRoute):
    def __init__(
        self,
        app: FastAPI,
        reference: str,
        options: dict[str, Any],
        patterns: list[dict],
        excluded: tuple[str, ...] = (),
        dependencies: Callable | None = None,
    ) -> None:
        self.app = app
        self.reference = reference
        self.options = options
        self.excluded = excluded
        self.loaded: APIRouter | None = None
        self._lock = threading.Lock()
        self._flight: Future[APIRouter] | None = None
        self.dependencies = dependencies
        self.prefix = options.get("prefix", "")
        self.index_patterns = patterns

    @cached_property
    def patterns(self) -> list[BaseRoute]:
        # Static router prefixes exclude almost every feature during startup requests.
        # Compile Starlette's original converters/method matching only on first use.
        result: list[BaseRoute] = []
        for pattern in self.index_patterns:
            path = self.prefix + pattern["path"]
            if _hidden(path, self.excluded):
                continue
            if pattern["kind"] == "websocket":
                route = WebSocketRoute(path, _unreachable, name=pattern["name"])
            else:
                route = Route(path, _unreachable, methods=pattern["methods"], name=pattern["name"])
                route.methods = set(pattern["methods"])
            result.append(route)
        return result

    def load(self) -> APIRouter:
        with self._lock:
            if self.loaded is not None:
                return self.loaded
            flight = self._flight
            if flight is None:
                self._flight = Future()
        if flight is not None:
            return flight.result()
        return self._build()

    def _build(self) -> APIRouter:
        # Never import under the lock. Warmup, schema expansion and requests
        # observe the same result, including a failure of this particular flight.
        flight = self._flight
        assert flight is not None
        try:
            module, attribute = self.reference.split(":", 1)
            router = APIRouter(redirect_slashes=False, dependency_overrides_provider=self.app)
            original = getattr(import_module(module), attribute)
            visible = _visible_router(original, self.options.get("prefix", ""), self.excluded)
            options = dict(self.options)
            if self.dependencies is not None:
                options["dependencies"] = self.dependencies()
            router.include_router(visible, **options)
        except BaseException as exc:
            with self._lock:
                self._flight = None
            flight.set_exception(exc)
            raise
        with self._lock:
            self.loaded = router
            self._flight = None
        flight.set_result(router)
        return router

    async def _resolve(self) -> APIRouter:
        with self._lock:
            if self.loaded is not None:
                return self.loaded
            flight = self._flight
        if flight is not None:
            # A disconnected request must not cancel the shared build.
            return await asyncio.shield(asyncio.wrap_future(flight))
        return await asyncio.to_thread(self.load)

    def matches(self, scope: dict) -> tuple[Match, dict]:
        path = get_route_path(scope)
        if (
            self.prefix
            and "{" not in self.prefix
            and path != self.prefix
            and not path.startswith(self.prefix + "/")
        ):
            return Match.NONE, {}
        partial: tuple[Match, dict] = (Match.NONE, {})
        for route in self.patterns:
            match, child = route.matches(scope)
            if match == Match.FULL:
                return match, child
            if match == Match.PARTIAL and partial[0] == Match.NONE:
                partial = (match, child)
        return partial

    async def handle(self, scope: dict, receive: Any, send: Any) -> None:
        router = self.loaded or await self._resolve()
        await router(scope, receive, send)

    def url_path_for(self, name: str, /, **path_params: Any) -> Any:
        from starlette.routing import NoMatchFound

        for route in self.patterns:
            try:
                return route.url_path_for(name, **path_params)
            except NoMatchFound:
                pass
        raise NoMatchFound(name, path_params)


class RouterLoader:
    def __init__(
        self, app: FastAPI, *, lazy: bool = False, eager_references: tuple[str, ...] = ()
    ) -> None:
        self.app = app
        self.records: dict[str, APIRouter] = {}
        self.index: dict[str, list[dict]] = {}
        self.index_status = "disabled"
        self._warm_lock = threading.Lock()
        if lazy:
            self.index_status = "stale"
            try:
                index = json.loads(read_text(INDEX_PATH))
                if index["fingerprint"] == source_fingerprint():
                    self.index_status = "valid"
                    self.index = {
                        ref: patterns for ref, patterns in index["routers"].items()
                        if ref not in eager_references
                    }
            except (OSError, ValueError, KeyError):
                self.index_status = "unavailable"
            if self.index_status != "valid":
                logger.warning("Deferred API index %s; loading routers eagerly", self.index_status)
        original_openapi = app.openapi

        def openapi() -> dict:
            self.expand()
            from deeptutor.api.contracts.surfaces import annotate_contract_surfaces

            return annotate_contract_surfaces(original_openapi())

        app.openapi = openapi

    def include(
        self,
        reference: str,
        *,
        exclude_paths: tuple[str, ...] = (),
        dependency_factory: Callable | None = None,
        **options: Any,
    ) -> None:
        if reference in self.index:
            self.app.router.routes.append(
                DeferredRouter(
                    self.app,
                    reference,
                    options,
                    self.index[reference],
                    exclude_paths,
                    dependency_factory,
                )
            )
        else:
            module, attribute = reference.split(":", 1)
            router = _visible_router(
                getattr(import_module(module), attribute), options.get("prefix", ""), exclude_paths
            )
            if dependency_factory is not None:
                options["dependencies"] = dependency_factory()
            self.records[reference] = router
            self.app.include_router(router, **options)

    def expand(self) -> None:
        routes: list[BaseRoute] = []
        for route in self.app.router.routes:
            routes.extend(route.load().routes if isinstance(route, DeferredRouter) else [route])
        self.app.router.routes[:] = routes

    def warm_references(self, references: Iterable[str]) -> list[str]:
        """Sequentially load deferred routers matching *references* (idempotent)."""
        wanted = list(references)
        if not wanted:
            return []
        by_ref: dict[str, list[DeferredRouter]] = {}
        for route in list(self.app.router.routes):
            if isinstance(route, DeferredRouter):
                by_ref.setdefault(route.reference, []).append(route)
        loaded_refs: list[str] = []
        with self._warm_lock:
            for ref in wanted:
                for deferred in by_ref.get(ref, ()):
                    if deferred.loaded is not None:
                        continue
                    try:
                        deferred.load()
                        if ref not in loaded_refs:
                            loaded_refs.append(ref)
                    except Exception:
                        logger.warning(
                            "Background router warmup skipped %s", ref, exc_info=True
                        )
        return loaded_refs
