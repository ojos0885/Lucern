"""Learning-account policy resolution and turn enforcement."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any

from .context import get_current_user
from .grants import load_grant


def learning_policy_for_user(user_id: str, *, is_admin: bool = False) -> dict[str, Any] | None:
    """Return the sanitized public policy for an account."""
    if is_admin:
        return None
    loaded = load_grant(user_id)
    policy = loaded.get("learning_policy")
    if policy is None:
        from .identity import get_user_by_id

        user = get_user_by_id(user_id)
        if user is not None and str(user[1].get("preset") or "standard") == "learner":
            from .grants import learner_grant

            policy = learner_grant(user_id).get("learning_policy")
    return deepcopy(policy) if isinstance(policy, dict) else None


def current_learning_policy() -> dict[str, Any] | None:
    user = get_current_user()
    return learning_policy_for_user(user.id, is_admin=user.is_admin)


def apply_learning_policy(payload: dict[str, Any]) -> dict[str, Any]:
    """Apply account policy before a turn is validated or persisted."""
    policy = current_learning_policy()
    if policy is None:
        return payload

    capability = str(payload.get("capability") or "chat")
    allowed = set(policy.get("allowed_capabilities") or [])
    if capability not in allowed:
        raise PermissionError(
            "This learning account cannot use this mode. Please choose an allowed learning mode."
        )
    return {
        **payload,
        "persona": str(policy.get("locked_persona") or ""),
        # Learners never inherit a broad tool surface from a stale session or a
        # crafted payload. Reading's context tools are mounted server-side from
        # the open material and remain available to the reading capability.
        "tools": [],
        "enabled_tools": [],
        "knowledge_bases": [],
        "kb_name": "",
        "enable_rag": False,
        "enable_web_search": False,
        "partner_id": None,
        "bot_id": None,
    }


def assert_learning_surface(surface: str) -> None:
    """Deny a server surface not explicitly exposed to a learning account."""
    policy = current_learning_policy()
    if policy is None:
        return
    if surface not in set(policy.get("allowed_surfaces") or ["chat", "reading"]):
        target = f"{surface} surface" if surface else "requested server surface"
        raise PermissionError(f"This learning account cannot use the {target}.")


def learning_surface_allowed(surface: str) -> bool:
    """Filter aggregate navigation with the same policy as individual routes."""
    try:
        assert_learning_surface(surface)
    except PermissionError:
        return False
    return True


def _upload_dir() -> Path:
    from .paths import get_current_path_service

    return get_current_path_service().get_workspace_feature_dir("reading") / ".personal-uploads"


def _personal_upload(material_id: str) -> bool:
    from .material_copies import has_assignment

    if not material_id or not material_id.replace("_", "").isalnum():
        return False
    folder = _upload_dir()
    return (folder / material_id).is_file() and not has_assignment(folder.parent / material_id)


def assigned_reading_content(content_id: str) -> bool:
    """Recognize protected bytes even when the personal alias is the only catalog row."""
    from .material_copies import has_assignment

    policy = current_learning_policy()
    if policy is None:
        return False
    reading = policy.get("reading") or {}
    return content_id in reading.get("material_ids", []) or has_assignment(
        _upload_dir().parent / content_id
    )


def record_personal_upload(material_id: str) -> None:
    """Record a successful upload in this workspace, never reclassify an assignment."""
    policy = current_learning_policy()
    reading = (policy or {}).get("reading") or {}
    if not reading.get("allow_upload") or material_id in reading.get("material_ids", []):
        return
    from deeptutor.reading.store import ReadingStore

    from .material_copies import has_assignment

    mid = ReadingStore._validate_id(material_id)
    folder = _upload_dir()
    if not has_assignment(folder.parent / mid):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / mid).touch()


def forget_personal_upload(material_id: str) -> None:
    if material_id.replace("_", "").isalnum() and not get_current_user().is_admin:
        (_upload_dir() / material_id).unlink(missing_ok=True)


def assigned_reading_material_ids() -> set[str] | None:
    """Resolve the account's material allowlist once when enumerating sources."""
    policy = current_learning_policy()
    if policy is not None and "reading" not in (policy.get("allowed_surfaces") or ["chat", "reading"]):
        return set()
    reading = policy.get("reading") if policy else None
    if not isinstance(reading, dict):
        return None
    assigned = set(reading.get("material_ids") or [])
    if "*" in assigned:
        return None
    if reading.get("allow_upload"):
        folder = _upload_dir()
        if folder.is_dir():
            assigned.update(path.name for path in folder.iterdir() if _personal_upload(path.name))
    return assigned


def assert_learning_material(material_id: str, *, upload: bool = False) -> None:
    """Enforce upload, reading-surface, and assigned-material policy in the authenticated scope."""
    policy = current_learning_policy()
    if policy is None:
        return
    if "reading" not in (policy.get("allowed_surfaces") or ["chat", "reading"]):
        raise PermissionError("This learning account cannot use the reading surface.")
    has_reading = isinstance(policy.get("reading"), dict)
    reading = policy.get("reading") if has_reading else {}
    if upload:
        if has_reading and not bool(reading.get("allow_upload")):
            raise PermissionError("This learning account cannot upload reading materials.")
        return
    assigned = set(reading.get("material_ids") or (["*"] if not has_reading else []))
    if "*" not in assigned and str(material_id or "") not in assigned:
        if reading.get("allow_upload") and _personal_upload(material_id):
            return
        raise PermissionError("This reading material is not assigned to this learning account.")


def learning_material_allowed(material_id: str) -> bool:
    """Check a material without exposing a revoked source in a prompt or list."""
    try:
        assert_learning_material(material_id)
    except PermissionError:
        return False
    return True


def assert_learning_material_mutation(material_id: str, *, state_only: bool = False) -> None:
    """Upload permission never conveys ownership of an assigned content directory."""
    policy = current_learning_policy()
    if policy is None:
        return
    reading = policy.get("reading") or {}
    assigned = set(reading.get("material_ids") or [])
    denied = "This learning account cannot modify assigned reading materials."
    if not reading.get("allow_upload") or material_id in assigned:
        raise PermissionError(denied)
    assert_learning_material(material_id)
    from deeptutor.reading.store import ReadingStore

    from .material_copies import has_assignment

    content = ReadingStore()._dir(material_id)
    if content.name in assigned or has_assignment(content):
        # A separate upload can share bytes but owns only its catalog row and notes.
        if not (state_only and material_id != content.name and _personal_upload(material_id)):
            raise PermissionError(denied)


def allowed_reading_extensions() -> set[str] | None:
    """None means unrestricted; a set is the learner extension allowlist."""
    policy = current_learning_policy()
    if policy is None:
        return None
    if not isinstance(policy.get("reading"), dict):
        return {"read_aloud", "guided_learning", "vocabulary", "quiz", "translation"}
    return set(policy["reading"].get("extensions") or [])


def _question_bank_entry_material_id(entry_id: int) -> str | None:
    """Resolve the effective material_id (incl. legacy origin_ref) of a question-bank entry.

    Returns ``""`` when the entry exists with no material binding, a non-empty material_id
    when bound, or ``None`` if the entry/database cannot be read (caller must fail closed).
    """
    try:
        from deeptutor.services.session import get_sqlite_session_store
        from deeptutor.services.storage.sqlite_conn import open_sqlite

        db_path = get_sqlite_session_store().db_path
        if not db_path.exists():
            return None
        eff_sql = notebook_entry_material_sql("n")
        with open_sqlite(db_path.resolve().as_uri() + "?mode=ro", uri=True, timeout=4) as conn:
            row = conn.execute(
                f"SELECT ({eff_sql}) FROM notebook_entries n WHERE n.id = ?",  # nosec B608
                (int(entry_id),),
            ).fetchone()
        if row is None:
            return None
        return str(row[0] or "").strip()
    except Exception:  # noqa: BLE001
        return None


def learning_path_material_ids(path_id: str, *, lstore: Any | None = None) -> set[str]:
    """Return reading material_ids explicitly bound to a Mastery Path via TopicSources."""
    pid = str(path_id or "").strip()
    if not pid:
        return set()
    mids: set[str] = set()
    try:
        store = lstore
        if store is None:
            from deeptutor.learning.storage import LearningStore

            store = LearningStore()
        topic = store.get_topic(pid)
        for src in getattr(topic, "sources", None) or []:
            raw_kind = getattr(src, "kind", "")
            kind_val = str(getattr(raw_kind, "value", raw_kind) or "").strip().lower()
            sid = str(getattr(src, "source_id", "") or "").strip()
            if not sid:
                continue
            if kind_val in {"book", "file", "reading"}:
                mids.add(sid)
            elif kind_val == "question_bank":
                try:
                    qb_mid = _question_bank_entry_material_id(int(sid))
                except (TypeError, ValueError):
                    qb_mid = None
                if qb_mid:
                    mids.add(qb_mid)
    except Exception:  # noqa: BLE001
        pass
    return mids


def is_learning_path_allowed(
    path_id: str,
    allowed_material_ids: set[str] | frozenset[str] | None = None,
    *,
    lstore: Any | None = None,
) -> bool:
    """Return True iff `path_id` is accessible under the active (or explicit) material allowlist.

    Supports direct material IDs (`<mid>`), auto-generated material spines (`mat_<mid>`),
    and paths bound via `TopicSource(kind in {'book','file','reading','question_bank'}, source_id=...)`.
    Fails closed when a bound `question_bank` entry or backing store cannot be verified.
    """
    pid = str(path_id or "").strip()
    if not pid:
        return True
    effective_allowed = (
        set(allowed_material_ids)
        if allowed_material_ids is not None
        else assigned_reading_material_ids()
    )
    if effective_allowed is None:
        return True

    # Validate ALL bound TopicSources atomically first (never allow a valid book source to
    # mask an unreadable/revoked question_bank source; fail closed on store errors).
    try:
        store = lstore
        if store is None:
            from deeptutor.learning.storage import LearningStore

            store = LearningStore()
        topic = store.get_topic(pid)
    except Exception:  # noqa: BLE001
        return False

    if topic is not None:
        has_bound_material = False
        for src in getattr(topic, "sources", None) or []:
            raw_kind = getattr(src, "kind", "")
            kind_val = str(getattr(raw_kind, "value", raw_kind) or "").strip().lower()
            sid = str(getattr(src, "source_id", "") or "").strip()
            if not sid:
                if kind_val in {"book", "file", "reading", "question_bank"}:
                    return False
                continue
            if kind_val in {"book", "file", "reading"}:
                if sid not in effective_allowed:
                    return False
                has_bound_material = True
            elif kind_val == "question_bank":
                try:
                    qb_mid = _question_bank_entry_material_id(int(sid))
                except (TypeError, ValueError):
                    return False
                if qb_mid is None:
                    return False
                if qb_mid and qb_mid not in effective_allowed:
                    return False
                if qb_mid:
                    has_bound_material = True
        if has_bound_material:
            return True
        if pid.startswith("topic_"):
            return True

    if pid in effective_allowed:
        return True
    if pid.startswith("mat_") and pid[4:] in effective_allowed:
        return True
    return False


def assert_learning_path_access(
    path_id: str,
    *,
    allowed_material_ids: set[str] | frozenset[str] | None = None,
    lstore: Any | None = None,
) -> None:
    """Raise PermissionError when a Mastery Path belongs to an unassigned/revoked material."""
    if not is_learning_path_allowed(path_id, allowed_material_ids, lstore=lstore):
        raise PermissionError(
            "This learning path belongs to a reading material that is not assigned to this learning account."
        )


def notebook_entry_material_sql(alias: str = "n") -> str:
    """SQL expression resolving a `notebook_entries` row's effective material_id
    (including legacy `origin_type IN ('reading', 'material', 'immersive_reading') -> origin_ref`)."""
    if alias and (not alias.isascii() or not alias.isidentifier()):
        raise ValueError("Expected a simple SQL table alias")
    p = f"{alias}." if alias else ""
    return (
        f"CASE WHEN TRIM(COALESCE({p}material_id, '')) != '' THEN TRIM({p}material_id) "
        f"WHEN LOWER(TRIM(COALESCE({p}origin_type, ''))) IN ('reading', 'material', 'immersive_reading') "
        f"THEN TRIM(COALESCE({p}origin_ref, '')) ELSE '' END"
    )


def notebook_entry_acl_sql(
    allowed_material_ids: set[str] | frozenset[str] | None,
    *,
    alias: str = "n",
    leading_and: bool = True,
) -> tuple[str, list[str]]:
    """Build a parameterized SQL ACL predicate + bound params for `notebook_entries`.

    Always requires ``<alias>.id IS NOT NULL`` when restricted so ``LEFT JOIN notebook_entries``
    queries fail closed on orphaned child rows whose backing entry was deleted.
    """
    if allowed_material_ids is None:
        return "", []
    p = f"{alias}." if alias else ""
    eff = notebook_entry_material_sql(alias)
    prefix = " AND " if leading_and else ""
    id_guard = f"{p}id IS NOT NULL AND "
    if allowed_material_ids:
        ph = ",".join("?" for _ in allowed_material_ids)
        return f"{prefix}{id_guard}(({eff}) = '' OR ({eff}) IN ({ph}))", sorted(
            allowed_material_ids
        )
    return f"{prefix}{id_guard}({eff}) = ''", []


__all__ = [
    "allowed_reading_extensions",
    "apply_learning_policy",
    "assigned_reading_content",
    "assigned_reading_material_ids",
    "assert_learning_material",
    "assert_learning_material_mutation",
    "assert_learning_path_access",
    "assert_learning_surface",
    "current_learning_policy",
    "forget_personal_upload",
    "is_learning_path_allowed",
    "learning_material_allowed",
    "learning_path_material_ids",
    "learning_policy_for_user",
    "learning_surface_allowed",
    "notebook_entry_acl_sql",
    "notebook_entry_material_sql",
    "record_personal_upload",
]
