"""Per-KC parameterized STEM templates for ``u_linalg``."""

from __future__ import annotations

from fractions import Fraction
import random

from . import KcSpecFn, KcTemplateSpec, fmt_frac, kc_spec


def _ul_m1_k2(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    d = rng.choice([3, 5, 7])
    return kc_spec(stem_zh=f'已知三阶行列式 $\\det(A) = {d}$，若先交换 $A$ 的第 $1$ 行与第 $3$ 行，再将第 $2$ 行的 $4$ 倍加到第 $1$ 行，所得新矩阵的行列式为：', stem_en=f'If $\\det(A)={d}$ ($3\\times 3$), we swap rows $1$ and $3$, then add $4\\times$ row $2$ to row $1$. New determinant:', correct_zh=f'${-d}$', correct_en=f'${-d}$', distractors_zh=[f'${d}$', f'${-4 * d}$', f'${4 * d}$'], distractors_en=[f'${d}$', f'${-4 * d}$', f'${4 * d}$'], explanation_zh=f'交换两行行列式反号变为 $-{d}$；把一行的倍数加到另一行不改变行列式的值，故仍为 $-{d}$。', explanation_en=f'Swapping two rows negates the determinant to $-{d}$; row replacement leaves it unchanged.', misc_codes=('ul_det_perm_inv_sign', 'ul_det_scalar_power_drop', 'ul_det_cofactor_sign'))


def _ul_m1_k3(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='设 $A = (a_{ij})_{3\\times 3}$ 的代数余子式为 $A_{ij}$，其中第 $1$ 行为 $(2, -1, 3)$，第 $2$ 行元素的代数余子式分别为 $A_{21}, A_{22}, A_{23}$，则 $2A_{21} - A_{22} + 3A_{23}$ 等于：', stem_en='In a $3\\times 3$ matrix $A$, row $1$ is $(2, -1, 3)$ and cofactors of row $2$ are $A_{21}, A_{22}, A_{23}$. Compute $2A_{21} - A_{22} + 3A_{23}$:', correct_zh='$0$', correct_en='$0$', distractors_zh=['$\\det(A)$', '$-\\det(A)$', '$2\\det(A)$'], distractors_en=['$\\det(A)$', '$-\\det(A)$', '$2\\det(A)$'], explanation_zh='将第 $1$ 行元素与第 $2$ 行代数余子式相乘相加，等价于把第 $2$ 行替换为与第 $1$ 行完全相同的行，两行相等行列式为 $0$。', explanation_en='Replacing row $2$ by row $1$ gives two identical rows, so the determinant is $0$.', misc_codes=('ul_det_cofactor_sign', 'ul_det_perm_inv_sign', 'ul_det_scalar_power_drop'))


def _ul_m1_k4(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    n = rng.choice([2, 3, 4])
    k = rng.choice([2, 3])
    d = rng.choice([2, 3, 5])
    ans = k ** n * d
    d_cand = [k * d, k ** (n - 1) * d, d + k, k ** n * d + k, k * d + 1]
    d_vals: list[int] = []
    for v in d_cand:
        if v != ans and v not in d_vals:
            d_vals.append(v)
        if len(d_vals) == 3:
            break
    return kc_spec(stem_zh=f'设 $A$ 为 ${n}$ 阶方阵且 $\\det(A) = {d}$，则行列式 $\\det({k}A)$ 等于：', stem_en=f'Let $A$ be an ${n}\\times {n}$ matrix with $\\det(A)={d}$. Compute $\\det({k}A)$:', correct_zh=f'${ans}$', correct_en=f'${ans}$', distractors_zh=[f'${v}$' for v in d_vals], distractors_en=[f'${v}$' for v in d_vals], explanation_zh=f'${n}$ 阶方阵每行均乘 ${k}$，由行列式多线性性质得 $\\det({k}A) = {k}^{{{n}}}\\det(A) = {ans}$。', explanation_en=f'Scaling all ${n}$ rows by ${k}$ multiplies the determinant by ${k}^{{{n}}}$: ${ans}$.', misc_codes=('ul_det_scalar_power_drop', 'ul_det_perm_inv_sign', 'ul_det_cofactor_sign'))


def _ul_m1_k5(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    a = rng.choice([2, 3])
    b = rng.choice([4, 5])
    return kc_spec(stem_zh=f'已知分块上三角矩阵 $M = \\begin{{pmatrix}} A & C \\\\ O & B \\end{{pmatrix}}$，其中 $\\det(A)={a},\\; \\det(B)={b}$，则 $\\det(M)$ 的值为：', stem_en=f'For block upper-triangular $M = \\begin{{pmatrix}} A & C \\\\ O & B \\end{{pmatrix}}$ with $\\det(A)={a}, \\det(B)={b}$, find $\\det(M)$:', correct_zh=f'${a * b}$', correct_en=f'${a * b}$', distractors_zh=[f'${a + b}$', f'${-a * b}$', f'${a * b + 1}$'], distractors_en=[f'${a + b}$', f'${-a * b}$', f'${a * b + 1}$'], explanation_zh=f'拉普拉斯分块展开：分块上（下）三角矩阵的行列式等于主对角线各子块行列式之积：$\\det(A)\\det(B)={a}\\times {b}={a * b}$。', explanation_en=f'Determinant of a block triangular matrix is $\\det(A)\\det(B) = {a}\\cdot {b} = {a * b}$.', misc_codes=('ul_det_cofactor_sign', 'ul_det_scalar_power_drop', 'ul_det_perm_inv_sign'))


def _ul_m1_k6(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    k = rng.choice([2, 3, 4])
    a_ok = 2 * k
    return kc_spec(stem_zh=f'若齐次线性方程组 $\\begin{{pmatrix}} 1 & {k} \\\\ 2 & a \\end{{pmatrix}} \\begin{{pmatrix}} x_1 \\\\ x_2 \\end{{pmatrix}} = 0$ 存在非零解，则参数 $a$ 等于：', stem_en=f'Find $a$ so $\\begin{{pmatrix}} 1 & {k} \\\\ 2 & a \\end{{pmatrix}} x = 0$ has a nontrivial solution:', correct_zh=f'${a_ok}$', correct_en=f'${a_ok}$', distractors_zh=[f'${-a_ok}$', f'${k}$', '$0$'], distractors_en=[f'${-a_ok}$', f'${k}$', '$0$'], explanation_zh=f'齐次方阵方程有非零解当且仅当系数行列式 $\\det = a - 2\\cdot {k} = 0 \\implies a = {a_ok}$。', explanation_en=f'Nontrivial solution exists iff determinant $a - 2({k}) = 0 \\implies a = {a_ok}$.', misc_codes=('ul_cramer_det_zero_case', 'ul_det_cofactor_sign', 'ul_det_scalar_power_drop'))


def _ul_m2_k3(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='设 $A, B$ 为同阶 $n$ 阶方阵，关于矩阵乘法的代数规律，下列说法中恒成立的是：', stem_en='For general $n\\times n$ matrices $A$ and $B$, which matrix identity always holds?', correct_zh='$(AB)^T = B^T A^T$', correct_en='$(AB)^T = B^T A^T$', distractors_zh=['$(A + B)^2 = A^2 + 2AB + B^2$', '若 $AB = O$，则必有 $A = O$ 或 $B = O$', '若 $AB = AC$ 且 $A \\neq O$，则必有 $B = C$'], distractors_en=['$(A + B)^2 = A^2 + 2AB + B^2$', 'If $AB = O$, then $A = O$ or $B = O$', 'If $AB = AC$ and $A \\neq O$, then $B = C$'], explanation_zh='矩阵乘法不满足交换律且存在零因子（消去律不成立）；转置满足穿脱（反序）律 $(AB)^T = B^T A^T$。', explanation_en='Matrix multiplication is non-commutative and has zero divisors, while transpose reverses order: $(AB)^T = B^T A^T$.', misc_codes=('ul_matmul_commute_assume', 'ul_zero_divisor_cancel', 'ul_matmul_dim_mismatch'))


def _ul_m2_k4(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    d = rng.choice([2, 3, 5])
    n = rng.choice([3, 4])
    ans = d ** (n - 1)
    return kc_spec(stem_zh=f'设 $A$ 为 ${n}$ 阶可逆矩阵且 $\\det(A) = {d}$，则其伴随矩阵 $A^*$ 的行列式 $\\det(A^*)$ 等于：', stem_en=f'Let $A$ be an ${n}\\times {n}$ invertible matrix with $\\det(A)={d}$. Compute $\\det(A^*)$ (adjugate):', correct_zh=f'${ans}$', correct_en=f'${ans}$', distractors_zh=[f'${d ** n}$', f'${d}$', f'${fmt_frac(Fraction(1, d))}$'], distractors_en=[f'${d ** n}$', f'${d}$', f'${fmt_frac(Fraction(1, d))}$'], explanation_zh=f'由 $A A^* = |A|I$ 两边取行列式得 $|A||A^*| = |A|^{{{n}}} \\implies |A^*| = |A|^{{{n - 1}}} = {ans}$。', explanation_en=f'Taking determinants of $A\\,\\text{{adj}}(A) = \\det(A)I$ gives $\\det(A^*) = (\\det A)^{{{n}-1}} = {ans}$.', misc_codes=('ul_adjugate_trans_err', 'ul_det_scalar_power_drop', 'ul_matmul_dim_mismatch'))


def _ul_m2_k5(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='设 $A, B$ 均为 $n$ 阶可逆矩阵，则矩阵乘积 $(AB)^{-1}$ 等于：', stem_en='If $A$ and $B$ are invertible $n\\times n$ matrices, what is $(AB)^{-1}$?', correct_zh='$B^{-1} A^{-1}$', correct_en='$B^{-1} A^{-1}$', distractors_zh=['$A^{-1} B^{-1}$', '$(BA)^{-1}$', '$A^T B^T$'], distractors_en=['$A^{-1} B^{-1}$', '$(BA)^{-1}$', '$A^T B^T$'], explanation_zh='验证 $(AB)(B^{-1}A^{-1}) = A(BB^{-1})A^{-1} = I$，即矩阵求逆遵循反序律。', explanation_en='Check $(AB)(B^{-1}A^{-1}) = A I A^{-1} = I$, reversing the product order.', misc_codes=('ul_inv_trans_order_keep', 'ul_matmul_commute_assume', 'ul_matmul_dim_mismatch'))


def _ul_m3_k3(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='用初等变换求解非齐次线性方程组 $Ax = b$（写成增广矩阵 $(A \\mid b)$）以及求逆矩阵 $(A \\mid I) \\to (I \\mid A^{-1})$ 时，允许执行的操作是：', stem_en='When solving $Ax = b$ via augmented matrix $(A \\mid b)$ or inverting via $(A \\mid I)$, which elementary operations are valid?', correct_zh='只能对 $(A \\mid b)$ 进行初等行变换', correct_en='Only elementary row operations may be applied', distractors_zh=['行变换与列变换可以任意交替使用以加速化简', '只可以对 $(A \\mid b)$ 执行初等列变换', '可以对 $A$ 做列变换而对 $b$ 保持不变'], distractors_en=['Both row and column operations can be mixed freely', 'Only column operations preserve the solution set', 'Apply column operations to $A$ while leaving $b$ fixed'], explanation_zh='初等行变换等价于方程组同解变形（左乘可逆阵 $P$）；对增广阵做列变换会改变未知量对应关系与方程解集。', explanation_en='Row operations preserve solution sets ($PAx = Pb$); column operations alter variables and mix $A$ with $b$.', misc_codes=('ul_row_col_ops_mixed', 'ul_elem_mat_left_right', 'ul_rank_ineq_dir_err'))


def _ul_m3_k5(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='设 $A$ 为 $4\\times 3$ 矩阵、$B$ 为 $3\\times 5$ 矩阵，且 $r(A) = 2,\\; r(B) = 3$，则乘积矩阵 $AB$ 的秩 $r(AB)$ 等于：', stem_en='Let $A$ be $4\\times 3$ with $\\text{rank}(A)=2$ and $B$ be $3\\times 5$ with $\\text{rank}(B)=3$. Find $\\text{rank}(AB)$:', correct_zh='$2$', correct_en='$2$', distractors_zh=['$3$', '$1$', '$5$'], distractors_en=['$3$', '$1$', '$5$'], explanation_zh='因 $B$ 为 $3\\times 5$ 行满秩矩阵（$r(B)=3$），右乘行满秩矩阵不改变矩阵的秩，故 $r(AB) = r(A) = 2$。', explanation_en='Right-multiplying by full-row-rank $B$ preserves rank, so $\\text{rank}(AB) = \\text{rank}(A) = 2$.', misc_codes=('ul_rank_ineq_dir_err', 'ul_row_col_ops_mixed', 'ul_elem_mat_left_right'))


def _ul_m4_k2(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='在 $\\mathbb{R}^3$ 中，任意 $4$ 个三维列向量构成的向量组 $\\alpha_1, \\alpha_2, \\alpha_3, \\alpha_4$ 满足：', stem_en='Any set of $4$ vectors in $\\mathbb{R}^3$ must be:', correct_zh='线性相关', correct_en='Linearly dependent', distractors_zh=['线性无关', '恰好构成 $\\mathbb{R}^3$ 的一组基', '其中至少有一个零向量'], distractors_en=['Linearly independent', 'A basis of $\\mathbb{R}^3$', 'Guaranteed to contain the zero vector'], explanation_zh='三维向量组秩不超过 $3 < 4$，故向量个数超过空间维数时必线性相关。', explanation_en='Maximum rank in $\\mathbb{R}^3$ is $3 < 4$, so $4$ vectors cannot be linearly independent.', misc_codes=('ul_lin_indep_comb_err', 'ul_cramer_det_zero_case', 'ul_basis_trans_mat_dir'))


def _ul_m4_k5(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='下列哪组三维向量组能够构成三维向量空间 $\\mathbb{R}^3$ 的一组基？', stem_en='Which set of $3$ vectors forms a basis of $\\mathbb{R}^3$?', correct_zh='$(1, 0, 0)^T,\\; (1, 1, 0)^T,\\; (1, 1, 1)^T$', correct_en='$(1, 0, 0)^T,\\; (1, 1, 0)^T,\\; (1, 1, 1)^T$', distractors_zh=['$(1, 2, 3)^T,\\; (2, 4, 6)^T,\\; (0, 0, 1)^T$', '$(1, 0, 0)^T,\\; (0, 1, 0)^T,\\; (1, 1, 0)^T$', '$(1, 1, 1)^T,\\; (0, 0, 0)^T,\\; (0, 1, 1)^T$'], distractors_en=['$(1, 2, 3)^T,\\; (2, 4, 6)^T,\\; (0, 0, 1)^T$', '$(1, 0, 0)^T,\\; (0, 1, 0)^T,\\; (1, 1, 0)^T$', '$(1, 1, 1)^T,\\; (0, 0, 0)^T,\\; (0, 1, 1)^T$'], explanation_zh='上三角列向量组行列式为 $1\\cdot 1\\cdot 1 = 1 \\neq 0$，线性无关且数目等于维数 $3$，故为基；其余各组分别成比例、共面或含零向量。', explanation_en='The triangular columns have determinant $1 \\neq 0$, so they are $3$ linearly independent vectors in $\\mathbb{R}^3$.', misc_codes=('ul_basis_trans_mat_dir', 'ul_subspace_zero_closure', 'ul_lin_indep_comb_err'))


def _ul_m5_k3(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    n = rng.choice([5, 6])
    r = rng.choice([1, 2])
    nullity = n - r
    return kc_spec(stem_zh=f'已知 $A$ 为 $3 \\times {n}$ 矩阵且秩 $r(A) = {r}$，则齐次线性方程组 $Ax = 0$ 的基础解系所含线性无关解向量的个数为：', stem_en=f'A $3 \\times {n}$ matrix $A$ has $\\text{{rank}}(A) = {r}$. Dimension of the null space of $Ax = 0$:', correct_zh=f'${nullity}$', correct_en=f'${nullity}$', distractors_zh=[f'${r}$', f'${3 - r}$', f'${n}$'], distractors_en=[f'${r}$', f'${3 - r}$', f'${n}$'], explanation_zh=f'由秩-零化度定理，自由未知量个数为列数减秩：$n - r(A) = {n} - {r} = {nullity}$。', explanation_en=f'By rank-nullity, nullity $= n - \\text{{rank}}(A) = {n} - {r} = {nullity}$.', misc_codes=('ul_rank_nullity_miss', 'ul_lin_indep_comb_err', 'ul_nonhomog_compat_rank'))


def _ul_m5_k4(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='对于非齐次线性方程组 $Ax = b$（$A$ 为 $m\\times n$ 矩阵），其有**唯一解**的充要条件是：', stem_en='For $Ax = b$ ($A$ is $m\\times n$), what is necessary and sufficient for a **unique** solution?', correct_zh='$r(A) = r(A \\mid b) = n$', correct_en='$\\text{rank}(A) = \\text{rank}(A \\mid b) = n$', distractors_zh=['$r(A) = r(A \\mid b) < n$', '$r(A) = m$ 且 $m = n$', '$r(A) < r(A \\mid b)$'], distractors_en=['$\\text{rank}(A) = \\text{rank}(A \\mid b) < n$', '$\\text{rank}(A) = m$ only', '$\\text{rank}(A) < \\text{rank}(A \\mid b)$'], explanation_zh='$r(A)=r(A\\mid b)$ 保证方程组相容有解，再要求 $r(A)=n$（无自由未知量）保证解唯一。', explanation_en='$\\text{rank}(A)=\\text{rank}(A\\mid b)$ ensures consistency and $= n$ ensures zero free variables.', misc_codes=('ul_nonhomog_compat_rank', 'ul_cramer_det_zero_case', 'ul_rank_nullity_miss'))


def _ul_m6_k1(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='判断下列 $\\mathbb{R}^3$ 的子集中，哪一个构成 $\\mathbb{R}^3$ 的**线性子空间**？', stem_en='Which subset of $\\mathbb{R}^3$ is a **linear subspace**?', correct_zh='$W_1 = \\{(x_1, x_2, x_3)^T \\mid x_1 + 2x_2 - x_3 = 0\\}$', correct_en='$W_1 = \\{(x_1, x_2, x_3)^T \\mid x_1 + 2x_2 - x_3 = 0\\}$', distractors_zh=['$W_2 = \\{(x_1, x_2, x_3)^T \\mid x_1 + x_2 + x_3 = 1\\}$', '$W_3 = \\{(x_1, x_2, x_3)^T \\mid x_1^2 + x_2^2 = x_3^2\\}$', '$W_4 = \\{(x_1, x_2, x_3)^T \\mid x_1 \\ge 0\\}$'], distractors_en=['$W_2 = \\{(x_1, x_2, x_3)^T \\mid x_1 + x_2 + x_3 = 1\\}$', '$W_3 = \\{(x_1, x_2, x_3)^T \\mid x_1^2 + x_2^2 = x_3^2\\}$', '$W_4 = \\{(x_1, x_2, x_3)^T \\mid x_1 \\ge 0\\}$'], explanation_zh='子空间必须含零向量且对加法、数乘封闭：$W_2$ 不含 $(0,0,0)$，$W_3$ 对加法不封闭，$W_4$ 对负标量数乘不封闭。', explanation_en='$W_1$ is a homogeneous plane containing $0$ and closed under addition and scalar multiplication.', misc_codes=('ul_subspace_zero_closure', 'ul_nonhomog_sol_struct', 'ul_sim_mat_order_inv'))


def _ul_m6_k5(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='若 $n$ 阶矩阵 $A$ 与 $B$ 相似（存在可逆阵 $P$ 使 $P^{-1}AP = B$），则以下哪项可能**不相等**？', stem_en='If $A$ and $B$ are similar ($B = P^{-1}AP$), which quantity can differ between $A$ and $B$?', correct_zh='特征向量本身', correct_en='The eigenvectors themselves', distractors_zh=['特征多项式与全部特征值', '矩阵的迹 $\\mathrm{tr}(A)$ 与行列式 $\\det(A)$', '矩阵的秩 $r(A)$'], distractors_en=['Characteristic polynomial and eigenvalues', 'Trace and determinant', 'Matrix rank'], explanation_zh='相似矩阵拥有相同的特征多项式、特征值、迹、行列式和秩；但特征向量满足 $v_B = P^{-1}v_A$，通常不同。', explanation_en='Similar matrices share eigenvalues, trace, determinant, and rank, whereas eigenvectors transform by $P^{-1}$.', misc_codes=('ul_sim_mat_order_inv', 'ul_quad_congruence_vs_sim', 'ul_subspace_zero_closure'))


def _ul_m7_k2(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    l1 = rng.choice([2, 3, 4])
    l2 = rng.choice([5, 6, 7])
    return kc_spec(stem_zh=f'已知三阶矩阵 $A$ 的特征值为 $1, {l1}, {l2}$，则 $A$ 的迹 $\\mathrm{{tr}}(A)$ 与行列式 $\\det(A)$ 分别是：', stem_en=f'A $3\\times 3$ matrix $A$ has eigenvalues $1, {l1}, {l2}$. Find $\\text{{tr}}(A)$ and $\\det(A)$:', correct_zh=f'$\\mathrm{{tr}}(A) = {1 + l1 + l2},\\; \\det(A) = {l1 * l2}$', correct_en=f'$\\text{{tr}}(A) = {1 + l1 + l2},\\; \\det(A) = {l1 * l2}$', distractors_zh=[f'$\\mathrm{{tr}}(A) = {l1 * l2},\\; \\det(A) = {1 + l1 + l2}$', f'$\\mathrm{{tr}}(A) = {l1 + l2},\\; \\det(A) = {l1 * l2}$', f'$\\mathrm{{tr}}(A) = {1 + l1 + l2},\\; \\det(A) = {1 + l1 * l2}$'], distractors_en=[f'$\\text{{tr}}(A) = {l1 * l2},\\; \\det(A) = {1 + l1 + l2}$', f'$\\text{{tr}}(A) = {l1 + l2},\\; \\det(A) = {l1 * l2}$', f'$\\text{{tr}}(A) = {1 + l1 + l2},\\; \\det(A) = {1 + l1 * l2}$'], explanation_zh=f'矩阵迹等于全部特征值之和 ${1}+{l1}+{l2}={1 + l1 + l2}$，行列式等于全部特征值之积 $1\\cdot {l1}\\cdot {l2}={l1 * l2}$。', explanation_en=f'Trace is sum of eigenvalues ($1+{l1}+{l2}$), determinant is their product ($1\\cdot{l1}\\cdot{l2}$).', misc_codes=('ul_eigen_char_sign', 'ul_det_cofactor_sign', 'ul_diag_geom_mult_miss'))


def _ul_m7_k5(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='判断 $3$ 阶方阵 $A = \\begin{pmatrix} 2 & 1 & 0 \\\\ 0 & 2 & 0 \\\\ 0 & 0 & 3 \\end{pmatrix}$ 能否相似对角化，正确的结论与依据是：', stem_en='Can $A = \\begin{pmatrix} 2 & 1 & 0 \\\\ 0 & 2 & 0 \\\\ 0 & 0 & 3 \\end{pmatrix}$ be diagonalized?', correct_zh='不能，重特征值几何重数 $1 < 2$', correct_en='No, $\\lambda=2$ has geometric multiplicity $1 < 2$', distractors_zh=['能，因为 $A$ 是上三角矩阵且主对角元非零', '能，因为矩阵只有两个不同特征值 $2$ 和 $3$', '不能，因为矩阵含有非零的非对角元素'], distractors_en=['Yes, because $A$ is upper triangular and invertible', 'Yes, because $A$ has positive eigenvalues $2$ and $3$', 'No, because $A$ is not symmetric'], explanation_zh='特征值 $\\lambda=2$ 代数重数为 $2$，但 $2I - A = \\begin{pmatrix}0 & -1 & 0\\\\0 & 0 & 0\\\\0 & 0 & -1\\end{pmatrix}$ 的秩为 $2$，几何重数 $3-2=1 < 2$，故不可对角化。', explanation_en='Algebraic multiplicity of $\\lambda=2$ is $2$, while $\\text{nullity}(2I-A) = 3 - 2 = 1 < 2$, so $A$ is defective.', misc_codes=('ul_diag_geom_mult_miss', 'ul_sim_mat_order_inv', 'ul_eigen_char_sign'))


def _ul_m7_k6(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='关于实对称矩阵 $A$（满足 $A^T = A$）的特征值与正交对角化性质，下列说法正确的是：', stem_en='Which property holds for every real symmetric matrix $A$ ($A^T = A$)?', correct_zh='特征值全为实数，不同特征值对应的特征向量必正交，且必可正交相似对角化', correct_en='Real eigenvalues and orthogonally diagonalizable', distractors_zh=['实对称矩阵的特征值可能为成对共轭复数', '只有当实对称矩阵的秩满秩时才能对角化', '实对称矩阵的相似对角化矩阵 $P$ 通常不是正交矩阵'], distractors_en=['Eigenvalues may include complex conjugate pairs', 'Diagonalizable only when $A$ has full rank', 'Cannot be diagonalized if eigenvalues repeat'], explanation_zh='实对称矩阵谱定理：任何实对称矩阵均存在正交阵 $Q$ 使 $Q^T A Q = \\Lambda$（即使有重特征值也能选出正交特征基）。', explanation_en='By the Spectral Theorem, every real symmetric matrix has real eigenvalues and an orthonormal eigenbasis.', misc_codes=('ul_symm_orthog_eigvec', 'ul_gram_schmidt_proj_err', 'ul_eigen_char_sign'))


def _ul_m8_k1(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='已知向量 $\\vec{u} = (1, 2, 2)$ 与 $\\vec{v} = (2, -2, 1)$，利用内积求两向量的夹角 $\\theta$ 及其是否正交：', stem_en='Given $\\vec{u} = (1, 2, 2)$ and $\\vec{v} = (2, -2, 1)$, find their inner product and angle $\\theta$:', correct_zh='内积 $\\vec{u}\\cdot\\vec{v} = 0$，两向量相互正交（$\\theta = 90^\\circ$）', correct_en='$\\vec{u}\\cdot\\vec{v} = 0$, so they are orthogonal ($\\theta = 90^\\circ$)', distractors_zh=['内积 $\\vec{u}\\cdot\\vec{v} = 4$，夹角为锐角', '内积 $\\vec{u}\\cdot\\vec{v} = -4$，夹角为钝角', '两向量共线平行（$\\theta = 0^\\circ$）'], distractors_en=['$\\vec{u}\\cdot\\vec{v} = 4$', '$\\vec{u}\\cdot\\vec{v} = -4$', 'Vectors are collinear ($\\theta = 0^\\circ$)'], explanation_zh='$\\vec{u}\\cdot\\vec{v} = 1\\times 2 + 2\\times(-2) + 2\\times 1 = 2 - 4 + 2 = 0$，故夹角为 $90^\\circ$（正交）。', explanation_en='$1(2) + 2(-2) + 2(1) = 0$, so $\\vec{u} \\perp \\vec{v}$.', misc_codes=('ul_gram_schmidt_proj_err', 'ul_least_squares_norm_eq', 'ul_matmul_dim_mismatch'))


def _ul_m8_k4(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='若 $n$ 阶实矩阵 $Q$ 满足 $Q^T Q = I$（正交矩阵），则以下关于 $Q$ 的性质正确的是：', stem_en='If $Q$ is a real orthogonal matrix ($Q^T Q = I$), which property holds?', correct_zh='$Q^{-1} = Q^T$，且 $\\det(Q) = \\pm 1$、保持向量内积与长度不变', correct_en='$Q^{-1} = Q^T$, $\\det(Q) = \\pm 1$, and $Q$ preserves vector lengths', distractors_zh=['$Q$ 必定是对称矩阵且 $\\det(Q) = 1$', '$Q$ 的特征值只可能是 $1$ 或 $-1$ 的实数', '$Q$ 的各列向量之间互相正交但模长可以不为 $1$'], distractors_en=['$Q$ must be symmetric with $\\det(Q) = 1$', 'All eigenvalues of $Q$ must be real $\\pm 1$', 'Columns of $Q$ are orthogonal but need not be unit vectors'], explanation_zh='$Q^T Q=I \\implies Q^{-1}=Q^T$，取行列式 $(\\det Q)^2 = 1 \\implies \\det Q = \\pm 1$；$(Qx)^T(Qy) = x^T Q^T Q y = x^T y$ 保内积。', explanation_en='$Q^T Q = I$ implies $Q^{-1}=Q^T$, $\\det(Q)=\\pm 1$, and $\\|Qx\\| = \\|x\\|$.', misc_codes=('ul_symm_orthog_eigvec', 'ul_inv_trans_order_keep', 'ul_gram_schmidt_proj_err'))


def _ul_m8_k5(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='当线性方程组 $Ax = b$ 无解时，最小二乘法寻求使误差范数 $\\|Ax - b\\|_2^2$ 最小的近似解 $\\hat{x}$，其所满足的正规方程（法方程）是：', stem_en='When $Ax = b$ is inconsistent, the least-squares minimizer $\\hat{x}$ of $\\|Ax - b\\|_2^2$ satisfies the normal equations:', correct_zh='$A^T A \\hat{x} = A^T b$', correct_en='$A^T A \\hat{x} = A^T b$', distractors_zh=['$A A^T \\hat{x} = b$', '$A^T \\hat{x} = A b$', '$A \\hat{x} = A^T b$'], distractors_en=['$A A^T \\hat{x} = b$', '$A^T \\hat{x} = A b$', '$A \\hat{x} = A^T b$'], explanation_zh='残差 $b - A\\hat{x}$ 正交于列空间 $\\mathrm{Col}(A)$，即 $A^T(b - A\\hat{x}) = 0 \\implies A^T A \\hat{x} = A^T b$。', explanation_en='Orthogonality of residual $b - A\\hat{x}$ to $\\text{Col}(A)$ gives $A^T(b - A\\hat{x}) = 0 \\implies A^T A \\hat{x} = A^T b$.', misc_codes=('ul_least_squares_norm_eq', 'ul_gram_schmidt_proj_err', 'ul_matmul_dim_mismatch'))


def _ul_m9_k1(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    c = rng.choice([4, 6, 8])
    return kc_spec(stem_zh=f'二次型 $f(x_1, x_2) = x_1^2 + {c}x_1 x_2 + 2x_2^2$ 对应的实对称矩阵中，非对角元 $a_{{12}}$ 的值为：', stem_en=f'In the symmetric matrix for quadratic form $x_1^2 + {c}x_1 x_2 + 2x_2^2$, find off-diagonal entry $a_{{12}}$:', correct_zh=f'${c // 2}$', correct_en=f'${c // 2}$', distractors_zh=[f'${c}$', f'${-c // 2}$', '$0$'], distractors_en=[f'${c}$', f'${-c // 2}$', '$0$'], explanation_zh=f'交叉项系数 ${c}$ 由对称矩阵两个非对角元 $a_{{12}}+a_{{21}}=2a_{{12}}$ 分担，故 $a_{{12}} = {c}/2 = {c // 2}$。', explanation_en=f'Split cross-term ${c}$ equally between $a_{{12}}$ and $a_{{21}}$, giving $a_{{12}} = {c // 2}$.', misc_codes=('ul_quad_form_offdiag_half', 'ul_quad_congruence_vs_sim', 'ul_pos_def_sylvester_err'))


def _ul_m9_k2(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='设 $n$ 元实二次型经不同的可逆线性替换 $x = Cy$ 化为标准形 $d_1 y_1^2 + \\dots + d_n y_n^2$，惯性定理表明保持不变的量是：', stem_en="Under any invertible real change of variables $x = Cy$, Sylvester's Law of Inertia guarantees invariance of:", correct_zh='正、负惯性指数 $p$ 与 $q$', correct_en='The counts of positive ($p$) and negative ($q$) diagonal terms', distractors_zh=['标准形中各平方项系数的具体数值大小', '矩阵的特征值大小本身', '所有平方项系数的算术平均值'], distractors_en=['The exact numerical coefficients of the squares', 'The matrix eigenvalues themselves', 'The trace of the quadratic form matrix'], explanation_zh='合同变换不保持特征值数值不变，但正、负特征值个数（正负惯性指数）在任何实可逆合同变换下绝对不变。', explanation_en='Congruence $C^T A C$ changes eigenvalues in magnitude while preserving the counts of positive, negative, and zero eigenvalues.', misc_codes=('ul_quad_congruence_vs_sim', 'ul_quad_form_offdiag_half', 'ul_pos_def_sylvester_err'))


def _ul_m9_k5(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='对于实对称矩阵 $A = \\begin{pmatrix} 2 & 2 \\\\ 2 & k \\end{pmatrix}$，使其对应的二次型正定的实数 $k$ 的取值范围是：', stem_en='For what values of $k$ is $A = \\begin{pmatrix} 2 & 2 \\\\ 2 & k \\end{pmatrix}$ positive definite?', correct_zh='$k > 2$', correct_en='$k > 2$', distractors_zh=['$k \\ge 2$', '$k > 0$', '$k > 4$'], distractors_en=['$k \\ge 2$', '$k > 0$', '$k > 4$'], explanation_zh='由赫尔维茨顺序主子式判据：$\\Delta_1 = 2 > 0$，要求 $\\Delta_2 = 2k - 4 > 0 \\implies k > 2$。', explanation_en='Leading principal minors require $\\Delta_1 = 2 > 0$ and $\\Delta_2 = 2k - 4 > 0 \\implies k > 2$.', misc_codes=('ul_pos_def_sylvester_err', 'ul_det_perm_inv_sign', 'ul_quad_form_offdiag_half'))


# ---------------------------------------------------------------------------
# v2 Union (16 flagships ∪ 29 A-tier anchors = 42 Sub-KCs)
# ---------------------------------------------------------------------------


def _ul_u01_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        perm, inv, parity_zh, parity_en = rng.choice([
            ("2, 4, 1, 3", 3, "奇排列", "odd permutation"),
            ("3, 1, 4, 2", 3, "奇排列", "odd permutation"),
            ("4, 2, 1, 3", 4, "偶排列", "even permutation"),
            ("3, 4, 1, 2", 4, "偶排列", "even permutation"),
        ])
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
        n, k = rng.choice([(4, 3), (5, 5), (6, 7)])
        s_zh = rf"将某 ${n}$ 阶排列经过 ${k}$ 次对换（每次互换两个元素位置）后，新排列的奇偶性与行列式展开项符号如何变化？"
        s_en = rf"After applying ${k}$ transpositions to an ${n}$-element permutation, how do parity and determinant sign change?"
        c_zh = r"奇偶性发生改变，行列式展开对应项符号乘以 $-1$"
        c_en = r"Parity flips and the determinant term sign multiplies by $-1$"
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
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_det_perm_inv_sign", "ul_perm_inv_nonadj_miss", "ul_det_cofactor_sign"),
        explanation_zh=ex_zh, explanation_en=ex_en,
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
        ans = (k ** n) * d
        cands = [k * d, (k ** (n - 1)) * d, d + k, ans + k, -ans]
        d_vals = [v for v in cands if v != ans][:3]
        s_zh = rf"设 ${n}$ 阶方阵 $D$ 满足 $\det(D) = {d}$，将 $D$ 先转置再乘数因子 ${k}$，并交换第 $1$、$2$ 行后将第 $3$ 行倍加到第 $1$ 行，所得矩阵行列式为："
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
        ans = -((k ** n) * d)
        cands = [k * d, (k ** (n - 1)) * d, (k ** n) * d, d * k + 1]
        d_vals = [v for v in cands if v != ans][:3]
        s_zh = rf"已知 ${n}$ 阶矩阵 $A$ 满足 $\det(A) = {d}$，若将 $A$ 的每一列均乘以 $-{k}$，则新矩阵行列式 $\det(-{k}A)$ 等于（注意阶数奇偶与负号幂次）："
        s_en = rf"If ${n}\times {n}$ matrix $A$ has $\det(A)={d}$, compute $\det(-{k}A)$:"
        sign_ans = ((-k) ** n) * d
        c_zh = rf"${sign_ans}$"
        c_en = rf"${sign_ans}$"
        alt1 = -k * d
        alt2 = k ** n * d if sign_ans < 0 else -(k ** n * d)
        alt3 = ((-k) ** (n - 1)) * d
        d_zh = [rf"${alt1}$", rf"${alt2}$", rf"${alt3}$"]
        d_en = [rf"${alt1}$", rf"${alt2}$", rf"${alt3}$"]
        ex_zh = rf"每列提出公因子 $-{k}$ 共提 ${n}$ 次：$\det(-{k}A) = (-{k})^{n}\det(A) = {sign_ans}$。"
        ex_en = rf"Factoring $-{k}$ from each of ${n}$ columns gives $(-{k})^{n}\det(A) = {sign_ans}$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_det_scalar_power_drop", "ul_det_perm_inv_sign", "ul_det_sum_linear_split"),
        explanation_zh=ex_zh, explanation_en=ex_en,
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
            r"只要方程个数不少于未知数个数即可用分块行列式求解",
            r"当 $D = \lvert A\rvert = 0$ 时方程组一定无解，此时可用 $x_j = D_j/D$ 判无解",
            r"当 $D = \lvert A\rvert = 0$ 且所有 $D_j = 0$ 时方程组必定有无穷多解",
        ]
        d_en = [
            r"Whenever rows are at least equal to columns",
            r"When $\det(A) = 0$, the system is inconsistent",
            r"When $\det(A) = 0$ and all $D_j = 0$, there are infinitely many solutions",
        ]
        ex_zh = r"克拉默法则仅适用于方程数等于未知数数的方阵系统且 $|A|\neq 0$；$|A|=0$ 且 $D_j=0$ 时可能无穷解也可能无解，须退回增广阵求秩。"
        ex_en = r"Cramer's rule requires a square $A$ with $\det(A)\neq 0$; if $\det(A)=0$ and all $D_j=0$, it can still be inconsistent."
    else:
        k = rng.choice([2, 3, 4])
        s_zh = rf"当齐次方程组 $Ax = 0$（$A$ 为 ${k}\times {k}$ 方阵）的系数行列式 $\lvert A\rvert = 0$ 时，关于解的个数正确的是："
        s_en = rf"For a homogeneous ${k}\times {k}$ system $Ax = 0$ with $\det(A) = 0$, what holds for its solution set?"
        c_zh = r"必定存在非零解，克拉默法则只能判别唯一零解失效边界"
        c_en = r"Has nontrivial solutions; Cramer's unique-zero condition fails"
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
        ex_zh = r"齐次方阵系统 $Ax=0$ 必有零解；$|A|=0$ 等价于 $r(A)<n$，故必有自由变量从而存在非零解。"
        ex_en = r"Homogeneous $Ax=0$ is always consistent; $\det(A)=0$ means rank $<n$, guaranteeing nontrivial solutions."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_cramer_det_zero_case", "ul_cramer_col_replace_or_nonsq", "ul_nonhomog_compat_rank"),
        explanation_zh=ex_zh, explanation_en=ex_en,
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
        c_zh = rf"尺寸为 ${m}\times {n}$，第 $j$ 列等于 $A$ 各列以 $B$ 第 $j$ 列元素为权重的线性组合"
        c_en = rf"Size ${m}\times {n}$; col $j$ is the linear combination of columns of $A$ weighted by col $j$ of $B$"
        d_zh = [
            rf"尺寸为 ${k}\times {k}$，第 $j$ 列等于 $B$ 的第 $j$ 行转置",
            rf"尺寸为 ${m}\times {n}$，第 $j$ 列等于 $B$ 各列以 $A$ 第 $j$ 行为权重的线性组合",
            r"只有当 $m = n = k$ 时矩阵乘法 $AB$ 才有定义",
        ]
        d_en = [
            rf"Size ${k}\times {k}$; col $j$ is row $j$ of $B$ transposed",
            rf"Size ${m}\times {n}$; linear combination of columns of $B$ weighted by $A$",
            r"Matrix multiplication requires $m = n = k$",
        ]
        ex_zh = rf"$A({m}\times {k}) B({k}\times {n})$ 内维相等即可乘，结果尺寸为 ${m}\times {n}$，且 $AB$ 的每列都是 $A$ 列空间的线性组合。"
        ex_en = rf"Inner dimensions match (${k}={k}$), giving ${m}\times {n}$, and column $j$ of $AB$ equals $A(B_{{:,j}})$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_matmul_hadamard_entrywise", "ul_matmul_dim_mismatch", "ul_matmul_commute_assume"),
        explanation_zh=ex_zh, explanation_en=ex_en,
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
        ex_zh = r"矩阵乘法一般不满足交换律（$AB\neq BA$），故 $(A+B)(A+B) = A^2 + AB + BA + B^2$；仅当 $AB=BA$ 时才等于 $A^2+2AB+B^2$。"
        ex_en = r"Since matrix multiplication is noncommutative ($AB\neq BA$), $(A+B)^2 = A^2 + AB + BA + B^2$."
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
        ex_zh = r"矩阵乘法存在零因子（如幂零阵）且不满足消去律，只有当 $A$ 可逆时才能左乘 $A^{-1}$ 消去 $A$。"
        ex_en = r"Matrix rings have zero divisors; cancellation of $A$ requires $A$ to be invertible, not merely nonzero."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_matmul_commute_assume", "ul_zero_divisor_cancel", "ul_matmul_dim_mismatch"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（逐项分配）：保留乘积左右顺序展开 $(A+B)(A+B)$。",
            r"第2步（禁止硬并项）：未给出 $AB=BA$ 时绝不可把 $AB+BA$ 合并为 $2AB$。",
            r"第3步（零因子警示）：非可逆非零矩阵不可直接约去。",
        ),
    )


def _ul_u02_t08_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        k = rng.choice([2, 3, 5])
        s_zh = rf"设 $A, B$ 均为 $n$ 阶可逆矩阵且常数 $k = {k}$，则复合矩阵表达式 $({k} A^T B)^{{-1}}$ 展开后等于："
        s_en = rf"If $A, B$ are invertible $n\times n$ matrices, expand $({k} A^T B)^{{-1}}$:"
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
        s_zh = rf"设 $A, B, C$ 为同阶可逆矩阵，化简转置与逆的复合表达式 $\left(({c} A B^{{-1}})^T\right)^{{-1}}$ 等于："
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
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_inv_trans_order_keep", "ul_det_scalar_power_drop", "ul_matmul_commute_assume"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（标量倒数）：$(kM)^{-1} = \frac{1}{k}M^{-1}$，注意不可漏取倒数。",
            r"第2步（逆与转置反序律）：$(XY)^{-1} = Y^{-1}X^{-1}$ 且 $(XY)^T = Y^T X^T$。",
            r"第3步（逆转置可交换）：$(A^T)^{-1} = (A^{-1})^T$，回代相乘验证得 $I$。",
        ),
    )


def _ul_u03_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        k = rng.choice([2, 3, 5])
        s_zh = rf"设 $P_1 = \begin{{pmatrix}} 0 & 1 \\ 1 & 0 \end{{pmatrix}}$，$P_2 = \begin{{pmatrix}} 1 & {k} \\ 0 & 1 \end{{pmatrix}}$，依据“左行右列”定理，矩阵乘积 $P_1 A P_2$ 对 $2\times 2$ 矩阵 $A$ 执行了哪两步初等变换？"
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
        s_zh = rf"已知对矩阵 $A$ 先作初等行倍加“第 $2$ 行加到第 $1$ 行”、再作初等列倍乘“第 $2$ 列乘以 ${c}$”得到 $B$，则矩阵等式为："
        s_en = rf"Obtaining $B$ from $A$ by adding row $2$ to row $1$, then scaling col $2$ by ${c}$, yields:"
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
        ex_zh = r"行变换初等阵必须左乘在 $A$ 左边，列变换初等阵必须右乘在 $A$ 右边（简称左行右列）。"
        ex_en = r"Elementary row matrices multiply on the left and elementary column matrices multiply on the right."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_elem_mat_left_right", "ul_inv_trans_order_keep", "ul_row_col_ops_mixed"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（识别左乘）：$P_1 A$ 对 $A$ 实施初等行变换。",
            r"第2步（识别右乘）：$A P_2$ 对 $A$ 实施初等列变换。",
            r"第3步（核对倍加下标）：右乘上三角初等阵 $I + k E_{12}$ 是第 $1$ 列乘 $k$ 加到第 $2$ 列。",
        ),
    )


def _ul_u03_t05_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        n = rng.choice([3, 4, 5])
        s_zh = rf"用高斯消元法解 ${n}$ 元非齐次线性方程组 $Ax = b$（写成增广矩阵 $[A \mid b]$）时，为什么严禁对 $[A \mid b]$ 使用初等列变换？"
        s_en = rf"When solving a ${n}$-variable system $Ax = b$ via augmented matrix $[A \mid b]$, why are elementary column operations forbidden?"
        c_zh = r"左乘可逆阵 $P$ 的行变换保持 $PAx=Pb$ 同解；列变换等价于右乘可逆阵 $Q$（$AQ(Q^{-1}x)=b$），会打乱未知量 $x_i$ 与常数项 $b$ 的对应关系"
        c_en = r"Row ops preserve $Ax=b$; column ops mix variables and right-hand side $b$, altering the solution set"
        d_zh = [
            r"因为初等列变换会改变系数矩阵 $A$ 的秩",
            r"因为列变换只改变矩阵的迹而不改变行最简形",
            r"只有交换两列被禁止，把一列倍加到常数列 $b$ 是允许的",
        ]
        d_en = [
            r"Because column operations change the rank of $A$",
            r"Because column operations only alter the trace",
            r"Adding a column of $A$ to $b$ is allowed",
        ]
        ex_zh = r"方程组等价变形只能对整个方程做线性组合（行变换 $P[A\mid b]$）；对增广阵做列变换会混入常数项或重排未知数变量。"
        ex_en = r"Row operations correspond to invertible combinations of equations ($PAx=Pb$), preserving solutions; column operations mix $x_i$ and $b$."
    else:
        m = rng.choice([2, 3, 4])
        s_zh = rf"若采用初等行变换法求 ${m}\times {m}$ 可逆方阵 $A$ 的逆矩阵（构造分块阵 $[A \mid I]$），允许执行的操作规则是："
        s_en = rf"When inverting an ${m}\times {m}$ matrix $A$ via $[A \mid I]$, which operation rule must be followed?"
        c_zh = r"只能全程使用初等行变换化 $[A \mid I] \to [I \mid A^{-1}]$，绝不可混用列变换"
        c_en = r"Use elementary row operations exclusively until $[I \mid A^{-1}]$; never mix column operations"
        d_zh = [
            r"可以前两步用行变换、后两步用列变换加速化为单位阵",
            r"可对左块 $A$ 做列变换而对右块 $I$ 做行变换",
            r"只要同时对 $A$ 和 $I$ 做相同列变换即可得到 $A^{-1}$",
        ]
        d_en = [
            r"Mix row and column operations freely to speed up reduction",
            r"Apply column ops to $A$ and row ops to $I$",
            r"Same column ops on $[A \mid I]$ yield $A^{-1}$",
        ]
        ex_zh = r"行变换同步左乘 $P$ 得 $[PA \mid P]$，当 $PA=I$ 时自然有 $P=A^{-1}$；一旦混入列变换会破坏 $PA=I$ 关系。"
        ex_en = r"Row operations compute $P[A\mid I]=[PA\mid P]$, yielding $P=A^{-1}$ when $PA=I$; mixing column ops breaks this identity."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_row_col_ops_mixed", "ul_elem_mat_left_right", "ul_rref_pivot_not_cleared"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（代数本质）：初等行变换等价于左乘可逆阵 $P$，使 $[A\mid b] \to [PA\mid Pb]$。",
            r"第2步（同解检验）：$PAx = Pb \iff Ax = b$，解集严格不变。",
            r"第3步（列变换陷阱）：对增广阵用列变换会把变量列混入右端项 $b$，严禁混用。",
        ),
    )


def _ul_u03_t10_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        ra, rb = rng.choice([(2, 3), (3, 4), (4, 2)])
        lo = max(ra, rb)
        hi = ra + rb
        s_zh = rf"设矩阵 $A$ 与 $B$ 行数相同，且 $r(A) = {ra},\; r(B) = {rb}$，则分块拼接矩阵 $(A, B)$ 的秩 $r(A, B)$ 所满足的最紧一般界为："
        s_en = rf"If $A$ and $B$ have the same number of rows with $\mathrm{{rank}}(A)={ra}$ and $\mathrm{{rank}}(B)={rb}$, bound $\mathrm{{rank}}(A, B)$:"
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
        s_zh = rf"已知 $A, B$ 均为 ${n}$ 阶方阵，且 $r(A) = {ra},\; r(B) = {rb}$，由 Sylvester 秩不等式，乘积矩阵 $AB$ 的秩 $r(AB)$ 至少为："
        s_en = rf"For ${n}\times {n}$ matrices $A, B$ with $\mathrm{{rank}}(A)={ra}$ and $\mathrm{{rank}}(B)={rb}$, find the Sylvester lower bound for $\mathrm{{rank}}(AB)$:"
        c_zh = rf"${lb}$"
        c_en = rf"${lb}$"
        d_zh = [
            rf"${min(ra, rb)}$",
            rf"${ra + rb - n - 1}$",
            rf"${max(ra, rb)}$",
        ]
        d_en = [
            rf"${min(ra, rb)}$",
            rf"${ra + rb - n - 1}$",
            rf"${max(ra, rb)}$",
        ]
        ex_zh = rf"由秩不等式 $r(A)+r(B)-n \le r(AB) \le \min(r(A),r(B))$，下界为 ${ra}+{rb}-{n}={lb}$。"
        ex_en = rf"Sylvester's inequality gives $\mathrm{{rank}}(AB) \ge {ra}+{rb}-{n} = {lb}$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_rank_sum_ineq_swap", "ul_rank_ineq_dir_err", "ul_rank_nullity_miss"),
        explanation_zh=ex_zh, explanation_en=ex_en,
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
            r"线性相关要求组合系数 $k_1,\dots,k_m$ 全都不为零",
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
            r"将任一向量替换为零向量后才会线性相关",
        ]
        d_en = [
            r"Every vector in the set can be expressed by the others",
            r"The set must contain the zero vector",
            r"Every pair of vectors is scalar-proportional",
        ]
        ex_zh = r"注意是「至少有一个」可由其余表出，不是「每一个」都可表出（如 $(1,0,0), (2,0,0), (0,1,0)$ 中 $(0,1,0)$ 不能由前两个表出）。"
        ex_en = r"Linear dependence guarantees at least one vector is redundant, not that every single vector is redundant."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_lin_indep_comb_err", "ul_vec_rep_unique_vs_exist", "ul_single_zero_vec_indep"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（立齐次方程）：设 $k_1\alpha_1 + \dots + k_m\alpha_m = 0$。",
            r"第2步（判量词边界）：「存在不全为零」即相关（部分为 $0$ 亦可）；「仅有全零解」即无关。",
            r"第3步（辨析等价推论）：相关等价于「至少一个」向量可被其余向量表出。",
        ),
    )


def _ul_u04_t06_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        n = rng.choice([4, 5, 6])
        s_zh = rf"将列向量组 $A = (\alpha_1, \dots, \alpha_{{{n}}})$ 经初等行变换化为行最简形 $R$（主元位于第 $1, 3$ 列）后，欲取原向量组的一个极大线性无关组，正确的取法是："
        s_en = rf"After reducing column matrix $A = (\alpha_1,\dots,\alpha_{{{n}}})$ by row operations to RREF $R$ with pivots in columns $1, 3$, choose a maximal independent subset:"
        c_zh = r"取「原矩阵 $A$」的第 $1, 3$ 列 $(\alpha_1, \alpha_3)$"
        c_en = r"Pick columns $1, 3$ of the original matrix $A$ ($\alpha_1, \alpha_3$), since row ops preserve column relations only"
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
        ex_zh = r"初等行变换 $PA = R$ 等价于同解变换 $Ax=0 \iff Rx=0$，因此列之间的线性组合关系完全不变，但列向量坐标已被改变，故必须回原阵 $A$ 取主元列。"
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
        ex_zh = rf"因 $PA=R$ 且 $P$ 可逆，由 $R$ 的第 $3$ 列等于 ${c}r_1 - r_2$ 直接保关系还原得 $\alpha_3 = {c}\alpha_1 - \alpha_2$。"
        ex_en = rf"Row reduction preserves column linear dependencies exactly: col $3$ of $R$ is ${c}e_1 - e_2$, so $\alpha_3 = {c}\alpha_1 - \alpha_2$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_row_ops_row_vs_col_rel", "ul_max_indep_pick_rref_rows", "ul_row_col_ops_mixed"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（化行最简形）：对列向量排成的矩阵 $A$ 只做初等行变换得 $R$。",
            r"第2步（读主元与系数）：$R$ 中主元列位置与非主元列的线性表示系数与原组完全相同。",
            r"第3步（回取原向量）：极大无关组必须取自原矩阵 $A$ 对应列，不可取 $R$ 的列。",
        ),
    )


def _ul_u04_t09_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        r = rng.choice([2, 3, 4])
        s_zh = rf"设 $\mathbb{{R}}^n$ 中两个向量组 $A, B$ 满足 $r(A) = r(B) = {r}$，要严格判定 $A$ 与 $B$ 等价（张成同一子空间），还必须补充检验的三秩判据条件是："
        s_en = rf"Given two vector sets $A, B$ in $\mathbb{{R}}^n$ with $\mathrm{{rank}}(A) = \mathrm{{rank}}(B) = {r}$, what extra condition makes $A$ and $B$ equivalent?"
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
        s_zh = rf"在 $\mathbb{{R}}^{{{n_dim}}}$ 中取两组向量组：$A = \{{e_1, e_2\}}$ 与 $B = \{{e_3, e_4\}}$（各含两维不重合坐标轴），两者 $r(A)=r(B)=2$ 却不等价，其 $r(A, B)$ 等于："
        s_en = rf"In $\mathbb{{R}}^{{{n_dim}}}$, $A$ and $B$ span disjoint $2$-planes (on $e_1, e_2$ and $e_3, e_4$); $\mathrm{{rank}}(A)=\mathrm{{rank}}(B)=2$ yet inequivalent. What is $\mathrm{{rank}}(A, B)$?"
        c_zh = r"$4$"
        c_en = r"$4$"
        d_zh = [
            r"$2$",
            r"$0$",
            rf"${n_dim - 1}$",
        ]
        d_en = [
            r"$2$",
            r"$0$",
            rf"${n_dim - 1}$",
        ]
        ex_zh = r"两个正交二维平面拼接后张成整个 $\mathbb{R}^4$，故 $r(A,B)=4 \neq 2$，直观印证「仅秩等不等价」。"
        ex_en = r"Concatenating $e_1, e_2, e_3, e_4$ yields rank $4 \neq 2$, refuting the equal-rank trap."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_vec_equiv_rank_only_trap", "ul_row_ops_row_vs_col_rel", "ul_rank_sum_ineq_swap"),
        explanation_zh=ex_zh, explanation_en=ex_en,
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
        ex_zh = rf"移项得主变量 $x_1 = {-a}x_3 + {-b}x_4$、$x_2 = x_3 - 2x_4$，再对 $(x_3,x_4)^T$ 轮流取单位阵 $(1,0)^T, (0,1)^T$ 保证线性无关。"
        ex_en = rf"Moving free variables to RHS flips signs ($x_1 = {-a}x_3 + {-b}x_4$, $x_2 = x_3 - 2x_4$); setting $(x_3,x_4)=e_1,e_2$ gives $\xi_1,\xi_2$."
    else:
        n, r = rng.choice([(7, 3), (5, 3), (6, 1)])
        nullity = n - r
        s_zh = rf"设 $A$ 为 $4\times {n}$ 矩阵且秩 $r(A) = {r}$，则齐次线性方程组 $Ax = 0$ 的基础解系应含多少个线性无关解向量，其通解结构是："
        s_en = rf"For $4\times {n}$ matrix $A$ with $\mathrm{{rank}}(A)={r}$, how many vectors form a fundamental solution set of $Ax=0$?"
        c_zh = rf"${nullity}$ 个向量，通解为 $x = \sum_{{i=1}}^{{{nullity}}} k_i\xi_i$（$k_i \in \mathbb{{R}}$）"
        c_en = rf"${nullity}$ vectors, general solution $x = \sum_{{i=1}}^{{{nullity}}} k_i\xi_i$ ($k_i \in \mathbb{{R}}$)"
        d_zh = [
            rf"${r}$ 个向量",
            rf"${4 - r}$ 个向量",
            rf"${n}$ 个向量",
        ]
        d_en = [
            rf"${r}$ vectors",
            rf"${4 - r}$ vectors",
            rf"${n}$ vectors",
        ]
        ex_zh = rf"基础解系向量个数等于自由未知量个数 $n - r(A) = {n} - {r} = {nullity}$。"
        ex_en = rf"By rank-nullity, the nullspace dimension is $n - \mathrm{{rank}}(A) = {n} - {r} = {nullity}$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_rank_nullity_miss", "ul_pivot_var_sign_flip_miss", "ul_free_var_unit_basis_err"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（定自由变量数）：$n - r(A)$ 即基础解系所含解向量个数。",
            r"第2步（移项反号）：将自由变量移到等号右侧写出主变量表达式。",
            r"第3步（单位阵赋值）：对自由未知量轮流赋标准单位向量得线性无关基础解系。",
        ),
    )


def _ul_u05_t06_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        n = rng.choice([4, 5, 6])
        s_zh = rf"对于 ${n}$ 元非齐次线性方程组 $Ax = b$（增广矩阵为 $\tilde{{A}} = [A \mid b]$），若满足 $r(A) = r(\tilde{{A}}) < {n}$，则方程组解的状态为："
        s_en = rf"For a ${n}$-variable nonhomogeneous system $Ax = b$ with $\mathrm{{rank}}(A) = \mathrm{{rank}}([A\mid b]) < {n}$, classify its solutions:"
        c_zh = r"相容且有无穷多组解"
        c_en = r"Consistent with infinitely many solutions ($n - \mathrm{rank}(A) \ge 1$)"
        d_zh = [
            r"方程组无解",
            r"方程组有唯一解",
            r"只有零解",
        ]
        d_en = [
            r"Inconsistent",
            r"Unique solution",
            r"Only the trivial zero solution",
        ]
        ex_zh = r"$r(A)=r(A\mid b)$ 保证非齐次方程组相容有解，严格小于未知数数 $n$ 表明存在自由未知量，故有无穷多解。"
        ex_en = r"$\mathrm{rank}(A)=\mathrm{rank}(A\mid b)$ ensures consistency, and $<n$ yields free variables, giving infinitely many solutions."
    else:
        r = rng.choice([2, 3, 4])
        s_zh = rf"对非齐次方程组 $Ax = b$ 的增广矩阵 $[A \mid b]$ 作初等行变换后，出现某一行 $[0, 0, \dots, 0 \mid 1]$ 且 $r(A) = {r}$，则相容性结论为："
        s_en = rf"After row-reducing $[A\mid b]$ with $\mathrm{{rank}}(A)={r}$, a row $[0, 0, \dots, 0 \mid 1]$ appears. Classify the system:"
        c_zh = rf"增广阵秩 $r(A \mid b) = {r + 1} > r(A) = {r}$，方程组「无解」"
        c_en = rf"$\mathrm{{rank}}(A\mid b) = {r + 1} > \mathrm{{rank}}(A) = {r}$, so the system is inconsistent"
        d_zh = [
            rf"此时 $r(A\mid b) = {r}$，有唯一解",
            r"出现了全零系数的自由行，故有无穷多解",
            r"可以交换最后两列继续消元求解",
        ]
        d_en = [
            rf"$\mathrm{{rank}}(A\mid b) = {r}$, unique solution",
            r"Free variable row gives infinitely many solutions",
            r"Swap the last two columns to eliminate the $1$",
        ]
        ex_zh = r"$[0,\dots,0\mid 1]$ 对应矛盾方程 $0 = 1$，使 $r(A\mid b) = r(A)+1$，系统必无解。"
        ex_en = r"The row $[0,\dots,0\mid 1]$ represents $0 = 1$, forcing $\mathrm{rank}(A\mid b) > \mathrm{rank}(A)$ and inconsistency."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_nonhomog_compat_rank", "ul_cramer_det_zero_case", "ul_rank_nullity_miss"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（比两秩判相容）：$r(A) < r(A\mid b)$ 直接判无解。",
            r"第2步（秩等判自由度）：$r(A) = r(A\mid b) = n$ 为唯一解。",
            r"第3步（无穷解判定）：$r(A) = r(A\mid b) < n$ 为无穷多解。",
        ),
    )


def _ul_u05_t08_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        p, q = rng.choice([(3, 2), (5, -1), (4, 3)])
        s_zh = rf"已知非齐次方程组 $Ax = b$ 的增广矩阵化为行最简形为 $\begin{{pmatrix}} 1 & 0 & 2 & \mid & {p} \\ 0 & 1 & -1 & \mid & {q} \end{{pmatrix}}$，令自由变量 $x_3$ 取 $0$ 得特解 $\eta^*$，则完整通解为："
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
        s_zh = rf"若 $\eta_1, \eta_2$ 是非齐次线性方程组 $Ax = b$ 的两个不同特解，而 $\xi$ 是对应齐次方程组 $Ax = 0$ 的一个非零解（秩为 $n-1$），则用 $\eta_1, \eta_2$ 表示 $Ax = b$ 的通解及 ${c}(\eta_2 - \eta_1)$ 的归属为："
        s_en = rf"If $\eta_1 \neq \eta_2$ are two solutions of $Ax = b$ with $\mathrm{{nullity}}(A)=1$, classify ${c}(\eta_2 - \eta_1)$ and write the general solution:"
        c_zh = rf"${c}(\eta_2 - \eta_1)$ 是齐次方程 $Ax = 0$ 的非零解，通解可写为 $\eta_1 + k(\eta_2 - \eta_1)$（$k \in \mathbb{{R}}$）"
        c_en = rf"${c}(\eta_2 - \eta_1)$ solves $Ax=0$, and general solution is $\eta_1 + k(\eta_2 - \eta_1)$"
        d_zh = [
            rf"${c}(\eta_2 - \eta_1)$ 是原非齐次方程 $Ax = b$ 的特解",
            r"通解为 $k_1\eta_1 + k_2\eta_2$",
            r"$\eta_1 + \eta_2$ 依然是 $Ax = b$ 的特解",
        ]
        d_en = [
            rf"${c}(\eta_2 - \eta_1)$ is a particular solution of $Ax = b$",
            r"General solution is $k_1\eta_1 + k_2\eta_2$ for any $k_1,k_2$",
            r"$\eta_1 + \eta_2$ still solves $Ax = b$",
        ]
        ex_zh = r"由线性性，$A(\eta_2-\eta_1) = b - b = 0$，故两特解之差非零时即齐次非零基础解；仿射组合才保持 $Ax=b$。"
        ex_en = r"$A(\eta_2-\eta_1) = b - b = 0$, so their nonzero difference spans the 1D nullspace; general solution is $\eta_1 + k(\eta_2-\eta_1)$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_homog_sol_omit_particular", "ul_pivot_var_sign_flip_miss", "ul_nonhomog_sol_struct"),
        explanation_zh=ex_zh, explanation_en=ex_en,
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
            rf"$\lVert \alpha \rVert = {norm * norm}$，$e = \left(\frac{{1}}{{9}}, \frac{{2}}{{9}}, \frac{{2}}{{9}}\right)^T$",
            rf"$\lVert \alpha \rVert = {x + y + z}$，$e = \left(\frac{{1}}{{5}}, \frac{{2}}{{5}}, \frac{{2}}{{5}}\right)^T$",
            rf"$\lVert \alpha \rVert = {norm}$，保持原向量 $({x}, {y}, {z})^T$ 不需除范数",
        ]
        d_en = [
            rf"$\|\alpha\| = {norm * norm}$, $e = (1/9, 2/9, 2/9)^T$",
            rf"$\|\alpha\| = {x + y + z}$, $e = (1/5, 2/5, 2/5)^T$",
            rf"$\|\alpha\| = {norm}$, $e = ({x}, {y}, {z})^T$",
        ]
        ex_zh = rf"$\lVert \alpha\rVert = \sqrt{{{x}^2 + {y}^2 + {z}^2}} = \sqrt{{{norm*norm}}} = {norm}$，单位化各分量除以 ${norm}$ 得 $(1/3, 2/3, 2/3)^T$。"
        ex_en = rf"$\|\alpha\| = \sqrt{{{x}^2+{y}^2+{z}^2}} = {norm}$, so $\alpha/\|\alpha\| = (1/3, 2/3, 2/3)^T$."
    else:
        c = rng.choice([2, 3, 4])
        s_zh = rf"已知 $\alpha = (1, 1, 0, 0)^T$ 与 $\beta = ({c}, 0, {c}, 0)^T$，求内积 $(\alpha, \beta)$ 及两向量夹角 $\theta$ 的余弦 $\cos\theta$："
        s_en = rf"For $\alpha = (1, 1, 0, 0)^T$ and $\beta = ({c}, 0, {c}, 0)^T$, compute inner product $(\alpha, \beta)$ and $\cos\theta$:"
        c_zh = rf"$(\alpha, \beta) = {c}$，$\cos\theta = \frac{{1}}{{2}}$"
        c_en = rf"$(\alpha, \beta) = {c}$, $\cos\theta = 1/2$ ($\theta = 60^\circ$)"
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
        ex_en = rf"$(\alpha,\beta)={c}$, $\|\alpha\|=\sqrt{{2}}$, $\|\beta\|={c}\sqrt{{2}}$, hence $\cos\theta = {c}/(2{c}) = 1/2$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_orthog_vec_norm_not_unit", "ul_inner_prod_vec_vs_scalar", "ul_matmul_dim_mismatch"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（算内积）：$(\alpha, \beta) = \alpha^T \beta$（结果为标量）。",
            r"第2步（求范数）：$\|\alpha\| = \sqrt{(\alpha,\alpha)}$，不可漏开方。",
            r"第3步（单位化/夹角）：单位向量为 $\alpha/\|\alpha\|$，夹角余弦 $\cos\theta = \frac{(\alpha,\beta)}{\|\alpha\|\|\beta\|}$。",
        ),
    )


def _ul_u06_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([4, 6, 8])
        s_zh = rf"用施密特（Gram-Schmidt）正交化将三维线性无关向量组 $\alpha_1 = (1, 1, 0)^T,\; \alpha_2 = ({a}, 0, 1)^T$ 正交化：取 $\beta_1 = \alpha_1$，则第二步正交向量 $\beta_2$（未单位化前）为："
        s_en = rf"Apply Gram-Schmidt to $\alpha_1=(1,1,0)^T$ and $\alpha_2=({a},0,1)^T$ with $\beta_1=\alpha_1$. Compute orthogonal $\beta_2$:"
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
        s_zh = rf"在施密特正交化第三步计算 $\beta_3$（已知前两步已得正交向量 $\beta_1, \beta_2$，原向量为 $\alpha_1, \alpha_2, \alpha_3$，缩放因子 $c={c}$）时，正确的投影减法公式是："
        s_en = rf"In step $3$ of Gram-Schmidt (given orthogonal $\beta_1, \beta_2$ from $\alpha_1,\alpha_2$ and $c={c}$), which formula yields $\beta_3$?"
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
        ex_zh = r"后续向量必须向「已经正交化后的 $\beta_1, \beta_2$」投影且减去对应分量；在 $\beta_i$ 未单位化前分母 $(\beta_i,\beta_i)$ 绝不可省。"
        ex_en = r"Project onto the already orthogonalized $\beta_1,\beta_2$ (never raw $\alpha_i$) and keep denominator $(\beta_i,\beta_i)$ until normalized."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_gram_schmidt_proj_err", "ul_gs_proj_onto_raw_alpha", "ul_orthog_vec_norm_not_unit"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（盯准正交基）：投影方向必须取已正交化的 $\beta_1,\dots,\beta_{k-1}$。",
            r"第2步（保留分母）：未单位化前投影系数为 $\frac{(\alpha_k,\beta_i)}{(\beta_i,\beta_i)}$。",
            r"第3步（内积零验）：算出 $\beta_k$ 后立刻验证 $(\beta_k,\beta_i)=0$，最后统一单位化。",
        ),
    )


def _ul_u06_t06_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        n = rng.choice([3, 4, 5])
        s_zh = rf"设 $Q$ 为 ${n}$ 阶实正交矩阵（满足 $Q^T Q = I$），关于 $Q$ 的等价命题与性质，下列说法完全正确的是："
        s_en = rf"For an ${n}\times {n}$ real orthogonal matrix $Q$ ($Q^T Q = I$), which equivalent characterization holds?"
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
        s_zh = rf"某三阶实正交矩阵 $Q$（$Q^T Q = I$）把向量 $x$ 映射为 $Qx$，若已知 $\lVert x \rVert = {a}$，则变换后向量 $\lVert Qx \rVert$ 及 $\det(Q^2)$ 分别为："
        s_en = rf"An orthogonal matrix $Q$ maps $x$ with $\|x\|={a}$ to $Qx$. Find $\|Qx\|$ and $\det(Q^2)$:"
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
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_orthog_vec_norm_not_unit", "ul_orthog_det_only_plus1", "ul_inv_trans_order_keep"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（定义等价）：$Q^T Q = I \iff Q^{-1} = Q^T \iff Q Q^T = I$。",
            r"第2步（正交标准基）：列向量组与行向量组同时标准正交（缺单位长不可）。",
            r"第3步（行列式与保长）：$\det(Q) = \pm 1$（含 $-1$ 反射阵）且 $\|Qx\|=\|x\|$。",
        ),
    )


def _ul_u07_t01_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        lam = rng.choice([2, 3, -4])
        s_zh = rf"在矩阵特征值与特征向量定义 $Av = \lambda v$（如 $\lambda = {lam}$）中，关于特征向量 $v$ 的几何保直线（共线）本质与硬性要求，正确的是："
        s_en = rf"In $Av = \lambda v$ (e.g. $\lambda = {lam}$), what geometric meaning and strict requirement hold for eigenvector $v$?"
        c_zh = r"$Av$ 与 $v$ 共线（保直线不变，按 $\lambda$ 正负同向或反向伸缩），且特征向量 $v$ 必须为非零向量（$v \neq 0$）"
        c_en = r"$Av$ is collinear with $v$ (keeps the invariant line fixed, scaling/reversing by $\lambda$), and an eigenvector must be nonzero ($v \neq 0$)"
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
        ex_zh = r"特征值 $\lambda$ 可以为 $0$（此时 $Av=0$ 对应非零核向量），但特征向量定义硬性规定 $v \neq 0$；零向量无方向概念。"
        ex_en = r"$\lambda = 0$ is valid (when $A$ is singular), whereas $v = 0$ is strictly excluded from being an eigenvector."
    else:
        c = rng.choice([2, 3, 5])
        s_zh = rf"已知可逆方阵 $A$ 满足 $Av = {c}v$ 且 $v \neq 0$，几何上矩阵变换 $A$ 作用在向量 $v$ 上的效果是："
        s_en = rf"If $Av = {c}v$ for a nonzero vector $v$, what is the geometric action of $A$ on $v$?"
        c_zh = rf"保持 $v$ 所在直线不变，因 $\lambda = {c} > 0$ 将其沿同向拉伸为原来的 ${c}$ 倍"
        c_en = rf"Keeps $v$'s invariant line fixed and scales its length in the same direction by ${c}$"
        d_zh = [
            rf"将向量 $v$ 逆时针旋转 ${c}$ 弧度",
            r"把 $v$ 压缩为零向量，因此 $v$ 不是特征向量",
            r"特征向量必随特征值改变而发生正交偏转",
        ]
        d_en = [
            rf"Rotates $v$ by ${c}$ radians",
            r"Maps $v$ to zero so $v$ is not an eigenvector",
            r"Deflects $v$ orthogonally from its line",
        ]
        ex_zh = rf"$Av = {c}v$ 说明 $Av$ 与 $v$ 共线（保持所在直线不变）；因特征值 ${c} > 0$ 沿同向拉伸 ${c}$ 倍（若 $\lambda < 0$ 则反向共线）。"
        ex_en = rf"$Av = {c}v$ keeps $v$'s line invariant; since ${c} > 0$ it scales along the same direction by ${c}$ (negative $\lambda$ reverses direction)."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_eigvec_zero_accepted", "ul_matmul_commute_assume", "ul_eigen_zero_rank_confusion"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（几何本质）：特征向量在矩阵变换 $A$ 下仅伸缩不旋转（$Av\parallel v$）。",
            r"第2步（非零铁律）：$v = 0$ 永不是特征向量（否则任何 $\lambda$ 都成立）。",
            r"第3步（区分 $\lambda=0$）：特征值可以为 $0$（当且仅当 $A$ 奇异不可逆）。",
        ),
    )


def _ul_u07_t02_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        l1, l2, l3 = rng.choice([(1, 2, 4), (2, 3, -1), (1, -2, 5)])
        tr = l1 + l2 + l3
        det = l1 * l2 * l3
        s_zh = rf"已知三阶矩阵 $A$ 的特征值为 ${l1}, {l2}, {l3}$，利用迹与行列式双验记忆锚点，可得 $\mathrm{{tr}}(A)$ 与 $\det(A)$ 分别是："
        s_en = rf"A $3\times 3$ matrix $A$ has eigenvalues ${l1}, {l2}, {l3}$. Use trace and determinant invariants to find $\mathrm{{tr}}(A)$ and $\det(A)$:"
        c_zh = rf"$\mathrm{{tr}}(A) = {tr},\; \det(A) = {det}$"
        c_en = rf"$\mathrm{{tr}}(A) = {tr},\; \det(A) = {det}$"
        d_zh = [
            rf"$\mathrm{{tr}}(A) = {det},\; \det(A) = {tr}$",
            rf"$\mathrm{{tr}}(A) = {tr + 1},\; \det(A) = {det}$",
            rf"$\mathrm{{tr}}(A) = {tr},\; \det(A) = {-det}$",
        ]
        d_en = [
            rf"$\mathrm{{tr}}(A) = {det},\; \det(A) = {tr}$",
            rf"$\mathrm{{tr}}(A) = {tr + 1},\; \det(A) = {det}$",
            rf"$\mathrm{{tr}}(A) = {tr},\; \det(A) = {-det}$",
        ]
        ex_zh = rf"矩阵迹 $\mathrm{{tr}}(A) = \sum \lambda_i = {l1}+({l2})+({l3}) = {tr}$，行列式 $\det(A) = \prod \lambda_i = {det}$。"
        ex_en = rf"$\mathrm{{tr}}(A) = \sum \lambda_i = {tr}$ and $\det(A) = \prod \lambda_i = {det}$."
    else:
        a, b = rng.choice([(2, 5), (3, 4), (1, 7)])
        l3 = 9 - a - b
        s_zh = rf"已知三阶矩阵 $A$ 的主对角元为 $1, 3, 5$（$\mathrm{{tr}}(A) = 9$），若已算出两个特征值为 ${a}$ 和 ${b}$，利用迹双验无需再展行列式即可秒求第三个特征值为："
        s_en = rf"A $3\times 3$ matrix $A$ has diagonal entries $1, 3, 5$ ($\mathrm{{tr}}(A)=9$) and two eigenvalues ${a}, {b}$. Find the third eigenvalue:"
        c_zh = rf"${l3}$"
        c_en = rf"${l3}$"
        d_zh = [rf"${9 + a + b}$", rf"${-l3}$", rf"${a + b}$"]
        d_en = [rf"${9 + a + b}$", rf"${-l3}$", rf"${a + b}$"]
        ex_zh = rf"由特征值之和等于主对角线之和（迹）$\lambda_1 + \lambda_2 + \lambda_3 = \mathrm{{tr}}(A) = 9$，得 $\lambda_3 = 9 - {a} - {b} = {l3}$。"
        ex_en = rf"Since $\sum \lambda_i = \mathrm{{tr}}(A) = 9$, $\lambda_3 = 9 - {a} - {b} = {l3}$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_eigen_char_sign", "ul_det_cofactor_sign", "ul_char_poly_det_expand_err"),
        explanation_zh=ex_zh, explanation_en=ex_en,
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
        ex_zh = rf"$|\lambda E - A| = (\lambda - {d})^2 - 1 = (\lambda - {l1})(\lambda - {l2}) = 0$，得 ${l1}, {l2}$，且 ${l1}+{l2}={2*d}=\mathrm{{tr}}(A)$。"
        ex_en = rf"$(\lambda - {d})^2 - 1 = (\lambda - {l1})(\lambda - {l2}) = 0$, verified by trace ${2*d}$ and det ${l1*l2}$."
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
        ex_zh = rf"按第 $1$ 行展开特征行列式得 $(\lambda - {c})\left[(\lambda-1)^2 - 4\right] = (\lambda - {c})(\lambda-3)(\lambda+1) = 0$。"
        ex_en = rf"Expanding along row $1$ factors into $(\lambda - {c})(\lambda - 3)(\lambda + 1) = 0$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_char_poly_det_expand_err", "ul_eigen_char_sign", "ul_det_cofactor_sign"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（列特征行列式）：注意主对角元符号 $\lambda - a_{ii}$ 与非对角元 $-a_{ij}$。",
            r"第2步（行/列消元分解）：优先凑行和相等或按零元多行展开直接提公因式。",
            r"第3步（迹/行列式双验）：核对 $\sum \lambda_i = \mathrm{tr}(A)$ 且 $\prod \lambda_i = \det(A)$。",
        ),
    )


def _ul_u07_t03_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 4])
        s_zh = rf"已知矩阵 $A = \begin{{pmatrix}} 1 & {a} \\ 0 & 2 \end{{pmatrix}}$ 的特征值 $\lambda = 2$，解齐次方程 $(2E - A)x = 0$ 求属于 $\lambda = 2$ 的全部特征向量："
        s_en = rf"For $A = \begin{{pmatrix}} 1 & {a} \\ 0 & 2 \end{{pmatrix}}$, solve $(2E - A)x = 0$ to find all eigenvectors for $\lambda = 2$:"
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
        s_zh = rf"设特征值 $\lambda_0$ 对应的齐次方程 $(\lambda_0 E - A)x = 0$ 经行最简形化为 $x_1 + {b}x_2 - x_3 = 0$（$x_2, x_3$ 自由），则属于 $\lambda_0$ 的全部特征向量表示为："
        s_en = rf"If $(\lambda_0 E - A)x = 0$ reduces to $x_1 + {b}x_2 - x_3 = 0$, describe all eigenvectors for $\lambda_0$:"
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
        ex_zh = rf"主变量移项反号 $x_1 = -{b}x_2 + x_3$，取自由变量单位阵得两基础解；线性组合需排除 $k_1=k_2=0$（零向量非特征向量）。"
        ex_en = r"Flipping signs yields $x_1 = -bx_2 + x_3$; all nonzero linear combinations ($k_1, k_2$ not both zero) are eigenvectors."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_eigvec_zero_accepted", "ul_pivot_var_sign_flip_miss", "ul_free_var_unit_basis_err"),
        explanation_zh=ex_zh, explanation_en=ex_en,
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
        s_en = rf"Let $\xi_1$ be an eigenvector for $\lambda_1={l1}$ and $\xi_2$ for $\lambda_2={l2} \neq \lambda_1$. What about $\xi_1 + \xi_2$?"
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
        s_en = rf"If $\eta_1, \eta_2$ are both eigenvectors of $A$ for the same eigenvalue $\lambda = {c}$, classify $v = 2\eta_1 - 3\eta_2$:"
        c_zh = rf"依然是 $A$ 属于特征值 $\lambda = {c}$ 的特征向量"
        c_en = rf"Still an eigenvector of $A$ for $\lambda = {c}$"
        d_zh = [
            rf"变为属于特征值 $(2-3)\cdot {c} = -{c}$ 的特征向量",
            r"只有和 $\eta_1+\eta_2$ 是特征向量，差向量不再是特征向量",
            r"同特征值的两个特征向量之和绝不是特征向量",
        ]
        d_en = [
            rf"Becomes an eigenvector for $-{c}$",
            r"Only sums are eigenvectors, differences are not",
            r"Combinations of same-eigenvalue eigenvectors fail to be eigenvectors",
        ]
        ex_zh = rf"$A(2\eta_1-3\eta_2) = 2A\eta_1 - 3A\eta_2 = 2({c}\eta_1) - 3({c}\eta_2) = {c}(2\eta_1-3\eta_2)$ 且 $v\neq 0$，仍属 $\lambda={c}$。"
        ex_en = rf"By linearity, $A(2\eta_1-3\eta_2) = {c}(2\eta_1-3\eta_2)$ and $v\neq 0$, so it remains in the eigenspace for ${c}$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_eigvec_sum_diff_eigval", "ul_eigvec_zero_accepted", "ul_eigval_sum_mat_add_trap"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（区分同异特征值）：先看两特征向量是否对应同一个 $\lambda$。",
            r"第2步（同根封闭）：同特征值非零线性组合仍为该 $\lambda$ 的特征向量。",
            r"第3步（异根互斥）：不同特征值的特征向量线性无关，非零和绝非特征向量。",
        ),
    )


def _ul_u07_t05_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        k = rng.choice([2, 3, 5])
        s_zh = rf"考察对角矩阵 $A = \begin{{pmatrix}} {k} & 0 \\ 0 & {k} \end{{pmatrix}}$ 与若尔当块 $B = \begin{{pmatrix}} {k} & 1 \\ 0 & {k} \end{{pmatrix}}$：两者拥有完全相同的特征值（重根 ${k}, {k}$）、相同的迹与行列式，它们是否相似？"
        s_en = rf"Matrices $A = \begin{{pmatrix}} {k} & 0 \\ 0 & {k} \end{{pmatrix}}$ and $B = \begin{{pmatrix}} {k} & 1 \\ 0 & {k} \end{{pmatrix}}$ share identical eigenvalues, trace, and determinant. Are they similar?"
        c_zh = rf"不相似，因 $r({k}E - A) = 0 \neq r({k}E - B) = 1$"
        c_en = rf"Not similar, since $\mathrm{{rank}}({k}E-A) = 0 \neq \mathrm{{rank}}({k}E-B) = 1$"
        d_zh = [
            r"相似，因为特征多项式、迹和行列式全部相等",
            r"相似，因为两者均为上三角矩阵且主对角元相同",
            r"只有当 $k = 0$ 时两者才不相似",
        ]
        d_en = [
            r"Similar because characteristic polynomials, traces, and determinants match",
            r"Similar because both are upper triangular with equal diagonal entries",
            r"They fail to be similar only when $k = 0$",
        ]
        ex_zh = rf"特征值相同仅仅是矩阵相似的必要条件而非充分条件；这里 $P^{{-1}}({k}E)P = {k}E \neq B$，本质是 $r(\lambda E-A)\neq r(\lambda E-B)$。"
        ex_en = rf"Equal eigenvalues are necessary but not sufficient for similarity; $P^{{-1}}({k}E)P = {k}E \neq B$."
    else:
        c = rng.choice([1, 2, 4])
        s_zh = rf"已知 $3$ 阶方阵 $A$ 与 $B$ 具有相同的特征值（含重根 $\lambda = {c}$ 的代数重数为 $2$），欲严密判断 $A \sim B$ 是否成立，最关键的补充核查是："
        s_en = rf"If $3\times 3$ matrices $A$ and $B$ have the same eigenvalues (with $\lambda = {c}$ of algebraic multiplicity $2$), what must be checked for similarity?"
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
        ex_zh = r"相似矩阵对任意 $\lambda$ 均保持 $r(\lambda E-A)=r(\lambda E-B)$；在 $3$ 阶以内，特征多项式相同外加各特征值几何重数相等即可判定相似。"
        ex_en = r"Similarity preserves $\mathrm{rank}(\lambda E - A)$ for every $\lambda$, not just $\lambda=0$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_sim_mat_order_inv", "ul_rank_minor_partial_check", "ul_equiv_implies_sim_converse"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（排必要误区）：特征值、迹、行列式、秩全同仍未必相似（仅必要）。",
            r"第2步（查特征阵秩）：对比重特征值处 $r(\lambda E - A)$ 与 $r(\lambda E - B)$。",
            r"第3步（反例检验）：数量矩阵 $kE$ 只与自身相似，绝不与非对角若尔当块相似。",
        ),
    )


def _ul_u07_t06_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        l1, l2 = rng.choice([(1, 3), (2, 5), (-1, 4)])
        s_zh = rf"设 $2$ 阶矩阵 $A$ 的特征值 $\lambda_1={l1}, \lambda_2={l2}$ 对应特征向量分别为 $\xi_1, \xi_2$。若取对角阵 $\Lambda = \mathrm{{diag}}({l2}, {l1})$，则构造相似变换矩阵 $P$ 使 $P^{{-1}} A P = \Lambda$ 时，$P$ 的列排列必须为："
        s_en = rf"Matrix $A$ has eigenvectors $\xi_1$ for $\lambda_1={l1}$ and $\xi_2$ for $\lambda_2={l2}$. If $\Lambda = \mathrm{{diag}}({l2}, {l1})$, how must columns of $P$ be ordered so $P^{{-1}}AP = \Lambda$?"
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
        ex_zh = rf"由 $AP = P\Lambda$ 展开第 $1$ 列得 $A p_1 = {l2} p_1$，第 $2$ 列得 $A p_2 = {l1} p_2$，故必须 $P=(\xi_2,\xi_1)$。"
        ex_en = rf"$AP = P\Lambda$ requires $A(\text{{col }}1) = {l2}(\text{{col }}1)$ and $A(\text{{col }}2) = {l1}(\text{{col }}2)$, forcing $P = (\xi_2, \xi_1)$."
    else:
        a, b = rng.choice([(2, 7), (3, 8), (-2, 5)])
        s_zh = rf"设可逆矩阵 $P = (\alpha_1, \alpha_2)$ 满足 $P^{{-1}} A P = \begin{{pmatrix}} {a} & 0 \\ 0 & {b} \end{{pmatrix}}$，则矩阵乘法方程 $A\alpha_1$ 与 $A\alpha_2$ 分别为："
        s_en = rf"If invertible $P = (\alpha_1, \alpha_2)$ satisfies $P^{{-1}} A P = \mathrm{{diag}}({a}, {b})$, determine $A\alpha_1$ and $A\alpha_2$:"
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
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_eigvec_col_lambda_misalign", "ul_mat_eq_side_swap", "ul_mat_power_diag_order"),
        explanation_zh=ex_zh, explanation_en=ex_en,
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
            r"能；因为 $A$ 是上三角矩阵且所有特征值均非零",
            rf"能；因为重特征值 $\lambda={lam}$ 的几何重数为 $2$",
            r"不能；只因为 $A$ 有两个重特征值，凡有重根必不可相似对角化",
        ]
        d_en = [
            r"Yes, because $A$ is upper triangular with nonzero eigenvalues",
            rf"Yes, because $\lambda={lam}$ has geometric multiplicity $2$",
            r"No, because repeated eigenvalues never diagonalize",
        ]
        ex_zh = rf"${lam}E - A = \begin{{pmatrix}} 0 & -1 & 0 \\ 0 & 0 & 0 \\ 0 & 0 & -1 \end{{pmatrix}}$ 秩为 $2$，故几何重数 $n - r = 1 < m_a = 2$，不可对角化。"
        ex_en = rf"$\mathrm{{rank}}({lam}E - A) = 2$, leaving nullity $3 - 2 = 1 < 2$, so $A$ lacks $3$ independent eigenvectors."
    else:
        lam = rng.choice([2, 5, 6])
        s_zh = rf"已知 $3$ 阶矩阵 $B$ 拥有特征值 $\lambda = {lam}$（代数重数 $m_a=2$）和 $\lambda = 1$（单根），经计算得 $r({lam}E - B) = 1$，则 $B$ 能否相似对角化？"
        s_en = rf"A $3\times 3$ matrix $B$ has $\lambda={lam}$ ($m_a=2$) and $\lambda=1$ ($m_a=1$), with $\mathrm{{rank}}({lam}E - B) = 1$. Is $B$ diagonalizable?"
        c_zh = r"能相似对角化"
        c_en = rf"Yes, diagonalizable because $n - \mathrm{{rank}}({lam}E - B) = 3 - 1 = 2 = m_a$"
        d_zh = [
            rf"不能；因为 $r({lam}E - B) = 1 < 2$",
            rf"不能；因为矩阵存在二重特征值 ${lam}$",
            r"无法确定，还需核查单特征值 $\lambda = 1$ 的代数重数",
        ]
        d_en = [
            rf"No, because $\mathrm{{rank}}({lam}E - B) = 1 < 2$",
            r"No, because repeated eigenvalues prevent diagonalization",
            r"Undetermined without checking $m_a$ of $\lambda = 1$",
        ]
        ex_zh = r"几何重数是零度 $n - r(\lambda E-B) = 3 - 1 = 2$，恰好等于代数重数 $m_a=2$，单根自动满足 $m_g=1$，故 $B$ 可相似对角化。"
        ex_en = rf"Geometric multiplicity is $3 - \mathrm{{rank}}({lam}E-B) = 2 = m_a$, plus $m_g=1$ for the simple root, giving $3$ independent eigenvectors."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_diag_geom_mult_miss", "ul_rank_nullity_miss", "ul_sim_mat_order_inv"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（找重特征值）：单根必有 $m_g = m_a = 1$，只需检验重根。",
            r"第2步（算秩定重数）：$n - r(\lambda E - A) = m_a(\lambda)$ 是可对角化充要条件。",
            r"第3步（排零度误区）：记住几何重数是 $n - r$ 而非矩阵的秩 $r$ 本身。",
        ),
    )


def _ul_u07_t08_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        k = rng.choice([2, 3, 4])
        s_zh = rf"设含参 $3$ 阶方阵 $A = \begin{{pmatrix}} {k} & 1 & a \\ 0 & {k} & 0 \\ 0 & 0 & 1 \end{{pmatrix}}$，若 $A$ 可相似对角化，却发现在重特征值 $\lambda={k}$ 处第 $(1,2)$ 元固定为 $1$，参数 $a$ 取何值才能使 $A$ 可对角化？"
        s_en = rf"For $A = \begin{{pmatrix}} {k} & 1 & a \\ 0 & {k} & 0 \\ 0 & 0 & 1 \end{{pmatrix}}$ ($k={k} \neq 1$), for which $a$ is $A$ diagonalizable?"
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
        ex_zh = rf"${k}E - A = \begin{{pmatrix}} 0 & -1 & -a \\ 0 & 0 & 0 \\ 0 & 0 & {k}-1 \end{{pmatrix}}$ 中第 $1$ 行第 $2$ 列 $-1$ 与第 $3$ 行第 $3$ 列 ${k}-1\neq 0$ 线性无关，秩恒为 $2$，$m_g=1<2$。"
        ex_en = rf"Columns $2$ and $3$ of ${k}E-A$ have pivots $-1$ and ${k}-1 \neq 0$, so rank is $2$ regardless of $a$."
    else:
        c = rng.choice([2, 4, 5])
        s_zh = rf"设 $3$ 阶矩阵 $A = \begin{{pmatrix}} {c} & a & b \\ 0 & {c} & 0 \\ 0 & 0 & 1 \end{{pmatrix}}$（${c} \neq 1$），按重根秩条件 $r({c}E - A) = 3 - 2 = 1$ 求使其可相似对角化的参数条件："
        s_en = rf"For $A = \begin{{pmatrix}} {c} & a & b \\ 0 & {c} & 0 \\ 0 & 0 & 1 \end{{pmatrix}}$, find parameter condition on $(a, b)$ so $A$ is diagonalizable:"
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
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_diag_geom_mult_miss", "ul_param_row_div_zero_branch", "ul_rank_nullity_miss"),
        explanation_zh=ex_zh, explanation_en=ex_en,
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
        s_zh = rf"构造一个 $3$ 阶非对称矩阵，使特征值 $\lambda = {c}$ 的代数重数为 $3$、但几何重数恰好等于 $2$（即不可对角化且非单块），最标准的矩阵反例是："
        s_en = rf"Construct a $3\times 3$ matrix with $\lambda={c}$ having algebraic multiplicity $3$ and geometric multiplicity $2$:"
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
        ex_zh = rf"要使 $\lambda={c}$ 三重根几何重数为 $2$，需 $r({c}E-A)=3-2=1$，只需在次对角线上恰留 $1$ 个非零元 $1$ 即可。"
        ex_en = rf"Geometric multiplicity $2$ requires $\mathrm{{rank}}({c}E-A)=3-2=1$, achieved by a single superdiagonal $1$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_diag_geom_mult_miss", "ul_sim_mat_order_inv", "ul_rank_nullity_miss"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（定对角特征值）：将指定特征值放在上三角矩阵主对角线上。",
            r"第2步（控几何重数）：由 $m_g = n - r(\lambda E - A)$ 反推所需秩 $r$。",
            r"第3步（置次对角 $1$）：在相同特征值块次对角线放 $r$ 个独立非零元 $1$。",
        ),
    )


def _ul_u07_t09_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        n = rng.choice([3, 4, 5])
        s_zh = rf"根据 ${n}$ 阶实对称矩阵（$A^T = A$）谱定理，下列关于其特征值与正交对角化性质的叙述完全正确的是："
        s_en = rf"According to the Spectral Theorem for an ${n}\times {n}$ real symmetric matrix $A$ ($A^T = A$), which four properties hold?"
        c_zh = r"①特征值全为实数；②异特征值特征向量正交；③必存在正交阵 $Q$ 使 $Q^TAQ=\Lambda$；④重根处 $m_g = m_a$"
        c_en = r"(1) Real eigenvalues; (2) distinct eigenspaces orthogonal; (3) orthogonally diagonalizable; (4) $m_g = m_a$"
        d_zh = [
            r"特征值可能出现共轭复根，需复正交矩阵方能对角化",
            r"只有特征值互异的实对称矩阵才一定能正交相似对角化",
            r"不同特征值对应的特征向量线性无关但未必互相正交",
        ]
        d_en = [
            r"Complex conjugate eigenvalues may occur for real symmetric matrices",
            r"Orthogonal diagonalization fails if an eigenvalue repeats",
            r"Eigenvectors from distinct eigenvalues need not be orthogonal",
        ]
        ex_zh = r"实对称矩阵谱定理四柱：全实根、异根必正交、重根必满几何重数（$m_g=m_a$）、必存在正交阵 $Q$ 使 $Q^{-1}AQ = Q^TAQ = \Lambda$。"
        ex_en = r"The Spectral Theorem guarantees real eigenvalues, orthogonal distinct eigenspaces, $m_g=m_a$, and an orthonormal eigenbasis."
    else:
        c = rng.choice([2, 3, 6])
        s_zh = rf"若 ${c}\times {c}$ 实方阵 $A$ 满足正交相似于实对角阵（存在正交阵 $Q$ 使 $Q^T A Q = \Lambda$），则关于原矩阵 $A$ 的必然结论是："
        s_en = rf"If a ${c}\times {c}$ real matrix $A$ satisfies $Q^T A Q = \Lambda$ for an orthogonal $Q$ and real diagonal $\Lambda$, what follows for $A$?"
        c_zh = r"$A$ 必定是实对称矩阵"
        c_en = r"$A$ must be real symmetric ($A = Q\Lambda Q^T \implies A^T = A$)"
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
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_symm_orthog_eigvec", "ul_orthog_sim_symmetric_only", "ul_diag_geom_mult_miss"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（牢记四柱）：实对称矩阵 $\implies$ 全实特征值 + 异根正交 + $m_g=m_a$ + 正交对角化。",
            r"第2步（正交逆对称）：$Q^TAQ=\Lambda \iff A = Q\Lambda Q^T$ 必为实对称阵。",
            r"第3步（排除错觉）：普通非对称阵即便可对角化，通常也不能正交对角化。",
        ),
    )


def _ul_u07_t09_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        k = rng.choice([2, 3, 5])
        s_zh = rf"设实对称阵 $A$ 有二重特征值 $\lambda = {k}$，解得其二维特征子空间的一组基础解系 $\xi_1 = (1, 1, 0)^T,\; \xi_2 = (1, 0, 1)^T$。直接把 $\xi_1, \xi_2$ 单位化拼入正交矩阵 $Q$ 会发生什么错误？"
        s_en = rf"For a double eigenvalue $\lambda={k}$ of symmetric $A$, basis vectors $\xi_1=(1,1,0)^T$ and $\xi_2=(1,0,1)^T$ are found. What breaks if you normalize them directly into $Q$?"
        c_zh = r"错误！$\xi_1 \cdot \xi_2 = 1 \neq 0$，同重特征值子空间内部基向量未必天然正交，必须先做施密特正交化再单位化"
        c_en = r"Fails! $\xi_1\cdot \xi_2 = 1 \neq 0$; eigenvectors within a repeated eigenspace need Gram-Schmidt orthogonalization first"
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
        ex_zh = r"谱定理只保证「不同特征值」的特征向量天然正交；「同一重特征值」的特征子空间解出基础解系往往非正交（$\xi_1\cdot\xi_2=1$），必须手工施密特。"
        ex_en = r"Distinct eigenspaces are automatically orthogonal, whereas an arbitrary basis of a repeated eigenspace is generally non-orthogonal."
    else:
        c = rng.choice([2, 3, 4])
        s_zh = rf"针对上述二重特征值 $\lambda = {c}$ 的同一特征子空间基 $\xi_1=(1,1,0)^T,\; \xi_2=(1,0,1)^T$，取 $\beta_1=\xi_1$ 做施密特正交化得与 $\beta_1$ 正交的 $\beta_2$ 为："
        s_en = rf"Orthogonalizing $\xi_1=(1,1,0)^T, \xi_2=(1,0,1)^T$ from the $\lambda={c}$ eigenspace with $\beta_1=\xi_1$, find $\beta_2$:"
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
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_symm_orthog_eigvec", "ul_gram_schmidt_proj_err", "ul_orthog_vec_norm_not_unit"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（警觉重根内积）：相同特征值的两基向量内积常非零。",
            r"第2步（只对重根施密特）：同特征值空间内执行 $\beta_2 = \xi_2 - \frac{(\xi_2,\beta_1)}{(\beta_1,\beta_1)}\beta_1$。",
            r"第3步（全体单位化）：异根天然与 $\beta_1,\beta_2$ 正交，全部单位化构成 $Q$。",
        ),
    )


def _ul_u07_t10_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 4])
        s_zh = rf"将含二重根的三阶实对称阵 $A = \begin{{pmatrix}} {a} & 0 & 0 \\ 0 & {a} & 0 \\ 0 & 0 & {a+3} \end{{pmatrix}}$ 或其正交相似阵正交对角化得 $Q^T A Q = \Lambda$，完整流程末尾必须核验的两项正交性是："
        s_en = rf"When orthogonally diagonalizing a $3\times 3$ symmetric matrix with repeated $\lambda={a}$ and $\lambda={a+3}$ to $Q^T A Q = \Lambda$, what must the final check confirm?"
        c_zh = r"重根子空间内已完成施密特正交化，且 $Q$ 的 $3$ 列全部单位化并对齐 $\Lambda$"
        c_en = r"Repeated eigenspace is Gram-Schmidt orthogonalized, all $3$ columns of $Q$ are unit length ($Q^TQ=I$), and aligned with $\Lambda$"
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
        ex_zh = r"实对称阵正交对角化不仅要求 $Q$ 可逆，必须重根施密特 + 全体单位化使 $Q^TQ=I$，从而 $Q^{-1}=Q^T$。"
        ex_en = r"Orthogonal diagonalization requires both Gram-Schmidt on repeated eigenspaces and unit normalization of all columns so $Q^TQ=I$."
    else:
        lam1, lam2 = rng.choice([(1, 4), (2, 5), (3, 6)])
        s_zh = rf"已知 $3$ 阶实对称阵 $A$ 特征值为 ${lam1}, {lam1}, {lam2}$，单根 ${lam2}$ 对应特征向量 $(1, 1, 1)^T$，且正交阵 $Q = (q_1, q_2, q_3)$ 满足 $Q^T A Q = \mathrm{{diag}}({lam1}, {lam1}, {lam2})$，则第三列单位特征向量 $q_3$ 为："
        s_en = rf"Real symmetric $A$ has eigenvalues ${lam1}, {lam1}, {lam2}$ with eigenvector $(1,1,1)^T$ for ${lam2}$. Find unit col $q_3$ in $Q^TAQ=\mathrm{{diag}}({lam1},{lam1},{lam2})$:"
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
        ex_zh = rf"第 $3$ 个特征值为 ${lam2}$，对应向量 $(1,1,1)^T$ 范数 $\sqrt{{3}}$，单位化得 $q_3 = \frac{{1}}{{\sqrt{{3}}}}(1,1,1)^T$。"
        ex_en = rf"Third eigenvalue is ${lam2}$ with eigenvector $(1,1,1)^T$ of norm $\sqrt{{3}}$, yielding $q_3 = \frac{{1}}{{\sqrt{{3}}}}(1,1,1)^T$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_symm_orthog_eigvec", "ul_gram_schmidt_proj_err", "ul_orthog_vec_norm_not_unit"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（求特征根）：分解 $|\lambda E - A|=0$ 得全部实特征值（含二重根）。",
            r"第2步（重根施密特）：二重根子空间解出两基向量后做施密特正交化。",
            r"第3步（单位化对齐）：全部 $3$ 个正交向量除以自身范数按 $\Lambda$ 顺序排成 $Q$。",
        ),
    )


def _ul_u07_t11_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        lam = rng.choice([2, 3, 4])
        s_zh = rf"设 $3$ 阶可逆矩阵 $A$ 满足 $\det(A) = 6$ 且有一个特征值 $\lambda = {lam}$（对应特征向量 $v$），则矩阵 $A^{{-1}}$、伴随矩阵 $A^*$ 与矩阵多项式 $A^2 + 2A$ 对应于向量 $v$ 的特征值分别为："
        s_en = rf"If $3\times 3$ invertible $A$ has $\det(A)=6$ and eigenvalue $\lambda={lam}$ (eigenvector $v$), find the corresponding eigenvalues of $A^{{-1}}$, $A^*$, and $A^2+2A$:"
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
        s_zh = rf"已知 $3$ 阶方阵 $A$ 的特征值为 ${l1}, {l2}, {l3}$，求抽象矩阵多项式 $B = A^2 - A + 2E$ 及其转置 $A^T$ 的特征值性质："
        s_en = rf"If $3\times 3$ matrix $A$ has eigenvalues ${l1}, {l2}, {l3}$, determine the eigenvalues of $B = A^2 - A + 2E$ and $A^T$:"
        b1, b2, b3 = l1 * l1 - l1 + 2, l2 * l2 - l2 + 2, l3 * l3 - l3 + 2
        c_zh = rf"$B$ 特征值为 ${b1}, {b2}, {b3}$；$A^T$ 与 $A$ 特征值完全相同"
        c_en = rf"$B$ has eigenvalues ${b1}, {b2}, {b3}$; $A^T$ shares the exact same eigenvalues as $A$"
        d_zh = [
            rf"$B$ 特征值为 ${l1*l1 - l1}, {l2*l2 - l2}, {l3*l3 - l3}$",
            r"$A^T$ 与 $A$ 不仅特征值相同，连特征向量也必然完全相同",
            rf"$B$ 特征值为 ${b1}, {b2}, {b3}$；$A^T$ 特征值为倒数 $1/{l1}, 1/{l2}, 1/{l3}$",
        ]
        d_en = [
            rf"$B$ has eigenvalues ${l1*l1-l1}, {l2*l2-l2}, {l3*l3-l3}$",
            r"$A^T$ shares identical eigenvectors with $A$",
            rf"$A^T$ has reciprocal eigenvalues $1/{l1}, 1/{l2}, 1/{l3}$",
        ]
        ex_zh = r"$f(A)v = f(\lambda)v$（注意常数项 $2E \to +2$）；$|\lambda E - A^T| = |(\lambda E - A)^T| = |\lambda E - A|$ 故特征值相同但特征向量一般改变。"
        ex_en = r"$f(A)$ transforms $\lambda \mapsto f(\lambda)$ (including $+2E \mapsto +2$); $A^T$ preserves eigenvalues via identical characteristic polynomial."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_abstract_eigval_adj_inv_mix", "ul_eigen_char_sign", "ul_mat_poly_identity_drop"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（保特征向量）：$A^k, A^{-1}, A^*, f(A)$ 与 $A$ 拥有相同的特征向量。",
            r"第2步（特征值映射）：$\lambda \mapsto 1/\lambda,\; |A|/\lambda,\; f(\lambda)$（常数阵 $cE$ 映射为 $c$）。",
            r"第3步（辨析转置 $A^T$）：$A^T$ 特征值与 $A$ 相同，但特征向量通常不同。",
        ),
    )


def _ul_u07_t12_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        k = rng.choice([5, 10, 20])
        s_zh = rf"已知可逆矩阵 $P$ 满足 $AP = P\Lambda$（即 $P^{{-1}} A P = \Lambda$），据此利用对角化快速计算矩阵高次幂 $A^{{{k}}}$ 的严格左右顺序公式是："
        s_en = rf"Given invertible $P$ with $AP = P\Lambda$ ($P^{{-1}}AP = \Lambda$), write the exact formula for $A^{{{k}}}$:"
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
        s_zh = rf"若 $P$ 可逆且 $P^{{-1}} A P = \Lambda = \mathrm{{diag}}(1, 2)$，计算 $A^{{{m}}} = P \Lambda^{{{m}}} P^{{-1}}$ 后再验算左右顺序关系式 $A^{{{m}}} P$ 应等于："
        s_en = rf"If $P^{{-1}} A P = \Lambda = \mathrm{{diag}}(1, 2)$, compute $A^{{{m}}} P$ via $A^{{{m}}} = P \Lambda^{{{m}}} P^{{-1}}$:"
        c_zh = rf"$P\,\mathrm{{diag}}(1, {2**m})$"
        c_en = rf"$P\,\mathrm{{diag}}(1, {2**m})$"
        d_zh = [
            rf"$P^{{-1}}\,\mathrm{{diag}}(1, {2**m})$",
            rf"$\mathrm{{diag}}(1, {2**m})\, P$",
            rf"$P\,\mathrm{{diag}}(1, {2*m})$",
        ]
        d_en = [
            rf"$P^{{-1}}\,\mathrm{{diag}}(1, {2**m})$",
            rf"$\mathrm{{diag}}(1, {2**m})\, P$",
            rf"$P\,\mathrm{{diag}}(1, {2*m})$",
        ]
        ex_zh = rf"由 $A^{{{m}}} = P\Lambda^{{{m}}}P^{{-1}}$ 右乘 $P$ 直接得 $A^{{{m}}}P = P\Lambda^{{{m}}} = P\,\mathrm{{diag}}(1, {2**m})$。"
        ex_en = rf"$A^{{{m}}} P = (P\Lambda^{{{m}}} P^{{-1}}) P = P\Lambda^{{{m}}} = P\,\mathrm{{diag}}(1, {2**m})$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_mat_power_diag_order", "ul_inv_trans_order_keep", "ul_mat_eq_side_swap"),
        explanation_zh=ex_zh, explanation_en=ex_en,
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
        s_zh = rf"逆向反求原矩阵：已知 $2$ 阶实对称矩阵 $A$ 的特征值为 $\lambda_1 = {a},\; \lambda_2 = 0$，对应正交特征基为 $q_1 = \frac{{1}}{{\sqrt{{2}}}}(1, 1)^T,\; q_2 = \frac{{1}}{{\sqrt{{2}}}}(1, -1)^T$，则还原出的矩阵 $A = Q\Lambda Q^T$ 为："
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
        s_zh = rf"已知 $3$ 阶实对称矩阵 $A$ 属于特征值 ${b}$ 的特征向量为 $(1, 0, 1)^T$，另有二重特征值 $0$（迹为 ${b}$），则由谱分解逆向反求出的 $A$ 为："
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
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_mat_power_diag_order", "ul_eigvec_col_lambda_misalign", "ul_symm_orthog_eigvec"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（列出还原式）：由 $P^{-1}AP=\Lambda$ 反向得 $A = P\Lambda P^{-1}$（实对称阵为 $Q\Lambda Q^T$）。",
            r"第2步（严格列对齐）：$P$ 或 $Q$ 中列向量顺序须与 $\Lambda$ 对角元一一对齐。",
            r"第3步（快速代验）：算出的 $A$ 必须满足 $Av_i = \lambda_i v_i$ 与对称性。",
        ),
    )


def _ul_u08_t01_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a, b = rng.choice([(4, -6), (6, -4), (8, 2)])
        s_zh = rf"求三元二次型 $f(x_1, x_2, x_3) = x_1^2 + 2x_2^2 + 3x_3^2 + {a}x_1 x_2 + ({b})x_2 x_3$ 对应的实对称矩阵 $A$ 的非对角元 $a_{{12}}$、$a_{{23}}$ 与 $a_{{13}}$："
        s_en = rf"Find entries $a_{{12}}$ and $a_{{23}}$ of the symmetric matrix $A$ for $f(x_1,x_2,x_3) = x_1^2 + 2x_2^2 + 3x_3^2 + {a}x_1 x_2 + ({b})x_2 x_3$:"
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
        ex_zh = rf"二次型对称矩阵 $A$ 中主对角元直接取平方项系数 $(1,2,3)$，非对角元均分交叉项系数：$a_{{12}}={a}/2={a//2},\; a_{{23}}={b}/2={b//2}$。"
        ex_en = rf"Diagonal entries match squared coefficients $(1,2,3)$, while off-diagonal entries halve the cross terms: $a_{{12}}={a//2}, a_{{23}}={b//2}$."
    else:
        k = rng.choice([2, 3, 5])
        s_zh = rf"已知三元二次型 $f(x_1, x_2, x_3) = (x_1 + {k}x_2)^2 + (x_2 - x_3)^2$ 对应的对称矩阵为 $A$，求 $A$ 的秩 $r(A)$（注意平方项数）："
        s_en = rf"Find the rank of the symmetric matrix $A$ for $f(x_1,x_2,x_3) = (x_1 + {k}x_2)^2 + (x_2 - x_3)^2$:"
        c_zh = r"$r(A) = 2$"
        c_en = r"$\mathrm{rank}(A) = 2$"
        d_zh = [
            r"$r(A) = 3$",
            r"$r(A) = 1$",
            r"$r(A) = 4$",
        ]
        d_en = [
            r"$\mathrm{rank}(A) = 3$",
            r"$\mathrm{rank}(A) = 1$",
            r"$\mathrm{rank}(A) = 4$",
        ]
        ex_zh = r"令 $y_1 = x_1 + kx_2,\; y_2 = x_2 - x_3,\; y_3 = x_3$ 构成可逆线性替换，化为 $y_1^2 + y_2^2$ 含 $2$ 个非零平方项，故 $r(A)=2$。"
        ex_en = r"An invertible substitution maps $f$ to $y_1^2 + y_2^2$, which has $2$ nonzero diagonal terms, so $\mathrm{rank}(A)=2$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_quad_form_offdiag_half", "ul_mat_transpose_entry_err", "ul_rank_minor_partial_check"),
        explanation_zh=ex_zh, explanation_en=ex_en,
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
        s_zh = rf"用正交变换 $x = Qy$ 将三元二次型 $f = 2x_1^2 + 2x_2^2 + {a}x_3^2 + 2x_1 x_2$ 化为标准形，所得标准形为："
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
        ex_zh = rf"二次型矩阵特征值为 $1, 3, {a}$，正交变换 $x=Qy$ 下标准形平方项系数精确等于特征值本身。"
        ex_en = rf"Under an orthogonal change $x=Qy$, the quadratic form diagonalizes to eigenvalues $1y_1^2 + 3y_2^2 + {a}y_3^2$."
    else:
        c = rng.choice([2, 3, 5])
        s_zh = rf"某三元二次型经正交变换 $x = Qy$ 化为标准形 $f = {c}y_1^2 + {c}y_2^2 + 7y_3^2$，则关于对应矩阵 $A$ 与正交变换 $Q$ 的判断正确的是："
        s_en = rf"If $f$ reduces under orthogonal $x=Qy$ to ${c}y_1^2 + {c}y_2^2 + 7y_3^2$, what holds for $A$ and $Q$?"
        c_zh = rf"$A$ 的特征值为 ${c}, {c}, 7$，且二重根 $\lambda = {c}$ 的两个特征向量在拼入 $Q$ 前必须施密特正交化并单位化"
        c_en = rf"$A$ has eigenvalues ${c}, {c}, 7$, and the two eigenvectors for $\lambda={c}$ must be Gram-Schmidt orthonormalized"
        d_zh = [
            r"标准形系数仅决定正负惯性指数，与 $A$ 的特征值无关",
            rf"二重根 ${c}$ 对应的两个基础解系天然正交不需施密特",
            r"只需可逆阵 $C$即可直接得出特征值系数",
        ]
        d_en = [
            r"Standard form coefficients are unrelated to eigenvalues of $A$",
            rf"Eigenvectors for repeated ${c}$ are already orthogonal without Gram-Schmidt",
            r"Any invertible $C$ preserves the eigenvalues as diagonal coefficients",
        ]
        ex_zh = rf"只有正交变换（$Q^T=Q^{{-1}}$）兼顾合同与相似，使标准形系数恰好为特征值 ${c},{c},7$；重根内部需施密特正交化与全体单位化。"
        ex_en = rf"Orthogonal $Q$ ensures $Q^TAQ = Q^{-1}AQ = \Lambda$, so diagonal coefficients equal eigenvalues ${c},{c},7$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_quad_form_offdiag_half", "ul_symm_orthog_eigvec", "ul_orthog_vec_norm_not_unit"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（写对称阵）：由二次型正确写 $A$（交叉项除 $2$）。",
            r"第2步（正交对角化）：求特征值与特征向量，重根必做施密特并全体单位化。",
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
        ex_en = r"All leading principal minors must be strictly positive: $\Delta_1=2>0$ and $\Delta_2=2k-4>0 \implies k>2$."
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
        ex_zh = rf"主对角元全正和前两阶主子式大于零都不充分！此处 $\Delta_3 = {c}(1-4) = {-3 * c} < 0$，故不正定（也不负定，实为不定）。"
        ex_en = rf"Positive diagonal entries and $\Delta_1,\Delta_2>0$ are insufficient; $\Delta_3 = {-3*c} < 0$ rules out positive definiteness."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_pos_def_sylvester_err", "ul_pos_def_diag_only_suff", "ul_det_cofactor_sign"),
        explanation_zh=ex_zh, explanation_en=ex_en,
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
        s_en = rf"For an ${n}\times {n}$ square matrix $A$, which chain of properties is strictly equivalent to $A$ being invertible?"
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
        c_zh = r"严禁套用！长方阵无行列式也无常规双边逆矩阵 $A^{-1}$，尽管 $Ax=0$ 此时有非零解"
        c_en = r"Forbidden! Non-square matrices lack determinants and two-sided inverses"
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
        ex_zh = rf"${m}\times {n}$ 长方阵 $m < n$ 时列必线性相关，$Ax=0$ 必有 $n-m$ 维非零解，绝不能套用方阵可逆链。"
        ex_en = rf"For ${m}\times {n}$ ($m<n$), nullity is at least ${n - m} > 0$ and no two-sided inverse exists."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_invertible_chain_non_square", "ul_eigen_zero_rank_confusion", "ul_zero_divisor_cancel"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（锁定方阵前提）：先核查行数是否等于列数（长方阵直接排除）。",
            r"第2步（串联等价命题）：$\det(A)\neq 0 \iff r(A)=n \iff \lambda_i\neq 0 \iff Ax=b$ 唯一解。",
            r"第3步（排除无关属性）：可逆与能否对角化、特征值是否正无关。",
        ),
    )


def _ul_u09_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 4])
        s_zh = rf"已知 $3$ 阶实对称阵 $A = \mathrm{{diag}}(1, 1, t)$ 与 $B = \mathrm{{diag}}(1, {a}, 0)$，按等价、相似与合同三大关系判定参数 $t$ 条件，正确的是："
        s_en = rf"For $3\times 3$ symmetric $A = \mathrm{{diag}}(1, 1, t)$ and $B = \mathrm{{diag}}(1, {a}, 0)$, determine parameter $t$ for equivalence, similarity, and congruence:"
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
        s_zh = rf"设 $3$ 阶实对称阵 $A$ 特征值为 $1, {c}, -1$，$B$ 特征值为 $2, 5, -3$，则 $A$ 与 $B$ 之间成立的关系组合为："
        s_en = rf"If $3\times 3$ symmetric $A$ has eigenvalues $1, {c}, -1$ and $B$ has $2, 5, -3$, which relations hold between $A$ and $B$?"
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
        ex_en = r"Same rank ($3$) gives equivalence; same positive/negative inertia $(2,1)$ gives congruence; distinct eigenvalues rule out similarity."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_sim_mat_order_inv", "ul_equiv_implies_sim_converse", "ul_quad_congruence_vs_sim"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（判等价）：同型矩阵 $A \cong B \iff r(A) = r(B)$。",
            r"第2步（判合同）：实对称阵 $A \simeq B \iff$ 正、负惯性指数 $(p,q)$ 全同。",
            r"第3步（判相似）：$A \sim B \implies$ 特征值全同（且重特征阵秩 $r(\lambda E-A)$ 同）。",
        ),
    )


def _ul_u09_t05_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if not unseen:
        a = rng.choice([2, 3, 4])
        s_zh = rf"已知 $3$ 阶实对称矩阵 $A$ 满足多项式关系 $A^2 - {a+1}A + {a}E = O$，且 $\mathrm{{tr}}(A) = {2*a + 1}$，由此串联推出 $A$ 的特征值、合同标准形与正定性为："
        s_en = rf"A $3\times 3$ symmetric matrix $A$ satisfies $A^2 - {a+1}A + {a}E = O$ with $\mathrm{{tr}}(A) = {2*a + 1}$. Deduce its eigenvalues, congruent canonical form, and definiteness:"
        c_zh = rf"特征值为 ${a}, {a}, 1$；合同标准形为 $y_1^2 + y_2^2 + y_3^2$；$A$ 为正定矩阵"
        c_en = rf"Eigenvalues ${a}, {a}, 1$; congruent canonical form $y_1^2 + y_2^2 + y_3^2$; $A$ is positive definite"
        d_zh = [
            rf"特征值必定为 ${a}, 1, 0$；合同标准形为 $y_1^2 + y_2^2$；非正定",
            rf"合同标准形应保留特征值写为 ${a}y_1^2 + {a}y_2^2 + y_3^2$",
            rf"由多项式方程可知所有特征值必等于 ${a}$ 和 $1$ 中某一个，无法确定重数与正定性",
        ]
        d_en = [
            rf"Eigenvalues must be ${a}, 1, 0$",
            rf"Congruent canonical form must be ${a}y_1^2 + {a}y_2^2 + y_3^2$",
            r"Trace does not determine multiplicities or definiteness",
        ]
        ex_zh = rf"特征值 $\lambda$ 满足 $\lambda^2 - {a+1}\lambda + {a} = 0 \implies \lambda \in \{{1, {a}\}}$；结合迹 ${2*a+1} = {a}+{a}+1$ 唯一锁定特征值为 ${a},{a},1$ 全正，故 $A$ 正定且合同标准形为三平方和。"
        ex_en = rf"Minimal polynomial roots are $1, {a}$; trace ${2*a+1}$ forces eigenvalues ${a}, {a}, 1 > 0$, so $A$ is positive definite and congruent to $I$."
    else:
        k = rng.choice([3, 4, 5])
        s_zh = rf"设 $3$ 阶实对称矩阵 $A$ 满足 $A^2 = {k}A$ 且 $r(A) = 2$，则 $A$ 的特征值及二次型 $x^T A x$ 的正负惯性指数 $(p, q)$ 分别为："
        s_en = rf"If $3\times 3$ symmetric $A$ satisfies $A^2 = {k}A$ and $\mathrm{{rank}}(A) = 2$, find its eigenvalues and inertia $(p, q)$:"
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
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_quad_congruence_vs_sim", "ul_abstract_eigval_adj_inv_mix", "ul_pos_def_sylvester_err"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（多项式定谱集）：$p(A)=O \implies p(\lambda)=0$ 锁定特征值候选。",
            r"第2步（秩与迹定重数）：结合 $r(A)$（非零特征值数）或 $\mathrm{tr}(A)$ 定精确重数。",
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
            r"是线性子空间，因为方程 $x_1 + cx_2 = 1$ 是线性的",
            r"是线性子空间，且维数为 $2$",
            r"含零元且对加法封闭，仅对负标量数乘不封闭",
        ]
        d_en = [
            r"Yes, because the equation $x_1 + cx_2 = 1$ is linear",
            r"Yes, it is a $2$-dimensional subspace",
            r"Contains $0$ and is closed under addition, failing only negative scaling",
        ]
        ex_zh = rf"线性子空间必须包含零向量 $0$；非齐次平面 $x_1 + {c}x_2 = 1$ 不过原点，不是子空间。"
        ex_en = rf"Any subspace must contain the zero vector; $0 + {c}(0) = 0 \neq 1$, so $W$ is only an affine plane."
    else:
        n = rng.choice([2, 3, 4])
        s_zh = rf"考察 $\mathbb{{R}}^{{{n}}}$ 中集合 $S = \{{x \in \mathbb{{R}}^{{{n}}} \mid x_1 x_2 = 0\}}$（坐标轴的并集），三步快检法指出它不是线性子空间的原因是："
        s_en = rf"Why does $S = \{{x \in \mathbb{{R}}^{{{n}}} \mid x_1 x_2 = 0\}}$ fail to be a linear subspace of $\mathbb{{R}}^{{{n}}}$?"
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
        ex_zh = r"两个子空间的并集一般不是子空间：$e_1=(1,0,\dots), e_2=(0,1,\dots)$ 都在 $S$ 中，但和向量 $e_1+e_2$ 的前两分量为 $1\cdot 1 \neq 0$。"
        ex_en = r"Union of subspaces fails closure under addition: $e_1, e_2 \in S$ while $e_1+e_2$ has $x_1 x_2 = 1 \neq 0$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_subspace_zero_closure", "ul_lin_space_axiom_or_union", "ul_nonhomog_sol_struct"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（查零元）：首先代入 $0$ 验证是否满足集合条件（最快排雷）。",
            r"第2步（查加法封闭）：任取 $u,v \in W$，检 $u+v \in W$（排除并集与二次等式）。",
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
        ex_zh = r"由 $T(\alpha_1, \alpha_2) = (\alpha_1, \alpha_2) A$，线性变换矩阵的第 $j$ 列恰好是第 $j$ 个基向量的象 $T(e_j)$ 的列坐标。"
        ex_en = rf"Column $j$ of the matrix of $T$ is the coordinate column vector of $T(e_j)$, giving $\begin{{pmatrix}} {k} & 0 \\ 1 & -1 \end{{pmatrix}}$."
    else:
        c = rng.choice([1, 2, 3])
        s_zh = rf"考察多项式空间 $P_3[x]$（标准基 $1, x, x^2$）上的微分线性算子 $D(f) = {c}f'(x)$，则算子 $D$ 在基 $(1, x, x^2)$ 下的矩阵为："
        s_en = rf"Find the matrix of differentiation operator $D(f) = {c}f'(x)$ on $P_3[x]$ in the basis $(1, x, x^2)$:"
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
        ex_zh = rf"$D(1)=0=(0,0,0)^T$、$D(x)={c}=({c},0,0)^T$、$D(x^2)={2*c}x=(0,{2*c},0)^T$，按列拼成上三角幂零阵。"
        ex_en = rf"$D(1)=0, D(x)={c}\cdot 1, D(x^2)={2*c}x$ placed as columns give the strictly upper-triangular matrix."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("ul_lin_map_mat_col_vs_row", "ul_basis_coord_row_col_mix", "ul_poly_space_dim_deg_off1"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（逐基作用）：依次计算 $T(\alpha_1), T(\alpha_2), \dots, T(\alpha_n)$。",
            r"第2步（基下展开）：写出每个像在该基下的列坐标向量。",
            r"第3步（按列排阵）：第 $j$ 个列坐标作为变换矩阵第 $j$ 列（严禁按行横排）。",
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
