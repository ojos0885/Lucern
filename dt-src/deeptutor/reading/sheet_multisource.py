"""Multi-source authority fusion for Knowledge Sheet Engine.

Authority hierarchy (strictly enforced):
    textbook (1.0) > past_exam (0.9) > slides (0.8) > mistakes (0.75) > notes (0.6)

Rules:
- Every material ID (primary + extra_sources) is ACL-checked via
  ``assert_learning_material`` BEFORE reading files, annotations, or SQLite rows.
- SQLite mistake retrieval respects ``assigned_reading_material_ids()`` (fail-closed)
  and ``notebook_entry_material_sql()``.
- Higher-authority fields (textbook titles, core formulas) are never overwritten by
  lower-authority sources (past_exam, slides, notes); mistakes priority-replace generic AI
  ``microExample`` blocks (where ``fromMistakeEntryId`` is absent/None).
"""

from __future__ import annotations

from collections import Counter
import hashlib
import logging
from pathlib import Path
import re
import sqlite3
from typing import Any, Mapping, Sequence

from deeptutor.services.path_service import get_path_service
from deeptutor.multi_user.learning_access import (
    assigned_reading_material_ids,
    assert_learning_material,
    notebook_entry_acl_sql,
    notebook_entry_material_sql,
)
from deeptutor.reading.concept_map import _extract_entry_locator, _notebook_scope_sql
from deeptutor.reading.store import ReadingStore
from deeptutor.services.storage.sqlite_conn import open_sqlite

logger = logging.getLogger(__name__)

AUTHORITY_WEIGHTS: dict[str, float] = {
    "textbook": 1.0,
    "past_exam": 0.9,
    "slides": 0.8,
    "mistakes": 0.75,
    "notes": 0.6,
}

_VALID_EXAM_TAGS: frozenset[str] = frozenset(
    {"high_freq", "classroom_emphasis", "pitfall", "critical_boundary", "multi_process"}
)

_SLIDE_EMPHASIS_RE = re.compile(
    r"(重点|考点|必考|高频|注意|推论|结论|易错|关键|highlight|important|exam|corollary|theorem|key\b|note\b)",
    re.IGNORECASE,
)
_SLIDE_HIGH_FREQ_RE = re.compile(
    r"(高频|必考|常考|考点|压轴|high[\s_-]?freq|frequent|exam)",
    re.IGNORECASE,
)
_TOKEN_RE = re.compile(r"[A-Za-z0-9_]{2,}|[\u4e00-\u9fff]{2,}")
_SHA_HEX_RE = re.compile(r"^[0-9a-f]{16,64}$")


def _safe_sha256(seed: str, raw_hash: str = "") -> str:
    candidate = str(raw_hash or "").strip().lower()
    if _SHA_HEX_RE.fullmatch(candidate):
        return candidate
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:16]


def _extract_tokens(text: str) -> set[str]:
    raw = str(text or "").strip()
    if not raw:
        return set()
    tokens: set[str] = set()
    for m in _TOKEN_RE.findall(raw):
        low = m.lower()
        tokens.add(low)
        # Add CJK bigrams for longer Chinese phrases so partial matches succeed cleanly
        if re.fullmatch(r"[\u4e00-\u9fff]+", low) and len(low) > 2:
            for i in range(len(low) - 1):
                tokens.add(low[i : i + 2])
    return tokens


def _node_search_corpus(node: Mapping[str, Any]) -> tuple[str, set[str], list[int]]:
    parts: list[str] = [
        str(node.get("title") or ""),
        str(node.get("subtitle") or ""),
    ]
    slots = node.get("slots") if isinstance(node.get("slots"), Mapping) else {}
    for sk in ("features", "laws", "corollaries", "specialCases", "applications"):
        vals = slots.get(sk)
        if isinstance(vals, list):
            parts.extend(str(v) for v in vals if v)
    for f in node.get("formulas") or ():
        if isinstance(f, Mapping) and f.get("latex"):
            parts.append(str(f["latex"]))
    locs: list[int] = []
    for a in node.get("sourceAnchors") or ():
        if isinstance(a, Mapping):
            loc = a.get("locator")
            if isinstance(loc, int) and not isinstance(loc, bool) and loc >= 1:
                locs.append(loc)
    combined = " ".join(p for p in parts if p)
    return combined, _extract_tokens(combined), locs


def _collect_non_root_nodes(deck: Mapping[str, Any]) -> list[dict[str, Any]]:
    nodes: list[dict[str, Any]] = []
    for page in deck.get("pages") or ():
        if not isinstance(page, Mapping):
            continue
        for node in page.get("nodes") or ():
            if isinstance(node, dict) and node.get("tier") != "root":
                nodes.append(node)
    return nodes


def _score_text_to_node(
    query_text: str,
    query_loc: int | None,
    node_title: str,
    node_corpus: str,
    node_tokens: set[str],
    node_locs: Sequence[int],
    *,
    same_material: bool = True,
    kp_hint: str = "",
) -> float:
    q_low = str(query_text or "").strip().lower()
    t_low = str(node_title or "").strip().lower()
    score = 0.0

    if kp_hint:
        kh = kp_hint.strip().lower()
        if kh and t_low and (kh in t_low or t_low in kh):
            score += 3.0
        elif kh and kh in node_corpus.lower():
            score += 2.0

    if t_low and len(t_low) >= 2 and t_low in q_low:
        score += 2.5

    q_tokens = _extract_tokens(query_text)
    if q_tokens and node_tokens:
        overlap = len(q_tokens & node_tokens)
        if overlap > 0:
            score += min(3.0, overlap * 0.65)

    if same_material and query_loc is not None and node_locs:
        min_dist = min(abs(query_loc - nl) for nl in node_locs)
        if min_dist == 0:
            score += 1.4
        elif min_dist <= 2:
            score += 0.7

    return score


def _append_anchor(
    node: dict[str, Any],
    anchor: dict[str, Any],
) -> None:
    anchors = node.setdefault("sourceAnchors", [])
    if not isinstance(anchors, list):
        anchors = []
        node["sourceAnchors"] = anchors
    if len(anchors) >= 8:
        return
    key = (
        str(anchor.get("materialId") or ""),
        anchor.get("locator"),
        str(anchor.get("groundingType") or ""),
    )
    for existing in anchors:
        if (
            isinstance(existing, Mapping)
            and str(existing.get("materialId") or "") == key[0]
            and existing.get("locator") == key[1]
            and str(existing.get("groundingType") or "") == key[2]
            and existing.get("bboxNorm") == anchor.get("bboxNorm")
        ):
            return
    anchors.append(anchor)


def _scoped_annotations(store: ReadingStore, mid: str) -> list[Any]:
    # An injected store may outlive its request context. Never trust the material ID alone.
    if store.root.resolve() != get_path_service().get_workspace_feature_dir("reading").resolve():
        return []
    assert_learning_material(mid)
    return list(store.annotations(mid))


def _fetch_sqlite_mistakes(
    db_path: Path | None,
    target_material_ids: Sequence[str],
) -> list[dict[str, Any]]:
    """Query mistake entries from SQLite with fail-closed material ACL."""
    if not db_path or not db_path.exists() or not target_material_ids:
        return []

    if db_path.resolve() != get_path_service().get_chat_history_db().resolve():
        return []
    assigned = assigned_reading_material_ids()
    allowed_targets = [
        mid
        for mid in target_material_ids
        if assigned is None or mid in assigned
    ]
    if not allowed_targets:
        return []

    rows_out: list[dict[str, Any]] = []
    try:
        with open_sqlite(db_path, timeout=5) as conn:
            conn.row_factory = sqlite3.Row
            has_ne = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
            ).fetchone()
            if not has_ne:
                return []

            ne_cols = {r[1] for r in conn.execute("PRAGMA table_info(notebook_entries)").fetchall()}
            has_prs = bool(
                conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_review_state'"
                ).fetchone()
            )
            has_triage = bool(
                conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='mistake_triage_tags'"
                ).fetchone()
            )

            prs_cols: set[str] = set()
            if has_prs:
                prs_cols = {
                    r[1] for r in conn.execute("PRAGMA table_info(practice_review_state)").fetchall()
                }

            eff_mid_sql = notebook_entry_material_sql("n")
            acl_sql, acl_params = notebook_entry_acl_sql(assigned, alias="n", leading_and=True)
            scope_sql, scope_args = _notebook_scope_sql(ne_cols, "n")
            acl_sql += scope_sql
            acl_params = [*acl_params, *scope_args]
            sel_loc = (
                "n.page_locator"
                if "page_locator" in ne_cols
                else ("n.locator" if "locator" in ne_cols else "NULL")
            )
            sel_sec_title = "n.section_title" if "section_title" in ne_cols else "''"
            sel_sec_id = "n.section_id" if "section_id" in ne_cols else "''"
            sel_opts = "n.options_json" if "options_json" in ne_cols else "''"
            sel_origin = "n.origin_ref" if "origin_ref" in ne_cols else "''"
            sel_kp = "n.knowledge_point_id" if "knowledge_point_id" in ne_cols else "''"
            sel_q = "n.question" if "question" in ne_cols else "''"
            sel_ans = "n.correct_answer" if "correct_answer" in ne_cols else "''"
            sel_exp = "n.explanation" if "explanation" in ne_cols else "''"
            sel_is_corr = "COALESCE(n.is_correct, 1)" if "is_correct" in ne_cols else "1"

            if has_prs:
                sel_is_m = "COALESCE(prs.is_mistake, 0)" if "is_mistake" in prs_cols else "0"
                sel_lapses = "COALESCE(prs.lapses, 0)" if "lapses" in prs_cols else "0"
                sel_susp = "COALESCE(prs.suspended, 0)" if "suspended" in prs_cols else "0"
                join_prs = "LEFT JOIN practice_review_state prs ON prs.entry_id = n.id"
                mistake_pred = (
                    f"(({sel_is_m}) = 1 OR ({sel_is_corr}) = 0 OR ({sel_lapses}) > 0) "
                    f"AND ({sel_susp}) = 0"
                )
            else:
                join_prs = ""
                mistake_pred = f"({sel_is_corr}) = 0"

            if has_triage:
                sel_triage_kc = "COALESCE(mtt.kc_id, '')"
                sel_triage_note = "COALESCE(mtt.note_short, '')"
                join_triage = "LEFT JOIN mistake_triage_tags mtt ON mtt.entry_id = n.id"
            else:
                sel_triage_kc = "''"
                sel_triage_note = "''"
                join_triage = ""

            ph = ",".join("?" for _ in allowed_targets)
            sql = f"""
                SELECT n.id AS entry_id,
                       ({eff_mid_sql}) AS eff_material_id,
                       {sel_loc} AS raw_loc,
                       {sel_sec_title} AS section_title,
                       {sel_sec_id} AS section_id,
                       {sel_opts} AS options_json,
                       {sel_origin} AS origin_ref,
                       {sel_kp} AS knowledge_point_id,
                       {sel_q} AS question,
                       {sel_ans} AS correct_answer,
                       {sel_exp} AS explanation,
                       {sel_triage_kc} AS triage_kc_id,
                       {sel_triage_note} AS triage_note
                FROM notebook_entries n
                {join_prs}
                {join_triage}
                WHERE ({eff_mid_sql}) IN ({ph})
                  AND {mistake_pred}
                  {acl_sql}
                ORDER BY n.id DESC
                LIMIT 100
            """
            params = [*allowed_targets, *acl_params]
            for r in conn.execute(sql, params).fetchall():
                eid = int(r["entry_id"])
                if eid < 1:
                    continue
                loc = _extract_entry_locator(
                    r["raw_loc"],
                    r["section_title"],
                    r["section_id"],
                    r["options_json"],
                    r["origin_ref"],
                )
                rows_out.append(
                    {
                        "entry_id": eid,
                        "material_id": str(r["eff_material_id"] or allowed_targets[0]),
                        "locator": loc,
                        "section_title": str(r["section_title"] or ""),
                        "knowledge_point_id": str(r["knowledge_point_id"] or r["triage_kc_id"] or ""),
                        "question": str(r["question"] or "").strip(),
                        "correct_answer": str(r["correct_answer"] or "").strip(),
                        "explanation": str(r["explanation"] or "").strip(),
                        "triage_note": str(r["triage_note"] or "").strip(),
                    }
                )
    except Exception:  # noqa: BLE001
        logger.warning("Failed to retrieve mistakes for %s", target_material_ids, exc_info=True)
    return rows_out


def _build_mistake_micro_example(
    entry: Mapping[str, Any],
    *,
    language: str,
) -> dict[str, Any]:
    is_en = str(language or "").lower().startswith("en")
    title = "Mistake Drill" if is_en else "错题精炼"
    stem = str(entry.get("question") or entry.get("section_title") or "经典易错题").strip()[:480]
    if not stem:
        stem = "经典易错题"

    steps: list[str] = []
    ans = str(entry.get("correct_answer") or "").strip()
    exp = str(entry.get("explanation") or "").strip()
    note = str(entry.get("triage_note") or "").strip()

    if exp:
        for seg in re.split(r"[\n;；]+", exp):
            cleaned = seg.strip()
            if cleaned and len(steps) < 5:
                steps.append(cleaned[:320])
    if ans and len(steps) < 6:
        prefix = "Answer: " if is_en else "参考答案："
        ans_line = f"{prefix}{ans}"[:320]
        if ans_line not in steps:
            steps.append(ans_line)
    if note and len(steps) < 6:
        steps.append(note[:320])
    if not steps:
        steps = ["Review the governing conditions and solve step by step." if is_en else "核对核心适用条件并分步求解"]

    ex_obj: dict[str, Any] = {
        "title": title[:96],
        "stem": stem,
        "solutionSteps": steps[:6],
        "sympyVerified": "not_applicable",
        "fromMistakeEntryId": int(entry["entry_id"]),
    }
    if ans and ("=" in ans or "$" in ans) and len(ans) <= 240:
        ex_obj["keyResultLatex"] = ans.strip("$").strip()[:240]
    return ex_obj


def _extract_slide_highlights(unit_text: str) -> list[tuple[str, bool]]:
    """Return list of ``(line_text, is_high_freq)`` emphasized lines from a slide unit."""
    results: list[tuple[str, bool]] = []
    for raw_ln in str(unit_text or "").splitlines():
        ln = re.sub(r"^[#*\-•\s]+", "", raw_ln).strip()
        if len(ln) < 3:
            continue
        is_heading = raw_ln.lstrip().startswith("#")
        is_emph = bool(_SLIDE_EMPHASIS_RE.search(ln))
        is_hf = bool(_SLIDE_HIGH_FREQ_RE.search(ln))
        if is_heading or is_emph or is_hf or ("=" in ln and len(ln) <= 120):
            results.append((ln[:320], is_hf))
    return results


def fuse_course_past_exam_weights(
    store: ReadingStore,
    primary_material_id: str,
    deck: dict[str, Any],
    *,
    course_id: str | None = None,
    courses: Any | None = None,
    language: str = "zh",
    node_index: list[tuple[dict[str, Any], str, set[str], list[int]]] | None = None,
    sources_out: list[dict[str, Any]] | None = None,
    seen_source_keys: set[tuple[str, str]] | None = None,
) -> int:
    """Fuse ``course_study`` past-exam chapter score weights (authority 0.9) into Knowledge Sheet nodes.

    Strictly fail-closed: respects reading surface ACL, material ACLs, and course_study
    strict/independent locks. Never overwrites textbook titles, core formulas, or bound mistakes.
    Returns the number of Knowledge Sheet nodes enriched with past-exam weight cues.
    """
    from deeptutor.multi_user.learning_access import assert_learning_surface
    from deeptutor.services.course_study.papers import study_papers
    from deeptutor.services.course_study.store import StudyError, StudyStore, is_locked
    from deeptutor.services.courses import CourseNotFoundError, get_course_service

    assert_learning_material(primary_material_id)
    primary_mid = store._validate_id(primary_material_id)
    assert_learning_material(primary_mid)

    if node_index is None:
        nodes = _collect_non_root_nodes(deck)
        if not nodes:
            return 0
        node_index = [(n, *(_node_search_corpus(n))) for n in nodes]
    if not node_index:
        return 0

    try:
        assert_learning_surface("reading")
        if is_locked():
            return 0
        course_svc = courses if courses is not None else get_course_service()
        if course_id:
            try:
                candidate_courses = [course_svc.get(course_id)]
            except CourseNotFoundError:
                return 0
        else:
            candidate_courses = [
                c
                for c in course_svc.list_courses()
                if getattr(c, "status", "active") != "archived"
            ]
    except Exception:
        return 0

    is_en = str(language or "").lower().startswith("en")
    study_lang = "en" if is_en else "zh"
    enriched_node_ids: set[str] = set()
    active_sources = sources_out if sources_out is not None else list(deck.get("sources") or [])
    active_seen = (
        seen_source_keys
        if seen_source_keys is not None
        else {
            (str(s.get("materialId") or ""), str(s.get("role") or ""))
            for s in active_sources
            if isinstance(s, Mapping)
        }
    )

    for course in candidate_courses:
        try:
            cstore = StudyStore(course.id, courses=course_svc, reader=store)
            with cstore.transaction() as records:
                _, settings = records.settings()
                linked_mids = {m.material_id for m in settings.materials}
                res_mids = {
                    r.ref_id
                    for r in getattr(course, "resources", ()) or ()
                    if getattr(r, "ref_id", "")
                }
                if not course_id and primary_mid not in linked_mids and primary_mid not in res_mids:
                    continue
                paper_idx = study_papers(
                    cstore, records, language=study_lang, include_playbook=True
                )
        except (StudyError, PermissionError):
            continue
        except Exception:
            continue

        if not paper_idx.chapter_weights:
            continue

        paper_meta_by_mid = {
            p.material_id: p
            for p in paper_idx.papers
            if p.available and p.role == "paper" and p.version
        }
        matched_paper_mids: set[str] = set()

        for cw in paper_idx.chapter_weights:
            if cw.question_count <= 0:
                continue
            query_parts = [cw.label]
            for mq in cw.mother_questions[:4]:
                if mq.method:
                    query_parts.append(mq.method)
                if mq.prompt_excerpt:
                    query_parts.append(mq.prompt_excerpt)
            query_text = " ".join(p for p in query_parts if p)

            # Match all relevant nodes above threshold (at least top match if >= 0.65)
            scored_nodes: list[tuple[float, dict[str, Any]]] = []
            for node, corpus, n_tokens, n_locs in node_index:
                sc = _score_text_to_node(
                    query_text,
                    None,
                    str(node.get("title") or ""),
                    corpus,
                    n_tokens,
                    n_locs,
                    same_material=False,
                    kp_hint=cw.label,
                )
                if sc >= 0.65:
                    scored_nodes.append((sc, node))
            if not scored_nodes:
                continue
            scored_nodes.sort(key=lambda pair: pair[0], reverse=True)

            is_high_freq = (
                cw.priority == "high"
                or cw.mark_share >= 0.20
                or cw.paper_occurrences >= 2
                or cw.question_count >= 2
            )
            pct = int(round(cw.mark_share * 100))
            occ = max(1, int(cw.paper_occurrences or 1))
            if cw.total_marks > 0:
                marks_str = (
                    f", {cw.total_marks:g} pts" if is_en else f"·累计 {cw.total_marks:g} 分"
                )
            else:
                marks_str = ""
            if is_en:
                badge_line = (
                    f"Past-Exam Weight ({cw.label}): {pct}% share across {occ} paper(s) "
                    f"({cw.question_count} Qs{marks_str})"
                )[:320]
            else:
                badge_line = (
                    f"真题考情（{cw.label}）：近 {occ} 套真题分值占比 {pct}%（共 {cw.question_count} 题{marks_str}）"
                )[:320]

            top_mq = cw.mother_questions[0] if cw.mother_questions else None
            for _, target_node in scored_nodes[:3]:
                enriched_node_ids.add(str(target_node.get("id") or id(target_node)))
                if is_high_freq:
                    tags = list(target_node.get("examTags") or [])
                    if "high_freq" not in tags and len(tags) < 6:
                        tags.append("high_freq")
                    valid_tags = [t for t in tags if t in _VALID_EXAM_TAGS][:6]
                    if valid_tags:
                        target_node["examTags"] = valid_tags

                slots = target_node.setdefault("slots", {})
                corollaries = list(slots.get("corollaries") or [])
                if badge_line not in corollaries and len(corollaries) < 8:
                    corollaries.append(badge_line)
                if corollaries:
                    slots["corollaries"] = corollaries

                if top_mq is not None and top_mq.material_id in paper_meta_by_mid:
                    try:
                        assert_learning_material(top_mq.material_id)
                        matched_paper_mids.add(top_mq.material_id)
                        _append_anchor(
                            target_node,
                            {
                                "materialId": top_mq.material_id[:80],
                                "locator": int(top_mq.page) if top_mq.page >= 1 else None,
                                "quote": (top_mq.prompt_excerpt or top_mq.method or cw.label)[:160],
                                "groundingType": "verbatim_source",
                            },
                        )
                    except Exception:
                        pass

        # Register matched past-exam materials into deck["sources"] at authorityWeight=0.9
        for pmid in sorted(matched_paper_mids):
            if len(active_sources) >= 16:
                break
            if (pmid, "past_exam") in active_seen:
                continue
            try:
                assert_learning_material(pmid)
                pman = store.manifest(pmid)
            except Exception:
                continue
            active_seen.add((pmid, "past_exam"))
            active_sources.append(
                {
                    "materialId": pmid[:80],
                    "title": str(pman.title or pman.filename or pmid)[:160],
                    "role": "past_exam",
                    "authorityWeight": AUTHORITY_WEIGHTS["past_exam"],
                    "sourceSha256": _safe_sha256(pmid, getattr(pman, "source_hash", "")),
                    "unitCount": max(1, int(pman.unit_count or 1)),
                }
            )

    if sources_out is None:
        deck["sources"] = active_sources[:16]
    return len(enriched_node_ids)


def fuse_multisource_deck(
    store: ReadingStore,
    primary_material_id: str,
    deck: dict[str, Any],
    *,
    db_path: Path | None = None,
    extra_sources: Sequence[Mapping[str, Any]] = (),
    language: str = "zh",
    course_id: str | None = None,
    courses: Any | None = None,
) -> dict[str, Any]:
    """Fuse textbook (1.0) > past_exam (0.9) > slides (0.8) > mistakes (0.75) > notes (0.6) into *deck*.

    Runs ACL checks on primary + every extra_source BEFORE reading any data, populates
    ``deck["sources"]`` cleanly, and returns *deck*.
    """
    assert_learning_material(primary_material_id)
    primary_mid = store._validate_id(primary_material_id)
    assert_learning_material(primary_mid)
    primary_manifest = store.manifest(primary_mid)

    # 1. Validate & ACL-check all extra_sources upfront
    normalized_extras: list[tuple[str, str, Any]] = []
    for raw_src in extra_sources:
        if not isinstance(raw_src, Mapping):
            continue
        raw_mid = str(raw_src.get("material_id") or raw_src.get("materialId") or "").strip()
        if not raw_mid:
            continue
        assert_learning_material(raw_mid)
        src_mid = store._validate_id(raw_mid)
        role = str(raw_src.get("role") or "notes").strip().lower()
        if role not in AUTHORITY_WEIGHTS:
            role = "notes"
        src_manifest = store.manifest(src_mid)
        normalized_extras.append((src_mid, role, src_manifest))

    # Build authoritative deck["sources"] keeping primary textbook first
    sources_out: list[dict[str, Any]] = [
        {
            "materialId": primary_mid,
            "title": str(primary_manifest.title or primary_manifest.filename or primary_mid)[:160],
            "role": "textbook",
            "authorityWeight": AUTHORITY_WEIGHTS["textbook"],
            "sourceSha256": _safe_sha256(primary_mid, getattr(primary_manifest, "source_hash", "")),
            "unitCount": max(1, int(primary_manifest.unit_count or 1)),
        }
    ]
    seen_source_keys: set[tuple[str, str]] = {(primary_mid, "textbook")}

    for src_mid, role, src_manifest in normalized_extras:
        if len(sources_out) >= 16:
            break
        key = (src_mid, role)
        if key in seen_source_keys:
            continue
        seen_source_keys.add(key)
        sources_out.append(
            {
                "materialId": src_mid,
                "title": str(src_manifest.title or src_manifest.filename or src_mid)[:160],
                "role": role,
                "authorityWeight": AUTHORITY_WEIGHTS[role],
                "sourceSha256": _safe_sha256(src_mid, getattr(src_manifest, "source_hash", "")),
                "unitCount": max(1, int(src_manifest.unit_count or 1)),
            }
        )

    nodes = _collect_non_root_nodes(deck)
    if not nodes:
        deck["sources"] = sources_out[:16]
        return deck

    # Precompute node search index
    node_index: list[tuple[dict[str, Any], str, set[str], list[int]]] = [
        (n, *(_node_search_corpus(n))) for n in nodes
    ]

    # 2. Past-Exam Fusion (authorityWeight = 0.9) — explicit past_exam sources + linked course_study weights
    past_exam_sources = [(mid, m) for mid, role, m in normalized_extras if role == "past_exam"]
    for exam_mid, exam_manifest in past_exam_sources:
        u_count = max(1, int(exam_manifest.unit_count or 1))
        for loc in range(1, min(u_count, 120) + 1):
            try:
                txt = store.unit_text(exam_mid, loc)
            except Exception:
                txt = ""
            if not txt.strip():
                continue
            highlights = _extract_slide_highlights(txt)
            best_node: dict[str, Any] | None = None
            best_score = 0.0
            for node, corpus, n_tokens, n_locs in node_index:
                sc = _score_text_to_node(
                    txt,
                    loc,
                    str(node.get("title") or ""),
                    corpus,
                    n_tokens,
                    n_locs,
                    same_material=False,
                )
                if sc > best_score:
                    best_score = sc
                    best_node = node
            if best_node is None or best_score < 1.0:
                continue
            tags = list(best_node.get("examTags") or [])
            if "high_freq" not in tags and len(tags) < 6:
                tags.append("high_freq")
            valid_tags = [t for t in tags if t in _VALID_EXAM_TAGS][:6]
            if valid_tags:
                best_node["examTags"] = valid_tags
            excerpt = (highlights[0][0] if highlights else txt.strip().splitlines()[0])[:160]
            _append_anchor(
                best_node,
                {
                    "materialId": exam_mid[:80],
                    "locator": loc,
                    "quote": excerpt,
                    "groundingType": "verbatim_source",
                    "matchScore": round(min(1.0, best_score / 4.0), 3),
                },
            )

    fuse_course_past_exam_weights(
        store,
        primary_mid,
        deck,
        course_id=course_id,
        courses=courses,
        language=language,
        node_index=node_index,
        sources_out=sources_out,
        seen_source_keys=seen_source_keys,
    )

    # 3. Slides Fusion (authorityWeight = 0.8) — never overwrite textbook title or formulas
    slides_sources = [(mid, m) for mid, role, m in normalized_extras if role == "slides"]
    for slides_mid, slides_manifest in slides_sources:
        u_count = max(1, int(slides_manifest.unit_count or 1))
        slide_units: list[tuple[int, str, list[tuple[str, bool]]]] = []
        term_slide_freq: Counter[str] = Counter()
        for loc in range(1, min(u_count, 200) + 1):
            try:
                txt = store.unit_text(slides_mid, loc)
            except Exception:
                txt = ""
            if not txt.strip():
                continue
            highlights = _extract_slide_highlights(txt)
            slide_units.append((loc, txt, highlights))
            for tok in _extract_tokens(txt):
                term_slide_freq[tok] += 1

        for loc, txt, highlights in slide_units:
            best_node: dict[str, Any] | None = None
            best_score = 0.0
            for node, corpus, n_tokens, n_locs in node_index:
                sc = _score_text_to_node(
                    txt,
                    loc,
                    str(node.get("title") or ""),
                    corpus,
                    n_tokens,
                    n_locs,
                    same_material=False,
                )
                if sc > best_score:
                    best_score = sc
                    best_node = node
            if best_node is None or best_score < 1.1:
                continue

            # Inject examTags: classroom_emphasis + high_freq
            tags = list(best_node.get("examTags") or [])
            if "classroom_emphasis" not in tags and len(tags) < 6:
                tags.append("classroom_emphasis")
            has_hf_marker = any(hf for _, hf in highlights) or any(
                term_slide_freq[t] >= 2 for t in _extract_tokens(str(best_node.get("title") or ""))
            )
            if has_hf_marker and "high_freq" not in tags and len(tags) < 6:
                tags.append("high_freq")
            valid_tags = [t for t in tags if t in _VALID_EXAM_TAGS][:6]
            if valid_tags:
                best_node["examTags"] = valid_tags

            # Append concise supplementary corollaries without overwriting textbook core fields
            if highlights:
                slots = best_node.setdefault("slots", {})
                corollaries = list(slots.get("corollaries") or [])
                for hl_txt, _ in highlights[:3]:
                    short_hl = hl_txt[:320]
                    if short_hl and short_hl not in corollaries and len(corollaries) < 8:
                        corollaries.append(short_hl)
                if corollaries:
                    slots["corollaries"] = corollaries

            excerpt = (highlights[0][0] if highlights else txt.strip().splitlines()[0])[:160]
            _append_anchor(
                best_node,
                {
                    "materialId": slides_mid,
                    "locator": loc,
                    "quote": excerpt,
                    "groundingType": "verbatim_source",
                    "matchScore": round(min(1.0, best_score / 4.0), 3),
                },
            )

    # 3. Mistakes Fusion (authorityWeight = 0.75) — priority-replace generic microExample
    mistake_mids: list[str] = [primary_mid]
    explicit_mistake_mids: set[str] = set()
    for mid, role, _ in normalized_extras:
        if role == "mistakes":
            explicit_mistake_mids.add(mid)
            if mid not in mistake_mids:
                mistake_mids.append(mid)

    source_sizes = {primary_mid: int(primary_manifest.unit_count)}
    source_sizes.update({mid: int(manifest.unit_count) for mid, _, manifest in normalized_extras})
    mistake_rows = _fetch_sqlite_mistakes(db_path, mistake_mids)
    matched_mistakes_count = 0
    matched_without_explicit_source = False

    for entry in mistake_rows:
        query_text = " ".join(
            p
            for p in (
                entry["knowledge_point_id"],
                entry["section_title"],
                entry["question"],
                entry["triage_note"],
            )
            if p
        )
        m_mid = entry["material_id"]
        m_loc = int(entry["locator"] or 0)
        if not 1 <= m_loc <= source_sizes.get(m_mid, 0):
            continue
        best_node = None
        best_score = 0.0
        for node, corpus, n_tokens, n_locs in node_index:
            sc = _score_text_to_node(
                query_text,
                m_loc,
                str(node.get("title") or ""),
                corpus,
                n_tokens,
                n_locs,
                same_material=(m_mid == primary_mid),
                kp_hint=entry["knowledge_point_id"] or entry["section_title"],
            )
            if sc > best_score:
                best_score = sc
                best_node = node

        if best_node is None or best_score < 1.25:
            continue

        matched_mistakes_count += 1
        if m_mid not in explicit_mistake_mids:
            matched_without_explicit_source = True

        eid = int(entry["entry_id"])
        pinned = list(best_node.get("pinnedMistakeIds") or [])
        if eid not in pinned and len(pinned) < 10:
            pinned.append(eid)
        best_node["pinnedMistakeIds"] = pinned

        existing_ex = best_node.get("microExample")
        if not isinstance(existing_ex, Mapping) or existing_ex.get("fromMistakeEntryId") is None:
            best_node["microExample"] = _build_mistake_micro_example(entry, language=language)

        _append_anchor(
            best_node,
            {
                "materialId": m_mid[:80],
                "locator": m_loc if m_loc >= 1 else None,
                "quote": (entry["question"] or entry["section_title"] or "错题记录")[:160],
                "groundingType": "mistake_record",
            },
        )

    if matched_without_explicit_source and len(sources_out) < 16:
        syn_mistake_mid = f"mistakes:{primary_mid}"[:80]
        if (syn_mistake_mid, "mistakes") not in seen_source_keys:
            seen_source_keys.add((syn_mistake_mid, "mistakes"))
            sources_out.append(
                {
                    "materialId": syn_mistake_mid,
                    "title": "错题本关联" if not str(language).lower().startswith("en") else "Linked Mistakes",
                    "role": "mistakes",
                    "authorityWeight": AUTHORITY_WEIGHTS["mistakes"],
                    "sourceSha256": _safe_sha256(syn_mistake_mid),
                    "unitCount": max(1, matched_mistakes_count),
                }
            )

    # 4. Notes Anchoring (authorityWeight = 0.6) — annotations & notes materials
    notes_targets: list[tuple[str, int, bool]] = []
    for mid, role, m_manifest in normalized_extras:
        if role == "notes":
            notes_targets.append((mid, max(1, int(m_manifest.unit_count or 1)), True))
    # Also attach primary material's own user annotations as user_note anchors
    if all(mid != primary_mid for mid, _, _ in notes_targets):
        notes_targets.append((primary_mid, max(1, int(primary_manifest.unit_count or 1)), False))

    for notes_mid, n_unit_count, read_units in notes_targets:
        note_chunks: list[tuple[int | None, str]] = []
        try:
            for ann in _scoped_annotations(store, notes_mid):
                body = (str(ann.note or "").strip() or str(ann.quote or "").strip())
                if body and isinstance(ann.locator, int) and 1 <= ann.locator <= n_unit_count:
                    note_chunks.append((ann.locator, body))
        except Exception:
            pass

        if read_units:
            for loc in range(1, min(n_unit_count, 100) + 1):
                try:
                    txt = store.unit_text(notes_mid, loc).strip()
                except Exception:
                    txt = ""
                if txt:
                    note_chunks.append((loc, txt))

        for loc, note_txt in note_chunks:
            best_node = None
            best_score = 0.0
            for node, corpus, n_tokens, n_locs in node_index:
                sc = _score_text_to_node(
                    note_txt,
                    loc,
                    str(node.get("title") or ""),
                    corpus,
                    n_tokens,
                    n_locs,
                    same_material=(notes_mid == primary_mid),
                )
                if sc > best_score:
                    best_score = sc
                    best_node = node
            if best_node is None or best_score < 1.1:
                continue

            _append_anchor(
                best_node,
                {
                    "materialId": notes_mid[:80],
                    "locator": loc if (isinstance(loc, int) and loc >= 1) else None,
                    "quote": note_txt[:160],
                    "groundingType": "user_note",
                },
            )
            concise_insight = note_txt.splitlines()[0].strip()[:320]
            if concise_insight:
                slots = best_node.setdefault("slots", {})
                special_cases = list(slots.get("specialCases") or [])
                if concise_insight not in special_cases and len(special_cases) < 6:
                    special_cases.append(concise_insight)
                if special_cases:
                    slots["specialCases"] = special_cases

    deck["sources"] = sources_out[:16]
    return deck
