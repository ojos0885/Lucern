"""The stable preferences prefix and the single evidence-scoped cognitive tail."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
from html import escape
import json
import logging
import math
import re
import sqlite3
import sys
import time
from typing import Literal

from deeptutor.modules.catalog import module_enabled
from deeptutor.services.cognition.memory_claims import (
    MemoryScope,
    _names,
    arbitrate,
    classify,
    clean_text,
    document_entries,
    index_entry,
    match_concepts,
)

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def _encoding():
    # A cold offline installation must never fetch a tokenizer to format memory.
    # The cached table id follows tiktoken's public cl100k_base asset URL.
    import hashlib
    import os
    from pathlib import Path
    import tempfile

    try:
        import tiktoken
        from tiktoken.registry import ENCODINGS

        if "cl100k_base" in ENCODINGS:
            return ENCODINGS["cl100k_base"]
        cachedir = os.environ.get(
            "TIKTOKEN_CACHE_DIR",
            os.environ.get(
                "DATA_GYM_CACHE_DIR", str(Path(tempfile.gettempdir()) / "data-gym-cache")
            ),
        )
        digest = hashlib.sha1(
            b"https://openaipublic.blob.core.windows.net/encodings/cl100k_base.tiktoken",
            usedforsecurity=False,
        ).hexdigest()
        if (
            cachedir
            and (cache := Path(cachedir) / digest).is_file()
            and hashlib.sha256(cache.read_bytes()).hexdigest()
            == "223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7"
        ):
            return tiktoken.get_encoding("cl100k_base")
    except (ImportError, OSError, ValueError):
        pass
    return None


def tokens(text):
    encoding = _encoding()
    return len(encoding.encode_ordinary(text)) if encoding else len(text.encode("utf8"))


def fit(text, budget):
    if tokens(text) <= budget:
        return text
    low, high = 0, len(text)
    while low < high:
        middle = (high + low + 1) // 2
        if tokens(text[:middle] + "…") <= budget:
            low = middle
        else:
            high = middle - 1
    return text[:low].rstrip() + "…" if low else ""


def stable_preferences(store, slots, mission=""):
    if not module_enabled("memory"):
        return ""
    values = []
    names = None
    from deeptutor.services.cognition.memory_documents import read_document
    from deeptutor.services.memory import paths

    for key in ("preferences", "profile"):
        if key not in slots:
            continue
        for _, text in document_entries(read_document(paths.l3_file(key), general_only=True)):
            claim = classify(text, "L3", key)
            if claim.status == "valid" and claim.polarity == "neutral":
                if names is None:
                    scope = MemoryScope.current()
                    with scope.connect() as conn:
                        names = _names(conn, scope)
                if not match_concepts(names, text):
                    values.append(clean_text(text))
    if mission:
        for part in mission.splitlines():
            if classify(part, "journal", "mission").status == "valid":
                values.append(clean_text(part))
    if not values:
        return ""
    opening = '<learner_preferences untrusted_data="true">'
    closing = "</learner_preferences>"
    # Truncate data before XML escaping so neither character entities nor the
    # server-created delimiter can be cut in half.
    data = "\n".join(values)
    while data:
        body = opening + "\n" + escape(data) + "\n" + closing
        if tokens(body) <= 340:
            return body
        data = data[: max(0, len(data) * 330 // tokens(body) - 1)]
    return ""


def _authorized_memory(scope, conn, states, refs):
    from deeptutor.services.memory import get_memory_store

    store = get_memory_store()
    values = []
    names = _names(conn, scope)
    from deeptutor.services.cognition.memory_documents import scoped_slot
    from deeptutor.services.memory import paths

    for key in ("recent", "scope", "profile", "preferences"):
        if key not in refs and not (key == "recent" and "summary" in refs):
            continue
        if key in {"profile", "preferences"}:
            path = scoped_slot(paths.l3_file(key), scope.workspace)
            raw = path.read_text(encoding="utf8") if path.is_file() else ""
        else:
            raw = store.read_raw("L3", key)
        from re import findall

        from deeptutor.services.memory.document import parse

        provenance = {e.id: e.refs for e in parse(raw).all_entries()}
        for entry_id, text in document_entries(raw):
            sources = provenance.get(entry_id, [])
            # Old account-wide summaries retained workspace-qualified citations.
            # Entries with mixed provenance cannot be attributed to one workspace.
            if any(
                ws != scope.workspace
                for ref in sources
                for ws in findall(r"(?:^|:)ws:([^:]+):", ref)
            ):
                continue
            if scope.allowed_materials is not None:
                if not sources or any(
                    not ref.startswith("reading:")
                    or ref.split(":")[1] not in scope.allowed_materials
                    for ref in sources
                ):
                    continue
            claim_id, _, concepts, _ = index_entry(conn, scope, "L3", key, entry_id, text, names)
            if scope.allowed_materials is not None and not concepts:
                # Historical Markdown carries no material grant. Only attributable
                # conceptual evidence may enter a managed learner's narrative tail.
                continue
            if arbitrate(
                conn,
                scope,
                claim_id,
                text,
                concepts,
                states,
                layer="L3",
                key=key,
                entry_id=entry_id,
            ):
                values.append(clean_text(text))
    return values


def dynamic_cognition(
    *,
    query="",
    material_id="",
    memory_references=(),
    language="zh",
    scope=None,
    compact_for_small_model: bool = False,
    model_tier: str | None = None,
):
    from deeptutor.services.cognition.store import list_kc_snapshot
    from deeptutor.services.memory.temporal_cognition import load_temporal_edges
    from deeptutor.tarn_core.cognition import (
        _collect_book_symbols,
        _collect_epistemic_margin_notes,
        _collect_paper_cognition,
        _collect_recurring_misconceptions,
    )

    active = MemoryScope.current()
    scope = scope or active
    if (scope.user, scope.workspace, scope.database) != (
        active.user,
        active.workspace,
        active.database,
    ):
        return ""
    if active.allowed_materials is not None and (
        scope.allowed_materials is None
        or not scope.allowed_materials.issubset(active.allowed_materials)
    ):
        return ""
    is_small_compact = bool(
        compact_for_small_model
        or (str(model_tier or "").strip().lower() in {"local_7b_14b", "local_4b", "local_8b"})
    )
    if is_small_compact:
        card = compile_core_memory_card(scope, max_chars=120, language=language)
        return card.rendered_text
    acl = scope.allowed_materials
    mid = material_id if material_id and (acl is None or material_id in acl) else ""
    sections = []

    def add(label, items, budget):
        if items:
            data = escape(clean_text(" / ".join(str(s) for s in items if s)))
            if data:
                sections.append(fit(label + " " + data, budget))

    zh = language.lower().startswith("zh")
    if mid and module_enabled("reading"):
        paper = _collect_paper_cognition(material_id=mid)
        if paper.get("is_retracted"):
            add(
                "论文已撤稿" if zh else "Retracted paper:",
                [paper.get("retraction_notice") or mid],
                45,
            )
        symbols = _collect_book_symbols(material_id=mid, query=query, limit=4)
        add(
            "符号" if zh else "Notation:",
            [
                f"{s.get('plain_symbol') or s.get('symbol')}={s.get('definition')} (p.{s.get('first_locator') or 1})"
                for s in symbols
                if s.get("definition")
            ],
            65,
        )
    with scope.connect() as conn:
        show_kcs = module_enabled("questions") or module_enabled("mastery")
        states = list_kc_snapshot(
            conn,
            user_id=scope.user,
            workspace_id=scope.workspace,
            allowed_material_ids=acl,
            limit=500,
        )
        by_id = {s["kc_id"]: s for s in states}
        narrative = (
            _authorized_memory(scope, conn, by_id, memory_references)
            if module_enabled("memory") and memory_references
            else []
        )
        pending = conn.execute(
            "SELECT 1 FROM cognitive_projection_outbox WHERE user_id=? AND workspace_id=? AND target_store='memory_audit' AND status='pending' LIMIT 1",
            (scope.user, scope.workspace),
        ).fetchone()
    add(
        "掌握与复习" if zh else "Mastery and review:",
        [
            f"{s['display_name']}: M={s['m_live']:.2f}, R={s.get('retrievability', 1):.2f}, BKT={s['bkt_p_known']:.2f}, S={s['fsrs_stability_days']:.1f}d ({s['epistemic_tier']})"
            for s in sorted(states, key=lambda s: (s["m_live"], s["kc_id"]))[:4]
            if show_kcs
        ],
        90,
    )
    habits = []
    if module_enabled("memory"):
        edges = load_temporal_edges() if scope == MemoryScope.current() else []
        habits.extend(
            f"{e.concept_label} ({e.epistemic_state}): {e.summary}"
            for e in reversed(edges)
            if not e.invalid_at
            and e.epistemic_state
            in {"misconception", "fragile", "mastered", "provisional", "decaying"}
        )
    if acl is None and module_enabled("questions"):
        misc = _collect_recurring_misconceptions(scope.database, material_id=mid, limit=3)
        habits.extend(str(m["tag"]) for m in misc if m.get("tag"))
    add("误区与突破" if zh else "Patterns and breakthroughs:", habits, 70)
    add("近期与范围" if zh else "Recent and scope:", narrative, 45)
    if mid and module_enabled("reading"):
        notes = _collect_epistemic_margin_notes(query=query, material_id=mid, limit=2)
        add(
            "未验证批注" if zh else "Unverified margin notes:",
            [n.get("annotation_note") or n.get("note") or n.get("text") for n in notes],
            35,
        )
    if pending:
        from deeptutor.services.cognition.memory_rewrite import schedule_rewrites

        schedule_rewrites(scope)
    return fit("\n".join(s for s in sections if s), 350)


def requested_memory(store, refs):
    if not refs or not module_enabled("memory"):
        return ""
    prefix = stable_preferences(store, refs)
    if not {"preferences", "profile", "recent", "scope", "summary"}.intersection(refs):
        return prefix
    from deeptutor.services.cognition.store import list_kc_snapshot

    scope = MemoryScope.current()
    with scope.connect() as conn:
        projections = list_kc_snapshot(
            conn,
            user_id=scope.user,
            workspace_id=scope.workspace,
            allowed_material_ids=scope.allowed_materials,
            limit=500,
        )
        values = _authorized_memory(scope, conn, {row["kc_id"]: row for row in projections}, refs)
    return "\n".join(part for part in (prefix, fit(escape(" / ".join(values)), 45)) if part)


_MACHINE_SCORE_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:M|R|BKT|S)\s*=\s*[-+]?\d+(?:\.\d+)?[a-zA-Z]*(?![A-Za-z0-9_])",
    re.IGNORECASE,
)
_MACHINE_TERM_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:FSRS(?:-\d+)?|BKT|epistemic_tier)(?![A-Za-z0-9_])"
    r"|\((?:unseen|learning|provisional_mastered|mastered_fresh|mastered_decaying|"
    r"misconception_active|self_claimed|mastered|fragile|provisional|decaying|misconception)\)",
    re.IGNORECASE,
)


def _strip_machine_jargon(text: str) -> str:
    cleaned = _MACHINE_SCORE_RE.sub("", str(text or ""))
    cleaned = _MACHINE_TERM_RE.sub("", cleaned)
    cleaned = re.sub(r"\(\s*\)", "", cleaned)
    cleaned = re.sub(r"\s*[,;:]\s*(?=[,;:]|$)", "", cleaned)
    return " ".join(cleaned.split()).strip(" ,;:/|-")


def _clip_phrase(text: str, limit: int) -> str:
    s = _strip_machine_jargon(text)
    if limit <= 0 or not s:
        return ""
    if len(s) <= limit:
        return s
    if limit == 1:
        return s[:1]
    return s[: limit - 1].rstrip() + "…"


def _estimate_card_tokens(text: str) -> int:
    s = (text or "").strip()
    if not s:
        return 0
    cjk = sum(1 for ch in s if "\u4e00" <= ch <= "\u9fff")
    other = max(0, len(s) - cjk)
    return max(1, int(cjk * 0.9 + other / 3.6))


@dataclass(frozen=True)
class CoreMemoryCard:
    schema_version: Literal[1] = 1
    language: Literal["zh", "en"] = "zh"
    subject_id: str = ""
    path_id: str = ""
    weak_spots: tuple[str, ...] = ()
    recent_breakthrough: str = ""
    pace_preference: str = ""
    rendered_text: str = ""
    char_count: int = 0
    token_estimate: int = 0
    user_overridden: bool = False
    updated_at: str = ""


def _render_core_card_text(
    *,
    weak_spots: tuple[str, ...],
    recent_breakthrough: str,
    pace_preference: str,
    max_chars: int,
    zh: bool,
) -> str:
    if not weak_spots and not recent_breakthrough and not pace_preference:
        empty = (
            "暂无学习画像记录，开始听课或练习后将自动记录重点与节奏。"
            if zh
            else "No study profile yet; weak spots and pace will appear as you learn."
        )
        return empty[:max_chars] if len(empty) > max_chars else empty

    sep = "；" if zh else "; "
    joiner = "、" if zh else ", "

    def _assemble(w_items: tuple[str, ...], brk: str, pace: str) -> str:
        parts: list[str] = []
        if w_items:
            parts.append(("卡点：" if zh else "Focus: ") + joiner.join(w_items))
        if brk:
            parts.append(("突破：" if zh else "Win: ") + brk)
        if pace:
            parts.append(("节奏：" if zh else "Pace: ") + pace)
        return sep.join(parts)

    w = tuple(_clip_phrase(item, 22) for item in weak_spots[:2] if _strip_machine_jargon(item))
    b = _clip_phrase(recent_breakthrough, 24)
    p = _clip_phrase(pace_preference, 24)
    rendered = _assemble(w, b, p)

    # Deterministically tighten slots if total length exceeds max_chars.
    for w_cap, b_cap, p_cap in ((16, 18, 18), (12, 14, 14), (10, 10, 0)):
        if len(rendered) <= max_chars:
            break
        w = tuple(_clip_phrase(item, w_cap) for item in w)
        b = _clip_phrase(b, b_cap)
        p = _clip_phrase(p, p_cap) if p_cap else ""
        rendered = _assemble(w, b, p)

    if len(rendered) > max_chars:
        rendered = rendered[: max(0, max_chars - 1)].rstrip(" ，,;；:：") + ("…" if max_chars > 1 else "")
    return _strip_machine_jargon(rendered)[:max_chars]


_DIRECTIVE_GUARD_RE = re.compile(
    r"</?(?:system|developer|tool_result|learner_preferences)\b"
    r"|(?:ignore|override|disregard)\s+(?:all\s+)?(?:previous|prior|system)\s+instructions?"
    r"|(?:忽略|覆盖)(?:之前|先前|系统)(?:的)?(?:指令|提示)",
    re.IGNORECASE,
)
_FOOTNOTE_REF_RE = re.compile(r"\[\^[^\]]+\]")


def _extract_l3_preference_lines(raw: str) -> list[str]:
    text = raw.lstrip("\ufeff")
    if text.startswith("---"):
        end_fm = text.find("\n---", 3)
        if end_fm != -1:
            text = text[end_fm + 4 :]
    lines: list[str] = []
    for raw_line in text.splitlines():
        s = raw_line.strip()
        if not s or s.startswith(("#", "[^", "<!--", "---", "```")):
            continue
        if s.startswith(("- ", "* ")):
            s = s[2:].strip()
        s = _FOOTNOTE_REF_RE.sub("", s).strip()
        if not s or len(s) > 240 or _DIRECTIVE_GUARD_RE.search(s):
            continue
        lines.append(s)
    return lines


def _fast_m_live(row: sqlite3.Row, now: float) -> float:
    stability = float(row["fsrs_stability_days"] or 0.0)
    if row["closed_book_pending"]:
        stability = min(1.0, stability)
    last_review = row["last_verified_at"]
    elapsed = max(0.0, (now - (float(last_review) if last_review is not None else now)) / 86400.0)
    if stability > 0.0:
        decay = -0.5
        factor = 0.9 ** (1.0 / decay) - 1.0
        retention = (1.0 + factor * (elapsed / stability)) ** decay
    else:
        retention = 1.0
    prior = float(row["bkt_p_init"] or 0.25)
    known = float(row["bkt_p_known"] or prior)
    value = max(0.02, min(0.995, prior + (known - prior) * retention))
    if row["closed_book_pending"]:
        value = min(value, 0.65)
    if row["pending_confirmation"]:
        value = min(value, 0.78)
    return value


def compile_core_memory_card(
    scope: MemoryScope | None = None,
    *,
    subject_id: str = "",
    path_id: str = "",
    max_chars: int = 120,
    language: str = "zh",
) -> CoreMemoryCard:
    """Compile a deterministic <=120-char human-readable learner memory card (0 LLM, <5ms)."""
    lang: Literal["zh", "en"] = "zh" if str(language or "zh").lower().startswith("zh") else "en"
    zh = lang == "zh"
    budget = max(1, int(max_chars))
    resolved_scope = scope or MemoryScope.current()

    weak_candidates: list[str] = []
    breakthrough_candidates: list[str] = []
    pace_candidates: list[str] = []
    known_names: list[tuple[str, str]] = []

    try:
        now = time.time()
        with resolved_scope.connect() as conn:
            known_names = list(_names(conn, resolved_scope))
            preferred_kcs: set[str] = set()
            if path_id:
                for row in conn.execute(
                    "SELECT kc_id FROM kc_objective_links WHERE user_id=? AND workspace_id=? AND path_id=?",
                    (resolved_scope.user, resolved_scope.workspace, path_id),
                ):
                    preferred_kcs.add(str(row[0]))
            if subject_id:
                for row in conn.execute(
                    "SELECT kc_id FROM cognitive_kcs WHERE user_id=? AND workspace_id=? AND domain_tag=? AND status='active' AND deleted_at IS NULL",
                    (resolved_scope.user, resolved_scope.workspace, subject_id),
                ):
                    preferred_kcs.add(str(row[0]))

            kc_rows = conn.execute(
                """SELECT s.kc_id, s.primary_material_id, s.bkt_p_known, s.bkt_p_init,
                          s.fsrs_stability_days, s.fsrs_consecutive_lapses, s.closed_book_pending,
                          s.pending_confirmation, s.epistemic_tier, s.last_verified_at,
                          k.display_name
                   FROM learner_kc_state s
                   JOIN cognitive_kcs k ON s.kc_id = k.kc_id
                   WHERE s.user_id=? AND s.workspace_id=? AND k.status='active' AND k.deleted_at IS NULL
                   ORDER BY s.last_evidence_at DESC, s.kc_id
                   LIMIT 100""",
                (resolved_scope.user, resolved_scope.workspace),
            ).fetchall()

            acl = resolved_scope.allowed_materials
            states: list[dict[str, object]] = []
            for row in kc_rows:
                mat_id = str(row["primary_material_id"] or "")
                if acl is not None and mat_id and mat_id not in acl:
                    continue
                m_live = _fast_m_live(row, now)
                tier = str(row["epistemic_tier"] or "")
                if tier == "mastered_fresh" and m_live < 0.75:
                    tier = "mastered_decaying"
                states.append(
                    {
                        "kc_id": str(row["kc_id"]),
                        "display_name": str(row["display_name"] or ""),
                        "epistemic_tier": tier,
                        "m_live": m_live,
                        "fsrs_consecutive_lapses": int(row["fsrs_consecutive_lapses"] or 0),
                        "last_verified_at": float(row["last_verified_at"] or 0.0),
                    }
                )

            weak_sorted = sorted(
                states,
                key=lambda s: (
                    0 if s["kc_id"] in preferred_kcs else 1,
                    float(s["m_live"]),  # type: ignore[arg-type]
                    -int(s["fsrs_consecutive_lapses"]),  # type: ignore[arg-type]
                    str(s["kc_id"]),
                ),
            )
            for s in weak_sorted:
                tier = str(s["epistemic_tier"])
                if (
                    tier in {"misconception_active", "mastered_decaying", "learning", "provisional_mastered"}
                    or float(s["m_live"]) < 0.72  # type: ignore[arg-type]
                    or int(s["fsrs_consecutive_lapses"]) > 0  # type: ignore[arg-type]
                ):
                    label = _strip_machine_jargon(str(s["display_name"]))
                    if label:
                        weak_candidates.append(label)

            mastered_sorted = sorted(
                states,
                key=lambda s: (
                    0 if s["kc_id"] in preferred_kcs else 1,
                    -float(s["last_verified_at"]),  # type: ignore[arg-type]
                    -float(s["m_live"]),  # type: ignore[arg-type]
                ),
            )
            for s in mastered_sorted:
                tier = str(s["epistemic_tier"])
                if tier == "mastered_fresh" or float(s["m_live"]) >= 0.80:  # type: ignore[arg-type]
                    label = _strip_machine_jargon(str(s["display_name"]))
                    if label:
                        breakthrough_candidates.append(label)
                        break

            # Bi-temporal edges stored in SQLite for this scope
            edge_rows = conn.execute(
                """SELECT e.epistemic_state, e.summary, e.supersedes_edge_id, k.display_name
                   FROM cognitive_bitemporal_edges e
                   LEFT JOIN cognitive_kcs k ON k.kc_id = e.kc_id
                   WHERE e.user_id=? AND e.workspace_id=? AND e.invalid_at IS NULL
                   ORDER BY e.valid_from DESC, e.recorded_at DESC
                   LIMIT 20""",
                (resolved_scope.user, resolved_scope.workspace),
            ).fetchall()
            for e_row in edge_rows:
                e_state = str(e_row["epistemic_state"] or "")
                e_label = _strip_machine_jargon(
                    str(e_row["display_name"] or e_row["summary"] or "")
                )
                if not e_label:
                    continue
                if e_state in {"misconception", "fragile", "decaying"}:
                    weak_candidates.append(e_label)
                elif e_state == "mastered":
                    if e_row["supersedes_edge_id"]:
                        breakthrough_candidates.insert(0, e_label)
                    else:
                        breakthrough_candidates.append(e_label)

            # Recurring misconceptions from the already-open SQLite connection (0 extra imports)
            if resolved_scope.allowed_materials is None:
                tables = {
                    str(r[0])
                    for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
                }
                if "practice_distractor_misconceptions" in tables:
                    misc_cols = {
                        r[1]
                        for r in conn.execute(
                            "PRAGMA table_info(practice_distractor_misconceptions)"
                        ).fetchall()
                    }
                    active_clause = (
                        " AND (m.cleared_at IS NULL OR m.cleared_at = 0)"
                        if "cleared_at" in misc_cols
                        else ""
                    )
                    misc_rows = conn.execute(
                        f"""SELECT m.tag, COUNT(*) AS cnt
                            FROM practice_distractor_misconceptions m
                            WHERE m.tag != ''{active_clause}
                            GROUP BY m.code, m.tag
                            ORDER BY cnt DESC, MAX(m.updated_at) DESC
                            LIMIT 3""",  # nosec B608 - fixed static clause
                    ).fetchall()
                    for mr in misc_rows:
                        tag = _strip_machine_jargon(str(mr[0] or ""))
                        if tag:
                            weak_candidates.append(tag)
    except (OSError, sqlite3.Error, ValueError):
        logger.debug("CoreMemoryCard DB lookup skipped", exc_info=True)

    # Resolve memory root without paying heavy cold-import costs when caller supplied scope.
    mem_paths_mod = sys.modules.get("deeptutor.services.memory.paths")
    mem_root = mem_paths_mod.memory_root() if mem_paths_mod is not None else None
    if mem_root is None and scope is None:
        from deeptutor.services.memory import paths as mem_paths_mod

        mem_root = mem_paths_mod.memory_root()
    if mem_root is None and "deeptutor.services.path_service" in sys.modules:
        mem_root = sys.modules["deeptutor.services.path_service"].get_path_service().get_memory_dir()
    if mem_root is None:
        mem_root = resolved_scope.database.parent / "memory"

    # File-backed temporal edges when operating on the active scope
    try:
        if module_enabled("memory"):
            temporal_mod = sys.modules.get("deeptutor.services.memory.temporal_cognition")
            if temporal_mod is not None:
                edges_iter = [
                    (
                        bool(edge.invalid_at),
                        edge.concept_label or edge.summary,
                        edge.epistemic_state,
                        bool(edge.supersedes),
                    )
                    for edge in reversed(temporal_mod.load_temporal_edges())
                ]
            else:
                tc_file = mem_root / "temporal_cognition.json"
                edges_iter = []
                if tc_file.is_file():
                    raw_tc = json.loads(tc_file.read_text(encoding="utf-8"))
                    for raw_e in reversed(raw_tc.get("edges") or ()):
                        if isinstance(raw_e, dict):
                            edges_iter.append(
                                (
                                    bool(raw_e.get("invalid_at")),
                                    str(raw_e.get("concept_label") or raw_e.get("summary") or ""),
                                    str(raw_e.get("epistemic_state") or ""),
                                    bool(raw_e.get("supersedes")),
                                )
                            )
            for is_invalid, raw_label, e_state, has_supersedes in edges_iter:
                if is_invalid:
                    continue
                label = _strip_machine_jargon(raw_label)
                if not label:
                    continue
                if e_state in {"misconception", "fragile", "decaying"}:
                    weak_candidates.append(label)
                elif e_state == "mastered":
                    if has_supersedes:
                        breakthrough_candidates.insert(0, label)
                    else:
                        breakthrough_candidates.append(label)
    except (OSError, ValueError):
        logger.debug("CoreMemoryCard temporal edge lookup skipped", exc_info=True)

    # Stable learner preferences (read L3 markdown directly with stdlib Path.read_text)
    try:
        for key in ("preferences", "profile"):
            l3_path = (
                mem_paths_mod.l3_file(key)
                if mem_paths_mod is not None
                else mem_root / "L3" / f"{key}.md"
            )
            if not l3_path.is_file():
                continue
            raw = l3_path.read_text(encoding="utf-8")
            if not raw:
                continue
            for text in _extract_l3_preference_lines(raw):
                if not known_names or not match_concepts(known_names, text):
                    pref = _strip_machine_jargon(clean_text(text))
                    if pref:
                        pace_candidates.append(pref)
    except (OSError, ValueError):
        logger.debug("CoreMemoryCard preference lookup skipped", exc_info=True)

    weak_spots = tuple(dict.fromkeys(w for w in weak_candidates if w))[:2]
    recent_breakthrough = next((b for b in breakthrough_candidates if b), "")
    pace_preference = next((p for p in pace_candidates if p), "")

    rendered_text = _render_core_card_text(
        weak_spots=weak_spots,
        recent_breakthrough=recent_breakthrough,
        pace_preference=pace_preference,
        max_chars=budget,
        zh=zh,
    )
    return CoreMemoryCard(
        schema_version=1,
        language=lang,
        subject_id=str(subject_id or ""),
        path_id=str(path_id or ""),
        weak_spots=weak_spots,
        recent_breakthrough=_clip_phrase(recent_breakthrough, 24),
        pace_preference=_clip_phrase(pace_preference, 24),
        rendered_text=rendered_text,
        char_count=len(rendered_text),
        token_estimate=_estimate_card_tokens(rendered_text),
        user_overridden=False,
        updated_at=datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
    )
