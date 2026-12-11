"""Map current learning objectives and record cross-surface practice observations."""

from pathlib import Path
import time

from deeptutor.services.storage.sqlite_conn import open_sqlite

from .identity import _ATLAS_KC, follow_kc, normalize_label, resolve_or_mint_kc, scope_keys
from .outbox import drain_cognitive_outbox
from .practice import scoped_event_id
from .store import append_cognitive_evidence


def _atlas_kc_id_for_objective(
    conn,
    *,
    user_id: str,
    workspace_id: str,
    path_id: str,
    objective_id: str,
    objective_name: str,
) -> str:
    clean_id = str(objective_id or "").strip()
    if _ATLAS_KC.fullmatch(clean_id):
        return clean_id
    clean_norm = normalize_label(objective_name)
    if not clean_norm:
        return ""
    # Fast check against already-projected bootstrap/Atlas rows in this DB
    for kc_id, display_name in conn.execute(
        """SELECT kc_id, display_name FROM cognitive_kcs
           WHERE (user_id=? OR origin_kind='bootstrap') AND workspace_id=?
             AND domain_tag LIKE 'stem_atlas%' AND status='active' AND deleted_at IS NULL""",
        (user_id, workspace_id),
    ):
        if normalize_label(display_name) == clean_norm:
            return str(kc_id)
    # Fallback to Atlas registry by unique display name (for non-default workspaces without full clone)
    try:
        from deeptutor.learning.atlas.loader import get_atlas_registry

        registry = get_atlas_registry()
    except (ImportError, FileNotFoundError, OSError, ValueError):
        return ""
    subject_hint = ""
    if str(path_id or "").startswith("stem_"):
        parts = str(path_id).split("_")
        if len(parts) >= 3:
            subject_hint = "_".join(parts[1:-1])
    kcs = (
        list(registry.iter_subject_kcs(subject_hint))
        if subject_hint and hasattr(registry, "iter_subject_kcs")
        else list(registry.iter_kcs()) if hasattr(registry, "iter_kcs") else []
    )
    matches = [
        str(getattr(kc, "atlas_kc_id", "") or "").strip().casefold()
        for kc in kcs
        if normalize_label(getattr(kc, "name_zh", "") or "") == clean_norm
    ]
    unique_matches = [m for m in dict.fromkeys(matches) if m]
    return unique_matches[0] if len(unique_matches) == 1 else ""


def register_objectives(conn, *, user_id, workspace_id, path_id, modules):
    import json

    from .schema import ensure_cognition_schema, project_stem_atlas_to_cognition

    ensure_cognition_schema(conn)
    links = {}
    for module in modules:
        for objective in module.knowledge_points:
            # Some imported quizzes named the old objective before a course existed.
            # A path-local numeric alias is never looked up without its path.
            legacy = conn.execute(
                """SELECT k.kc_id,k.display_name FROM kc_aliases a JOIN cognitive_kcs k USING(kc_id)
                WHERE a.user_id=? AND a.workspace_id=? AND a.alias_norm=? AND k.status='active' AND k.display_name=?
                AND a.alias_kind IN ('label','legacy_kp_id') LIMIT 1""",
                (user_id, workspace_id, normalize_label(objective.id), objective.id),
            ).fetchone()
            if legacy:
                conn.execute(
                    """INSERT OR IGNORE INTO kc_objective_links(user_id,workspace_id,path_id,objective_id,kc_id,created_at,updated_at)
                    VALUES(?,?,?,?,?,?,?)""",
                    (
                        user_id,
                        workspace_id,
                        path_id,
                        objective.id,
                        legacy[0],
                        time.time(),
                        time.time(),
                    ),
                )
                conn.execute(
                    "UPDATE cognitive_kcs SET display_name=?,updated_at=? WHERE kc_id=?",
                    (objective.name, time.time(), legacy[0]),
                )
            atlas_id = _atlas_kc_id_for_objective(
                conn,
                user_id=user_id,
                workspace_id=workspace_id,
                path_id=path_id,
                objective_id=objective.id,
                objective_name=objective.name,
            )
            if atlas_id and not follow_kc(conn, user_id, workspace_id, atlas_id):
                project_stem_atlas_to_cognition(
                    conn,
                    user_id=user_id,
                    workspace_id=workspace_id,
                    kc_ids=[atlas_id],
                )
            kc = resolve_or_mint_kc(
                conn,
                user_id=user_id,
                workspace_id=workspace_id,
                label=objective.name,
                path_id=path_id,
                objective_id=objective.id,
                origin_kind="mastery_path",
                refinement_tier="mastery",
                canonical_id=atlas_id,
            )
            conn.execute(
                """UPDATE kc_objective_links SET required_visual_tasks_json=? WHERE user_id=? AND workspace_id=?
                    AND path_id=? AND objective_id=? AND kc_id=?""",
                (
                    json.dumps(objective.required_visual_tasks),
                    user_id,
                    workspace_id,
                    path_id,
                    objective.id,
                    kc,
                ),
            )
            links[objective.id] = kc
    for module in modules:
        for objective in module.knowledge_points:
            for predecessor in objective.prerequisite_ids:
                if predecessor in links and links[predecessor] != links[objective.id]:
                    conn.execute(
                        """INSERT OR IGNORE INTO kc_graph_edges(edge_id,user_id,workspace_id,src_kc_id,dst_kc_id,edge_type,source_path_id,created_at)
                          VALUES(?,?,?,?,?,'prerequisite_of',?,?)""",
                        (
                            scoped_event_id(
                                user_id,
                                workspace_id,
                                "prerequisite",
                                (path_id, predecessor, objective.id),
                            ),
                            user_id,
                            workspace_id,
                            links[predecessor],
                            links[objective.id],
                            path_id,
                            time.time(),
                        ),
                    )


def register_path_objectives(path_id, modules, db_path=None):
    if db_path is None:
        from deeptutor.services.session.sqlite_store import get_sqlite_session_store

        db_path = get_sqlite_session_store().db_path
    user, workspace = scope_keys(None, None)
    with open_sqlite(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        register_objectives(
            conn, user_id=user, workspace_id=workspace, path_id=path_id, modules=modules
        )


def record_practice_observation(
    db_path: Path,
    *,
    blindspot_tag="",
    material_id="",
    question_text="",
    passed,
    source_id,
    event_kind="micro_check",
    misconception_code="",
):
    from deeptutor.learning.storage import LearningStore
    from deeptutor.multi_user.learning_access import assert_learning_material

    if material_id:
        assert_learning_material(material_id)
    user, workspace = scope_keys(None, None)
    tag = " ".join(str(blindspot_tag or question_text).split())[:120]
    if not tag or not source_id:
        return []
    store = LearningStore()
    with open_sqlite(db_path) as conn:
        from .schema import ensure_cognition_schema

        conn.execute("BEGIN IMMEDIATE")
        ensure_cognition_schema(conn)
        known = conn.execute(
            "SELECT display_name FROM cognitive_kcs WHERE user_id=? AND workspace_id=? AND kc_id=?",
            (user, workspace, tag),
        ).fetchone()
    label = known[0] if known else tag
    # Finish reading the independently stored paths before the chat transaction.
    matches = []
    for path in store.list_all():
        progress = store.load(path)
        if progress:
            matches.extend(
                (path, k.id, k.name)
                for m in progress.modules
                for k in m.knowledge_points
                if k.id == tag or k.name.casefold() == label.casefold()
            )
    with open_sqlite(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        if matches:
            identities = {
                resolve_or_mint_kc(
                    conn,
                    user_id=user,
                    workspace_id=workspace,
                    label=label,
                    path_id=path,
                    objective_id=objective,
                    origin_kind="mastery_path",
                    refinement_tier="mastery",
                    canonical_id=str(objective).strip()
                    if _ATLAS_KC.fullmatch(str(objective or "").strip())
                    else "",
                )
                for path, objective, label in matches
            }
        else:
            identities = {resolve_or_mint_kc(conn, user_id=user, workspace_id=workspace, label=tag)}
        for kc in identities:
            event_id = scoped_event_id(user, workspace, event_kind, (source_id, kc))
            existing = conn.execute(
                "SELECT observed_at FROM cognitive_evidence_log WHERE event_id=?", (event_id,)
            ).fetchone()
            append_cognitive_evidence(
                conn,
                user_id=user,
                workspace_id=workspace,
                event={
                    "event_id": event_id,
                    "kc_id": kc,
                    "source_brain": "transfer"
                    if event_kind == "transfer_challenge"
                    else "practice",
                    "source_ref_id": source_id,
                    "material_id": material_id,
                    "event_kind": event_kind,
                    "is_correct": int(passed),
                    "is_transfer": int(event_kind == "transfer_challenge"),
                    "misconception_code": str(misconception_code or "").strip()[:64],
                    "observed_at": existing[0] if existing else time.time(),
                },
            )
    drain_cognitive_outbox(db_path, user_id=user, workspace_id=workspace, store=store)
    return list(dict.fromkeys(label for _, _, label in matches))


def prepare_prerequisite_graph(db_path, entry_id, *, user_id, workspace_id):
    """Load an exact legacy course link before opening the review's writer transaction."""
    from deeptutor.learning.storage import LearningStore

    from .practice import assert_entry_accessible
    from .preferences import _ensure
    from .schema import ensure_cognition_schema

    user, workspace = scope_keys(user_id, workspace_id)
    with open_sqlite(db_path) as conn:
        entry = assert_entry_accessible(conn, entry_id)
        raw = entry.get("knowledge_point_id") or ""
        path = entry.get("mastery_path_id") or ""
        if not raw:
            return
        ensure_cognition_schema(conn)
        aliases = {
            row[0]
            for row in conn.execute(
                "SELECT alias_norm FROM kc_aliases WHERE user_id=? AND workspace_id=? AND kc_id=?",
                (user, workspace, raw),
            )
        }
        machine_ids = {value for value in aliases | {raw} if value.startswith(("kp_", "kp-"))}
        if not path and not machine_ids:
            return
        _ensure(conn)
        if (
            path
            and conn.execute(
                "SELECT 1 FROM workspace_preferences WHERE user_id=? AND workspace_id=? AND key=?",
                (user, workspace, "course_graph:" + path),
            ).fetchone()
        ):
            return
    lstore = LearningStore()
    paths = [path] if path else lstore.list_all()
    matches = []
    for tid in paths:
        progress = lstore.load(tid)
        if progress and (
            path
            or any(
                k.id.casefold() in machine_ids
                for module in progress.modules
                for k in module.knowledge_points
            )
        ):
            matches.append(progress)
    if len(matches) != 1:
        return
    progress = matches[0]
    with open_sqlite(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        register_objectives(
            conn,
            user_id=user,
            workspace_id=workspace,
            path_id=progress.book_id,
            modules=progress.modules,
        )
        conn.execute(
            "INSERT OR IGNORE INTO workspace_preferences VALUES(?,?,?,'true')",
            (user, workspace, "course_graph:" + progress.book_id),
        )
