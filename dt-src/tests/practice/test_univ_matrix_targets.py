"""Optional labels can be omitted, but two supplied targets must agree."""

import pytest

from deeptutor.services.practice.stem_verifiers import univ_stem as m


def _grade(reference, answer, question=""):
    return m.verify_linalg_answer(
        reference, answer, checker="check_noncommutativity", question=question
    ).passed


@pytest.mark.parametrize(
    ("left", "same", "wrong"),
    [
        ("A", r"\mathbf{A}", "B"),
        ("B", r"\mathrm{B}", "B^T"),
        ("A^T", r"A^{\top}", "A"),
        ("A^T", r"\boldsymbol{A}^{T}", "A^{-1}"),
        ("A^{-1}", "A^-1", "A^T"),
        ("A^*", "A^{*}", "A^H"),
        ("A_1", "A_{1}", "A_2"),
    ],
)
@pytest.mark.parametrize("literal", ["[[1,2],[3,4]]", r"\begin{pmatrix}1&2\\3&4\end{pmatrix}"])
def test_matrix_assignment_label(left, same, wrong, literal):
    ref = left + "=" + literal
    assert _grade(ref, literal)
    assert _grade(literal, same + "=" + literal)
    assert _grade(ref, same + "=" + literal)
    assert not _grade(ref, wrong + "=" + literal)
    assert not _grade(ref, same + "=[[1,3],[2,4]]")
