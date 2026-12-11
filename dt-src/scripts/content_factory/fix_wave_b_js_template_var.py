"""Eliminate all ${var} JS-template regex collisions across all 121 bank files cleanly."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

BANKS = Path(__file__).resolve().parents[2] / "deeptutor" / "learning" / "atlas" / "banks"
_JS_RE = re.compile(r"\$\{[A-Za-z_][A-Za-z0-9_]*\}")
_INLINE_MATH_RE = re.compile(r"(?<!\$)\$(?!\$)([^$\n]+?)(?<!\$)\$(?!\$)")


def collect_tex_vars(sp: dict[str, Any]) -> set[str]:
    """Return variable names in variant_pool that can instantiate to LaTeX/commands."""
    vp = sp.get("variant_pool")
    rows = vp if isinstance(vp, list) else (vp.get("scenarios", []) if isinstance(vp, dict) else [])
    tex_vars: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        for k, val in row.items():
            sval = str(val)
            if any(ch in sval for ch in ("\\", "^", "_", "{", "}", "|")):
                tex_vars.add(k)
    if isinstance(vp, dict) and isinstance(vp.get("derived"), dict):
        for k, expr in vp["derived"].items():
            sexpr = str(expr)
            if any(ch in sexpr for ch in ("\\", "^", "_", "sqrt")):
                tex_vars.add(k)
    return tex_vars


def clean_display_str(txt: str, tex_vars: set[str]) -> str:
    if not _JS_RE.search(txt):
        return txt

    def _repl(m: re.Match[str]) -> str:
        inner = m.group(1)
        if not re.match(r"^\{[A-Za-z_][A-Za-z0-9_]*\}", inner):
            return m.group(0)
        # Case 1: standalone ${var}$
        m_only = re.fullmatch(r"\{([A-Za-z_][A-Za-z0-9_]*)\}", inner.strip())
        if m_only:
            v = m_only.group(1)
            if v in tex_vars:
                return f"$\\textstyle {{{v}}}$"
            return f"{{{v}}}"
        # Case 2: standalone ${var}\text{ unit}$ or ${var}\%$
        m_unit = re.fullmatch(r"\{([A-Za-z_][A-Za-z0-9_]*)\}\s*(?:\\text\{([^{}]+)\}|(\\%))", inner.strip())
        if m_unit:
            v = m_unit.group(1)
            unit = m_unit.group(2) if m_unit.group(2) is not None else "%"
            if v in tex_vars:
                return f"$\\textstyle {{{v}}}\\text{{{unit}}}$" if unit != "%" else f"$\\textstyle {{{v}}}\\%$"
            return f"{{{v}}} {unit.strip()}".rstrip() if unit != "%" else f"{{{v}}}%"
        # Case 3: real LaTeX expression starting with {var}
        return "$\\textstyle " + inner + "$"

    out = _INLINE_MATH_RE.sub(_repl, txt)
    # Handle any edge cases where closing '$' immediately preceded {var} (e.g. '$\text{Cl}_2${cl2_mol}')
    if _JS_RE.search(out):
        out = re.sub(r"\$(\{[A-Za-z_][A-Za-z0-9_]*\})", lambda mm: "$ " + mm.group(1), out)
    return out


def clean_grader_str(txt: str) -> str:
    """For expected_answer / non-choice sub_expected / distractor_misconceptions keys (SymPy/numeric)."""
    if not _JS_RE.search(txt):
        return txt

    def _repl(m: re.Match[str]) -> str:
        inner = m.group(1)
        if not re.match(r"^\{[A-Za-z_][A-Za-z0-9_]*\}", inner):
            return m.group(0)
        m_unit = re.fullmatch(r"\{([A-Za-z_][A-Za-z0-9_]*)\}\s*(?:\\text\{([^{}]+)\}|(\\%))", inner.strip())
        if m_unit:
            v = m_unit.group(1)
            unit = m_unit.group(2) if m_unit.group(2) is not None else "%"
            return f"{{{v}}} {unit.strip()}".rstrip() if unit != "%" else f"{{{v}}}%"
        return inner

    out = _INLINE_MATH_RE.sub(_repl, txt)
    if _JS_RE.search(out):
        out = re.sub(r"\$(\{[A-Za-z_][A-Za-z0-9_]*\})", lambda mm: "$ " + mm.group(1), out)
    return out


def fix_4_odd_dollars() -> None:
    def map_str(obj: Any, fn) -> Any:
        if isinstance(obj, str):
            return fn(obj)
        if isinstance(obj, list):
            return [map_str(x, fn) for x in obj]
        if isinstance(obj, dict):
            return {k: map_str(v, fn) for k, v in obj.items()}
        return obj

    # 1. h_chem.u08.t04.s3
    p = BANKS / "h_chem" / "u08.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    for sp in d["specs"]:
        if sp["sub_kc_id"] == "h_chem.u08.t04.s3":
            for fld in ("final_answer_template", "eedi_choices"):
                sp[fld] = map_str(
                    sp[fld],
                    lambda s: re.sub(r"\$\\text\{Cl\}_2(\{[A-Za-z_]\w*\})", r"$\\text{Cl}_2$ \1", s).replace(
                        "生成$\\text{H}_2$", "生成 $\\text{H}_2$"
                    ),
                )
    p.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # 2. j_math.u05.t02.s3 & j_math.u07.t05.s2
    p = BANKS / "j_math" / "u05.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    for sp in d["specs"]:
        if sp["sub_kc_id"] == "j_math.u05.t02.s3":
            opts = sp["steps"][0]["options"]
            opts["A"] = "$\\frac{{c} - {a}x}{{b}}$"
            opts["B"] = "$\\frac{{c} + {a}x}{{b}}$"
            opts["D"] = "$\\frac{{c}}{{b}} - {a}x$"
    p.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    p = BANKS / "j_math" / "u07.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    for sp in d["specs"]:
        if sp["sub_kc_id"] == "j_math.u07.t05.s2":
            sp["final_answer_template"] = "$\\textstyle {factor_a}x^2 + {factor_b}x + {factor_c} + {factor_d}$"
    p.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # 3. j_phys.u04.t08.s3
    p = BANKS / "j_phys" / "u04.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    for sp in d["specs"]:
        if sp["sub_kc_id"] == "j_phys.u04.t08.s3":
            def fix_lens(s: str) -> str:
                return (
                    s.replace("$\\textstyle {u_cm} > 2 *$ {f_cm}", "$\\textstyle {u_cm} > 2 \\cdot {f_cm}$")
                    .replace("$\\textstyle {u_cm} <$ {f_cm}", "$\\textstyle {u_cm} < {f_cm}$")
                    .replace("$\\textstyle {u_cm} >{f_cm} 且$\\textstyle {u_cm} < 2 *$ {f_cm}", "$\\textstyle {f_cm} < {u_cm} < 2 \\cdot {f_cm}$")
                    .replace("2{f_cm}", "2 \\cdot {f_cm}")
                    .replace("{u_cm}  cm", "{u_cm} cm")
                    .replace("{f_cm}  cm", "{f_cm} cm")
                )
            for fld in ("final_answer_template", "steps", "eedi_choices"):
                sp[fld] = map_str(sp[fld], fix_lens)
    p.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def fix_all_banks() -> None:
    files_changed = 0
    specs_changed = 0

    for p in sorted(BANKS.glob("*/*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        file_dirty = False
        for sp in d.get("specs", []):
            kid = sp["sub_kc_id"]
            tex_vars = collect_tex_vars(sp)
            before = json.dumps(sp, ensure_ascii=False)

            # Explicit pre-fixes for known typos / malformed splits
            if kid == "h_bio.u01.t04.s3":
                for ch in sp.get("eedi_choices", []):
                    if isinstance(ch, dict) and "total_f_resh_weight" in str(ch.get("answer_value", "")):
                        ch["answer_value"] = ch["answer_value"].replace("total_f_resh_weight", "total_fresh_weight")
            elif kid == "j_math.u07.t05.s2":
                sp["steps"][1]["expected_answer"] = "{factor_a}x^2 + {factor_b}x + {factor_c} + {factor_d}"
            elif kid == "j_math.u11.t12.s2":
                sp["steps"][1]["expected_answer"] = "{root1} < x < {root2}"

            # Clean display fields recursively
            def clean_obj(obj: Any, *, key_name: str = "", in_choice_sub: bool = False) -> Any:
                if isinstance(obj, str):
                    if key_name in ("expected_answer", "answer_value"):
                        return clean_grader_str(obj)
                    if key_name == "sub_expected" and not in_choice_sub:
                        return clean_grader_str(obj)
                    return clean_display_str(obj, tex_vars)
                if isinstance(obj, list):
                    return [clean_obj(x, key_name=key_name, in_choice_sub=in_choice_sub) for x in obj]
                if isinstance(obj, dict):
                    if key_name == "distractor_misconceptions":
                        return {clean_grader_str(str(k)): v for k, v in obj.items()}
                    is_choice_h = obj.get("sub_answer_type") == "choice" or bool(obj.get("sub_options"))
                    new_d = {}
                    for k, v in obj.items():
                        nk = clean_display_str(k, tex_vars) if isinstance(k, str) and _JS_RE.search(k) else k
                        new_d[nk] = clean_obj(v, key_name=k, in_choice_sub=(is_choice_h if k == "sub_expected" else False))
                    return new_d
                return obj

            for fld in (
                "stem_zh_template",
                "final_answer_template",
                "final_options",
                "steps",
                "eedi_choices",
                "eedi_explanation",
                "concept_rubric",
                "unseen_transfer",
                "variant_pool",
            ):
                if fld in sp:
                    sp[fld] = clean_obj(sp[fld], key_name=fld)

            after = json.dumps(sp, ensure_ascii=False)
            if after != before:
                specs_changed += 1
                file_dirty = True

        if file_dirty:
            p.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            files_changed += 1

    print(f"Cleaned ${{var}} collisions: files={files_changed}, specs={specs_changed}")


def clean_final_answer_textstyle() -> None:
    """Strip $\\textstyle ...$ from pure-math final_answer_template so QG-3 SymPy self-proof passes."""
    changed_files = 0
    changed_specs = 0
    for p in sorted(BANKS.glob("*/*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        dirty = False
        for sp in d.get("specs", []):
            kid = sp["sub_kc_id"]
            fa = sp.get("final_answer_template")
            if not isinstance(fa, str):
                continue
            orig = fa
            if kid == "j_math.u11.t12.s2":
                fa = "{root1} < x < {root2}"
            else:
                m = re.fullmatch(r"\$\\textstyle\s+([^$]+)\$", fa.strip())
                if m:
                    inner = m.group(1)
                    # Strip outer $\textstyle ...$ if it's pure math/formula (no CJK, no \text{unit})
                    if not re.search(r"[\u4e00-\u9fff]", inner) and "\\text{" not in inner:
                        fa = inner
                fa = re.sub(r"\}\s{2,}(mol|N|A|g|L|V|mL|cm|mm|m|s|kg|kJ|W|Hz|Pa)\b", r"} \1", fa)
            if fa != orig:
                sp["final_answer_template"] = fa
                changed_specs += 1
                dirty = True
        if dirty:
            p.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            changed_files += 1
    print(f"Cleaned final_answer_template \\textstyle: files={changed_files}, specs={changed_specs}")


def clean_double_space_units() -> None:
    def _clean_text(s: str, in_options: bool = False) -> str:
        out = re.sub(r"(\{[A-Za-z_]\w*\}|\d)\s{2,}(?=[A-Za-z%\u4e00-\u9fff])", r"\1 ", s)
        if in_options:
            out = re.sub(r" {2,}", " ", out)
        return out

    def _walk(obj: object, in_options: bool = False) -> tuple[object, bool]:
        if isinstance(obj, str):
            new = _clean_text(obj, in_options=in_options)
            return new, (new != obj)
        if isinstance(obj, list):
            changed = False
            res = []
            for item in obj:
                new_item, c = _walk(item, in_options=in_options)
                res.append(new_item)
                changed = changed or c
            return res, changed
        if isinstance(obj, dict):
            changed = False
            res = {}
            for k, v in obj.items():
                child_opts = in_options or k in ("options", "sub_options", "final_options", "eedi_choices")
                new_v, c = _walk(v, in_options=child_opts)
                res[k] = new_v
                changed = changed or c
            return res, changed
        return obj, False

    changed_files = 0
    changed_specs = 0
    for p in sorted(BANKS.rglob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        dirty = False
        for i, sp in enumerate(d.get("specs", [])):
            new_sp, c = _walk(sp)
            if c:
                d["specs"][i] = new_sp
                changed_specs += 1
                dirty = True
        if dirty:
            p.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            changed_files += 1
    print(f"Cleaned double-space units: files={changed_files}, specs={changed_specs}")


if __name__ == "__main__":
    fix_all_banks()
    fix_4_odd_dollars()
    clean_final_answer_textstyle()
    clean_double_space_units()
