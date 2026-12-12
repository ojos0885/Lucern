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
import math
from pathlib import Path
import re
import threading
import unicodedata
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
    recorded_at: str | None = None
    review_due_at: str | None = None
    needs_verification: bool = False
    legacy_alias: str | None = None
    kc_id: str = ""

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
            recorded_at=raw.get("recorded_at"),
        )


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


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
    except (OverflowError, ValueError):
        return None


def _max_iso(a: str, b: str) -> str:
    dt_a = _parse_iso_dt(a)
    dt_b = _parse_iso_dt(b)
    if dt_a is not None and dt_b is not None:
        return a if dt_a >= dt_b else b
    return a if a >= b else b


def _ts_to_iso(ts: float) -> str:
    try:
        return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat().replace("+00:00", "Z")
    except (OSError, OverflowError, ValueError) as exc:
        raise ValueError("Invalid temporal evidence timestamp") from exc


def normalize_concept_key(concept_label: str, explicit_key: str | None = None, *, scope=None) -> str:
    scope = scope or MemoryScope.current()
    raw = unicodedata.normalize("NFC", (explicit_key or "").strip())
    if not raw:
        raw = " ".join(unicodedata.normalize("NFC", concept_label).split()).casefold()

    def signed(value):
        seed = json.dumps([scope.user, scope.workspace, value], ensure_ascii=False).encode()
        return value + "#" + hashlib.sha256(seed).hexdigest()[:32]

    # The API accepts a previously returned key as well as the original key.
    prefix, sep, _ = raw.rpartition("#")
    return raw if sep and signed(prefix) == raw else signed(raw)


def _legacy_concept_key(concept_label: str, explicit_key: str | None = None) -> str:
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


def _mint_edge_id(concept_key: str, *identity: Any) -> str:
    seed = json.dumps([concept_key, *identity], ensure_ascii=False).encode()
    return "tc_" + hashlib.sha256(seed).hexdigest()[:32]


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
        raw_chain = sorted(grouped[c_key], key=lambda e: (_edge_stamp(e.valid_from), e.edge_id))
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
            """SELECT user_id,workspace_id,source_event_id,invalid_at,supersedes_edge_id,
            superseded_by_edge_id FROM cognitive_bitemporal_edges WHERE edge_id=?""",
            (edge.edge_id,),
        ).fetchone()
        if found and (tuple(found[:2]) != (scope.user, scope.workspace) or found[2] or import_only):
            continue
        if found:
            # Stored identities and evidence are immutable. Only relink intervals.
            links = (
                _edge_stamp(edge.invalid_at) if edge.invalid_at else None,
                edge.supersedes, edge.superseded_by,
            )
            if links != tuple(found[3:]):
                conn.execute(
                    """UPDATE cognitive_bitemporal_edges SET invalid_at=?, supersedes_edge_id=?,
                    superseded_by_edge_id=? WHERE edge_id=? AND source_event_id IS NULL""",
                    (*links, edge.edge_id),
                )
            continue
        raw = edge.concept_key if import_only else edge.concept_key.rsplit("#", 1)[0]
        path_id, objective_id = "", ""
        if raw.startswith("kp:") and raw.count(":") >= 2:
            _, path_id, objective_id = raw.split(":", 2)
        # Exact temporal identities win over fuzzy or same-display-name matches.
        previous = conn.execute(
            """SELECT kc_id FROM cognitive_bitemporal_edges
            WHERE user_id=? AND workspace_id=? AND concept_key=? AND source_event_id IS NULL
            ORDER BY valid_from,edge_id LIMIT 1""",
            (scope.user, scope.workspace, edge.concept_key),
        ).fetchone()
        if previous:
            kc = previous[0]
        else:
            domain = "" if import_only else "temporal:" + edge.concept_key.rsplit("#", 1)[-1]
            kc = resolve_or_mint_kc(
                conn, workspace_id=scope.workspace, user_id=scope.user,
                label=edge.concept_label, path_id=path_id, objective_id=objective_id,
                domain_tag=domain, origin_kind="bootstrap" if import_only else "practice",
            )
            # A legacy alias or a global label can match two different explicit
            # keys. Keep the original KC untouched and mint a disjoint identity.
            if domain and conn.execute(
                """SELECT 1 FROM cognitive_bitemporal_edges WHERE user_id=? AND workspace_id=?
                AND kc_id=? AND source_event_id IS NULL AND concept_key!=?""",
                (scope.user, scope.workspace, kc, edge.concept_key),
            ).fetchone():
                kc = resolve_or_mint_kc(
                    conn, workspace_id=scope.workspace, user_id=scope.user,
                    label=domain, domain_tag=domain,
                )
                conn.execute(
                    "UPDATE cognitive_kcs SET display_name=? WHERE kc_id=? AND domain_tag=?",
                    (edge.concept_label, kc, domain),
                )
        edge.kc_id = kc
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
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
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
                _edge_stamp(edge.recorded_at or _utc_now_iso()),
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
        from deeptutor.services.memory.recording import is_memory_recording_paused

        if is_memory_recording_paused():
            if write:
                raise ValueError("Memory recording is paused")
        elif write or (scope.workspace == "default" and temporal_file().is_file()):
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("PRAGMA defer_foreign_keys=ON")
            _import_legacy(conn, scope)
        yield conn, scope


def _read_sql_edges(conn, scope, *, active_only=False):
    acl = scope.allowed_materials
    rows = conn.execute(
        """SELECT e.*,k.display_name FROM cognitive_bitemporal_edges e
        JOIN cognitive_kcs k ON k.kc_id=e.kc_id AND k.user_id=e.user_id AND k.workspace_id=e.workspace_id
        LEFT JOIN cognitive_evidence_log v ON v.event_id=e.source_event_id AND v.voided_at IS NULL
          AND v.user_id=e.user_id AND v.workspace_id=e.workspace_id AND v.event_kind!='undo_reversal'
          AND (v.kc_id=e.kc_id OR EXISTS (
            SELECT 1 FROM cognitive_kcs m WHERE m.kc_id=v.kc_id AND m.merged_into_kc_id=e.kc_id
            AND m.status='merged' AND m.user_id=e.user_id AND m.workspace_id=e.workspace_id))
        WHERE e.user_id=? AND e.workspace_id=? AND k.status='active' AND k.deleted_at IS NULL
          AND (NOT ? OR e.invalid_at IS NULL)
          AND (e.source_event_id IS NULL OR (
            v.event_id IS NOT NULL AND v.evidence_weight > 0 AND v.is_correct IS NOT NULL
            AND (v.grading_tier IN ('sympy','deterministic','rubric_verified')
              OR (v.event_kind='qualitative_rubric' AND e.epistemic_state='provisional'))
          ))
          AND (? IS NULL OR (v.material_id!='' AND v.material_id IN (SELECT value FROM json_each(?))
            AND NOT EXISTS (SELECT 1 FROM cognitive_evidence_log other
              WHERE other.user_id=e.user_id AND other.workspace_id=e.workspace_id
              AND other.kc_id=e.kc_id AND other.voided_at IS NULL AND other.event_kind!='undo_reversal'
              AND other.observed_at<=e.valid_from AND (other.material_id=''
                OR other.material_id NOT IN (SELECT value FROM json_each(?))))))
          AND NOT (e.edge_id GLOB 'tl_*' AND e.invalid_at IS e.valid_from AND e.superseded_by_edge_id IS NULL)
        ORDER BY e.valid_from,e.edge_id""",
        (scope.user, scope.workspace, active_only, None if acl is None else 1,
         json.dumps(sorted(acl or ())), json.dumps(sorted(acl or ()))),
    )
    edges = [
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
            _ts_to_iso(row["recorded_at"]),
            _ts_to_iso(row["valid_from"] + 86400) if row["epistemic_state"] == "provisional" else None,
            kc_id=row["kc_id"],
        )
        for row in rows
    ]
    return _resolve_read_aliases(edges, scope)


def _resolve_read_aliases(edges, scope):
    """Do not write through old lossy aliases, even when currently unambiguous."""
    aliases = {}
    projected = set()
    legacy = []
    for edge in edges:
        if edge.source_event_id:
            continue
        key = edge.concept_key
        if key != normalize_concept_key(edge.concept_label, key, scope=scope):
            legacy.append(edge)
            continue
        raw = key.rsplit("#", 1)[0]
        alias = _legacy_concept_key(edge.concept_label, raw)
        edge.legacy_alias = alias
        aliases.setdefault(alias, set()).add(key)
        if raw == edge.concept_label.casefold():
            aliases.setdefault(_legacy_concept_key(edge.concept_label), set()).add(key)
        if edge.edge_id.startswith("tl_"):
            projected.add((key, edge.concept_label))

    shadowed = set()
    for edge in legacy:
        matches = aliases.get(edge.concept_key, set())
        if len(matches) == 1:
            key = next(iter(matches))
            if (key, edge.concept_label) in projected and key.rsplit("#", 1)[0] == edge.concept_key:
                # The current path projection replaced the same legacy path.
                # Keep the old SQL row immutable, including on reversal.
                shadowed.add(edge.edge_id)
                continue
        if matches or edge.concept_key.endswith(":"):
            edge.needs_verification = True
            edge.epistemic_state = "provisional"
    return [e for e in edges if e.edge_id not in shadowed]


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
    scope=None,
) -> tuple[dict[str, Any], bool]:
    label = " ".join(str(concept_label or "").split()).strip()
    if not label:
        raise ValueError("concept_label must not be blank")
    if epistemic_state not in VALID_EPISTEMIC_STATES:
        raise ValueError(f"Unsupported epistemic_state: {epistemic_state!r}")
    resolved_surface: Surface = surface if surface in SURFACES else "quiz"  # type: ignore[assignment]
    key = normalize_concept_key(label, concept_key, scope=scope)
    recorded = _utc_now_iso()
    start = _ts_to_iso(_edge_stamp(valid_from if valid_from is not None else recorded))
    clean_summary = " ".join(str(summary or label).split())[:360]
    clean_evidence = str(evidence_ref or "")[:160]
    chain = [e for e in edges if e.concept_key == key and not e.source_event_id]
    identity = _mint_edge_id(key, start, epistemic_state, resolved_surface, clean_evidence, clean_summary)
    for existing in chain:
        if existing.edge_id == identity or (
            valid_from is None and existing.invalid_at is None
            and existing.epistemic_state == epistemic_state
            and existing.evidence_ref == clean_evidence and existing.summary == clean_summary
        ):
            return {"edge": existing.to_dict(), "superseded_edge": None, "transitioned": False}, False

    edge = TemporalCognitiveEdge(
        edge_id=identity, concept_key=key, concept_label=label[:120],
        surface=resolved_surface, epistemic_state=epistemic_state,
        summary=clean_summary, evidence_ref=clean_evidence, valid_from=start,
        recorded_at=recorded,
        legacy_alias=_legacy_concept_key(label, key.rsplit("#", 1)[0]),
        review_due_at=_ts_to_iso(_edge_stamp(start) + 86400) if epistemic_state == "provisional" else None,
    )
    chain.append(edge)
    edges.append(edge)
    _relink(chain)
    prior = next((e for e in chain if e.edge_id == edge.supersedes), None)
    return {
        "edge": edge.to_dict(),
        "superseded_edge": prior.to_dict() if prior else None,
        "transitioned": bool(prior and prior.epistemic_state != edge.epistemic_state),
    }, True


def _relink(chain):
    chain.sort(key=lambda e: (_edge_stamp(e.valid_from), e.edge_id))
    for i, current in enumerate(chain):
        successor = chain[i + 1] if i + 1 < len(chain) else None
        current.supersedes = chain[i - 1].edge_id if i else None
        current.superseded_by = successor.edge_id if successor else None
        current.invalid_at = successor.valid_from if successor else None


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
        if scope.allowed_materials is not None:
            raise ValueError("Unattributed observations require an unrestricted scope")
        key = normalize_concept_key(concept_label, concept_key, scope=scope)
        edges = [e for e in _read_sql_edges(conn, scope)
                 if e.concept_key == key and not e.source_event_id]
        result, changed = _record_cognitive_state_in_memory(
            edges, scope=scope,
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
            result["edge"] = edges[-1].to_dict()
        return {"paused": False, "skipped": False, **result}


def _learning_transitions(errors, evidence):
    """Replay dated observations only. Workflow flags and mastery levels are not events."""
    events = []
    blocked = set()
    for ev in evidence:
        if (
            ev.hints_used or ev.assessment_type == "qualitative"
            or ev.visual_context.get("independent") is False
            or any(ev.visual_context.get(k) for k in ("assisted", "answer_revealed", "after_direct_explanation"))
            or ev.fire_source_question_id or ev.fire_source_kp_id
            or ev.source in {"fire_implicit", "self_report", "llm_unconfirmed"}
            or (ev.result == "correct" and ev.quality is not None and not 0.75 <= ev.quality <= 1)
            or (ev.result == "correct" and ev.attempt_count > 1 and ev.quality is None)
        ):
            blocked.add((ev.question_id, ev.timestamp))
            continue
        if ev.result in {"correct", "incorrect"}:
            ref = ev.evidence_id or ev.question_id
            if ref:
                events.append((ev.timestamp, ref, ev.result == "correct", ev.question_id or ref))
    for err in errors:
        # Synthetic outbox mirrors are already represented by source_event_id.
        if err.id.startswith("rev_lapse_"):
            continue
        question = err.question_id or err.id
        if (question, err.created_at) not in blocked:
            events.append((err.created_at, err.id, False, question))
        for retry in err.retry_history:
            if retry.timestamp <= err.created_at or (question, retry.timestamp) in blocked:
                continue
            if not retry.is_correct or err.status == "graduated":
                ref = f"{err.id}:retry:{retry.attempt_number}"
                events.append((retry.timestamp, ref, retry.is_correct, question))

    error_times = {stamp for stamp, _, passed, _ in events if not passed}
    failed = set()
    successes = set()
    last_error = None
    seen = set()
    for stamp, ref, passed, question in sorted(events):
        if passed and stamp in error_times:
            continue
        if not math.isfinite(stamp) or stamp <= 0 or (stamp, question, passed) in seen:
            continue
        seen.add((stamp, question, passed))
        if not passed:
            successes.clear()
            last_error = stamp
            failed.add(question)
            tier = "misconception" if len(failed) >= 2 else "provisional"
        elif last_error is not None and stamp <= last_error:
            continue
        else:
            successes.add(question)
            failed.clear()
            tier = "mastered" if last_error is not None or len(successes) >= 5 else "provisional"
        yield stamp, ref, tier


def _path_observations(progress, path_id, scope):
    names = {kp.id: kp.name for mod in progress.modules for kp in mod.knowledge_points}
    errors, evidence = {}, {}
    for err in progress.error_records:
        errors.setdefault(err.knowledge_point_id, []).append(err)
    for ev in progress.learning_evidence:
        evidence.setdefault(ev.knowledge_point_id, []).append(ev)
    for kp_id in sorted(names.keys() | errors.keys() | evidence.keys()):
        label = names.get(kp_id) or kp_id
        key = normalize_concept_key(label, f"kp:{path_id}:{kp_id}", scope=scope)
        yield key, label, _learning_transitions(errors.get(kp_id, ()), evidence.get(kp_id, ()))


def _learning_edges(key, label, transitions):
    """Emit each distinct path observation once, then link the entire chain in one sort."""
    summaries = {
        "provisional": "单次观察，待独立复核。",
        "misconception": "连续独立核验失误，需针对性复习。",
        "mastered": "已通过独立核验。",
    }
    for stamp, ref, tier in transitions:
        start = _ts_to_iso(stamp)
        identity = "tl_" + _mint_edge_id(key, start, tier, ref)[3:]
        yield TemporalCognitiveEdge(
            edge_id=identity, concept_key=key, concept_label=label[:120], surface="mastery",
            epistemic_state=tier, summary=summaries[tier], evidence_ref=f"quiz:{ref}",
            valid_from=start, review_due_at=_ts_to_iso(stamp + 86400) if tier == "provisional" else None,
        )


def sync_temporal_cognition_from_learning(
    learning_store: "LearningStore | None" = None,
    *,
    persist: bool = True,
) -> list[TemporalCognitiveEdge]:
    """Rebuild only derived path observations, never manual or event-owned history."""
    from deeptutor.services.memory.recording import is_memory_recording_paused

    scope = MemoryScope.current()
    if scope.allowed_materials is not None or is_memory_recording_paused():
        return load_temporal_edges()
    try:
        if learning_store is None:
            from deeptutor.learning.storage import LearningStore

            learning_store = LearningStore()
        path_ids = learning_store.list_all()
    except Exception:
        logger.debug("Skipping learning store sync for temporal cognition", exc_info=True)
        return load_temporal_edges()

    observations = {}
    loaded_paths = set()
    for path_id in path_ids[:30]:
        try:
            progress = learning_store.load(path_id)
        except Exception:
            continue
        if progress is not None:
            loaded_paths.add(path_id)
            for key, label, transitions in _path_observations(progress, path_id, scope):
                observations[key] = (label, list(transitions))

    with _edge_transaction(write=persist) as (conn, current):
        if current != scope:
            return []
        edges = _read_sql_edges(conn, scope)
        grouped = {}
        retained = []
        for edge in edges:
            if (edge.edge_id.startswith("tl_") and edge.concept_key.startswith("kp:")
                    and edge.concept_key.split(":", 2)[1] in loaded_paths):
                observations.setdefault(edge.concept_key, (edge.concept_label, []))
        for edge in edges:
            if edge.source_event_id or edge.concept_key not in observations:
                retained.append(edge)
            else:
                grouped.setdefault(edge.concept_key, []).append(edge)
        for key, (label, transitions) in observations.items():
            original = grouped.get(key, [])
            derived = {e.edge_id: e for e in original if e.edge_id.startswith("tl_")}
            if not derived and not transitions:
                retained.extend(original)
                continue
            chain = [e for e in original if e.edge_id not in derived]
            chain.extend(_learning_edges(key, label, transitions))
            _relink(chain)
            for edge in chain:
                prior = derived.pop(edge.edge_id, None)
                if prior:
                    edge.recorded_at = prior.recorded_at
                    edge.kc_id = prior.kc_id
            if persist:
                # Reversals retire only this projector's rows. A restored event
                # can reactivate its original id without losing recorded_at.
                conn.executemany(
                    """UPDATE cognitive_bitemporal_edges SET invalid_at=valid_from,
                    supersedes_edge_id=NULL,superseded_by_edge_id=NULL WHERE edge_id=?
                    AND user_id=? AND workspace_id=? AND source_event_id IS NULL""",
                    [(eid, scope.user, scope.workspace) for eid in derived],
                )
                _merge_sql_edges(conn, scope, chain)
            retained.extend(chain)
        if persist:
            return _read_sql_edges(conn, scope)
        retained.sort(key=lambda e: (_edge_stamp(e.valid_from), e.edge_id))
        return _resolve_read_aliases(retained, scope)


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
    from deeptutor.modules.catalog import module_enabled
    from deeptutor.services.cognition.memory_prompt import _untrusted

    if not module_enabled("memory"):
        return ""
    edges = [
        edge for edge in load_temporal_edges()
        if not edge.needs_verification and (
            edge.source_event_id or not edge.evidence_ref.startswith(("micro_check:", "transfer:", "step_diag:"))
        )
    ]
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
            "provisional": "单次观察，待独立复核。",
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
        if e.invalid_at is None and e.epistemic_state in {"misconception", "fragile", "provisional"}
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

    heading = "# 认知演变" if zh else "# Cognitive Evolution (Bi-Temporal)"
    return _untrusted(heading + "\n\n" + "\n".join(lines), 1800)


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
