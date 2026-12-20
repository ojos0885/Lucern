"""Append-only cognitive evidence and replayable BKT, retention and acquisition state."""

from collections import deque
import json
import math
import sqlite3
import time
import uuid

from .identity import follow_kc, scope_keys
from .identity import resolve_or_mint_kc as resolve_or_mint_kc
from .schema import ensure_cognition_schema

EVENT_FIELDS = (
    "kc_id",
    "source_brain",
    "source_ref_id",
    "path_id",
    "objective_id",
    "entry_id",
    "material_id",
    "event_kind",
    "is_correct",
    "score",
    "fsrs_rating",
    "grading_tier",
    "hint_level",
    "answer_revealed",
    "is_generative",
    "is_closed_book",
    "is_transfer",
    "response_ms",
    "fluency_state",
    "confidence",
    "visual_task_verified",
    "misconception_code",
    "evidence_weight",
    "observed_at",
)


def _rows(cursor):
    names = [item[0] for item in cursor.description]
    return [dict(zip(names, row, strict=True)) for row in cursor]


def retention_and_mastery(row, now, weights=None):
    """One pure live score for persisted snapshots, profile cards and topic routing."""
    from deeptutor.learning.scheduler import (
        DEFAULT_FSRS_WEIGHTS,
        fsrs_decay_for_weights,
        fsrs_power_forgetting_curve,
    )

    if weights is None:
        weights = DEFAULT_FSRS_WEIGHTS
    stability = row["fsrs_stability_days"]
    if row["closed_book_pending"]:
        stability = min(1.0, stability)
    last_review = row["last_verified_at"]
    elapsed = max(0.0, (now - (last_review if last_review is not None else now)) / 86400)
    retention = (
        fsrs_power_forgetting_curve(elapsed, stability, decay=fsrs_decay_for_weights(weights))
        if stability > 0
        else 1.0
    )
    prior = row["bkt_p_init"]
    value = max(0.02, min(0.995, prior + (row["bkt_p_known"] - prior) * retention))
    if row["closed_book_pending"]:
        value = min(value, 0.65)
    if row["pending_confirmation"]:
        value = min(value, 0.78)
    return retention, value


def project(
    events, *, prior=0.25, weights=None, required_visuals=(), on_transition=None
):
    from deeptutor.learning.scheduler import DEFAULT_FSRS_WEIGHTS, fsrs_step_dsr

    if weights is None:
        weights = DEFAULT_FSRS_WEIGHTS
    state = dict(
        bkt_p_known=prior,
        bkt_p_peak=prior,
        bkt_p_init=prior,
        fsrs_stability_days=0.0,
        fsrs_difficulty_d10=5.0,
        fsrs_card_state="new",
        fsrs_reps=0,
        fsrs_lapses=0,
        fsrs_consecutive_lapses=0,
        lapse_review_status="",
        first_lapse_event_id="",
        first_lapse_at=None,
        acquisition_score=0.0,
        verified_attempts=0,
        total_attempts=0,
        qualitative_status="none",
        closed_book_pending=0,
        pending_confirmation=0,
        closed_book_passed_at=None,
        transfer_verified=0,
        epistemic_tier="unseen",
        last_evidence_at=None,
        last_verified_at=None,
        last_event_id="",
        primary_material_id="",
        fsrs_due_at=None,
        override_state="",
        visual_achievements_json="[]",
    )
    attempts = deque(maxlen=5)
    unlocked = False
    visuals = set()
    last_review = 0.0
    last_card_evidence = {}
    previous_edge = ""
    pending_observation = False
    last_error = None
    seen_observations = set()

    def note_transition(event):
        nonlocal previous_edge
        if on_transition is None:
            return
        if state["fsrs_consecutive_lapses"] >= 2:
            tier = "misconception"
        elif state["pending_confirmation"] or pending_observation:
            tier = "provisional"
        elif state["fsrs_consecutive_lapses"] or state["closed_book_pending"]:
            tier = "fragile"
        elif unlocked and visuals.issuperset(required_visuals):
            tier = "mastered"
        elif state["verified_attempts"]:
            tier = "fragile"
        else:
            return
        if previous_edge != tier or event["event_kind"] == "micro_check":
            previous_edge = tier
            on_transition(event, tier)

    for event in events:
        stamp, kind, correct = event["observed_at"], event["event_kind"], event["is_correct"]
        if kind in {"undo_reversal", "fire_credit"}:
            continue
        state["last_event_id"] = event["event_id"]
        state["primary_material_id"] = event["material_id"] or state["primary_material_id"]
        state["total_attempts"] += 1
        state["last_evidence_at"] = stamp
        positive = correct == 1
        independent = not event["hint_level"] and not event["answer_revealed"]
        confirmed = event["grading_tier"] in {"deterministic", "sympy", "rubric_verified"}
        if kind == "learner_override":
            state["override_state"] = "mastered_manual" if positive else "pinned_weak"
            continue
        if (
            kind == "visual_check"
            and positive
            and confirmed
            and event["visual_task_verified"]
            and independent
        ):
            visuals.add(event["visual_task_verified"])
        if (kind == "qualitative_rubric" and positive and independent
                and event["evidence_weight"] and event["grading_tier"] != "self_report"):
            state.update(
                qualitative_status="provisional", pending_confirmation=1, fsrs_due_at=stamp + 86400
            )
            note_transition(event)
            continue
        if kind == "qualitative_rubric":
            if confirmed and correct == 0 and state["qualitative_status"] == "provisional":
                state["qualitative_status"] = "revoked"
                state["pending_confirmation"] = 0
                note_transition(event)
            continue
        if not confirmed or correct is None:
            continue
        if not event["evidence_weight"]:
            continue
        if not independent:
            if positive:
                state["closed_book_pending"] = 1
                if kind == "micro_check":
                    pending_observation = True
                    state["fsrs_due_at"] = stamp + 86400
                note_transition(event)
            continue
        # A tie is not evidence *after* an error. A low score cannot override
        # a lapse merely because the source also supplied a positive flag.
        if positive and (
            (last_error is not None and stamp <= last_error)
            or (event["score"] is not None and event["score"] < 0.75)
        ):
            continue
        if kind in {"micro_check", "transfer_challenge", "step_diagnosis"} and event.get("source_ref_id"):
            source = (kind, event["material_id"], event["source_ref_id"])
            if source in seen_observations:
                continue
            seen_observations.add(source)
        if kind == "fsrs_review" and event["entry_id"] is not None:
            previous = last_card_evidence.get(event["entry_id"])
            if previous is not None and stamp - previous < 60:
                continue
            last_card_evidence[event["entry_id"]] = stamp
        pending_observation = kind == "micro_check" and (
            not state["verified_attempts"] or (not positive and not state["fsrs_consecutive_lapses"])
        )
        state["verified_attempts"] += 1
        state["last_verified_at"] = stamp
        if not positive:
            last_error = stamp
            state["closed_book_passed_at"] = None
            state["transfer_verified"] = 0
            if not state["first_lapse_event_id"]:
                state["first_lapse_event_id"] = event["event_id"]
                state["first_lapse_at"] = stamp
            state["lapse_review_status"] = "active"
        elif kind == "fsrs_review":
            state["lapse_review_status"] = "graduated"
        elif state["lapse_review_status"] != "graduated":
            state["lapse_review_status"] = "review"
        if kind in {"confirmation_check", "closed_book_retest"} or event["is_closed_book"]:
            if positive:
                state.update(
                    closed_book_pending=0, pending_confirmation=0, closed_book_passed_at=stamp
                )
                if last_error is not None:
                    unlocked = True
                if state["qualitative_status"] == "provisional":
                    state["qualitative_status"] = "confirmed"
                    unlocked = True
            elif state["qualitative_status"] == "provisional":
                state["qualitative_status"] = "revoked"
                state["pending_confirmation"] = 0
        if event["is_transfer"] and positive:
            state["transfer_verified"] = 1
        p = state["bkt_p_known"]
        guess = 0.05 if event["is_generative"] else 0.20
        likelihood, alternative = (0.9, guess) if positive else (0.1, 1 - guess)
        weight = min(1.0, max(0.0, event["evidence_weight"]))
        likelihood = likelihood**weight
        alternative = alternative**weight
        posterior = p * likelihood / (p * likelihood + (1 - p) * alternative)
        learn = 0.28 * weight * (1.0 if positive else 0.35)
        state["bkt_p_known"] = posterior + (1 - posterior) * learn
        state["bkt_p_peak"] = max(state["bkt_p_peak"], state["bkt_p_known"])
        grade = event["fsrs_rating"] or (3 if positive else 1)
        if not state["fsrs_reps"]:
            stability = weights[grade - 1]
            difficulty = min(10.0, max(1.0, weights[4] - math.exp(weights[5] * (grade - 1)) + 1))
        else:
            stability, difficulty, _ = fsrs_step_dsr(
                stability_days=state["fsrs_stability_days"],
                difficulty_d10=state["fsrs_difficulty_d10"],
                elapsed_days=max(0.0, (stamp - last_review) / 86400),
                grade=grade,
                weights=weights,
            )
        last_review = stamp
        state.update(
            fsrs_stability_days=stability,
            fsrs_difficulty_d10=difficulty,
            fsrs_reps=state["fsrs_reps"] + 1,
            fsrs_card_state="review" if positive else "relearning",
            fsrs_due_at=stamp + stability * 86400,
        )
        state["fsrs_lapses"] += int(not positive)
        state["fsrs_consecutive_lapses"] = 0 if positive else state["fsrs_consecutive_lapses"] + 1
        weight = max(0.0, event["evidence_weight"])
        attempts.append((event["score"] if event["score"] is not None else int(positive), weight))
        denominator = sum(w for _, w in attempts)
        state["acquisition_score"] = (
            sum(v * w for v, w in attempts) / denominator if denominator else 0.0
        )
        if pending_observation:
            state["fsrs_due_at"] = stamp + 86400
        if positive and len(attempts) == 5 and state["acquisition_score"] >= 0.9:
            unlocked = True
        if state["fsrs_consecutive_lapses"] >= 2:
            unlocked = False
        note_transition(event)
    state["visual_achievements_json"] = json.dumps(sorted(visuals), ensure_ascii=False)
    if state["override_state"] == "mastered_manual":
        tier = "self_claimed"
    elif state["fsrs_consecutive_lapses"] >= 2:
        tier = "misconception_active"
    elif state["pending_confirmation"]:
        tier = "provisional_mastered"
    elif unlocked and set(required_visuals).issubset(visuals):
        # Preserve one-lapse hysteresis without advertising a fresh success.
        tier = (
            "mastered_decaying"
            if state["fsrs_consecutive_lapses"] or state["closed_book_pending"]
            else "mastered_fresh"
        )
    else:
        tier = "learning" if state["total_attempts"] else "unseen"
    if pending_observation:
        state["pending_confirmation"] = 1
    state["epistemic_tier"] = tier
    return state


def _events(conn, user, workspace, kc):
    return _rows(
        conn.execute(
            """WITH RECURSIVE lineage(kc_id) AS (
             SELECT ? UNION SELECT kid.kc_id FROM cognitive_kcs kid JOIN lineage parent ON kid.merged_into_kc_id=parent.kc_id
             WHERE kid.user_id=? AND kid.workspace_id=? AND kid.status='merged')
           SELECT e.* FROM cognitive_evidence_log e JOIN lineage l ON l.kc_id=e.kc_id
           WHERE e.user_id=? AND e.workspace_id=? AND e.voided_at IS NULL AND e.event_kind!='undo_reversal'
           ORDER BY e.observed_at,e.event_id""",
            (kc, user, workspace, user, workspace),
        )
    )


def _read_personalized_fsrs_row(conn: sqlite3.Connection, normalize_fn):
    try:
        if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_personalized_fsrs'"
        ).fetchone():
            return None
        cols = {
            str(r[1])
            for r in conn.execute("PRAGMA table_info(practice_personalized_fsrs)").fetchall()
        }
        if "weights_json" not in cols:
            return None
        has_fitted_at = "fitted_at" in cols
        active_expr = "active" if "active" in cols else "1"
        fitted_expr = "fitted_at" if has_fitted_at else "0.0"
        reset_expr = "reset_at" if "reset_at" in cols else "NULL"
        row = conn.execute(
            f"SELECT weights_json, {active_expr}, {fitted_expr}, {reset_expr} "
            "FROM practice_personalized_fsrs WHERE singleton_id=1"  # nosec B608 - fixed column names
        ).fetchone()
        if row is None:
            return None
        raw_weights, raw_active, raw_fitted_at, raw_reset_at = row
        active = int(raw_active or 0)
        fitted_at = float(raw_fitted_at or 0.0)
        reset_at = float(raw_reset_at) if raw_reset_at is not None else None
        is_reset = reset_at is not None and active == 0
        eff_ts = max(fitted_at, reset_at) if is_reset and reset_at is not None else fitted_at
        weights = None
        if active == 1 and reset_at is None:
            weights = normalize_fn(json.loads(raw_weights))
        return {
            "weights": weights,
            "fitted_at": eff_ts,
            "reset": is_reset,
            "has_fitted_at": has_fitted_at,
        }
    except (sqlite3.Error, ValueError, TypeError):
        return None


def _read_personalized_fsrs_file(db_path, normalize_fn):
    from deeptutor.services.storage.sqlite_conn import open_sqlite

    try:
        if not db_path.exists():
            return None
        ro_uri = db_path.resolve().as_uri() + "?mode=ro"
        with open_sqlite(ro_uri, uri=True, timeout=2.0) as rconn:
            return _read_personalized_fsrs_row(rconn, normalize_fn)
    except (sqlite3.Error, OSError, ValueError, TypeError):
        return None


def _weights(conn, *, learner_id: str | None = None):
    from pathlib import Path

    from deeptutor.learning.scheduler import DEFAULT_FSRS_WEIGHTS, normalize_fsrs_weights

    # A detached report may describe another learner. Never blend that
    # learner's state with the calling account's personal forgetting curve.
    if learner_id is not None:
        from deeptutor.multi_user.context import current_account_id

        try:
            if learner_id != current_account_id():
                return DEFAULT_FSRS_WEIGHTS
        except PermissionError:
            return DEFAULT_FSRS_WEIGHTS

    local_prof = _read_personalized_fsrs_row(conn, normalize_fsrs_weights)

    if learner_id is not None:
        from deeptutor.services.workspace import get_content_workspace_service
        from deeptutor.services.workspace.context import current_workspace_id

        # The estimator is given the learner's active connection. When there
        # are no sibling workspaces, its profile (including an uncommitted
        # fit or reset) is authoritative. Query the catalog's WAL-aware
        # single-workspace predicate, never cache the weights themselves.
        if (
            not current_workspace_id()
            and get_content_workspace_service().is_single_workspace_mode()
        ):
            if local_prof is not None and local_prof["weights"] is not None:
                return local_prof["weights"]
            return DEFAULT_FSRS_WEIGHTS

    db_file = ""
    try:
        for seq_row in conn.execute("PRAGMA database_list").fetchall():
            if len(seq_row) >= 3 and str(seq_row[1]) == "main":
                db_file = str(seq_row[2] or "").strip()
                break
    except sqlite3.Error:
        db_file = ""

    candidate = Path(db_file) if db_file else None
    candidate_res = None
    if candidate is not None:
        try:
            candidate_res = candidate.resolve()
        except OSError:
            candidate_res = candidate

    discovered_paths: list[Path] = []
    seen_paths: set[Path] = set()
    candidate_in_discovered = False
    try:
        from deeptutor.services.practice.fsrs_optimizer_local import _discover_active_workspace_dbs

        for _, wpath in _discover_active_workspace_dbs():
            p = Path(wpath)
            try:
                res = p.resolve()
            except OSError:
                res = p
            if candidate_res is not None and res == candidate_res:
                candidate_in_discovered = True
            if res not in seen_paths and p.exists():
                seen_paths.add(res)
                discovered_paths.append(p)
    except Exception:
        pass

    # Keep isolated fake-DB unit tests (whose schema omits `fitted_at`) immune to host DBs.
    if (
        local_prof is not None
        and not local_prof["has_fitted_at"]
        and not candidate_in_discovered
    ):
        return local_prof["weights"] if local_prof["weights"] is not None else DEFAULT_FSRS_WEIGHTS

    if db_file:
        try:
            from deeptutor.services.path_service import get_path_service

            chat_db = get_path_service().get_chat_history_db()
            if chat_db:
                cp = Path(chat_db)
                try:
                    cres = cp.resolve()
                except OSError:
                    cres = cp
                if cres not in seen_paths and cp.exists():
                    seen_paths.add(cres)
                    discovered_paths.append(cp)
        except Exception:
            pass

    best_ts = -1.0
    best_weights = None
    best_is_reset = False
    best_is_local = False

    if local_prof is not None and (local_prof["reset"] or local_prof["weights"] is not None or local_prof["fitted_at"] > 0.0):
        best_ts = float(local_prof["fitted_at"])
        best_is_reset = bool(local_prof["reset"])
        best_weights = None if best_is_reset else local_prof["weights"]
        best_is_local = True

    for wpath in discovered_paths:
        try:
            wres = wpath.resolve()
        except OSError:
            wres = wpath
        if candidate_res is not None and wres == candidate_res:
            continue
        prof = _read_personalized_fsrs_file(wpath, normalize_fsrs_weights)
        if prof is None:
            continue
        if not (prof["reset"] or prof["weights"] is not None or prof["fitted_at"] > 0.0):
            continue
        pts = float(prof["fitted_at"])
        if pts > best_ts:
            best_ts = pts
            best_is_reset = bool(prof["reset"])
            best_weights = None if best_is_reset else prof["weights"]
            best_is_local = False
        elif pts == best_ts:
            if best_is_local and best_weights is not None and not best_is_reset:
                continue
            if prof["reset"] and not best_is_local:
                best_is_reset = True
                best_weights = None
            elif best_weights is None and not best_is_reset and prof["weights"] is not None:
                best_weights = prof["weights"]

    if best_is_reset:
        return DEFAULT_FSRS_WEIGHTS
    if best_weights is not None:
        return best_weights
    # Every active database has already been checked in this snapshot.
    # A second lookup via the cache would re-enumerate the same workspaces
    # and could resurrect weights just cleared by a reset.
    return DEFAULT_FSRS_WEIGHTS


def required_visual_tasks(conn, user, workspace, kc):
    rows = conn.execute(
        """SELECT required_visual_tasks_json FROM kc_objective_links
        WHERE user_id=? AND workspace_id=? AND kc_id=?""",
        (user, workspace, kc),
    )
    return {task for row in rows for task in json.loads(row[0])}


def card_counts(conn, kc, now, allowed_material_ids=None):
    if not conn.execute(
        "SELECT 1 FROM sqlite_master WHERE name='practice_review_state'"
    ).fetchone():
        return 0, 0
    from deeptutor.multi_user.learning_access import notebook_entry_acl_sql
    from deeptutor.services.practice.learner_model import exclude_paper_fsrs_entry_sql

    clause, bindings = notebook_entry_acl_sql(allowed_material_ids, alias="n")
    paper_guard = exclude_paper_fsrs_entry_sql(conn, alias="n")
    row = conn.execute(
        f"""SELECT COUNT(*),COALESCE(SUM(CASE WHEN r.review_count>0 AND r.due_at<=? THEN 1 ELSE 0 END),0)
        FROM notebook_entries n LEFT JOIN practice_review_state r ON r.entry_id=n.id LEFT JOIN sessions s ON s.id=n.session_id
        WHERE n.knowledge_point_id=? AND (n.session_id IS NULL OR s.deleted_at IS NULL) AND COALESCE(r.suspended,0)=0
          AND {paper_guard}
        {clause}""",  # nosec B608 - fixed ACL expression; grants bound
        (now, kc, *bindings),
    ).fetchone()
    return row[0], row[1]


def rebuild_kc_projections(conn, *, user_id, workspace_id, kc_id):
    user, workspace = scope_keys(user_id, workspace_id)
    kc = follow_kc(conn, user, workspace, kc_id)
    if not kc:
        raise ValueError("Unknown KC in this workspace")
    prior = conn.execute("SELECT initial_prior FROM cognitive_kcs WHERE kc_id=?", (kc,)).fetchone()[
        0
    ]
    from .memory_edges import project_evidence_edges

    events = _events(conn, user, workspace, kc)
    weights = _weights(conn)
    transitions = []
    state = project(
        events,
        prior=prior,
        weights=weights,
        required_visuals=required_visual_tasks(conn, user, workspace, kc),
        on_transition=lambda event, tier: transitions.append((event, tier)),
    )
    state["updated_at"] = state["last_evidence_at"] or 0.0
    state["card_count"], state["due_count"] = card_counts(conn, kc, state["updated_at"])
    # Column names below originate entirely from the fixed projection above.
    columns = list(state)
    names = ",".join(columns)
    values = ",".join("?" for _ in columns)
    updates = ",".join(f"{key}=excluded.{key}" for key in columns)
    conn.execute(
        f"INSERT INTO learner_kc_state(user_id,workspace_id,kc_id,{names}) VALUES(?,?,?,{values}) ON CONFLICT(user_id,workspace_id,kc_id) DO UPDATE SET {updates}",  # nosec B608
        (user, workspace, kc, *state.values()),
    )
    project_evidence_edges(
        conn, user_id=user, workspace_id=workspace, kc_id=kc, transitions=transitions
    )
    return state


def append_cognitive_evidence(conn: sqlite3.Connection, *, user_id, workspace_id, event):
    user, workspace = scope_keys(user_id, workspace_id)
    ensure_cognition_schema(conn)
    event = dict(event)
    event_id = str(event.pop("event_id", "") or uuid.uuid4().hex)
    reverses = str(event.pop("reverses", "") or "")
    if (
        set(event) - set(EVENT_FIELDS)
        or len(event_id) > 128
        or len(reverses) > 128
        or any(isinstance(value, str) and len(value) > 1024 for value in event.values())
        or any(isinstance(value, (list, dict)) for value in event.values())
    ):
        raise ValueError("Invalid cognitive event fields")
    kc = follow_kc(conn, user, workspace, str(event.get("kc_id", "")))
    if not kc:
        raise ValueError("Unknown KC in this workspace")
    event["kc_id"] = kc
    if event.get("path_id") and event.get("material_id") == event["path_id"]:
        raise ValueError("A mastery path cannot be used as a reading material")
    if (
        not isinstance(event.get("observed_at"), (int, float))
        or not math.isfinite(event["observed_at"])
        or event.get("score") is not None
        and (not isinstance(event["score"], (int, float)) or not 0 <= event["score"] <= 1)
        or not isinstance(event.get("evidence_weight", 1), (int, float))
        or not 0 <= event.get("evidence_weight", 1) <= 10
    ):
        raise ValueError("Invalid cognitive evidence measurement")
    if bool(reverses) != (event.get("event_kind") == "undo_reversal"):
        raise ValueError("Undo must reference the original event")
    columns = [key for key in EVENT_FIELDS if key in event]
    payload = json.dumps({"reverses": reverses} if reverses else {}, sort_keys=True)
    conn.execute("SAVEPOINT append_cognitive_event")
    try:
        conn.execute("UPDATE cognitive_evidence_log SET sync_seq=sync_seq WHERE 0")
        existing = conn.execute(
            "SELECT * FROM cognitive_evidence_log WHERE event_id=?", (event_id,)
        )
        already = _rows(existing)
        if already:
            row = already[0]
            if (
                row["user_id"] != user
                or row["workspace_id"] != workspace
                or row["payload_json"] != payload
                or follow_kc(conn, user, workspace, row["kc_id"]) != kc
                or any(row[key] != event[key] for key in columns if key != "kc_id")
            ):
                raise ValueError("Event identity is already assigned")
            return event_id
        if reverses:
            original = conn.execute(
                "SELECT kc_id FROM cognitive_evidence_log WHERE user_id=? AND workspace_id=? AND event_id=?",
                (user, workspace, reverses),
            ).fetchone()
            if not original or follow_kc(conn, user, workspace, original[0]) != kc:
                raise ValueError("The original event is unavailable")
            changed = conn.execute(
                "UPDATE cognitive_evidence_log SET voided_at=?,voided_by_event_id=? WHERE user_id=? AND workspace_id=? AND kc_id=? AND event_id=? AND material_id=? AND event_kind!='undo_reversal' AND voided_at IS NULL",
                (
                    event["observed_at"],
                    event_id,
                    user,
                    workspace,
                    original[0],
                    reverses,
                    event.get("material_id", ""),
                ),
            )
            if not changed.rowcount:
                raise ValueError("The original event cannot be reversed in this scope")
        fields = ",".join(columns)
        placeholders = ",".join("?" for _ in columns)
        conn.execute(
            f"INSERT INTO cognitive_evidence_log(event_id,user_id,workspace_id,payload_json,recorded_at,sync_seq,{fields}) VALUES(?,?,?,?,?,(SELECT COALESCE(MAX(sync_seq),0)+1 FROM cognitive_evidence_log),{placeholders})",  # nosec B608
            (event_id, user, workspace, payload, time.time(), *(event[key] for key in columns)),
        )
        rebuild_kc_projections(conn, user_id=user, workspace_id=workspace, kc_id=kc)
        for path, objective in conn.execute(
            "SELECT path_id,objective_id FROM kc_objective_links WHERE user_id=? AND workspace_id=? AND kc_id=?",
            (user, workspace, kc),
        ):
            conn.execute(
                "INSERT OR IGNORE INTO cognitive_projection_outbox(user_id,workspace_id,target_store,target_id,event_id,payload_json,created_at) VALUES(?,?,'mastery_sqlite',?,?,?,?)",
                (
                    user,
                    workspace,
                    json.dumps([path, objective]),
                    event_id,
                    json.dumps({"kc_id": kc, "objective_id": objective, "path_id": path}),
                    time.time(),
                ),
            )
        return event_id
    except BaseException:
        conn.execute("ROLLBACK TO append_cognitive_event")
        raise
    finally:
        conn.execute("RELEASE append_cognitive_event")


def list_kc_snapshot(
    conn,
    *,
    user_id,
    workspace_id,
    allowed_material_ids=None,
    now=None,
    limit=20,
    include_paper_digests: bool = False,
    strict_material_scope: bool = False,
    for_prompt: bool = False,
):
    user, workspace = scope_keys(user_id, workspace_id)
    # Read-only profile callers already hold a scoped connection. Replay the
    # visible log even without an ACL so tombstones beat a stale cached row.
    if not for_prompt:
        ensure_cognition_schema(conn)
    weights = _weights(conn)
    now = time.time() if now is None else now
    result = []
    from deeptutor.services.practice.learner_model import (
        humanize_machine_kc_label,
        is_machine_kc_label,
        list_paper_digest_kc_ids,
    )

    excluded_paper_kcs = (
        set()
        if include_paper_digests
        else list_paper_digest_kc_ids(conn, user_id=user, workspace_id=workspace)
    )
    for row in _rows(
        conn.execute(
            """SELECT s.*,k.display_name,k.initial_prior FROM learner_kc_state s JOIN cognitive_kcs k ON s.kc_id=k.kc_id
            WHERE s.user_id=? AND s.workspace_id=? AND k.status='active' AND k.deleted_at IS NULL
            AND k.workspace_id=s.workspace_id AND (NOT ? OR k.user_id=s.user_id)
            ORDER BY s.last_evidence_at DESC,s.kc_id""",
            (user, workspace, for_prompt),
        )
    ):
        if not include_paper_digests and row["kc_id"] in excluded_paper_kcs:
            continue
        if is_machine_kc_label(row.get("display_name") or ""):
            nb_cols = {
                str(r[1]) for r in conn.execute("PRAGMA table_info(notebook_entries)").fetchall()
            }
            m_row = (
                conn.execute(
                    "SELECT material_title, section_title FROM notebook_entries WHERE knowledge_point_id=? AND (material_title != '' OR section_title != '') LIMIT 1",
                    (row["kc_id"],),
                ).fetchone()
                if not for_prompt and {"knowledge_point_id", "material_title", "section_title"}.issubset(nb_cols)
                else None
            )
            row["display_name"] = humanize_machine_kc_label(
                row["display_name"],
                material_title=str(m_row[0] or "") if m_row else "",
                section_title=str(m_row[1] or "") if m_row else "",
            )
        if for_prompt or allowed_material_ids is not None:
            visible = [
                e
                for e in _events(conn, user, workspace, row["kc_id"])
                if allowed_material_ids is None
                or (e["material_id"] and e["material_id"] in allowed_material_ids)
                or (not strict_material_scope and not e["material_id"])
            ]
            if not visible:
                continue
            row.update(
                project(
                    visible,
                    prior=row["initial_prior"],
                    weights=weights,
                    required_visuals=required_visual_tasks(conn, user, workspace, row["kc_id"]),
                )
            )
        if for_prompt:
            if not row["verified_attempts"] and not row["pending_confirmation"] and not row["closed_book_pending"]:
                continue
        else:
            row["card_count"], row["due_count"] = card_counts(
                conn, row["kc_id"], now, allowed_material_ids
            )
        row["material_id"] = row["primary_material_id"]
        row["retrievability"], row["m_live"] = retention_and_mastery(row, now, weights)
        if row["epistemic_tier"] == "mastered_fresh" and row["m_live"] < 0.75:
            row["epistemic_tier"] = "mastered_decaying"
        result.append(row)
    return sorted(result, key=lambda v: (-(v["last_evidence_at"] or 0.0), v["kc_id"]))[
        : max(0, min(limit, 2000))
    ]
