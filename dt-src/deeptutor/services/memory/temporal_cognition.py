"""Graphiti-inspired bi-temporal cognitive evolution layer for learner memory.

Standard memory stores overwrite or append flat facts, losing the temporal
trajectory of *how* a learner overcame a misconception. Following Zep Graphiti's
bi-temporal edge model (``valid_from``, ``invalid_at``, ``superseded_by``):

1. Every epistemic belief/state over a concept is recorded with ``valid_from``.
2. When new learning evidence supersedes a prior state (for instance, moving
   from ``"misconception"`` to ``"mastered"``), the old edge is **never
   overwritten or deleted** — instead its ``invalid_at`` timestamp and
   ``superseded_by`` pointer are stamped, and the new edge points back via
   ``supersedes``.
3. Both the `/memory/graph` visualizer and the companion's L3 memory reader can
   distinguish *currently active beliefs* from *historical overcome
   misconceptions* (cognitive breakthroughs).
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
import logging
from pathlib import Path
import re
import threading
from typing import TYPE_CHECKING, Any, Literal

from deeptutor.services.cognition.memory_claims import MemoryScope
from deeptutor.services.memory import paths
from deeptutor.services.memory.paths import SURFACES, Surface

if TYPE_CHECKING:
    from deeptutor.learning.storage import LearningStore

logger = logging.getLogger(__name__)

EpistemicState = Literal["misconception", "fragile", "mastered", "provisional", "decaying"]
VALID_EPISTEMIC_STATES: frozenset[str] = frozenset(
    {"misconception", "fragile", "mastered", "provisional", "decaying"}
)

TEMPORAL_FILENAME = "temporal_cognition.json"
_LOCK = threading.RLock()


@dataclass
class TemporalCognitiveEdge:
    edge_id: str
    concept_key: str
    concept_label: str
    surface: Surface
    epistemic_state: EpistemicState
    summary: str
    evidence_ref: str
    valid_from: str
    invalid_at: str | None = None
    superseded_by: str | None = None
    supersedes: str | None = None
    source_event_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "TemporalCognitiveEdge":
        surf_raw = str(raw.get("surface") or "quiz")
        surface: Surface = surf_raw if surf_raw in SURFACES else "quiz"  # type: ignore[assignment]
        state_raw = str(raw.get("epistemic_state") or "fragile")
        state: EpistemicState = (
            state_raw if state_raw in VALID_EPISTEMIC_STATES else "fragile"  # type: ignore[assignment]
        )
        return cls(
            edge_id=str(raw["edge_id"]),
            concept_key=str(raw["concept_key"]),
            concept_label=str(raw.get("concept_label") or raw["concept_key"]),
            surface=surface,
            epistemic_state=state,
            summary=str(raw.get("summary") or ""),
            evidence_ref=str(raw.get("evidence_ref") or ""),
            valid_from=str(raw.get("valid_from") or _utc_now_iso()),
            invalid_at=str(raw["invalid_at"]) if raw.get("invalid_at") else None,
            superseded_by=str(raw["superseded_by"]) if raw.get("superseded_by") else None,
            supersedes=str(raw["supersedes"]) if raw.get("supersedes") else None,
        )


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _parse_iso_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _max_iso(a: str, b: str) -> str:
    dt_a = _parse_iso_dt(a)
    dt_b = _parse_iso_dt(b)
    if dt_a is not None and dt_b is not None:
        return a if dt_a >= dt_b else b
    return a if a >= b else b


def _iso_is_strictly_after(candidate: str, reference: str) -> bool:
    dt_c = _parse_iso_dt(candidate)
    dt_r = _parse_iso_dt(reference)
    if dt_c is not None and dt_r is not None:
        return dt_c > dt_r
    return candidate > reference


def _ts_to_iso(ts: float | None) -> str:
    if ts is None or ts <= 0:
        return _utc_now_iso()
    return (
        datetime.fromtimestamp(float(ts), tz=timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def normalize_concept_key(concept_label: str, explicit_key: str | None = None) -> str:
    candidate = (explicit_key or "").strip().lower()
    if candidate:
        slug = re.sub(r"[^a-z0-9_:\-]+", "_", candidate).strip("_")
        if slug:
            return slug[:80]
    cleaned = " ".join(concept_label.strip().split()).casefold()
    ascii_slug = re.sub(r"[^a-z0-9]+", "_", cleaned).strip("_")
    if len(ascii_slug) >= 4:
        return ascii_slug[:64]
    digest = hashlib.sha1(cleaned.encode("utf-8"), usedforsecurity=False).hexdigest()[:12]
    return f"concept_{digest}"


def _mint_edge_id(concept_key: str, state: str, valid_from: str, salt: int = 0) -> str:
    from deeptutor.services.cognition.identity import scope_keys

    seed = f"{scope_keys(None, None)}|{concept_key}|{state}|{valid_from}|{salt}".encode("utf-8")
    return f"tc_{hashlib.sha1(seed, usedforsecurity=False).hexdigest()[:12]}"


def temporal_file() -> Path:
    return paths.memory_root() / TEMPORAL_FILENAME


TEMPORAL_SCHEMA_VERSION = 2


def _repair_corrupted_edges(
    edges: list[TemporalCognitiveEdge],
) -> tuple[list[TemporalCognitiveEdge], bool]:
    """Repair legacy v1 duplicate ping-pong edges and inverted invalid_at < valid_from."""
    if not edges:
        return [], False

    before_snapshot = [e.to_dict() for e in edges]
    grouped: dict[str, list[TemporalCognitiveEdge]] = {}
    concept_order: list[str] = []
    for edge in edges:
        if edge.concept_key not in grouped:
            grouped[edge.concept_key] = []
            concept_order.append(edge.concept_key)
        grouped[edge.concept_key].append(edge)

    repaired: list[TemporalCognitiveEdge] = []
    seen_ids: set[str] = set()

    for c_key in concept_order:
        raw_chain = grouped[c_key]
        # 1. Deduplicate identical (state, valid_from, evidence_ref) oscillation entries
        deduped: list[TemporalCognitiveEdge] = []
        seen_signatures: dict[tuple[str, str, str], int] = {}
        for edge in raw_chain:
            sig = (edge.epistemic_state, edge.valid_from, edge.evidence_ref)
            if sig in seen_signatures:
                kept = deduped[seen_signatures[sig]]
                if edge.summary and not kept.summary:
                    kept.summary = edge.summary
                continue
            if deduped and deduped[-1].epistemic_state == edge.epistemic_state:
                kept = deduped[-1]
                if edge.summary:
                    kept.summary = edge.summary
                if edge.evidence_ref:
                    kept.evidence_ref = edge.evidence_ref
                continue
            seen_signatures[sig] = len(deduped)
            deduped.append(TemporalCognitiveEdge.from_dict(edge.to_dict()))

        # 2. Ensure unique edge_ids and monotonic chronological chain
        for idx, edge in enumerate(deduped):
            if edge.edge_id in seen_ids:
                salt = 1
                new_id = _mint_edge_id(edge.concept_key, edge.epistemic_state, edge.valid_from, salt)
                while new_id in seen_ids:
                    salt += 1
                    new_id = _mint_edge_id(edge.concept_key, edge.epistemic_state, edge.valid_from, salt)
                edge.edge_id = new_id
            seen_ids.add(edge.edge_id)

            if idx == 0:
                edge.supersedes = None
            else:
                prev = deduped[idx - 1]
                transition_ts = _max_iso(edge.valid_from, prev.valid_from)
                prev.invalid_at = transition_ts
                prev.superseded_by = edge.edge_id
                edge.valid_from = transition_ts
                edge.supersedes = prev.edge_id

        last = deduped[-1]
        has_active_source = any(e.invalid_at is None for e in raw_chain)
        if has_active_source:
            last.invalid_at = None
            last.superseded_by = None
        elif last.invalid_at is not None:
            last.invalid_at = _max_iso(last.invalid_at, last.valid_from)
            last.superseded_by = None
        else:
            last.superseded_by = None

        repaired.extend(deduped)

    after_snapshot = [e.to_dict() for e in repaired]
    return repaired, (after_snapshot != before_snapshot)


def _edge_stamp(value):
    parsed = _parse_iso_dt(value)
    if parsed is None:
        raise ValueError("Invalid temporal evidence timestamp")
    return parsed.timestamp()


def _merge_sql_edges(conn, scope, edges, *, import_only=False):
    from deeptutor.services.cognition.identity import normalize_label, resolve_or_mint_kc

    for edge in edges:
        # Projections and narrative edges share a table. Replaying an imported
        # document never mutates the fields owned by quantitative evidence.
        found = conn.execute(
            "SELECT user_id,workspace_id,source_event_id FROM cognitive_bitemporal_edges WHERE edge_id=?",
            (edge.edge_id,),
        ).fetchone()
        if found and (tuple(found[:2]) != (scope.user, scope.workspace) or found[2] or import_only):
            continue
        path_id, objective_id = "", ""
        if edge.concept_key.startswith("kp:"):
            parts = edge.concept_key.split(":", 2)
            if len(parts) == 3:
                _, path_id, objective_id = parts
        kc = resolve_or_mint_kc(
            conn,
            workspace_id=scope.workspace,
            user_id=scope.user,
            label=edge.concept_label,
            path_id=path_id,
            objective_id=objective_id,
            origin_kind="bootstrap" if import_only else "practice",
        )
        stamp = _edge_stamp(edge.valid_from)
        conn.execute(
            """INSERT OR IGNORE INTO kc_aliases
            (user_id,workspace_id,domain_tag,alias_norm,kc_id,alias_kind,created_at,updated_at)
            SELECT ?,?,domain_tag,?,?,'temporal_key',?,? FROM cognitive_kcs WHERE kc_id=?""",
            (scope.user, scope.workspace, normalize_label(edge.concept_key), kc, stamp, stamp, kc),
        )
        if (
            import_only
            and edge.epistemic_state == "mastered"
            and not edge.supersedes
            and not edge.superseded_by
        ):
            corroboration = conn.execute(
                """SELECT 1 FROM learner_kc_state WHERE kc_id=? AND user_id=? AND workspace_id=?
                AND verified_attempts>0 AND epistemic_tier IN ('mastered_fresh','mastered_decaying')""",
                (kc, scope.user, scope.workspace),
            ).fetchone()
            if not corroboration:
                continue
        surface = {"kb": "reading"}.get(edge.surface, edge.surface)
        conn.execute(
            """INSERT INTO cognitive_bitemporal_edges(edge_id,user_id,workspace_id,kc_id,concept_key,surface,
            epistemic_state,summary,evidence_ref,valid_from,invalid_at,recorded_at,supersedes_edge_id,superseded_by_edge_id)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(edge_id) DO UPDATE SET summary=excluded.summary,
            evidence_ref=excluded.evidence_ref,invalid_at=excluded.invalid_at,supersedes_edge_id=excluded.supersedes_edge_id,
            superseded_by_edge_id=excluded.superseded_by_edge_id""",
            (
                edge.edge_id,
                scope.user,
                scope.workspace,
                kc,
                edge.concept_key,
                surface,
                edge.epistemic_state,
                edge.summary,
                edge.evidence_ref,
                _edge_stamp(edge.valid_from),
                _edge_stamp(edge.invalid_at) if edge.invalid_at else None,
                _edge_stamp(edge.valid_from),
                edge.supersedes,
                edge.superseded_by,
            ),
        )


def _import_legacy(conn, scope):
    # Historical files have no workspace provenance. Only the original account
    # default workspace may adopt them. Restricted accounts require attributed evidence.
    path = temporal_file()
    if scope.workspace != "default" or scope.allowed_materials is not None or not path.is_file():
        return
    raw = json.loads(path.read_text(encoding="utf8"))
    if not isinstance(raw, dict) or not isinstance(raw.get("edges"), list):
        raise ValueError("Invalid legacy cognition file")
    edges = [
        TemporalCognitiveEdge.from_dict(item)
        for item in raw["edges"]
        if isinstance(item, dict) and item.get("edge_id") and item.get("concept_key")
    ]
    if not edges:
        return
    conn.execute("""CREATE TABLE IF NOT EXISTS memory_temporal_imports(
        user_id TEXT NOT NULL, workspace_id TEXT NOT NULL, content_hash TEXT NOT NULL,
        PRIMARY KEY(user_id,workspace_id,content_hash))""")
    signature = hashlib.sha256(
        json.dumps(raw, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()
    if conn.execute(
        "SELECT 1 FROM memory_temporal_imports WHERE user_id=? AND workspace_id=? AND content_hash=?",
        (scope.user, scope.workspace, signature),
    ).fetchone():
        return
    repaired, _ = _repair_corrupted_edges(edges)
    _merge_sql_edges(conn, scope, repaired, import_only=True)
    conn.execute(
        "INSERT INTO memory_temporal_imports VALUES(?,?,?)",
        (scope.user, scope.workspace, signature),
    )


@contextmanager
def _edge_transaction(*, write=False):
    scope = MemoryScope.current()
    with _LOCK, scope.connect() as conn:
        if write or (scope.workspace == "default" and temporal_file().is_file()):
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("PRAGMA defer_foreign_keys=ON")
            _import_legacy(conn, scope)
        yield conn, scope


def _read_sql_edges(conn, scope):
    acl = scope.allowed_materials
    rows = conn.execute(
        """SELECT e.*,k.display_name FROM cognitive_bitemporal_edges e
        JOIN cognitive_kcs k ON k.kc_id=e.kc_id AND k.user_id=e.user_id AND k.workspace_id=e.workspace_id
        LEFT JOIN cognitive_evidence_log v ON v.event_id=e.source_event_id AND v.voided_at IS NULL
        WHERE e.user_id=? AND e.workspace_id=? AND k.status='active' AND k.deleted_at IS NULL
          AND (e.source_event_id IS NULL OR v.event_id IS NOT NULL)
          AND (? IS NULL OR (v.event_id IS NOT NULL AND
            (v.material_id='' OR v.material_id IN (SELECT value FROM json_each(?)))))
        ORDER BY e.valid_from,e.recorded_at,e.edge_id""",
        (scope.user, scope.workspace, None if acl is None else 1, json.dumps(sorted(acl or ()))),
    )
    return [
        TemporalCognitiveEdge(
            row["edge_id"],
            row["concept_key"] or row["kc_id"],
            row["display_name"],
            row["surface"],
            row["epistemic_state"],
            row["summary"],
            row["evidence_ref"],
            _ts_to_iso(row["valid_from"]),
            _ts_to_iso(row["invalid_at"]) if row["invalid_at"] is not None else None,
            row["superseded_by_edge_id"],
            row["supersedes_edge_id"],
            row["source_event_id"],
        )
        for row in rows
    ]


def load_temporal_edges(*, persist_repair: bool = True) -> list[TemporalCognitiveEdge]:
    with _edge_transaction() as (conn, scope):
        return _read_sql_edges(conn, scope)


def _record_cognitive_state_in_memory(
    edges: list[TemporalCognitiveEdge],
    *,
    concept_label: str,
    epistemic_state: EpistemicState,
    summary: str,
    surface: Surface = "quiz",
    concept_key: str | None = None,
    evidence_ref: str = "",
    valid_from: str | None = None,
) -> tuple[dict[str, Any], bool]:
    label = " ".join(str(concept_label or "").split()).strip()
    if not label:
        raise ValueError("concept_label must not be blank")
    if epistemic_state not in VALID_EPISTEMIC_STATES:
        raise ValueError(f"Unsupported epistemic_state: {epistemic_state!r}")
    resolved_surface: Surface = surface if surface in SURFACES else "quiz"  # type: ignore[assignment]
    key = normalize_concept_key(label, concept_key)
    effective_from = (valid_from or "").strip() or _utc_now_iso()
    clean_summary = " ".join(str(summary or label).split()).strip()[:360]
    clean_evidence = str(evidence_ref or "")[:160]

    active_prior: TemporalCognitiveEdge | None = None
    for edge in reversed(edges):
        if edge.concept_key == key and edge.invalid_at is None:
            active_prior = edge
            break

    # Idempotent update if epistemic state has not changed
    if active_prior is not None and active_prior.epistemic_state == epistemic_state:
        changed = False
        if clean_summary and clean_summary != active_prior.summary:
            active_prior.summary = clean_summary
            changed = True
        if clean_evidence and clean_evidence != active_prior.evidence_ref:
            active_prior.evidence_ref = clean_evidence
            changed = True
        return (
            {
                "edge": active_prior.to_dict(),
                "superseded_edge": None,
                "transitioned": False,
            },
            changed,
        )

    transition_ts = (
        _max_iso(effective_from, active_prior.valid_from)
        if active_prior is not None
        else effective_from
    )

    existing_ids = {edge.edge_id for edge in edges}
    salt = 0
    new_id = _mint_edge_id(key, epistemic_state, transition_ts, salt)
    while new_id in existing_ids:
        salt += 1
        new_id = _mint_edge_id(key, epistemic_state, transition_ts, salt)

    superseded_dict: dict[str, Any] | None = None
    supersedes_id: str | None = None
    if active_prior is not None:
        active_prior.invalid_at = transition_ts
        active_prior.superseded_by = new_id
        supersedes_id = active_prior.edge_id
        superseded_dict = active_prior.to_dict()

    new_edge = TemporalCognitiveEdge(
        edge_id=new_id,
        concept_key=key,
        concept_label=label[:120],
        surface=resolved_surface,
        epistemic_state=epistemic_state,
        summary=clean_summary,
        evidence_ref=clean_evidence,
        valid_from=transition_ts,
        invalid_at=None,
        superseded_by=None,
        supersedes=supersedes_id,
    )
    edges.append(new_edge)
    return (
        {
            "edge": new_edge.to_dict(),
            "superseded_edge": superseded_dict,
            "transitioned": active_prior is not None,
        },
        True,
    )


def record_cognitive_state(
    *,
    concept_label: str,
    epistemic_state: EpistemicState,
    summary: str,
    surface: Surface = "quiz",
    concept_key: str | None = None,
    evidence_ref: str = "",
    valid_from: str | None = None,
) -> dict[str, Any]:
    """Record a learner's epistemic state over a concept, superseding any active state."""
    from deeptutor.services.memory.recording import is_memory_recording_paused

    if is_memory_recording_paused():
        return {
            "paused": True,
            "skipped": True,
            "transitioned": False,
            "active_edge": None,
            "superseded_edge": None,
        }
    with _edge_transaction(write=True) as (conn, scope):
        edges = _read_sql_edges(conn, scope)
        result, changed = _record_cognitive_state_in_memory(
            edges,
            concept_label=concept_label,
            epistemic_state=epistemic_state,
            summary=summary,
            surface=surface,
            concept_key=concept_key,
            evidence_ref=evidence_ref,
            valid_from=valid_from,
        )
        if changed:
            _merge_sql_edges(conn, scope, edges)
        return result


def sync_temporal_cognition_from_learning(
    learning_store: "LearningStore | None" = None,
    *,
    persist: bool = True,
) -> list[TemporalCognitiveEdge]:
    """Materialize bi-temporal cognitive transitions from durable Mastery Path history.

    Holds ``_LOCK`` once for an atomic in-memory idempotent merge and writes to disk
    at most once (only when new transitions occurred and ``persist=True``).
    """
    candidates: list[dict[str, Any]] = []
    try:
        if learning_store is None:
            from deeptutor.learning.storage import LearningStore

            learning_store = LearningStore()
        path_ids = learning_store.list_all()
    except Exception:
        logger.debug("Skipping learning store sync for temporal cognition", exc_info=True)
        return load_temporal_edges(persist_repair=persist)

    for path_id in path_ids[:30]:
        try:
            progress = learning_store.load(path_id)
        except Exception:
            continue
        if progress is None:
            continue

        kp_names: dict[str, str] = {}
        for mod in progress.modules:
            for kp in mod.knowledge_points:
                kp_names[kp.id] = kp.name

        errors_by_kp: dict[str, list[Any]] = {}
        for err in progress.error_records:
            errors_by_kp.setdefault(err.knowledge_point_id, []).append(err)

        evidence_by_kp: dict[str, list[Any]] = {}
        for ev in progress.learning_evidence:
            evidence_by_kp.setdefault(ev.knowledge_point_id, []).append(ev)

        candidate_kps = sorted(
            set(errors_by_kp.keys())
            | {
                kp_id
                for kp_id, score in progress.mastery_levels.items()
                if score >= 0.8 or progress.qualitative_mastery.get(kp_id)
            }
        )

        for kp_id in candidate_kps:
            label = kp_names.get(kp_id) or kp_id
            c_key = f"kp:{path_id}:{kp_id}"
            kp_errors = sorted(errors_by_kp.get(kp_id, []), key=lambda item: item.created_at)
            kp_evs = sorted(evidence_by_kp.get(kp_id, []), key=lambda item: item.timestamp)
            mastered = (
                progress.mastery_levels.get(kp_id, 0.0) >= 0.75
                or bool(progress.qualitative_mastery.get(kp_id))
                or any(err.status in {"review", "graduated"} for err in kp_errors)
            )
            candidates.append(
                {
                    "path_id": path_id,
                    "kp_id": kp_id,
                    "label": label,
                    "concept_key": c_key,
                    "kp_errors": kp_errors,
                    "kp_evs": kp_evs,
                    "mastered": mastered,
                    "updated_at": progress.updated_at,
                }
            )

    with _edge_transaction(write=persist) as (conn, scope):
        edges = _read_sql_edges(conn, scope)
        dirty = False

        for item in candidates:
            path_id = item["path_id"]
            kp_id = item["kp_id"]
            label = item["label"]
            c_key = item["concept_key"]
            kp_errors = item["kp_errors"]
            kp_evs = item["kp_evs"]
            mastered = item["mastered"]

            norm_key = normalize_concept_key(label, c_key)
            existing_for_key = [e for e in edges if e.concept_key == norm_key]
            active_for_key = next((e for e in reversed(existing_for_key) if e.invalid_at is None), None)
            known_refs = {e.evidence_ref for e in existing_for_key if e.evidence_ref}

            if kp_errors:
                first_err = kp_errors[0]
                latest_err = kp_errors[-1]
                err_reason = (
                    first_err.ai_confirmation
                    or first_err.self_attribution
                    or f"练习中曾出现 {first_err.error_type.value} 型认知偏差"
                )
                first_err_iso = _ts_to_iso(first_err.created_at)
                latest_err_iso = _ts_to_iso(latest_err.created_at)
                latest_err_ref = f"quiz:{latest_err.question_id or latest_err.id}"

                if not existing_for_key:
                    _, ch = _record_cognitive_state_in_memory(
                        edges,
                        concept_label=label,
                        concept_key=c_key,
                        epistemic_state="misconception",
                        summary=f"{label}：{err_reason}",
                        surface="quiz",
                        evidence_ref=f"quiz:{first_err.question_id or first_err.id}",
                        valid_from=first_err_iso,
                    )
                    dirty = dirty or ch
                    active_for_key = edges[-1] if edges else None
                elif (
                    active_for_key is not None
                    and active_for_key.epistemic_state == "mastered"
                    and not mastered
                    and latest_err_ref not in known_refs
                    and _iso_is_strictly_after(latest_err_iso, active_for_key.valid_from)
                ):
                    latest_reason = (
                        latest_err.ai_confirmation
                        or latest_err.self_attribution
                        or f"练习中再次出现 {latest_err.error_type.value} 型认知偏差"
                    )
                    _, ch = _record_cognitive_state_in_memory(
                        edges,
                        concept_label=label,
                        concept_key=c_key,
                        epistemic_state="misconception",
                        summary=f"{label}：{latest_reason}",
                        surface="quiz",
                        evidence_ref=latest_err_ref,
                        valid_from=latest_err_iso,
                    )
                    dirty = dirty or ch
                    active_for_key = edges[-1] if edges else None

                if mastered and (active_for_key is None or active_for_key.epistemic_state != "mastered"):
                    retry_ts = max(
                        (
                            r.timestamp
                            for err in kp_errors
                            for r in err.retry_history
                            if r.is_correct
                        ),
                        default=0.0,
                    )
                    correct_ev_ts = max(
                        (ev.timestamp for ev in kp_evs if ev.result == "correct"),
                        default=0.0,
                    )
                    resolved_ts = max(retry_ts, correct_ev_ts, first_err.created_at + 60.0)
                    _, ch = _record_cognitive_state_in_memory(
                        edges,
                        concept_label=label,
                        concept_key=c_key,
                        epistemic_state="mastered",
                        summary=f"已攻克「{label}」旧误区并建立稳固理解",
                        surface="quiz",
                        evidence_ref=f"quiz:{path_id}:{kp_id}",
                        valid_from=_ts_to_iso(resolved_ts),
                    )
                    dirty = dirty or ch
            elif mastered and (active_for_key is None or active_for_key.epistemic_state != "mastered"):
                mastered_ts = max(
                    (ev.timestamp for ev in kp_evs if ev.result == "correct"),
                    default=item["updated_at"],
                )
                _, ch = _record_cognitive_state_in_memory(
                    edges,
                    concept_label=label,
                    concept_key=c_key,
                    epistemic_state="mastered",
                    summary=f"已稳固掌握概念「{label}」",
                    surface="quiz",
                    evidence_ref=f"quiz:{path_id}:{kp_id}",
                    valid_from=_ts_to_iso(mastered_ts),
                )
                dirty = dirty or ch

        if dirty and persist:
            _merge_sql_edges(conn, scope, edges)
        return list(edges)


def compute_temporal_stats(edges: list[TemporalCognitiveEdge]) -> dict[str, int]:
    active_mastered = sum(
        1 for e in edges if e.invalid_at is None and e.epistemic_state == "mastered"
    )
    active_fragile = sum(
        1 for e in edges if e.invalid_at is None and e.epistemic_state == "fragile"
    )
    active_misconceptions = sum(
        1 for e in edges if e.invalid_at is None and e.epistemic_state == "misconception"
    )
    breakthroughs = sum(
        1
        for e in edges
        if e.invalid_at is None
        and e.epistemic_state == "mastered"
        and e.supersedes is not None
    )
    return {
        "total_edges": len(edges),
        "active_mastered": active_mastered,
        "active_fragile": active_fragile,
        "active_misconceptions": active_misconceptions,
        "breakthroughs_count": breakthroughs,
    }


def get_temporal_cognition_snapshot(
    *,
    sync_learning: bool = False,
    persist_sync: bool = False,
) -> dict[str, Any]:
    edges = (
        sync_temporal_cognition_from_learning(persist=persist_sync)
        if sync_learning
        else load_temporal_edges(persist_repair=True)
    )
    return {
        "edges": [edge.to_dict() for edge in edges],
        "stats": compute_temporal_stats(edges),
    }


def format_temporal_cognition_for_prompt(*, limit: int = 6, language: str = "en") -> str:
    """Format bi-temporal cognitive breakthroughs & active misconceptions for L3 context."""
    edges = load_temporal_edges()
    if not edges:
        return ""

    zh = language.lower().startswith("zh")
    labels = {
        "misconception": "误解",
        "fragile": "理解薄弱",
        "mastered": "已掌握",
        "provisional": "待确认",
        "decaying": "需复习",
    }

    def zh_summary(edge):
        if not edge.source_event_id:
            return edge.summary
        return {
            "provisional": "定性评估已通过，待闭卷确认。",
            "mastered": "经核验的练习表明可以独立运用。",
            "misconception": "多次经核验的错误表明该误解仍存在。",
            "fragile": "目前的练习证据表明仍需巩固。",
        }.get(edge.epistemic_state, edge.summary)

    by_id = {edge.edge_id: edge for edge in edges}
    lines: list[str] = []

    # 1. Recently overcome misconceptions (do NOT treat old belief as still broken!)
    breakthroughs = [
        e
        for e in reversed(edges)
        if e.invalid_at is None
        and e.epistemic_state == "mastered"
        and e.supersedes
        and e.supersedes in by_id
    ]
    for cur in breakthroughs[: max(1, limit // 2)]:
        prior = by_id[cur.supersedes]  # type: ignore[index]
        if zh:
            lines.append(
                f"- [已突破 · {cur.valid_from[:10]} 起] {cur.concept_label}：{zh_summary(cur)}"
                f"（此前于 {prior.valid_from[:10]} 记录为{labels[prior.epistemic_state]}：{zh_summary(prior)}）"
            )
            continue
        lines.append(
            f"- [Overcome Breakthrough · valid since {cur.valid_from[:10]}] "
            f"{cur.concept_label}: {cur.summary} "
            f"(supersedes invalidated {prior.epistemic_state} from {prior.valid_from[:10]}: {prior.summary})"
        )

    # 2. Currently active misconceptions or fragile points
    active_gaps = [
        e
        for e in reversed(edges)
        if e.invalid_at is None and e.epistemic_state in {"misconception", "fragile"}
    ]
    for gap in active_gaps[: max(1, limit - len(lines))]:
        if zh:
            lines.append(
                f"- [当前{labels[gap.epistemic_state]} · {gap.valid_from[:10]} 起] {gap.concept_label}：{zh_summary(gap)}"
            )
            continue
        lines.append(
            f"- [Active {gap.epistemic_state.title()} · valid since {gap.valid_from[:10]}] "
            f"{gap.concept_label}: {gap.summary}"
        )

    if not lines:
        return ""

    return ("# 认知演变\n\n" if zh else "# Cognitive Evolution (Bi-Temporal)\n\n") + "\n".join(
        lines
    )


__all__ = [
    "EpistemicState",
    "TEMPORAL_FILENAME",
    "TemporalCognitiveEdge",
    "compute_temporal_stats",
    "format_temporal_cognition_for_prompt",
    "get_temporal_cognition_snapshot",
    "load_temporal_edges",
    "normalize_concept_key",
    "record_cognitive_state",
    "sync_temporal_cognition_from_learning",
]
