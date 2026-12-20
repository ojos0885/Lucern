"""Domain D6 generators: Linear Algebra (levels 225-264, 4 generators)."""

from __future__ import annotations

import random
from typing import Any

from ..base import CalcLevelSpec, CalcProblem
from ..ugly_filter import UglyNumberFilter, generate_with_filter


def _bmat_tex(mat: Any) -> str:
    rows = []
    for r in range(mat.rows):
        cells = []
        for c in range(mat.cols):
            import sympy as sp

            cells.append(sp.latex(mat[r, c]))
        rows.append(" & ".join(cells))
    return r"\begin{bmatrix}" + r" \\ ".join(rows) + r"\end{bmatrix}"


def _vmat_tex(mat: Any) -> str:
    return _bmat_tex(mat).replace("bmatrix", "vmatrix")


class LaStructuredDetGenerator:
    generator_id = "la_structured_det"

    def generate(
        self,
        level: CalcLevelSpec,
        seed: int,
        *,
        ugly_filter: UglyNumberFilter | None = None,
    ) -> CalcProblem:
        def _build(s: int) -> tuple[CalcProblem, tuple[Any, ...]]:
            import sympy as sp

            rng = random.Random(s)
            variant = ((level.level_no - 225) % 10 + rng.randint(0, 1)) % 3

            if variant == 0:
                # 3x3 or 4x4 arrowhead determinant
                dim = 4 if level.level_no >= 229 else 3
                d_diag = [rng.choice([-2, -1, 1, 2, 3]) for _ in range(dim - 1)]
                k_arm = [rng.choice([-2, -1, 1, 2]) for _ in range(dim - 1)]
                c_arm = [rng.choice([-2, -1, 1, 2]) for _ in range(dim - 1)]
                b_arm = [k_arm[i] * d_diag[i] for i in range(dim - 1)]
                a0 = rng.choice([i for i in range(-5, 6) if i != 0])
                M = sp.zeros(dim, dim)
                M[0, 0] = a0
                for i in range(dim - 1):
                    M[0, i + 1] = b_arm[i]
                    M[i + 1, 0] = c_arm[i]
                    M[i + 1, i + 1] = d_diag[i]
                ans = sp.Integer(M.det())
                prompt_latex = _vmat_tex(M)
                hint_zh = "利用下面几行的零元素，逐个消去第一行的非对角元素。"
                hint_en = "Use the sparse lower rows to eliminate entries in the first row without changing the determinant."
            elif variant == 1:
                # Equal row-sum symmetric circulant 3x3 or 4x4
                dim = 4 if level.level_no >= 228 else 3
                a = rng.choice([i for i in range(-4, 6) if i != 0])
                b = rng.choice([i for i in range(-3, 5) if i != 0 and i != a])
                M = sp.Matrix(dim, dim, lambda i, j: a if i == j else b)
                ans = sp.Integer((a + (dim - 1) * b) * (a - b) ** (dim - 1))
                prompt_latex = _vmat_tex(M)
                hint_zh = "看看各行的和是否相等，试着把其余各列都加到第一列。"
                hint_en = (
                    "Look for equal row sums. Try adding the other columns to the first column."
                )
            else:
                # 3x3 constructed via L * diag * U with clean integer entries
                u12 = rng.choice([-2, -1, 1, 2])
                u13 = rng.choice([-2, -1, 1, 2])
                u23 = rng.choice([-2, -1, 1, 2])
                l21 = rng.choice([-2, -1, 1, 2])
                l31 = rng.choice([-2, -1, 1, 2])
                d1, d2, d3 = [rng.choice([-2, -1, 1, 2, 3]) for _ in range(3)]
                L = sp.Matrix([[1, 0, 0], [l21, 1, 0], [l31, 0, 1]])
                U = sp.Matrix([[d1, u12, u13], [0, d2, u23], [0, 0, d3]])
                M = L * U
                ans = sp.Integer(d1 * d2 * d3)
                prompt_latex = _vmat_tex(M)
                hint_zh = "用行倍加化成三角形，若交换两行或整体倍乘，要记录行列式的变化。"
                hint_en = "Use row additions to form a triangular matrix. Keep track of any swaps or rescaling."

            ans_tex = sp.latex(ans)
            prob = CalcProblem(
                level_no=level.level_no,
                domain_id="D6",
                generator_id=self.generator_id,
                atlas_kc_id=level.atlas_kc_id,
                seed=s,
                prompt_latex=prompt_latex,
                prompt_zh="计算下列结构化行列式的值：",
                prompt_en="Evaluate the determinant using the structure of the matrix.",
                hint_zh=hint_zh,
                hint_en=hint_en,
                input_kind="number",
                expected_format_hint_zh="请输入整数",
                expected_format_hint_en="Enter an integer.",
                expected_answer=ans_tex,
                expected_latex=ans_tex,
                checker="check_det_exact_symbolic",
                subject_id="u_linalg",
                primary_misconception_code="ul_det_perm_inv_sign",
            )
            return prob, (M, ans)

        return generate_with_filter(_build, level, seed, ugly_filter=ugly_filter)


class LaBlockAdjInvGenerator:
    generator_id = "la_block_adj_inv"

    def generate(
        self,
        level: CalcLevelSpec,
        seed: int,
        *,
        ugly_filter: UglyNumberFilter | None = None,
    ) -> CalcProblem:
        def _build(s: int) -> tuple[CalcProblem, tuple[Any, ...]]:
            import sympy as sp

            rng = random.Random(s)
            variant = ((level.level_no - 235) % 10 + rng.randint(0, 1)) % 3

            if variant == 0:
                # 3x3 unimodular inverse A^{-1}
                a, b, c = rng.choice([-2, -1, 1, 2]), rng.choice([-2, -1, 1, 2]), rng.choice([-2, -1, 1, 2])
                d_sign = rng.choice([-1, 1])
                L = sp.Matrix([[1, 0, 0], [a, 1, 0], [b, c, 1]])
                U = sp.Matrix([[1, c, a], [0, d_sign, b], [0, 0, 1]])
                A = L * U
                A_inv = A.inv()
                ans_tex = _bmat_tex(A_inv)
                prompt_latex = rf"A = {_bmat_tex(A)},\; A^{{-1}}"
                hint_zh = "把单位矩阵放在右侧，对左右两边同时做相同的行变换。"
                hint_en = "Place the identity matrix beside A and perform the same row operations on both halves."
                return (
                    CalcProblem(
                        level_no=level.level_no,
                        domain_id="D6",
                        generator_id=self.generator_id,
                        atlas_kc_id=level.atlas_kc_id,
                        seed=s,
                        prompt_latex=prompt_latex,
                        prompt_zh="求可逆矩阵 A 的逆矩阵 A^{-1}：",
                        prompt_en="Find the inverse of A.",
                        hint_zh=hint_zh,
                        hint_en=hint_en,
                        input_kind="matrix",
                        expected_format_hint_zh="请输入二维数组（如 [[1,0],[0,1]]）或 LaTeX 矩阵",
                        expected_format_hint_en="Enter a nested array or a LaTeX matrix.",
                        expected_answer=str(A_inv.tolist()),
                        expected_latex=ans_tex,
                        checker="check_matrix_eq_and_block_inv",
                        subject_id="u_linalg",
                        primary_misconception_code="ul_adjugate_trans_err",
                    ),
                    (A, A_inv),
                )
            elif variant == 1:
                # Scaled adjugate determinant |(k A)^*| = k^{n(n-1)} * |A|^{n-1}
                n = 3
                det_a = rng.choice([-3, -2, 2, 3, 4])
                k = rng.choice([-3, -2, 2, 3])
                # Ask |(k A)^{-1}| or |(k A)^*|? Note: |(kA)^*| = k^{n(n-1)} |A|^{n-1} = k^6 * det_a^2
                # Keep <= 999 by using |(k A)^*| for 2x2 or |k A^*| for 3x3!
                # For 3x3: |k A^*| = k^3 * |A^*| = k^3 * |A|^2! (e.g. k=2, |A|=2 -> 8*4 = 32!)
                ans = sp.Integer((k**3) * (det_a**2))
                ans_tex = sp.latex(ans)
                prompt_latex = rf"A \in \mathbb{{R}}^{{3\times 3}},\; |A| = {det_a},\; |{k}A^*|"
                hint_zh = "先看数乘对这个阶数的行列式有什么影响，再用伴随矩阵的性质。"
                hint_en = "Check how scalar multiplication changes a determinant of this size, then apply the adjugate identity."
                return (
                    CalcProblem(
                        level_no=level.level_no,
                        domain_id="D6",
                        generator_id=self.generator_id,
                        atlas_kc_id=level.atlas_kc_id,
                        seed=s,
                        prompt_latex=prompt_latex,
                        prompt_zh="利用伴随矩阵行列式与数乘性质求值：",
                        prompt_en="Use the properties of the adjugate and scalar multiplication to evaluate the determinant.",
                        hint_zh=hint_zh,
                        hint_en=hint_en,
                        input_kind="number",
                        expected_format_hint_zh="请输入整数",
                        expected_format_hint_en="Enter an integer.",
                        expected_answer=ans_tex,
                        expected_latex=ans_tex,
                        checker="check_det_scalar_pow",
                        subject_id="u_linalg",
                        primary_misconception_code="ul_det_scalar_power_drop",
                    ),
                    (ans,),
                )
            else:
                # Block diagonal 3x3: diag(B2, d3) inverse
                a, b = rng.choice([-2, -1, 1, 2]), rng.choice([-2, -1, 1, 2])
                c = rng.choice([-2, -1, 1, 2])
                B2 = sp.Matrix([[1, a], [b, a * b + 1]])
                d3 = rng.choice([-2, -1, 2, 3])
                A = sp.diag(B2, d3)
                A_inv = A.inv()
                ans_tex = _bmat_tex(A_inv)
                prompt_latex = rf"A = {_bmat_tex(A)},\; A^{{-1}}"
                hint_zh = "看清对角线上有哪几个分块，分别检查它们是否可逆。"
                hint_en = "Identify the diagonal blocks and check that each one is invertible."
                return (
                    CalcProblem(
                        level_no=level.level_no,
                        domain_id="D6",
                        generator_id=self.generator_id,
                        atlas_kc_id=level.atlas_kc_id,
                        seed=s,
                        prompt_latex=prompt_latex,
                        prompt_zh="利用分块矩阵求逆公式计算 A^{-1}：",
                        prompt_en="Use the block structure to find the inverse.",
                        hint_zh=hint_zh,
                        hint_en=hint_en,
                        input_kind="matrix",
                        expected_format_hint_zh="请输入二维数组（如 [[1,0,0],[0,1,0],[0,0,1/2]]）或 LaTeX 矩阵",
                        expected_format_hint_en="Enter a nested array or a LaTeX matrix.",
                        expected_answer=str(A_inv.tolist()),
                        expected_latex=ans_tex,
                        checker="check_matrix_eq_and_block_inv",
                        subject_id="u_linalg",
                        primary_misconception_code="ul_adjugate_trans_err",
                    ),
                    (A, A_inv),
                )

        return generate_with_filter(_build, level, seed, ugly_filter=ugly_filter)


class LaParamLinearSysGenerator:
    generator_id = "la_param_linear_sys"

    def generate(
        self,
        level: CalcLevelSpec,
        seed: int,
        *,
        ugly_filter: UglyNumberFilter | None = None,
    ) -> CalcProblem:
        def _build(s: int) -> tuple[CalcProblem, tuple[Any, ...]]:
            import sympy as sp

            rng = random.Random(s)
            variant = ((level.level_no - 245) % 10 + rng.randint(0, 1)) % 3

            if variant == 0:
                # Reverse construct unique solution x0 = [u, v, w]^T
                x0 = sp.Matrix([[rng.randint(-3, 3)], [rng.randint(-3, 3)], [rng.randint(-3, 3)]])
                if x0 == sp.zeros(3, 1):
                    x0[0, 0] = 2
                a, b, c = rng.choice([-1, 1]), rng.choice([-2, -1, 1, 2]), rng.choice([-1, 1])
                A = sp.Matrix([[1, a, 0], [b, a * b + 1, c], [0, 1, 1]])
                if A.det() == 0:
                    A[2, 2] = 2
                rhs = A * x0
                aug = A.row_join(rhs)
                ans_tex = _bmat_tex(x0)
                prompt_latex = rf"[A \mid b] = {_bmat_tex(aug)},\; Ax=b,\quad x=?"
                hint_zh = "对增广矩阵做行化简，读解时保持未知量的顺序不变。"
                hint_en = "Row-reduce the augmented matrix, keeping the variable order fixed."
                return (
                    CalcProblem(
                        level_no=level.level_no,
                        domain_id="D6",
                        generator_id=self.generator_id,
                        atlas_kc_id=level.atlas_kc_id,
                        seed=s,
                        prompt_latex=prompt_latex,
                        prompt_zh="解下列非齐次线性方程组（输出列向量）：",
                        prompt_en="Solve the system and enter the solution as a column vector.",
                        hint_zh=hint_zh,
                        hint_en=hint_en,
                        input_kind="matrix",
                        expected_format_hint_zh="请输入列向量，如 [[1],[2],[-1]] 或 [1,2,-1]^T",
                        expected_format_hint_en="Enter a column vector as a nested array or a transposed row.",
                        expected_answer=str(x0.tolist()),
                        expected_latex=ans_tex,
                        checker="check_rref_solution",
                        subject_id="u_linalg",
                        primary_misconception_code="ul_rref_pivot_not_cleared",
                    ),
                    (aug, x0),
                )
            elif variant == 1:
                # Homogeneous system A(a) x = 0 has nonzero solution -> find critical parameter a0
                r1 = [1, rng.choice([-2, -1, 1, 2]), rng.choice([-2, -1, 1, 2])]
                r2 = [rng.choice([-2, -1, 1, 2]), rng.choice([1, 2, 3]), rng.choice([-2, -1, 1, 2])]
                # ensure r1, r2 linearly independent
                if r1[0] * r2[1] - r1[1] * r2[0] == 0:
                    r2[1] += 1
                k1, k2 = rng.choice([-1, 1]), rng.choice([-1, 1])
                a0 = k1 * r1[2] + k2 * r2[2]
                r3_0 = k1 * r1[0] + k2 * r2[0]
                r3_1 = k1 * r1[1] + k2 * r2[1]
                mat_tex = (
                    rf"\begin{{bmatrix}} {r1[0]} & {r1[1]} & {r1[2]} \\ "
                    rf"{r2[0]} & {r2[1]} & {r2[2]} \\ "
                    rf"{r3_0} & {r3_1} & a \end{{bmatrix}}"
                )
                ans = sp.Integer(a0)
                ans_tex = sp.latex(ans)
                prompt_latex = rf"A = {mat_tex},\; Ax=0,\quad x\ne 0,\quad a=?"
                hint_zh = "齐次方程组要有非零解，先检查系数矩阵在什么条件下不可逆。"
                hint_en = "A nonzero solution of a square homogeneous system requires a singular coefficient matrix."
                return (
                    CalcProblem(
                        level_no=level.level_no,
                        domain_id="D6",
                        generator_id=self.generator_id,
                        atlas_kc_id=level.atlas_kc_id,
                        seed=s,
                        prompt_latex=prompt_latex,
                        prompt_zh="求使齐次线性方程组存在非零解的参数 a：",
                        prompt_en="Find the value of a that allows a nonzero solution.",
                        hint_zh=hint_zh,
                        hint_en=hint_en,
                        input_kind="number",
                        expected_format_hint_zh="请输入整数 a",
                        expected_format_hint_en="Enter an integer for a.",
                        expected_answer=ans_tex,
                        expected_latex=ans_tex,
                        checker="check_rank_nullity",
                        subject_id="u_linalg",
                        primary_misconception_code="ul_rank_nullity_miss",
                    ),
                    (ans,),
                )
            else:
                # Two-param consistency: [A | b] has infinitely many solutions -> find b0 (given a = a0)
                r1 = [1, rng.choice([-2, -1, 1, 2]), rng.choice([-2, -1, 1, 2]), rng.randint(1, 5)]
                r2 = [0, rng.choice([1, 2]), rng.choice([-2, -1, 1, 2]), rng.randint(-3, 4)]
                k1, k2 = rng.choice([-1, 1]), rng.choice([-1, 1, 2])
                r3_0 = k1 * r1[0] + k2 * r2[0]
                r3_1 = k1 * r1[1] + k2 * r2[1]
                r3_2 = k1 * r1[2] + k2 * r2[2]
                b0 = k1 * r1[3] + k2 * r2[3]
                mat_tex = (
                    rf"\begin{{bmatrix}} {r1[0]} & {r1[1]} & {r1[2]} & {r1[3]} \\ "
                    rf"{r2[0]} & {r2[1]} & {r2[2]} & {r2[3]} \\ "
                    rf"{r3_0} & {r3_1} & {r3_2} & b \end{{bmatrix}}"
                )
                ans = sp.Integer(b0)
                ans_tex = sp.latex(ans)
                prompt_latex = rf"[A \mid c] = {mat_tex},\; Ax=c,\quad b=?"
                hint_zh = "找出系数矩阵和增广矩阵秩相等、又小于未知量个数的条件。"
                hint_en = "Check when the augmented and coefficient matrices have equal rank below the number of unknowns."
                return (
                    CalcProblem(
                        level_no=level.level_no,
                        domain_id="D6",
                        generator_id=self.generator_id,
                        atlas_kc_id=level.atlas_kc_id,
                        seed=s,
                        prompt_latex=prompt_latex,
                        prompt_zh="求使增广矩阵对应线性方程组有无穷多解的参数 b：",
                        prompt_en="Find b so that the system has infinitely many solutions.",
                        hint_zh=hint_zh,
                        hint_en=hint_en,
                        input_kind="number",
                        expected_format_hint_zh="请输入整数 b",
                        expected_format_hint_en="Enter an integer for b.",
                        expected_answer=ans_tex,
                        expected_latex=ans_tex,
                        checker="check_subspace_affine_equiv",
                        subject_id="u_linalg",
                        primary_misconception_code="ul_nonhomog_sol_struct",
                    ),
                    (ans,),
                )

        return generate_with_filter(_build, level, seed, ugly_filter=ugly_filter)


class LaSymEigenOrthogGenerator:
    generator_id = "la_sym_eigen_orthog"

    def generate(
        self,
        level: CalcLevelSpec,
        seed: int,
        *,
        ugly_filter: UglyNumberFilter | None = None,
    ) -> CalcProblem:
        def _build(s: int) -> tuple[CalcProblem, tuple[Any, ...]]:
            import sympy as sp

            rng = random.Random(s)
            variant = ((level.level_no - 255) % 10 + rng.randint(0, 1)) % 3

            if variant == 0:
                # 3x3 symmetric integer matrix via orthogonal Householder/Givens 1/2-rotations or block
                # Use Q_3 = diag( [[1, 1], [1, -1]]/sqrt(2), 1 ) or permutation-like 1/3 reflection!
                # Even cleaner: Q = [[2, -2, 1], [2, 1, -2], [-1, 2, 2]] / 3 -> orthogonal with det=1!
                # To keep integer entries in A = Q * diag(l1, l2, l3) * Q^T, pick l1, l2, l3 multiples of 3 or
                # use Q = diag([[1,1],[1,-1]]/sqrt(2), 1) with l1, l2 both same parity!
                l1 = rng.choice([-3, -1, 1, 3, 5])
                l2 = l1 + 2 * rng.choice([-2, -1, 1, 2])
                l3 = rng.choice([-4, -2, 0, 2, 4])
                # Notice for 2x2 [[(l1+l2)/2, (l1-l2)/2], [(l1-l2)/2, (l1+l2)/2]], entries are EXACT integers!
                m_avg = (l1 + l2) // 2
                m_diff = (l1 - l2) // 2
                # Permute rows/cols occasionally for variety
                A = sp.Matrix([[m_avg, m_diff, 0], [m_diff, m_avg, 0], [0, 0, l3]])
                if rng.randint(0, 1) == 1:
                    A = sp.Matrix([[l3, 0, 0], [0, m_avg, m_diff], [0, m_diff, m_avg]])
                eigs_sorted = sorted([l1, l2, l3])
                ans_tex = "[" + ", ".join(str(v) for v in eigs_sorted) + "]"
                prompt_latex = rf"A = {_bmat_tex(A)},\; \lambda_1,\,\lambda_2,\,\lambda_3=?"
                hint_zh = "把特征多项式分解，记录每个根出现的次数。"
                hint_en = "Factor the characteristic polynomial and count repeated roots."
                return (
                    CalcProblem(
                        level_no=level.level_no,
                        domain_id="D6",
                        generator_id=self.generator_id,
                        atlas_kc_id=level.atlas_kc_id,
                        seed=s,
                        prompt_latex=prompt_latex,
                        prompt_zh="求实对称矩阵 A 的全部特征值（含重数）：",
                        prompt_en="List all eigenvalues, including multiplicities.",
                        hint_zh=hint_zh,
                        hint_en=hint_en,
                        input_kind="tuple",
                        expected_format_hint_zh="请输入特征值列表，如 [-1, 3, 3]",
                        expected_format_hint_en="Enter a list, repeating any eigenvalue according to its multiplicity.",
                        expected_answer=ans_tex,
                        expected_latex=rf"\{{{', '.join(str(v) for v in eigs_sorted)}\}}",
                        checker="check_eigen_trace_det",
                        subject_id="u_linalg",
                        primary_misconception_code="ul_eigen_char_sign",
                    ),
                    (A,),
                )
            elif variant == 1:
                # Matrix polynomial determinant |c2 A^2 + c1 A + c0 E| from known eigenvalues
                eigs = [rng.randint(-2, 4) for _ in range(3)]
                c2 = rng.choice([0, 1])
                c1 = rng.choice([-2, -1, 1, 2])
                c0 = rng.choice([-3, -2, -1, 1, 2, 3])
                vals = [c2 * lam**2 + c1 * lam + c0 for lam in eigs]
                ans = sp.Integer(vals[0] * vals[1] * vals[2])
                ans_tex = sp.latex(ans)
                poly_s = (
                    (
                        ("A^2 " if c2 == 1 else "")
                        + (
                            f"{'+' if (c2 and c1 > 0) else ('-' if c1 < 0 else '')}{abs(c1) if abs(c1) != 1 else ''}A "
                            if c1 != 0
                            else ""
                        )
                        + (f"+ {c0}E" if c0 > 0 else f"- {-c0}E")
                    )
                    .strip()
                    .lstrip("+")
                    .strip()
                )
                prompt_latex = (
                    rf"\lambda(A)=({eigs[0]},{eigs[1]},{eigs[2]}),\; \left|{poly_s}\right|"
                )
                hint_zh = "先把每个特征值分别代入多项式，再考虑行列式。"
                hint_en = "Apply the polynomial to each eigenvalue before combining them into a determinant."
                return (
                    CalcProblem(
                        level_no=level.level_no,
                        domain_id="D6",
                        generator_id=self.generator_id,
                        atlas_kc_id=level.atlas_kc_id,
                        seed=s,
                        prompt_latex=prompt_latex,
                        prompt_zh="利用特征值映射定理求矩阵多项式的行列式：",
                        prompt_en="Use the eigenvalues of A to find the determinant of the matrix polynomial.",
                        hint_zh=hint_zh,
                        hint_en=hint_en,
                        input_kind="number",
                        expected_format_hint_zh="请输入整数",
                        expected_format_hint_en="Enter an integer.",
                        expected_answer=ans_tex,
                        expected_latex=ans_tex,
                        checker="check_eigen_trace_det",
                        subject_id="u_linalg",
                        primary_misconception_code="ul_eigen_char_sign",
                    ),
                    (ans,),
                )
            else:
                # Positive definite threshold t > t0 for symmetric 3x3 matrix
                a = rng.randint(1, 3)
                b = rng.choice([-2, -1, 1, 2])
                # Make leading 2x2 positive definite: [[2, b], [b, b^2 + 1]] -> det_1 = 2 > 0, det_2 = b^2 + 2 > 0
                # Set row3 = [0, a, t], so det_3 = (b^2 + 2) * t - 2 * a^2 > 0 => t_0 = 2*a^2 / (b^2 + 2)
                t0 = sp.Rational(2 * a * a, b * b + 2)
                mat_tex = (
                    rf"\begin{{bmatrix}} 2 & {b} & 0 \\ "
                    rf"{b} & {b*b + 1} & {a} \\ "
                    rf"0 & {a} & t \end{{bmatrix}}"
                )
                ans_tex = sp.latex(t0)
                prompt_latex = rf"A(t) = {mat_tex},\quad A(t)\succ 0\iff t>t_0,\quad t_0=?"
                hint_zh = "逐阶检查顺序主子式，找出在临界点最先取等号的条件。"
                hint_en = "Check the leading principal minors. Identify the condition that first becomes an equality at the threshold."
                return (
                    CalcProblem(
                        level_no=level.level_no,
                        domain_id="D6",
                        generator_id=self.generator_id,
                        atlas_kc_id=level.atlas_kc_id,
                        seed=s,
                        prompt_latex=prompt_latex,
                        prompt_zh="求实对称矩阵正定的临界参数下界 t_0：",
                        prompt_en="Find the lower threshold for positive definiteness.",
                        hint_zh=hint_zh,
                        hint_en=hint_en,
                        input_kind="number",
                        expected_format_hint_zh="请输入最简分数或整数",
                        expected_format_hint_en="Enter an integer or a reduced fraction.",
                        expected_answer=ans_tex,
                        expected_latex=ans_tex,
                        checker="check_quad_form_sym",
                        subject_id="u_linalg",
                        primary_misconception_code="ul_quad_form_offdiag_half",
                    ),
                    (t0,),
                )

        return generate_with_filter(_build, level, seed, ugly_filter=ugly_filter)


D6_GENERATORS = (
    LaStructuredDetGenerator(),
    LaBlockAdjInvGenerator(),
    LaParamLinearSysGenerator(),
    LaSymEigenOrthogGenerator(),
)
