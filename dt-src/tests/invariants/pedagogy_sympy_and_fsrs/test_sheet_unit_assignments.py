"""Unit assignments stay local to each micro-example and each verified equation."""

from deeptutor.reading import sheet_sympy_check as checker


def test_assignments_keep_their_units_across_solution_steps():
    correct = [
        ("d=1 m", "d=100 cm"),
        ("d=1 cm", "d=0.01 m"),
        ("d=2 cm", "d + 1 m = 102 cm"),
        ("d=5 cm", "d+1=6 cm"),
        ("d=1 m", "2*d=200 cm"),
        ("d=1 km; x=2 m", "d+x=1002 m"),
        (r"v=36\,\mathrm{km/h}", "v=10 m/s"),
        ("t=1 min", "t=60 s"),
        ("m=1 kg", "m=1000 g"),
        ("x=2", "x+3=5"),
    ]
    wrong = [
        ("d=1 m", "d=1 cm"),
        ("d=1 cm", "d=1 m"),
        ("d=2 cm", "d+1 m = 3 cm"),
        ("d=1 km; x=2 m", "d+x=3 m"),
        ("v=36 km/h", "v=36 m/s"),
        ("t=1 min", "t=1 s"),
        ("m=1 kg", "m=1 g"),
        ("2+2=5", "1 m=1 s"),
        ("1 m=1 s", "2+2=5"),
    ]
    unresolved = [
        ("d=1 m", "d=1 s"),
        ("d=0 m", "d=0 s"),
        ("d=1 m; x=1 s", "d=x"),
        ("1 m=1 s", "2+2=4"),
        ("2+2=4", "1 m=1 s"),
        ("d=100 cm", "d=1 s"),
        ("", "d=100 cm"),
    ]
    cases = correct + wrong + unresolved
    nodes = [
        {"id": str(i), "microExample": {"stem": stem, "solutionSteps": [step]}}
        for i, (stem, step) in enumerate(cases)
    ]
    result = checker.check_deck_sympy({"pages": [{"nodes": nodes}], "verificationSummary": {}})
    got = [node["microExample"]["sympyVerified"] for node in nodes]
    errors = [
        (case, status)
        for i, (case, status) in enumerate(zip(cases, got))
        if (i < len(correct) and status != "verified")
        or (len(correct) <= i < len(correct) + len(wrong) and status != "flagged")
        or (i >= len(correct) + len(wrong) and status in {"verified", "flagged"})
    ]
    assert not errors
    assert result["sympyCheckedCount"] == len(correct) + len(wrong)
    assert result["sympyFlaggedIds"] == [
        str(i) for i in range(len(correct), len(correct) + len(wrong))
    ]
