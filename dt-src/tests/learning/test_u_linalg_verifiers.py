"""Adversarial unit tests for all 20 `u_linalg` deterministic verifiers, 18 JSON kinds & 10-Token AST (Phase 4 M2)."""

from __future__ import annotations

import json

import sympy as sp

from deeptutor.services.practice.misconceptions import MISCONCEPTION_TAXONOMY
from deeptutor.services.practice.stem_verifiers import (
    CHECKER_TO_PLUGIN,
    dispatch_stem_answer,
)
from deeptutor.services.practice.stem_verifiers.univ_stem import (
    UNIV_LINALG_CHECKER_NAMES,
    _tokenize_noncomm_matrix,
    parse_matrix_literal,
    parse_vector_or_multiset_literal,
    verify_linalg_answer,
    verify_univ_steps,
)


def test_u_linalg_registry_and_18_json_auto_routing() -> None:
    assert len(UNIV_LINALG_CHECKER_NAMES) == 20
    for chk in UNIV_LINALG_CHECKER_NAMES:
        assert CHECKER_TO_PLUGIN.get(chk) == "u_linalg", chk

    for code, meta in MISCONCEPTION_TAXONOMY.items():
        if meta.get("subject_id") == "u_linalg":
            bare = str(meta.get("checker", "")).split(".")[-1]
            assert CHECKER_TO_PLUGIN.get(bare) == "u_linalg", (code, bare)

    # All 18 canonical JSON kinds auto-route cleanly to u_linalg when subject_id=""
    sample_kinds = [
        {"kind": "trace_det_pair", "trace": "5", "det": "6"},
        {"kind": "rank_pair", "r_A": 2, "r_B": 3},
        {"kind": "repeated_eigenvalue", "lambda": "2", "m_a": 2},
        {"kind": "eigenvector_list", "pairs": [{"lambda": "2", "v": [1, 0]}]},
        {"kind": "diag_pair", "P": [[1, 0], [0, 1]], "Lambda": [[2, 0], [0, 3]]},
        {"kind": "orthonormal_basis", "vectors": [[1, 0], [0, 1]]},
        {"kind": "orthog_diag_pair", "Q": [[1, 0], [0, 1]], "Lambda": [[2, 0], [0, 3]]},
        {"kind": "matrix_bundle", "A": [[1, 0], [0, 1]]},
        {"kind": "diag_reconstruct", "P": [[1, 0], [0, 1]], "Lambda": [[2, 0], [0, 3]], "formula": "P*Lambda*P^{-1}"},
        {"kind": "abstract_spectrum_bundle", "A_adj_eigs": [6, 3, 2], "det_B": 6},
        {"kind": "full_rank_decomp", "F": [[1], [2]], "G": [[1, 3]]},
        {"kind": "equiv_transform_pair", "P": [[1, 0], [0, 1]], "Q": [[1, 0], [0, 1]], "A": [[1, 0], [0, 0]], "std_form": [[1, 0], [0, 0]]},
        {"kind": "affine_solution_set", "x_p": [0, 0], "basis": [[1, 1]]},
        {"kind": "congruence_pair", "C": [[1, 0], [0, 1]], "D": [[2, 0], [0, -1]]},
        {"kind": "inertia_pair", "p": 2, "q": 1},
        {"kind": "relation_quad", "equiv": True, "similar": False, "congruent": True, "orth_similar": False},
        {"kind": "counterexample_pair", "A": [[1, 0], [0, 1]], "B": [[2, 0], [0, 1]]},
        {"kind": "svd_triple", "U": [[1, 0], [0, 1]], "Sigma": [[3, 0], [0, 1]], "V": [[1, 0], [0, 1]]},
    ]
    assert len(sample_kinds) == 18
    for obj in sample_kinds:
        js = json.dumps(obj)
        res = dispatch_stem_answer(js, js)
        assert res is not None and res.passed is True, obj["kind"]


def test_u_linalg_hardened_matrix_and_vector_multiset_parsers() -> None:
    m_frac = parse_matrix_literal("[[1, 0, '1/2'], [0, 1, '1/2']]")
    assert m_frac is not None and m_frac[0, 2] == sp.Rational(1, 2)

    m_vec = parse_matrix_literal("[2, 3, 0]")
    assert m_vec == sp.Matrix([[2], [3], [0]])

    m_pre = parse_matrix_literal(r"\frac{1}{ad - bc} \begin{pmatrix} d & -b \\ -c & a \end{pmatrix}")
    assert m_pre is not None and m_pre[0, 0] == sp.Symbol("d", real=True) / (sp.Symbol("a", real=True) * sp.Symbol("d", real=True) - sp.Symbol("b", real=True) * sp.Symbol("c", real=True))

    m_post = parse_matrix_literal(r"\begin{pmatrix} 4 & -2 \\ -3 & 1 \end{pmatrix} / 2")
    assert m_post == sp.Matrix([[2, -1], [sp.Rational(-3, 2), sp.Rational(1, 2)]])

    m_prod = parse_matrix_literal(r"\begin{pmatrix} 1 & 2 \\ 0 & 1 \end{pmatrix} \begin{pmatrix} 2 & 0 \\ 1 & 3 \end{pmatrix}")
    assert m_prod == sp.Matrix([[4, 6], [1, 3]])

    m_lhs = parse_matrix_literal(r"A^T = \begin{pmatrix} 1 & 3 \\ 2 & 4 \end{pmatrix}")
    assert m_lhs == sp.Matrix([[1, 3], [2, 4]])

    # 1D === 2D column vector equivalence
    v1 = parse_vector_or_multiset_literal("[1, 2, 3]", sp)
    v2 = parse_vector_or_multiset_literal("[[1], [2], [3]]", sp)
    assert v1 == v2
    assert parse_vector_or_multiset_literal("[[1, 2], [3, 4]]", sp) is None

    # Unordered multiset for check_eigen_trace_det vs ordered for check_matmul_dims
    assert verify_linalg_answer("[1, 1, 4]", "[4, 1, 1]", checker="check_eigen_trace_det").passed is True
    assert verify_linalg_answer("[1, 1, 4]", "[1, 4, 4]", checker="check_eigen_trace_det").passed is False
    assert verify_linalg_answer("[1, 2, 3]", "[3, 2, 1]", checker="check_matmul_dims").passed is False


def test_u_linalg_10token_noncomm_ast_and_double_blind_evaluator() -> None:
    # Valid identities across all 11 matrix symbols, composite superscripts, and scalars
    for exp_s, ans_s in (
        ("(AB)^{-1}", "B^{-1}A^{-1}"),
        ("(A^T B^{-1} C)^{-1}", "C^{-1} B (A^T)^{-1}"),
        ("((AB)^T)^{-1}", "(A^{-1})^T (B^{-1})^T"),
        ("A^{*T}", "A^{T*}"),
        ("(kA)^*", "k^{n-1} A^*"),
        (r"Q\Lambda Q^T", r"Q \Lambda Q^\top"),
        ("E_3^{-1} A^{-1} E_1^{-1} E_2^{-1}", "E_3^{-1} A^{-1} E_1^{-1} E_2^{-1}"),
    ):
        res = verify_linalg_answer(exp_s, ans_s, checker="check_noncommutativity")
        assert res.passed is True, (exp_s, ans_s, res)

    # Exact misconception diagnostics
    r_sc = verify_linalg_answer("A^2 - 3A + 2E", "A^2 - 3A + 2", checker="check_noncommutativity")
    assert r_sc.passed is False and r_sc.misconception_code == "ul_mat_poly_identity_drop"

    r_div = verify_linalg_answer("B A^{-1}", "B / A", checker="check_matrix_eq_and_block_inv")
    assert r_div.passed is False and r_div.misconception_code == "ul_mat_eq_side_swap"

    r_ord = verify_linalg_answer("(AB)^{-1}", "A^{-1}B^{-1}", checker="check_reverse_order_law")
    assert r_ord.passed is False and r_ord.misconception_code == "ul_inv_trans_order_keep"

    # Singular zero-divisor trap: A*B == A*C does NOT imply B == C
    r_zd = verify_linalg_answer("A*(B - C)", "0", checker="check_noncommutativity")
    assert r_zd.passed is False

    # Non-unimodular det in {2, -3} catches A^* == A^{-1} false positive!
    r_adj_inv = verify_linalg_answer("A^*", "A^{-1}", checker="check_noncommutativity")
    assert r_adj_inv.passed is False

    # Malformed exponents cleanly rejected (not crashing)
    for bad_exp in ("A^{2^k}", "A^{2T}", "A^{*+1}"):
        r_bad = verify_linalg_answer("A^2", bad_exp, checker="check_noncommutativity")
        assert r_bad.passed is False


def test_u_linalg_all_20_checkers_and_18_json_kinds_adversarial() -> None:
    # 1. check_rref_solution: REF without clearing above pivot
    r_rref = verify_linalg_answer(
        "[[1, 0, -6], [0, 1, 3]]",
        "[[1, 2, 0], [0, 1, 3]]",
        checker="check_rref_solution",
    )
    assert r_rref.passed is False and r_rref.misconception_code == "ul_rref_pivot_not_cleared"

    # 2. check_rank_and_equiv_form: full_rank_decomp & equiv_transform_pair
    frd_exp = json.dumps({"kind": "full_rank_decomp", "F": [[1], [2]], "G": [[1, 3]]})
    frd_alt = json.dumps({"F": [[2], [4]], "G": [["1/2", "3/2"]]})
    frd_bad = json.dumps({"F": [[1, 0], [2, 0]], "G": [[1, 3], [0, 0]]})
    assert verify_linalg_answer(frd_exp, frd_alt, checker="check_rank_and_equiv_form").passed is True
    assert verify_linalg_answer(frd_exp, frd_bad, checker="check_rank_and_equiv_form").passed is False

    eq_exp = json.dumps({"kind": "equiv_transform_pair", "A": [[1, 2], [2, 4]], "std_form": [[1, 0], [0, 0]], "P": [[1, 0], [-2, 1]], "Q": [[1, -2], [0, 1]]})
    eq_bad = json.dumps({"P": [[1, 0], [0, 0]], "Q": [[1, 0], [0, 1]]})
    assert verify_linalg_answer(eq_exp, eq_exp, checker="check_rank_and_equiv_form").passed is True
    assert verify_linalg_answer(eq_exp, eq_bad, checker="check_rank_and_equiv_form").passed is False

    # 3. check_vector_lin_comb_and_basis: alternative maximal indep index subset
    assert verify_linalg_answer(
        "[0, 1]",
        "[0, 2]",
        checker="check_vector_lin_comb_and_basis",
        problem_context={"A": "[[1, 0, 1], [0, 1, 1]]"},
    ).passed is True

    # 4. check_subspace_affine_equiv: affine_solution_set
    aff_exp = json.dumps({"kind": "affine_solution_set", "A": [[1, 1, 0]], "b": [2], "x_p": [2, 0, 0], "basis": [[-1, 1, 0], [0, 0, 1]]})
    aff_alt = json.dumps({"x_p": [0, 2, 5], "basis": [[-2, 2, 1], [0, 0, 3]]})
    assert verify_linalg_answer(aff_exp, aff_alt, checker="check_subspace_affine_equiv").passed is True

    aff_uniq = json.dumps({"kind": "affine_solution_set", "A": [[1, 0], [0, 1]], "b": [0, 0], "x_p": [0, 0], "basis": []})
    assert verify_linalg_answer(aff_uniq, json.dumps({"x_p": None, "basis": []}), checker="check_subspace_affine_equiv").passed is True
    assert verify_linalg_answer(aff_uniq, json.dumps({"x_p": [1, 0], "basis": []}), checker="check_subspace_affine_equiv").passed is False

    # 5. check_gram_schmidt_step & orthonormal_basis
    assert verify_linalg_answer("[-1/2, -1/2, 1]", "[-1, -1, 2]", checker="check_gram_schmidt_step").passed is True
    onb_exp = json.dumps({"kind": "orthonormal_basis", "vectors": [["1/sqrt(2)", "1/sqrt(2)"], ["-1/sqrt(2)", "1/sqrt(2)"]]})
    onb_unnorm = json.dumps({"vectors": [[1, 1], [-1, 1]]})
    r_onb = verify_linalg_answer(onb_exp, onb_unnorm, checker="check_gram_schmidt_step")
    assert r_onb.passed is False and r_onb.misconception_code == "ul_orthog_vec_norm_not_unit"
    onb_complex = json.dumps({"vectors": [["I", 0], [0, 1]]})
    assert verify_linalg_answer(onb_exp, onb_complex, checker="check_gram_schmidt_step").passed is False

    # 6. check_least_squares_projection (rank-deficient A)
    assert verify_linalg_answer(
        "[1/2, 1/2]",
        "[1, 0]",
        checker="check_least_squares_projection",
        problem_context={"A": "[[1, 1], [1, 1]]", "b": "[1, 1]"},
    ).passed is True

    # 7. check_diagonalizable: open matrix predicate construction mode
    assert verify_linalg_answer(
        "[[3, 1, 0], [0, 3, 0], [0, 0, 1]]",
        "[[3, 0, 0], [1, 3, 0], [0, 0, 1]]",
        checker="check_diagonalizable",
        problem_context={"target_eigenvalues": {"3": 2, "1": 1}, "require_non_diagonalizable": True},
    ).passed is True
    assert verify_linalg_answer(
        "[[3, 1, 0], [0, 3, 0], [0, 0, 1]]",
        "[[3, 0, 0], [0, 3, 0], [0, 0, 1]]",
        checker="check_diagonalizable",
        problem_context={"target_eigenvalues": {"3": 2, "1": 1}, "require_non_diagonalizable": True},
    ).misconception_code == "ul_diag_geom_mult_miss"

    # 8. check_eigen_pair_and_diag_equiv
    diag_exp = json.dumps({"kind": "diag_pair", "P": [[1, 0], [0, 1]], "Lambda": [[2, 0], [0, 3]]})
    diag_perm = json.dumps({"P": [[0, -5], [2, 0]], "Lambda": [[3, 0], [0, 2]]})
    diag_misalign = json.dumps({"P": [[1, 0], [0, 1]], "Lambda": [[3, 0], [0, 2]]})
    assert verify_linalg_answer(diag_exp, diag_perm, checker="check_eigen_pair_and_diag_equiv").passed is True
    assert verify_linalg_answer(diag_exp, diag_misalign, checker="check_eigen_pair_and_diag_equiv").misconception_code == "ul_eigvec_col_lambda_misalign"
    assert verify_linalg_answer("[1, 0, 0]", "[0, 0, 0]", checker="check_eigen_pair_and_diag_equiv").misconception_code == "ul_eigvec_zero_accepted"

    # 9. check_quad_congruence_and_sylvester & check_quad_form_sym
    cong_exp = json.dumps({"kind": "congruence_pair", "C": [[1, 0], [0, 1]], "D": [[1, 0], [0, 4]]})
    cong_alt = json.dumps({"C": [[2, 0], [0, 1]], "D": [[4, 0], [0, 4]]})
    assert verify_linalg_answer(cong_exp, cong_alt, checker="check_quad_congruence_and_sylvester").passed is True
    assert verify_linalg_answer("[[1, 1], [1, 2]]", "[[1, 2], [0, 2]]", checker="check_quad_form_sym").misconception_code == "ul_quad_form_offdiag_half"

    # 10. check_lin_map_and_svd_equiv (svd_triple Full/Thin/sign-flip + complex/neg reject)
    svd_exp = json.dumps({"kind": "svd_triple", "U": [[1, 0], [0, 1], [0, 0]], "Sigma": [[4, 0], [0, 2]], "V": [[1, 0], [0, 1]], "A": [[4, 0], [0, 2], [0, 0]]})
    svd_flip = json.dumps({"U": [[-1, 0], [0, 1], [0, 0]], "Sigma": [[4, 0], [0, 2]], "V": [[-1, 0], [0, 1]]})
    svd_neg = json.dumps({"U": [[1, 0], [0, 1], [0, 0]], "Sigma": [[4, 0], [0, -2]], "V": [[1, 0], [0, 1]]})
    svd_complex = json.dumps({"U": [["I", 0], [0, 1], [0, 0]], "Sigma": [[4, 0], [0, 2]], "V": [["-I", 0], [0, 1]]})
    assert verify_linalg_answer(svd_exp, svd_flip, checker="check_lin_map_and_svd_equiv").passed is True
    assert verify_linalg_answer(svd_exp, svd_neg, checker="check_lin_map_and_svd_equiv").passed is False
    assert verify_linalg_answer(svd_exp, svd_complex, checker="check_lin_map_and_svd_equiv").passed is False

    # 11. Scalar checkers (`check_det_exact_symbolic`, `check_det_scalar_pow`, `check_rank_nullity`, `check_three_relations_invariants`)
    assert verify_linalg_answer("8", "2", checker="check_det_scalar_pow").misconception_code == "ul_det_scalar_power_drop"
    assert verify_linalg_answer("2", "3", checker="check_rank_nullity").misconception_code == "ul_rank_nullity_miss"
    assert verify_linalg_answer("1+a=0", "a=-1", checker="check_det_exact_symbolic").passed is True

    # 12. counterexample_pair: congruent_not_similar (Sylvester inertia) & similar_not_congruent (Jordan + non-congruence)
    ce_cong_exp = json.dumps({"kind": "counterexample_pair", "predicate": "congruent_not_similar", "A": [[1, 0], [0, 1]], "B": [[2, 0], [0, 2]]})
    assert verify_linalg_answer(ce_cong_exp, json.dumps({"A": [[1, 0], [0, 1]], "B": [[2, 0], [0, 3]]}), checker="check_three_relations_invariants").passed is True
    assert verify_linalg_answer(ce_cong_exp, json.dumps({"A": [[1, 0], [0, 1]], "B": [[-1, 0], [0, -1]]}), checker="check_three_relations_invariants").passed is False
    assert verify_linalg_answer(ce_cong_exp, json.dumps({"A": [[1, 1], [1, 1]], "B": [[2, 0], [0, 0]]}), checker="check_three_relations_invariants").passed is False
    assert verify_linalg_answer(ce_cong_exp, json.dumps({"A": [[1, 1], [0, 2]], "B": [[1, 0], [0, 2]]}), checker="check_three_relations_invariants").passed is False

    ce_sim_exp = json.dumps({"kind": "counterexample_pair", "predicate": "similar_not_congruent", "A": [[1, 2], [0, 2]], "B": [[1, 0], [0, 2]]})
    assert verify_linalg_answer(ce_sim_exp, json.dumps({"A": [[1, 1], [0, 2]], "B": [[1, 0], [0, 2]]}), checker="check_three_relations_invariants").passed is True
    assert verify_linalg_answer(ce_sim_exp, json.dumps({"A": [[1, 1], [0, 1]], "B": [[1, 2], [0, 1]]}), checker="check_three_relations_invariants").passed is True
    assert verify_linalg_answer(ce_sim_exp, json.dumps({"A": [[1, 0], [0, 1]], "B": [[1, 0], [0, 1]]}), checker="check_three_relations_invariants").passed is False
    assert verify_linalg_answer(ce_sim_exp, json.dumps({"A": [[1, 2], [0, 1]], "B": [[1, 0], [0, 1]]}), checker="check_three_relations_invariants").passed is False


def test_u_linalg_verify_univ_steps_regressions_and_new_rules() -> None:
    assert _tokenize_noncomm_matrix(r"\det(A)") == [("FUNC", "det"), ("LPAREN", "("), ("MAT", "A"), ("RPAREN", ")")]

    # Multiline leading-`=` continuation catches `(AB)^{-1} = A^{-1}B^{-1}`
    r_multi = verify_univ_steps(["(AB)^{-1}", "= A^{-1} B^{-1}"], subject_id="u_linalg")
    assert r_multi is not None and r_multi["all_valid"] is False
    assert r_multi["misconception_code"] == "ul_inv_trans_order_keep"

    # Protects (Q \Lambda Q^T)^k = Q \Lambda^k Q^T sandwich while catching Q^T \Lambda^k Q
    r_sand_ok = verify_univ_steps([r"(Q \Lambda Q^T)^3 = Q \Lambda^3 Q^T"], subject_id="u_linalg")
    assert r_sand_ok is not None and r_sand_ok["all_valid"] is True

    r_sand_bad = verify_univ_steps([r"(Q \Lambda Q^T)^3 = Q^T \Lambda^3 Q"], subject_id="u_linalg")
    assert r_sand_bad is not None and r_sand_bad["all_valid"] is False
    assert r_sand_bad["misconception_code"] == "ul_mat_power_diag_order"

    # Matrix polynomial `A^2 - 3A + 2 = 0` vs `A^2 - 3A + 2E = 0`
    r_poly_ok = verify_univ_steps(["A^2 - 3A + 2E = 0"], subject_id="u_linalg")
    assert r_poly_ok is not None and r_poly_ok["all_valid"] is True
    r_poly_bad = verify_univ_steps(["A^2 - 3A + 2 = 0"], subject_id="u_linalg")
    assert r_poly_bad is not None and r_poly_bad["all_valid"] is False
    assert r_poly_bad["misconception_code"] == "ul_mat_poly_identity_drop"
    assert verify_univ_steps(["some unparseable gibberish ???"], subject_id="u_linalg") is None
