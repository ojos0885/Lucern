"""Fix remaining Cat 6 (sub_scaffold $...$, \\,{var}) and Cat 7 (1 dup inst step group) items."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

BANKS = Path(__file__).resolve().parents[2] / "deeptutor" / "learning" / "atlas" / "banks"
_THIN_VAR_RE = re.compile(r"\\,\s*(\{[A-Za-z_][A-Za-z0-9_]*\})")


def _strip_thin_var(obj: Any) -> tuple[Any, bool]:
    if isinstance(obj, str):
        new = re.sub(r"\\times\\,\s*(\{[A-Za-z_][A-Za-z0-9_]*\})", r"\\times \1", obj)
        new = re.sub(r"(?<!\$)\\,\s*(\{[A-Za-z_][A-Za-z0-9_]*\})", r"\1", new)
        new = re.sub(r"\$\\,\s*(\{[A-Za-z_][A-Za-z0-9_]*\})", r"$\\textstyle \1", new)
        return new, (new != obj)
    if isinstance(obj, list):
        changed = False
        res = []
        for item in obj:
            ni, c = _strip_thin_var(item)
            res.append(ni)
            changed = changed or c
        return res, changed
    if isinstance(obj, dict):
        changed = False
        res = {}
        for k, v in obj.items():
            nv, c = _strip_thin_var(v)
            res[k] = nv
            changed = changed or c
        return res, changed
    return obj, False


def main() -> None:
    sub_fixes: dict[str, tuple[str, str]] = {
        "j_math.u01.t04.s1": ("s2", "$\\textstyle {v} \\cdot {w}$"),
        "j_math.u03.t01.s3": ("s2", "$\\textstyle {angle_sum}^\\circ$ 或 $\\textstyle {angle_diff}^\\circ$"),
        "j_math.u07.t05.s2": ("s2", "$\\textstyle {factor_a}x^2 + {factor_b}x + {factor_c} + {factor_d}$"),
        "j_math.u10.t04.s2": ("s2", "{b}"),
        "j_math.u11.t11.s4": ("s2", "$\\textstyle {a}m^2 - a(m^2 - mn)$"),
        "j_phys.u07.t03.s3": ("s2", "$\\textstyle {s_m2}\\text{ m}^2$"),
        "j_phys.u09.t06.s2": ("s2", "{work_per_second}"),
    }

    changed_files = 0
    for p in sorted(BANKS.rglob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        dirty = False
        for i, sp in enumerate(d.get("specs", [])):
            kid = sp.get("sub_kc_id", "")

            if kid in sub_fixes:
                target_sid, new_sub_exp = sub_fixes[kid]
                for st in sp.get("steps", []):
                    if st.get("step_id") == target_sid:
                        for h in st.get("hints", []):
                            if h.get("kind") == "sub_scaffold":
                                if h.get("sub_expected") != new_sub_exp:
                                    h["sub_expected"] = new_sub_exp
                                    dirty = True

            if kid == "j_math.u01.t06.s1":
                vp = sp.get("variant_pool")
                if isinstance(vp, list):
                    for row in vp:
                        if isinstance(row, dict) and "p" in row:
                            p_p2 = int(row["p"]) + 2
                            if row.get("p_p2") != p_p2:
                                row["p_p2"] = p_p2
                                dirty = True
                for st in sp.get("steps", []):
                    if st.get("step_id") == "s1" and isinstance(st.get("options"), dict):
                        if st["options"].get("C") != "{p_p2}":
                            st["options"]["C"] = "{p_p2}"
                            dirty = True

            new_sp, c = _strip_thin_var(sp)
            if c:
                d["specs"][i] = new_sp
                dirty = True

        if dirty:
            p.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            changed_files += 1
            print(f"Updated {p.relative_to(BANKS)}")

    print(f"Total files updated: {changed_files}")


if __name__ == "__main__":
    main()
