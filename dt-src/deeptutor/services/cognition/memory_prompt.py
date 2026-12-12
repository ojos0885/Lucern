"""The stable preferences prefix and the single evidence-scoped cognitive tail."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
from html import escape
import json
import logging
from pathlib import Path
import re
import sqlite3
from typing import Literal

from deeptutor.modules.catalog import module_enabled
from deeptutor.services.cognition.memory_claims import (
    MemoryScope,
    _DIRECTIVE as _DIRECTIVE_GUARD_RE,  # Re-export for the Wiki sanitizer.
    _names,
    allowed_sources,
    arbitrate,
    classify,
    clean_text,
    digest,
    document_entries,
    index_entry,
    match_concepts,
    teaching_preference,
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


def _authorized_scope(requested=None):
    if not module_enabled("memory"):
        return None
    active = MemoryScope.current()
    scope = requested or active
    if (scope.user, scope.workspace, scope.database) != (active.user, active.workspace, active.database):
        return None
    if active.allowed_materials is not None and (
        scope.allowed_materials is None or not scope.allowed_materials <= active.allowed_materials
    ):
        return None
    return scope if scope.allowed_materials is None or scope.allowed_materials else None


def _profile_candidates(conn, scope):
    """One row per authorized KC. Replayed events already account for their SQL edges."""
    from deeptutor.services.cognition.store import list_kc_snapshot
    from deeptutor.services.memory.temporal_cognition import _edge_stamp, _read_sql_edges

    if not conn.execute(
        """SELECT 1 FROM learner_kc_state WHERE user_id=? AND workspace_id=?
        UNION ALL SELECT 1 FROM cognitive_bitemporal_edges WHERE user_id=? AND workspace_id=? LIMIT 1""",
        (scope.user, scope.workspace, scope.user, scope.workspace),
    ).fetchone():
        return []
    states = list_kc_snapshot(
        conn, user_id=scope.user, workspace_id=scope.workspace,
        allowed_material_ids=scope.allowed_materials, strict_material_scope=True,
        limit=500, for_prompt=True,
    )
    by_id = {s["kc_id"]: s for s in states}
    # Fold narrative observations into the same KC before assigning any slot.
    # The SQL event projections above already exclude deleted and reversed data.
    for edge in _read_sql_edges(conn, scope, active_only=True):
        if edge.source_event_id or edge.needs_verification:
            continue
        if edge.evidence_ref.startswith(("micro_check:", "transfer:", "step_diag:")):
            continue
        if edge.epistemic_state == "mastered" and not edge.edge_id.startswith("tl_"):
            continue
        state = by_id.setdefault(edge.kc_id, {
            "kc_id": edge.kc_id, "display_name": edge.concept_label,
            "last_verified_at": None, "verified_attempts": 0,
        })
        state["observation"] = edge

    for state in by_id.values():
        edge = state.pop("observation", None)
        verified = state["last_verified_at"]
        tier = state.get("epistemic_tier")
        if edge:
            stamp = _edge_stamp(edge.valid_from)
            newer_success = edge.epistemic_state == "mastered" and stamp > (
                state.get("last_evidence_at") or 0
            )
            unresolved = edge.epistemic_state != "mastered" and (verified is None or stamp >= verified)
            if newer_success or unresolved:
                state["slot"] = "win" if newer_success else "weak"
                if newer_success:
                    state["last_verified_at"] = stamp
                state["epistemic_tier"] = edge.epistemic_state
                continue
        weak = (
            tier in {"misconception_active", "mastered_decaying", "learning", "provisional_mastered"}
            or state.get("fsrs_consecutive_lapses") or state.get("pending_confirmation")
            or state.get("closed_book_pending") or state.get("lapse_review_status") == "active"
            or state.get("override_state") == "pinned_weak" or state.get("m_live", 1) < 0.72
        )
        win = tier == "mastered_fresh" and verified is not None
        state["slot"] = "weak" if weak else "win" if win else ""
    return list(by_id.values())


def _profile_preferences(conn, scope, slots, *, style_only=True):
    from deeptutor.services.memory import paths
    from deeptutor.services.memory.document import parse

    names = None
    for key in ("preferences", "profile"):
        if key not in slots:
            continue
        path = paths.l3_file(key)
        if not path.is_file() or path.with_suffix(".pending.json").exists():
            continue
        raw = path.read_text(encoding="utf8")
        if raw.startswith("---"):
            _, sep, raw = raw[3:].partition("\n---")
            if not sep:
                continue
        provenance = {e.id: e.refs for e in parse(raw).all_entries()}
        for entry_id, text in document_entries(raw):
            if not teaching_preference(text):
                # The older general reader also accepts short scalar profile
                # values. It must not interpret arbitrary sentences as style.
                if style_only or not re.fullmatch(r"[a-zA-Z0-9_()-]{1,32}", text):
                    continue
            if not allowed_sources(scope, provenance.get(entry_id, [])):
                continue
            if names is None:
                names = _names(conn, scope)
            concepts = match_concepts(names, text)
            claim_id = digest(json.dumps([scope.user, "*", "L3", key, entry_id], ensure_ascii=False))
            if arbitrate(
                conn, scope, claim_id, text, concepts, {}, layer="L3", key=key,
                entry_id=entry_id, read_only_preference=True,
            ):
                yield clean_text(text)


def _untrusted(text, budget, *, measure=len, tag="profile"):
    """Budget the final escaped data including both trusted delimiters."""
    if not text:
        return ""
    opening, closing = f'<{tag} untrusted_data="true">', f'</{tag}>'

    def render(n):
        return opening + escape(text[:n]) + ("…" if n < len(text) else "") + closing

    if measure(render(len(text))) <= budget:
        return render(len(text))
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if measure(render(mid)) <= budget:
            lo = mid
        else:
            hi = mid - 1
    return render(lo) if lo else ""


def stable_preferences(store, slots, mission=""):
    scope = _authorized_scope()
    if scope is None:
        return ""
    with scope.connect() as conn:
        values = list(_profile_preferences(conn, scope, slots, style_only=False))
    if mission and scope.allowed_materials is None:
        for part in mission.splitlines():
            if classify(part, "journal", "mission").status == "valid":
                values.append(clean_text(part))
    return _untrusted("\n" + "\n".join(values) + "\n", 340, measure=tokens,
                      tag="learner_preferences") if values else ""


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

        from deeptutor.services.memory.document import parse

        provenance = {e.id: e.refs for e in parse(raw).all_entries()}
        for entry_id, text in document_entries(raw):
            sources = provenance.get(entry_id, [])
            if not allowed_sources(scope, sources):
                continue
            if key in {"preferences", "profile"} and not teaching_preference(text):
                continue
            if classify(text, "L3", key).status != "valid":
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
    scope = _authorized_scope(scope)
    if scope is None:
        return ""
    from deeptutor.tarn_core.cognition import (
        _collect_book_symbols,
        _collect_epistemic_margin_notes,
        _collect_paper_cognition,
    )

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
            data = clean_text(" / ".join(str(s) for s in items if s))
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
        states = _profile_candidates(conn, scope)
        preferences = list(_profile_preferences(conn, scope, ("preferences", "profile")))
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
    descriptions = []
    if show_kcs:
        for s in sorted(states, key=lambda s: (s.get("m_live", 0), s["kc_id"]))[:4]:
            tier = "provisional" if s.get("pending_confirmation") else s["epistemic_tier"]
            description = f"{s['display_name']} ({tier})"
            if "m_live" in s:
                description += (
                    f" M={s['m_live']:.2f}, R={s['retrievability']:.2f},"
                    f" BKT={s['bkt_p_known']:.2f}, S={s['fsrs_stability_days']:.1f}d"
                )
            descriptions.append(description)
    add("误区与突破" if zh else "Patterns and breakthroughs:", descriptions, 160)
    add("节奏" if zh else "Pace:", preferences[:1], 55)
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
    return _untrusted("\n".join(s for s in sections if s), 350, measure=tokens)


def requested_memory(store, refs):
    if not refs or not module_enabled("memory"):
        return ""
    prefix = stable_preferences(store, refs)
    if not {"preferences", "profile", "recent", "scope", "summary"}.intersection(refs):
        return prefix
    scope = _authorized_scope()
    if scope is None:
        return ""
    with scope.connect() as conn:
        projections = _profile_candidates(conn, scope)
        values = _authorized_memory(scope, conn, {row["kc_id"]: row for row in projections}, refs)
    return "\n".join(part for part in (prefix, _untrusted(" / ".join(values), 85, measure=tokens)) if part)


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

    return _untrusted(_strip_machine_jargon(rendered), max_chars)


def _fast_m_live(row, now, weights=None):
    from deeptutor.services.cognition.store import retention_and_mastery

    return retention_and_mastery(row, now, weights)[1]


def compile_core_memory_card(
    scope: MemoryScope | None = None,
    *,
    subject_id: str = "",
    path_id: str = "",
    max_chars: int = 120,
    language: str = "zh",
    read_only: bool = False,
    expected_database: Path | None = None,
) -> CoreMemoryCard:
    """Render the same authorized observations as the full profile, without an LLM."""
    lang: Literal["zh", "en"] = "zh" if str(language or "zh").lower().startswith("zh") else "en"
    zh = lang == "zh"
    budget = max(1, int(max_chars))
    resolved_scope = _authorized_scope(scope)
    if resolved_scope is None or (
        expected_database is not None and expected_database.resolve() != resolved_scope.database
    ):
        return CoreMemoryCard(language=lang)
    if read_only and not resolved_scope.database.is_file():
        return CoreMemoryCard(language=lang)

    try:
        connect = resolved_scope.connect_readonly if read_only else resolved_scope.connect
        with connect() as conn:
            states = _profile_candidates(conn, resolved_scope)
            preferred = {
                r[0] for r in conn.execute(
                    """SELECT kc_id FROM kc_objective_links WHERE user_id=? AND workspace_id=? AND path_id=?
                    UNION SELECT kc_id FROM cognitive_kcs WHERE user_id=? AND workspace_id=?
                    AND domain_tag=? AND domain_tag!='' AND status='active' AND deleted_at IS NULL""",
                    (resolved_scope.user, resolved_scope.workspace, path_id,
                     resolved_scope.user, resolved_scope.workspace, subject_id),
                )
            } if path_id or subject_id else set()
            pace_preference = next(_profile_preferences(
                conn, resolved_scope, ("preferences", "profile")
            ), "")
    except (OSError, sqlite3.Error, ValueError):
        logger.debug("Core memory selection failed closed", exc_info=True)
        return CoreMemoryCard(language=lang)

    def priority(s):
        return (s["kc_id"] not in preferred, s.get("m_live", 0),
                -s.get("fsrs_consecutive_lapses", 0), s["kc_id"])

    def label(s):
        return _strip_machine_jargon(clean_text(s["display_name"]))

    weak = dict.fromkeys(label(s) for s in sorted(states, key=priority) if s["slot"] == "weak" and label(s))
    weak_spots = tuple(weak)[:2]
    wins = sorted(
        (s for s in states if s["slot"] == "win"),
        key=lambda s: (s["kc_id"] not in preferred, -(s["last_verified_at"] or 0), s["kc_id"]),
    )
    recent_breakthrough = next((label(s) for s in wins if label(s) and label(s) not in weak), "")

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
