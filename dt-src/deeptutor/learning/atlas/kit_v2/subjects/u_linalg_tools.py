"""Shared interaction handlers and authored captions for linear algebra experiments."""

from __future__ import annotations

import json
from typing import Any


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
const sliders = Array.from(document.querySelectorAll('input.lk-slider'));
const group = document.querySelector('.lk-seg');
const initial = group.querySelector('button[aria-pressed="true"]').getAttribute('data-val');
let mode = initial;
function draw(){
  for (const b of group.querySelectorAll('button')) b.setAttribute('aria-pressed',String(b.getAttribute('data-val')===mode));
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
  if(b){mode=b.getAttribute('data-val');draw();}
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
