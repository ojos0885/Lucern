"""Practice entry access, review evidence, and reversals in the owning transaction."""

import hashlib
import json

from .identity import follow_kc, resolve_or_mint_kc, scope_keys
from .store import append_cognitive_evidence


def scoped_event_id(user, workspace, kind, source):
    value = json.dumps(
        [user, workspace, kind, str(source)], ensure_ascii=False, separators=(",", ":")
    )
    return "ce_" + hashlib.sha256(value.encode()).hexdigest()


def assert_entry_accessible(conn, entry_id):
    from deeptutor.multi_user.learning_access import (
        assert_learning_material,
        notebook_entry_material_sql,
    )

    cursor = conn.execute(
        # The material expression uses a fixed table alias. The entry ID is bound.
        f"""SELECT n.*, {notebook_entry_material_sql("n")} AS effective_material_id
                      FROM notebook_entries n LEFT JOIN sessions s ON s.id=n.session_id
                      WHERE n.id=? AND (n.session_id IS NULL OR s.deleted_at IS NULL)""",  # nosec B608
        (entry_id,),
    )
    row = cursor.fetchone()
    if row is None:
        raise LookupError("The practice question is unavailable")
    data = dict(zip([col[0] for col in cursor.description], row, strict=True))
    if data.get("deleted_at"):
        raise LookupError("The practice question is unavailable")
    material = data["material_id"] = data.pop("effective_material_id")
    if material:
        assert_learning_material(material)
    return data


def record_review(
    conn,
    *,
    user_id,
    workspace_id,
    entry,
    request_id,
    rating,
    outcome,
    now,
    hint_level=0,
    revealed=False,
    kind="fsrs_review",
    revision="",
    misconception_code="",
):
    from .schema import ensure_cognition_schema

    user, workspace = scope_keys(user_id, workspace_id)
    ensure_cognition_schema(conn)
    entry = dict(entry)
    raw = str(entry.get("knowledge_point_id") or "").strip()
    path = entry.get("mastery_path_id") or ""
    material = entry.get("material_id") or ""
    if material == path:
        material = ""
    label = entry.get("section_title") or str(entry.get("question") or "")[:70] or raw
    kc = follow_kc(conn, user, workspace, raw)
    if not kc:
        kc = resolve_or_mint_kc(
            conn,
            user_id=user,
            workspace_id=workspace,
            label=label if raw.startswith("kp_") else raw or label,
            path_id=path,
            objective_id=raw if path else "",
        )
    if outcome.get("confirmed_after_delay"):
        kind = "confirmation_check"
    fields = {
        "event_id": scoped_event_id(
            user, workspace, kind, (request_id, revision) if revision else request_id
        ),
        "source_brain": "practice",
        "source_ref_id": str(request_id),
        "entry_id": entry["id"],
        "material_id": material,
        "path_id": path,
        "event_kind": kind,
        "kc_id": kc,
        "is_correct": outcome.get("correct"),
        "hint_level": int(hint_level),
        "answer_revealed": int(revealed),
        "fsrs_rating": {"again": 1, "hard": 2, "good": 3, "easy": 4}[rating],
        "grading_tier": "self_report"
        if outcome.get("self_report")
        else (
            "llm_unconfirmed"
            if outcome.get("pending_confirmation")
            else "rubric_verified"
            if outcome.get("confirmed_after_delay")
            else "sympy"
            if outcome.get("grading_tier") == "sympy"
            else "deterministic"
        ),
        "is_generative": int(
            bool(
                outcome.get("generative_recall")
                or entry.get("question_type")
                not in {"choice", "single_choice", "multiple_choice", "true_false"}
            )
        ),
        "is_closed_book": int(kind == "confirmation_check"),
        "response_ms": outcome.get("response_time_ms"),
        "fluency_state": outcome.get("fluency_state") or "",
        "confidence": outcome.get("confidence") or "",
        "misconception_code": str(
            misconception_code or outcome.get("misconception_code") or ""
        ).strip()[:64],
        "evidence_weight": 0.0
        if outcome.get("lucky_guess_intercepted")
        else 0.65
        if outcome.get("fluency_state") == "slow_correct"
        else 1.0,
        "observed_at": now,
    }
    return append_cognitive_evidence(conn, user_id=user, workspace_id=workspace, event=fields)


def reverse_review(conn, *, user_id, workspace_id, request_id, now):
    from .schema import ensure_cognition_schema

    user, workspace = scope_keys(user_id, workspace_id)
    ensure_cognition_schema(conn)
    for event_id, kc, material in conn.execute(
        """SELECT event_id,kc_id,material_id FROM cognitive_evidence_log
            WHERE user_id=? AND workspace_id=? AND source_ref_id=? AND source_brain IN ('practice','fire_implicit') AND voided_at IS NULL AND event_kind!='undo_reversal'""",
        (user, workspace, request_id),
    ).fetchall():
        append_cognitive_evidence(
            conn,
            user_id=user,
            workspace_id=workspace,
            event={
                "event_id": scoped_event_id(user, workspace, "undo", event_id),
                "source_brain": "practice",
                "source_ref_id": request_id,
                "event_kind": "undo_reversal",
                "kc_id": kc,
                "material_id": material,
                "observed_at": now,
                "reverses": event_id,
            },
        )
