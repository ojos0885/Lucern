"""Per-KC parameterized STEM templates for ``u_linalg``."""

from __future__ import annotations

from fractions import Fraction
import random

from . import KcSpecFn, KcTemplateSpec, fmt_frac, kc_spec


def _ul_m1_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        d = rng.choice((3, 5, 7))
        a = 2 * d
        b = 3 * d
        c = 6 * d
        answers = (rf"${a}$", rf"$-{a}$", rf"${c}$", rf"${b}$")
        return kc_spec(
            stem_zh=rf"三阶矩阵 $A$ 满足 $\det A={d}$。先将第三列乘 $-2$，再交换前两列，最后将第一列的三倍加到第二列。新行列式是多少？",
            stem_en=rf"A matrix of order three has $\det A={d}$. Multiply column three by $-2$, swap the first two columns, then add three times the first column to the second. Find the new determinant.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=("ul_det_perm_inv_sign", "ul_det_scalar_power_drop", "ul_det_cofactor_sign"),
            explanation_zh=rf"前两次分别乘 $-2$ 与 $-1$，最后一次列倍加不改变行列式，得 ${a}$。",
            explanation_en=rf"The first two changes multiply the determinant by $-2$ and $-1$. Column addition leaves the result ${a}$ unchanged.",
        )
    d = rng.choice([3, 5, 7])
    return kc_spec(
        stem_zh=f"已知三阶行列式 $\\det(A) = {d}$，若先交换 $A$ 的第 $1$ 行与第 $3$ 行，再将第 $2$ 行的 $4$ 倍加到第 $1$ 行，所得新矩阵的行列式为：",
        stem_en=f"If $\\det(A)={d}$ ($3\\times 3$), we swap rows $1$ and $3$, then add $4\\times$ row $2$ to row $1$. New determinant:",
        correct_zh=f"${-d}$",
        correct_en=f"${-d}$",
        distractors_zh=[f"${d}$", f"${-4 * d}$", f"${4 * d}$"],
        distractors_en=[f"${d}$", f"${-4 * d}$", f"${4 * d}$"],
        explanation_zh=f"交换两行行列式反号变为 $-{d}$；把一行的倍数加到另一行不改变行列式的值，故仍为 $-{d}$。",
        explanation_en=f"Swapping two rows negates the determinant to $-{d}$; row replacement leaves it unchanged.",
        misc_codes=("ul_det_perm_inv_sign", "ul_det_scalar_power_drop", "ul_det_cofactor_sign"),
    )


def _ul_m1_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        d = rng.choice((4, 6))
        a = 3 * d
        b = 2 * d
        answers = (rf"${a}$", rf"${d}$", rf"$-{b}$", "$0$")
        return kc_spec(
            stem_zh=rf"设三阶阵 $A$ 的行列式为 ${d}$，$C_{{ij}}$ 为代数余子式。求 $\sum_{{j=1}}^3(3a_{{2j}}-2a_{{1j}})C_{{2j}}$。",
            stem_en=rf"A matrix $A$ of order three has determinant ${d}$ and cofactors $C_{{ij}}$. Find $\sum_{{j=1}}^3(3a_{{2j}}-2a_{{1j}})C_{{2j}}$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=("ul_det_cofactor_sign", "ul_det_perm_inv_sign", "ul_det_scalar_power_drop"),
            explanation_zh=rf"第二行自身的展开贡献 $3\det A$，第一行与第二行余子式的交叉和为零。结果为 ${a}$。",
            explanation_en=rf"Expansion along row two contributes $3\det A$. The cross sum repeats row one and vanishes. The result is ${a}$.",
        )
    return kc_spec(
        stem_zh="设 $A = (a_{ij})_{3\\times 3}$ 的代数余子式为 $A_{ij}$，其中$\\det A\\ne0$，第 $1$ 行为 $(2, -1, 3)$，第 $2$ 行元素的代数余子式分别为 $A_{21}, A_{22}, A_{23}$，则 $2A_{21} - A_{22} + 3A_{23}$ 等于：",
        stem_en="In a $3\\times 3$ invertible matrix $A$, row $1$ is $(2, -1, 3)$ and cofactors of row $2$ are $A_{21}, A_{22}, A_{23}$. Compute $2A_{21} - A_{22} + 3A_{23}$:",
        correct_zh="$0$",
        correct_en="$0$",
        distractors_zh=["$\\det(A)$", "$-\\det(A)$", "$2\\det(A)$"],
        distractors_en=["$\\det(A)$", "$-\\det(A)$", "$2\\det(A)$"],
        explanation_zh="将第 $1$ 行元素与第 $2$ 行代数余子式相乘相加，等价于把第 $2$ 行替换为与第 $1$ 行完全相同的行，两行相等行列式为 $0$。",
        explanation_en="Replacing row $2$ by row $1$ gives two identical rows, so the determinant is $0$.",
        misc_codes=("ul_det_cofactor_sign", "ul_det_perm_inv_sign", "ul_det_scalar_power_drop"),
    )


def _ul_m1_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((2, 3, 4))
        k = rng.choice((2, 3))
        d = rng.choice((2, 3, 5))
        p = k**n
        a = d * p
        b = k * a
        c = k * d
        answers = (rf"${d}$", rf"${a}$", rf"${-b}$", rf"${c}$")
        return kc_spec(
            stem_zh=rf"实矩阵 $A$ 的阶数为 ${n}$，且 $\det({k} A)={a}$。求 $\det A$。",
            stem_en=rf"A real matrix $A$ has order ${n}$ and $\det({k} A)={a}$. Find $\det A$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=("ul_det_scalar_power_drop", "ul_det_perm_inv_sign", "ul_det_cofactor_sign"),
            explanation_zh=rf"每行均乘了 ${k}$，须把 ${a}$ 除以 ${k}^{{{n}}}={p}$，得到 ${d}$。",
            explanation_en=rf"Each row has been multiplied by ${k}$. Divide ${a}$ by ${k}^{{{n}}}={p}$ to obtain ${d}$.",
        )
    n = rng.choice([2, 3, 4])
    k = rng.choice([2, 3])
    d = rng.choice([2, 3, 5])
    ans = k**n * d
    d_vals = [k * d, fmt_frac(Fraction(d, k**n)), (k**n * d) ** 2]
    return kc_spec(
        stem_zh=f"设 $A$ 为 ${n}$ 阶方阵且 $\\det(A) = {d}$，则行列式 $\\det({k}A)$ 等于：",
        stem_en=f"Let $A$ be a ${n}\\times {n}$ matrix with $\\det(A)={d}$. Compute $\\det({k}A)$:",
        correct_zh=f"${ans}$",
        correct_en=f"${ans}$",
        distractors_zh=[f"${v}$" for v in d_vals],
        distractors_en=[f"${v}$" for v in d_vals],
        explanation_zh=f"${n}$ 阶方阵每行均乘 ${k}$，由行列式多线性性质得 $\\det({k}A) = {k}^{{{n}}}\\det(A) = {ans}$。",
        explanation_en=f"Scaling all ${n}$ rows by ${k}$ multiplies the determinant by ${k}^{{{n}}}$: ${ans}$.",
        misc_codes=("ul_det_scalar_power_drop", "ul_det_perm_inv_sign", "ul_det_cofactor_sign"),
    )


def _ul_m1_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3))
        b = rng.choice((4, 5))
        c = a * b
        d = a + b
        answers = (rf"$-{c}$", rf"${c}$", rf"$-{d}$", rf"${-(a**3) * b}$")
        return kc_spec(
            stem_zh=rf"$A$ 为三阶阵，$B$ 为一阶阵，$\det A={a},\det B={b}$。求分块阵 $\begin{{pmatrix}}0&A\\B&C\end{{pmatrix}}$ 的行列式。",
            stem_en=rf"$A$ has order three and $B$ has order one, with $\det A={a},\det B={b}$. Find the determinant of $\begin{{pmatrix}}0&A\\B&C\end{{pmatrix}}$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=("ul_det_cofactor_sign", "ul_det_scalar_power_drop", "ul_det_perm_inv_sign"),
            explanation_zh=rf"将最后一行移至最前要交换三次。所得分块上三角阵行列式为 ${c}$，故原值为 $-{c}$。",
            explanation_en=rf"Moving the last row to the top requires three swaps. The resulting block triangular matrix has determinant ${c}$, so the original determinant is $-{c}$.",
        )
    a = rng.choice([2, 3])
    b = rng.choice([4, 5])
    return kc_spec(
        stem_zh=f"已知分块上三角矩阵 $M = \\begin{{pmatrix}} A & C \\\\ O & B \\end{{pmatrix}}$，其中 $\\det(A)={a},\\; \\det(B)={b}$，则 $\\det(M)$ 的值为：",
        stem_en=f"For block upper-triangular $M = \\begin{{pmatrix}} A & C \\\\ O & B \\end{{pmatrix}}$ with $\\det(A)={a}, \\det(B)={b}$, find $\\det(M)$:",
        correct_zh=f"${a * b}$",
        correct_en=f"${a * b}$",
        distractors_zh=[f"${a + b}$", f"${-a * b}$", rf"${a * b * b}$"],
        distractors_en=[f"${a + b}$", f"${-a * b}$", rf"${a * b * b}$"],
        explanation_zh=f"拉普拉斯分块展开：分块上（下）三角矩阵的行列式等于主对角线各子块行列式之积：$\\det(A)\\det(B)={a}\\times {b}={a * b}$。",
        explanation_en=f"Determinant of a block triangular matrix is $\\det(A)\\det(B) = {a}\\cdot {b} = {a * b}$.",
        misc_codes=("ul_det_cofactor_sign", "ul_det_scalar_power_drop", "ul_det_perm_inv_sign"),
    )


def _ul_m1_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        k = rng.choice((2, 3, 4))
        a = 3 * k + 1
        b = 3 * k
        answers = (rf"${a}$", rf"${b}$", rf"${3 * (k + 1)}$", rf"${1 - b}$")
        return kc_spec(
            stem_zh=rf"齐次方程组的系数阵为 $\begin{{pmatrix}}a-1&{k}\\3&1\end{{pmatrix}}$。若解空间恰为一维，求 $a$。",
            stem_en=rf"For which $a$ does the matrix $\begin{{pmatrix}}a-1&{k}\\3&1\end{{pmatrix}}$ have nullity one?",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "ul_cramer_det_zero_case",
                "ul_det_cofactor_sign",
                "ul_det_scalar_power_drop",
            ),
            explanation_zh=rf"第二行非零，秩为一恰好要求 $a-1-3\cdot {k}=0$。故 $a={a}$。",
            explanation_en=rf"The second row is nonzero. Rank one is equivalent to $a-1-3\cdot {k}=0$, giving $a={a}$.",
        )
    k = rng.choice([2, 3, 4])
    a_ok = 2 * k
    return kc_spec(
        stem_zh=f"若齐次线性方程组 $\\begin{{pmatrix}} 1 & {k} \\\\ 2 & a \\end{{pmatrix}} \\begin{{pmatrix}} x_1 \\\\ x_2 \\end{{pmatrix}} = 0$ 存在非零解，则参数 $a$ 等于：",
        stem_en=f"Find $a$ so $\\begin{{pmatrix}} 1 & {k} \\\\ 2 & a \\end{{pmatrix}} x = 0$ has a nontrivial solution:",
        correct_zh=f"${a_ok}$",
        correct_en=f"${a_ok}$",
        distractors_zh=[f"${-a_ok}$", f"${k}$", "$-1$"],
        distractors_en=[f"${-a_ok}$", f"${k}$", "$-1$"],
        explanation_zh=f"齐次方阵方程有非零解当且仅当系数行列式 $\\det = a - 2\\cdot {k} = 0 \\implies a = {a_ok}$。令迹为零不能判定是否存在非零解。",
        explanation_en=f"Nontrivial solution exists iff determinant $a - 2({k}) = 0 \\implies a = {a_ok}$.",
        misc_codes=("ul_cramer_det_zero_case", "ul_det_cofactor_sign", "ul_det_scalar_power_drop"),
    )


def _ul_m2_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        answers = ("$2(AB+BA)$", "$4AB$", "$4BA$", "$2(A^2+B^2)$")
        return kc_spec(
            stem_zh=r"设 $A,B$ 为同阶实方阵且 $AB\ne BA$。哪一项恒等于 $(A+B)^2-(A-B)^2$？",
            stem_en=r"For real square matrices of the same order with $AB\ne BA$, which expression always equals $(A+B)^2-(A-B)^2$?",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "ul_matmul_commute_assume",
                "ul_zero_divisor_cancel",
                "ul_matmul_dim_mismatch",
            ),
            explanation_zh="分别展开，平方项相消，两个次序的交叉项都留下两次。",
            explanation_en="Expansion cancels the pure squares and leaves two copies of each ordered cross product.",
        )
    return kc_spec(
        stem_zh="设 $A,B,C$ 是 $n$ 阶实方阵，$n\\ge2$，关于矩阵乘法的代数规律，下列说法中恒成立的是：",
        stem_en="For general $n\\times n$ real matrices $A,B,C$ with $n\\ge2$, which matrix identity always holds?",
        correct_zh="$(AB)^T = B^T A^T$",
        correct_en="$(AB)^T = B^T A^T$",
        distractors_zh=[
            "$(A + B)^2 = A^2 + 2AB + B^2$",
            "若 $AB = O$，则必有 $A = O$ 或 $B = O$",
            "若 $AB = AC$ 且 $A \\neq O$，则必有 $B = C$",
        ],
        distractors_en=[
            "$(A + B)^2 = A^2 + 2AB + B^2$",
            "If $AB = O$, then $A = O$ or $B = O$",
            "If $AB = AC$ and $A \\neq O$, then $B = C$",
        ],
        explanation_zh="一般矩阵不能随意交换或消去非零因子。按元素验证转置反序，得 $(AB)^T = B^T A^T$。",
        explanation_en="Matrix multiplication is non-commutative and has zero divisors, while transpose reverses order: $(AB)^T = B^T A^T$.",
        misc_codes=("ul_matmul_commute_assume", "ul_zero_divisor_cancel", "ul_matmul_dim_mismatch"),
    )


def _ul_m2_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        d = rng.choice((2, 3, 5))
        n = rng.choice((3, 4))
        a = d ** (n - 1)
        b = d**n
        answers = (
            rf"$\frac{{1}}{{{a}}}$",
            rf"${a}$",
            rf"$\frac{{1}}{{{b}}}$",
            f"${fmt_frac(Fraction(-1, a))}$",
        )
        return kc_spec(
            stem_zh=rf"对 ${n}$ 阶实可逆矩阵 $A$，已知 $\det A={d}$，$A^*$ 表示经典伴随阵。求 $\det((A^*)^{{-1}})$。",
            stem_en=rf"Let $A$ be an invertible real matrix of order ${n}$ with $\det A={d}$. If $A^*$ denotes the adjugate, find $\det((A^*)^{{-1}})$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "ul_adjugate_trans_err",
                "ul_det_scalar_power_drop",
                "ul_matmul_dim_mismatch",
            ),
            explanation_zh=rf"由 $AA^*=(\det A)I$ 得 $\det A^*={d}^{{{n}-1}}={a}$。取逆后行列式为其倒数。",
            explanation_en=rf"Use $AA^*=(\det A)I$ to get $\det A^*={d}^{{{n}-1}}={a}$. Inversion takes the reciprocal.",
        )
    d = rng.choice([2, 3, 5])
    n = rng.choice([3, 4])
    ans = d ** (n - 1)
    return kc_spec(
        stem_zh=f"设 $A$ 为 ${n}$ 阶可逆矩阵且 $\\det(A) = {d}$，则其伴随矩阵 $A^*$ 的行列式 $\\det(A^*)$ 等于：",
        stem_en=f"Let $A$ be a ${n}\\times {n}$ invertible matrix with $\\det(A)={d}$. Compute $\\det(A^*)$ (adjugate):",
        correct_zh=f"${ans}$",
        correct_en=f"${ans}$",
        distractors_zh=[f"${d**n}$", rf"${-d}$", f"${fmt_frac(Fraction(1, d))}$"],
        distractors_en=[f"${d**n}$", rf"${-d}$", f"${fmt_frac(Fraction(1, d))}$"],
        explanation_zh=f"由 $A A^* = |A|I$ 两边取行列式得 $|A||A^*| = |A|^{{{n}}} \\implies |A^*| = |A|^{{{n - 1}}} = {ans}$。",
        explanation_en=f"Taking determinants of $A\\,\\text{{adj}}(A) = \\det(A)I$ gives $\\det(A^*) = (\\det A)^{{{n}-1}} = {ans}$.",
        misc_codes=("ul_adjugate_trans_err", "ul_det_scalar_power_drop", "ul_matmul_dim_mismatch"),
    )


def _ul_m2_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        answers = ("$(B^{-1})^TA$", "$A(B^{-1})^T$", "$B^TA$", "$(B^{-1})^TA^{-1}$")
        return kc_spec(
            stem_zh="对任意同阶可逆实阵 $A,B$，化简 $(A^{-1}B^T)^{-1}$。",
            stem_en="For arbitrary invertible real matrices $A,B$ of the same order, simplify $(A^{-1}B^T)^{-1}$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "ul_inv_trans_order_keep",
                "ul_matmul_commute_assume",
                "ul_matmul_dim_mismatch",
            ),
            explanation_zh="逆乘积时先颠倒因子次序，再分别求逆。所得 $(B^{-1})^TA$ 与原式内的矩阵相乘得单位阵。",
            explanation_en="Reverse the factors and invert each. Multiplication of $(B^{-1})^TA$ by $A^{-1}B^T$ gives the identity.",
        )
    return kc_spec(
        stem_zh="设 $A, B$ 均为同阶可逆矩阵。以下哪个公式对任意阶数都成立，给出 $(AB)^{-1}$？",
        stem_en="If $A$ and $B$ are invertible $n\\times n$ matrices, which formula for $(AB)^{-1}$ holds in all dimensions?",
        correct_zh="$B^{-1} A^{-1}$",
        correct_en="$B^{-1} A^{-1}$",
        distractors_zh=["$A^{-1} B^{-1}$", "$B^{-1} A$", "$A^T B^T$"],
        distractors_en=["$A^{-1} B^{-1}$", "$B^{-1} A$", "$A^T B^T$"],
        explanation_zh="验证 $(AB)(B^{-1}A^{-1}) = A(BB^{-1})A^{-1} = I$，即矩阵求逆遵循反序律。",
        explanation_en="Check $(AB)(B^{-1}A^{-1}) = A I A^{-1} = I$, reversing the product order.",
        misc_codes=(
            "ul_inv_trans_order_keep",
            "ul_matmul_commute_assume",
            "ul_matmul_dim_mismatch",
        ),
    )


def _ul_m3_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        answers = ("$(2,3)$", "$(3,2)$", "$(6,2)$", "$(3,4)$")
        return kc_spec(
            stem_zh="对方程 $x+2y=8$ 交换系数列后，写成 $2u+v=8$。新解 $(u,v)=(3,2)$ 对应的原解是什么？",
            stem_en="After the coefficient columns of $x+2y=8$ are swapped, the equation is $2u+v=8$. Which original solution corresponds to $(u,v)=(3,2)$?",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=("ul_row_col_ops_mixed", "ul_elem_mat_left_right", "ul_rank_ineq_dir_err"),
            explanation_zh="列交换也交换未知量的角色，故 $x=v=2$，$y=u=3$。代回得 $2+6=8$。",
            explanation_en="Swapping columns interchanges the variables. Thus $x=v=2$ and $y=u=3$, which give $2+6=8$.",
        )
    return kc_spec(
        stem_zh=r"用增广阵 $[A\mid b]$ 解方程或用 $[A\mid I]$ 求逆。若不做额外换元且要求始终按原列序直接读出结果，哪类操作普遍适用？",
        stem_en=r"When solving with $[A\mid b]$ or inverting with $[A\mid I]$, which method works in general without changing variables or tracking column permutations?",
        correct_zh="对整个增广阵做初等行变换",
        correct_en="Apply elementary row operations to the whole augmented matrix",
        distractors_zh=[
            "任意交替使用行列变换",
            "只对系数列做变换而保持右端不动",
            "将常数列与主元列交换且照原编号读解",
        ],
        distractors_en=[
            "Mix row and column operations freely",
            "Transform just the coefficient columns and leave the right side unchanged",
            "Swap the last column with a pivot column and read the original coordinates",
        ],
        misc_codes=("ul_row_col_ops_mixed", "ul_elem_mat_left_right", "ul_rank_ineq_dir_err"),
        explanation_zh="初等行变换同时左乘同一可逆矩阵。列操作则可能改变未知量含义，必须另行追踪。",
        explanation_en="Row operations act by invertible left multiplication on both blocks. Column operations may change the variables and require extra bookkeeping.",
    )


def _ul_m3_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        answers = ("$3$", "$4$", "$7$", r"$42$")
        return kc_spec(
            stem_zh=r"设 $A$ 为 $6\times4$ 列满秩矩阵，$B$ 为 $4\times7$ 矩阵且秩为三。求 $r(AB)$。",
            stem_en=r"$A$ has size $6\times4$ and full column rank. $B$ has size $4\times7$ and rank three. Find the rank of $AB$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=("ul_rank_ineq_dir_err", "ul_row_col_ops_mixed", "ul_elem_mat_left_right"),
            explanation_zh="$A$ 单射，限制在 $B$ 的像空间上仍单射，像的三维独立方向均得到保留。",
            explanation_en="Since $A$ is injective, it preserves the dimension of the image of $B$, namely three.",
        )
    answers = ("$(2,3)$", "$(3,2)$", "$(2,2)$", "$(1,4)$")
    return kc_spec(
        stem_zh=r"实矩阵 $A$ 为 $4\times3$ 且秩二，$B$ 为 $3\times5$ 且秩三。求 $AB$ 的秩与核维数，按此顺序作答。",
        stem_en=r"Real matrices $A,B$ have sizes $4\times3,3\times5$ and ranks two and three respectively. Give the rank and nullity of $AB$, in that order.",
        correct_zh=answers[0],
        correct_en=answers[0],
        distractors_zh=answers[1:],
        distractors_en=answers[1:],
        misc_codes=("ul_rank_ineq_dir_err", "ul_row_col_ops_mixed", "ul_elem_mat_left_right"),
        explanation_zh="$B$ 满行秩，故 $AB$ 与 $A$ 的像相同，秩为二。乘积有五列，核维数为三。",
        explanation_en="Full row rank of $B$ gives $AB$ the same image as $A$. The product has rank two and five columns, so its nullity is three.",
    )


def _ul_m4_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        answers = ("$4$", "$0$", "$3$", r"$21$")
        return kc_spec(
            stem_zh="七个三维列向量组成的矩阵秩为三。使七个向量的线性组合为零的系数向量构成几维空间？",
            stem_en="Seven column vectors in three dimensions form a matrix of rank three. What is the dimension of the space of coefficient vectors giving the zero combination?",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "ul_lin_indep_comb_err",
                "ul_cramer_det_zero_case",
                "ul_basis_trans_mat_dir",
            ),
            explanation_zh="按列排成矩阵，求系数相当于求核，有七个未知量和三个主元，核维数为四。",
            explanation_en="There are seven unknown coefficients and three pivots. Rank-nullity gives dimension four.",
        )
    return kc_spec(
        stem_zh="在 $\\mathbb{R}^3$ 中，任意 $4$ 个三维列向量构成的向量组 $\\alpha_1, \\alpha_2, \\alpha_3, \\alpha_4$ 满足：",
        stem_en="Any set of $4$ vectors in $\\mathbb{R}^3$ must be:",
        correct_zh="线性相关",
        correct_en="Linearly dependent",
        distractors_zh=["线性无关", "恰好构成 $\\mathbb{R}^3$ 的一组基", "其中至少有一个零向量"],
        distractors_en=[
            "Linearly independent",
            "A basis of $\\mathbb{R}^3$",
            "Guaranteed to contain the zero vector",
        ],
        explanation_zh="三维向量组秩不超过 $3 < 4$，故向量个数超过空间维数时必线性相关。",
        explanation_en="Maximum rank in $\\mathbb{R}^3$ is $3 < 4$, so $4$ vectors cannot be linearly independent.",
        misc_codes=("ul_lin_indep_comb_err", "ul_cramer_det_zero_case", "ul_basis_trans_mat_dir"),
    )


def _ul_m4_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        answers = ("$(1,1,1)^T$", "$(1,1,2)^T$", "$(2,-1,1)^T$", "$(0,0,0)^T$")
        return kc_spec(
            stem_zh=r"在 $\mathbb R^3$ 中，$v_1=(1,0,1)^T$，$v_2=(0,1,1)^T$。下列哪个向量能将二者补成一组基？",
            stem_en=r"In $\mathbb R^3$, which vector completes $v_1=(1,0,1)^T$ and $v_2=(0,1,1)^T$ to a basis?",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "ul_basis_trans_mat_dir",
                "ul_subspace_zero_closure",
                "ul_lin_indep_comb_err",
            ),
            explanation_zh="两个已知向量线性无关，张成平面 $z=x+y$。仅 $(1,1,1)^T$ 在平面外。",
            explanation_en="The two independent vectors span the plane $z=x+y$. Only $(1,1,1)^T$ lies outside it.",
        )
    return kc_spec(
        stem_zh="下列哪组三维向量组能够构成三维向量空间 $\\mathbb{R}^3$ 的一组基？",
        stem_en="Which set of $3$ vectors forms a basis of $\\mathbb{R}^3$?",
        correct_zh="$(1, 0, 0)^T,\\; (1, 1, 0)^T,\\; (1, 1, 1)^T$",
        correct_en="$(1, 0, 0)^T,\\; (1, 1, 0)^T,\\; (1, 1, 1)^T$",
        distractors_zh=[
            "$(1, 2, 3)^T,\\; (2, 4, 6)^T,\\; (0, 0, 1)^T$",
            "$(1, 0, 0)^T,\\; (0, 1, 0)^T,\\; (1, 1, 0)^T$",
            "$(1, 1, 1)^T,\\; (0, 0, 0)^T,\\; (0, 1, 1)^T$",
        ],
        distractors_en=[
            "$(1, 2, 3)^T,\\; (2, 4, 6)^T,\\; (0, 0, 1)^T$",
            "$(1, 0, 0)^T,\\; (0, 1, 0)^T,\\; (1, 1, 0)^T$",
            "$(1, 1, 1)^T,\\; (0, 0, 0)^T,\\; (0, 1, 1)^T$",
        ],
        explanation_zh="上三角列向量组行列式为 $1\\cdot 1\\cdot 1 = 1 \\neq 0$，线性无关且数目等于维数 $3$，故为基；其余各组分别成比例、共面或含零向量。",
        explanation_en="The triangular columns have determinant $1 \\neq 0$, so they are $3$ linearly independent vectors in $\\mathbb{R}^3$.",
        misc_codes=("ul_basis_trans_mat_dir", "ul_subspace_zero_closure", "ul_lin_indep_comb_err"),
    )


def _ul_m5_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        n = rng.choice((8, 9))
        r = rng.choice((2, 3))
        a = n - r
        b = 7 - r
        c = n + r
        d = 7 - a
        answers = (rf"$({a},{d})$", rf"$({r},{b})$", rf"$({a},{r})$", rf"$({b},{r})$")
        return kc_spec(
            stem_zh=rf"设矩阵 $A$ 有七行、${n}$ 列，齐次方程组基础解系含 ${r}$ 个向量。求 $A$ 的秩和左零空间维数。",
            stem_en=rf"A matrix $A$ has seven rows and ${n}$ columns. Its null space has a basis of ${r}$ vectors. Find the rank and left nullity of $A$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=("ul_rank_nullity_miss", "ul_lin_indep_comb_err", "ul_nonhomog_compat_rank"),
            explanation_zh=rf"核维数为 ${r}$，用列数减去核维数可得秩为 ${a}$。转置有七列，左零空间维数为 ${d}$。",
            explanation_en=rf"Subtract the nullity ${r}$ from the column count to get rank ${a}$. Subtract this from seven to get left nullity ${d}$.",
        )
    n = rng.choice((5, 6))
    r = rng.choice((1, 2))
    a = n - r
    b = 3 - r
    answers = (rf"$({a},{b})$", rf"$({b},{a})$", rf"$({r},{r})$", rf"$({n},3)$")
    return kc_spec(
        stem_zh=rf"实矩阵 $A$ 有三行、${n}$ 列，秩为 ${r}$。依次求 $Ax=0$ 和 $A^Ty=0$ 的基础解系所含向量数。",
        stem_en=rf"A real matrix $A$ has three rows, ${n}$ columns and rank ${r}$. Find the nullities of $A$ and $A^T$ in that order.",
        correct_zh=answers[0],
        correct_en=answers[0],
        distractors_zh=answers[1:],
        distractors_en=answers[1:],
        misc_codes=("ul_rank_nullity_miss", "ul_lin_indep_comb_err", "ul_nonhomog_compat_rank"),
        explanation_zh=rf"原阵和转置秩相同。分别用列数减去秩，得到 ${n}-{r}={a}$ 和 $3-{r}={b}$。",
        explanation_en=rf"The two ranks agree. Subtract the rank from each column count to get ${n}-{r}={a}$ and $3-{r}={b}$.",
    )


def _ul_m5_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        return kc_spec(
            stem_zh=r"实矩阵 $A$ 有四行、五列，$r(A)=r([A\mid b])=3$。$Ax=b$ 的解有何特点？",
            stem_en=r"A real matrix $A$ has four rows and five columns, with $\operatorname{rank}A=\operatorname{rank}[A\mid b]=3$. Describe the solutions of $Ax=b$.",
            correct_zh="有无穷多解，含两个自由参数",
            correct_en="Infinitely many solutions with two free parameters",
            distractors_zh=["无解", "唯一解", "有无穷多解，含一个自由参数"],
            distractors_en=[
                "No solution",
                "A unique solution",
                "Infinitely many solutions with one free parameter",
            ],
            misc_codes=(
                "ul_nonhomog_compat_rank",
                "ul_cramer_det_zero_case",
                "ul_rank_nullity_miss",
            ),
            explanation_zh="两秩相等保证相容，五个未知数中三个主元，余下两个自由。",
            explanation_en="The equal ranks ensure consistency. Three pivots among five variables leave two free parameters.",
        )
    return kc_spec(
        stem_zh="对于非齐次线性方程组 $Ax = b$（$A$ 为 $m\\times n$ 矩阵），其有唯一解的充要条件是：",
        stem_en="For $Ax = b$ ($A$ is $m\\times n$), what is necessary and sufficient for a unique solution?",
        correct_zh="$r(A) = r(A \\mid b) = n$",
        correct_en="$\\text{rank}(A) = \\text{rank}(A \\mid b) = n$",
        distractors_zh=[
            "$r(A) = r(A \\mid b) < n$",
            "$r(A) = m$ 且 $m = n$",
            "$r(A) < r(A \\mid b)$",
        ],
        distractors_en=[
            "$\\text{rank}(A) = \\text{rank}(A \\mid b) < n$",
            "$\\text{rank}(A) = m$ and $m=n$",
            "$\\text{rank}(A) < \\text{rank}(A \\mid b)$",
        ],
        explanation_zh="$r(A)=r(A\\mid b)$ 保证方程组相容有解，再要求 $r(A)=n$（无自由未知量）保证解唯一。",
        explanation_en="$\\text{rank}(A)=\\text{rank}(A\\mid b)$ ensures consistency and $= n$ ensures zero free variables.",
        misc_codes=("ul_nonhomog_compat_rank", "ul_cramer_det_zero_case", "ul_rank_nullity_miss"),
    )


def _ul_m6_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        answers = (
            r"$\{(x,y):xy=0\}$",
            r"$\{(x,y):x=y\}$",
            r"$\{(x,y):x+y=1\}$",
            r"$\{(x,y):x\ge0\}$",
        )
        return kc_spec(
            stem_zh=r"在 $\mathbb R^2$ 中，哪个集合含零向量且对实数乘法封闭，却不对加法封闭？",
            stem_en=r"Which subset of $\mathbb R^2$ contains zero and is closed under real scalar multiplication but not addition?",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "ul_subspace_zero_closure",
                "ul_nonhomog_sol_struct",
                "ul_sim_mat_order_inv",
            ),
            explanation_zh="两条坐标轴的并对数乘封闭，但两个标准基向量的和不在轴上。",
            explanation_en="The union of the coordinate axes is closed under scaling, but the sum of the two standard basis vectors lies on neither axis.",
        )
    return kc_spec(
        stem_zh="判断下列 $\\mathbb{R}^3$ 的子集中，哪一个构成 $\\mathbb{R}^3$ 的线性子空间？",
        stem_en="Which subset of $\\mathbb{R}^3$ is a linear subspace?",
        correct_zh="$W_1 = \\{(x_1, x_2, x_3)^T \\mid x_1 + 2x_2 - x_3 = 0\\}$",
        correct_en="$W_1 = \\{(x_1, x_2, x_3)^T \\mid x_1 + 2x_2 - x_3 = 0\\}$",
        distractors_zh=[
            "$W_2 = \\{(x_1, x_2, x_3)^T \\mid x_1 + x_2 + x_3 = 1\\}$",
            "$W_3 = \\{(x_1, x_2, x_3)^T \\mid x_1^2 + x_2^2 = x_3^2\\}$",
            "$W_4 = \\{(x_1, x_2, x_3)^T \\mid x_1 \\ge 0\\}$",
        ],
        distractors_en=[
            "$W_2 = \\{(x_1, x_2, x_3)^T \\mid x_1 + x_2 + x_3 = 1\\}$",
            "$W_3 = \\{(x_1, x_2, x_3)^T \\mid x_1^2 + x_2^2 = x_3^2\\}$",
            "$W_4 = \\{(x_1, x_2, x_3)^T \\mid x_1 \\ge 0\\}$",
        ],
        explanation_zh="子空间必须含零向量且对加法、数乘封闭：$W_2$ 不含 $(0,0,0)$，$W_3$ 对加法不封闭，$W_4$ 对负标量数乘不封闭。",
        explanation_en="$W_1$ is a homogeneous plane containing $0$ and closed under addition and scalar multiplication.",
        misc_codes=("ul_subspace_zero_closure", "ul_nonhomog_sol_struct", "ul_sim_mat_order_inv"),
    )


def _ul_m6_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        answers = ("$P^{-1}v$", "$Pv$", "$P^Tv$", "$v$")
        return kc_spec(
            stem_zh=r"若 $B=P^{-1}AP$，$P$ 可逆且 $Av=3v$，$v\ne0$，以下哪个向量对所有这类矩阵都必是 $B$ 对应于三的特征向量？",
            stem_en=r"Suppose $B=P^{-1}AP$, $P$ is invertible and $Av=3v$ with $v\ne0$. Which vector must always be an eigenvector of $B$ for three?",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "ul_sim_mat_order_inv",
                "ul_quad_congruence_vs_sim",
                "ul_subspace_zero_closure",
            ),
            explanation_zh="左乘 $P^{-1}$ 并插入单位阵得 $B(P^{-1}v)=3P^{-1}v$。可逆性保证新向量非零。",
            explanation_en="Insert the identity to obtain $B(P^{-1}v)=3P^{-1}v$. The transformed vector is nonzero because $P$ is invertible.",
        )
    return kc_spec(
        stem_zh="若 $n$ 阶矩阵 $A$ 与 $B$ 相似（存在可逆阵 $P$ 使 $P^{-1}AP = B$），则以下哪项可能不相等？",
        stem_en="If $A$ and $B$ are similar ($B = P^{-1}AP$), which quantity can differ between $A$ and $B$?",
        correct_zh="特征向量本身",
        correct_en="The eigenvectors themselves",
        distractors_zh=[
            "特征多项式与全部特征值",
            "矩阵的迹 $\\mathrm{tr}(A)$ 与行列式 $\\det(A)$",
            "矩阵的秩 $r(A)$",
        ],
        distractors_en=[
            "Characteristic polynomial and eigenvalues",
            "Trace and determinant",
            "Matrix rank",
        ],
        explanation_zh="相似矩阵拥有相同的特征多项式、特征值、迹、行列式和秩；但特征向量满足 $v_B = P^{-1}v_A$，通常不同。",
        explanation_en="Similar matrices share eigenvalues, trace, determinant, and rank, whereas eigenvectors transform by $P^{-1}$.",
        misc_codes=(
            "ul_sim_mat_order_inv",
            "ul_quad_congruence_vs_sim",
            "ul_subspace_zero_closure",
        ),
    )


def _ul_m7_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((2, 3, 4))
        b = rng.choice((5, 6, 7))
        d = a * b
        t = b - a + 1
        h = b - a
        answers = (rf"$-{d}$", rf"${d}$", rf"${h}$", rf"${t}$")
        return kc_spec(
            stem_zh=rf"三阶方阵有两个特征值 $-{a},{b}$，且迹为 ${t}$。求行列式。",
            stem_en=rf"A matrix of order three has two eigenvalues $-{a},{b}$ and trace ${t}$. Find its determinant.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=("ul_eigen_char_sign", "ul_det_cofactor_sign", "ul_diag_geom_mult_miss"),
            explanation_zh=rf"特征值总和为迹，缺少的根是 ${t}+{a}-{b}=1$。三根乘积为 $-{d}$。",
            explanation_en=rf"The missing root is ${t}+{a}-{b}=1$ by the trace. Multiplying the three roots gives $-{d}$.",
        )
    l1 = rng.choice([2, 3, 4])
    l2 = rng.choice([5, 6, 7])
    return kc_spec(
        stem_zh=f"已知三阶矩阵 $A$ 的特征值为 $1, {l1}, {l2}$，则 $A$ 的迹 $\\mathrm{{tr}}(A)$ 与行列式 $\\det(A)$ 分别是：",
        stem_en=f"A $3\\times 3$ matrix $A$ has eigenvalues $1, {l1}, {l2}$. Find $\\text{{tr}}(A)$ and $\\det(A)$:",
        correct_zh=f"$\\mathrm{{tr}}(A) = {1 + l1 + l2},\\; \\det(A) = {l1 * l2}$",
        correct_en=f"$\\text{{tr}}(A) = {1 + l1 + l2},\\; \\det(A) = {l1 * l2}$",
        distractors_zh=[
            f"$\\mathrm{{tr}}(A) = {l1 * l2},\\; \\det(A) = {1 + l1 + l2}$",
            f"$\\mathrm{{tr}}(A) = {l1 + l2},\\; \\det(A) = {l1 * l2}$",
            f"$\\mathrm{{tr}}(A) = {1 + l1 + l2},\\; \\det(A) = {-l1 * l2}$",
        ],
        distractors_en=[
            f"$\\text{{tr}}(A) = {l1 * l2},\\; \\det(A) = {1 + l1 + l2}$",
            f"$\\text{{tr}}(A) = {l1 + l2},\\; \\det(A) = {l1 * l2}$",
            f"$\\text{{tr}}(A) = {1 + l1 + l2},\\; \\det(A) = {-l1 * l2}$",
        ],
        explanation_zh=f"矩阵迹等于全部特征值之和 ${1}+{l1}+{l2}={1 + l1 + l2}$，行列式等于全部特征值之积 $1\\cdot {l1}\\cdot {l2}={l1 * l2}$。",
        explanation_en=f"Trace is sum of eigenvalues ($1+{l1}+{l2}$), determinant is their product ($1\\cdot{l1}\\cdot{l2}$).",
        misc_codes=("ul_eigen_char_sign", "ul_det_cofactor_sign", "ul_diag_geom_mult_miss"),
    )


def _ul_m7_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((3, 4, 5))
        return kc_spec(
            stem_zh=rf"矩阵 $\begin{{pmatrix}}2&0&{a}\\0&2&0\\0&0&5\end{{pmatrix}}$ 能否相似对角化？请选择结论和理由都正确的一项。",
            stem_en=rf"Can $\begin{{pmatrix}}2&0&{a}\\0&2&0\\0&0&5\end{{pmatrix}}$ be diagonalized? Select the correct conclusion and reason.",
            correct_zh="可以，根二的特征空间为二维",
            correct_en="Yes, the eigenspace for two has dimension two",
            distractors_zh=[
                "不可以，有重复特征值",
                "不可以，因为它不对称",
                "可以，因为任一可逆阵都能对角化",
            ],
            distractors_en=[
                "No, an eigenvalue is repeated",
                "No, the matrix is not symmetric",
                "Yes, because every invertible matrix is diagonalizable",
            ],
            misc_codes=("ul_diag_geom_mult_miss", "ul_sim_mat_order_inv", "ul_eigen_char_sign"),
            explanation_zh="减去 $2I$ 后只有第三列非零，核为二维。另一个单根提供第三个独立方向。",
            explanation_en="Subtracting $2I$ leaves one nonzero column, hence nullity two. The simple root provides a third independent direction.",
        )
    return kc_spec(
        stem_zh="判断 $3$ 阶方阵 $A = \\begin{pmatrix} 2 & 1 & 0 \\\\ 0 & 2 & 0 \\\\ 0 & 0 & 3 \\end{pmatrix}$ 能否相似对角化，正确的结论与依据是：",
        stem_en="Can $A = \\begin{pmatrix} 2 & 1 & 0 \\\\ 0 & 2 & 0 \\\\ 0 & 0 & 3 \\end{pmatrix}$ be diagonalized? Choose the conclusion with a valid justification.",
        correct_zh="不能，重特征值几何重数 $1 < 2$",
        correct_en="No, $\\lambda=2$ has geometric multiplicity $1 < 2$",
        distractors_zh=[
            "能，因为 $A$ 是上三角矩阵且主对角元非零",
            "能，因为矩阵只有两个不同特征值 $2$ 和 $3$",
            "不能，因为任一非零的非对角元都阻碍对角化",
        ],
        distractors_en=[
            "Yes, because $A$ is upper triangular and invertible",
            "Yes, because $A$ has just two distinct eigenvalues $2$ and $3$",
            "No, because any nonzero off-diagonal entry prevents diagonalization",
        ],
        explanation_zh="特征值 $\\lambda=2$ 代数重数为 $2$，但 $2I - A = \\begin{pmatrix}0 & -1 & 0\\\\0 & 0 & 0\\\\0 & 0 & -1\\end{pmatrix}$ 的秩为 $2$，几何重数 $3-2=1 < 2$，故不可对角化。",
        explanation_en="Algebraic multiplicity of $\\lambda=2$ is $2$, while $\\text{nullity}(2I-A) = 3 - 2 = 1 < 2$, so $A$ is defective.",
        misc_codes=("ul_diag_geom_mult_miss", "ul_sim_mat_order_inv", "ul_eigen_char_sign"),
    )


def _ul_m7_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        answers = (r"$(2v-u)/\sqrt{3}$", "$v-u/2$", r"$(2v+u)/\sqrt{3}$", "$v$")
        return kc_spec(
            stem_zh="实对称阵 $A$ 对同一特征值有两个独立的单位特征向量 $u,v$，且 $u^Tv=1/2$。怎样得到与 $u$ 正交的另一个单位特征向量？",
            stem_en="Unit eigenvectors $u,v$ of a real symmetric matrix for the same eigenvalue satisfy $u^Tv=1/2$. Which vector is a unit eigenvector perpendicular to $u$?",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=("ul_symm_orthog_eigvec", "ul_gram_schmidt_proj_err", "ul_eigen_char_sign"),
            explanation_zh=r"$2v-u$ 与 $u$ 的内积为零，长度平方为三。除以 $\sqrt3$ 后仍在同一特征空间。",
            explanation_en="The vector $2v-u$ has zero dot product with $u$ and squared norm three. Normalizing preserves the eigenspace.",
        )
    return kc_spec(
        stem_zh="关于实对称矩阵 $A$（满足 $A^T = A$）的特征值与正交对角化性质，下列说法正确的是：",
        stem_en="Which property holds for every real symmetric matrix $A$ ($A^T = A$)?",
        correct_zh="特征值全为实数，不同特征值对应的特征向量必正交，且必可正交相似对角化",
        correct_en="Real eigenvalues, orthogonal eigenspaces for distinct eigenvalues, and an orthogonal diagonalization",
        distractors_zh=[
            "实对称矩阵的特征值可能出现非实共轭根",
            "只有当实对称矩阵满秩时才能对角化",
            "一旦有重特征值就不能对角化",
        ],
        distractors_en=[
            "Eigenvalues may include nonreal conjugate pairs",
            "Diagonalizable only when $A$ has full rank",
            "Cannot be diagonalized if eigenvalues repeat",
        ],
        explanation_zh="实对称矩阵谱定理：任何实对称矩阵均存在正交阵 $Q$ 使 $Q^T A Q = \\Lambda$（即使有重特征值也能选出正交特征基）。",
        explanation_en="By the Spectral Theorem, every real symmetric matrix has real eigenvalues and an orthonormal eigenbasis.",
        misc_codes=("ul_symm_orthog_eigvec", "ul_gram_schmidt_proj_err", "ul_eigen_char_sign"),
    )


def _ul_m8_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        answers = (r"$-\frac{1}{2}$", r"$\frac{1}{2}$", "$-1$", r"$-\frac{1}{\sqrt{2}}$")
        return kc_spec(
            stem_zh="对 $u=(1,-1,0)$ 与 $v=(0,1,1)$，求夹角余弦。",
            stem_en="Find the cosine of the angle between $u=(1,-1,0)$ and $v=(0,1,1)$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "ul_gram_schmidt_proj_err",
                "ul_least_squares_norm_eq",
                "ul_matmul_dim_mismatch",
            ),
            explanation_zh=r"内积为负一，两长度均为 $\sqrt{2}$。除以长度之积得 $-1/2$。",
            explanation_en=r"The dot product is minus one and both lengths are $\sqrt{2}$. Divide by their product to get $-1/2$.",
        )
    return kc_spec(
        stem_zh="已知向量 $\\vec{u} = (1, 2, 2)$ 与 $\\vec{v} = (2, -2, 1)$，利用内积求两向量的夹角 $\\theta$ 及其是否正交：",
        stem_en="Given $\\vec{u} = (1, 2, 2)$ and $\\vec{v} = (2, -2, 1)$, find their inner product and angle $\\theta$:",
        correct_zh="内积 $\\vec{u}\\cdot\\vec{v} = 0$，两向量相互正交（$\\theta = 90^\\circ$）",
        correct_en="$\\vec{u}\\cdot\\vec{v} = 0$, so they are orthogonal ($\\theta = 90^\\circ$)",
        distractors_zh=[
            "内积 $\\vec{u}\\cdot\\vec{v} = 4$，夹角为锐角",
            "内积 $\\vec{u}\\cdot\\vec{v} = -4$，夹角为钝角",
            "两向量共线平行（$\\theta = 0^\\circ$）",
        ],
        distractors_en=[
            "$\\vec{u}\\cdot\\vec{v} = 4$, an acute angle",
            "$\\vec{u}\\cdot\\vec{v} = -4$, an obtuse angle",
            "Vectors are collinear ($\\theta = 0^\\circ$)",
        ],
        explanation_zh="$\\vec{u}\\cdot\\vec{v} = 1\\times 2 + 2\\times(-2) + 2\\times 1 = 2 - 4 + 2 = 0$，故夹角为 $90^\\circ$（正交）。",
        explanation_en="$1(2) + 2(-2) + 2(1) = 0$, so $\\vec{u} \\perp \\vec{v}$.",
        misc_codes=(
            "ul_gram_schmidt_proj_err",
            "ul_least_squares_norm_eq",
            "ul_matmul_dim_mismatch",
        ),
    )


def _ul_m8_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        answers = (r"$1,\ \{i,-i\}$", r"$-1,\ \{1,-1\}$", r"$1,\ \{1,1\}$", r"$-1,\ \{i,-i\}$")
        return kc_spec(
            stem_zh="将平面向量 $(2,3)^T$ 变成 $(-3,2)^T$ 的逆时针直角旋转矩阵 $Q$，其行列式和复特征值分别是什么？",
            stem_en="A quarter turn counterclockwise sends $(2,3)^T$ to $(-3,2)^T$. What are its determinant and complex eigenvalues?",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "ul_symm_orthog_eigvec",
                "ul_inv_trans_order_keep",
                "ul_gram_schmidt_proj_err",
            ),
            explanation_zh="两列为 $(0,1)^T,(-1,0)^T$，行列式为一。特征多项式为 $t^2+1$。",
            explanation_en="The columns are $(0,1)^T,(-1,0)^T$. The determinant is one and the characteristic polynomial is $t^2+1$.",
        )
    return kc_spec(
        stem_zh="若 $n$ 阶实矩阵 $Q$ 满足 $Q^T Q = I$（正交矩阵），则以下关于 $Q$ 的性质正确的是：",
        stem_en="If $Q$ is a real orthogonal matrix ($Q^T Q = I$), which property holds?",
        correct_zh="$Q^{-1} = Q^T$，且 $\\det(Q) = \\pm 1$、保持向量内积与长度不变",
        correct_en="$Q^{-1} = Q^T$, $\\det(Q) = \\pm 1$, and $Q$ preserves inner products and lengths",
        distractors_zh=[
            "$Q$ 必定是对称矩阵且 $\\det(Q) = 1$",
            "$Q$ 在复数域中的特征值也必须全为实数，且只能取正负一",
            "$Q$ 的各列向量之间互相正交但模长可以不为 $1$",
        ],
        distractors_en=[
            "$Q$ must be symmetric with $\\det(Q) = 1$",
            "All eigenvalues of $Q$ must be real $\\pm 1$",
            "Columns of $Q$ are orthogonal but need not be unit vectors",
        ],
        explanation_zh="$Q^T Q=I \\implies Q^{-1}=Q^T$，取行列式 $(\\det Q)^2 = 1 \\implies \\det Q = \\pm 1$；$(Qx)^T(Qy) = x^T Q^T Q y = x^T y$ 保内积。",
        explanation_en="$Q^T Q = I$ implies $Q^{-1}=Q^T$, $\\det(Q)=\\pm 1$, and $\\|Qx\\| = \\|x\\|$.",
        misc_codes=("ul_symm_orthog_eigvec", "ul_inv_trans_order_keep", "ul_gram_schmidt_proj_err"),
    )


def _ul_m8_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((3, 5, 7))
        b = a + 4
        c = a + 2
        d = a + b
        answers = (rf"${c}$", rf"${a}$", f"${fmt_frac(Fraction(a * a + b * b, 2))}$", rf"${d}$")
        return kc_spec(
            stem_zh=rf"两次观测为 ${a},{b}$。用同一个实数 $x$ 等权拟合两次观测，最小二乘解是多少？",
            stem_en=rf"Fit a common real value $x$ to observations ${a},{b}$ with equal weights. What is the least-squares estimate?",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "ul_least_squares_norm_eq",
                "ul_gram_schmidt_proj_err",
                "ul_matmul_dim_mismatch",
            ),
            explanation_zh=rf"常数列为 $(1,1)^T$。正规方程是 $2x={d}$，故拟合值为 ${c}$。",
            explanation_en=rf"The design column is $(1,1)^T$. The normal equation $2x={d}$ gives $x={c}$.",
        )
    return kc_spec(
        stem_zh="当线性方程组 $Ax = b$ 无解时，最小二乘法寻求使误差范数的平方 $\\|Ax - b\\|_2^2$ 最小的实数域近似解 $\\hat{x}$，其所满足的正规方程（法方程）是：",
        stem_en="For a real system, when $Ax = b$ is inconsistent, the least-squares minimizer $\\hat{x}$ of $\\|Ax - b\\|_2^2$ satisfies the normal equations:",
        correct_zh="$A^T A \\hat{x} = A^T b$",
        correct_en="$A^T A \\hat{x} = A^T b$",
        distractors_zh=["$A A^T \\hat{x} = b$", "$A^T \\hat{x} = A b$", "$A \\hat{x} = A^T b$"],
        distractors_en=["$A A^T \\hat{x} = b$", "$A^T \\hat{x} = A b$", "$A \\hat{x} = A^T b$"],
        explanation_zh="残差 $b - A\\hat{x}$ 正交于列空间 $\\mathrm{Col}(A)$，即 $A^T(b - A\\hat{x}) = 0 \\implies A^T A \\hat{x} = A^T b$。",
        explanation_en="Orthogonality of residual $b - A\\hat{x}$ to $\\text{Col}(A)$ gives $A^T(b - A\\hat{x}) = 0 \\implies A^T A \\hat{x} = A^T b$.",
        misc_codes=(
            "ul_least_squares_norm_eq",
            "ul_gram_schmidt_proj_err",
            "ul_matmul_dim_mismatch",
        ),
    )


def _ul_m9_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        a = rng.choice((3, 5, 7))
        b = 2 * a
        answers = (rf"$-{b}$", rf"$-{a}$", rf"${2 * a * a}$", f"${fmt_frac(Fraction(-a, 2))}$")
        return kc_spec(
            stem_zh=rf"矩阵 $A=\begin{{pmatrix}}1&-{a}\\-{a}&2\end{{pmatrix}}$，二次型 $x^TAx$ 中 $x_1x_2$ 的系数是多少？",
            stem_en=rf"For $A=\begin{{pmatrix}}1&-{a}\\-{a}&2\end{{pmatrix}}$, find the coefficient of $x_1x_2$ in $x^TAx$.",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "ul_quad_form_offdiag_half",
                "ul_quad_congruence_vs_sim",
                "ul_pos_def_sylvester_err",
            ),
            explanation_zh=rf"交叉项由两个非对角元各贡献一次，系数为 $-{a}-{a}=-{b}$。",
            explanation_en=rf"The two off-diagonal entries each contribute once. Their sum is $-{b}$.",
        )
    c = rng.choice([4, 6, 8])
    return kc_spec(
        stem_zh=f"二次型 $f(x_1, x_2) = x_1^2 + {c}x_1 x_2 + 2x_2^2$ 对应的实对称矩阵中，非对角元 $a_{{12}}$ 的值为：",
        stem_en=f"In the symmetric matrix for quadratic form $x_1^2 + {c}x_1 x_2 + 2x_2^2$, find off-diagonal entry $a_{{12}}$:",
        correct_zh=f"${c // 2}$",
        correct_en=f"${c // 2}$",
        distractors_zh=[f"${c}$", f"${fmt_frac(Fraction(-c, 4))}$", rf"${-2 * c}$"],
        distractors_en=[f"${c}$", f"${fmt_frac(Fraction(-c, 4))}$", rf"${-2 * c}$"],
        explanation_zh=f"交叉项系数 ${c}$ 由对称矩阵两个非对角元 $a_{{12}}+a_{{21}}=2a_{{12}}$ 分担，故 $a_{{12}} = {c}/2 = {c // 2}$。",
        explanation_en=f"Split cross-term ${c}$ equally between $a_{{12}}$ and $a_{{21}}$, giving $a_{{12}} = {c // 2}$.",
        misc_codes=(
            "ul_quad_form_offdiag_half",
            "ul_quad_congruence_vs_sim",
            "ul_pos_def_sylvester_err",
        ),
    )


def _ul_m9_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        answers = ("$(1,1,-1,0)$", "$(1,-1,-1,0)$", "$(1,1,1,-1)$", "$(1,1,0,0)$")
        return kc_spec(
            stem_zh="某四元二次型经可逆实换元化为 $-3y_1^2+2y_2^2+7y_3^2$。另一对角标准形可能有哪些系数？",
            stem_en="An invertible real substitution reduces a four-variable quadratic form to $-3y_1^2+2y_2^2+7y_3^2$. Which list of diagonal coefficients is possible after another invertible real change?",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "ul_quad_congruence_vs_sim",
                "ul_quad_form_offdiag_half",
                "ul_pos_def_sylvester_err",
            ),
            explanation_zh="两正、一负、一个零必须保留。对三个非零方向按系数绝对值开方缩放并重排即可。",
            explanation_en="Preserve two positive, one negative and one zero coefficient. Rescale the three nonzero directions and reorder them.",
        )
    return kc_spec(
        stem_zh="设 $n$ 元实二次型经不同的可逆线性替换 $x = Cy$ 化为标准形 $d_1 y_1^2 + \\dots + d_n y_n^2$，惯性定理表明保持不变的量是：",
        stem_en="For a real quadratic form reduced to diagonal form by an invertible real substitution $x=Cy$, Sylvester's Law of Inertia guarantees invariance of:",
        correct_zh="正、负惯性指数 $p$ 与 $q$",
        correct_en="The counts of positive ($p$) and negative ($q$) diagonal terms",
        distractors_zh=[
            "标准形中各平方项系数的具体数值大小",
            "矩阵的特征值大小本身",
            "标准形中非零系数的绝对值之积",
        ],
        distractors_en=[
            "The exact numerical coefficients of the squares",
            "The matrix eigenvalues themselves",
            "The product of the absolute values of the nonzero coefficients",
        ],
        explanation_zh="一般合同变换可能改变特征值的大小，但正、负特征值个数（正负惯性指数）在任何实可逆合同变换下绝对不变。",
        explanation_en="Congruence $C^T A C$ can change the magnitudes of eigenvalues while preserving the counts of positive, negative, and zero eigenvalues.",
        misc_codes=(
            "ul_quad_congruence_vs_sim",
            "ul_quad_form_offdiag_half",
            "ul_pos_def_sylvester_err",
        ),
    )


def _ul_m9_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        answers = ("$t=12$", "$t>12$", "$t=6$", "$t=0$")
        return kc_spec(
            stem_zh=r"实对称矩阵 $\begin{pmatrix}3&-6\\-6&t\end{pmatrix}$ 何时半正定但不正定？",
            stem_en=r"For which $t$ is $\begin{pmatrix}3&-6\\-6&t\end{pmatrix}$ positive semidefinite but not positive definite?",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=(
                "ul_pos_def_sylvester_err",
                "ul_det_perm_inv_sign",
                "ul_quad_form_offdiag_half",
            ),
            explanation_zh="配方得 $3(x-2y)^2+(t-12)y^2$。第二项系数必须恰为零。",
            explanation_en="Complete the square to get $3(x-2y)^2+(t-12)y^2$. The second coefficient must be zero.",
        )
    return kc_spec(
        stem_zh="对于实对称矩阵 $A = \\begin{pmatrix} 2 & 2 \\\\ 2 & k \\end{pmatrix}$，使其对应的二次型正定的实数 $k$ 的取值范围是：",
        stem_en="For what values of $k$ is $A = \\begin{pmatrix} 2 & 2 \\\\ 2 & k \\end{pmatrix}$ positive definite?",
        correct_zh="$k > 2$",
        correct_en="$k > 2$",
        distractors_zh=["$k \\ge 2$", "$k > 0$", "$k < 2$"],
        distractors_en=["$k \\ge 2$", "$k > 0$", "$k < 2$"],
        explanation_zh="由西尔维斯特顺序主子式判据：$\\Delta_1 = 2 > 0$，要求 $\\Delta_2 = 2k - 4 > 0 \\implies k > 2$。",
        explanation_en="Leading principal minors require $\\Delta_1 = 2 > 0$ and $\\Delta_2 = 2k - 4 > 0 \\implies k > 2$.",
        misc_codes=(
            "ul_pos_def_sylvester_err",
            "ul_det_perm_inv_sign",
            "ul_quad_form_offdiag_half",
        ),
    )


# ---------------------------------------------------------------------------
# v2 Union (16 flagships ∪ 29 A-tier anchors = 42 Sub-KCs)
# ---------------------------------------------------------------------------


def _ul_u01_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        perm, inv, parity_zh, parity_en = rng.choice(
            [
                ("2, 4, 1, 3", 3, "奇排列", "odd permutation"),
                ("3, 1, 4, 2", 3, "奇排列", "odd permutation"),
                ("4, 2, 1, 3", 4, "偶排列", "even permutation"),
                ("3, 4, 1, 2", 4, "偶排列", "even permutation"),
            ]
        )
        other_par_zh = "偶排列" if parity_zh == "奇排列" else "奇排列"
        other_par_en = "even permutation" if parity_en == "odd permutation" else "odd permutation"
        s_zh = rf"计算 $4$ 阶排列 $({perm})$ 的逆序数 $\tau$ 并判断其奇偶性："
        s_en = rf"Compute the inversion number $\tau$ and parity of permutation $({perm})$:"
        c_zh = rf"$\tau = {inv}$，{parity_zh}"
        c_en = rf"$\tau = {inv}$, {parity_en}"
        d_zh = [
            rf"$\tau = {inv - 1}$，{other_par_zh}",
            rf"$\tau = {inv + 1}$，{other_par_zh}",
            rf"$\tau = {inv}$，{other_par_zh}",
        ]
        d_en = [
            rf"$\tau = {inv - 1}$, {other_par_en}",
            rf"$\tau = {inv + 1}$, {other_par_en}",
            rf"$\tau = {inv}$, {other_par_en}",
        ]
        ex_zh = rf"逐对统计排在前面且大于后者的数对（非相邻也计入）得逆序数 $\tau = {inv}$，故为{parity_zh}。"
        ex_en = rf"Counting all pairs $(i<j)$ with $p_i > p_j$ gives $\tau = {inv}$ ({parity_en})."
    else:
        n, k = rng.choice([(4, 3), (5, 5), (6, 7), (4, 2), (5, 4), (6, 6)])
        s_zh = rf"将某 ${n}$ 阶排列经过 ${k}$ 次对换（每次互换两个元素位置）后，新排列的奇偶性与行列式展开项符号如何变化？"
        s_en = rf"After applying ${k}$ transpositions to a ${n}$-element permutation, how do parity and the sign of the corresponding determinant term change?"
        c_zh = r"奇偶性发生改变，行列式展开对应项符号乘以 $-1$"
        c_en = r"Parity flips and the determinant term sign is multiplied by $-1$"
        d_zh = [
            r"仅相邻对换才改变奇偶性，非相邻对换不改变奇偶性",
            rf"经过 ${k}$ 次对换后奇偶性不变，符号乘以 $+1$",
            r"奇偶性取决于排列长度 $n$ 而与对换次数奇偶性无关",
        ]
        d_en = [
            r"Only adjacent transpositions flip parity",
            rf"After ${k}$ transpositions parity stays unchanged ($+1$)",
            r"Parity depends on $n$ rather than transposition count",
        ]
        ex_zh = rf"任意一次对换（无论相邻与否）必改变排列奇偶性；${k}$ 为奇数，经 ${k}$ 次对换后奇偶性反转、符号变号。"
        ex_en = rf"Every transposition flips parity; ${k}$ is odd, so parity flips and the term gets $-1$."
        if k % 2 == 0:
            c_zh, d_zh[1] = d_zh[1], c_zh
            c_en, d_en[1] = d_en[1], c_en
            ex_zh = rf"每对换一次，排列奇偶性翻转。${k}$ 次对换可以两两配对，最终奇偶性与对应项符号均不变。"
            ex_en = rf"Each transposition reverses parity. The ${k}$ transpositions pair off, so the original parity and the sign of the corresponding term are preserved."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("ul_perm_inv_nonadj_miss", "ul_det_perm_inv_sign", "sign_inversion"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（明晰定义）：逆序数统计所有满足前大后小的序对（含非相邻）。",
            r"第2步（对换定理）：每作一次对换，排列奇偶性必反转一次。",
            r"第3步（符号判定）：奇排列对应行列式展开项冠负号，偶排列冠正号。",
        ),
    )


def _ul_u01_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        n = rng.choice([3, 4])
        k = rng.choice([2, 3])
        d = rng.choice([2, 3, 5])
        ans = (k**n) * d
        d_vals = [k * d, -d]
        s_zh = rf"设 ${n}$ 阶方阵 $D$ 满足 $\det(D) = {d}$，将 $D$ 先转置，再将整个矩阵乘 ${k}$，并交换第 $1$、$2$ 行后将第 $3$ 行加到第 $1$ 行，所得矩阵行列式为："
        s_en = rf"For ${n}\times {n}$ matrix $D$ with $\det(D)={d}$, compute $\det$ after transposing $D$, scaling by ${k}$, swapping rows $1,2$, and adding row $3$ to row $1$:"
        c_zh = rf"${-ans}$"
        c_en = rf"${-ans}$"
        d_zh = [rf"${ans}$", rf"${-d_vals[0]}$", rf"${d_vals[1]}$"]
        d_en = [rf"${ans}$", rf"${-d_vals[0]}$", rf"${d_vals[1]}$"]
        ex_zh = rf"$\det(({k}D^T)) = {k}^{n}\det(D) = {ans}$，交换两行变号为 $-{ans}$，倍加行变换不改行列式值。"
        ex_en = rf"$\det({k}D^T) = {k}^{n}({d}) = {ans}$; swapping two rows negates to $-{ans}$, row replacement keeps it unchanged."
    else:
        n = rng.choice([3, 4])
        k = rng.choice([2, 3])
        d = rng.choice([4, 5, 7])
        s_zh = rf"已知 ${n}$ 阶矩阵 $A$ 满足 $\det(A) = {d}$，若将 $A$ 的每一列均乘以 $-{k}$，则新矩阵行列式 $\det(-{k}A)$ 等于（注意阶数奇偶与负号幂次）："
        s_en = rf"If ${n}\times {n}$ matrix $A$ has $\det(A)={d}$, compute $\det(-{k}A)$:"
        sign_ans = ((-k) ** n) * d
        c_zh = rf"${sign_ans}$"
        c_en = rf"${sign_ans}$"
        alt1 = -k * d
        alt2 = k**n * d if sign_ans < 0 else -(k**n * d)
        alt3 = d
        d_zh = [rf"${alt1}$", rf"${alt2}$", rf"${alt3}$"]
        d_en = [rf"${alt1}$", rf"${alt2}$", rf"${alt3}$"]
        ex_zh = rf"每列各提出一个公因子 $-{k}$ 共提 ${n}$ 次：$\det(-{k}A) = (-{k})^{n}\det(A) = {sign_ans}$。"
        ex_en = (
            rf"Factoring $-{k}$ from each of ${n}$ columns gives $(-{k})^{n}\det(A) = {sign_ans}$."
        )
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("ul_det_scalar_power_drop", "ul_det_perm_inv_sign", "ul_det_row_add_scale_err")
        if unseen
        else ("ul_det_perm_inv_sign", "ul_det_scalar_power_drop", "ul_det_row_add_scale_err"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（转置不变性）：$\det(D^T) = \det(D)$。",
            r"第2步（数乘提幂次）：$n$ 阶矩阵 $\det(kA) = k^n\det(A)$。",
            r"第3步（换行与倍加）：交换两行变号，某行倍加到另一行行列式不变。",
        ),
    )


def _ul_u01_t10_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        n = rng.choice([3, 4, 5])
        s_zh = rf"对于 ${n}$ 元线性方程组 $Ax = b$，克拉默（Cramer）法则能够直接给出唯一解 $x_j = \frac{{D_j}}{{D}}$ 的充要适用条件是："
        s_en = rf"For a linear system $Ax = b$ with ${n}$ unknowns, when does Cramer's rule apply to give $x_j = D_j / D$?"
        c_zh = rf"系数矩阵 $A$ 为 ${n}\times {n}$ 方阵且系数行列式 $D = \lvert A\rvert \neq 0$"
        c_en = rf"$A$ is a square ${n}\times {n}$ matrix and $\det(A) \neq 0$"
        d_zh = [
            r"只要方程个数不少于未知数个数就能直接套用",
            r"当 $D = \lvert A\rvert = 0$ 时方程组一定无解",
            r"当 $D = \lvert A\rvert = 0$ 且所有 $D_j = 0$ 时方程组必定有无穷多解",
        ]
        d_en = [
            r"Whenever rows are at least equal to columns",
            r"When $\det(A) = 0$, the system is inconsistent",
            r"When $\det(A) = 0$ and all $D_j = 0$, there are infinitely many solutions",
        ]
        ex_zh = r"克拉默法则仅适用于方程数等于未知数个数的方阵系统且 $|A|\neq 0$；$|A|=0$ 且 $D_j=0$ 时可能无穷解也可能无解，须退回增广阵求秩。"
        ex_en = r"Cramer's rule requires a square $A$ with $\det(A)\neq 0$; if $\det(A)=0$ and all $D_j=0$, it can still be inconsistent."
    else:
        k = rng.choice([2, 3, 4])
        s_zh = rf"当齐次方程组 $Ax = 0$（$A$ 为 ${k}\times {k}$ 方阵）的系数行列式 $\lvert A\rvert = 0$ 时，关于解的个数正确的是："
        s_en = rf"For a homogeneous ${k}\times {k}$ system $Ax = 0$ with $\det(A) = 0$, what holds for its solution set?"
        c_zh = r"除零向量外还存在非零解，此时不能用克拉默公式求商"
        c_en = r"There are nonzero solutions in addition to zero. The determinant quotient is undefined"
        d_zh = [
            r"因 $|A|=0$ 且右端全零，方程组无解",
            r"依然只有唯一零解 $x = 0$",
            r"可用 $D_j/D = 0/0$ 直接断定恰有唯一非零解",
        ]
        d_en = [
            r"The system is inconsistent because $\det(A) = 0$",
            r"Zero vector is still the unique solution",
            r"Ratio $0/0$ implies a unique nontrivial solution",
        ]
        ex_zh = (
            r"齐次方阵系统 $Ax=0$ 必有零解；$|A|=0$ 等价于 $r(A)<n$，故必有自由变量从而存在非零解。"
        )
        ex_en = r"Homogeneous $Ax=0$ is always consistent; $\det(A)=0$ means rank $<n$, guaranteeing nontrivial solutions."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "ul_cramer_det_zero_case",
            "converse_confusion",
            "ul_cramer_col_replace_or_nonsq",
        )
        if unseen
        else ("ul_cramer_col_replace_or_nonsq", "ul_cramer_det_zero_case", "converse_confusion"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（核查方阵前提）：方程数必须等于未知数个数才能定义 $\det(A)$。",
            r"第2步（校验 $\det(A)\neq 0$）：非零行列式保证唯一解 $x_j = D_j/D$。",
            r"第3步（处理退化边界）：$\det(A)=0$ 时非齐次需用增广阵秩判别，齐次必有非零解。",
        ),
    )


def _ul_u02_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a, b = rng.choice([(2, 3), (3, 4), (4, 5)])
        val = 1 * a + 2 * b
        s_zh = rf"设 $A = \begin{{pmatrix}} 1 & 2 \\ 0 & -1 \end{{pmatrix}}$，$B = \begin{{pmatrix}} {a} & 1 \\ {b} & 0 \end{{pmatrix}}$，计算乘积 $C = AB$ 的第 $1$ 行第 $1$ 列元素 $c_{{11}}$："
        s_en = rf"For $A = \begin{{pmatrix}} 1 & 2 \\ 0 & -1 \end{{pmatrix}}$ and $B = \begin{{pmatrix}} {a} & 1 \\ {b} & 0 \end{{pmatrix}}$, find entry $(1,1)$ of $AB$:"
        c_zh = rf"${val}$"
        c_en = rf"${val}$"
        d_zh = [
            rf"${a}$",
            rf"${1 + 2 * a}$",
            rf"${-b}$",
        ]
        d_en = [
            rf"${a}$",
            rf"${1 + 2 * a}$",
            rf"${-b}$",
        ]
        ex_zh = rf"标准矩阵乘法是行乘列点积：$(AB)_{{11}} = 1\times {a} + 2\times {b} = {val}$，绝非按位 Hadamard 乘积。"
        ex_en = rf"Standard matrix multiplication takes dot products of rows of $A$ with columns of $B$: $1({a})+2({b})={val}$."
    else:
        m, k, n = rng.choice([(2, 3, 4), (3, 4, 2), (4, 2, 5)])
        s_zh = rf"若 $A$ 为 ${m}\times {k}$ 矩阵、$B$ 为 ${k}\times {n}$ 矩阵，用列向量线性组合视角解释乘积 $AB$ 的第 $j$ 列与尺寸："
        s_en = rf"If $A$ is ${m}\times {k}$ and $B$ is ${k}\times {n}$, describe the size of $AB$ and its $j$-th column:"
        c_zh = (
            rf"尺寸为 ${m}\times {n}$，第 $j$ 列等于 $A$ 各列以 $B$ 第 $j$ 列元素为权重的线性组合"
        )
        c_en = rf"Size ${m}\times {n}$; col $j$ is the linear combination of columns of $A$ weighted by col $j$ of $B$"
        d_zh = [
            rf"尺寸为 ${k}\times {k}$，每个元素直接将两阵同位置的元素相乘",
            rf"尺寸为 ${m}\times {n}$，第 $j$ 列等于 $B$ 各列以 $A$ 第 $j$ 行为权重的线性组合",
            r"只有当 $A$ 与 $B$ 均为同阶方阵时 $AB$ 才有定义",
        ]
        d_en = [
            rf"Size ${k}\times {k}$, with entries obtained by multiplying matching entries of both factors",
            rf"Size ${m}\times {n}$; linear combination of columns of $B$ weighted by $A$",
            r"The product requires two square factors of the same order",
        ]
        ex_zh = rf"$A({m}\times {k}) B({k}\times {n})$ 内维相等即可乘，结果尺寸为 ${m}\times {n}$，且 $AB$ 的每列都是 $A$ 的列向量的线性组合。"
        ex_en = rf"Inner dimensions match (${k}={k}$), giving ${m}\times {n}$, and column $j$ of $AB$ equals $A(B_{{:,j}})$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("ul_matmul_hadamard_entrywise", "formula_misapplied", "ul_matmul_dim_mismatch")
        if unseen
        else ("ul_matmul_hadamard_entrywise", "ul_matmul_dim_mismatch", "formula_misapplied"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（查内维匹配）：$A$ 的列数必须等于 $B$ 的行数。",
            r"第2步（行乘列点积）：$(AB)_{ij} = \sum_r a_{ir} b_{rj}$。",
            r"第3步（列组合视角）：$(AB)_{:,j} = A \cdot b_j$ 是 $A$ 各列的线性组合。",
        ),
    )


def _ul_u02_t04_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        k = rng.choice([2, 3, 4])
        s_zh = rf"设 $A, B$ 为同阶方阵（例如维度为 ${k}\times {k}$），将矩阵乘积 $(A + B)^2$ 展开，恒成立的正确表达式是："
        s_en = rf"For ${k}\times {k}$ matrices $A$ and $B$, which expansion of $(A + B)^2$ holds in general?"
        c_zh = r"$A^2 + AB + BA + B^2$"
        c_en = r"$A^2 + AB + BA + B^2$"
        d_zh = [
            r"$A^2 + 2AB + B^2$",
            r"$A^2 + B^2$",
            r"$A^2 + 2BA + B^2$",
        ]
        d_en = [
            r"$A^2 + 2AB + B^2$",
            r"$A^2 + B^2$",
            r"$A^2 + 2BA + B^2$",
        ]
        ex_zh = r"先用分配律保留两项交叉乘积，得 $(A+B)(A+B) = A^2 + AB + BA + B^2$；仅当 $AB=BA$ 时才等于 $A^2+2AB+B^2$。"
        ex_en = r"Without assuming that $A$ and $B$ commute, expansion gives $(A+B)^2 = A^2 + AB + BA + B^2$."
    else:
        n = rng.choice([2, 3, 4])
        s_zh = rf"在 ${n}$ 阶方阵代数中，关于矩阵非交换律及零因子的反例判断，正确的是："
        s_en = rf"In the algebra of ${n}\times {n}$ matrices, which statement about noncommutativity and zero divisors is true?"
        c_zh = r"存在非零方阵 $A\neq O, B\neq O$ 使得 $AB = O$，且由 $AB = AC$ ($A\neq O$) 不能消去 $A$ 得 $B = C$"
        c_en = r"Nonzero $A, B$ can satisfy $AB = O$, and $AB = AC$ ($A \neq O$) does not imply $B = C$"
        d_zh = [
            r"若 $AB = O$，则必有 $A = O$ 或 $B = O$",
            r"$(A + B)(A - B) = A^2 - B^2$ 对任意同阶方阵恒成立",
            r"若 $AB = AC$ 且 $A \neq O$，两边可同时左约去 $A$ 得 $B = C$",
        ]
        d_en = [
            r"If $AB = O$, then $A = O$ or $B = O$",
            r"$(A + B)(A - B) = A^2 - B^2$ holds for all square matrices",
            r"$AB = AC$ with $A \neq O$ implies $B = C$",
        ]
        ex_zh = r"取 $A$ 为首个坐标轴上的投影，$B$ 为第二轴上的投影，$C=O$。此时 $AB=AC=O$ 而 $B\ne C$，非零不能代替可逆。"
        ex_en = r"Take the projections $A,B$ onto the first two distinct coordinate axes and $C=O$. Both products vanish but $B\ne C$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("formula_misapplied", "ul_matmul_commute_assume", "ul_matmul_dim_mismatch")
        if unseen
        else ("ul_matmul_commute_assume", "formula_misapplied", "ul_matmul_dim_mismatch"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（逐项分配）：保留乘积左右顺序展开 $(A+B)(A+B)$。",
            r"第2步（禁止硬并项）：未给出 $AB=BA$ 时绝不可把 $AB+BA$ 合并为 $2AB$。",
            r"第3步（零因子警示）：非可逆非零矩阵不可直接约去。",
        ),
    )


def _ul_u02_t08_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        k = rng.choice([2, 3, 5])
        s_zh = rf"对任意阶数 $n$ 和 $n$ 阶可逆矩阵 $A,B$且常数 $k = {k}$，则复合矩阵表达式 $({k} A^T B)^{{-1}}$ 展开后等于："
        s_en = rf"For arbitrary invertible $n\times n$ matrices $A,B$, expand $({k} A^T B)^{{-1}}$:"
        c_zh = rf"$\frac{{1}}{{{k}}} B^{{-1}} (A^{{-1}})^T$"
        c_en = rf"$\frac{{1}}{{{k}}} B^{{-1}} (A^{{-1}})^T$"
        d_zh = [
            rf"$\frac{{1}}{{{k}}} (A^{{-1}})^T B^{{-1}}$",
            rf"${k} B^{{-1}} (A^{{-1}})^T$",
            rf"$\frac{{1}}{{{k}}} B^T A^{{-1}}$",
        ]
        d_en = [
            rf"$\frac{{1}}{{{k}}} (A^{{-1}})^T B^{{-1}}$",
            rf"${k} B^{{-1}} (A^{{-1}})^T$",
            rf"$\frac{{1}}{{{k}}} B^T A^{{-1}}$",
        ]
        ex_zh = r"按反序律：$(kM)^{-1} = \frac{1}{k}M^{-1}$，且 $(A^T B)^{-1} = B^{-1}(A^T)^{-1} = B^{-1}(A^{-1})^T$。"
        ex_en = rf"Reverse-order law gives $\frac{{1}}{{{k}}} B^{{-1}}(A^T)^{{-1}} = \frac{{1}}{{{k}}} B^{{-1}}(A^{{-1}})^T$."
    else:
        c = rng.choice([2, 4, 6])
        s_zh = rf"对任意同阶可逆矩阵 $A,B$，化简转置与逆的复合表达式 $\left(({c} A B^{{-1}})^T\right)^{{-1}}$ 等于："
        s_en = rf"For invertible $A, B$, simplify $\left(({c} A B^{{-1}})^T\right)^{{-1}}$:"
        c_zh = rf"$\frac{{1}}{{{c}}} (A^{{-1}})^T B^T$"
        c_en = rf"$\frac{{1}}{{{c}}} (A^{{-1}})^T B^T$"
        d_zh = [
            rf"$\frac{{1}}{{{c}}} B^T (A^{{-1}})^T$",
            rf"${c} (A^{{-1}})^T B^T$",
            rf"$\frac{{1}}{{{c}}} A^{{-1}} B$",
        ]
        d_en = [
            rf"$\frac{{1}}{{{c}}} B^T (A^{{-1}})^T$",
            rf"${c} (A^{{-1}})^T B^T$",
            rf"$\frac{{1}}{{{c}}} A^{{-1}} B$",
        ]
        ex_zh = rf"先转置反序得 ${c}(B^{{-1}})^T A^T$，再求逆反序得 $\frac{{1}}{{{c}}}(A^T)^{{-1}}((B^{{-1}})^T)^{{-1}} = \frac{{1}}{{{c}}}(A^{{-1}})^T B^T$。"
        ex_en = rf"Transpose reverses order to ${c}(B^{{-1}})^T A^T$, then inversion reverses again to $\frac{{1}}{{{c}}}(A^{{-1}})^T B^T$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("ul_inv_trans_order_keep", "formula_misapplied", "ul_matmul_commute_assume"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（标量倒数）：$(kM)^{-1} = \frac{1}{k}M^{-1}$，注意不可漏取倒数。",
            r"第2步（逆与转置反序律）：$(XY)^{-1} = Y^{-1}X^{-1}$ 且 $(XY)^T = Y^T X^T$。",
            r"第3步（逆转置可交换）：$(A^T)^{-1} = (A^{-1})^T$，回代相乘验证得 $I$。",
        ),
    )


def _ul_u03_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        k = rng.choice([2, 3, 5])
        s_zh = rf"设 $P_1 = \begin{{pmatrix}} 0 & 1 \\ 1 & 0 \end{{pmatrix}}$，$P_2 = \begin{{pmatrix}} 1 & {k} \\ 0 & 1 \end{{pmatrix}}$，矩阵乘积 $P_1 A P_2$ 对 $2\times 2$ 矩阵 $A$ 执行了哪两步初等变换？"
        s_en = rf"With $P_1 = \begin{{pmatrix}} 0 & 1 \\ 1 & 0 \end{{pmatrix}}$ and $P_2 = \begin{{pmatrix}} 1 & {k} \\ 0 & 1 \end{{pmatrix}}$, what elementary operations does $P_1 A P_2$ perform?"
        c_zh = rf"先交换 $A$ 的第 $1$、$2$ 行，再将第 $1$ 列的 ${k}$ 倍加到第 $2$ 列"
        c_en = rf"Swap rows $1,2$, then add ${k}\times$ col $1$ to col $2$"
        d_zh = [
            rf"交换第 $1$、$2$ 列，再将第 $2$ 行的 ${k}$ 倍加到第 $1$ 行",
            rf"交换第 $1$、$2$ 行，再将第 $2$ 列的 ${k}$ 倍加到第 $1$ 列",
            rf"交换第 $1$、$2$ 行，再将第 $1$ 行的 ${k}$ 倍加到第 $2$ 行",
        ]
        d_en = [
            rf"Swap columns $1,2$, then add ${k}\times$ row $2$ to row $1$",
            rf"Swap rows $1,2$, then add ${k}\times$ col $2$ to col $1$",
            rf"Swap rows $1,2$, then add ${k}\times$ row $1$ to row $2$",
        ]
        ex_zh = rf"左乘初等阵对应行变换（$P_1 A$ 换行），右乘初等阵对应列变换：$P_2 = E_{{12}}({k})$ 把第 $1$ 列 ${k}$ 倍加到第 $2$ 列。"
        ex_en = rf"Left-multiplication acts on rows ($P_1$ swaps rows), right-multiplication acts on columns ($P_2$ adds ${k}\times$ col $1$ to col $2$)."
    else:
        c = rng.choice([2, 3, 4])
        s_zh = rf"记 $E_{{ij}}(k)$ 为在单位阵 $(i,j)$ 位置加入 $k$ 的矩阵，$E_i(k)$ 将第 $i$ 个对角元改为 $k$。对二阶阵 $A$ 先作初等行倍加“第 $2$ 行加到第 $1$ 行”、再作初等列倍乘“第 $2$ 列乘以 ${c}$”得到 $B$，则矩阵等式为："
        s_en = rf"Define $E_{{ij}}(k)$ by adding $k$ at entry $(i,j)$ of the identity and $E_i(k)$ by setting diagonal entry $i$ to $k$. Obtaining $B$ from a matrix $A$ of order two by adding row $2$ to row $1$, then scaling col $2$ by ${c}$, yields:"
        c_zh = rf"$E_{{12}}(1)\, A\, E_2({c}) = B$"
        c_en = rf"$E_{{12}}(1)\, A\, E_2({c}) = B$"
        d_zh = [
            rf"$E_2({c})\, A\, E_{{12}}(1) = B$",
            rf"$E_{{21}}(1)\, E_2({c})\, A = B$",
            rf"$A\, E_{{12}}(1)\, E_2({c}) = B$",
        ]
        d_en = [
            rf"$E_2({c})\, A\, E_{{12}}(1) = B$",
            rf"$E_{{21}}(1)\, E_2({c})\, A = B$",
            rf"$A\, E_{{12}}(1)\, E_2({c}) = B$",
        ]
        ex_zh = (
            r"行变换初等阵必须左乘在 $A$ 左边，列变换初等阵必须右乘在 $A$ 右边（简称左行右列）。"
        )
        ex_en = r"Elementary row matrices multiply on the left and elementary column matrices multiply on the right."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("ul_elem_mat_left_right", "ul_inv_trans_order_keep", "ul_matmul_dim_mismatch"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（识别左乘）：$P_1 A$ 对 $A$ 实施初等行变换。",
            r"第2步（识别右乘）：$A P_2$ 对 $A$ 实施初等列变换。",
            r"第3步（核对倍加下标）：右乘上三角初等阵 $I + k E_{12}$ 是第 $1$ 列乘 $k$ 加到第 $2$ 列。",
        ),
    )


def _ul_u03_t05_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        m = rng.choice((2, 3, 4))
        answers = ("$A^{-1}$", "$A^T$", "$A$", "$I$")
        return kc_spec(
            stem_zh=rf"对 ${m}$ 阶可逆阵 $A$，把 $[A\mid I]$ 两个块都同步右乘可逆矩阵 $Q$，使 $AQ=I$。下列哪一项对任意这样的 $A$ 都等于所得右块？",
            stem_en=rf"Right-multiply both blocks of $[A\mid I]$ by the same invertible $Q$, where $A$ has order ${m}$ and $AQ=I$. What is the resulting right block for general $A$?",
            correct_zh=answers[0],
            correct_en=answers[0],
            distractors_zh=answers[1:],
            distractors_en=answers[1:],
            misc_codes=("ul_row_col_ops_mixed", "ul_elem_mat_left_right", "ul_matmul_dim_mismatch"),
            explanation_zh="左块从 $A$ 变成 $AQ=I$，右块从 $I$ 变成 $Q=A^{-1}$。这是两块同步的列变换。任意混列不保证同一结果。",
            explanation_en="The left block is $AQ=I$ and the right one is $IQ=Q=A^{-1}$. This requires coordinated column operations within both blocks.",
            steps_zh=(
                "写出两个块分别乘 $Q$ 的结果。",
                "用左块等式求 $Q$。",
                "将右块与原矩阵按两个次序乘回。",
            ),
        )
    n = rng.choice((3, 4, 5))
    answers = ("$x=Qy$", "$x=Q^{-1}y$", "$x=Q^Ty$", "$x=y$")
    return kc_spec(
        stem_zh=rf"对 ${n}$ 元实方程组 $Ax=b$，若系数列按可逆矩阵 $Q$ 作变换 $A\mapsto AQ$，再解 $AQy=b$，给定新解 $y$，哪种变量对应关系对任意可逆 $Q$ 都成立？",
        stem_en=rf"For a real system $Ax=b$ in ${n}$ variables, replace $A$ by $AQ$ with $Q$ invertible. After solving $AQy=b$, which variable map recovers an original solution for every invertible $Q$?",
        correct_zh=answers[0],
        correct_en=answers[0],
        distractors_zh=answers[1:],
        distractors_en=answers[1:],
        misc_codes=("ul_row_col_ops_mixed", "ul_elem_mat_left_right", "ul_matmul_dim_mismatch"),
        explanation_zh="代入 $x=Qy$ 即得原方程。列变换要记录变量对应关系。整个增广阵做可逆行变换则不必另行换元。",
        explanation_en="Substitute $x=Qy$ into the original equation. Column operations require tracking the variable map. Invertible row operations on both blocks leave the variables unchanged.",
        steps_zh=(
            "先核对变量的列序。",
            "把新方程写成 $A(Qy)=b$。",
            "用 $x$ 代回 $Ax=b$，检验所有方程。",
        ),
    )


def _ul_u03_t10_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        ra, rb = rng.choice([(2, 3), (3, 4), (4, 2)])
        lo = max(ra, rb)
        hi = ra + rb
        s_zh = rf"设矩阵 $A$ 与 $B$ 行数相同，且 $r(A) = {ra},\; r(B) = {rb}$，则分块拼接矩阵 $(A, B)$ 的秩 $r(A, B)$ 所满足的最紧一般界为："
        s_en = rf"If $A$ and $B$ have the same number of rows with $\mathrm{{rank}}(A)={ra}$ and $\mathrm{{rank}}(B)={rb}$, give the tightest bounds on $\mathrm{{rank}}(A, B)$ using only these two ranks:"
        c_zh = rf"${lo} \le r(A, B) \le {hi}$"
        c_en = rf"${lo} \le \mathrm{{rank}}(A, B) \le {hi}$"
        d_zh = [
            rf"$r(A, B) = {hi}$",
            rf"${min(ra, rb)} \le r(A, B) \le {lo}$",
            rf"$0 \le r(A, B) \le {ra * rb}$",
        ]
        d_en = [
            rf"$\mathrm{{rank}}(A, B) = {hi}$",
            rf"${min(ra, rb)} \le \mathrm{{rank}}(A, B) \le {lo}$",
            rf"$0 \le \mathrm{{rank}}(A, B) \le {ra * rb}$",
        ]
        ex_zh = rf"拼接阵的列包含 $A$ 与 $B$ 的所有列，故下界为 $\max(r(A),r(B))={lo}$，上界为 $r(A)+r(B)={hi}$。"
        ex_en = rf"Column concatenation gives $\max({ra},{rb})={lo} \le \mathrm{{rank}}(A,B) \le {ra}+{rb}={hi}$."
    else:
        n, ra, rb = rng.choice([(4, 3, 2), (5, 3, 4), (6, 5, 3)])
        lb = ra + rb - n
        s_zh = rf"已知 $A, B$ 均为 ${n}$ 阶方阵，且 $r(A) = {ra},\; r(B) = {rb}$，由 Sylvester 秩不等式，乘积矩阵 $AB$ 的秩 $r(AB)$ 能达到的最小值为："
        s_en = rf"For ${n}\times {n}$ matrices $A, B$ with $\mathrm{{rank}}(A)={ra}$ and $\mathrm{{rank}}(B)={rb}$, find the Sylvester lower bound for $\mathrm{{rank}}(AB)$:"
        c_zh = rf"${ra}+{rb}-{n}={lb}$"
        c_en = rf"${ra}+{rb}-{n}={lb}$"
        d_zh = [
            rf"$\min({ra},{rb})={min(ra, rb)}$",
            rf"${ra}+{rb}-({n}+1)={ra + rb - n - 1}$",
            rf"$\max({ra},{rb})={max(ra, rb)}$",
        ]
        d_en = [
            rf"$\min({ra},{rb})={min(ra, rb)}$",
            rf"${ra}+{rb}-({n}+1)={ra + rb - n - 1}$",
            rf"$\max({ra},{rb})={max(ra, rb)}$",
        ]
        ex_zh = rf"由秩不等式 $r(A)+r(B)-n \le r(AB) \le \min(r(A),r(B))$，下界为 ${ra}+{rb}-{n}={lb}$。取 $A$ 投影到前 ${ra}$ 个坐标，$B$ 投影到后 ${rb}$ 个坐标，重叠部分可取到下界。"
        ex_en = rf"Sylvester's inequality gives $\mathrm{{rank}}(AB) \ge {ra}+{rb}-{n} = {lb}$. Project onto the first ${ra}$ and last ${rb}$ coordinates to attain the bound."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("ul_rank_sum_ineq_swap", "ul_rank_ineq_dir_err", "formula_misapplied"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（分块阵界）：$\max(r(A), r(B)) \le r(A, B) \le r(A) + r(B)$。",
            r"第2步（乘积阵界）：$r(A)+r(B)-n \le r(AB) \le \min(r(A), r(B))$。",
            r"第3步（防方向反错）：上界用 $\min$ 或加和，下界用 $\max$ 或 $r(A)+r(B)-n$。",
        ),
    )


def _ul_u04_t03_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        m = rng.choice([3, 4, 5])
        s_zh = rf"设向量组 $\alpha_1, \dots, \alpha_{{{m}}}$ 位于 $\mathbb{{R}}^n$ 中，关于其「线性相关」与「线性无关」的严格量词定义，正确的是："
        s_en = rf"For vectors $\alpha_1, \dots, \alpha_{{{m}}} \in \mathbb{{R}}^n$, which quantifier statement defines linear dependence vs independence?"
        c_zh = rf"存在不全为零的标量 $k_1,\dots,k_{{{m}}}$ 使 $\sum k_i\alpha_i = 0$ 则线性相关；仅全零解则线性无关"
        c_en = r"Dependent if there exist not-all-zero scalars $k_i$ with $\sum k_i\alpha_i=0$; independent if only all-zero"
        d_zh = [
            r"若存在一组标量使线性组合为零且其中至少一个系数为零，则线性无关",
            rf"线性相关要求组合系数 $k_1,\dots,k_{{{m}}}$ 全都不为零",
            r"只要其中任意两个向量不成比例，整组向量就必定线性无关",
        ]
        d_en = [
            r"Independent if at least one $k_i = 0$ in a zero combination",
            r"Dependent requires every scalar $k_i$ to be nonzero",
            r"Pairwise non-proportionality guarantees linear independence",
        ]
        ex_zh = r"线性相关只需「存在不全为零」（允许部分系数为 $0$）；线性无关要求「唯一全零解」。"
        ex_en = r"Dependence only needs at least one nonzero coefficient; independence requires the trivial zero solution to be unique."
    else:
        n = rng.choice([3, 4, 5])
        s_zh = rf"若 $\mathbb{{R}}^{{{n}}}$ 中向量组 $\alpha_1, \alpha_2, \alpha_3$ 线性相关，则下列说法必然成立的是："
        s_en = rf"If $\alpha_1, \alpha_2, \alpha_3 \in \mathbb{{R}}^{{{n}}}$ are linearly dependent, which statement must hold?"
        c_zh = r"其中至少有一个向量可由其余两个向量线性表出"
        c_en = r"At least one vector is a linear combination of the others"
        d_zh = [
            r"向量组中的每一个向量都能由其余向量线性表出",
            r"该向量组中必定包含零向量",
            r"任取两个向量，它们都成比例",
        ]
        d_en = [
            r"Every vector in the set can be expressed by the others",
            r"The set must contain the zero vector",
            r"Any two vectors in the set are proportional",
        ]
        ex_zh = r"取一个非零系数，移项后除以它即可表出对应向量。以标准基向量构造 $e_1,2e_1,e_2$，其中 $e_2$ 无法由前两项表出。"
        ex_en = r"Isolate a term with a nonzero coefficient and divide. In the list $e_1,2e_1,e_2$ of multiples of coordinate vectors, the first two cannot generate the last."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("ul_vec_rep_unique_vs_exist", "ul_lin_indep_comb_err", "converse_confusion")
        if unseen
        else ("ul_lin_indep_comb_err", "ul_vec_rep_unique_vs_exist", "converse_confusion"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（立齐次方程）：给定 $m$ 个向量，令 $k_1\alpha_1 + \dots + k_m\alpha_m = 0$。",
            r"第2步（判量词边界）：「存在不全为零」即相关（部分为 $0$ 亦可）；「仅有全零解」即无关。",
            r"第3步（辨析等价推论）：相关等价于「至少一个」向量可被其余向量表出。",
        ),
    )


def _ul_u04_t06_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        n = rng.choice([4, 5, 6])
        s_zh = rf"将列向量组 $A = (\alpha_1, \dots, \alpha_{{{n}}})$ 经初等行变换化为行最简形 $R$（主元位于第 $1, 3$ 列）后，欲取原向量组的一个极大线性无关组，哪种取法对任意满足条件的 $A$ 都正确："
        s_en = rf"After reducing column matrix $A = (\alpha_1,\dots,\alpha_{{{n}}})$ by row operations to RREF $R$ with pivots in columns $1, 3$, which rule always gives a maximal independent subset of the original columns:"
        c_zh = r"取「原矩阵 $A$」的第 $1, 3$ 列 $(\alpha_1, \alpha_3)$"
        c_en = r"Pick columns $1, 3$ of the original matrix $A$ ($\alpha_1, \alpha_3$)"
        d_zh = [
            r"直接取行最简形 $R$ 的第 $1, 3$ 列作为极大无关组",
            r"取行最简形 $R$ 的所有非零行构成原列向量的极大无关组",
            r"必须改用初等列变换化简后才能读取主元列位置",
        ]
        d_en = [
            r"Take columns $1, 3$ of the RREF matrix $R$ itself",
            r"Take the nonzero rows of $R$ as the column basis",
            r"Column operations must be used to identify pivot columns",
        ]
        ex_zh = r"初等行变换 $PA = R$ 等价于同解变换 $Ax=0 \iff Rx=0$，因此列之间的线性组合关系完全不变，但各列的分量可能改变，故必须回原阵 $A$ 取主元列。"
        ex_en = r"Row ops yield $PA=R$, keeping $Ax=0 \iff Rx=0$ identical, so pivot column indices transfer back to original $A$."
    else:
        c = rng.choice([2, 3, 5])
        s_zh = rf"设行最简形 $R = \begin{{pmatrix}} 1 & 0 & {c} \\ 0 & 1 & -1 \end{{pmatrix}}$ 是由原矩阵 $A=(\alpha_1, \alpha_2, \alpha_3)$ 经初等行变换得到的，则 $\alpha_3$ 用极大无关组 $(\alpha_1, \alpha_2)$ 表示的表达式为："
        s_en = rf"If $A=(\alpha_1,\alpha_2,\alpha_3)$ row-reduces to $R = \begin{{pmatrix}} 1 & 0 & {c} \\ 0 & 1 & -1 \end{{pmatrix}}$, express $\alpha_3$ in terms of $\alpha_1, \alpha_2$:"
        c_zh = rf"$\alpha_3 = {c}\alpha_1 - \alpha_2$"
        c_en = rf"$\alpha_3 = {c}\alpha_1 - \alpha_2$"
        d_zh = [
            rf"$\alpha_3 = -{c}\alpha_1 + \alpha_2$",
            rf"$\alpha_3 = {c}\alpha_1 + \alpha_2$",
            r"无法由 $R$ 看出，因为行变换改变了列向量线性表示系数",
        ]
        d_en = [
            rf"$\alpha_3 = -{c}\alpha_1 + \alpha_2$",
            rf"$\alpha_3 = {c}\alpha_1 + \alpha_2$",
            r"Row operations alter linear representation coefficients between columns",
        ]
        ex_zh = rf"因 $PA=R$ 且 $P$ 可逆，由 $R$ 的第 $3$ 列等于 ${c}e_1 - e_2$ 可反推 $\alpha_3 = {c}\alpha_1 - \alpha_2$。"
        ex_en = rf"Row reduction preserves column linear dependencies exactly: col $3$ of $R$ is ${c}e_1 - e_2$, so $\alpha_3 = {c}\alpha_1 - \alpha_2$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "ul_row_ops_row_vs_col_rel",
            "ul_max_indep_pick_rref_rows",
            "ul_row_col_ops_mixed",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（化行最简形）：对列向量排成的矩阵 $A$ 只做初等行变换得 $R$。",
            r"第2步（读主元与系数）：$R$ 中主元列位置与非主元列的线性表示系数与原组完全相同。",
            r"第3步（回取原向量）：极大无关组必须取自原矩阵 $A$ 中的列，不能假定 $R$ 的主元列就是原列。",
        ),
    )


def _ul_u04_t09_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        r = rng.choice([2, 3, 4])
        s_zh = rf"设 $\mathbb{{R}}^n$ 中两个向量组 $A, B$ 满足 $r(A) = r(B) = {r}$，要严格判定 $A$ 与 $B$ 等价（张成同一子空间），在不假定满秩的情况下，哪个三秩判据对任意允许的 $n$ 都适用："
        s_en = rf"Given two vector sets $A, B$ in $\mathbb{{R}}^n$ with $\mathrm{{rank}}(A) = \mathrm{{rank}}(B) = {r}$, which criterion characterizes equality of their spans for arbitrary admissible $n$?"
        c_zh = rf"$r(A, B) = {r}$"
        c_en = rf"$\mathrm{{rank}}(A, B) = {r}$"
        d_zh = [
            r"无需任何补充条件，秩相等即等价",
            rf"$r(A, B) = {2 * r}$",
            r"只要求向量组 $A$ 与 $B$ 所含向量个数相同",
        ]
        d_en = [
            r"No extra condition is needed; equal rank implies equivalence",
            rf"$\mathrm{{rank}}(A, B) = {2 * r}$",
            r"$A$ and $B$ must contain the same number of vectors",
        ]
        ex_zh = rf"仅 $r(A)=r(B)$ 只能保证两子空间维数相同（如 $\mathbb{{R}}^3$ 中两条不同直线秩均为 $1$ 却不等价）；必须再验 $r(A,B)={r}$ 方能保证相互表出。"
        ex_en = rf"Equal rank only means equal dimension; $\mathrm{{rank}}(A,B)={r}$ guarantees each set spans the same subspace."
    else:
        n_dim = rng.choice([4, 6, 7])
        s_zh = rf"在 $\mathbb{{R}}^{{{n_dim}}}$ 中取两组标准基向量：$A = \{{e_1, e_2\}}$ 与 $B = \{{e_3, e_4\}}$，两者 $r(A)=r(B)=2$ 却不等价，求 $r(A, B)$ 与两张成空间交集维数构成的有序对："
        s_en = rf"In $\mathbb{{R}}^{{{n_dim}}}$, $A$ and $B$ span coordinate planes intersecting only at zero (on $e_1, e_2$ and $e_3, e_4$); $\mathrm{{rank}}(A)=\mathrm{{rank}}(B)=2$ yet inequivalent. Find the pair consisting of $\mathrm{{rank}}(A, B)$ and the dimension of the intersection of the two spans."
        c_zh = r"$(4,0)$"
        c_en = r"$(4,0)$"
        d_zh = [
            r"$(2,2)$",
            r"$(0,4)$",
            r"$(4,2)$",
        ]
        d_en = [
            r"$(2,2)$",
            r"$(0,4)$",
            r"$(4,2)$",
        ]
        ex_zh = r"两个正交二维平面拼接后张成前四个坐标方向的子空间，故 $r(A,B)=4 \neq 2$，两空间正交，交集只有零向量，维数为零。"
        ex_en = r"Concatenating $e_1, e_2, e_3, e_4$ yields rank $4 \neq 2$, and the intersection has dimension zero."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "ul_vec_equiv_rank_only_trap",
            "ul_row_ops_row_vs_col_rel",
            "ul_rank_sum_ineq_swap",
        )
        if unseen
        else ("ul_vec_equiv_rank_only_trap", "ul_rank_sum_ineq_swap", "ul_row_ops_row_vs_col_rel"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（排误区）：向量组等价 $\iff$ 互相线性表出，绝不等价于 $r(A)=r(B)$。",
            r"第2步（单向表出）：$B$ 可由 $A$ 表出 $\iff r(A) = r(A, B)$。",
            r"第3步（三秩判据）：双向等价 $\iff r(A) = r(B) = r(A, B)$。",
        ),
    )


def _ul_u05_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a, b = rng.choice([(2, -3), (3, -2), (4, -1)])
        s_zh = rf"已知齐次方程组 $Ax = 0$（$4$ 个未知量 $x_1,x_2,x_3,x_4$）化为行最简形后对应方程为 $x_1 + {a}x_3 + ({b})x_4 = 0$，$x_2 - x_3 + 2x_4 = 0$。令自由未知量 $(x_3, x_4)^T$ 依次取 $(1,0)^T$ 与 $(0,1)^T$，所得基础解系为："
        s_en = rf"RREF of $Ax=0$ gives $x_1 + {a}x_3 + ({b})x_4 = 0$ and $x_2 - x_3 + 2x_4 = 0$. Setting $(x_3, x_4)^T$ to $(1,0)^T$ and $(0,1)^T$ gives fundamental solutions:"
        c_zh = rf"$\xi_1 = ({-a}, 1, 1, 0)^T,\; \xi_2 = ({-b}, -2, 0, 1)^T$"
        c_en = rf"$\xi_1 = ({-a}, 1, 1, 0)^T,\; \xi_2 = ({-b}, -2, 0, 1)^T$"
        d_zh = [
            rf"$\xi_1 = ({a}, -1, 1, 0)^T,\; \xi_2 = ({b}, 2, 0, 1)^T$",
            rf"$\xi_1 = ({-a}, 1, 1, 1)^T,\; \xi_2 = ({-b}, -2, 1, 1)^T$",
            rf"$\xi_1 = ({-a}, 1, 0, 0)^T,\; \xi_2 = ({-b}, -2, 0, 0)^T$",
        ]
        d_en = [
            rf"$\xi_1 = ({a}, -1, 1, 0)^T,\; \xi_2 = ({b}, 2, 0, 1)^T$",
            rf"$\xi_1 = ({-a}, 1, 1, 1)^T,\; \xi_2 = ({-b}, -2, 1, 1)^T$",
            rf"$\xi_1 = ({-a}, 1, 0, 0)^T,\; \xi_2 = ({-b}, -2, 0, 0)^T$",
        ]
        ex_zh = rf"移项得主变量 $x_1 = {-a}x_3 + {-b}x_4$、$x_2 = x_3 - 2x_4$，再对 $(x_3,x_4)^T$ 轮流取标准基向量 $(1,0)^T, (0,1)^T$ 保证线性无关。"
        ex_en = rf"Moving free variables to RHS flips signs ($x_1 = {-a}x_3 + {-b}x_4$, $x_2 = x_3 - 2x_4$); setting $(x_3,x_4)=e_1,e_2$ gives $\xi_1,\xi_2$."
    else:
        n, r = rng.choice([(7, 3), (5, 3), (6, 1)])
        nullity = n - r
        s_zh = rf"设 $A$ 为 $4\times {n}$ 矩阵且秩 $r(A) = {r}$，则齐次线性方程组 $Ax = 0$ 的基础解系应含多少个向量："
        s_en = rf"For $4\times {n}$ matrix $A$ with $\mathrm{{rank}}(A)={r}$, how many vectors form a fundamental solution set of $Ax=0$?"
        c_zh = rf"${nullity}$ 个向量"
        c_en = rf"Basis size ${nullity}$"
        d_zh = [
            rf"${r}$ 个向量",
            rf"${4 - r}$ 个向量",
            rf"${n}$ 个向量",
        ]
        d_en = [
            rf"Basis size ${r}$",
            rf"Basis size ${4 - r}$",
            rf"Basis size ${n}$",
        ]
        ex_zh = rf"基础解系向量个数等于自由未知量个数 $n - r(A) = {n} - {r} = {nullity}$。若基础解系为 $\xi_i$，则 $x=\sum_{{i=1}}^{{{nullity}}}k_i\xi_i$，各系数任取实数。"
        ex_en = rf"By rank-nullity, the nullspace dimension is $n - \mathrm{{rank}}(A) = {n} - {r} = {nullity}$. For basis vectors $\xi_i$, write $x=\sum_{{i=1}}^{{{nullity}}}k_i\xi_i$ with arbitrary real coefficients."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "ul_rank_nullity_miss",
            "ul_pivot_var_sign_flip_miss",
            "ul_free_var_unit_basis_err",
        )
        if unseen
        else ("ul_pivot_var_sign_flip_miss", "ul_free_var_unit_basis_err", "ul_rank_nullity_miss"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（定自由变量数）：$n - r(A)$ 即基础解系所含解向量个数。",
            r"第2步（移项反号）：将自由变量移到等号右侧写出主变量表达式。",
            r"第3步（单位阵赋值）：对自由未知量轮流赋标准单位向量得线性无关基础解系。",
        ),
    )


def _ul_u05_t06_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        n = rng.choice([4, 5, 6])
        s_zh = rf"对于 ${n}$ 元实非齐次线性方程组 $Ax = b$（增广矩阵为 $\tilde{{A}} = [A \mid b]$），若满足 $r(A) = r(\tilde{{A}}) < {n}$，则方程组解的状态为："
        s_en = rf"For a ${n}$-variable real nonhomogeneous system $Ax = b$ with $\mathrm{{rank}}(A) = \mathrm{{rank}}([A\mid b]) < {n}$, classify its solutions:"
        c_zh = r"相容且有无穷多组解"
        c_en = r"Infinitely many solutions"
        d_zh = [
            r"方程组无解",
            r"方程组有唯一解",
            r"恰有两组不同的解",
        ]
        d_en = [
            r"Inconsistent",
            r"Unique solution",
            r"Exactly two distinct solutions",
        ]
        ex_zh = r"$r(A)=r(A\mid b)$ 保证非齐次方程组相容有解，严格小于未知量个数 $n$ 表明存在自由未知量，故有无穷多解。"
        ex_en = r"$\mathrm{rank}(A)=\mathrm{rank}(A\mid b)$ ensures consistency, and $<n$ yields free variables, giving infinitely many solutions."
    else:
        r = rng.choice([2, 3, 4])
        s_zh = rf"对非齐次方程组 $Ax = b$ 的增广矩阵 $[A \mid b]$ 作初等行变换后，出现某一行 $[0, 0, \dots, 0 \mid 1]$ 且 $r(A) = {r}$，则相容性结论为："
        s_en = rf"After row-reducing $[A\mid b]$ with $\mathrm{{rank}}(A)={r}$, a row $[0, 0, \dots, 0 \mid 1]$ appears. Classify the system:"
        c_zh = rf"增广阵秩 $r(A \mid b) = {r + 1} > r(A) = {r}$，方程组「无解」"
        c_en = rf"$\mathrm{{rank}}(A\mid b) = {r + 1} > \mathrm{{rank}}(A) = {r}$, so the system is inconsistent"
        d_zh = [
            rf"此时 $r(A\mid b) = {r}$，有唯一解",
            r"此行系数全零，常数项可以忽略，故有无穷多解",
            r"直接交换最后两列可使原方程组相容",
        ]
        d_en = [
            rf"$\mathrm{{rank}}(A\mid b) = {r}$, unique solution",
            r"Ignoring the constant in this row gives infinitely many solutions of the original system",
            r"Swapping the last two columns makes the original system consistent",
        ]
        ex_zh = r"$[0,\dots,0\mid 1]$ 对应矛盾方程 $0 = 1$，使 $r(A\mid b) = r(A)+1$，系统必无解。"
        ex_en = r"The row $[0,\dots,0\mid 1]$ represents $0 = 1$, forcing $\mathrm{rank}(A\mid b) > \mathrm{rank}(A)$ and inconsistency."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("ul_rank_nullity_miss", "ul_nonhomog_compat_rank", "ul_cramer_det_zero_case")
        if unseen
        else ("ul_nonhomog_compat_rank", "ul_cramer_det_zero_case", "ul_rank_nullity_miss"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（比两秩判相容）：$r(A) < r(A\mid b)$ 直接判无解。",
            r"第2步（秩等判自由度）：$r(A) = r(A\mid b) = n$ 为唯一解。",
            r"第3步（无穷解判定）：$r(A) = r(A\mid b) < n$ 为无穷多解。",
        ),
    )


def _ul_u05_t08_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        p, q = rng.choice([(3, 2), (5, -1), (4, 3)])
        s_zh = rf"已知非齐次方程组 $Ax = b$ 的增广矩阵的行最简形为 $\begin{{pmatrix}} 1 & 0 & 2 & \mid & {p} \\ 0 & 1 & -1 & \mid & {q} \end{{pmatrix}}$，令自由变量 $x_3$ 取 $0$ 得特解 $\eta^*$，则完整通解为："
        s_en = rf"Augmented RREF of $Ax=b$ is $\begin{{pmatrix}} 1 & 0 & 2 & \mid & {p} \\ 0 & 1 & -1 & \mid & {q} \end{{pmatrix}}$. Find the general solution:"
        c_zh = rf"$x = ({p}, {q}, 0)^T + k(-2, 1, 1)^T$（$k \in \mathbb{{R}}$）"
        c_en = rf"$x = ({p}, {q}, 0)^T + k(-2, 1, 1)^T$ ($k \in \mathbb{{R}}$)"
        d_zh = [
            r"$x = k(-2, 1, 1)^T$",
            rf"$x = ({p}, {q}, 0)^T + k(2, -1, 1)^T$",
            rf"$x = k_1({p}, {q}, 0)^T + k_2(-2, 1, 1)^T$",
        ]
        d_en = [
            r"$x = k(-2, 1, 1)^T$",
            rf"$x = ({p}, {q}, 0)^T + k(2, -1, 1)^T$",
            rf"$x = k_1({p}, {q}, 0)^T + k_2(-2, 1, 1)^T$",
        ]
        ex_zh = rf"令 $x_3=0$ 直接读取特解 $\eta^*=({p},{q},0)^T$；齐次部分 $x_1=-2x_3, x_2=x_3$ 令 $x_3=1$ 得 $(-2,1,1)^T$，通解为「特解 + 齐次通解」。"
        ex_en = rf"Setting $x_3=0$ gives particular solution $({p},{q},0)^T$, and $Ax=0$ gives span of $(-2,1,1)^T$."
    else:
        c = rng.choice([2, 3, 4])
        s_zh = rf"$n$ 元实方程组 $Ax=b$ 满足 $b\ne0$、$r(A)=n-1$，且有两个不同的解 $\eta_1,\eta_2$。关于其通解及 ${c}(\eta_2 - \eta_1)$，哪项正确："
        s_en = rf"If $\eta_1 \neq \eta_2$ are two solutions of $Ax = b$ over the reals with $b\ne0$ and $\mathrm{{nullity}}(A)=1$, which statement about the general solution and ${c}(\eta_2 - \eta_1)$ holds:"
        c_zh = rf"${c}(\eta_2 - \eta_1)$ 是齐次方程 $Ax = 0$ 的非零解，通解可写为 $\eta_1 + k(\eta_2 - \eta_1)$（$k \in \mathbb{{R}}$）"
        c_en = rf"${c}(\eta_2 - \eta_1)$ is a nonzero solution of $Ax=0$. All solutions of $Ax=b$ are $\eta_1 + k(\eta_2 - \eta_1)$ for $k\in\mathbb{{R}}$"
        d_zh = [
            rf"${c}(\eta_2 - \eta_1)$ 是原非齐次方程 $Ax = b$ 的特解",
            r"通解为 $k_1\eta_1 + k_2\eta_2$，两系数独立任取",
            r"$\eta_1 + \eta_2$ 依然是 $Ax = b$ 的特解",
        ]
        d_en = [
            rf"${c}(\eta_2 - \eta_1)$ is a particular solution of $Ax = b$",
            r"General solution is $k_1\eta_1 + k_2\eta_2$ for any $k_1,k_2$",
            r"$\eta_1 + \eta_2$ still solves $Ax = b$",
        ]
        ex_zh = r"由线性性，$A(\eta_2-\eta_1) = b - b = 0$，又因零空间维数为一，非零差向量就张成它。通解是特解加此差向量的任意倍数，两特解的系数之和必须为一。"
        ex_en = r"$A(\eta_2-\eta_1) = b - b = 0$, so their nonzero difference spans the 1D nullspace; general solution is $\eta_1 + k(\eta_2-\eta_1)$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "ul_homog_sol_omit_particular",
            "ul_pivot_var_sign_flip_miss",
            "ul_row_col_ops_mixed",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（找特解）：从 $[A\mid b]$ 行最简形令自由未知量为 $0$ 得特解 $\eta^*$。",
            r"第2步（求齐次基础解）：由齐次部分移项反号得基础解系 $\xi_i$。",
            r"第3步（组合校验）：通解必须为「一个特解 $\eta^*$（无自由系数）+ 齐次通解 $\sum k_i\xi_i$」。",
        ),
    )


def _ul_u06_t01_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        k = rng.choice([1, 2, 3])
        x, y, z = k, 2 * k, 2 * k
        norm = 3 * k
        s_zh = rf"已知三维向量 $\alpha = ({x}, {y}, {z})^T$，求其欧氏范数 $\lVert \alpha \rVert$ 及单位化向量 $e = \frac{{\alpha}}{{\lVert \alpha \rVert}}$："
        s_en = rf"Find the Euclidean norm $\|\alpha\|$ and unit vector $e = \alpha/\|\alpha\|$ of $\alpha = ({x}, {y}, {z})^T$:"
        c_zh = rf"$\lVert \alpha \rVert = {norm}$，$e = \left(\frac{{1}}{{3}}, \frac{{2}}{{3}}, \frac{{2}}{{3}}\right)^T$"
        c_en = rf"$\|\alpha\| = {norm}$, $e = (1/3, 2/3, 2/3)^T$"
        d_zh = [
            rf"$\lVert \alpha \rVert = {norm * norm}$，$e = \left(\frac{{1}}{{{9 * k}}}, \frac{{2}}{{{9 * k}}}, \frac{{2}}{{{9 * k}}}\right)^T$",
            rf"$\lVert \alpha \rVert = {x + y + z}$，$e = \left(\frac{{1}}{{5}}, \frac{{2}}{{5}}, \frac{{2}}{{5}}\right)^T$",
            rf"$\lVert \alpha \rVert = {norm}$，保持原向量 $({x}, {y}, {z})^T$ 不需除范数",
        ]
        d_en = [
            rf"$\|\alpha\| = {norm * norm}$, $e = (1/{9 * k}, 2/{9 * k}, 2/{9 * k})^T$",
            rf"$\|\alpha\| = {x + y + z}$, $e = (1/5, 2/5, 2/5)^T$",
            rf"$\|\alpha\| = {norm}$, $e = ({x}, {y}, {z})^T$",
        ]
        ex_zh = rf"$\lVert \alpha\rVert = \sqrt{{{x}^2 + {y}^2 + {z}^2}} = \sqrt{{{norm * norm}}} = {norm}$，单位化各分量除以 ${norm}$ 得 $(1/3, 2/3, 2/3)^T$。"
        ex_en = rf"$\|\alpha\| = \sqrt{{{x}^2+{y}^2+{z}^2}} = {norm}$, so $\alpha/\|\alpha\| = (1/3, 2/3, 2/3)^T$."
    else:
        c = rng.choice([2, 3, 4])
        s_zh = rf"已知 $\alpha = (1, 1, 0, 0)^T$ 与 $\beta = ({c}, 0, {c}, 0)^T$，求内积 $(\alpha, \beta)$ 及两向量夹角 $\theta$ 的余弦 $\cos\theta$："
        s_en = rf"For $\alpha = (1, 1, 0, 0)^T$ and $\beta = ({c}, 0, {c}, 0)^T$, compute inner product $(\alpha, \beta)$ and $\cos\theta$:"
        c_zh = rf"$(\alpha, \beta) = {c}$，$\cos\theta = \frac{{1}}{{2}}$"
        c_en = rf"$(\alpha, \beta) = {c}$, $\cos\theta = 1/2$"
        d_zh = [
            rf"$(\alpha, \beta) = {c}$，$\cos\theta = \frac{{1}}{{4}}$",
            rf"$(\alpha, \beta) = {2 * c}$，$\cos\theta = 1$",
            rf"$(\alpha, \beta) = {c}$，夹角为向量而非常数",
        ]
        d_en = [
            rf"$(\alpha, \beta) = {c}$, $\cos\theta = 1/4$",
            rf"$(\alpha, \beta) = {2 * c}$, $\cos\theta = 1$",
            rf"$(\alpha, \beta) = {c}$, angle is a vector",
        ]
        ex_zh = rf"$(\alpha,\beta) = {c}$，$\lVert\alpha\rVert = \sqrt{{2}}$，$\lVert\beta\rVert = {c}\sqrt{{2}}$，故 $\cos\theta = \frac{{{c}}}{{\sqrt{{2}}\cdot {c}\sqrt{{2}}}} = \frac{{1}}{{2}}$。"
        ex_en = rf"$(\alpha,\beta)={c}$, $\|\alpha\|=\sqrt{{2}}$, $\|\beta\|={c}\sqrt{{2}}$, hence $\cos\theta = {c}/(2\cdot {c}) = 1/2$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "ul_orthog_vec_norm_not_unit",
            "ul_matmul_dim_mismatch",
            "ul_inner_prod_vec_vs_scalar",
        )
        if unseen
        else (
            "ul_inner_prod_vec_vs_scalar",
            "ul_matmul_dim_mismatch",
            "ul_orthog_vec_norm_not_unit",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（算内积）：$(\alpha, \beta) = \alpha^T \beta$（结果为标量）。",
            r"第2步（求范数）：$\|\alpha\| = \sqrt{(\alpha,\alpha)}$，不可漏开方。",
            r"第3步（单位化/夹角）：单位向量为 $\alpha/\|\alpha\|$，夹角余弦 $\cos\theta = \frac{(\alpha,\beta)}{\|\alpha\|\|\beta\|}$。",
        ),
    )


def _ul_u06_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([4, 6, 8])
        s_zh = rf"用施密特（Gram-Schmidt）方法将三维线性无关向量组 $\alpha_1 = (1, 1, 0)^T,\; \alpha_2 = ({a}, 0, 1)^T$ 正交化：取 $\beta_1 = \alpha_1$，则第二步正交向量 $\beta_2$（未单位化前）为："
        s_en = rf"Apply Gram-Schmidt to $\alpha_1=(1,1,0)^T$ and $\alpha_2=({a},0,1)^T$ with $\beta_1=\alpha_1$. Before normalization, compute the orthogonal residual $\beta_2$:"
        half_a = a // 2
        c_zh = rf"$\beta_2 = ({half_a}, -{half_a}, 1)^T$"
        c_en = rf"$\beta_2 = ({half_a}, -{half_a}, 1)^T$"
        d_zh = [
            rf"$\beta_2 = ({a - 1}, -1, 1)^T$",
            rf"$\beta_2 = ({a + half_a}, {half_a}, 1)^T$",
            rf"$\beta_2 = ({half_a}, {half_a}, 1)^T$",
        ]
        d_en = [
            rf"$\beta_2 = ({a - 1}, -1, 1)^T$",
            rf"$\beta_2 = ({a + half_a}, {half_a}, 1)^T$",
            rf"$\beta_2 = ({half_a}, {half_a}, 1)^T$",
        ]
        ex_zh = rf"$\frac{{(\alpha_2,\beta_1)}}{{(\beta_1,\beta_1)}} = \frac{{{a}}}{{2}} = {half_a}$，故 $\beta_2 = ({a},0,1)^T - {half_a}(1,1,0)^T = ({half_a}, -{half_a}, 1)^T$，验证 $(\beta_1,\beta_2)=0$。"
        ex_en = rf"$\frac{{(\alpha_2,\beta_1)}}{{(\beta_1,\beta_1)}} = {half_a}$, giving $\beta_2 = ({half_a}, -{half_a}, 1)^T$ with $(\beta_1,\beta_2)=0$."
    else:
        c = rng.choice([2, 3, 5])
        s_zh = rf"施密特正交化已得 $\beta_1=\alpha_1=({c},{c},0)^T$、$\beta_2=(1,-1,0)^T$，其中 $\alpha_2=\beta_1+\beta_2$。对 $\alpha_3=(1,0,1)^T$，哪一式给出未单位化的正交残量 $\beta_3$："
        s_en = rf"Gram-Schmidt has given $\beta_1=\alpha_1=({c},{c},0)^T$ and $\beta_2=(1,-1,0)^T$ from $\alpha_2=\beta_1+\beta_2$. For $\alpha_3=(1,0,1)^T$, which formula gives the residual $\beta_3$ before normalization?"
        c_zh = r"$\beta_3 = \alpha_3 - \frac{(\alpha_3, \beta_1)}{(\beta_1, \beta_1)}\beta_1 - \frac{(\alpha_3, \beta_2)}{(\beta_2, \beta_2)}\beta_2$"
        c_en = r"$\beta_3 = \alpha_3 - \frac{(\alpha_3, \beta_1)}{(\beta_1, \beta_1)}\beta_1 - \frac{(\alpha_3, \beta_2)}{(\beta_2, \beta_2)}\beta_2$"
        d_zh = [
            r"$\beta_3 = \alpha_3 - \frac{(\alpha_3, \alpha_1)}{(\alpha_1, \alpha_1)}\alpha_1 - \frac{(\alpha_3, \alpha_2)}{(\alpha_2, \alpha_2)}\alpha_2$",
            r"$\beta_3 = \alpha_3 - (\alpha_3, \beta_1)\beta_1 - (\alpha_3, \beta_2)\beta_2$",
            r"$\beta_3 = \alpha_3 + \frac{(\alpha_3, \beta_1)}{(\beta_1, \beta_1)}\beta_1 + \frac{(\alpha_3, \beta_2)}{(\beta_2, \beta_2)}\beta_2$",
        ]
        d_en = [
            r"$\beta_3 = \alpha_3 - \frac{(\alpha_3, \alpha_1)}{(\alpha_1, \alpha_1)}\alpha_1 - \frac{(\alpha_3, \alpha_2)}{(\alpha_2, \alpha_2)}\alpha_2$",
            r"$\beta_3 = \alpha_3 - (\alpha_3, \beta_1)\beta_1 - (\alpha_3, \beta_2)\beta_2$",
            r"$\beta_3 = \alpha_3 + \frac{(\alpha_3, \beta_1)}{(\beta_1, \beta_1)}\beta_1 + \frac{(\alpha_3, \beta_2)}{(\beta_2, \beta_2)}\beta_2$",
        ]
        ex_zh = r"沿两条正交方向的投影分别是 $(1/2,1/2,0)^T$ 和 $(1/2,-1/2,0)^T$。系数须除以各自的长度平方，减去两项后得 $(0,0,1)^T$。"
        ex_en = r"Divide each dot product by the squared norm of its direction. Subtract $(1/2,1/2,0)^T$ and $(1/2,-1/2,0)^T$ to get $(0,0,1)^T$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "ul_gs_proj_onto_raw_alpha",
            "ul_orthog_vec_norm_not_unit",
            "ul_gram_schmidt_proj_err",
        )
        if unseen
        else (
            "ul_gram_schmidt_proj_err",
            "ul_orthog_vec_norm_not_unit",
            "ul_gs_proj_onto_raw_alpha",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（盯准正交基）：投影方向必须取已正交化的 $\beta_1,\dots,\beta_{k-1}$。",
            r"第2步（保留分母）：未单位化前投影系数为 $\frac{(\alpha_k,\beta_i)}{(\beta_i,\beta_i)}$。",
            r"第3步（内积零验）：算出 $\beta_k$ 后立刻验证 $(\beta_k,\beta_i)=0$，最后统一单位化。",
        ),
    )


def _ul_u06_t06_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        n = rng.choice([3, 4, 5])
        s_zh = rf"设 $Q$ 为 $n={n}$ 阶实正交矩阵（满足 $Q^T Q = I$），关于 $Q$ 的等价命题与性质，下列说法完全正确的是："
        s_en = rf"For $n={n}$, let $Q$ be an $n\times n$ real orthogonal matrix ($Q^T Q = I$). Which statement must hold?"
        c_zh = r"$Q^{-1} = Q^T$，$Q$ 的列向量组与行向量组均各自构成 $\mathbb{R}^n$ 的标准正交基，且 $\det(Q) = \pm 1$"
        c_en = r"$Q^{-1} = Q^T$, both columns and rows form orthonormal bases of $\mathbb{R}^n$, and $\det(Q) = \pm 1$"
        d_zh = [
            r"正交矩阵的行列式必定等于 $+1$",
            r"正交矩阵的各列只需两两正交即可，模长不必等于 $1$",
            r"任意正交矩阵必为实对称矩阵（$Q^T = Q$）",
        ]
        d_en = [
            r"Every orthogonal matrix has $\det(Q) = +1$",
            r"Columns must be orthogonal but need not have unit length",
            r"Every orthogonal matrix is symmetric ($Q^T = Q$)",
        ]
        ex_zh = r"由 $Q^T Q = I$ 得 $Q^{-1}=Q^T$ 与 $(\det Q)^2=1 \implies \det Q = \pm 1$；镜像反射正交阵行列式为 $-1$，且单位长度不可缺。"
        ex_en = r"$Q^T Q=I \implies Q^{-1}=Q^T$ and $\det(Q)=\pm 1$ (reflections have $-1$); columns/rows must be unit vectors."
    else:
        a = rng.choice([3, 4, 5])
        s_zh = rf"某三阶实正交矩阵 $Q$（$Q^T Q = I$）把向量 $x$ 映射为 $Qx$，若已知 $\lVert x \rVert = {a}$，则变换后向量的范数 $\lVert Qx \rVert$ 及 $\det(Q^2)$ 分别为："
        s_en = rf"A real orthogonal matrix of order three $Q$ maps $x$ with $\|x\|={a}$ to $Qx$. Find $\|Qx\|$ and $\det(Q^2)$:"
        c_zh = rf"$\lVert Qx \rVert = {a}$，$\det(Q^2) = 1$"
        c_en = rf"$\|Qx\| = {a}$, $\det(Q^2) = 1$"
        d_zh = [
            rf"$\lVert Qx \rVert = {a}$，$\det(Q^2) = -1$",
            r"$\lVert Qx \rVert = 1$，$\det(Q^2) = 1$",
            rf"$\lVert Qx \rVert = {a * a}$，$\det(Q^2) = 1$",
        ]
        d_en = [
            rf"$\|Qx\| = {a}$, $\det(Q^2) = -1$",
            r"$\|Qx\| = 1$, $\det(Q^2) = 1$",
            rf"$\|Qx\| = {a * a}$, $\det(Q^2) = 1$",
        ]
        ex_zh = rf"正交变换保持长度不变：$\lVert Qx\rVert^2 = x^T Q^T Q x = \lVert x\rVert^2 = {a}^2$；而 $\det(Q)=\pm 1 \implies \det(Q^2)=1$。"
        ex_en = rf"Orthogonal maps preserve norms ($\|Qx\|=\|x\|={a}$), and $\det(Q)^2 = (\pm 1)^2 = 1$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "ul_orthog_det_only_plus1",
            "ul_orthog_vec_norm_not_unit",
            "ul_inv_trans_order_keep",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（定义等价）：$Q^T Q = I \iff Q^{-1} = Q^T \iff Q Q^T = I$。",
            r"第2步（正交标准基）：列向量组与行向量组同时标准正交（缺单位长不可）。",
            r"第3步（行列式与保长）：$\det(Q) = \pm 1$（含 $-1$ 反射阵）且 $\|Qx\|=\|x\|$。",
        ),
    )


def _ul_u07_t01_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        lam = rng.choice([2, 3, -4, 0])
        s_zh = (
            rf"实方阵 $A$ 有特征值 $\lambda={lam}$。下列哪项正确描述了实特征向量 $v$ 及其像 $Av$："
        )
        s_en = rf"A real matrix $A$ has eigenvalue $\lambda={lam}$. Which statement describes a corresponding real eigenvector $v$ and its image $Av$?"
        c_zh = r"$v\ne0$，$Av$ 落在 $v$ 张成的直线上，允许 $Av=0$ 的情形是 $\lambda=0$"
        c_en = r"$v\ne0$ and $Av$ is in the span of $v$, with $Av=0$ exactly when $\lambda=0$"
        d_zh = [
            r"零向量 $v = 0$ 满足 $A0 = \lambda 0$，因此 $0$ 是所有矩阵的特征向量",
            r"特征值 $\lambda$ 不可取 $0$，一旦 $\lambda = 0$ 则 $v$ 只能是零向量",
            r"矩阵特征向量仅由特征值唯一确定，乘以非零常数后不再是特征向量",
        ]
        d_en = [
            r"The zero vector $v = 0$ is an eigenvector of every matrix",
            r"Eigenvalues $\lambda$ cannot equal $0$",
            r"Scaling an eigenvector by a nonzero constant breaks $Av = \lambda v$",
        ]
        ex_zh = r"特征向量必须非零。由 $Av=\lambda v$，正特征值保持方向，负特征值使方向反转，零特征值把该向量映到原点。"
        ex_en = r"An eigenvector is nonzero. Positive eigenvalues preserve its direction, negative ones reverse it, and zero maps it to the origin."
    else:
        c = rng.choice([2, 3, 5])
        s_zh = rf"已知二阶实可逆矩阵 $A$ 满足 $Av = {c}v$ 且 $v \neq 0$，几何上矩阵变换 $A$ 作用在向量 $v$ 上的效果是："
        s_en = rf"If a real invertible matrix $A$ of order two satisfies $Av = {c}v$ for a nonzero vector $v$, what is the geometric action of $A$ on $v$?"
        c_zh = rf"保持 $v$ 所在直线不变，因 $\lambda = {c} > 0$ 将其沿同向拉伸为原来的 ${c}$ 倍"
        c_en = rf"Preserves the line spanned by $v$ and scales its length in the same direction by ${c}$"
        d_zh = [
            rf"将向量 $v$ 逆时针旋转 ${c}$ 弧度",
            r"把 $v$ 压缩为零向量，因此 $v$ 不是特征向量",
            r"把 $v$ 映到一条垂直于原直线的直线上",
        ]
        d_en = [
            rf"Rotates $v$ by ${c}$ radians",
            r"Maps $v$ to zero so $v$ is not an eigenvector",
            r"Deflects $v$ orthogonally from its line",
        ]
        ex_zh = rf"$Av = {c}v$ 说明 $Av$ 与 $v$ 共线（保持所在直线不变）；因特征值 ${c} > 0$ 沿同向拉伸 ${c}$ 倍（若 $\lambda < 0$ 则反向共线）。"
        ex_en = rf"$Av = {c}v$ keeps $v$'s line invariant; since ${c} > 0$ it scales along the same direction by ${c}$ (negative $\lambda$ reverses direction)."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("ul_matmul_commute_assume", "ul_eigvec_zero_accepted", "ul_matmul_dim_mismatch")
        if unseen
        else ("ul_eigvec_zero_accepted", "ul_matmul_commute_assume", "ul_matmul_dim_mismatch"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（几何本质）：实特征向量的像仍在它张成的直线上，可能反向或落到原点。",
            r"第2步（非零条件）：$v = 0$ 永不是特征向量（否则任何 $\lambda$ 都成立）。",
            r"第3步（区分 $\lambda=0$）：特征值可以为 $0$（当且仅当 $A$ 奇异不可逆）。",
        ),
    )


def _ul_u07_t02_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        l1, l2, l3 = rng.choice([(1, 2, 4), (2, 3, -1), (1, -2, 5)])
        tr = l1 + l2 + l3
        det = l1 * l2 * l3
        s_zh = rf"已知三阶矩阵 $A$ 的特征值为 ${l1}, {l2}, {l3}$，按代数重数计，求 $\mathrm{{tr}}(A)$ 与 $\det(A)$ 分别是："
        s_en = rf"A $3\times 3$ matrix $A$ has eigenvalues ${l1}, {l2}, {l3}$. Use trace and determinant invariants to find $\mathrm{{tr}}(A)$ and $\det(A)$:"
        c_zh = rf"$\mathrm{{tr}}(A) = {tr},\; \det(A) = {det}$"
        c_en = rf"$\mathrm{{tr}}(A) = {tr},\; \det(A) = {det}$"
        d_zh = [
            rf"$\mathrm{{tr}}(A) = {det},\; \det(A) = {tr}$",
            rf"$\mathrm{{tr}}(A) = {l1 + l2},\; \det(A) = {det}$",
            rf"$\mathrm{{tr}}(A) = {tr},\; \det(A) = {-det}$",
        ]
        d_en = [
            rf"$\mathrm{{tr}}(A) = {det},\; \det(A) = {tr}$",
            rf"$\mathrm{{tr}}(A) = {l1 + l2},\; \det(A) = {det}$",
            rf"$\mathrm{{tr}}(A) = {tr},\; \det(A) = {-det}$",
        ]
        ex_zh = rf"矩阵迹 $\mathrm{{tr}}(A) = \sum \lambda_i = {l1}+({l2})+({l3}) = {tr}$，行列式 $\det(A) = \prod \lambda_i = {det}$。"
        ex_en = (
            rf"$\mathrm{{tr}}(A) = \sum \lambda_i = {tr}$ and $\det(A) = \prod \lambda_i = {det}$."
        )
    else:
        a, b = rng.choice([(2, 5), (3, 4), (1, 7)])
        l3 = 9 - a - b
        s_zh = rf"利用迹与特征值之和的关系求解。已知三阶矩阵 $A$ 的主对角元为 $1, 3, 5$（$\mathrm{{tr}}(A) = 9$），若已算出两个特征值为 ${a}$ 和 ${b}$，则按代数重数计，第三个特征值为："
        s_en = rf"A $3\times 3$ matrix $A$ has diagonal entries $1, 3, 5$ ($\mathrm{{tr}}(A)=9$) and two eigenvalues ${a}, {b}$. Find the third eigenvalue:"
        c_zh = rf"${l3}$"
        c_en = rf"${l3}$"
        d_zh = [rf"${9 + a + b}$", rf"${-l3}$", f"${fmt_frac(Fraction(15, a * b))}$"]
        d_en = [rf"${9 + a + b}$", rf"${-l3}$", f"${fmt_frac(Fraction(15, a * b))}$"]
        ex_zh = rf"由特征值之和等于主对角线之和（迹）$\lambda_1 + \lambda_2 + \lambda_3 = \mathrm{{tr}}(A) = 9$，得 $\lambda_3 = 9 - {a} - {b} = {l3}$。"
        ex_en = (
            rf"Since $\sum \lambda_i = \mathrm{{tr}}(A) = 9$, $\lambda_3 = 9 - {a} - {b} = {l3}$."
        )
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("ul_eigen_char_sign", "ul_det_cofactor_sign", "domain_boundary_omitted")
        if unseen
        else ("ul_eigen_char_sign", "domain_boundary_omitted", "ul_det_cofactor_sign"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（迹等于和）：$\sum_{i=1}^n \lambda_i = \mathrm{tr}(A) = \sum_{i=1}^n a_{ii}$。",
            r"第2步（行列式等于积）：$\prod_{i=1}^n \lambda_i = \det(A)$。",
            r"第3步（重根计数）：两公式均必须按代数重数计入所有重特征值。",
        ),
    )


def _ul_u07_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        d = rng.choice([2, 3, 4])
        l1 = d - 1
        l2 = d + 1
        s_zh = rf"用因式分解求解二阶矩阵 $A = \begin{{pmatrix}} {d} & 1 \\ 1 & {d} \end{{pmatrix}}$ 的特征方程 $\lvert \lambda E - A\rvert = 0$，其全部特征值为："
        s_en = rf"Solve the characteristic equation $|\lambda E - A| = 0$ for $A = \begin{{pmatrix}} {d} & 1 \\ 1 & {d} \end{{pmatrix}}$:"
        c_zh = rf"$\lambda_1 = {l1},\; \lambda_2 = {l2}$"
        c_en = rf"$\lambda_1 = {l1},\; \lambda_2 = {l2}$"
        d_zh = [
            rf"$\lambda_1 = {-l1},\; \lambda_2 = {-l2}$",
            rf"$\lambda_1 = {d},\; \lambda_2 = {d}$",
            rf"$\lambda_1 = {l1},\; \lambda_2 = {d}$",
        ]
        d_en = [
            rf"$\lambda_1 = {-l1},\; \lambda_2 = {-l2}$",
            rf"$\lambda_1 = {d},\; \lambda_2 = {d}$",
            rf"$\lambda_1 = {l1},\; \lambda_2 = {d}$",
        ]
        ex_zh = rf"$|\lambda E - A| = (\lambda - {d})^2 - 1 = (\lambda - {l1})(\lambda - {l2}) = 0$，得 ${l1}, {l2}$，两根之和为 ${2 * d}$，积为 ${d * d - 1}$，分别等于迹和行列式。"
        ex_en = rf"$(\lambda - {d})^2 - 1 = (\lambda - {l1})(\lambda - {l2}) = 0$, verified by trace ${2 * d}$ and det ${l1 * l2}$."
    else:
        c = rng.choice([2, 3, 5])
        s_zh = rf"对分块三角三阶矩阵 $A = \begin{{pmatrix}} {c} & 0 & 0 \\ 4 & 1 & 2 \\ 0 & 2 & 1 \end{{pmatrix}}$ 求特征方程 $\lvert \lambda E - A\rvert = 0$ 并作迹/行列式双验，全部特征值为："
        s_en = rf"Factor $|\lambda E - A| = 0$ for $A = \begin{{pmatrix}} {c} & 0 & 0 \\ 4 & 1 & 2 \\ 0 & 2 & 1 \end{{pmatrix}}$:"
        c_zh = rf"$-1,\; 3,\; {c}$"
        c_en = rf"$-1,\; 3,\; {c}$"
        d_zh = [
            rf"$1,\; -3,\; -{c}$",
            rf"$1,\; 3,\; {c}$",
            rf"$-1,\; 2,\; {c}$",
        ]
        d_en = [
            rf"$1,\; -3,\; -{c}$",
            rf"$1,\; 3,\; {c}$",
            rf"$-1,\; 2,\; {c}$",
        ]
        ex_zh = rf"按第 $1$ 行展开特征行列式得 $(\lambda - {c})\left[(\lambda-1)^2 - 4\right] = (\lambda - {c})(\lambda-3)(\lambda+1) = 0$。三个根之和 ${c + 2}$ 等于迹，积 ${-3 * c}$ 等于行列式。"
        ex_en = rf"Expanding along row $1$ factors into $(\lambda - {c})(\lambda - 3)(\lambda + 1) = 0$. Their sum is ${c + 2}$ and product is ${-3 * c}$, matching the trace and determinant."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("ul_eigen_char_sign", "ul_det_cofactor_sign", "ul_char_poly_det_expand_err")
        if unseen
        else ("ul_eigen_char_sign", "ul_char_poly_det_expand_err", "ul_det_cofactor_sign"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（列特征行列式）：注意主对角元符号 $\lambda - a_{ii}$ 与非对角元 $-a_{ij}$。",
            r"第2步（行/列消元分解）：优先凑行和相等或按零元多行展开直接提公因式。",
            r"第3步（迹/行列式双验）：核对 $\sum \lambda_i = \mathrm{tr}(A)$ 且 $\prod \lambda_i = \det(A)$。",
        ),
    )


def _ul_u07_t03_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 4])
        s_zh = rf"已知实矩阵 $A = \begin{{pmatrix}} 1 & {a} \\ 0 & 2 \end{{pmatrix}}$ 的特征值 $\lambda = 2$，解齐次方程 $(2E - A)x = 0$ 求属于 $\lambda = 2$ 的全部实特征向量："
        s_en = rf"For $A = \begin{{pmatrix}} 1 & {a} \\ 0 & 2 \end{{pmatrix}}$, solve $(2E - A)x = 0$ to find all real eigenvectors for $\lambda = 2$:"
        c_zh = rf"$k({a}, 1)^T$，其中 $k \neq 0$"
        c_en = rf"$k({a}, 1)^T$ with $k \neq 0$"
        d_zh = [
            rf"$k({a}, 1)^T$，其中 $k$ 可取任意实数",
            rf"$k(-{a}, 1)^T$，其中 $k \neq 0$",
            rf"$k(1, {a})^T$，其中 $k \neq 0$",
        ]
        d_en = [
            rf"$k({a}, 1)^T$ for all $k \in \mathbb{{R}}$",
            rf"$k(-{a}, 1)^T$ with $k \neq 0$",
            rf"$k(1, {a})^T$ with $k \neq 0$",
        ]
        ex_zh = rf"$2E - A = \begin{{pmatrix}} 1 & -{a} \\ 0 & 0 \end{{pmatrix}} \implies x_1 = {a}x_2$，故基础解系为 $({a}, 1)^T$，全部特征向量必须标注 $k \neq 0$。"
        ex_en = rf"$2E - A = \begin{{pmatrix}} 1 & -{a} \\ 0 & 0 \end{{pmatrix}}$ gives $x_1 = {a}x_2$; exclude $k=0$ since eigenvectors are nonzero."
    else:
        b = rng.choice([2, 3, 5])
        s_zh = rf"设特征值 $\lambda_0$ 对应的齐次方程 $(\lambda_0 E - A)x = 0$ 经行最简形化为 $x_1 + {b}x_2 - x_3 = 0$（$x_2, x_3$ 自由），则属于 $\lambda_0$ 的全部实特征向量表示为："
        s_en = rf"If $(\lambda_0 E - A)x = 0$ reduces to $x_1 + {b}x_2 - x_3 = 0$, describe all real eigenvectors for $\lambda_0$:"
        c_zh = rf"$k_1(-{b}, 1, 0)^T + k_2(1, 0, 1)^T$，其中 $k_1, k_2$ 不全为零"
        c_en = rf"$k_1(-{b}, 1, 0)^T + k_2(1, 0, 1)^T$ where $k_1, k_2$ are not both zero"
        d_zh = [
            rf"$k_1(-{b}, 1, 0)^T + k_2(1, 0, 1)^T$，其中 $k_1, k_2$ 为任意实数",
            rf"$k_1({b}, 1, 0)^T + k_2(-1, 0, 1)^T$，其中 $k_1, k_2$ 不全为零",
            rf"只能写出 $(-{b},1,0)^T$ 与 $(1,0,1)^T$ 这两个，不可线性组合",
        ]
        d_en = [
            r"$k_1(-" + str(b) + r", 1, 0)^T + k_2(1, 0, 1)^T$ for arbitrary $k_1, k_2$",
            rf"$k_1({b}, 1, 0)^T + k_2(-1, 0, 1)^T$ where $k_1, k_2$ are not both zero",
            r"Only the two basis vectors are eigenvectors, not their combinations",
        ]
        ex_zh = rf"主变量移项反号 $x_1 = -{b}x_2 + x_3$，让自由变量依次取两个标准基向量就得到一组基；线性组合需排除 $k_1=k_2=0$（零向量非特征向量）。"
        ex_en = rf"Solving for the pivot variable gives $x_1 = -{b}x_2 + x_3$; all nonzero linear combinations ($k_1, k_2$ not both zero) are eigenvectors."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "ul_eigvec_zero_accepted",
            "ul_pivot_var_sign_flip_miss",
            "ul_free_var_unit_basis_err",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（代值列齐次阵）：代入特征值写出 $(\lambda_i E - A)x = 0$。",
            r"第2步（行变换求基础解系）：化 RREF 并对自由变量轮流赋单位向量。",
            r"第3步（非零约束）：务必标注组合系数不全为零（如 $k \neq 0$）。",
        ),
    )


def _ul_u07_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        l1, l2 = rng.choice([(2, 5), (1, 3), (-1, 4)])
        s_zh = rf"设 $\xi_1$ 是方阵 $A$ 属于特征值 $\lambda_1 = {l1}$ 的特征向量，$\xi_2$ 是属于不同特征值 $\lambda_2 = {l2}$ 的特征向量，考察和向量 $\xi_1 + \xi_2$："
        s_en = rf"For a square matrix $A$, let $\xi_1$ be an eigenvector for $\lambda_1={l1}$ and $\xi_2$ for $\lambda_2={l2} \neq \lambda_1$. What about $\xi_1 + \xi_2$?"
        c_zh = r"$\xi_1 + \xi_2$ 绝不可能是 $A$ 的特征向量"
        c_en = r"$\xi_1 + \xi_2$ can never be an eigenvector of $A$"
        d_zh = [
            rf"$\xi_1 + \xi_2$ 是属于特征值 $\lambda_1 + \lambda_2 = {l1 + l2}$ 的特征向量",
            rf"$\xi_1 + \xi_2$ 是属于特征值 $\frac{{{l1} + {l2}}}{{2}}$ 的特征向量",
            r"$\xi_1 + \xi_2$ 总是属于特征值 $\lambda_1$ 的特征向量",
        ]
        d_en = [
            rf"$\xi_1 + \xi_2$ is an eigenvector for $\lambda_1 + \lambda_2 = {l1 + l2}$",
            rf"$\xi_1 + \xi_2$ is an eigenvector for $({l1}+{l2})/2$",
            r"$\xi_1 + \xi_2$ is an eigenvector for $\lambda_1$",
        ]
        ex_zh = rf"若 $A(\xi_1+\xi_2)=\mu(\xi_1+\xi_2)$，则 $({l1}-\mu)\xi_1 + ({l2}-\mu)\xi_2 = 0$；因异特征值特征向量线性无关，得 $\mu={l1}$ 且 $\mu={l2}$ 矛盾。"
        ex_en = rf"$A(\xi_1+\xi_2)={l1}\xi_1+{l2}\xi_2$ cannot equal $\mu(\xi_1+\xi_2)$ since $\xi_1,\xi_2$ are linearly independent."
    else:
        c = rng.choice([2, 3, 4])
        s_zh = rf"若 $\eta_1, \eta_2$ 均是矩阵 $A$ 属于同一个特征值 $\lambda = {c}$ 的线性无关特征向量，则非零线性组合 $v = 2\eta_1 - 3\eta_2$ 的性质是："
        s_en = rf"If $\eta_1, \eta_2$ are linearly independent eigenvectors of $A$ for the same eigenvalue $\lambda = {c}$, classify $v = 2\eta_1 - 3\eta_2$:"
        c_zh = rf"依然是 $A$ 属于特征值 $\lambda = {c}$ 的特征向量"
        c_en = rf"Still an eigenvector of $A$ for $\lambda = {c}$"
        d_zh = [
            rf"变为属于特征值 $(2-3)\cdot {c} = -{c}$ 的特征向量",
            r"因组合式中有负系数，$v$ 不再是特征向量",
            r"两个向量属于同一特征值，故 $v$ 必为零向量",
        ]
        d_en = [
            rf"Becomes an eigenvector for $-{c}$",
            r"The negative coefficient prevents $v$ from being an eigenvector",
            r"The shared eigenvalue forces $v$ to be zero",
        ]
        ex_zh = rf"$A(2\eta_1-3\eta_2) = 2A\eta_1 - 3A\eta_2 = 2({c}\eta_1) - 3({c}\eta_2) = {c}(2\eta_1-3\eta_2)$ 且 $v\neq 0$，仍属 $\lambda={c}$。"
        ex_en = rf"By linearity, $A(2\eta_1-3\eta_2) = {c}(2\eta_1-3\eta_2)$ and $v\neq 0$, so it remains in the eigenspace for ${c}$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("ul_eigvec_sum_diff_eigval", "ul_lin_indep_comb_err", "ul_eigvec_zero_accepted")
        if unseen
        else ("ul_eigvec_sum_diff_eigval", "ul_eigvec_zero_accepted", "ul_lin_indep_comb_err"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（区分同异特征值）：先看两特征向量是否对应同一个 $\lambda$。",
            r"第2步（同根封闭）：同特征值的特征向量做线性组合，所得向量非零时仍为该 $\lambda$ 的特征向量。",
            r"第3步（异根互斥）：不同特征值的特征向量线性无关，非零和绝非特征向量。",
        ),
    )


def _ul_u07_t05_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        k = rng.choice([2, 3, 5])
        s_zh = rf"考察对角矩阵 $A = \begin{{pmatrix}} {k} & 0 \\ 0 & {k} \end{{pmatrix}}$ 与若尔当块 $B = \begin{{pmatrix}} {k} & 1 \\ 0 & {k} \end{{pmatrix}}$：两者拥有完全相同的特征值（重根 ${k}, {k}$）、相同的迹与行列式，哪项判断及理由均正确？"
        s_en = rf"Matrices $A = \begin{{pmatrix}} {k} & 0 \\ 0 & {k} \end{{pmatrix}}$ and $B = \begin{{pmatrix}} {k} & 1 \\ 0 & {k} \end{{pmatrix}}$ share identical eigenvalues, trace, and determinant. Which conclusion and justification are both correct?"
        c_zh = rf"不相似，因 $r({k}E - A) = 0 \neq r({k}E - B) = 1$"
        c_en = rf"Not similar, since $\mathrm{{rank}}({k}E-A) = 0 \neq \mathrm{{rank}}({k}E-B) = 1$"
        d_zh = [
            r"相似，因为特征多项式、迹和行列式全部相等",
            r"相似，因为两者均为上三角矩阵且主对角元相同",
            r"不相似，因为 $A$ 的秩严格小于 $B$ 的秩",
        ]
        d_en = [
            r"Similar because characteristic polynomials, traces, and determinants match",
            r"Similar because both are upper triangular with equal diagonal entries",
            r"Not similar because the rank of $A$ is strictly less than that of $B$",
        ]
        ex_zh = rf"特征值相同仅仅是矩阵相似的必要条件而非充分条件；这里 $P^{{-1}}({k}E)P = {k}E \neq B$，本质是 $r(\lambda E-A)\neq r(\lambda E-B)$。"
        ex_en = rf"Equal eigenvalues are necessary but not sufficient for similarity; $P^{{-1}}({k}E)P = {k}E \neq B$."
    else:
        c = rng.choice([1, 2, 4])
        s_zh = rf"已知 $3$ 阶方阵 $A$ 与 $B$ 具有相同的特征值（重根 $\lambda = {c}$ 的代数重数为 $2$），欲严密判断 $A \sim B$ 是否成立，哪项补充判据在这些条件下充要："
        s_en = rf"If $3\times 3$ matrices $A$ and $B$ have the same eigenvalues (with $\lambda = {c}$ of algebraic multiplicity $2$), which additional test is necessary and sufficient for similarity under these hypotheses?"
        c_zh = rf"核查重特征值下特征矩阵秩 $r({c}E - A) = r({c}E - B)$"
        c_en = rf"Check whether $\mathrm{{rank}}({c}E - A) = \mathrm{{rank}}({c}E - B)$"
        d_zh = [
            r"只需再核查 $r(A) = r(B)$ 即可判定相似",
            r"只需比较矩阵迹 $\mathrm{tr}(A) = \mathrm{tr}(B)$",
            r"只需比较矩阵中非零元素个数是否相同",
        ]
        d_en = [
            r"Checking $\mathrm{rank}(A) = \mathrm{rank}(B)$ suffices",
            r"Comparing $\mathrm{tr}(A) = \mathrm{tr}(B)$ suffices",
            r"Counting nonzero entries suffices",
        ]
        ex_zh = r"相似矩阵对任意 $\lambda$ 均保持 $r(\lambda E-A)=r(\lambda E-B)$；此处重根仅二重，其几何重数为一或二，分别对应一个二阶块或两个一阶块。另一根是单根，故核对重根处的秩即可。"
        ex_en = r"Similarity preserves $\mathrm{rank}(\lambda E - A)$ for every $\lambda$. At the double root the nullity distinguishes one block of size two from two scalar blocks. The remaining root is simple."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("ul_rank_minor_partial_check", "ul_sim_mat_order_inv", "ul_rank_nullity_miss")
        if unseen
        else ("ul_sim_mat_order_inv", "ul_rank_nullity_miss", "ul_rank_minor_partial_check"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（排必要误区）：特征值、迹、行列式、秩全同仍未必相似（仅必要）。",
            r"第2步（查特征阵秩）：对比重特征值处 $r(\lambda E - A)$ 与 $r(\lambda E - B)$。",
            r"第3步（反例检验）：数量矩阵 $kE$ 只与自身相似，绝不与非对角若尔当块相似。",
        ),
    )


def _ul_u07_t06_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        l1, l2 = rng.choice([(1, 3), (2, 5), (-1, 4)])
        s_zh = rf"设 $2$ 阶矩阵 $A$ 的特征值 $\lambda_1={l1}, \lambda_2={l2}$ 对应特征向量分别为 $\xi_1, \xi_2$。若取对角阵 $\Lambda = \mathrm{{diag}}({l2}, {l1})$，则对任意这样的 $A$，直接用给出的两个向量作列来构造 $P$ 使 $P^{{-1}} A P = \Lambda$ 时，$P$ 的列排列必须为："
        s_en = rf"A matrix $A$ of order two has eigenvectors $\xi_1$ for $\lambda_1={l1}$ and $\xi_2$ for $\lambda_2={l2}$. If $\Lambda = \mathrm{{diag}}({l2}, {l1})$, which ordering of the given vectors as columns of $P$ always gives $P^{{-1}}AP = \Lambda$?"
        c_zh = r"$P = (\xi_2, \xi_1)$"
        c_en = r"$P = (\xi_2, \xi_1)$"
        d_zh = [
            r"$P = (\xi_1, \xi_2)$",
            r"$P = \begin{pmatrix} \xi_1^T \\ \xi_2^T \end{pmatrix}$",
            r"此时应改写为 $P A P^{-1} = \Lambda$ 而保持 $P=(\xi_1,\xi_2)$",
        ]
        d_en = [
            r"$P = (\xi_1, \xi_2)$",
            r"Stack $\xi_1^T, \xi_2^T$ as rows of $P$",
            r"Use $P A P^{-1} = \Lambda$ with $P = (\xi_1, \xi_2)$",
        ]
        ex_zh = rf"由 $AP = P\Lambda$ 展开第 $1$ 列得 $A p_1 = {l2} p_1$，第 $2$ 列得 $A p_2 = {l1} p_2$，故按题意取 $P=(\xi_2,\xi_1)$。若允许缩放，两列可分别乘任意非零数。"
        ex_en = rf"$AP = P\Lambda$ requires $A(\text{{col }}1) = {l2}(\text{{col }}1)$ and $A(\text{{col }}2) = {l1}(\text{{col }}2)$, so use $P = (\xi_2, \xi_1)$. Independent nonzero rescalings also work if allowed."
    else:
        a, b = rng.choice([(2, 7), (3, 8), (-2, 5)])
        s_zh = rf"设可逆矩阵 $P = (\alpha_1, \alpha_2)$ 满足 $P^{{-1}} A P = \begin{{pmatrix}} {a} & 0 \\ 0 & {b} \end{{pmatrix}}$，则对所有满足条件的矩阵，哪一对等式必定成立："
        s_en = rf"If invertible $P = (\alpha_1, \alpha_2)$ satisfies $P^{{-1}} A P = \mathrm{{diag}}({a}, {b})$, which pair of equations must hold for all such matrices:"
        c_zh = rf"$A\alpha_1 = {a}\alpha_1,\; A\alpha_2 = {b}\alpha_2$"
        c_en = rf"$A\alpha_1 = {a}\alpha_1,\; A\alpha_2 = {b}\alpha_2$"
        d_zh = [
            rf"$A\alpha_1 = {b}\alpha_1,\; A\alpha_2 = {a}\alpha_2$",
            rf"$A^T \alpha_1 = {a}\alpha_1,\; A^T \alpha_2 = {b}\alpha_2$",
            rf"$P\alpha_1 = {a}\alpha_1,\; P\alpha_2 = {b}\alpha_2$",
        ]
        d_en = [
            rf"$A\alpha_1 = {b}\alpha_1,\; A\alpha_2 = {a}\alpha_2$",
            rf"$A^T\alpha_1 = {a}\alpha_1,\; A^T\alpha_2 = {b}\alpha_2$",
            rf"$P\alpha_1 = {a}\alpha_1,\; P\alpha_2 = {b}\alpha_2$",
        ]
        ex_zh = rf"由列严格对齐构造对角化关系，两边左乘 $P$ 得 $AP = P\Lambda \implies (A\alpha_1, A\alpha_2) = ({a}\alpha_1, {b}\alpha_2)$。"
        ex_en = rf"Left-multiplying by $P$ gives $AP = P\Lambda$, i.e., $A\alpha_1 = {a}\alpha_1$ and $A\alpha_2 = {b}\alpha_2$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "ul_eigvec_col_lambda_misalign",
            "ul_mat_eq_side_swap",
            "ul_eigvec_zero_accepted",
        )
        if unseen
        else ("ul_eigvec_col_lambda_misalign", "ul_eigvec_zero_accepted", "ul_mat_eq_side_swap"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（按列写关系）：$P^{-1}AP = \Lambda \iff AP = P\Lambda$。",
            r"第2步（列严格对齐）：$P$ 的第 $j$ 列必是 $\Lambda$ 第 $j$ 个特征值对应的特征向量。",
            r"第3步（验证可逆）：特征向量组必须线性无关才保证 $P$ 可逆。",
        ),
    )


def _ul_u07_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        lam = rng.choice([2, 3, 4])
        lam2 = lam + 1
        s_zh = rf"判定 $3$ 阶方阵 $A = \begin{{pmatrix}} {lam} & 1 & 0 \\ 0 & {lam} & 0 \\ 0 & 0 & {lam2} \end{{pmatrix}}$ 能否相似对角化，正确的判定过程与结论是："
        s_en = rf"Determine whether $A = \begin{{pmatrix}} {lam} & 1 & 0 \\ 0 & {lam} & 0 \\ 0 & 0 & {lam2} \end{{pmatrix}}$ is diagonalizable:"
        c_zh = rf"不能；重特征值 $\lambda={lam}$ 代数重数 $m_a=2$，而 $r({lam}E-A)=2$，几何重数 $3-2=1 < 2$"
        c_en = rf"No; $\lambda={lam}$ has algebraic multiplicity $2$, $\mathrm{{rank}}({lam}E-A)=2$, so geometric multiplicity $3-2=1 < 2$"
        d_zh = [
            r"能，因为它与去掉非对角元后的对角阵同谱，所以两阵相似",
            rf"能，二重根 $\lambda={lam}$ 的几何重数必为 $2$",
            r"不能，因为差矩阵的秩为二，核的维数为零",
        ]
        d_en = [
            r"Yes, since sharing the diagonal matrix's spectrum guarantees similarity to it",
            rf"Yes, since the double root $\lambda={lam}$ must have geometric multiplicity $2$",
            r"No, because rank two of the characteristic matrix implies nullity zero",
        ]
        ex_zh = rf"${lam}E - A = \begin{{pmatrix}} 0 & -1 & 0 \\ 0 & 0 & 0 \\ 0 & 0 & -1 \end{{pmatrix}}$ 秩为 $2$，故几何重数 $n - r = 1 < m_a = 2$，不可对角化。"
        ex_en = rf"$\mathrm{{rank}}({lam}E - A) = 2$, leaving nullity $3 - 2 = 1 < 2$, so $A$ lacks $3$ independent eigenvectors."
    else:
        lam = rng.choice([2, 5, 6])
        s_zh = rf"已知 $3$ 阶矩阵 $B$ 拥有特征值 $\lambda = {lam}$（代数重数 $m_a=2$）和 $\lambda = 1$（单根），经计算得 $r({lam}E - B) = 1$，则 $B$ 能否相似对角化？"
        s_en = rf"A $3\times 3$ matrix $B$ has $\lambda={lam}$ ($m_a=2$) and $\lambda=1$ ($m_a=1$), with $\mathrm{{rank}}({lam}E - B) = 1$. Is $B$ diagonalizable?"
        c_zh = r"能相似对角化，二重根对应的零空间维数为 $3-1=2$"
        c_en = rf"Yes, diagonalizable because $n - \mathrm{{rank}}({lam}E - B) = 3 - 1 = 2 = m_a$"
        d_zh = [
            rf"不能，因为 $r({lam}E - B) = 1$ 就是该根的几何重数",
            rf"不能；因为矩阵存在二重特征值 ${lam}$",
            r"不能，因为它与含二阶若尔当块的同谱阵必定相似",
        ]
        d_en = [
            rf"No, because the rank $\mathrm{{rank}}({lam}E - B) = 1$ is its geometric multiplicity",
            r"No, because repeated eigenvalues prevent diagonalization",
            r"No, since it must be similar to a matrix with the same spectrum and a Jordan block of size two",
        ]
        ex_zh = r"几何重数是零度 $n - r(\lambda E-B) = 3 - 1 = 2$，恰好等于代数重数 $m_a=2$，单根自动满足 $m_g=1$，故 $B$ 可相似对角化。"
        ex_en = rf"Geometric multiplicity is $3 - \mathrm{{rank}}({lam}E-B) = 2 = m_a$, plus $m_g=1$ for the simple root, giving $3$ independent eigenvectors."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("ul_rank_nullity_miss", "ul_diag_geom_mult_miss", "ul_sim_mat_order_inv")
        if unseen
        else ("ul_sim_mat_order_inv", "ul_diag_geom_mult_miss", "ul_rank_nullity_miss"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（找重特征值）：先确认特征多项式在所给数域上分裂。单根必有 $m_g = m_a = 1$，只需检验重根。",
            r"第2步（算秩定重数）：分裂后，可对角化当且仅当每个特征值都满足 $n - r(\lambda E - A) = m_a(\lambda)$。",
            r"第3步（排零度误区）：记住几何重数是 $n - r$ 而非矩阵的秩 $r$ 本身。",
        ),
    )


def _ul_u07_t08_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        k = rng.choice([2, 3, 4])
        s_zh = rf"设含参 $3$ 阶方阵 $A = \begin{{pmatrix}} {k} & 1 & a \\ 0 & {k} & 0 \\ 0 & 0 & 1 \end{{pmatrix}}$。对哪些实数 $a$，$A$ 可以相似对角化？"
        s_en = rf"For $A = \begin{{pmatrix}} {k} & 1 & a \\ 0 & {k} & 0 \\ 0 & 0 & 1 \end{{pmatrix}}$, for which real $a$ is $A$ diagonalizable?"
        c_zh = r"对任意实数 $a$ 均不可相似对角化"
        c_en = r"For no real $a$"
        d_zh = [
            r"当 $a = 0$ 时可以相似对角化",
            rf"当 $a = {k}$ 时可以相似对角化",
            r"对任意实数 $a$ 均可相似对角化",
        ]
        d_en = [
            r"Diagonalizable when $a = 0$",
            rf"Diagonalizable when $a = {k}$",
            r"Diagonalizable for all $a \in \mathbb{R}$",
        ]
        ex_zh = rf"${k}E - A = \begin{{pmatrix}} 0 & -1 & -a \\ 0 & 0 & 0 \\ 0 & 0 & {k}-1 \end{{pmatrix}}$  的第一、三行在第二、三列的子式为 $-({k}-1)\ne0$，而第二行为零，秩恒为 $2$，$m_g=1<2$。"
        ex_en = rf"Columns $2$ and $3$ of ${k}E-A$ have pivots $-1$ and ${k}-1 \neq 0$, so rank is $2$ regardless of $a$."
    else:
        c = rng.choice([2, 4, 5])
        s_zh = rf"设 $3$ 阶矩阵 $A = \begin{{pmatrix}} {c} & a & b \\ 0 & {c} & 0 \\ 0 & 0 & 1 \end{{pmatrix}}$（${c} \neq 1$），求使其可相似对角化的实参数充要条件："
        s_en = rf"For $A = \begin{{pmatrix}} {c} & a & b \\ 0 & {c} & 0 \\ 0 & 0 & 1 \end{{pmatrix}}$, find the necessary and sufficient condition on real $(a, b)$ so $A$ is diagonalizable:"
        c_zh = r"$a = 0$，且 $b$ 可为任意实数"
        c_en = r"$a = 0$ with arbitrary $b \in \mathbb{R}$"
        d_zh = [
            r"必须同时满足 $a = 0$ 且 $b = 0$",
            r"只需 $b = 0$，而 $a$ 可为任意实数",
            r"当且仅当 $a + b = 0$",
        ]
        d_en = [
            r"Both $a = 0$ and $b = 0$ are required",
            r"$b = 0$ with arbitrary $a$",
            r"$a + b = 0$",
        ]
        ex_zh = rf"${c}E-A = \begin{{pmatrix}} 0 & -a & -b \\ 0 & 0 & 0 \\ 0 & 0 & {c}-1 \end{{pmatrix}}$：因 ${c}-1\neq 0$，第 $1$ 行 $-b$ 必可消去；要使秩为 $1$ 充要条件是 $a = 0$，$b$ 任意。"
        ex_en = rf"Since ${c}-1 \neq 0$, entry $-b$ is eliminated by row $3$; rank equals $1$ iff $a = 0$ regardless of $b$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "ul_diag_geom_mult_miss",
            "ul_param_row_div_zero_branch",
            "ul_rank_nullity_miss",
        )
        if unseen
        else ("ul_param_row_div_zero_branch", "ul_rank_nullity_miss", "ul_diag_geom_mult_miss"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（定目标秩）：重根代数重数为 $m_a$ 时要求 $r(\lambda E - A) = n - m_a$。",
            r"第2步（消元看独立行）：用非零主元消去含参列，避免盲目除以参数。",
            r"第3步（求解并回检）：确定使秩降至 $n - m_a$ 的所有参数取值。",
        ),
    )


def _ul_u07_t08_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        k = rng.choice([2, 3, 5])
        s_zh = rf"设计并构造一个 $2$ 阶矩阵反例：要求其全部特征值均为 $\lambda = {k}$（代数重数 $2$），但不可相似对角化。满足条件的矩阵是："
        s_en = rf"Construct a $2\times 2$ non-diagonalizable matrix whose eigenvalues are both $\lambda = {k}$:"
        c_zh = rf"$\begin{{pmatrix}} {k} & 1 \\ 0 & {k} \end{{pmatrix}}$"
        c_en = rf"$\begin{{pmatrix}} {k} & 1 \\ 0 & {k} \end{{pmatrix}}$"
        d_zh = [
            rf"$\begin{{pmatrix}} {k} & 0 \\ 0 & {k} \end{{pmatrix}}$",
            rf"$\begin{{pmatrix}} {k} & 1 \\ 0 & {k + 1} \end{{pmatrix}}$",
            rf"$\begin{{pmatrix}} {k} & 1 \\ 1 & {k} \end{{pmatrix}}$",
        ]
        d_en = [
            rf"$\begin{{pmatrix}} {k} & 0 \\ 0 & {k} \end{{pmatrix}}$",
            rf"$\begin{{pmatrix}} {k} & 1 \\ 0 & {k + 1} \end{{pmatrix}}$",
            rf"$\begin{{pmatrix}} {k} & 1 \\ 1 & {k} \end{{pmatrix}}$",
        ]
        ex_zh = rf"若尔当块 $\begin{{pmatrix}} {k} & 1 \\ 0 & {k} \end{{pmatrix}}$ 特征值为 ${k},{k}$，但 $r({k}E-A)=1$，几何重数 $2-1=1 < 2$，故不可对角化。"
        ex_en = rf"Jordan block $\begin{{pmatrix}} {k} & 1 \\ 0 & {k} \end{{pmatrix}}$ has repeated $\lambda={k}$ with geometric multiplicity $1 < 2$."
    else:
        c = rng.choice([3, 4, 7])
        s_zh = rf"构造一个 $3$ 阶非对称矩阵，使特征值 $\lambda = {c}$ 的代数重数为 $3$、但几何重数恰好等于 $2$（即不可对角化且非单块），下列哪一个矩阵满足条件："
        s_en = rf"Select a nonsymmetric $3\times 3$ matrix with $\lambda={c}$ having algebraic multiplicity $3$ and geometric multiplicity $2$:"
        c_zh = rf"$\begin{{pmatrix}} {c} & 1 & 0 \\ 0 & {c} & 0 \\ 0 & 0 & {c} \end{{pmatrix}}$"
        c_en = rf"$\begin{{pmatrix}} {c} & 1 & 0 \\ 0 & {c} & 0 \\ 0 & 0 & {c} \end{{pmatrix}}$"
        d_zh = [
            rf"$\begin{{pmatrix}} {c} & 1 & 0 \\ 0 & {c} & 1 \\ 0 & 0 & {c} \end{{pmatrix}}$",
            rf"$\begin{{pmatrix}} {c} & 0 & 0 \\ 0 & {c} & 0 \\ 0 & 0 & {c} \end{{pmatrix}}$",
            rf"$\begin{{pmatrix}} {c} & 0 & 0 \\ 0 & {c} & 1 \\ 0 & 1 & {c} \end{{pmatrix}}$",
        ]
        d_en = [
            rf"$\begin{{pmatrix}} {c} & 1 & 0 \\ 0 & {c} & 1 \\ 0 & 0 & {c} \end{{pmatrix}}$",
            rf"$\begin{{pmatrix}} {c} & 0 & 0 \\ 0 & {c} & 0 \\ 0 & 0 & {c} \end{{pmatrix}}$",
            rf"$\begin{{pmatrix}} {c} & 0 & 0 \\ 0 & {c} & 1 \\ 0 & 1 & {c} \end{{pmatrix}}$",
        ]
        ex_zh = rf"要使 $\lambda={c}$ 三重根几何重数为 $2$，需 $r({c}E-A)=3-2=1$，将主对角线取为该根，主对角线上方紧邻的两个位置只放一个 $1$，其余位置均填零即可。"
        ex_en = rf"Geometric multiplicity $2$ requires $\mathrm{{rank}}({c}E-A)=3-2=1$, achieved by a single superdiagonal $1$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("ul_rank_nullity_miss", "ul_diag_geom_mult_miss", "ul_sim_mat_order_inv")
        if unseen
        else ("ul_diag_geom_mult_miss", "ul_sim_mat_order_inv", "ul_rank_nullity_miss"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（定对角特征值）：将指定特征值放在上三角矩阵主对角线上。",
            r"第2步（控几何重数）：由 $m_g = n - r(\lambda E - A)$ 反推所需秩 $r$。",
            r"第3步（构造非零元）：本题只有一个特征值，在主对角线紧上方的不同位置放 $r$ 个 $1$，其余非对角元填零。",
        ),
    )


def _ul_u07_t09_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        n = rng.choice([3, 4, 5])
        s_zh = rf"根据 ${n}$ 阶实对称矩阵（$A^T = A$）谱定理，下列关于其特征值与正交对角化性质的叙述完全正确的是："
        s_en = rf"According to the Spectral Theorem for a ${n}\times {n}$ real symmetric matrix $A$ ($A^T = A$), which statement holds?"
        c_zh = r"特征值均为实数，重根的几何重数等于代数重数"
        c_en = r"All eigenvalues are real and $m_g=m_a$ even for repeated roots"
        d_zh = [
            r"实对称矩阵可能出现一对非实的共轭特征值",
            r"只有特征值互异的实对称矩阵才一定能正交相似对角化",
            r"不同特征值对应的特征向量线性无关但未必互相正交",
        ]
        d_en = [
            r"Nonreal conjugate eigenvalues may occur for real symmetric matrices",
            r"Orthogonal diagonalization fails if an eigenvalue repeats",
            r"Eigenvectors from distinct eigenvalues need not be orthogonal",
        ]
        ex_zh = r"实对称矩阵的谱定理保证全实根、不同特征值的特征向量正交、重根处两种重数相等（$m_g=m_a$）、必存在正交阵 $Q$ 使 $Q^{-1}AQ = Q^TAQ = \Lambda$。"
        ex_en = r"The Spectral Theorem guarantees real eigenvalues, orthogonal distinct eigenspaces, $m_g=m_a$, and an orthonormal eigenbasis."
    else:
        c = rng.choice([2, 3, 6])
        s_zh = rf"若 ${c}\times {c}$ 实方阵 $A$ 正交相似于实对角阵（存在正交阵 $Q$ 使 $Q^T A Q = \Lambda$），则关于原矩阵 $A$ 的必然结论是："
        s_en = rf"If a ${c}\times {c}$ real matrix $A$ satisfies $Q^T A Q = \Lambda$ for an orthogonal $Q$ and real diagonal $\Lambda$, what follows for $A$?"
        c_zh = r"$A$ 必定是实对称矩阵"
        c_en = r"$A$ must be real symmetric"
        d_zh = [
            r"$A$ 只需满足可对角化，不必对称",
            r"$A$ 必须是正交矩阵",
            r"$A$ 的对角元必须全部相等",
        ]
        d_en = [
            r"$A$ can be non-symmetric as long as it is diagonalizable",
            r"$A$ must itself be orthogonal",
            r"All diagonal entries of $A$ must be equal",
        ]
        ex_zh = r"正交对角化的充要条件是实对称矩阵：$A^T = (Q\Lambda Q^T)^T = Q\Lambda^T Q^T = Q\Lambda Q^T = A$。"
        ex_en = r"Orthogonal real diagonalizability characterizes real symmetric matrices: $(Q\Lambda Q^T)^T = Q\Lambda Q^T$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "ul_orthog_sim_symmetric_only",
            "ul_symm_orthog_eigvec",
            "ul_diag_geom_mult_miss",
        )
        if unseen
        else ("ul_orthog_sim_symmetric_only", "ul_diag_geom_mult_miss", "ul_symm_orthog_eigvec"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（谱定理）：实对称矩阵 $\implies$ 全实特征值 + 异根正交 + $m_g=m_a$ + 正交对角化。",
            r"第2步（正交逆对称）：$Q^TAQ=\Lambda \iff A = Q\Lambda Q^T$ 必为实对称阵。",
            r"第3步（排除错觉）：实非对称阵即便可对角化，也不能通过实正交相似变换化为对角阵。",
        ),
    )


def _ul_u07_t09_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        k = rng.choice([2, 3, 5])
        s_zh = rf"设实对称阵 $A$ 有二重特征值 $\lambda = {k}$，解得其二维特征子空间的一组基础解系 $\xi_1 = (1, 1, 0)^T,\; \xi_2 = (1, 0, 1)^T$。若把两向量分别单位化并用作正交矩阵 $Q$ 的两列，下列判断何者正确？"
        s_en = rf"For a double eigenvalue $\lambda={k}$ of real symmetric $A$, basis vectors $\xi_1=(1,1,0)^T$ and $\xi_2=(1,0,1)^T$ are found. Can the individually normalized vectors be used as two columns of an orthogonal matrix $Q$?"
        c_zh = r"不行，单位化后内积仍为 $1/2$，可先用施密特法正交化"
        c_en = r"No. Their normalized dot product is $1/2$. Gram-Schmidt can make them orthogonal"
        d_zh = [
            r"完全正确，实对称矩阵的任意一对特征向量天然两两正交",
            rf"只需要把 $\xi_1, \xi_2$ 再乘以特征值 ${k}$ 即可变成正交向量",
            r"只要单特征值的特征向量正交化，重根内部不需正交",
        ]
        d_en = [
            r"Valid, all eigenvectors of symmetric matrices are automatically orthogonal",
            r"Just scale them by the eigenvalue",
            r"Only eigenvectors of simple eigenvalues require orthogonality",
        ]
        ex_zh = r"谱定理保证不同特征值的特征向量正交。此处两向量属于同一特征值，内积是 $1$，各自的长度为 $\sqrt2$。单位化仍不能使它们正交。"
        ex_en = r"Distinct eigenspaces are orthogonal. Here both vectors lie in one eigenspace. Their dot product is $1$ and each has length $\sqrt{2}$, so normalization alone does not make them orthogonal."
    else:
        c = rng.choice([2, 3, 4])
        s_zh = rf"设实对称矩阵的二重特征值 $\lambda = {c}$ 对应的一组特征子空间基为 $\xi_1=(1,1,0)^T,\; \xi_2=(1,0,1)^T$，取 $\beta_1=\xi_1$ 做施密特正交化，求由 $\xi_2$ 减去投影所得的 $\beta_2$："
        s_en = rf"Applying Gram-Schmidt to $\xi_1=(1,1,0)^T, \xi_2=(1,0,1)^T$ from the $\lambda={c}$ eigenspace of a real symmetric matrix with $\beta_1=\xi_1$, find the unnormalized residual $\beta_2$:"
        c_zh = r"$\beta_2 = \left(\frac{1}{2}, -\frac{1}{2}, 1\right)^T$"
        c_en = r"$\beta_2 = (1/2, -1/2, 1)^T$"
        d_zh = [
            r"$\beta_2 = (0, -1, 1)^T$",
            r"$\beta_2 = \left(\frac{3}{2}, \frac{1}{2}, 1\right)^T$",
            r"$\beta_2 = \left(-\frac{1}{2}, \frac{1}{2}, 1\right)^T$",
        ]
        d_en = [
            r"$\beta_2 = (0, -1, 1)^T$",
            r"$\beta_2 = (3/2, 1/2, 1)^T$",
            r"$\beta_2 = (-1/2, 1/2, 1)^T$",
        ]
        ex_zh = r"$\beta_2 = \xi_2 - \frac{(\xi_2,\beta_1)}{(\beta_1,\beta_1)}\beta_1 = (1,0,1)^T - \frac{1}{2}(1,1,0)^T = (\frac{1}{2}, -\frac{1}{2}, 1)^T$。"
        ex_en = r"$\beta_2 = (1,0,1)^T - \frac{1}{2}(1,1,0)^T = (1/2, -1/2, 1)^T$, which is orthogonal to $(1,1,0)^T$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "ul_orthog_vec_norm_not_unit",
            "ul_gram_schmidt_proj_err",
            "ul_symm_orthog_eigvec",
        )
        if unseen
        else ("ul_symm_orthog_eigvec", "ul_gram_schmidt_proj_err", "ul_orthog_vec_norm_not_unit"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（警觉重根内积）：相同特征值的两基向量内积常非零。",
            r"第2步（只对重根施密特）：令 $\beta_1=\xi_1$，在同一特征空间内取 $\beta_2 = \xi_2 - \frac{(\xi_2,\beta_1)}{(\beta_1,\beta_1)}\beta_1$。",
            r"第3步（全体单位化）：其他特征值的特征向量与 $\beta_1,\beta_2$ 正交，全部单位化构成 $Q$。",
        ),
    )


def _ul_u07_t10_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 4])
        s_zh = rf"将含二重根的三阶实对称阵 $A = \begin{{pmatrix}} {a} & 0 & 0 \\ 0 & {a} & 0 \\ 0 & 0 & {a + 3} \end{{pmatrix}}$ 或其正交相似阵正交对角化得 $Q^T A Q = \Lambda$，下列哪项给出了正确的最终核验要求："
        s_en = rf"When orthogonally diagonalizing a $3\times 3$ symmetric matrix with repeated $\lambda={a}$ and $\lambda={a + 3}$ to $Q^T A Q = \Lambda$, what must the final check confirm?"
        c_zh = r"$Q$ 的三列两两正交、长度均为一，且各列的特征值顺序与 $\Lambda$ 一致"
        c_en = r"All three columns form an orthonormal eigenbasis ordered to match $\Lambda$"
        d_zh = [
            r"只需核对 $\det(Q) \neq 0$，不要求 $Q$ 各列长度为 $1$",
            r"只需把单特征值特征向量单位化，重根特征向量可不单位化",
            r"仅需检验 $Q^{-1} A Q = \Lambda$，不必让 $Q^T = Q^{-1}$",
        ]
        d_en = [
            r"Only check $\det(Q) \neq 0$, unit length is optional",
            r"Normalize only the simple-eigenvalue eigenvector",
            r"Check $Q^{-1}AQ = \Lambda$ without requiring $Q^T = Q^{-1}$",
        ]
        ex_zh = r"核对 $Q^TQ=I$ 与 $AQ=Q\Lambda$。若重根处已有正交基，可直接单位化，否则可先用施密特法正交化。"
        ex_en = r"Check $Q^TQ=I$ and $AQ=Q\Lambda$. In a repeated eigenspace, Gram-Schmidt is one way to obtain orthogonal vectors if needed."
    else:
        lam1, lam2 = rng.choice([(1, 4), (2, 5), (3, 6)])
        s_zh = rf"已知 $3$ 阶实对称阵 $A$ 特征值为 ${lam1}, {lam1}, {lam2}$，单根 ${lam2}$ 对应特征向量 $(1, 1, 1)^T$，且正交阵 $Q = (q_1, q_2, q_3)$ 满足 $Q^T A Q = \mathrm{{diag}}({lam1}, {lam1}, {lam2})$，则下列哪个向量可以作为第三列 $q_3$："
        s_en = rf"Real symmetric $A$ has eigenvalues ${lam1}, {lam1}, {lam2}$ with eigenvector $(1,1,1)^T$ for ${lam2}$. Which vector can be column $q_3$ of an orthogonal $Q$ in $Q^TAQ=\mathrm{{diag}}({lam1},{lam1},{lam2})$:"
        c_zh = r"$q_3 = \frac{1}{\sqrt{3}}(1, 1, 1)^T$"
        c_en = r"$q_3 = \frac{1}{\sqrt{3}}(1, 1, 1)^T$"
        d_zh = [
            r"$q_3 = (1, 1, 1)^T$",
            r"$q_3 = \frac{1}{3}(1, 1, 1)^T$",
            r"$q_3 = \frac{1}{\sqrt{2}}(1, -1, 0)^T$",
        ]
        d_en = [
            r"$q_3 = (1, 1, 1)^T$",
            r"$q_3 = \frac{1}{3}(1, 1, 1)^T$",
            r"$q_3 = \frac{1}{\sqrt{2}}(1, -1, 0)^T$",
        ]
        ex_zh = rf"第 $3$ 个特征值为 ${lam2}$，对应向量 $(1,1,1)^T$ 范数 $\sqrt{{3}}$，单位化得 $q_3 = \frac{{1}}{{\sqrt{{3}}}}(1,1,1)^T$。其相反向量也合格，选项中只给出一个方向。"
        ex_en = rf"Third eigenvalue is ${lam2}$ with eigenvector $(1,1,1)^T$ of norm $\sqrt{{3}}$, yielding $q_3 = \frac{{1}}{{\sqrt{{3}}}}(1,1,1)^T$. Its negative is also valid but is not among the options."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "ul_orthog_vec_norm_not_unit",
            "ul_gram_schmidt_proj_err",
            "ul_symm_orthog_eigvec",
        )
        if unseen
        else ("ul_symm_orthog_eigvec", "ul_orthog_vec_norm_not_unit", "ul_gram_schmidt_proj_err"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（求特征根）：分解 $|\lambda E - A|=0$ 得全部实特征值（含二重根）。",
            r"第2步（重根施密特）：二重根子空间选取正交基，必要时可用施密特法。",
            r"第3步（单位化对齐）：全部 $3$ 个正交向量除以自身范数按 $\Lambda$ 顺序排成 $Q$。",
        ),
    )


def _ul_u07_t11_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        lam = rng.choice([2, 3, 4])
        s_zh = rf"设 $3$ 阶可逆矩阵 $A$ 满足 $\det(A) = 6$ 且有一个特征值 $\lambda = {lam}$（对应特征向量 $v$），则矩阵 $A^{{-1}}$、伴随矩阵 $A^*$ 与矩阵多项式 $A^2 + 2A$ 对应于向量 $v$ 的特征值分别为："
        s_en = rf"If $3\times 3$ invertible $A$ has $\det(A)=6$ and eigenvalue $\lambda={lam}$ (eigenvector $v$), find the corresponding eigenvalues of $A^{{-1}}$, the adjugate $A^*$, and $A^2+2A$:"
        inv_s = fmt_frac(Fraction(1, lam))
        adj_s = fmt_frac(Fraction(6, lam))
        poly_v = lam * lam + 2 * lam
        c_zh = rf"${inv_s},\; {adj_s},\; {poly_v}$"
        c_en = rf"${inv_s},\; {adj_s},\; {poly_v}$"
        d_zh = [
            rf"${adj_s},\; {inv_s},\; {poly_v}$",
            rf"${inv_s},\; {6 * lam},\; {poly_v}$",
            rf"${-lam},\; {adj_s},\; {lam + 2}$",
        ]
        d_en = [
            rf"${adj_s},\; {inv_s},\; {poly_v}$",
            rf"${inv_s},\; {6 * lam},\; {poly_v}$",
            rf"${-lam},\; {adj_s},\; {lam + 2}$",
        ]
        ex_zh = r"同一特征向量 $v$ 在变换后仍保留：$A^{-1}v = \frac{1}{\lambda}v$，$A^* v = \frac{\det(A)}{\lambda}v$，$f(A)v = f(\lambda)v$。"
        ex_en = rf"All share eigenvector $v$ with eigenvalues $1/{lam}$, $6/{lam}$, and ${lam}^2+2({lam})={poly_v}$."
    else:
        l1, l2, l3 = rng.choice([(1, 2, 3), (2, 3, 4), (1, 3, 5)])
        s_zh = rf"已知 $3$ 阶方阵 $A$ 的特征值为 ${l1}, {l2}, {l3}$，关于矩阵多项式 $B = A^2 - A + 2E$ 和原矩阵的转置 $A^T$，哪项必定成立："
        s_en = rf"If $3\times 3$ matrix $A$ has eigenvalues ${l1}, {l2}, {l3}$, which statement must hold about $B = A^2 - A + 2E$ and $A^T$:"
        b1, b2, b3 = l1 * l1 - l1 + 2, l2 * l2 - l2 + 2, l3 * l3 - l3 + 2
        c_zh = rf"$B$ 特征值为 ${b1}, {b2}, {b3}$；$A^T$ 与 $A$ 特征值完全相同"
        c_en = rf"$B$ has eigenvalues ${b1}, {b2}, {b3}$; $A^T$ shares the exact same eigenvalues as $A$"
        d_zh = [
            rf"$B$ 特征值为 ${l1 * l1 - l1}, {l2 * l2 - l2}, {l3 * l3 - l3}$",
            r"$A^T$ 与 $A$ 不仅特征值相同，连特征向量也必然完全相同",
            rf"$B$ 特征值为 ${b1}, {b2}, {b3}$；$A^T$ 特征值为倒数 $1/{l1}, 1/{l2}, 1/{l3}$",
        ]
        d_en = [
            rf"$B$ has eigenvalues ${l1 * l1 - l1}, {l2 * l2 - l2}, {l3 * l3 - l3}$",
            r"$A^T$ shares identical eigenvectors with $A$",
            rf"$A^T$ has reciprocal eigenvalues $1/{l1}, 1/{l2}, 1/{l3}$",
        ]
        ex_zh = r"$f(A)v = f(\lambda)v$（注意常数项 $2E \to +2$）；$|\lambda E - A^T| = |(\lambda E - A)^T| = |\lambda E - A|$ 故特征值相同但特征向量一般改变。"
        ex_en = r"$f(A)$ transforms $\lambda \mapsto f(\lambda)$ (including $+2E \mapsto +2$); $A^T$ preserves eigenvalues via identical characteristic polynomial."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "ul_mat_poly_identity_drop",
            "ul_eigen_char_sign",
            "ul_abstract_eigval_adj_inv_mix",
        )
        if unseen
        else ("ul_abstract_eigval_adj_inv_mix", "ul_eigen_char_sign", "ul_mat_poly_identity_drop"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（保特征向量）：若 $Av=\lambda v$ 且 $v\ne0$，则 $v$ 也是 $f(A)$ 的特征向量。反向未必成立，例如 $f(A)=E$。当 $A$ 可逆时，$v$ 也是 $A^{-1}$ 与伴随阵的特征向量。",
            r"第2步（特征值映射）：当 $A$ 可逆时，逆阵、伴随阵及多项式对应 $\lambda \mapsto 1/\lambda,\; |A|/\lambda,\; f(\lambda)$（常数阵 $cE$ 映射为 $c$）。",
            r"第3步（辨析转置 $A^T$）：$A^T$ 特征值与 $A$ 相同，但特征向量通常不同。",
        ),
    )


def _ul_u07_t12_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        k = rng.choice([5, 10, 20])
        s_zh = rf"对任意可逆矩阵 $P$ 和对角阵 $\Lambda$，若 $AP = P\Lambda$（即 $P^{{-1}} A P = \Lambda$），则按什么乘法顺序总能正确计算 $A^{{{k}}}$？"
        s_en = rf"Given arbitrary invertible $P$ and diagonal $\Lambda$ satisfying $AP = P\Lambda$ ($P^{{-1}}AP = \Lambda$), choose the universally valid formula for $A^{{{k}}}$:"
        c_zh = rf"$A^{{{k}}} = P \Lambda^{{{k}}} P^{{-1}}$"
        c_en = rf"$A^{{{k}}} = P \Lambda^{{{k}}} P^{{-1}}$"
        d_zh = [
            rf"$A^{{{k}}} = P^{{-1}} \Lambda^{{{k}}} P$",
            rf"$A^{{{k}}} = P \Lambda^{{{k}}} P^T$",
            rf"$A^{{{k}}} = \Lambda^{{{k}}}$",
        ]
        d_en = [
            rf"$A^{{{k}}} = P^{{-1}} \Lambda^{{{k}}} P$",
            rf"$A^{{{k}}} = P \Lambda^{{{k}}} P^T$",
            rf"$A^{{{k}}} = \Lambda^{{{k}}}$",
        ]
        ex_zh = rf"由 $P^{{-1}}AP=\Lambda$ 左乘 $P$、右乘 $P^{{-1}}$ 得 $A = P\Lambda P^{{-1}}$，连乘 ${k}$ 次内部 $P^{{-1}}P=I$ 对消得 $A^{{{k}}} = P\Lambda^{{{k}}}P^{{-1}}$。"
        ex_en = rf"From $P^{{-1}}AP = \Lambda$, we isolate $A = P\Lambda P^{{-1}}$, so $(P\Lambda P^{{-1}})^{{{k}}} = P\Lambda^{{{k}}}P^{{-1}}$."
    else:
        m = rng.choice([3, 4, 5])
        s_zh = rf"考察对角化的乘法顺序。若 $P$ 可逆且 $P^{{-1}} A P = \Lambda = \mathrm{{diag}}(1, 2)$，则哪项对所有这样的 $P$ 都等于 $A^{{{m}}}P$："
        s_en = rf"If $P^{{-1}} A P = \Lambda = \mathrm{{diag}}(1, 2)$, which expression always equals $A^{{{m}}}P$:"
        c_zh = rf"$P\,\mathrm{{diag}}(1, {2**m})$"
        c_en = rf"$P\,\mathrm{{diag}}(1, {2**m})$"
        d_zh = [
            rf"$P^{{-1}}\,\mathrm{{diag}}(1, {2**m})$",
            rf"$\mathrm{{diag}}(1, {2**m})\, P$",
            rf"$P\,\mathrm{{diag}}(1, {2 * m})$",
        ]
        d_en = [
            rf"$P^{{-1}}\,\mathrm{{diag}}(1, {2**m})$",
            rf"$\mathrm{{diag}}(1, {2**m})\, P$",
            rf"$P\,\mathrm{{diag}}(1, {2 * m})$",
        ]
        ex_zh = rf"由 $A^{{{m}}} = P\Lambda^{{{m}}}P^{{-1}}$ 右乘 $P$ 直接得 $A^{{{m}}}P = P\Lambda^{{{m}}} = P\,\mathrm{{diag}}(1, {2**m})$。"
        ex_en = rf"$A^{{{m}}} P = (P\Lambda^{{{m}}} P^{{-1}}) P = P\Lambda^{{{m}}} = P\,\mathrm{{diag}}(1, {2**m})$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("ul_inv_trans_order_keep", "ul_mat_eq_side_swap", "ul_mat_power_diag_order")
        if unseen
        else ("ul_mat_power_diag_order", "ul_inv_trans_order_keep", "ul_mat_eq_side_swap"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（定起始式）：由特征向量列对齐写出 $AP = P\Lambda$。",
            r"第2步（反解 $A$）：两边右乘 $P^{-1}$ 得 $A = P\Lambda P^{-1}$（注意 $P$ 在左、$P^{-1}$ 在右）。",
            r"第3步（降幂运算）：$A^k = P \Lambda^k P^{-1}$，只需对对角元取 $k$ 次方。",
        ),
    )


def _ul_u07_t13_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 4, 6])
        # Orthogonal eigenvectors (1,1)/sqrt(2) with lambda1=a, (1,-1)/sqrt(2) with lambda2=0
        # A = Q diag(a, 0) Q^T = [[a/2, a/2], [a/2, a/2]]
        h = a // 2
        s_zh = rf"已知 $2$ 阶实对称矩阵 $A$ 的特征值为 $\lambda_1 = {a},\; \lambda_2 = 0$，对应正交特征基为 $q_1 = \frac{{1}}{{\sqrt{{2}}}}(1, 1)^T,\; q_2 = \frac{{1}}{{\sqrt{{2}}}}(1, -1)^T$，则还原出的矩阵 $A = Q\Lambda Q^T$ 为："
        s_en = rf"Reconstruct $2\times 2$ symmetric $A$ with eigenvalues $\lambda_1={a}, \lambda_2=0$ and orthonormal eigenvectors $q_1=\frac{{1}}{{\sqrt{{2}}}}(1,1)^T, q_2=\frac{{1}}{{\sqrt{{2}}}}(1,-1)^T$:"
        c_zh = rf"$\begin{{pmatrix}} {h} & {h} \\ {h} & {h} \end{{pmatrix}}$"
        c_en = rf"$\begin{{pmatrix}} {h} & {h} \\ {h} & {h} \end{{pmatrix}}$"
        d_zh = [
            rf"$\begin{{pmatrix}} {a} & 0 \\ 0 & 0 \end{{pmatrix}}$",
            rf"$\begin{{pmatrix}} {h} & {-h} \\ {-h} & {h} \end{{pmatrix}}$",
            rf"$\begin{{pmatrix}} {a} & {a} \\ {a} & {a} \end{{pmatrix}}$",
        ]
        d_en = [
            rf"$\begin{{pmatrix}} {a} & 0 \\ 0 & 0 \end{{pmatrix}}$",
            rf"$\begin{{pmatrix}} {h} & {-h} \\ {-h} & {h} \end{{pmatrix}}$",
            rf"$\begin{{pmatrix}} {a} & {a} \\ {a} & {a} \end{{pmatrix}}$",
        ]
        ex_zh = rf"$A = \lambda_1 q_1 q_1^T + \lambda_2 q_2 q_2^T = {a}\cdot \frac{{1}}{{2}}\begin{{pmatrix}} 1 & 1 \\ 1 & 1 \end{{pmatrix}} = \begin{{pmatrix}} {h} & {h} \\ {h} & {h} \end{{pmatrix}}$。"
        ex_en = rf"Spectral sum $A = {a}q_1q_1^T + 0 q_2 q_2^T = \begin{{pmatrix}} {h} & {h} \\ {h} & {h} \end{{pmatrix}}$."
    else:
        b = rng.choice([2, 3, 5])
        s_zh = rf"已知 $3$ 阶实对称矩阵 $A$ 属于特征值 ${b}$ 的特征向量为 $(1, 0, 1)^T$，另有二重特征值 $0$（迹为 ${b}$），则由谱分解还原的 $A$ 为："
        s_en = rf"A $3\times 3$ symmetric matrix $A$ has eigenvalue ${b}$ with eigenvector $(1,0,1)^T$ and double eigenvalue $0$. Reconstruct $A$:"
        half_b = fmt_frac(Fraction(b, 2))
        c_zh = rf"$\begin{{pmatrix}} {half_b} & 0 & {half_b} \\ 0 & 0 & 0 \\ {half_b} & 0 & {half_b} \end{{pmatrix}}$"
        c_en = rf"$\begin{{pmatrix}} {half_b} & 0 & {half_b} \\ 0 & 0 & 0 \\ {half_b} & 0 & {half_b} \end{{pmatrix}}$"
        d_zh = [
            rf"$\begin{{pmatrix}} {b} & 0 & {b} \\ 0 & 0 & 0 \\ {b} & 0 & {b} \end{{pmatrix}}$",
            rf"$\begin{{pmatrix}} {b} & 0 & 0 \\ 0 & 0 & 0 \\ 0 & 0 & 0 \end{{pmatrix}}$",
            rf"$\begin{{pmatrix}} {half_b} & 0 & -{half_b} \\ 0 & 0 & 0 \\ -{half_b} & 0 & {half_b} \end{{pmatrix}}$",
        ]
        d_en = [
            rf"$\begin{{pmatrix}} {b} & 0 & {b} \\ 0 & 0 & 0 \\ {b} & 0 & {b} \end{{pmatrix}}$",
            rf"$\begin{{pmatrix}} {b} & 0 & 0 \\ 0 & 0 & 0 \\ 0 & 0 & 0 \end{{pmatrix}}$",
            rf"$\begin{{pmatrix}} {half_b} & 0 & -{half_b} \\ 0 & 0 & 0 \\ -{half_b} & 0 & {half_b} \end{{pmatrix}}$",
        ]
        ex_zh = rf"利用 $A = \sum \lambda_i q_i q_i^T$，重根 $\lambda=0$ 贡献为零，仅剩 ${b} \cdot \frac{{1}}{{2}}(1,0,1)^T(1,0,1)$。"
        ex_en = rf"By spectral decomposition $A = {b} q_1 q_1^T$, where $q_1 = \frac{{1}}{{\sqrt{{2}}}}(1,0,1)^T$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "ul_symm_orthog_eigvec",
            "ul_mat_power_diag_order",
            "ul_eigvec_col_lambda_misalign",
        )
        if unseen
        else ("ul_mat_power_diag_order", "ul_eigvec_col_lambda_misalign", "ul_symm_orthog_eigvec"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（列出还原式）：由 $P^{-1}AP=\Lambda$ 反向得 $A = P\Lambda P^{-1}$（实对称阵为 $Q\Lambda Q^T$）。",
            r"第2步（严格列对齐）：$P$ 或 $Q$ 中列向量顺序须与 $\Lambda$ 对角元一一对齐。",
            r"第3步（快速代验）：算出的 $A$ 应对各列满足 $Av_i = \lambda_i v_i$。本题还要核对实对称性。",
        ),
    )


def _ul_u08_t01_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a, b = rng.choice([(4, -6), (6, -4), (8, 2)])
        s_zh = rf"求三元二次型 $f(x_1, x_2, x_3) = x_1^2 + 2x_2^2 + 3x_3^2 + {a}x_1 x_2 + ({b})x_2 x_3$ 对应的实对称矩阵 $A$ 的非对角元 $a_{{12}}$、$a_{{23}}$ 与 $a_{{13}}$："
        s_en = rf"Find entries $a_{{12}}$, $a_{{23}}$ and $a_{{13}}$ of the symmetric matrix $A$ for $f(x_1,x_2,x_3) = x_1^2 + 2x_2^2 + 3x_3^2 + {a}x_1 x_2 + ({b})x_2 x_3$:"
        c_zh = rf"$a_{{12}} = {a // 2},\; a_{{23}} = {b // 2},\; a_{{13}} = 0$"
        c_en = rf"$a_{{12}} = {a // 2},\; a_{{23}} = {b // 2},\; a_{{13}} = 0$"
        d_zh = [
            rf"$a_{{12}} = {a},\; a_{{23}} = {b},\; a_{{13}} = 0$",
            rf"$a_{{12}} = {-a // 2},\; a_{{23}} = {-b // 2},\; a_{{13}} = 0$",
            rf"$a_{{12}} = {a // 2},\; a_{{23}} = 0,\; a_{{13}} = {b // 2}$",
        ]
        d_en = [
            rf"$a_{{12}} = {a},\; a_{{23}} = {b},\; a_{{13}} = 0$",
            rf"$a_{{12}} = {-a // 2},\; a_{{23}} = {-b // 2},\; a_{{13}} = 0$",
            rf"$a_{{12}} = {a // 2},\; a_{{23}} = 0,\; a_{{13}} = {b // 2}$",
        ]
        ex_zh = rf"二次型对称矩阵 $A$ 中主对角元直接取平方项系数 $(1,2,3)$，非对角元均分交叉项系数：$a_{{12}}={a}/2={a // 2},\; a_{{23}}={b}/2={b // 2}$，没有 $x_1x_3$ 项，故 $a_{{13}}=0$。"
        ex_en = rf"Diagonal entries match squared coefficients $(1,2,3)$, while off-diagonal entries halve the cross terms: $a_{{12}}={a // 2}, a_{{23}}={b // 2},a_{{13}}=0$."
    else:
        k = rng.choice([2, 3, 5])
        s_zh = rf"已知三元二次型 $f(x_1, x_2, x_3) = (x_1 + {k}x_2)^2 + (x_2 - x_3)^2$ 对应的对称矩阵为 $A$，求 $A$ 的秩及使 $(t,1,1)^T$ 落在其零空间中的 $t$："
        s_en = rf"Find the rank of the symmetric matrix $A$ and the value of $t$ such that $A(t,1,1)^T=0$ for $f(x_1,x_2,x_3) = (x_1 + {k}x_2)^2 + (x_2 - x_3)^2$:"
        c_zh = rf"$r(A) = 2,\; t = -{k}$"
        c_en = rf"$\mathrm{{rank}}(A) = 2,\; t = -{k}$"
        d_zh = [
            r"$r(A) = 3,\; t = 0$",
            rf"$r(A) = 1,\; t = -{k}$",
            rf"$r(A) = 2,\; t = {k}$",
        ]
        d_en = [
            r"$\mathrm{rank}(A) = 3,\; t = 0$",
            rf"$\mathrm{{rank}}(A) = 1,\; t = -{k}$",
            rf"$\mathrm{{rank}}(A) = 2,\; t = {k}$",
        ]
        ex_zh = rf"令 $y_1 = x_1 + {k}x_2,\; y_2 = x_2 - x_3,\; y_3 = x_3$ 构成可逆线性替换，化为 $y_1^2 + y_2^2$ 含 $2$ 个非零平方项，故 $r(A)=2$。两项同时为零给出 $x_1=-{k}x_2$ 与 $x_2=x_3$，取后两分量为一得 $t=-{k}$。"
        ex_en = rf"The two squared forms are independent, so $\mathrm{{rank}}(A)=2$. Their common kernel requires $x_1=-{k}x_2$ and $x_2=x_3$, giving $t=-{k}$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "ul_quad_form_offdiag_half",
            "ul_rank_minor_partial_check",
            "ul_mat_transpose_entry_err",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（定对角元）：$a_{ii}$ 等于 $x_i^2$ 的系数。",
            r"第2步（对半拆分）：$a_{ij} = a_{ji}$ 等于交叉项 $x_i x_j$ 系数的一半。",
            r"第3步（求矩阵秩）：对写出的实对称矩阵作初等行变换化梯形得 $r(A)$。",
        ),
    )


def _ul_u08_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 4])
        # f = (a+1) x1^2 + 2 a x1 x2 + (a+1) x2^2 + a x3^2? Simpler: eigenvalues of [[2,1,0],[1,2,0],[0,0,a]] are 1, 3, a
        s_zh = rf"用正交变换 $x = Qy$ 将三元二次型 $f = 2x_1^2 + 2x_2^2 + {a}x_3^2 + 2x_1 x_2$ 化为标准形，以下哪一个标准形可能得到："
        s_en = rf"Diagonalize $f = 2x_1^2 + 2x_2^2 + {a}x_3^2 + 2x_1 x_2$ via an orthogonal change $x = Qy$:"
        c_zh = rf"$y_1^2 + 3y_2^2 + {a}y_3^2$"
        c_en = rf"$y_1^2 + 3y_2^2 + {a}y_3^2$"
        d_zh = [
            rf"$2y_1^2 + 2y_2^2 + {a}y_3^2$",
            r"$y_1^2 + y_2^2 + y_3^2$",
            rf"$y_1^2 + 4y_2^2 + {a}y_3^2$",
        ]
        d_en = [
            rf"$2y_1^2 + 2y_2^2 + {a}y_3^2$",
            r"$y_1^2 + y_2^2 + y_3^2$",
            rf"$y_1^2 + 4y_2^2 + {a}y_3^2$",
        ]
        ex_zh = rf"左上角二阶块在 $(1,-1)^T$ 与 $(1,1)^T$ 上的特征值分别为 $1,3$。整个二次型矩阵特征值为 $1, 3, {a}$，正交变换 $x=Qy$ 下标准形平方项系数精确等于特征值本身。"
        ex_en = rf"Under an orthogonal change $x=Qy$, the diagonal coefficients are the eigenvalues. The first block has eigenvalues $1,3$ and the last entry is ${a}$."
    else:
        c = rng.choice([2, 3, 5])
        s_zh = rf"某三元二次型经正交变换 $x = Qy$ 化为标准形 $f = {c}y_1^2 + {c}y_2^2 + 7y_3^2$，则关于对应矩阵 $A$ 与正交变换 $Q$ 的判断正确的是："
        s_en = rf"If $f$ reduces under orthogonal $x=Qy$ to ${c}y_1^2 + {c}y_2^2 + 7y_3^2$, what holds for $A$ and $Q$?"
        c_zh = (
            rf"$A$ 的特征值为 ${c}, {c}, 7$。$Q$ 的前两列须构成相应二重根特征空间的一组标准正交基"
        )
        c_en = rf"$A$ has eigenvalues ${c}, {c}, 7$. The first two columns of $Q$ must form an orthonormal basis for the eigenspace of $\lambda={c}$"
        d_zh = [
            r"标准形系数仅决定正负惯性指数，与 $A$ 的特征值无关",
            rf"二重根 ${c}$ 对应的特征空间中，任取一组基都已两两正交",
            r"任意可逆换元 $x=Cy$ 化出的对角系数都等于原特征值",
        ]
        d_en = [
            r"Standard form coefficients are unrelated to eigenvalues of $A$",
            rf"Every basis for the eigenspace of ${c}$ is automatically orthogonal",
            r"Any invertible $C$ preserves the eigenvalues as diagonal coefficients",
        ]
        ex_zh = rf"因 $Q^T=Q^{{-1}}$，这里的合同变换也是相似变换，故标准形系数恰好为特征值 ${c},{c},7$；任取重根空间的标准正交基作为前两列即可。"
        ex_en = rf"Orthogonal $Q$ ensures $Q^TAQ = Q^{{-1}}AQ = \Lambda$, so diagonal coefficients equal eigenvalues ${c},{c},7$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "ul_quad_form_offdiag_half",
            "ul_symm_orthog_eigvec",
            "ul_orthog_vec_norm_not_unit",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（写对称阵）：由二次型正确写 $A$（交叉项除 $2$）。",
            r"第2步（正交对角化）：求特征值与特征向量，重根处取正交基，必要时用施密特法，再将各列单位化。",
            r"第3步（写标准形）：$f = \lambda_1 y_1^2 + \lambda_2 y_2^2 + \lambda_3 y_3^2$。",
        ),
    )


def _ul_u08_t09_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 4])
        # A = [[1, 1, 0], [1, a, 0], [0, 0, k]] -> Delta1=1>0, Delta2=a-1>0, Delta3=(a-1)*k>0 => k>0
        # Better: A = [[2, 2, 0], [2, k, 0], [0, 0, a]] -> Delta1=2>0, Delta2=2k-4>0 => k>2, Delta3=a(2k-4)>0
        s_zh = rf"用顺序主子式（Sylvester 判据）判定含参三阶实对称阵 $A = \begin{{pmatrix}} 2 & 2 & 0 \\ 2 & k & 0 \\ 0 & 0 & {a} \end{{pmatrix}}$ 正定的实数 $k$ 取值范围："
        s_en = rf"Using leading principal minors (Sylvester's criterion), for which real $k$ is $A = \begin{{pmatrix}} 2 & 2 & 0 \\ 2 & k & 0 \\ 0 & 0 & {a} \end{{pmatrix}}$ positive definite?"
        c_zh = r"$k > 2$"
        c_en = r"$k > 2$"
        d_zh = [
            r"$k \ge 2$",
            r"$k > 0$",
            r"$k > 4$",
        ]
        d_en = [
            r"$k \ge 2$",
            r"$k > 0$",
            r"$k > 4$",
        ]
        ex_zh = rf"顺序主子式全严格大于零：$\Delta_1=2>0$，$\Delta_2=2k-4>0 \implies k>2$，$\Delta_3={a}\Delta_2 > 0 \implies k>2$。"
        ex_en = rf"All leading principal minors must be positive. Here $\Delta_1=2$, $\Delta_2=2k-4$ and $\Delta_3={a}\Delta_2$, so $k>2$ is necessary and sufficient."
    else:
        c = rng.choice([2, 3, 5])
        s_zh = rf"已知三阶实对称矩阵 $A = \begin{{pmatrix}} {c} & 0 & 0 \\ 0 & 1 & 2 \\ 0 & 2 & 1 \end{{pmatrix}}$，通过计算各级顺序主子式判定该二次型是否正定："
        s_en = rf"Check whether $A = \begin{{pmatrix}} {c} & 0 & 0 \\ 0 & 1 & 2 \\ 0 & 2 & 1 \end{{pmatrix}}$ is positive definite using leading principal minors:"
        c_zh = rf"不正定，因 $\Delta_1 = {c} > 0,\; \Delta_2 = {c} > 0$，但三阶顺序主子式 $\Delta_3 = {-3 * c} < 0$"
        c_en = rf"Not positive definite, since $\Delta_1 = {c} > 0, \Delta_2 = {c} > 0$, but $\Delta_3 = {-3 * c} < 0$"
        d_zh = [
            r"正定，因为矩阵主对角元全部大于 $0$",
            r"正定，因为一阶和二阶顺序主子式均大于 $0$",
            r"负定，因为 $\Delta_3 < 0$",
        ]
        d_en = [
            r"Positive definite because all diagonal entries are positive",
            r"Positive definite because $\Delta_1, \Delta_2 > 0$",
            r"Negative definite because $\Delta_3 < 0$",
        ]
        ex_zh = rf"主对角元全正和前两阶主子式大于零都不充分！此处 $\Delta_3 = {c}(1-4) = {-3 * c} < 0$，故不正定。取 $e_1$ 与 $e_2-e_3$ 时二次型值一正一负，实为不定。"
        ex_en = rf"Positive diagonal entries and $\Delta_1,\Delta_2>0$ are insufficient; $\Delta_3 = {-3 * c} < 0$ rules out positive definiteness."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("ul_pos_def_diag_only_suff", "ul_pos_def_sylvester_err", "ul_det_cofactor_sign")
        if unseen
        else ("ul_pos_def_sylvester_err", "ul_pos_def_diag_only_suff", "ul_det_cofactor_sign"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（逐阶算主子式）：写出左上角 $1\times 1, 2\times 2, 3\times 3$ 顺序主子式 $\Delta_1, \Delta_2, \Delta_3$。",
            r"第2步（严格大于零）：正定充要条件是所有 $\Delta_k > 0$（不可用 $\ge 0$ 或仅看对角元）。",
            r"第3步（不等式交集）：对含参条件列联立不等式组求交集。",
        ),
    )


def _ul_u09_t01_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        n = rng.choice([3, 4, 5])
        s_zh = rf"对于 ${n}\times {n}$ 方阵 $A$，以下关于「$A$ 可逆」的等价命题链中全部严格等价且不可滥用于长方阵的是："
        s_en = rf"For a ${n}\times {n}$ square matrix $A$, which chain of properties is strictly equivalent to $A$ being invertible?"
        c_zh = rf"$A$ 可逆 $\iff \det(A)\neq 0 \iff r(A)={n} \iff Ax=0$ 仅零解 $\iff 0$ 不是 $A$ 的特征值"
        c_en = rf"$A$ invertible $\iff \det(A)\neq 0 \iff \mathrm{{rank}}(A)={n} \iff Ax=0$ has only $0$ $\iff 0$ is not an eigenvalue"
        d_zh = [
            r"对任意 $m\times n$ 长方阵，只要 $r(A)=m$ 就可以等价推出 $A$ 可逆",
            r"$A$ 可逆 $\iff A$ 的全部特征值必须严格大于 $0$",
            r"$A$ 可逆 $\iff A$ 可相似对角化",
        ]
        d_en = [
            r"Full row rank implies invertibility even for non-square $m\times n$ matrices",
            r"Invertibility requires all eigenvalues to be strictly positive",
            r"Invertibility is equivalent to diagonalizability",
        ]
        ex_zh = r"可逆性等价网严格限定于「方阵」；可逆阵特征值只需全非零（可负可复）且未必能对角化（如可逆若尔当块）。"
        ex_en = r"The invertible matrix theorem applies strictly to square matrices; invertibility only forbids eigenvalue $0$, not negative or defective ones."
    else:
        m, n = rng.choice([(3, 4), (2, 5), (4, 6)])
        s_zh = rf"设 $A$ 为 ${m}\times {n}$ 长方形矩阵且行满秩 $r(A) = {m}$，关于长方阵能否套用“方阵可逆等价链”的判断，正确的是："
        s_en = rf"Let $A$ be ${m}\times {n}$ with full row rank ${m}$. Can the invertible matrix equivalence chain apply to $A$?"
        c_zh = r"不能。$A$ 没有双边逆，且 $Ax=0$ 有非零解"
        c_en = r"No. There is no two-sided inverse and $Ax=0$ has a nontrivial solution"
        d_zh = [
            r"可以套用，因为行满秩等价于 $A$ 双边可逆",
            r"可以套用，此时 $\det(A) \neq 0$",
            r"可以套用，且 $Ax = 0$ 必定只有零解",
        ]
        d_en = [
            r"Valid, since full row rank gives a two-sided inverse",
            r"Valid, since $\det(A) \neq 0$",
            r"Valid, and $Ax = 0$ has only the zero solution",
        ]
        ex_zh = rf"${m}\times {n}$  矩阵行满秩，零空间的维数是 ${n}-{m}={n - m}>0$，可以有右逆，不能有左逆。"
        ex_en = rf"For ${m}\times {n}$ ($m<n$), full row rank gives nullity exactly ${n - m} > 0$ and no two-sided inverse exists."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "ul_invertible_chain_non_square",
            "ul_eigen_zero_rank_confusion",
            "ul_zero_divisor_cancel",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（锁定方阵前提）：先核查行数是否等于列数（长方阵直接排除）。",
            r"第2步（串联等价命题）：对 $n$ 阶方阵，$\det(A)\neq 0\iff r(A)=n$，等价于全部特征值非零，也等价于每个 $b$ 对应的 $Ax=b$ 有唯一解。",
            r"第3步（排除无关属性）：所有特征值为正足以保证可逆，反向不成立。可逆与可对角化互不推出。",
        ),
    )


def _ul_u09_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 4])
        s_zh = rf"已知 $3$ 阶实对称阵 $A = \mathrm{{diag}}(1, 1, t)$ 与 $B = \mathrm{{diag}}(1, {a}, 0)$，按等价、相似与合同三大关系判定参数 $t$ 条件，正确的是："
        s_en = rf"For $3\times 3$ real symmetric $A = \mathrm{{diag}}(1, 1, t)$ and $B = \mathrm{{diag}}(1, {a}, 0)$, determine parameter $t$ for equivalence, similarity, and congruence:"
        c_zh = r"$t = 0$ 时 $A$ 与 $B$ 等价且合同，但 $A$ 与 $B$ 对任意 $t$ 均不相似"
        c_en = r"At $t=0$, $A$ and $B$ are equivalent and congruent, but never similar for any $t$"
        d_zh = [
            r"只要 $t = 0$ 使两矩阵秩均为 $2$，则 $A$ 与 $B$ 等价、合同且相似",
            rf"当 $t = {a}$ 时 $A$ 与 $B$ 合同且相似",
            r"对任意 $t > 0$，$A$ 与 $B$ 合同且等价",
        ]
        d_en = [
            r"At $t=0$ equal rank makes $A$ and $B$ similar as well as congruent",
            rf"At $t={a}$, $A$ and $B$ are both congruent and similar",
            r"For any $t > 0$, $A$ and $B$ are congruent",
        ]
        ex_zh = rf"$A$ 特征值为 $1,1,t$，$B$ 为 $1,{a},0$ 永远无法完全相同故永不相似；当 $t=0$ 时两者秩同为 $2$ 且均含 $2$ 个正特征值，故等价且合同。"
        ex_en = rf"Eigenvalues $(1,1,t)$ never match $(1,{a},0)$ (so never similar); at $t=0$, both have inertia $(2,0)$ and rank $2$, making them congruent and equivalent."
    else:
        c = rng.choice([2, 3, 5])
        s_zh = rf"设 $A,B$ 都是三阶实对称阵，$A$ 的特征值为 $1, {c}, -1$，$B$ 特征值为 $2, 5, -3$，则 $A$ 与 $B$ 之间成立的关系组合为："
        s_en = rf"If real symmetric matrices $A,B$ of order three are given, $A$ has eigenvalues $1, {c}, -1$ and $B$ has $2, 5, -3$, which relations hold between $A$ and $B$?"
        c_zh = r"等价且合同，但不相似"
        c_en = r"Equivalent and congruent, but not similar"
        d_zh = [
            r"既不相似也不合同，仅等价",
            r"相似、合同且等价",
            r"相似且等价，但不合同",
        ]
        d_en = [
            r"Equivalent only, neither similar nor congruent",
            r"Similar, congruent, and equivalent",
            r"Similar and equivalent, but not congruent",
        ]
        ex_zh = r"等价看秩（同为 $3$）；实对称阵合同看正负惯性指数（同为 $p=2, q=1$）；相似看特征值（不相等故不相似）。"
        ex_en = r"Same rank ($3$) gives equivalence; same positive/negative inertia $(2,1)$ gives congruence; different eigenvalue multisets rule out similarity."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "ul_quad_congruence_vs_sim",
            "ul_equiv_implies_sim_converse",
            "ul_sim_mat_order_inv",
        )
        if unseen
        else ("ul_equiv_implies_sim_converse", "ul_sim_mat_order_inv", "ul_quad_congruence_vs_sim"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（判等价）：同型矩阵 $A \cong B \iff r(A) = r(B)$。",
            r"第2步（判合同）：同阶实对称阵 $A \simeq B \iff$ 正、负惯性指数 $(p,q)$ 全同。",
            r"第3步（判相似）：$A \sim B \implies$ 特征值全同（各 $\lambda$ 处还应有 $r(\lambda E-A)=r(\lambda E-B)$）。",
        ),
    )


def _ul_u09_t05_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 4])
        s_zh = rf"已知 $3$ 阶实对称矩阵 $A$ 满足多项式关系 $A^2 - {a + 1}A + {a}E = O$，且 $\mathrm{{tr}}(A) = {2 * a + 1}$，求 $A$ 的特征值、二次型的实合同规范形（系数为 $0$ 或 $\pm1$）和正定性："
        s_en = rf"A $3\times 3$ real symmetric matrix $A$ satisfies $A^2 - {a + 1}A + {a}E = O$ with $\mathrm{{tr}}(A) = {2 * a + 1}$. Find its eigenvalues, canonical form under real congruence (coefficients $0,\pm1$), and definiteness:"
        c_zh = rf"特征值为 ${a}, {a}, 1$；合同规范形为 $y_1^2 + y_2^2 + y_3^2$；$A$ 为正定矩阵"
        c_en = rf"Eigenvalues ${a}, {a}, 1$; congruent canonical form $y_1^2 + y_2^2 + y_3^2$; $A$ is positive definite"
        d_zh = [
            rf"特征值必定为 ${a}, 1, 0$；合同规范形为 $y_1^2 + y_2^2$；非正定",
            rf"合同规范形应保留特征值写为 ${a}y_1^2 + {a}y_2^2 + y_3^2$",
            rf"由多项式方程可知所有特征值必等于 ${a}$ 和 $1$ 中某一个，无法确定重数与正定性",
        ]
        d_en = [
            rf"Eigenvalues must be ${a}, 1, 0$",
            rf"Congruent canonical form must be ${a}y_1^2 + {a}y_2^2 + y_3^2$",
            r"Even with the given polynomial, the trace cannot settle multiplicities or definiteness",
        ]
        ex_zh = rf"特征值 $\lambda$ 满足 $\lambda^2 - {a + 1}\lambda + {a} = 0 \implies \lambda \in \{{1, {a}\}}$；结合迹 ${2 * a + 1} = {a}+{a}+1$ 唯一锁定特征值为 ${a},{a},1$ 全正，故 $A$ 正定且合同规范形为三平方和。"
        ex_en = rf"The polynomial restricts the possible eigenvalues to $1, {a}$; trace ${2 * a + 1}$ forces eigenvalues ${a}, {a}, 1 > 0$, so $A$ is positive definite and congruent to $I$."
    else:
        k = rng.choice([3, 4, 5])
        s_zh = rf"设 $3$ 阶实对称矩阵 $A$ 满足 $A^2 = {k}A$ 且 $r(A) = 2$，则 $A$ 的特征值及二次型 $x^T A x$ 的正负惯性指数 $(p, q)$ 分别为："
        s_en = rf"If $3\times 3$ real symmetric $A$ satisfies $A^2 = {k}A$ and $\mathrm{{rank}}(A) = 2$, find its eigenvalues and inertia $(p, q)$:"
        c_zh = rf"特征值为 ${k}, {k}, 0$；正负惯性指数 $(p, q) = (2, 0)$"
        c_en = rf"Eigenvalues ${k}, {k}, 0$; inertia $(p, q) = (2, 0)$"
        d_zh = [
            rf"特征值为 ${k}, 0, 0$；$(p, q) = (1, 0)$",
            rf"特征值为 ${k}, -{k}, 0$；$(p, q) = (1, 1)$",
            rf"特征值为 ${k}, {k}, {k}$；正定",
        ]
        d_en = [
            rf"Eigenvalues ${k}, 0, 0$; $(p, q) = (1, 0)$",
            rf"Eigenvalues ${k}, -{k}, 0$; $(p, q) = (1, 1)$",
            rf"Eigenvalues ${k}, {k}, {k}$; positive definite",
        ]
        ex_zh = rf"$\lambda^2 = {k}\lambda \implies \lambda \in \{{0, {k}\}}$；实对称阵秩等于非零特征值个数 $2$，故特征值为 ${k}, {k}, 0$，$(p,q)=(2,0)$。"
        ex_en = rf"Eigenvalues lie in $\{{0, {k}\}}$; since symmetric rank $2$ equals the count of nonzero eigenvalues, spectrum is ${k}, {k}, 0$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "ul_quad_congruence_vs_sim",
            "ul_abstract_eigval_adj_inv_mix",
            "ul_pos_def_sylvester_err",
        )
        if unseen
        else (
            "ul_abstract_eigval_adj_inv_mix",
            "ul_quad_congruence_vs_sim",
            "ul_pos_def_sylvester_err",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（多项式定谱集）：$p(A)=O \implies p(\lambda)=0$ 锁定特征值候选。",
            r"第2步（秩与迹定重数）：这里的实对称阵可对角化，秩等于非零特征值个数（计重数）。本题只有两个候选值，可结合秩或迹解出重数。",
            r"第3步（判合同与正定）：由特征值正负号定惯性指数 $(p,q)$、正定性及合同规范形。",
        ),
    )


def _ul_u10_t01_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        c = rng.choice([2, 3, 5])
        s_zh = rf"用线性子空间三步快检法（含零元、加法封闭、数乘封闭）诊断集合 $W = \{{(x_1, x_2, x_3)^T \mid x_1 + {c}x_2 = 1\}}$ 是否构成 $\mathbb{{R}}^3$ 的线性子空间："
        s_en = rf"Test $W = \{{(x_1, x_2, x_3)^T \mid x_1 + {c}x_2 = 1\}}$ as a linear subspace of $\mathbb{{R}}^3$:"
        c_zh = r"不是线性子空间，因为零向量 $(0, 0, 0)^T$ 不满足 $0 + 0 = 1$"
        c_en = r"Not a subspace: $(0, 0, 0)^T \notin W$"
        d_zh = [
            rf"是线性子空间，因为方程 $x_1 + {c}x_2 = 1$ 是线性的",
            r"是线性子空间，且维数为 $2$",
            r"含零元且对加法封闭，仅对负标量数乘不封闭",
        ]
        d_en = [
            rf"Yes, because the equation $x_1 + {c}x_2 = 1$ is linear",
            r"Yes, it is a $2$-dimensional subspace",
            r"Contains $0$ and is closed under addition, failing only negative scaling",
        ]
        ex_zh = (
            rf"线性子空间必须包含零向量 $0$；非齐次平面 $x_1 + {c}x_2 = 1$ 不过原点，不是子空间。"
        )
        ex_en = rf"Any subspace must contain the zero vector; $0 + {c}(0) = 0 \neq 1$, so $W$ is only an affine plane."
    else:
        n = rng.choice([2, 3, 4])
        s_zh = rf"考察 $\mathbb{{R}}^{{{n}}}$ 中集合 $S = \{{x \in \mathbb{{R}}^{{{n}}} \mid x_1 x_2 = 0\}}$，关于它是否为线性子空间，哪项判断正确："
        s_en = rf"Is $S = \{{x \in \mathbb{{R}}^{{{n}}} \mid x_1 x_2 = 0\}}$ a linear subspace of $\mathbb{{R}}^{{{n}}}$?"
        c_zh = r"含零元且对数乘封闭，但对加法不封闭"
        c_en = r"Contains $0$ and closed under scaling, but not closed under vector addition ($e_1 + e_2 \notin S$)"
        d_zh = [
            r"不包含零向量 $(0, \dots, 0)^T$",
            r"对加法封闭，但对标量数乘不封闭",
            r"是线性子空间，因为它是两个线性子空间的并集",
        ]
        d_en = [
            r"Does not contain the zero vector",
            r"Closed under addition but not under scalar multiplication",
            r"Yes, it is a subspace because it is a union of two subspaces",
        ]
        ex_zh = r"这里是两个坐标超平面 $x_1=0$ 与 $x_2=0$ 的并，包含零向量且对数乘封闭。标准基向量 $e_1,e_2$ 都在 $S$ 中，但其和的前两个分量之积为一，故加法不封闭。"
        ex_en = r"This union of two coordinate hyperplanes contains zero and is closed under scaling. Addition fails because $e_1, e_2 \in S$ while $e_1+e_2$ has $x_1 x_2 = 1 \neq 0$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "ul_subspace_zero_closure",
            "ul_homog_sol_omit_particular",
            "ul_nonhomog_sol_struct",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（查零元）：首先代入 $0$ 验证是否满足集合条件。",
            r"第2步（查加法封闭）：任取 $u,v \in W$，检 $u+v \in W$。两个子空间有包含关系时，它们的并仍是子空间。",
            r"第3步（查数乘封闭）：任取 $k \in \mathbb{R}$ 检 $ku \in W$（排除 $x_1 \ge 0$ 等半空间）。",
        ),
    )


def _ul_u10_t05_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        k = rng.choice([2, 3, 4])
        s_zh = rf"设线性变换 $T: \mathbb{{R}}^2 \to \mathbb{{R}}^2$ 将基向量映射为 $T(e_1) = ({k}, 1)^T,\; T(e_2) = (0, -1)^T$，则 $T$ 在标准基 $(e_1, e_2)$ 下的矩阵表示为："
        s_en = rf"A linear map $T:\mathbb{{R}}^2\to\mathbb{{R}}^2$ satisfies $T(e_1)=({k},1)^T$ and $T(e_2)=(0,-1)^T$. Find its matrix in the standard basis:"
        c_zh = rf"$\begin{{pmatrix}} {k} & 0 \\ 1 & -1 \end{{pmatrix}}$"
        c_en = rf"$\begin{{pmatrix}} {k} & 0 \\ 1 & -1 \end{{pmatrix}}$"
        d_zh = [
            rf"$\begin{{pmatrix}} {k} & 1 \\ 0 & -1 \end{{pmatrix}}$",
            rf"$\begin{{pmatrix}} 0 & {k} \\ -1 & 1 \end{{pmatrix}}$",
            rf"$\begin{{pmatrix}} {k} & 0 \\ -1 & 1 \end{{pmatrix}}$",
        ]
        d_en = [
            rf"$\begin{{pmatrix}} {k} & 1 \\ 0 & -1 \end{{pmatrix}}$",
            rf"$\begin{{pmatrix}} 0 & {k} \\ -1 & 1 \end{{pmatrix}}$",
            rf"$\begin{{pmatrix}} {k} & 0 \\ -1 & 1 \end{{pmatrix}}$",
        ]
        ex_zh = r"记 $A$ 为标准基下的矩阵，则 $Ae_j=T(e_j)$，左端正是 $A$ 的第 $j$ 列。"
        ex_en = rf"Column $j$ of the matrix of $T$ is the coordinate column vector of $T(e_j)$, giving $\begin{{pmatrix}} {k} & 0 \\ 1 & -1 \end{{pmatrix}}$."
    else:
        c = rng.choice([1, 2, 3])
        s_zh = rf"考察由 $1,x,x^2$ 张成的三维实多项式空间上的微分线性算子 $D(f) = {c}f'(x)$，则算子 $D$ 在基 $(1, x, x^2)$ 下的矩阵为："
        s_en = rf"Find the matrix of differentiation operator $D(f) = {c}f'(x)$ on the real polynomials of degree at most two in the basis $(1, x, x^2)$:"
        c_zh = rf"$\begin{{pmatrix}} 0 & {c} & 0 \\ 0 & 0 & {2 * c} \\ 0 & 0 & 0 \end{{pmatrix}}$"
        c_en = rf"$\begin{{pmatrix}} 0 & {c} & 0 \\ 0 & 0 & {2 * c} \\ 0 & 0 & 0 \end{{pmatrix}}$"
        d_zh = [
            rf"$\begin{{pmatrix}} 0 & 0 & 0 \\ {c} & 0 & 0 \\ 0 & {2 * c} & 0 \end{{pmatrix}}$",
            rf"$\begin{{pmatrix}} {c} & 0 & 0 \\ 0 & {2 * c} & 0 \\ 0 & 0 & 0 \end{{pmatrix}}$",
            rf"$\begin{{pmatrix}} 0 & {c} & 0 \\ 0 & 0 & {c} \\ 0 & 0 & 0 \end{{pmatrix}}$",
        ]
        d_en = [
            rf"$\begin{{pmatrix}} 0 & 0 & 0 \\ {c} & 0 & 0 \\ 0 & {2 * c} & 0 \end{{pmatrix}}$",
            rf"$\begin{{pmatrix}} {c} & 0 & 0 \\ 0 & {2 * c} & 0 \\ 0 & 0 & 0 \end{{pmatrix}}$",
            rf"$\begin{{pmatrix}} 0 & {c} & 0 \\ 0 & 0 & {c} \\ 0 & 0 & 0 \end{{pmatrix}}$",
        ]
        ex_zh = rf"$D(1)=0$、$D(x)={c}$、$D(x^2)={2 * c}x$。三个像的坐标分别是 $(0,0,0)^T$、$({c},0,0)^T$、$(0,{2 * c},0)^T$，按列拼成严格上三角矩阵。"
        ex_en = rf"The images are $D(1)=0$, $D(x)={c}$, and $D(x^2)={2 * c}x$. Their coordinate columns form the strictly upper triangular matrix."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "ul_lin_map_mat_col_vs_row",
            "ul_basis_coord_row_col_mix",
            "ul_poly_space_dim_deg_off1",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（逐基作用）：依次计算 $T(\alpha_1), T(\alpha_2), \dots, T(\alpha_n)$。",
            r"第2步（基下展开）：写出每个像在该基下的列坐标向量。",
            r"第3步（按列排阵）：第 $j$ 个列坐标作为变换矩阵第 $j$ 列。",
        ),
    )


TEMPLATES: dict[str, KcSpecFn] = {
    "u_linalg.m1.k2": _ul_m1_k2,
    "u_linalg.m1.k3": _ul_m1_k3,
    "u_linalg.m1.k4": _ul_m1_k4,
    "u_linalg.m1.k5": _ul_m1_k5,
    "u_linalg.m1.k6": _ul_m1_k6,
    "u_linalg.m2.k3": _ul_m2_k3,
    "u_linalg.m2.k4": _ul_m2_k4,
    "u_linalg.m2.k5": _ul_m2_k5,
    "u_linalg.m3.k3": _ul_m3_k3,
    "u_linalg.m3.k5": _ul_m3_k5,
    "u_linalg.m4.k2": _ul_m4_k2,
    "u_linalg.m4.k5": _ul_m4_k5,
    "u_linalg.m5.k3": _ul_m5_k3,
    "u_linalg.m5.k4": _ul_m5_k4,
    "u_linalg.m6.k1": _ul_m6_k1,
    "u_linalg.m6.k5": _ul_m6_k5,
    "u_linalg.m7.k2": _ul_m7_k2,
    "u_linalg.m7.k5": _ul_m7_k5,
    "u_linalg.m7.k6": _ul_m7_k6,
    "u_linalg.m8.k1": _ul_m8_k1,
    "u_linalg.m8.k4": _ul_m8_k4,
    "u_linalg.m8.k5": _ul_m8_k5,
    "u_linalg.m9.k1": _ul_m9_k1,
    "u_linalg.m9.k2": _ul_m9_k2,
    "u_linalg.m9.k5": _ul_m9_k5,
    # v2 Union (16 flagships ∪ 29 A-tier anchors = 42 Sub-KCs)
    "u_linalg.u01.t02.s2": _ul_u01_t02_s2,
    "u_linalg.u01.t07.s2": _ul_u01_t07_s2,
    "u_linalg.u01.t10.s1": _ul_u01_t10_s1,
    "u_linalg.u02.t03.s2": _ul_u02_t03_s2,
    "u_linalg.u02.t04.s1": _ul_u02_t04_s1,
    "u_linalg.u02.t08.s2": _ul_u02_t08_s2,
    "u_linalg.u03.t02.s2": _ul_u03_t02_s2,
    "u_linalg.u03.t05.s1": _ul_u03_t05_s1,
    "u_linalg.u03.t10.s2": _ul_u03_t10_s2,
    "u_linalg.u04.t03.s1": _ul_u04_t03_s1,
    "u_linalg.u04.t06.s2": _ul_u04_t06_s2,
    "u_linalg.u04.t09.s1": _ul_u04_t09_s1,
    "u_linalg.u05.t03.s2": _ul_u05_t03_s2,
    "u_linalg.u05.t06.s1": _ul_u05_t06_s1,
    "u_linalg.u05.t08.s2": _ul_u05_t08_s2,
    "u_linalg.u06.t01.s2": _ul_u06_t01_s2,
    "u_linalg.u06.t04.s2": _ul_u06_t04_s2,
    "u_linalg.u06.t06.s1": _ul_u06_t06_s1,
    "u_linalg.u07.t01.s1": _ul_u07_t01_s1,
    "u_linalg.u07.t02.s1": _ul_u07_t02_s1,
    "u_linalg.u07.t02.s2": _ul_u07_t02_s2,
    "u_linalg.u07.t03.s1": _ul_u07_t03_s1,
    "u_linalg.u07.t04.s2": _ul_u07_t04_s2,
    "u_linalg.u07.t05.s2": _ul_u07_t05_s2,
    "u_linalg.u07.t06.s2": _ul_u07_t06_s2,
    "u_linalg.u07.t07.s2": _ul_u07_t07_s2,
    "u_linalg.u07.t08.s1": _ul_u07_t08_s1,
    "u_linalg.u07.t08.s3": _ul_u07_t08_s3,
    "u_linalg.u07.t09.s1": _ul_u07_t09_s1,
    "u_linalg.u07.t09.s3": _ul_u07_t09_s3,
    "u_linalg.u07.t10.s2": _ul_u07_t10_s2,
    "u_linalg.u07.t11.s1": _ul_u07_t11_s1,
    "u_linalg.u07.t12.s1": _ul_u07_t12_s1,
    "u_linalg.u07.t13.s1": _ul_u07_t13_s1,
    "u_linalg.u08.t01.s2": _ul_u08_t01_s2,
    "u_linalg.u08.t04.s2": _ul_u08_t04_s2,
    "u_linalg.u08.t09.s2": _ul_u08_t09_s2,
    "u_linalg.u09.t01.s1": _ul_u09_t01_s1,
    "u_linalg.u09.t03.s2": _ul_u09_t03_s2,
    "u_linalg.u09.t05.s2": _ul_u09_t05_s2,
    "u_linalg.u10.t01.s1": _ul_u10_t01_s1,
    "u_linalg.u10.t05.s2": _ul_u10_t05_s2,
}
