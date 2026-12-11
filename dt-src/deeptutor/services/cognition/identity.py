"""Canonical knowledge-component identity, local aliases and objective links."""

import re
import secrets
import sqlite3
import time
import unicodedata

from .schema import ensure_cognition_schema

_ALPHABET = "0123456789abcdefghjkmnpqrstvwxyz"
_CANONICAL = re.compile(r"kc_[0-9a-hjkmnp-tv-z]{12}\Z")
_SAMPLE = re.compile(r"sample\.[a-z0-9_-]+(?:\.[a-z0-9_-]+)+\Z")
_ATLAS_KC = re.compile(r"[a-z][a-z0-9_]*\.[a-z0-9_.-]+\Z")
_OBJECTIVE = re.compile(r"kp[-_]\d+(?:[-_]\d+)*\Z", re.I)


def scope_keys(user_id: str | None, workspace_id: str | None) -> tuple[str, str]:
    if user_id is None:
        from deeptutor.multi_user.context import current_account_id

        user_id = current_account_id()
    if workspace_id is None:
        from deeptutor.services.workspace.context import current_workspace_id

        workspace_id = current_workspace_id()
    if not user_id or workspace_id == "*":
        raise ValueError("A learner and a concrete workspace are required")
    return str(user_id), str(workspace_id or "default")


def normalize_label(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", str(text)).casefold().split())


def _new_id() -> str:
    # Compact a ULID's time/random components to 60 bits; the unique index and
    # insert retry handle collisions, including multiple processes in one clock tick.
    value = ((time.time_ns() // 1_000_000) & 0xFFFFFF) << 36 | secrets.randbits(36)
    return "kc_" + "".join(_ALPHABET[(value >> shift) & 31] for shift in range(55, -1, -5))


def follow_kc(conn, user_id, workspace_id, kc_id):
    seen = set()
    while kc_id and kc_id not in seen:
        seen.add(kc_id)
        row = conn.execute(
            "SELECT status, merged_into_kc_id FROM cognitive_kcs "
            "WHERE (user_id=? OR origin_kind='bootstrap') AND workspace_id=? AND kc_id=? AND deleted_at IS NULL",
            (user_id, workspace_id, kc_id),
        ).fetchone()
        if not row or row[0] == "archived":
            return None
        if row[0] == "active":
            return kc_id
        kc_id = row[1]
    return None


def _resolve(conn, user, workspace, label, domain, path, objective):
    from deeptutor.services.practice.learner_model import (
        _has_contrast_conflict,
        _lexical_kc_similarity,
    )

    if path and objective:
        row = conn.execute(
            "SELECT kc_id FROM kc_objective_links WHERE user_id=? AND workspace_id=? AND path_id=? AND objective_id=? ORDER BY is_primary DESC,kc_id LIMIT 1",
            (user, workspace, path, objective),
        ).fetchone()
        if row and (canonical := follow_kc(conn, user, workspace, row[0])):
            return canonical
    if _CANONICAL.fullmatch(label) or _SAMPLE.fullmatch(label) or _ATLAS_KC.fullmatch(label):
        if canonical := follow_kc(conn, user, workspace, label):
            return canonical
    norm = normalize_label(label)
    blocked = {
        row[0]
        for row in conn.execute(
            """SELECT CASE WHEN e.src_kc_id=a.kc_id THEN e.dst_kc_id ELSE e.src_kc_id END
        FROM kc_aliases a JOIN kc_graph_edges e ON e.user_id=a.user_id AND e.workspace_id=a.workspace_id
            AND (e.src_kc_id=a.kc_id OR e.dst_kc_id=a.kc_id)
        WHERE a.user_id=? AND a.workspace_id=? AND a.domain_tag IN (?,'') AND a.alias_norm=?
            AND e.edge_type='contrast_confused_with' AND e.deleted_at IS NULL""",
            (user, workspace, domain, norm),
        )
    }
    if not _OBJECTIVE.fullmatch(norm):
        aliases = conn.execute(
            """SELECT a.kc_id, k.display_name FROM kc_aliases a JOIN cognitive_kcs k ON k.kc_id=a.kc_id
               WHERE (a.user_id=? OR k.origin_kind='bootstrap') AND a.workspace_id=?
                 AND (a.domain_tag IN (?,'') OR (?='' AND a.domain_tag LIKE 'stem_atlas%'))
                 AND a.alias_norm=?
               ORDER BY (a.domain_tag=?) DESC, CASE a.alias_kind WHEN 'user_correction' THEN 0 WHEN 'label' THEN 1
               WHEN 'legacy_kp_id' THEN 2 WHEN 'legacy_kc_id' THEN 3 WHEN 'temporal_key' THEN 4 ELSE 5 END""",
            (user, workspace, domain, domain, norm, domain),
        )
        for candidate, native_label in aliases:
            if (
                candidate not in blocked
                and not _has_contrast_conflict(norm, native_label)
                and (canonical := follow_kc(conn, user, workspace, candidate))
                and canonical not in blocked
            ):
                return canonical
    if (
        _OBJECTIVE.fullmatch(norm)
        or norm.startswith(("kc_", "kp_", "kp-"))
        or _SAMPLE.fullmatch(norm)
        or _ATLAS_KC.fullmatch(norm)
    ):
        return None
    for kc_id, name in conn.execute(
        """SELECT kc_id, display_name FROM cognitive_kcs
           WHERE (user_id=? OR origin_kind='bootstrap') AND workspace_id=?
             AND (domain_tag=? OR (?='' AND domain_tag LIKE 'stem_atlas%'))
             AND status='active' AND deleted_at IS NULL""",
        (user, workspace, domain, domain),
    ):
        if (
            kc_id not in blocked
            and normalize_label(name) == norm
            and not _has_contrast_conflict(norm, name)
            and (canonical := follow_kc(conn, user, workspace, kc_id))
        ):
            return canonical
    ranked = []
    for kc_id, name in conn.execute(
        "SELECT kc_id,display_name FROM cognitive_kcs WHERE user_id=? AND workspace_id=? AND domain_tag=? AND status='active' AND deleted_at IS NULL",
        (user, workspace, domain),
    ):
        score = _lexical_kc_similarity(norm, name)
        if score > 0 and kc_id not in blocked:
            ranked.append((score, kc_id))
    ranked.sort(reverse=True)
    if (
        ranked
        and ranked[0][0] >= 0.78
        and (len(ranked) == 1 or ranked[0][0] - ranked[1][0] >= 0.10)
    ):
        return ranked[0][1]
    return None


def resolve_or_mint_kc(
    conn: sqlite3.Connection,
    *,
    workspace_id: str,
    label: str,
    user_id: str | None = None,
    domain_tag: str = "",
    path_id: str = "",
    objective_id: str = "",
    origin_kind: str = "practice",
    refinement_tier: str = "rule",
    canonical_id: str = "",
) -> str:
    user, workspace = scope_keys(user_id, workspace_id)
    ensure_cognition_schema(conn)
    text = " ".join(str(label).split())[:240]
    if not text or (_OBJECTIVE.fullmatch(text) and not path_id):
        raise ValueError("A local objective id requires its path or a descriptive label")
    # Acquire the same writer lock for resolve and mint, including autocommit callers.
    conn.execute("SAVEPOINT resolve_cognitive_identity")
    try:
        conn.execute("UPDATE cognitive_kcs SET updated_at=updated_at WHERE 0")
        found = None
        if canonical_id:
            if not (
                _CANONICAL.fullmatch(canonical_id)
                or _SAMPLE.fullmatch(canonical_id)
                or _ATLAS_KC.fullmatch(canonical_id)
            ):
                raise ValueError("Invalid canonical KC")
            found = follow_kc(conn, user, workspace, canonical_id)
        if not found:
            found = _resolve(conn, user, workspace, text, domain_tag, path_id, objective_id)
        now = time.time()
        if not found:
            atlas_candidate = canonical_id if (canonical_id and _ATLAS_KC.fullmatch(canonical_id)) else (
                text if _ATLAS_KC.fullmatch(text) else ""
            )
            if atlas_candidate:
                from .schema import project_stem_atlas_to_cognition

                project_stem_atlas_to_cognition(
                    conn, user_id=user, workspace_id=workspace, kc_ids=[atlas_candidate], now=now
                )
                found = follow_kc(conn, user, workspace, atlas_candidate)
        if not found:
            found = canonical_id or (text if _SAMPLE.fullmatch(text) else _new_id())
            while conn.execute("SELECT 1 FROM cognitive_kcs WHERE kc_id=?", (found,)).fetchone():
                if canonical_id or _SAMPLE.fullmatch(text):
                    raise ValueError("Canonical KC belongs to a different scope")
                found = _new_id()
            conn.execute(
                "INSERT INTO cognitive_kcs(kc_id,user_id,workspace_id,canonical_slug,display_name,domain_tag,origin_kind,refinement_tier,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (
                    found,
                    user,
                    workspace,
                    normalize_label(text),
                    text,
                    domain_tag,
                    origin_kind,
                    refinement_tier,
                    now,
                    now,
                ),
            )
        if not _OBJECTIVE.fullmatch(text):
            conn.execute(
                "INSERT OR IGNORE INTO kc_aliases(user_id,workspace_id,domain_tag,alias_norm,kc_id,alias_kind,created_at,updated_at) VALUES(?,?,?,?,?,'label',?,?)",
                (user, workspace, domain_tag, normalize_label(text), found, now, now),
            )
        if path_id and objective_id:
            conn.execute(
                "INSERT OR IGNORE INTO kc_objective_links(user_id,workspace_id,path_id,objective_id,kc_id,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                (user, workspace, path_id, objective_id, found, now, now),
            )
        return found
    except BaseException:
        conn.execute("ROLLBACK TO resolve_cognitive_identity")
        raise
    finally:
        conn.execute("RELEASE resolve_cognitive_identity")
