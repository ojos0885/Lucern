"""Mount the settings domains and the pre-session appearance read."""

from fastapi import APIRouter

from .settings_domains import (
    catalog,
    diagnostics,
    network,
    oauth_openrouter,
    parsing,
    preferences,
    vault,
)

router = APIRouter(routes=list(preferences.router.routes))
public_router = APIRouter()
public_router.include_router(preferences.public_router)
public_router.include_router(oauth_openrouter.public_router)
for domain in (catalog, parsing, network, diagnostics, vault, oauth_openrouter):
    router.include_router(domain.router)
