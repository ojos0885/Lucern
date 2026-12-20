"""7-domain weakness radar, top misconception slips, and level recommendations."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from deeptutor.services.practice.misconceptions import humanize_misconception_tag

from .base import DOMAIN_SPECS
from .registry import list_levels_for_track, normalize_track
from .store import CalcDrillStore


def get_weakness_radar_payload(
    *,
    track: str = "M1",
    store: CalcDrillStore | None = None,
    user_id: str | None = None,
) -> dict[str, Any]:
    norm_track = normalize_track(track)
    st = store or CalcDrillStore()
    track_levels = list_levels_for_track(norm_track)
    track_level_nos = {lv.level_no for lv in track_levels}
    levels_by_domain: dict[str, list[int]] = {d.domain_id: [] for d in DOMAIN_SPECS}
    for lv in track_levels:
        levels_by_domain[lv.domain_id].append(lv.level_no)

    progress_map = st.get_all_level_progress(user_id=user_id)
    attempts = [a for a in st.list_attempts(user_id=user_id) if int(a["level_no"]) in track_level_nos]

    dom_attempts: dict[str, list[dict[str, Any]]] = defaultdict(list)
    slip_counts: Counter[str] = Counter()
    slip_levels: dict[str, list[int]] = defaultdict(list)
    failed_levels: Counter[int] = Counter()

    total_passes = 0
    for att in attempts:
        did = str(att["domain_id"])
        dom_attempts[did].append(att)
        passed = int(att["passed"]) == 1
        if passed:
            total_passes += 1
        else:
            lv_no = int(att["level_no"])
            failed_levels[lv_no] += 1
            code = str(att.get("misconception_code") or "").strip()
            if code:
                slip_counts[code] += 1
                if lv_no not in slip_levels[code]:
                    slip_levels[code].append(lv_no)

    total_attempts = len(attempts)
    overall_accuracy = round((total_passes / total_attempts) * 100.0, 1) if total_attempts > 0 else 0.0

    domains_out: list[dict[str, Any]] = []
    domain_weakness_order: list[tuple[float, float, str]] = []

    for d in DOMAIN_SPECS:
        dom_lv_nos = levels_by_domain[d.domain_id]
        atts = dom_attempts.get(d.domain_id, [])
        att_cnt = len(atts)
        if att_cnt > 0:
            pass_cnt = sum(1 for a in atts if int(a["passed"]) == 1)
            acc_pct = round((pass_cnt / att_cnt) * 100.0, 1)
            elapsed_vals = [float(a["elapsed_sec"]) for a in atts if float(a.get("elapsed_sec") or 0.0) > 0.0]
            avg_elapsed = round(sum(elapsed_vals) / len(elapsed_vals), 2) if elapsed_vals else None
        else:
            acc_pct = 0.0
            avg_elapsed = None

        done_cnt = sum(
            1
            for lv_no in dom_lv_nos
            if progress_map.get(lv_no, {}).get("status") in ("completed", "mastered")
        )
        mastery_ratio = round(done_cnt / max(1, len(dom_lv_nos)), 4) if dom_lv_nos else 0.0

        domains_out.append(
            {
                "domain_id": d.domain_id,
                "title_zh": d.title_zh,
                "title_en": d.title_en,
                "attempts": att_cnt,
                "accuracy_pct": acc_pct,
                "avg_elapsed_sec": avg_elapsed,
                "mastery_ratio": mastery_ratio,
            }
        )
        if dom_lv_nos:
            domain_weakness_order.append((acc_pct if att_cnt > 0 else 50.0, mastery_ratio, d.domain_id))

    top_slips: list[dict[str, Any]] = []
    for code, cnt in sorted(slip_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:5]:
        rec_lvs = sorted(slip_levels[code])[:4]
        top_slips.append(
            {
                "misconception_code": code,
                "tag_zh": humanize_misconception_tag(code, language="zh"),
                "tag_en": humanize_misconception_tag(code, language="en"),
                "hit_count": cnt,
                "recommended_levels": rec_lvs,
            }
        )

    recommended_level_nos: list[int] = []
    seen_rec: set[int] = set()
    # 1. Prioritize recently failed levels that are not yet mastered
    for lv_no, _ in failed_levels.most_common():
        if progress_map.get(lv_no, {}).get("status") != "mastered" and lv_no not in seen_rec:
            recommended_level_nos.append(lv_no)
            seen_rec.add(lv_no)
            if len(recommended_level_nos) >= 6:
                break

    # 2. Fill remaining slots with available levels from weakest domains
    if len(recommended_level_nos) < 6:
        domain_weakness_order.sort(key=lambda item: (item[0], item[1], item[2]))
        for _, _, did in domain_weakness_order:
            for lv_no in levels_by_domain[did]:
                if lv_no not in seen_rec and progress_map.get(lv_no, {}).get("status", "available") == "available":
                    recommended_level_nos.append(lv_no)
                    seen_rec.add(lv_no)
                    if len(recommended_level_nos) >= 6:
                        break
            if len(recommended_level_nos) >= 6:
                break

    return {
        "track": norm_track,
        "total_attempts": total_attempts,
        "overall_accuracy_pct": overall_accuracy,
        "domains": domains_out,
        "top_slips": top_slips,
        "recommended_level_nos": recommended_level_nos,
    }
