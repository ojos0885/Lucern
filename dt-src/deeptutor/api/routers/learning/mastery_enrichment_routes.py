"""Mastery enrichment, international catalog, and whiteboard audio endpoints (Lucern v1.0.1)."""

from __future__ import annotations

import asyncio
from pathlib import Path
import re
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, JSONResponse

from deeptutor.api.contracts.responses import mastery as mastery_responses
from deeptutor.learning.atlas import offline_tutor_store
from deeptutor.learning.atlas.loader import get_atlas_registry
from deeptutor.learning.whiteboard_compiler import compile_international_whiteboard_deck
from deeptutor.services.asset_path_resolver import resolve_asset_path
from deeptutor.services.voice import local_packs

router = APIRouter()

_KC_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,160}$")
_SAFE_SUBJECT_RE = re.compile(r"^[a-z0-9_]{2,32}$")
_SAFE_AUDIO_FILENAME_RE = re.compile(r"^[A-Za-z0-9_.-]+\.opus$")
_ALLOWED_AUDIO_SUBJECTS = frozenset(
    {
        "h_bio",
        "h_chem",
        "h_math",
        "h_phys",
        "j_chem",
        "j_math",
        "j_phys",
        "u_calc",
        "u_linalg",
        "u_prob",
        "intl_en",
        "intl",
    }
)
_AUDIO_PACK_ID = "whiteboard-audio-1212"
_AUDIO_FORGE_REL = "s2e_multimodal_v3_and_classroom/whiteboard_audio_1212"
_AUDIO_INSTALL_REL = "model_cache/whiteboard_audio/v1"


def _project_source_slices(raw_slices: list[dict[str, Any]]) -> list[mastery_responses.SourceSliceRefView]:
    out: list[mastery_responses.SourceSliceRefView] = []
    for item in raw_slices:
        if not isinstance(item, dict):
            continue
        conf = item.get("confidence")
        if conf is not None and not isinstance(conf, (str, float, int)):
            conf = str(conf)
        out.append(
            mastery_responses.SourceSliceRefView(
                sub_kc_id=str(item.get("sub_kc_id") or item.get("kc_id") or ""),
                book_id=str(item.get("book_id") or ""),
                book_title=str(item.get("book_title") or ""),
                page_num=int(item.get("page_num") or 1),
                chunk_id=str(item.get("chunk_id") or ""),
                confidence=conf,
            )
        )
    return out


def _project_kaoyan_bundle(
    kp_id: str,
    enr: dict[str, Any],
) -> mastery_responses.KaoyanBilingualBundle:
    traps: list[mastery_responses.KaoyanTrapItem] = []
    for t in enr.get("traps") or ():
        if not isinstance(t, dict):
            continue
        distractors = [
            mastery_responses.KaoyanDistractorItem(
                expr=str(d.get("expr") or ""),
                misconception_code=str(d.get("misconception_code") or ""),
                trap_diagnosis_zh=str(d.get("trap_diagnosis_zh") or ""),
            )
            for d in (t.get("distractors") or ())
            if isinstance(d, dict)
        ]
        traps.append(
            mastery_responses.KaoyanTrapItem(
                item_id=str(t.get("item_id") or ""),
                sub_kc_id=str(t.get("sub_kc_id") or kp_id),
                subject_id=str(t.get("subject_id") or ""),
                unit_id=str(t.get("unit_id") or ""),
                name_zh=str(t.get("name_zh") or ""),
                kaoyan_tracks=[str(x) for x in (t.get("kaoyan_tracks") or ())],
                stem_zh=str(t.get("stem_zh") or ""),
                answer_expr=str(t.get("answer_expr") or ""),
                distractors=distractors,
                socratic_hint_zh=str(t.get("socratic_hint_zh") or ""),
                solution_zh=str(t.get("solution_zh") or ""),
                trap_takeaway_zh=str(t.get("trap_takeaway_zh") or ""),
            )
        )

    step0_trees: list[mastery_responses.KaoyanStep0TreeItem] = []
    for st in enr.get("step0_trees") or ():
        if not isinstance(st, dict):
            continue
        branches = [
            mastery_responses.KaoyanStep0BranchItem(
                route_name_zh=str(b.get("route_name_zh") or ""),
                trigger_condition_zh=str(b.get("trigger_condition_zh") or ""),
                is_optimal=bool(b.get("is_optimal", False)),
                outcome_zh=str(b.get("outcome_zh") or ""),
            )
            for b in (st.get("decision_branches") or ())
            if isinstance(b, dict)
        ]
        step0_trees.append(
            mastery_responses.KaoyanStep0TreeItem(
                item_id=str(st.get("item_id") or ""),
                sub_kc_id=str(st.get("sub_kc_id") or kp_id),
                subject_id=str(st.get("subject_id") or ""),
                unit_id=str(st.get("unit_id") or ""),
                name_zh=str(st.get("name_zh") or ""),
                routing_family_id=str(st.get("routing_family_id") or ""),
                kaoyan_tracks=[str(x) for x in (st.get("kaoyan_tracks") or ())],
                stem_zh=str(st.get("stem_zh") or ""),
                step0_visual_signal_zh=str(st.get("step0_visual_signal_zh") or ""),
                decision_branches=branches,
                chosen_route_zh=str(st.get("chosen_route_zh") or ""),
                primary_misconception_code=str(st.get("primary_misconception_code") or ""),
                solution_steps_zh=[str(x) for x in (st.get("solution_steps_zh") or ())],
                final_answer_zh=str(st.get("final_answer_zh") or ""),
            )
        )

    multi_cards = [
        mastery_responses.KaoyanMultiMethodCardItem(
            card_id=str(c.get("card_id") or ""),
            sub_kc_id=str(c.get("sub_kc_id") or kp_id),
            subject_id=str(c.get("subject_id") or ""),
            unit_id=str(c.get("unit_id") or ""),
            name_zh=str(c.get("name_zh") or ""),
            kaoyan_tracks=[str(x) for x in (c.get("kaoyan_tracks") or ())],
            mini_example_stem_zh=str(c.get("mini_example_stem_zh") or ""),
            standard_method_zh=str(c.get("standard_method_zh") or ""),
            fast_shortcut_zh=str(c.get("fast_shortcut_zh") or ""),
            counterexample_elimination_zh=str(c.get("counterexample_elimination_zh") or ""),
            applicability_boundary_zh=str(c.get("applicability_boundary_zh") or ""),
        )
        for c in (enr.get("multi_method_cards") or ())
        if isinstance(c, dict)
    ]

    variant_items = [
        mastery_responses.KaoyanVariantSummaryItem(
            sub_kc_id=str(v.get("sub_kc_id") or kp_id),
            subject_id=str(v.get("subject_id") or ""),
            variant_family=str(v.get("variant_family") or ""),
            craft_pattern_id=str(v.get("craft_pattern_id") or ""),
            winner_tag=str(v.get("winner_tag") or ""),
            unique_stems=int(v.get("unique_stems") or 0),
        )
        for v in (enr.get("variant_items") or ())
        if isinstance(v, dict)
    ]

    return mastery_responses.KaoyanBilingualBundle(
        has_enrichment=bool(traps or step0_trees or multi_cards or variant_items),
        traps=traps,
        step0_trees=step0_trees,
        multi_method_cards=multi_cards,
        variant_items=variant_items,
    )


def _check_kp_has_opus_audio(kp_id: str, subject_id: str) -> bool:
    base = resolve_asset_path(
        _AUDIO_PACK_ID,
        forge_relpath=_AUDIO_FORGE_REL,
        install_dir_rel=_AUDIO_INSTALL_REL,
    )
    if not base.get("resolved"):
        return False
    parts = kp_id.split(".")
    topic_id = ".".join(parts[:3]) if len(parts) >= 3 else kp_id
    is_intl = subject_id.startswith("intl_") or kp_id.startswith("intl_")
    for cand in local_packs.resolve_audio_clip_candidates(
        subject_id=subject_id,
        topic_id=topic_id,
        course_id=subject_id if is_intl else "",
        kc_id=kp_id,
        frame_index=1,
        lang="en" if is_intl else "zh",
    ):
        hit = resolve_asset_path(
            _AUDIO_PACK_ID,
            forge_relpath=_AUDIO_FORGE_REL,
            install_dir_rel=_AUDIO_INSTALL_REL,
            relpath=cand,
        )
        if hit.get("resolved"):
            return True
    return False


def _build_kp_enrichment_sync(kp_id: str) -> mastery_responses.MasteryKpEnrichmentResponse:
    subject_id = kp_id.split(".", 1)[0] if "." in kp_id else ""
    # Invoke both get_kaoyan_bilingual & get_kaoyan_enrichment for clean contract coverage
    _ = offline_tutor_store.get_kaoyan_bilingual(kp_id)
    enr = offline_tutor_store.get_kaoyan_enrichment(kp_id)
    slices = _project_source_slices(offline_tutor_store.get_source_slice_refs(kp_id))
    variants = offline_tutor_store.get_variant_specs(kp_id)
    has_opus = _check_kp_has_opus_audio(kp_id, subject_id)
    return mastery_responses.MasteryKpEnrichmentResponse(
        kp_id=kp_id,
        subject_id=subject_id,
        kaoyan_bilingual=_project_kaoyan_bundle(kp_id, enr),
        source_slice_refs=slices,
        variant_count=len(variants) + len(enr.get("variant_items") or ()),
        has_opus_audio=has_opus,
    )


@router.get(
    "/enrichment/kp/{kp_id}",
    response_model=mastery_responses.MasteryKpEnrichmentResponse,
    operation_id="get_mastery_kp_enrichment",
    openapi_extra={"x-contract-surface": "browser"},
)
async def get_mastery_kp_enrichment_endpoint(kp_id: str):
    """Aggregate Kaoyan traps/step0/multi-method cards, textbook slices, variants & audio status."""
    clean_kp = str(kp_id or "").strip()
    if not clean_kp or ".." in clean_kp or not _KC_ID_RE.fullmatch(clean_kp):
        raise HTTPException(status_code=400, detail="Invalid kp_id")
    return await asyncio.to_thread(_build_kp_enrichment_sync, clean_kp)


def _build_unit_enrichment_sync(
    subject_id: str,
    unit_id: str,
) -> mastery_responses.MasteryUnitEnrichmentResponse:
    resolved_uid = unit_id
    boss_rows = offline_tutor_store.get_unit_boss_problems(subject_id, resolved_uid)
    if not boss_rows and "." not in resolved_uid:
        prefixed_uid = f"{subject_id}.{resolved_uid}"
        alt_rows = offline_tutor_store.get_unit_boss_problems(subject_id, prefixed_uid)
        if alt_rows:
            resolved_uid = prefixed_uid
            boss_rows = alt_rows

    boss_summaries: list[mastery_responses.UnitBossProblemSummary] = []
    unit_kcs: list[str] = []
    seen_kcs: set[str] = set()
    for row in boss_rows:
        if not isinstance(row, dict):
            continue
        spec = row.get("spec") if isinstance(row.get("spec"), dict) else {}
        boss_id = str(row.get("boss_id") or spec.get("boss_id") or "").strip()
        fused = [
            str(x).strip()
            for x in (row.get("fused_sub_kc_ids") or spec.get("fused_sub_kc_ids") or ())
            if str(x).strip()
        ]
        for fk in fused:
            if fk not in seen_kcs:
                seen_kcs.add(fk)
                unit_kcs.append(fk)
        stem = str(spec.get("stem_zh") or spec.get("stem_zh_template") or "").strip()
        title = str(
            row.get("title_zh") or spec.get("title_zh") or spec.get("name_zh") or boss_id
        ).strip()
        raw_track = row.get("kaoyan_track") or spec.get("kaoyan_track")
        boss_summaries.append(
            mastery_responses.UnitBossProblemSummary(
                boss_id=boss_id,
                unit_id=str(row.get("unit_id") or resolved_uid),
                fused_sub_kc_ids=fused,
                kaoyan_track=(str(raw_track).strip() if raw_track else None),
                stem_zh=stem,
                title_zh=title,
            )
        )

    # Also collect unit KCs from Atlas single-subject loader (never loads all 10 subjects)
    try:
        reg = get_atlas_registry()
        subj = reg.get_subject_or_none(subject_id)
        if subj is not None:
            for mod in subj.modules:
                if mod.module_id == resolved_uid or mod.module_id == unit_id:
                    for kc in mod.kcs:
                        if kc.atlas_kc_id not in seen_kcs:
                            seen_kcs.add(kc.atlas_kc_id)
                            unit_kcs.append(kc.atlas_kc_id)
    except Exception:
        pass

    dedup_slices: list[dict[str, Any]] = []
    seen_slice_keys: set[tuple[str, int]] = set()
    for kid in unit_kcs:
        for sl in offline_tutor_store.get_source_slice_refs(kid):
            if not isinstance(sl, dict):
                continue
            key = (str(sl.get("book_id") or ""), int(sl.get("page_num") or 1))
            if key in seen_slice_keys:
                continue
            seen_slice_keys.add(key)
            dedup_slices.append(sl)
            if len(dedup_slices) >= 24:
                break
        if len(dedup_slices) >= 24:
            break

    return mastery_responses.MasteryUnitEnrichmentResponse(
        subject_id=subject_id,
        unit_id=resolved_uid,
        boss_count=len(boss_summaries),
        unit_boss_problems=boss_summaries,
        source_slice_refs=_project_source_slices(dedup_slices),
    )


@router.get(
    "/enrichment/unit/{subject_id}/{unit_id}",
    response_model=mastery_responses.MasteryUnitEnrichmentResponse,
    operation_id="get_mastery_unit_enrichment",
    openapi_extra={"x-contract-surface": "browser"},
)
async def get_mastery_unit_enrichment_endpoint(subject_id: str, unit_id: str):
    """Return unit capstone Boss problems and deduplicated textbook slice references."""
    clean_sid = str(subject_id or "").strip()
    clean_uid = str(unit_id or "").strip()
    if not clean_sid or not _SAFE_SUBJECT_RE.fullmatch(clean_sid):
        raise HTTPException(status_code=400, detail="Invalid subject_id")
    if not clean_uid or ".." in clean_uid or not _KC_ID_RE.fullmatch(clean_uid):
        raise HTTPException(status_code=400, detail="Invalid unit_id")
    return await asyncio.to_thread(_build_unit_enrichment_sync, clean_sid, clean_uid)


@router.get(
    "/enrichment/bridge/{src_kc}/{dst_kc}",
    response_model=mastery_responses.MasteryBridgeEnrichmentResponse,
    operation_id="get_mastery_bridge_enrichment",
    openapi_extra={"x-contract-surface": "browser"},
)
async def get_mastery_bridge_enrichment_endpoint(src_kc: str, dst_kc: str):
    """Return cross-subject bridge micro-lesson for ``(src_kc, dst_kc)``."""
    clean_src = str(src_kc or "").strip()
    clean_dst = str(dst_kc or "").strip()
    if (
        not clean_src
        or not clean_dst
        or ".." in clean_src
        or ".." in clean_dst
        or not _KC_ID_RE.fullmatch(clean_src)
        or not _KC_ID_RE.fullmatch(clean_dst)
    ):
        raise HTTPException(status_code=400, detail="Invalid src_kc or dst_kc")

    rec = await asyncio.to_thread(
        offline_tutor_store.get_bridge_micro_lesson,
        f"{clean_src}->{clean_dst}",
    )

    def _pack_status_for(target_sid: str) -> tuple[bool, int, str]:
        if not target_sid:
            return True, 0, ""
        reg = get_atlas_registry()
        if reg.is_subject_installed(target_sid):
            return True, 0, ""
        from deeptutor.learning.atlas.bridge_resolver import get_cross_subject_skeleton
        from deeptutor.learning.atlas.pack_manager import _load_bundled_catalog

        skel = get_cross_subject_skeleton()
        subj_zh = str(((skel.get("subjects") or {}).get(target_sid) or {}).get("name_zh") or target_sid)
        size_bytes = 0
        for p in _load_bundled_catalog().get("packs") or ():
            if isinstance(p, dict) and p.get("subject_id") == target_sid:
                size_bytes = int(p.get("size_bytes") or 0)
                break
        mb_str = f"（约 {size_bytes / (1024 * 1024):.1f} MB）" if size_bytes > 0 else ""
        return False, size_bytes, f"前置学科《{subj_zh}》尚未下载{mb_str}，一键下载后可展开完整先修链与练习。"

    if rec is None:
        # Degrade cleanly to built-in cross_subject_skeleton.json so 0-pack or partial-pack
        # setups never 404 on valid cross-subject prerequisite edges.
        def _skeleton_fallback() -> mastery_responses.MasteryBridgeEnrichmentResponse | None:
            from deeptutor.learning.atlas.bridge_resolver import get_cross_subject_skeleton

            skel = get_cross_subject_skeleton()
            concepts = skel.get("concepts") or {}
            for edge in skel.get("edges") or ():
                src = str(edge.get("source_kc_id") or "")
                tgts = [str(t) for t in (edge.get("target_kc_ids") or ()) if str(t)]
                if (src == clean_src and clean_dst in tgts) or (src == clean_dst and clean_src in tgts):
                    tgt_sid = str(edge.get("target_subject") or (clean_dst.split(".", 1)[0] if "." in clean_dst else ""))
                    installed, size_bytes, hint_zh = _pack_status_for(tgt_sid)
                    return mastery_responses.MasteryBridgeEnrichmentResponse(
                        edge_id=str(edge.get("bridge_id") or f"{src}->{clean_dst}"),
                        local_subject_id=str(edge.get("source_subject") or (src.split(".", 1)[0] if "." in src else "")),
                        local_sub_kc_id=src,
                        local_name_zh=str((concepts.get(src) or {}).get("name_zh") or src),
                        target_subject_id=tgt_sid,
                        target_sub_kc_ids=tgts,
                        target_names_zh=[str((concepts.get(t) or {}).get("name_zh") or t) for t in tgts],
                        relation=str(edge.get("relation") or "hard_prereq"),
                        bridge_hook_zh=str(edge.get("concept_zh") or ""),
                        common_transfer_trap_zh="",
                        target_pack_installed=installed,
                        target_pack_size_bytes=size_bytes,
                        download_hint_zh=hint_zh,
                    )
            return None

        fallback_resp = await asyncio.to_thread(_skeleton_fallback)
        if fallback_resp is not None:
            return fallback_resp
        raise HTTPException(status_code=404, detail="Cross-subject bridge micro-lesson not found")

    tgt_sid = str(rec.get("target_subject_id") or "")
    installed, size_bytes, hint_zh = await asyncio.to_thread(_pack_status_for, tgt_sid)
    return mastery_responses.MasteryBridgeEnrichmentResponse(
        edge_id=str(rec.get("edge_id") or ""),
        local_subject_id=str(rec.get("local_subject_id") or ""),
        local_sub_kc_id=str(rec.get("local_sub_kc_id") or ""),
        local_name_zh=str(rec.get("local_name_zh") or ""),
        target_subject_id=tgt_sid,
        target_sub_kc_ids=[str(x) for x in (rec.get("target_sub_kc_ids") or ())],
        target_names_zh=[str(x) for x in (rec.get("target_names_zh") or ())],
        relation=str(rec.get("relation") or ""),
        bridge_hook_zh=str(rec.get("bridge_hook_zh") or ""),
        common_transfer_trap_zh=str(rec.get("common_transfer_trap_zh") or ""),
        target_pack_installed=installed,
        target_pack_size_bytes=size_bytes,
        download_hint_zh=hint_zh,
    )


def _build_international_catalog_sync() -> mastery_responses.InternationalCatalogResponse:
    raw_courses = offline_tutor_store.list_international_courses()
    courses_out: list[mastery_responses.InternationalCourseCatalogItem] = []
    total_rows = 0
    total_kcs = 0
    for rc in raw_courses:
        cid = str(rc.get("course_id") or "").strip()
        raw_kcs = offline_tutor_store.get_international_kcs(cid)
        kc_items = [
            mastery_responses.InternationalKcMetadataItem(
                kc_id=str(k.get("kc_id") or ""),
                course_id=str(k.get("course_id") or cid),
                unit_id=str(k.get("unit_id") or ""),
                unit_en=str(k.get("unit_en") or ""),
                unit_zh=str(k.get("unit_zh") or ""),
                kc_en=str(k.get("kc_en") or ""),
                kc_zh=str(k.get("kc_zh") or ""),
                license=str(k.get("license") or "Apache-2.0"),
                has_whiteboard=bool(k.get("has_whiteboard", False)),
                has_diagram=bool(k.get("has_diagram", False)),
                has_feynman=bool(k.get("has_feynman", False)),
                has_problem=bool(k.get("has_problem", False)),
            )
            for k in raw_kcs
        ]
        unit_buckets: dict[str, mastery_responses.InternationalUnitCatalogItem] = {}
        for item in kc_items:
            uid = item.unit_id or "u01"
            if uid not in unit_buckets:
                unit_buckets[uid] = mastery_responses.InternationalUnitCatalogItem(
                    unit_id=uid,
                    unit_en=item.unit_en,
                    unit_zh=item.unit_zh,
                    kcs=[],
                )
            unit_buckets[uid].kcs.append(item)

        c_rows = int(rc.get("total_rows") or len(kc_items))
        total_rows += c_rows
        total_kcs += len(kc_items)
        courses_out.append(
            mastery_responses.InternationalCourseCatalogItem(
                course_id=cid,
                course_en=str(rc.get("course_en") or cid),
                course_zh=str(rc.get("course_zh") or ""),
                license=str(rc.get("license") or "Apache-2.0"),
                kc_count=int(rc.get("kc_count") or 0),
                whiteboard_count=int(rc.get("whiteboard_count") or 0),
                total_kcs=len(kc_items),
                units=[unit_buckets[u] for u in sorted(unit_buckets)],
                kcs=kc_items,
            )
        )
    return mastery_responses.InternationalCatalogResponse(
        total_courses=len(courses_out),
        total_kcs=total_kcs,
        total_rows=total_rows,
        courses=courses_out,
    )


@router.get(
    "/international/catalog",
    response_model=mastery_responses.InternationalCatalogResponse,
    operation_id="get_international_catalog",
    openapi_extra={"x-contract-surface": "browser"},
)
async def get_international_catalog_endpoint():
    """Return the international bilingual course catalog (currently empty while uncalibrated packs are retired)."""
    return await asyncio.to_thread(_build_international_catalog_sync)


@router.get(
    "/international/whiteboard/{kc_id}",
    response_model=mastery_responses.WhiteboardLessonDeckResponse,
    operation_id="get_international_whiteboard",
    openapi_extra={"x-contract-surface": "browser"},
)
async def get_international_whiteboard_endpoint(kc_id: str):
    """Compile and return the bilingual WhiteboardLessonDeck for an international KC."""
    clean_kc = str(kc_id or "").strip()
    if not clean_kc or ".." in clean_kc or not _KC_ID_RE.fullmatch(clean_kc):
        raise HTTPException(status_code=400, detail="Invalid kc_id")
    deck = await asyncio.to_thread(compile_international_whiteboard_deck, clean_kc)
    if deck is None:
        raise HTTPException(status_code=404, detail="International whiteboard KC not found")
    return deck


def _resolve_opus_clip_path(subject_id: str, filename: str) -> Path | None:
    rel_candidates = [f"{subject_id}/{filename}"]
    if subject_id.startswith("intl_") and subject_id not in {"intl", "intl_en"}:
        rel_candidates.append(f"intl/{subject_id}/{filename}")
        rel_candidates.append(f"intl_en/{filename}")

    for rel in rel_candidates:
        try:
            res = resolve_asset_path(
                _AUDIO_PACK_ID,
                forge_relpath=_AUDIO_FORGE_REL,
                install_dir_rel=_AUDIO_INSTALL_REL,
                relpath=rel,
            )
        except ValueError:
            continue
        if res.get("resolved") and res.get("path") is not None:
            candidate = Path(res["path"]).resolve()
            if candidate.is_file():
                return candidate

    try:
        pack_dir = local_packs.pack_install_dir(_AUDIO_PACK_ID).resolve()
    except Exception:
        return None
    if pack_dir.is_dir():
        for rel in rel_candidates:
            candidate = (pack_dir / rel).resolve()
            if candidate.is_relative_to(pack_dir) and candidate.is_file():
                return candidate
    return None


@router.get(
    "/whiteboard-audio/{subject_id}/{filename}",
    operation_id="get_whiteboard_audio_clip",
    openapi_extra={"x-contract-surface": "browser"},
)
async def get_whiteboard_audio_clip_endpoint(subject_id: str, filename: str):
    """Serve pre-baked ``.opus`` frame audio from ``whiteboard-audio-1212`` with strict traversal guards."""
    clean_sid = str(subject_id or "").strip()
    clean_file = str(filename or "").strip()
    if (
        not _SAFE_SUBJECT_RE.fullmatch(clean_sid)
        or clean_sid not in _ALLOWED_AUDIO_SUBJECTS
    ):
        raise HTTPException(status_code=400, detail="Invalid audio subject_id")
    if (
        not clean_file
        or "\x00" in clean_file
        or "/" in clean_file
        or "\\" in clean_file
        or ".." in clean_file
        or not _SAFE_AUDIO_FILENAME_RE.fullmatch(clean_file)
    ):
        raise HTTPException(status_code=400, detail="Invalid audio filename")

    resolved_path = await asyncio.to_thread(_resolve_opus_clip_path, clean_sid, clean_file)
    if resolved_path is None:
        return JSONResponse(
            status_code=404,
            content={
                "detail": "Whiteboard audio clip not installed locally.",
                "install_pack_id": _AUDIO_PACK_ID,
                "subject_id": clean_sid,
                "filename": clean_file,
            },
        )
    return FileResponse(
        resolved_path,
        media_type="audio/ogg",
        headers={"Cache-Control": "public, max-age=3600"},
    )
