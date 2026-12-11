#!/usr/bin/env python3
"""Clean 261 boilerplate stem_zh_template entries in h_math unit banks (Track T4).

Usage:
    dt-src\\.venv\\Scripts\\python.exe dt-src\\scripts\\clean_hmath_boilerplate_stems.py
    dt-src\\.venv\\Scripts\\python.exe dt-src\\scripts\\clean_hmath_boilerplate_stems.py --verify-only
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any

_SCRIPT_DIR = Path(__file__).resolve().parent
_DT_SRC = _SCRIPT_DIR.parent
_ATLAS_DIR = _DT_SRC / "deeptutor" / "learning" / "atlas"
_BANKS_DIR = _ATLAS_DIR / "banks"
_HMATH_BANKS_DIR = _BANKS_DIR / "h_math"
_HMATH_SUBJECTS_DIR = _ATLAS_DIR / "subjects" / "h_math" / "units"

BOILERPLATE_MARKERS: tuple[str, ...] = ("基准参数", "规范处理方式")
MISCONCEPTION_INDICATORS: tuple[str, ...] = (
    "错",
    "误",
    "漏",
    "混淆",
    "忽视",
    "套用",
    "弄反",
    "当成",
    "忽略",
    "写反",
    "失误",
    "半径平方非正",
)
_CAUSAL_ERR_RE = re.compile(r"(?<!大)致")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_SCALAR_NUM_RE = re.compile(r"^-?\d+(?:\.\d+)?$")
_PLACEHOLDER_RE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")


def _strip_latex_braces(text: str, avail_keys: set[str] | None = None) -> str:
    """Substitute known placeholders and strip LaTeX \\cmd{...}, _{...}, ^{...}."""
    probe = str(text or "")
    for k in sorted(avail_keys or (), key=len, reverse=True):
        probe = probe.replace("{" + k + "}", "1")
    probe = probe.replace(r"\{", "").replace(r"\}", "")
    while True:
        updated = re.sub(r"[_^]\{[^{}]*\}", "", probe)
        updated = re.sub(
            r"\\(?!frac\b|dfrac\b|tfrac\b|binom\b)[A-Za-z]+(?:\[[^\]]*\])?\{[^{}]*\}",
            "",
            updated,
        )
        updated = re.sub(
            r"\\(?:frac|dfrac|tfrac|binom)\{[^{}]*\}\{[^{}]*\}",
            "",
            updated,
        )
        if updated == probe:
            break
        probe = updated
    return probe


def _load_hmath_kc_names() -> dict[str, str]:
    kc_names: dict[str, str] = {}
    for unit_path in sorted(_HMATH_SUBJECTS_DIR.glob("u*.json")):
        data = json.loads(unit_path.read_text(encoding="utf-8"))
        for topic in data.get("topics") or []:
            if not isinstance(topic, dict):
                continue
            for sk in topic.get("sub_kcs") or []:
                if isinstance(sk, dict) and sk.get("sub_kc_id"):
                    kc_names[str(sk["sub_kc_id"])] = str(sk.get("name_zh") or "").strip()
        for sk in data.get("sub_kcs") or []:
            if isinstance(sk, dict) and sk.get("sub_kc_id"):
                kc_names[str(sk["sub_kc_id"])] = str(sk.get("name_zh") or "").strip()
    return kc_names


def _extract_spec_pool_info(spec: dict[str, Any]) -> tuple[set[str], list[str], dict[str, list[Any]]]:
    avail_keys: set[str] = set()
    sc_values: list[str] = []
    param_samples: dict[str, list[Any]] = {}

    vp = spec.get("variant_pool")
    if isinstance(vp, dict):
        params = vp.get("params")
        if isinstance(params, dict):
            for k, vals in params.items():
                ks = str(k)
                avail_keys.add(ks)
                if isinstance(vals, list):
                    param_samples.setdefault(ks, []).extend(vals)
                elif vals is not None:
                    param_samples.setdefault(ks, []).append(vals)
        for item in vp.get("scenarios") or []:
            if isinstance(item, dict):
                for k, v in item.items():
                    ks = str(k)
                    avail_keys.add(ks)
                    if ks == "sc" and v is not None:
                        sc_values.append(str(v))
                    elif v is not None:
                        param_samples.setdefault(ks, []).append(v)
        derived = vp.get("derived")
        if isinstance(derived, dict):
            avail_keys.update(str(k) for k in derived)
    elif isinstance(vp, list):
        for item in vp:
            if not isinstance(item, dict):
                continue
            for bucket in ("scenarios", "params"):
                sub = item.get(bucket)
                if isinstance(sub, dict):
                    for k, v in sub.items():
                        ks = str(k)
                        avail_keys.add(ks)
                        if ks == "sc" and v is not None:
                            sc_values.append(str(v))
                        elif v is not None:
                            param_samples.setdefault(ks, []).append(v)
            for k, v in item.items():
                if k in {"params", "constraint", "derived", "scenarios"}:
                    continue
                ks = str(k)
                avail_keys.add(ks)
                if ks == "sc" and v is not None:
                    sc_values.append(str(v))
                elif v is not None:
                    param_samples.setdefault(ks, []).append(v)
            derived = item.get("derived")
            if isinstance(derived, dict):
                avail_keys.update(str(k) for k in derived)

    ps = spec.get("param_space")
    if isinstance(ps, dict):
        for k, v in ps.items():
            ks = str(k)
            avail_keys.add(ks)
            if isinstance(v, list):
                param_samples.setdefault(ks, []).extend(v)
            elif v is not None:
                param_samples.setdefault(ks, []).append(v)

    return avail_keys, sc_values, param_samples


def _has_misconception_sc(sc_values: list[str]) -> bool:
    for raw_sc in sc_values:
        masked = str(raw_sc).replace("错位相减", "")
        if any(ind in masked for ind in MISCONCEPTION_INDICATORS):
            return True
        if _CAUSAL_ERR_RE.search(masked):
            return True
    return False


def _clean_kc_name(name_zh: str) -> str:
    cleaned = str(name_zh or "").strip()
    cleaned = cleaned.rstrip("！!。.")
    cleaned = cleaned.replace("！）", "）").replace("!)", ")")
    return cleaned.strip()


def _format_param_clause(p_key: str | None, samples: list[Any]) -> str:
    if not p_key or not samples:
        return ""
    strs = [str(v).strip() for v in samples if v is not None and str(v).strip()]
    if not strs:
        return ""
    if any("具体数值/对象" in s for s in strs):
        return ""
    if all(_SCALAR_NUM_RE.match(s) for s in strs):
        return f"（取参数 $p = {{{p_key}}}$）"
    if all("$" not in s and not _CJK_RE.search(s) for s in strs):
        return f"（参数条件：${{{p_key}}}$）"
    return f"（结合条件：{{{p_key}}}）"


def _rewrite_stem(spec: dict[str, Any], kc_names: dict[str, str]) -> str:
    kc_id = str(spec.get("sub_kc_id") or "")
    raw_name = kc_names.get(kc_id) or kc_id
    clean_name = _clean_kc_name(raw_name)

    avail_keys, sc_values, param_samples = _extract_spec_pool_info(spec)
    use_sc = "sc" in avail_keys and bool(sc_values) and not _has_misconception_sc(sc_values)

    p_key: str | None = None
    if "p" in avail_keys:
        p_key = "p"
    elif "p_val" in avail_keys:
        p_key = "p_val"
    param_clause = _format_param_clause(p_key, param_samples.get(p_key, []) if p_key else [])

    if use_sc:
        return (
            f"在「{{sc}}」情境中{param_clause}，"
            f"围绕「{clean_name}」，请分步完成关键条件辨析与求解。"
        )
    return (
        f"针对「{clean_name}」{param_clause}，"
        "请分步完成审题定位、条件辨析与求解。"
    )


def run_clean() -> int:
    kc_names = _load_hmath_kc_names()
    rewritten = 0
    files_touched = 0

    for bank_path in sorted(_HMATH_BANKS_DIR.glob("u*.json")):
        data = json.loads(bank_path.read_text(encoding="utf-8"))
        changed = False
        for spec in data.get("specs") or []:
            if not isinstance(spec, dict):
                continue
            stem = str(spec.get("stem_zh_template") or "")
            if any(marker in stem for marker in BOILERPLATE_MARKERS):
                spec["stem_zh_template"] = _rewrite_stem(spec, kc_names)
                rewritten += 1
                changed = True
        if changed:
            bank_path.write_text(
                json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            files_touched += 1

    print(
        f"clean_hmath_boilerplate_stems: rewritten={rewritten}, files_touched={files_touched}"
    )
    return 0


def run_verify_only() -> int:
    boilerplate_hits: list[str] = []
    unresolved_hits: list[str] = []
    misconception_sc_hits: list[str] = []
    hmath_specs = 0
    total_bank_specs = 0

    for bank_path in sorted(_BANKS_DIR.rglob("*.json")):
        data = json.loads(bank_path.read_text(encoding="utf-8"))
        specs = data.get("specs")
        if not isinstance(specs, list):
            continue
        is_hmath = bank_path.parent == _HMATH_BANKS_DIR
        for spec in specs:
            if not isinstance(spec, dict):
                continue
            total_bank_specs += 1
            kc_id = str(spec.get("sub_kc_id") or bank_path.name)
            stem = str(spec.get("stem_zh_template") or "")
            for marker in BOILERPLATE_MARKERS:
                if marker in stem:
                    boilerplate_hits.append(f"{kc_id}: {marker}")
            if not is_hmath:
                continue
            hmath_specs += 1
            avail_keys, sc_values, _ = _extract_spec_pool_info(spec)
            stripped = _strip_latex_braces(stem, avail_keys)
            tokens = set(_PLACEHOLDER_RE.findall(stripped))
            missing = sorted(tokens - avail_keys)
            if missing and avail_keys:
                unresolved_hits.append(f"{kc_id}: missing={missing}")
            if (
                ("请分步完成关键条件辨析与求解" in stem or kc_id == "h_math.u05.t06.s1")
                and "{sc}" in stem
                and _has_misconception_sc(sc_values)
            ):
                misconception_sc_hits.append(kc_id)

    if boilerplate_hits or unresolved_hits or misconception_sc_hits:
        print(
            json.dumps(
                {
                    "ok": False,
                    "boilerplate_hits": boilerplate_hits[:20],
                    "unresolved_hits": unresolved_hits[:20],
                    "misconception_sc_hits": misconception_sc_hits[:20],
                },
                ensure_ascii=False,
                indent=2,
            ),
            file=sys.stderr,
        )
        return 1

    print(
        f"OK: clean_hmath_boilerplate_stems --verify-only "
        f"(hmath_specs={hmath_specs}, total_bank_specs={total_bank_specs}, "
        f"boilerplate_stem_hits=0, unresolved_placeholders=0, misconception_sc_leaks=0)"
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Clean boilerplate h_math stem_zh_template entries."
    )
    parser.add_argument(
        "--verify-only",
        action="store_true",
        help="Verify zero boilerplate markers and valid placeholders without modifying files.",
    )
    args = parser.parse_args()
    if args.verify_only:
        return run_verify_only()
    return run_clean()


if __name__ == "__main__":
    raise SystemExit(main())
