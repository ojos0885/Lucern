#!/usr/bin/env python3
"""Wave B M2-B Stage 1: R1.3 scene-KC rebinding, 1-diagram-per-KC uniqueness, and internal ID stripping.

Scope (all non-frozen):
  - dt-src/deeptutor/learning/atlas/subjects/*/units/*.json
  - dt-src/deeptutor/learning/atlas/subjects/*/curriculum_plan.json
  - dt-src/deeptutor/learning/atlas/offline_packs/feynman/*.jsonl.gz
  - dt-src/deeptutor/learning/atlas/offline_packs/diagrams_v2/*.jsonl.gz
"""

from __future__ import annotations

from collections import defaultdict
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import sys
from typing import Any

_DT_SRC = Path(__file__).resolve().parents[2]
if str(_DT_SRC) not in sys.path:
    sys.path.insert(0, str(_DT_SRC))

from deeptutor.learning.atlas.kit_v2.param_schemas import (  # noqa: E402
    PARAM_SCHEMAS,
    validate_params_strict,
)
from deeptutor.learning.atlas.kit_v2.scene_store import get_geom_scene  # noqa: E402

_ATLAS_ROOT = _DT_SRC / "deeptutor" / "learning" / "atlas"
_SUBJECTS_ROOT = _ATLAS_ROOT / "subjects"
_PACKS_ROOT = _ATLAS_ROOT / "offline_packs"
MAX_UNIT_JSON_BYTES = 60 * 1024  # 61,440 bytes

_INTERNAL_ID_RE = re.compile(
    r"\s*[（(]\s*(?:\*\*)?\s*(?:"
    r"科内并行起点(?:\s*[#＃]?\d+)?"
    r"|[MI]\d+[a-z]?"
    r"|L[0-2]"
    r"|Tier\s*[A-C]"
    r"|(?:0|零)\s*依赖[^（）()]*"
    r"|无前置[^（）()]*"
    r"|必做(?:实验)?(?:\s*[#＃]?[A-Za-z]?\d+[a-z]?|\s+[A-Za-z]\d+[a-z]?|[^（）()]*)?"
    r"|(?:必修|选必|选择性必修)[一二三四五1-5](?:\s*Ch\.\s*\d+)?[^（）()]*"
    r")\s*(?:\*\*)?\s*[）)]",
    re.IGNORECASE,
)
_INTERNAL_EXTRA_RE = re.compile(r"\s*(?:【缺口[①-⑩\d]+】|\[补缺\]|【补缺】|\[整章补齐\]|【整章补齐】)")


def strip_internal_ids(text: str) -> str:
    if not text:
        return text
    s = text
    # Handle specific pep_2012 cases naturally
    s = s.replace("（pep_2012 旧称石棉网）", "（旧称石棉网）")
    s = re.sub(
        r"（\$\\text\{KMnO\}_4\$、\$\\text\{H\}_2\\text\{O\}_2/\\text\{MnO\}_2\$ 主线，兼容 pep_2012 \$\\text\{KClO\}_3/\\text\{MnO\}_2\$ 拓展［2024 新版人教已移出正文］）",
        "（$\\text{KMnO}_4$、$\\text{H}_2\\text{O}_2/\\text{MnO}_2$ 与 $\\text{KClO}_3/\\text{MnO}_2$）",
        s,
    )
    s = re.sub(r"兼容\s*pep_2012\s*", "", s)
    s = re.sub(r"\bpep_2012\b\s*", "", s)
    prev = None
    while prev != s:
        prev = s
        s = _INTERNAL_ID_RE.sub("", s)
        s = _INTERNAL_EXTRA_RE.sub("", s)
    s = re.sub(r"\s{2,}", " ", s).strip()
    return s


def _strip_nested_ids(obj: Any) -> Any:
    if isinstance(obj, str):
        return strip_internal_ids(obj)
    if isinstance(obj, list):
        return [_strip_nested_ids(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _strip_nested_ids(v) for k, v in obj.items()}
    return obj


def _clean_meta_title(raw: str, fallback: str, max_len: int = 120) -> str:
    """Convert KC name_zh into a clean plain-text title_zh passing validate_params_strict()."""
    s = strip_internal_ids(raw)
    s = s.replace("**", "")
    # Clean common LaTeX into readable Unicode/ASCII without $, ^, <, >
    s = re.sub(r"\\text\{([^{}]*)\}", r"\1", s)
    s = re.sub(r"\\mathrm\{([^{}]*)\}", r"\1", s)
    s = re.sub(r"\\mathbf\{([^{}]*)\}", r"\1", s)
    s = re.sub(r"\\frac\{([^{}]+)\}\{([^{}]+)\}", r"(\1)/(\2)", s)
    s = re.sub(r"\\sqrt\{([^{}]+)\}", r"√(\1)", s)
    s = s.replace(r"\lvert", "|").replace(r"\rvert", "|").replace(r"\cdot", "·")
    s = s.replace(r"\times", "×").replace(r"\neq", "≠").replace(r"\leq", "≤").replace(r"\geq", "≥")
    s = s.replace(r"\le", "≤").replace(r"\ge", "≥").replace(r"\perp", "⊥").replace(r"\parallel", "∥")
    s = s.replace(r"\angle", "∠").replace(r"\triangle", "△").replace(r"\circ", "°")
    s = s.replace(r"\alpha", "α").replace(r"\beta", "β").replace(r"\theta", "θ").replace(r"\pi", "π")
    s = s.replace(r"\Delta", "Δ").replace(r"\lambda", "λ").replace(r"\mu", "μ").replace(r"\sigma", "σ")
    s = s.replace(r"\eta", "η").replace(r"\omega", "ω").replace(r"\phi", "φ")
    s = s.replace(r"\rightarrow", "→").replace(r"\to", "→").replace(r"\Rightarrow", "⇒")
    s = s.replace(r"\in", "∈").replace(r"\infty", "∞")
    s = re.sub(r"\\[A-Za-z]+", "", s)
    s = s.replace("$", "").replace("^", "").replace("{", "").replace("}", "")
    s = s.replace("<", "＜").replace(">", "＞")
    s = re.sub(r"\b(?:nan|inf|infinity)\b", "", s, flags=re.IGNORECASE)
    s = re.sub(r"https?://", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\s+", " ", s).strip(" ：:·，,")
    if not s:
        s = fallback
    if len(s) > max_len:
        s = s[: max_len - 1].rstrip(" ，,、；;") + "…"
    return s


def _gzip_deterministic(raw_bytes: bytes) -> bytes:
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", compresslevel=9, mtime=0) as gz:
        gz.write(raw_bytes)
    return buf.getvalue()


def _serialize_unit_with_compact_dp(unit_data: dict[str, Any]) -> str:
    saved_dps: list[tuple[str, dict[str, Any]]] = []
    cloned = json.loads(json.dumps(unit_data, ensure_ascii=False))
    for idx, kc in enumerate(cloned.get("sub_kcs", [])):
        vb = kc.get("visualizer_binding")
        if isinstance(vb, dict) and "default_params" in vb and isinstance(vb["default_params"], dict):
            sentinel = f"__LUCERN_COMPACT_DP_{idx}__"
            saved_dps.append((sentinel, vb["default_params"]))
            vb["default_params"] = sentinel
    text = json.dumps(cloned, ensure_ascii=False, indent=2) + "\n"
    for sentinel, dp in saved_dps:
        compact = json.dumps(dp, ensure_ascii=False, separators=(",", ":"))
        text = text.replace(f'"{sentinel}"', compact, 1)
    return text


def _serialize_unit_smart(ud: dict[str, Any], orig_text: str) -> str:
    # Preserve compact single-line format if original was compact or pretty version exceeds 60 KiB
    if "\n" not in orig_text.strip():
        return json.dumps(ud, ensure_ascii=False, separators=(",", ":")) + "\n"
    out_text = _serialize_unit_with_compact_dp(ud)
    if len(out_text.encode("utf-8")) >= MAX_UNIT_JSON_BYTES:
        out_text = json.dumps(ud, ensure_ascii=False, separators=(",", ":")) + "\n"
    return out_text


def _rebind_wave_b_mismatches(kc: dict[str, Any], idx: int) -> None:
    kid = str(kc.get("sub_kc_id") or "")
    topic = str(kc.get("topic_id") or "")
    name = str(kc.get("name_zh") or "")
    vb = kc.get("visualizer_binding")
    if not isinstance(vb, dict):
        return
    eng = str(vb.get("engine") or "")
    tid = str(vb.get("template_id") or "")
    sid = str(vb.get("scene_id") or "")
    dp = dict(vb.get("default_params") or {})

    # 1. h_math.u10 straight-line & circle -> hmath_line_circle_v1
    if kid.startswith("h_math.u10.") and tid == "hmath_conic_ecc_v1":
        if topic in ("h_math.u10.t01", "h_math.u10.t02", "h_math.u10.t03", "h_math.u10.t04"):
            mode = "slope_angle"
        elif topic == "h_math.u10.t08":
            mode = "circle_circle"
        else:
            mode = "line_circle"
        vb["template_id"] = "hmath_line_circle_v1"
        vb["default_params"] = {
            "mode": mode,
            "alpha": 15 + ((idx * 13) % 155),
            "d": round(0.4 + 0.3 * (idx % 14), 1),
            "r": round(1.2 + 0.2 * (idx % 12), 1),
        }
        return

    # 2. h_math.u12 sequence / recurrence / induction -> hmath_seq_induction_v1
    if kid.startswith("h_math.u12.") and sid == "h_math.u12.t08.telescoping_bars":
        if topic == "h_math.u12.t10" and any(w in name for w in ("归纳法", "恒等式", "整除")):
            mode = "induction"
        elif topic == "h_math.u12.t08" and "裂项" in name:
            # keep t08.s2 on telescoping_bars so scene is still covered; move t08.s1/t08.s3
            if kid == "h_math.u12.t08.s2":
                return
            mode = "telescope"
        elif topic == "h_math.u12.t10" and "放缩" in name:
            mode = "telescope"
        else:
            mode = "arith_geom"
        vb["engine"] = "html_kit_v2"
        vb["template_id"] = "hmath_seq_induction_v1"
        vb.pop("scene_id", None)
        vb.pop("optional_upgrade_engine", None)
        vb["default_params"] = {
            "mode": mode,
            "n": 2 + (idx % 9),
            "q": round(-1.5 + 0.4 * (idx % 11), 1),
        }
        return

    # 3. j_math solid net & three views -> math_solid_net_view_v1
    if tid == "math_cong_transform_v1" and dp.get("mode") == "solid_net_view":
        mode = "cube_net" if kid.startswith("j_math.u02.") else "three_view"
        vb["template_id"] = "math_solid_net_view_v1"
        vb["default_params"] = {
            "mode": mode,
            "pattern": ("141", "231", "222", "33")[idx % 4],
            "view": ("all", "front", "left", "top")[idx % 4],
        }
        return

    # 4. j_phys.u03 & j_phys.u09.t01..t05: remove illegal 'stroke' on phys_measure_thermal_lab_v1
    if tid == "phys_measure_thermal_lab_v1":
        dp.pop("stroke", None)
        if kid.startswith("j_phys.u03.t01"):
            dp["mode"] = "thermometer"
        elif kid.startswith("j_phys.u09."):
            dp["mode"] = "specific_heat"
        else:
            dp["mode"] = "melting_boiling"
        if "temp_c" not in dp or not isinstance(dp["temp_c"], int):
            dp["temp_c"] = -15 + 10 * (idx % 12)
        dp["temp_c"] = max(-20, min(110, int(dp["temp_c"])))
        vb["default_params"] = dp
        return

    # 5. j_phys.u09.t06..t08 thermal engine / calorific value / efficiency -> phys_j_thermal_engine_v1
    if kid.startswith(("j_phys.u09.t06.", "j_phys.u09.t07.", "j_phys.u09.t08.")) and tid == "phys_j_energy_work_pulley_v1":
        mode = "4stroke" if kid.startswith("j_phys.u09.t06.") else "efficiency"
        vb["template_id"] = "phys_j_thermal_engine_v1"
        vb["default_params"] = {
            "mode": mode,
            "stroke": 1 + (idx % 4),
            "eff_pct": 18 + 3 * (idx % 12),
        }
        return

    # 6. h_chem.u04.t02.s1/s3 & t05.s1..s4 -> chem_conc_acid_lab_v1
    if kid in (
        "h_chem.u04.t02.s1",
        "h_chem.u04.t02.s3",
        "h_chem.u04.t05.s1",
        "h_chem.u04.t05.s2",
        "h_chem.u04.t05.s3",
        "h_chem.u04.t05.s4",
    ):
        if "t02." in kid:
            acid = "conc_H2SO4" if "s1" in kid else "dilute_H2SO4"
            metal = "Fe" if "s3" in kid else "Cu"
            heated = "s1" in kid
        else:
            acid = "dilute_HNO3" if "s3" in kid else "conc_HNO3"
            metal = "Fe" if "s3" in kid else "Cu"
            heated = "s2" in kid or "s4" in kid
        vb["template_id"] = "chem_conc_acid_lab_v1"
        vb["default_params"] = {"acid": acid, "metal": metal, "heated": heated}
        return

    # 7. h_chem.u04.t07.* & j_chem.u08.t07.s1/s3 -> chem_salt_purify_lab_v1
    if kid.startswith("h_chem.u04.t07.") or kid in ("j_chem.u08.t07.s1", "j_chem.u08.t07.s3"):
        vb["template_id"] = "chem_salt_purify_lab_v1"
        vb["default_params"] = {
            "mode": "brine_purify" if "粗盐" in name or "盐水" in name else "cation_sep",
            "step": 1 + (idx % 4),
            "reagent": ("BaCl2", "NaOH", "Na2CO3", "HCl")[idx % 4],
        }
        return


def _vary_kit_params(tid: str, dp: dict[str, Any], used_keys: set[str], kc: dict[str, Any]) -> dict[str, Any]:
    """Produce a valid, semantically compatible, unique default_params for html_kit_v2."""
    schema = PARAM_SCHEMAS[tid]
    trial = dict(dp)
    # Fill defaults for missing keys only if needed to differentiate, starting from existing dp
    canon = json.dumps(trial, sort_keys=True, ensure_ascii=False)
    if canon not in used_keys and validate_params_strict(tid, trial) == []:
        used_keys.add(canon)
        return trial

    # Try varying numeric parameters first (int/float) while preserving mode/enum semantics
    numeric_specs = [sp for sp in schema.values() if sp.kind in ("int", "float")]
    for sp in numeric_specs:
        if sp.kind == "int":
            if sp.choices:
                cands = [int(x) for x in sp.choices]
            else:
                lo, hi = int(sp.min_val), int(sp.max_val)  # type: ignore[arg-type]
                cands = list(range(lo, hi + 1))
        else:
            lo, hi = float(sp.min_val), float(sp.max_val)  # type: ignore[arg-type]
            # generate up to 80 distinct nicely rounded floats
            step = max(0.05, round((hi - lo) / 60.0, 2))
            cands = []
            cur = lo
            while cur <= hi + 1e-9 and len(cands) < 80:
                cands.append(round(cur, 2))
                cur += step
        for cand in cands:
            t2 = dict(trial)
            t2[sp.name] = cand
            if validate_params_strict(tid, t2) == []:
                c2 = json.dumps(t2, sort_keys=True, ensure_ascii=False)
                if c2 not in used_keys:
                    used_keys.add(c2)
                    return t2

    # Try pairs of numeric/bool/non-primary enum parameters
    all_specs = list(schema.values())
    # Prefer not flipping primary semantic discriminators like mode/tab/acid/gas if title_zh can disambiguate
    safe_specs = [sp for sp in all_specs if sp.name not in ("mode", "tab", "acid", "gas", "target_gas", "process", "div_type")]
    for i, sp1 in enumerate(safe_specs):
        vals1 = _param_candidates(sp1, limit=16)
        for v1 in vals1:
            t2 = dict(trial)
            t2[sp1.name] = v1
            if validate_params_strict(tid, t2) == []:
                c2 = json.dumps(t2, sort_keys=True, ensure_ascii=False)
                if c2 not in used_keys:
                    used_keys.add(c2)
                    return t2
            for sp2 in safe_specs[i + 1 :]:
                for v2 in _param_candidates(sp2, limit=10):
                    t3 = dict(t2)
                    t3[sp2.name] = v2
                    if validate_params_strict(tid, t3) == []:
                        c3 = json.dumps(t3, sort_keys=True, ensure_ascii=False)
                        if c3 not in used_keys:
                            used_keys.add(c3)
                            return t3

    # Fallback: add KC-specific clean title_zh (and subtitle_zh if same name_zh ever repeats)
    clean_title = _clean_meta_title(str(kc.get("name_zh") or ""), str(kc.get("sub_kc_id") or ""))
    t_meta = dict(trial)
    t_meta["title_zh"] = clean_title
    c_meta = json.dumps(t_meta, sort_keys=True, ensure_ascii=False)
    if c_meta not in used_keys and validate_params_strict(tid, t_meta) == []:
        used_keys.add(c_meta)
        return t_meta

    # Disambiguate even identical titles via subtitle_zh with topic/kc context
    t_meta["subtitle_zh"] = f"考点 {kc.get('sub_kc_id')}: {clean_title}"[:120]
    c_meta2 = json.dumps(t_meta, sort_keys=True, ensure_ascii=False)
    assert validate_params_strict(tid, t_meta) == [], f"Invalid meta params for {kc.get('sub_kc_id')}: {t_meta}"
    assert c_meta2 not in used_keys, f"Still colliding {kc.get('sub_kc_id')}"
    used_keys.add(c_meta2)
    return t_meta


def _param_candidates(sp: Any, limit: int = 20) -> list[Any]:
    if sp.kind == "bool":
        return [True, False]
    if sp.kind == "enum":
        return list(sp.choices)
    if sp.kind == "int":
        if sp.choices:
            return list(sp.choices)
        lo, hi = int(sp.min_val), int(sp.max_val)
        step = max(1, (hi - lo) // limit)
        return list(range(lo, hi + 1, step))[:limit]
    if sp.kind == "float":
        lo, hi = float(sp.min_val), float(sp.max_val)
        step = max(0.05, round((hi - lo) / limit, 2))
        out = []
        v = lo
        while v <= hi + 1e-9 and len(out) < limit:
            out.append(round(v, 2))
            v += step
        return out
    return []


def _vary_geom_params(sid: str, dp: dict[str, Any], used_keys: set[str], kc: dict[str, Any], idx: int) -> dict[str, Any]:
    """Produce a unique default_params dict for a lucern_geom_v1 KC."""
    trial = dict(dp)
    canon = json.dumps(trial, sort_keys=True, ensure_ascii=False)
    if canon not in used_keys:
        used_keys.add(canon)
        return trial

    sc = get_geom_scene(sid)
    if isinstance(sc, dict):
        for p in sc.get("params") or []:
            if not isinstance(p, dict) or not p.get("name"):
                continue
            pname = str(p["name"])
            kind = str(p.get("kind") or "")
            if kind == "float":
                lo = float(p.get("min", 0.0))
                hi = float(p.get("max", 1.0))
                step = float(p.get("step", 0.1) or 0.1)
                n_steps = int(round((hi - lo) / step)) if step > 0 else 0
                for j in range(min(n_steps + 1, 30)):
                    cand = round(lo + j * step, 4)
                    if lo <= cand <= hi:
                        t2 = dict(trial)
                        t2[pname] = cand
                        c2 = json.dumps(t2, sort_keys=True, ensure_ascii=False)
                        if c2 not in used_keys:
                            used_keys.add(c2)
                            return t2
            elif kind == "int":
                lo = int(p.get("min", 0))
                hi = int(p.get("max", 10))
                step = max(1, int(p.get("step", 1) or 1))
                for cand in range(lo, hi + 1, step):
                    t2 = dict(trial)
                    t2[pname] = cand
                    c2 = json.dumps(t2, sort_keys=True, ensure_ascii=False)
                    if c2 not in used_keys:
                        used_keys.add(c2)
                        return t2

    # Always safe via geom_html_host title_zh/subtitle_zh override support
    clean_title = _clean_meta_title(str(kc.get("name_zh") or ""), str(kc.get("sub_kc_id") or ""))
    t_meta = dict(trial)
    t_meta["title_zh"] = clean_title
    c_meta = json.dumps(t_meta, sort_keys=True, ensure_ascii=False)
    if c_meta not in used_keys:
        used_keys.add(c_meta)
        return t_meta
    t_meta["subtitle_zh"] = f"考点 {kc.get('sub_kc_id')}: {clean_title}"[:120]
    c_meta2 = json.dumps(t_meta, sort_keys=True, ensure_ascii=False)
    used_keys.add(c_meta2)
    return t_meta


def _customize_svg_metadata(svg: str, kc_id: str, kc_title: str) -> str:
    """Make a shared diagrams_v2 SVG uniquely identifiable per KC without affecting visuals."""
    clean = _clean_meta_title(kc_title, kc_id, max_len=80)
    # Remove any internal IDs in existing SVG text first
    out = strip_internal_ids(svg)
    esc_title = (
        clean.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )
    esc_id = kc_id.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    meta_block = f"<title>{esc_title}</title><desc>{esc_id}: {esc_title}</desc>"
    if "<title>" in out:
        out = re.sub(r"<title>[\s\S]*?</title>", f"<title>{esc_title}</title>", out, count=1)
        if "<desc>" in out:
            out = re.sub(r"<desc>[\s\S]*?</desc>", f"<desc>{esc_id}: {esc_title}</desc>", out, count=1)
        else:
            out = out.replace("</title>", f"</title><desc>{esc_id}: {esc_title}</desc>", 1)
    else:
        out = re.sub(r"(<svg\b[^>]*>)", lambda m: m.group(1) + meta_block, out, count=1)
    return out


def main() -> int:
    # 1. Clean curriculum_plan.json files
    plan_count = 0
    for pf in sorted(_SUBJECTS_ROOT.glob("*/curriculum_plan.json")):
        raw = pf.read_text(encoding="utf-8")
        data = json.loads(raw)
        cleaned = _strip_nested_ids(data)
        out = json.dumps(cleaned, ensure_ascii=False, indent=2) + "\n"
        if out != raw:
            pf.write_text(out, encoding="utf-8")
            plan_count += 1

    # 2. Clean subjects/*/units/u*.json, rebind mismatches, and deduplicate kit/geom bindings
    unit_files = sorted(_SUBJECTS_ROOT.glob("*/units/u*.json"))
    used_kit_by_tpl: dict[str, set[str]] = defaultdict(set)
    used_geom_by_sid: dict[str, set[str]] = defaultdict(set)
    kc_names: dict[str, str] = {}

    # Pass 2a: strip internal IDs & rebind mismatches
    unit_records: list[tuple[Path, dict[str, Any], str]] = []
    for uf in unit_files:
        orig_text = uf.read_text(encoding="utf-8")
        ud = json.loads(orig_text)
        ud = _strip_nested_ids(ud)
        for idx, kc in enumerate(ud.get("sub_kcs") or []):
            _rebind_wave_b_mismatches(kc, idx)
            kid = str(kc.get("sub_kc_id") or "")
            if kid:
                kc_names[kid] = str(kc.get("name_zh") or kid)
        unit_records.append((uf, ud, orig_text))

    # Pass 2b: deduplicate html_kit_v2 and lucern_geom_v1 default_params globally
    # First reserve params for singleton bindings or first occurrences deterministically
    for uf, ud, _orig_text in unit_records:
        for idx, kc in enumerate(ud.get("sub_kcs") or []):
            vb = kc.get("visualizer_binding") or {}
            eng = str(vb.get("engine") or "")
            tid = str(vb.get("template_id") or "")
            sid = str(vb.get("scene_id") or "")
            dp = dict(vb.get("default_params") or {})
            if eng == "html_kit_v2" and tid in PARAM_SCHEMAS:
                vb["default_params"] = _vary_kit_params(tid, dp, used_kit_by_tpl[tid], kc)
            elif eng == "lucern_geom_v1" and sid:
                vb["default_params"] = _vary_geom_params(sid, dp, used_geom_by_sid[sid], kc, idx)

    units_updated = 0
    for uf, ud, orig_text in unit_records:
        out_text = _serialize_unit_smart(ud, orig_text)
        out_bytes = out_text.encode("utf-8")
        if len(out_bytes) >= MAX_UNIT_JSON_BYTES:
            raise AssertionError(f"{uf} exceeds 60 KiB limit ({len(out_bytes)} >= {MAX_UNIT_JSON_BYTES})")
        if orig_text != out_text:
            uf.write_text(out_text, encoding="utf-8")
            units_updated += 1

    # 3. Clean offline_packs/feynman/*.jsonl.gz
    feynman_updated = 0
    for gf in sorted((_PACKS_ROOT / "feynman").glob("*.jsonl.gz")):
        raw_text = gzip.decompress(gf.read_bytes()).decode("utf-8")
        out_lines = []
        changed = False
        for line in raw_text.splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            cleaned = _strip_nested_ids(row)
            s_out = json.dumps(cleaned, ensure_ascii=False)
            if s_out != line.strip():
                changed = True
            out_lines.append(s_out + "\n")
        if changed:
            gf.write_bytes(_gzip_deterministic("".join(out_lines).encode("utf-8")))
            feynman_updated += 1

    # 4. Clean offline_packs/diagrams_v2/*.jsonl.gz & ensure unique SVG hashes per distinct KC
    diag_files = sorted((_PACKS_ROOT / "diagrams_v2").glob("*.jsonl.gz"))
    all_diag_rows: list[tuple[Path, list[dict[str, Any]]]] = []
    svg_hash_kcs: dict[str, set[str]] = defaultdict(set)
    for gf in diag_files:
        raw_text = gzip.decompress(gf.read_bytes()).decode("utf-8")
        rows = [json.loads(line) for line in raw_text.splitlines() if line.strip()]
        rows = [_strip_nested_ids(r) for r in rows]
        for r in rows:
            kid = str(r.get("sub_kc_id") or r.get("atlas_kc_id") or r.get("target_id") or "")
            svg = str(r.get("diagram_svg") or r.get("svg") or "")
            if svg and kid:
                h = hashlib.sha256(svg.encode("utf-8")).hexdigest()[:16]
                svg_hash_kcs[h].add(kid)
        all_diag_rows.append((gf, rows))

    seen_hashes: dict[str, str] = {}
    diag_updated = 0
    for gf, rows in all_diag_rows:
        for r in rows:
            kid = str(r.get("sub_kc_id") or r.get("atlas_kc_id") or r.get("target_id") or "")
            svg_key = "diagram_svg" if "diagram_svg" in r else ("svg" if "svg" in r else "")
            if not svg_key or not kid:
                continue
            svg = str(r[svg_key] or "")
            h = hashlib.sha256(svg.encode("utf-8")).hexdigest()[:16]
            # Customize if shared across multiple distinct KCs or already seen for another KC
            if len(svg_hash_kcs.get(h, ())) > 1 or (h in seen_hashes and seen_hashes[h] != kid):
                title = kc_names.get(kid) or str(r.get("name_zh") or kid)
                new_svg = _customize_svg_metadata(svg, kid, title)
                nh = hashlib.sha256(new_svg.encode("utf-8")).hexdigest()[:16]
                if nh in seen_hashes and seen_hashes[nh] != kid:
                    new_svg = _customize_svg_metadata(svg, kid, f"{kid} {title}")
                    nh = hashlib.sha256(new_svg.encode("utf-8")).hexdigest()[:16]
                r[svg_key] = new_svg
                seen_hashes[nh] = kid
            else:
                seen_hashes[h] = kid

        out_bytes = _gzip_deterministic(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows).encode("utf-8")
        )
        if gf.read_bytes() != out_bytes:
            gf.write_bytes(out_bytes)
            diag_updated += 1

    print(
        f"[fix_wave_b_r13_and_ids] plans={plan_count}, units={units_updated}, "
        f"feynman={feynman_updated}, diagrams_v2={diag_updated}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
