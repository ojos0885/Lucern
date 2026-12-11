"""Recreate evidence-derived temporal edges while keeping human observations intact."""

from __future__ import annotations

import hashlib

_SUMMARIES = {
    "provisional": "Qualitative assessment passed. Closed-book confirmation is pending.",
    "mastered": "Verified exercises demonstrate independent application.",
    "misconception": "Repeated verified errors indicate a current misconception.",
    "fragile": "Observed practice is still developing.",
}


def project_evidence_edges(conn, *, user_id, workspace_id, kc_id, transitions):
    existing = {
        row[0]
        for row in conn.execute(
            """SELECT edge_id FROM cognitive_bitemporal_edges
        WHERE user_id=? AND workspace_id=? AND kc_id=? AND source_event_id IS NOT NULL""",
            (user_id, workspace_id, kc_id),
        )
    }
    edges = []
    for event, kind in transitions:
        summary = _SUMMARIES[kind]
        edge_id = (
            "ce_"
            + hashlib.sha256(
                (user_id + "\0" + workspace_id + "\0" + kc_id + "\0" + event["event_id"]).encode()
            ).hexdigest()[:30]
        )
        surface = {"mastery_path": "mastery", "reading": "reading", "chat": "chat"}.get(
            event["source_brain"], "practice"
        )
        edges.append((edge_id, event, surface, kind, summary))
    # Install every referenced row first so a reversal can safely restore an
    # older chain with immediate foreign-key enforcement.
    for edge, event, surface, kind, summary in edges:
        conn.execute(
            """INSERT INTO cognitive_bitemporal_edges
            (edge_id,user_id,workspace_id,kc_id,surface,epistemic_state,summary,source_event_id,evidence_ref,valid_from,recorded_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(edge_id) DO UPDATE SET epistemic_state=excluded.epistemic_state,
            summary=excluded.summary,surface=excluded.surface""",
            (
                edge,
                user_id,
                workspace_id,
                kc_id,
                surface,
                kind,
                summary,
                event["event_id"],
                event["source_ref_id"],
                event["observed_at"],
                event["observed_at"],
            ),
        )
    for i, (edge, _, _, _, _) in enumerate(edges):
        prior_edge = edges[i - 1][0] if i else None
        successor = edges[i + 1] if i + 1 < len(edges) else None
        conn.execute(
            "UPDATE cognitive_bitemporal_edges SET supersedes_edge_id=?,superseded_by_edge_id=?,invalid_at=? WHERE edge_id=?",
            (
                prior_edge,
                successor[0] if successor else None,
                successor[1]["observed_at"] if successor else None,
                edge,
            ),
        )
    for retired in sorted(existing - {item[0] for item in edges}):
        conn.execute(
            "UPDATE cognitive_bitemporal_edges SET supersedes_edge_id=NULL WHERE supersedes_edge_id=?",
            (retired,),
        )
        conn.execute(
            "UPDATE cognitive_bitemporal_edges SET superseded_by_edge_id=NULL WHERE superseded_by_edge_id=?",
            (retired,),
        )
        conn.execute(
            "DELETE FROM cognitive_bitemporal_edges WHERE edge_id=? AND user_id=? AND workspace_id=?",
            (retired, user_id, workspace_id),
        )
