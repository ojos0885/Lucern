"""Local Personalized 21-Weight FSRS-6 Optimizer (PyTorch + Pure-Python Coordinate-Descent Fallback).

Fits personalized 21-weight FSRS-6 parameters directly on the learner's local review
history using PyTorch Adam when installed, or a fast pure-Python coordinate-descent
fallback (zero PyTorch dependency for lean desktop installs), under strict
data hygiene and holdout validation gates:
- Q13 Training Hygiene:
  * Excludes `self_report=True` ("跳过并标记熟悉") and `answer_revealed=1` ("看过答案后作答").
  * Treats `hint_level_used > 0` as failure (`grade = 1`, `hit = 0`).
  * Includes LLM-graded passes & fails symmetrically.
  * Never includes FIRe implicit credit postponements.
- Q12 Trigger & Holdout Gate:
  * Requires 400 effective observations and at least 20 cards with delayed transitions.
    A card contributes at most one seed and 20 transitions.
  * Chronological holdout needs both outcomes, improvement by event and by card,
    and safe transfer to unseen schedules.
  * Supports 1-click reset to default weights at any time.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
import json
import logging
import math
from pathlib import Path
import sqlite3
import threading
import time
from typing import Any
import uuid

from deeptutor.learning.scheduler import (
    DEFAULT_FSRS_WEIGHTS,
    FSRS_WEIGHT_BOUNDS as _WEIGHT_BOUNDS,
    checked_fsrs_weights,
    fsrs_decay_for_weights,
    fsrs_power_forgetting_curve,
    fsrs_step_dsr,
    normalize_fsrs_weights,
    validate_review_time,
)
from deeptutor.services.storage.sqlite_conn import open_sqlite

logger = logging.getLogger(__name__)

DAY = 86400.0
MIN_VALID_REVIEWS_FOR_FIT = 400
REFIT_DELTA_REVIEWS = 200
REFIT_INTERVAL_SECONDS = 7 * DAY

_RATING_GRADE_MAP = {"again": 1, "hard": 2, "good": 3, "easy": 4}
_IN_FLIGHT_PATHS: set[str] = set()
_IN_FLIGHT_LOCK = threading.Lock()
_WEIGHT_CACHE: dict[str, tuple[float, tuple[int, int], tuple[float, ...] | None]] = {}
_PROFILE_META_CACHE: dict[str, tuple[float, tuple[int, int], dict[str, Any]]] = {}


def _resolve_effective_allowed_materials(
    allowed_material_ids: set[str] | frozenset[str] | None,
) -> set[str] | None:
    """Intersect an explicit material allowlist with the active learner's assigned materials."""
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids

    norm_caller = (
        {str(m).strip() for m in allowed_material_ids if str(m or "").strip()}
        if allowed_material_ids is not None
        else None
    )
    assigned = assigned_reading_material_ids()
    if assigned is None:
        return norm_caller
    norm_assigned = {str(m).strip() for m in assigned if str(m or "").strip()}
    if norm_caller is None:
        return norm_assigned
    return norm_assigned.intersection(norm_caller)


def _notebook_entry_acl_clause(
    nb_cols: set[str],
    allowed_material_ids: set[str] | frozenset[str] | None,
    *,
    alias: str = "n",
    leading_and: bool = True,
) -> tuple[str, list[str]]:
    """Build a fail-closed, schema-adaptive ACL SQL predicate for ``notebook_entries``.

    Returns ``("", [])`` when unrestricted, fails closed (``1=0``) when ``notebook_entries``
    lacks ``id`` or ``material_id``, delegates to :func:`notebook_entry_acl_sql` when
    ``origin_type`` and ``origin_ref`` exist, and falls back to direct ``material_id``
    filtering on minimal schemas without referencing missing columns.
    """
    if allowed_material_ids is None:
        return "", []
    if alias and (not alias.isascii() or not alias.isidentifier()):
        raise ValueError("Expected a simple SQL table alias")
    cols_l = {str(c).lower() for c in nb_cols}
    norm_allowed = {str(m).strip() for m in allowed_material_ids if str(m or "").strip()}
    prefix = " AND " if leading_and else ""
    if "id" not in cols_l or "material_id" not in cols_l:
        return f"{prefix}1=0", []
    if "origin_type" in cols_l and "origin_ref" in cols_l:
        from deeptutor.multi_user.learning_access import notebook_entry_acl_sql

        return notebook_entry_acl_sql(
            norm_allowed, alias=alias, leading_and=leading_and
        )
    p = f"{alias}." if alias else ""
    eff = f"TRIM(COALESCE({p}material_id, ''))"
    id_guard = f"{p}id IS NOT NULL AND "
    if norm_allowed:
        ph = ",".join("?" for _ in norm_allowed)
        return (
            f"{prefix}{id_guard}({eff} = '' OR {eff} IN ({ph}))",
            sorted(norm_allowed),
        )
    return f"{prefix}{id_guard}{eff} = ''", []


def _cognitive_evidence_acl_join_and_clause(
    conn: sqlite3.Connection,
    cog_cols: set[str],
    allowed_material_ids: set[str] | frozenset[str] | None,
    *,
    alias: str = "c",
) -> tuple[str, str, list[Any]]:
    """Build a fail-closed, schema-adaptive JOIN + ACL predicate for ``cognitive_evidence_log``."""
    if allowed_material_ids is None:
        return "", "", []
    if alias and (not alias.isascii() or not alias.isidentifier()):
        raise ValueError("Expected a simple SQL table alias")
    cols_l = {str(c).lower() for c in cog_cols}
    if "material_id" not in cols_l:
        return "", "1=0", []
    norm_allowed = {str(m).strip() for m in allowed_material_ids if str(m or "").strip()}
    p = f"{alias}." if alias else ""
    c_mat = f"TRIM(COALESCE({p}material_id, ''))"
    params: list[Any] = []

    if norm_allowed:
        ph = ",".join("?" for _ in norm_allowed)
        direct_ok = f"({c_mat} != '' AND {c_mat} IN ({ph}))"
        params.extend(sorted(norm_allowed))
    else:
        direct_ok = "0=1"

    if "entry_id" not in cols_l:
        return "", f"({c_mat} = '' OR {direct_ok})", params

    has_nb = (
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
        ).fetchone()
        is not None
    )
    if has_nb:
        nb_cols = {
            str(r[1]).lower()
            for r in conn.execute("PRAGMA table_info(notebook_entries)").fetchall()
        }
        if "id" in nb_cols and "material_id" in nb_cols:
            nb_acl_sql, nb_acl_params = _notebook_entry_acl_clause(
                nb_cols, norm_allowed, alias="n", leading_and=False
            )
            join_sql = f" LEFT JOIN notebook_entries n ON n.id = {p}entry_id"
            params.extend(nb_acl_params)
            clause = (
                f"({direct_ok} "
                f"OR ({c_mat} = '' AND {p}entry_id IS NULL) "
                f"OR ({c_mat} = '' AND {p}entry_id IS NOT NULL AND ({nb_acl_sql})))"
            )
            return join_sql, clause, params

    clause = f"({direct_ok} OR ({c_mat} = '' AND {p}entry_id IS NULL))"
    return "", clause, params


def ensure_personalized_fsrs_table(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS practice_personalized_fsrs (
            singleton_id INTEGER PRIMARY KEY CHECK (singleton_id = 1),
            active INTEGER NOT NULL DEFAULT 0,
            weights_json TEXT NOT NULL,
            valid_reviews_at_fit INTEGER NOT NULL DEFAULT 0,
            default_holdout_log_loss REAL,
            personalized_holdout_log_loss REAL,
            fitted_at REAL NOT NULL,
            reset_at REAL
        );
        """
    )


def _clamp_weights(weights: Sequence[float]) -> tuple[float, ...]:
    target_len = 19 if len(weights) == 19 else 21
    out: list[float] = []
    for idx in range(target_len):
        lo, hi = _WEIGHT_BOUNDS[idx]
        raw = weights[idx] if idx < len(weights) else DEFAULT_FSRS_WEIGHTS[idx]
        v = float(raw)
        if not math.isfinite(v):
            raise ValueError("Non-finite optimizer candidate")
        out.append(round(min(hi, max(lo, v)), 5))
    # Enforce monotonic initial stabilities w0 <= w1 <= w2 <= w3
    for i in range(1, 4):
        if out[i] < out[i - 1] + 0.05:
            out[i] = round(min(_WEIGHT_BOUNDS[i][1], out[i - 1] + 0.05), 5)
    return tuple(out)


def _discover_active_workspace_dbs() -> list[tuple[str, Path]]:
    """Enumerate `(workspace_id, db_path)` across all active (non-archived) workspaces without initializing DBs."""
    discovered: list[tuple[str, Path]] = []
    seen_resolved: set[Path] = set()
    try:
        from deeptutor.services.path_service import get_path_service
        from deeptutor.services.workspace import get_content_workspace_service
        from deeptutor.services.workspace.context import workspace_context

        service = get_content_workspace_service()
        # The catalog already invalidates this answer on activation, archival
        # and WAL changes. Avoid provisioning and walking all built-ins on
        # every mastery lookup when only the account database can contribute.
        catalog = [] if service.is_single_workspace_mode() else service.list_workspaces()
        ids = [""] + [
            str(row["workspace_id"])
            for row in catalog
            if row.get("kind") == "workspace" and not row.get("archived")
        ]
        for ws_id in dict.fromkeys(ids):
            try:
                with workspace_context(ws_id):
                    dbp = Path(get_path_service().get_chat_history_db())
                    try:
                        res = dbp.resolve()
                    except OSError:
                        res = dbp
                    if res not in seen_resolved and dbp.exists():
                        seen_resolved.add(res)
                        discovered.append((ws_id, dbp))
            except Exception:  # noqa: BLE001
                continue
    except Exception:  # noqa: BLE001
        logger.debug("FSRS optimizer DB discovery failed cleanly", exc_info=True)
    return discovered


def _extract_clean_sequences_by_key(
    conn: sqlite3.Connection,
    *,
    allowed_material_ids: set[str] | None = None,
    ws_id: str = "",
) -> tuple[dict[tuple[str, str, int], list[tuple[float, int, int]]], int]:
    """Extract per-card chronological clean review sequences keyed by workspace and physical card, retaining the legacy key shape."""
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.cognition.identity import scope_keys

    assigned = assigned_reading_material_ids()
    if assigned is not None:
        allowed_material_ids = (
            assigned
            if allowed_material_ids is None
            else assigned.intersection(allowed_material_ids)
        )
    user, workspace = scope_keys(None, None)
    if conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='cognitive_evidence_log'"
    ).fetchone():
        from deeptutor.services.cognition.schema import ensure_review_material_sources

        ensure_review_material_sources(conn)
        allowed = allowed_material_ids
        permitted = None if allowed is None else json.dumps(sorted(allowed))
        rows = conn.execute(
            """SELECT kc_id,entry_id,observed_at,fsrs_rating,is_correct,hint_level FROM cognitive_evidence_log
            WHERE user_id=? AND workspace_id=? AND voided_at IS NULL AND answer_revealed=0
            AND evidence_weight>0 AND grading_tier IN ('deterministic','sympy','rubric_verified') AND is_correct IS NOT NULL
            AND event_kind NOT IN ('undo_reversal','learner_override','qualitative_rubric','fire_credit')
            AND (? IS NULL OR material_id='' OR material_id IN (SELECT value FROM json_each(?)))
            ORDER BY observed_at,event_id""",
            (user, workspace, permitted, permitted),
        )
        sequences: dict[tuple[str, str, int], list[tuple[float, int, int]]] = {}
        valid = 0
        for _kc, entry, stamp, rating, correct, hint in rows:
            if entry is None or entry <= 0:
                continue  # KC-only markers are not independent cards.
            try:
                stamp = validate_review_time(stamp)
            except (TypeError, ValueError, OverflowError):
                continue
            hit = int(bool(correct) and hint == 0 and rating != 1)
            grade = (rating or 3) if hit else 1
            if grade not in (1, 2, 3, 4):
                continue
            # One physical card can change KC; its contribution limit must survive that change.
            sequences.setdefault((ws_id, "", int(entry)), []).append((stamp, grade, hit))
            valid += 1
        if valid or conn.execute("SELECT 1 FROM cognitive_evidence_log LIMIT 1").fetchone():
            return sequences, valid
    has_ev = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_review_events'"
    ).fetchone()
    if not has_ev:
        return ({}, 0)

    has_nb = (
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
        ).fetchone()
        is not None
    )
    if allowed_material_ids is not None and has_nb:
        nb_cols = {
            str(r[1]).lower()
            for r in conn.execute("PRAGMA table_info(notebook_entries)").fetchall()
        }
        if "id" not in nb_cols or "material_id" not in nb_cols:
            return ({}, 0)
        acl_sql, acl_params = _notebook_entry_acl_clause(
            nb_cols, allowed_material_ids, alias="n", leading_and=True
        )
        rows = conn.execute(
            f"""
            SELECT e.entry_id, e.rating, e.reviewed_at, e.outcome_json, e.hint_level_used, e.answer_revealed
            FROM practice_review_events e
            LEFT JOIN notebook_entries n ON n.id = e.entry_id
            WHERE e.undone_at IS NULL
              {acl_sql}
            ORDER BY e.entry_id ASC, e.reviewed_at ASC, e.rowid ASC
            """,  # nosec B608 - fixed scope SQL; values bound
            acl_params,
        ).fetchall()
    elif allowed_material_ids is not None:
        return ({}, 0)
    else:
        rows = conn.execute(
            """
            SELECT entry_id, rating, reviewed_at, outcome_json, hint_level_used, answer_revealed
            FROM practice_review_events
            WHERE undone_at IS NULL
            ORDER BY entry_id ASC, reviewed_at ASC, rowid ASC
            """
        ).fetchall()

    by_card: dict[tuple[str, str, int], list[tuple[float, int, int]]] = {}
    valid_count = 0
    for r in rows:
        if int(r["answer_revealed"] or 0) != 0:
            continue
        try:
            out = json.loads(r["outcome_json"] or "{}")
        except (TypeError, ValueError):
            out = {}
        if not isinstance(out, dict) or bool(out.get("self_report")):
            continue
        corr = out.get("correct")
        if corr not in (True, False):
            # Backwards-compat: infer boolean outcome for Pocket PWA / LAN reviews that predated explicit `correct`
            if str(out.get("source") or "").lower() in {"pocket_pwa", "pocket_lan"}:
                corr = str(r["rating"] or "good").lower() != "again"
            else:
                continue

        hinted = int(r["hint_level_used"] or 0) > 0
        # Q13: Using a hint counts as a failed independent retrieval (`grade=1, hit=0`)
        if hinted or corr is False:
            grade = 1
            hit = 0
        else:
            raw_rating = str(r["rating"] or "good").lower()
            grade = _RATING_GRADE_MAP.get(raw_rating, 3)
            if grade == 1:
                hit = 0
            else:
                hit = 1

        try:
            ts = validate_review_time(r["reviewed_at"])
        except (TypeError, ValueError, OverflowError):
            continue
        by_card.setdefault((ws_id, "", int(r["entry_id"])), []).append((ts, grade, hit))
        valid_count += 1

    return (by_card, valid_count)


def extract_clean_card_histories(
    conn: sqlite3.Connection,
    *,
    allowed_material_ids: set[str] | None = None,
) -> tuple[list[list[tuple[float, int, int]]], int]:
    """Extract per-card chronological clean review sequences `(reviewed_at, grade_1_4, hit_0_1)`
    obeying Q13 data-hygiene rules, returning `(histories, total_valid_reviews)`."""
    by_key, valid_count = _extract_clean_sequences_by_key(
        conn, allowed_material_ids=allowed_material_ids
    )
    histories = [seq for seq in by_key.values() if len(seq) >= 2]
    return (histories, valid_count)


_ORIG_EXTRACT_CLEAN_CARD_HISTORIES = extract_clean_card_histories


def extract_cross_workspace_card_histories(
    db_path: Path | None = None,
    *,
    allowed_material_ids: set[str] | None = None,
    workspace_dbs: Sequence[tuple[str, Path]] | None = None,
) -> tuple[list[list[tuple[float, int, int]]], int]:
    """Aggregate clean card histories across all active workspace DBs, bucketed by
    `(ws_id, kc_id, entry_id)` to avoid integer `entry_id` collisions."""
    pairs: list[tuple[str, Path]] = []
    seen_paths: set[Path] = set()
    for ws_id, wpath in (workspace_dbs if workspace_dbs is not None else _discover_active_workspace_dbs()):
        p = Path(wpath)
        try:
            res = p.resolve()
        except OSError:
            res = p
        if res not in seen_paths:
            seen_paths.add(res)
            pairs.append((str(ws_id or ""), p))
    if db_path is not None:
        p = Path(db_path)
        try:
            res = p.resolve()
        except OSError:
            res = p
        if res not in seen_paths:
            seen_paths.add(res)
            pairs.append(("__explicit__", p))

    merged: dict[tuple[str, str, int], list[tuple[float, int, int]]] = {}
    total_valid = 0
    for ws_id, wpath in pairs:
        if not wpath.exists():
            continue
        try:
            with open_sqlite(wpath, timeout=6) as conn:
                conn.row_factory = sqlite3.Row
                seq_map, valid_n = _extract_clean_sequences_by_key(
                    conn, allowed_material_ids=allowed_material_ids, ws_id=ws_id
                )
                total_valid += valid_n
                for k, seq in seq_map.items():
                    merged.setdefault(k, []).extend(seq)
        except Exception:  # noqa: BLE001
            logger.debug("Cross-DB FSRS extraction skipped for %s", wpath, exc_info=True)

    histories: list[list[tuple[float, int, int]]] = []
    for seq in merged.values():
        if len(seq) >= 2:
            seq.sort(key=lambda tup: tup[0])
            histories.append(seq)
    return (histories, total_valid)


def _should_aggregate_all(db_path: Path | None, aggregate_all: bool | None) -> bool:
    if aggregate_all is not None:
        return bool(aggregate_all)
    if extract_clean_card_histories is not _ORIG_EXTRACT_CLEAN_CARD_HISTORIES:
        return False
    if db_path is None:
        return True
    try:
        target_res = Path(db_path).resolve()
    except OSError:
        target_res = Path(db_path)
    discovered = _discover_active_workspace_dbs()
    return any(
        (p.resolve() if p.exists() else p) == target_res
        for _, p in discovered
    )


def evaluate_sequence_log_loss(
    histories: list[list[tuple[float, int, int]]],
    weights: Sequence[float],
    *,
    min_cutoff_ts: float | None = None,
    max_cutoff_ts: float | None = None,
) -> tuple[float, int]:
    """Compute mean Binary Cross-Entropy (Log-Loss) on delayed transitions (`elapsed >= 0.5d`)
    whose review timestamp falls within `[min_cutoff_ts, max_cutoff_ts)`."""
    w = normalize_fsrs_weights(weights)
    decay = fsrs_decay_for_weights(w)
    loss_sum = 0.0
    n_obs = 0

    for seq in histories:
        first_ts, first_g, _ = seq[0]
        s = max(0.1, w[first_g - 1])
        d0 = min(10.0, max(1.0, w[4] - math.exp(w[5] * (first_g - 1.0)) + 1.0))
        d10 = d0
        prev_ts = first_ts

        for ts, g, hit in seq[1:]:
            elapsed = max(0.0, (ts - prev_ts) / DAY)
            if elapsed >= 0.5:
                in_window = True
                if min_cutoff_ts is not None and ts < min_cutoff_ts:
                    in_window = False
                if max_cutoff_ts is not None and ts >= max_cutoff_ts:
                    in_window = False
                if in_window:
                    pred_r = fsrs_power_forgetting_curve(elapsed, s, decay=decay)
                    p = min(1.0 - 1e-5, max(1e-5, pred_r))
                    loss_sum += -(hit * math.log(p) + (1 - hit) * math.log(1.0 - p))
                    n_obs += 1
            s, d10, _ = fsrs_step_dsr(
                stability_days=s,
                difficulty_d10=d10,
                elapsed_days=elapsed,
                grade=g,
                weights=w,
            )
            prev_ts = ts

    if n_obs == 0:
        return (0.0, 0)
    return (loss_sum / n_obs, n_obs)


def _fit_weights_torch(
    histories: list[list[tuple[float, int, int]]],
    split_ts: float,
    *,
    epochs: int = 45,
    lr: float = 0.035,
    l2_reg: float = 0.015,
) -> tuple[float, ...]:
    """Differentiable PyTorch Adam optimization over the 19 FSRS-5 parameters on train split (`ts < split_ts`)."""
    import torch

    default_t = torch.tensor(list(DEFAULT_FSRS_WEIGHTS), dtype=torch.float64)
    w_param = default_t.clone().detach().requires_grad_(True)
    lo_t = torch.tensor([b[0] for b in _WEIGHT_BOUNDS], dtype=torch.float64)
    hi_t = torch.tensor([b[1] for b in _WEIGHT_BOUNDS], dtype=torch.float64)

    opt = torch.optim.Adam([w_param], lr=lr)

    for _ in range(epochs):
        opt.zero_grad()
        w = torch.clamp(w_param, min=lo_t, max=hi_t)
        decay_t = -w[20]
        factor_t = torch.pow(torch.tensor(0.9, dtype=torch.float64), 1.0 / decay_t) - 1.0
        total_loss = torch.tensor(0.0, dtype=torch.float64)
        count = 0

        for seq in histories:
            first_ts, first_g, _ = seq[0]
            if first_ts >= split_ts:
                continue
            s = torch.clamp(w[first_g - 1], min=0.1)
            d = torch.clamp(w[4] - torch.exp(w[5] * (first_g - 1.0)) + 1.0, 1.0, 10.0)
            prev_ts = first_ts

            for ts, g, hit in seq[1:]:
                if ts >= split_ts:
                    break
                elapsed = max(0.0, (ts - prev_ts) / DAY)
                r_prev = torch.pow(1.0 + factor_t * (elapsed / torch.clamp(s, min=0.1)), decay_t)
                if elapsed >= 0.5:
                    p = torch.clamp(r_prev, 1e-5, 1.0 - 1e-5)
                    y = float(hit)
                    total_loss = total_loss - (y * torch.log(p) + (1.0 - y) * torch.log(1.0 - p))
                    count += 1

                # Differentiable FSRS-6 transition
                d0_easy = torch.clamp(w[4] - torch.exp(w[5] * 3.0) + 1.0, 1.0, 10.0)
                delta_d = -w[6] * (float(g) - 3.0)
                d_damped = d + delta_d * ((10.0 - d) / 9.0)
                d = torch.clamp(w[7] * d0_easy + (1.0 - w[7]) * d_damped, 1.0, 10.0)

                if elapsed < 1.0:
                    s_inc = torch.exp(w[17] * (float(g) - 3.0 + w[18])) * torch.pow(
                        torch.clamp(s, min=0.1), -w[19]
                    )
                    if g >= 3:
                        s_inc = torch.clamp(s_inc, min=1.0)
                    s = torch.clamp(s * s_inc, min=0.1, max=3650.0)
                elif g == 1:
                    s_f = (
                        w[11]
                        * torch.pow(d, -w[12])
                        * (torch.pow(s + 1.0, w[13]) - 1.0)
                        * torch.exp(w[14] * (1.0 - r_prev))
                    )
                    s = torch.clamp(torch.minimum(s, s_f), min=0.1)
                else:
                    hard_p = w[15] if g == 2 else 1.0
                    easy_b = w[16] if g == 4 else 1.0
                    inc = (
                        torch.exp(w[8])
                        * (11.0 - d)
                        * torch.pow(torch.clamp(s, min=0.1), -w[9])
                        * (torch.exp(w[10] * (1.0 - r_prev)) - 1.0)
                        * hard_p
                        * easy_b
                    )
                    s = torch.clamp(s * (1.0 + inc), min=0.1, max=3650.0)
                prev_ts = ts

        if count == 0:
            break
        prior_pen = l2_reg * torch.mean(((w - default_t) / (torch.abs(default_t) + 0.5)) ** 2)
        obj = (total_loss / count) + prior_pen
        obj.backward()
        opt.step()
        with torch.no_grad():
            w_param.copy_(torch.clamp(w_param, min=lo_t, max=hi_t))

    return _clamp_weights(w_param.detach().tolist())


# High-leverage FSRS-6 parameter indices ordered by impact on forgetting curve Log-Loss.
_COORDINATE_OPT_INDICES: tuple[int, ...] = (
    20,  # forgetting decay magnitude w20
    2,   # initial stability (Good)
    8,   # recall stability growth exponent
    10,  # recall retrievability gain
    9,   # recall stability saturation
    1,   # initial stability (Hard)
    3,   # initial stability (Easy)
    0,   # initial stability (Again)
    11,  # post-lapse stability base
    14,  # post-lapse retrievability exponent
    4,   # initial difficulty base
    6,   # difficulty delta weight
    15,  # Hard recall penalty
    16,  # Easy recall bonus
    5,   # initial difficulty exponent
)


def _fit_weights_coordinate_descent(
    histories: list[list[tuple[float, int, int]]],
    split_ts: float,
    *,
    l2_reg: float = 0.015,
    step_scales: tuple[float, ...] = (0.35, 0.16, 0.07),
) -> tuple[float, ...]:
    """Zero-PyTorch pure-Python coordinate-descent optimizer over 21 FSRS-6 parameters.

    Uses the exact same FSRS-6 transition equations as :func:`evaluate_sequence_log_loss`
    and :func:`fsrs_step_specimen_memory`, ensuring < 1e-6 numerical parity with online
    scheduling while running in < 1s on 1,000 review sequences without PyTorch.
    """
    defaults = tuple(float(x) for x in DEFAULT_FSRS_WEIGHTS)
    best = list(defaults)

    def _objective(cand: Sequence[float]) -> tuple[float, int]:
        clamped = _clamp_weights(cand)
        ll, n_obs = evaluate_sequence_log_loss(histories, clamped, max_cutoff_ts=split_ts)
        if n_obs == 0:
            return (float("inf"), 0)
        pen = 0.0
        for idx in range(21):
            denom = abs(defaults[idx]) + 0.5
            diff = (clamped[idx] - defaults[idx]) / denom
            pen += diff * diff
        return (ll + l2_reg * (pen / 21.0), n_obs)

    best_obj, n_train = _objective(best)
    if n_train == 0 or not math.isfinite(best_obj):
        return _clamp_weights(defaults)

    for scale in step_scales:
        improved_round = False
        for idx in _COORDINATE_OPT_INDICES:
            lo, hi = _WEIGHT_BOUNDS[idx]
            span = hi - lo
            base_val = best[idx]
            step = max(0.01, min(span * 0.25, (abs(base_val) + 0.25) * scale))

            best_local_val = base_val
            best_local_obj = best_obj
            for direction in (1.0, -1.0):
                trial_val = min(hi, max(lo, base_val + direction * step))
                if abs(trial_val - base_val) < 1e-6:
                    continue
                trial = list(best)
                trial[idx] = trial_val
                trial_obj, _ = _objective(trial)
                if trial_obj + 1e-6 < best_local_obj:
                    best_local_obj = trial_obj
                    best_local_val = trial_val
                    # Probe one accelerated step in the improving direction
                    accel_val = min(hi, max(lo, base_val + direction * step * 2.0))
                    if abs(accel_val - trial_val) >= 1e-6:
                        trial2 = list(best)
                        trial2[idx] = accel_val
                        trial2_obj, _ = _objective(trial2)
                        if trial2_obj + 1e-6 < best_local_obj:
                            best_local_obj = trial2_obj
                            best_local_val = accel_val

            if best_local_val != base_val:
                best[idx] = best_local_val
                best = list(_clamp_weights(best))
                best_obj = best_local_obj
                improved_round = True
        if not improved_round:
            break

    return _clamp_weights(best)


# One observation seeds the state. Only delayed retrievals supply a training target.
_MAX_HISTORY_PER_CARD = 21
_MIN_CARDS = 20


def _fit_sample(histories):
    sample = []
    count = 0
    for history in histories:
        seq = history[-_MAX_HISTORY_PER_CARD:]
        delayed = sum(b[0] - a[0] >= DAY / 2 for a, b in zip(seq, seq[1:]))
        if delayed:
            sample.append(seq)
            count += 1 + delayed
    return sample, count


def _holdout_boundary(histories) -> float | None:
    transitions = sorted(
        (b[0], card, b[2])
        for card, seq in enumerate(histories)
        for a, b in zip(seq, seq[1:])
        if b[0] - a[0] >= DAY / 2
    )
    if len(histories) < _MIN_CARDS or not transitions:
        return None
    # Equal timestamps stay on the same side. Neither outcome may be supplied
    # by a single outlying card on either side of the chronological split.
    cutoff = transitions[len(transitions) * 4 // 5][0]
    for training, minimum, cards in ((True, 120, 16), (False, 30, 8)):
        rows = [(card, hit) for ts, card, hit in transitions if (ts < cutoff) == training]
        if len(rows) < minimum or len({c for c, _ in rows}) < cards:
            return None
        if any(len({c for c, h in rows if h == outcome}) < 2 for outcome in (0, 1)):
            return None
    return cutoff


def _holdout_scores(histories, weights, cutoff: float) -> tuple[float, float]:
    scores = [evaluate_sequence_log_loss([seq], weights, min_cutoff_ts=cutoff) for seq in histories]
    scores = [(loss, n) for loss, n in scores if n]
    if not scores:
        return math.inf, math.inf
    return (
        sum(loss * n for loss, n in scores) / sum(n for _, n in scores),
        sum(loss for loss, _ in scores) / len(scores),
    )


def _safe_transfer(weights: Sequence[float]) -> bool:
    """Probe unseen states before activating a global profile, before the 365-day cap."""
    if weights is None or checked_fsrs_weights(weights) is None:
        return False
    for stability in (1.0, 7.0, 30.0, 90.0):
        for difficulty in (2.0, 5.0, 9.0):
            for gap in (0.1, stability, stability * 2):
                for grade in (1, 2, 3, 4):
                    state = dict(stability_days=stability, difficulty_d10=difficulty,
                                 elapsed_days=gap, grade=grade)
                    baseline = fsrs_step_dsr(**state, weights=DEFAULT_FSRS_WEIGHTS)[0]
                    candidate = fsrs_step_dsr(**state, weights=weights)[0]
                    if not math.isfinite(candidate) or not 0.1 <= candidate / baseline <= 3.0:
                        return False
                    if baseline < 180 and candidate >= 365:
                        return False
    return True


def fit_personalized_fsrs_weights(
    db_path: Path,
    *,
    force: bool = False,
    min_reviews: int = MIN_VALID_REVIEWS_FOR_FIT,
    now: float | None = None,
    allowed_material_ids: set[str] | None = None,
    aggregate_all: bool | None = None,
    prefer_torch: bool = False,
) -> dict[str, Any]:
    """Fit FSRS-6 weights on local (or cross-workspace aggregated) history and activate ONLY if chronological holdout Log-Loss improves."""
    moment = time.time() if now is None else validate_review_time(now)
    use_agg = _should_aggregate_all(db_path, aggregate_all)
    with open_sqlite(db_path, timeout=15) as conn:
        conn.row_factory = sqlite3.Row
        ensure_personalized_fsrs_table(conn)
        if use_agg:
            histories, valid_count = extract_cross_workspace_card_histories(
                db_path, allowed_material_ids=allowed_material_ids
            )
        else:
            histories, valid_count = extract_clean_card_histories(
                conn, allowed_material_ids=allowed_material_ids
            )
        existing = conn.execute(
            "SELECT * FROM practice_personalized_fsrs WHERE singleton_id = 1"
        ).fetchone()

    histories, valid_count = _fit_sample(histories)
    if valid_count < min_reviews:
        return get_personalized_fsrs_profile(
            db_path,
            min_reviews=min_reviews,
            allowed_material_ids=allowed_material_ids,
            aggregate_all=use_agg,
        )

    if not force and existing is not None:
        if existing["reset_at"] is not None:
            return get_personalized_fsrs_profile(
                db_path,
                min_reviews=min_reviews,
                allowed_material_ids=allowed_material_ids,
                aggregate_all=use_agg,
            )
        prev_n = int(existing["valid_reviews_at_fit"] or 0)
        prev_t = float(existing["fitted_at"] or 0.0)
        if (valid_count - prev_n) < REFIT_DELTA_REVIEWS and (
            moment - prev_t
        ) < REFIT_INTERVAL_SECONDS:
            return get_personalized_fsrs_profile(
                db_path,
                min_reviews=min_reviews,
                allowed_material_ids=allowed_material_ids,
                aggregate_all=use_agg,
            )

    split_ts = _holdout_boundary(histories)
    if split_ts is None:
        return get_personalized_fsrs_profile(
            db_path, min_reviews=min_reviews, allowed_material_ids=allowed_material_ids,
            aggregate_all=use_agg,
        )

    default_ll, default_card_ll = _holdout_scores(histories, DEFAULT_FSRS_WEIGHTS, split_ts)
    optimizer_backend = "coordinate_descent"
    if prefer_torch:
        optimizer_backend = "torch"
        try:
            cand_weights = _fit_weights_torch(histories, split_ts)
        except Exception as exc:  # noqa: BLE001
            logger.info(
                "PyTorch FSRS optimizer unavailable (%s); running pure-Python coordinate-descent optimizer",
                exc,
            )
            optimizer_backend = "coordinate_descent"
            try:
                cand_weights = _fit_weights_coordinate_descent(histories, split_ts)
            except Exception as fallback_exc:  # noqa: BLE001
                logger.warning(
                    "Coordinate-descent FSRS optimizer failed (%s); keeping default weights",
                    fallback_exc,
                )
                cand_weights = tuple(DEFAULT_FSRS_WEIGHTS)
    else:
        try:
            cand_weights = _fit_weights_coordinate_descent(histories, split_ts)
        except Exception as fallback_exc:  # noqa: BLE001
            logger.warning(
                "Coordinate-descent FSRS optimizer failed (%s); keeping default weights",
                fallback_exc,
            )
            cand_weights = tuple(DEFAULT_FSRS_WEIGHTS)

    if _safe_transfer(cand_weights):
        cand_ll, card_ll = _holdout_scores(histories, cand_weights, split_ts)
    else:
        cand_ll = card_ll = math.inf
    improved = cand_ll + 1e-4 < default_ll and card_ll < default_card_ll
    if improved and existing is not None and existing["active"]:
        prior = _read_db_profile_cached(db_path)["weights"]
        if prior is not None:
            prev_ll, prev_card_ll = _holdout_scores(histories, prior, split_ts)
            improved = cand_ll < prev_ll and card_ll < prev_card_ll
    if not improved:
        profile = get_personalized_fsrs_profile(
            db_path, min_reviews=min_reviews, allowed_material_ids=allowed_material_ids,
            aggregate_all=use_agg,
        )
        profile["optimizer_backend"] = optimizer_backend
        return profile
    chosen_weights = cand_weights

    with open_sqlite(db_path, timeout=15) as conn:
        conn.row_factory = sqlite3.Row
        ensure_personalized_fsrs_table(conn)
        # Training runs without the writer lock. Only publish if reset or an
        # overlapping fit hasn't changed the profile since we read it.
        conn.execute("BEGIN IMMEDIATE")
        current = conn.execute(
            "SELECT * FROM practice_personalized_fsrs WHERE singleton_id = 1"
        ).fetchone()
        if current != existing:
            conn.rollback()
            return get_personalized_fsrs_profile(
                db_path,
                min_reviews=min_reviews,
                allowed_material_ids=allowed_material_ids,
                aggregate_all=use_agg,
            )
        conn.execute(
            """
            INSERT INTO practice_personalized_fsrs(
                singleton_id, active, weights_json, valid_reviews_at_fit,
                default_holdout_log_loss, personalized_holdout_log_loss, fitted_at, reset_at
            ) VALUES (1, ?, ?, ?, ?, ?, ?, NULL)
            ON CONFLICT(singleton_id) DO UPDATE SET
                active = excluded.active,
                weights_json = excluded.weights_json,
                valid_reviews_at_fit = excluded.valid_reviews_at_fit,
                default_holdout_log_loss = excluded.default_holdout_log_loss,
                personalized_holdout_log_loss = excluded.personalized_holdout_log_loss,
                fitted_at = excluded.fitted_at,
                reset_at = NULL
            """,
            (
                1 if improved else 0,
                json.dumps(list(chosen_weights)),
                valid_count,
                round(default_ll, 5),
                round(cand_ll, 5),
                moment,
            ),
        )
        conn.commit()

    _WEIGHT_CACHE.pop(str(db_path), None)
    _PROFILE_META_CACHE.pop(str(db_path), None)
    if use_agg:
        # Mirror unified fit across active workspace DBs so cognition/store and other workspaces stay in sync
        for _, wpath in _discover_active_workspace_dbs():
            if not wpath.exists():
                continue
            try:
                if wpath.resolve() == db_path.resolve():
                    continue
            except OSError:
                if str(wpath) == str(db_path):
                    continue
            try:
                with open_sqlite(wpath, timeout=8) as wconn:
                    wconn.row_factory = sqlite3.Row
                    ensure_personalized_fsrs_table(wconn)
                    wcur = wconn.execute(
                        "SELECT reset_at FROM practice_personalized_fsrs WHERE singleton_id = 1"
                    ).fetchone()
                    if wcur is not None and wcur["reset_at"] is not None:
                        continue
                    wconn.execute(
                        """
                        INSERT INTO practice_personalized_fsrs(
                            singleton_id, active, weights_json, valid_reviews_at_fit,
                            default_holdout_log_loss, personalized_holdout_log_loss, fitted_at, reset_at
                        ) VALUES (1, ?, ?, ?, ?, ?, ?, NULL)
                        ON CONFLICT(singleton_id) DO UPDATE SET
                            active = excluded.active,
                            weights_json = excluded.weights_json,
                            valid_reviews_at_fit = excluded.valid_reviews_at_fit,
                            default_holdout_log_loss = excluded.default_holdout_log_loss,
                            personalized_holdout_log_loss = excluded.personalized_holdout_log_loss,
                            fitted_at = excluded.fitted_at,
                            reset_at = NULL
                        """,
                        (
                            1 if improved else 0,
                            json.dumps(list(chosen_weights)),
                            valid_count,
                            round(default_ll, 5),
                            round(cand_ll, 5),
                            moment,
                        ),
                    )
                    wconn.commit()
                _WEIGHT_CACHE.pop(str(wpath), None)
                _PROFILE_META_CACHE.pop(str(wpath), None)
            except Exception:  # noqa: BLE001
                logger.debug("Mirror FSRS profile skipped for %s", wpath, exc_info=True)

    profile = get_personalized_fsrs_profile(
        db_path,
        min_reviews=min_reviews,
        allowed_material_ids=allowed_material_ids,
        aggregate_all=use_agg,
    )
    profile["optimizer_backend"] = optimizer_backend
    return profile


def reset_personalized_fsrs_weights(
    db_path: Path, *, now: float | None = None, allowed_material_ids: set[str] | None = None
) -> dict[str, Any]:
    """Q12: 1-click restore to default FSRS-5 weights."""
    moment = time.time() if now is None else validate_review_time(now)
    with open_sqlite(db_path, timeout=10) as conn:
        ensure_personalized_fsrs_table(conn)
        conn.execute(
            """
            INSERT INTO practice_personalized_fsrs(
                singleton_id, active, weights_json, valid_reviews_at_fit,
                default_holdout_log_loss, personalized_holdout_log_loss, fitted_at, reset_at
            ) VALUES (1, 0, ?, 0, NULL, NULL, ?, ?)
            ON CONFLICT(singleton_id) DO UPDATE SET
                active = 0,
                weights_json = excluded.weights_json,
                reset_at = excluded.reset_at
            """,
            (json.dumps(list(DEFAULT_FSRS_WEIGHTS)), moment, moment),
        )
        conn.commit()
    _WEIGHT_CACHE.pop(str(db_path), None)
    _PROFILE_META_CACHE.pop(str(db_path), None)
    return get_personalized_fsrs_profile(db_path, allowed_material_ids=allowed_material_ids)


def _read_db_profile_cached(db_path: Path) -> dict[str, Any]:
    key = str(db_path)
    now = time.time()
    try:
        stamp = db_path.stat().st_mtime_ns
        wal = db_path.with_name(db_path.name + "-wal")
        wal_stamp = wal.stat().st_mtime_ns if wal.is_file() else 0
    except FileNotFoundError:
        stamp, wal_stamp = 0, 0
    revision = (stamp, wal_stamp)
    cached = _PROFILE_META_CACHE.get(key)
    if cached is not None and revision == cached[1] and (now - cached[0]) < 15.0:
        return cached[2]

    meta: dict[str, Any] = {
        "has_row": False,
        "weights": None,
        "reset": False,
        "fitted_at": 0.0,
        "reset_at": None,
        "event_ts": 0.0,
    }
    try:
        with open_sqlite(db_path, timeout=4) as conn:
            conn.row_factory = sqlite3.Row
            has_tbl = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_personalized_fsrs'"
            ).fetchone()
            if has_tbl:
                cols = {
                    str(r[1])
                    for r in conn.execute("PRAGMA table_info(practice_personalized_fsrs)").fetchall()
                }
                select_cols = [
                    c
                    for c in ("active", "weights_json", "fitted_at", "reset_at", "updated_at")
                    if c in cols
                ]
                if select_cols and "weights_json" in cols:
                    where_sql = "WHERE singleton_id = 1" if "singleton_id" in cols else ""
                    row = conn.execute(
                        f"SELECT {', '.join(select_cols)} FROM practice_personalized_fsrs {where_sql} LIMIT 1"  # nosec B608
                    ).fetchone()
                    if row is not None:
                        meta["has_row"] = True
                        active_val = int(row["active"] or 0) if "active" in cols else 1
                        reset_at_raw = row["reset_at"] if "reset_at" in cols else None
                        reset_at_val = float(reset_at_raw) if reset_at_raw is not None else None
                        fitted_raw = (
                            row["fitted_at"]
                            if "fitted_at" in cols
                            else (row["updated_at"] if "updated_at" in cols else 0.0)
                        )
                        fitted_val = float(fitted_raw or 0.0)
                        is_reset = reset_at_val is not None and active_val == 0
                        meta["reset"] = is_reset
                        meta["fitted_at"] = fitted_val
                        meta["reset_at"] = reset_at_val
                        meta["event_ts"] = (
                            max(fitted_val, reset_at_val)
                            if (is_reset and reset_at_val is not None)
                            else fitted_val
                        )
                        if active_val == 1 and reset_at_val is None:
                            parsed = json.loads(row["weights_json"] or "[]")
                            if isinstance(parsed, list) and len(parsed) in (19, 21):
                                meta["weights"] = checked_fsrs_weights(parsed)
    except Exception:  # noqa: BLE001
        logger.debug("Failed to read personalized FSRS weights metadata", exc_info=True)
    _PROFILE_META_CACHE[key] = (now, revision, meta)
    _WEIGHT_CACHE[key] = (now, revision, meta["weights"])
    return meta


def get_active_fsrs_weights(
    db_path: Path | None = None,
    *,
    aggregate_all: bool = True,
) -> tuple[float, ...]:
    return (
        get_cached_personalized_weights(db_path, aggregate_all=aggregate_all)
        or tuple(DEFAULT_FSRS_WEIGHTS)
    )


def get_cached_personalized_weights(
    db_path: Path | None = None,
    *,
    aggregate_all: bool = True,
) -> tuple[float, ...] | None:
    """Read the active profile once per 15-second cache window, optionally aggregating across active workspaces."""
    if not aggregate_all:
        if db_path is not None and db_path.exists():
            meta = _read_db_profile_cached(db_path)
            if meta["reset"] or meta["weights"] is None:
                return None
            return meta["weights"]
        return None

    candidate_paths: list[Path] = []
    seen_resolved: set[Path] = set()
    raw_paths: list[Path] = []
    if db_path is not None:
        raw_paths.append(db_path)
    raw_paths.extend(wpath for _, wpath in _discover_active_workspace_dbs())
    for p in raw_paths:
        if not p.exists():
            continue
        try:
            res = p.resolve()
        except OSError:
            res = p
        if res not in seen_resolved:
            seen_resolved.add(res)
            candidate_paths.append(p)

    if not candidate_paths:
        return None

    best_meta: dict[str, Any] | None = None
    best_ts = -1.0
    for cpath in candidate_paths:
        meta = _read_db_profile_cached(cpath)
        if not meta.get("has_row"):
            continue
        ev_ts = float(meta.get("event_ts") or 0.0)
        is_reset_or_empty = bool(meta.get("reset")) or (meta.get("weights") is None)
        # Ignore un-fitted placeholder rows (active=0, not reset, no weights, timestamp<=0)
        if not meta.get("reset") and meta.get("weights") is None and ev_ts <= 0.0:
            continue
        if best_meta is None:
            best_meta = meta
            best_ts = ev_ts
        elif ev_ts > best_ts:
            best_meta = meta
            best_ts = ev_ts
        elif ev_ts == best_ts and is_reset_or_empty and not (
            bool(best_meta.get("reset")) or best_meta.get("weights") is None
        ):
            best_meta = meta
            best_ts = ev_ts

    if best_meta is None:
        return None
    if best_meta.get("reset") or best_meta.get("weights") is None:
        return None
    return best_meta["weights"]


def get_personalized_fsrs_profile(
    db_path: Path,
    *,
    min_reviews: int = MIN_VALID_REVIEWS_FOR_FIT,
    allowed_material_ids: set[str] | None = None,
    aggregate_all: bool | None = None,
) -> dict[str, Any]:
    use_agg = _should_aggregate_all(db_path, aggregate_all)
    if not db_path.exists():
        histories = []
        if use_agg:
            histories, _ = extract_cross_workspace_card_histories(
                db_path, allowed_material_ids=allowed_material_ids
            )
        return {
            "active": False,
            "valid_reviews": _fit_sample(histories)[1],
            "min_reviews_required": min_reviews,
            "default_holdout_log_loss": None,
            "personalized_holdout_log_loss": None,
            "fitted_at": None,
            "weights": list(DEFAULT_FSRS_WEIGHTS),
        }
    with open_sqlite(db_path, timeout=6) as conn:
        conn.row_factory = sqlite3.Row
        ensure_personalized_fsrs_table(conn)
        if use_agg:
            histories, _ = extract_cross_workspace_card_histories(
                db_path, allowed_material_ids=allowed_material_ids
            )
        else:
            histories, _ = extract_clean_card_histories(
                conn, allowed_material_ids=allowed_material_ids
            )
        row = conn.execute(
            "SELECT * FROM practice_personalized_fsrs WHERE singleton_id = 1"
        ).fetchone()
    if row is None:
        return {
            "active": False,
            "valid_reviews": _fit_sample(histories)[1],
            "min_reviews_required": min_reviews,
            "default_holdout_log_loss": None,
            "personalized_holdout_log_loss": None,
            "fitted_at": None,
            "weights": list(DEFAULT_FSRS_WEIGHTS),
        }
    active = bool(int(row["active"] or 0) == 1 and row["reset_at"] is None)
    try:
        parsed_w = json.loads(row["weights_json"] or "[]")
        checked = checked_fsrs_weights(parsed_w) if isinstance(parsed_w, list) else None
    except (TypeError, ValueError):
        checked = None
    active = active and checked is not None
    w_list = list(checked if active else DEFAULT_FSRS_WEIGHTS)
    return {
        "active": active,
        "fsrs_version": 6 if len(w_list) == 21 else 5,
        "valid_reviews": _fit_sample(histories)[1],
        "min_reviews_required": min_reviews,
        "default_holdout_log_loss": (
            float(row["default_holdout_log_loss"])
            if row["default_holdout_log_loss"] is not None
            else None
        ),
        "personalized_holdout_log_loss": (
            float(row["personalized_holdout_log_loss"])
            if row["personalized_holdout_log_loss"] is not None
            else None
        ),
        "fitted_at": float(row["fitted_at"]) if row["fitted_at"] is not None else None,
        "weights": w_list if active else list(DEFAULT_FSRS_WEIGHTS),
    }


def maybe_schedule_idle_fsrs_refit(
    db_path: Path,
    *,
    allowed_material_ids: set[str] | frozenset[str] | None = None,
    aggregate_all: bool | None = None,
) -> None:
    """Spawn a low-priority background thread to refit personalized FSRS weights on idle
    once >= 400 valid reviews exist and (+200 reviews or >= 7 days elapsed)."""
    if allowed_material_ids is not None:
        captured_allowed: set[str] | None = set(allowed_material_ids)
    else:
        from deeptutor.multi_user.learning_access import assigned_reading_material_ids

        raw_allowed = assigned_reading_material_ids()
        captured_allowed = set(raw_allowed) if raw_allowed is not None else None

    key = str(db_path)
    with _IN_FLIGHT_LOCK:
        if key in _IN_FLIGHT_PATHS:
            return
        _IN_FLIGHT_PATHS.add(key)

    def _worker() -> None:
        try:
            # Brief delay so the active HTTP review transaction finishes with zero contention
            time.sleep(0.35)
            use_agg = _should_aggregate_all(db_path, aggregate_all)
            with open_sqlite(db_path, timeout=6) as conn:
                conn.row_factory = sqlite3.Row
                ensure_personalized_fsrs_table(conn)
                row = conn.execute(
                    "SELECT valid_reviews_at_fit, fitted_at, reset_at FROM practice_personalized_fsrs WHERE singleton_id = 1"
                ).fetchone()
                if use_agg:
                    histories, _ = extract_cross_workspace_card_histories(
                        db_path, allowed_material_ids=captured_allowed
                    )
                else:
                    histories, _ = extract_clean_card_histories(
                        conn, allowed_material_ids=captured_allowed
                    )
            _, approx_n = _fit_sample(histories)
            if approx_n < MIN_VALID_REVIEWS_FOR_FIT:
                return
            if row is not None and row["reset_at"] is not None:
                # Respect manual user reset until user explicitly clicks refit
                return
            if row is not None:
                prev_n = int(row["valid_reviews_at_fit"] or 0)
                prev_t = float(row["fitted_at"] or 0.0)
                if (approx_n - prev_n) < REFIT_DELTA_REVIEWS and (time.time() - prev_t) < REFIT_INTERVAL_SECONDS:
                    return
            if aggregate_all is not None:
                fit_personalized_fsrs_weights(
                    db_path,
                    force=False,
                    allowed_material_ids=captured_allowed,
                    aggregate_all=aggregate_all,
                )
            else:
                fit_personalized_fsrs_weights(
                    db_path, force=False, allowed_material_ids=captured_allowed
                )
        except Exception:  # noqa: BLE001
            logger.debug("Idle FSRS refit skipped", exc_info=True)
        finally:
            with _IN_FLIGHT_LOCK:
                _IN_FLIGHT_PATHS.discard(key)

    from contextvars import copy_context

    context = copy_context()
    threading.Thread(
        target=context.run, args=(_worker,), name="fsrs-idle-refit", daemon=True
    ).start()


# ---------------------------------------------------------------------------
# Hard-Misuse Drift Detection & Reversible Batch Remedy (MIT reference idea:
# open-spaced-repetition/fsrs4anki-helper `remedy.py`, rebuilt natively for
# Lucern SQLite with full lossless snapshot tables and exact undo guarantees)
# ---------------------------------------------------------------------------

MIN_REVIEWS_FOR_HARD_DRIFT = 30
_GRADE_TO_RATING = {1: "again", 2: "hard", 3: "good", 4: "easy"}


def ensure_hard_misuse_remedy_tables(conn: sqlite3.Connection) -> None:
    """Create lossless audit & undo snapshot tables for Hard->Again batch remedies."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS practice_fsrs_remedy_batches (
            batch_id TEXT PRIMARY KEY,
            remedy_kind TEXT NOT NULL DEFAULT 'hard_to_again',
            start_ts REAL NOT NULL,
            end_ts REAL NOT NULL,
            created_at REAL NOT NULL,
            undone_at REAL,
            affected_event_count INTEGER NOT NULL DEFAULT 0,
            affected_cognition_count INTEGER NOT NULL DEFAULT 0,
            affected_card_count INTEGER NOT NULL DEFAULT 0,
            note TEXT NOT NULL DEFAULT '',
            snapshot_meta_json TEXT NOT NULL DEFAULT '{}'
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS practice_fsrs_remedy_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            batch_id TEXT NOT NULL REFERENCES practice_fsrs_remedy_batches(batch_id) ON DELETE CASCADE,
            table_name TEXT NOT NULL,
            row_key_col TEXT NOT NULL,
            row_key TEXT NOT NULL,
            entry_id INTEGER,
            prev_rating TEXT,
            prev_fsrs_rating INTEGER,
            prev_is_correct INTEGER,
            prev_outcome_json TEXT,
            new_rating TEXT,
            new_fsrs_rating INTEGER,
            new_is_correct INTEGER,
            new_outcome_json TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_fsrs_remedy_items_batch
        ON practice_fsrs_remedy_items(batch_id)
        """
    )


def analyze_hard_misuse_events(
    events: Sequence[Mapping[str, Any]],
    *,
    min_reviews: int = MIN_REVIEWS_FOR_HARD_DRIFT,
    fitted_weights: Sequence[float] | None = None,
) -> dict[str, Any]:
    """Analyze a chronological review stream for habitual ``Again -> Hard`` misuse drift."""
    min_req = max(5, int(min_reviews))
    counts = {"again": 0, "hard": 0, "good": 0, "easy": 0}
    contradictory_hard = 0
    by_card: dict[int, list[tuple[float, str, bool | None, int, int]]] = {}
    hard_timestamps: list[float] = []

    for ev in events:
        raw_rating = str(ev.get("rating") or "").strip().lower()
        if raw_rating not in counts:
            continue
        try:
            ts = validate_review_time(ev.get("reviewed_at", 0.0))
        except (TypeError, ValueError, OverflowError):
            continue
        counts[raw_rating] += 1
        correct = ev.get("correct")
        if correct not in (True, False, None):
            correct = bool(correct)
        hint_lvl = int(ev.get("hint_level_used") or 0)
        ans_rev = int(ev.get("answer_revealed") or 0)
        if raw_rating == "hard":
            hard_timestamps.append(ts)
            if correct is False or hint_lvl > 0 or ans_rev != 0:
                contradictory_hard += 1
        raw_entry = ev.get("entry_id")
        if raw_entry is not None:
            try:
                eid = int(raw_entry)
                by_card.setdefault(eid, []).append((ts, raw_rating, correct, hint_lvl, ans_rev))
            except (TypeError, ValueError):
                pass

    total = sum(counts.values())
    again_cnt = counts["again"]
    hard_cnt = counts["hard"]
    good_cnt = counts["good"]
    easy_cnt = counts["easy"]

    again_rate = round(again_cnt / total, 4) if total else 0.0
    hard_rate = round(hard_cnt / total, 4) if total else 0.0
    struggle_total = again_cnt + hard_cnt
    hard_share_of_struggle = round(hard_cnt / struggle_total, 4) if struggle_total else 0.0

    post_hard_transitions = 0
    post_hard_clean_passes = 0
    post_hard_repeat_hard = 0
    post_hard_lapses = 0
    post_good_transitions = 0
    post_good_clean_passes = 0

    for seq in by_card.values():
        if len(seq) < 2:
            continue
        seq.sort(key=lambda item: item[0])
        for prev, nxt in zip(seq, seq[1:]):
            prev_ts, prev_r, _, _, _ = prev
            nxt_ts, nxt_r, nxt_corr, nxt_hint, nxt_rev = nxt
            if nxt_ts < prev_ts:
                continue
            is_clean_pass = (
                nxt_r in ("good", "easy")
                and nxt_corr is not False
                and nxt_hint == 0
                and nxt_rev == 0
            )
            is_lapse = nxt_r == "again" or nxt_corr is False or nxt_hint > 0
            if prev_r == "hard":
                post_hard_transitions += 1
                if is_clean_pass:
                    post_hard_clean_passes += 1
                if nxt_r == "hard":
                    post_hard_repeat_hard += 1
                if is_lapse:
                    post_hard_lapses += 1
            elif prev_r == "good":
                post_good_transitions += 1
                if is_clean_pass:
                    post_good_clean_passes += 1

    post_hard_clean_pass_rate = (
        round(post_hard_clean_passes / post_hard_transitions, 4)
        if post_hard_transitions
        else None
    )
    post_hard_repeat_hard_rate = (
        round(post_hard_repeat_hard / post_hard_transitions, 4)
        if post_hard_transitions
        else None
    )
    post_hard_lapse_rate = (
        round(post_hard_lapses / post_hard_transitions, 4)
        if post_hard_transitions
        else None
    )
    post_good_clean_pass_rate = (
        round(post_good_clean_passes / post_good_transitions, 4)
        if post_good_transitions
        else None
    )

    signals: list[str] = []
    score = 0.0

    if total < min_req or hard_cnt < 5:
        return {
            "detected": False,
            "severity": "none",
            "drift_score": 0.0,
            "sufficient_data": False,
            "min_reviews_required": min_req,
            "total_reviews": total,
            "again_count": again_cnt,
            "hard_count": hard_cnt,
            "good_count": good_cnt,
            "easy_count": easy_cnt,
            "again_rate": again_rate,
            "hard_rate": hard_rate,
            "hard_share_of_struggle": hard_share_of_struggle,
            "post_hard_transitions": post_hard_transitions,
            "post_hard_clean_pass_rate": post_hard_clean_pass_rate,
            "post_hard_repeat_hard_rate": post_hard_repeat_hard_rate,
            "post_hard_lapse_rate": post_hard_lapse_rate,
            "post_good_clean_pass_rate": post_good_clean_pass_rate,
            "contradictory_hard_count": contradictory_hard,
            "signals": ["insufficient_data"],
            "recommended_window": None,
            "reason_zh": "有效评分样本尚少，暂不判定 Hard 误用漂移。",
            "reason_en": "Insufficient review volume to evaluate Hard-misuse drift.",
        }

    if again_rate <= 0.03 and hard_rate >= 0.14 and hard_share_of_struggle >= 0.80:
        signals.append("again_starvation")
        score += 0.35
    if hard_share_of_struggle >= 0.72 and hard_rate >= 0.16:
        signals.append("elevated_hard_share")
        score += 0.20
    if (
        post_hard_transitions >= 5
        and post_hard_repeat_hard_rate is not None
        and post_hard_repeat_hard_rate >= 0.35
        and hard_share_of_struggle >= 0.65
    ):
        signals.append("post_hard_repeat_loop")
        score += 0.25
    if (
        post_hard_transitions >= 5
        and post_hard_clean_pass_rate is not None
        and hard_share_of_struggle >= 0.65
        and (
            (
                post_good_transitions >= 5
                and post_good_clean_pass_rate is not None
                and (post_good_clean_pass_rate - post_hard_clean_pass_rate) >= 0.20
            )
            or post_hard_clean_pass_rate <= 0.50
        )
    ):
        signals.append("post_hard_retention_drop")
        score += 0.25
    if contradictory_hard >= 3 and (contradictory_hard / max(1, hard_cnt)) >= 0.20:
        signals.append("contradictory_hard_on_failure")
        score += 0.50 if (contradictory_hard >= 5 and (contradictory_hard / max(1, hard_cnt)) >= 0.40) else 0.35
    if fitted_weights is not None and len(fitted_weights) in (19, 21) and hard_share_of_struggle >= 0.65:
        w0 = float(fitted_weights[0])
        w1 = float(fitted_weights[1])
        w15 = float(fitted_weights[15])
        if (w0 > 0.0 and w1 <= w0 * 1.40) or w15 <= 0.30:
            signals.append("fitted_w1_w15_collapse")
            score += 0.20

    drift_score = round(min(1.0, score), 4)
    if drift_score >= 0.70:
        severity = "high"
    elif drift_score >= 0.50:
        severity = "moderate"
    elif drift_score >= 0.25:
        severity = "low"
    else:
        severity = "none"
    detected = drift_score >= 0.50

    rec_window = (
        {"start_ts": min(hard_timestamps), "end_ts": max(hard_timestamps)}
        if detected and hard_timestamps
        else None
    )
    if detected:
        reason_zh = (
            f"检测到疑似将“不会(Again)”误点为 Hard 的评分漂移："
            f"Hard 占比 {hard_rate:.1%}、Again 占比 {again_rate:.1%}，"
            f"建议按时间区间执行可逆重标定（Hard -> Again）。"
        )
        reason_en = (
            f"Detected likely Hard-for-Again misuse drift: Hard rate {hard_rate:.1%}, "
            f"Again rate {again_rate:.1%}. Consider a reversible Hard -> Again remedy."
        )
    else:
        reason_zh = "评分分布与 Hard 后记忆表现正常，未检测到明显 Hard 误用漂移。"
        reason_en = "Rating distribution and post-Hard recall appear calibrated; no Hard-misuse drift detected."

    return {
        "detected": detected,
        "severity": severity,
        "drift_score": drift_score,
        "sufficient_data": True,
        "min_reviews_required": min_req,
        "total_reviews": total,
        "again_count": again_cnt,
        "hard_count": hard_cnt,
        "good_count": good_cnt,
        "easy_count": easy_cnt,
        "again_rate": again_rate,
        "hard_rate": hard_rate,
        "hard_share_of_struggle": hard_share_of_struggle,
        "post_hard_transitions": post_hard_transitions,
        "post_hard_clean_pass_rate": post_hard_clean_pass_rate,
        "post_hard_repeat_hard_rate": post_hard_repeat_hard_rate,
        "post_hard_lapse_rate": post_hard_lapse_rate,
        "post_good_clean_pass_rate": post_good_clean_pass_rate,
        "contradictory_hard_count": contradictory_hard,
        "signals": signals,
        "recommended_window": rec_window,
        "reason_zh": reason_zh,
        "reason_en": reason_en,
    }


@contextmanager
def _use_optimizer_conn(
    db_path_or_conn: Path | str | sqlite3.Connection,
) -> Iterator[tuple[sqlite3.Connection, Path | None]]:
    if isinstance(db_path_or_conn, sqlite3.Connection):
        prev_factory = db_path_or_conn.row_factory
        if prev_factory is None:
            db_path_or_conn.row_factory = sqlite3.Row
        try:
            yield db_path_or_conn, None
        finally:
            if prev_factory is None:
                db_path_or_conn.row_factory = prev_factory
        return
    path = Path(db_path_or_conn)
    with open_sqlite(path, timeout=10.0, row_factory=sqlite3.Row) as conn:
        yield conn, path


def detect_hard_misuse_drift(
    db_path_or_conn: Path | str | sqlite3.Connection,
    *,
    start_ts: float | None = None,
    end_ts: float | None = None,
    min_reviews: int = MIN_REVIEWS_FOR_HARD_DRIFT,
    allowed_material_ids: set[str] | frozenset[str] | None = None,
    weights: Sequence[float] | None = None,
) -> dict[str, Any]:
    """Inspect local review history for habitual ``Again -> Hard`` misuse drift."""
    if start_ts is not None:
        start_ts = validate_review_time(start_ts)
    if end_ts is not None:
        end_ts = validate_review_time(end_ts)
    if start_ts is not None and end_ts is not None and start_ts > end_ts:
        raise ValueError("start_ts must be <= end_ts")

    eff_allowed = _resolve_effective_allowed_materials(allowed_material_ids)

    if not isinstance(db_path_or_conn, sqlite3.Connection) and not Path(db_path_or_conn).exists():
        return analyze_hard_misuse_events([], min_reviews=min_reviews, fitted_weights=weights)

    with _use_optimizer_conn(db_path_or_conn) as (conn, db_file):
        events: list[dict[str, Any]] = []
        has_ev = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_review_events'"
        ).fetchone()
        if has_ev:
            ev_cols = {
                str(r[1]).lower()
                for r in conn.execute("PRAGMA table_info(practice_review_events)").fetchall()
            }
            has_nb = (
                conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
                ).fetchone()
                is not None
            )
            where_parts = ["1=1"]
            params: list[Any] = []
            if "undone_at" in ev_cols:
                where_parts.append("e.undone_at IS NULL")
            if "is_cram" in ev_cols:
                where_parts.append("COALESCE(e.is_cram, 0) = 0")
            if start_ts is not None:
                where_parts.append("e.reviewed_at >= ?")
                params.append(start_ts)
            if end_ts is not None:
                where_parts.append("e.reviewed_at <= ?")
                params.append(end_ts)

            join_sql = ""
            if eff_allowed is not None:
                if has_nb:
                    nb_cols = {
                        str(r[1]).lower()
                        for r in conn.execute("PRAGMA table_info(notebook_entries)").fetchall()
                    }
                    if "id" in nb_cols and "material_id" in nb_cols:
                        acl_sql, acl_params = _notebook_entry_acl_clause(
                            nb_cols, eff_allowed, alias="n", leading_and=False
                        )
                        join_sql = " LEFT JOIN notebook_entries n ON n.id = e.entry_id"
                        if acl_sql:
                            where_parts.append(acl_sql)
                            params.extend(acl_params)
                    else:
                        where_parts.append("1=0")
                else:
                    where_parts.append("1=0")

            sel_outcome = "e.outcome_json" if "outcome_json" in ev_cols else "'{}' AS outcome_json"
            sel_hint = "e.hint_level_used" if "hint_level_used" in ev_cols else "0 AS hint_level_used"
            sel_rev = "e.answer_revealed" if "answer_revealed" in ev_cols else "0 AS answer_revealed"
            rows = conn.execute(
                f"SELECT e.entry_id, e.rating, e.reviewed_at, {sel_outcome}, {sel_hint}, {sel_rev} "
                f"FROM practice_review_events e {join_sql} "
                f"WHERE {' AND '.join(where_parts)} "
                f"ORDER BY e.reviewed_at ASC, e.rowid ASC",  # nosec B608 - fixed schema checks
                tuple(params),
            ).fetchall()
            for row in rows:
                try:
                    out = json.loads(row["outcome_json"] or "{}")
                except (TypeError, ValueError):
                    out = {}
                corr = out.get("correct") if isinstance(out, dict) else None
                events.append(
                    {
                        "entry_id": row["entry_id"],
                        "rating": row["rating"],
                        "reviewed_at": row["reviewed_at"],
                        "correct": corr if corr in (True, False) else None,
                        "hint_level_used": int(row["hint_level_used"] or 0),
                        "answer_revealed": int(row["answer_revealed"] or 0),
                    }
                )
        if not events and conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='cognitive_evidence_log'"
        ).fetchone():
            cog_cols = {
                str(r[1]).lower()
                for r in conn.execute("PRAGMA table_info(cognitive_evidence_log)").fetchall()
            }
            if {"fsrs_rating", "observed_at"}.issubset(cog_cols):
                where_parts = ["c.fsrs_rating IN (1, 2, 3, 4)"]
                params = []
                if "voided_at" in cog_cols:
                    where_parts.append("c.voided_at IS NULL")
                if "event_kind" in cog_cols:
                    where_parts.append(
                        "COALESCE(c.event_kind, '') NOT IN ('undo_reversal', 'learner_override', 'qualitative_rubric', 'fire_credit')"
                    )
                if start_ts is not None:
                    where_parts.append("c.observed_at >= ?")
                    params.append(start_ts)
                if end_ts is not None:
                    where_parts.append("c.observed_at <= ?")
                    params.append(end_ts)
                cog_join_sql, cog_acl_sql, cog_acl_params = _cognitive_evidence_acl_join_and_clause(
                    conn, cog_cols, eff_allowed, alias="c"
                )
                if cog_acl_sql:
                    where_parts.append(cog_acl_sql)
                    params.extend(cog_acl_params)
                sel_entry = "c.entry_id" if "entry_id" in cog_cols else "NULL AS entry_id"
                sel_corr = "c.is_correct" if "is_correct" in cog_cols else "NULL AS is_correct"
                sel_hint = "c.hint_level" if "hint_level" in cog_cols else "0 AS hint_level"
                sel_rev = "c.answer_revealed" if "answer_revealed" in cog_cols else "0 AS answer_revealed"
                rows = conn.execute(
                    f"SELECT {sel_entry}, c.fsrs_rating, c.observed_at, {sel_corr}, {sel_hint}, {sel_rev} "
                    f"FROM cognitive_evidence_log c {cog_join_sql} "
                    f"WHERE {' AND '.join(where_parts)} "
                    f"ORDER BY c.observed_at ASC",  # nosec B608 - fixed schema checks
                    tuple(params),
                ).fetchall()
                for row in rows:
                    r_name = _GRADE_TO_RATING.get(int(row["fsrs_rating"] or 0))
                    if not r_name:
                        continue
                    corr_raw = row["is_correct"]
                    events.append(
                        {
                            "entry_id": row["entry_id"],
                            "rating": r_name,
                            "reviewed_at": row["observed_at"],
                            "correct": None if corr_raw is None else bool(corr_raw),
                            "hint_level_used": int(row["hint_level"] or 0),
                            "answer_revealed": int(row["answer_revealed"] or 0),
                        }
                    )

        eff_weights = weights
        if eff_weights is None and db_file is not None:
            eff_weights = get_cached_personalized_weights(db_file, aggregate_all=False)
        return analyze_hard_misuse_events(
            events,
            min_reviews=min_reviews,
            fitted_weights=eff_weights,
        )


def _relabel_outcome_json_hard_to_again(
    raw_json: str | None,
    *,
    batch_id: str,
) -> str | None:
    if raw_json is None:
        return None
    try:
        parsed = json.loads(raw_json)
    except (TypeError, ValueError):
        return raw_json
    if not isinstance(parsed, dict):
        return raw_json
    updated = dict(parsed)
    updated["rating"] = "again"
    if "correct" in updated:
        updated["correct"] = False
    updated["hard_misuse_remedied"] = True
    updated["remedy_batch_id"] = batch_id
    return json.dumps(updated, ensure_ascii=False)


def remedy_hard_misuse_range(
    db_path_or_conn: Path | str | sqlite3.Connection,
    *,
    start_ts: float,
    end_ts: float,
    note: str = "",
    dry_run: bool = False,
    now: float | None = None,
    allowed_material_ids: set[str] | frozenset[str] | None = None,
    export_log_path: Path | None = None,
) -> dict[str, Any]:
    """Reversibly relabel historical ``Hard -> Again`` reviews in ``[start_ts, end_ts]``.

    Captures a complete lossless snapshot of every modified row inside SQLite
    (``practice_fsrs_remedy_batches`` / ``practice_fsrs_remedy_items``) so
    :func:`undo_hard_misuse_remedy` restores the original history bit-for-bit.
    """
    t_start = validate_review_time(start_ts)
    t_end = validate_review_time(end_ts)
    if t_start > t_end:
        raise ValueError("start_ts must be <= end_ts")
    moment = time.time() if now is None else validate_review_time(now)
    batch_id = f"remedy_{uuid.uuid4().hex[:12]}"
    clean_note = str(note or "").strip()[:240]
    eff_allowed = _resolve_effective_allowed_materials(allowed_material_ids)

    if not isinstance(db_path_or_conn, sqlite3.Connection) and not Path(db_path_or_conn).exists():
        return {
            "ok": True,
            "dry_run": bool(dry_run),
            "batch_id": None,
            "start_ts": t_start,
            "end_ts": t_end,
            "affected_event_count": 0,
            "affected_cognition_count": 0,
            "affected_card_count": 0,
            "affected_entry_ids": [],
            "reversible": True,
        }

    with _use_optimizer_conn(db_path_or_conn) as (conn, db_file):
        own_tx = not conn.in_transaction
        if not dry_run and own_tx:
            conn.execute("BEGIN IMMEDIATE")
        try:
            if not dry_run:
                ensure_hard_misuse_remedy_tables(conn)

            ev_rows: list[dict[str, Any]] = []
            ev_key_col = "rowid"
            ev_cols: set[str] = set()
            has_ev = (
                conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_review_events'"
                ).fetchone()
                is not None
            )
            if has_ev:
                ev_cols = {
                    str(r[1]).lower()
                    for r in conn.execute("PRAGMA table_info(practice_review_events)").fetchall()
                }
                ev_key_col = "request_id" if "request_id" in ev_cols else "rowid"
                has_nb = (
                    conn.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
                    ).fetchone()
                    is not None
                )
                where_parts = [
                    "LOWER(e.rating) = 'hard'",
                    "e.reviewed_at >= ?",
                    "e.reviewed_at <= ?",
                ]
                params: list[Any] = [t_start, t_end]
                if "undone_at" in ev_cols:
                    where_parts.append("e.undone_at IS NULL")
                if "is_cram" in ev_cols:
                    where_parts.append("COALESCE(e.is_cram, 0) = 0")
                join_sql = ""
                if eff_allowed is not None:
                    if has_nb:
                        nb_cols = {
                            str(r[1]).lower()
                            for r in conn.execute("PRAGMA table_info(notebook_entries)").fetchall()
                        }
                        if "id" in nb_cols and "material_id" in nb_cols:
                            acl_sql, acl_params = _notebook_entry_acl_clause(
                                nb_cols, eff_allowed, alias="n", leading_and=False
                            )
                            join_sql = " LEFT JOIN notebook_entries n ON n.id = e.entry_id"
                            if acl_sql:
                                where_parts.append(acl_sql)
                                params.extend(acl_params)
                        else:
                            where_parts.append("1=0")
                    else:
                        where_parts.append("1=0")

                sel_outcome = "e.outcome_json" if "outcome_json" in ev_cols else "NULL AS outcome_json"
                raw_ev = conn.execute(
                    f"SELECT e.{ev_key_col} AS _row_key, e.rowid AS _rowid, e.entry_id, e.rating, e.reviewed_at, {sel_outcome} "
                    f"FROM practice_review_events e {join_sql} "
                    f"WHERE {' AND '.join(where_parts)} "
                    f"ORDER BY e.reviewed_at ASC, e.rowid ASC",  # nosec B608 - fixed schema checks
                    tuple(params),
                ).fetchall()
                ev_rows = [{str(k).lower(): r[k] for k in r.keys()} for r in raw_ev]

            cog_rows: list[dict[str, Any]] = []
            cog_cols: set[str] = set()
            has_cog = (
                conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='cognitive_evidence_log'"
                ).fetchone()
                is not None
            )
            if has_cog:
                cog_cols = {
                    str(r[1]).lower()
                    for r in conn.execute("PRAGMA table_info(cognitive_evidence_log)").fetchall()
                }
                if {"event_id", "fsrs_rating", "observed_at"}.issubset(cog_cols):
                    cog_where = [
                        "c.fsrs_rating = 2",
                        "c.observed_at >= ?",
                        "c.observed_at <= ?",
                    ]
                    cog_params: list[Any] = [t_start, t_end]
                    if "voided_at" in cog_cols:
                        cog_where.append("c.voided_at IS NULL")
                    if "event_kind" in cog_cols:
                        cog_where.append(
                            "COALESCE(c.event_kind, '') NOT IN ('undo_reversal', 'learner_override', 'qualitative_rubric', 'fire_credit')"
                        )
                    cog_join_sql, cog_acl_sql, cog_acl_params = _cognitive_evidence_acl_join_and_clause(
                        conn, cog_cols, eff_allowed, alias="c"
                    )
                    if cog_acl_sql:
                        cog_where.append(cog_acl_sql)
                        cog_params.extend(cog_acl_params)
                    sel_entry = "c.entry_id" if "entry_id" in cog_cols else "NULL AS entry_id"
                    sel_corr = "c.is_correct" if "is_correct" in cog_cols else "NULL AS is_correct"
                    raw_cog = conn.execute(
                        f"SELECT c.event_id AS _row_key, {sel_entry}, c.fsrs_rating, {sel_corr}, c.observed_at "
                        f"FROM cognitive_evidence_log c {cog_join_sql} "
                        f"WHERE {' AND '.join(cog_where)} "
                        f"ORDER BY c.observed_at ASC",  # nosec B608
                        tuple(cog_params),
                    ).fetchall()
                    cog_rows = [{str(k).lower(): r[k] for k in r.keys()} for r in raw_cog]

            affected_entries = sorted(
                {
                    int(r["entry_id"])
                    for r in (*ev_rows, *cog_rows)
                    if r.get("entry_id") is not None
                }
            )

            if dry_run:
                return {
                    "ok": True,
                    "dry_run": True,
                    "batch_id": None,
                    "start_ts": t_start,
                    "end_ts": t_end,
                    "affected_event_count": len(ev_rows),
                    "affected_cognition_count": len(cog_rows),
                    "affected_card_count": len(affected_entries),
                    "affected_entry_ids": affected_entries,
                    "reversible": True,
                }

            if not ev_rows and not cog_rows:
                if own_tx:
                    conn.rollback()
                return {
                    "ok": True,
                    "dry_run": False,
                    "batch_id": None,
                    "start_ts": t_start,
                    "end_ts": t_end,
                    "affected_event_count": 0,
                    "affected_cognition_count": 0,
                    "affected_card_count": 0,
                    "affected_entry_ids": [],
                    "reversible": True,
                }

            snapshot_items: list[dict[str, Any]] = []
            conn.execute(
                """
                INSERT INTO practice_fsrs_remedy_batches(
                    batch_id, remedy_kind, start_ts, end_ts, created_at, undone_at,
                    affected_event_count, affected_cognition_count, affected_card_count,
                    note, snapshot_meta_json
                ) VALUES (?, 'hard_to_again', ?, ?, ?, NULL, ?, ?, ?, ?, ?)
                """,
                (
                    batch_id,
                    t_start,
                    t_end,
                    moment,
                    len(ev_rows),
                    len(cog_rows),
                    len(affected_entries),
                    clean_note,
                    json.dumps(
                        {
                            "affected_entry_ids": affected_entries,
                            "ev_key_col": ev_key_col,
                        },
                        ensure_ascii=False,
                    ),
                ),
            )

            has_ev_outcome = has_ev and ("outcome_json" in ev_cols)
            for row in ev_rows:
                raw_rkey = row["_row_key"]
                if ev_key_col == "request_id" and (raw_rkey is None or str(raw_rkey) == ""):
                    item_key_col = "rowid"
                    rkey: Any = int(row["_rowid"])
                else:
                    item_key_col = ev_key_col
                    rkey = raw_rkey
                prev_rating = str(row["rating"])
                prev_outcome = row.get("outcome_json")
                new_outcome = (
                    _relabel_outcome_json_hard_to_again(prev_outcome, batch_id=batch_id)
                    if has_ev_outcome
                    else None
                )
                conn.execute(
                    """
                    INSERT INTO practice_fsrs_remedy_items(
                        batch_id, table_name, row_key_col, row_key, entry_id,
                        prev_rating, prev_outcome_json, new_rating, new_outcome_json
                    ) VALUES (?, 'practice_review_events', ?, ?, ?, ?, ?, 'again', ?)
                    """,
                    (
                        batch_id,
                        item_key_col,
                        str(rkey),
                        row.get("entry_id"),
                        prev_rating,
                        prev_outcome,
                        new_outcome,
                    ),
                )
                if has_ev_outcome:
                    conn.execute(
                        f"UPDATE practice_review_events SET rating = 'again', outcome_json = ? WHERE {item_key_col} = ?",  # nosec B608
                        (new_outcome, rkey),
                    )
                else:
                    conn.execute(
                        f"UPDATE practice_review_events SET rating = 'again' WHERE {item_key_col} = ?",  # nosec B608
                        (rkey,),
                    )
                snapshot_items.append(
                    {
                        "table_name": "practice_review_events",
                        "row_key_col": item_key_col,
                        "row_key": str(rkey),
                        "entry_id": row.get("entry_id"),
                        "prev_rating": prev_rating,
                        "prev_outcome_json": prev_outcome,
                        "new_rating": "again",
                    }
                )

            has_cog_correct = has_cog and ("is_correct" in cog_cols)
            for row in cog_rows:
                rkey = str(row["_row_key"])
                prev_fr = int(row["fsrs_rating"])
                prev_corr = row.get("is_correct")
                new_corr = 0 if has_cog_correct else None
                conn.execute(
                    """
                    INSERT INTO practice_fsrs_remedy_items(
                        batch_id, table_name, row_key_col, row_key, entry_id,
                        prev_fsrs_rating, prev_is_correct, new_fsrs_rating, new_is_correct
                    ) VALUES (?, 'cognitive_evidence_log', 'event_id', ?, ?, ?, ?, 1, ?)
                    """,
                    (
                        batch_id,
                        rkey,
                        row.get("entry_id"),
                        prev_fr,
                        prev_corr,
                        new_corr,
                    ),
                )
                if has_cog_correct:
                    conn.execute(
                        "UPDATE cognitive_evidence_log SET fsrs_rating = 1, is_correct = 0 WHERE event_id = ?",
                        (rkey,),
                    )
                else:
                    conn.execute(
                        "UPDATE cognitive_evidence_log SET fsrs_rating = 1 WHERE event_id = ?",
                        (rkey,),
                    )
                snapshot_items.append(
                    {
                        "table_name": "cognitive_evidence_log",
                        "row_key_col": "event_id",
                        "row_key": rkey,
                        "entry_id": row.get("entry_id"),
                        "prev_fsrs_rating": prev_fr,
                        "prev_is_correct": prev_corr,
                        "new_fsrs_rating": 1,
                    }
                )

            if own_tx:
                conn.commit()
        except BaseException:
            if not dry_run and own_tx and conn.in_transaction:
                conn.rollback()
            raise

        if export_log_path is not None:
            export_path = Path(export_log_path)
            export_path.parent.mkdir(parents=True, exist_ok=True)
            export_payload = {
                "batch_id": batch_id,
                "remedy_kind": "hard_to_again",
                "start_ts": t_start,
                "end_ts": t_end,
                "created_at": moment,
                "note": clean_note,
                "items": snapshot_items,
            }
            export_path.write_text(
                json.dumps(export_payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

        if db_file is not None:
            _WEIGHT_CACHE.pop(str(db_file), None)
            _PROFILE_META_CACHE.pop(str(db_file), None)

        return {
            "ok": True,
            "dry_run": False,
            "batch_id": batch_id,
            "start_ts": t_start,
            "end_ts": t_end,
            "created_at": moment,
            "affected_event_count": len(ev_rows),
            "affected_cognition_count": len(cog_rows),
            "affected_card_count": len(affected_entries),
            "affected_entry_ids": affected_entries,
            "reversible": True,
            "export_log_path": str(export_log_path) if export_log_path is not None else None,
        }


def undo_hard_misuse_remedy(
    db_path_or_conn: Path | str | sqlite3.Connection,
    batch_id: str | None = None,
    *,
    now: float | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Restore historical ``Hard`` ratings & exact original ``outcome_json`` from a remedy snapshot.

    When ``force=False`` (default), rows modified or undone after the remedy batch are preserved
    and reported under ``skipped_conflict_count`` / ``conflicted_keys`` instead of silently
    overwriting intervening learner edits.
    """
    moment = time.time() if now is None else validate_review_time(now)
    if not isinstance(db_path_or_conn, sqlite3.Connection) and not Path(db_path_or_conn).exists():
        return {
            "ok": False,
            "reason": "no_remedy_batches",
            "batch_id": batch_id,
            "restored_event_count": 0,
            "restored_cognition_count": 0,
            "skipped_conflict_count": 0,
            "conflicted_keys": [],
        }

    with _use_optimizer_conn(db_path_or_conn) as (conn, db_file):
        has_batches = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_fsrs_remedy_batches'"
        ).fetchone()
        if not has_batches:
            return {
                "ok": False,
                "reason": "no_remedy_batches",
                "batch_id": batch_id,
                "restored_event_count": 0,
                "restored_cognition_count": 0,
                "skipped_conflict_count": 0,
                "conflicted_keys": [],
            }

        own_tx = not conn.in_transaction
        if own_tx:
            conn.execute("BEGIN IMMEDIATE")
        try:
            if batch_id is not None:
                batch_row = conn.execute(
                    "SELECT * FROM practice_fsrs_remedy_batches WHERE batch_id = ?",
                    (str(batch_id),),
                ).fetchone()
            else:
                batch_row = conn.execute(
                    """
                    SELECT * FROM practice_fsrs_remedy_batches
                    WHERE undone_at IS NULL
                    ORDER BY created_at DESC, rowid DESC
                    LIMIT 1
                    """
                ).fetchone()

            if batch_row is None:
                if own_tx:
                    conn.rollback()
                return {
                    "ok": False,
                    "reason": "batch_not_found",
                    "batch_id": batch_id,
                    "restored_event_count": 0,
                    "restored_cognition_count": 0,
                }

            resolved_batch_id = str(batch_row["batch_id"])
            try:
                batch_meta = json.loads(batch_row["snapshot_meta_json"] or "{}")
            except (TypeError, ValueError):
                batch_meta = {}
            if not isinstance(batch_meta, dict):
                batch_meta = {}
            pending_conflict_keys = {
                str(k) for k in (batch_meta.get("conflicted_keys") or []) if str(k)
            }
            forced_conflict_only = False
            if batch_row["undone_at"] is not None:
                if force and batch_id is not None and pending_conflict_keys:
                    forced_conflict_only = True
                else:
                    if own_tx:
                        conn.rollback()
                    return {
                        "ok": True,
                        "already_undone": True,
                        "batch_id": resolved_batch_id,
                        "undone_at": float(batch_row["undone_at"]),
                        "restored_event_count": 0,
                        "restored_cognition_count": 0,
                    }

            items = conn.execute(
                """
                SELECT * FROM practice_fsrs_remedy_items
                WHERE batch_id = ?
                ORDER BY id DESC
                """,
                (resolved_batch_id,),
            ).fetchall()

            ev_cols = (
                {
                    str(r[1]).lower()
                    for r in conn.execute("PRAGMA table_info(practice_review_events)").fetchall()
                }
                if conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_review_events'"
                ).fetchone()
                else set()
            )
            cog_cols = (
                {
                    str(r[1]).lower()
                    for r in conn.execute("PRAGMA table_info(cognitive_evidence_log)").fetchall()
                }
                if conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='cognitive_evidence_log'"
                ).fetchone()
                else set()
            )

            restored_events = 0
            restored_cog = 0
            skipped_conflicts = 0
            conflicted_keys: list[str] = []
            for item in items:
                tbl = str(item["table_name"])
                key_col = str(item["row_key_col"])
                raw_key = item["row_key"]
                item_conflict_key = f"{tbl}:{raw_key}"
                if forced_conflict_only and item_conflict_key not in pending_conflict_keys:
                    continue
                key_val: Any = int(raw_key) if key_col == "rowid" else str(raw_key)
                if tbl == "practice_review_events" and ev_cols:
                    if key_col not in {"request_id", "rowid"}:
                        continue
                    if not force:
                        sel_cols = ["rating"]
                        if "outcome_json" in ev_cols:
                            sel_cols.append("outcome_json")
                        if "undone_at" in ev_cols:
                            sel_cols.append("undone_at")
                        cur_row = conn.execute(
                            f"SELECT {', '.join(sel_cols)} FROM practice_review_events WHERE {key_col} = ?",  # nosec B608
                            (key_val,),
                        ).fetchone()
                        if cur_row is None:
                            continue
                        cur_dict = {str(k).lower(): cur_row[k] for k in cur_row.keys()}
                        if (
                            ("undone_at" in ev_cols and cur_dict.get("undone_at") is not None)
                            or (
                                item["new_rating"] is not None
                                and str(cur_dict.get("rating") or "").lower()
                                != str(item["new_rating"]).lower()
                            )
                            or (
                                "outcome_json" in ev_cols
                                and cur_dict.get("outcome_json") != item["new_outcome_json"]
                            )
                        ):
                            skipped_conflicts += 1
                            conflicted_keys.append(item_conflict_key)
                            continue
                    if "outcome_json" in ev_cols:
                        cur = conn.execute(
                            f"UPDATE practice_review_events SET rating = ?, outcome_json = ? WHERE {key_col} = ?",  # nosec B608
                            (item["prev_rating"], item["prev_outcome_json"], key_val),
                        )
                    else:
                        cur = conn.execute(
                            f"UPDATE practice_review_events SET rating = ? WHERE {key_col} = ?",  # nosec B608
                            (item["prev_rating"], key_val),
                        )
                    if cur.rowcount == 1:
                        restored_events += 1
                elif tbl == "cognitive_evidence_log" and cog_cols:
                    if not force:
                        c_sel = ["fsrs_rating"]
                        if "is_correct" in cog_cols:
                            c_sel.append("is_correct")
                        if "voided_at" in cog_cols:
                            c_sel.append("voided_at")
                        cur_crow = conn.execute(
                            f"SELECT {', '.join(c_sel)} FROM cognitive_evidence_log WHERE event_id = ?",  # nosec B608
                            (str(raw_key),),
                        ).fetchone()
                        if cur_crow is None:
                            continue
                        cur_cdict = {str(k).lower(): cur_crow[k] for k in cur_crow.keys()}
                        if (
                            ("voided_at" in cog_cols and cur_cdict.get("voided_at") is not None)
                            or (
                                item["new_fsrs_rating"] is not None
                                and cur_cdict.get("fsrs_rating") != item["new_fsrs_rating"]
                            )
                            or (
                                "is_correct" in cog_cols
                                and cur_cdict.get("is_correct") != item["new_is_correct"]
                            )
                        ):
                            skipped_conflicts += 1
                            conflicted_keys.append(item_conflict_key)
                            continue
                    if "is_correct" in cog_cols:
                        cur = conn.execute(
                            "UPDATE cognitive_evidence_log SET fsrs_rating = ?, is_correct = ? WHERE event_id = ?",
                            (item["prev_fsrs_rating"], item["prev_is_correct"], str(raw_key)),
                        )
                    else:
                        cur = conn.execute(
                            "UPDATE cognitive_evidence_log SET fsrs_rating = ? WHERE event_id = ?",
                            (item["prev_fsrs_rating"], str(raw_key)),
                        )
                    if cur.rowcount == 1:
                        restored_cog += 1

            updated_meta = dict(batch_meta)
            if conflicted_keys:
                updated_meta["conflicted_keys"] = conflicted_keys
            else:
                updated_meta.pop("conflicted_keys", None)
            meta_json = json.dumps(updated_meta, ensure_ascii=False)

            if skipped_conflicts > 0 and (restored_events + restored_cog) == 0 and not forced_conflict_only:
                # Nothing was restored because every item conflicted: keep batch active so
                # a subsequent `force=True` call can override safely.
                undone_ts_out: float | None = None
                conn.execute(
                    "UPDATE practice_fsrs_remedy_batches SET snapshot_meta_json = ? WHERE batch_id = ?",
                    (meta_json, resolved_batch_id),
                )
            else:
                undone_ts_out = (
                    float(batch_row["undone_at"])
                    if batch_row["undone_at"] is not None
                    else moment
                )
                conn.execute(
                    "UPDATE practice_fsrs_remedy_batches SET undone_at = ?, snapshot_meta_json = ? WHERE batch_id = ?",
                    (undone_ts_out, meta_json, resolved_batch_id),
                )
            if own_tx:
                conn.commit()
        except BaseException:
            if own_tx and conn.in_transaction:
                conn.rollback()
            raise

        if db_file is not None:
            _WEIGHT_CACHE.pop(str(db_file), None)
            _PROFILE_META_CACHE.pop(str(db_file), None)

        return {
            "ok": True,
            "already_undone": False,
            "batch_id": resolved_batch_id,
            "undone_at": undone_ts_out,
            "restored_event_count": restored_events,
            "restored_cognition_count": restored_cog,
            "skipped_conflict_count": skipped_conflicts,
            "conflicted_keys": conflicted_keys,
        }


def list_hard_misuse_remedies(
    db_path_or_conn: Path | str | sqlite3.Connection,
) -> list[dict[str, Any]]:
    """List recorded Hard->Again remedy batches (both active and undone) newest first."""
    if not isinstance(db_path_or_conn, sqlite3.Connection) and not Path(db_path_or_conn).exists():
        return []
    with _use_optimizer_conn(db_path_or_conn) as (conn, _):
        has_tbl = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_fsrs_remedy_batches'"
        ).fetchone()
        if not has_tbl:
            return []
        rows = conn.execute(
            """
            SELECT batch_id, remedy_kind, start_ts, end_ts, created_at, undone_at,
                   affected_event_count, affected_cognition_count, affected_card_count,
                   note, snapshot_meta_json
            FROM practice_fsrs_remedy_batches
            ORDER BY created_at DESC, rowid DESC
            """
        ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            try:
                meta = json.loads(r["snapshot_meta_json"] or "{}")
            except (TypeError, ValueError):
                meta = {}
            out.append(
                {
                    "batch_id": r["batch_id"],
                    "remedy_kind": r["remedy_kind"],
                    "start_ts": float(r["start_ts"]),
                    "end_ts": float(r["end_ts"]),
                    "created_at": float(r["created_at"]),
                    "undone_at": float(r["undone_at"]) if r["undone_at"] is not None else None,
                    "active": r["undone_at"] is None,
                    "affected_event_count": int(r["affected_event_count"] or 0),
                    "affected_cognition_count": int(r["affected_cognition_count"] or 0),
                    "affected_card_count": int(r["affected_card_count"] or 0),
                    "note": str(r["note"] or ""),
                    "snapshot_meta": meta,
                }
            )
        return out
