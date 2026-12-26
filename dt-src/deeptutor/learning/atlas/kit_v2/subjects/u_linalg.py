"""University Linear Algebra Kit v2 interactive template builders (8 templates)."""

from __future__ import annotations

from collections.abc import Callable
import json
from typing import Any

from ..shell import (
    _JS_SEG_HELPER,
    _defs_4layer,
    _defs_4layer_extra,
    _doc,
    _js_str,
    _safe_float,
    _safe_int,
    _safe_str,
    _seg_group,
    _seg_group_extra,
    _slider,
)


def _interactive(draw: str) -> str:
    """Bind the actual initial controls, including KC-specific defaults."""
    return (
        r"""(function(){
const el = id => document.getElementById(id);
const text = (id, value) => { el(id).textContent = value; };
const set = (id, attrs) => {
  for(const [k,v] of Object.entries(attrs)) el(id).setAttribute(k,v);
};
const numeric = id => Number(el(id).value);
const fmt = (v,n=2) => (Math.abs(v)*Math.pow(10,n)<.5 ? 0 : v).toFixed(n);
const sliders = Array.from(document.querySelectorAll('.ctrl-bar input'));
const group = document.querySelector('.lk-seg');
const initial = group.querySelector('button[aria-pressed="true"]').dataset.val;
let mode = initial;
function draw(){
  for (const b of group.querySelectorAll('button')) b.setAttribute('aria-pressed',String(b.dataset.val===mode));
"""
        + draw
        + r"""
  for (const s of sliders){
    const v=el(s.id+'v') || s.parentElement.querySelector('strong');
    if(v) s.setAttribute('aria-valuetext',v.textContent);
    s.style.setProperty('--pct',100*(+s.value-s.min)/(s.max-s.min)+'%');
  }
}
group.addEventListener('click',e=>{
  const b=e.target.closest('button');
  if(b){mode=b.dataset.val;draw();}
});
sliders.forEach(s=>s.addEventListener('input',draw));
document.querySelector('[data-go="reset"]').addEventListener('click',()=>{
  mode=initial;
  for(const s of sliders) s.value=s.defaultValue;
  draw();
});
draw();
})();"""
    )


# The registry passes the course-specific Chinese caption to the builder.
# Match only authored captions. Never interpolate caller-provided text into JS.
_LAB_HEADINGS = {
    "用对角线法则计算右边的三阶行列式，再按第一行展开核对。两种算法中，含零元素的项分别有几个？": "Apply Sarrus' rule to the 3 by 3 determinant at right. Check by expanding along row one. How many terms in each calculation contain a zero factor?",
    "把右侧矩阵补成四阶，在右下角填一，新行新列其余处填零。先沿新增的行展开，再用图中的三阶结果核对。": "Extend the right matrix to order four, with a one in the new corner and zeros elsewhere in the new row and column. Expand along the new row and compare.",
    "在右图选取第一行第二列、第二行第一列、第三行第三列。把列号排成一行，逆序数如何决定这一项的符号？": "Select entries (1,2), (2,1) and (3,3) at right. How does the inversion count of the column indices determine the sign?",
    "先读单位阵的列序，再用交换矩阵 B 对调两列。一次对换使逆序数的奇偶性和有向面积的符号怎样变化？": "Read the column order of the identity. Swap the columns with B. How do inversion parity and the sign of the oriented area change?",
    "若按行选取的前两个列号为 1、3，剩下的列号是什么？从逆序数判断该项符号，再用第三行展开核查。": "The first two rows select columns 1 and 3. Which column remains? Predict the sign by counting inversions and check by expanding along row three.",
    "从副对角阵出发，把两列交换成对角阵，核对符号因子。再想一想三阶完全倒序需要几次相邻对换。": "Exchange the columns of the anti-diagonal matrix and check the sign. How many adjacent swaps reverse three elements?",
    "把第一行的 k 看成未知量，利用对应的代数余子式预言行列式的变化率，再拨动 k 验算。": "Treat k in row one as a variable. Predict the rate of change of the determinant from its cofactor, then move k to check.",
    "先将两列设为成比例，再把右下角改为 2 并交换两行。比较换行与转置对读数的不同影响。": "Start with proportional columns. Change the lower right entry to 2 and swap rows. Compare the effect of a row swap with transposition.",
    "固定第二行，分别以 (1, 0)、(0, 1) 和它们的和作为第一行。把观察结果与两行一起加倍时的面积倍率比较。": "Fix row two. Try (1, 0), (0, 1) and their sum as row one. Compare the area changes with doubling both rows.",
    "先改底长 c，再让顶边水平滑移。分别记录每一步的面积倍率，检验复合初等变换的乘法规则。": "Vary the base length c, then slide the top edge horizontally. Record the area factor at each step and check how the factors compose.",
    "保持中间元 c 等于一，求使右侧行列式为零的 k，再改变它检查定向何时反转。": "Keep the central entry c at 1. Which k makes the determinant at right vanish? Move k to find where orientation reverses.",
    "把右图第二行的代数余子式与第一行对应元素相乘求和。从含两个相同行的行列式解释结果。": "Multiply the cofactors of row two by the corresponding entries of row one and sum. Explain the result using a determinant with repeated rows.",
    "保持首末两行，把中间一行换成 (1, 1, 1)。用图中第二行的三个代数余子式求新行列式。": "Keep rows one and three. Replace row two by (1, 1, 1). Use the three cofactors shown for row two to compute the new determinant.",
    "先将第二行三个代数余子式还原为余子式。将它们直接相加，等价于把第二行换成哪三个数？": "Recover the three minors from the cofactors of row two. Adding the minors is equivalent to replacing that row by which three entries?",
    "在纸上比较二阶 A 与三阶 M 整体乘二后的行列式。再对调 A 的两个非对角元，检验转置不变性。": "On paper, double all entries of A and then of M. Compare the determinant factors. Swap the off-diagonal entries of A to check transposition.",
    "从两列相同的例子出发，分别拆分第二列并合并两次读数。两列一起数乘会提取几个因子？": "Start with identical columns. Split the second into two summands and add the readings. How many factors come out when both columns are scaled?",
    "把右列加到首列，核对行列式不变。各行的和相同时，新首列可以提出什么公因子？": "Add column two to column one and check the determinant. If both row sums coincide, what factor can you extract from the new column?",
    "右图的非对角元只分布在中间行或中间列。用首末两行同时消去中间行的两个边元，再检验对角元之积。": "The off-diagonal entries at right lie in the middle row or column. Use the outer rows to clear both ends of row two, then check the diagonal product.",
    "沿右图三对角阵的最后一行展开，找出与前两个顺序主子式的递推关系，核对行列式。": "Expand the tridiagonal determinant at right along the last row. Relate it to the first two leading principal minors.",
    "用两行 (1, x) 表示二阶范德蒙德矩阵。先交换两个节点，再将它们调到重合，观察符号与可逆性。": "Use rows (1, x) for a Vandermonde matrix. Swap the two nodes and then let them coincide. Check the sign and invertibility.",
    "在纸上令左下块 C 为零，推算乘积的左下块。再令右因子也为分块上三角阵，检验乘积的结构。": "Set C to zero in the block formula. Inspect the lower left product block. What happens if both factors are block upper triangular?",
    "把右下角的二视为待补的元素，按第三行拆出含该元素的项，思考如何从三阶式恢复指定的二阶子式。": "Treat the lower right entry as unknown. Expand along row three. How can you recover a chosen minor of order two?",
    "首列与第二列共线。分别取首列和 (1, 0) 作右端，比较两组解的个数，说明不能直接用克拉默法则。": "With collinear columns, try the first column and (1, 0) as right-hand sides. Compare solution counts. Why does Cramer's rule fail here?",
    "求右端为 (2, 1) 时的第一未知量。先记下原行列式，再把首列换成右端，按正确的次序取比值。": "For right-hand side (2, 1), find the first variable. Record the determinant, replace the first column by the right-hand side and form the ratio in order.",
    "固定前三个元素，改变右下角。临界位置处，右端取 (1, 1) 和 (1, 2) 时的相容性是否相同？": "Fix the other entries and vary the lower right one. At the singular value, compare consistency for (1, 1) and (1, 2).",
    "把第二列看成两个插值节点的值。让它们逐渐靠近，何时一次插值的系数不再唯一？": "Read column two as interpolation nodes. Move them together. When do the coefficients of a linear interpolant cease to be unique?",
    "将对角阵的第一列和第二列分别乘二，再观察两列同时乘二的效果。乘法如何逐项反映在矩阵元素上？": "Double each column of the diagonal matrix separately, then both together. Which entries scale at each step?",
    "先把两列各乘一半，再逐项加回原矩阵的一半，比较图中的两列与初始状态。": "Halve each column, then add back half the original matrix entry by entry. Compare both columns with the initial ones.",
    "把四个矩阵元同时翻倍，再与只将一列翻倍对照。行列式的变化倍率为什么不同？": "Double all four entries. Compare with doubling just one column. Why do the determinant factors differ?",
    "先看反对称矩阵的两列。令两非对角元相同得到对称阵。实反对称阵的对角元为何只能为零？": "Inspect the two columns of a skew-symmetric matrix. Equalize the off-diagonal entries. Why must a real skew-symmetric matrix have zero diagonal?",
    "把图中矩阵与它的转置分别作半和、半差。逐项输入两个结果，验证对称性和反对称性。": "Take the half-sum and half-difference of the displayed matrix and its transpose. Enter each result and test symmetry or skew-symmetry.",
    "用两列的内积构造格拉姆矩阵，检验对称性与秩。另由转置怎样证明奇数阶实反对称阵行列式为零？": "Form the Gram matrix from column dot products and check symmetry and rank. In odd order, how does transposition force a skew-symmetric determinant to vanish?",
    "若 A 是二行三列，X 必须有几行？由 AX 与 BZ 的可加性，能限定 B 与 Z 的哪些维度？": "If A has two rows and three columns, how many rows must X have? Which dimensions of B and Z are fixed by adding AX and BZ?",
    "对照右上角的积，固定左方块行，逐个找出右因子第二块列的贡献。乘法次序能否交换？": "In the upper right block of the product, keep the left block row fixed. Trace both contributions from block column two. Can you reverse the factors?",
    "把两列写成同一非零列向量的倍数，读出秩。再把外积平方，用中间的内积说明平方结果。": "Write both columns as multiples of a single nonzero vector. Read the rank, then square the outer product and identify its inner scalar.",
    "用图中被压到原点的基向量构造一个非零右因子，使乘积为零。再讨论能否消去左因子。": "Use the basis vector mapped to zero to construct a nonzero right factor whose product with A vanishes. Can you cancel A?",
    "先检查两种复合对第一基向量的作用，再只改变 b。A 与坐标交换矩阵可交换时，四个元素应满足哪些关系？": "Compare both compositions on the first basis vector. Vary b alone. What entry conditions let A commute with the coordinate swap?",
    "左乘交换阵 B 换行，右乘 B 换列。即使两个积不同，它们的行列式是否相等？": "Left multiplication by B swaps rows. Right multiplication swaps columns. Even when the products differ, do their determinants agree?",
    "先求 A 的平方，再输入 A² + A + 2E。常数项只改变哪些位置？": "Compute the square of A and then enter A² + A + 2I. Which entries does the constant term change?",
    "将全一矩阵写成外积，先用行列式和非零元检查秩，再用内积计算连续乘方的倍率。": "Write the all-ones matrix as an outer product. Check the rank using its determinant and nonzero entries. Use an inner product to find the power factor.",
    "拆成数量阵和严格上三角阵。后者的平方为零，二项展开的哪些项可以保留？": "Split the matrix into a scalar matrix and a strictly upper triangular one. The latter squares to zero here. Which binomial terms remain?",
    "检查左右两块相同的行变换，取出右块再分别从左、右乘回原矩阵。": "Apply each row operation to both blocks. Check the right block by multiplying by the original matrix on each side.",
    "用二阶求逆公式先在纸上写出候选逆，再逐步行化简，比较最后的右半块。": "Use the inverse formula for order two on paper, then reduce by rows. Compare your answer with the final right block.",
    "将单位阵与其相反数分别输入，比较两个行列式，再输入它们的和。可逆矩阵之和一定可逆吗？": "Enter I, then −I. Compare their determinants. Now enter their sum. Must a sum of invertible matrices be invertible?",
    "切换展开行，依次记录九个代数余子式。组装逆阵时要不要转置？用其中一行乘回检查。": "Change the expansion row to collect all nine cofactors. Do you transpose them in the inverse? Multiply back to check one row.",
    "对比此秩一矩阵与零矩阵。分别按二阶公式写出经典伴随阵，其秩是否相同？": "Compare this rank-one matrix with zero. Use the adjugate formula for order two. Do the two adjugates have the same rank?",
    "交换矩阵的逆等于自身。若先交换坐标再作用 A，恢复输入时先做哪个逆变换？": "The swap is its own inverse. If you swap coordinates before applying A, which inverse must be applied first to recover the input?",
    "读出右半块，求原阵转置后再乘二所得矩阵的逆。把候选逆与新矩阵相乘验算。": "Read the right block. Find the inverse after transposing the original matrix and doubling it. Multiply back to verify.",
    "由 A − E 的平方为零，把 A 的逆写成 A 的一次多项式，再检查两列是否复原。": "Use (A − I)² = 0 to write the inverse as a linear polynomial in A. Verify that both original basis columns are recovered.",
    "左乘与右乘交换阵时，哪一种交换行？用这一点区分矩阵方程中未知量的位置。": "Compare multiplying by the swap matrix on the left and on the right. Which swaps rows? Relate this to the side of an unknown factor in an equation.",
    "若系数阵位于未知矩阵左侧，可用拼接行变换。若在右侧，先转置时因子如何排序？": "Use augmented row operations if the coefficient matrix is on the left. If it is on the right, how does transposition reorder the factors?",
    "观察左下块中的两个乘积。要提取公因子，应怎样辨别它出现在等式的左边还是右边？": "Inspect both products in the lower left block. What tells you whether a common factor can be taken out on the left or on the right?",
    "用经典伴随恒等式把含伴随阵的系数化为数量阵。若原阵奇异，这一步还能除以行列式吗？": "Use the adjugate identity to simplify the coefficient matrix to a scalar matrix. Can you divide by the determinant when the original is singular?",
    "分块矩阵乘法子块列分法与行分法相容条件": "Matching column and row partitions in block multiplication",
    "分块乘法与块内外的转置": "Block multiplication and transposition within and across blocks",
    "分块上三角矩阵高次幂计算": "Powers of a block upper triangular matrix",
    "分块主/副对角 4 阶矩阵快速求逆与伴随计算": "Inverses and adjugates of 4 × 4 block diagonal and block antidiagonal matrices",
    "分块上三角阵求逆的块方程": "Block equations for the inverse of a block upper triangular matrix",
    "按列、按行与按内维分块计算乘积": "Matrix products by columns, rows or partitions of the inner dimension",
    "实矩阵的平方和与乘积迹的循环性": "Sum of squared entries of a real matrix and cyclic invariance of trace",
    "舒尔补消元法与分块行列式": "Elimination with a Schur complement and block determinants",
    "行阶梯形的多样性与行最简形的唯一性": "Nonuniqueness of echelon forms and uniqueness of the reduced row echelon form",
    "高斯消元中的主元选择与向下消元": "Choosing pivots and eliminating entries below them",
    "主元归一、向上消元与回代的区别": "Normalizing pivots, clearing entries above them and back substitution",
    "有理数矩阵的精确行最简形": "Exact reduced row echelon form over the rationals",
    "左块记录当前消元结果，右块记录累计的左乘矩阵。反推上一步时先撤销哪一个变换？": "The left block shows the current matrix. The right block records the cumulative left multiplier. Which operation must you undo first to go back one step?",
    "增广矩阵行变换与未知量的对应关系": "Row operations on an augmented matrix and the order of the unknowns",
    "将 XA = B 转置，使系数阵位于左侧，再像图中求逆那样同步处理右端。最后如何还原 X？": "Transpose XA = B to put the coefficient matrix on the left. Apply each elimination step to the right side too, as in the inversion example. How do you recover X?",
    "设想只换左半块的两列。为什么这能保留秩，却不能继续把右半块直接当作逆矩阵？": "Imagine swapping two columns in just the left half. Why does this preserve rank but invalidate the inverse read off from the right half?",
    "检查左块是否为单位阵。若消元期间左半块出现全零行，对右侧求逆结果有何影响？": "Check whether the left block is the identity. If a zero row appears there during elimination, can the right block give an inverse?",
    "把单位阵的两列看成两个不同右端。为什么同一次左乘可以同时解两个方程组？": "Treat the columns of the identity as two different right sides. Why can the same left multiplier solve both systems at once?",
    "用非零子式判定矩阵的秩": "Determining rank from nonzero minors",
    "行消元、秩与方程组解的个数": "Row elimination, rank and the number of solutions",
    "初等行变换求长方阵和方阵的秩": "Finding the rank of square and rectangular matrices by row operations",
    "把右下角当作参数，比较它等于二和偏离二时的秩。消元时哪一步必须先讨论分母为零？": "Vary the bottom right entry. Compare the ranks at two and away from two. At which step must you consider a zero denominator before dividing?",
    "固定前三项，以秩为一反求右下角。验证行列式条件后，还须排除哪种矩阵？": "Hold the other three entries fixed and solve for the bottom right entry to obtain rank one. Which matrix must you rule out even if the determinant vanishes?",
    "矩阵等价的判据与标准形": "A criterion for matrix equivalence and the rank normal form",
    "两侧记录初等变换并验证等价标准形": "Tracking elementary operations on both sides to verify the rank normal form",
    "用原主元列和行最简形构造满秩分解": "Full rank factorization from the original pivot columns and the reduced row echelon form",
    "把右因子的第一块列看成若干列向量。乘积的这些列为什么都落在左矩阵的列空间中？": "Consider the vectors in the first block column of the right factor. Why do the corresponding product columns lie in the column space of the left factor?",
    "把右上块写成水平拼接阵乘竖直拼接阵，再比较乘积秩与两个加项的秩和。": "Write the upper right block as a horizontal array times a vertical array. Compare its rank with the sum of the ranks of the two terms.",
    "选右因子为左阵的转置。用块乘法写出乘积，观察右上与左下两块的转置关系，思考零空间判秩。": "Take the transpose of the left factor as the right factor. Expand the product by blocks. Relate the off-diagonal blocks by transposition and use the kernel to study rank.",
    "在分块公式中令 C 及两个主对角块均为零，比较 B 取零或取非零对整个矩阵秩的影响。": "In the block formula, set C and the two diagonal blocks to zero. What happens to the rank of the entire matrix when B changes from zero to nonzero?",
    "假设右图乘积的每一块都为零。右因子的列落入哪个核空间？据此给出两因子秩和的上界。": "Suppose every block of the product on the right is zero. Which kernel contains the columns of the right factor? Bound the sum of the ranks of the two factors.",
    "在纸上将单位阵、仅左上元为一而其余为零的矩阵、零矩阵依次代入图中公式，求三个伴随阵的秩。": "Apply the displayed adjugate formula on paper to the identity, a matrix with just a one at the top left, and the zero matrix. Find the three adjugate ranks.",
    "验证这个非对称矩阵的平方等于自身。再输入 E − A，核对两者的秩和与乘积。": "Verify that this nonsymmetric matrix is idempotent. Then enter I − A and check the sum of the two ranks and the product of the matrices.",
    "方阵可逆的十个等价表述": "Ten equivalent conditions for invertibility of a square matrix",
    "从非零齐次解推出方阵奇异": "Why a nonzero solution of a homogeneous square system implies singularity",
    "长方阵的单侧满秩与左右逆": "Full row or column rank and one-sided inverses of rectangular matrices",
    "从正定实对称阵出发，对比正交相似与一般合同。两个变化分别确定了哪些不变量？": "Start with a positive definite real symmetric matrix. What does orthogonal similarity preserve? What does general congruence preserve?",
    "改变坐标前后记录特征值与惯性指数。在实对称的条件下，如何从相似得到正交相似？": "Record the eigenvalues and inertia before and after changing coordinates. For real symmetric matrices, how can you deduce orthogonal similarity from similarity?",
    "将图中斜特征轴矩阵与其对角形比较。它们相似，但若合同于对称阵，原矩阵应具有什么性质？": "Compare the matrix with oblique eigenvectors to its diagonal form. They are similar. If the original matrix were congruent to a symmetric one, what symmetry would it have?",
    "把两个对角元从正值逐个改成负值。何时秩相同而惯性指数不同？哪种矩阵关系被排除？": "Change the positive diagonal entries to negative ones, one at a time. When do you get equal ranks but different inertia? Which relation does this rule out?",
    "比较二重根缺陷阵和二倍单位阵的特征线数。为什么重根相同还不够？": "Compare the eigenvector lines of the defective matrix with those of twice the identity. Why is a common double eigenvalue insufficient?",
    "分别用正交与非正交方法得到两个对角形，比较秩、谱、惯性，判断三种矩阵关系。": "Diagonalize by an orthogonal and a nonorthogonal congruence. Compare rank, spectrum and inertia to decide equivalence, similarity and congruence.",
    "把两个对角元都翻倍再比较惯性、秩和谱。原阵和新阵在哪些关系下仍是同一类？": "Double both diagonal entries and compare inertia, rank and spectrum. Under which relations do the two matrices still belong to the same class?",
    "从二阶重根的例子找出同谱但不相似的一对矩阵。为什么一阶时无法构造？": "Find two 2 × 2 matrices with a repeated eigenvalue and identical spectra that are not similar. Why is this impossible in dimension one?",
    "计算对称例子的正负惯性指数。把这种方法移到非对称阵时，哪一步不再有根据？": "Compute the positive and negative indices of inertia in the symmetric example. Which step would be unjustified for a nonsymmetric matrix?",
    "分别输入 A 与它的经典伴随阵，再对照只转置或只数乘后的行列式。试说明整体相加时的区别。": "Enter A and its classical adjugate separately. Compare with the determinants after transposition and scalar multiplication. What changes under matrix addition?",
    "两个格拉姆矩阵的半正定性、秩与非零谱": "Positive semidefiniteness, rank and nonzero spectrum of the two Gram matrices",
    "格拉姆矩阵正定与行满秩、列满秩": "Positive definite Gram matrices and full row or column rank",
    "写出左右两种乘积，用秩、迹和行列式检查它们的非零特征值。乘积本身是否相同？": "Write the two products in opposite orders. Use rank, trace and determinant to check their nonzero eigenvalues. Are the products identical?",
    "用当前矩阵与其平方作一对可交换矩阵。沿同一组主轴，平方后的特征值如何变化？": "Use this matrix and its square as a commuting pair. Along their common principal axes, what happens to the eigenvalues after squaring?",
    "先将此正定型合同化为单位型。第二个实对称型要用怎样的变换才能在保持单位型的同时对角化？": "First reduce the positive definite form to the identity by congruence. What change of basis will diagonalize the second real symmetric form while preserving the identity?",
    "把原正定型作为内积。比较欧氏标准正交列和一般合同得到的列，哪一组对这个度量归一？": "Use the original positive definite form as an inner product. Compare a Euclidean orthonormal basis with the columns that reduce the form to the identity. Which set is normalized in this metric?",
}


def _bilingual_script(
    script: str,
    *,
    lesson: dict[str, Any],
    labels: list[str],
    texts: dict[str, str | list[str]],
    aria: dict[str, str],
) -> str:
    """Supply mathematical English where the shell translates after building.

    The shell sets the document language before the first script runs. Leave
    all controls in place so their values and listeners survive a mode change.
    Only constant, author-written strings are supplied here.
    """
    for key, selector in (("title_zh", "head title, .kit-head h1"), ("subtitle_zh", ".kit-sub")):
        caption = lesson.get(key)
        if isinstance(caption, str) and caption in _LAB_HEADINGS:
            texts[selector] = _LAB_HEADINGS[caption]
    copy = json.dumps([labels, texts, aria], ensure_ascii=False).replace("<", "\\u003c")
    return (
        """(function(){
var inEnglish = document.documentElement && document.documentElement.lang === 'en';
if (inEnglish) {
  var copy = """
        + copy
        + """;
  document.querySelectorAll('.ctrl-bar label').forEach(function(label, i) {
    var text = copy[0][i];
    if (!text) return;
    Array.from(label.childNodes).forEach(function(child) {
      if (child.nodeType === 3 || (child.nodeType === 1 && child.matches('i,sub'))) child.remove();
    });
    if (label.querySelector('input[type=checkbox]')) label.append(' ' + text);
    else label.prepend(text + ' ');
  });
  Object.keys(copy[1]).forEach(function(selector) {
    var lines = copy[1][selector];
    document.querySelectorAll(selector).forEach(function(node, i) {
      var line = Array.isArray(lines) ? lines[i] : lines;
      if (!line) return;
      var figureNumber = node.querySelector('.fig-n');
      node.textContent = line;
      if (figureNumber) node.prepend(figureNumber);
    });
  });
  Object.keys(copy[2]).forEach(function(selector) {
    var node = document.querySelector(selector);
    if (node) node.setAttribute('aria-label', copy[2][selector]);
  });
}
"""
        + script
        + "\n})();"
    )


def _build_linalg_transform_det(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "2d_det")
    if mode not in ("2d_det", "3d_cube", "ab_ba", "svd"):
        mode = "2d_det"
    a_v = _safe_float(params.get("a"), 1.5, -2.5, 2.5)
    b_v = _safe_float(params.get("b"), 0.5, -2.5, 2.5)
    c_v = _safe_float(params.get("c"), 0.0, -2.5, 2.5)
    d_v = _safe_float(params.get("d"), 1.2, -2.5, 2.5)
    ai, bi, ci, di = (int(round(x * 100)) for x in (a_v, b_v, c_v, d_v))
    det = (ai * di - bi * ci) / 10000
    seg_mode = _seg_group(
        "lt-mode",
        "选择线性变换与行列式视图",
        [
            ("2d_det", "2D 有向面积"),
            ("3d_cube", "3D 体积倍率"),
            ("ab_ba", "AB vs BA"),
            ("svd", "SVD 分解"),
        ],
        mode,
    )
    body = f"""<section class="ctrl-bar">
  <label>变换视图: {seg_mode}</label>
  <label for="lt-a">a: <strong id="lt-av">{a_v:.2f}</strong>
    <input class="lk-slider" id="lt-a" type="range" min="-250" max="250" value="{ai}" aria-label="调整矩阵元素 a">
  </label>
  <label for="lt-b">b: <strong id="lt-bv">{b_v:.2f}</strong>
    <input class="lk-slider" id="lt-b" type="range" min="-250" max="250" value="{bi}" aria-label="调整矩阵元素 b">
  </label>
  <label for="lt-c">c: <strong id="lt-cv">{c_v:.2f}</strong>
    <input class="lk-slider" id="lt-c" type="range" min="-250" max="250" value="{ci}" aria-label="调整矩阵元素 c">
  </label>
  <label for="lt-d">d: <strong id="lt-dv">{d_v:.2f}</strong>
    <input class="lk-slider" id="lt-d" type="range" min="-250" max="250" value="{di}" aria-label="调整矩阵元素 d">
  </label>
  <button type="button" id="lt-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>行列式 det(A)</span><strong id="lt-k-d">{det:.4f}</strong></div>
  <div class="lk-kpi"><span>矩阵秩 r(A)</span><strong id="lt-k-r">—</strong></div>
  <div class="lk-kpi"><span>几何定向</span><strong id="lt-k-o">—</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 408" role="img" aria-label="线性变换矩阵列空间、行列式有向面积与 SVD 分解图">
      <title>矩阵线性变换、有向面积 det(A) 与 SVD 几何图</title>
      <desc>展示单位正方形经矩阵 A 变换后的平行四边形面积与定向、AB与BA非交换性及奇异值分解椭圆</desc>
      {_defs_4layer("lt")}
      <defs><clipPath id="lt-plot-clip"><rect x="38" y="56" width="342" height="300" rx="6"/></clipPath></defs>
      <rect x="0" y="0" width="640" height="400" fill="url(#lt-dots)"></rect>
      <g data-s="1">
        <line x1="38" y1="204" x2="380" y2="204" stroke="var(--border-bright)" marker-end="url(#lt-ah-txt)"></line>
        <line x1="208" y1="354" x2="208" y2="52" stroke="var(--border-bright)" marker-end="url(#lt-ah-txt)"></line>
        <polygon id="lt-unit" points="208,204 290,204 290,122 208,122" fill="none" stroke="var(--text-2)" stroke-dasharray="5 4" stroke-width="1.6"></polygon>
        <text class="ts" x="42" y="34">虚线为单位正方形</text>
      </g>
      <g data-s="2" clip-path="url(#lt-plot-clip)">
        <g id="lt-grid"></g>
        <polygon id="lt-para" points="208,204 305.5,204 338,126 240.5,126" fill="url(#lt-g-info)" stroke="var(--info,#1e4e79)" stroke-width="2.4"></polygon>
        <line id="lt-v1" class="ve-e" x1="208" y1="204" x2="298" y2="204" stroke="var(--accent,#b6572b)" stroke-width="3" marker-end="url(#lt-ah-acc)"></line>
        <line id="lt-v2" class="ve-e" x1="208" y1="204" x2="230" y2="138" stroke="var(--ok,#1e6f43)" stroke-width="3" marker-end="url(#lt-ah-ok)"></line>
      </g>
      <text class="ve-el" id="lt-l1" x="42" y="385">第一列</text>
      <text class="ts" id="lt-l2" x="216" y="385" style="fill:var(--ok)">第二列</text>
      <g data-s="3">
        <rect x="398" y="54" width="218" height="288" rx="10" fill="var(--surface,#fff)" stroke="var(--border-bright,#8a8175)" stroke-width="1.6"></rect>
        <text class="th" id="lt-rtitle" x="507" y="92" text-anchor="middle">有向面积与放缩律</text>
        <path id="lt-subsvg" fill="none" stroke="var(--accent)" stroke-width="2.2" d=""></path>
        <path id="lt-secondary" fill="none" stroke="var(--info)" stroke-dasharray="4 3" stroke-width="1.9" d=""></path>
        <text class="ts" id="lt-s1" x="507" y="272" text-anchor="middle">det(A) = ad − bc</text>
        <text class="ve-el" id="lt-s2" x="507" y="306" text-anchor="middle">det(2A) = 4 det(A)</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>两列是标准基的像。左图同一标尺下，有向面积乘以 det(A)。零矩阵把整个平面压成一点，秩一时像是一条直线。</figcaption>
  <ol class="ve-cap">
    <li>行列式为正时保持定向，为负时反转定向。小的非零行列式仍对应可逆矩阵。</li>
    <li>右侧小图单独等比缩放。三维视图取 M = diag(A,1)。交换矩阵 B 对调两个坐标，实线连接原点与 ABe₁，虚线连接原点与 BAe₁。</li>
    <li>SVD 视图画单位圆的像。两个正交因子都可能包含反射，半轴是奇异值，允许退化成线段或一点。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="lt-det">det(A) = {det:.4f}</span>
  <span class="pill" id="lt-det2">det(2A) = 4·det(A) = {4 * det:.4f}</span>
  <span class="pill" id="lt-rank">秩 r(A) = —</span>
  <span class="pill" id="lt-orient">定向: —</span>
</div>"""
    js = _interactive(
        r"""
  const q=['a','b','c','d'].map(k=>numeric('lt-'+k));
  const [a,b,c,d]=q.map(v=>v/100);
  q.forEach((v,i)=>text('lt-'+'abcd'[i]+'v',fmt(v/100)));
  const cross=q[0]*q[3]-q[1]*q[2], det=cross/10000;
  const rank=cross!==0 ? 2 : q.some(v=>v!==0) ? 1 : 0;
  const orient=rank===0?(inEnglish?'Image is the origin':'像为原点'):rank===1?(inEnglish?'Image is a line':'像为直线'):cross>0?(inEnglish?'Preserved':'保持定向'):(inEnglish?'Reversed':'反转定向');
  const radius=Math.max(1,Math.abs(a+b),Math.abs(c+d),Math.abs(a),Math.abs(b),Math.abs(c),Math.abs(d));
  const scale=128/radius, at=(x,y)=>[208+scale*x,204-scale*y];
  const verts=[[0,0],[a,c],[a+b,c+d],[b,d]];
  const poly=vs=>vs.map(p=>at(...p).join(',')).join(' ');
  set('lt-unit',{points:poly([[0,0],[1,0],[1,1],[0,1]])});
  const color=cross===0?'var(--risk)':cross>0?'var(--info)':'var(--warn)';
  set('lt-para',{points:poly(verts),stroke:color,fill:color,'fill-opacity':.18});
  for(const [i,x,y] of [[1,a,c],[2,b,d]]){
    const [x2,y2]=at(x,y);
    const arrow='url(#lt-ah-'+(i===1?'acc':'ok')+')';
    set('lt-v'+i,{x2,y2,'marker-end':Math.hypot(x,y)*scale>16?arrow:'none'});
    text('lt-l'+i,(i===1?'Ae₁':'Ae₂')+' = ('+fmt(x)+', '+fmt(y)+')');
  }
  const g=el('lt-grid');
  g.replaceChildren();
  for(let j=-2;j<=2;j++){
    for(const [x,y,h,k] of [[a,c,b,d],[b,d,a,c]]){
      const line=document.createElementNS(g.namespaceURI,'line');
      line.setAttribute('x1',at(j*x-2*h,j*y-2*k)[0]);
      line.setAttribute('y1',at(j*x-2*h,j*y-2*k)[1]);
      line.setAttribute('x2',at(j*x+2*h,j*y+2*k)[0]);
      line.setAttribute('y2',at(j*x+2*h,j*y+2*k)[1]);
      line.setAttribute('stroke','var(--border-bright)');
      line.setAttribute('opacity','.42');
      g.appendChild(line);
    }
  }
  let shape='',other='',heading,t1,t2;
  const outline=(vs,f=52/radius)=>'M'+vs.map(([x,y])=>[507+f*x,178-f*y].join(',')).join(' L')+' Z';
  if(mode==='svd'){
    heading='SVD · Vᵀ → Σ → U';
    const sum=Math.hypot(a+d,c-b), diff=Math.hypot(a-d,c+b);
    const big=(sum+diff)/2,small=rank===2?Math.abs(det)/big:0;
    const circle=Array.from({length:181},(_,i)=>{
      const z=Math.PI*i/90;
      return [a*Math.cos(z)+b*Math.sin(z),c*Math.cos(z)+d*Math.sin(z)];
    });
    shape=rank?outline(circle,55/big):'M505 178a2 2 0 1 0 4 0a2 2 0 1 0 -4 0';
    const sig=x=>!x?'0':x<.001?x.toExponential(2):fmt(x,3);
    t1='σ₁ ≈ '+sig(big)+', σ₂ ≈ '+sig(small);
    t2='σ₁σ₂ = '+fmt(Math.abs(det),4);
  }else if(mode==='ab_ba'){
    heading=q[0]===q[3]&&q[1]===q[2]?'AB = BA':'AB ≠ BA';
    const f=55/Math.max(1,Math.abs(a),Math.abs(b),Math.abs(c),Math.abs(d));
    shape=outline([[0,0],[b,d]],f);
    other=outline([[0,0],[c,a]],f);
    t1='ABe₁ = ('+fmt(b)+', '+fmt(d)+')';
    t2='BAe₁ = ('+fmt(c)+', '+fmt(a)+')';
  }else if(mode==='3d_cube'){
    heading='M = diag(A, 1)';
    const top=verts.map(([x,y])=>[x+.45,y+.74]);
    const f=54/(radius+.74);
    shape=outline(verts,f)+outline(top,f);
    other=verts.map((p,i)=>outline([p,top[i]],f)).join(' ');
    t1='det(M) = '+fmt(det,4);
    t2='det(2M) = '+fmt(8*det,4);
  }else{
    heading=(inEnglish?'Signed area':'有向面积与放缩律');
    shape=outline(verts);
    other=outline([[0,0],[1,0],[1,1],[0,1]]);
    t1='det(A) = '+fmt(det,4);
    t2='det(2A) = '+fmt(4*det,4);
  }
  set('lt-subsvg',{d:shape});
  set('lt-secondary',{d:other});
  text('lt-rtitle',heading);text('lt-s1',t1);text('lt-s2',t2);
  text('lt-k-d',fmt(det,4));text('lt-k-r',rank);text('lt-k-o',orient);
  text('lt-det','det(A) = '+fmt(det,4));
  text('lt-det2','det(2A) = 4·det(A) = '+fmt(4*det,4));
  text('lt-rank','r(A) = '+rank);text('lt-orient',orient);
"""
    )
    return _doc(
        register="blueprint",
        title="矩阵线性变换、有向面积 det(A) 与 SVD 几何仪",
        subtitle="调节 2×2 矩阵元素观察网格变形、行列式正负定向与 kⁿ 倍率定律",
        body_html=body,
        script_js=_bilingual_script(
            js,
            lesson=params,
            labels=["View", "a", "b", "c", "d"],
            texts={
                "head title, .kit-head h1": "Linear maps, oriented area and the SVD",
                ".kit-sub": "Change the entries of A and compare orientation, grid deformation and scaling by a scalar.",
                '#lt-mode [data-val="2d_det"]': "Signed area",
                '#lt-mode [data-val="3d_cube"]': "Volume scale",
                '#lt-mode [data-val="svd"]': "SVD",
                "#lt-reset": "Reset",
                ".lk-kpi > span": [
                    "Determinant det(A)",
                    "Rank r(A)",
                    "Orientation",
                ],
                "svg title": "A linear map, its determinant and the SVD",
                "desc": "The image of the unit square shows area and orientation. Compare AB with BA or inspect the ellipse obtained from the unit circle.",
                'text[x="42"][y="34"]': "Dashed unit square",
                "#lt-l1": "Column 1",
                "#lt-l2": "Column 2",
                "#lt-rtitle": "Signed area",
                "figcaption": "The columns are images of the standard basis vectors. On the common scale at left, signed area is multiplied by det(A). The zero matrix maps the plane to one point. A rank-one matrix maps it to a line.",
                "summary": "Key ideas",
                ".ve-cap > li": [
                    "Positive determinant preserves orientation and negative determinant reverses it. Any nonzero determinant, however small, implies invertibility.",
                    "The inset uses its own uniform scale. In 3D take M = diag(A, 1). Let B swap the two coordinates. Compare the solid image of the first basis vector under AB with the dashed image under BA.",
                    "The SVD view maps the unit circle. Both orthogonal factors may include a reflection. The semiaxes are the singular values. The ellipse can collapse to a segment or a point.",
                ],
                "#lt-rank": "Rank r(A) = —",
                "#lt-orient": "Orientation —",
            },
            aria={
                "#lt-mode": "Choose a transformation or determinant view",
                "#lt-a": "Change entry a",
                "#lt-b": "Change entry b",
                "#lt-c": "Change entry c",
                "#lt-d": "Change entry d",
                "#lt-reset": "Reset",
                "svg.ve-svg": "Column space, oriented area and the singular value decomposition",
            },
        ),
    )


def _build_linalg_gauss_rref_stepper(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "solve_ab")
    if mode not in ("solve_ab", "inv_ae"):
        mode = "solve_ab"
    step = _safe_int(params.get("step"), 2, 0, 5)
    seg_mode = _seg_group(
        "lg-mode",
        "选择增广矩阵求解或初等行变换求逆",
        [("solve_ab", "[A|b] 行消元"), ("inv_ae", "[A|E]→[E|A⁻¹] 行求逆")],
        mode,
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  <button type="button" id="lg-prev" aria-label="上一步消元">上一步</button>
  <label for="lg-step">步数: <strong id="lg-sv">{step}/5</strong>
    <input id="lg-step" class="lk-slider" type="range" min="0" max="5" value="{step}" aria-label="选择高斯消元步骤">
  </label>
  <button type="button" id="lg-next" aria-label="下一步消元">下一步</button>
  <button type="button" id="lg-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="lg-step-r">当前步数 = {step} / 5</span>
  <span class="lk-kpi" id="lg-op">当前操作</span>
  <span class="lk-kpi" id="lg-cols">主元与自由列</span>
  <span class="lk-kpi" id="lg-rank">秩 r(A) = 2</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="高斯消元 REF 到 RREF 步进矩阵图">
      <title>高斯消元与行最简形 RREF 步进器</title>
      <desc>括号矩阵排布、左乘初等阵连线、绿色主元列与琥珀色自由列底色标识</desc>
      {_defs_4layer("lgrs")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#lgrs-dots)"/>
      <g data-s="1">
        <rect x="28" y="42" width="166" height="236" rx="8" fill="var(--bg)" fill-opacity="0.55" stroke="var(--border-bright)" stroke-width="1.4"/>
        <text class="th lk-halo" x="111" y="72" text-anchor="middle">左乘初等阵 E<tspan dy="0.25em" font-size="0.72em">k</tspan></text>
        <path d="M52,102 L42,102 L42,248 L52,248" fill="none" stroke="var(--text)" stroke-width="2"/>
        <path d="M170,102 L180,102 L180,248 L170,248" fill="none" stroke="var(--text)" stroke-width="2"/>
        <g id="lg-ek"></g>
        <rect x="28" y="294" width="166" height="38" rx="6" fill="url(#lgrs-g-risk)" stroke="var(--risk)" stroke-width="1.4"/>
        <text class="ts lk-halo" id="lg-guard" x="111" y="318" text-anchor="middle">保持变量的顺序</text>
      </g>
      <line x1="196" y1="175" x2="234" y2="175" stroke="var(--accent)" stroke-width="2.4" marker-end="url(#lgrs-ah-acc)"/>
      <g data-s="2">
        <rect x="240" y="42" width="372" height="236" rx="8" fill="var(--bg)" fill-opacity="0.55" stroke="var(--accent)" stroke-width="1.6"/>
        <text class="th lk-halo" id="lg-mtitle" x="426" y="72" text-anchor="middle">[A | b] 消元进度</text>
        <path d="M276,100 L264,100 L264,250 L276,250" fill="none" stroke="var(--text)" stroke-width="2.2"/>
        <path d="M576,100 L588,100 L588,250 L576,250" fill="none" stroke="var(--text)" stroke-width="2.2"/>
        <g id="lg-mat"></g>
      </g>
      <g data-s="3">
        <text class="ve-el lk-halo" id="lg-stage" x="426" y="314" text-anchor="middle">当前操作</text>
        <text class="ts lk-halo" id="lg-pivinfo" x="426" y="350" text-anchor="middle">主元与自由列</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>这里把整个增广矩阵左乘同一个可逆矩阵，保持方程组的解集。若另作系数列变换，必须追踪变量替换并换回原变量。</figcaption>
  <ol class="ve-cap">
    <li>消元为行阶梯形后，左侧主元个数为 r(A)。若最后一列 b 出现主元，原方程组无解。</li>
    <li>把每个主元归一并消去该列其余数得到唯一行最简形。相容时，每个非主元系数列对应一个自由变量。</li>
    <li>对 [<i class="lk-var">A</i> | <i class="lk-var">E</i>] 只做行变换化至 [<i class="lk-var">E</i> | <i class="lk-var">A</i><sup>&minus;1</sup>]，左半区一旦出现全零行即说明 <i class="lk-var">A</i> 奇异不可逆。</li>
  </ol>
</figure>"""
    js = (
        "(function(){var sm=document.getElementById('lg-mode'),ss=document.getElementById('lg-step'),bp=document.getElementById('lg-prev'),"
        "bn=document.getElementById('lg-next'),sv=document.getElementById('lg-sv'),ek=document.getElementById('lg-ek'),"
        "mt=document.getElementById('lg-mat'),gd=document.getElementById('lg-guard'),mtt=document.getElementById('lg-mtitle'),"
        "st=document.getElementById('lg-stage'),pi=document.getElementById('lg-pivinfo'),o1=document.getElementById('lg-step-r'),"
        "o2=document.getElementById('lg-op'),o3=document.getElementById('lg-cols'),o4=document.getElementById('lg-rank'),"
        "btn=document.getElementById('lg-reset'),md='" + mode + "';"
        "var NS=(document.querySelector('svg')||{}).namespaceURI||'';function mk(t,at,tx){var e=document.createElementNS(NS,t);for(var k in at)e.setAttribute(k,String(at[k]));if(tx!==undefined)e.textContent=tx;return e;}"
        "var solveS=["
        "{op:(inEnglish?'Start [A | b]':'初始 [A|b]'),ek:[[1,0,0],[0,1,0],[0,0,1]],m:[[1,2,1,4],[2,4,3,11],[-1,-2,1,2]],piv:[0,0],msg:(inEnglish?'Step 0 · Pivot on entry (1, 1) = 1':'第0步: 选 (1,1)=1 作首主元')},"
        "{op:'r₂ ← r₂ - 2r₁',ek:[[1,0,0],[-2,1,0],[0,0,1]],m:[[1,2,1,4],[0,0,1,3],[-1,-2,1,2]],piv:[0,0],msg:(inEnglish?'Step 1 · Clear row 2 in column 1':'第1步: 消去第1列第2行')},"
        "{op:'r₃ ← r₃ + r₁',ek:[[1,0,0],[0,1,0],[1,0,1]],m:[[1,2,1,4],[0,0,1,3],[0,0,2,6]],piv:[1,2],msg:(inEnglish?'Step 2 · Skip the zeros below in column 2':'第2步: 第2列下方全零，转到第3列')},"
        "{op:'r₃ ← r₃ - 2r₂ (REF)',ek:[[1,0,0],[0,1,0],[0,-2,1]],m:[[1,2,1,4],[0,0,1,3],[0,0,0,0]],piv:[1,2],msg:(inEnglish?'Step 3 · REF with r(A) = 2':'第3步: 得 REF, 秩 r(A)=2')},"
        "{op:'r₁ ← r₁ - r₂',ek:[[1,-1,0],[0,1,0],[0,0,1]],m:[[1,2,0,1],[0,0,1,3],[0,0,0,0]],piv:[0,0],msg:(inEnglish?'Step 4 · Clear above the pivot':'第4步: 回代消去主元上方')},"
        "{op:(inEnglish?'RREF and solution':'完成 RREF (特解+齐次)'),ek:[[1,0,0],[0,1,0],[0,0,1]],m:[[1,2,0,1],[0,0,1,3],[0,0,0,0]],piv:[1,2],msg:(inEnglish?'Step 5 · x=(1,0,3)ᵀ+k(−2,1,0)ᵀ':'第5步: x=(1,0,3)ᵀ+k(-2,1,0)ᵀ')}];"
        "var invS=["
        "{op:(inEnglish?'Start [A | E]':'初始 [A|E]'),ek:[[1,0],[0,1]],m:[[1,2,1,0],[1,3,0,1]],piv:[0,0],msg:(inEnglish?'Step 0 · Augment A with the identity':'第0步: 增广阵 [A | E] 准备求逆')},"
        "{op:'r₂ ← r₂ - r₁',ek:[[1,0],[-1,1]],m:[[1,2,1,0],[0,1,-1,1]],piv:[1,1],msg:(inEnglish?'Step 1 · Upper triangular REF':'第1步: 化为上三角 REF')},"
        "{op:(inEnglish?'Unit pivot':'主元已为 1'),ek:[[1,0],[0,1]],m:[[1,2,1,0],[0,1,-1,1]],piv:[1,1],msg:(inEnglish?'Step 2 · Lower right pivot is already 1':'第2步: 右下主元恰为 1')},"
        "{op:'r₁ ← r₁ - 2r₂',ek:[[1,-2],[0,1]],m:[[1,0,3,-2],[0,1,-1,1]],piv:[0,0],msg:(inEnglish?'Step 3 · Clear the entry 2 above it':'第3步: 向上回代消去 2')},"
        "{op:(inEnglish?'Check A·A⁻¹ = E':'核验 A·A⁻¹ = E'),ek:[[1,0],[0,1]],m:[[1,0,3,-2],[0,1,-1,1]],piv:[0,0],msg:(inEnglish?'Step 4 · The left block is the identity':'第4步: 左侧已变为单位阵 E')},"
        "{op:(inEnglish?'Final [E | A⁻¹]':'完成 [E | A⁻¹]'),ek:[[1,0],[0,1]],m:[[1,0,3,-2],[0,1,-1,1]],piv:[1,1],msg:(inEnglish?'Step 5 · A⁻¹ = [[3,−2],[−1,1]]':'第5步: A⁻¹=[[3,-2],[-1,1]]')}];"
        "function upd(){var k=ss?Math.max(0,Math.min(5,+ss.value)):2;"
        "if(sv)sv.textContent=k+'/5';var cur=(md==='solve_ab'?solveS:invS)[k];"
        "if(gd)gd.textContent=md==='solve_ab'?(inEnglish?'Same variables':'变量顺序不变'):(inEnglish?'Both blocks':'左右同步行变换');"
        "if(mtt)mtt.textContent=md==='solve_ab'?(inEnglish?'Reducing [A | b]':'[A | b] 消元进度'):(inEnglish?'Reducing [A | E]':'[A | E] 求逆进度');"
        "while(ek&&ek.firstChild)ek.removeChild(ek.firstChild);while(mt&&mt.firstChild)mt.removeChild(mt.firstChild);"
        "if(ek){var nr=cur.ek.length;for(var r=0;r<nr;r++)for(var c=0;c<nr;c++){"
        "ek.appendChild(mk('text',{x:(nr===3?68+c*42:86+c*50).toFixed(1),y:(134+r*44).toFixed(1),'class':'ts lk-halo','text-anchor':'middle'},String(cur.ek[r][c])));}}"
        "if(mt){var nr=cur.m.length,nc=cur.m[0].length,split=md==='solve_ab'?3:2,dx=76,x0=314;"
        "if(md==='solve_ab'){mt.appendChild(mk('rect',{x:(x0-24).toFixed(1),y:'100',width:'48',height:'150',rx:'4',fill:'url(#lgrs-g-ok)',opacity:'0.45'}));"
        "mt.appendChild(mk('rect',{x:(x0+dx-24).toFixed(1),y:'100',width:'48',height:'150',rx:'4',fill:'url(#lgrs-g-acc)',opacity:'0.35'}));"
        "mt.appendChild(mk('rect',{x:(x0+2*dx-24).toFixed(1),y:'100',width:'48',height:'150',rx:'4',fill:'url(#lgrs-g-ok)',opacity:'0.45'}));}"
        "mt.appendChild(mk('line',{x1:(x0+split*dx-dx*0.48).toFixed(1),y1:'98',x2:(x0+split*dx-dx*0.48).toFixed(1),y2:'252',stroke:'var(--border-bright)','stroke-dasharray':'4 3','stroke-width':'1.6'}));"
        "for(var r=0;r<nr;r++)for(var c=0;c<nc;c++){var isPiv=(r===cur.piv[0]&&c===cur.piv[1]);"
        "if(isPiv)mt.appendChild(mk('rect',{x:(x0+c*dx-18).toFixed(1),y:(112+r*44).toFixed(1),width:'36',height:'30',rx:'5',fill:'var(--surface)',stroke:'var(--accent)','stroke-width':'2'}));"
        "mt.appendChild(mk('text',{x:(x0+c*dx).toFixed(1),y:(132+r*44).toFixed(1),'class':isPiv?'ve-el lk-halo':'t lk-halo','text-anchor':'middle'},String(cur.m[r][c])));}}"
        "if(st)st.textContent=cur.msg;"
        "var pTxt=md==='solve_ab'?(inEnglish?'Pivots x₁, x₃ | Free x₂':'主元列: x₁, x₃ | 自由列: x₂'):(inEnglish?'Both coefficient columns have pivots':'系数块两列均为主元列');"
        "if(pi)pi.textContent=pTxt;if(o1)o1.textContent=(inEnglish?'Step ':'当前步数 = ')+k+' / 5';"
        "if(o2)o2.textContent=(inEnglish?'Operation · ':'当前操作 · ')+cur.op;if(o3)o3.textContent=pTxt;if(o4)o4.textContent=(inEnglish?'Rank r(A) = 2':'秩 r(A) = 2');}"
        "if(sm){var btns=sm.querySelectorAll('button');for(var i=0;i<btns.length;i++){(function(bt){bt.addEventListener('click',function(){md=bt.getAttribute('data-val')||bt.value;for(var j=0;j<btns.length;j++){btns[j].setAttribute('aria-pressed',btns[j]===bt?'true':'false');}upd();});})(btns[i]);}}"
        "if(bp)bp.addEventListener('click',function(){if(ss){ss.value=String(Math.max(0,(+ss.value)-1));upd();}});"
        "if(bn)bn.addEventListener('click',function(){if(ss){ss.value=String(Math.min(5,(+ss.value)+1));upd();}});"
        "if(ss){ss.addEventListener('input',upd);ss.addEventListener('change',upd);}"
        f"if(btn)btn.addEventListener('click',function(){{md='{mode}';if(ss)ss.value='{step}';"
        "if(sm){var btns=sm.querySelectorAll('button');for(var j=0;j<btns.length;j++)btns[j].setAttribute('aria-pressed',btns[j].getAttribute('data-val')===md?'true':'false');}upd();});upd();})();"
    )
    return _doc(
        register="instrument",
        title="高斯消元与行最简形 RREF 步进器",
        subtitle="单步追踪初等矩阵左乘、主元列/自由列识别与 [A|E]→[E|A⁻¹] 行求逆",
        body_html=body,
        script_js=_bilingual_script(
            js,
            lesson=params,
            labels=["Step"],
            texts={
                "head title, .kit-head h1": "Gaussian elimination to reduced row echelon form",
                ".kit-sub": "Track left multiplication by elementary matrices, pivot and free columns and row reduction of [A | E] to [E | A⁻¹].",
                '#lg-mode [data-val="solve_ab"]': "Solve [A | b]",
                '#lg-mode [data-val="inv_ae"]': "Invert [A | E]",
                "#lg-prev": "Previous",
                "#lg-next": "Next",
                "#lg-reset": "Reset",
                "#lg-step-r": "Step 2 / 5",
                "#lg-op": "Operation",
                "#lg-cols": "Pivot and free columns",
                "#lg-rank": "Rank r(A) = 2",
                "svg title": "Gaussian elimination to reduced row echelon form",
                "desc": "Elementary matrices multiply on the left. In the linear system, green marks pivot columns and amber marks free columns.",
                'text[x="111"][y="72"]': "Left factor Eₖ",
                "#lg-guard": "Keep variable order",
                "#lg-mtitle": "Reducing [A | b]",
                "#lg-stage": "Operation",
                "#lg-pivinfo": "Pivot and free columns",
                "figcaption": "Multiplying the entire augmented matrix on the left by an invertible matrix preserves the solution set. Column operations on the coefficient block require tracking and undoing the change of variables.",
                "summary": "Key ideas",
                ".ve-cap > li": [
                    "In echelon form, the number of pivots in the coefficient block equals r(A). A pivot in the last column b makes the system inconsistent.",
                    "Scale pivots to one and clear the other entries in their columns to obtain the unique reduced echelon form. In a consistent system, every nonpivot coefficient column corresponds to a free variable.",
                    "Use row operations on [A | E] to obtain [E | A⁻¹]. A zero row on the left means A is singular.",
                ],
            },
            aria={
                "#lg-mode": "Choose row reduction to solve a system or find an inverse",
                "#lg-prev": "Previous operation",
                "#lg-step": "Choose an elimination step",
                "#lg-next": "Next operation",
                "#lg-reset": "Reset",
                "svg.ve-svg": "Row reduction from REF to RREF",
            },
        ),
    )


def _build_linalg_four_subspaces(params: dict[str, Any]) -> str:
    view = _safe_str(params.get("view"), "strang")
    if view not in ("strang", "span_3d"):
        view = "strang"
    m_v = _safe_int(params.get("m"), 3, 2, 4)
    n_v = _safe_int(params.get("n"), 3, 2, 4)
    r_v = _safe_int(params.get("r"), 2, 1, min(4, m_v, n_v))
    seg_view = _seg_group(
        "lf-view",
        "选择四基本子空间或三维张成视图",
        [("strang", "Strang 四空间"), ("span_3d", "三维坐标投影")],
        view,
    )
    body = f"""<section class="ctrl-bar">
  {seg_view}
  <label for="lf-m">行数 <i class="lk-var">m</i>: <strong id="lf-mv">{m_v}</strong>
    <input id="lf-m" class="lk-slider" type="range" min="2" max="4" value="{m_v}" aria-label="调整矩阵行数 m">
  </label>
  <label for="lf-n">列数 <i class="lk-var">n</i>: <strong id="lf-nv">{n_v}</strong>
    <input id="lf-n" class="lk-slider" type="range" min="2" max="4" value="{n_v}" aria-label="调整矩阵列数 n">
  </label>
  <label for="lf-r">目标秩 <i class="lk-var">r</i>: <strong id="lf-rv">{r_v}</strong>
    <input id="lf-r" class="lk-slider" type="range" min="1" max="4" value="{r_v}" aria-label="调整矩阵秩 r">
  </label>
  <button type="button" id="lf-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="lf-rowcol">dim Row(A) = dim Col(A) = {r_v}</span>
  <span class="lk-kpi" id="lf-null">dim Null(A) = {n_v - r_v}</span>
  <span class="lk-kpi" id="lf-nullt">dim Null(Aᵀ) = {m_v - r_v}</span>
  <span class="lk-kpi" id="lf-orth">正交残差 e ⊥ Col(A)</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="Strang 四大基本子空间正交补与投影图">
      <title>Gilbert Strang 四大基本子空间对称图</title>
      <desc>输入 ℝⁿ 到输出 ℝᵐ 分解示意，色块中的数字表示维数，虚框表示零空间只有零向量</desc>
      {_defs_4layer("lfss")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#lfss-dots)"/>
      <g data-s="1">
        <text class="th lk-halo" id="lf-in" x="155" y="42">输入空间</text>
        <text class="th lk-halo" id="lf-out" x="485" y="42">输出空间</text>
      </g>
      <g data-s="2">
        <g id="lf-g-strang">
          <rect id="lf-rowb" x="44" y="64" width="222" height="145" rx="8" fill="url(#lfss-g-info)" stroke="var(--info)" stroke-width="2"/>
          <text class="t lk-halo" id="lf-rowt" x="155" y="138" text-anchor="middle">Row(A)</text>
          <rect id="lf-nulb" x="44" y="232" width="222" height="92" rx="8" fill="url(#lfss-g-acc)" stroke="var(--accent)" stroke-width="2"/>
          <text class="t lk-halo" id="lf-nult" x="155" y="278" text-anchor="middle">Null(A)</text>
          <rect id="lf-colb" x="374" y="64" width="222" height="145" rx="8" fill="url(#lfss-g-ok)" stroke="var(--ok)" stroke-width="2"/>
          <text class="t lk-halo" id="lf-colt" x="485" y="138" text-anchor="middle">Col(A)</text>
          <rect id="lf-nltb" x="374" y="232" width="222" height="92" rx="8" fill="var(--bg)" stroke="var(--border-bright)" stroke-width="2"/>
          <text class="t lk-halo" id="lf-nltt" x="485" y="278" text-anchor="middle">Null(Aᵀ)</text>
          <rect id="lf-rt1" x="148" y="209" width="14" height="14" fill="none" stroke="var(--info)" stroke-width="1.6"/>
          <rect id="lf-rt2" x="478" y="209" width="14" height="14" fill="none" stroke="var(--ok)" stroke-width="1.6"/>
          <text class="ve-el lk-halo" id="lf-orth1" x="128" y="225" text-anchor="end">⊥</text>
          <text class="ve-el lk-halo" id="lf-orth2" x="458" y="225" text-anchor="end">⊥</text>
          <path id="lf-map1" fill="none" stroke="var(--info)" stroke-width="2.4" marker-end="url(#lfss-ah-info)" d="M266 134 H370"/>
          <path id="lf-map2" fill="none" stroke="var(--accent)" stroke-dasharray="5 3" stroke-width="2" marker-end="url(#lfss-ah-acc)" d="M266 278 L370 219"/>
          <circle id="lf-zero-dot" cx="374" cy="219" r="5" fill="var(--accent)" stroke="var(--surface)" stroke-width="1.6"/>
          <text class="ts lk-halo" id="lf-zero-lbl" x="384" y="226">0</text>
          <text class="ts lk-halo" x="320" y="65" text-anchor="middle">A · xᵣ</text>
          <text class="ts lk-halo" x="320" y="326" text-anchor="middle">A · xₙ = 0</text>
        </g>
        <g id="lf-g-3d" style="display:none">
          <line x1="320" y1="220" x2="495" y2="182.5" stroke="var(--border-bright)" stroke-width="1.6" marker-end="url(#lfss-ah-txt)"/>
          <line x1="320" y1="220" x2="320" y2="102" stroke="var(--border-bright)" stroke-width="1.6" marker-end="url(#lfss-ah-txt)"/>
          <line x1="320" y1="220" x2="215" y2="302" stroke="var(--border-bright)" stroke-width="1.6" marker-end="url(#lfss-ah-txt)"/>
          <polygon id="lf-3d-span" points="320,220 432,196 364,274 252,298" fill="url(#lfss-g-ok)" stroke="var(--ok)" stroke-width="1.8" opacity="0.72"/>
          <line id="lf-3d-v1" x1="320" y1="220" x2="432" y2="196" stroke="var(--accent)" stroke-width="2.8" marker-end="url(#lfss-ah-acc)"/>
          <line id="lf-3d-v2" x1="320" y1="220" x2="252" y2="298" stroke="var(--info)" stroke-width="2.8" marker-end="url(#lfss-ah-info)"/>
          <line id="lf-3d-v3" x1="320" y1="220" x2="320" y2="108" stroke="var(--ok)" stroke-width="2.8" marker-end="url(#lfss-ah-ok)" style="display:none"/>
          <text class="ve-el lk-halo" id="lf-3d-lbl" x="476" y="318" text-anchor="middle">列空间示例</text>
        </g>
      </g>
      <g data-s="3">
        <text class="th lk-halo" id="lf-proj" x="320" y="366" text-anchor="middle">最小二乘: e = b - Ax̂ ⊥ Col(A)</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>行空间与核在输入空间互为正交补，列空间与左核在输出空间互为正交补。目标秩若超过行数或列数，则取二者的较小值。图框只作分组，维数请读标数。</figcaption>
  <ol class="ve-cap">
    <li>任意 <i class="lk-var">x</i> 可唯一分解为 <i class="lk-var">x<sub>r</sub></i> &isin; Row(<i class="lk-var">A</i>) 与 <i class="lk-var">x<sub>n</sub></i> &isin; Null(<i class="lk-var">A</i>)，其中 <i class="lk-var">Ax<sub>n</sub></i> = 0。</li>
    <li>方程 <i class="lk-var">Ax</i> = <i class="lk-var">b</i> 无解时，最小二乘解 <i class="lk-var">x&#770;</i> 使残差 <i class="lk-var">e</i> = <i class="lk-var">b</i> &minus; <i class="lk-var">Ax&#770;</i> 落入 Null(<i class="lk-var">A</i><sup>T</sup>)，满足正规方程 <i class="lk-var">A</i><sup>T</sup><i class="lk-var">Ax&#770;</i> = <i class="lk-var">A</i><sup>T</sup><i class="lk-var">b</i>。</li>
    <li>列满秩保证相容时解唯一，行满秩保证任意右端都有解。投影视图取前 r 个标准向量为列空间的基，取前三个坐标作斜投影图，少于三维时补零。</li>
  </ol>
</figure>"""
    js = (
        "(function(){var sv=document.getElementById('lf-view'),sm=document.getElementById('lf-m'),sn=document.getElementById('lf-n'),"
        "sr=document.getElementById('lf-r'),mv=document.getElementById('lf-mv'),nv=document.getElementById('lf-nv'),rv=document.getElementById('lf-rv'),"
        "tin=document.getElementById('lf-in'),tout=document.getElementById('lf-out'),rt=document.getElementById('lf-rowt'),"
        "nt=document.getElementById('lf-nult'),ct=document.getElementById('lf-colt'),nlt=document.getElementById('lf-nltt'),"
        "rb=document.getElementById('lf-rowb'),nb=document.getElementById('lf-nulb'),cb=document.getElementById('lf-colb'),nlb=document.getElementById('lf-nltb'),"
        "rt1=document.getElementById('lf-rt1'),rt2=document.getElementById('lf-rt2'),"
        "o1t=document.getElementById('lf-orth1'),o2t=document.getElementById('lf-orth2'),mp1=document.getElementById('lf-map1'),mp2=document.getElementById('lf-map2'),"
        "zd=document.getElementById('lf-zero-dot'),zl=document.getElementById('lf-zero-lbl'),gs=document.getElementById('lf-g-strang'),g3=document.getElementById('lf-g-3d'),"
        "s3p=document.getElementById('lf-3d-span'),v32=document.getElementById('lf-3d-v2'),v33=document.getElementById('lf-3d-v3'),l3d=document.getElementById('lf-3d-lbl'),"
        "pj=document.getElementById('lf-proj'),o1=document.getElementById('lf-rowcol'),o2=document.getElementById('lf-null'),"
        "o3=document.getElementById('lf-nullt'),o4=document.getElementById('lf-orth'),btn=document.getElementById('lf-reset'),vw='"
        + view
        + "';"
        "function sup(d){return ({1:'¹',2:'²',3:'³',4:'⁴'})[d]||String(d);}"
        "function upd(){var m=sm?+sm.value:3,n=sn?+sn.value:3,rRaw=sr?+sr.value:2;"
        "var r=Math.max(1,Math.min(rRaw,m,n));"
        "if(mv)mv.textContent=String(m);if(nv)nv.textContent=String(n);if(rv)rv.textContent=String(rRaw)+(r===rRaw?'':' → '+r);"
        "var nl=n-r,nltD=m-r;"
        "for(const pair of [[nb,nl],[nlb,nltD]]){"
        "pair[0].setAttribute('stroke-dasharray',pair[1]?'none':'5 4');"
        "pair[0].setAttribute('fill-opacity',pair[1]?'1':'0');}"
        "if(tin)tin.textContent=(inEnglish?'Domain ℝ':'输入 ℝ')+sup(n)+' ('+r+'+'+nl+'='+n+')';"
        "if(tout)tout.textContent=(inEnglish?'Codomain ℝ':'输出 ℝ')+sup(m)+' ('+r+'+'+nltD+'='+m+')';"
        "if(gs)gs.style.display=vw==='span_3d'?'none':'inline';"
        "if(g3)g3.style.display=vw==='span_3d'?'inline':'none';"
        "if(vw==='span_3d'){if(v32)v32.style.display=r>=2?'inline':'none';if(v33)v33.style.display=r>=3?'inline':'none';"
        "if(s3p){s3p.style.display=r>=2?'inline':'none';s3p.setAttribute('points',r>=3?'320,108 432,84 432,196 364,274 252,298 252,186':'320,220 432,196 364,274 252,298');}"
        "if(l3d)l3d.textContent=r===4?(inEnglish?'Fourth vector projects to zero':'第四基向量投影为零'):'dim Col(A) = '+r;"
        "if(rt)rt.textContent=(inEnglish?'Basis size =  ':'基向量数 = ')+r;if(nt)nt.textContent=(inEnglish?'Nullity =  ':'自由度 = ')+nl;"
        "if(ct)ct.textContent=(inEnglish?'Span dim =  ':'张成 dim = ')+r;if(nlt)nlt.textContent=(inEnglish?'Complement dim =  ':'补空间 dim = ')+nltD;"
        "if(pj)pj.textContent=r===m?(inEnglish?'Columns span the codomain':'列空间等于整个输出空间'):'dim Null(Aᵀ) = '+nltD;}"
        "else{if(rt)rt.textContent='Row(A) · dim='+r;if(nt)nt.textContent='Null(A) · dim='+nl;"
        "if(ct)ct.textContent='Col(A) · dim='+r;if(nlt)nlt.textContent='Null(Aᵀ) · dim='+nltD;"
        "if(pj)pj.textContent=(inEnglish?'Least squares · e = b − Ax̂ ∈ Null(Aᵀ)':'最小二乘: e = b - Ax̂ ∈ Null(Aᵀ)');}"
        "if(o1)o1.textContent='dim Row(A) = dim Col(A) = '+r;if(o2)o2.textContent='dim Null(A) = n-r = '+nl;"
        "if(o3)o3.textContent='dim Null(Aᵀ) = m-r = '+nltD;if(o4)o4.textContent=(inEnglish?'Least squares (':'最小二乘 (')+(nl===0?(inEnglish?'unique':'唯一解'):(inEnglish?'infinitely many':'无穷多解'))+')';}"
        "if(sv){var btns=sv.querySelectorAll('button');for(var i=0;i<btns.length;i++){(function(bt){bt.addEventListener('click',function(){vw=bt.getAttribute('data-val')||bt.value;for(var j=0;j<btns.length;j++){btns[j].setAttribute('aria-pressed',btns[j]===bt?'true':'false');}upd();});})(btns[i]);}}"
        "[sm,sn,sr].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        f"if(btn)btn.addEventListener('click',function(){{vw='{view}';if(sm)sm.value='{m_v}';if(sn)sn.value='{n_v}';if(sr)sr.value='{r_v}';"
        "if(sv){var btns=sv.querySelectorAll('button');for(var j=0;j<btns.length;j++)btns[j].setAttribute('aria-pressed',btns[j].getAttribute('data-val')===vw?'true':'false');}upd();});upd();})();"
    )
    return _doc(
        register="blueprint",
        title="Strang 四大基本子空间正交补与投影图",
        subtitle="调节矩阵维度 (m, n) 与秩 r，实时联动零空间、列空间维数与最小二乘残差",
        body_html=body,
        script_js=_bilingual_script(
            js,
            lesson=params,
            labels=["Rows m", "Columns n", "Target rank r"],
            texts={
                "head title, .kit-head h1": "The four fundamental subspaces and orthogonal projection",
                ".kit-sub": "Change the dimensions and rank to see how the column space, null space and least-squares residual are related.",
                '#lf-view [data-val="strang"]': "Four spaces",
                '#lf-view [data-val="span_3d"]': "3D projection",
                "#lf-reset": "Reset",
                "#lf-orth": "Residual e ⊥ Col(A)",
                "svg title": "Four fundamental subspaces of a matrix",
                "desc": "The boxes show the decompositions of the domain and codomain. Read the numerical dimensions. A dashed box denotes a trivial kernel.",
                "#lf-in": "Domain",
                "#lf-out": "Codomain",
                "#lf-3d-lbl": "Column space example",
                "#lf-proj": "Least squares · e = b − Ax̂ ⊥ Col(A)",
                "figcaption": "The row space and kernel are orthogonal complements in the domain, as are the column space and left kernel in the codomain. Rank is capped at the smaller matrix dimension. Use the numbers to read dimensions, since the boxes only group the spaces.",
                "summary": "Key ideas",
                ".ve-cap > li": [
                    "Every x splits uniquely as xᵣ + xₙ with xᵣ in Row(A) and xₙ in Null(A), so Axₙ = 0.",
                    "Even in an inconsistent system, the least-squares residual b − Ax̂ lies in Null(Aᵀ), giving the normal equations AᵀAx̂ = Aᵀb.",
                    "Full column rank gives uniqueness for consistent systems. Full row rank gives existence for every right side. The example spans the first r standard vectors and plots the first three coordinates in oblique projection, padding with zeros as needed.",
                ],
            },
            aria={
                "#lf-view": "Choose four spaces or a projection into three coordinates",
                "#lf-m": "Change the row count",
                "#lf-n": "Change the column count",
                "#lf-r": "Change the target rank",
                "#lf-reset": "Reset",
                "svg.ve-svg": "The four fundamental subspaces and orthogonal projection",
            },
        ),
    )


def _build_linalg_eigen_power_iter(params: dict[str, Any]) -> str:
    preset = _safe_str(params.get("preset"), "sym_ortho")
    if preset not in ("sym_ortho", "oblique", "shear_defective", "complex_rot"):
        preset = "sym_ortho"
    angle = _safe_int(params.get("angle"), 45, 0, 360)
    k_iter = _safe_int(params.get("k_iter"), 1, 1, 8)
    seg_preset = _seg_group(
        "le-preset",
        "选择二维矩阵特征结构预设",
        [
            ("sym_ortho", "对称阵正交轴"),
            ("oblique", "一般斜轴"),
            ("shear_defective", "Jordan 缺陷"),
            ("complex_rot", "复特征旋转"),
        ],
        preset,
    )
    body = f"""<section class="ctrl-bar">
  <label>矩阵类型: {seg_preset}</label>
  <label for="le-ang">输入角 &theta;: <strong id="le-av">{angle}°</strong>
    <input class="lk-slider" id="le-ang" type="range" min="0" max="360" value="{angle}" aria-label="旋转输入向量角度">
  </label>
  <label for="le-k">幂迭代 <i>k</i>: <strong id="le-kv">{k_iter}</strong>
    <input class="lk-slider" id="le-k" type="range" min="1" max="8" value="{k_iter}" aria-label="调整幂迭代步数 k">
  </label>
  <button type="button" id="le-play" class="tab-btn" aria-label="幂迭代步进加一">迭代步进 +1</button>
  <button type="button" id="le-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>矩阵特征结构</span><strong id="le-k-t">—</strong></div>
  <div class="lk-kpi"><span>夹角差 |∠(v, Av)|</span><strong id="le-k-d">—</strong></div>
  <div class="lk-kpi"><span>特征值谱</span><strong id="le-k-l">—</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="特征方向对齐与幂迭代收敛轨迹图">
      <title>特征向量共线（不变直线）搜寻与幂迭代 Aᵏx₀ 轨迹</title>
      <desc>旋转输入单位向量 v 与输出 Av 共线以锁定特征值 λ，并观察归一化迭代可能收敛或旋转</desc>
      {_defs_4layer("le")}
      <rect x="0" y="0" width="640" height="400" fill="url(#le-dots)"></rect>
      <line x1="56" y1="200" x2="364" y2="200" stroke="var(--border-bright,#8a8175)" stroke-width="1.4" marker-end="url(#le-ah-txt)"></line>
      <line x1="210" y1="348" x2="210" y2="36" stroke="var(--border-bright,#8a8175)" stroke-width="1.4" marker-end="url(#le-ah-txt)"></line>
      <circle cx="210" cy="200" r="46" fill="none" stroke="var(--border-bright,#8a8175)" stroke-dasharray="5 4" stroke-width="1.5"></circle>
      <g data-s="1">
        <line id="le-v" class="ve-e" x1="210" y1="200" x2="265" y2="145" stroke="var(--text-2,#4c463f)" stroke-dasharray="5 3" stroke-width="2.6" marker-end="url(#le-ah-txt)"></line>
        <g id="le-av-vec" class="ve-e" stroke="var(--accent,#b6572b)" stroke-width="3.2">
          <line x1="210" y1="200" x2="242" y2="168"></line>
          <line x1="242" y1="168" x2="274" y2="136"></line>
          <line x1="274" y1="136" x2="306" y2="104"></line>
          <line x1="306" y1="104" x2="338" y2="72" marker-end="url(#le-ah-acc)"></line>
        </g>
        <text class="ts lk-var" id="le-vlbl" x="58" y="24">v</text>
        <text class="ve-el lk-var" id="le-avlbl" x="228" y="24">Av</text>
      </g>
      <g data-s="2">
        <g id="le-eig1" stroke="var(--ok,#1e6f43)" stroke-dasharray="6 4" stroke-width="2">
          <line x1="94" y1="316" x2="152" y2="258"></line>
          <line x1="152" y1="258" x2="210" y2="200"></line>
          <line x1="210" y1="200" x2="268" y2="142"></line>
          <line x1="268" y1="142" x2="326" y2="84"></line>
        </g>
        <g id="le-eig2" stroke="var(--info,#1e4e79)" stroke-dasharray="6 4" stroke-width="2">
          <line x1="94" y1="84" x2="152" y2="142"></line>
          <line x1="152" y1="142" x2="210" y2="200"></line>
          <line x1="210" y1="200" x2="268" y2="258"></line>
          <line x1="268" y1="258" x2="326" y2="316"></line>
        </g>
        <text class="th" id="le-snap" x="210" y="381" text-anchor="middle">特征方向检验</text>
      </g>
      <g data-s="3">
        <rect x="394" y="54" width="222" height="288" rx="10" fill="var(--surface,#fff)" stroke="var(--border-bright,#8a8175)" stroke-width="1.6"></rect>
        <text class="th" x="505" y="92">归一化幂迭代</text>
        <g id="le-traj"></g>
        <text class="ts" id="le-tmsg" x="505" y="316" text-anchor="middle">当前方向</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>特征向量 v 必须非零且 Av = λv。正、负特征值分别对应同向与反向，零特征值对应零像。实对称矩阵不同特征值的特征向量正交。</figcaption>
  <ol class="ve-cap">
    <li>左图以同一比例画 v 与 Av。夹角很小只代表接近共线，零像要另判。此处四个矩阵都可逆。</li>
    <li>这里的二阶 Jordan 块只有一条特征线。逆时针旋转 90° 的特征值为 ±i，实平面上没有特征线，旋转 180° 则每条过原点的直线都不变。</li>
    <li>右图每步归一化。对角化后若存在唯一的最大模特征值且初值在其特征子空间的分量非零，迭代方向才有相应保证。负主特征值会使朝向交替。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="le-type">类型: —</span>
  <span class="pill" id="le-ang-r">输入角 θ = {angle}°</span>
  <span class="pill" id="le-diff">夹角差 |∠(v, Av)| = —</span>
  <span class="pill" id="le-lams">特征值: —</span>
</div>"""
    js = (
        "(function(){var sp=document.getElementById('le-preset'),sa=document.getElementById('le-ang'),sk=document.getElementById('le-k'),"
        "bp=document.getElementById('le-play'),av=document.getElementById('le-av'),kv=document.getElementById('le-kv'),"
        "kt=document.getElementById('le-k-t'),kd=document.getElementById('le-k-d'),kl=document.getElementById('le-k-l'),"
        "lv=document.getElementById('le-v'),lav=document.getElementById('le-av-vec'),vl=document.getElementById('le-vlbl'),"
        "avl=document.getElementById('le-avlbl'),e1=document.getElementById('le-eig1'),e2=document.getElementById('le-eig2'),"
        "sn=document.getElementById('le-snap'),tj=document.getElementById('le-traj'),tm=document.getElementById('le-tmsg'),"
        "o1=document.getElementById('le-type'),o2=document.getElementById('le-ang-r'),o3=document.getElementById('le-diff'),"
        "o4=document.getElementById('le-lams'),btn=document.getElementById('le-reset'),pr="
        + _js_str(preset)
        + ";"
        "function sync(){if(!sp)return;sp.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===pr?'true':'false');});}"
        "var NS=(document.querySelector('svg')||{}).namespaceURI||'';function mk(t,at){var e=document.createElementNS(NS,t);for(var k in at)e.setAttribute(k,String(at[k]));return e;}"
        "var M={"
        "sym_ortho:{m:[[2,1],[1,2]],name:(inEnglish?'Orthogonal axes':'实对称正交轴'),lam:(inEnglish?'λ₁=3, λ₂=1 (orthogonal)':'λ₁=3, λ₂=1 (正交)'),l1:[1,1],l2:[1,-1]},"
        "oblique:{m:[[2,1],[0,1]],name:(inEnglish?'Oblique axes':'一般斜特征轴'),lam:(inEnglish?'λ₁=2, λ₂=1 (oblique)':'λ₁=2, λ₂=1 (斜交)'),l1:[1,0],l2:[1,-1]},"
        "shear_defective:{m:[[2,1],[0,2]],name:(inEnglish?'Defective Jordan block':'缺陷 Jordan 块'),lam:(inEnglish?'λ=2 (double, one axis)':'λ=2 (二重,仅1根轴)'),l1:[1,0],l2:null},"
        "complex_rot:{m:[[0,-1],[1,0]],name:(inEnglish?'Quarter-turn':'复特征值旋转'),lam:(inEnglish?'λ=±i (no real axis)':'λ=±i (无实特征轴)'),l1:null,l2:null}};"
        "function drawLine(el,vec,col){if(!el)return;while(el.firstChild)el.removeChild(el.firstChild);if(!vec){el.style.display='none';return;}el.style.display='inline';"
        "var n=Math.hypot(vec[0],vec[1]),ux=vec[0]/n,uy=vec[1]/n,R=136;"
        "for(var s=0;s<4;s++){var t1=-R+(2*R)*s/4,t2=-R+(2*R)*(s+1)/4;"
        "el.appendChild(mk('line',{x1:(210+ux*t1).toFixed(1),y1:(200-uy*t1).toFixed(1),x2:(210+ux*t2).toFixed(1),y2:(200-uy*t2).toFixed(1),stroke:col,'stroke-dasharray':'6 4','stroke-width':'2'}));}}"
        "function upd(){var ang=sa?+sa.value:45,k=sk?+sk.value:1;"
        "if(av)av.textContent=ang+'°';if(kv)kv.textContent=String(k);"
        "var cfg=M[pr]||M.sym_ortho,mat=cfg.m,rad=ang*Math.PI/180,vx=Math.cos(rad),vy=Math.sin(rad);"
        "var ax=mat[0][0]*vx+mat[0][1]*vy,ay=mat[1][0]*vx+mat[1][1]*vy;"
        "var ox=210,oy=200,sc=46,an=Math.hypot(ax,ay);"
        "var vxE=ox+vx*sc,vyE=oy-vy*sc,axE=ox+ax*sc,ayE=oy-ay*sc;"
        "if(lv){lv.setAttribute('x2',vxE.toFixed(1));lv.setAttribute('y2',vyE.toFixed(1));}"
        "vl.textContent='v = ('+vx.toFixed(2)+', '+vy.toFixed(2)+')';"
        "if(lav){while(lav.firstChild)lav.removeChild(lav.firstChild);for(var q=0;q<4;q++){var xA=ox+(axE-ox)*q/4,yA=oy+(ayE-oy)*q/4,xB=ox+(axE-ox)*(q+1)/4,yB=oy+(ayE-oy)*(q+1)/4;var ln=mk('line',{x1:xA.toFixed(1),y1:yA.toFixed(1),x2:xB.toFixed(1),y2:yB.toFixed(1),stroke:'var(--accent,#b6572b)','stroke-width':'3.2'});if(q===3)ln.setAttribute('marker-end','url(#le-ah-acc)');lav.appendChild(ln);}}"
        "avl.textContent='Av = ('+ax.toFixed(2)+', '+ay.toFixed(2)+')';"
        "drawLine(e1,cfg.l1,'var(--ok,#1e6f43)');drawLine(e2,cfg.l2,'var(--info,#1e4e79)');"
        "var wedge=vx*ay-vy*ax,diff=(Math.atan2(Math.abs(wedge),vx*ax+vy*ay)*180/Math.PI).toFixed(3);"
        "var aligned=Math.abs(wedge)<1e-12;"
        "if(sn){sn.textContent=pr==='complex_rot'?(inEnglish?'No real eigenline':'无实特征轴 (旋转90°)'):(aligned?(inEnglish?'Input on an eigenline':'输入沿特征方向'):(inEnglish?'Image off the input line':'此方向与像不共线'));sn.setAttribute('fill',aligned?'var(--ok,#1e6f43)':'var(--accent,#b6572b)');}"
        "while(tj&&tj.firstChild)tj.removeChild(tj.firstChild);"
        "if(tj){var cx=505,cy=200,tx=vx,ty=vy;tj.appendChild(mk('circle',{cx:cx,cy:cy,r:'62',fill:'none',stroke:'var(--border-bright,#8a8175)','stroke-dasharray':'4 4'}));"
        "for(var s=0;s<=k;s++){var px=cx+tx*62,py=cy-ty*62;"
        "tj.appendChild(mk('line',{x1:cx,y1:cy,x2:px.toFixed(1),y2:py.toFixed(1),stroke:s===k?'var(--accent,#b6572b)':'var(--info,#1e4e79)','stroke-opacity':s===k?'1':'0.4','stroke-width':s===k?'3':'1.5'}));"
        "var nx=mat[0][0]*tx+mat[0][1]*ty,ny=mat[1][0]*tx+mat[1][1]*ty,nn=Math.hypot(nx,ny)||1;tx=nx/nn;ty=ny/nn;}}"
        "if(tm)tm.textContent=pr==='complex_rot'?(inEnglish?'Period four':'四步回到初始方向'):aligned?(inEnglish?'Same eigenline':'沿初始特征方向'):pr==='shear_defective'?(inEnglish?'Toward the sole eigenline':'向唯一特征线靠近'):(inEnglish?'Toward the leading line':'向主特征线靠近');"
        "if(kt)kt.textContent=cfg.name;if(kd)kd.textContent=diff+'°';if(kl)kl.textContent=cfg.lam;"
        "if(o1)o1.textContent='A = [['+mat[0].join(', ')+'], ['+mat[1].join(', ')+']]';if(o2)o2.textContent=(inEnglish?'Input θ =  ':'输入角 θ = ')+ang+'°';"
        "if(o3)o3.textContent=(inEnglish?'Angle ∠(v, Av) =  ':'夹角差 |∠(v, Av)| = ')+diff+'°';if(o4)o4.textContent=(inEnglish?'Spectrum  ':'特征值: ')+cfg.lam;}"
        "if(sp)sp.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;pr=b.getAttribute('data-val')||'sym_ortho';sync();upd();});"
        "if(bp)bp.addEventListener('click',function(){if(sk){var nxt=Math.min(8,(+sk.value)+1);sk.value=String(nxt);upd();}});"
        "[sa,sk].forEach(function(el){if(el)el.addEventListener('input',upd);});"
        "if(btn)btn.addEventListener('click',function(){pr="
        + _js_str(preset)
        + ";if(sa)sa.value='"
        + str(angle)
        + "';if(sk)sk.value='"
        + str(k_iter)
        + "';sync();upd();});sync();upd();})();"
    )
    return _doc(
        register="instrument",
        title="特征方向对齐与幂迭代方向轨迹仪",
        subtitle="旋转输入向量寻找 Av=λv 共线特征轴，对比正交、斜交、Jordan 缺陷与复旋转",
        body_html=body,
        script_js=_bilingual_script(
            js,
            lesson=params,
            labels=["Matrix", "Input θ", "Power k"],
            texts={
                "head title, .kit-head h1": "Eigenvectors and power iteration",
                ".kit-sub": "Rotate a unit vector to find Av = λv. Compare orthogonal and oblique eigenlines, a Jordan block and a quarter-turn.",
                '#le-preset [data-val="sym_ortho"]': "Symmetric",
                '#le-preset [data-val="oblique"]': "Oblique",
                '#le-preset [data-val="shear_defective"]': "Jordan block",
                '#le-preset [data-val="complex_rot"]': "Quarter-turn",
                "#le-play": "Advance +1",
                "#le-reset": "Reset",
                ".lk-kpi > span": [
                    "Structure",
                    "Angle ∠(v, Av)",
                    "Spectrum",
                ],
                "svg title": "Invariant lines and the directions of successive powers",
                "desc": "Compare v with its image Av. Repeated normalization may yield alignment or continued rotation.",
                "#le-snap": "Test for an eigenline",
                'text[x="505"][y="92"]': "Normalized iterates",
                "#le-tmsg": "Current direction",
                "figcaption": "An eigenvector v is nonzero and satisfies Av = λv. Positive and negative eigenvalues preserve and reverse direction, respectively. A zero eigenvalue gives the zero image. Eigenvectors of a real symmetric matrix with distinct eigenvalues are orthogonal.",
                "summary": "Key ideas",
                ".ve-cap > li": [
                    "The two vectors on the left share a scale. A small angle need not mean exact alignment. A zero image needs a separate test. All four matrices here are invertible.",
                    "The Jordan block has a single eigenline. A quarter-turn has eigenvalues ±i and no real eigenline. A half-turn preserves every line through the origin.",
                    "The right panel normalizes at each step. For a diagonalizable matrix, convergence to a dominant eigenline is guaranteed if the leading eigenvalue is unique in modulus and the starting vector has a nonzero component there. A negative leading eigenvalue alternates the orientation.",
                ],
                "#le-type": "Type —",
                "#le-ang-r": "Input θ = 45°",
                "#le-diff": "Angle ∠(v, Av) = —",
                "#le-lams": "Spectrum —",
            },
            aria={
                "#le-preset": "Choose a matrix with a particular eigenstructure",
                "#le-ang": "Rotate the input vector",
                "#le-k": "Change the iteration count",
                "#le-play": "Advance by one iteration",
                "#le-reset": "Reset",
                "svg.ve-svg": "Eigenvector alignment and power iteration",
            },
        ),
    )


def _build_linalg_quad_conic_axes(params: dict[str, Any]) -> str:
    a11 = _safe_float(params.get("a11"), 2.0, -3.0, 3.0)
    a12 = _safe_float(params.get("a12"), 1.0, -2.5, 2.5)
    a22 = _safe_float(params.get("a22"), 2.0, -3.0, 3.0)
    tx_mode = _safe_str(params.get("tx_mode"), "ortho")
    if tx_mode not in ("ortho", "congruence"):
        tx_mode = "ortho"
    i11, i12, i22 = (int(round(v * 10)) for v in (a11, a12, a22))
    body = f"""<section class="ctrl-bar">
  <label for="lq-a11"><i class="lk-var">a</i><sub>11</sub>: <strong id="lq-v11">{a11:.1f}</strong>
    <input id="lq-a11" class="lk-slider" type="range" min="-30" max="30" value="{i11}" aria-label="调整二次型系数 a11">
  </label>
  <label for="lq-a12"><i class="lk-var">a</i><sub>12</sub> (交叉项半值): <strong id="lq-v12">{a12:.1f}</strong>
    <input id="lq-a12" class="lk-slider" type="range" min="-25" max="25" value="{i12}" aria-label="调整矩阵非对角元 a12">
  </label>
  <label for="lq-a22"><i class="lk-var">a</i><sub>22</sub>: <strong id="lq-v22">{a22:.1f}</strong>
    <input id="lq-a22" class="lk-slider" type="range" min="-30" max="30" value="{i22}" aria-label="调整二次型系数 a22">
  </label>
  <div id="lq-tx" class="lk-seg" role="radiogroup" aria-label="变换类型">
    <button type="button" id="lq-ortho" value="ortho" data-val="ortho" aria-pressed="{"true" if tx_mode == "ortho" else "false"}" aria-label="正交旋转变换">正交旋转 x=Qy</button>
    <button type="button" id="lq-cong" value="congruence" data-val="congruence" aria-pressed="{"true" if tx_mode == "congruence" else "false"}" aria-label="一般合同变换">一般合同 x=Cy</button>
  </div>
  <button type="button" id="lq-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="lq-a12-r">矩阵元 a₁₂ (交叉项/2) = {a12:.1f}</span>
  <span class="lk-kpi" id="lq-minors">顺序主子式 Δ₁={a11:.1f}, Δ₂={a11 * a22 - a12 * a12:.2f}</span>
  <span class="lk-kpi" id="lq-lams">特征值</span>
  <span class="lk-kpi" id="lq-inertia">惯性指数</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 600 450" role="img" aria-label="二次型等值曲线、主轴正交旋转与惯性指数图">
      <title>二次型主轴正交化与惯性指数分类</title>
      <desc>光滑二次型等高线族、旋转正交主轴与 (λ1, λ2) 惯性指数双色标尺</desc>
      {_defs_4layer("lqca")}
      <rect width="600" height="450" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="600" height="450" rx="10" fill="url(#lqca-dots)"/>
      <line x1="36" y1="215" x2="344" y2="215" stroke="var(--border-bright)" stroke-width="1.3" marker-end="url(#lqca-ah-txt)"/>
      <line x1="190" y1="380" x2="190" y2="48" stroke="var(--border-bright)" stroke-width="1.3" marker-end="url(#lqca-ah-txt)"/>
      <g data-s="1">
        <g id="lq-curves"></g>
        <text class="ts lk-halo" id="lq-expr" x="190" y="418" text-anchor="middle">二次型</text>
      </g>
      <g data-s="2">
        <line id="lq-ax1" x1="95" y1="310" x2="285" y2="120" stroke="var(--accent)" stroke-dasharray="5 3" stroke-width="2"/>
        <line id="lq-ax2" x1="95" y1="120" x2="285" y2="310" stroke="var(--info)" stroke-dasharray="5 3" stroke-width="2"/>
        <text class="ve-el lk-halo" id="lq-def" x="190" y="26" text-anchor="middle">定性判别</text>
      </g>
      <g data-s="3">
        <rect x="364" y="42" width="212" height="366" rx="8" fill="var(--bg)" fill-opacity="0.58" stroke="var(--border-bright)" stroke-width="1.4"/>
        <text class="th lk-halo" id="lq-mtitle" x="470" y="74" text-anchor="middle">正交旋转 x = Qy</text>
        <path id="lq-canon" fill="none" stroke="var(--accent)" stroke-width="2.2" d="M430 165"/>
        <text class="ts lk-halo" id="lq-c1" x="470" y="253" text-anchor="middle">对角形</text>
        <text class="ve-el lk-halo" id="lq-c2" x="470" y="288" text-anchor="middle">惯性指数</text>
        <line x1="470" y1="314" x2="470" y2="380" stroke="var(--border-bright)" stroke-dasharray="3 3"/>
        <rect id="lq-lam1-b" x="470" y="324" width="60" height="16" rx="3" fill="var(--ok)" fill-opacity="0.65"/>
        <rect id="lq-lam2-b" x="470" y="352" width="25" height="16" rx="3" fill="var(--info)" fill-opacity="0.65"/>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>实对称矩阵的非对角元是交叉项系数的一半。左图等值线取绝对值 0.6、1、2，正定、秩一半正定或不定时取正值，负定或负半定时取负值。零型的零等值集是全平面。</figcaption>
  <ol class="ve-cap">
    <li>二阶实对称矩阵正定当且仅当两个顺序主子式均为正。行列式为零时仍须区分半正定、半负定和零型。</li>
    <li>右图画绝对值为 1 的同号等值线，两幅图各自等比缩放。先按特征向量作正交旋转 Q，条长显示原特征值相对大小，向左为负。</li>
    <li>合同模式将 Q 中每个非零特征值对应的列再除以该特征值绝对值的平方根。所得 C 可逆，系数变成 1、−1 或 0，正负惯性指数不变。</li>
  </ol>
</figure>"""
    js = _interactive(
        r"""
  const [aa,bb,dd]=['11','12','22'].map(k=>numeric('lq-a'+k));
  const a=aa/10,b=bb/10,d=dd/10;
  text('lq-v11',fmt(a,1));text('lq-v12',fmt(b,1));text('lq-v22',fmt(d,1));
  const det=(aa*dd-bb*bb)/100,trace=(aa+dd)/10,delta=Math.hypot(a-d,2*b);
  const l1=det===0?Math.max(trace,0):(trace+delta)/2;
  const l2=det===0?Math.min(trace,0):(trace-delta)/2;
  const p=Number(l1>0)+Number(l2>0),q=Number(l1<0)+Number(l2<0);
  const kind=p===2?(inEnglish?'Positive definite':'正定'):q===2?(inEnglish?'Negative definite':'负定'):p*q?(inEnglish?'Indefinite':'不定'):p?(inEnglish?'Positive semidefinite, rank 1':'半正定（秩一）'):q?(inEnglish?'Negative semidefinite, rank 1':'半负定（秩一）'):(inEnglish?'Zero form':'零型');
  const angle=.5*Math.atan2(2*b,a-d),c=Math.cos(angle),s=Math.sin(angle);
  set('lq-ax1',{x1:190-130*c,y1:215+130*s,x2:190+130*c,y2:215-130*s});
  set('lq-ax2',{x1:190+130*s,y1:215+130*c,x2:190-130*s,y2:215-130*c});
  function curves(u,v,c,s,X,Y,R,levels){
    if(!u && !v) return '';
    const nz=[u,v].filter(t=>t!==0).map(Math.abs);
    const smallest=Math.min(...nz);
    const scale=R*Math.sqrt(smallest/Math.max(...levels));
    const point=(x,y)=>[X+scale*(c*x-s*y),Y-scale*(s*x+c*y)].join(',');
    let path='';
    for(const level of levels){
      const rx=u?Math.sqrt(level/Math.abs(u)):0,ry=v?Math.sqrt(level/Math.abs(v)):0;
      if(u*v>0){
        for(let i=0;i<=128;i++){
          const t=i*Math.PI/64;
          path+=(i?'L':'M')+point(rx*Math.cos(t),ry*Math.sin(t));
        }
        path+='Z';
      }else if(u*v<0){
        for(const sign of [-1,1]){
          for(let i=-48;i<=48;i++){
            const t=i/54;
            path+=(i===-48?'M':'L')+point(sign*rx*Math.cosh(t),ry*Math.sinh(t));
          }
        }
      }else{
        for(const sign of [-1,1]){
          const h=R/scale;
          path+='M'+(u?point(sign*rx,-h):point(-h,sign*ry));
          path+='L'+(u?point(sign*rx,h):point(h,sign*ry));
        }
      }
    }
    return path;
  }
  const degenerate=p+q===0, panel=el('lq-curves');
  panel.replaceChildren();
  if(!degenerate){
    const path=document.createElementNS(panel.namespaceURI,'path');
    path.setAttribute('d',curves(l1,l2,c,s,190,215,p*q?77:p+q===1?96:141,[.6,1,2]));
    path.setAttribute('stroke',p?'var(--accent)':'var(--info)');
    path.setAttribute('stroke-width','1.8');
    path.setAttribute('fill','none');panel.append(path);
  }
  const orth=mode==='ortho',k1=orth?l1:Math.sign(l1),k2=orth?l2:Math.sign(l2);
  set('lq-canon',{d:curves(k1,k2,1,0,470,156,p*q?35:p+q===1?42:60,[1])});
  const term=(n,power,places)=>(n<0?' − ':' + ')+fmt(Math.abs(n),places)+power;
  text('lq-def',kind);text('lq-expr',fmt(a,1)+'x₁²'+term(2*b,'x₁x₂',1)+term(d,'x₂²',1));
  text('lq-mtitle',orth?(inEnglish?'Rotation x = Qy':'正交旋转 x = Qy'):(inEnglish?'Congruence x = Cy':'一般合同 x = Cy'));
  text('lq-c1',fmt(k1,4)+'y₁²'+term(k2,'y₂²',4));
  text('lq-c2','p = '+p+', q = '+q+', z = '+(2-p-q));
  const norm=Math.max(Math.abs(l1),Math.abs(l2))||1;
  for(const [i,t] of [[1,l1],[2,l2]]){
    const width=80*Math.abs(t)/norm;
    set('lq-lam'+i+'-b',{width,x:t>=0?470:470-width,fill:t>=0?'var(--ok)':'var(--risk)'});
  }
  text('lq-a12-r','a₁₂ = '+fmt(b,1));
  text('lq-minors','Δ₁ = '+fmt(a,1)+', Δ₂ = '+fmt(det));
  text('lq-lams','λ₁ ≈ '+fmt(l1,4)+', λ₂ ≈ '+fmt(l2,4));
  text('lq-inertia','(p, q) = ('+p+', '+q+') · '+kind);
"""
    )
    return _doc(
        register="paper",
        title="二次型主轴正交化与惯性指数分类器",
        subtitle="调节二次型矩阵元与非对角元 a₁₂，对比正交旋转保特征值与合同变换保惯性指数",
        body_html=body,
        script_js=_bilingual_script(
            js,
            lesson=params,
            labels=["a₁₁", "a₁₂", "a₂₂"],
            texts={
                "head title, .kit-head h1": "Principal axes and inertia of quadratic forms",
                ".kit-sub": "Compare preservation of eigenvalues by orthogonal similarity with preservation of inertia by congruence.",
                "#lq-ortho": "Rotation x=Qy",
                "#lq-cong": "Congruence x=Cy",
                "#lq-reset": "Reset",
                "#lq-a12-r": "a₁₂ = 1.0",
                "#lq-minors": "Leading minors Δ₁=2.0, Δ₂=3.00",
                "#lq-lams": "Eigenvalues",
                "#lq-inertia": "Inertia",
                "svg title": "Principal axes and inertia",
                "desc": "Level sets and principal axes, with bars showing signed eigenvalues",
                "#lq-expr": "Quadratic form",
                "#lq-def": "Classification",
                "#lq-mtitle": "Rotation x = Qy",
                "#lq-c1": "Diagonal form",
                "#lq-c2": "Inertia",
                "figcaption": "For a symmetric matrix the off-diagonal entry is half the cross coefficient. The left panel shows levels of magnitude 0.6, 1 and 2. Use negative levels for negative definite or rank-one negative semidefinite forms, and positive levels otherwise. For the zero form the entire plane is the zero level set.",
                "summary": "Key ideas",
                ".ve-cap > li": [
                    "A real symmetric 2 by 2 matrix is positive definite exactly when both leading principal minors are positive. If its determinant vanishes, distinguish positive or negative semidefiniteness from the zero form.",
                    "The right panel uses a level of magnitude 1 with the same sign. Each plot has its own uniform scale. Q rotates to eigenvector coordinates. The bars show relative eigenvalue magnitudes, with negative values extending left.",
                    "For each nonzero eigenvalue, divide the corresponding column of Q by the square root of its absolute value. The resulting C is invertible. The new coefficients are 1, −1 or 0 and the inertia is unchanged.",
                ],
            },
            aria={
                "#lq-a11": "Adjust entry a₁₁",
                "#lq-a12": "Adjust entry a₁₂",
                "#lq-a22": "Adjust entry a₂₂",
                "#lq-tx": "Change of variables",
                "#lq-ortho": "Rotate the axes",
                "#lq-cong": "Use a general congruence",
                "#lq-reset": "Reset",
                "svg.ve-svg": "Level sets, orthogonal axes and inertia of a quadratic form",
            },
        ),
    )


def _build_linalg_det_cofactor_volume(
    params: dict[str, Any],
    *,
    doc_fn: Callable[..., str] = _doc,
) -> str:
    mode = str(params.get("mode", "shear")).strip()
    if mode not in ("volume", "shear", "cofactor"):
        mode = "shear"
    k_v = _safe_float(params.get("k"), 1.2, -2.0, 2.0)
    c_v = _safe_float(params.get("c"), 1.0, 0.2, 2.0)
    row_v = _safe_int(params.get("row"), 1, 1, 3)
    ki, ci = int(round(k_v * 100)), int(round(c_v * 100))
    body = f"""<section class="ctrl-bar">
  {_seg_group_extra("ldv-mode", "选择行列式几何与展开模式", [("volume", "有向面积/体积"), ("shear", "剪切保体积"), ("cofactor", "按行余子式展开")], mode)}
  {_slider("ldv-k", "剪切 <i>k</i>", "ldv-kv", f"{k_v:.2f}", -200, 200, ki, "调整剪切或底面纵坐标 k")}
  {_slider("ldv-c", "缩放 <i>c</i>", "ldv-cv", f"{c_v:.2f}", 20, 200, ci, "调整横向尺度 c")}
  {_slider("ldv-row", "展开行 <i>i</i>", "ldv-rv", str(row_v), 1, 3, row_v, "选择拉普拉斯按行展开行号")}
  <button type="button" id="ldv-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="readout lk-kpi-bar">
  <span class="pill lk-kpi" id="ldv-k1">det(A) = —</span>
  <span class="pill lk-kpi" id="ldv-k2">体积缩放 |det| = —</span>
  <span class="pill lk-kpi" id="ldv-k3">定向: —</span>
  <span class="pill lk-kpi" id="ldv-k4">展开行 i —</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 600 450" role="img" aria-label="行列式有向面积、剪切不变性与按行余子式展开图">
      <title>行列式剪切等积变形与 3x3 拉普拉斯按行余子式展开</title>
      <desc>左侧展示剪切与缩放下平行四边形与单位高度棱柱投影的有向面积与符号翻转，右侧高亮 3x3 行列式按第 i 行展开余子式</desc>
      {_defs_4layer_extra("ldv", 600, 450)}
      <g data-s="1">
        <line x1="34" y1="235" x2="344" y2="235" stroke="var(--border-bright)" marker-end="url(#ldv-ah-t)"/>
        <line x1="147" y1="392" x2="147" y2="73" stroke="var(--border-bright)" marker-end="url(#ldv-ah-t)"/>
        <polygon id="ldv-unit" points="147,235 192,235 192,190 147,190" fill="none" stroke="var(--border-bright)" stroke-dasharray="4 3"/>
        <line id="ldv-shear-g" x1="38" y1="190" x2="340" y2="190" stroke="var(--ok)" stroke-width="1.2" stroke-dasharray="4 3"/>
        <polygon id="ldv-para" points="147,235 192,235 246,190 201,190" fill="url(#ldv-wash-i)" stroke="var(--info)" stroke-width="2"/>
        <path id="ldv-top" fill="none" d="" stroke="var(--accent)" stroke-dasharray="4 2" stroke-width="1.6"/>
        <line id="ldv-v1" x1="147" y1="235" x2="192" y2="235" stroke="var(--accent)" stroke-width="2.4" marker-end="url(#ldv-ah-a)"/>
        <line id="ldv-v2" x1="147" y1="235" x2="201" y2="190" stroke="var(--info)" stroke-width="2.4" marker-end="url(#ldv-ah-i)"/>
        <text class="ve-el lk-halo" id="ldv-det-lbl" x="188" y="44" text-anchor="middle">有向面积</text>
        <text class="ts" id="ldv-scale" x="188" y="422" text-anchor="middle">虚线为单位正方形</text>
      </g>
      <g data-s="2">
        <rect x="372" y="34" width="204" height="366" rx="10" fill="var(--surface)" stroke="var(--border-bright)" stroke-width="1.2"/>
        <text class="th" x="474" y="62" text-anchor="middle">3×3 按行余子式展开</text>
        <rect id="ldv-rband" x="394" y="84" width="160" height="32" rx="6" fill="url(#ldv-wash-a)" stroke="var(--accent)" stroke-width="1.3"/>
        <g id="ldv-mat"></g>
        <text class="ts" id="ldv-exp1" x="474" y="226" text-anchor="middle">展开符号</text>
        <text class="ve-el" id="ldv-exp2" x="474" y="353" text-anchor="middle">三阶行列式</text>
        <text class="ts" id="ldv-exp3" x="474" y="266" text-anchor="middle">代数余子式</text>
        <text class="ts" id="ldv-exp4" x="474" y="308" text-anchor="middle">三项贡献</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>左侧用两列张成平行四边形。右侧是另一道三阶展开例题，行列式给出单位立方体的有向体积倍率。上方指标对应所选模式。</figcaption>
  <ol class="ve-cap">
    <li>剪切时左图两列为 (c, 0) 与 (k, 1)，顶边平移不改变高，行列式为 c。第三个模式保留这幅图作比较。</li>
    <li>体积模式把底面两列改为 (c, 0) 与 (1, k)，棱柱高为 1。行列式为 ck，负值表示反向，等于零时退化。</li>
    <li>右图逐行显示符号、代数余子式和各项乘积。展开结果与行号无关，任意异行的元素与这一行的代数余子式对应相乘再求和为零。</li>
  </ol>
</figure>"""
    js = _interactive(
        r"""
  const k=numeric('ldv-k')/100,c=numeric('ldv-c')/100,i=numeric('ldv-row')-1;
  text('ldv-kv',fmt(k));text('ldv-cv',fmt(c));text('ldv-rv',i+1);
  const volume=mode==='volume',x=volume?1:k,y=volume?k:1;
  const pos=(x,y)=>[147+45*x,235-45*y];
  const box=[pos(0,0),pos(c,0),pos(c+x,y),pos(x,y)],top=box.map(([u,v])=>[u+31,v-34]);
  const area=c*y;
  set('ldv-para',{points:box.join(' '),fill:area<0?'url(#ldv-wash-r)':'url(#ldv-wash-i)',stroke:area<0?'var(--risk)':'var(--info)'});
  set('ldv-v1',{x2:box[1][0],y2:box[1][1],'marker-end':c<.4?'none':'url(#ldv-ah-a)'});
  set('ldv-v2',{x2:box[3][0],y2:box[3][1]});
  set('ldv-top',{d:volume?'M'+top.join(' L')+' Z'+box.map((p,j)=>'M'+p+' L'+top[j]).join(' '):''});
  el('ldv-shear-g').style.display=volume?'none':'inline';
  text('ldv-det-lbl',(volume?(inEnglish?'Signed volume ck =  ':'有向体积 ck = '):(inEnglish?'Signed area c =  ':'有向面积 c = '))+fmt(area,4));
  const M=[[2,k,0],[1,c,1],[0,1,2]],g=el('ldv-mat');
  g.replaceChildren();
  set('ldv-rband',{y:84+34*i});
  M.forEach((row,h)=>row.forEach((v,j)=>{
    const t=document.createElementNS(g.namespaceURI,'text');
    t.setAttribute('class',h===i?'ve-el':'t');
    t.setAttribute('x',422+j*52);t.setAttribute('y',105+h*34);
    t.setAttribute('text-anchor','middle');t.textContent=Number(v.toFixed(2));g.append(t);
  }));
  const cof=M[i].map((v,j)=>{
    const [t,u]=M.filter((r,h)=>h!==i).map(row=>row.filter((x,k)=>k!==j));
    return ((i+j)%2?-1:1)*(t[0]*u[1]-t[1]*u[0]);
  });
  const terms=cof.map((v,j)=>v*M[i][j]);
  const sum=Math.round(terms.reduce((a,b)=>a+b,0)*100)/100;
  text('ldv-exp1','i = '+(i+1)+(i===1?'   −   +   −':'   +   −   +'));
  text('ldv-exp2','det(M) = '+fmt(sum));
  text('ldv-exp3','Cᵢⱼ   '+cof.map(t=>fmt(t)).join('  '));
  text('ldv-exp4','mᵢⱼ Cᵢⱼ   '+terms.map(t=>fmt(t)).join('  '));
  const det=mode==='cofactor'?sum:area;
  text('ldv-k1',(mode==='cofactor'?'det(M) = ':'det = ')+fmt(det,4));
  text('ldv-k2','|det| = '+fmt(Math.abs(det),4));
  text('ldv-k3',det>0?(inEnglish?'Preserved':'保持定向'):det<0?(inEnglish?'Reversed':'反转定向'):(inEnglish?'Degenerate':'退化'));
  text('ldv-k4','i = '+(i+1));
"""
    )
    return doc_fn(
        register="blueprint",
        title="行列式有向面积/体积、剪切不变性与余子式展开",
        subtitle="直观感受剪切等积不变性、负行列式定向翻转与 3×3 拉普拉斯按行展开",
        body_html=body,
        script_js=_bilingual_script(
            js,
            lesson=params,
            labels=["Shear k", "Scale c", "Row i"],
            texts={
                "head title, .kit-head h1": "Signed area, volume, shear and cofactors",
                ".kit-sub": "Compare area under shear and orientation reversal with a 3 by 3 row expansion.",
                '#ldv-mode [data-val="volume"]': "Signed volume",
                '#ldv-mode [data-val="shear"]': "Shear",
                '#ldv-mode [data-val="cofactor"]': "Row expansion",
                "#ldv-reset": "Reset",
                "#ldv-k2": "Volume scale |det| = —",
                "#ldv-k3": "Orientation —",
                "#ldv-k4": "Row i —",
                "svg title": "Volume under shear and Laplace expansion",
                "desc": "The left panel shows a parallelogram or a unit-height prism in projection. The right highlights a cofactor expansion along row i.",
                "#ldv-det-lbl": "Signed area",
                "#ldv-scale": "Dashed unit square",
                'text[x="474"][y="62"]': "Row expansion",
                "#ldv-exp1": "Signs",
                "#ldv-exp2": "Determinant",
                "#ldv-exp3": "Cofactors",
                "#ldv-exp4": "Three products",
                "figcaption": "Two columns span the parallelogram on the left. The independent example on the right has a determinant giving the signed volume scale of a unit cube. The top line follows the selected mode.",
                "summary": "Key ideas",
                ".ve-cap > li": [
                    "Under shear, the left columns are (c, 0) and (k, 1). The top edge slides without changing the height, so the determinant stays c. Row expansion keeps this plot for comparison.",
                    "In volume mode the base columns are (c, 0) and (1, k), and the prism height is 1. Its determinant ck reverses orientation when negative and gives zero volume when zero.",
                    "Each row shows signs, cofactors and products. Every row gives the same determinant. Pairing the cofactors with the entries of a different row gives a sum of zero.",
                ],
            },
            aria={
                "#ldv-mode": "Select a geometry or expansion mode",
                "#ldv-k": "Adjust the shear or height parameter k",
                "#ldv-c": "Change the row scale c",
                "#ldv-row": "Select a row for Laplace expansion",
                "#ldv-reset": "Reset",
                "svg.ve-svg": "Signed area, shear and row expansion",
            },
        ),
    )


def _build_linalg_block_matrix_inverse(
    params: dict[str, Any],
    *,
    doc_fn: Callable[..., str] = _doc,
) -> str:
    mode = str(params.get("mode", "anti_inv")).strip()
    if mode not in ("mul", "diag_inv", "anti_inv", "adj"):
        mode = "anti_inv"
    step_v = _safe_int(params.get("step"), 2, 1, 4)
    body = f"""<section class="ctrl-bar">
  {_seg_group_extra("lbm-mode", "选择分块矩阵与伴随模式", [("mul", "分块乘法"), ("diag_inv", "准对角求逆"), ("anti_inv", "副对角换位求逆"), ("adj", "伴随矩阵 AA*=|A|E")], mode)}
  {_slider("lbm-step", "推导步进", "lbm-sv", str(step_v), 1, 4, step_v, "分步高亮块映射关系")}
  <button type="button" id="lbm-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="readout lk-kpi-bar">
  <span class="pill lk-kpi" id="lbm-k1">—</span>
  <span class="pill lk-kpi" id="lbm-k2">—</span>
  <span class="pill lk-kpi" id="lbm-k3">—</span>
  <span class="pill lk-kpi" id="lbm-k4">—</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="分块矩阵乘法、准对角求逆、副对角换位与伴随矩阵图解">
      <title>2×2 分块矩阵结构映射与副对角换位求逆可视化</title>
      <desc>展示分块矩阵子块 A,B,C,D 在乘法、求逆换位与伴随缩放下的结构对应线</desc>
      {_defs_4layer_extra("lbm", 640, 400)}
      <g data-s="1">
        <rect x="44" y="74" width="204" height="204" rx="8" fill="var(--surface)" stroke="var(--border-bright)" stroke-width="1.5"/>
        <line x1="146" y1="74" x2="146" y2="278" stroke="var(--border-bright)" stroke-dasharray="4 3" stroke-width="1.2"/>
        <line x1="44" y1="176" x2="248" y2="176" stroke="var(--border-bright)" stroke-dasharray="4 3" stroke-width="1.2"/>
        <rect id="lbm-L1" x="50" y="80" width="90" height="90" rx="6" fill="url(#lbm-wash-i)" stroke="var(--info)"/>
        <rect id="lbm-L2" x="152" y="80" width="90" height="90" rx="6" fill="url(#lbm-wash-a)" stroke="var(--accent)"/>
        <rect id="lbm-L3" x="50" y="182" width="90" height="90" rx="6" fill="url(#lbm-wash-o)" stroke="var(--ok)"/>
        <rect id="lbm-L4" x="152" y="182" width="90" height="90" rx="6" fill="url(#lbm-wash-i)" stroke="var(--border)"/>
        <text class="t lk-halo" fill="var(--text)" id="lbm-lt1" x="95" y="132" text-anchor="middle">0</text>
        <text class="ve-el lk-halo" fill="var(--accent)" id="lbm-lt2" x="197" y="132" text-anchor="middle">A</text>
        <text class="ve-el lk-halo" fill="var(--accent)" id="lbm-lt3" x="95" y="234" text-anchor="middle">B</text>
        <text class="t lk-halo" fill="var(--text)" id="lbm-lt4" x="197" y="234" text-anchor="middle">0</text>
      </g>
      <g data-s="2">
        <path id="lbm-arc1" d="M248 125 C310 125, 325 234, 386 234" fill="none" stroke="var(--accent)" stroke-width="2.2" marker-end="url(#lbm-ah-a)"/>
        <path id="lbm-arc2" d="M248 234 C310 234, 325 125, 386 125" fill="none" stroke="var(--ok)" stroke-width="2.2" marker-end="url(#lbm-ah-o)"/>
        <text class="th lk-halo" id="lbm-mid" x="318" y="48" text-anchor="middle">副对角求逆必换位!</text>
      </g>
      <g data-s="3">
        <rect x="392" y="74" width="204" height="204" rx="8" fill="var(--surface)" stroke="var(--border-bright)" stroke-width="1.5"/>
        <line x1="494" y1="74" x2="494" y2="278" stroke="var(--border-bright)" stroke-dasharray="4 3" stroke-width="1.2"/>
        <line x1="392" y1="176" x2="596" y2="176" stroke="var(--border-bright)" stroke-dasharray="4 3" stroke-width="1.2"/>
        <rect id="lbm-R1" x="398" y="80" width="90" height="90" rx="6" fill="url(#lbm-wash-i)" stroke="var(--border)"/>
        <rect id="lbm-R2" x="500" y="80" width="90" height="90" rx="6" fill="url(#lbm-wash-o)" stroke="var(--ok)"/>
        <rect id="lbm-R3" x="398" y="182" width="90" height="90" rx="6" fill="url(#lbm-wash-a)" stroke="var(--accent)"/>
        <rect id="lbm-R4" x="500" y="182" width="90" height="90" rx="6" fill="url(#lbm-wash-i)" stroke="var(--border)"/>
        <text class="t lk-halo" fill="var(--text)" id="lbm-rt1" x="443" y="132" text-anchor="middle">0</text>
        <text class="ve-el lk-halo" fill="var(--accent)" id="lbm-rt2" x="545" y="132" text-anchor="middle">B<tspan dy="-0.35em" font-size="0.72em">-1</tspan></text>
        <text class="ve-el lk-halo" fill="var(--accent)" id="lbm-rt3" x="443" y="234" text-anchor="middle">A<tspan dy="-0.35em" font-size="0.72em">-1</tspan></text>
        <text class="t lk-halo" fill="var(--text)" id="lbm-rt4" x="545" y="234" text-anchor="middle">0</text>
        <text class="ts" id="lbm-foot" x="320" y="346" text-anchor="middle">乘回核验</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>推导步进按行依次标出右图四个位置。乘法模式中，右图为左图矩阵右乘分块阵后的积，右因子第一行是 X、Y，第二行是 Z、W。</figcaption>
  <ol class="ve-cap">
    <li>左阵每个块列的宽度须等于右阵对应块行的高度。相乘时保留因子次序。</li>
    <li>两种求逆模式都取可逆方阵 A、B，阶数可以不同。主对角块原位取逆，副对角块取逆再交换位置。比较乘回后的对角项。</li>
    <li>伴随模式用标量组成的二阶矩阵 A，右图为经典伴随阵 A*。恒等式 AA* = det(A) E 对奇异阵也成立。一般分块阵不能直接套标量换位公式。</li>
  </ol>
</figure>"""
    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + "var ss=document.getElementById('lbm-step'),sv=document.getElementById('lbm-sv'),"
        "lt1=document.getElementById('lbm-lt1'),lt2=document.getElementById('lbm-lt2'),lt3=document.getElementById('lbm-lt3'),lt4=document.getElementById('lbm-lt4'),"
        "rt1=document.getElementById('lbm-rt1'),rt2=document.getElementById('lbm-rt2'),rt3=document.getElementById('lbm-rt3'),rt4=document.getElementById('lbm-rt4'),"
        "a1=document.getElementById('lbm-arc1'),a2=document.getElementById('lbm-arc2'),mdTxt=document.getElementById('lbm-mid'),ft=document.getElementById('lbm-foot'),"
        "k1=document.getElementById('lbm-k1'),k2=document.getElementById('lbm-k2'),k3=document.getElementById('lbm-k3'),k4=document.getElementById('lbm-k4'),"
        "rst=document.getElementById('lbm-reset');"
        "function upd(){var md=_gs('lbm-mode','anti_inv'),st=ss?+ss.value:2;if(sv)sv.textContent=st;"
        "var cfg={mul:{L:['A','B','C','D'],R:['AX+BZ','AY+BW','CX+DZ','CY+DW'],arc1:'M248 125 L386 125',arc2:'M248 234 L386 234',mid:(inEnglish?'Block row times block column':'分块左行 × 右列维度相容'),f:'× [[X, Y], [Z, W]]',k2:(inEnglish?'Match inner dimensions':'按对应宽高分块'),k3:(inEnglish?'Multiply in order':'动作: 按行乘列')},"
        "diag_inv:{L:['A','0','0','B'],R:['A⁻¹','0','0','B⁻¹'],arc1:'M248 125 L386 125',arc2:'M248 234 L386 234',mid:(inEnglish?'Invert diagonal blocks in place':'准对角阵原位直接取逆'),f:'diag(A,B)⁻¹ = diag(A⁻¹, B⁻¹)',k2:(inEnglish?'det(A) ≠ 0 and det(B) ≠ 0':'可逆条件: |A|≠0 且 |B|≠0'),k3:(inEnglish?'Invert each diagonal block':'动作: 主对角子块原位取逆')},"
        "anti_inv:{L:['0','A','B','0'],R:['0','B⁻¹','A⁻¹','0'],arc1:'M248 125 C310 125,325 234,386 234',arc2:'M248 234 C310 234,325 125,386 125',mid:(inEnglish?'Invert and swap the off-diagonal blocks':'副对角求逆必交叉换位!'),f:(inEnglish?'Check AA⁻¹=E, BB⁻¹=E':'左乘校验: AA⁻¹=E, BB⁻¹=E'),k2:(inEnglish?'det(A) ≠ 0 and det(B) ≠ 0':'可逆条件: |A|≠0 且 |B|≠0'),k3:(inEnglish?'Exchange A⁻¹ and B⁻¹':'动作: A⁻¹ 与 B⁻¹ 交叉换位')},"
        "adj:{L:['a','b','c','d'],R:['d','−b','−c','a'],arc1:'M248 125 C310 100,325 100,386 125',arc2:'M248 234 C310 260,325 260,386 234',mid:'A → A*',f:'AA* = (ad − bc) E',k2:(inEnglish?'2 by 2, singular allowed':'二阶例子，允许奇异'),k3:(inEnglish?'Swap diagonal and negate off-diagonal':'交换对角元，其余取相反数')}};"
        "var c=cfg[md]||cfg.anti_inv;"
        "for(var i=1;i<=4;i++){var box=document.getElementById('lbm-R'+i);"
        "box.setAttribute('stroke-width',i===st?'3':'1');box.setAttribute('stroke',i===st?'var(--accent)':'var(--border-bright)');}"
        "k1.textContent=md==='mul'?(inEnglish?'Product at right':'右图为积'):md==='adj'?(inEnglish?'Adjugate at right':'右图为伴随阵'):(inEnglish?'Inverse at right':'右图为逆阵');"
        "[lt1,lt2,lt3,lt4].forEach(function(el,idx){if(el)el.textContent=c.L[idx];});"
        "[rt1,rt2,rt3,rt4].forEach(function(el,idx){if(el)el.textContent=c.R[idx];});"
        "if(a1){a1.setAttribute('d',c.arc1);a1.setAttribute('stroke-width',st>=2?'2.6':'1.5');}"
        "if(a2){a2.setAttribute('d',c.arc2);a2.setAttribute('stroke-width',st>=3?'2.6':'1.5');}"
        "if(mdTxt)mdTxt.textContent=c.mid;if(ft)ft.textContent=c.f+'     ('+(st>2?2:1)+', '+(st%2?1:2)+') → '+c.R[st-1];"
        "if(k2)k2.textContent=c.k2;if(k3)k3.textContent=c.k3;if(k4)k4.textContent=(inEnglish?'Step  ':'阶段: ')+st+' / 4';}"
        "_bs('lbm-mode',upd);if(ss){ss.addEventListener('input',upd);ss.addEventListener('change',upd);}"
        f"if(rst)rst.addEventListener('click',function(){{_ss('lbm-mode','{mode}');if(ss)ss.value='{step_v}';upd();}});upd();}})();"
    )
    return doc_fn(
        register="paper",
        title="分块矩阵乘法、准对角/副对角求逆与伴随矩阵",
        subtitle="以连线箭头高亮副对角分块阵求逆换位法则与 AA*=|A|E 伴随恒等式",
        body_html=body,
        script_js=_bilingual_script(
            js,
            lesson=params,
            labels=["Step"],
            texts={
                "head title, .kit-head h1": "Block multiplication, inverses and the adjugate",
                ".kit-sub": "Compare the swap in an anti-diagonal inverse with the adjugate identity AA* = det(A) E.",
                '#lbm-mode [data-val="mul"]': "Multiply",
                '#lbm-mode [data-val="diag_inv"]': "Diagonal",
                '#lbm-mode [data-val="anti_inv"]': "Anti-diagonal",
                '#lbm-mode [data-val="adj"]': "Adjugate",
                "#lbm-reset": "Reset",
                "svg title": "Two by two block layouts and inverse matrices",
                "desc": "Follow each block through a product, inversion or adjugate identity.",
                "#lbm-mid": "Swap the off-diagonal blocks",
                "#lbm-foot": "Multiply to check",
                "figcaption": "The steps highlight the four positions in the right panel in row order. In multiplication mode, the right panel shows the product of the left matrix with the matrix whose rows are X, Y and Z, W.",
                "summary": "Key ideas",
                ".ve-cap > li": [
                    "Each block-column width on the left must match the corresponding block-row height on the right. Preserve factor order.",
                    "For both inverses, A and B are invertible square matrices, possibly of different sizes. Invert diagonal blocks in place. Invert and swap anti-diagonal blocks. Check the diagonal of the product.",
                    "The adjugate example uses a 2 by 2 matrix A of scalars. The right panel shows the classical adjugate A*. Even singular matrices satisfy AA* = det(A) E. The scalar swapping formula does not extend to arbitrary blocks.",
                ],
            },
            aria={
                "#lbm-mode": "Choose a block operation or the adjugate",
                "#lbm-step": "Highlight the next block",
                "#lbm-reset": "Reset",
                "svg.ve-svg": "Block multiplication, inversion and adjugates",
            },
        ),
    )


def _build_linalg_gram_schmidt_proj(
    params: dict[str, Any],
    *,
    doc_fn: Callable[..., str] = _doc,
) -> str:
    mode = str(params.get("mode", "gs")).strip()
    if mode not in ("gs", "lstsq"):
        mode = "gs"
    theta_v = _safe_int(params.get("theta"), 52, 20, 150)
    step_v = _safe_int(params.get("step"), 3, 1, 3)
    by_v = _safe_float(params.get("by"), 1.2, -1.2, 2.0)
    by_i = int(round(by_v * 100))
    body = f"""<section class="ctrl-bar">
  {_seg_group_extra("lgs-mode", "选择正交化与最小二乘模式", [("gs", "Gram-Schmidt 正交化"), ("lstsq", "最小二乘正交投影")], mode)}
  {_slider("lgs-theta", "参数角 &theta;", "lgs-tv", f"{theta_v}°", 20, 150, theta_v, "调整角度参数 theta")}
  {_slider("lgs-step", "步进 1→3", "lgs-sv", str(step_v), 1, 3, step_v, "分步显示投影减法与单位化")}
  {_slider("lgs-by", "目标高 <i>b</i><sub>y</sub>", "lgs-bv", f"{by_v:.2f}", -120, 200, by_i, "调整最小二乘目标向量高度")}
  <button type="button" id="lgs-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="readout lk-kpi-bar">
  <span class="pill lk-kpi" id="lgs-k1">—</span>
  <span class="pill lk-kpi" id="lgs-k2">—</span>
  <span class="pill lk-kpi" id="lgs-k3">—</span>
  <span class="pill lk-kpi" id="lgs-k4">—</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 600 450" role="img" aria-label="施密特正交化逐步减投影与最小二乘垂直投影图">
      <title>Gram-Schmidt 正交化直角锁定与最小二乘残差向量 e⊥Col(A)</title>
      <desc>展示从斜向量减去投影分量得到精确正交基及目标向量向列空间正交投影</desc>
      {_defs_4layer_extra("lgs", 600, 450)}
      <g data-s="1">
        <line id="lgs-sub" x1="32" y1="250" x2="370" y2="250" stroke="var(--info)" opacity="0.26" stroke-width="6"/>
        <line x1="32" y1="250" x2="370" y2="250" stroke="var(--border-bright)" marker-end="url(#lgs-ah-t)"/>
        <line x1="190" y1="391" x2="190" y2="42" stroke="var(--border-bright)" marker-end="url(#lgs-ah-t)"/>
        <circle id="lgs-uc" cx="190" cy="250" r="90" fill="none" stroke="var(--border-bright)" stroke-dasharray="3 3"/>
      </g>
      <g data-s="2">
        <line id="lgs-a1" x1="190" y1="250" x2="360" y2="250" stroke="var(--info)" stroke-width="2.4" marker-end="url(#lgs-ah-i)"/>
        <line id="lgs-a2" x1="190" y1="250" x2="290" y2="155" stroke="var(--text-2)" stroke-width="2" stroke-dasharray="5 3" marker-end="url(#lgs-ah-t)"/>
        <line id="lgs-proj" x1="190" y1="250" x2="290" y2="250" stroke="var(--warn)" stroke-width="2.2" marker-end="url(#lgs-ah-t)"/>
        <line id="lgs-drop" x1="290" y1="155" x2="290" y2="250" stroke="var(--accent)" stroke-width="1.6" stroke-dasharray="4 3"/>
        <line id="lgs-b2" x1="190" y1="250" x2="190" y2="155" stroke="var(--accent)" stroke-width="2.6" marker-end="url(#lgs-ah-a)"/>
        <polyline id="lgs-rt" points="184,250 184,286 190,286" fill="none" stroke="var(--ok)" stroke-width="2"/>
        <circle id="lgs-halo-c" cx="190" cy="250" r="16" fill="url(#lgs-halo)"/>
      </g>
      <g data-s="3">
        <rect x="381" y="84" width="200" height="260" rx="10" fill="var(--surface)" stroke="var(--border)"/>
        <text class="ve-el lk-halo" id="lgs-la1" x="481" y="139" text-anchor="middle" style="fill:var(--info)">α₁</text>
        <text class="ts lk-halo" id="lgs-la2" x="481" y="190" text-anchor="middle">α₂</text>
        <text class="ve-el lk-halo" id="lgs-lb2" x="481" y="292" text-anchor="middle">正交分量</text>
        <text class="ts lk-halo" id="lgs-lproj" x="481" y="241" text-anchor="middle" style="fill:var(--warn)">投影</text>
        <text class="th lk-halo" id="lgs-tag" x="300" y="426" text-anchor="middle">正交投影</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>两种模式都向 α₁ = (19/11, 0) 张成的直线投影。正交化的第二列 α₂ = 1.5(cos θ, sin θ)。最小二乘模式取 A 仅含第一列，目标 b = (1.5 cos θ, bᵧ)，此时 θ 只控制横坐标。</figcaption>
  <ol class="ve-cap">
    <li>先求投影 p = kα₁，其中 k 是目标与 α₁ 的内积除以 α₁ 的模长平方。再相减取正交分量，最后检查单位化或法方程。</li>
    <li>正交化时，β₂ = α₂ − p。只有非零的正交向量才能归一，这里的角度范围排除了共线。虚线圆的半径为 1。</li>
    <li>最小二乘解为 k，残差 e = b − p 满足 Aᵀe = 0。当 bᵧ 为零时恰有精确解，这时不画残差方向。</li>
  </ol>
</figure>"""
    js = _interactive(
        r"""
  const th=numeric('lgs-theta'),st=numeric('lgs-step'),by=numeric('lgs-by')/100;
  const rad=th*Math.PI/180,gs=mode==='gs',norm=gs&&st===3;
  const x=th===90?0:1.5*Math.cos(rad),y=gs?1.5*Math.sin(rad):by;
  const k=11*x/19,u=190+90*x,v=250-90*y;
  text('lgs-tv',th+'°');text('lgs-sv',st);text('lgs-bv',fmt(by));
  set('lgs-a1',{x2:190+90*(norm?1:19/11)});
  set('lgs-a2',{x2:u,y2:v,'marker-end':Math.hypot(x,y)>.16?'url(#lgs-ah-t)':'none'});
  set('lgs-proj',{x2:u,'marker-end':Math.abs(x)>.16?'url(#lgs-ah-t)':'none'});
  set('lgs-drop',{x1:u,y1:v,x2:u,y2:250});
  const o=gs?190:u,t=norm?160:v;
  set('lgs-b2',{x1:o,y1:250,x2:o,y2:t,'marker-end':Math.abs(t-250)>14?'url(#lgs-ah-a)':'none'});
  const h=Math.min(13,Math.abs(250-t)/2),sgn=y<0?1:-1;
  set('lgs-rt',{points:[[o+h,250],[o+h,250+sgn*h],[o,250+sgn*h]].join(' ')});
  set('lgs-halo-c',{cx:o,cy:250});
  for(const [id,show] of [['b2',st>=2&&y!==0],['rt',st>=2&&y!==0],['uc',norm],['sub',!gs],['halo-c',st===3]]){
    el('lgs-'+id).style.display=show?'inline':'none';
  }
  text('lgs-la1',norm?'q₁ = (1, 0)':'α₁ = (19/11, 0)');
  text('lgs-la2',(gs?'α₂':'b')+' ≈ ('+fmt(x,3)+', '+fmt(y,3)+')');
  text('lgs-lproj','p ≈ ('+fmt(x,3)+', 0)');
  text('lgs-lb2',norm?'q₂ = (0, 1)':(gs?'β₂':'e')+' ≈ (0, '+fmt(y,3)+')');
  text('lgs-tag',st===1?(inEnglish?'Project onto the first column':'向第一列投影'):st===2?(inEnglish?'Subtract the projection':'减去投影分量'):gs?(inEnglish?'Orthonormal basis':'标准正交基'):y===0?(inEnglish?'Exact solution':'精确解'):'Aᵀe = 0');
  text('lgs-k1',gs?'β₁ · β₂ = 0':'Aᵀe = 0');
  text('lgs-k2',(gs?'k ≈ ':'x̂ ≈ ')+fmt(k,4));
  text('lgs-k3',(gs?'‖β₂‖ ≈ ':'‖e‖ = ')+fmt(Math.abs(y),4));
  text('lgs-k4',st+' / 3');
"""
    )
    return doc_fn(
        register="blueprint",
        title="施密特正交化过程与最小二乘正交投影",
        subtitle="分步呈现减去投影分量后内积归零的直角锁定，以及最小二乘残差 e ⊥ Col(A)",
        body_html=body,
        script_js=_bilingual_script(
            js,
            lesson=params,
            labels=["Angle θ", "Step 1→3", "Target bᵧ"],
            texts={
                "head title, .kit-head h1": "Gram–Schmidt and least squares",
                ".kit-sub": "Subtract a projection, then compare orthogonal vectors with a least-squares residual.",
                '#lgs-mode [data-val="gs"]': "Gram–Schmidt",
                '#lgs-mode [data-val="lstsq"]': "Least squares",
                "#lgs-reset": "Reset",
                "svg title": "Orthogonalization and the residual e ⊥ Col(A)",
                "desc": "Remove the parallel component or project the target onto the column space.",
                "#lgs-lb2": "Normal part",
                "#lgs-lproj": "Projection",
                "#lgs-tag": "Orthogonal projection",
                "figcaption": "Both modes project onto the line spanned by α₁ = (19/11, 0). For Gram–Schmidt take α₂ = 1.5(cos θ, sin θ). For least squares, A has only the first column and b = (1.5 cos θ, bᵧ). Here θ controls only the horizontal coordinate.",
                "summary": "Key ideas",
                ".ve-cap > li": [
                    "Compute p = kα₁ by dividing the inner product of the target and α₁ by the squared norm of α₁. Subtract p, then normalize or check the normal equations.",
                    "For Gram–Schmidt, β₂ = α₂ − p. Normalize only nonzero vectors. The angle range excludes collinearity. The dashed circle has radius 1.",
                    "The least-squares solution k gives e = b − p with Aᵀe = 0. There is an exact solution when bᵧ is zero, and the zero residual then has no direction.",
                ],
            },
            aria={
                "#lgs-mode": "Choose orthogonalization or least squares",
                "#lgs-theta": "Change the angle parameter",
                "#lgs-step": "Inspect projection, subtraction and normalization",
                "#lgs-by": "Adjust the height of the target vector",
                "#lgs-reset": "Reset",
                "svg.ve-svg": "Gram–Schmidt and orthogonal projection",
            },
        ),
    )
