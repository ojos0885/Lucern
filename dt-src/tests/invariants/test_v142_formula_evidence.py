"""Every shipped whiteboard card must preserve the scope of its local checks."""

import gzip
import json
from pathlib import Path
import re

from deeptutor.learning import whiteboard_compiler
from deeptutor.services.formula_anatomy.sympy_sandbox import (
    _split_top_level_equals,
    normalize_formula_latex,
    verify_formula_with_sympy,
)


def test_course_cards_do_not_certify_a_product_or_a_prefix_in_place_of_the_formula():
    directory = Path(whiteboard_compiler.__file__).parent / "atlas/offline_packs/whiteboard_frames"
    seen = set()
    compositions = chains = 0
    for path in directory.glob("*.jsonl.gz"):
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            for line in stream:
                if not line.strip():
                    continue
                card = json.loads(line).get("formula_anatomy_card") or {}
                raw = card.get("hero_formula_latex")
                if not raw or raw in seen:
                    continue
                seen.add(raw)
                tex = normalize_formula_latex(raw)
                plain = re.sub(r"\\(?:left|right)", "", tex)
                composite = re.search(r"(?<![a-zA-Z\\])[fgh]\s*\(\s*[fgh]\s*\(", plain)
                chained = len(_split_top_level_equals(tex)) > 2
                if not (chained or composite):
                    continue
                chains += int(chained)
                compositions += int(bool(composite))
                result, steps = verify_formula_with_sympy(raw)
                assert not result.sympy_verified, raw
                assert result.status == "partial" and result.simplified_form == tex, raw
                assert all(item.kind != "numerical_probe" for item in result.checks), raw
                assert [step.latex for step in steps] == [tex], raw
    assert len(seen) > 1000 and compositions > 0 and chains > 0


def test_a_teaching_response_must_not_claim_verification_in_any_desktop_locale():
    locales = Path(__file__).resolve().parents[2] / "web/locales"
    inspected = set()
    for path in locales.glob("*/app.json"):
        messages = json.loads(path.read_text(encoding="utf-8"))
        if "v130Formula.llmEnrichedBadge" not in messages:
            continue
        inspected.add(path.parent.name)
        for key in ("llmEnrichedBadge", "offlineModeBadge", "cacheHitBadge"):
            text = messages["v130Formula." + key]
            assert not re.search(
                r"验算|验真|已验证|验证通过|SymPy|verifi(?:ed|cation)", text, re.I
            ), text
        assert messages["v130Formula.notVerified"] != messages["v130Formula.sympyVerified"]
    assert {"zh", "en"} <= inspected
