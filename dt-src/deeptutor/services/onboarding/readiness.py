"""Read account-specific model readiness from the same options shown by the model picker."""

from functools import lru_cache

from deeptutor.multi_user.context import current_account_id, get_current_user
from deeptutor.multi_user.model_access import allowed_llm_options
from deeptutor.services.config.model_catalog import get_model_catalog_service
from deeptutor.services.model_selection import list_llm_options


def _has_options() -> bool:
    return bool(allowed_llm_options().get("options"))


@lru_cache(maxsize=64)
def _admin_readiness(owner_account_id: str, catalog_path: str, mtime_ns: int) -> bool:
    return bool(list_llm_options(get_model_catalog_service().load()).get("options"))


def is_llm_configured() -> bool:
    if not get_current_user().is_admin:
        # Personal model and grant changes have independent revision clocks.
        return _has_options()
    path = get_model_catalog_service().path
    try:
        stamp = path.stat().st_mtime_ns
    except FileNotFoundError:
        stamp = 0
    return _admin_readiness(current_account_id(), str(path), stamp)


def invalidate_model_readiness() -> None:
    _admin_readiness.cache_clear()
