"""HTTP authorization for cards linked to reading materials."""

from fastapi import HTTPException


def require_card_material(material_id: str) -> None:
    """Enforce multi-user learning material access policy (HTTP 403 on unauthorized material)."""
    mid = (material_id or "").strip()
    if not mid:
        return
    from deeptutor.multi_user.learning_access import assert_learning_material

    try:
        assert_learning_material(mid)
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
