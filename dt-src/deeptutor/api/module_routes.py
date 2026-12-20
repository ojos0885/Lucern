"""Assemble installed modules without changing their authentication policies."""

from fastapi import Depends, FastAPI

from deeptutor.api.router_loader import RouterLoader
from deeptutor.modules.catalog import manifests, module_enabled, module_validation_snapshot

# These entry points contain public pages, bootstrap routes, or their own
# cookie, one-time-token, capability URL, or WebSocket authentication.
_PUBLIC_ENTRYPOINTS = frozenset(
    {
        "deeptutor.api.account_page:router",
        "deeptutor.api.warmup:router",
        "deeptutor.api.routers.auth:router",
        "deeptutor.api.routers.oidc:router",
        "deeptutor.api.routers.clipper:router",
        "deeptutor.api.routers.family_proxy:router",
        "deeptutor.api.routers.knowledge:ws_router",
        "deeptutor.api.routers.lan_pairing:router",
        "deeptutor.api.routers.marginnote4:router",
        "deeptutor.api.routers.mastery_path:ws_router",
        "deeptutor.api.routers.outputs:router",
        "deeptutor.api.routers.question:ws_router",
        "deeptutor.api.routers.quiz_judge:router",
        "deeptutor.api.routers.settings:public_router",
        "deeptutor.api.routers.unified_ws:router",
        "deeptutor.api.routers.workspace:files_router",
    }
)


_GUARDS = {
    "authenticated": "require_auth",
    "learning": "require_learning_surface",
    "admin": "require_admin",
}


def _guard_name(reference: str, policy: str) -> str | None:
    if policy == "public" and reference in _PUBLIC_ENTRYPOINTS:
        return None
    if policy not in _GUARDS:
        raise ValueError(f"Undeclared access policy for {reference}")
    return _GUARDS[policy]


def route_dependencies(reference: str, policy: str):
    guard = _guard_name(reference, policy)
    if guard is None:
        return []
    from deeptutor.api.routers import auth

    return [Depends(getattr(auth, guard))]


def mount_module_routes(app: FastAPI, loader: RouterLoader) -> None:
    def include(reference: str, policy: str, **options) -> None:
        # Validate the policy before exposing even the routing pattern. The same
        # auth callable is installed before its first handler can accept a request.
        _guard_name(reference, policy)
        loader.include(
            reference, dependency_factory=lambda: route_dependencies(reference, policy), **options
        )

    with module_validation_snapshot():
        enabled = {name for name in manifests() if module_enabled(name)}
    routes = [
        route
        for name, module in manifests().items()
        if name in enabled
        for route in module["routes"]
    ]
    unavailable = tuple(
        prefix
        for name, row in manifests().items()
        if name not in enabled
        for prefix in row.get("http_paths", [])
    )
    for route in sorted(routes, key=lambda row: row["order"]):
        include(
            route["reference"],
            route["auth"],
            **route["options"],
            exclude_paths=unavailable,
        )
    include(
        "deeptutor.api.routers.modules:router",
        "authenticated",
        prefix="/api/modules",
        tags=["modules"],
    )
    include(
        "deeptutor.api.routers.oidc:router",
        "public",
        prefix="/api/auth/oidc",
        tags=["auth"],
    )
    include(
        "deeptutor.api.routers.lan_pairing:router",
        "public",
        prefix="/api/lan-pairing",
        tags=["security"],
    )
    include(
        "deeptutor.api.routers.family_proxy:router",
        "public",
        prefix="/api/family-proxy",
        tags=["security"],
    )
    include(
        "deeptutor.api.routers.setup_shortcode:router",
        "admin",
        prefix="/api/setup-shortcode",
        tags=["settings"],
    )
    include(
        "deeptutor.api.routers.clipper:router",
        "public",
        prefix="/api/clipper",
        tags=["clipper"],
    )
    include(
        "deeptutor.api.routers.sync_engine:router",
        "learning",
        prefix="/api/sync",
        tags=["sync"],
    )
    include(
        "deeptutor.api.routers.wiki:router",
        "learning",
        prefix="/api/wiki",
        tags=["wiki"],
    )
    include(
        "deeptutor.api.routers.lab:router",
        "learning",
        prefix="/api/lab",
        tags=["lab"],
    )
    include(
        "deeptutor.api.routers.audio_overview:router",
        "learning",
        prefix="/api/audio-overview",
        tags=["audio-overview"],
    )
    include(
        "deeptutor.api.routers.btw:router",
        "learning",
        prefix="/api/chat",
        tags=["conversation"],
    )
    include(
        "deeptutor.api.routers.onboarding:router",
        "authenticated",
        prefix="/api/settings/onboarding",
        tags=["settings"],
    )
    include(
        "deeptutor.api.routers.local_packs:router",
        "learning",
        prefix="/api/local-packs",
        tags=["local-packs"],
    )
    include(
        "deeptutor.api.routers.local_llama:router",
        "admin",
        prefix="/api/local-llama",
        tags=["local-llama"],
    )
    if "reading" in enabled:
        include(
            "deeptutor.api.routers.reading_outline:router",
            "learning",
            prefix="/api/reading",
            tags=["reading"],
        )
        include(
            "deeptutor.api.routers.books:router",
            "authenticated",
            prefix="/api/books",
            tags=["books"],
        )
    if "questions" in enabled:
        include(
            "deeptutor.api.routers.study_retests:router",
            "learning",
            prefix="/api/practice",
            tags=["practice"],
        )
    if "server" in enabled:
        include(
            "deeptutor.api.routers.parser_diagnostics:router",
            "admin",
            prefix="/api/system",
            tags=["system"],
        )
    include(
        "deeptutor.api.routers.formula_anatomy:router",
        "learning",
        prefix="/api/formula-anatomy",
        tags=["formula-anatomy"],
    )
    include(
        "deeptutor.api.routers.feynman:router",
        "learning",
        prefix="/api/feynman",
        tags=["feynman"],
    )
    if "mastery" in enabled:
        include(
            "deeptutor.api.routers.custom_lecture:router",
            "learning",
            prefix="/api/whiteboard",
            tags=["whiteboard"],
        )
        include(
            "deeptutor.api.routers.numeric_curve:lab_router",
            "learning",
            prefix="/api/lab",
            tags=["lab"],
        )
        include(
            "deeptutor.api.routers.numeric_curve:closure_router",
            "learning",
            prefix="/api/whiteboard",
            tags=["whiteboard"],
        )
        include(
            "deeptutor.api.routers.whiteboard_motion:motion_router",
            "learning",
            prefix="/api/whiteboard",
            tags=["whiteboard"],
        )
    if "knowledge" in enabled:
        include(
            "deeptutor.api.routers.scholar_import:router",
            "learning",
            tags=["scholar"],
        )
    if "mastery" in enabled:
        include(
            "deeptutor.api.routers.study_flow:router",
            "learning",
            prefix="/api/study-flow",
            tags=["study-flow"],
        )
