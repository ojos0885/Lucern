"""Independent biology regressions for Lucern's 2019 PEP mastery path.

The numerical oracle starts with the parental population or the conserved
quantity. It never evaluates a bank's derived expressions or reference solver.
Incorrect choices and explicitly labelled misconceptions have separate checks
from the asserted facts. No baseline exemptions or synthetic image scores.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import asdict
from fractions import Fraction
from functools import lru_cache
import gzip
import html
from itertools import combinations, product
import json
from math import isqrt, prod
import os
from pathlib import Path
import random
import re
import shutil
import subprocess
from types import SimpleNamespace
import unicodedata

import pytest

from deeptutor.learning.atlas import get_atlas_registry, offline_tutor_store, render_diagnostic_item
from deeptutor.learning.atlas.choice_sanitizer import detect_option_spoiler_leak
from deeptutor.learning.atlas.html_templates import render_visualizer_template
from deeptutor.learning.atlas.invariants import (
    check_inv5_spec,
    check_text_gibberish_and_placeholders,
    is_bare_letter_answer,
    options_equivalent,
)
from deeptutor.learning.atlas.kc_templates.h_bio import TEMPLATES
from deeptutor.learning.atlas.quality_gate import run_quality_gate
from deeptutor.learning.atlas.validator import validate_misconception_metadata
from deeptutor.learning.whiteboard_compiler import compile_whiteboard_deck
from deeptutor.services.practice.misconceptions import MISCONCEPTION_TAXONOMY
from deeptutor.services.practice.step_scaffold_runtime import (
    _grade_step_answer,
    _materialize_variant_row_spec,
    _normalize_raw_transfer_entry,
    _prepare_problem_spec,
)
from scripts.audit_mastery_all10 import _enumerate_full_variant_envs
from tests.learning.matrix_steps import check_matrix, conclusion, matrix_answers

ATLAS = Path(__file__).resolve().parents[2] / "deeptutor" / "learning" / "atlas"
SUBJECT = ATLAS / "subjects" / "h_bio"
PACKS = ATLAS / "offline_packs"
N_SEEDS = 20
F = Fraction


def _json(path):
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=None)
def _rows(layer):
    if layer == "banks":
        return [
            {"spec": x}
            for p in sorted((ATLAS / "banks" / "h_bio").glob("u*.json"))
            for x in _json(p)["specs"]
        ]
    if layer == "variants":
        rows = []
        for path in sorted((PACKS / "variants").glob("h_bio_part*.jsonl.gz")):
            with gzip.open(path, "rt", encoding="utf-8") as reader:
                rows.extend(json.loads(line) for line in reader if line.strip())
        return rows
    with gzip.open(PACKS / layer / "h_bio.jsonl.gz", "rt", encoding="utf-8") as reader:
        return [json.loads(line) for line in reader if line.strip()]


@lru_cache(maxsize=1)
def _kcs():
    return {
        x["sub_kc_id"]: x
        for p in sorted((SUBJECT / "units").glob("u*.json"))
        for x in _json(p)["sub_kcs"]
    }


def _strings(obj, field=""):
    if isinstance(obj, str):
        yield field, obj
    elif isinstance(obj, dict):
        if obj.get("step_id") == "s_matrix_blank" and "options" in obj:
            # Cells are inputs in embedded-math-blank.ts. Validate every
            # slot against the actual answer before checking the two UI
            # states in KaTeX. Other placeholders still fail the gate.
            matrix_answers(obj["prompt_zh"], obj["options"], obj["expected_answer"])
            obj = dict(obj)
            prompt = obj["prompt_zh"]
            for slot in obj["options"]:
                prompt = prompt.replace("{{" + slot + "}}", r"\square ")
            obj["prompt_zh"] = prompt
            obj["expected_answer_latex"] = obj.pop("expected_answer")
        for key, value in obj.items():
            yield from _strings(value, key)
    elif isinstance(obj, (list, tuple)):
        for value in obj:
            yield from _strings(value, field)


def _code(kid):
    match = re.fullmatch(r"h_bio\.u(\d\d)\.t(\d\d)\.s(\d+)", kid)
    assert match, kid
    return "".join(match.groups())


def _sample(row, seed):
    kid = row["spec"]["sub_kc_id"]
    if "subject_id" in row:
        spec = _materialize_variant_row_spec(kid, row, seed=seed, variant_index=0)
    else:
        spec = get_atlas_registry().get_sub_kc_bank_spec(kid, seed=seed)
    assert spec is not None, (kid, seed)
    return spec


def _answers(values, correct, lang="zh"):
    assert correct in values, (values, correct)
    assert len(values) >= 2
    assert not detect_option_spoiler_leak(values, values.index(correct), lang=lang), (
        values,
        correct,
    )
    for a, b in combinations(values, 2):
        assert a.strip() and b.strip() and not options_equivalent(a, b), (values, a, b)


def _worked(st):
    (hint,) = [h for h in st.hints if h.kind == "worked_step"]
    assert hint.prompt_zh == st.action_zh, st
    if st.step_id == "s_matrix_blank":
        check_matrix(st)
        return st.expected_answer
    if st.options:
        assert st.expected_answer in st.options
        answer = st.options[st.expected_answer]
        _answers(list(st.options.values()), answer)
    else:
        answer = st.expected_answer
    assert answer in hint.prompt_zh, (st, answer)
    for sub in st.hints:
        if sub.kind == "sub_scaffold":
            _answers(list(sub.sub_options), sub.sub_expected)
    return answer


def _aligned(spec):
    answer = spec.final_answer
    assert answer and not is_bare_letter_answer(answer)
    opts = {o["key"]: o["text"] for o in spec.final_options}
    assert len(opts) == len(spec.final_options) == 4
    assert [o["text"] for o in spec.final_options if str(o["is_correct"]).lower() == "true"] == [
        answer
    ]
    last = conclusion(spec.steps)
    if last.options:
        assert opts == last.options and opts[last.expected_answer] == answer
    else:
        assert last.expected_answer == answer
    assert not check_inv5_spec(spec)
    assert all(_worked(st) for st in spec.steps)
    assert answer in last.hints[-1].prompt_zh


def test_bio_twenty_seed_full_symbolic_no_exemptions():
    registry = get_atlas_registry()
    layers = [_rows(k) for k in ("banks", "variants", "boss")]
    assert list(map(len, layers)) == [379, 708, 90]
    rows = [r for layer in layers for r in layer]
    diagnostic_kcs = [registry.get_kc(r["spec"]["sub_kc_id"]) for r in layers[0]]
    # Run one pass across layer boundaries. The gate accepts AtlasKcSpec
    # objects or factories, not a subject string.
    report = run_quality_gate(
        [*diagnostic_kcs, *[lambda seed, row=row: _sample(row, seed) for row in rows]],
        registry=registry,
        raw_bank_specs=[r["spec"] for r in rows],
        seed_count=N_SEEDS,
        full_symbolic=True,
        require_independent_solver=True,
        respect_baseline_exemptions=False,
    )
    assert report.seed_count == 20 and report.mode == "full_symbolic"
    assert set(report.stages) == {f"QG-{i}" for i in range(1, 8)} | {"QG-3b"}
    assert report.stages["QG-1"].checked == (len(diagnostic_kcs) + len(rows)) * N_SEEDS
    for label, stage in report.stages.items():
        assert stage.passed and not stage.errors and not stage.warnings, (
            label,
            stage.checked,
            stage.errors[:4],
            stage.warnings[:4],
        )
        print(
            label,
            "checked",
            stage.checked,
            "errors",
            len(stage.errors),
            "warnings",
            len(stage.warnings),
        )
    assert report.passed


def _progeny(female, male):
    return Counter("".join(sorted((a, b))) for a, b in product(female, male))


def _fraction(counts, key):
    return F(counts[key], sum(counts.values()))


def _self(pop, n=1, discard=None):
    for _ in range(n):
        kids = Counter()
        for gt, weight in pop.items():
            for child, mult in _progeny(gt, gt).items():
                if child != discard:
                    kids[child] += mult * weight
        pop = kids
    return pop


def _cross_pool(pop):
    gametes = "".join(gt * num for gt, num in pop.items())
    return _progeny(gametes, gametes)


def _both_loci(left="AaBb", right="AaBb"):
    for a, b, c, d in product(left[:2], left[2:], right[:2], right[2:]):
        yield "".join(sorted((a, c))) + "".join(sorted((b, d)))


def _sex_risk(mother, father, predicate):
    births = list(product(mother, father))
    return F(sum(predicate(egg, sperm) for egg, sperm in births), len(births))


def _pedigree_son(k, m):
    # Each carrier state has its own Mendelian segregation probabilities.
    # Tabulate every gamete pair, including daughters, before conditioning.
    probability = F(0)
    for (autosomal, wa), (linked, wx) in product(
        [("Aa", F(1, k)), ("AA", 1 - F(1, k))],
        [(("XB", "Xb"), F(1, m)), (("XB", "XB"), 1 - F(1, m))],
    ):
        for egg_a, sperm_a, egg_x, sperm_xy in product(autosomal, "Aa", linked, ("XB", "Y")):
            if sperm_xy == "Y" and ((egg_a == sperm_a == "a") != (egg_x == "Xb")):
                probability += wa * wx / 16
    return probability


def _equilibrium(d):
    # d equiprobable gametes in each pool. One carries the recessive allele.
    return _progeny("A" * (d - 1) + "a", "A" * (d - 1) + "a")


def _copy_labels(n, initial=1):
    # A duplex is a pair of strands, each heavy (1) or light (0).
    molecules = Counter({(1, 1): initial})
    for _ in range(n):
        daughters = Counter()
        for pair, count in molecules.items():
            for strand in pair:
                daughters[strand, 0] += count
        molecules = daughters
    return molecules


def _length_classes(n, initial=1):
    # Count abstract strands with 0, 1 or 2 ends at the target boundaries.
    molecules = Counter({(0, 0): initial})
    for _ in range(n):
        children = Counter()
        for pair, count in molecules.items():
            for strand in pair:
                children[strand, min(strand + 1, 2)] += count
        molecules = children
    return molecules


def _division(n):
    # Each tuple counts chromosome units, nuclear DNA molecules and sister
    # chromatids in ONE cell. Cytokinesis is a separate transition.
    def read(arms):
        return len(arms), sum(arms), sum(v for v in arms if v == 2)

    before = [1] * (2 * n)
    replicated = [2 * v for v in before]
    second = replicated[::2]

    def separate(arms):
        return [1 for k in arms for _ in range(k)]

    return {
        "G1": read(before),
        "S_end": read(replicated),
        "M_ana": read(separate(replicated)),
        "MI_ana": read(replicated),
        "MII_meta": read(second),
        "MII_ana": read(separate(second)),
        "spermatid": read(separate(second)[::2]),
    }


def _inheritance(c, p):
    """Enumerate the crosses, even where a reduced expression is available."""
    if c == "06022":
        return p.cohort * _fraction(_progeny(p.female, p.male), "aa")
    if c == "06031":
        pop = {"AA": p.pure, "Aa": p.het}
        return _fraction(_self(pop), "aa") - _fraction(_cross_pool(pop), "aa")
    if c in ("06032", "06033"):
        return _fraction(_self({"Aa": 1}, p.n, "aa" if c == "06033" else None), "Aa")
    if c == "06034":
        eggs = "a" * p.eggs + "A" * (10 - p.eggs)
        pollen = "a" * p.pollen + "A" * (10 - p.pollen)
        return _fraction(_progeny(eggs, pollen), "aa")
    if c == "06042":
        return prod(len(_progeny(g, g)) for g in ["Aa"] * p.n + ["AA"] * p.pure)
    if c == "06043":
        parents = []
        for a, b in product(("AA", "Aa", "aa"), ("BB", "Bb", "bb")):
            offspring = list(_both_loci(right=a + b))
            groups = Counter(("A" in gt, "B" in gt) for gt in offspring)
            if [groups[key] for key in product((True, False), repeat=2)] == [6, 2, 6, 2]:
                parents.append(offspring)
        (kids,) = parents
        return F(kids.count("aaBb"), len(kids)) * p.cohort
    if c == "06053":
        white = [g for g in _both_loci() if not ("A" in g and "B" in g)]
        fixed = [g for g in white if g[0] == g[1] and g[2] == g[3]]
        return p.white * F(len(fixed), len(white))
    if c == "06062":
        kids = _cross_pool({"Aa": p.het, "aa": p.pure})
        del kids["AA"]
        return _fraction(kids, "Aa")
    if c == "06063":
        return _fraction(_progeny("Aa", "A" * 100 + "a" * p.survive), "aa")
    if c == "06071":
        return len({tuple(sorted(pair)) for pair in product(range(p.n), repeat=2)})
    if c == "06073":
        gametes = {"AB": 100 - p.rate, "ab": 100 - p.rate, "Ab": p.rate, "aB": p.rate}
        return _fraction(gametes, "Ab") * p.n
    if c == "06092":
        return p.n * _sex_risk(("ZB", "W"), ("Zb", "Zb"), lambda a, b: a == "W" and b == "Zb")
    if c == "06093":
        return p.n * _sex_risk(
            ("Xa", "XA"), ("Xa", "YA"), lambda a, b: a.endswith("a") and b.endswith("a")
        )
    if c == "06102":
        kids = _progeny("Aa", "Aa")
        del kids["aa"]
        return p.total * _fraction(kids, "Aa")
    if c == "06103":
        return p.n * _sex_risk(("Xa", "XA"), ("XA", "Y"), lambda a, b: a == "Xa" and b == "Y")
    if c in ("06111", "06112"):
        events = Counter(int(not i) + int(not j) for i, j in product(range(p.i), range(p.j)))
        return _fraction(events, 2 if c == "06111" else 1)
    if c == "06113":
        return _pedigree_son(p.k, p.m)
    d = p.d if c == "06124" else isqrt(p.sq)
    counts = _equilibrium(d)
    if c == "06121":
        return _fraction(counts, "Aa")
    if c == "06124":
        return _fraction(counts, "aa")
    del counts["aa"]
    carrier = _fraction(counts, "Aa")
    if c == "06122":
        return carrier
    assert c == "06123"
    sibs = _progeny("Aa", "Aa")
    del sibs["aa"]
    return _fraction(sibs, "Aa") * carrier * _fraction(_progeny("Aa", "Aa"), "aa")


def _balance(c, p):
    """Reconstruct a quantity from inputs alone, with no access to 'ok'."""
    if c.startswith("06"):
        return _inheritance(c, p)
    if c in ("04041", "04042", "05031", "05034"):
        phase, index = {
            "04041": ("M_ana", 0),
            "04042": ("M_ana", 1),
            "05031": ("MII_ana", 0),
            "05034": ("MI_ana", 1),
        }[c]
        n = p.n if c == "05034" else p.diploid // 2
        return _division(n)[phase][index] * p.count
    if c == "05012":
        assert 0 < p.events <= p.tetrads
        return _division(p.tetrads)["MI_ana"][2]
    if c == "05023":
        return sum(1 for _ in product(*(["Aa"] * p.n + ["A"] * p.homo)))
    if c == "05072":
        # After mitosis each daughter receives hybrid duplexes. Each
        # secondary spermatocyte can put every labelled chromatid into one
        # product. At least one product in EACH pair then carries label.
        labelled = _copy_labels(1)
        assert labelled == {(1, 0): 2} and p.n >= 1
        secondary_per_founder = sum(labelled.values()) * 2
        return p.founders * secondary_per_founder
    if c == "07033":
        return _fraction(_copy_labels(p.n, p.m), (1, 0))
    if c == "07041":
        return sum(p.m * sum(_copy_labels(t).values()) for t in range(p.n))
    if c == "07062":
        starts = range(p.head + 1, p.stop, 3)
        assert starts[-1] + 3 == p.stop
        return len(starts)
    if c == "07064":
        coding_positions = range(0, 3 * p.n, 3)
        return 2 * (sum(3 for _ in coding_positions) + 3 + p.intr)
    if c == "07122":
        alleles = "AA" * p.homo + "Aa" * p.het + "aa" * (100 - p.homo - p.het)
        assert len(alleles) == 200
        return F(100 * alleles.count("A"), len(alleles))
    if c == "07123":
        genotypes = ["Aa"] * p.hetero + ["AA"] * (100 - p.aa - p.hetero)
        return F(sum(g.count("a") for g in genotypes), 2 * len(genotypes))
    if c == "10022":
        # Discrete search on the parabola, independent of the K/2 identity.
        optimum = max(range(p.stock + 1), key=lambda n: n * (p.cap - n))
        assert 0 < optimum < p.stock
        return p.stock - optimum
    if c == "12063":
        return _length_classes(p.n, p.m)[2, 2]
    if c == "12064":
        return sum(len(pair) * qty for pair, qty in _length_classes(p.n - 1, p.initial).items())
    quantities = {
        "01023": lambda: F(p.count, p.factor * p.factor),
        "01062": lambda: 128 * p.n - 18 * (p.n - p.m) - 2 * p.r,
        "01063": lambda: 125 * p.n - (18 * p.n + 2 * p.bridges),
        "01064": lambda: p.n - (p.o - 1),
        "01073": lambda: (p.n - 1) - (p.n - p.parts),
        "02032": lambda: p.start + p.gain - p.loss,
        "02062": lambda: sum(p.cycles for _ in range(p.count)),
        "02092": lambda: F(p.ml, 2) - F(p.blank, 2),
        "02093": lambda: F(p.end - p.start, 3 - 1),
        "03042": lambda: F(p.oxygen, 6) + F(p.carbon - p.oxygen, 2),
        "03043": lambda: p.rise + p.shrink,
        "03051": lambda: F(p.carbon, 2) - (F(p.carbon - p.oxygen, 2) + F(p.oxygen, 6)),
        "03061": lambda: F(p.distance, p.front),
        "03071": lambda: 2 * p.fixed - p.used,
        "03073": lambda: p.start + 2 * p.fixed,
        "03082": lambda: p.net + p.resp,
        "03083": lambda: F(p.light - p.start, 2) + F(p.start - p.dark, 2),
        "03093": lambda: p.gross + p.drop - (p.resp + 4),
        "03102": lambda: p.start - p.end,
        "04012": lambda: p.initial * prod(2 for _ in range(p.rounds)),
        "04033": lambda: F(p.early, 500) * p.cycle,
        "07023": lambda: F(100 - p.a - p.t, 2),
        "07024": lambda: 2 * p.bp + F(p.gc, 100) * p.bp,
        "07043": lambda: prod(len("ATGC") for _ in range(p.fixed, p.bp)),
        "07052": lambda: len(range(p.a, p.b + 1)),
        "07071": lambda: sum(p.ribo for _ in range(p.rna)),
        "07102": lambda: F(p.total, p.types),
        "08023": lambda: sum(2 + 2 + 2 * p.red + 2 for _ in range(p.n)),
        "08043": lambda: p.rest + p.peak,
        "08052": lambda: F(p.distance, p.ms),
        "08111": lambda: p.produce - p.emit,
        "09024": lambda: p.start - (p.cross - p.days),
        "09043": lambda: (p.nerve - p.both) + (p.hormone - p.both),
        "09083": lambda: 100 * F(p.rooted, p.total),
        "10011": lambda: p.birth + p.imm - p.death - p.em,
        "10012": lambda: F(sum((p.inside, p.upper, p.left)), 2),
        "10013": lambda: F(p.marked, p.found) * p.recap,
        "10021": lambda: p.start * prod([2] * p.n),
        "10023": lambda: p.start * F(p.rise, 10) * F(p.drop, 10),
        "10032": lambda: F(p.count, p.grid) * 400,
        "10071": lambda: p.intake - p.feces,
        "10072": lambda: p.assim - p.resp,
        "10081": lambda: F(p.high, p.low),
        "10082": lambda: F(p.total * p.part, 10) * 5 + F(p.total * (10 - p.part), 10) * 25,
        "10083": lambda: p.fixed + p.feed,
        "11011": lambda: (p.total - p.alcohol) * 2 * 3,
        "11032": lambda: F(sum([p.first, p.second, p.third]), 3),
        "11033": lambda: (p.allcells - p.dead - 2 * p.pairs) + p.pairs,
        "11062": lambda: p.a + p.b,
        "11091": lambda: F(p.volume, p.cells * 2**p.rounds),
        "12022": lambda: sum(p.cuts for _ in range(p.circles)),
        "12023": lambda: p.pairs * 2 * (2 * p.n + p.tail),
        "12032": lambda: (p.x + p.y - p.both) - p.y,
        "12071": lambda: len(range(p.right, p.left - 1, -1)),
        "12072": lambda: p.paired + p.extra,
        "12073": lambda: 100 * F(p.g + p.c, 40),
        "12074": lambda: p.left + p.right - p.common,
        "12082": lambda: p.original - p.short,
    }
    return quantities[c]()


def test_all_bio_numeric_cartesian_answers_recomputed_from_inputs():
    totals = Counter()
    for row in _rows("banks"):
        s = row["spec"]
        pool = s["variant_pool"]
        if pool["mode"] != "cartesian":
            assert s["symbolic_proof_mode"] == "rubric_and_audit"
            continue
        assert s["symbolic_proof_mode"] in {"plugin_proved", "sympy_proved"}
        assert s["reference_solver"] and s["final_answer_template"] == "{ok}"
        c = _code(s["sub_kc_id"])
        keys = tuple(pool["params"])
        fields = set(re.findall(r"\{([a-z_][a-z_0-9]*)\}", s["stem_zh_template"]))
        assert fields and not fields.intersection({"ok", "w1", "w2", "w3"})
        seen = set()
        enumerated = _enumerate_full_variant_envs(pool)[0]
        expected_inputs = set(product(*(pool["params"][k] for k in keys)))
        for env, _, valid, _ in enumerated:
            assert valid, (c, env)
            raw = {k: env[k] for k in keys}
            expected_inputs.remove(tuple(raw.values()))
            given = {k: env[k] for k in sorted(fields)}
            signature = tuple(given.values())
            assert signature not in seen, (c, given)
            seen.add(signature)
            exact = _balance(c, SimpleNamespace(**given))
            answers = [F(str(env[k])) for k in ("ok", "w1", "w2", "w3")]
            assert answers[0] == exact, (c, raw, answers[0], exact)
            assert len(set(answers)) == 4, (c, raw, answers)
            if c in (
                "06032",
                "06033",
                "06062",
                "06113",
                "06121",
                "06122",
                "06123",
                "06124",
                "07033",
                "10081",
            ):
                assert 0 < exact < 1
            if c in ("06121", "06122", "06123"):
                assert env["sq"] == raw["d"] ** 2
            if c in ("04041", "04042", "05031"):
                assert env["diploid"] == 2 * raw["n"]
            if c == "07102":
                assert env["total"] == raw["types"] * raw["groups"]
            if c == "08052":
                assert env["distance"] == raw["ms"] * raw["speed"]
            if c == "09024":
                assert env["cross"] == raw["days"] + raw["again"]
            if c == "11032":
                assert 3 * exact == raw["first"] + env["second"] + env["third"]
            if c == "11091":
                assert env["cells"] == 2 ** raw["stage"]
            totals[c] += 1
        assert not expected_inputs
    assert len(totals) >= 97 and sum(totals.values()) >= 6423
    print("raw numerical models", len(totals), "Cartesian cases", sum(totals.values()))


def _number(value):
    s = value.strip("$ ")
    pair = re.fullmatch(r"\\frac\{(\d+)\}\{(\d+)\}", s)
    if pair:
        return F(*map(int, pair.groups()))
    return F(s)


def _transcription(sequence):
    pairs = {"A": "U", "C": "G", "G": "C", "T": "A"}
    return "".join(pairs[base] for base in sequence)


def _chain_extension(template):
    assert set(template) == {3, 5}
    daughter = template[::-1]
    return f"3′端、向{'右' if daughter.index(3) == 1 else '左'}"


def _template_oracle(code, sp, unseen):
    q = sp.stem_zh
    nums = [int(x) for x in re.findall(r"\d+", q)]
    answer = sp.correct_zh
    if code in {"m6.k2", "u07.t02.s2"}:
        (strand,) = re.findall(r"[ACGT]{6}", q)
        if "编码链" in q:
            expected = strand[::-1].replace("T", "U")
        else:
            expected = _transcription(strand[::-1] if "5′ 到 3′ 写为" in q else strand)
        assert answer == sp.correct_en == expected
        return
    if code == "m6.k4":
        if unseen:
            (codon,) = re.findall(r"[ACGU]{3}", q)
            complementary = codon.translate(str.maketrans("AUCG", "UAGC"))
            assert answer == f"$5'$-{complementary[::-1]}-$3'$"
        else:
            assert "UGA" in q and "释放因子" in answer
        return
    if code == "m6.k3":
        n = int(re.search(r"(\d+) 轮", q)[1])
        molecules = _copy_labels(n)
        if unseen:
            expected = F(sum(sum(k) * v for k, v in molecules.items()), 2 * sum(molecules.values()))
        else:
            expected = _fraction(molecules, (1, 0))
    elif code == "m4.k2":
        (count,) = nums
        expected = count // 4 if unseen else _division(count)["MI_ana"][2]
    elif code == "m4.k3":
        (count,) = nums
        expected = _division(count // 2)["MII_meta" if unseen else "MI_ana"][0 if unseen else 1]
    elif code == "u05.t03.s1":
        n = nums[-1] // 2
        chrom, dna, sisters = _division(n)["MII_meta" if unseen else "MII_ana"]
        assert list(map(int, re.findall(r"\d+", answer))) == [chrom, sisters, dna]
        return
    elif code == "m5.k2":
        d = nums[-1]
        pop = {"AA": d - 1, "Aa": 1}
        expected = _fraction(_cross_pool(pop) if unseen else _self(pop), "aa")
    elif code == "m5.k4":
        kids = _progeny("Aa", "Aa")
        if unseen:
            assert int(answer.split()[0]) == nums[0] * _fraction(kids, "AA")
            return
        del kids["AA"]
        expected = _fraction(kids, "Aa")
    elif code == "m5.k6":
        counts = _equilibrium(isqrt(nums[-1]) if unseen else nums[-1])
        if not unseen:
            del counts["aa"]
        expected = _fraction(counts, "Aa")
    elif code == "u06.t03.s1":
        pop = dict(zip(("AA", "Aa", "aa"), nums, strict=True))
        expected = _fraction(_cross_pool(pop) if unseen else _self(pop), "aa")
    elif code == "u06.t03.s3":
        kept = _self({"Aa": 1}, nums[0], "aa")
        expected = _fraction(_self(kept), "aa") if unseen else _fraction(kept, "Aa")
    elif code == "u06.t06.s2":
        if unseen:
            left, right = re.findall(r"(?<=为 )[AaBb]{2}", q)
            kids = Counter(g for g in _both_loci() if g[:2] != left and g[2:] != right)
            expected = _fraction(kids, "AaBb")
        else:
            lethal = "aa" if "只有 aa" in q else "AA"
            first = _self({"Aa": 1}, discard=lethal)
            kids = _cross_pool(first)
            del kids[lethal]
            expected = _fraction(kids, "Aa")
    elif code == "u06.t11.s2":
        i, j = nums[1::2]
        events = [int(not a) + int(not b) for a, b in product(range(i), range(j))]
        expected = F(sum(t >= 1 if unseen else t == 1 for t in events), len(events))
    elif code == "u06.t12.s2":
        kids = _equilibrium(isqrt(nums[1]))
        del kids["aa"]
        expected = _fraction(kids, "Aa")
        if unseen:
            expected *= _fraction(_progeny("Aa", "Aa"), "aa")
    elif code == "u12.t06.s3":
        n = nums[-1]
        lengths = _length_classes(n)
        expected = sum(lengths.values()) if unseen else lengths[2, 2]
    else:
        return
    assert _number(answer) == _number(sp.correct_en) == expected, (code, q, answer, expected)


def _shared_diagnostic_oracle(item):
    """Check the public subject-level questions that do not use a dedicated KC."""
    q = item.prompt_zh
    a = item.options[item.correct_answer]
    check = item.checker.split(".")[-1]
    numbers = list(map(int, re.findall(r"\d+", q)))
    if check == "check_selfing_vs_random":
        pop = {"AA": 1, "Aa": 2}
        expected = _fraction(_cross_pool(pop) if "自由交配" in q else _self(pop), "aa")
    elif check == "check_lethal_renorm":
        expected = _fraction(_self({"Aa": 1}, discard="AA"), "Aa")
    elif check == "check_hardy_weinberg":
        inhabitants = _equilibrium(numbers[-1])
        del inhabitants["aa"]
        expected = _fraction(inhabitants, "Aa")
    elif check == "check_semiconserv_rep":
        rounds = int(re.search(r"复制 \$(\d+)\$", q)[1])
        expected = _fraction(_copy_labels(rounds), (1, 0))
    elif check == "check_free_dntp_and_isotope":
        m, n = numbers
        expected = (sum(_copy_labels(n).values()) - 1) * m
    elif check == "check_pedigree_cond_prob":
        expected = _fraction(_self({"Aa": 1}, discard="aa"), "Aa")
    elif check == "check_two_trait_prob":
        auto = list(_progeny("Aa", "Aa").elements())
        sex = list(product("01", "0-"))
        risk = [(g == "aa") != (m == "1" and f == "-") for g, (m, f) in product(auto, sex)]
        expected = F(sum(risk), len(risk))
    elif check == "check_net_gross_photo":
        expected = sum(numbers)
    elif check == "check_logistic_k_half":
        k = numbers[-1]
        expected = max(range(k + 1), key=lambda n: n * (k - n))
    elif check == "check_base_pairing":
        dna = "".join(re.findall("[ATCG]{3}", q))
        assert len(dna) == 6
        assert a == "5'-" + _transcription(dna[:3]) + " " + _transcription(dna[3:]) + "-3'"
        return
    elif check == "check_division_counts":
        chrom, dna, sisters = _division(numbers[-1] // 2)["MI_ana"]
        assert [int(x) for x in re.findall(r"\d+", a)] == [chrom, sisters, dna]
        return
    elif check == "check_peptide_stoich":
        total, chains = numbers
        assert a == f"均为 {total - chains}"
        return
    elif check == "check_epistasis_and_linkage":
        ratio = re.search(r"\$(\d+(?::\d+)+)\$", q)[1]
        parental = tuple(map(int, ratio.split(":")))

        def partition(children, group):
            counts = _phenotypes(children)
            both, only_a, only_b, neither = [counts[k] for k in product((True, False), repeat=2)]
            return [
                (both, only_a + only_b + neither),
                (both, only_a + only_b, neither),
                (both + only_a, only_b, neither),
            ][group]

        (group,) = [g for g in range(3) if partition(_both_loci(), g) == parental]
        assert tuple(map(int, a.split(":"))) == _ratio(*partition(_both_loci(right="aabb"), group))
        return
    elif check == "check_respiration_ratio":
        assert _ratio(3, 3 * (4 - 3)) == tuple(map(int, a.split(":")))
        return
    elif check == "check_resp_liquid_drop":
        assert _ratio(6 + 2, 6) == tuple(map(int, a.split(":")))
        return
    elif check == "check_action_potential":
        assert "K⁺ 协助扩散外流" in a and "Na⁺ 协助扩散内流" in a
        return
    elif check == "check_calvin_and_light_shift":
        assert "C₃ 上升" in a and "C₅ 下降" in a
        return
    elif check == "check_trophic_energy_bounds":
        assert a == f"{numbers[-1] / F(1, 5) ** 2} kJ"
        return
    elif check == "check_pcr_cycles_and_primer":
        n = numbers[-1]
        population = _length_classes(n)
        assert list(map(int, re.findall(r"\d+", a))) == [
            population[2, 2],
            2 * (sum(population.values()) - 1),
        ]
        return
    elif check == "check_galvanometer_deflection":
        assert a == "偏转 1 次"
        return
    elif check == "check_concept_rubric":
        assert "单一变量" in a and "无关变量" in a
        return
    else:
        assert check in {
            "check_microbe_dilution_count",
            "check_double_digest_electrophoresis",
        }, check
        return
    assert F(a) == expected, (check, q, a, expected)


def test_observation_material_is_self_contained():
    records = set()
    for row in _rows("banks"):
        s = row["spec"]
        pool = s["variant_pool"]
        if pool["mode"] != "scenario_cartesian":
            continue
        first = set()
        for sc in pool["scenarios"]:
            first.add(next(_split_claims(sc["sc"], sc["ok"]))[0])
        assert len(first) >= 3
        intros = {q.split("。", 1)[0] for q in first}
        assert len(intros) >= 2
        assert all("。" in q and q.endswith("？") for q in first)
        assert all(len(intro) >= 10 for intro in intros)
        assert not records.intersection(intros), (s["sub_kc_id"], intros)
        records.update(intros)
        single = [sc for sc in pool["scenarios"] if not sc["ok"].startswith("①")]
        assert single, s["sub_kc_id"]
        for sc in single:
            assert sc["sc"] in first
            _answers([sc[k] for k in ("ok", "w1", "w2", "w3")], sc["ok"])
        for sc in pool["scenarios"]:
            prompt = [q for q, a in _split_claims(sc["sc"], sc["ok"])]
            assert len(prompt) == len(set(prompt)), prompt
            assert sc["follow"] not in prompt
    assert len(records) >= 2 * 282
    capstones = [r["spec"]["steps"][0]["prompt_zh"] for r in _rows("boss")]
    assert len(set(capstones)) == 90 and all(len(x) >= 32 and "①" not in x for x in capstones)


def test_diagnostic_and_bilingual_templates():
    assert len(TEMPLATES) == 86
    for key, fn in TEMPLATES.items():
        for unseen, seed in product((False, True), range(N_SEEDS)):
            spec = fn(random.Random(seed), unseen=unseen)
            _template_oracle(key.removeprefix("h_bio."), spec, unseen)
            for i, correct in enumerate((spec.correct_zh, spec.correct_en)):
                _answers([correct, *[d[i] for d in spec.distractors]], correct, "en" if i else "zh")
            assert len(spec.steps_zh) == 3 and all(spec.steps_zh)
    reg = get_atlas_registry()
    seen_shared_checkers: set[str] = set()
    for kc, seed in product(_kcs(), range(N_SEEDS)):
        item = render_diagnostic_item(kc, seed)
        _answers(list(item.options.values()), item.options[item.correct_answer])
        if kc not in TEMPLATES:
            kc_spec = reg.get_kc(kc)
            chk = str(kc_spec.verifier_binding.get("checker") or "")
            if chk not in seen_shared_checkers:
                seen_shared_checkers.add(chk)
                for fb_seed in range(N_SEEDS):
                    fallback_item = render_diagnostic_item(
                        kc,
                        fb_seed,
                        kc_meta={
                            "subject_id": "h_bio",
                            "name_zh": kc_spec.name_zh,
                            "verifier_binding": kc_spec.verifier_binding,
                            "misconception_codes": list(kc_spec.misconception_codes),
                        },
                    )
                    _shared_diagnostic_oracle(fallback_item)
                    _answers(
                        list(fallback_item.options.values()),
                        fallback_item.options[fallback_item.correct_answer],
                    )


def _split_claims(question, answer):
    # Composite options are conjunctions. Numbered components must have
    # one stable answer everywhere, even in a different order or family.
    markers = "①②③④"
    if not answer.startswith("①"):
        yield question, answer
        return
    parts = re.split("[①②③④]", question)[1:]
    values = re.split("[①②③④]", answer)[1:]
    assert len(parts) == len(values) >= 2
    assert (
        "".join(ch for ch in question if ch in markers)
        == "".join(ch for ch in answer if ch in markers)
        == markers[: len(parts)]
    )
    for q, a in zip(parts, values, strict=True):
        yield q.strip(), a.strip()


@lru_cache(maxsize=1)
def _scenario_choices():
    facts = {}
    explanations = {}
    singles = defaultdict(set)

    def record(q, correct, alternatives, reason=None):
        if reason is not None:
            parts = list(_split_claims(q, reason))
            assert len(parts) == len(list(_split_claims(q, correct)))
            for part, basis in parts:
                assert len(basis) >= 8 and basis.endswith("。"), (part, basis)
                assert explanations.setdefault(part, basis) == basis, (
                    part,
                    basis,
                    explanations[part],
                )
        for part, answer in _split_claims(q, correct):
            assert facts.setdefault(part, answer) == answer, (part, answer, facts[part])
        for wrong in alternatives:
            distractors = list(_split_claims(q, wrong))
            assert any(facts[p] != v for p, v in distractors), (q, wrong)
            for p, v in distractors:
                if facts[p] != v:
                    singles[p].add(v)

    for layer in ("banks", "variants", "boss"):
        for row in _rows(layer):
            s = row["spec"]
            for sc in s["variant_pool"].get("scenarios", ()):
                record(sc["sc"], sc["ok"], [sc["w1"], sc["w2"], sc["w3"]], sc["reason"])
                record(sc["follow"], sc["affirm"], [sc["alternate"]])
            for step in s["steps"] + s["unseen_transfer"]["steps"]:
                if step["step_id"] == "s_matrix_blank":
                    matrix_answers(step["prompt_zh"], step["options"], step["expected_answer"])
                    continue
                if step["options"] and step["prompt_zh"] != "{sc}":
                    correct = step["options"][step["expected_answer"]]
                    suffix = f"因此选择“{correct}”。"
                    assert step["action_zh"].endswith(suffix)
                    record(
                        step["prompt_zh"],
                        correct,
                        [x for x in step["options"].values() if x != correct],
                        step["action_zh"].removesuffix(suffix),
                    )
                sub = step["hints"][1]
                if sub["prompt_zh"] != "{follow}":
                    record(
                        sub["prompt_zh"],
                        sub["sub_expected"],
                        [x for x in sub["sub_options"] if x != sub["sub_expected"]],
                    )
    assert facts.keys() == singles.keys()
    for prompt, correct in facts.items():
        _answers([correct, *sorted(singles[prompt])], correct)
    assert facts.keys() == explanations.keys(), sorted(set(facts) - explanations.keys())[:10]
    return facts, singles, explanations


def _scenario_evidence():
    return _scenario_choices()[0]


def test_bio_single_choices_resist_length_cues():
    # Compare the claims in numbered options separately. Padding from other
    # claims can hide an outlier when the complete options are compared.
    facts, wrong, _ = _scenario_choices()
    outliers = {
        q: (v, wrong[q])
        for q, v in facts.items()
        if len(v) >= 10 and 5 * len(v) > 7 * max(map(len, wrong[q]))
    }
    assert not outliers, (len(outliers), list(outliers.items())[:4])


def test_bio_options_separate_competing_interpretations_of_evidence():
    facts, wrong, reasons = _scenario_choices()

    def question(answer):
        (q,) = [p for p, v in facts.items() if v == answer]
        return q

    q = question("甲组有叶绿体成分也有线粒体成分")
    assert not {"甲组只含叶绿体", "甲组不含线粒体成分"} <= wrong[q]
    assert all(any(word in w for w in wrong[q]) for word in ("纯", "数量", "完整"))
    assert all(word in reasons[q] for word in ("纯", "数量", "完整"))
    q = question("甲组受抑制可恢复，乙组可能已变性")
    assert all(word in reasons[q] for word in ("底物", "结构", "肽键"))
    q = question("乙可能有更多脂肪参与氧化")
    assert all(word in reasons[q] for word in ("空白", "0.7", "呼吸商"))
    q = question("遗传信息的来源与接收关系")
    assert "遗传信息来源还是" not in q and "个体大小" not in wrong[q]
    q = question("未加检测试剂的同种果汁")
    assert q == "对深色果汁做显色鉴定时，应额外保留什么对照？"
    assert any("另一种" in option for option in wrong[q])
    assert "颜色" in reasons[q] and "同种" in reasons[q]


def test_revised_bio_variants_fit_offline_shards():
    from scripts.sync_cloud_assets import MAX_SHARD_BYTES, _validate_hydrated_rows

    files = sorted((PACKS / "variants").glob("h_bio_part*.jsonl.gz"))
    assert files
    for path in files:
        assert 0 < path.stat().st_size <= MAX_SHARD_BYTES, path
    _validate_hydrated_rows(_rows("variants"), asset_id="h_bio/variants", kind="variants")


@pytest.mark.parametrize("layer", ["banks", "variants", "boss"])
def test_bio_choices_distinguish_evidence_from_figure_decoration(layer):
    irrelevant = re.compile(
        r"图中文字的颜色|记录表的总页数|样本标签的字体大小|曲线颜色|箭头使用的颜色|标注文字所占宽度"
        r"|目镜外壳的颜色|记录用笔的颜色|图中颜色的喜好|刻度颜色|比较底物包装体积|冷却装置的颜色"
        r"|套袋的颜色|标签的文字长度|供体容器的编号|已知颜色名称|器具颜色|培养容器的外形"
    )
    for row in _rows(layer):
        spec = row["spec"]
        for field, value in _strings(spec):
            assert not irrelevant.search(value), (spec["sub_kc_id"], field, value)


def test_bio_matrix_grading_after_shuffle():
    """A 1:2:1 count alone cannot identify the parents of each allele."""
    k = "h_bio.u06.t01.s1"
    registry = get_atlas_registry()
    binding = registry.get_kc(k).verifier_binding
    shown, _ = _prepare_problem_spec(registry.get_sub_kc_bank_spec(k, seed=0), seed=5)
    step = shown.steps[-1]
    assert step.step_id == "s_matrix_blank" and step.answer_type == "short"
    assert step.expected_answer in step.hints[-1].prompt_zh
    tree = offline_tutor_store.get_tutor_tree(k)
    (branch,) = [b for b in tree["step_branches"] if b["step_id"] == step.step_id]
    assert (
        branch
        == tree["step_branch_index"][step.step_id]
        == offline_tutor_store.get_step_branch(k, step.step_id)
    )
    errors = {}
    check_matrix(step)
    expected = tuple("".join(sorted(pair)) for pair in product("Dd", repeat=2))
    choices = [
        [v.strip() for v in step.options[key].split("|")] for key in ("g11", "g12", "g21", "g22")
    ]
    assert all(sorted(opts) == ["DD", "Dd", "dd"] for opts in choices)
    for cells in product(*choices):
        answer = r"\begin{bmatrix}%s & %s \\ %s & %s\end{bmatrix}" % cells
        code = ""
        if cells != expected:
            code = (
                "hb_mendel_hypo_deduct_step_err"
                if sorted(cells) == sorted(expected)
                else "hb_concept_wording_causal_gap"
            )
        result = _grade_step_answer(
            expected_answer=step.expected_answer,
            user_answer=answer,
            answer_type=step.answer_type,
            options=step.options,
            distractor_misconceptions=step.distractor_misconceptions,
            step_checker=step.checker,
            kc_default_checker=binding["checker"],
            kc_default_plugin=binding["plugin"],
            subject_id=shown.subject_id,
            prompt_zh=step.prompt_zh,
            language="zh",
        )
        assert result.is_correct == (not code), (k, answer, result)
        assert result.misconception_code == code, (k, answer, result)
        if code:
            assert result.grading_tier == "stem_distractor"
            errors[answer] = code
        else:
            assert answer == step.expected_answer
    assert len(errors) == 80 and errors == step.distractor_misconceptions
    assert "随机结合" in step.prompt_zh and "等比例" in step.prompt_zh
    for code in set(errors.values()):
        assert code in MISCONCEPTION_TAXONOMY
        question = offline_tutor_store.get_misconception_branch(k, code)["socratic_zh"]
        assert question.endswith("？") and step.expected_answer not in question


def test_no_full_distractor_is_a_valid_combination():
    facts = _scenario_evidence()
    assert len(facts) == 3589
    assert all(q.endswith("？") and a for q, a in facts.items())
    print("atomic questions", len(facts))


@pytest.mark.parametrize("layer", ["banks", "variants", "boss"])
def test_cartesian_choices_and_worked_transfer_alignment(layer):
    count = 0
    for row in _rows(layer):
        s = row["spec"]
        kid = s["sub_kc_id"]
        assert s["name_zh"] == _kcs()[kid]["name_zh"]
        assert s["final_answer_template"] == "{ok}"
        assert s["supports_unseen_transfer"]
        assert {c["answer_value"]: c["text_zh"] for c in s["eedi_choices"]} == {
            a["key"]: a["text"] for a in s["final_options"]
        }
        assert [c["text_zh"] for c in s["eedi_choices"] if c["is_correct"]] == ["{ok}"]
        transfer = s["unseen_transfer"]
        assert transfer["final_answer"] == transfer["expected_answer"]
        last = transfer["steps"][-1]
        assert last["prompt_zh"] == transfer["stem_zh"]
        assert last["options"] == {o["key"]: o["text"] for o in transfer["final_options"]}
        assert last["options"][last["expected_answer"]] == transfer["final_answer"]
        assert last["action_zh"] == transfer["action_zh"]
        for step in s["steps"] + transfer["steps"]:
            (worked,) = [h for h in step["hints"] if h["kind"] == "worked_step"]
            assert worked["text_zh"] == worked["prompt_zh"] == step["action_zh"]
            if step["step_id"] == "s_matrix_blank":
                matrix_answers(step["prompt_zh"], step["options"], step["expected_answer"])
                assert step["expected_answer"] in worked["text_zh"]
            elif step["options"]:
                assert step["options"][step["expected_answer"]] in worked["text_zh"]
        ut = _normalize_raw_transfer_entry(transfer, atlas_kc_id=kid, subject_id="h_bio")
        assert ut is not None
        _aligned(ut)
        main = [step for step in s["steps"] if step["step_id"] != "s_matrix_blank"]
        conclusion_step = main[-1]
        numeric = s["variant_pool"]["mode"] == "cartesian"
        if numeric:
            assert conclusion_step["answer_type"] == "numeric"
            assert conclusion_step["expected_answer"] == "{ok}"
            assert "{ok}" in conclusion_step["action_zh"] == s["concept_rubric"][1]["point_zh"]
        else:
            assert conclusion_step["answer_type"] == "choice"
            assert conclusion_step["action_zh"] == "{reason}因此选择“{ok}”。"
        for env, _, valid, _ in _enumerate_full_variant_envs(s["variant_pool"])[0]:
            assert valid
            values = [str(env[k]) for k in ("ok", "w1", "w2", "w3")]
            _answers(values, values[0])
            assert not is_bare_letter_answer(values[0])
            if not numeric:
                _answers([env["affirm"], env["alternate"]], env["affirm"])
                assert env["follow"] and env["reason"]
            count += 1
        reasons = {sc["sc"]: sc["reason"] for sc in s["variant_pool"].get("scenarios", [])}
        for seed in range(N_SEEDS):
            sample = _sample(row, seed)
            _aligned(sample)
            if reasons:
                step = conclusion(sample.steps)
                assert (
                    step.action_zh == reasons[step.prompt_zh] + f"因此选择“{sample.final_answer}”。"
                )
    print(layer, "Cartesian cases", count)


def test_offline_public_readers_reach_original_keys_and_all_steps():
    store = offline_tutor_store
    kc = _kcs()
    variants = defaultdict(list)
    bosses = defaultdict(list)
    for row in _rows("variants"):
        variants[row["sub_kc_id"]].append(row)
    for row in _rows("boss"):
        bosses[row["unit_id"]].append(row)
    for k in kc:
        assert store.get_variant_specs(k) == variants[k]
    for unit in {v["unit_id"] for v in kc.values()}:
        assert store.get_unit_boss_problems("h_bio", unit) == bosses[unit]
    for lesson in _rows("feynman"):
        assert store.get_feynman_card(lesson["sub_kc_id"]) == lesson
    for tr in _rows("trees"):
        assert store.get_tutor_tree(tr["sub_kc_id"]) == tr
    for layer in ("banks", "variants", "boss"):
        for row in _rows(layer):
            spec = row["spec"]
            for st in spec["steps"] + spec["unseen_transfer"]["steps"]:
                k = st["kc_id"]
                assert store.get_step_branch(k, st["step_id"])
                for code in st["distractor_misconceptions"].values():
                    assert store.get_misconception_branch(k, code)
    for deck in _rows("whiteboard_frames"):
        for k in deck["sub_kc_ids"]:
            assert store.get_whiteboard_frames(k) == deck


def test_catalog_topic_tree_and_compiled_frame_links():
    units = sorted((SUBJECT / "units").glob("u*.json"))
    assert len(units) == 12 and all(p.stat().st_size <= 60 * 1024 for p in units)
    kc = _kcs()
    plan = _json(SUBJECT / "curriculum_plan.json")
    topics = {}
    for unit in plan["units"]:
        ids = [k for k, v in kc.items() if v["unit_id"] == unit["unit_id"]]
        codes = {m for k in ids for m in kc[k]["misconception_codes"]}
        assert set(unit["misconception_alerts"]) <= codes
        assert set(ids) == {v for tier in unit["kc_tiers"].values() for v in tier}
        topics.update({t["topic_id"]: t["title_zh"] for t in unit["topics"]})
    assert len(kc) == 379 and len(topics) == 115
    banks = {r["spec"]["sub_kc_id"]: r["spec"] for r in _rows("banks")}
    lessons = {r["sub_kc_id"]: r for r in _rows("feynman")}
    trees = {r["sub_kc_id"]: r for r in _rows("trees")}
    assert kc.keys() == lessons.keys() == trees.keys() == banks.keys()
    assert len(_rows("feynman")) == len(_rows("trees")) == len(kc)
    expected_steps = defaultdict(set)
    for layer in ("banks", "variants", "boss"):
        for row in _rows(layer):
            s = row["spec"]
            for st in s["steps"] + s["unseen_transfer"]["steps"]:
                expected_steps[st["kc_id"]].add(st["step_id"])
    order = {kid: i for i, kid in enumerate(kc)}
    for k, meta in kc.items():
        for code in meta["misconception_codes"]:
            prior = MISCONCEPTION_TAXONOMY[code]["prerequisite_atlas_id"]
            assert order[prior] <= order[k], (k, code, prior)
        lesson = lessons[k]
        assert meta["name_zh"] == lesson["name_zh"] == banks[k]["name_zh"]
        assert meta["verifier_binding"]["checker"] == banks[k]["verifier_checker"]
        tr = trees[k]
        assert tr["step_branch_index"] == {b["step_id"]: b for b in tr["step_branches"]}
        assert tr["misconception_index"] == {
            b["code"]: b for b in tr["misconception_socratic_branches"]
        }
        assert set(tr["step_branch_index"]) == expected_steps[k]
        for step_id, branch in tr["step_branch_index"].items():
            assert offline_tutor_store.get_step_branch(k, step_id) == branch
        for misc, branch in tr["misconception_index"].items():
            validate_misconception_metadata(misc, context_id=k)
            assert offline_tutor_store.get_misconception_branch(k, misc) == branch
        assert set(tr["misconception_index"]) == {p["code"] for p in lesson["top3_pitfalls_zh"]}
        assert set(meta["misconception_codes"]) <= set(tr["misconception_index"])
        assert len(tr["misconception_index"]) == 3
        assert lesson["intuition_30s_zh"] in tr["step_branch_index"]["s1"]["why_this_step_zh"]
        assert (
            lesson["boundary_counterexample_zh"]
            in tr["step_branch_index"]["s2"]["why_this_step_zh"]
        )
    for row in _rows("boss"):
        ids = row["fused_sub_kc_ids"]
        assert len(ids) == len(set(ids)) >= 3
        assert row["spec"]["fused_sub_kc_ids"] == ids
        assert all(kc[k]["unit_id"] == row["unit_id"] for k in ids)
    seen = []
    frame_count = 0
    for r in _rows("whiteboard_frames"):
        assert topics[r["topic_id"]] == r["topic_name_zh"]
        ids = r["sub_kc_ids"]
        assert set(ids) == {k for k, v in kc.items() if v["topic_id"] == r["topic_id"]}
        seen.extend(ids)
        frames = r["frames"]
        indices = list(range(1, len(frames) + 1))
        assert [f["frame_index"] for f in frames] == indices
        frame_count += len(frames)
        card = r["formula_anatomy_card"]
        trap = card["top_trap"]
        assert any(
            lessons[k]["boundary_counterexample_zh"] == trap["counterexample_zh"]
            and trap["misconception_code"] in trees[k]["misconception_index"]
            for k in ids
        ), r["topic_id"]
        assert trap["counterexample_zh"] != trap["trap_zh"]
        assert all(
            x["symbol_latex"] in card["hero_formula_latex"] for x in card["symbol_breakdowns"]
        )
        for k in ids:
            deck = compile_whiteboard_deck(k, path_id="bio-regression")
            assert deck.kp_id == k and deck.topic_id == r["topic_id"]
            assert [f.frame_index for f in deck.frames] == indices
            assert deck.total_frames == len(frames)
            for source, compiled in zip(frames, deck.frames, strict=True):
                spoken = source["spoken_narration_zh"]
                assert len(spoken) > 18 and spoken == compiled.narration.spoken_narration_zh
                if "quick_check" in source:
                    qc = source["quick_check"]
                    assert (
                        compiled.quick_check.expected_answer_canonical
                        == qc["expected_answer_canonical"]
                    )
                    assert qc["expected_answer_canonical"] in qc["accepted_variants"]
                    assert not is_bare_letter_answer(qc["expected_answer_canonical"])
                    question, options = qc["question_zh"].rsplit("请从", 1)
                    _answers(re.findall("“([^”]+)”", options), qc["expected_answer_canonical"])
                    assert _scenario_evidence()[question] == qc["expected_answer_canonical"]
    assert Counter(seen) == Counter(kc.keys()) and frame_count == 460
    assert all(x["sub_kc_id"] in kc and x["subject_id"] == "h_bio" for x in _rows("source_slices"))


def _node_batches():
    from deeptutor.agents.visualize.utils import validate_and_audit_visualization
    from deeptutor.learning.atlas.kit_v2.param_schemas import validate_params_strict
    from tests.learning.test_v1_1_g1_kit_and_diagram_fixes import (
        _parse_html_for_node,
        _run_node_templates,
    )

    assert shutil.which("node"), "A real Node runtime is required for all biology control states"
    cases = []
    for k, meta in _kcs().items():
        binding = meta["visualizer_binding"]
        tid = binding["template_id"]
        assert tid.startswith("bio_") and binding["engine"] == "html_kit_v2"
        assert not validate_params_strict(tid, binding["default_params"])
        doc = render_visualizer_template(tid, kc_id=k)
        assert meta["name_zh"] in doc and "$" not in doc
        if "subtitle_zh" in binding["default_params"]:
            assert 'id="bc-check"' in doc
        audit = validate_and_audit_visualization("html", doc, attempt=1)
        assert audit.ok and not audit.soft_warnings, (k, audit)
        dom, scripts, _ = _parse_html_for_node(doc)
        cases.append({"id": k, "dom": dom, "scripts": scripts, "exerciseAll": True})
        if len(cases) == 24:
            yield from _run_node_templates(cases)
            cases = []
    if cases:
        yield from _run_node_templates(cases)


@lru_cache(maxsize=1)
def _readouts():
    all_text = set()
    kc_seen = set()
    states = 0
    for result in _node_batches():
        k = result["id"]
        assert result["ok"], (k, result.get("error"))
        kc_seen.add(k)
        first, *others = result["states"]
        assert len(others) >= 2 and others[-1]["tag"] == "reset"
        for key in ("texts", "kpis", "allSvgGeom"):
            assert first[key] == others[-1][key], (k, key)
        assert any(
            st["kpis"] != first["kpis"] or st["allSvgGeom"] != first["allSvgGeom"] for st in others
        )
        for state in result["states"]:
            states += 1
            for item in state["texts"] + state["kpis"]:
                assert not re.search(r"\b(?:NaN|Infinity|undefined)\b|\$|\^", item["text"])
                all_text.add(item["text"])
            for geom in state["allSvgGeom"]:
                assert not re.search(r"\b(?:NaN|Infinity|undefined)\b", str(geom["attrs"]))
    assert kc_seen == _kcs().keys()
    print("Node templates", len(kc_seen), "states", states)
    return all_text


def test_kit_controls_numbers_and_graphs():
    from tests.learning.test_v1_1_g1_kit_and_diagram_fixes import _exec_single_template

    assert _readouts()

    def states(tid, params, controls):
        actions = []
        for key, val in controls:
            if isinstance(val, str):
                actions.append({"type": "setSeg", "segId": key, "value": val})
            else:
                actions.append({"type": "setSlider", "id": key, "value": val})
            actions.append({"type": "snapshot", "tag": str(val)})
        return _exec_single_template("bio_" + tid + "_v1", params, actions)["states"][1:]

    def readings(state):
        return {x["id"]: x["text"] for x in state["kpis"]}

    phases = _division(2)
    for kind, keys in [
        (
            "meiosis",
            [
                "G1",
                "S_end",
                "MI_ana",
                "MI_ana",
                "MI_ana",
                "MII_meta",
                "MII_meta",
                "MII_ana",
                "spermatid",
            ],
        ),
        ("mitosis", ["G1", "S_end", "S_end", "S_end", "M_ana", "M_ana", "G1", "G1", "G1"]),
    ]:
        observed = states(
            "cell_division_sync", {"div_type": kind}, [("cd-stage", i) for i in range(9)]
        )
        for i, (phase, state) in enumerate(zip(keys, observed, strict=True)):
            values = list(map(int, re.findall(r"\d+", readings(state)["cd-k-cnt"])))
            assert tuple(values) == phases[phase], (i, kind, values)
            elems = state["elements"]
            visible = [
                e
                for key, e in elems.items()
                if re.fullmatch(r"cd-ch\d", key) and e["display"] != "none"
            ]
            assert len(visible) == values[0]
            assert sum(e["attrs"]["d"].count("M") for e in visible) == values[1]
            for j, value in enumerate(values):
                dot = elems[f"cd-dot-{j}"]["attrs"]
                assert (
                    float(dot["cx"]) == 312 + 36 * i
                    and float(dot["cy"]) == 103 + 86 * j - 7 * value
                )
    for mode in ("pcr", "dna_rep"):
        results = states("dna_pcr_sim", {"mode": mode}, [("dp-cycles", i) for i in range(1, 6)])
        for n, state in enumerate(results, 1):
            readings_n = readings(state)
            assert readings_n["dp-total"] == f"双链总数 {2**n}"
            if mode == "pcr":
                assert readings_n["dp-class"] == f"目标长度双链 {_length_classes(n)[2, 2]}"
                assert readings_n["dp-sum"] == f"累计引物 {2 * (2**n - 1)} 条"
            else:
                assert readings_n["dp-sum"].endswith(str(F(1, 2**n)))
                assert readings_n["dp-class"].endswith(str(_fraction(_copy_labels(n), (1, 0))))
    for stim in (44, 45, 75):
        sequence = ["axon_mid", "axon_off", "syn_pre", "syn_post"]
        signals = states("action_potential", {"stim": stim}, [("ap-galv", x) for x in sequence])
        assert [int(readings(st)["ap-count"].split()[1]) for st in signals] == (
            [0] * 4 if stim < 45 else [0, 2, 2, 1]
        )
        assert all(
            ("C" in s["elements"]["ap-trace"]["attrs"]["d"]) == (stim >= 45) for s in signals
        )
    chart = states(
        "photo_resp",
        {"resp": 7},
        [("pr-perturb", v) for v in ("normal", "light_off", "co2_off", "co2_up")],
    )
    for i, state in enumerate(chart):
        vals = readings(state)
        gross, net = [float(vals[key].split()[-1]) for key in ("pr-gross", "pr-net")]
        assert gross - net == pytest.approx(7)
        if i in (1, 2):
            assert gross == 0 and net == -7
            assert "C₃ " + ("增加" if i == 1 else "减少") in state["elements"]["pr-state"]["text"]
    sim = states(
        "punnett_pedigree",
        {},
        [("pun-mode", "lethal"), ("pun-mode", "xlinked"), ("pun-mate", "random")],
    )
    assert "Aa 2/3" in readings(sim[0])["pun-ratio"]
    assert readings(sim[1])["pun-ratio"] == "患病 1/4，男孩中患病 1/2"
    assert float(sim[2]["elements"]["pun-aa"]["attrs"]["width"]) == pytest.approx(234 / 9)
    (no_survivors,) = states("punnett_pedigree", {"p1": "AA", "p2": "AA"}, [("pun-mode", "lethal")])
    assert "无存活后代" in readings(no_survivors)["pun-ratio"]
    curves = states(
        "population_ecosystem_flow",
        {"eff_pct": 15, "r_rate": 0.6},
        [("pef-k", k) for k in [200, 600, 850]],
    )
    for k, state in zip([200, 600, 850], curves, strict=True):
        vals = readings(state)
        assert vals["pef-k1"].endswith(str(k // 2))
        assert vals["pef-k2"].split()[1] == f"{0.6 * k / 4:.1f}"
        assert "20.3 kJ" in vals["pef-k3"]
    transport = states("membrane_transport_enzyme", {}, [("bte-atp", v) for v in ("true", "false")])
    a, b = [readings(s)["bte-k1"].rsplit(" / ", 1) for s in transport]
    assert a[0] == b[0] and float(a[1]) > 0 and float(b[1]) == 0
    digest = states(
        "plasmid_digest_gel",
        {},
        [("gel-map", g) for g in ("EcoRI+BamHI", "BamHI+SmaI", "EcoRI_single")],
    )
    assert [readings(s)["gel-count"][0] for s in digest] == ["2", "1", "1"]
    assert all(readings(s)["gel-total"].endswith("4800 bp") for s in digest)
    axes = states(
        "homeostasis_loop",
        {},
        [("hs-perturb", x) for x in ("no_iodine", "excess_th", "dehydrate", "high_sugar")],
    )
    assert [readings(s)["hs-k1"].split()[-1] for s in axes] == [
        "增加",
        "减少",
        "释放增加",
        "分泌增加",
    ]


# Match the public SUBJECT_REDLINE_RULES shape locally. The fourth column of
# this source table is a deliberate failing control, never a teaching asset.
_RULES = (
    (
        "h_bio_virus",
        r"病毒(?:自身|本身)?(?:有|具有|属于|是)(?:完整的?)?(?:原核|真核)?细胞(?:结构)?",
        "病毒没有细胞结构",
        "病毒具有细胞结构",
    ),
    (
        "h_bio_prokaryote",
        r"(?:原核(?:生物|细胞)|蓝细菌|大肠杆菌)(?:都|内|中|内都|均)?(?:具有|有|存在|含有)(?:完整的?|真正的?|双层膜的?)?(?:核膜|线粒体|叶绿体|成形的细胞核)",
        "原核细胞没有核膜、线粒体和叶绿体",
        "原核细胞具有线粒体",
    ),
    (
        "h_bio_ribosome",
        r"(?:原核(?:生物|细胞)|蓝细菌|细菌)(?:都|均|中)?(?:没有|不含|缺少|无)核糖体",
        "原核细胞有核糖体",
        "蓝细菌没有核糖体",
    ),
    (
        "h_bio_prok_resp",
        r"(?:原核(?:生物|细胞)|无线粒体的细胞|蓝细菌)(?:都|均|一律)?(?:不能|无法|不可以)进行有氧呼吸",
        "部分原核生物能进行有氧呼吸",
        "原核生物都不能进行有氧呼吸",
    ),
    (
        "h_bio_passive",
        r"(?:协助|自由|易化)扩散(?:过程|时)?(?:也|均|都)?(?:直接|需要|必须|会)*(?:消耗|水解)(?:细胞提供的?)?(?:ATP|能量)",
        "自由扩散和协助扩散不直接消耗ATP",
        "协助扩散需要消耗ATP",
    ),
    (
        "h_bio_free",
        r"自由扩散(?:过程|时)?(?:也|同样)?(?:需(?:要)?|依赖|必须借助)(?:载体|通道|转运)蛋白",
        "自由扩散不依赖转运蛋白",
        "自由扩散需要转运蛋白",
    ),
    (
        "h_bio_primary_active",
        r"主动运输(?:过程|时)?(?:均|都)?(?:无需|不需(?:要)?|不消耗)(?:任何)?能量",
        "主动运输需要能量",
        "主动运输不需要能量",
    ),
    (
        "h_bio_vesicle",
        r"胞(?:吞|吐)(?:(?:和|与|、)?胞吐)?(?:过程|时)?(?:均|都)?(?:无需能量|不需要能量|不消耗能量|属于协助扩散|必须依赖载体蛋白)",
        "胞吞与胞吐需要能量且依靠膜的流动性",
        "胞吞和胞吐不消耗能量",
    ),
    (
        "h_bio_glycolysis",
        r"(?:糖酵解|(?:有氧|无氧)呼吸的?第(?:一|1)阶段)(?:的场所)?(?:主要)?(?:是|在|位于|发生在|进行于)线粒体",
        "糖酵解在细胞质基质中进行",
        "有氧呼吸第一阶段发生在线粒体",
    ),
    (
        "h_bio_fermentation",
        r"无氧呼吸(?:的)?第(?:二|2)阶段(?:中|也|仍|会|能够|继续|可)*(?:净)?(?:合成|生成|产生)(?:少量的?|大量的?|\d+(?:个|分子)?)?ATP",
        "无氧呼吸第二阶段不产生ATP",
        "无氧呼吸第二阶段产生少量ATP",
    ),
    (
        "h_bio_lactate",
        r"(?:乳酸型无氧呼吸|乳酸发酵)(?:过程|时)?(?:也|可|会)?(?:产生|释放)(?:乳酸和)?(?:CO2|二氧化碳)",
        "乳酸型无氧呼吸不释放二氧化碳",
        "乳酸型无氧呼吸释放二氧化碳",
    ),
    (
        "h_bio_resp_nadh",
        r"(?:有氧呼吸|糖酵解)(?:第[一二12]阶段)?(?:的还原型辅酶是|生成|产生)NADPH",
        "细胞呼吸的还原型辅酶为NADH",
        "糖酵解产生NADPH",
    ),
    (
        "h_bio_photo_nadph",
        r"光反应(?:阶段|中)?(?:的还原型辅酶是|生成|合成|产生|提供)(?:ATP(?:和|、|与))?NADH(?![A-Z])",
        "光反应形成NADPH",
        "光反应产生ATP和NADH",
    ),
    (
        "h_bio_light_site",
        r"光反应(?:的场所|阶段)?(?:发生在|位于|在|是)叶绿体基质",
        "光反应在类囊体薄膜上进行",
        "光反应在叶绿体基质中进行",
    ),
    (
        "h_bio_dark_site",
        r"(?:暗反应|碳反应|卡尔文循环)(?:的场所|阶段)?(?:发生在|位于|在|是)(?:叶绿体的?)?类囊体(?:薄)?膜",
        "碳反应在叶绿体基质中进行",
        "暗反应发生在类囊体薄膜",
    ),
    (
        "h_bio_light_shift",
        r"(?:突然遮光|光照骤停|突然停止光照)(?:后|的|初期|短时间内|短时|[，,·])*(?:C3|三碳化合物)(?:含量)?(?:下降|减少|降低)",
        "突然遮光后短时三碳化合物增加",
        "突然遮光后短时间内C₃下降",
    ),
    (
        "h_bio_carbon_shift",
        r"(?:突然降低CO2浓度|突然减少二氧化碳|停止供应CO2)(?:后|初期|短时间内|短时|[，,·])*(?:C5|五碳化合物)(?:含量)?(?:下降|减少|降低)",
        "突然减少二氧化碳后短时五碳化合物增加",
        "突然减少二氧化碳后C₅减少",
    ),
    (
        "h_bio_net_flux",
        r"总光合(?:作用)?速率(?:=|等于)净光合(?:作用)?速率(?:-|−|减去?)(?:细胞)?呼吸",
        "同一范围内总光合等于净光合加呼吸",
        "总光合速率=净光合速率-呼吸速率",
    ),
    (
        "h_bio_interphase",
        r"(?:S期|间期|DNA复制)(?:完成)?(?:后|结束时|期间)?(?:，|,)?(?:细胞内)?染色体数(?:量|目)?(?:也|随之|会|发生)?(?:加倍|翻倍)",
        "复制后着丝粒数不变",
        "DNA复制后染色体数加倍",
    ),
    (
        "h_bio_meiosis_first",
        r"减(?:数)?(?:第一次|I|1)(?:分裂)?后期(?:时|发生|进行|出现|的标志是|[，,])*(?:姐妹染色单体(?:分开|分离)|着丝[粒点]分裂)",
        "减Ⅰ后期同源染色体分离且着丝粒未分裂",
        "减Ⅰ后期姐妹染色单体分离",
    ),
    (
        "h_bio_meiosis_second",
        r"减(?:数)?(?:第二次|II|2)(?:分裂)?后期(?:发生|标志是|时|[，,])*(?:非同源染色体自由组合|同源染色体分离|着丝[粒点]未分裂)",
        "减Ⅱ后期着丝粒分裂且姐妹染色单体分开",
        "减数第二次分裂后期同源染色体分离",
    ),
    (
        "h_bio_replication",
        r"减(?:数)?(?:第一次|I)(?:分裂)?(?:与|和|到)减(?:数)?(?:第二次|II)(?:分裂)?之间(?:仍|还|又|要|进行|发生|一次|有)+(?:核)?DNA复制",
        "两次减数分裂之间无核DNA复制",
        "减Ⅰ和减Ⅱ之间还进行一次DNA复制",
    ),
    (
        "h_bio_mitosis",
        r"有丝分裂后期(?:时|[，,])?(?:每个细胞中)?核DNA(?:分子)?数(?:目|量)?(?:也|随之)?(?:加倍|减半)",
        "有丝分裂后期整细胞核DNA数不变",
        "有丝分裂后期核DNA数减半",
    ),
    (
        "h_bio_independent",
        r"(?:非同源染色体的?)?自由组合(?:发生在|发生于|出现在)(?:受精|有丝分裂|减(?:数)?(?:第二次|II)(?:分裂)?后期)",
        "自由组合发生在减Ⅰ后期",
        "自由组合发生在受精时",
    ),
    (
        "h_bio_x_linked",
        r"(?:伴X遗传|X(?:染色体)?非同源区)(?:中|的基因)?(?:可以|能|发生|表现为)?(?:父传子|父亲传给儿子)",
        "父亲不把X非同源区基因传给儿子",
        "伴X遗传可以父传子",
    ),
    (
        "h_bio_y_linked",
        r"(?:Y染色体非同源区的?基因|伴Y遗传)(?:可以|能|由父亲)?(?:传给女儿|母传子)",
        "伴Y遗传只经父亲传给儿子",
        "伴Y遗传能传给女儿",
    ),
    (
        "h_bio_hwe_affected",
        r"(?:遗传平衡|哈代.温伯格平衡)(?:的种群)?中(?:常染色体)?隐性(?:病)?(?:表型频率|发病率)(?:等于|=)隐性基因频率(?!的平方|平方)",
        "常染色体隐性表型频率为隐性基因频率的平方",
        "遗传平衡中隐性表型频率等于隐性基因频率",
    ),
    (
        "h_bio_heavy_band",
        r"(?:全重DNA|重氮标记的DNA)(?:在轻氮中|转入轻氮后)复制(?:一|1)轮后(?:仍有|存在|出现|只出现)(?:重带|轻带)",
        "仅以轻原料复制一轮后完整双链全为中带",
        "全重DNA在轻氮中复制一轮后仍有重带",
    ),
    (
        "h_bio_synthesis",
        r"(?:RNA新链|新合成的DNA链|DNA新链|新链|子链)(?:的)?(?:合成|延伸|增长)方向(?:为|是|从)?3['′](?:端)?(?:到|→|向|至|->)5['′]",
        "新核酸链从5′向3′延伸",
        "新链合成方向为3′到5′",
    ),
    (
        "h_bio_template_read",
        r"(?:DNA聚合酶|RNA聚合酶)(?:沿|按|从)5['′](?:端)?(?:到|向|→|至|->)3['′](?:端|的方向)?读取模板",
        "模板链的读取方向为3′到5′",
        "RNA聚合酶沿5′到3′读取模板链",
    ),
    (
        "h_bio_codon",
        r"(?<!反)密码子(?:位于|在|存在于|是)(?:转运RNA|tRNA)(?:上|的)",
        "密码子位于mRNA上",
        "密码子位于tRNA上",
    ),
    (
        "h_bio_anticodon",
        r"反密码子(?:位于|在|存在于|是)(?:信使RNA|mRNA)(?:上|的)",
        "反密码子位于tRNA上",
        "反密码子位于mRNA上",
    ),
    (
        "h_bio_stop",
        r"终止密码子(?:UGA|UAG|UAA)?(?:也|均|都|会)?(?:有对应的tRNA|由tRNA识别|编码(?:一种)?氨基酸|与tRNA的反密码子配对)",
        "标准遗传密码中终止密码子没有相应的携带氨基酸的tRNA",
        "终止密码子也有对应的tRNA",
    ),
    (
        "h_bio_central_dogma",
        r"蛋白质(?:可以|能|可)?(?:逆转录|反向翻译)(?:为|成|形成)(?:DNA|RNA)",
        "蛋白质不能逆转录为核酸",
        "蛋白质能逆转录成DNA",
    ),
    (
        "h_bio_internal",
        r"(?:血红蛋白|呼吸酶|消化酶)(?:通常|一般|正常情况下)?(?:是|属于|存在于)(?:人体的?)?(?:正常的?)?(?:内环境|血浆)(?:的|中|成分)?",
        "血红蛋白、细胞呼吸酶和消化酶不属于正常内环境的组成成分",
        "血红蛋白属于内环境",
    ),
    (
        "h_bio_rest",
        r"静息电位(?:的形成|形成|时|主要|来自|由|依靠|是|由于|靠|维持|[，,])*(?:Na\+内流|钠离子内流|K\+内流|钾离子内流)",
        "典型神经纤维静息电位主要与钾离子外流有关",
        "静息电位主要由K⁺内流形成",
    ),
    (
        "h_bio_action",
        r"(?:动作电位(?:快速)?上升(?:期|阶段|时)?|去极化)(?:主要|由|靠|是|由于|[，,])*(?:Na\+外流|钠离子外流|K\+外流|钾离子外流)",
        "动作电位快速上升主要由钠离子内流引起",
        "动作电位上升期主要由Na⁺外流引起",
    ),
    (
        "h_bio_channel",
        r"(?:Na\+|K\+|钠离子|钾离子)(?:通过|经)(?:离子|钠|钾)?通道(?:内流|外流)?(?:属于|进行|是)主动运输",
        "生理条件下离子经开放通道顺电化学梯度扩散",
        "K⁺经通道外流属于主动运输",
    ),
    (
        "h_bio_synapse",
        r"(?:化学突触|突触间隙)(?:中|处|的)?(?:兴奋|信号|信息)?(?:可以|能|为|是|可)?双向(?:传递|传导)",
        "典型化学突触传递有方向性",
        "化学突触中兴奋能双向传递",
    ),
    (
        "h_bio_adh",
        r"(?:垂体(?:后叶)?(?:合成|产生)抗利尿激素|抗利尿激素(?:是)?由垂体(?:后叶)?合成)",
        "抗利尿激素由下丘脑合成",
        "抗利尿激素由垂体合成",
    ),
    (
        "h_bio_glucose",
        r"(?:胰岛素(?:使|促进)血糖(?:升高|上升)|胰高血糖素(?:使|促进)血糖(?:下降|降低))",
        "胰岛素促进血糖降低",
        "胰岛素使血糖升高",
    ),
    (
        "h_bio_antibody",
        r"(?:记忆B细胞|记忆细胞|辅助性T细胞|细胞毒性T细胞)(?:能|可以|可|会|直接|大量)*(?:分泌|合成|产生)抗体",
        "浆细胞分泌抗体",
        "记忆B细胞直接产生抗体",
    ),
    (
        "h_bio_plasma",
        r"浆细胞(?:有|具有|可以|能够|能|可)(?:直接)?特异性识别抗原",
        "浆细胞没有特异性识别抗原的能力",
        "浆细胞能够特异性识别抗原",
    ),
    (
        "h_bio_cytotoxic",
        r"辅助性T细胞(?:可|能|会)?直接(?:裂解|杀伤|溶解)靶细胞",
        "活化的细胞毒性T细胞识别并接触靶细胞",
        "辅助性T细胞直接杀伤靶细胞",
    ),
    (
        "h_bio_auxin",
        r"生长素的?极性运输(?:属于|是|采用)(?:自由扩散|协助扩散|被动运输)",
        "生长素的极性运输属于主动运输",
        "生长素极性运输是协助扩散",
    ),
    (
        "h_bio_auxin_response",
        r"生长素(?:浓度)?越高[，,]?促进(?:生长的)?作用(?:就)?越强",
        "生长素作用与浓度和器官有关",
        "生长素浓度越高促进生长的作用越强",
    ),
    (
        "h_bio_logistic",
        r"(?:K/2|环境容纳量的一半)(?:处|时|的|种群|相对|瞬时|[，,])*增长率(?:达到)?最大",
        "连续逻辑斯谛增长模型在K/2时增长速率最大",
        "K/2时种群增长率最大",
    ),
    (
        "h_bio_energy",
        r"(?:能量流动|生态系统中的能量)(?:可|能够|能|是|呈|可以)*(?:循环流动|循环利用|双向流动)",
        "生态系统能量流动单向逐级递减",
        "生态系统中的能量可以循环利用",
    ),
    (
        "h_bio_assimilation",
        r"(?:能量传递效率|传递效率)(?:是|等于|指)相邻(?:两(?:个)?)?营养级(?:的)?(?:摄入量|生物量|个体数)(?:之比|的比)",
        "相邻营养级同化量之比表示能量传递效率",
        "能量传递效率是相邻营养级摄入量之比",
    ),
    (
        "h_bio_feces",
        r"(?:消费者|草食动物)粪便中(?:的)?能量(?:属于|计入|归入)(?:该|本)(?:消费者|营养级)的?同化量",
        "粪便中的未同化能量归入上一营养级的同化量",
        "消费者粪便中的能量属于本营养级同化量",
    ),
    (
        "h_bio_decomposer",
        r"分解者(?:是|属于|构成|位于)捕食食物链(?:中|的)?(?:最后|最高|末端)",
        "分解者不列入捕食食物链",
        "分解者是捕食食物链的最后一环",
    ),
    (
        "h_bio_pcr_state",
        r"(?:PCR(?:的|中)?)?变性阶段(?:的作用是|进行|发生|主要是)(?:引物与模板配对|引物退火|新链延伸)",
        "教材温度曲线中变性对应双链解开",
        "PCR变性阶段进行引物退火",
    ),
    (
        "h_bio_primer",
        r"(?:DNA聚合酶|聚合酶)(?:从|在|向)引物的?5['′]端(?:开始|加入|延伸|添加)",
        "DNA的合成需要在已有链的3′端延伸",
        "DNA聚合酶在引物的5′端添加",
    ),
    (
        "h_bio_ligase",
        r"DNA连接酶(?:催化|连接|形成|修复|作用于|直接|的是)*(?:碱基间的?)?氢键",
        "DNA连接酶催化磷酸二酯键的形成",
        "DNA连接酶催化形成氢键",
    ),
    (
        "h_bio_restriction",
        r"限制(?:性核酸内切)?酶(?:切断|破坏|催化水解)(?:碱基间的?)?氢键",
        "限制酶作用于特定位置的磷酸二酯键",
        "限制酶切断氢键",
    ),
    (
        "h_bio_hybridoma",
        r"所有(?:融合细胞|杂交瘤细胞)(?:都|均)?(?:产生|分泌)(?:所需|目标|特定)抗体",
        "杂交瘤细胞兼有两种亲本细胞的部分特性",
        "所有杂交瘤细胞都分泌目标抗体",
    ),
    (
        "h_bio_cleavage",
        r"卵裂(?:期|期间|过程中)(?:胚胎)?总体积(?:随细胞数)?(?:不断加倍|显著增大|成倍增加)",
        "卵裂期间细胞数增加而胚胎总体积基本不变",
        "卵裂期胚胎总体积成倍增加",
    ),
    (
        "h_bio_blastocyst",
        r"(?:滋养层(?:细胞)?主要发育成(?:胎儿|胚胎本体)|内细胞团只发育为胎盘)",
        "内细胞团主要发育为胎儿的各种组织",
        "滋养层主要发育成胎儿",
    ),
    (
        "h_bio_memory",
        r"记忆(?:B|T)?细胞(?:再次接触相同抗原时|在二次应答时)(?:不能|无法)(?:迅速)?增殖",
        "二次应答时记忆细胞可迅速增殖分化",
        "记忆细胞在二次应答时不能增殖",
    ),
    (
        "h_bio_fixation",
        r"(?:暗反应中|卡尔文循环中)(?:CO2|二氧化碳)(?:直接)?(?:与|和)(?:C3|三碳化合物)结合形成(?:C5|五碳化合物)",
        "叶绿体中五碳化合物接受二氧化碳后形成三碳化合物",
        "暗反应中二氧化碳与C₃结合形成C₅",
    ),
    (
        "h_bio_anaphase_chromosomes",
        r"有丝分裂后期(?:时|[，,]|按|未分开的|整个?细胞|内|中|计)*(?:有)?染色体数(?:量|目)?(?:为|是|仍是|仍为|=)2n(?![×*])",
        "二倍体有丝分裂后期未完成胞质分裂时整细胞有4n条染色体，每极有2n条",
        "有丝分裂后期染色体数量为2n",
    ),
    (
        "h_bio_anaphase_chromatids",
        r"有丝分裂后期(?:时|[，,]|整细胞|细胞内|有)*(?:仍有4n条染色单体|染色单体数(?:量|目)?(?:仍为|为|是|=)4n)",
        "有丝分裂后期姐妹染色单体分开，染色单体计为零",
        "有丝分裂后期染色单体数为4n",
    ),
    (
        "h_bio_anaphase_sets",
        r"有丝分裂后期(?:[，,]|染色体|着丝[点粒]|分裂|后|但|整细胞|的)*染色体组数(?:仍|保持|没有变化|不变)*(?:不变|没有变化)",
        "二倍体有丝分裂后期按尚未分开的整细胞统计染色体组数暂时加倍",
        "有丝分裂后期染色体着丝粒分裂但染色体组数不变",
    ),
    (
        "h_bio_meiosis_chromatids",
        r"减(?:数)?(?:第一次|I|1)?(?:分裂)?后期(?:[，,]|同源染色体分离|但染色体数不变|时|整细胞|内|的)*染色单体数(?:量|目)?(?:减半|变为0|为零)",
        "减Ⅰ后期着丝粒未分裂，染色单体在同一细胞内的总数不变",
        "减数分裂后期，同源染色体分离，但染色体数不变，染色单体数减半",
    ),
    (
        "h_bio_energy_path",
        r"(?:消耗最少生产者|所需生产者(?:的)?(?:能量)?最少|生产者需求最小)(?:时|[，,]|应|要|选择|选取|选)*(?:最长链|最长食物链|最长的食物链|最低传递效率)",
        "等量目标且各级范围相同时，最少生产者需求对应最短可选路径和最高效率",
        "计算消耗最少生产者时，应选择最长链并使用20%的传递效率",
    ),
    (
        "h_bio_conditional_heterozygote",
        r"(?:未患病者|正常表型人群|表现正常者)(?:中|的)*(?:杂合子|携带者)(?:条件)?(?:概率|比例|频率)(?:等于|是|为|=)2pq(?![/÷]|除以|再除)",
        "平衡人群中未患病者的携带概率需将杂合子频率除以未患病者频率",
        "未患病者中的携带者比例为2pq",
    ),
    (
        "h_bio_x_risk_equilibrium",
        r"(?:伴X隐性(?:病|遗传病|遗传)?)(?:在|的|中|[，,])*男性(?:的)?(?:患病率|发病率|患者比例)(?:等于|=|是|为)q(?:2|的平方)",
        "基因频率相同且平衡时伴X隐性遗传的男性患者占男性的比例为q",
        "伴X隐性病男性患病率为q²",
    ),
    (
        "h_bio_selfing",
        r"连续自交(?:时|后|每代|[，,])*(?:等位基因频率|隐性基因频率)(?:每代|必然|都)*(?:减半|降低一半)",
        "自交在没有选择等因素时降低杂合比例，等位基因频率可不变",
        "连续自交时隐性基因频率每代减半",
    ),
    (
        "h_bio_middle_band",
        r"(?:全重DNA|重氮标记的DNA)(?:在轻氮中|转入轻氮后)(?:半保留)?复制(?:三|3)轮后[，,]?中带(?:双链|DNA|的|分子|占|比例|为|是)*(?:1/8|八分之一)",
        "全重双链在轻氮原料中半保留复制三轮后中带双链占四分之一",
        "全重DNA在轻氮中复制三轮后中带占1/8",
    ),
    (
        "h_bio_threshold",
        r"动作电位(?:整个|在整个|的)?上升(?:期|段|阶段)(?:都|始终|全程|均)(?:是|为|呈|表现为)?内正外负",
        "正常动作电位从负静息值起算，上升初段膜内可以仍然为负",
        "动作电位上升段始终内正外负",
    ),
    (
        "h_bio_bidirectional",
        r"离体神经纤维(?:的|上|在|中部|中段|受到|有效|刺激|时|后|[，,]|兴奋)*(?:只能|仅能)单向传导",
        "可兴奋的离体神经纤维中段受有效刺激时兴奋可向两侧传导",
        "离体神经纤维中段受到有效刺激后兴奋只能单向传导",
    ),
    (
        "h_bio_immune_signal",
        r"(?:辅助性T细胞分泌的)?细胞因子(?:本身|就|直接|是|为|构成|提供|活化|B细胞|的)*(?:第二个?信号|信号二)",
        "辅助性T细胞表面特定分子提供第二信号，细胞因子促进B细胞增殖分化",
        "细胞因子直接提供B细胞活化的第二个信号",
    ),
)


SUBJECT_REDLINE_RULES: tuple[tuple[str, frozenset[str], re.Pattern[str], str], ...] = tuple(
    (key, frozenset({"h_bio"}), re.compile(pattern, re.I), message)
    for key, pattern, message, _ in _RULES
)


def _plain(s):
    s = unicodedata.normalize("NFKC", s)
    s = re.sub(r"\\(?:text|mathrm|textstyle)\b", "", s)
    return re.sub(r"[\s$^_{}]", "", s)


@pytest.mark.parametrize(
    ("rule", "bad"),
    [(row, ex[-1]) for row, ex in zip(SUBJECT_REDLINE_RULES, _RULES, strict=True)],
    ids=[x[0] for x in _RULES],
)
def test_each_redline_rejects_known_misconception(rule, bad):
    key, subjects, pattern, message = rule
    assert key.startswith("h_bio_") and subjects == {"h_bio"}
    assert pattern.search(_plain(bad)), key
    assert not pattern.search(_plain(message)), (key, message)


def _visible_html(source):
    # HTML controls and SVG labels are plain text. The shared JavaScript
    # regexes and CSS selectors are not math delimiters or lesson prose.
    stripped = re.sub(r"<(script|style)\b[^>]*>.*?</\1>", "", source, flags=re.S | re.I)
    for value in re.split(r"<[^>]*>", stripped):
        if value.strip():
            yield html.unescape(value.strip())


def _student_strings():
    """Emit (layer, field, text, is_assertion) for all user-facing content."""
    for obj in [_json(SUBJECT / "curriculum_plan.json"), _kcs()]:
        for key, text in _strings(obj):
            if re.search(r"[\u4e00-\u9fff$\\]", text):
                yield "L1", key, text, True
    for fn, unseen, seed in product(TEMPLATES.values(), (False, True), range(N_SEEDS)):
        sp = fn(random.Random(seed), unseen=unseen)
        for field, text in _strings(asdict(sp)):
            yield "L2", field, text, field not in {"distractors", "stem_zh", "stem_en"}
    for k, seed in product(_kcs(), range(N_SEEDS)):
        item = render_diagnostic_item(k, seed)
        for name in ("prompt_zh", "prompt_en", "explanation_zh", "explanation_en", "steps_zh"):
            for field, text in _strings(getattr(item, name), name):
                yield "L2", field, text, not name.startswith("prompt")
        for letter, text in item.options.items():
            yield "L2", "choice", text, letter == item.correct_answer
    fmt = get_atlas_registry()._format_bank_template_text
    for label, layer in (("L3", "banks"), ("L4", "variants"), ("L5", "boss")):
        for row in _rows(layer):
            s = row["spec"]
            pool = s["variant_pool"]
            # All literal fields are visited, all parameterised ones are
            # expanded using the same formatter the practice runtime calls.
            fields = set(
                _strings(
                    {k: v for k, v in s.items() if k not in {"reference_solver", "variant_pool"}}
                )
            )
            dynamic = []
            for key, value in fields:
                if "{" in value:
                    dynamic.append((key, value))
                elif re.search(r"[\u4e00-\u9fff$\\0-9]", value) and not value.startswith(
                    ("h_bio", "bank_", "boss_", "hb_")
                ):
                    yield (
                        label,
                        key,
                        value,
                        key
                        in {
                            "why_zh",
                            "action_zh",
                            "point_zh",
                            "sub_expected",
                            "final_answer",
                            "expected_answer",
                        },
                    )
            for env, raw, valid, _ in _enumerate_full_variant_envs(pool)[0]:
                assert valid
                for key, template in dynamic:
                    rendered = fmt(template, env, raw)
                    yield (
                        label,
                        key,
                        rendered,
                        key
                        in {
                            "why_zh",
                            "action_zh",
                            "point_zh",
                            "final_answer_template",
                            "sub_expected",
                        },
                    )
                for key in (
                    "ok",
                    "w1",
                    "w2",
                    "w3",
                    "affirm",
                    "alternate",
                    "follow",
                    "sc",
                    "reason",
                ):
                    if key in env:
                        yield label, key, str(env[key]), key in ("ok", "affirm", "reason")
    for q, a in _scenario_evidence().items():
        yield "L3–5", "subanswer", a, True
    for label, layer in (
        ("L6", "feynman"),
        ("L7", "trees"),
        ("L8", "source_slices"),
        ("L9", "whiteboard_frames"),
    ):
        for key, text in _strings(_rows(layer)):
            if key.endswith("_latex") or re.search(r"[\u4e00-\u9fff$\\]", text):
                yield label, key, text, key not in {"trap_zh", "question_zh"}
    for k in _kcs():
        compiled = compile_whiteboard_deck(k, path_id="bio-regression")
        for key, text in _strings(compiled.model_dump()):
            if key == "html":
                for segment in _visible_html(text):
                    yield "L9", key, segment, True
            elif key.endswith("_latex") or re.search(r"[\u4e00-\u9fff$\\]", text):
                yield "L9", key, text, key not in {"trap_zh", "question_zh", "prompt"}
    for row in _rows("diagrams_v2"):
        yield "L10", "title", row["name_zh"], True
        for segment in _visible_html(row["diagram_svg"]):
            yield "L10", "label", segment, True
    for k, meta in _kcs().items():
        doc = render_visualizer_template(meta["visualizer_binding"]["template_id"], kc_id=k)
        for segment in _visible_html(doc):
            yield "L11", "html", segment, True
        for script in re.findall(r"<script\b[^>]*>(.*?)</script>", doc, flags=re.S):
            for text in re.findall(r"'([^'\n]*[\u4e00-\u9fff][^'\n]*)'", script):
                yield "L11", "message", text, True
    for text in _readouts():
        yield "L11", "live", text, True


@lru_cache(maxsize=1)
def _inventory():
    texts = defaultdict(set)
    facts = set()
    formulas = defaultdict(set)
    for layer, field, text, asserted in _student_strings():
        if not text.strip():
            continue
        if field.endswith("_latex"):
            formulas[layer].add(text)
        else:
            texts[layer].add(text)
            if asserted:
                facts.add(text)
    return texts, facts, formulas


def test_all_layers_student_text_and_factual_redlines():
    texts, facts, formulas = _inventory()
    assert len(SUBJECT_REDLINE_RULES) >= 20
    assert {f"L{i}" for i in range(1, 12)} <= texts.keys()
    assert len(facts) > 3589 and len(formulas["L9"]) > 100
    # Together with the choice-specific checks this covers both sides of
    # a diagnostic contrast, without promoting a distractor to an assertion.
    errors = []
    for layer, values in texts.items():
        issues = check_text_gibberish_and_placeholders(
            [(layer, v) for v in values], subject_id="h_bio", item_id=layer
        )
        errors.extend(issues)
        for value in values:
            if re.search(
                r"\ufffd|[\x00-\x08\x0b\x0c\x0e-\x1f]|[。！？][。！？]|(?:的是是|的是的|的的|应应当|题干缺失|待补充题干|占位符)",
                value,
            ):
                errors.append((layer, value))
    normalized = {_plain(s): s for s in facts}
    # Most displayed text is reused across steps, branches and frames.
    # De-duplicate exact text only. Do not ignore negative examples in facts.
    union = re.compile(
        "|".join(f"(?:{pattern.pattern})" for _, _, pattern, _ in SUBJECT_REDLINE_RULES), re.I
    )
    for value, source in normalized.items():
        if union.search(value):
            for key, _, pattern, message in SUBJECT_REDLINE_RULES:
                if pattern.search(value):
                    errors.append((key, message, source))
    assert not errors, (len(errors), errors[:12])
    print("biology redlines", len(SUBJECT_REDLINE_RULES), "distinct assertions", len(normalized))


_MATH = re.compile(r"\$\$(.+?)\$\$|\$([^$\n]+)\$|\\\((.+?)\\\)|\\\[(.+?)\\\]", re.S)
# Plain-text notation is rendered directly by SVG/HTML. As an extra check,
# serialize it to math notation separately. Explicit TeX always goes in as-is.
_SYMBOL = re.compile(
    r"(?<![A-Za-z])(?:[0-9]*[A-Za-z][A-Za-z\d₀-₉⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻ⁿᵇᴮ]*|\d+(?:\.\d+)?)(?:['′%]|℃)?"
    r"(?:\s*(?:->|[+＋−=＝/:∶×÷→⇌≥≤～<>-])\s*(?:[A-Za-z\d₀-₉⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻ⁿᵇᴮ]+(?:\.\d+)?['′%℃]?))*"
    r"|[±×÷→↓⇌≥≤=＝＋−∞∑Δλμσπ～℃ⅠⅡⅢ①②③④∶%<>+-]"
)
_DISPLAY_ESCAPES = str.maketrans(
    {
        "＝": "=",
        "＋": "+",
        "−": "-",
        "′": "'",
        "%": r"\%",
        "∶": ":",
        "℃": r"{}^\circ\mathrm{C}",
        "⇌": r"\rightleftharpoons ",
        "↓": r"\downarrow ",
        "～": r"\sim ",
        "Ⅰ": r"\mathrm{I}",
        "Ⅱ": r"\mathrm{II}",
        "Ⅲ": r"\mathrm{III}",
        "①": "(1)",
        "②": "(2)",
        "③": "(3)",
        "④": "(4)",
    }
)
_MATH_MACRO = re.compile(r"\\(?:[a-zA-Z]+|[()[\]])")


def _math_inputs():
    texts, _, formulas = _inventory()
    expressions = set()
    counts = {}
    for layer, strings in texts.items():
        literal = set(formulas.get(layer, ()))
        symbols = set()
        for value in strings:
            for m in _MATH.finditer(value):
                piece = next(v for v in m.groups() if v is not None)
                assert piece.strip(), (layer, value)
                literal.add(piece)
            plain = _MATH.sub(" ", value)
            assert "$" not in plain and not _MATH_MACRO.search(plain), (layer, value)
            for found in _SYMBOL.finditer(plain):
                notation = found[0]
                # Skip ordinary English words, which never reach the math renderer.
                if (
                    notation.isascii()
                    and notation.isalpha()
                    and notation.islower()
                    and len(notation) > 1
                ):
                    continue
                symbols.add(notation.translate(_DISPLAY_ESCAPES))
        counts[layer] = (len(literal), len(symbols))
        expressions.update(literal)
        expressions.update(symbols)
    print("distinct TeX and plain symbols by layer", counts)
    assert counts["L2"][0] and counts["L3"][0] and counts["L9"][0] and counts["L10"][0]
    return sorted(expressions)


_NODE_KATEX = """
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
const katex=(await import(pathToFileURL(process.argv[1]).href)).default;
const inputs=JSON.parse(readFileSync(0,'utf8'));
const counts={version:katex.version,distinct:inputs.length,hardCount:0,strictCount:0,failures:[]};
for (const input of inputs) {
  for (const strict of ['ignore','error']) {
    try {
      katex.renderToString(input,{throwOnError:true,strict:strict});
    } catch (err) {
      counts[strict==='error'?'strictCount':'hardCount']++;
      if (counts.failures.length<12) counts.failures.push([input,strict,String(err)]);
    }
  }
}
process.stdout.write(JSON.stringify(counts));
"""


def test_real_node_katex_all_biology_layers():
    node = shutil.which("node")
    assert node, "A real Node runtime is required"
    # Use an existing package, without an npm install, remote lookup or mock.
    dist = Path("web/node_modules/katex/dist/katex.mjs")
    release = Path("D:/Lucern-Release-Repo/dt-src") / dist
    default = release if release.is_file() else ATLAS.parents[2] / dist
    module = Path(os.environ.get("LUCERN_KATEX_MJS", default)).resolve(strict=True)
    expr = _math_inputs()
    result = subprocess.run(
        [node, "--input-type=module", "-e", _NODE_KATEX, str(module)],
        input=json.dumps(expr, ensure_ascii=False),
        capture_output=True,
        encoding="utf-8",
        check=True,
    )
    report = json.loads(result.stdout)
    print("real Node KaTeX", report)
    assert report["distinct"] == len(expr) and report["distinct"] > 0
    assert report["hardCount"] == report["strictCount"] == 0, report


def _transfer_balance(c, p):
    """Reconstruct L4 quantities from the transfer givens, without the bank AST."""
    if c == "01023":
        return sum(p.fov for _ in product(range(p.ratio), repeat=2))
    if c == "01062":
        return p.peptide + p.chains
    if c == "01063":
        return 18 * (p.n * p.chains - (p.n - 1) * p.chains)
    if c == "01064":
        return p.n - p.side + 2 * p.side
    if c == "01073":
        return p.fragments - p.chains
    if c == "02032":
        return p.end + p.loss - p.gain
    if c == "02062":
        return sum(p.delta for _ in range(p.seconds))
    if c == "02092":
        return F(sum(r + p.control for r in (p.mean, p.mean + 2)), 2)
    if c == "02093":
        return p.plateau - sum([p.rate] * 2)
    if c == "03042":
        return p.oxygen + 2 * (p.total - F(p.oxygen, 6))
    if c == "03043":
        return p.release - p.net
    if c == "03051":
        return p.gas - (p.gas - p.oxygen)
    if c == "03061":
        return F(p.front * (100 - p.percent), 100)
    if c == "03071":
        return F(p.rise + p.reduced, 2)
    if c == "03073":
        return p.start + p.regen - p.fix
    if c == "03082":
        return sum([p.net + p.resp] * 3 + [0])
    if c == "03083":
        return p.light - (-p.dark)
    if c == "03092":
        return F(p.rise, p.slope)
    if c == "03093":
        return p.resp - p.inc
    if c == "03102":
        return sum([p.light] * 12 + [-p.resp] * 12)
    if c in {"04042", "05034"}:
        p.n = p.total // p.count // (4 if c == "04042" else 2)
    elif c.startswith(("04", "05")) and hasattr(p, "diploid"):
        assert p.diploid % 2 == 0
        p.n = p.diploid // 2
    if c == "04012":
        return _division(p.n)["G1"][1] * 2**p.rounds
    if c == "04033":
        return F(p.m, 25) * p.total
    if c == "04041":
        return sum(_division(p.n)[phase][2] * p.count for phase in ("S_end", "M_ana"))
    if c == "04042":
        return _division(p.n)["M_ana"][1] // 2
    if c == "05012":
        return _division(p.n)["MI_ana"][0] * p.cells // 2
    if c == "05014":
        return p.cross * len(_crossover("AB", "ab", 1))
    if c == "05023":
        cells = _haploid_products("A" * p.n, "a" * p.n) * p.count
        return len(cells) - len(set(cells))
    if c == "05031":
        return _division(p.n)["MII_meta"][0] * 2 * p.count
    if c == "05032":
        return _division(p.n)["MI_ana"][1] - _division(p.n)["spermatid"][1]
    if c == "05033":
        d = _division(p.n)
        assert d["MII_ana"] == d["G1"]
        return d["MII_ana"][0] * p.count // 2
    if c == "05034":
        k, d, _ = _division(p.n)["MII_meta"]
        return p.count * (d - k)
    if c == "05042":
        d = _division(p.n)
        return (d["M_ana"][0] - d["MII_ana"][0]) * p.cells // 2
    if c == "05071":
        return _copy_labels(p.rounds, 2 * p.n)[0, 0]
    if c == "05072":
        return _copy_labels(2, p.founders * 2 * p.n)[1, 0]
    if c == "06022":
        return sum(
            n * (1 - _fraction(_progeny("Aa", other), "aa"))
            for n, other in ((p.first, "Aa"), (p.second, "aa"))
        )
    if c == "06031":
        group = {"AA": p.x, "aa": p.y}
        return _fraction(_cross_pool(group), "Aa") - _fraction(_self(group), "Aa")
    if c == "06032":
        descendants = _self({"Aa": 1}, p.n)
        return (1 - _fraction(descendants, "Aa")) * p.sample
    if c == "06033":
        descendants = _self({"Aa": 1}, p.n, discard="aa")
        return _fraction(descendants, "AA") * p.sample
    if c == "06034":

        def eggs(n):
            return "A" * n + "a" * (10 - n)

        return p.total * _fraction(_progeny(eggs(p.egg), eggs(p.sperm)), "Aa")
    if c == "06042":
        return prod(len(_progeny(gt, "aa")) for gt in ["Aa"] * p.n + ["AA"] * p.pure)
    if c == "06043":
        gt = _reduced_parent((3, 3, 1, 1))
        assert gt == "Aabb"
        kids = list(_both_loci(right=gt))
        return F(kids.count("AAbb"), len(kids)) * p.total
    if c in ("06052", "06053"):
        doubles = list(_both_loci())
        colored = list(filter(_present, doubles))
        if c == "06052":
            test = list(_both_loci(right="aabb"))
            return p.selfed * F(len(colored), len(doubles)) + p.tested * F(
                sum(map(_present, test)), len(test)
            )
        stable = sum(all(map(_present, _both_loci(g, g))) for g in colored)
        return F(stable, len(colored)) * p.count
    if c == "06062":
        return _fraction(_self({"Aa": p.het, "aa": p.pure}, discard="AA"), "Aa")
    if c == "06063":
        return _fraction(_progeny("aa", "A" * p.survive + "a" * 100), "Aa")
    if c == "06071":
        return len(set(combinations(range(p.n), 2)) - set(combinations(range(p.n - p.missing), 2)))
    if c == "06073":
        orig = {"Ab", "aB"}
        rec = _crossover("Ab", "aB", 1)
        amount = F(0)
        for group, freq in ((orig, 100 - p.rate), (rec, p.rate)):
            for g in group:
                if g[0] + "a" + g[1] + "b" == "Aabb":
                    amount += F(freq, len(group) * 100)
        return amount * p.n
    if c == "06091":
        assert _pedigree_models(False, True, True, False).isdisjoint({"XD"})
        return p.girls - p.sons
    if c == "06092":
        return p.n * _sex_risk(("Zb", "W"), ("ZB", "Zb"), lambda x, y: x + y == "ZbZb")
    if c == "06093":
        return p.n * _sex_risk(("XA", "Xa"), ("XA", "Ya"), lambda x, y: "A" in x + y)
    if c == "06101":
        assert _pedigree_models(False, False, True, True) == {"AR"}
        return p.families * p.children * _fraction(_progeny("Aa", "Aa"), "aa")
    if c == "06102":
        healthy = _self({"Aa": 1}, discard="aa")
        prob = sum(_fraction(healthy, gt) * _fraction(_progeny(gt, "aa"), "aa") for gt in healthy)
        return p.n * prob
    if c == "06103":
        return p.sons * _x_recessive("01", "0", "son")
    if c in ("06111", "06112"):
        states = _outcomes(p.i, p.j)
        if c == "06111":
            return 1 - _fraction(states, (True, True))
        del states[False, False]
        return _fraction(states, (True, True))
    if c == "06113":
        child = _fraction(_progeny("Aa", "Aa"), "aa") * _x_recessive("01", "0", "son")
        return child * _fraction(_outcomes(p.k, p.m), (True, True))
    if c in ("06121", "06122", "06123", "06124"):
        if c != "06124":
            p.d = isqrt(p.sq)
            assert p.d**2 == p.sq
        pop = _equilibrium(p.d)
        if c == "06121":
            return p.total * _fraction(pop, "AA")
        if c == "06124":
            return p.total * _fraction(pop, "Aa")
        del pop["aa"]
        if c == "06122":
            return p.total * _fraction(pop, "AA")
        return _fraction(pop, "Aa") * _fraction(_progeny("Aa", "Aa"), "aa")
    if c == "07022":
        # Only A and T matter for the comparison. Order is immaterial.
        return p.a - p.t
    if c == "07023":
        return 100 - p.a - p.t
    if c == "07024":
        return next(n for n in range(p.bp + 1) if 3 * n + 2 * (p.bp - n) == p.bonds)
    if c == "07033":
        molecules = _copy_labels(p.rounds, p.m)
        return sum(count * (2 - 2 * sum(pair)) for pair, count in molecules.items())
    if c == "07041":
        return p.a * (sum(_copy_labels(p.n).values()) - sum(_copy_labels(p.n - 1).values()))
    if c == "07043":
        return p.m * 2 * (p.bp - (p.bp - 1))
    if c == "07052":
        return list(range(p.start, p.start - p.length, -1))[-1]
    if c == "07062":
        assert (p.length - p.tail) % 3 == 0
        return len(range(3, p.length - p.tail - 3, 3))
    if c == "07064":
        return sum([3] * (p.aa + 1)) * p.n
    if c == "07071":
        return sum(p.n for _ in range(p.copies))
    if c == "07102":
        return p.size * p.groups // 2
    if c == "07122":
        return 100 * _recessive_frequency({"aa": p.aa, "Aa": p.het, "AA": 100 - p.aa - p.het})
    if c == "07123":
        return 1 - _recessive_frequency({"aa": 4, "Aa": p.het, "AA": p.pure})
    if c == "08023":
        routes = [
            ["endothelial-in", "endothelial-out", "cell", "outer", "inner"] for _ in range(p.n)
        ]
        for r in routes[: p.red]:
            r.insert(0, "red cell")
        return sum(map(len, routes))
    if c == "08043":
        return (p.peak - p.loss) - (-70)
    if c == "08052":
        return F(p.ms, 1000) * p.speed * 1000
    if c == "08053":
        return p.ms + p.delay
    if c == "08111":
        return p.metabolic - p.radiation
    if c == "09024":
        return p.primary * (p.multiple - 1)
    if c == "09043":
        cytokine = set(range(p.immune))
        transmitter = set(range(10)) | set(range(60, 60 + p.nerve - 10))
        assert len(cytokine & transmitter) == 10
        return len(set(range(100)) - cytokine - transmitter)
    if c == "09083":
        branches = [p.mean] * p.rooted + [0] * (30 - p.rooted)
        return F(sum(branches), len(branches))
    if c == "10011":
        return F(10 * p.density + 80 - p.death, 10)
    if c == "10012":
        return 400 * F(p.a + p.b, 4)
    if c == "10013":
        return F(p.marked * p.second, 5) - F(p.marked * p.second, 6)
    if c == "10021":
        population = [p.start]
        for _ in range(p.years):
            population.append(population[-1] * 2)
        return population[-1] - population[-2]
    if c == "10022":
        K = p.cap
        p.half = K // 2

        def growth(n):
            return F(p.r, 10) * n * (1 - F(n, K))

        assert growth(p.half) > max(growth(p.half + x) for x in [-1, 1])
        return growth(p.half)
    if c == "10023":
        return p.total - p.total * (1 + F(p.pct, 100)) * (1 - F(p.pct, 100))
    if c == "10032":
        return 200 * F(p.count - p.repeat, 20)
    if c == "10071":
        return sum([p.resp, p.growth, 15])
    if c == "10072":
        return p.intake - (p.feces + 90)
    if c == "10081":
        return F(p.upper, 1) / F(p.eff, 100)
    if c == "10082":
        return (p.a + p.b / F(10, 100)) / F(20, 100)
    if c == "10083":
        return p.total - p.feed
    if c == "11011":
        return 2 * p.total - p.co2
    if c == "11032":
        return 3 * p.avg - p.first - p.second
    if c == "11033":
        return sum([3] * p.triples + [1] * (p.n - p.triples))
    if c == "11062":
        return 2 * p.a + 2 * p.b - (p.a + p.b)
    if c == "11091":
        return 2**p.rounds * _division(p.n)["G1"][1]
    if c == "12022":
        return sum([p.count] * p.n + [p.count + 1] * p.n)
    if c == "12023":
        return F(p.total - 2 * p.tail, 2)
    if c == "12032":
        return 80 - sum((p.a, p.b, 10))
    if c == "12033":
        return p.main - p.back - (35 - 8)
    if c == "12034":
        return len(range(p.stop + 1, p.start))
    if c == "12063":
        molecules = _length_classes(p.n, p.m)
        return sum(v for pair, v in molecules.items() if min(pair) < 2)
    if c == "12064":
        return sum(sum(_length_classes(i, p.m).values()) for i in range(1, p.n + 1))
    if c == "12071":
        return list(range(p.start, p.start - p.length, -1))[-1]
    if c == "12072":
        return sum((p.bp, p.bp + p.extra))
    if c == "12073":
        return 2 * (50 - p.a - p.t)
    if c == "12074":
        a = set(range(p.each))
        b = set(range(p.total - p.each, p.total))
        return len(a & b)
    if c == "12082":
        return sum([p.small] * 2 + [p.large])
    raise AssertionError(c)


def test_all_transfer_calculations_reconstructed_from_visible_givens():
    # Restrict the oracle to the quantities actually printed in the problem.
    # Generation-only parameters, reference_solver and derived answers stay out.
    counts = Counter()
    for row in _rows("variants"):
        s = row["spec"]
        pool = s["variant_pool"]
        if pool["mode"] != "cartesian":
            assert s["symbolic_proof_mode"] == "rubric_and_audit"
            continue
        assert s["reference_solver"] and s["symbolic_proof_mode"] in {
            "plugin_proved",
            "sympy_proved",
        }
        code = _code(s["sub_kc_id"])
        assert code not in counts
        stem = s["stem_zh_template"]
        fields = set(re.findall(r"\{([a-z_][a-z_0-9]*)\}", stem))
        assert fields and not fields.intersection({"ok", "w1", "w2", "w3"})
        seen = set()
        for env, _, valid, _ in _enumerate_full_variant_envs(pool)[0]:
            assert valid
            given = {k: int(env[k]) for k in sorted(fields)}
            signature = tuple(given.values())
            assert signature not in seen, (code, given)
            seen.add(signature)
            target = _transfer_balance(code, SimpleNamespace(**given))
            values = [F(str(env[k])) for k in ("ok", "w1", "w2", "w3")]
            assert values[0] == target and len(set(values)) == 4, (code, given, target, values)
            counts[code] += 1
        assert counts[code] == prod(len(v) for v in pool["params"].values())
    assert len(counts) == 110 and sum(counts.values()) >= 6700
    print("transfer models", len(counts), "Cartesian cases", sum(counts.values()))


def test_offline_examples_use_the_same_denominator_they_describe():
    """Read the figures actually spoken in the lesson and compute their meaning."""
    lessons = {_code(r["sub_kc_id"]): r for r in _rows("feynman")}
    trees = {_code(r["sub_kc_id"]): r for r in _rows("trees")}
    boards = {r["topic_id"]: r for r in _rows("whiteboard_frames")}

    def boundary(code, spoken=True):
        lesson = lessons[code]
        text = lesson["boundary_counterexample_zh"]
        assert text == trees[code]["step_branch_index"]["s2"]["why_this_step_zh"]
        if spoken:
            board = boards[lesson["topic_id"]]
            assert text == board["formula_anatomy_card"]["top_trap"]["counterexample_zh"]
            assert any(text in f["spoken_narration_zh"] for f in board["frames"])
        return text.replace(" ", "")

    # Include both poles until cytokinesis. Read the printed order of the
    # quantities in the prose separately from the order used by the graph.
    for code, stage in [("04041", "M_ana"), ("05031", "MII_ana")]:
        text = boundary(code, spoken=False)
        chromosomes, dna, sisters = _division(1)[stage]
        assert f"{chromosomes}n条染色体、{sisters}条染色单体和{dna}n个核DNA分子" in text
    assert f"两极各得{_division(1)['M_ana'][0] // 2}n条染色体" in boundary("04041", False)
    curve = boards["h_bio.u04.t04"]["formula_anatomy_card"]["hero_formula_latex"]
    for phase, part in zip(("S_end", "M_ana"), curve.split(r"\to"), strict=True):
        assert tuple(map(int, re.findall(r"\d+", part))) == _division(1)[phase]

    def chinese(n):
        units = "零一二三四五六七八九"
        if n < 10:
            return units[n]
        if n == 100:
            return "一百"
        tens, last = divmod(n, 10)
        return (units[tens] if tens > 1 else "") + "十" + (units[last] if last else "")

    def fraction(q):
        return chinese(q.denominator) + "分之" + chinese(q.numerator)

    pop = Counter({"AA": 1, "Aa": 2})
    text = boundary("06031")
    assert "显性纯合子占" + fraction(_fraction(pop, "AA")) in text
    assert "杂合子占" + fraction(_fraction(pop, "Aa")) in text
    for clause, kids in zip(text.split("。")[:2], (_self(pop), _cross_pool(pop)), strict=True):
        assert "隐性纯合子占" + fraction(_fraction(kids, "aa")) in clause
    survivors = _self(Counter({"Aa": 1}), discard="AA")
    kids = _cross_pool(survivors)
    del kids["AA"]
    first, second = boundary("06062", False).split("。")[:2]
    assert "Aa占" + fraction(_fraction(survivors, "Aa")) in first
    assert "Aa占" + fraction(_fraction(kids, "Aa")) in second

    frequency = F(1, 5)
    equilibrium = _equilibrium(frequency.denominator)
    text = boundary("06122")
    assert "致病基因频率为" + fraction(frequency) in text
    percent = 100 * _fraction(equilibrium, "Aa")
    assert percent.denominator == 1 and "百分之" + chinese(int(percent)) in text
    del equilibrium["aa"]
    assert "未患病者作分母则占" + fraction(_fraction(equilibrium, "Aa")) in text

    text = boundary("07033")
    copies = _copy_labels(3)
    n = sum(copies.values())
    hybrids = sum(v for pair, v in copies.items() if sum(pair) == 1)
    heavy = sum(sum(pair) * v for pair, v in copies.items())
    assert "复制三轮后共有" + chinese(n) + "个双链分子" in text
    assert ("两" if hybrids == 2 else chinese(hybrids)) + "个在中带" in text
    assert chinese(2 * n) + "条单链" in text and "重链只占" + fraction(F(heavy, 2 * n)) in text
    text = boundary("08043")
    assert "负七十毫伏" in text and "正三十毫伏" in text
    assert "幅度是" + chinese(30 - (-70)) + "毫伏" in text
    text = boundary("10081")
    costs = {(links, eff): 1 / eff**links for links, eff in product((1, 2, 3), (F(1, 10), F(1, 5)))}
    assert min(costs, key=costs.get) == (1, F(1, 5))
    assert "可任选路径" in text and "最短食物链" in text and "最高传递效率" in text
    trials = _length_classes(3)
    text = boundary("12063")
    assert "第三轮末共有" + chinese(sum(trials.values())) + "个双链分子" in text
    assert trials[2, 2] == 2 and "两个双链的两端均已限定" in text


def test_card_questions_work_without_the_original_choice_list():
    # The concept map shows just the prompt until the student asks for a check.
    questions = {
        "h_bio.u02.t03.s3": (
            "一种细胞结构把核内物质与细胞质分隔开，并允许部分大分子经孔道交换。它是生物膜系统的哪一部分？",
            "核膜",
            "核糖体",
        ),
        "h_bio.u04.t03.s3": (
            "要由根尖细胞中各期所占比例估计持续时间，所选区域和细胞周期的同步性应满足什么条件？",
            "不同步的分生区细胞",
            "同步停在中期的细胞",
        ),
        "h_bio.u05.t01.s4": (
            "两条同源染色体的标记组合为AB和ab，大写表示显性。携带A的重组型是哪一种？",
            "含一个显性标记的Ab",
            "含两个显性标记的AB",
        ),
        "h_bio.u05.t05.s2": (
            "雌雄双方都能产生多种基因型的配子。与雌雄配子按固定方式配对相比，随机受精能直接增加什么？",
            "合子基因型组合的多样性",
            "雌雄配子各自的类型数",
        ),
        "h_bio.u06.t08.s1": (
            "检验果蝇白眼基因位于X染色体上的假设时，记录子代眼色后，还应按个体的哪项特征分组统计？",
            "性别",
            "翅型",
        ),
        "h_bio.u07.t04.s2": (
            "两段双链DNA的长度和四种碱基各自的含量都相同。什么差异仍能使两者携带不同的遗传信息？",
            "碱基排列顺序",
            "碱基组成比例",
        ),
        "h_bio.u10.t04.s2": (
            "在同一片林中，不同高度的树洞和枝条适合不同鸟类筑巢。除食物分布外，这体现了哪种资源的分层？",
            "栖息空间",
            "活动时间",
        ),
        "h_bio.u10.t04.s4": (
            "两地取样深度相同，一地每份土样覆盖的面积更大。若按每份土样所占的空间大小统一取样量，应使哪项指标一致？",
            "土样体积",
            "类群数量",
        ),
        "h_bio.u07.t12.s1": (
            "同一环境中，种群已有可遗传的性状差异。自然选择通过影响生存和繁殖机会，直接作用于哪个层次？",
            "作用于个体的表型",
            "作用于等位基因频率",
        ),
    }
    lessons = {r["sub_kc_id"]: r for r in _rows("feynman")}
    facts, alternatives, explanations = _scenario_choices()
    for kc, (question, expected, wrong) in questions.items():
        assert facts[question] == expected
        assert alternatives[question] == {wrong}
        record = lessons[kc]["why_invent_zh"].partition("为例，")[-1]
        prompt, mark, answer = record.rpartition("？")
        assert prompt + mark == question
        assert answer == expected + "。" + explanations[question]
    assert (
        explanations["叶肉细胞中用作环流参照物的绿色颗粒是什么？"]
        == "叶绿体含叶绿素，个体大小也适合用普通光学显微镜观察。"
    )
    recombinants = {a + b for a in "Aa" for b in "Bb"} - {"AB", "ab"}
    assert sorted(x for x in recombinants if x.startswith("A")) == ["Ab"]
    reason = explanations[questions["h_bio.u05.t01.s4"][0]]
    assert all(x in reason for x in ["Ab", "aB", "AB", "亲本型"])


@pytest.mark.parametrize(
    ("template", "heading", "control", "reading"),
    [
        (
            "bio_dna_pcr_sim_v1",
            "Semiconservative replication and ideal doubling",
            "Choose a counting model",
            "Duplexes 8",
        ),
        (
            "bio_membrane_transport_enzyme_v1",
            "Membrane transport and enzyme activity",
            "Choose a graph",
            "Pump powered",
        ),
        (
            "bio_photo_resp_v1",
            "Light and the CO₂ balance of a leaf",
            "Choose a condition",
            "Net 22.82",
        ),
        (
            "bio_cell_division_sync_v1",
            "Counting chromosomes, DNA and chromatids",
            "Choose a division type",
            "Anaphase I",
        ),
        (
            "bio_punnett_pedigree_v1",
            "Check inheritance probabilities with a Punnett square",
            "Choose a single-locus model",
            "Zygotes AA 1/4",
        ),
        (
            "bio_homeostasis_loop_v1",
            "Hormone control and negative feedback",
            "Choose a regulated variable",
            "TRH · Stable",
        ),
        (
            "bio_action_potential_v1",
            "Action potentials and meter deflections",
            "Choose a stimulus site relative to the electrodes",
            "Rest -70.0 mV",
        ),
        (
            "bio_population_ecosystem_flow_v1",
            "Population growth, energy and carbon",
            "Choose an ecological model",
            "Peak growth 90.0",
        ),
        (
            "bio_plasmid_digest_gel_v1",
            "Circular DNA fragments and band positions",
            "Choose a circular DNA map",
            "1200 + 3600 = 4800 bp",
        ),
    ],
)
def test_bio_lab_english_controls_and_results(template, heading, control, reading):
    from tests.learning.test_v1_1_g1_kit_and_diagram_fixes import (
        _parse_html_for_node,
        _run_node_templates,
    )

    # Exercise the actual document after metadata replacement and the first
    # draw. Static headings alone miss captions rebuilt on clicks and reset.
    raw = render_visualizer_template(template, {}, lang="en")
    dom, scripts, _ = _parse_html_for_node(raw)
    scripts.append(
        """
        (function(expected){
            const labels = [];
            function collect(node){
                const name=node.getAttribute('aria-label');
                if(name) labels.push(name);
                for(const child of node.childNodes)collect(child);
            }
            collect(document.body);
            if(document.querySelector("h1").textContent!==expected[0]) throw Error("Heading: "+document.querySelector("h1").textContent);
            if(!labels.includes(expected[1])) throw Error("Controls: "+JSON.stringify(labels));
        })("""
        + json.dumps([heading, control])
        + ");"
    )
    [item] = _run_node_templates([dict(id=template, dom=dom, scripts=scripts, exerciseAll=True)])
    assert item["ok"], item.get("error")
    first, *states = item["states"]
    reset = [s for s in states if s["tag"] == "reset"]
    assert reset
    for state in reset:
        for field in ("kpis", "texts", "byIdText", "elements", "allSvgGeom"):
            assert first[field] == state[field], (template, field)
    assert reading in " ".join(v["text"] for v in first["kpis"])
    # Keep the labels clear of the subsequent color swatch or graph origin.
    if template == "bio_membrane_transport_enzyme_v1":
        assert first["byIdText"]["bte-legend-1"] == "Facilitated diffusion"
    if template == "bio_photo_resp_v1":
        assert {"Gross uptake", "Net uptake"} <= {v["text"] for v in first["texts"]}
    if template == "bio_cell_division_sync_v1":
        from xml.etree import ElementTree

        svg = ElementTree.fromstring(re.search(r"<svg\b.*?</svg>", raw, re.S)[0])
        axes = [g for g in svg.iter("g") if g.find("polyline") is not None]
        assert len(axes) == 3
        for axis in axes:
            label = axis.find("text")
            left = float(re.search(r"M(\d+)", axis.find("path").get("d"))[1])
            assert left - float(label.get("x")) >= 6
            assert "text-anchor:end" in label.get("style", "")
    for state in item["states"]:
        labels = [node["text"] for node in state["texts"] + state["kpis"]]
        labels.extend(state["byIdText"].values())
        for label in labels:
            assert not re.search(
                r"[\u3400-\u9fff，。、；：！？（）]|\b(?:undefined|NaN|Infinity)\b", label
            ), (template, state["tag"], label)


_CHECK_LOCALIZED_CARD = """
(function(expected) {
  function equal(actual, wanted, field) {
    if(actual!==wanted) throw Error(field+' · '+actual+' / '+wanted);
  }
  const get=id=>document.getElementById('bc-'+id);
  const click=el=>el.dispatchEvent(new Event("click",{bubbles:true}));
  const text=id=>get(id).textContent;
  equal(document.querySelector('h1').textContent,expected.title,'title');
  equal(document.querySelector('title').textContent,expected.title,'page title');
  if (!expected.topic) return;
  equal(document.querySelector('.kit-sub').textContent,expected.topic,'topic');
  equal(get('point').getAttribute('aria-label'),'Choose a concept','selector');
  const points=Array.from(get('point').querySelectorAll('button'));
  const sides=Array.from(get('side').querySelectorAll('button'));
  const side=id=>click(sides.find(b=>b.getAttribute('data-val')===id));
  function hidden(){
    equal(text('answer'),'','hidden answer');
    equal(get('check').getAttribute('aria-expanded'),'false','closed');
    equal(get('answer').style.display,'none','hidden');
    equal(text('check'),'Show answer','control');
  }
  equal(points.length,expected.items.length,'point count');
  const notes=Array.from(document.querySelector('.ve-cap').querySelectorAll('li'));
  equal(notes[0].textContent,expected.intuition,'intuition');
  equal(notes[1].textContent,expected.bridge,'lesson order');
  equal(notes[2].textContent,expected.counterexample,'shared counterexample');
  const checkInitial=()=>{
    equal(text('current'),expected.title,'current');
    equal(text('detail'),expected.first,'explanation');
    equal(get('check').style.display,'none','hidden control');
    hidden();
  };
  checkInitial();
  if (!expected.exercise) return;
  const labels=Array.from(document.querySelectorAll("text")).map(n=>n.textContent);
  for(const [i,pt] of expected.items.entries()) {
    if(!labels.includes(pt.term)||!labels.includes(pt.criterion)) throw Error('Missing diagram label '+pt.term);
    click(points[i]); hidden();
    equal(text('current'),pt.title,'sibling');
    side('idea');
    equal(text('detail'),pt.idea,'idea');
    side('boundary');
    equal(text('detail'),pt.boundary,'boundary');
    side('example'); hidden();
    equal(text('detail'),pt.prompt,'question');
    if(get('check').style.display==='none') throw Error('Check unavailable');
    click(get('check'));
    equal(text('answer'),pt.answer+' '+pt.idea,'answer');
    equal(get('check').getAttribute('aria-expanded'),'true','opened');
    equal(text('check'),'Hide answer','control');
    click(get('check')); hidden();
    click(get('check'));
    click(points[(i+1)%points.length]); hidden();
    click(get('check')); side('idea'); hidden();
  }
  side('example'); click(get('check')); click(get('reset')); checkInitial();
})
"""


def test_english_biology_labs_and_concept_cards_keep_kc_identity_and_hide_answers():
    from tests.learning.test_v1_1_g1_kit_and_diagram_fixes import (
        _parse_html_for_node,
        _run_node_templates,
    )

    book = _json(SUBJECT / "kit_en.json")
    cards = book["cards"]
    captions = book["captions"]
    chapters = {w["topic_name_zh"]: w for w in _rows("whiteboard_frames")}
    lessons = {r["sub_kc_id"]: r for r in _rows("feynman")}
    pending = []
    seen = set()
    triggered = set()
    counts = Counter()
    for kc, record in _kcs().items():
        binding = record["visualizer_binding"]
        tid = binding["template_id"]
        if tid == "bio_cell_evidence_v1":
            continue  # This extension builds its two languages directly.
        params = binding["default_params"]
        title = params["title_zh"]
        seen.add(title)
        expected = {"title": captions[title]}
        if topic := params.get("subtitle_zh"):
            seen.add(topic)
            card = cards[topic]
            points = card["points"]
            ids = chapters[topic]["sub_kc_ids"]
            assert kc in ids
            assert set(points) == {k.removeprefix("h_bio.") for k in ids}
            items = []
            for key in ids:
                name = lessons[key]["name_zh"]
                point = points[key.removeprefix("h_bio.")]
                assert point["prompt"].endswith("?") and point["answer"].strip()
                assert not re.search(r"[\u3400-\u9fff]", " ".join(point.values()))
                assert point["answer"] not in point["prompt"]
                items.append(dict(title=captions[name], **point))
            panel = chapters[topic]["formula_anatomy_card"]
            cells = chapters[topic]["declarative_micro_chart"]["data"]["nodes"][1:]
            terms = {node["name"]: item["term"] for node, item in zip(cells, items, strict=True)}
            terms.update(
                {
                    lessons[key]["name_zh"]: item["term"]
                    for key, item in zip(ids, items, strict=True)
                }
            )
            refs = re.findall("“([^”]+)”", panel["prev_next_bridge_zh"])
            first, last, check = [terms[name] for name in refs]
            trap = panel["top_trap"]["counterexample_zh"]
            example = next(
                item["boundary"]
                for key, item in zip(ids, items, strict=True)
                if lessons[key]["boundary_counterexample_zh"] == trap
            )
            expected.update(
                topic=captions[topic],
                items=items,
                intuition=card["intuition"],
                bridge=f"Compare “{first}” with “{last}”. Use “{check}” to check your reasoning.",
                counterexample=example,
                first=items[ids.index(kc)]["idea"],
                exercise=topic not in triggered,
            )
            counts["cards"] += 1
            if topic not in triggered:
                counts["questions"] += len(items)
            triggered.add(topic)
        else:
            counts["models"] += 1
        raw = render_visualizer_template(tid, kc_id=kc, lang="en")
        dom, scripts, _ = _parse_html_for_node(raw)
        scripts.append(_CHECK_LOCALIZED_CARD + "(" + json.dumps(expected) + ");")
        pending.append(dict(id=kc, dom=dom, scripts=scripts))
    assert set(cards) == triggered and len(cards) == 98
    assert set(captions) == seen
    assert counts == Counter(cards=265, models=91, questions=322)
    for start in range(0, len(pending), 20):
        batch = pending[start : start + 20]
        results = _run_node_templates(batch)
        assert len(results) == len(batch)
        for result in results:
            assert result["ok"], (result["id"], result.get("error"))


def test_biology_choice_feedback_uses_the_selected_scenario_not_the_topic_summary():
    """The same reasoning is shown with and without the final answer reveal."""
    counts = Counter()
    for layer in ("banks", "variants", "boss"):
        for row in _rows(layer):
            spec = row["spec"]
            transfer = spec["unseen_transfer"]
            for step in spec["steps"] + transfer["steps"]:
                if step["answer_type"] != "choice":
                    continue
                answer = step["options"][step["expected_answer"]]
                assert step["why_zh"] + "因此选择“" + answer + "”。" == step["action_zh"], (
                    spec["sub_kc_id"],
                    step["prompt_zh"],
                    step["why_zh"],
                )
                if step["prompt_zh"] == "{sc}":
                    assert step["why_zh"] == "{reason}"
                    counts["dynamic"] += 1
                    counts["scenarios"] += len(spec["variant_pool"]["scenarios"])
                else:
                    counts["fixed"] += 1
            assert transfer["why_zh"] == transfer["steps"][-1]["why_zh"]
            counts["transfer"] += 1
            # Also check the rendered result. The option shuffler must not
            # substitute the letter for the option text in the explanation.
            item = _sample(row, seed=17)
            for st in item.steps:
                if st.answer_type != "choice":
                    continue
                reason = st.why_zh
                assert reason.endswith("。") and "{reason}" not in reason
                assert st.action_zh == reason + "因此选择“" + st.options[st.expected_answer] + "”。"
                assert len(list(_split_claims(st.prompt_zh, reason))) == len(
                    list(_split_claims(st.prompt_zh, st.options[st.expected_answer]))
                )
    assert counts == Counter(dynamic=970, scenarios=40220, fixed=3621, transfer=1177)


def test_seedling_comparisons_distinguish_controlled_light_from_a_confound():
    facts, wrong, reasons = _scenario_choices()

    def unique(marker):
        (q,) = [q for q in facts if marker in q]
        return q

    light = unique("完全营养组和仅缺镁组的光照")
    assert facts[light] == "无关变量"
    assert all(x in reasons[light] for x in ("供镁", "相同且适宜", "干扰"))
    iron = unique("缺铁组的光照也较弱")
    assert facts[iron] == "还不能单独确定铁的影响"
    assert "供铁和光照同时变化" in reasons[iron]
    assert "仅看缺铁组前后" in reasons[iron] and "组成元素" in reasons[iron]
    assert wrong[iron] == {
        "铁是叶绿素的中心元素",
        "叶色变浅全是缺铁所致",
        "仅看缺铁组前后就能排除光照影响",
    }
    design = unique("为单独检验镁的作用")
    assert facts[design] == "是否供应镁元素"
    assert all(x in reasons[design] for x in ("无机盐", "光照", "供能"))
    restore = unique("同期观察，补镁组新叶转绿")
    assert facts[restore] == "支持缺镁与失绿有关"
    assert "不能推出" in reasons[restore] and "同期" in reasons[restore]
    original = "缺镁幼苗出现黄化后，哪一组处理能补充因果证据？"
    assert facts[original] == "补回适量镁" and "继续缺镁" in reasons[original]
    assert wrong[original] == {"只增加光照"}
    k = "h_bio.u01.t03.s3"
    control = "hb_control_var_multi_change"
    contrast = "hb_blank_vs_mutual_control_err"
    nutrient = "hb_water_salt_func_mix"
    expected = {
        "铁是叶绿素的中心元素": nutrient,
        "叶色变浅全是缺铁所致": control,
        "仅看缺铁组前后就能排除光照影响": contrast,
        "是否用糖代替镁盐": nutrient,
        "供镁情况和光照": control,
        "是否停供全部无机盐": contrast,
        "自变量": control,
        "只增加光照": control,
    }
    mapped = set()

    def check(q, challenge, code):
        changes = [(p, w) for p, w in _split_claims(q, challenge) if facts[p] != w]
        if len(changes) == 1:
            part, w = changes[0]
            if part in (light, iron, design, original):
                assert code == expected[w], (part, w, code)
                mapped.add(w)

    for layer in ("banks", "variants"):
        for row in _rows(layer):
            spec = row["spec"]
            if spec["sub_kc_id"] != k:
                continue
            for st in spec["steps"] + spec["unseen_transfer"]["steps"]:
                if st["prompt_zh"] == "{sc}":
                    assert st["hints"][0]["prompt_zh"] == "{cue}"
                    for sc in spec["variant_pool"]["scenarios"]:
                        if iron in sc["sc"]:
                            assert "数清" in sc["cue"] and facts[iron] not in sc["cue"]
                        for key, code in st["distractor_misconceptions"].items():
                            w = st["options"][key].strip("{}")
                            check(sc["sc"], sc[w], code)
                else:
                    for key, code in st["distractor_misconceptions"].items():
                        check(st["prompt_zh"], st["options"][key], code)
            for seed in range(5):
                sample = _sample(row, seed)
                assert all("{cue}" not in st.hints[0].prompt_zh for st in sample.steps)
    assert mapped >= wrong[iron] | wrong[design] | {"自变量"}
    tree = offline_tutor_store.get_tutor_tree(k)
    assert "光照" in tree["misconception_index"][control]["socratic_zh"]
    assert "同期" in tree["step_branch_index"]["s2"]["why_this_step_zh"]


def test_telomere_records_support_association_not_causal_direction():
    facts, alternatives, why = _scenario_choices()
    (question,) = [q for q, answer in facts.items() if answer == "端粒长度与增殖能力有关"]
    assert "只比较了这两项指标" in question
    assert all(
        x in why[question] for x in ("相关", "不能确定因果方向", "没有测量自由水", "已经凋亡")
    )
    expected = {
        "增殖能力下降导致端粒缩短": "hb_concept_wording_causal_gap",
        "端粒缩短反映细胞自由水减少": "hb_water_salt_func_mix",
        "端粒缩短说明细胞已经凋亡": "hb_apoptosis_autophagy_cancer_err",
    }
    assert alternatives[question] == expected.keys()
    seen = Counter()
    for layer in ("banks", "variants", "boss"):
        for row in _rows(layer):
            spec = row["spec"]
            for st in spec["steps"] + spec["unseen_transfer"]["steps"]:
                if question not in st["prompt_zh"]:
                    continue
                assert why[question] in st["why_zh"]
                assert "实际测量" in st["hints"][0]["prompt_zh"]
                seen[layer] += 1
                if layer == "banks":
                    assert {
                        st["options"][i]: v for i, v in st["distractor_misconceptions"].items()
                    } == expected
    assert seen == Counter(banks=1, variants=3, boss=2)
    tree = offline_tutor_store.get_tutor_tree("h_bio.u04.t06.s1")
    for code, marker in zip(expected.values(), ("引起", "自由水", "细胞衰老"), strict=True):
        assert marker in tree["misconception_index"][code]["socratic_zh"]


def test_telomere_transfer_diagnostics_point_to_an_actual_wrong_component():
    patterns = {
        "t06.s1": {
            "hb_apoptosis_autophagy_cancer_err": ("总数增加", "新增"),
            "hb_concept_wording_causal_gap": ("自由水", "新增"),
            "hb_water_salt_func_mix": ("自由水", "自由水"),
        },
        "t06.s2": {
            "hb_cell_diff_totipotency": ("坏死", "恢复"),
            "hb_concept_wording_causal_gap": ("坏死", "凋亡"),
            "hb_apoptosis_autophagy_cancer_err": ("已经凋亡", "凋亡"),
        },
        "t06.s3": {
            "hb_apoptosis_autophagy_cancer_err": ("总数增加", "只数新增"),
            "hb_exp_conclusion_overreach": ("导致端粒", "两项指标"),
            "hb_concept_wording_causal_gap": ("导致端粒", "净变化"),
        },
        "t03.s1": {
            "hb_root_tip_squash_step_err": ("低倍镜", "低倍镜"),
            "hb_control_var_multi_change": ("导致端粒", "其他影响因素"),
            "hb_concept_wording_causal_gap": ("导致端粒", "因果方向"),
        },
        "t04.s3": {
            "hb_dna_per_chrom_ratio_curve": ("后期", "核DNA总量"),
            "hb_cell_cycle_order_and_g0": ("后期", "核膜"),
            "hb_concept_wording_causal_gap": ("导致端粒", "因果方向"),
        },
    }
    found = set()
    for layer in ("variants", "boss"):
        for row in _rows(layer):
            spec = row["spec"]
            trial = spec["unseen_transfer"]
            if "端粒逐渐缩短" not in trial["stem_zh"]:
                continue
            step = trial["steps"][-1]
            k = spec["sub_kc_id"]
            topic = k.removeprefix("h_bio.u04.")
            found.add(topic)
            tags = step["distractor_misconceptions"]
            assert set(tags.values()) == patterns[topic].keys()
            for choice in trial["final_options"]:
                letter = choice["key"]
                assert choice["text"] == step["options"][letter]
                if letter not in tags:
                    continue
                code = choice["misconception_code"]
                assert code == tags[letter]
                wrong, hint = patterns[topic][code]
                assert wrong in choice["text"], (topic, code)
                branch = offline_tutor_store.get_misconception_branch(k, code)
                assert hint in branch["socratic_zh"], (topic, code)
            # A single correct subanswer must not identify the whole combination.
            columns = zip(
                *(_split_claims(trial["stem_zh"], x) for x in step["options"].values()), strict=True
            )
            for column, (_, correct) in zip(
                columns, _split_claims(trial["stem_zh"], trial["final_answer"]), strict=True
            ):
                freq = Counter(value for _, value in column)
                assert freq[correct] == 2 and sorted(freq.values()) == [2, 2]
    assert found == patterns.keys()


def test_biology_combination_choices_balance_each_component():
    counts = Counter()

    def check(layer, answers):
        parts = [re.split("[①②③④]", text)[1:] for text in answers]
        if len(parts[0]) < 2:
            return
        assert len(answers) == 4
        for column in zip(*parts, strict=True):
            freq = Counter(value.strip() for value in column)
            assert sorted(freq.values()) == [2, 2], (layer, column)
        counts[layer] += 1

    for layer in ("banks", "variants", "boss"):
        for row in _rows(layer):
            sp = row["spec"]
            for sample in sp["variant_pool"].get("scenarios", ()):
                check(layer, [sample[x] for x in ("ok", "w1", "w2", "w3")])
            for st in sp["steps"] + sp["unseen_transfer"]["steps"]:
                if st["answer_type"] == "choice" and st["prompt_zh"] != "{sc}":
                    check(layer, list(st["options"].values()))
    assert counts == Counter(banks=5358, variants=32396, boss=3780)


def test_auxin_effect_uses_the_concurrent_control_even_below_peak():
    facts, alternatives, why = _scenario_choices()
    prompts = [q for q in facts if "未加生长素的溶剂对照组平均伸长" in q]
    assert len(prompts) == 2
    for q in prompts:
        assert all(
            key in q for key in ("随机分组", "溶剂用量", "其他条件相同", "相同时间", "差异可靠")
        )
        mm = [int(n) for n in re.findall(r"(\d+) mm", q)]
        if len(mm) == 2:
            treated, control = mm
            assert 0 < treated < control and facts[q] == "抑制" and alternatives[q] == {"促进"}
            assert f"少{control - treated} mm" in why[q]
        else:
            control, peak, treated = mm
            assert control < treated < peak and facts[q] == "不能" and alternatives[q] == {"能"}
            assert f"多{treated - control} mm" in why[q] and "促进程度减弱" in why[q]
    question = offline_tutor_store.get_misconception_branch(
        "h_bio.u09.t06.s2", "hb_auxin_high_inhib_vs_low_prom"
    )["socratic_zh"]
    assert "溶剂对照" in question and "峰值" in question


def test_glycolysis_end_and_later_fermentation_have_distinct_atp_roles():
    facts, options, why = _scenario_choices()
    (ethanol,) = [q for q in facts if "只看丙酮酸转成酒精和二氧化碳" in q]
    (lactate,) = [q for q in facts if "仅把一分子丙酮酸还原为乳酸" in q]
    (net,) = [q for q in facts if "把糖酵解记作第一阶段" in q]
    assert facts[ethanol] == "不会" and facts[lactate] == "0分子" and facts[net] == "第一阶段"
    assert "形成丙酮酸的同时合成ATP" in why[ethanol]
    assert all("氧化型辅酶Ⅰ" in why[q] for q in (ethanol, lactate, net))
    assert all("净生成2分子ATP" in why[q] or "净生成的2分子ATP" in why[q] for q in (lactate, net))
    assert options[net] == {"第二阶段", "两个阶段都生成", "只靠原有储备"}
    expected = {
        "第二阶段": "hb_anaerobic_atp_stage_err",
        "两个阶段都生成": "hb_concept_wording_causal_gap",
        "只靠原有储备": "hb_atp_store_vs_turnover_err",
    }
    seen = 0
    for layer in ("banks", "variants", "boss"):
        for row in _rows(layer):
            sp = row["spec"]
            if not sp["sub_kc_id"].startswith("h_bio.u03.t03."):
                continue
            assert "合成 ATP 的反应发生在丙酮酸形成之前" not in json.dumps(sp, ensure_ascii=False)
            for part in (sp, sp["unseen_transfer"]):
                for step in part["steps"]:
                    if step["prompt_zh"] == net:
                        assert {
                            step["options"][j]: tag
                            for j, tag in step["distractor_misconceptions"].items()
                        } == expected
                        seen += 1
    assert seen == 1


def test_aerobic_atp_carbon_dioxide_and_oxygen_are_assigned_to_the_right_stages():
    facts, options, why = _scenario_choices()
    (atp,) = [q for q in facts if "氧化磷酸化正常时，合成ATP最多" in q]
    (co2,) = [q for q in facts if "氧化脱羧等反应主要在哪里" in q]
    (water,) = [q for q in facts if "第二阶段与丙酮酸一同写在反应物" in q]
    oxygen = "氧气在有氧呼吸中直接参与哪个阶段？"
    assert facts[atp] == facts[oxygen] == "第三阶段"
    assert facts[co2] == "线粒体基质" and "通过外膜" in why[co2]
    assert facts[water] == "水" and options[water] == {"分子氧"}
    assert "质子梯度" in why[atp] and "第二阶段" in why[water]
    assert all(s in why[oxygen] for s in ("不直接消耗分子氧", "内膜", "接受电子", "水"))
    card = offline_tutor_store.get_feynman_card("h_bio.u03.t02.s2")
    assert water in card["why_invent_zh"] and why[water] in card["why_invent_zh"]


def test_oxygen_diffusion_endpoints_do_not_relocate_the_respiratory_chain():
    facts, options, why = _scenario_choices()
    for start, layers in (("细胞质基质", 2), ("组织液", 3)):
        (q,) = [q for q in facts if q.startswith(f"氧分子从{start}") and "线粒体基质" in q]
        assert facts[q] == f"{layers}层" and options[q] == {f"{layers * 2}层"}
        assert f"{layers}层生物膜" in why[q] and f"{layers * 2}层磷脂分子" in why[q]
        assert "外膜" in why[q] and "内膜" in why[q] and "氧" in why[q]
        assert "不表示" in why[q] or "不能由扩散终点" in why[q]
    card = offline_tutor_store.get_feynman_card("h_bio.u08.t02.s3")
    assert "2层生物膜" in card["why_invent_zh"] and "4层磷脂分子" in card["why_invent_zh"]


def _check_bio_numeric_paths(k, oracle):
    """Check every parameter combination, then grade a shuffled instance of each form."""
    counts = Counter()
    binding = get_atlas_registry().get_kc(k).verifier_binding
    for layer in ("banks", "variants", "boss"):
        for row in _rows(layer):
            sp = row["spec"]
            if sp["sub_kc_id"] != k:
                continue
            raw = sp["steps"][-1]
            if raw["answer_type"] != "numeric":
                continue
            assert raw["expected_answer"] == "{ok}" and raw["prompt_zh"] == sp["stem_zh_template"]
            assert (
                raw["action_zh"]
                == sp["concept_rubric"][1]["point_zh"]
                == raw["hints"][2]["text_zh"]
            )
            codes = raw["distractor_misconceptions"]
            for options, field in ((sp["eedi_choices"], "text_zh"), (sp["final_options"], "text")):
                assert {
                    o[field]: o["misconception_code"]
                    for o in options
                    if o.get("misconception_code")
                } == codes
            for params, _, valid, error in _enumerate_full_variant_envs(sp["variant_pool"])[0]:
                assert valid, error
                correct, errors = oracle(layer, SimpleNamespace(**params))
                assert params["ok"] == correct and correct not in errors
                assert len(errors) == len(codes) == 3
                assert {params[slot[1:-1]]: code for slot, code in codes.items()} == errors, (
                    k,
                    params,
                    codes,
                )
                counts[layer] += 1
            for seed in (1, 7, 19):
                shown, _ = _prepare_problem_spec(_sample(row, seed), seed=seed)
                step = shown.steps[-1]
                assert step.answer_type == "numeric"
                assert set(step.distractor_misconceptions.values()) == set(codes.values())
                for value, code in [
                    (step.expected_answer, ""),
                    *step.distractor_misconceptions.items(),
                ]:
                    grade = _grade_step_answer(
                        expected_answer=step.expected_answer,
                        user_answer=value,
                        answer_type=step.answer_type,
                        options=step.options,
                        distractor_misconceptions=step.distractor_misconceptions,
                        step_checker=step.checker,
                        kc_default_checker=binding["checker"],
                        kc_default_plugin=binding["plugin"],
                        subject_id=shown.subject_id,
                        prompt_zh=step.prompt_zh,
                        language="zh",
                    )
                    assert grade.is_correct == (not code) and grade.misconception_code == code, (
                        k,
                        value,
                        grade,
                    )
    return counts


def test_carbon_fixation_balances_count_only_the_unreduced_product():
    k = "h_bio.u03.t07.s1"
    carbon = "hb_photo_o2_source_isotope_err"
    direction = "hb_photo_c3_c5_shift_err"
    omitted = "hb_concept_wording_causal_gap"

    def oracle(layer, p):
        if layer == "banks":
            made = (5 + 1) * p.fixed // 3
            return made - p.used, {
                made + p.used: direction,
                made: omitted,
                p.fixed - p.used: carbon,
            }
        made = p.rise + p.reduced
        return made * 3 // (5 + 1), {
            made: carbon,
            (p.reduced - p.rise) // 2: direction,
            p.reduced // 2: omitted,
        }

    assert _check_bio_numeric_paths(k, oracle) == Counter(banks=63, variants=60)
    for layer in ("banks", "variants"):
        (sp,) = [
            r["spec"]
            for r in _rows(layer)
            if r["spec"]["sub_kc_id"] == k and r["spec"]["steps"][-1]["answer_type"] == "numeric"
        ]
        step = sp["steps"][-1]
        assert "还原前" in step["prompt_zh"] or "尚未被还原" in step["prompt_zh"]
        assert "消耗" in step["why_zh"] and step["hints"][1]["sub_expected"] == "相等"
    for code, word in [(carbon, "五碳受体"), (direction, "倒推生成量"), (omitted, "漏掉")]:
        assert word in offline_tutor_store.get_misconception_branch(k, code)["socratic_zh"]


def test_light_and_carbon_reactions_keep_energy_and_reducing_power_distinct():
    facts, wrong, why = _scenario_choices()
    k = "h_bio.u03.t07.s1"
    raw = next(r["spec"] for r in _rows("banks") if r["spec"]["sub_kc_id"] == k)
    transfer = raw["unseen_transfer"]["steps"][-1]
    coupling = transfer["prompt_zh"]
    assert not re.search(r"ATP|NADPH", transfer["hints"][0]["text_zh"])
    assert "能量和还原力分别" in coupling
    (coenzyme,) = [q for q in facts if "供三碳化合物还原使用的还原型辅酶" in q]
    (adp,) = [q for q in facts if "可再次用于光合磷酸化" in q]
    membrane = "叶绿体中直接吸收光能并进行水光解的结构是什么？"
    stroma = "菠菜叶肉细胞的卡尔文循环中固定二氧化碳的场所在哪里？"
    water = "水在光反应中分解，释放哪种气体？"
    assert facts[membrane] == "类囊体薄膜" and facts[stroma] == "叶绿体基质"
    assert facts[water] == "氧气" and all("光系统Ⅱ" in why[q] for q in (water, membrane))
    assert facts[adp] == "ADP" and wrong[adp] == {"AMP"} and "无机磷酸" in why[adp]
    assert facts[coenzyme] == "NADPH" and wrong[coenzyme] == {"NADH"}
    assert all(w in why[coenzyme] for w in ("辅酶Ⅰ", "辅酶Ⅱ", "还原力", "NADH"))
    assert facts[coupling] == "ATP和NADPH"
    assert all(
        s in why[coupling] for s in ("ATP提供能量", "NADPH提供还原力", "NADH", "ADP", "氧气")
    )
    expected = {"ATP和氧气": "氧气", "ADP和NADPH": "ADP", "ATP和NADH": "辅酶"}
    assert wrong[coupling] == set(expected)
    seen = Counter()
    for layer in ("banks", "variants", "boss"):
        for row in _rows(layer):
            sp = row["spec"]
            for part in (sp, sp["unseen_transfer"]):
                for st in part["steps"]:
                    prompt = st["prompt_zh"]
                    questions = (
                        [sc["sc"] for sc in sp["variant_pool"].get("scenarios", ())]
                        if prompt == "{sc}"
                        else [prompt]
                    )
                    for q in (coupling, coenzyme, adp, stroma, membrane, water):
                        if any(q in p for p in questions):
                            seen[layer] += 1
                            h = st["hints"][0]
                            assert h["text_zh"] == h["prompt_zh"]
                            assert facts[q] not in re.sub(r"\s+", "", h["text_zh"]), (q, h)
                    if prompt == coupling:
                        for key, code in st["distractor_misconceptions"].items():
                            marker = expected[st["options"][key]]
                            assert (
                                marker
                                in offline_tutor_store.get_misconception_branch(st["kc_id"], code)[
                                    "socratic_zh"
                                ]
                            )
    assert seen["banks"] == 3 and min(seen["variants"], seen["boss"]) >= 10


def test_photosynthesis_tracers_separate_oxygen_origin_from_carbon_destination():
    facts, options, reasons = _scenario_choices()
    (carbon,) = [q for q in facts if q.startswith("卡尔文研究小球藻光合作用时")]
    (pair,) = [q for q in facts if "只有第一组最初放出的氧气" in q]
    (other,) = [
        q for q in facts if q.startswith("两组的材料、光照和二氧化碳供应相同，甲组只标记水")
    ]
    hill = "希尔反应说明离体叶绿体放氧能否与二氧化碳固定分开？"
    assert facts[carbon] == "3个" and "碳十四" in carbon and "整个产物" in reasons[carbon]
    assert facts[hill] == "可以分开" and "示踪" in reasons[hill]
    for q in (pair, other):
        assert "氧交换" in q and "氧来自水" in facts[q]
        assert all(w in reasons[q] for w in ("糖", "光照"))
    assert options[pair] == {"释放的氧气来自二氧化碳", "放氧与碳固定必须同步", "糖中的氧全都来自水"}
    assert options[other] == {
        "光合放出的氧来自二氧化碳",
        "在黑暗中也能持续光合放氧",
        "二氧化碳未参与糖的形成",
    }
    k = "h_bio.u03.t07.s2"
    sp = next(r["spec"] for r in _rows("banks") if r["spec"]["sub_kc_id"] == k)
    st = sp["unseen_transfer"]["steps"][-1]
    assert st["prompt_zh"] == other and "氧来自水" not in st["hints"][0]["text_zh"]
    for key, marker in [("B", "二氧化碳中的氧"), ("C", "黑暗"), ("D", "碳进入糖")]:
        tag = st["distractor_misconceptions"][key]
        assert marker in offline_tutor_store.get_misconception_branch(k, tag)["socratic_zh"]
    scenario = next(sc for sc in sp["variant_pool"]["scenarios"] if sc["sc"] == pair)
    dynamic = sp["steps"][-1]
    for key, tag in dynamic["distractor_misconceptions"].items():
        wrong = scenario[dynamic["options"][key][1:-1]]
        marker = {
            "释放的氧气来自二氧化碳": "二氧化碳中的氧",
            "放氧与碳固定必须同步": "同步",
            "糖中的氧全都来自水": "糖中氧",
        }[wrong]
        assert marker in offline_tutor_store.get_misconception_branch(k, tag)["socratic_zh"]
    card = offline_tutor_store.get_feynman_card(k)
    assert carbon in card["why_invent_zh"] and reasons[carbon] in card["why_invent_zh"]


def test_short_photosynthetic_shifts_follow_separate_formation_and_use_rates():
    facts, wrong, reasons = _scenario_choices()

    def pick(fragment):
        (q,) = [q for q in facts if fragment in q]
        return q

    first = pick("哪一环节首先受到直接影响")
    light = pick("稳态叶片在二氧化碳充足时突然停止光照")
    carbon = pick("骤减并限制固定")
    acceptor = pick("五碳受体再生减慢而固定速率暂未明显改变")
    pair = pick("甲组仅突然遮光")
    assert facts[first] == "光反应供给ATP和NADPH"
    assert wrong[first] == {
        "碳反应利用ATP再生五碳受体",
        "碳反应利用NADPH还原三碳产物",
        "五碳受体结合二氧化碳",
    }
    assert "暂" in light and "暂" in carbon and "暂" in acceptor and "短时" in pair

    # At steady state one fixation consumes one acceptor and supplies two products.
    # Vary just one of the two rates, keeping the opposing rate at its former value.
    def change(formation, consumption):
        assert formation != consumption
        return "增加" if formation > consumption else "减少"

    for slower, normal in ((1, 2), (3, 5), (7, 8)):
        assert facts[light] == change(2 * normal, 2 * slower)
        assert facts[carbon] == change(2 * slower, 2 * normal)
        a = change(slower, normal)
        b = change(normal, slower)
        short = {"减少": "降", "增加": "升"}
        assert facts[acceptor] == a
        assert facts[pair] == f"甲{short[a]}乙{short[b]}"
    assert all(t in reasons[pair] for t in ("甲组再生先减慢", "乙组固定先减慢", "新稳态"))
    k = "h_bio.u03.t07.s3"
    sp = next(r["spec"] for r in _rows("banks") if r["spec"]["sub_kc_id"] == k)
    transfer = sp["unseen_transfer"]["steps"][-1]
    assert transfer["prompt_zh"] == pair
    assert "ATP" not in sp["steps"][0]["hints"][0]["text_zh"]
    assert all(t not in transfer["hints"][0]["text_zh"] for t in ("增加", "减少", "上升", "下降"))
    markers = {"两组均降": "乙组固定", "两组均升": "甲组光能", "甲升乙降": "颠倒"}
    for key, tag in transfer["distractor_misconceptions"].items():
        marker = markers[transfer["options"][key]]
        assert marker in offline_tutor_store.get_misconception_branch(k, tag)["socratic_zh"]


def test_short_term_carbon_pools_diagnose_the_signed_change_and_coefficient():
    k = "h_bio.u03.t07.s3"
    direction = "hb_photo_c3_c5_shift_err"
    cause = "hb_concept_wording_causal_gap"
    over = "hb_exp_conclusion_overreach"

    def oracle(layer, p):
        if layer == "banks":
            made = p.fixed * (1 + 5) // 3
            return p.start + made, {
                p.start - made: direction,
                p.start + p.fixed: cause,
                p.start + 3 * p.fixed: over,
            }
        return p.start + p.regen - p.fix, {
            p.start + p.fix - p.regen: direction,
            p.start - p.fix: cause,
            p.start + p.regen: over,
        }

    assert _check_bio_numeric_paths(k, oracle) == Counter(banks=63, variants=120)
    for layer in ("banks", "variants"):
        (sp,) = [
            r["spec"]
            for r in _rows(layer)
            if r["spec"]["sub_kc_id"] == k and r["spec"]["steps"][-1]["answer_type"] == "numeric"
        ]
        for env, _, valid, error in _enumerate_full_variant_envs(sp["variant_pool"])[0]:
            assert valid, error
            wrong = [env[f"w{i}"] for i in range(1, 4)]
            assert min(wrong) < env["ok"] < max(wrong)
        st = sp["steps"][-1]
        assert "起始量" in st["hints"][0]["text_zh"]
        assert ("三碳产物" if layer == "banks" else "再生") in st["action_zh"]
    for tag, terms in [
        (direction, ("末态", "差值")),
        (cause, ("几个三碳", "补回")),
        (over, ("碳原子数", "只加再生量")),
    ]:
        question = offline_tutor_store.get_misconception_branch(k, tag)["socratic_zh"]
        assert all(term in question for term in terms)


def test_carbon_records_support_a_limiting_step_without_identifying_a_unique_cause():
    facts, wrong, why = _scenario_choices()

    def pick(term):
        (q,) = [q for q in facts if term in q]
        return q

    light = pick("哪一片叶会因还原力")
    supply = pick("哪一片叶的五碳受体会因消耗")
    assert facts[light] == "乙叶" and facts[supply] == "甲叶"
    assert light.split("哪一片叶")[0] == supply.split("哪一片叶")[0]
    stable = pick("只有生成与还原消耗两项收支")
    assert facts[stable] == "相等" and wrong[stable] == {"生成速率更大"}
    assert "大于零" in why[stable]
    evidence = pick("只根据这两项记录能否唯一认定")
    assert facts[evidence] == "不能唯一认定" and "还原过程本身受阻" in why[evidence]
    treatment = pick("若只有一个环节先受限")
    assert facts[treatment] == "五碳受体与二氧化碳结合" and "反而会积累" in why[treatment]
    assert facts[pick("气孔部分关闭使叶内二氧化碳浓度降至")] == "二氧化碳固定"
    assert facts[pick("固定生成三碳产物的速率最先")] == "降低"
    k = "h_bio.u03.t07.s4"
    sp = next(r["spec"] for r in _rows("banks") if r["spec"]["sub_kc_id"] == k)
    transfer = sp["unseen_transfer"]["steps"][-1]
    assert transfer["prompt_zh"] == treatment
    for key, word in [("A", "光反应"), ("B", "还原过程"), ("D", "再生")]:
        assert (
            word
            in offline_tutor_store.get_misconception_branch(
                k, transfer["distractor_misconceptions"][key]
            )["socratic_zh"]
        )
    card = offline_tutor_store.get_feynman_card(k)
    assert evidence in str(card) and why[evidence] in str(card)


def test_net_exchange_uses_one_respiratory_term_for_the_same_interval():
    facts, errors, reasons = _scenario_choices()

    def unique(prefix):
        (q,) = [q for q in facts if q.startswith(prefix)]
        return q

    co2 = unique("一片叶在光下每小时净吸收五毫克")
    o2 = unique("一株植物在光下一小时对外净释放9")
    comparison = unique("同一叶片在相同温度下分别测量明暗")
    series = unique("一片叶在光下每小时净吸收6毫克二氧化碳，在黑暗中")
    assert facts[co2] == f"{(5 + 3) * 3}毫克"
    assert errors[co2] == {f"{x * 3}毫克" for x in (5, 5 - 3, 5 + 2 * 3)}
    assert facts[o2] == str(9 + 3) and errors[o2] == {str(x) for x in (9, 9 - 3, 9 + 2 * 3)}
    assert facts[comparison] == "两者近似相等" and errors[comparison] == {"光下呼吸更快"}
    assert facts[series] == f"{6 * 2 - 2}毫克" and "无需假定" in reasons[series]
    assert "时段" in o2 and "三小时" in co2
    k = "h_bio.u03.t08.s1"
    sp = next(r["spec"] for r in _rows("banks") if r["spec"]["sub_kc_id"] == k)
    (sc,) = [s for s in sp["variant_pool"]["scenarios"] if s["sc"] == co2]
    targets = [
        {"全天净吸收量": "全天", "总固定量": "净交换量", "呼吸释放量": "仅靠呼吸"},
        {"15毫克": "漏掉", "6毫克": "再减一次", "33毫克": "重复计算"},
        {"9": "漏掉", "6": "再减一次", "15": "重复计算"},
    ]
    for st, labels in zip([*sp["steps"], sp["unseen_transfer"]["steps"][-1]], targets, strict=True):
        hint = st["hints"][0]["text_zh"]
        assert "明暗呼吸近似相等" not in hint and "求总量时把" not in hint
        for idx, code in st["distractor_misconceptions"].items():
            wrong = st["options"][idx].format(**sc)
            assert (
                labels[wrong]
                in offline_tutor_store.get_misconception_branch(k, code)["socratic_zh"]
            )
    assert "补回一次" in reasons[co2] and "补回一次" in reasons[o2]


def test_light_hours_recover_respired_carbon_once_without_adding_dark_fixation():
    k = "h_bio.u03.t08.s2"
    gross = "hb_net_vs_gross_photo"
    resp = "hb_resp_co2_o2_ratio"
    duplicate = "hb_concept_wording_causal_gap"

    def oracle(layer, p):
        if layer == "banks":
            return p.net + p.resp, {
                p.net - p.resp: gross,
                p.net: resp,
                p.net + 2 * p.resp: duplicate,
            }
        produced = 3 * p.net + 3 * p.resp
        return produced, {
            4 * (p.net + p.resp): duplicate,
            3 * p.net: resp,
            3 * p.net - p.resp: gross,
        }

    assert _check_bio_numeric_paths(k, oracle) == Counter(banks=65, variants=60)
    for layer in ("banks", "variants"):
        (sp,) = [
            r["spec"]
            for r in _rows(layer)
            if r["spec"]["sub_kc_id"] == k and r["spec"]["steps"][-1]["answer_type"] == "numeric"
        ]
        step = sp["steps"][-1]
        assert all(x in step["prompt_zh"] for x in ("明暗呼吸速率相等", "黑暗中无固定"))
        assert "葡萄糖" not in step["why_zh"]
        assert ("每平方分米每小时" if layer == "banks" else "3小时") in step["action_zh"]
        if layer == "banks":
            first = sp["steps"][0]
            assert {
                first["options"][x]: c for x, c in first["distractor_misconceptions"].items()
            } == {
                "加上同期呼吸耗氧量": resp,
                "减去同期呼吸释放量": gross,
                "加上两倍呼吸释放量": duplicate,
            }
            final = sp["unseen_transfer"]["steps"][-1]
            assert {
                int(final["options"][x]): c for x, c in final["distractor_misconceptions"].items()
            } == {24 + 3: resp, 24 + 2 * 3 * 2: duplicate, 24 - 2 * 3: gross}
            assert "暗呼吸速率" in final["hints"][1]["prompt_zh"]
    for tag, word in [(gross, "再减一次"), (resp, "耗氧质量"), (duplicate, "重复加回")]:
        assert word in offline_tutor_store.get_misconception_branch(k, tag)["socratic_zh"]


def test_paired_light_dark_readings_distinguish_endpoint_change_and_rate():
    k = "h_bio.u03.t08.s3"
    gross = "hb_net_vs_gross_photo"
    half = "hb_half_leaf_dark_light_calc"
    unit = "hb_concept_wording_causal_gap"

    def oracle(layer, p):
        if layer == "banks":
            assert p.dark < p.start < p.light
            return F(p.light - p.dark, 2), {
                F(p.light - p.start, 2): gross,
                p.light - p.dark: unit,
                F(p.light, 2): half,
            }
        return p.light + p.dark, {
            p.light - p.dark: half,
            p.light: gross,
            2 * (p.light + p.dark): unit,
        }

    assert _check_bio_numeric_paths(k, oracle) == Counter(banks=56, variants=60)
    for layer in ("banks", "variants"):
        (sp,) = [
            r["spec"]
            for r in _rows(layer)
            if r["spec"]["sub_kc_id"] == k and r["spec"]["steps"][-1]["answer_type"] == "numeric"
        ]
        st = sp["steps"][-1]
        assert "黑瓶" in sp["steps"][0]["hints"][1]["prompt_zh"]
        assert "耗氧" in sp["steps"][0]["hints"][1]["prompt_zh"]
        assert ("溶氧" if layer == "banks" else "半叶") in st["hints"][1]["prompt_zh"]
        assert "遮光侧" in sp["unseen_transfer"]["steps"][-1]["hints"][1]["prompt_zh"]
        if layer == "banks":
            assert all(w in st["prompt_zh"] for w in ("密闭", "耗氧量相同", "平均", "2小时"))
            trial = sp["unseen_transfer"]
            assert (
                "黑瓶" not in trial["concept_rubric"][0]["point_zh"]
                and "叶片" in trial["concept_rubric"][0]["point_zh"]
            )
            last = trial["steps"][-1]
            assert {
                F(last["options"][x]): c for x, c in last["distractor_misconceptions"].items()
            } == {5: unit, F(20 - 18, 2): half, F(23 - 20, 2): gross}
            assert "干重变化" in last["hints"][0]["text_zh"]
        else:
            assert all(w in st["prompt_zh"] for w in ("无有机物转运", "呼吸消耗相同", "受光半叶"))
            assert "遮光半叶" in st["why_zh"] and "黑瓶" not in st["why_zh"]
    facts, errors, reasons = _scenario_choices()
    (bottle,) = [q for q in facts if q.startswith("两份等量水样起始溶氧浓度均为8")]
    assert facts[bottle] == "7" and errors[bottle] == {"4"}
    assert "4＋3" in reasons[bottle]
    assert bottle in offline_tutor_store.get_feynman_card(k)["why_invent_zh"]
    for tag, term in [(half, "剩余量"), (gross, "净增加量"), (unit, "平均量")]:
        assert term in offline_tutor_store.get_misconception_branch(k, tag)["socratic_zh"]


def test_light_compensation_distinguishes_measured_gas_and_measured_organs():
    facts, wrong, why = _scenario_choices()

    def find(prefix):
        (q,) = [q for q in facts if q.startswith(prefix)]
        return q

    leaf = find("某植株只有一片绿叶能光合固定")
    oxygen = find("某植株的全部绿叶恰好达到按氧气")
    plant = find("以二氧化碳交换量计，整株恰好")
    green = find("光下整株与环境的二氧化碳净交换量为零。全部非绿色")
    assert facts[leaf] == "净释放二氧化碳"
    assert wrong[leaf] == {"净吸收二氧化碳", "二氧化碳净交换量为零", "还不能判断交换方向"}
    assert "无需知道" in why[leaf] and facts[oxygen] == "净耗氧"
    assert facts[plant] == "大于零" and int(facts[green]) - 4 == 0
    k = "h_bio.u03.t08.s4"
    sp = next(r["spec"] for r in _rows("banks") if r["spec"]["sub_kc_id"] == k)
    (sc,) = [s for s in sp["variant_pool"]["scenarios"] if s["sc"] == leaf]
    for step, markers in [
        (sp["steps"][0], {"A": "净吸收量", "B": "最大", "C": "漏掉"}),
        (sp["steps"][-1], {"B": "总固定量", "C": "零读数", "D": "具体数值"}),
        (sp["unseen_transfer"]["steps"][-1], {"A": "重复", "B": "测量范围", "C": "平分"}),
    ]:
        assert "为零" not in step["hints"][0]["text_zh"]
        for key, code in step["distractor_misconceptions"].items():
            assert (
                markers[key] in offline_tutor_store.get_misconception_branch(k, code)["socratic_zh"]
            )
    assert sc["w1"] == "净吸收二氧化碳" and sc["w2"] == "二氧化碳净交换量为零"


def test_light_curve_uses_the_abscissa_for_both_compensation_and_saturation():
    facts, wrong, why = _scenario_choices()
    (weak,) = [q for q in facts if "弱光区内单独提高光强" in q]
    assert facts[weak] == "光照强度" and wrong[weak] == {"二氧化碳浓度"}
    (below,) = [q for q in facts if "光强低于光补偿点时，绿叶向外界" in q]
    assert "一比一" in below and "氧气" in below and "二氧化碳" in below
    assert facts[below] == "二氧化碳" and "净吸收氧气" in why[below]
    (limit,) = [q for q in facts if "只提高二氧化碳浓度，净光合" in q]
    assert facts[limit] == "二氧化碳供应" and "唯一" in why[limit]
    pair = [q for q in facts if q.startswith("同一坐标系中，横轴为光照强度")]
    assert len(pair) == 2 and {facts[q] for q in pair} == {"甲叶", "不足以"}
    k = "h_bio.u03.t09.s1"
    sp = next(r["spec"] for r in _rows("banks") if r["spec"]["sub_kc_id"] == k)
    st = sp["unseen_transfer"]["steps"][-1]
    x0, x1, height = map(int, re.findall(r"\d+", st["prompt_zh"]))
    assert st["options"][st["expected_answer"]] == f"{x0}和{x1}"
    markers = {f"{height}和{x1}": "单位", f"0和{height}": "坐标轴", f"{x1}和{x0}": "颠倒"}
    for key, code in st["distractor_misconceptions"].items():
        assert (
            markers[st["options"][key]]
            in offline_tutor_store.get_misconception_branch(k, code)["socratic_zh"]
        )
    assert "补偿点" not in st["hints"][0]["text_zh"]
    assert "纵坐标" in st["why_zh"]
    (sc,) = [v for v in sp["variant_pool"]["scenarios"] if "①" not in v["ok"]]
    assert sc["ok"] == "光补偿点和光饱和点" and "正值平台" in sc["sc"]
    assert "水的沸点" not in str(sp)
    dark = sp["unseen_transfer"]["steps"][0]
    assert dark["options"]["A"] == "正值"
    assert dark["distractor_misconceptions"] == {"A": "hb_graph_axis_unit_misread"}
    assert (
        "吸收为正"
        in offline_tutor_store.get_misconception_branch(k, "hb_graph_axis_unit_misread")[
            "socratic_zh"
        ]
    )
    changed = set()
    for row in _rows("variants"):
        if row["sub_kc_id"] != k:
            continue
        first = row["spec"]["unseen_transfer"]["steps"][0]
        changed.add(first["prompt_zh"])
        assert first["distractor_misconceptions"] == {"A": "hb_concept_wording_causal_gap"}
    assert changed == {weak, limit}
    assert (
        "单独改变"
        in offline_tutor_store.get_misconception_branch(k, "hb_concept_wording_causal_gap")[
            "socratic_zh"
        ]
    )


def test_compensation_slope_changes_do_not_mimic_changes_in_respiration():
    k = "h_bio.u03.t09.s2"
    point = "hb_light_comp_sat_shift"
    net = "hb_net_vs_gross_photo"
    cause = "hb_concept_wording_causal_gap"

    def oracle(_, p):
        return F(p.rise, p.slope), {p.rise: point, p.slope: net, p.slope * p.rise: cause}

    assert _check_bio_numeric_paths(k, oracle) == Counter(variants=60)
    facts, errors, reasons = _scenario_choices()
    (compare,) = [q for q in facts if q.startswith("已知同一叶片的几种生理")]
    assert facts[compare] == "总光合与呼吸速率"
    assert errors[compare] == {"最大光合与呼吸速率", "净光合与呼吸速率", "总光合与净光合速率"}
    (resp,) = [q for q in facts if q.startswith("弱光区内叶片总光合速率与光强成正比。处理后")]
    (slope,) = [q for q in facts if q.startswith("在弱光区把叶片总光合速率视为")]
    for r, m in [(12, 3), (15, 6)]:
        before = F(r, m)
        assert F(facts[resp]) * before == (F(r) / 2) / m
        assert F(facts[slope].removesuffix("倍")) * before == r / (F(m) / 2)
    (fixed,) = [q for q in facts if "若仍用原补偿点的光强" in q]
    assert facts[fixed] == "负值" and "呼吸增强" in reasons[fixed]
    (variant,) = [
        r["spec"]
        for r in _rows("variants")
        if r["spec"]["sub_kc_id"] == k and r["spec"]["steps"][-1]["answer_type"] == "numeric"
    ]
    st = variant["steps"][-1]
    assert "不随光强改变" in st["prompt_zh"] and "斜率" in st["why_zh"]
    assert "降温" not in st["hints"][0]["text_zh"]
    for tag, term in [(point, "呼吸增量"), (net, "用了两次"), (cause, "乘斜率")]:
        assert term in offline_tutor_store.get_misconception_branch(k, tag)["socratic_zh"]


def test_temperature_pairs_use_matched_rates_and_do_not_divide_hourly_data_again():
    k = "h_bio.u03.t09.s3"
    point = "hb_light_comp_sat_shift"
    temp = "hb_enzyme_temp_ph_denat"
    cause = "hb_concept_wording_causal_gap"

    def oracle(layer, p):
        if layer == "banks":
            before = p.gross - p.resp
            return before + p.drop - 4, {
                p.gross + p.drop: point,
                before - 4: temp,
                p.gross + p.drop + p.resp + 4: cause,
            }
        change = p.resp - p.inc
        return change, {p.resp + p.inc: cause, p.resp: temp, F(change, 2): point}

    assert _check_bio_numeric_paths(k, oracle) == Counter(banks=56, variants=60)
    for layer in ("banks", "variants"):
        (sp,) = [
            r["spec"]
            for r in _rows(layer)
            if r["spec"]["sub_kc_id"] == k and r["spec"]["steps"][-1]["answer_type"] == "numeric"
        ]
        st = sp["steps"][-1]
        assert "每小时" in st["prompt_zh"] and "每小时" in st["action_zh"]
        assert "从20上升到22" not in st["hints"][0]["text_zh"]
        if layer == "banks":
            assert "30摄氏度" in st["why_zh"]
            initial, tr = sp["unseen_transfer"]["steps"]
            assert initial["options"]["B"] == "25" and initial["distractor_misconceptions"] == {
                "B": cause
            }
            assert "二氧化碳" in sp["steps"][0]["prompt_zh"]
            assert tr["options"][tr["expected_answer"]] == f"甲多{(16 - 3) - (19 - 8)}单位"
        else:
            assert "各观察2小时" in st["prompt_zh"] and "无需再除" in st["why_zh"]
        for p, _, valid, error in _enumerate_full_variant_envs(sp["variant_pool"])[0]:
            assert valid, error
            choices = [p[f"w{i}"] for i in (1, 2, 3)]
            assert min(choices) < p["ok"] < max(choices)
    for tag, word in [(point, "每小时"), (temp, "只改呼吸"), (cause, "方向")]:
        assert word in offline_tutor_store.get_misconception_branch(k, tag)["socratic_zh"]


def test_leaf_disk_observations_separate_the_halfway_time_from_gross_photosynthesis():
    facts, errors, why = _scenario_choices()
    pair = [q for q in facts if q.startswith("两组各有20片起初下沉")]
    assert len(pair) == 2 and {facts[q] for q in pair} == {"不能", "第5分钟累计上浮片数"}
    assert pair[0].rsplit("。", 1)[0] == pair[1].rsplit("。", 1)[0]
    (q,) = [q for q in facts if "各有十片起初下沉" in q]
    assert facts[q] == "甲达到半数上浮所用时间较短" and "末片" in why[q]
    (light,) = [q for q in facts if "另一组处于黑暗中，叶片材料" in q]
    assert facts[light] == "光照" and errors[light] == {"碳源"}
    assert "保持一致" in why[light]
    k = "h_bio.u03.t09.s4"
    sp = next(r["spec"] for r in _rows("banks") if r["spec"]["sub_kc_id"] == k)
    first = sp["unseen_transfer"]["steps"][0]
    assert "只改变光强" not in first["prompt_zh"]
    assert first["distractor_misconceptions"] == {"A": "hb_control_var_multi_change"}
    immediate = [
        st
        for r in _rows("variants")
        if r["spec"]["sub_kc_id"] == k
        for st in r["spec"]["unseen_transfer"]["steps"]
        if "能否把上浮时间直接当成" in st["prompt_zh"] and "①" not in st["prompt_zh"]
    ]
    assert len(immediate) == 1
    assert immediate[0]["distractor_misconceptions"] == {"A": "hb_concept_wording_causal_gap"}
    step = sp["steps"][0]
    assert "密度" in step["prompt_zh"] and "附着气泡" in step["prompt_zh"]
    assert "轴" not in step["hints"][0]["text_zh"]
    trial = sp["unseen_transfer"]["steps"][-1]
    assert trial["options"][trial["expected_answer"]] == "甲组半数上浮用时较短"
    assert "平均值" in trial["why_zh"] and "半数上浮" not in trial["hints"][0]["text_zh"]
    (sc,) = [s for s in sp["variant_pool"]["scenarios"] if s["sc"] == q]
    markers = {
        "甲组最后一片更早上浮": "末片",
        "甲组第一片更早上浮": "第一片",
        "甲组碳固定速率是乙的一点五倍": "碳固定速率",
        "甲组平均上浮时间较短": "平均用时",
        "甲组总光合速率为乙组两倍": "呼吸耗氧",
        "甲组二氧化碳吸收量较大": "二氧化碳",
    }
    for st in (trial, sp["steps"][-1]):
        for idx, code in st["distractor_misconceptions"].items():
            wrong = st["options"][idx].format(**sc)
            assert (
                markers[wrong]
                in offline_tutor_store.get_misconception_branch(k, code)["socratic_zh"]
            )


def test_diurnal_carbon_stock_depends_on_signed_area_not_peak_rate():
    facts, errors, why = _scenario_choices()
    (high,) = [q for q in facts if "四个小时的整点末值" in q]
    (total,) = [q for q in facts if "以二氧化碳净吸收量表示，四小时" in q]
    assert high.rsplit("。", 1)[0] == total.rsplit("。", 1)[0]
    changes = (5, 3, 1, 4)
    values = {10 + h: sum(changes[:h]) for h in range(1, 5)}
    assert (
        facts[high] == f"{max(values, key=values.get)}时"
        and facts[total] == f"{sum(changes)}个单位"
    )
    (noon,) = [q for q in facts if q.startswith("午间光照仍强")]
    assert facts[noon] == "二氧化碳供应不足" and "不能排除" in why[noon]
    assert errors[noon] == {"叶绿素含量下降", "呼吸耗氧速率升高", "光系统活性下降"}
    k = "h_bio.u03.t10.s1"
    sp = next(r["spec"] for r in _rows("banks") if r["spec"]["sub_kc_id"] == k)
    (sc,) = [s for s in sp["variant_pool"]["scenarios"] if "①" not in s["ok"]]
    assert sc["ok"] == f"{20 - 8}毫摩尔" and "合计" in sc["sc"]
    tr = sp["unseen_transfer"]["steps"][-1]
    assert tr["options"][tr["expected_answer"]] == "18时"
    assert "24时高于0时" in tr["why_zh"] and "18时" not in tr["hints"][0]["text_zh"]
    for step, markers in [
        (sp["steps"][0], {"A": "叶绿素", "B": "呼吸耗氧", "C": "光系统"}),
        (tr, {"B": "入夜", "C": "由负转正", "D": "增加最快"}),
    ]:
        for idx, code in step["distractor_misconceptions"].items():
            assert (
                markers[idx] in offline_tutor_store.get_misconception_branch(k, code)["socratic_zh"]
            )


def test_closed_chamber_daily_carbon_tracks_transfer_not_remaining_gas():
    k = "h_bio.u03.t10.s2"
    day = "hb_photo_diurnal_net_accum_err"
    net = "hb_net_vs_gross_photo"
    cause = "hb_concept_wording_causal_gap"

    def oracle(layer, p):
        if layer == "banks":
            assert p.start > p.end > 0
            return p.start - p.end, {
                p.start + p.end: cause,
                p.end: net,
                F(p.start - p.end, 24): day,
            }
        return 12 * (p.light - p.resp), {
            12 * (p.light + p.resp): cause,
            12 * p.light: net,
            p.light - p.resp: day,
        }

    assert _check_bio_numeric_paths(k, oracle) == Counter(banks=63, variants=60)
    for layer in ("banks", "variants"):
        (sp,) = [
            r["spec"]
            for r in _rows(layer)
            if r["spec"]["sub_kc_id"] == k and r["spec"]["steps"][-1]["answer_type"] == "numeric"
        ]
        assert "忽略其他碳交换" in sp["stem_zh_template"]
        for p, _, valid, error in _enumerate_full_variant_envs(sp["variant_pool"])[0]:
            assert valid, error
            assert p["w3"] < p["ok"] < p["w1"] and p["w3"] == int(p["w3"])
        if layer == "banks":
            assert (
                len({_sample({"spec": sp}, seed).stem_zh for seed in range(50)})
                == sp["unique_stems"]
            )
            assert "只据此趋势" in sp["steps"][0]["prompt_zh"]
            tr = sp["unseen_transfer"]["steps"][-1]
            assert "两株植物合计" in tr["prompt_zh"]
            assert {
                int(tr["options"][key]): tag for key, tag in tr["distractor_misconceptions"].items()
            } == {500 + 420: cause, 420: net, (500 - 420) // 2: day}
            assert "平均量" in tr["why_zh"]
    for tag, word in [(day, "平均一小时"), (net, "剩余量"), (cause, "首尾读数相加")]:
        assert word in offline_tutor_store.get_misconception_branch(k, tag)["socratic_zh"]


def test_canopy_comparisons_separate_saturation_from_daily_plant_balance():
    facts, errors, why = _scenario_choices()

    def pick(key):
        (q,) = [q for q in facts if key in q]
        return q

    before = pick("哪一温室作物全天净积累更多")
    after = pick("只让甲的夜间呼吸消耗减少")
    assert facts[before] == "乙" and facts[after] == "相同"
    assert before.split("不考虑其他收支")[0] == after.split("不考虑其他收支")[0]
    assert "净积累也为24份" in why[after]
    leaf = pick("暂时移开上层叶片")
    assert "叶温和二氧化碳供应不变" in leaf
    assert facts[leaf] == "冠层遮阴使下部叶片受光不足" and "没有比较" in why[leaf]
    assert facts[pick("在适宜范围内仅调低夜间温度")] == "呼吸消耗减少"
    k = "h_bio.u03.t10.s3"
    sp = next(r["spec"] for r in _rows("banks") if r["spec"]["sub_kc_id"] == k)
    tr = sp["unseen_transfer"]["steps"][-1]
    assert "白天净积累" in tr["prompt_zh"] and "白天给的是净积累" in tr["why_zh"]
    assert tr["options"][tr["expected_answer"]] == f"乙多{28 - 5 - (30 - 10)}单位"
    assert errors[tr["prompt_zh"]] == {"乙多5单位", "甲多2单位", "乙多7单位"}
    (sc,) = [s for s in sp["variant_pool"]["scenarios"] if s["sc"] == leaf]
    markers = {
        "乙多5单位": "夜间",
        "甲多2单位": "白天",
        "乙多7单位": "同向",
        "下层叶片的呼吸速率高于上层": "呼吸速率",
        "下层叶片的光合色素受损": "色素",
        "下层叶片的光补偿点升高": "光补偿点",
    }
    for st in (sp["steps"][-1], tr):
        for idx, tag in st["distractor_misconceptions"].items():
            term = markers[st["options"][idx].format(**sc)]
            assert term in offline_tutor_store.get_misconception_branch(k, tag)["socratic_zh"]


def test_s_phase_precedes_mitosis_and_per_chromosome_curves_use_their_own_denominator():
    facts, wrong, why = _scenario_choices()
    assert not any("有丝分裂中每条染色体的DNA数从1上升" in q for q in facts)
    (q,) = [q for q in facts if "每条染色体的双链DNA分子数从1增至2" in q]
    assert "分裂间期" in q and "G1" in q and "G2" in q
    assert facts[q] == "DNA复制" and "分裂间期的S期" in why[q]
    assert wrong[q] == {"着丝粒分裂"}
    k = "h_bio.u04.t04.s2"
    sp = next(row["spec"] for row in _rows("banks") if row["spec"]["sub_kc_id"] == k)
    tr = sp["unseen_transfer"]
    assert tr["steps"][0]["prompt_zh"] == q
    st = tr["steps"][-1]
    assert st["options"][st["expected_answer"]] == "每条染色体的DNA分子数"
    markers = {
        "每个细胞的染色单体数": "染色单体总数",
        "每个细胞的染色体数": "相除",
        "每个细胞的核DNA总量": "胞质分裂",
    }
    for key, code in st["distractor_misconceptions"].items():
        assert (
            markers[st["options"][key]]
            in offline_tutor_store.get_misconception_branch(k, code)["socratic_zh"]
        )
    for part in (sp, tr):
        clue = part["steps"][-1]["hints"][0]["text_zh"]
        assert "已减半" not in clue and "回到1" not in clue and "从1变到2" not in clue
    for row in _rows("variants"):
        spec = row["spec"]
        if spec["sub_kc_id"] != k:
            continue
        for part in (spec, spec["unseen_transfer"]):
            clue = part["steps"][-1]["hints"][0]["text_zh"]
            assert "已减半" not in clue and "回到1" not in clue
    for n in sp["variant_pool"]["params"]["n"]:
        d = _division(n)
        assert [d[t][1] // d[t][0] for t in ("G1", "S_end", "M_ana")] == [1, 2, 1]
        assert d["S_end"][1] == d["M_ana"][1]
        assert d["M_ana"][0] == 2 * d["S_end"][0]


def test_dna_copying_is_not_an_extra_round_of_cell_division():
    k = "h_bio.u04.t01.s2"
    order = "hb_cell_cycle_order_and_g0"
    count = "hb_mitosis_meiosis_count"
    causal = "hb_concept_wording_causal_gap"

    def oracle(layer, p):
        if layer == "banks":
            n = p.initial
            for _ in range(p.rounds):
                n += n
            return n, {n * 2: order, p.initial: count, n + p.initial: causal}
        cells = 1 << p.rounds
        copies = _division(p.n)["G1"][1]
        return cells * copies, {
            (cells + 1) * copies: causal,
            cells * copies * 2: order,
            copies: count,
        }

    assert _check_bio_numeric_paths(k, oracle) == Counter(banks=56, variants=60)
    sp = next(row["spec"] for row in _rows("banks") if row["spec"]["sub_kc_id"] == k)
    tr = sp["unseen_transfer"]
    assert "完整的S期" in tr["steps"][0]["prompt_zh"]
    st = tr["steps"][-1]
    assert "第三轮S期末" in st["prompt_zh"] and "胞质分裂" in st["prompt_zh"]
    assert {
        int(st["options"][opt]): code for opt, code in st["distractor_misconceptions"].items()
    } == oracle("banks", SimpleNamespace(initial=20, rounds=2))[1]
    assert st["options"][st["expected_answer"]] == str(20 * 2**2)
    for code, term in [(order, "多算一轮"), (count, "起始细胞"), (causal, "重复计算")]:
        assert term in offline_tutor_store.get_misconception_branch(k, code)["socratic_zh"]
    for part in (sp, tr):
        assert "仍为一" not in part["steps"][-1]["hints"][0]["text_zh"]


def test_biology_variant_shards_preserve_each_family_and_its_kc_order():
    """One KC can have a transfer and a trap. Hydration keeps both families in order."""
    files = sorted((PACKS / "variants").glob("h_bio_part*.jsonl.gz"))
    grouped = defaultdict(list)
    for path in files:
        with gzip.open(path, "rt", encoding="utf-8") as rows:
            entries = [json.loads(line) for line in rows if line.strip()]
        families = {r["variant_family"] for r in entries}
        assert len(families) == 1, (path.name, families)
        grouped[entries[0]["variant_family"]].extend(r["sub_kc_id"] for r in entries)
    assert list(grouped) == ["context_transfer", "conceptual_trap_exam_twist"]
    assert [len(ids) for ids in grouped.values()] == [353, 355]
    assert all(ids == sorted(set(ids)) for ids in grouped.values())
    expected = [(k, family) for family, ids in grouped.items() for k in ids]
    assert [(r["sub_kc_id"], r["variant_family"]) for r in _rows("variants")] == expected


def test_mitotic_counts_use_the_whole_cell_before_cytokinesis_and_drop_sister_pairs():
    k = "h_bio.u04.t04.s1"
    count = "hb_mitosis_meiosis_count"
    ratio = "hb_dna_per_chrom_ratio_curve"
    causal = "hb_concept_wording_causal_gap"

    def oracle(layer, p):
        d = _division(p.n)
        if layer == "banks":
            total = d["M_ana"][0] * p.count
            return total, {total // 2: count, p.n * p.count: causal, total * 2: ratio}
        total = sum(d[phase][2] * p.count for phase in ("S_end", "M_ana"))
        return total, {2 * total: count, p.diploid * p.count: ratio, 0: causal}

    assert _check_bio_numeric_paths(k, oracle) == Counter(banks=88, variants=60)
    sp = next(row["spec"] for row in _rows("banks") if row["spec"]["sub_kc_id"] == k)
    st = sp["unseen_transfer"]["steps"][-1]
    assert "整个细胞" in st["prompt_zh"] and "胞质尚未分开" in st["prompt_zh"]
    paths = {"12、0、12": "一极", "24、0、48": "又复制", "12、24、24": "中期"}
    for key, code in st["distractor_misconceptions"].items():
        assert (
            paths[st["options"][key]]
            in offline_tutor_store.get_misconception_branch(k, code)["socratic_zh"]
        )
    for layer in ("banks", "variants"):
        for row in _rows(layer):
            sp = row["spec"]
            if sp["sub_kc_id"] == k and sp["steps"][-1]["answer_type"] == "numeric":
                assert "4n" not in sp["steps"][-1]["hints"][0]["text_zh"]


def test_mitotic_nuclear_dna_subtotals_use_cell_count_then_daughter_count():
    k = "h_bio.u04.t04.s2"
    ratio = "hb_dna_per_chrom_ratio_curve"
    axis = "hb_graph_axis_unit_misread"
    causal = "hb_concept_wording_causal_gap"

    def oracle(layer, p):
        if layer == "banks":
            per_cell = _division(p.diploid // 2)["S_end"][1]
            total = per_cell * p.count
            return total, {p.diploid * p.count: ratio, per_cell: axis, 2 * total: causal}
        each, remainder = divmod(p.total, p.count)
        assert not remainder and each % 4 == 0
        return each // 2, {each: ratio, each // 4: causal, p.total: axis}

    assert _check_bio_numeric_paths(k, oracle) == Counter(banks=54, variants=60)
    for layer in ("banks", "variants"):
        (spec,) = [
            v["spec"]
            for v in _rows(layer)
            if v["spec"]["sub_kc_id"] == k and v["spec"]["steps"][-1]["answer_type"] == "numeric"
        ]
        task = spec["stem_zh_template"]
        assert "正常有丝分裂" in task and "合计" in task and "胞质尚未" in task
        if layer == "variants":
            assert "各细胞的核DNA分子数相同" in task and "再次复制前" in task
        else:
            assert "姐妹染色单体已分开" in task
    for code, word in ((axis, "整组"), (ratio, "后期整个细胞"), (causal, "再各减半")):
        assert word in offline_tutor_store.get_misconception_branch(k, code)["socratic_zh"]


def test_whole_mitotic_cell_and_pole_counts_are_distinct_after_separation():
    facts, errors, why = _scenario_choices()
    k = "h_bio.u04.t02.s1"
    b = next(r for r in _rows("banks") if r["spec"]["sub_kc_id"] == k)
    spec = b["spec"]
    tr = spec["unseen_transfer"]["steps"][-1]
    single = next(sc for sc in spec["variant_pool"]["scenarios"] if sc["ok"] == "16、16、0")
    q = single["sc"]
    assert all(t in q for t in ("按教材计法", "胞质尚未分开", "整个细胞"))
    chromosomes, dna, chromatids = _division(4)["M_ana"]
    assert facts[q] == "、".join(map(str, (chromosomes, dna, chromatids)))
    assert "一极" in why[q] and "没有再复制" in why[q]
    assert errors[q] == {"8、16、16", "8、8、0", "16、32、0"}
    assert "中期有12条" in tr["prompt_zh"]
    assert "每一极" in tr["prompt_zh"] and "整个细胞" in tr["prompt_zh"]
    whole = _division(6)["M_ana"][0]
    assert tr["options"][tr["expected_answer"]] == f"{whole // 2}和{whole}"
    markers = {
        "8、16、16": "中期与后期",
        "8、8、0": "一极当成全部",
        "16、32、0": "重复计数",
        "6和12": "减数分裂",
        "12和12": "一极当成全部",
        "24和48": "重复计数",
    }
    main = spec["steps"][-1]
    for step in (main, tr):
        for key, code in step["distractor_misconceptions"].items():
            val = step["options"][key].format(**single)
            assert (
                markers[val] in offline_tutor_store.get_misconception_branch(k, code)["socratic_zh"]
            )
    for sc in spec["variant_pool"]["scenarios"]:
        clue = main["hints"][0]["text_zh"].format(**sc)
        assert "加倍" not in clue and "不再增加" not in clue and "与亲代" not in clue
        if q in sc["sc"]:
            assert "三栏" in clue
    assert "赤道板" not in spec["steps"][0]["hints"][0]["text_zh"]
    for seed in range(N_SEEDS):
        item = _sample(b, seed).steps[-1]
        assert item.hints[0].prompt_zh == next(
            sc["clue"] for sc in spec["variant_pool"]["scenarios"] if sc["sc"] == item.prompt_zh
        )


def test_four_c_peak_counts_events_and_needs_morphology_for_staging():
    k = "h_bio.u04.t04.s3"
    b = next(r for r in _rows("banks") if r["spec"]["sub_kc_id"] == k)
    spec = b["spec"]
    st = spec["unseen_transfer"]["steps"][-1]
    q = st["prompt_zh"]
    assert all(s in q for s in ("这批4C细胞", "一个完整细胞核", "染色质松散"))
    facts, errors, why = _scenario_choices()
    assert facts[q] == "G2期" and all(t in why[q] for t in ("仅凭", "后期", "两个子核"))
    sc = next(r for r in spec["variant_pool"]["scenarios"] if r["ok"] == "4C附近的事件数")
    prompt = sc["sc"]
    assert "两个2C细胞" in prompt and "一个事件" in prompt
    assert errors[prompt] == {"2C附近的事件数", "记录的总事件数", "单个细胞实际的核DNA量"}
    assert all(t in why[prompt] for t in ("多一条", "少两条", "少一", "没有改变"))
    markers = {
        "G1期": "复制前",
        "后期": "分向两极",
        "末期": "几个子核",
        "2C附近的事件数": "两条记录",
        "记录的总事件数": "几个事件",
        "单个细胞实际的核DNA量": "实际的DNA量",
    }
    for part in (spec, spec["unseen_transfer"]):
        step = part["steps"][-1]
        for key, code in step["distractor_misconceptions"].items():
            val = step["options"][key].format(**sc)
            assert (
                markers[val] in offline_tutor_store.get_misconception_branch(k, code)["socratic_zh"]
            )
    for seed in range(N_SEEDS):
        step = _sample(b, seed).steps[-1]
        tip = step.hints[0].prompt_zh
        assert "4C峰不能" not in tip and "G2期" not in tip and "有丝分裂中期" not in tip
        assert tip == next(
            sc["clue"] for sc in spec["variant_pool"]["scenarios"] if step.prompt_zh == sc["sc"]
        )


def test_cell_stage_time_fractions_declare_denominator_and_snapshot_assumptions():
    k = "h_bio.u04.t03.s3"
    scope = "hb_root_tip_squash_step_err"
    order = "hb_cell_cycle_order_and_g0"
    part = "hb_concept_wording_causal_gap"

    def oracle(layer, p):
        if layer == "banks":

            def scale(n, total=500):
                return float(F(p.cycle * n, total))

            return scale(p.early), {
                scale(p.early, 125): scope,
                scale(500 - 125): order,
                scale(125): part,
            }
        return p.total * p.m // 25, {
            p.total: scope,
            p.total * (25 - p.m) // 25: order,
            p.total // 25: part,
        }

    assert _check_bio_numeric_paths(k, oracle) == Counter(banks=54, variants=72)
    for layer in ("banks", "variants"):
        (sp,) = [
            r["spec"]
            for r in _rows(layer)
            if r["spec"]["sub_kc_id"] == k and r["spec"]["steps"][-1]["answer_type"] == "numeric"
        ]
        stem = sp["stem_zh_template"]
        assert all(term in stem for term in ("不同步", "随机", "稳定", "比例"))
        if layer == "banks":
            assert "125个在分裂期" in stem
        else:
            assert "前期约1小时" in stem
    bank = next(r["spec"] for r in _rows("banks") if r["spec"]["sub_kc_id"] == k)
    transfer = bank["unseen_transfer"]
    for step in transfer["steps"]:
        assert all(x in step["prompt_zh"] for x in ("随机", "不同步", "稳定", "近似模型"))
    st = transfer["steps"][-1]
    assert {F(st["options"][v]): tag for v, tag in st["distractor_misconceptions"].items()} == {
        16 * F(40, 80): scope,
        16 * F(720, 800): order,
        16 * F(80, 800): part,
    }
    assert F(st["options"][st["expected_answer"]]) == 16 * F(40, 800)
    for code, term in ((scope, "分母"), (order, "间期"), (part, "整个分裂期")):
        assert term in offline_tutor_store.get_misconception_branch(k, code)["socratic_zh"]


@lru_cache(maxsize=1)
def _bio_initial_choice_clues():
    """Check the resolved first clue against every component, before letter shuffling."""
    totals = Counter()
    problems = defaultdict(set)
    for layer in ("banks", "variants", "boss"):
        for row in _rows(layer):
            s = row["spec"]
            k = s["sub_kc_id"]
            unit = k.split(".")[1]
            for part in (s, s["unseen_transfer"]):
                for st in part["steps"]:
                    if st["step_id"] == "s_matrix_blank" or st["answer_type"] != "choice":
                        continue
                    first = st["hints"][0]["text_zh"]
                    prompt = st["prompt_zh"]
                    if prompt == "{sc}":
                        cases = (
                            (v["sc"], v["ok"], first.format(**v))
                            for v in s["variant_pool"]["scenarios"]
                        )
                    else:
                        cases = ((prompt, st["options"][st["expected_answer"]], first),)
                    for title, answer, hint in cases:
                        assert hint and hint != "{clue}", (k, title)
                        totals[unit] += 1
                        for _, label in _split_claims(title, answer):
                            if len(label) >= 2 and label not in title and label in hint:
                                problems[unit].add((k, label, hint))
    return totals, problems


def test_respiration_hints_keep_locations_and_metabolites_for_feedback():
    totals, problems = _bio_initial_choice_clues()
    assert totals["u03"] == 3952
    assert not problems["u03"], sorted(problems["u03"])[:6]
    examples = {
        "t02.s1": ["碳骨架", "电子"],
        "t03.s3": ["时间线", "能量"],
        "t06.s2": ["色带", "峰值"],
    }
    for k, words in examples.items():
        v = next(
            row["spec"] for row in _rows("banks") if row["spec"]["sub_kc_id"] == "h_bio.u03." + k
        )
        guide = [st["hints"][0]["text_zh"] for st in v["steps"] + v["unseen_transfer"]["steps"]]
        assert any(all(w in tip for w in words) for tip in guide), (k, guide)


def test_cell_field_counts_pool_observations_without_weighting_fields_equally():
    facts, wrong, why = _scenario_choices()
    k = "h_bio.u04.t03.s4"
    spec = next(r["spec"] for r in _rows("banks") if r["spec"]["sub_kc_id"] == k)
    sc = next(z for z in spec["variant_pool"]["scenarios"] if z["ok"] == "7.5%")
    q = sc["sc"]
    assert "互不重叠" in q
    groups = ((10, 100), (20, 200), (15, 300))
    pooled = sum(x for x, _ in groups) / sum(n for _, n in groups)
    equal = sum(x / n for x, n in groups) / len(groups)
    assert facts[q] == f"{pooled:.1%}"
    assert wrong[q] == {"5%", "10%", f"{equal:.1%}"}
    assert all(x in why[q] for x in ("45÷600", "直接平均", "细胞数不同"))
    paths = {
        "5%": "细胞最多",
        "10%": "前两个",
        "8.3%": "直接平均",
        "放大倍率": "放大倍率",
        "统计视野数": "视野",
        "观察时段": "观察时段",
        "两处图像的放大倍率不同": "长宽比",
        "细长的细胞都处在间期": "间期",
        "细长的细胞主要处于分裂后期": "分裂后期",
    }
    for step in (*spec["steps"], spec["unseen_transfer"]["steps"][-1]):
        hint = step["hints"][0]["prompt_zh"].format(**sc)
        assert all(t not in hint for t in ("7.5%", "成熟区", "取材区域"))
        for key, code in step["distractor_misconceptions"].items():
            wrong_label = step["options"][key].format(**sc)
            assert (
                paths[wrong_label]
                in offline_tutor_store.get_misconception_branch(k, code)["socratic_zh"]
            )
    previous = "h_bio.u04.t03.s3"
    mistakes = set()
    for row in _rows("variants"):
        if row["spec"]["sub_kc_id"] != previous:
            continue
        transfer_step = row["spec"]["unseen_transfer"]["steps"][-1]
        for letter, code in transfer_step["distractor_misconceptions"].items():
            answer = transfer_step["options"][letter]
            if "两处图像的放大倍率不同" in answer:
                assert (
                    "长宽比"
                    in offline_tutor_store.get_misconception_branch(previous, code)["socratic_zh"]
                )
                mistakes.add(code)
    assert mistakes == {"hb_root_tip_squash_step_err", "hb_concept_wording_causal_gap"}
    title = next(t for t, a in facts.items() if a == "降低" and "误把乙区" in t)
    assert all(t in why[title] for t in ("分子不变", "大于零", "分母增大"))


def test_cell_cycle_hints_ask_for_observations_before_naming_structures():
    totals, problems = _bio_initial_choice_clues()
    assert totals["u04"] == 2345
    assert not problems["u04"], sorted(problems["u04"])[:6]
    examples = {
        "t01.s3": ["分裂状态", "可能性"],
        "t05.s2": ["移入", "条件"],
        "t06.s1": ["个体", "指标"],
    }
    for k, words in examples.items():
        v = next(
            row["spec"] for row in _rows("banks") if row["spec"]["sub_kc_id"] == "h_bio.u04." + k
        )
        guide = [st["hints"][0]["text_zh"] for st in v["steps"] + v["unseen_transfer"]["steps"]]
        assert any(all(w in tip for w in words) for tip in guide), (k, guide)


def test_cell_composition_hints_preserve_the_identification_step():
    totals, problems = _bio_initial_choice_clues()
    assert totals["u01"] == 3212
    assert not problems["u01"], sorted(problems["u01"])[:6]
    examples = {"t03.s1": ["含量", "作用"], "t04.s2": ["亲水", "疏水"], "t08.s1": ["水解", "层次"]}
    for k, words in examples.items():
        v = next(
            row["spec"] for row in _rows("banks") if row["spec"]["sub_kc_id"] == "h_bio.u01." + k
        )
        guide = [st["hints"][0]["text_zh"] for st in v["steps"] + v["unseen_transfer"]["steps"]]
        assert any(all(w in tip for w in words) for tip in guide), (k, guide)


def test_transport_and_catalysis_clues_leave_the_mechanism_open():
    totals, problems = _bio_initial_choice_clues()
    assert totals["u02"] == 3898
    assert not problems["u02"], sorted(problems["u02"])[:6]
    examples = {
        "t06.s3": ["能量", "时间"],
        "t08.s2": ["斜率", "总量"],
        "t10.s2": ["储量", "周转量"],
    }
    for k, words in examples.items():
        v = next(
            row["spec"] for row in _rows("banks") if row["spec"]["sub_kc_id"] == "h_bio.u02." + k
        )
        guide = [st["hints"][0]["text_zh"] for st in v["steps"] + v["unseen_transfer"]["steps"]]
        assert any(all(w in tip for w in words) for tip in guide), (k, guide)


def test_bio_numeric_cases_are_order_independent(monkeypatch):
    rows = _rows("variants")
    numeric = next(
        r
        for r in rows
        if r["spec"]["sub_kc_id"] == "h_bio.u05.t03.s2"
        and r["spec"]["variant_pool"]["mode"] == "cartesian"
    )
    choice = next(r for r in rows if r["spec"]["variant_pool"]["mode"] == "scenario_cartesian")
    original = _rows
    for order in ((numeric, choice), (choice, numeric)):
        monkeypatch.setitem(
            globals(),
            "_rows",
            lambda layer, order=order: order if layer == "variants" else original(layer),
        )
        test_cartesian_choices_and_worked_transfer_alignment("variants")


def test_inheritance_hints_request_sample_spaces_and_lineages():
    totals, problems = _bio_initial_choice_clues()
    assert totals["u06"] == 3934
    assert not problems["u06"], sorted(problems["u06"])[:6]
    examples = {
        "t01.s3": ["容器", "比例"],
        "t05.s4": ["中间产物", "中断"],
        "t10.s4": ["位点", "带型"],
    }
    for k, words in examples.items():
        v = next(
            row["spec"] for row in _rows("banks") if row["spec"]["sub_kc_id"] == "h_bio.u06." + k
        )
        guide = [st["hints"][0]["text_zh"] for st in v["steps"] + v["unseen_transfer"]["steps"]]
        assert any(all(w in tip for w in words) for tip in guide), (k, guide)


def test_heredity_and_evolution_hints_preserve_the_observation_to_claim_step():
    totals, problems = _bio_initial_choice_clues()
    assert totals["u07"] == 5015
    assert not problems["u07"], sorted(problems["u07"])[:6]
    examples = {"t08.s3": ["两组", "条件"], "t11.s3": ["家系", "人群"], "t13.s3": ["交配", "育性"]}
    for k, words in examples.items():
        v = next(
            row["spec"] for row in _rows("banks") if row["spec"]["sub_kc_id"] == "h_bio.u07." + k
        )
        guide = [st["hints"][0]["text_zh"] for st in v["steps"] + v["unseen_transfer"]["steps"]]
        assert any(all(w in tip for w in words) for tip in guide), (k, guide)


def test_homeostasis_hints_prompt_controls_and_paths_without_identifying_the_signals():
    totals, problems = _bio_initial_choice_clues()
    assert totals["u08"] == 4528
    assert not problems["u08"], sorted(problems["u08"])[:6]
    examples = {
        "t01.s4": ["起始读数", "变化"],
        "t04.s1": ["膜外", "驱动力"],
        "t09.s4": ["上游输入", "下游"],
        "t11.s2": ["释放", "感觉"],
    }
    for k, words in examples.items():
        v = next(
            row["spec"] for row in _rows("banks") if row["spec"]["sub_kc_id"] == "h_bio.u08." + k
        )
        guide = [st["hints"][0]["text_zh"] for st in v["steps"] + v["unseen_transfer"]["steps"]]
        assert any(all(w in tip for w in words) for tip in guide), (k, guide)


def test_immune_and_plant_hints_ask_what_the_evidence_supports():
    totals, problems = _bio_initial_choice_clues()
    assert totals["u09"] == 3571
    assert not problems["u09"], sorted(problems["u09"])[:6]
    examples = {
        "t02.s2": ["物质", "清除"],
        "t05.s2": ["方向", "生长速度"],
        "t07.s3": ["曲线", "因素"],
        "t08.s2": ["参照", "比较"],
    }
    for k, words in examples.items():
        v = next(
            row["spec"] for row in _rows("banks") if row["spec"]["sub_kc_id"] == "h_bio.u09." + k
        )
        guide = [st["hints"][0]["text_zh"] for st in v["steps"] + v["unseen_transfer"]["steps"]]
        assert any(all(w in tip for w in words) for tip in guide), (k, guide)


def _expect_claims(claims):
    """Verify the fixed prompts too, including those used only in composite options."""
    seen = _scenario_evidence()
    for prompt, expected in claims.items():
        answer = seen[prompt]
        if isinstance(expected, str):
            assert expected == answer, (prompt, expected, answer)
            continue
        # Preserve tuple order, percent scales, fractions and ratios.
        nums = []
        for number, unit in re.findall(r"(\d+(?:/\d+|\.\d+)?)(%?)", answer):
            nums.append(F(number) / (100 if unit else 1))
        want = list(expected) if isinstance(expected, tuple) else [expected]
        assert nums == want, (prompt, expected, answer)
    print("fixed claims", len(claims))


def test_fixed_microscopy_and_molecular_composition():
    def peptide(n, chains, mass=120, bridges=0):
        # A loop has no free ends and n backbone bonds.
        return n * mass - (n - chains) * (2 + 16) - 2 * bridges

    def oxygen(n, chains):
        return 2 * n - (n - chains)

    dna = set("ATGC")
    rna = set("AUGC")
    monomers = {(s, b) for s, alphabet in (("deoxyribose", dna), ("ribose", rna)) for b in alphabet}
    _expect_claims(
        {
            "总放大倍数增至原来的两倍，视野直径变为原来的多少？": F(1, 2),
            "低倍镜视野直径排满24个等大细胞，放大倍数增加到原来的4倍后约排几个？": 24 // 4,
            "低倍视野均匀分布160个细胞，总放大倍数加倍后约见多少个？": 160 // 2**2,
            "目镜放大10倍，物镜放大40倍，物像的线性放大倍数是多少？": 10 * 40,
            "视野均匀铺满144个细胞，换镜后只见约9个。若目镜不变，新物镜放大倍数是原来的几倍？": isqrt(
                144 // 9
            ),
            "同批种子萌发前鲜重12克、干重10克，萌发后鲜重18克、干重9克。样品中的水增加了多少？": (
                18 - 9
            )
            - (12 - 10),
            "谷氨酸的侧链另含羧基，它的游离分子至少有几个羧基？": 1 + 1,
            "丙氨酸侧链为甲基，连同中心碳和羧基碳共含几个碳原子？": 1 + 1 + 1,
            "五个氨基酸形成一条不成环的多肽，需要形成几个肽键？": 5 - 1,
            "20个氨基酸组成两条直链，脱去多少分子水？": 20 - 2,
            "三条未封端直链至少有多少个游离氨基？": 3,
            "缩合时只形成一个普通肽键，相对分子质量相对原料之和减少多少？": 2 + 16,
            "一条直链再形成一个链内二硫键，相对分子质量再减少多少？": 2,
            "同样的氨基酸组成两条直链比组成一条直链少形成几个肽键？": (20 - 1) - (20 - 2),
            "10个平均相对分子质量为120的氨基酸形成两条直链，无其他修饰。产物的相对分子质量之和为多少？": peptide(
                10, 2
            ),
            "首尾以肽键相连的环八肽，主链含几个肽键？": 8 - 0,
            "直链六肽主链首尾缩合成环，相对分子质量减少多少？": peptide(6, 1) - peptide(6, 0),
            "形成3个二硫键，合计脱去多少个氢原子？": 2 * 3,
            "主链只有一个环且无侧链肽键的环十肽完全水解，需消耗几分子水？": 10 - 0,
            "环肽主链只有一处肽键被水解，得到几条直链？": 1,
            "6个平均相对分子质量为120的氨基酸形成主链首尾缩合的环肽，另形成1个二硫键。产物相对分子质量是多少？": peptide(
                6, 0, bridges=1
            ),
            "一条含10个残基的直链，若侧链均无氧，整条链共有多少个氧原子？": oxygen(10, 1),
            "一条八肽共含10个氮原子，只有赖氨酸侧链各多一个氮。链中有几个赖氨酸残基？": 10 - 8,
            "半胱氨酸的每个侧链含一个硫，两个巯基形成二硫键后保留几个硫？": 2,
            "两条直链共有20个残基，侧链均无氧。其总氧原子数是多少？": oxygen(20, 2),
            "一条直链十肽含15个氧。只有谷氨酸侧链含氧且每个侧链含2个氧，无其他修饰。该肽有几个谷氨酸残基？": (
                15 - oxygen(10, 1)
            )
            // 2,
            "一条直链多肽被切成四段，没有其他连接，断开几个肽键？": 4 - 1,
            "一条十肽直链完全水解为单体，消耗几分子水？": 10 - 1,
            "两条直链被切成共七段，断开多少个肽键？": 7 - 2,
            "一条含12个残基的直链切为3段，剩余肽键总数是多少？": 12 - 3,
            "首尾闭合的环肽只水解一处肽键，形成几段？": 1,
            "一个肽键发生水解，产物相对分子质量之和比原来增加多少？": 2 + 16,
            "某酶专切赖氨酸残基羧基侧的肽键。直链中有3个赖氨酸残基，其中1个在羧基末端，其余位点均可切。切完得到几段？": 1
            + 3
            - 1,
            "含齐常见碱基的 DNA 和 RNA 混合物共有几种常见含氮碱基？": len(dna | rna),
            "典型细胞的两种核酸合计可用多少种基本核苷酸？": len(monomers),
            "含四种常见碱基的一种 RNA 彻底水解后，计入磷酸和糖共有几种产物？": len(
                rna | {"phosphate", "ribose"}
            ),
            "两种核酸都含有腺嘌呤，其对应的基本核苷酸共有几种？": sum(
                b == "A" for s, b in monomers
            ),
            "一种只含 A、T 两类碱基的双链 DNA，初步水解有几种单体？": len(dna & set("AT")),
            "含齐常见碱基的 DNA 和 RNA 混合物充分水解成磷酸、五碳糖和碱基。不同成分合计有几种？": len(
                dna | rna | {"ribose", "deoxyribose", "phosphate"}
            ),
        }
    )


def test_fixed_membrane_and_rate_balances():
    _expect_claims(
        {
            "高尔基体先接收5个面积单位的膜，再输出等量膜，净变化是多少？": 5 - 5,
            "暂不计膜合成与回收。高尔基体初始膜面积为40个单位，先接收8个单位，再送出5个单位。末态是多少个单位？": 40
            + 8
            - 5,
            "避开核孔观察完整核膜，从核内到核外依次经过几层磷脂分子？": 2 * 2,
            "按初始质壁分离法估测，0.25摩尔每升蔗糖组未分离，0.30摩尔每升组刚分离。下一轮哪一浓度最有助于细化区间？": (
                F(25, 100) + F(30, 100)
            )
            / 2,
            "分泌囊泡与细胞膜完全融合时，囊泡内蛋白质直接穿过几层生物膜？": 0,
            "等时间内加酶组和无酶组分别产生18和6毫升气体。假定两种作用可加，扣除背景后酶促部分对应多少毫升？": 18
            - 6,
            "某反应前2分钟产物从2微摩尔增至12微摩尔，随后逐渐变慢。前2分钟的平均速率是多少微摩尔每分钟？": F(
                12 - 2, 2
            ),
            "一个ATP含有几个磷酸基团？": 3,
            "ATP的三个磷酸基团之间共有几个磷酸酐键？": 3 - 1,
            "某细胞ATP池有10个相对单位，每分钟水解6个单位且存量不变。5分钟内总共再合成多少个单位？": 5
            * 6,
        }
    )


def test_fixed_respiration_and_photosynthetic_mass_balances():
    def glucose(oxygen, carbon_dioxide, lactate=0):
        # Carbon atoms end up in CO2, two-carbon ethanol or three-carbon lactate.
        ethanol = carbon_dioxide - oxygen
        assert ethanol >= 0
        return F(carbon_dioxide + 2 * ethanol + 3 * lactate, 6)

    def net(fixed, respired):
        return fixed - respired

    def reserves(dark_loss):
        # Separate rate and stock, tracking midnight and dusk as candidates.
        series = [100]
        for hour in range(24):
            change = 7 - abs(hour - 12) if 6 <= hour < 18 else -dark_loss
            series.append(series[-1] + change)
        return series

    trajectory = reserves(1)
    assert trajectory[-1] > trajectory[0]
    assert reserves(10).index(max(reserves(10))) == 0
    # Consistent with CO2 compensation at 40 and a plateau from 500.
    data = {x: min(F(12, 460) * (x - 40), 12) for x in range(601)}
    assert glucose(0, 4) > glucose(6, 6)
    _expect_claims(
        {
            "某原核细胞能以氧为末端电子受体，它的呼吸链通常位于何处？": "细胞膜",
            "观察到一类细菌没有线粒体，能否排除它进行有氧呼吸？": "不能排除",
            "好氧细菌合成蛋白质所需的细胞结构是什么？": "核糖体",
            "细菌的遗传物质主要位于没有核膜包围的哪个区域？": "拟核",
            "两类单细胞生物都消耗氧，甲有核膜和线粒体，乙有拟核而无线粒体。哪项判断最符合证据？": "两者都可能进行有氧呼吸",
            "一分子葡萄糖只经乳酸型无氧呼吸，最终生成几分子乳酸？": 6 // 3,
            "以葡萄糖为底物，把糖酵解记作第一阶段，把丙酮酸继续转化记作第二阶段。酒精发酵和乳酸发酵为细胞提供的ATP来自哪里？": "第一阶段",
            "在人体肌细胞的乳酸发酵中，仅把一分子丙酮酸还原为乳酸的这一步直接生成几分子ATP？": 0,
            "按教材的酒精发酵模型，只看丙酮酸转成酒精和二氧化碳的阶段，这一阶段本身会直接合成ATP吗？": "不会",
            "糖酵解产生的NADH在发酵后续反应中被氧化，再生什么？": "氧化型辅酶Ⅰ",
            "人体骨骼肌只氧化葡萄糖，完全氧化1摩尔葡萄糖消耗多少摩尔氧气？": 6,
            "肌细胞只利用葡萄糖，忽略乳酸的转移和利用，测得耗氧和释放二氧化碳均为6微摩尔，同时新增乳酸2微摩尔。共消耗多少微摩尔葡萄糖？": glucose(
                6, 6, 2
            ),
            "酵母菌耗氧3摩尔，释放二氧化碳5摩尔，底物只有葡萄糖。酒精发酵贡献多少摩尔二氧化碳？": 5
            - 3,
            "1摩尔葡萄糖彻底有氧氧化消耗多少摩尔氧气？": 6,
            "1摩尔葡萄糖完全转为酒精和二氧化碳，生成几摩尔二氧化碳？": 6 // (2 + 1),
            "酵母菌只以葡萄糖为呼吸底物，耗氧12摩尔，有氧部分消耗几摩尔葡萄糖？": glucose(12, 12),
            "酵母菌只以葡萄糖为呼吸底物，放出8摩尔二氧化碳并耗氧6摩尔，酒精发酵耗糖多少？": glucose(
                6, 8
            )
            - glucose(6, 6),
            "酵母菌酒精发酵生成3摩尔酒精，同时生成多少摩尔二氧化碳？": 3,
            "酵母菌只以葡萄糖为底物，某时段耗氧12毫摩尔、放出二氧化碳18毫摩尔。该时段有氧耗糖占总耗糖的几分之几？": glucose(
                12, 12
            )
            / glucose(12, 18),
            "恒温恒压下，吸收二氧化碳组气体减少6毫升，不吸收的清水组气体增加2毫升，两组呼吸强度相同，每组实际释放多少毫升二氧化碳？": 2
            - (-6),
            "等量同种样品呼吸相同，吸收二氧化碳组气体减少10毫升，不吸收的清水组气体减少3毫升，已校正物理误差。每组释放了多少毫升二氧化碳？": -3
            - (-10),
            "葡萄糖完全有氧氧化时的呼吸商是多少？": F(6, 6),
            "某样品吸收10微摩尔氧气，放出7微摩尔二氧化碳，呼吸商是多少？": F(7, 10),
            "产生6摩尔二氧化碳，单独进行酒精发酵需要多少摩尔葡萄糖？": glucose(0, 6),
            "酵母菌只利用葡萄糖。甲组无氧放出4毫摩尔二氧化碳，乙组耗氧6毫摩尔并放出6毫摩尔二氧化碳。等时段内哪组耗糖较少？": f"乙组，耗糖{glucose(6, 6)}毫摩尔",
            "层析结束时溶剂前沿距起点8厘米，某色带中心距起点6厘米。该色带的迁移距离与溶剂前沿距离之比是多少？": F(
                6, 8
            ),
            "叶绿体中直接吸收光能并进行水光解的结构是什么？": "类囊体薄膜",
            "菠菜叶肉细胞的卡尔文循环中固定二氧化碳的场所在哪里？": "叶绿体基质",
            "光反应产生并供三碳化合物还原使用的还原型辅酶是什么？": "NADPH",
            "水在光反应中分解，释放哪种气体？": "氧气",
            "一分子二氧化碳与一分子五碳受体结合，形成几分子三碳化合物？": (1 + 5) // 3,
            "卡尔文循环消耗ATP后，哪种腺苷磷酸化合物可再次用于光合磷酸化？": "ADP",
            "按卡尔文循环模型，叶绿体基质中已有固定形成的三碳产物，相关酶仍有活性。光反应停止后，短时间内继续将这些产物还原，缺少的能量和还原力分别由什么直接提供？": "ATP和NADPH",
            "卡尔文研究小球藻光合作用时，追踪二氧化碳中的碳十四。最早检测到的稳定含标记产物有几个碳原子？": (
                1 + 5
            )
            // 2,
            "一片叶在稳定光照下二氧化碳供应充足，突然遮光。忽略气孔变化。按教材中的能量传递顺序，哪一环节首先受到直接影响？": "光反应供给ATP和NADPH",
            "稳态叶片在二氧化碳充足时突然停止光照。按教材模型，固定速率暂未明显改变而还原已减慢，未被还原的三碳产物含量短时怎样变化？": "增加",
            "叶片原处于稳态，二氧化碳充足且供应不变。突然遮光后，五碳受体再生减慢而固定速率暂未明显改变。五碳受体含量短时怎样变化？": "减少",
            "叶片原处于稳态。光照充足且不变，二氧化碳供应骤减并限制固定。按教材模型，还原速率暂未改变时，未被还原的三碳产物含量怎样变化？": "减少",
            "光照充足且不变，二氧化碳原本不足，突然增加其供应，最先加速哪一步？": "二氧化碳固定",
            "二氧化碳充足，光照是限制因素。适当增强光照后仍未达光饱和，其他条件不变。按教材模型，五碳受体的再生速率怎样变化？": "加快",
            "两组叶片原处于相同稳态。甲组仅突然遮光，乙组仅骤减二氧化碳供应至限制固定。按教材模型，只考虑各自最先受限的环节，另一环节速率暂不变。甲、乙两组五碳受体含量短时怎样变化？": "甲降乙升",
            "一段时间内，绿叶光下净吸收8单位二氧化碳，呼吸释放2单位二氧化碳。忽略其他收支，光合作用共固定多少单位二氧化碳？": 8
            + 2,
            "同一叶片一小时内光合作用产生12单位氧气，同时呼吸消耗3单位氧气。只计这两项，叶片对外净释放多少单位氧气？": net(
                12, 3
            ),
            "一株植物在光下一小时对外净释放9毫摩尔氧气，同期呼吸消耗3毫摩尔氧气。只计光合和呼吸，此时段光合作用共产生多少毫摩尔氧气？": 9
            + 3,
            "在一小时光照内，一片叶净吸收10毫克二氧化碳，呼吸释放4毫克二氧化碳。只计这两项收支，光合共固定多少毫克二氧化碳？": 10
            + 4,
            "按二氧化碳合成葡萄糖的总反应，固定12摩尔二氧化碳相当于几摩尔葡萄糖？": 12 // 6,
            "同一叶片每小时光合固定15单位二氧化碳，呼吸释放3单位二氧化碳。只计这两项，二氧化碳的净吸收速率是多少？": net(
                15, 3
            ),
            "一株植物光下2小时净吸收24毫克二氧化碳，暗中1小时释放3毫克二氧化碳。只计光合作用和呼吸，黑暗中无固定，明暗呼吸速率相等且恒定。光下2小时共固定多少毫克二氧化碳？": 24
            + 2 * 3,
            "密闭黑瓶中仅呼吸改变溶氧量，溶氧浓度从8降到5毫克每升。每升水样的呼吸耗氧量是多少毫克？": 8
            - 5,
            "密闭透明瓶中只计光合和呼吸，溶氧浓度从8升到12毫克每升。每升水样净产氧多少毫克？": 12
            - 8,
            "两份等量水样起始溶氧浓度均为8毫克每升。密闭相同时长后，透明瓶为12毫克每升，黑瓶为5毫克每升。仅考虑光合和呼吸，黑瓶不产氧，两瓶耗氧量相同。透明瓶每升水样在这段时间内光合作用共产生多少毫克氧气？": (
                12 - 8
            )
            + (8 - 5),
            "用两小时的总产氧量计算平均每小时的产氧量，需做什么运算？": "除以2",
            "等面积的两块叶片初始干重均为20毫克，2小时后受光侧为23毫克、遮光侧为18毫克。无有机物转运，呼吸消耗相同，遮光侧无光合制造，只计光合和呼吸引起的干重变化。受光侧平均每小时光合制造多少毫克有机物？": F(
                (23 - 20) + (20 - 18), 2
            ),
            "光下整株与环境的二氧化碳净交换量为零。全部非绿色器官每小时合计释放4毫摩尔二氧化碳，忽略其他碳交换。全部绿色器官每小时合计净吸收多少毫摩尔二氧化碳？": 4
            - 0,
            "净光合曲线的横轴是相对光强，纵轴是每小时净吸收的二氧化碳毫克数。光强为40时曲线由负转正，从光强500起进入高度为12的平台。光补偿点与光饱和点对应的相对光强依次是多少？": (
                min(x for x in data if data[x] == 0),
                min(x for x in data if data[x] == 12),
            ),
            "在弱光区把叶片总光合速率视为与光强成正比。处理后比例系数减半，呼吸速率保持恒定且不受处理影响，新旧补偿点都在弱光区。新补偿光强是原来的多少？": 1
            / F(1, 2),
            "以每小时二氧化碳的毫摩尔数计，某叶片的总光合速率为20，呼吸速率为5。其每小时净吸收多少毫摩尔二氧化碳？": net(
                20, 5
            ),
            "升温后，以二氧化碳的量计，光合固定速率增加2单位，呼吸释放速率增加4单位。其他收支不变，净积累速率如何变化？": f"降低{-net(2, 4)}单位",
            "同一植株在甲温度下总光合速率与呼吸速率分别为16和3，在乙温度下分别为19和8。均按单位时间内二氧化碳的量计，其他条件相同。哪一温度下净积累速率更高，高多少？": f"甲多{net(16, 3) - net(19, 8)}单位",
            "忽略有机物转运等其他收支，以碳量表示有机物存量。午间净光合速率持续下降但仍为正，存量怎样变化？": "继续增加",
            "只计光合与呼吸，净光合速率从负值经过零变为正值时，按碳量计的有机物存量出现什么局部极值？": "极小值",
            "只计光合和呼吸，傍晚净光合速率从正值经过零变为负值。按碳量计的有机物存量出现什么局部极值？": "极大值",
            "横轴为时间，纵轴为二氧化碳净吸收速率，吸收记正。估算一昼夜的碳净积累时，横轴下方的面积怎样计入？": "作为消耗扣除",
            "一株植物从0时至24时只有6时至18时净吸收二氧化碳，其余时段净释放。12时净吸收速率最大，全天碳净积累为正。忽略其他碳交换，以有机物中的碳量计，当日存量最大约在何时？": f"{trajectory.index(max(trajectory))}时",
            "密闭室中只有两株植物与气相交换二氧化碳。一昼夜内气相二氧化碳从500微摩尔降至420微摩尔，忽略其他碳交换。两株植物合计净积累的碳原子有多少微摩尔？": 500
            - 420,
            "同一面积内，甲温室作物白天净积累30单位碳、夜间消耗10单位，乙温室作物白天净积累28单位碳、夜间消耗5单位。忽略其他碳收支，哪一温室全天净积累较多，多多少？": f"乙多{net(28, 5) - net(30, 10)}单位",
        }
    )


def test_fixed_cell_cycles_and_chromosome_counts():
    d = _division(4)
    stage = _division(6)["M_ana"]
    _expect_claims(
        {
            "某细胞间期18小时，分裂期2小时，周期共多长？": 18 + 2,
            "在起止点都标于分裂结束的线段图中，相邻两点之间表示几个周期？": 1,
            "某细胞连续两个完整周期共用40小时，每周期分裂期2小时，周期等长。间期占每周期的百分比是多少？": 1
            - F(2, 40 // 2),
            "从一个细胞开始，全部细胞都完成三轮正常有丝分裂和胞质分裂，无细胞死亡或融合。第三轮结束时共有多少个细胞？": 2
            ** 3,
            "20个同步细胞及其后代均完成两轮正常有丝分裂和胞质分裂，随后都停在第三轮S期末。没有死亡或融合，此时共有多少个细胞？": 20
            * 2**2,
            "从精原细胞进入减数分裂前的间期到形成精细胞，核DNA共复制几次？": 1,
            "某二倍体体细胞在正常有丝分裂中期有12条染色体。到后期，姐妹染色单体均已分开，正移向两极，胞质尚未分开。移向每一极的和整个细胞内的染色体各有几条？": (
                stage[0] // 2,
                stage[0],
            ),
            "按教材近似模型，随机统计一群分裂不同步、各期比例稳定的连续分裂细胞。共观察500个周期细胞，其中50个处于有丝分裂前期。前期约占整个周期的百分之几？": F(
                50, 500
            ),
            "某细胞的周期为20小时，有丝分裂前期约占整个周期时长的10%。前期约持续多长时间？": 20
            * F(10, 100),
            "按教材近似模型，随机统计一群分裂不同步、各期比例稳定的连续分裂细胞。共计800个周期细胞，其中720个在间期，40个在有丝分裂前期。已知细胞周期为16小时，按细胞比例估算，前期约持续多少小时？": 16
            * F(40, 800),
            "某种生物体细胞通常有8条染色体。一个这样的细胞处于正常有丝分裂中期，全细胞有多少条姐妹染色单体？": d[
                "S_end"
            ][2],
            "某种生物体细胞通常有8条染色体。正常有丝分裂后期，姐妹染色单体均已分开，胞质尚未分开，整个细胞共有多少条染色体？": d[
                "M_ana"
            ][0],
            "某种生物体细胞通常有8条染色体。一个这样的细胞到达正常有丝分裂后期，胞质尚未分开，全细胞共有多少个核DNA分子？": d[
                "M_ana"
            ][1],
            "按教材计法，有丝分裂后期姐妹染色单体已完全分开，染色单体计为多少？": d["M_ana"][2],
            "某种生物体细胞通常有8条染色体。一个这样的细胞正常完成有丝分裂和胞质分裂，下一轮复制前，每个子细胞核内有多少个双链DNA分子？": d[
                "M_ana"
            ][1]
            // 2,
            "某正常有丝分裂中期细胞共有24个核DNA分子。进入后期，姐妹染色单体均已分开，胞质尚未分开。按教材计法，整个细胞中染色体、染色单体和核DNA分子数依次是多少？": (
                stage[0],
                stage[2],
                stage[1],
            ),
            "一个正常细胞已完成核DNA复制，一条由两条姐妹染色单体组成的染色体中含有几个双链DNA分子？": F(
                d["S_end"][1], d["S_end"][0]
            ),
            "正常二倍体细胞在有丝分裂的细胞周期中，仅凭每个细胞的核DNA总量，通常难以区分哪两个阶段？": "G2期和有丝分裂中期",
            "正常二倍体细胞在G1期的核DNA含量为2C。经过一次完整的S期，到G2期每个细胞的核DNA含量是多少？": F(
                d["S_end"][1], 4
            ),
            "统计二倍体细胞的核DNA含量时，信号与DNA量成正比。若两个2C细胞的信号相加却只记作一个事件，哪一峰可能被高估？": 2
            + 2,
            "正常二倍体细胞群的G1期核DNA量为2C。按单个细胞统计，4C细胞比例升高。进一步观察这批4C细胞，多数只有一个完整细胞核，染色质松散，未见凝缩的染色体。最符合哪一阶段的细胞比例增加？": "G2期",
        }
    )


def _gametes(*genotypes):
    return {"".join(combo) for combo in product(*genotypes)}


def _crossover(left, right, cut):
    return {left[:cut] + right[cut:], right[:cut] + left[cut:]}


def _haploid_products(left, right, error=None):
    if error == 1:  # homologues moved together
        return [left + right, left + right, "", ""]
    if error == 2:  # both sisters in one product in the second branch
        return [left, left, right + right, ""]
    return [left, left, right, right]


def test_fixed_meiotic_division_and_gametes():
    one = _division(1)["MI_ana"]
    mi = _division(3)["MI_ana"]
    meta = _division(3)["MII_meta"]
    ana = _division(3)["MII_ana"]
    cell = _division(3)["spermatid"]
    no_exchange = _haploid_products("AB", "ab")
    assert _crossover("Ab", "aB", 1) == {"AB", "ab"}
    assert len(_crossover("AB", "ab", 1) & set(no_exchange)) == 0
    assert mi[1] == 2 * meta[1] == 2 * ana[1] == 4 * cell[1]
    assert mi[0] == 2 * meta[0] == ana[0] == 2 * cell[0]
    assert mi[2] == 2 * meta[2] and ana[2] == cell[2] == 0
    _expect_claims(
        {
            "正常二倍体的初级精母细胞中，联会的两条同源染色体含几个着丝粒？": one[0],
            "某二倍体细胞含3对同源染色体，复制完成后尚未分裂。细胞中有几对同源染色体和几条姐妹染色单体？": (
                mi[0] // 2,
                mi[2],
            ),
            "一个四分体由几条复制后的同源染色体构成？": one[0],
            "一个正常四分体含多少个着丝粒？": one[0],
            "一个正常四分体含多少个核DNA分子？": one[1],
            "某初级精母细胞中可见5个完整四分体，共有几条染色单体？": _division(5)["MI_ana"][2],
            "二倍体细胞有12条染色体，减数第一次分裂前期全部联会时有几个四分体？": _division(6)[
                "MI_ana"
            ][0]
            // 2,
            "某细胞有4个四分体，其中2个发生互换。互换后全细胞染色体和核DNA分子数各为多少？": _division(
                4
            )["MI_ana"][:2],
            "一对同源染色体仅有两条非姐妹染色单体互换一次，直接参与的染色单体有几条？": len(
                _crossover("AB", "ab", 1)
            ),
            "一个初级精母细胞经一次正常减数分裂形成几个精细胞？": len(no_exchange),
            "AB与ab之间无互换，只按这两位点分型，一个初级精母细胞产生几类精细胞？": len(
                set(no_exchange)
            ),
            "AB与ab的两位点之间仅发生一次正常互换，四条染色单体中几条带重组标记？": len(
                _crossover("AB", "ab", 1) - set(no_exchange)
            ),
            "两位点以外发生一次互换，只看这两个标记会新增几种组合？": len(
                _crossover("AB", "ab", 2) - set(no_exchange)
            ),
            "以大写字母表示显性基因，两条同源染色体分别带Ab、aB，两个位点间发生一次正常互换。四个精细胞中的两种重组型是什么？": "显性标记同组、隐性标记同组，即AB和ab",
            "减数第一次分裂后期，直接分向两极的是哪一对结构？": "同源染色体",
            "非同源染色体自由组合随同源染色体的分离发生在哪个时期？": "减数第一次分裂后期",
            "正常减数第一次分裂后期着丝粒是否分裂？": "不分裂",
            "正常减数第二次分裂后期，直接分开的是哪种结构？": "姐妹染色单体",
            "从减数第一次分裂结束到减数第二次分裂开始，核DNA是否再复制一次？": "不再复制",
            "二倍体细胞完成第一次减数分裂后，子细胞每条染色体通常含几个DNA分子？": F(
                meta[1], meta[0]
            ),
            "一个初级精母细胞正常完成两次分裂，得到几个精细胞？": len(no_exchange),
            "正常情况下一个初级卵母细胞最终形成几个成熟卵细胞？": 1,
            "第一极体也完成减数第二次分裂时，一个初级卵母细胞可产生几个极体？": len(no_exchange)
            - 1,
            "一个AaBb初级精母细胞正常分裂且没有互换，按两位点分型通常得到几类精细胞？": len(
                set(no_exchange)
            ),
            "AaBb个体的两个位点独立遗传，多次减数分裂最多产生几种配子？": len(_gametes("Aa", "Bb")),
            "大写字母代表显性基因。一个AaBb初级精母细胞无互换，已有一个精细胞带Ab，另一个互补型是什么？": "首位为隐性的aB",
            "AABb个体只看这两个基因座，正常配子最多有几种？": len(_gametes("AA", "Bb")),
            "三对分别位于非同源染色体上的杂合基因，个体最多产生几种组合？": len(
                _gametes("Aa", "Bb", "Cc")
            ),
            "某雄性有四个独立的杂合标记，不计互换和突变。单个初级精母细胞与该雄性个体理论上分别可产生几种标记组合？": (
                len(set(_haploid_products("ABCD", "abcd"))),
                len(_gametes("Aa", "Bb", "Cc", "Dd")),
            ),
            "某物种体细胞有6条染色体，初级精母细胞中期有多少个核DNA分子？": mi[1],
            "某物种体细胞有6条染色体，减数第二次分裂中期有多少条染色单体？": meta[2],
            "某物种体细胞有6条染色体，减数第二次分裂后期整个细胞有多少条染色体？": ana[0],
            "二倍体动物的次级精母细胞中期通常有几个染色体组？": meta[0] // cell[0],
            "二倍体动物的一个初级精母细胞中有4对同源染色体，第一次分裂后每个子细胞有几对同源染色体？": 0,
            "某二倍体动物体细胞有10条染色体。减数第二次分裂后期，整个次级精母细胞中染色体、染色单体和核DNA分子数依次为多少？": tuple(
                _division(5)["MII_ana"][i] for i in (0, 2, 1)
            ),
            "初级精母细胞复制后核DNA含量为4C，第一次分裂完成后每个子细胞多少？": F(
                meta[1], cell[1]
            ),
            "从减数第一次分裂中期到第二次分裂中期，每条染色体的DNA分子数如何变化？": F(
                meta[1], meta[0]
            ),
            "一个精细胞的核DNA含量与复制后初级精母细胞相比为多少？": F(cell[1], mi[1]),
            "减数分裂前的一次复制和两次胞质分裂，按每个细胞计会有几次核DNA量下降？": sum(
                a > b for a, b in zip((mi[1], meta[1]), (meta[1], cell[1]), strict=True)
            ),
            "一条复制完成而未分开的染色体有多少条姐妹染色单体？": F(mi[2], mi[0]),
            "正常精细胞中染色体数与核DNA分子数之比为多少？": (
                F(cell[0], cell[1]).numerator,
                F(cell[0], cell[1]).denominator,
            ),
            "一个次级精母细胞中期含7条染色体和14个核DNA分子，染色体数与核DNA分子数之比是多少？": (
                F(7, 14).numerator,
                F(7, 14).denominator,
            ),
            "减数第一次分裂前期，每条染色体含两个DNA分子，染色体数除以核DNA数得多少？": F(
                mi[0], mi[1]
            ),
            "二倍体动物的次级精母细胞中期，按父母来源计算的同源染色体对数是多少？": 0,
            "减数第二次分裂后期，染色体数除以核DNA分子数为多少？": F(ana[0], ana[1]),
            "减数第一次分裂后期向两极移动的每条染色体还含有几条染色单体？": F(mi[2], mi[0]),
            "正常二倍体动物的一个分裂细胞中没有成对同源染色体，着丝粒正在分裂，属于哪一时期？": "减数第二次分裂后期",
            "某二倍体动物体细胞有8条染色体，图中移向两极的染色体各有4条，每条仍含两条染色单体。属于哪一期？": "减数第一次分裂后期",
            "二倍体动物受精卵的母源核染色体通常占总条数的多少？": F(cell[0], cell[0] + cell[0]),
            "某动物受精卵有12对核染色体，未发生异常。母方通常提供多少条核染色体及怎样的线粒体贡献？": f"{_division(12)['spermatid'][0]}条并提供绝大部分线粒体",
            "某动物体细胞有16条染色体，正常配子有几条？": _division(8)["spermatid"][0],
            "某物种正常配子含9条染色体，未发生异常。由精卵融合到下代再产生配子，染色体数依次怎样变化？": (
                9,
                9,
                9 + 9,
                _division(9)["spermatid"][0],
            ),
            "两单倍体配子的核融合后尚未复制，受精卵的核DNA含量是多少？": 1 + 1,
            "正常精子中一套尚未复制的核遗传物质对应多少核DNA？": F(cell[1], cell[0]),
            "受精卵核DNA完成第一次复制后尚未分裂，核DNA含量是多少？": F(mi[1], cell[1]),
            "受精卵完成第一次复制但着丝粒未分开，染色体数怎样变化？": F(mi[0], cell[0]),
            "某动物配子含7条核染色体。受精卵核融合后、第一次复制前，核DNA分子数和全细胞DNA分子数的关系是什么？": f"核内{7 + 7}个，全细胞多于{7 + 7}个",
        }
    )


def test_fixed_nondisjunction_and_label_inheritance():
    first = _haploid_products("A", "a", error=1)
    second = _haploid_products("A", "a", error=2)
    assert Counter(second) == Counter(["A", "A", "aa", ""])
    paternal = {gt for i in [None, 1, 2] for gt in _haploid_products("X", "Y", i)}
    maternal = {gt for i in [None, 1, 2] for gt in _haploid_products("X", "X", i)}
    xxy = {(egg, sperm) for egg, sperm in product(maternal, paternal) if egg + sperm == "XXY"}
    assert xxy == {("X", "XY"), ("XX", "Y")}
    one = _copy_labels(1)
    two = _copy_labels(2)
    per_secondary = {len(set(poles)) for poles in product([0, 1], repeat=3)}
    all_cells = {sum(cells) for cells in product(per_secondary, repeat=4)}
    _expect_claims(
        {
            "不计互换，Aa初级精母细胞产生一个同时带A和a的异常精子，最可能哪一步出错？": "减数第一次分裂同源染色体未分离",
            "无互换时，Aa个体产生带两份A的异常配子，通常在哪次分裂出错？": "第二次",
            "初级精母细胞有一对同源染色体第一次未分离，其他过程正常，四个产物中几个异常？": sum(
                len(x) != 1 for x in first
            ),
            "只有一个次级精母细胞的一对姐妹来源染色体未分开，四个产物中几个正常？": sum(
                len(x) == 1 for x in second
            ),
            "XY雄性形成一个含X和Y的精子，最符合哪次分裂异常？": "第一次",
            "一个XY雄性产生含两条Y的精子，若只有一次不分离，通常在哪一阶段出错？": "减数第二次分裂后期",
            "只发生一次不分离且没有互换，A对a为显性，四个精细胞在某位点依次带A、A、两个a和零个该位点。最可能如何发生？": "携隐性基因a的次级精母细胞分离异常",
            "一枚正常X卵细胞与异常精子形成XXY合子，精子携带了什么？": "X和Y",
            "正常X卵与YY精子形成的合子含哪组性染色体？": "X" + "YY",
            "性染色体仅有一条父源X的合子，排除受精后丢失，母方卵细胞含几条性染色体？": len("X")
            - len("X"),
            "只给出子代为XXY，能否确定是父方异常？": "不能确定" if len(xxy) > 1 else "能够确定",
            "红绿色盲基因位于X非同源区。母亲两条X都带正常基因，父亲色盲，XXY子代一条X带色盲基因。排除突变及受精后异常，最可能的异常配子是什么？": "父方同时带X和Y的精子",
            "一个次级精母细胞发生一次染色体不分离而另一支正常，四个产物中正常者有几个？": sum(
                len(x) == 1 for x in second
            ),
            "已知发生过标记位点与着丝粒之间的互换，四个产物中有两个正常，一个同时带A和a，一个缺此染色体。只发生一次不分离，最可能在哪一阶段？": "减数第二次分裂",
            "双链均标记的一个DNA在无标记环境复制一次，两个子代DNA中有几个仍含标记？": one[1, 0],
            "最初双链均被标记，用无标记原料第一次复制后每个DNA有几条标记链？": sum(next(iter(one))),
            "第一次有丝分裂的两个子细胞中，若起初所有DNA双链均标记，几个子细胞仍带标记？": one[
                1, 0
            ],
            "起始核DNA双链均带标记，在无标记原料中完成第二次复制且无交换时，同一着丝粒相连的两条姐妹染色单体有几条带标记？": two[
                1, 0
            ]
            // sum(one.values()),
            "原来1个双链均标记的DNA无标记复制两轮，含标记的DNA分子占多少？": _fraction(two, (1, 0)),
            "一个有6条染色体的G1期细胞核DNA双链均标记，连续两次在无标记环境中正常有丝分裂。四个孙细胞合计有多少条染色体含标记？": _copy_labels(
                2, 6
            )[1, 0],
            "一个精原细胞先进行一次有丝分裂，两个子细胞都完成减数分裂。总共产生几个精细胞？": 2
            * len(first),
            "核DNA双链原先全标记，在无标记环境内第一次有丝分裂后，每个DNA有几条旧标记链？": sum(
                next(iter(one))
            ),
            "双链全标记的核DNA先用无标记原料复制一次，再用无标记原料复制且无互换，每对姐妹染色单体有几条带旧标记？": two[
                1, 0
            ]
            // sum(one.values()),
            "一个次级精母细胞的每对姐妹染色单体中一条带标记，若全部标记移向同一极，形成几个标记精细胞？": len(
                set([0] * 3)
            ),
            "一个次级精母细胞含3条染色体，每对姐妹中一条带标记，无互换，最多形成几个带标记的精细胞？": max(
                per_secondary
            ),
            "每对姐妹染色单体中一条带标记，无互换，两个次级精母细胞均将各自标记集中到一极，四个精细胞中几个带标记？": 2
            * min(per_secondary),
            "二倍体有3对同源染色体，起始核DNA两链均标记，之后全用无标记原料且无互换。先有丝一次，两支各减数一次，八个精细胞中含标记者的范围是多少？": (
                min(all_cells),
                max(all_cells),
            ),
            "一个杂合细胞复制前只有一个红色标记位点，假设复制后的位点均可分辨，复制后有几个可分辨的红色位点？": sum(
                one.values()
            ),
            "有丝分裂中期两个红点位于姐妹染色单体上，正常后期每一极得到几个红点？": 2 // 2,
            "体细胞复制前有红绿蓝黄四种位点各一个，复制后均可分辨。正常有丝分裂后期每一极应有几个点，颜色如何？": f"{4 * 2 // 2}个，四色各一",
        }
    )


def _recessive_frequency(pop):
    return F(sum(k.count("a") * v for k, v in pop.items()), 2 * sum(pop.values()))


def test_fixed_mendelian_segregation_and_selection():
    pop = {"Aa": 1}
    half = {"AA": 1, "Aa": 1}
    fixed = {"AA": 1, "aa": 1}
    first = _self(pop, 1, "aa")
    second = _self(pop, 2, "aa")
    testcross = _progeny("Aa", "aa")

    def hetero(counts):
        return _fraction(counts, "Aa")

    outcomes = _progeny("Aa", "Aa")
    assert outcomes == Counter(AA=1, Aa=2, aa=1)
    assert _cross_pool(pop) == outcomes
    assert _self(pop, 1) == outcomes
    assert _self(fixed)["Aa"] == 0
    crosses = [(a, b) for a in outcomes for b in outcomes if a <= b]
    assert [(a, b) for a, b in crosses if a != "aa" and b != "aa" and _progeny(a, b)["aa"]] == [
        ("Aa", "Aa")
    ]
    _expect_claims(
        {
            "豌豆自然条件下长期自交，群体中杂合子的比例通常怎样变化？": "下降",
            "同一容器里用两种颜色模拟杂合亲本产生的两类配子，两色数量应是什么比例？": tuple(
                Counter("Aa").values()
            ),
            "甲桶有20个球、乙桶有40个球，内部两色各半，能否模拟杂合子杂交？": "可以"
            if F(10, 20) == F(20, 40)
            else "不能",
            "两桶中隐性标记球都占一半，随机各取一个均为隐性的概率是多少？": _fraction(
                outcomes, "aa"
            ),
            "甲桶两色球为3比1，乙桶为1比1，均以第二色代表隐性。各随机摸一个，同为隐性标记的概率是多少？": _fraction(
                _progeny("AAAa", "Aa"), "aa"
            ),
            "排除互换和突变时，一对同源染色体上的等位基因随何种事件分开？": "减数第一次分裂后期同源染色体分离",
            "正常配子通常得到一对核等位基因中的几个？": len(next(iter(_gametes("Aa")))),
            "A对a完全显性。Aa个体减数分裂正常且无配子选择，配子中携带隐性等位基因a的比例是多少？": F(
                "Aa".count("a"), 2
            ),
            "一个杂合位点与着丝粒之间发生一次互换，姐妹染色单体的标记不同。两种等位基因最后可能在哪个阶段才彻底分到不同细胞？": "减数第二次分裂",
            "一对常染色体等位基因正常分离。Aa与aa杂交，随机受精且无选择，子代为杂合子的理论概率是多少？": hetero(
                testcross
            ),
            "AA与aa杂交，子代杂合比例是多少？": hetero(_progeny("AA", "aa")),
            "一对常染色体等位基因正常分离。Aa与Aa杂交，配子随机结合且无选择，子代中aa占多少？": _fraction(
                outcomes, "aa"
            ),
            "A完全显性，AA与Aa杂交，后代显性比例是多少？": 1
            - _fraction(_progeny("AA", "Aa"), "aa"),
            "只考虑一对常染色体等位基因，不分正反交，三种基因型共可组成几种亲本组合？": len(
                crosses
            ),
            "两个隐性纯合亲本杂交，无突变时后代有多少种基因型？": len(_progeny("aa", "aa")),
            "完全显性、配子机会均等且无致死的模型中，两个显性亲本所生子代出现隐性表型。双亲应是什么组合？": "两者均为杂合子",
            "完全显性时一株显性豌豆自交出现隐性后代，母株最可能是什么？": "杂合子",
            "常染色体上的A对a完全显性。Aa与aa测交，等位基因正常分离，随机受精且无选择。隐性表型占多少？": _fraction(
                testcross, "aa"
            ),
            "显性纯合子与隐性纯合子测交，后代基因型有几种？": len(_progeny("AA", "aa")),
            "仅观察到两个测交子代都是显性，能否严格排除亲本杂合？": "不能"
            if hetero(testcross) ** 2
            else "能",
            "假设一株显性植物是杂合子，每个测交后代独立且显隐性等可能。连续4株后代都显性的概率是多少？": hetero(
                testcross
            )
            ** 4,
            "AA和Aa各占一半，等位基因正常分离。每株自交并贡献等量后代，若无选择，子代中aa占多少？": _fraction(
                _self(half), "aa"
            ),
            "雌雄亲本中AA和Aa均各占一半，正常分离且配子贡献相同。若a为隐性等位基因，它在配子中的频率是多少？": _recessive_frequency(
                half
            ),
            "雌雄亲本中AA和Aa均各占一半，等位基因正常分离，每个亲本的配子贡献相同。随机交配且无选择时，子代中aa占多少？": _fraction(
                _cross_pool(half), "aa"
            ),
            "所有亲本均为Aa且无选择，自交与随机交配的第一代基因型频率是否相同？": "相同"
            if _self(pop) == _cross_pool(pop)
            else "不同",
            "亲本只有两种纯合子且各占一半，自交能产生杂合子吗？": "不能"
            if not _self(fixed)["Aa"]
            else "能",
            "亲本AA与aa各占一半，无选择，雌雄配子贡献相同。等量自交与随机交配所得子代中，杂合子比例分别是多少？": (
                hetero(_self(fixed)),
                hetero(_cross_pool(fixed)),
            ),
            "Aa植株自交，等位基因正常分离，配子随机结合且无选择，杂合子占后代的比例是多少？": hetero(
                outcomes
            ),
            "从Aa开始，按分离定律连续等量自交两代且无选择。第二代中杂合子占多少？": hetero(
                _self(pop, 2)
            ),
            "从Aa开始，按分离定律连续等量自交三代且无选择。第三代纯合子共占多少？": 1
            - hetero(_self(pop, 3)),
            "纯合子自交且无突变，子代中杂合子占多少？": hetero(_self(fixed)),
            "从Aa开始，A对a完全显性。按分离定律等量自交两代且无选择，a的频率是多少？": _recessive_frequency(
                _self(pop, 2)
            ),
            "从Aa开始，按分离定律等量自交两代且无选择，AA植株占多少？": _fraction(
                _self(pop, 2), "AA"
            ),
            "某位点起初全为杂合子，等位基因正常分离。连续等量自交4代且无选择，第四代两种纯合子共占多少？": 1
            - hetero(_self(pop, 4)),
            "Aa按分离定律自交，只淘汰aa子代，其余全部保留。保留者中杂合子占多少？": hetero(first),
            "从Aa开始，每代按分离定律等量自交，淘汰所有aa并保留其余子代。第一代保留者中AA占多少？": _fraction(
                first, "AA"
            ),
            "保留的亲本中AA与Aa为1∶2，按分离定律等量自交。筛选前新形成的合子中aa占多少？": _fraction(
                _self(first), "aa"
            ),
            "从Aa开始，每代按分离定律等量自交，淘汰所有aa并保留其余子代。第二代保留者中Aa占多少？": hetero(
                second
            ),
            "刚淘汰全部aa时，保留群体中aa的比例是多少？": _fraction(first, "aa"),
            "从Aa开始，每代按分离定律等量自交，淘汰所有aa并保留其余子代。第3代保留者中杂合子占多少？": hetero(
                _self(pop, 3, "aa")
            ),
            "从Aa开始，每代按分离定律等量自交并在繁殖前淘汰全部aa，其余均存活。第二代保留者中AA占多少？": _fraction(
                second, "AA"
            ),
            "一对常染色体等位基因中，雌配子携带a的概率为0.2，雄配子为0.4。随机结合得到aa的概率是多少？": _fraction(
                _progeny("AAAAa", "AAAaa"), "aa"
            ),
            "雌配子中A占70%，只有两种等位基因，另一种占多少？": 1 - F(7, 10),
            "雌雄配子中A分别占60%和50%，随机结合的AA占多少？": _fraction(
                _progeny("AAAaa", "Aa"), "AA"
            ),
            "雌配子全带A，雄配子全带a，后代中杂合子比例是多少？": hetero(_progeny("A", "a")),
            "雌配子中A占80%，雄配子中A占40%，其余均为a，随机受精且无致死。杂合子所占比例是多少？": hetero(
                _progeny("AAAAa", "AAaaa")
            ),
            "非同源染色体在同源染色体分离时自由组合，发生在哪个时期？": "减数第一次分裂后期",
            "两对基因独立遗传，每对各有两种等可能的配子标记，合计有几种配子类型？": len(
                _gametes("Aa", "Bb")
            ),
            "AaBb个体的两对基因位于不同对同源染色体上，正常减数分裂且无选择。许多配子中同时携带A和b的理论比例是多少？": F(
                1, len(_gametes("Aa", "Bb"))
            ),
        }
    )


def _ratio(*parts):
    from math import gcd

    scale = gcd(*parts)
    return tuple(x // scale for x in parts)


def _phenotypes(children):
    return Counter(("A" in gt, "B" in gt) for gt in children)


def _present(gt):
    return "A" in gt and "B" in gt


def _reduced_parent(target):
    matches = []
    for a, b in product(("AA", "Aa", "aa"), ("BB", "Bb", "bb")):
        counts = _phenotypes(_both_loci(right=a + b))
        if _ratio(*(counts[x] for x in product((True, False), repeat=2))) == target:
            matches.append(a + b)
    (found,) = matches
    return found


def test_fixed_independent_loci_and_epistasis():
    same = list(_both_loci())
    test = list(_both_loci(right="aabb"))
    total = len(same)
    both, only_a, only_b, neither = (_phenotypes(same)[k] for k in product((True, False), repeat=2))
    tb, ta, tb_only, tn = (_phenotypes(test)[k] for k in product((True, False), repeat=2))
    pure = {gt for gt in same if gt[0] == gt[1] and gt[2] == gt[3]}
    purple = list(filter(_present, same))
    white = [gt for gt in same if gt not in purple]
    stable = sum(all(not _present(child) for child in _both_loci(gt, gt)) for gt in white)
    tri = [gt + c for gt, c in product(same, _progeny("Cc", "Cc").elements())]
    split = list(_both_loci(right="Aabb"))
    target = (3, 1, 3, 1)
    x, y, z, w = target
    assert _reduced_parent(target) == "aaBb"
    assert both + only_a + only_b + neither == total == 16
    assert len(pure) == 4
    _expect_claims(
        {
            "两对基因独立遗传，各自完全显性且无互作。AaBb自交，随机受精且无选择，子代两性状均表现隐性的概率是多少？": F(
                neither, total
            ),
            "AaBb两位点独立遗传，自交产生几种基因型？": len(set(same)),
            "AaBb与aabb测交，两位点独立遗传，配子随机结合且无选择。子代为双杂合子的概率是多少？": F(
                test.count("AaBb"), len(test)
            ),
            "两对基因独立遗传，各自完全显性且无互作。AaBb自交，随机受精且无选择，子代两性状均表现显性的概率是多少？": F(
                both, total
            ),
            "三个杂合位点独立遗传，AaBbCc个体自交。随机受精且无选择时，子代三个基因座均为杂合的概率是多少？": F(
                tri.count("AaBbCc"), len(tri)
            ),
            "AaBBCc的三对基因独立分配，个体理论上可产生几种配子？": len(_gametes("Aa", "BB", "Cc")),
            "AaBb与Aabb杂交，两位点独立遗传、各自完全显性且无互作。随机受精且无选择，第一性状显性而第二性状隐性的子代占多少？": F(
                _phenotypes(split)[True, False], len(split)
            ),
            "子代按双显、甲显乙隐、甲隐乙显、双隐排序为3比1比3比1。甲性状的显性与隐性比为多少？": _ratio(
                x + y, z + w
            ),
            "按双显、甲显乙隐、甲隐乙显、双隐排序为3比1比3比1，乙性状的显隐比为多少？": _ratio(
                x + z, y + w
            ),
            "完全显性且无致死，单性状子代理论显隐比为3比1，亲本该位点有几方杂合？": "两方",
            "完全显性且无选择，子代理论显隐比为1比1，已知一方杂合，另一方是什么？": "隐性纯合",
            "AaBb与aabb测交，两位点独立且均完全显性，四类表型理论上是否等量？": "等量"
            if len(set(_phenotypes(test).values())) == 1
            else "不等量",
            "两对基因独立且完全显性，无致死。按双显、仅A显、仅B显、双隐排序为3比1比3比1，一方为AaBb，另一方是什么？": "A位点隐性纯合、B位点杂合",
            "AaBb自交，两位点独立遗传，随机受精且无选择。同时含A和B显色，其余无色。有色后代占多少？": F(
                both, total
            ),
            "AaBb自交，两位点独立遗传，随机受精且无选择。含A或B即有色，仅aabb无色。无色子代占多少？": F(
                neither, total
            ),
            "双杂合子自交的两类单显性表型合并，原9比3比3比1变为哪种三类比？": _ratio(
                both, only_a + only_b, neither
            ),
            "两位点独立遗传，含A的个体都开紫花，无A但含B的开红花，aabb开白花。AaBb自交，随机受精且无选择，子代中紫花占多少？": F(
                both + only_a, total
            ),
            "两对基因独立遗传，须同时含A和B才有色，其余均为白花。AaBb自交，随机受精且无选择，白花比例是多少？": F(
                len(white), total
            ),
            "两位点独立且显性等位基因按拷贝数等效累加，AaBb自交最多有几档拷贝数？": len(
                {gt.count("A") + gt.count("B") for gt in same}
            ),
            "AaBb自交，两基因独立。无A时一律白色，有A有B为紫色，有A无B为红色。紫、红、白理论比是多少？": _ratio(
                both, only_a, only_b + neither
            ),
            "双杂合子AaBb与aabb测交，两位点独立遗传，各类配子受精机会相同，子代均存活。双杂合子占子代的比例是多少？": F(
                test.count("AaBb"), len(test)
            ),
            "两位点独立遗传，AaBb与aabb测交，随机受精且无选择。仅同时含A与B可显色，显色子代占多少？": F(
                tb, len(test)
            ),
            "AaBb与aabb测交，两位点独立遗传，随机受精且无选择。含任一显性基因即可显色，显色子代占多少？": F(
                len(test) - tn, len(test)
            ),
            "两位点独立遗传，各自完全显性且无互作。AaBb与aabb测交，随机受精且无选择，仅一项显性的两类子代合计占多少？": F(
                ta + tb_only, len(test)
            ),
            "独立遗传的AaBb与aabb杂交，双隐性子代占多少？": F(tn, len(test)),
            "两对基因独立，含A一律为白色，无A但含B为黄色，其余为绿色。AaBb与aabb测交，白、黄、绿的比例是多少？": _ratio(
                tb + ta, tb_only, tn
            ),
            "独立遗传的AaBb自交，A和B同时存在才有色。选出白花后，在16个等可能组合中分母应有几份？": len(
                white
            ),
            "两对基因独立，双杂合子自交，白花为缺A或缺B者。白花中有几种双位点纯合基因型？": len(
                pure.intersection(white)
            ),
            "AaBb自交，两位点独立遗传，随机受精且无选择。一个指定的双纯合基因型占全部子代的多少？": F(
                same.count("AAbb"), total
            ),
            "只有A与B同时存在才有色，Aabb自交，后代能否出现有色花？": "不能"
            if not any(_present(gt) for gt in _both_loci("Aabb", "Aabb"))
            else "能",
            "AaBb自交，两位点独立遗传，随机受精且无选择。仅同时含A和B的子代有色。在有色子代中，双纯合子占多少？": F(
                len(pure.intersection(purple)), len(purple)
            ),
            "只有A和B同时存在才有色。AaBb自交时两位点独立遗传且各种配子和合子的存活率相同。从白花子代中，随机抽一株再自交，后代仍全为白花的概率是多少？": F(
                stable, len(white)
            ),
            "AaBbCc自交，三个位点独立遗传，随机受精且无选择。子代须同时含A、B和C才有色，有色子代占多少？": F(
                sum(_present(gt) and "C" in gt for gt in tri), len(tri)
            ),
            "三对独立杂合基因的个体理论上产生多少种配子？": len(_gametes("Aa", "Bb", "Cc")),
            "通路两步依次需要显性基因A和B，两位点独立遗传。AaBb自交，随机受精且无选择，通路完整的子代占多少？": F(
                len(purple), total
            ),
            "AaBbCc自交，三个位点独立遗传，配子随机结合且无选择。子代为aabbcc的概率是多少？": F(
                tri.count("aabbcc"), len(tri)
            ),
            "A控制无色底物变黄，B控制黄色中间体变紫，显性基因存在即有相应酶。AaBb自交，两位点独立遗传，随机受精且无选择，黄色子代占多少？": F(
                only_a, total
            ),
        }
    )


def test_fixed_viability_before_and_after_fertilization():
    z = _progeny("Aa", "Aa")
    survived = _self({"Aa": 1}, discard="AA")
    both = list(_both_loci())
    viable = [gt for gt in both if "AA" not in gt and "BB" not in gt]
    second = _cross_pool(survived)
    equal = {"Aa": 1, "aa": 1}
    excluded = _cross_pool(equal)
    del excluded["AA"]
    pollen = "AAa"
    assert _progeny("Aa", "A") == Counter(AA=1, Aa=1)
    assert _progeny("aa", "A") == Counter(Aa=2)
    assert _progeny("aa", "Aa") == _progeny("Aa", "aa")
    assert _fraction(_progeny("aa", pollen), "Aa") == F(2, 3)
    assert _fraction(_progeny("Aa", "aa"), "Aa") == F(1, 2)
    _expect_claims(
        {
            "Aa自交，雌雄配子中A和a均等量且随机结合。若AA合子随后致死，受精时AA占全部合子多少？": _fraction(
                z, "AA"
            ),
            "Aa自交，雌雄配子中A和a均等量且随机结合。只有AA合子致死，全部合子中存活的比例是多少？": F(
                sum(survived.values()), sum(z.values())
            ),
            "Aa自交，雌雄配子中A和a均等量且随机结合。只有AA合子致死，存活子代中Aa占多少？": _fraction(
                survived, "Aa"
            ),
            "Aa自交，雌雄配子中A和a均等量且随机结合。只有aa合子致死，存活子代中AA占多少？": _fraction(
                _self({"Aa": 1}, discard="aa"), "AA"
            ),
            "两独立位点分别有四分之一合子因对应纯合而致死，存活需同时避开两种致死，存活率是多少？": F(
                len(viable), len(both)
            ),
            "AaBb自交，两位点独立遗传，配子等量且随机结合。含AA或BB的合子死亡，其余均存活。存活个体中双杂合子占多少？": F(
                viable.count("AaBb"), len(viable)
            ),
            "存活亲本中Aa占三分之二、aa占三分之一。等位基因正常分离且各个体等量产生配子，A在配子中占多少？": 1
            - _recessive_frequency(survived),
            "雌雄配子中A均占三分之一，随机结合所得AA合子占多少？": _fraction(second, "AA"),
            "在只有A和a两种等位基因的位点，雌雄配子中A均占三分之一，随机结合所得Aa合子占多少？": _fraction(
                second, "Aa"
            ),
            "随机结合的合子中AA占九分之一，只有AA致死，存活率是多少？": 1 - _fraction(second, "AA"),
            "AA致死时，存活Aa与aa各半，每个个体的配子贡献相同，配子中A的频率是多少？": 1
            - _recessive_frequency(equal),
            "Aa与aa存活亲本各半，雌雄组成相同、配子贡献相同且随机交配，下一代只有AA致死。存活子代中Aa占多少？": _fraction(
                excluded, "Aa"
            ),
            "Aa植株中A花粉全可育，a花粉半数败育，两类花粉原为等量。可育花粉中a占多少？": F(
                pollen.count("a"), len(pollen)
            ),
            "Aa植株仅雄配子出现败育，形成卵细胞时等位基因正常分离且无选择。卵细胞中携带a的占多少？": _recessive_frequency(
                {"Aa": 1}
            ),
            "Aa自交时，雌配子中a占一半，可育雄配子中a占三分之一。可育配子随机结合，aa占合子总数的多少？": _fraction(
                _progeny("Aa", pollen), "aa"
            ),
            "Aa父本的可育花粉中A占三分之二，各可育花粉受精机会均等。与aa母本杂交，杂合子在合子中占多少？": _fraction(
                _progeny("aa", pollen), "Aa"
            ),
            "Aa母本产生等量的两类雌配子，aa父本产生足量可育花粉。随机受精且无选择，aa子代占多少？": _fraction(
                _progeny("Aa", "aa"), "aa"
            ),
            "Aa植株仅a花粉全部败育，雌配子正常。若无合子致死，其自交后子代的基因型比例怎样？": "显性纯合与杂合各半",
            "若AA合子致死，各类配子均可正常受精，Aa与aa正反交能否产生AA合子？": "不能"
            if "AA" not in _progeny("aa", "Aa")
            else "能",
            "只有a花粉全部败育，aa母本与Aa父本杂交，子代是什么类型？": "全为杂合子",
            "常染色体模型下，Aa与aa杂交，Aa作母本时杂合子占一半，作父本时杂合子占三分之二。无合子致死，最符合哪种情况？": "杂合父本中a花粉可育率为A的一半",
            "一个常染色体位点在群体中有三个等位基因，正常二倍体个体在该位点最多有几种不同等位基因？": max(
                len(set(gt)) for gt in _progeny("ABO", "ABO")
            ),
            "群体中某位点有3种等位基因，有几种纯合基因型？": sum(
                len(set(gt)) == 1 for gt in _progeny("ABO", "ABO")
            ),
            "群体中某位点有3种等位基因，不分亲本来源共有几种二倍体基因型？": len(
                _progeny("ABO", "ABO")
            ),
            "常规ABO模型下，O型个体产生的配子在该位点有几种？": len(_gametes("OO")),
            "常规ABO模型下，AB型与O型亲本的孩子能出现几种血型？": len(_progeny("AB", "OO")),
            "群体中某常染色体基因座有4种等位基因，所有组合都可存活。不计亲本来源，杂合基因型有多少种？": len(
                list(combinations("ABCD", 2))
            ),
        }
    )


def _pedigree_models(mother, father, daughter, child):
    """Retain a model iff at least one possible nuclear family fits."""
    genotypes = ("AA", "Aa", "aa")
    viable = set()
    for model in ("AR", "AD", "XR", "XD", "Y"):

        def affected(gt):
            return "a" in gt if model in ("AD", "XD") else ("a" in gt and "A" not in gt)

        if model == "Y":
            if not mother and child == (father and not daughter):
                viable.add(model)
            continue
        linked = model.startswith("X")
        for m, p in product(genotypes, ("AY", "aY") if linked else genotypes):
            if affected(m) != mother or affected(p) != father:
                continue
            for egg, sperm in product(m, p):
                if linked and (sperm == "Y") == daughter:
                    continue
                if affected(egg + sperm) == child:
                    viable.add(model)
    return viable


def _x_recessive(maternal, paternal, sex=None, carrier=False):
    # "-" is a paternal Y. Both parents use 0 for normal, 1 for recessive.
    pairs = list(product(maternal, (paternal, "-")))
    if sex:
        pairs = [p for p in pairs if (p[1] == "-") == (sex == "son")]
    matches = sum(
        egg != sperm and sperm != "-" if carrier else egg == "1" and sperm in ("1", "-")
        for egg, sperm in pairs
    )
    return F(matches, len(pairs))


def test_fixed_sex_linkage_and_pedigree_elimination():
    fly = _x_recessive
    sex_of_white = [
        egg == "W" for egg, sperm in product(("ZB", "W"), ("Zb", "Zb")) if "B" not in egg + sperm
    ]
    assert len(sex_of_white) == 2 and all(sex_of_white)
    assert _crossover("Ab", "aB", 1) == {"AB", "ab"}
    assert _pedigree_models(False, False, True, True) == {"AR"}
    assert _pedigree_models(True, True, True, False) == {"AD"}
    assert _pedigree_models(False, False, False, True) == {"AR", "XR"}
    assert "XD" not in _pedigree_models(False, True, True, False)
    assert "XR" in _pedigree_models(False, False, False, True)
    assert fly("00", "1", "daughter") == 0 and fly("11", "0", "son") == 1
    assert fly("11", "0", "daughter", carrier=True) == 1
    sibs = _progeny("Aa", "Aa")
    healthy = _self({"Aa": 1}, discard="aa")
    conditional = _fraction(healthy, "Aa")
    _expect_claims(
        {
            "羊的有角性状由常染色体上的一对等位基因控制。AA两性均有角，aa均无角，Aa仅雄性有角。两只Aa羊交配，等位基因正常分离，随机受精，基因型与性别独立且子代均存活。在雄性后代中有角者占多少？": 1
            - _fraction(sibs, "aa"),
            "某双杂合子的两条同源染色体分别带AB和ab，测得总重组率20%，两种重组配子等量。每种占多少？": F(
                20, 100
            )
            / len(_crossover("AB", "ab", 1)),
            "两位点完全连锁且无互换时，双杂合个体按这两个位点分型产生几种配子？": len(
                set(_haploid_products("AB", "ab"))
            ),
            "总重组率20%，两类亲本型配子合占多少？": 1 - F(20, 100),
            "总重组率20%且两类亲本型机会相同，每种亲本型占多少？": (1 - F(20, 100)) / 2,
            "各类子代存活机会相同，重组型子代共40只，测交后代总数200只，估算重组率是多少？": F(
                40, 200
            ),
            "大写表示显性。亲本组合为Ab和aB，总重组率10%，两类重组配子等量。同时含A和B的配子占多少？": F(
                10, 100
            )
            / len(_crossover("Ab", "aB", 1)),
            "果蝇眼色基因仅在X染色体上，雄蝇的眼色等位基因来自哪一方？": "母方",
            "伴X白眼隐性，纯合红眼雌蝇与白眼雄蝇交配，雌性后代是什么表型？": "红眼",
            "伴X白眼隐性，白眼雌蝇与红眼雄蝇交配，雄性后代是什么表型？": "白眼",
            "果蝇白眼为伴X隐性性状。杂合红眼雌蝇与红眼雄蝇交配，等位基因正常分离且各类子代均存活。雄性后代中白眼所占比例是多少？": fly(
                "01", "0", "son"
            ),
            "伴X白眼隐性，杂合红眼雌蝇与红眼雄蝇交配，雌性中白眼比例是多少？": fly(
                "01", "0", "daughter"
            ),
            "果蝇白眼为伴X隐性性状。杂合红眼雌蝇与白眼雄蝇交配，等位基因正常分离且各类子代均存活。雌性后代中白眼所占比例是多少？": fly(
                "01", "1", "daughter"
            ),
            "果蝇白眼为伴X隐性性状。杂合红眼雌蝇与红眼雄蝇交配，等位基因正常分离，雌雄等可能且各类子代存活率相同。随机取一个后代，是白眼雄蝇的概率是多少？": fly(
                "01", "0"
            ),
            "XY型动物中，隐性雌性与显性雄性交配，若性状为完全显性的伴X非同源区遗传，哪类子代全为显性？": "女儿",
            "隐性雌性与伴X非同源区显性雄性交配，所有儿子表现什么性状？": "隐性",
            "父方在X、Y同源区中只有Y携带显性基因，母方为隐性纯合。显性基因无互换时传给谁？": "儿子",
            "常染色体显性纯合与隐性纯合交配，完全显性时后代有几类表型？": len(_progeny("AA", "aa")),
            "父方在X、Y同源区都带显性基因，隐性纯合母方与之交配，后代显性比例是多少？": _sex_risk(
                ("Xa", "Xa"), ("XA", "YA"), lambda m, p: "A" in m + p
            ),
            "只比较常染色体完全显性和伴X非同源区完全显性两种模型，无从性效应及选择。隐性雌性与显性雄性交配，大量后代中雌性全为显性、雄性全为隐性。更支持什么假说？": "伴X非同源区遗传",
            "假定完全外显且无新突变，伴X隐性患病女性的父亲必有哪种表型？": "患病",
            "伴X显性且完全外显时，患病父亲的女儿中患病者占多少？": "全部",
            "伴X隐性且完全外显时，患病母亲的儿子按正常遗传是否都患病？": "是",
            "典型伴Y性状在正常传递时由父亲传给哪类子代？": "儿子",
            "仅因患者多为男性，能否确定遗传方式是伴Y？": "不能",
            "在人类通常的XY性别决定模型中，儿子的X来自哪一方？": "母亲",
            "无突变且完全外显。女性患者与表型正常男性的所有儿子均患病，所有女儿均为表型正常的携带者。哪种单基因模型符合这一结果？": "伴X隐性",
            "鸡的性别决定为ZW型，正常情况下哪一方能产生含W的配子？": "雌鸡",
            "ZW型鸟类中，雄性正常体细胞的性染色体组成是什么？": "ZZ",
            "伴Z非同源区性状中，雌性后代的Z来自哪一方？": "父方",
            "伴Z隐性纯合雄鸟与显性雌鸟交配，雄性子代通常表现什么性状？": "显性",
            "伴Z隐性纯合雄鸟与显性雌鸟交配，雌性子代通常表现什么性状？": "隐性",
            "在ZW型性别决定的鸟类中，雌鸟产生的两类卵细胞等量，雄鸟只提供带Z的精子。随机受精且子代均存活，雌性后代的概率是多少？": _sex_risk(
                ("Z", "W"), ("Z", "Z"), lambda m, p: m == "W"
            ),
            "某羽色由Z非同源区基因控制，黑色完全显性，白色隐性。白羽雄鸟与黑羽雌鸟交配，无突变。后代中白羽者的性别如何？": "均为雌性",
            "某完全显性基因位于X、Y同源区段且无互换，父方只有Y上带显性基因，母方隐性纯合。显性基因传给哪类后代？": "全部儿子",
            "X、Y同源区段的一个常见基因座，在正常XY雄性中有几个等位基因拷贝？": len("XY"),
            "不计互换，父方X上带显性而Y上带隐性，母方隐性纯合，女儿表现什么？": "显性",
            "不计互换，父方X上带显性而Y上带隐性，母方隐性纯合，儿子表现什么？": "隐性",
            "无互换时，XY雄性的Y上等位基因正常传给儿子还是女儿？": "儿子",
            "在X、Y同源区段的一个基因座上，XY雄性个体是否可能为杂合子？": "可能",
            "某基因在X、Y同源区段，假设无互换。父亲X上为a、Y上为A，母亲杂合。A对a完全显性，男女等可能且子代均存活。随机一个子代表现隐性的概率是多少？": _sex_risk(
                ("XA", "Xa"), ("Xa", "YA"), lambda m, p: "A" not in m + p
            ),
            "在完全外显且无新突变的单基因病模型中，正常双亲生有患病女儿。哪种遗传方式能解释该家系？": "常染色体隐性",
            "完全外显且无新突变时，出现女性患者能否排除典型伴Y遗传？": "能",
            "完全外显且无新突变，患病父亲有正常女儿，能否排除伴X显性遗传？": "能",
            "假定完全外显且无新突变，一对患同一常染色体单基因病的夫妻生下正常子女，该病是显性还是隐性？": "显性",
            "患病儿子与正常母亲并存，无突变且完全外显，能否排除伴X隐性遗传？": "不能",
            "一对表型正常的夫妻生有一个患病儿子，无突变且完全外显，能否只凭此确定为常染色体隐性病？": "不能",
            "某完全外显的单基因病无新突变。患病双亲有一个正常女儿。仅考虑常染色体或性染色体非同源区段，哪种方式可行？": "常染色体显性",
            "完全外显的常染色体隐性病，正常夫妇已有患病孩子且无新突变。他们另一个表型正常孩子是携带者的概率是多少？": conditional,
            "两位杂合亲本生育，常染色体隐性病完全外显。未给出子代表型，杂合子概率是多少？": _fraction(
                sibs, "Aa"
            ),
            "完全外显的常染色体隐性病中，两位杂合亲本的未患病子代中，显性纯合子与杂合子的比例是多少？": _ratio(
                healthy["AA"], healthy["Aa"]
            ),
            "完全外显的常染色体隐性病患者与显性纯合者婚配，无突变时子代中杂合子占多少？": "全部"
            if set(_progeny("aa", "AA")) == {"Aa"}
            else "一半",
            "常染色体隐性病的两位携带者已有一患儿，再生一胎患病的理论概率是多少？": _fraction(
                sibs, "aa"
            ),
            "双亲均为杂合子，完全外显的常染色体隐性病中，已知子代未患病应从分母中去掉哪一类？": "隐性纯合子",
            "某常染色体隐性病完全外显。某表型正常青年的双亲均为携带者。青年与确定的携带者婚配，无突变且随机受精，生育患儿的概率是多少？": conditional
            * _fraction(sibs, "aa"),
            "某伴X隐性病的基因位于X染色体非同源区，完全外显。母亲杂合、父亲正常，无新突变。已知所生孩子是男孩，患病的概率是多少？": fly(
                "01", "0", "son"
            ),
            "某伴X隐性病的基因位于X染色体非同源区，完全外显。母亲杂合、父亲正常，无新突变且男女等可能。随机看一胎，孩子是患病男孩的概率是多少？": fly(
                "01", "0"
            ),
            "某伴X隐性病的基因位于X染色体非同源区，完全外显。母亲杂合、父亲正常，无新突变。已知孩子是女孩，患病的概率是多少？": fly(
                "01", "0", "daughter"
            ),
            "无性别差异的常染色体病患病概率为1/4，男女等可能，一胎为患病女孩的概率是多少？": _fraction(
                sibs, "aa"
            )
            / 2,
            "无性别差异的常染色体病患病概率为1/4，已知是女孩时患病的概率是多少？": _fraction(
                sibs, "aa"
            ),
            "伴X隐性病完全外显，母亲患病、父亲正常，无突变且男女等可能。一胎为正常女孩的概率是多少？": (
                1 - fly("11", "0", "daughter")
            )
            / 2,
            "某常染色体位点仅有两种等位基因，分别显示长带或短带，检测无漏带。长短带同时出现的个体是哪一类？": "杂合子",
            "检测无误，父方在某常染色体位点只有长带、母方只有短带，等位基因各有特异条带。子代有几种带型？": len(
                _progeny("LL", "ss")
            ),
            "在等位基因各有特异条带且无漏检的模型中，杂合子能否只显示一条带？": "不能",
            "男性X非同源区段位点只有一条特异带，能否直接判为该位点的纯合子？": "不能",
            "某常染色体单基因病完全外显，检测证实双带者为杂合子且正常，致病等位基因表现为显性还是隐性？": "隐性",
            "双亲在同一常染色体位点均有长短两条等位基因特异带。两种带均能可靠检出，等位基因正常分离且随机受精。子代仅有短带的概率是多少？": _fraction(
                _progeny("Ls", "Ls"), "ss"
            ),
            "双亲均正常且都有某常染色体位点的长、短两条等位基因特异带，患该单基因病的孩子仅有短带。完全外显且无突变，哪项符合结果？": "短带等位基因为隐性致病基因",
        }
    )


def _outcomes(a, b):
    return Counter((x == 0, y == 0) for x, y in product(range(a), range(b)))


def test_fixed_two_conditions_and_population_frequencies():
    patients = _progeny("Aa", "Aa")
    family = _self({"Aa": 1}, discard="aa")
    autosomal = _fraction(patients, "aa")
    carrier = _fraction(family, "Aa")
    sons = _x_recessive("01", "0", "son")

    def pool(n, d):
        side = "A" * (d - n) + "a" * n
        return _progeny(side, side)

    def nonpatient(d):
        counts = _equilibrium(d)
        del counts["aa"]
        return _fraction(counts, "Aa")

    def inferred_rate(affected):
        # Invert q² by checking integer numerator and denominator separately.
        q = F(isqrt(affected.numerator), isqrt(affected.denominator))
        assert q * q == affected
        return q

    _expect_claims(
        {
            "甲、乙两病患病事件独立，患病概率分别为1/4和1/2。两病皆患的概率是多少？": _fraction(
                _outcomes(4, 2), (True, True)
            ),
            "两病独立，患病概率各为1/4，两病均不患的概率是多少？": _fraction(
                _outcomes(4, 4), (False, False)
            ),
            "两病独立，甲病患病概率1/2，乙病为1/3。既患甲又患乙的概率是多少？": _fraction(
                _outcomes(2, 3), (True, True)
            ),
            "两病独立，甲病患病概率1/3，乙病为1/4。子代已患乙，患甲概率是多少？": F(
                _outcomes(3, 4)[True, True], sum(n for (a, b), n in _outcomes(3, 4).items() if b)
            ),
            "两病独立，甲病患病概率1/4，乙病为1/3。两病均不患的概率是多少？": _fraction(
                _outcomes(4, 3), (False, False)
            ),
            "两病独立，甲病与乙病患病概率均为1/4。只患一种病的概率是多少？": F(
                sum(n for (a, b), n in _outcomes(4, 4).items() if a != b), 16
            ),
            "两病独立，甲病与乙病患病概率均为1/2。至少患一种病的概率是多少？": 1
            - _fraction(_outcomes(2, 2), (False, False)),
            "两病独立，甲病患病概率1/2，乙病为1/4。只患甲病的概率是多少？": _fraction(
                _outcomes(2, 4), (True, False)
            ),
            "两病独立，甲病患病概率1/2，乙病为1/4。只患乙病的概率是多少？": _fraction(
                _outcomes(2, 4), (False, True)
            ),
            "两病均不患的概率为3/8，至少患一种病的概率是多少？": 1 - F(3, 8),
            "甲病患病概率1/3，乙病为1/2，同时患病的概率为1/6。只患一种病的概率是多少？": (
                F(1, 3) - F(1, 6)
            )
            + (F(1, 2) - F(1, 6)),
            "甲病为常染色体隐性病，双亲均杂合。乙病为伴X隐性病，母亲杂合、父亲正常。两病独立、完全外显且无新突变。已知孩子是男孩，两病皆患的概率是多少？": autosomal
            * sons,
            "某常染色体隐性病完全外显，双亲均为杂合携带者。正常分离，随机受精，无新突变，患病与性别独立。已知子代是男孩，患该病的概率是多少？": autosomal,
            "某伴X隐性病的基因位于X染色体非同源区，完全外显，母亲杂合、父亲正常，无新突变。女儿中杂合携带者占多少？": _x_recessive(
                "01", "0", "daughter", carrier=True
            ),
            "男孩中某常染色体病患病概率为1/4，某伴X病患病概率为1/2，两病相互独立。已知孩子是男孩，只患前一病的概率是多少？": autosomal
            * (1 - sons),
            "男孩中只患一种病的概率为1/2，男女等可能，一胎为只患一种病男孩的概率是多少？": F(1, 2)
            / 2,
            "两病均完全外显且无突变。双亲均为常染色体隐性病携带者，母亲还是另一种独立的伴X隐性病的杂合携带者，父亲在该位点正常。已知女儿两病均不患，她在两位点都杂合的概率是多少？": carrier
            * _x_recessive("01", "0", "daughter", carrier=True),
            "某大种群符合遗传平衡，完全外显的常染色体隐性病发病率为1%。致病等位基因频率为多少？": inferred_rate(
                F(1, 100)
            ),
            "一个平衡种群中某常染色体基因座的两种等位基因频率为0.8和0.2，杂合子频率是多少？": _fraction(
                pool(2, 10), "Aa"
            ),
            "平衡种群中，某常染色体隐性等位基因频率为0.3，隐性纯合子频率是多少？": _fraction(
                pool(3, 10), "aa"
            ),
            "两个等位基因频率之和为1，其中一种为0.4。另一种频率是多少？": 1 - F(4, 10),
            "平衡种群中某完全外显的常染色体隐性性状占4%，该位点杂合子占整个种群的多少？": _fraction(
                _equilibrium(inferred_rate(F(4, 100)).denominator), "Aa"
            ),
            "某完全外显的常染色体隐性病位点处于哈代–温伯格平衡，致病等位基因频率为1/5。未患病者中杂合携带者占多少？": nonpatient(
                5
            ),
            "某常染色体隐性病完全外显，人群中患者占4%，未患病者占多少？": 1 - F(4, 100),
            "某完全外显的常染色体隐性病位点处于哈代–温伯格平衡，致病等位基因频率为1/3。未患病者中携带者占多少？": nonpatient(
                3
            ),
            "某完全外显的常染色体隐性病位点处于哈代–温伯格平衡，致病等位基因频率为1/9。未患病者中携带者占多少？": nonpatient(
                9
            ),
            "某完全外显的常染色体隐性病位点处于哈代–温伯格平衡，人群患病比例为1/100。随机抽取一名未患病者，是携带者的概率是多少？": nonpatient(
                inferred_rate(F(1, 100)).denominator
            ),
            "某常染色体隐性病完全外显。甲未患病且其双亲均为杂合子，无亲缘关系的未患病乙携带概率为1/5。随机受精且无突变，两人的一胎患病概率是多少？": carrier
            * F(1, 5)
            * autosomal,
            "完全外显的常染色体隐性病，双亲均杂合，未患病子女传出致病基因的平均概率是多少？": _recessive_frequency(
                family
            ),
            "两位无亲缘关系的未患病者是否携带致病基因相互独立，携带同一常染色体隐性病基因的概率分别为1/2和1/3，两人都携带的概率是多少？": F(
                1, 2
            )
            * F(1, 3),
            "某常染色体隐性病完全外显，双亲均为杂合携带者。等位基因正常分离，随机受精且无新突变，子代患病概率是多少？": autosomal,
            "推算常染色体隐性病，一方经检测已确认为杂合子，该方携带概率取多少？": 1,
            "某常染色体隐性病完全外显。一方未患病且其双亲均为携带者。另一方从无亲缘关系的未患病者中随机选取，其所在总人群该位点符合哈代–温伯格平衡，患病比例为1/81。无新突变时，生育一个孩子患病的概率是多少？": carrier
            * nonpatient(inferred_rate(F(1, 81)).denominator)
            * autosomal,
            "某完全外显的伴X隐性病处于遗传平衡，男女X染色体上的致病等位基因频率相同。男性中患病者占1/10，女性中患病者占多少？": _fraction(
                _equilibrium(10), "aa"
            ),
            "男性在X非同源区段的某一正常单拷贝位点通常有几份基因？": "XY".count("X"),
            "伴X隐性病完全外显，男性X上的致病基因频率为0.2，男性发病率是多少？": _x_recessive(
                "00001", "0", "son"
            ),
            "某伴X隐性病位点处于遗传平衡，男女X染色体上的致病等位基因频率均为1/5。杂合携带者占全体女性的多少？": _fraction(
                _equilibrium(5), "Aa"
            ),
            "某完全外显的伴X隐性病处于遗传平衡，男女X染色体上致病等位基因频率均为1/5。未患病女性中携带者占多少？": nonpatient(
                5
            ),
            "某完全外显的伴X隐性病处于遗传平衡，男女X染色体上致病等位基因频率相同。女性中患病者占1/400，男性中患病者占多少？": inferred_rate(
                F(1, 400)
            ),
        }
    )


def test_fixed_bases_and_semiconservative_replication():
    def bonds(pairs, gc):
        return sum([3] * gc + [2] * (pairs - gc))

    def number(n):
        return sum(_copy_labels(n).values())

    def heavy(n):
        return sum(sum(pair) * n_molecules for pair, n_molecules in _copy_labels(n).items())

    for cycle in range(1, 12):
        dna = _copy_labels(cycle)
        assert heavy(cycle) == 2
        assert dna[1, 1] == 0 and dna[1, 0] == 2
        assert number(cycle) == 2**cycle
    assert _copy_labels(1) == {(1, 0): 2}
    assert _copy_labels(2) == {(1, 0): 2, (0, 0): 2}
    (cycle,) = [i for i in range(2, 12) if _copy_labels(i)[0, 0] == 7 * _copy_labels(i)[1, 0]]
    (gc,) = [i for i in range(201) if bonds(200, i) == 480]
    _expect_claims(
        {
            "赫尔希和蔡斯的两组标记中，用于追踪DNA的是哪一种？": "磷32",
            "赫尔希和蔡斯的经典结果图中，带有大量细菌的沉淀主要富集哪组标记？": "磷32组",
            "一张经典噬菌体示踪结果图中，甲组放射性主要在上清液，乙组主要在沉淀。若只考虑磷32和硫35两种分组，哪项对应正确？": "甲为硫35组，乙为磷32组",
            "经典噬菌体示踪资料中，部分蛋白质外壳仍附着在沉入管底的细胞上，哪一项会偏高？": "沉淀中的硫35信号",
            "标准DNA双螺旋两条链的方向关系是什么？": "反向平行",
            "DNA中一个G与一个C正常配对形成几个氢键？": bonds(1, 1),
            "DNA中一个A与一个T正常配对形成几个氢键？": bonds(1, 0),
            "线性DNA的一条链若有游离的末端磷酸基团，按教材结构图通常标在哪一端？": "5′端",
            "某线性双链DNA片段具有10个碱基对，其中4对为G与C。该片段互补碱基间共有多少个氢键？": bonds(
                10, 4
            ),
            "一条DNA链上嘌呤与嘧啶之比为3比2，互补链上嘌呤与嘧啶之比是多少？": _ratio(2, 3),
            "标准双链DNA分子中，嘌呤与嘧啶总数之比是多少？": _ratio(12, 12),
            "双链DNA中一条链的A与T之和占40%，另一条链的A与T之和占多少？": F(40, 100),
            "若一条DNA链中G占30%，互补链中C占多少？": F(30, 100),
            "一个完整双链DNA分子中，A占全部碱基的18%，G占多少？": (1 - 2 * F(18, 100)) / 2,
            "某双链DNA的一条链中A占35%、T占15%、G占20%、C占30%。整个双链中A占多少？": F(
                35 + 15, 200
            ),
            "完整双链DNA中，若G与C合计占42%，G占整个分子的多少？": F(42, 100) / 2,
            "某条DNA链含20个G和15个C，整个双链含多少个G？": 20 + 15,
            "一条DNA链长100个核苷酸，其中G与C合计有60个。整个双链中A有多少个？": 100 - 60,
            "双链DNA有100个碱基对，其中G与C配对占30%，共含多少个碱基？": 100 * 2,
            "标准双链DNA等长时，用一对G与C替换一对A与T，氢键总数增加几个？": bonds(1, 1)
            - bonds(1, 0),
            "某双链DNA含200个碱基对，合计有480个氢键。G与C配对共有多少对？": gc,
            "从双链都含重氮的DNA出发，仅用轻氮原料半保留复制一轮。保持双链完整进行密度分析，会出现什么结果？": "仅有中带",
            "经典密度实验中的氮15是稳定同位素还是放射性同位素？": "稳定同位素",
            "从全重DNA出发，轻氮原料下按全保留模型复制一轮，预计出现哪两条带？": "重带与轻带",
            "由全重DNA在轻氮原料下半保留复制两次，完整双链中有多少位于中带？": _fraction(
                _copy_labels(2), (1, 0)
            ),
            "从全重DNA转入轻氮条件后，第一代只有中带能否单独排除弥散复制？": "不能",
            "氮同位素标记中，一条重链与一条轻链配对的DNA双链处于哪条密度带？": "中带",
            "全重DNA在轻氮条件下同步复制两次。若完整分子出现等量中带和轻带，最符合哪种模型？": "半保留复制",
            "复制示意图中，新核苷酸与正在延伸的DNA子链哪一端相接？": "3′端",
            "DNA聚合酶合成新链的方向是什么？": "5′向3′",
            "模板双链局部解开主要涉及哪种化学作用的解除？": "碱基间氢键",
            "双向复制时，两条新链是否都按5′向3′延伸？": "是",
            "图中某复制叉向右移动，一段新链的5′端在右、3′端在左。这段新链继续延伸时，新核苷酸接到哪里？": "左侧的3′端",
            "一个全重DNA只用轻氮原料半保留复制三次，完整分子中处在中带的比例是多少？": _fraction(
                _copy_labels(3), (1, 0)
            ),
            "由一个全重DNA在轻氮条件下连续复制四次，带亲代重链的DNA分子有几个？": _copy_labels(4)[
                1, 0
            ],
            "一个全重DNA以轻氮为原料复制三次，全部单链中重链占多少？": F(heavy(3), 2 * number(3)),
            "一个全重DNA在轻氮原料下半保留复制四次，轻带分子有几个？": _copy_labels(4)[0, 0],
            "由全重DNA在轻氮条件下半保留复制一次，重带分子是否仍存在？": "不存在"
            if not _copy_labels(1)[1, 1]
            else "仍存在",
            "一个全重DNA在轻氮原料下复制两次，所得八条单链中轻链有几条？": 2 * number(2) - heavy(2),
            "完整双链分子起初均含两条重链，以轻氮为原料同步半保留复制。测得中带与轻带分子数之比为1比7，已经完成几轮复制？": cycle,
            "一个双链DNA有30个腺嘌呤，连续复制3次，无突变。三次累计需要多少个含腺嘌呤的脱氧核苷酸？": 30
            * (number(3) - 1),
            "一个双链DNA连续复制三次，仅第三次新增相当于几个原分子的物质量？": number(3)
            - number(2),
            "一个双链DNA半保留复制四次，最终共有几个双链分子？": number(4),
            "一个双链DNA含20个胞嘧啶，连续复制两次累计需补充多少个含胞嘧啶的脱氧核苷酸？": 20
            * (number(2) - 1),
            "一个双链DNA连续复制两轮，第二轮开始时有几个模板双链分子？": number(1),
            "一个双链DNA有50个鸟嘌呤。无突变，连续复制四轮，仅第四轮需要多少个含胞嘧啶的脱氧核苷酸？": 50
            * (number(4) - number(3)),
            "人类未复制的一条常染色体通常含几个连续的双链DNA分子？": number(0),
            "某复制后的染色体具有两条姐妹染色单体，且未发生互换和突变。通常含有几个双链DNA分子？": number(
                1
            ),
            "一个线性双链DNA片段有3个碱基对。固定其中一条链及其读取方向，若各位置可自由选取碱基，该链有多少种序列？": len(
                list(product("AGCT", repeat=3))
            ),
            "标准共价闭合的环状双链DNA共有几个游离链末端？": 0,
            "一个线性双链DNA的两条链均完整无缺口，共有几个3′端？": 2,
            "一段线性双链DNA有5个碱基对，固定一条链的阅读方向，首尾两个位置的碱基已经指定，其余任取。最多有几种不同序列？": len(
                list(product("AGCT", repeat=5 - 2))
            ),
        }
    )


def test_fixed_information_direction_and_termination():
    stop = {"UAA", "UGA", "UAG"}
    alphabet = {"".join(p) for p in product("AUCG", repeat=3)}
    assert stop <= alphabet and len(alphabet) == 64
    translated = []
    for codon in map(_transcription, ("TAC", "AAA", "ACT")):
        if codon in stop:
            break
        translated.append({"AUG": "甲硫氨酸", "UUU": "苯丙氨酸"}[codon])
    assert len(translated) == 2

    def stem(seq):
        return "5′-" + seq + "-3′"

    def complement(s):
        return s.translate(str.maketrans("ATCG", "TAGC"))

    anti = "AUG".translate(str.maketrans("AUCG", "UAGC"))
    _expect_claims(
        {
            "一段DNA模板写为3′-TAC-5′，按互补配对得到的RNA片段是什么？": stem(
                _transcription("TAC")
            ),
            "模板链上的腺嘌呤在转录时对应RNA中的哪种碱基？": "尿嘧啶",
            "若DNA一条链写作5′-AGC-3′，从左到右的互补链两端应如何标？": "左3′右5′",
            "转录时RNA聚合酶沿模板链向哪个方向读取？": "由3′至5′",
            "DNA编码链片段为5′-GCT-3′，相应初始转录片段是什么？": stem(
                _transcription(complement("GCT"))
            ),
            "DNA链片段为5′-AGC-3′，另一条链也按5′到3′书写，结果是什么？": stem(
                complement("AGC")[::-1]
            ),
            "DNA模板片段按5′-ATC-3′给出，转录所得RNA也按5′到3′书写，哪一项正确？": stem(
                _transcription("ATC"[::-1])
            ),
            "在细胞中负责识别相应密码子并运送氨基酸的是哪类分子？": "转运RNA",
            "用于翻译的密码子位于哪一种RNA上？": "信使RNA",
            "转运RNA上与密码子配对的区域叫什么？": "反密码子",
            "转运RNA携带氨基酸的部位通常在哪一端？": "3′端",
            "转运RNA分子内部的局部互补区是否可以形成氢键？": "可以",
            "构成核糖体并参与肽键形成的RNA是哪一类？": "核糖体RNA",
            "图示一条含有局部配对区的RNA，一端可携带氨基酸，另一处有识别密码子的三联体。该三联体位于哪类分子上，叫什么？": "转运RNA上的反密码子",
            "某基因正常转录时，RNA聚合酶沿模板链读取的方向和RNA延长的方向依次是什么？": "3′至5′、5′至3′",
            "转录所用的原料是哪一类？": "核糖核苷酸",
            "转录起始复合物识别的启动子区域通常位于DNA还是转运RNA上？": "DNA上",
            "新合成的RNA在哪一端加入核苷酸？": "3′端",
            "对于一个给定的转录单位，同一次转录用DNA的几条链作模板？": 1,
            "同一双链DNA上方向相反的两个基因，能否分别使用不同的模板链？": "能",
            "图中DNA上链左端为5′、右端为3′，下链与之互补。某转录单位的RNA聚合酶从左向右读模板，应读哪条链，RNA往哪个方向合成？": "下链，5′向3′",
            "某核基因初始转录物共900个核苷酸，剪接去掉两个各120个核苷酸的内含子，忽略其他加工。所保留的RNA共有多少个核苷酸？": 900
            - 2 * 120,
            "按标准遗传密码，直接查密码子表时读哪一种序列？": "mRNA上的5′至3′三联体",
            "标准遗传密码中，编码氨基酸的密码子有几种？": len(alphabet - stop),
            "标准遗传密码中的终止密码子有几种？": len(stop),
            "一般翻译终止时，直接识别终止密码子的是普通转运RNA还是释放因子？": "释放因子",
            "多种密码子指定同一种氨基酸，体现遗传密码的哪一特性？": "简并性",
            "只按严格互补配对，密码子5′-AUG-3′与哪个反密码子配对？": "3′-" + anti + "-5′",
            "按标准遗传密码，核糖体在正确读框内读到UAA、UAG或UGA时通常发生什么？": "终止翻译并释放肽链",
            "标准遗传密码下，某读框从AUG开始，接着有4个普通编码密码子，随后是UAA。未经加工的初生肽链含几个氨基酸残基？": next(
                i for i, c in enumerate(["AUG"] + ["UUU"] * 4 + ["UAA"]) if c in stop
            ),
            "从AUG起始翻译时，AUG本身通常是否贡献一个氨基酸残基？": "贡献一个",
            "标准遗传密码下，同一读框内先出现UGA后出现UAA，在哪一个处首次停止？": next(
                c for c in ("UGA", "UAA") if c in stop
            )
            + "处",
            "DNA模板中3′-ATT-5′对应的RNA三联体按5′到3′怎么写？": stem(_transcription("ATT")),
            "同一读框中终止密码子是否对应一种待接入的氨基酸？": "不对应",
            "一个读框有30个连续编码氨基酸的核苷酸，随后为终止密码子，未加工肽链有几个残基？": 30
            // 3,
            "DNA模板片段为3′-TAC-AAA-ACT-5′。从对应的AUG起始，UUU编码苯丙氨酸，AUG编码甲硫氨酸，UGA为终止信号。初生肽链的顺序是什么？": "接".join(
                translated
            ),
            "同一mRNA上的四个核糖体各带一条尚未完成的肽链，链长从左到右依次增大，起点相同且无停顿或提前终止。核糖体移动方向如何？": "由左向右",
            "核糖体沿mRNA读取密码子的方向如何？": "5′向3′",
            "一条mRNA上三个核糖体从左到右分别带有90、55、20个残基的未完成肽链，共用同一起始位点和读框，均正常延伸。哪端靠近起点，核糖体向哪移动？": "右端靠近起点，向左移动",
            "一条未经加工的肽链含80个氨基酸残基，计入一个终止密码子，从起始到终止的mRNA片段共有多少个碱基？": (
                80 + 1
            )
            * 3,
            "不计终止密码子，编码50个氨基酸需多少个mRNA碱基？": 3 * 50,
            "一个终止密码子本身含几个核苷酸？": len("UAA"),
            "某编码片段在一条DNA链上占120个碱基，对应双链总共有多少个碱基？": 2 * 120,
            "若有一条含30个残基、无其他连接的直链初生肽，其中肽键有几个？": 30 - 1,
            "某单一连续读框编码100个氨基酸，随后有一个终止密码子。只计从起始到终止的对应双链DNA，碱基总数为多少？": 2
            * 3
            * (100 + 1),
            "中心法则示意图中，以RNA为模板形成DNA的箭头表示哪一过程？": "逆转录",
            "以DNA为模板形成RNA的过程叫什么？": "转录",
            "以信使RNA为模板合成肽链的场所是什么？": "核糖体",
            "遗传信息从RNA传给新的RNA属于什么过程？": "RNA复制",
            "若蛋白质影响了某个基因的转录速率，能否把它等同于从蛋白质序列反推DNA序列？": "不能",
            "真核细胞中核基因的转录主要发生在哪里？": "细胞核",
            "某信息流示意图依次为RNA、DNA、RNA、肽链。三条箭头从左至右依次表示什么？": "逆转录、转录、翻译",
        }
    )


def test_fixed_ploidy_and_counting_in_population():
    def at_x(xx, xy):
        assert all(len(gt) == 2 for gt in xx)
        return F(
            sum(g.count("a") * n for g, n in xx.items()) + xy["a"],
            2 * sum(xx.values()) + sum(xy.values()),
        )

    _expect_claims(
        {
            "某同源四倍体植物产生的正常雄配子直接发育成植株，未发生染色体加倍。该植株按来源和组数如何描述？": "单倍体，含两个染色体组",
            "同源三倍体体细胞中有21条染色体，一个染色体组有几条？": 21 // 3,
            "某整倍体体细胞有四类染色体，每类三条，按简化形态图判断有几个染色体组？": 4 * 3 // 4,
            "二倍体正常配子直接发育形成的植株，若未加倍，通常含几个染色体组？": 2 // 2,
            "同源四倍体植物的正常配子含几个染色体组？": 4 // 2,
            "某植物由受精卵发育而来，体细胞有24条染色体，简化图中6种形态各4条。应判断为何种整倍体？": {
                2: "二倍体",
                4: "四倍体",
                6: "六倍体",
            }[24 // 6],
            "四倍体西瓜作母本，二倍体作父本，两者均产生正常减数配子。种子中的胚通常含几个染色体组？": 4
            // 2
            + 2 // 2,
            "四倍体西瓜的正常卵细胞通常含几个染色体组？": 4 // 2,
            "三倍体西瓜接受二倍体花粉刺激后结出无子果实，果肉细胞通常含几组染色体？": 3,
            "四倍体西瓜母本与二倍体父本正常杂交，考察当次果实的果皮和种子内的胚。两者染色体组数依次是多少？": (
                4,
                4 // 2 + 2 // 2,
            ),
            "对照根尖细胞中期有16条染色体。哪种观察更支持部分细胞已发生染色体数目加倍？": f"处理组部分中期细胞有{16 * 2}条",
            "典型21三体患者的体细胞染色体总数通常是多少？": 2 * 23 + 1,
            "某代表性样本1000人中有4人患某病，样本中患者占多少？": F(4, 1000),
            "某二倍体种群有AA型30个、Aa型40个、aa型30个。A的基因频率是多少？": 1
            - _recessive_frequency({"AA": 30, "Aa": 40, "aa": 30}),
            "一个常染色体杂合子Aa计入A等位基因总数时贡献几份A？": "Aa".count("A"),
            "由40名女性和60名男性组成的群体，按通常核型计算，X非同源区位点共有多少份基因？": 40 * 2
            + 60,
            "二倍体种群100个个体均为Aa，a的频率是多少？": _recessive_frequency({"Aa": 100}),
            "基因型频率发生改变，等位基因频率是否必然也改变？": "不一定",
            "一个通常核型的群体有20名女性和20名男性。女性中5名为某X非同源区等位基因的纯合者，10名为杂合者，其余不含该基因，男性中10名含该基因。该等位基因频率是多少？": at_x(
                {"aa": 5, "Aa": 10, "AA": 5}, {"a": 10, "A": 10}
            ),
            "某二倍体种群有AA、Aa、aa各100株，aa在繁殖前全部死亡，其余均存活。存活植株中a的基因频率是多少？": _recessive_frequency(
                {"AA": 100, "Aa": 100}
            ),
            "某植物种群起初有AA型36株、Aa型48株、aa型16株，只有aa不能参与繁殖。若其余个体产生等量配子，配子库中a的频率是多少？": _recessive_frequency(
                {"AA": 36, "Aa": 48}
            ),
        }
    )


def test_fixed_body_fluids_action_potentials_and_homeostasis():
    crossing = 2
    mitochondrion = 2

    def amplitude(rest, peak):
        return peak - rest

    _expect_claims(
        {
            "按正常生理位置判断，哪种物质是人体内环境的组成成分？": "血浆白蛋白",
            "多数组织细胞直接浸浴在哪种液体中？": "组织液",
            "正常血管中红细胞直接生活的细胞外液是什么？": "血浆",
            "一部分组织液进入毛细淋巴管后称为什么？": "淋巴液",
            "淋巴液经淋巴循环最终汇入哪里？": "血液循环",
            "肺泡腔内的气体是否属于内环境？": "不属于",
            "图中甲直接接触红细胞，乙围绕肌细胞，丙由乙进入毛细淋巴管形成。甲、乙、丙依次是什么？": "血浆、组织液、淋巴液",
            "甲组pH从7.4降到7.1，变化量的绝对值是多少？": F(74, 10) - F(71, 10),
            "模型中某代谢废物每小时产生10个单位，排出能力上限只有7个单位，无其他去路。哪项判断成立？": f"至少每小时积累{10 - 7}个单位",
            "一种小分子从一侧跨膜进入单层扁平上皮细胞，再从另一侧跨膜离开，经过几层细胞膜？": crossing,
            "氧分子从组织液扩散到相邻肌细胞的细胞质基质，最少跨过几层生物膜？": 1,
            "氧分子从细胞质基质进入线粒体基质，需要跨过几层生物膜？": mitochondrion,
            "氧分子进入红细胞后又离开，这一进一出共经过几层红细胞膜？": crossing,
            "氧分子从组织液进入肌细胞的线粒体基质，按最短跨膜路径共经过几层生物膜？": 1
            + mitochondrion,
            "图示氧从肺泡腔到血浆，依次完整穿过一个肺泡上皮细胞和一个毛细血管内皮细胞，不走细胞间隙，也未进入红细胞。共跨过几层生物膜？": crossing
            + crossing,
            "典型神经纤维静息时，形成内负外正电位差的主要离子运动是什么？": "钾离子经通道外流",
            "以膜外为零电位，正常神经纤维的静息膜电位通常为正还是负？": "负值",
            "典型动作电位快速上升主要源于哪种离子的内流？": "钠离子",
            "钠离子顺电化学梯度通过开放的离子通道，属于哪种运输？": "协助扩散",
            "形成静息电位的钾离子顺梯度经通道外流，是否直接消耗ATP？": "不直接消耗",
            "当膜内相对膜外为正30毫伏时，膜两侧的相对电位如何？": "内正外负",
            "神经纤维膜内相对膜外的电位从负70毫伏升至负30毫伏，尚未过零。对这段变化应如何判断？": "已经去极化，膜内仍为负",
            "膜电位由负65毫伏升到正25毫伏，变化幅度为多少？": amplitude(-65, 25),
            "两条动作电位曲线静息值相同，甲比乙的峰值低10毫伏，甲的幅度比乙如何？": f"小{amplitude(-70, 30) - amplitude(-70, 20)}毫伏",
            "曲线甲静息值负70毫伏、峰值正30毫伏。乙静息值负70毫伏、峰值正15毫伏。甲乙振幅之差是多少？": amplitude(
                -70, 30
            )
            - amplitude(-70, 15),
            "一段完整离体神经纤维两侧均处于可兴奋状态，中部产生一次动作电位。兴奋通常向哪里传导？": "向两侧传导",
            "兴奋区膜内为正、邻近静息区膜内为负，膜内局部电流从哪里流向哪里？": "从兴奋区流向静息区",
            "膜外局部电流的方向与膜内局部电流方向有何关系？": "相反",
            "沿神经纤维传导的兴奋主要以什么信号形式出现？": "电信号",
            "正常反射弧内的信息沿传入神经到中枢再到传出神经，能否沿同一化学突触任意逆行？": "不能",
            "决定相邻未兴奋区去极化的电流主要是局部电流还是淋巴液的流动？": "局部电流",
            "某图中兴奋向右侧未兴奋区扩展。图示右侧传播前沿的膜内、膜外局部电流方向依次如何？": "向右、向左",
            "典型化学突触由甲向乙传递信息，直接决定这一方向的结构特点是什么？": "甲侧有释放递质的装置，乙侧有相应受体",
            "典型化学突触释放递质的突触小泡主要位于哪一侧？": "突触前侧",
            "图中乙侧膜能特异性结合甲释放的递质，乙侧膜属于哪一部分？": "突触后膜",
            "受体与递质在结构上的匹配体现受体识别的什么特点？": "特异性",
            "只观察一根离体纤维双向传导，是否足以推出神经元之间的典型化学突触也双向传递？": "不足以",
            "若递质已正常到达后膜，但没有能响应它的受体，按该模型是否会出现相应的后膜反应？": "不会",
            "电镜简图中左侧轴突末梢有大量突触小泡，右侧膜上标出相应受体。按典型化学突触，最合理的传递方向是什么？": "从左侧末梢向右侧细胞",
            "模型中每小时肠道输入8份葡萄糖，肝脏释放2份，组织摄取12份，无其他收支。血液中葡萄糖总量如何变化？": f"每小时减少{12 - 8 - 2}份",
            "某时段机体产热400千焦，向环境散热360千焦，忽略其他热交换。体内储热量净变化是多少？": f"增加{400 - 360}千焦",
            "人体失水后细胞外液渗透压升高，抗利尿激素的合成部位和释放入血部位依次是哪里？": "下丘脑和垂体后叶",
            "细胞外液渗透压升高，主要由哪个部位的相关感受器感知？": "下丘脑",
            "人产生有意识的渴觉主要在什么部位？": "大脑皮层",
            "抗利尿激素增多，肾小管和集合管对水的重吸收通常怎样变化？": "增强",
            "其他条件不变，抗利尿激素释放增加，尿量通常怎样变化？": "减少",
            "大量饮用清水后，细胞外液渗透压短时降低，抗利尿激素释放通常怎样变化？": "减少",
            "某人短时内水分损失的比例大于盐分损失的比例，尚未饮水且调节正常。哪一组变化最符合模型？": "渗透压升高、抗利尿激素释放增加、尿量减少",
        }
    )


def test_fixed_immune_cells_and_auxin():
    _expect_claims(
        {
            "在教材的双信号模型中，哪一项为B细胞活化提供第二信号？": "辅助性T细胞表面的特定分子",
            "在需要辅助性T细胞的模型中，B细胞接触相应抗原提供第几个信号？": "第一信号",
            "辅助性T细胞分泌的细胞因子可促进B细胞发生什么变化？": "增殖和分化",
            "活化的B细胞可分化形成浆细胞和哪类记忆细胞？": "记忆B细胞",
            "在教材体液免疫模型中，直接大量分泌抗体的是哪类细胞？": "浆细胞",
            "辅助性T细胞表面的第二信号和分泌到胞外的细胞因子是同一个概念吗？": "不是同一概念",
            "图中B细胞已接触抗原，辅助性T细胞也能分泌细胞因子，但两细胞间的特定表面分子不能相互识别。按双信号模型，最直接缺少什么？": "第二信号",
            "在典型细胞免疫中，哪类细胞能特异性识别相应靶细胞并诱导其凋亡？": "活化的细胞毒性T细胞",
            "辅助性T细胞能否通过细胞因子参与细胞免疫？": "能",
            "细胞毒性T细胞诱导靶细胞程序性死亡，按教材归为哪类细胞死亡？": "细胞凋亡",
            "细胞毒性T细胞的主要作用是针对相应靶细胞还是分泌大量抗体？": "针对相应靶细胞",
            "细胞免疫形成的相应记忆细胞属于哪一类？": "记忆T细胞",
            "靶细胞死亡后，释放到细胞外的相关物质是否仍可能需要其他免疫成分清除？": "仍可能需要",
            "示意图中甲分泌细胞因子，乙在活化后识别并诱导相应靶细胞死亡。甲、乙最可能依次是什么？": "辅助性T细胞、细胞毒性T细胞",
            "按教材模型，哪一类细胞大量分泌抗体但不具备特异性识别抗原的能力？": "浆细胞",
            "记忆B细胞能否特异性识别曾引起相应应答的抗原？": "能",
            "由浆细胞分泌的抗体能否与相应抗原特异性结合？": "能",
            "教材中抗体主要与细胞外的相应抗原结合，还是自由穿入所有活细胞内起作用？": "主要作用于细胞外",
            "吞噬细胞广泛识别多种异物，是否等同于B细胞对相应抗原的特异性识别？": "不等同",
            "体液免疫中，静息的记忆B细胞是否直接持续大量分泌抗体？": "不直接大量分泌",
            "资料卡中甲能特异性识别相应抗原并可增殖分化，乙大量分泌能结合该抗原的抗体。按体液免疫模型，哪种配对合理？": "甲为记忆B细胞，乙为浆细胞",
            "调节图中甲为神经系统，乙为内分泌系统，丙为免疫系统。若每一对系统间均有相反方向的两条直接信号箭头，不计自身回路，全图有几条箭头？": sum(
                i != j for i, j in product("abc", repeat=2)
            ),
            "单侧光照射直立胚芽鞘，感受光刺激的部位与直接发生弯曲生长的部位依次是什么？": "尖端和尖端以下伸长区",
            "一株竖直胚芽鞘受右侧单侧光照射，两侧均处在生长素浓度越高、促进作用越强的区间。哪项预测正确？": "左侧伸长更快，向右弯曲",
            "将一段幼茎倒置，使原来靠近茎尖的一端朝下。按教材极性运输模型，生长素沿茎段朝哪个方向运输？": "由原茎尖侧向原基部侧",
            "胚芽鞘中生长素的极性运输属于哪一类运输？": "主动运输",
            "生长素极性运输是否需要细胞代谢提供能量？": "需要",
            "幼茎倒置后，形态学上端是否变成形态学下端？": "不会改变",
            "单侧光导致尖端生长素在左右两侧重新分布，属于哪种方向的运输？": "横向运输",
            "仅依据一段幼茎在空间中高低位置，能否唯一判断生长素的极性运输方向？": "不能",
            "一段倒置幼茎的形态学上端位于空间下方，下端位于空间上方。仅考虑极性运输，哪项描述正确？": "空间向上运输且需要能量",
            "按教材典型生长素浓度反应曲线，根、芽、茎对生长素的敏感程度由高到低怎样排列？": "根、芽、茎",
            "同批幼苗随机分组，只改变外加生长素浓度，溶剂用量及其他条件相同。相同时间内，处理组平均伸长4 mm，未加生长素的溶剂对照组平均伸长6 mm。差异可靠，该浓度表现为促进还是抑制？": "抑制",
            "同批幼苗随机分组，溶剂用量及其他条件相同，仅外加生长素浓度不同。相同时间内，未加生长素的溶剂对照组平均伸长6 mm，伸长最多的组为10 mm，较高浓度组为8 mm。差异可靠，能否判断较高浓度已抑制生长？": "不能",
            "水平根的近地侧生长素过高而受抑，远地侧伸长更快，根将向何处弯曲？": "向地弯曲",
            "水平茎的近地侧生长素更多，且两侧均处在生长素浓度越高、促进作用越强的区间，哪一侧伸长较快？": "近地侧",
            "胚芽鞘两侧均受促进而背光侧更快，能否单凭向光弯曲证明出现了高浓度抑制？": "不能",
            "比较同一浓度的生长素对根和茎的作用。根的伸长量比根的空白组少2毫米，茎比茎的空白组多4毫米。哪项解释成立？": "该浓度抑制根而促进茎",
            "某组20根插条中有15根生根，生根率是多少？": F(15, 20),
        }
    )


def test_fixed_ecology_surveys_logistic_growth_and_energy():
    def abundance(first, sample, seen):
        return first / F(seen, sample)

    def peak(k):
        # Unit intrinsic rate. Maximize dN/dt by enumeration, and separately
        # compare increments per individual at K/4 and K/2.
        v = [n * (1 - F(n, k)) for n in range(k + 1)]
        assert v[k // 4] / (k // 4) > v[k // 2] / (k // 2)
        assert v[k] == 0 and v[k // 2] == F(k, 4)
        return v.index(max(v))

    efficiency = [F(k, 100) for k in range(10, 21)]

    def start(target, steps):
        return min(target / prod(rates) for rates in product(efficiency, repeat=steps))

    animals = Counter({"甲": 12, "乙": 8, "丙": 1})
    _expect_claims(
        {
            "固定面积内某鹿群一年出生30只、死亡12只，迁入5只、迁出8只。该年种群数量净变化是多少？": f"增加{30 - 12 + 5 - 8}只",
            "某水域有鱼类12种，其中鲫鱼60尾，水体积为300立方米。只求鲫鱼种群密度，应取哪个数值？": F(
                60, 300
            ),
            "三个等面积样方的密度分别为每平方米4、6、8株，估计平均密度是多少？": F(4 + 6 + 8, 3),
            "一个面积2平方米的样方中计入10株，密度是多少？": F(10, 2),
            "一个1平方米样方内有12株，上、左、下、右边分别有2、3、1、4株，均不在角上。采用计上计左原则，计入多少株？": 12
            + 2
            + 3,
            "封闭鱼群初次标记40尾，充分混合后重捕50尾，其中10尾有标记。假定标记不脱落且个体被捕机会相同，估计鱼群有多少尾？": abundance(
                40, 50, 10
            ),
            "某群体初次标记60只，重捕40只，原记录8只有标记，复核后为10只。其他假设满足，修正后的估计总数比原来怎样？": f"从{abundance(60, 40, 8)}降至{abundance(60, 40, 10)}",
            "同一只动物在不同时间被拍到两次，应计为几个已识别个体？": len(set(["豹甲", "豹甲"])),
            "一组红外图像可辨认出8只不同个体，另有3张图像无法辨认身份。仅凭这些资料，哪项结论可靠？": f"至少记录到{len(set(range(8)))}只不同个体",
            "连续逻辑斯谛模型中的环境容纳量为800个个体。何时单位时间净增加的个体数最大？": peak(
                800
            ),
            "环境容纳量为1000的典型逻辑斯谛模型中，种群数量为500时最大的是哪一指标？": "增长速率",
            "当种群数量等于环境容纳量时，模型中的净增长速率是多少？": "零",
            "在同一逻辑斯谛模型中，数量由环境容纳量的一半继续升到四分之三，增长速率怎样变化？": "降低",
            "在经典S型模型中，数量从环境容纳量的四分之一增加到一半，相对增长率怎样变化？": "下降",
            "封闭种群在环境容纳量附近维持稳定，出生与死亡是否仍可同时发生？": "可以",
            "某鱼群按连续逻辑斯谛模型增长，环境容纳量为2000尾，现有1500尾。若只考虑使留存种群瞬时净增长速率最大，应留下多少尾？": peak(
                2000
            ),
            "某种群连续两年的数量倍数由1.5降为1.2，倍数均按当年除以上一年定义。第二年的个体数与第一年相比怎样？": f"增加{120 - 100}%",
            "年度数量倍数为0.8时，与上年相比数量如何变化？": f"减少{100 - 80}%",
            "某种群上年100只，本年120只，本年的数量倍数是多少？": F(120, 100),
            "某种群起初200只，第一年末的数量倍数为1.5，第二年末相对第一年末为0.8。第二年末有多少只？": 200
            * F(15, 10)
            * F(8, 10),
            "某图中第1天每2个体积单位记录20个个体，第3天每4个体积单位记录32个。两次取样均有代表性，密度如何变化？": (
                F(20, 2),
                F(32, 4),
            ),
            "一张等面积网格图有25个中格，每中格16个小格。选择其中5个中格统计，实际涵盖多少小格？": 16
            * 5,
            "一幅图有16个中格，每个中格25小格，全图有多少小格？": 16 * 25,
            "一幅图有400个等大小格，其中有代表性的100格记录60个标记点，全图估计有多少个点？": F(
                60, 100
            )
            * 400,
            "在400个等大小格中取80格，观察区占全图的几分之几？": F(80, 400),
            "有代表性的20个等大小格共计60个点，每小格平均数为多少？": F(60, 20),
            "两张图均有400个等大小格，甲图抽取100格共80个点，乙图抽取80格共72个点，样本均有代表性。估计哪幅图总点数较多？": f"乙图，多{(F(72, 80) - F(80, 100)) * 400}个",
            "同一记录中可见个体数为120个，其中20个死亡，其余均存活，存活个体有几个？": 120 - 20,
            "图中原记录90个点，复核发现10个属于重复计数，剩余个体中另有5个死亡。按每个活体只计一次，应记录多少个？": 90
            - 10
            - 5,
            "一份样本记录同种小动物20只，按物种数计贡献多少种？": len(set("甲" * 20)),
            "一份土样中甲种12只、乙种8只、丙种1只，没有其他种。记录的丰富度和个体总数依次是多少？": (
                len(animals),
                sum(animals.values()),
            ),
            "按高中教材对捕食食物链的表示，哪一条符合要求？": "草到兔到狐",
            "在草到兔到狐的捕食食物链中，狐属于几级消费者？": "次级消费者",
            "将腐生真菌排除在捕食食物链外，是否意味着生态系统中没有分解者？": "不意味着",
            "草被蝗虫取食，蝗虫又被蛙取食，蛇既吃蝗虫又吃蛙。沿这两条取食路径，蛇可处在哪两个营养级？": "第三和第四营养级",
            "某草食动物种群一年摄入食物能量500千焦，粪便带走140千焦，不考虑其他未消化损失。同化量是多少？": 500
            - 140,
            "消费者摄入量与同化量之差，在教材简化收支模型中对应什么？": "粪便中的能量",
            "兔只吃草，兔粪中未被消化吸收的食物能量应追溯到哪个营养级的同化量？": "草所在的第一营养级",
            "消费者同化量确定后，再计算其用于生长发育繁殖的能量时要不要重复扣除粪便能量？": "不再扣除",
            "摄入的食物能量相等，粪便能量越多，同化量怎样变化？": "越少",
            "草食动物的粪便可为哪一类生物提供有机物？": "分解者",
            "一种肉食动物只吃草食动物，摄入900千焦，粪便含能量200千焦。它的同化量与粪便能量来源依次是什么？": f"{900 - 200}千焦，草食动物的同化量",
            "某营养级一年同化能量800千焦，呼吸消耗500千焦。按简化模型可用于生长、发育和繁殖的能量是多少？": 800
            - 500,
            "某营养级年同化量1000千焦，呼吸耗能600千焦，生长发育繁殖部分中120千焦被下一营养级摄入，80千焦随遗体流向分解者，其余尚未利用。尚未利用多少千焦？": 1000
            - 600
            - 120
            - 80,
            "在教材的典型捕食食物链中，按相同面积、相同时间比较各级同化量，哪一种金字塔不能倒置？": "能量金字塔",
            "某时段第二、第三营养级同化量分别为600和90千焦。两营养级之间的能量传递效率是多少？": F(
                90, 600
            ),
            "计算相邻营养级传递效率时，分母应为上一营养级同化量还是摄入量？": "同化量",
            "某食物链连续两次传递效率都为20%，末级同化量占起始级的多少？": F(1, 5) ** 2,
            "在题设每级效率为10%至20%时，反推固定高营养级同化量所需生产者能量的最小值，应取哪个效率？": max(
                efficiency
            ),
            "第一营养级与第四营养级之间相隔几次能量传递？": 4 - 1,
            "单链中第三营养级同化能量40千焦，每次传递效率均在10%到20%之间。第一营养级同化量至少需要多少？": start(
                40, 2
            ),
            "末端同化量为100千焦，明确其中30%来自短链，短链贡献多少千焦？": 100 * F(30, 100),
            "连续两次按10%传递，末端获得1千焦，起始端需多少千焦？": 1 / F(1, 10) ** 2,
            "某一路径传递一次，效率为20%，末端同化10千焦，起点对应多少千焦？": start(10, 1),
            "某杂食动物同化20千焦，其中一半经一次传递、一半经两次传递，各级效率均为20%，两路独立计量。共需生产者同化多少千焦？": start(
                10, 1
            )
            + start(10, 2),
            "某小型鱼塘一年中藻类固定太阳能8000兆焦，另从塘外投入饲料所含化学能2000兆焦，忽略其他输入。按教材能量流动模型，总输入是多少？": 8000
            + 2000,
            "某小型鱼塘年固定太阳能5000兆焦，外购饲料含能量1000兆焦，鱼吃塘内水草转移800兆焦。无其他输入。按系统边界，总输入是多少？": 5000
            + 1000,
            "某物质在小鱼体内浓度2个单位，大鱼体内10个单位，二者单位相同，大鱼浓度是小鱼的多少倍？": F(
                10, 2
            ),
            "某区域一年排放二氧化碳100万吨，按相同边界核算清除80万吨，无其他项目。还需净减少多少万吨排放或等量增加清除才能达到平衡？": 100
            - 80,
        }
    )


def test_fixed_products_cells_and_embryos():
    def count(cells, dead, paired):
        return cells - dead - paired + paired // 2

    assert F(6, 2) == F(9, 3)
    _expect_claims(
        {
            "一分子葡萄糖完全按酒精发酵的简化式转化，理论上形成几分子乙醇？": 6 // (2 + 1),
            "理想物质收支图中，3个葡萄糖分子均只发生酒精发酵。生成的乙醇分子数与二氧化碳分子数依次是多少？": (
                2 * 3,
                2 * 3,
            ),
            "图中甲区大片相连，乙区有9个彼此分离的菌落。哪一结论仅凭图像即可确认？": "乙区能分辨出9个菌落",
            "三幅同尺度、等面积的教材统计图中，可分辨的独立菌落数为42、48、54。每幅图的平均计数是多少？": F(
                42 + 48 + 54, 3
            ),
            "三份等尺度平行计数的和为180，平均计数是多少？": F(180, 3),
            "三份等面积记录的平均数为50，前两份分别为44和51。第三份应是多少？": 3 * 50 - 44 - 51,
            "一张教学图中有8个单独活细胞和一对紧邻的活细胞，各单独细胞对应一个菌落，紧邻的一对共同对应一个菌落。图中有几个菌落？": count(
                8 + 2, 0, 2
            ),
            "三个紧邻的活细胞共同形成一个菌落，若把一个菌落折算成一个活细胞，会少计几个活细胞？": 3
            - 1,
            "一张记录图有100个细胞，其中10个死亡。活细胞中有12个分成6对，每对只对应一个可见菌落，其余各自对应一个。可见菌落数是多少？": count(
                100, 10, 12
            ),
            "一幅生物教材图用同心圆表示中心菌落及其周围区域，外圈总直径为18毫米，中心区直径为6毫米。外圈总直径与中心区直径的比值是多少？": F(
                18, 6
            ),
            "两份等质量发酵产品中甲的目标物质量分数为60%，乙为80%。若每份100克，单看目标物质量哪项正确？": f"乙比甲多{100 * (F(8, 10) - F(6, 10))}克",
            "某教学图中温度曲线平稳，pH从7.0下降至6.5，另有指标同时发生变化。哪一项只描述了已观察事实？": F(
                70 - 65, 10
            ),
            "一份菌体干物质中蛋白质占60%，100克干物质中含蛋白质多少克？": 100 * F(3, 5),
            "按同一单位记录的生长素和细胞分裂素含量，甲图依次为6和2，乙图为9和3。只比较两种激素的含量与比值，哪项成立？": f"两图比值都为{F(6, 2)}，绝对量不同",
            "甲由二倍体母株普通体细胞无性繁殖，乙由其正常花粉直接发育且未加倍。无突变或染色体变化时，两者组数依次是多少？": (
                2,
                2 // 2,
            ),
            "两种二倍体植物的体细胞分别有16条和24条染色体。各一个体细胞融合并完成核融合，没有复制、加倍或丢失。杂种核有几条染色体？": 16
            + 24,
            "两个不同二倍体物种的体细胞各自提供两组染色体，全部保留时杂种细胞共有几组？": 2 + 2,
            "二倍体亲本的体细胞有18条染色体，一个正常配子含几条？": 18 // 2,
            "甲乙体细胞分别有14和18条染色体。甲的一枚正常配子与乙的一个完整体细胞合并形成一个核，均无染色体丢失或加倍，甲为二倍体。核内染色体有几条？": 14
            // 2
            + 18,
            "甲乙两类原生质体数量均充足，仅考虑两两融合且不计次序，按亲本来源可有几类融合组合？": len(
                {tuple(sorted(p)) for p in product("甲乙", repeat=2)}
            ),
            "甲乙体细胞分别有12、20条染色体。只发生两两融合且核内染色体完整保留，哪一总数可区分出甲乙异源融合细胞？": 12
            + 20,
            "教材克隆动物图中，甲提供体细胞核，乙提供已去核卵细胞，丙为代孕母体。克隆动物核DNA主要来自谁？": "供核个体甲",
            "在体细胞核移植简图中，线粒体DNA通常主要来自哪一方？": "提供卵细胞质的一方",
            "已知甲、乙、丙分别提供细胞核、卵细胞质和孕育环境，忽略少量细胞质混入。核标记与线粒体标记通常依次更接近谁？": "甲和乙",
            "在教材杂交瘤模型中，持续增殖的能力主要来自哪一类亲本细胞？": "骨髓瘤细胞",
            "杂交瘤细胞产生特定抗体的遗传与功能基础主要来自哪类亲本？": "相应B淋巴细胞",
            "甲类细胞具有特定抗体相关功能，乙类细胞有持续增殖能力。教材中理想杂交瘤应兼具哪两种性质？": "持续增殖并产生所需抗体",
            "单克隆一词主要强调细胞群来自一个还是多个不同祖先细胞？": "同一个祖先细胞",
            "图中甲乙均有杂交瘤细胞的特征，只有甲所产生的抗体能结合给定目标抗原。由此能得出哪一结论？": "细胞来源相似不保证抗体特异性相同",
            "由同一个细胞克隆产生的单克隆抗体，通常主要识别同一还是许多无关的抗原表位？": "同一表位",
            "甲乙两类细胞均有某一表位，丙无该表位。只考虑对应抗体与该表位的特异性结合，哪些细胞具备结合条件？": "甲和乙",
            "一个早期胚胎从2细胞阶段进入8细胞阶段，总体积近似不变。每个细胞的平均体积约为原来的多少？": F(
                2, 8
            ),
            "教材中哺乳动物的精子获得相应受精能力的过程称为什么？": "获能",
            "教材中多数哺乳动物的卵母细胞在受精前通常处于减数第二次分裂的什么时期？": "中期",
            "透明带反应和卵细胞膜反应共同有利于防止什么现象？": "多精入卵",
            "从一个受精卵开始，所有细胞同步完成三轮卵裂且无丢失，形成多少个细胞？": 2**3,
            "同一胚胎先后处于4细胞和16细胞阶段。设各阶段总体积相同且忽略细胞间隙，细胞数和平均细胞体积怎样变化？": (
                F(16, 4),
                F(4, 16),
            ),
            "教材哺乳动物早期胚胎图中，出现明显囊胚腔并可见内细胞团，处于哪个时期？": "囊胚期",
            "囊胚中主要参与形成胚体的是哪一部分？": "内细胞团",
            "滋养层可参与形成胎盘的相关部分吗？": "可以",
            "受精卵由甲的卵细胞与乙的精子形成，胚胎在丙体内继续发育。其核遗传信息主要来自谁？": "甲与乙",
            "甲提供卵细胞、乙提供精子，受精形成胚胎后由丙孕育。按通常细胞质遗传模型，线粒体遗传信息与孕育环境依次主要来自谁？": "甲和丙",
        }
    )


def test_fixed_molecular_diagrams_and_chain_counts():
    def pieces(positions, ring):
        return len(set(positions)) + int(not ring)

    def molecules(n, m=1):
        return sum(_length_classes(n, m).values())

    def last(n, m=1):
        return molecules(n - 1, m) * 2

    def added(n, m=1):
        return sum(last(i, m) for i in range(1, n + 1))

    def span(a, b):
        return set(range(a, b + 1))

    for n in range(1, 11):
        assert _length_classes(n)[2, 2] == 2**n - 2 * n
        assert added(n) == 2 * (2**n - 1)
    fragments = (2000, 1000, 1000)
    assert 15 - 3 == 20 - 8
    _expect_claims(
        {
            "双链DNA图中一个限制酶作用位点的两条链都发生骨架断裂。直接断开的键是什么？": "磷酸二酯键",
            "DNA双链局部解旋而每条链骨架完整时，主要分开的是什么？": "碱基间的氢键",
            "图中两条链在对齐的位置断开，未形成单链突出段，属于哪类末端？": "平末端",
            "图中两条链的断点错开并留出单链突出段，通常形成哪类末端？": "黏性末端",
            "甲变化后两条DNA链分开但各自骨架连续，乙变化后两条骨架在一个位置附近均被切断。两者依次对应什么结构改变？": "氢键分开、磷酸二酯键断裂",
            "图中两个相邻DNA片段已在互补链上对齐，碱基没有缺失，骨架仍有一处缺口。哪种酶的作用可直接使该处骨架连续？": "DNA连接酶",
            "DNA连接酶催化形成的主要化学键是什么？": "磷酸二酯键",
            "DNA聚合酶延长新链时直接使用哪类基本单位？": "脱氧核苷酸",
            "图中甲反应令对齐片段的骨架缺口封闭，乙反应沿模板逐个添加脱氧核苷酸。分别对应何种酶？": "DNA连接酶和DNA聚合酶",
            "共价闭合的双链环状质粒通常有几个游离链末端？": 0,
            "一个环形DNA图中已有三个不同的双链断点，所有区段都完整保留，对应多少条线性片段？": pieces(
                range(3), True
            ),
            "线性DNA示意图中只有一个内部双链断点，断开后有几条片段？": pieces([1], False),
            "环形DNA只有一个双链断点，断开后有几条线性分子？": pieces([1], True),
            "图中同一个断点被重复标注两遍，计算位置数应计几处？": pieces([1, 1], True),
            "同样有四个互不重合的内部双链断点，甲为环形DNA，乙为线性DNA。两者的片段数依次是多少？": (
                pieces(range(4), True),
                pieces(range(4), False),
            ),
            "图甲为DNA上的转录起始相关区域，图乙为mRNA上规定翻译起点的三联体。两者依次是什么？": "启动子、起始密码子",
            "两个标记各有阳性和阴性两种状态，若任意组合都可能出现，理论上共有几种状态组合？": len(
                list(product((True, False), repeat=2))
            ),
            "一份双标记记录共有40项，甲阳性26项，乙阳性18项，两者均阳性10项。只有甲阳性的有几项？": 26
            - 10,
            "甲乙两份读数为36和22个相对单位，背景均为6，仪器尺度相同。扣除背景后甲比乙高多少个相对单位？": (
                36 - 6
            )
            - (22 - 6),
            "图中某转录单位箭头朝右，坐标由左到右增加。RNA聚合酶沿模板链从左向右移动，该段模板左端到右端的极性是什么？": "3′向5′",
            "同一坐标内第30位至第39位，首尾均计入，共有几个位置？": len(span(30, 39)),
            "某线性坐标从左至右增加。一个箭头从第120位指向第81位，首尾均包括。箭头的方向和覆盖的位置数如何？": f"向左，{len(span(81, 120))}个",
            "某基因的成熟mRNA长600个核苷酸，相应初始转录物长800个，忽略其他加工。两者长度差直接对应多少个被剪除的核苷酸？": 800
            - 600,
            "同一尺度上甲乙两组的总读数为15和20，各自背景读数为3和8。扣除背景后应得出什么？": f"两组净信号都是{15 - 3}",
            "在教材PCR曲线图中，最高温区显示原双链分为两条单链。该区主要对应哪种变化？": "变性时互补碱基间氢键分开",
            "温度曲线中与引物和模板互补配对相联系的阶段叫什么？": "复性或退火",
            "PCR模型中由DNA聚合酶催化子链增长的是哪个阶段？": "延伸",
            "教材图中的双链分开是否意味着每条链的骨架也完全断开？": "不意味着",
            "聚合酶参与的延伸过程中，子链按哪个方向增长？": "5′向3′",
            "一张教材曲线把甲标为双链解开，乙标为短链与模板配对，丙标为新链延长。三者对应的过程依次是什么？": "变性、复性、延伸",
            "从一个双链分子开始，图示理想模型每轮分子总数翻倍。第三轮末全部双链分子共有几个？": molecules(
                3
            ),
            "理想倍增模型中，由两个初始双链分子经历两次倍增，总数是多少？": molecules(2, 2),
            "从一个两端均长于目标区的初始模板出发，教材图中最早在哪一轮末出现两端均限定的目标双链？": "第三轮"
            if next(i for i in range(5) if _length_classes(i)[2, 2]) == 3
            else "第一轮",
            "从一个两端均长于目标区的模板出发，理想模型中第三轮末的目标长度双链有几个？": _length_classes(
                3
            )[2, 2],
            "一个初始分子经过四次理想倍增，末态比初始增加了多少个分子？": molecules(4) - 1,
            "教材计数图从一个两端均长于目标区的双链模板开始，第四轮末有16个双链，其中8个仍含超出目标边界的部分。目标长度双链所占比例是多少？": _fraction(
                _length_classes(4), (2, 2)
            ),
            "一个双链DNA经过两轮理想倍增。只计算第二轮新合成的单链数，是多少条？": last(2),
            "五个完整的双链DNA分子一共有多少条单链？": 5 * 2,
            "理想倍增某轮开始时有6个双链分子，该轮新合成几条单链？": last(1, 6),
            "一个双链分子两次理想倍增，累计新增几条单链？": added(2),
            "在每条新链对应一个引物的简化计数图中，新增8条单链需要计几个引物？": 8,
            "从两个完整双链开始，三轮理想倍增后共有16个双链。累计新合成的单链数与第三轮单独新合成的单链数依次是什么？": (
                added(3, 2),
                last(3, 2),
            ),
            "某线性DNA双链示意图中，上链左端标为5′、右端为3′。与它配对的下链两端应怎样标注？": "左3′右5′",
            "聚合酶作用下DNA子链的增长方向通常是什么？": "5′到3′",
            "DNA聚合酶直接延长已有链的哪一端？": "3′端",
            "DNA模板左端标为3′，与之反向平行的互补链左端应标什么？": "5′端",
            "一条正在延长的短链在纸面上左端为3′、右端为5′，模板与其配对。新核苷酸加在短链哪一端，链的化学延伸方向如何？": "左端，5′到3′",
            "图中一条DNA短链含22个核苷酸，其中5′端4个未配对，其余都配对。已形成几个碱基对？": 22
            - 4,
            "一段完全配对的双链区有15个碱基对，共含几个核苷酸？": 15 * 2,
            "一段单链突出区有5个核苷酸，该区实际构成几个碱基对？": 0,
            "一条短链配对区有16个核苷酸，未配对区有3个，其总长度是多少？": 16 + 3,
            "DNA新链的延伸端位于3′端还是5′端？": "3′端",
            "两条链形成20个碱基对，甲另有5个未配对核苷酸，乙另有2个未配对核苷酸，图中无其他部分。共有多少个核苷酸？": 2
            * 20
            + 5
            + 2,
            "一条链含20个碱基，G和C各5个，G与C合计的比例是多少？": F(5 + 5, 20),
            "两段各30个碱基对的DNA，甲有12对G与C，乙有18对G与C。只按互补碱基间的氢键计，乙比甲多几个氢键？": 18
            * 3
            + 12 * 2
            - (12 * 3 + 18 * 2),
            "DNA序列图中两段连续区间的长度分别为100和80个位置，共有20个位置重叠。合并图一共覆盖多少个不同位置？": 100
            + 80
            - 20,
            "两个图段有10个位置重复，直接相加会对总长度产生怎样的影响？": "多计10个",
            "同一坐标图上第1至20位与第16至30位，首尾均计入，共有几位重叠？": len(
                span(1, 20) & span(16, 30)
            ),
            "某图甲区从第1位到第60位，乙区从第51位到第100位，首尾均计。共有区长度与两区总覆盖长度分别是多少？": (
                len(span(1, 60) & span(51, 100)),
                len(span(1, 60) | span(51, 100)),
            ),
            "同一凝胶中有200、500和1000个碱基对的线性双链DNA，构象一致且分辨充分。由离加样孔最近到最远，顺序是什么？": tuple(
                sorted([200, 500, 1000], reverse=True)
            ),
            "环形DNA在资料图中分为两条完整线性片段，长度为1800和1200个碱基对，无重叠或缺失。原分子有多少个碱基对？": 1800
            + 1200,
            "相同长度的两条线性片段在图中完全重合，能分辨出几个带位？": len(set((1000, 1000))),
            "一个双链DNA分子有2000个碱基对，完整分成两段，其中一段为800个碱基对。另一段有多少个碱基对？": 2000
            - 800,
            "一份完整记录含三条线性片段，长度分别为2000、1000、1000个碱基对，等长者共迁移。可辨带位数和原长度依次是多少？": (
                len(set(fragments)),
                sum(fragments),
            ),
            "某抽象二肽中第一种氨基酸有2种对应密码子，第二种有3种。只考虑这两个密码子，理论上有多少种不同编码组合？": len(
                list(product(range(2), range(3)))
            ),
        }
    )


def test_fixed_records_and_measurements():
    bases = set("AGCT")
    rates = [5, 3, 1, 4]
    storage = [sum(rates[:n]) for n in range(5)]
    _expect_claims(
        {
            "一批幼叶鲜重100克，干燥后重20克，其中碳为9克。假定干燥时仅去除水。碳占这批幼叶干重的百分比是多少？": F(
                9, 20
            ),
            "一批幼叶鲜重100克，干燥后重20克，其中碳为9克。假定干燥时仅去除水。水分占鲜重的百分比是多少？": F(
                100 - 20, 100
            ),
            "一份含四种常见碱基的纯DNA，甲图只拆成完整核苷酸，乙图继续拆为磷酸、糖和碱基。甲图中有几种不同的核苷酸？": len(
                bases
            ),
            "一份含四种常见碱基的纯DNA，甲图只拆成完整核苷酸，乙图继续拆为磷酸、糖和碱基。乙图中有几种不同的小分子成分？": len(
                bases | {"sugar", "phosphate"}
            ),
            "两组等量过氧化氢在同温下分解，甲组有相应酶，乙组无酶。前一分钟分别放出12和3毫升氧气。两组这一分钟测得的平均产气速率之比是多少？": _ratio(
                12, 3
            ),
            "某肌细胞一分钟内消耗相当于自身ATP存量三倍的ATP，结束时存量和开始时相同。这段时间内再合成的ATP相当于初始存量的几倍？": 1
            + 3
            - 1,
            "酵母菌仅以葡萄糖为呼吸底物，一段时间内消耗氧气4个单位，释放二氧化碳7个单位，均按物质的量计。有氧部分贡献多少单位二氧化碳？": 4
            * F(6, 6),
            "酵母菌仅以葡萄糖为呼吸底物，一段时间内消耗氧气4个单位，释放二氧化碳7个单位，均按物质的量计。酒精发酵部分产生多少单位乙醇？": 7
            - 4 * F(6, 6),
            "一片叶在光下每小时净吸收6毫克二氧化碳，在同温黑暗中每小时释放2毫克二氧化碳。只计光合和呼吸，假定明暗呼吸速率相同。光下每小时共固定多少毫克二氧化碳？": 6
            + 2,
            "一片叶在光下每小时净吸收6毫克二氧化碳，在黑暗中每小时释放2毫克二氧化碳。各段速率不变。照光两小时后再置于黑暗一小时，三小时共净吸收多少毫克二氧化碳？": 6
            * 2
            - 2,
            "两组各有20片起初下沉的叶圆片。从观察开始到第5分钟末，甲组有12片浮至液面，乙组有6片浮至液面。两组其余条件相同。可直接比较哪项指标？": "第5分钟累计上浮片数",
            "某叶片10时至14时的四个小时内，每小时净吸收的二氧化碳依次为5、3、1、4个单位。按碳量比较有机物存量，忽略转运等其他收支。只比较这四个小时的整点末值，何时存量最高？": 10
            + storage.index(max(storage)),
            "某叶片10时至14时的四个小时内，每小时净吸收的二氧化碳依次为5、3、1、4个单位。按碳量比较有机物存量，忽略转运等其他收支。以二氧化碳净吸收量表示，四小时共净积累多少单位？": sum(
                rates
            ),
            "同一细胞谱系中，母细胞和所跟踪的两代子细胞依次在第2、20、38小时末完成一次分裂，每次分裂期均持续1小时，各代周期相同。从第2小时分裂结束到第20小时分裂结束历时多长？": 20
            - 2,
            "同一细胞谱系中，母细胞和所跟踪的两代子细胞依次在第2、20、38小时末完成一次分裂，每次分裂期均持续1小时，各代周期相同。一个完整周期内间期历时多长？": 38
            - 20
            - 1,
            "同一组织在一天内因分裂净增加的细胞有80个，因凋亡失去65个，没有迁移及其他增减。当天该组织细胞总数净增加多少？": 80
            - 65,
            "一段组织每分钟从毛细血管得到12份液体，经回流和淋巴途径合计流出10份，无其他水分收支。该组织中液体每分钟净变化是多少？": 12
            - 10,
            "某相机在两个夜晚共记录9次鹿经过，清晰斑纹显示其中6次来自同一个体，余下3次分别来自另外3只鹿。图像能直接确认的不同个体有几只？": len(
                set([1] * 6 + [2, 3, 4])
            ),
            "一张观察图最初记录56个标记点，复核发现4个是重复登记，去重后另有2个不是目标物种，其余均为目标物种的活体。去重后不同对象有多少个？": 56
            - 4,
            "一张观察图最初记录56个标记点，复核发现4个是重复登记，去重后另有2个不是目标物种，其余均为目标物种的活体。目标物种的存活个体有多少个？": 56
            - 4
            - 2,
            "两份等体积土样各有40只小动物，甲只含两种，乙含六种，采用相同鉴定标准。两份样本已记录的个体总数之比是多少？": _ratio(
                40, 40
            ),
            "同一食物链中，按相同质量标准测得某难降解物质在藻类、小鱼、大鱼体内的浓度依次为1、4、20个相对单位。大鱼体内该物质的浓度为藻类的几倍？": F(
                20, 1
            ),
            "教材的碳流向图中，一个六碳糖转化成两个二碳的乙醇分子和一种一碳气体，另一支表示乙醇氧化为醋酸。前一支生成几个气体分子？": 6
            - 2 * 2,
            "某泡菜的资料图依次记录到亚硝酸盐相对含量为2、9、5、3，同期酸度持续上升。记录中的亚硝酸盐峰值是末次读数的几倍？": F(
                max(2, 9, 5, 3), 3
            ),
            "平面图中甲区有一块连成片的区域，乙区有六个相互分离的菌落，丙区没有可见斑点。乙区能直接数出的独立菌落有几个？": 6,
            "资料图把外圈总直径与中心直径之比记作相对指标。甲的两个直径是15、5毫米，乙的是20、10毫米。甲乙的相对指标依次为多少？": (
                F(15, 5),
                F(20, 10),
            ),
            "某产品标签列出总质量200克，其中来自微生物的目标代谢物占质量的15%，其他成分合计占85%。其中目标物有多重？": 200
            * F(15, 100),
            "两件展品中，甲是富含蛋白质的酵母菌体干物质，乙是微生物产生的谷氨酸。甲的标签注明蛋白质占干质量的55%。每100克甲展品中其他干物质合计多少克？": 100
            * (1 - F(55, 100)),
            "资料表用同一单位记录同种植物甲、乙两组的生长素和细胞分裂素含量，分别为8和4、10和5。两组芽数不同。按生长素除以细胞分裂素比较，两组比值如何？": F(
                8, 4
            )
            if F(8, 4) == F(10, 5)
            else 0,
            "甲乙植物体细胞各有14条染色体，图中只考虑两个体细胞融合且染色体全部保留。另有两类标记可分别指示甲和乙的遗传物质。融合细胞应有多少条染色体？": 14
            + 14,
            "同一细胞群的连续两次计数均为一千个活细胞，期间新产生和损失的活细胞均为八十个，图中许多细胞已相互接触。这段时间活细胞数的净变化是多少？": 80
            - 80,
            "两张环形图均表示总长四千个碱基对的同类分子，甲乙共有一段长度相同的区间，该区间的方向箭头相反，其余标记一致。两图表示的总长度之差是多少？": 4000
            - 4000,
            "同一张信号图中，甲的总读数与背景分别为42和12，乙分别为38和4，各读数都用相同的相对单位表示。扣除各自背景后的两读数相差多少个单位？": abs(
                (42 - 12) - (38 - 4)
            ),
            "一张线性图的坐标自左向右递增，某转录区间的箭头从第150位指向第91位，首尾均计入区间。该区间共有多少个位置？": len(
                range(150, 90, -1)
            ),
            "一个真核基因的初始转录物长九百个核苷酸，成熟mRNA长七百五十个核苷酸。只考虑片段剪除且无其他长度改变。这一变化中共剪除了多少个核苷酸？": 900
            - 750,
            "甲乙两组总读数均为24个单位，各自背景依次为4和9个单位，采用同一尺度。扣除背景后甲组的读数是多少？": 24
            - 4,
            "甲乙两组总读数均为24个单位，各自背景依次为4和9个单位，采用同一尺度。甲乙两组的净读数相差多少？": (
                24 - 4
            )
            - (24 - 9),
            "某抽象多肽的两个相邻位置依次由具有三种和四种同义密码子的氨基酸占据，只考虑这两个位置且两处选择相互独立。能编码这一有序氨基酸对的密码子组合数是多少？": len(
                list(product(range(3), range(4)))
            ),
        }
    )


def test_fixed_lineages_and_chromosomal_origins():
    pairs = _crossover("AB", "ab", 1)
    four = ["AB", "ab", *pairs]
    err1 = _haploid_products("A", "a", 1)
    err2 = _haploid_products("X", "Y", 2)
    assert sorted(map(len, err1)) == [0, 0, 2, 2]
    assert "YY" in err2 and "YY" not in _haploid_products("X", "Y", 1)
    assert _division(4)["G1"] == _division(4)["MII_ana"]
    assert _division(3)["M_ana"][0] == 12
    heavy = _copy_labels(3)
    copies = sum(heavy.values())
    _expect_claims(
        {
            "某正常二倍体细胞中，甲和乙分别来自父母，大小形态相近，携带等位基因且减数分裂时可彼此联会。甲和乙是什么关系？": "同源染色体",
            "某正常二倍体细胞中，甲和乙分别来自父母，大小形态相近，携带等位基因且减数分裂时可彼此联会。复制后甲和乙组成一个四分体，它们共含多少条染色单体？": _division(
                1
            )["S_end"][2],
            "一张图中事件甲为联会后两条非姐妹染色单体互换对应区段，乙为两条非同源染色体交换片段。哪项属于染色体结构变异中的易位？": "乙",
            "一张图中事件甲为联会后两条非姐妹染色单体互换对应区段，乙为两条非同源染色体交换片段。甲发生后同一条染色体上的基因组合是否可能改变？": "可能"
            if pairs - {"AB", "ab"}
            else "不可能",
            "一个双杂合初级精母细胞的两条同源染色体分别带AB和ab，两个位点间仅有两条非姐妹染色单体发生一次互换，其余过程正常。四个精细胞中有几个保留原来的等位基因组合？": sum(
                x in {"AB", "ab"} for x in four
            ),
            "一个双杂合初级精母细胞的两条同源染色体分别带AB和ab，两个位点间仅有两条非姐妹染色单体发生一次互换，其余过程正常。产物中带有A和b的组合属于哪一类？": "重组型"
            if "Ab" in pairs
            else "亲本型",
            "某正常二倍体动物有多对同源染色体。图甲中，成对的同源染色体分别移向两极，各染色体仍有姐妹染色单体。图乙的细胞中没有成对同源染色体，着丝粒刚分裂。哪幅图所示时期可发生非同源染色体的自由组合？": "甲图",
            "某正常二倍体动物有多对同源染色体。图甲中，成对的同源染色体分别移向两极，各染色体仍有姐妹染色单体。图乙的细胞中没有成对同源染色体，着丝粒刚分裂。图乙的分离对象是什么？": "原来的姐妹染色单体",
            "某哺乳动物初级卵母细胞和初级精母细胞分别正常完成两次减数分裂，按教材模型不考虑异常。哪类细胞的分裂能使一个功能配子获得大部分细胞质？": "初级卵母细胞",
            "某哺乳动物初级卵母细胞和初级精母细胞分别正常完成两次减数分裂，按教材模型不考虑异常。一个初级精母细胞在变形前形成几个精细胞？": len(
                four
            ),
            "图示一个正常二倍体动物的精原细胞进入减数分裂，跟踪一条子细胞谱系，复制前核DNA含量为2C。第一次胞质分裂刚结束时，一个子细胞的核DNA含量是多少？": _division(
                1
            )["MII_meta"][1],
            "图示一个正常二倍体动物的精原细胞进入减数分裂，跟踪一条子细胞谱系，复制前核DNA含量为2C。第二次分裂前是否还要再把DNA复制到4C？": "不再复制",
            "某正常二倍体动物体细胞含8条染色体。甲乙细胞均含8条染色体和8个核DNA分子，甲未进入复制期，乙有两组子染色体正在分开。仅凭这两项数字能否把甲乙判为同一时期？": "不能",
            "某正常二倍体动物体细胞含8条染色体。甲乙细胞均含8条染色体和8个核DNA分子，甲未进入复制期，乙有两组子染色体正在分开。若甲为普通体细胞，乙来自正常精子形成过程，乙最可能处于哪一时期？": "减数第二次分裂后期",
            "精巢切片中，甲细胞含有清晰的四分体，乙细胞的染色体已移向两极且每极仍具有两套完整的染色体，动物为正常二倍体。哪个细胞一定处在减数分裂过程中？": "甲",
            "精巢切片中，甲细胞含有清晰的四分体，乙细胞的染色体已移向两极且每极仍具有两套完整的染色体，动物为正常二倍体。乙的分裂对精子形成有何作用？": "补充精原细胞",
            "二倍体动物体细胞有6条染色体。图中某细胞的着丝粒已分裂，含12条子染色体，细胞质尚未分开。这一图像符合哪个时期？": "有丝分裂后期",
            "二倍体动物体细胞有6条染色体。图中某细胞的着丝粒已分裂，含12条子染色体，细胞质尚未分开。此时每一极正常分得几条染色体？": _division(
                3
            )["M_ana"][0]
            // 2,
            "某哺乳动物卵巢中的一个细胞正进行不均等分裂，同源染色体分向两极，着丝粒未分裂。该细胞属于哪一类？": "初级卵母细胞",
            "某哺乳动物卵巢中的一个细胞正进行不均等分裂，同源染色体分向两极，着丝粒未分裂。胞质分裂后较小的细胞通常叫什么？": "第一极体",
            "某哺乳动物的精子与卵细胞各含11条核染色体，二者正常结合，忽略罕见的父系线粒体遗传。受精卵第一次复制前核内有几条染色体？": 11
            + 11,
            "某哺乳动物的精子与卵细胞各含11条核染色体，二者正常结合，忽略罕见的父系线粒体遗传。受精卵的线粒体DNA主要来自哪里？": "卵细胞",
            "某动物体细胞有16条染色体，雌雄配子均正常形成，受精卵发育为下一代。卵细胞通常有多少条染色体？": _division(
                8
            )["spermatid"][0],
            "某动物体细胞有16条染色体，雌雄配子均正常形成，受精卵发育为下一代。下一代的普通体细胞如何保持原物种染色体数？": "受精恢复后经有丝分裂维持",
            "某动物正常受精卵的核内有10对染色体，第一次DNA复制尚未开始，细胞质中还有线粒体。按教材计数，核内有几个双链DNA分子？": _division(
                10
            )["G1"][1],
            "某动物正常受精卵的核内有10对染色体，第一次DNA复制尚未开始，细胞质中还有线粒体。全细胞DNA分子数与核内计数相比怎样？": "更多",
            "同一个初级精母细胞的四个产物中，两枚各有两条第3号染色体，另两枚均缺失第3号染色体。只发生一次不分离。异常最可能发生在哪次分裂？": "减数第一次分裂",
            "同一个初级精母细胞的四个产物中，两枚各有两条第3号染色体，另两枚均缺失第3号染色体。只发生一次不分离。若无互换，异常分离的一对同源染色体分别带A和a，多出染色体的产物同时含哪两种等位基因？": "与".join(
                max(err1, key=len)
            ),
            "正常女性的卵细胞带一条X染色体，某次受精得到XYY合子。只考虑父方一次不分离，不考虑突变及受精后异常。异常精子携带哪种性染色体组成？": "两条Y",
            "正常女性的卵细胞带一条X染色体，某次受精得到XYY合子。只考虑父方一次不分离，不考虑突变及受精后异常。这次不分离更可能发生于哪个时期？": "减数第二次分裂后期",
            "图中着丝粒与标记位点之间发生一次非姐妹染色单体互换，一个次级精母细胞的两条姐妹染色单体分别带A和a。此时能否仅按标记不同就把两条单体判为非姐妹？": "不能",
            "图中着丝粒与标记位点之间发生一次非姐妹染色单体互换，一个次级精母细胞的两条姐妹染色单体分别带A和a。若这两条单体在第二次分裂中进入同一产物，该产物可同时带A和a吗？": "可以",
            "一个复制前有4条染色体的细胞核中，所有DNA双链都带标记。其后只用无标记原料完成两轮正常有丝分裂。第一次分裂结束后，每个子细胞含几条带标记的染色体？": _copy_labels(
                1, 4
            )[1, 0]
            // 2,
            "一个复制前有4条染色体的细胞核中，所有DNA双链都带标记。其后只用无标记原料完成两轮正常有丝分裂。第二次分裂后，四个细胞中共有几条染色体含原有标记？": _copy_labels(
                2, 4
            )[1, 0],
            "某二倍体体细胞复制前，一对同源染色体在对应位置分别有一个红点和一个绿点，复制后的各点均能分辨。复制结束而着丝粒尚未分裂时，细胞内有几个红点？": sum(
                _copy_labels(1).values()
            ),
            "某二倍体体细胞复制前，一对同源染色体在对应位置分别有一个红点和一个绿点，复制后的各点均能分辨。正常有丝分裂后期，每一极应得到什么标记？": "一红一绿",
            "一段转录图中，模板链从左到右为3′至5′，相应编码链从左到右为5′至3′，忽略RNA加工。形成的RNA若沿纸面从左向右读，其方向是什么？": "5′至3′",
            "一段转录图中，模板链从左到右为3′至5′，相应编码链从左到右为5′至3′，忽略RNA加工。该段编码链某位置为胸腺嘧啶，对应RNA位置是什么碱基？": "尿嘧啶",
            "一个双链均含氮15的DNA仅以氮14原料同步复制三次，按完整双链的密度区分轻、中、重带。中带分子数与轻带分子数之比为多少？": _ratio(
                heavy[1, 0], heavy[0, 0]
            ),
            "一个双链均含氮15的DNA仅以氮14原料同步复制三次，按完整双链的密度区分轻、中、重带。全部单链中仍含氮15的比例是多少？": F(
                sum(sum(k) * v for k, v in heavy.items()), copies * 2
            ),
            "某图中DNA模板左端为5′，右端为3′，图下方画出正在延长且与其配对的一段新链。聚合酶沿模板向哪一侧移动？": "向左",
            "某图中DNA模板左端为5′，右端为3′，图下方画出正在延长且与其配对的一段新链。新链上继续接入核苷酸的末端在哪里？": "左侧3′端",
            "某条染色体在复制前只有一个双链DNA分子，图上标有三个不同基因，另有大片未标作基因的区域。正常复制结束且着丝粒未分裂，该染色体含有几个双链DNA分子？": sum(
                _copy_labels(1).values()
            ),
            "标准遗传密码表中，某信使RNA读框内甲为编码氨基酸的密码子，紧接着的乙为UAG，翻译正常进行。甲和乙这两个三联体合计指定几个氨基酸？": 2
            - int("UAG" in {"UAA", "UAG", "UGA"}),
            "四倍体西瓜作母本，二倍体西瓜作父本，二者都产生正常减数分裂形成的配子。胚中的染色体组数是多少？": 4
            // 2
            + 2 // 2,
            "某二倍体植物体细胞中期通常有12条染色体，处理后部分细胞在下一个有丝分裂中期出现24条染色体。比较两个中期，异常细胞的染色体数是正常细胞的几倍？": F(
                24, 12
            ),
            "一张核型图中，第21号染色体有三条，其余常染色体和性染色体数正常。按人类体细胞正常核型比较，该细胞总染色体数为多少？": 2
            * 22
            + 3,
            "二倍体植物形成的配子带有a和B，由该配子直接发育的植株后来染色体整体加倍，忽略突变。按两个位点分别记录，最终基因型是什么？": "两位点均纯合的"
            + "".join(x * 2 for x in "aB"),
            "一份随机居民样本含2000人，其中有8名某病患者。另一份记录只来自多个患者家庭。随机居民样本给出的患病比例是多少？": F(
                8, 2000
            ),
        }
    )


def test_fixed_diploid_families_and_two_loci():
    single = _progeny("Aa", "Aa")
    mono = _progeny("Aa", "aa")
    possible = [gt for gt in ["AA", "Aa"] if "aa" in _progeny(gt, "aa")]
    assert possible == ["Aa"]
    double = list(_both_loci())
    test = list(_both_loci(right="aabb"))
    tinted = {g for g in _gametes("Aa", "Bb") if sum(x.isupper() for x in g) == 1}
    assert tinted == {"Ab", "aB"}
    assert _progeny("aa", "a") == Counter(aa=2)
    assert _progeny("Aa", "aa") == Counter(Aa=2, aa=2)
    assert _progeny("LL", "ss") == Counter(Ls=4)
    assert _pedigree_models(False, False, True, True) == {"AR"}
    assert "Y" not in _pedigree_models(False, True, True, True)
    assert "XD" in _pedigree_models(False, True, True, True)
    assert "XD" in _pedigree_models(False, True, False, False)
    assert _x_recessive("11", "0", "son") == 1
    assert _x_recessive("11", "0", "daughter", carrier=True) == 1
    _expect_claims(
        {
            "纯合黄粒豌豆与纯合绿粒豌豆正反交，子一代均为黄粒。假定种子颜色由胚的单对核基因控制且完全显性。哪一种粒色为显性？": "黄粒",
            "纯合黄粒豌豆与纯合绿粒豌豆正反交，子一代均为黄粒。假定种子颜色由胚的单对核基因控制且完全显性。若母本仍可能自花授粉，最直接影响什么判断？": "子代是否都来自指定杂交",
            "某同学假定高茎杂合子产生等量的两类配子，推算它与矮茎纯合子杂交时子代高矮各半，实际观察到98株高茎和102株矮茎。由配子类型推出预期比例属于哪一环节？": "演绎推理",
            "某同学假定高茎杂合子产生等量的两类配子，推算它与矮茎纯合子杂交时子代高矮各半，实际观察到98株高茎和102株矮茎。该结果对假说有何意义？": "与假说预期相符",
            "两个袋中均有等量的A球和a球。每次从两袋各随机取一个，记录组合后放回并混匀，两袋彼此独立。一次得到两个a球的概率为多少？": _fraction(
                single, "aa"
            ),
            "两个袋中均有等量的A球和a球。每次从两袋各随机取一个，记录组合后放回并混匀，两袋彼此独立。记录后放回的主要意义是什么？": "保持两类球的比例不变",
            "某二倍体植株的一对同源染色体分别带A和a，位点与着丝粒间未发生互换，减数分裂正常。两个等位基因随什么结构的分离进入不同子细胞？": "同源染色体",
            "某二倍体植株的一对同源染色体分别带A和a，位点与着丝粒间未发生互换，减数分裂正常。在形成的大量正常配子中，带a者预期占多少？": _recessive_frequency(
                {"Aa": 1}
            ),
            "一株紫花植物与隐性白花纯合子杂交，后代既有紫花又有白花。紫花对白花完全显性，单基因遗传且无突变。紫花亲本应为哪种类型？": "杂合子",
            "一株紫花植物与隐性白花纯合子杂交，后代既有紫花又有白花。紫花对白花完全显性，单基因遗传且无突变。若紫花亲本产生的两类配子等量且后代均存活，白花子代预期占多少？": _fraction(
                mono, "aa"
            ),
            "甲植株的A与a、B与b分别在两对同源染色体上。正常形成配子，无配子选择，两个位点独立遗传。大量配子中同时带a和b的概率是多少？": F(
                1, len(_gametes("Aa", "Bb"))
            ),
            "甲植株的A与a、B与b分别在两对同源染色体上。正常形成配子，无配子选择，两个位点独立遗传。非同源染色体的自由组合主要体现在哪个时期？": "减数第一次分裂后期",
            "两位点独立遗传，某花卉只有同时具有显性A和显性B时花瓣才显色，其余均白色。双杂合子自交，各基因型子代存活率相同。白色子代的理论比例是多少？": 1
            - F(sum(map(_present, double)), len(double)),
            "两位点独立遗传，某花卉只有同时具有显性A和显性B时花瓣才显色，其余均白色。双杂合子自交，各基因型子代存活率相同。子代中仅含A而不含B的个体会显色吗？": "不显色"
            if not _present("Aabb")
            else "显色",
            "双杂合子与双隐性纯合子杂交，两个位点独立且无选择。只含一种显性基因时呈粉色，同时含两种时呈红色，其余白色。粉色子代对应双杂合亲本的哪两类配子？": "各含一个显性标记的"
            + "与".join(sorted(tinted)),
            "双杂合子与双隐性纯合子杂交，两个位点独立且无选择。只含一种显性基因时呈粉色，同时含两种时呈红色，其余白色。粉色子代的理论比例是多少？": F(
                sum(("A" in g) != ("B" in g) for g in test), len(test)
            ),
            "虚拟花色图中，显性A使无色底物变黄，显性B使黄色中间体变紫，缺少相应显性基因时该步停止，起初无黄色中间体。基因型为aaBB的植株表现什么颜色？": "无色"
            if "A" not in "aaBB"
            else "紫色",
            "虚拟花色图中，显性A使无色底物变黄，显性B使黄色中间体变紫，缺少相应显性基因时该步停止，起初无黄色中间体。基因型为Aabb的植株表现什么颜色？": "黄色"
            if "A" in "Aabb" and "B" not in "Aabb"
            else "紫色",
            "某植物杂合子Aa自交，AA合子在萌发前死亡，Aa和aa全部存活，雌雄配子均等且随机结合。受精后、致死发生前，杂合子占多少？": _fraction(
                single, "Aa"
            ),
            "某植物杂合子Aa自交，AA合子在萌发前死亡，Aa和aa全部存活，雌雄配子均等且随机结合。萌发后的植株中，隐性纯合子占多少？": _fraction(
                _self({"Aa": 1}, discard="AA"), "aa"
            ),
            "Aa与aa正反交，大量后代中，Aa作母本时显隐各半，Aa作父本时全部隐性。已知A完全显性，无合子选择，仅考虑一种配子完全败育。哪种配子最可能败育？": "带显性基因A的雄配子",
            "Aa与aa正反交，大量后代中，Aa作母本时显隐各半，Aa作父本时全部隐性。已知A完全显性，无合子选择，仅考虑一种配子完全败育。哪项记录说明携带A的雌配子能够正常参与受精？": "Aa作母本时出现显性后代",
            "羊的有角性状由常染色体上的一对等位基因控制。AA两性均有角，aa均无角，Aa仅雄性有角。两只杂合羊交配，等位基因正常分离，随机受精，基因型与性别独立且子代均存活。随机取一只雌性子代，有角的概率是多少？": _fraction(
                single, "AA"
            ),
            "羊的某性状由常染色体上的一对等位基因控制。AA两性均有角，aa均无角，Aa只有雄性有角。两只杂合羊交配。同一基因型的雌雄个体表现不同，能否断定基因位于性染色体？": "不能",
            "研究记录中，甲依据染色体与遗传因子的行为相似提出定位假说，乙用果蝇眼色随性别传递的资料检验预测。甲提出假说时用到的主要推理是什么？": "类比推理",
            "研究记录中，甲依据染色体与遗传因子的行为相似提出定位假说，乙用果蝇眼色随性别传递的资料检验预测。乙的研究比单纯比较两种行为多提供了什么？": "具体性状传递与预测的比较",
            "果蝇白眼为伴X隐性，白眼雌蝇与红眼雄蝇交配，忽略突变和选择。雄性后代的眼色如何？": "全为白眼",
            "果蝇白眼为伴X隐性，白眼雌蝇与红眼雄蝇交配，忽略突变和选择。雌性后代是否携带白眼基因？": "全部携带",
            "两个纯系的性状完全显性。显性雌性与隐性雄性交配时子代全显性，反交时女儿显性、儿子隐性。只比较常染色体与伴X非同源区模型，无从性和选择效应。哪种模型能解释两次结果？": "伴X遗传",
            "两个纯系的性状完全显性。显性雌性与隐性雄性交配时子代全显性，反交时女儿显性、儿子隐性。只比较常染色体与伴X非同源区模型，无从性和选择效应。反交中儿子的X染色体由哪一方传来？": "隐性母方",
            "某家系中父亲患病、母亲正常，一名儿子正常，一名女儿患病。只考虑完全外显的单基因模型，排除突变。这组记录可否用伴Y遗传解释？": "不能",
            "某家系中父亲患病、母亲正常，一名儿子正常，一名女儿患病。只考虑完全外显的单基因模型，排除突变。若假设为伴X显性遗传，父亲的致病等位基因应传给谁？": "每个女儿",
            "某家系的父母均正常，却有一名患病女儿。只考虑常染色体、X或Y非同源区的单基因遗传，完全外显且无新突变。哪条记录最直接排除伴X隐性模型？": "患病女儿的父亲正常",
            "某家系的父母均正常，却有一名患病女儿。只考虑常染色体、X或Y非同源区的单基因遗传，完全外显且无新突变。若双亲均为常染色体隐性病的携带者，再生一个患病孩子的概率是多少？": _fraction(
                single, "aa"
            ),
            "某常染色体单基因性状的两种等位基因分别产生长带和短带。母亲只有长带，父亲只有短带。检出完全且无新突变。子女的条带组合应是什么？": "都有长带和短带",
            "某常染色体单基因性状的两种等位基因分别产生长带和短带。母亲只有长带，父亲只有短带。检出完全且无新突变。能否只依据片段长短确定哪种性状为显性？": "不能",
        }
    )


def test_fixed_capstone_joint_deductions():
    # Independent readings for mixed numerical and qualitative options in L5.
    g1 = _division(4)["MII_meta"]
    first = _haploid_products("A", "a", 1)
    second = _haploid_products("A", "a", 2)
    xx = {"AA": 1, "Aa": 1}
    same = _self({"Aa": 1})
    children = list(_both_loci())
    viable = [gt for gt in children if "AA" not in gt]
    colored = sum(map(_present, viable))
    second_parent = []
    for locus in ("bb", "Bb", "BB"):
        cross = list(_both_loci(right="aa" + locus))
        if F(sum(map(_present, cross)), len(cross)) == F(3, 8):
            second_parent.append(("aa" + locus, F(cross.count("aabb"), len(cross))))
    ((other, white),) = second_parent
    assert other == "aaBb"
    family = _self({"Aa": 1}, discard="aa")
    both = F(1, 25) * F(1, 16)
    assert _fraction(_equilibrium(5), "aa") * _fraction(_equilibrium(4), "aa") == both
    heavy = _copy_labels(3)
    assert _copy_labels(2) == Counter({(1, 0): 2, (0, 0): 2})
    growth = [30, 60, 120, 240]
    assert all(right == left * 2 for left, right in zip(growth, growth[1:]))

    def logistic(n):
        return n * (1 - F(n, 800))

    assert logistic(200) < logistic(400)
    assert logistic(200) / 200 > logistic(400) / 400
    assert all(logistic(400) > logistic(n) for n in range(801) if n != 400)
    _expect_claims(
        {
            "显微结构图中，甲为有细胞核的菠菜叶肉细胞，乙为没有核膜的蓝细菌。元素分析表显示两者都含碳、氮、磷。两者都可合成蛋白质，合成场所和上述化学证据各支持什么结论？": "都有核糖体，基本元素有共同之处",
            "甲为有核的酵母细胞，乙为无核膜的乳酸菌。二者摄取的某种糖只含碳、氢、氧，能使教材所示的还原糖检测呈阳性。若该糖只可能是葡萄糖或蔗糖，哪组判断成立？": "甲是真核细胞，糖为葡萄糖",
            "两种纯物质分别是葡萄糖和由常见氨基酸组成的多肽。甲的元素中含氮且双缩脲反应呈紫色。乙的斐林试剂检测记录为砖红色沉淀。甲的基本单位和乙的类别依次是什么？": "氨基酸、还原糖",
            "甲分子由甘油与三分子脂肪酸组成，乙分子由多种氨基酸连接并折叠形成。两份纯样品中哪一份具有较多肽键，哪一份更符合细胞中主要储能脂质的结构？": "乙有较多肽键，甲为脂肪",
            "花生子叶切片中可见苏丹Ⅲ染成橘黄色的颗粒。另两种储藏蛋白的氨基酸种类和数目均相同，一级结构却不同。颗粒的主要成分和两种蛋白的差别依次是什么？": "脂肪、氨基酸排列顺序",
            "某细胞组分的两种主要物质中，甲含核糖和尿嘧啶，乙由多条肽链构成。空白对照不显紫色，乙的双缩脲反应呈紫色。下列哪组判断最符合这两项证据？": "甲为RNA，乙含肽键",
            "胰腺细胞的分泌囊泡内装有消化酶，囊泡膜上有一段糖链朝向囊泡腔。囊泡与质膜完全融合后，消化酶和这段糖链各位于何处？": "酶在细胞外，糖链朝向细胞外",
            "分泌细胞的三张电镜图中，甲为附有核糖体的膜性管腔，乙为成摞扁平膜囊及小泡，丙为内膜形成嵴的双膜结构。某分泌蛋白经甲进入乙并运出细胞。加工、分拣该蛋白的乙和主要供应ATP的丙依次是什么？": "高尔基体、线粒体",
            "某动物细胞在低渗环境中短时间吸水，同时有总面积为8个单位的囊泡与质膜融合，另有5个单位的质膜内陷形成囊泡。忽略其他膜交换。质膜面积净变化和进水方式依次是什么？": f"增加{8 - 5}个单位、渗透作用",
            "有大液泡的活植物细胞置于某溶液中，忽略起始压强差，内外溶质均为同一种非电解质，短时间内溶质不透过原生质层，水分持续净流出，原生质层开始离开细胞壁。起初细胞液与外液相比如何，液泡随后怎样变化？": "细胞液浓度较低，液泡缩小",
            "分泌细胞逆浓度梯度摄取某种氨基酸，过程依赖转运蛋白和能量。随后，含消化酶的囊泡与质膜融合并释放内容物。摄取原料和释放酶分别属于什么运输方式？": "主动运输、胞吐",
            "同种中性小分子顺浓度梯度进入两组细胞，均依赖载体且不消耗细胞能量。两组温度和酸碱度均不同，测得细胞内某酶的催化速率不同。对运输方式和速率差异的判断何者合理？": "协助扩散，两个变量的作用尚无法分开",
            "肠上皮细胞利用钠离子顺电化学梯度移动提供的能量，借同一转运蛋白逆浓度梯度摄取葡萄糖。同一细胞还借囊泡释放蛋白质。两种有机物的运输依次属于哪一类？": "主动运输、胞吐",
            "课堂资料中酵母细胞只以葡萄糖为呼吸底物。甲时段不消耗氧且有乙醇和二氧化碳形成，乙时段只进行有氧呼吸。甲时段乙醇形成和乙时段氧被消耗的场所依次是什么？": "细胞质基质、线粒体内膜",
            "资料图中甲为不含线粒体却能进行有氧呼吸的原核细胞，乙为只进行乳酸发酵的人体成熟红细胞。只考虑葡萄糖的分解。按教材模型，谁能将氧气中的氧还原到水中，谁的呼吸不释放二氧化碳？": "甲还原氧，乙不释放二氧化碳",
            "细胞甲只进行酒精发酵，细胞乙只进行乳酸发酵。两者各消耗一分子葡萄糖，按教材净收支模型，谁释放二氧化碳，两者产生ATP的阶段有何共同点？": "仅甲释放，均只在第一阶段合成ATP",
            "某批果实贮藏期间只以葡萄糖为呼吸底物，同时进行有氧呼吸和酒精发酵。一段时间内共消耗氧气12毫摩尔，释放二氧化碳18毫摩尔。两种途径消耗的葡萄糖依次为多少毫摩尔？": (
                12 // 6,
                (18 - 12) // 2,
            ),
            "水淹使一株植物的根系缺氧，短时间内叶片仍受到正常光照。资料图将根细胞中大量ATP形成的膜与叶细胞中叶绿素所在的膜分别标出。根部受限的主要过程和叶片捕获光能的膜依次是什么？": "有氧呼吸、类囊体薄膜",
            "一片叶的二氧化碳供应保持不变，光照突然减弱，短时间内呼吸速率基本不变。按教材模型，在碳固定速率尚未明显改变而还原已减慢时，叶绿体中三碳化合物含量和NADPH生成速率如何变化？": "三碳化合物增加，NADPH生成减慢",
            "某叶片在光照强度甲时净二氧化碳交换量为零，仍有呼吸，光略增强时净吸收量上升。示踪图显示光合作用释放的氧来自水。甲点的含义和此时是否有光合放氧应如何判断？": "光补偿点，有光合放氧",
            "一片处于光补偿点的叶在二氧化碳供应稳定时突然增强光照，仍未达到光饱和点。假定呼吸不变、五碳化合物再生先加快而消耗暂未明显改变。五碳化合物的瞬时变化和稍后净气体交换如何？": "先增加，随后净吸收二氧化碳",
            "一张固定并染色的根尖装片中，甲细胞的着丝粒排在赤道板位置，乙细胞的子染色体正在移向两极。若二者来自同一类连续分裂的细胞，应怎样解释先后顺序及装片证据？": "甲所示时期在前，需用不同细胞推断顺序",
            "图中的甲乙细胞均已出现两组子核。甲的赤道板位置出现逐渐向四周扩展的细胞板，乙的细胞膜从中部向内凹陷。若二者分别取自洋葱根尖和动物组织，哪一项匹配？": "甲来自洋葱，乙来自动物，均处于分裂末期",
            "某二倍体植物体细胞有12条染色体。根尖细胞甲处于有丝分裂中期，细胞乙已分化为根毛细胞，未复制且无染色体数目变化。甲的核DNA分子数和乙出现特有结构的主要原因是什么？": f"{_division(6)['S_end'][1]}个、基因选择性表达",
            "某植物叶肉细胞恢复分裂，追踪其中一个核，核DNA含量由2C升至4C，之后形成两个各为2C的子核。最终只观察到细胞团。能确定发生了什么，能否据此认定全能性已完整体现？": "发生了DNA复制，尚缺完整植株证据",
            "同一二倍体植物中，甲组织有2C和4C两个核DNA含量峰，乙组织几乎只有2C峰且已高度分化。未观察到衰老标志，忽略异常倍性。哪项对峰值和衰老关系的解释合理？": "甲可含复制完成的细胞，乙的峰形不足以证明衰老",
            "某二倍体动物体细胞有8条染色体。同源染色体已分离，第一次胞质分裂刚结束，姐妹染色单体仍相连。一个正常次级精母细胞中的染色体数、核DNA分子数和下一次分离对象分别是什么？": f"{g1[0]}条、{g1[1]}个、姐妹染色单体",
            "同种哺乳动物的体细胞有20条染色体。一个初级精母细胞和一个初级卵母细胞分别正常完成减数分裂。按教材模型，每个成熟配子的染色体数及两类细胞产生的功能配子数依次是多少？": (
                _division(10)["spermatid"][0],
                len(first),
                1,
            ),
            "正常二倍体动物体细胞有12条染色体。图中一个初级精母细胞只有一对同源染色体在第一次分裂时移向同一极，第二次分裂正常。若带多余染色体的精子与正常卵细胞结合，精子和受精卵各有几条染色体？": (
                5 + len(max(first, key=len)),
                5 + len(max(first, key=len)) + 6,
            ),
            "某动物体细胞有三对染色体，图中精母细胞出现三个四分体。若此后分裂和受精均正常，图示细胞属于哪一类，形成的一个精子为受精卵提供多少条染色体？": f"初级精母细胞、{_division(3)['spermatid'][0]}条",
            "一个初级精母细胞形成的四个精细胞中，两枚各有一条第5号染色体，一枚有两条，一枚没有。仅考虑一次不分离，无互换。异常发生在哪次分裂，带两条者与正常卵结合后合子中该号染色体有几条？": f"第二次分裂、{max(map(len, second)) + 1}条",
            "一批豌豆中AA和Aa植株各占一半，每株只自交且贡献相同数量的子代。A对a完全显性，无选择或突变。若另一批相同亲本随机交配且雌雄配子比例相同，自交和随机交配两批子代隐性表型比例依次为多少？": (
                _fraction(_self(xx), "aa"),
                _fraction(_cross_pool(xx), "aa"),
            ),
            "花色由一对等位基因控制，紫花基因A对白花基因a完全显性。等量的两类纯合亲本混合自交所得后代全为纯合子，同样的亲本若随机交配，雌雄两方配子中A均占一半，无选择。随机交配后杂合子占多少，杂合子自交后白花占多少？": (
                _fraction(_cross_pool({"aa": 1, "AA": 1}), "Aa"),
                _fraction(same, "aa"),
            ),
            "两位点独立遗传，AaBb自交，含显性A且含显性B者为紫花，其余为白花。雌雄配子各自的四种类型均等量，随机受精。基因型含AA的合子均在开花前死亡，其余均存活到开花。存活的植株中紫花和白花的理论数量比是多少？": _ratio(
                colored, len(viable) - colored
            ),
            "花色由独立遗传的两对基因决定，必须同时含显性A和显性B才能显色。AaBb与一株已知A位点为aa的植株杂交，各基因型子代存活率相同，显色子代的理论比例为3/8。另一亲本的基因型和子代双隐性纯合子的比例依次是什么？": f"B位点杂合的{other}、{white}",
            "某位点有A、a和b三种等位基因，另一独立位点有D和d。两株基因型均为AaDd的植株杂交，含AA的合子致死，其余均存活，无突变或配子选择。仅同时含A和D的存活个体显色。后代能否出现b，存活个体中显色者占多少？": f"不能、{F(colored, len(viable))}",
            "某XY型动物群体在同一基因座上有三种等位基因。图中一只雄性在X、Y染色体的同源区段各带一种不同的等位基因，分别为甲和乙。若该位点与性别决定区之间无互换且无突变，父方传给女儿和儿子的等位基因依次是什么？": "女儿得甲，儿子得乙",
            "果蝇白眼为伴X隐性，白眼雌蝇与红眼雄蝇杂交，雌雄子代数量相近，各类子代存活率相同。子一代中红眼雌蝇和白眼雄蝇再交配。子二代雌蝇和雄蝇中白眼各占多少？": (
                _x_recessive("01", "1", "daughter"),
                _x_recessive("01", "1", "son"),
            ),
            "甲病为常染色体隐性病，乙病为伴X隐性病，二者独立且完全外显。女方双亲均为甲病携带者，女方不患甲病且为乙病携带者，男方为甲病携带者且不患乙病。已知子代是儿子，两病兼患的概率是多少？": _fraction(
                family, "Aa"
            )
            * _fraction(same, "aa")
            * _x_recessive("01", "0", "son"),
            "某大群体中两种常染色体隐性性状的相关位点分别处于哈代–温伯格平衡，且两位点自由组合、彼此独立。两种隐性表型频率分别为1/25和1/16。随机抽取一人同时表现两种隐性性状的概率，与两个双杂合亲本所生子女同时表现两种隐性性状的概率依次是多少？": (
                both,
                F(children.count("aabb"), len(children)),
            ),
            "甲种动物采用XY型性别决定，乙种采用ZW型。两者都有一种只位于X或Z非同源区的隐性性状。甲种儿子的X和乙种女儿的Z分别来自哪一方？": "甲来自母方，乙来自父方",
            "历史资料已将某细胞的遗传信息与双链DNA联系起来。一个双链均含重氮的DNA仅用轻氮原料复制两轮，未拆开双链的离心图只出现中带和轻带，含量相等。若不考虑其他来源，哪种模型和哪一结构特征能共同解释这些结果？": "半保留复制，两条链可分别作模板",
            "在转录区间内，DNA模板链从左到右为3′至5′，编码链与它反向平行。若转录从左向右进行，不计加工，RNA从左向右的方向及其碱基相对编码链的变化是什么？": "5′至3′，相应位置的T换为U",
            "一个双链DNA分子有100个碱基对，其中腺嘌呤共30个。该分子正常复制两轮，无突变。两轮累计需要多少个含胞嘧啶的脱氧核苷酸，这种原料是否属于合成RNA的直接原料？": f"{(100 - 30) * (sum(_copy_labels(2).values()) - 1)}个，不属于",
            "一个双链DNA分子上有五个互不重叠的基因，两条亲代单链均带标记。只用无标记原料连续复制三轮，不发生突变。含亲代标记的双链分子数与全部分子上这五个基因的拷贝总数依次为多少？": (
                heavy[1, 0],
                5 * sum(heavy.values()),
            ),
            "某翻译示意图中，核糖体从一条mRNA上依次读取九个编码氨基酸的密码子，随后读到UAA。忽略翻译后加工。该段共接入几个氨基酸，常规终止时是否需要携带额外氨基酸的tRNA与UAA配对？": f"{len(range(9))}个，不需要",
            "同一植株的两类细胞具有相同的某酶编码序列和终止密码子，甲中该基因转录本丰富，乙中转录本少且相关染色质较致密。该表达差异能在多次细胞分裂后保持。哪一解释与资料相符？": "可能有表观遗传调控，酶量差异可影响代谢",
            "甲乙细胞具有同一个完整基因，甲能翻译出由80个氨基酸组成的初始多肽，乙中未检出相应mRNA。只计从起始密码子到一个终止密码子的连续区段，忽略内含子。双链DNA至少有多少个碱基，能否据此认定乙已缺失该基因？": f"{2 * 3 * (80 + 1)}个，不能",
            "两份同一无性系植物材料的某基因序列相同。遮阴组相关染色质更致密，转录水平和叶片色素含量均较低。尚未获得后代资料。哪项结论符合现有证据？": "染色质状态与转录差异相关，跨代保持性尚不明确",
            "某植物群体中，甲个体的连续编码区插入一个碱基，乙个体的一段染色体按相反方向重新排列且总长度不变。若甲的变异可遗传且使其在当地留下更多可育后代，怎样区分变异层次和后果？": "甲可能移码，乙为倒位，选择可改变变异频率",
            "一组体细胞的增殖调控记录显示，甲的某基因出现碱基替换，乙的两条非同源染色体互换区段，丙仅检出正常的原癌基因。应怎样解释这三份记录？": "甲为基因突变，乙为易位，丙的证据不足以判定癌变",
            "短跑后某同学心率加快，肌细胞周围液体中代谢产物浓度暂时升高，休息后逐渐恢复。按正常生理调节模型，直接包围肌细胞的液体和运动时使心跳加快的自主神经分别是什么？": "组织液、交感神经",
            "等体积的甲缓冲液和乙清水接受等量酸后，甲的pH降低0.2，乙降低2.0。继续增加酸量时甲的pH也明显下降。初次两者pH下降值之比及后续记录说明什么？": f"1比{F(2) / F('0.2')}，缓冲能力有限",
            "兴奋性神经元甲的轴突末梢与乙构成典型化学突触。甲的轴突膜电位迅速上升，随后突触间隙出现递质，乙膜发生去极化。甲上升阶段的主要离子运动和跨突触信号转换依次是什么？": "钠离子内流，电信号转化为化学信号再转化为电信号",
            "在一段离体神经纤维中点施加有效刺激，两侧均记录到动作电位。其静息期和动作电位快速上升期，推动电位形成的主要离子通道电流分别是什么？": "钾离子外流、钠离子内流，均为协助扩散",
            "脊髓反射弧中甲神经元经典型化学突触与乙神经元相连。甲的两个轴突记录点同时处于相同电位，随后乙膜电位改变。大脑可对该反射施加调节。若仪器只测两记录点的电位差，哪项推断正确？": "读数可为零，不能因此排除有兴奋传向乙",
            "一组资料中，甲信号在突触前膜释放，跨过狭窄间隙作用于后膜。乙信号由小肠黏膜产生，经血液运输促进胰液分泌。两者依次可能是什么，靶细胞识别它们的共同条件是什么？": "神经递质、促胰液素，均需相应受体",
            "两条调节通路中，甲为大脑皮层调节低级排尿中枢，乙为下丘脑调节垂体、垂体再调节甲状腺。乙通路末端激素升高后，上游两处相关激素分泌减少。两条通路的共同特点和乙中特有的这段回调分别是什么？": "分级调节、负反馈",
            "一份简图中，甲为垂体释放的促甲状腺激素，乙为甲状腺激素。若乙含量短暂升高且反馈正常，甲直接作用于什么细胞，甲的分泌量随后如何变化？": "甲状腺细胞、减少",
            "餐后半小时血糖暂时升高，随后逐渐回落。同一观察期内产热量与散热量始终相等。哪组判断能同时解释血糖调节与体温记录？": "胰岛素促进葡萄糖利用，体温可保持相对稳定",
            "某花粉过敏者曾对该花粉发生免疫应答，再次接触后很快出现流泪等症状。按教材的抗体介导模型，先前分泌相关抗体的细胞及这次反应的类别分别是什么？": "浆细胞、过敏反应",
            "免疫图中甲细胞能分泌特异性抗体，但不能特异性识别抗原。乙细胞能识别并接触相应靶细胞，使其裂解。按教材模型，两者的名称依次是什么？": "浆细胞、细胞毒性T细胞",
            "甲的记录显示初次接触抗原后出现记忆细胞，再次接触相同抗原时抗体水平更快升高。乙仅得到外来抗体，随后抗体水平逐渐下降。两份记录各能支持哪种获取特异性保护的方式？": "甲为主动免疫，乙为被动免疫",
            "甲资料显示婴儿获得母体转移的抗体，乙资料显示受体的免疫细胞识别并损伤移植组织。关于抗体的来源和组织损伤的原因，哪项解释妥当？": "甲属被动免疫，乙涉及对异体抗原的识别",
            "燕麦胚芽鞘受左侧单向光照。尖端感光后，右侧生长素多于左侧，两侧浓度均在随浓度上升而促进伸长增强的范围内。哪一侧的尖端下部伸长较快，胚芽鞘向哪侧弯曲？": "右侧伸长较快，向左弯曲",
            "相对于各自未添加激素的对照，同一浓度的生长素使某植物根的伸长变慢、茎的伸长加快。该植物种子的萌发又受到赤霉素促进、脱落酸抑制。两组结果分别说明什么？": "器官敏感性有差异，两激素对萌发作用相抗衡",
            "幼茎示意图显示，倒置后生长素仍由形态学上端运往形态学下端。另有一种人工合成、具有类似调节作用的物质。前者的运输特点和后者的分类应如何判断？": "主动的极性运输，植物生长调节剂",
            "同一块面积为5公顷的封闭草地，连续四年同一季节记录到某种草食动物的数量依次为30、60、120、240只。若普查无遗漏，这段资料符合哪种理想增长形式，第四年种群密度是多少？": f"J型增长，每公顷{growth[-1] // 5}只",
            "某封闭种群遵循连续的逻辑斯谛增长模型，环境容纳量稳定为800只。甲、乙两次观察时种群数量分别是200只和400只。比较这两个时刻的瞬时增长速率和单位个体增长率，哪项成立？": "乙的增长速率较大，甲的单位个体增长率较大",
            "弃耕地保留土壤和种子。数年观察中，灌木增多后草本受光减少，草本的生物量下降，两者争夺光照。该地的演替类型和两类植物的种间关系分别是什么？": "次生演替、种间竞争",
            "一片林地火灾后仍保留原有土壤。恢复过程中，鸟甲主要在树冠捕食，鸟乙主要在下层灌丛觅食。两种鸟都吃昆虫。哪项判断同时符合演替起点和资源利用记录？": "次生演替，两种鸟的取食空间分化",
            "某弃耕地演替初期的草本被田鼠取食。田鼠从草本获得的摄入能量为300千焦，其中60千焦随粪便排出。不计其他食源。田鼠同化量和粪便中这部分能量的原同化者分别是什么？": f"{300 - 60}千焦、草本植物",
            "某草地一年内生产者同化能量为8000千焦。植食动物只取食这些生产者，共摄入1600千焦，粪便带走400千焦，呼吸散失700千焦。两营养级间的能量传递效率和植食动物用于生长、发育和繁殖的能量依次是多少？": (
                F(1600 - 400, 8000),
                1600 - 400 - 700,
            ),
            "一年内某食物链第一营养级同化量为5000千焦，第二营养级摄入1000千焦、粪便能量250千焦。碳由第一营养级进入第二营养级。两级间能量传递效率及该过程碳的主要载体依次是什么？": f"{F(1000 - 250, 5000) * 100}%、有机物",
            "农业生态系统中部分秸秆被动物利用，其余有机残余物经分解后可为植物提供无机营养。与直接弃置相比，更多有机物被利用。能否据此断定相邻营养级的同化量之比提高，能否认为能量像碳一样循环？": "两者都不能",
            "两处湿地的食物网遭受同等强度的短期干扰。甲湿地群落结构与生产者固定的碳量偏离原状较小，乙偏离较大却更早恢复原状。若只比较记录的两种稳定性指标，哪项判断合理？": "甲抵抗力较强，乙恢复力较强",
            "一份食品成分图中，甲为酵母菌酒精发酵的含两个碳原子的有机产物，乙为某氨基酸，微生物可以利用乙的碳和氮元素。甲的名称以及乙可承担的营养作用分别是什么？": "乙醇、兼作碳源和氮源",
            "教材的分类图中，甲表示一种物质可以同时提供碳和氮，乙表示不同对象的存活比例出现差异，丙用不同颜色显示反应类型。哪一组概念最能解释乙和丙的不同作用？": "乙体现选择，丙体现鉴别",
            "生物展板中，甲图用两种颜色区分微生物的反应特征，未标物种名称。乙图显示一个已分化植物细胞产生能分裂的细胞团，资料到此为止。两图各能直接支持什么？": "甲能区分反应类型，乙支持恢复分裂",
            "工程资料甲显示目标代谢物主要位于菌体外的液体中，乙显示一团分化程度较低的植物细胞形成根和芽。甲的目标物应归入哪类，乙体现什么细胞变化？": "胞外代谢产物、再分化",
            "甲图中一个植物融合细胞发育成完整植株，乙图中一群动物细胞数量进入平台期，细胞间广泛接触。哪项能区分发育潜能与群体增殖证据？": "甲支持全能性得到体现，乙可能存在接触抑制",
            "某杂交瘤细胞群具有两类亲本标记，数量记录显示其持续增殖，但尚无分泌物与目标抗原相互作用的记录。哪一组结论恰好符合现有证据？": "支持具有双亲成分，特异性结合尚未证实",
            "两种植物体细胞的染色体数都是16条，图示融合细胞有32条，所有染色体均保留。动物细胞图中只见一个群体能持续增殖。能否仅据总条数确认是异源融合，能否仅据增殖确认能分泌特定抗体？": "两项都不能",
            "环形双链DNA的概念图中，甲为与转录起始有关的区域，乙表示限制酶作用位置处糖磷酸骨架出现断点。甲的名称和乙的化学键变化依次是什么？": "启动子、磷酸二酯键断开",
            "两张环形图的总长度都为六千个碱基对，甲乙图间某一区段的方向箭头相反。把图上的整圆按三个不同的点分成若干段。能否仅由总长区分箭头方向，整圆分为几段？": "不能，3段",
            "甲乙两幅细胞图都有某DNA的特征标记，只有乙图同时给出该标记与染色体的位置关系，清楚显示它位于染色体内。甲没有任何定位记录。能否确认甲中标记位于染色体上，能否仅由乙图确认已有相应蛋白质？": "两项都不能",
            "一种真核细胞中某基因的初始转录本有1200个核苷酸，成熟mRNA有900个核苷酸，长度变化只来自剪接。未提供蛋白质测量。共去除多少个核苷酸，能否由此证实已有相应功能蛋白？": f"{1200 - 900}个，不能",
            "某组分具有DNA特征反应，背景对照无相同信号。结构图中一条链从左到右为3′至5′，与它互补的新链正在延长。按常规DNA合成模型，新链的延伸端和游离脱氧核苷酸的作用是什么？": "右侧3′端、提供合成原料",
            "课本的理想倍增模型从一个双链分子开始，每轮分子数翻倍。三轮后图中若干等长线性分子在同一位置形成一条带。分子总数是多少，能否由条带位置证明这些分子的碱基序列相同？": f"{sum(_length_classes(3).values())}个，不能",
            "示意图中甲乙为构象相同的线性双链DNA，长度分别为三百和六百个碱基对，处在同一凝胶且分辨充分。若只看每条互补新链的合成方向和条带距离，哪项相符？": "新链沿5′至3′延长，甲迁移更远",
        }
    )


def test_fixed_additional_contexts():
    _expect_claims(
        {
            "某游离氨基酸的侧链上另有一个氨基而没有羧基，主链有一个氨基和一个羧基。该分子的氨基数与羧基数之比是多少？": (
                1 + 1,
                1,
            ),
            "在同一标尺下追踪两粒随细胞质流动的叶绿体。甲在六秒内走过三格，乙在八秒内走过四格。两段平均速率之比是多少？": (
                F(3, 6) * 2,
                F(4, 8) * 2,
            ),
            "同一批葡萄糖的碳原子都有标记，按葡萄糖完全氧化的总反应统计，忽略中间物质的暂存和交换。每消耗一分子葡萄糖，最终有多少个带标记的碳原子进入二氧化碳？": 2
            * 3,
            "两份组织均把葡萄糖完全转化为教材所列的无氧呼吸终产物。甲产生四分子乙醇，乙产生四分子乳酸。两份组织消耗的葡萄糖分子数依次是多少？": (
                4 // 2,
                4 // 2,
            ),
            "某组织只以葡萄糖为呼吸底物，只考虑有氧呼吸与酒精型无氧呼吸。记录到耗氧六毫摩尔并释放二氧化碳十毫摩尔，两条途径消耗的葡萄糖物质的量之比为多少？": (
                6 // 6,
                (10 - 6) // 2,
            ),
            "某组织一小时内消耗氧气十毫摩尔，释放二氧化碳八毫摩尔，忽略气体溶解和其他过程。按二氧化碳释放量与耗氧量之比计算的呼吸商是多少？": F(
                8, 10
            ),
            "一片叶在光下每小时净吸收五毫克二氧化碳，呼吸同时每小时释放三毫克二氧化碳。只计光合和呼吸，两速率保持三小时。这段时间光合作用共固定多少毫克二氧化碳？": (
                5 + 3
            )
            * 3,
            "弱光区内叶片总光合速率与光强成正比。处理后比例系数不变，呼吸速率降至原来的一半。处理前后呼吸速率均不随光强改变，新旧补偿点都在弱光区。新补偿光强是原值的多少？": F(
                1, 2
            ),
            "一株植物在一天中的三个时段合计净吸收二十毫摩尔二氧化碳，其余时段合计净释放八毫摩尔二氧化碳。忽略其他碳交换，全天净增加多少毫摩尔碳原子？": 20
            - 8,
            "同步分裂的一批细胞在第零、第十二、第二十四小时各完成一次有丝分裂。若每个周期的分裂期为一小时，间期占一个周期的几分之几？": F(
                (24 // 2) - 1, 24 // 2
            ),
            "某动物的体细胞通常有8条染色体。正常有丝分裂后期，姐妹染色单体均已分开，胞质尚未分开。按教材计法，整个细胞的染色体、核DNA分子和染色单体数依次是多少？": _division(
                8 // 2
            )["M_ana"],
            "同一区域中三个互不重叠的视野分别记录到100、200、300个完整细胞，其中分裂期细胞依次为10、20、15个。把本次记录的全部细胞合并，分裂期细胞占比是多少？": F(
                10 + 20 + 15, 100 + 200 + 300
            ),
            "正常二倍体细胞群的核DNA含量分布有2C和4C两峰。仪器误把两个2C细胞的信号相加，合记为一个事件。与两个细胞分别记录相比，哪一项直接偏高？": 2
            + 2,
            "某组织一周内只有分裂和凋亡会改变细胞数量，期初和期末细胞数相同。若期间凋亡了八百个细胞，正常一分为二的细胞分裂共发生多少次？": 800
            // (2 - 1),
            "某正常二倍体动物体细胞有十二条染色体。一个初级精母细胞中各对同源染色体均已联会，尚未分开。此时有几个四分体和几条染色单体？": (
                12 // 2,
                _division(12 // 2)["MI_ana"][2],
            ),
            "某对同源染色体联会时，仅两条非姐妹染色单体在对应位置交换等长片段。若两条染色单体原来分别带红蓝和黄绿标记，交换点位于两标记之间，互换后这两条单体的标记如何组合？": "与".join(
                sorted(_crossover("红蓝", "黄绿", 1))
            ),
            "一个初级精母细胞中，一对同源染色体的标记为Ab和aB。两标记之间只有一次互换，涉及两条非姐妹染色单体。只考察这两个标记，四个精细胞中有几类不同组合？": len(
                {"Ab", "aB"}.union(_crossover("Ab", "aB", 1))
            ),
            "二倍体动物的一个初级精母细胞原有三对同源染色体。第一次减数分裂结束且胞质已分开，第二次分裂尚未开始。正常情况下每个子细胞含几条染色体和几个核DNA分子？": _division(
                3
            )["MII_meta"][:2],
            "三个初级卵母细胞和两个初级精母细胞都正常完成两次减数分裂。按每个初级卵母细胞形成一个卵细胞的模型，共得到几个卵细胞和几个精细胞？": (
                3 * 1,
                2 * len(_haploid_products("A", "a")),
            ),
            "一条曲线记录每个细胞的核DNA量，初级精母细胞在第一次分裂中期为4C。正常减数第二次分裂后期，一个尚未发生胞质分裂的细胞含多少核DNA？": _division(
                1
            )["MII_ana"][1],
            "睾丸固定切片中，甲的同源染色体正在联会，乙的姐妹染色单体已经分开。哪项能依据这两幅静态图像直接作出判断？": "甲处于减数第一次分裂前期",
            "正常二倍体动物的体细胞有六条染色体。一个精子形成过程中的细胞只有三条染色体，着丝粒在赤道板上排列，每条有两条染色单体。最符合哪个时期？": "减数第二次分裂中期"
            if _division(3)["MII_meta"] == (3, 6, 6)
            else "",
            "某二倍体动物受精卵的核染色体共三十条，受精前雌雄配子均正常。只统计受精卵第一次复制前来自精子的核染色体，有多少条？": _division(
                30 // 2
            )["spermatid"][0],
            "甲物种正常体细胞有二十四条染色体。若错误地把受精过程画成两个普通体细胞的细胞核直接合为一个核，且不减少染色体，图中核染色体数会比正常受精卵多多少条？": 24
            * 2
            - 2 * _division(12)["spermatid"][0],
            "某动物受精卵在首次核DNA复制前有十六条染色体。复制结束后到第一次有丝分裂中期，一个细胞内的染色体数和核DNA分子数分别是多少？": _division(
                8
            )["S_end"][:2],
            "一个初级精母细胞正常产生两个次级精母细胞，其中一个次级精母细胞内有一对姐妹染色单体在分离后移向同一极。其余过程正常，四个精细胞中核染色体数正常、多一条、少一条的分别有几个？": tuple(
                sum(len(v) == n for v in _haploid_products("A", "a", 2)) for n in (1, 2, 0)
            ),
            "一个含一条X染色体的正常卵细胞与一个异常精子结合，合子中仅有一条性染色体，为X染色体。忽略受精后的染色体丢失，原精子中含多少条性染色体？": len(
                "X"
            )
            - len("X"),
            "一个含六条染色体的体细胞处于复制前，核DNA双链均带标记。随后只以无标记原料连续有丝分裂两轮，无互换或标记丢失。第二轮结束后四个子细胞合计有多少个核DNA分子带标记？": sum(
                v for pair, v in _copy_labels(2, 6).items() if any(pair)
            ),
            "一个初级精母细胞中，一对同源染色体上各有一个可辨位点，一条带红标记，另一条带绿标记。复制后标记也加倍，忽略互换。第一次减数分裂完成后，带红标记的子细胞有几个红点和几个绿点？": (
                _division(1)["MII_meta"][2],
                0,
            ),
            "豌豆的高茎对矮茎完全显性。杂交记录中高茎亲本提供花粉，结果实的矮茎亲本核基因型为dd，子代中出现正常发育的矮茎植株。若亲本记录无误且无突变，高茎亲本是哪类个体？": "杂合父本"
            if [p for p in ("DD", "Dd") if _progeny("dd", p)["dd"]] == ["Dd"]
            else "",
            "甲桶有三个A球和一个a球，乙桶有一个A球和三个a球。分别随机摸取一球，两次独立，每个球等可能。摸到一大写一小写的概率是多少？": _fraction(
                _progeny("AAAa", "Aaaa"), "Aa"
            ),
            "某二倍体植物一对核基因为Aa，两类配子存活机会相同，正常形成配子。若观察到一千个花粉粒，按分离定律预期其中含A的有多少个？": 1000
            * F("Aa".count("A"), len("Aa")),
            "花色由一对常染色体等位基因控制，红花对白花完全显性。红花与白花植株杂交，子代有红花和白花。两株红花子代相互杂交，若等位基因正常分离、随机受精且无选择，白花比例预期为多少？": _fraction(
                _progeny("Aa", "Aa"), "aa"
            ),
            "某二倍体生物的核基因型为AaBbCc，三对基因分属三对同源染色体。正常减数分裂产生大量配子，若只统计带a的类型，可有几种不同的标记组合？": sum(
                g.startswith("a") for g in _gametes("Aa", "Bb", "Cc")
            ),
            "两对独立遗传的基因决定花色，只有同时含显性基因A和B时开紫花，其他均为白花。双杂合植株自交，各基因型子代存活率相同。随机选一株紫花子代，它在两个位点都杂合的概率是多少？": _fraction(
                Counter(v for v in _both_loci() if "A" in v and "B" in v), "AaBb"
            ),
            "AaBb与aabb杂交，两对基因独立遗传，各基因型子代存活率相同。若含有显性基因A的都为红色，其余中含显性基因B的为黄色，没有显性基因的为白色，子代红黄白之比是多少？": _ratio(
                *(
                    sum(
                        (0 if "A" in z else 1 if "B" in z else 2) == i
                        for z in _both_loci("AaBb", "aabb")
                    )
                    for i in range(3)
                )
            ),
            "无色前体经酶甲作用变成黄色物质，再经酶乙作用变为红色。两酶分别要求显性基因A和B存在，两对基因独立。AaBb与aaBb杂交，子代均存活，预期红色个体占多少？": F(
                sum("A" in z and "B" in z for z in _both_loci("AaBb", "aaBb")), 16
            ),
            "Aa与Aa杂交，AA在胚胎期致死，Aa和aa均存活。若最初形成六百个合子，按理论比例估计，最终存活的杂合子有多少个？": 600
            * _fraction(_progeny("Aa", "Aa"), "Aa"),
            "某植物的Aa个体产生的带a花粉全部不育，带A花粉和两类雌配子均正常。若该个体自交，所有合子均能发育成熟，成熟子代中杂合子的理论比例是多少？": _fraction(
                _progeny("Aa", "A"), "Aa"
            ),
            "某动物有角性状由常染色体基因控制，AA在雌雄中都有角，Aa仅雄性有角，aa均无角。两个杂合子交配，雌雄后代各占一半，各基因型后代存活率相同，随机取一只后代有角的概率是多少？": _fraction(
                _progeny("Aa", "Aa"), "AA"
            )
            + _fraction(_progeny("Aa", "Aa"), "Aa") / 2,
            "果蝇白眼是伴X隐性性状，杂合红眼雌蝇与白眼雄蝇交配。雌雄子代各占一半，各类子代存活率相同，随机取一只子代是白眼雌蝇的概率为多少？": _x_recessive(
                "01", "1", "daughter"
            )
            * F(1, 2),
            "已知果蝇眼色基因只位于X染色体的非同源区，红眼对白眼完全显性。白眼雌蝇与红眼雄蝇交配，子一代中红眼个体的性别组成如何？": "全部为雌性"
            if _x_recessive("11", "0", "son") == 1 and _x_recessive("11", "0", "daughter") == 0
            else "",
            "某性状仅由Y染色体非同源区上的等位基因控制，携带者均表现，忽略突变。表现该性状的男子有两个儿子和三个女儿。子女中表现该性状的有几人？": sum(
                s == "Y" for s in ["Y"] * 2 + ["X"] * 3
            ),
            "双亲均不表现某单基因性状，却有女儿表现该性状。只考虑常染色体与性染色体非同源区的完全显隐性遗传，无突变且完全外显。哪种模型相符？": "常染色体隐性"
            if _pedigree_models(False, False, True, True) == {"AR"}
            else "",
            "某常染色体位点的两个等位基因分别呈长带和短带，都能检出且分辨清晰。母亲只有长带，父亲有长短两条带。正常遗传下，子代显示两种带的概率是多少？": _fraction(
                _progeny("LL", "Ls"), "Ls"
            ),
            "某幅示踪统计图将全部信号按甲乙两区分配，总计一千个相对单位，甲区有八百六十个。若没有其他区域，乙区所占比例为多少？": F(
                1000 - 860, 1000
            ),
            "某直线形双链DNA片段含八个碱基对，其中三对为鸟嘌呤与胞嘧啶配对，其余为腺嘌呤与胸腺嘧啶配对。两链之间共有几个氢键？": sum(
                3 if b == "G" else 2 for b in "G" * 3 + "A" * (8 - 3)
            ),
            "图中只标出转录模板上的三个碱基，按纸面由左至右为5′-TGC-3′。对应的RNA片段按5′到3′书写应是什么？": "5′-"
            + _transcription("TGC"[::-1])
            + "-3′",
            "一个双链均含氮15的DNA分子，随后只用含氮14的原料完成四轮半保留复制。若完整双链按密度分带，中带分子占全部分子的比例是多少？": F(
                sum(v for p, v in _copy_labels(4).items() if sum(p) == 1),
                sum(_copy_labels(4).values()),
            ),
            "示意图中一个复制区段的模板按纸面从左到右标为3′到5′，新链与其反向平行。若聚合酶在这条模板上连续合成互补链，延伸点位于新链哪一端、向何方移动？": _chain_extension(
                (3, 5)
            ),
            "一个真核核基因的初始转录物含三段依次保留的序列，长度分别为九十、一百二十和六十个核苷酸，中间另有两段在剪接时去除。若忽略其他加工，成熟分子的长度是多少？": sum(
                (90, 120, 60)
            ),
            "标准遗传密码中，某个肽链内部的密码子按5′到3′写作GCA。按严格互补配对、不考虑摆动，若反密码子也按5′到3′表示，应写成哪一项？": "5′-"
            + _transcription("GCA"[::-1])
            + "-3′",
            "同一条成熟mRNA上有六个核糖体，图示时其中两个已接近终止位点，其余仍在延伸。若每个都完成当前这一次翻译，无新的核糖体加入，最终会释放几条完整肽链？": 2
            + (6 - 2),
            "某肽链原来有八十个残基。一次碱基替换使编码第十八个残基的密码子变成同读框终止密码子，起始位置不变，采用标准遗传密码。新的初生肽链含几个残基？": len(
                range(1, 18)
            ),
            "某正常二倍体植物一个有丝分裂中期细胞有十条染色体。另一细胞在有丝分裂后期有二十条，未完成胞质分裂。仅据这两个数字，应怎样判断？": "后期的正常暂时加倍即可解释"
            if _division(5)["M_ana"][0] == 20
            else "",
            "理想模型中，一批植株在某一位点起初都是杂合子。各基因型的存活率相同，每株产生的后代数也相同，连续自交三代。该位点仍为杂合的植株预期占多少？": _fraction(
                _self(Counter({"Aa": 1}), 3), "Aa"
            ),
            "某次随机调查记录了两个互不重叠的样本，甲组二百人中有两人表现某性状，乙组三百人中有八人表现。合并样本中该性状的比例是多少？": F(
                2 + 8, 200 + 300
            ),
            "某二倍体种群的基因型计数由第一代的二十个AA、四十个Aa、四十个aa变为第二代的三十个AA、五十个Aa、二十个aa。A的频率提高了多少个百分点？": 100
            * (F(2 * 30 + 50, 2 * (30 + 50 + 20)) - F(2 * 20 + 40, 2 * (20 + 40 + 40))),
            "一份数据表中，加等量酸前后样液甲的pH从七点四降至七点二，乙从七点四降至六点四。按pH变化量的绝对值比较，乙是甲的几倍？": F(
                74 - 64, 74 - 72
            ),
            "代谢图显示某溶质的浓度保持稳定，所在体液的体积也不变，期间每分钟仍有五个单位该溶质进入。忽略生成和分解，平均每分钟有多少单位离开？": 5
            - 0,
            "某段时间机体产热四百千焦，向环境散热三百七十千焦。按这两项收支估算，体内储热量怎样变化？": f"增加{400 - 370}千焦",
            "某神经纤维的记录以膜外为零，静息值为负七十毫伏，动作电位峰值为正三十毫伏。此次动作电位的振幅为多少毫伏？": 30
            - (-70),
            "两次动作电位的峰值相同。从峰值降至首次回到静息值，甲用时二毫秒，乙用时三毫秒。静息值相同，乙在这一段的电位平均下降速率为甲的几分之几？": F(
                1, 3
            )
            / F(1, 2),
            "示意图中两条神经通路的纤维传导时间相等，甲有两个化学突触，乙有五个。每个突触的延迟都是零点五毫秒。乙比甲多用多少毫秒？": (
                5 - 2
            )
            * F(1, 2),
            "简化模型中，某神经元初始膜电位为负七十毫伏，阈值为负五十五毫伏。两次兴奋性输入同时到达，使触发部位各升高八毫伏，按线性叠加且无衰减计算。最终可超过阈值多少毫伏？": -70
            + 2 * 8
            - (-55),
            "甲乙两组模型细胞处于同样的葡萄糖和胰岛素浓度下。甲的葡萄糖摄取速率由四增至十二，乙由四增至六，均用相同单位。若按速率增加量衡量响应，甲是乙的几倍？": F(
                12 - 4, 6 - 4
            ),
            "模型图中，某段时间进入肾小管的钠离子共一百个相对单位，原有九十个单位被重吸收，后来重吸收量增加到九十五个单位。若总输入不变且无其他来源，排出量比原来降低了百分之几？": F(
                (100 - 90) - (100 - 95), 100 - 90
            ),
            "红外相机在同一时间段拍到的个体编号依次为甲、乙、乙、丙、甲、丁、丙、戊，编号已经依据稳定斑纹核实。去除同一个体的重复记录后，共确认多少个个体？": len(
                set("甲乙乙丙甲丁丙戊")
            ),
            "相同面积的草地上，低密度种群中一百只动物有十只因食物短缺死亡，高密度种群中四百只有八十只因此死亡，其他条件相同。两者的死亡比例如何比较？": F(
                80, 400
            )
            / F(10, 100),
            "同一水域的两个有代表性的样本中，甲在两升水中记录到十八个目标个体，乙在三升水中记录到三十二个。把两份水样合并后，平均每升有多少个目标个体？": F(
                18 + 32, 2 + 3
            ),
            "一片一百平方米的草地分成面积相等且无重叠的四个区，四区共记录两百株目标植物。若误将整片草地的个体总数除以一个区的面积来计算密度，所得数值是实际密度的几倍？": F(
                200, 100 // 4
            )
            / F(200, 100),
            "等体积土样甲记录甲虫、蚂蚁和跳虫三类，乙记录蚂蚁、跳虫、螨和蜈蚣四类。按这份资料的分类精度，两份土样合并后记录到几类？": len(
                set("甲蚂跳").union("蚂跳螨蜈")
            ),
            "一条捕食食物链由藻类到浮游动物，再到小鱼和大鱼，另有腐生细菌分解遗体。只按这条捕食食物链计算，最高营养级是第几营养级？": len(
                ["藻类", "浮游动物", "小鱼", "大鱼"]
            ),
            "同一草原同一年中生产者同化能量为五万千焦，植食动物摄入一万千焦，粪便含能两千千焦。按相邻营养级的同化量，能量传递效率为多少？": F(
                10000 - 2000, 50000
            ),
            "一个农业系统的年度能量账中，主产品含能八千千焦，原先未利用的副产物经进一步利用后另得到含能两千千焦的产品。若两者不重复计量，可用产品总能量比原来提高百分之几？": F(
                2000, 8000
            ),
            "某地区一年内经核算排放二氧化碳九千吨，同一边界内同期核算的移除量为七千五百吨，未重复计算。按这两项计算，年度净排放量是多少？": 9000
            - 7500,
            "按同一核算口径，某地人均生态足迹为三个面积单位，人均生态承载力为两个面积单位。只按这两项比较，每人对应的生态赤字为多少个面积单位？": 3
            - 2,
            "食品成分的碳收支图显示，一分子葡萄糖中的碳最后只出现在两分子乙醇和若干二氧化碳中。按这个模型，进入乙醇的碳原子占原有碳原子的几分之几？": F(
                2 * 2, 6
            ),
            "一份图像报告把二十八个可辨区域画出轮廓，其中五个区域彼此相连，软件将这五个合记为一个对象，其余均单独计数。软件最后报告多少个对象？": 28
            - 5
            + 1,
            "教材中的同心圆图整体放大为原来的三倍，图上内外圆原直径分别为四和十二毫米。放大后外圆直径与内圆直径之比是多少？": _ratio(
                12 * 3, 4 * 3
            ),
            "成品标签上注明总质量为二百克，水占六成，其他成分中有四分之一为目标代谢产物。目标代谢产物占整个成品质量的百分之几？": (
                1 - F(6, 10)
            )
            * F(1, 4),
            "某历史图表将生长素含量和细胞分裂素含量分别表示为甲、乙。第二个时间点甲是原来的两倍，乙是原来的四倍，两者最初均不为零。此时甲与乙的比值为原来多少？": F(
                2, 4
            ),
            "两株亲本的正常体细胞各含两个染色体组，分别为甲甲和乙乙。一个杂种细胞完整保留了两份体细胞的全部染色体，未发生增减。它有几个染色体组？": len(
                "甲甲" + "乙乙"
            ),
            "一张细胞群体曲线显示，某时间段起始有五百个活细胞，期间正常一分为二的分裂共九十次，死亡三十个，无细胞迁入或迁出。期末有多少个活细胞？": 500
            + 90 * (2 - 1)
            - 30,
            "图表上甲、乙两个观测区的原始信号均为六十个单位，背景信号分别为二十和十个单位。按原始值减背景值计，甲乙两区净信号之比为多少？": _ratio(
                60 - 20, 60 - 10
            ),
            "线性DNA图谱从左到右编号增大，某转录区的箭头从一百三十号指向六十一号。首尾位置均计入，箭头覆盖多少个位置？": len(
                range(130, 60, -1)
            ),
            "两份观察记录中，甲的总信号为十五个单位，乙为二十一个单位，两份各有五个单位的背景。乙的净信号比甲高百分之几？": F(
                (21 - 5) - (15 - 5), 15 - 5
            ),
            "一份示意图列出三个线性片段，长度依次为四百、四百和七百个碱基对。假设不同长度都能分辨，等长者在图上重合。图中可区分几条带？": len(
                set((400, 400, 700))
            ),
        }
    )
