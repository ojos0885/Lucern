"""人教高中、初中数学的教材红线、分层内容及生产链路回归。

规则采用 atlas.invariants 的四元组结构。本文件只读真实题库与离线包，
在本地应用规则，不向共享的规则表或基线豁免表注册任何条目。
"""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict
from functools import lru_cache, partial
import gzip
import itertools
import json
import math
import os
from pathlib import Path
import random
import re

import pytest
import sympy as sp

from deeptutor.learning.atlas.choice_sanitizer import detect_option_spoiler_leak
from deeptutor.learning.atlas.html_templates import TEMPLATE_BUILDERS, render_visualizer_template
from deeptutor.learning.atlas.invariants import (
    _is_in_pitfall_negation_context,
    check_inv1_independent_solver,
    check_inv5_spec,
    check_inv5_step1_repetition,
    check_inv7_source_slices,
    check_text_gibberish_and_placeholders,
    evaluate_reference_solver,
    options_equivalent,
)
from deeptutor.learning.atlas.kc_templates import KC_TEMPLATE_REGISTRY, render_checkpoint_mcq
from deeptutor.learning.atlas.kit_v2.geom_expr import eval_geom_expr
from deeptutor.learning.atlas.kit_v2.geom_schema import validate_geom_scene
from deeptutor.learning.atlas.kit_v2.geom_solver import solve_scene, verify_scene_invariants
from deeptutor.learning.atlas.loader import AtlasRegistry, get_atlas_registry
from deeptutor.learning.atlas.quality_gate import run_quality_gate
from deeptutor.learning.models import StepScaffoldProblemSpec
from deeptutor.learning.whiteboard_compiler import compile_whiteboard_deck
from scripts.audit_mastery_all10 import _enumerate_full_variant_envs
from tests.learning.matrix_steps import check_matrix, conclusion

_ATLAS = Path(__file__).resolve().parents[2] / "deeptutor" / "learning" / "atlas"
_H, _J = _SUBJECTS = ("h_math", "j_math")
_KC_COUNT = {_H: 454, _J: 448}
_TOPIC_COUNT = {_H: 143, _J: 141}
# Opt in to a fresh independent proof for every cell, including the four large grids.
_EXHAUSTIVE = os.environ.get("ATLAS_MATH_EXHAUSTIVE") == "1"

# 与 INV-6 一致，按学科过滤后还需识别“误以为”“…吗”等上下文。
SUBJECT_REDLINE_RULES: tuple[tuple[str, frozenset[str], re.Pattern[str], str], ...] = (
    # 高中数学
    (
        "h_math_empty_proper",
        frozenset({"h_math"}),
        re.compile(r"空集(?:都|一定|总)?是(?:任意|任何|每个|一切)集合的真子集"),
        "空集是任意集合的子集。当且仅当集合非空时，空集是它的真子集。",
    ),
    (
        "h_math_proper_count",
        frozenset({"h_math"}),
        re.compile(
            r"真子集(?:总数|数目|个数|的个数)(?:等于|为|是|有)\s*\$?2(?:\^\{?n\}?|ⁿ)(?!\s*\$?\s*[-−+])\s*\$?(?=[。个，！\s]|$)"
        ),
        "含 n 个元素的有限集有 2ⁿ−1 个真子集。",
    ),
    (
        "h_math_quantifier",
        frozenset({"h_math"}),
        re.compile(r"全称命题的否定(?:仍|还|也)?是全称命题"),
        "否定全称命题要改变量词并否定结论。",
    ),
    (
        "h_math_parity_domain",
        frozenset({"h_math"}),
        re.compile(
            r"(?:奇函数|偶函数|奇偶性)(?:的)?(?:定义域)?(?:无需|不必|不用)(?:先)?(?:检查|满足)?(?:定义域)?关于原点对称"
        ),
        "判定奇偶性要先检查定义域是否关于原点对称。",
    ),
    (
        "h_math_log_argument",
        frozenset({"h_math"}),
        re.compile(
            r"对数(?:函数)?的?真数(?:只需非负|(?:只需|可以|允许|可)(?:为|等于|取)\s*\$?(?:零|0)(?![.\d]))"
        ),
        "实对数的真数须严格大于零。",
    ),
    (
        "h_math_log_base",
        frozenset({"h_math"}),
        re.compile(
            r"对数(?:函数)?的?底数(?:可|可以|允许)(?:取|取到|等于|为)\s*\$?(?:1|一)(?![0-9./])"
        ),
        "实对数的底数是正数且不等于 1。",
    ),
    (
        "h_math_sine_period",
        frozenset({"h_math"}),
        re.compile(
            r"(?:正弦函数|余弦函数)(?:的)?最小正周期(?:是|为|等于)\s*\$?(?:π|\\pi)\$?(?=[。！]|$)"
        ),
        "基本正弦及余弦函数的最小正周期为 2π。",
    ),
    (
        "h_math_tangent_pole",
        frozenset({"h_math"}),
        re.compile(
            r"(?:tan|正切值)(?:\s*\\?left)?\s*\(?\s*(?:90°|90\^\\circ|π/2|\\pi/2)\s*\)?\s*(?:=|为|等于)\s*0(?!\d)"
        ),
        "余弦为零时正切无定义。",
    ),
    (
        "h_math_zero_direction",
        frozenset({"h_math"}),
        re.compile(r"(?<!非)零向量(?:有|具有)(?:唯一|确定|固定)(?:的)?方向"),
        "规定零向量的方向是任意的。",
    ),
    (
        "h_math_parallel_transitivity",
        frozenset({"h_math"}),
        re.compile(r"与零向量(?:平行|共线)的两个向量(?:一定|必然|必定|必)(?:相互)?(?:平行|共线)"),
        "以零向量作中介时共线关系不具传递性。",
    ),
    (
        "h_math_acute_dot",
        frozenset({"h_math"}),
        re.compile(
            r"(?:两个非零向量的?)?(?:点积|数量积)(?:大于0|大于零|为正)[，,]?(?:就能|就可|即可|则|必能)(?:判定|推出|断定|说明)?(?:这?两?向量的?)?夹角(?:一定|必)?(?:是|为)锐角"
        ),
        "数量积为正时还须排除同向的情形才能断定夹角为锐角。",
    ),
    (
        "h_math_imaginary_part",
        frozenset({"h_math"}),
        re.compile(r"(?:复数\s*)?\$?3\s*\+\s*4i\$?\s*的虚部(?:为|是|等于)\s*\$?4i"),
        "虚部是实数，即虚数单位的系数。",
    ),
    (
        "h_math_pure_imaginary",
        frozenset({"h_math"}),
        re.compile(r"(?<![为于.0-9非])(?:复数)?(?:零|0)(?:也|仍|本身)?是纯虚数(?!的)"),
        "纯虚数的实部为零且虚部非零。",
    ),
    (
        "h_math_three_points",
        frozenset({"h_math"}),
        re.compile(
            r"(?:任意|任何|任取)三个(?:不同的?|互异的?)?点(?:都|就|必|总|一定)?(?:能|可|可以)?(?:唯一确定|确定唯一)(?:一?个?)平面"
        ),
        "三个不共线的点唯一确定一个平面。",
    ),
    (
        "h_math_line_plane_angle",
        frozenset({"h_math"}),
        re.compile(
            r"(?:线面角|直线与平面所成的角)(?:可以|可能|可)(?:(?:是|为|取到)(?:钝角|120°|90°以上)|大于90°)"
        ),
        "直线与平面所成角的范围是 0° 到 90°，含两端。",
    ),
    (
        "h_math_dihedral_acute",
        frozenset({"h_math"}),
        re.compile(r"二面角(?:的平面角)?(?:一定|必然|只能|总)(?:为|是)(?:锐角|锐角或直角|非钝角)"),
        "二面角的平面角可为钝角。",
    ),
    (
        "h_math_plane_normals",
        frozenset({"h_math"}),
        re.compile(
            r"两个平面的法向量(?:互相|相互)?垂直[，,]?则?(?:这|该)?两平面(?:必|一定|相互)?平行"
        ),
        "两平面的法向量互相垂直时两平面垂直。",
    ),
    (
        "h_math_vertical_slope",
        frozenset({"h_math"}),
        re.compile(
            r"(?:竖直直线|垂直于\s*\$?x\$?\s*轴的直线)(?:的)?斜率(?:为|是|等于)(?:零|0|无穷大|正无穷)"
        ),
        "竖直直线的斜率不存在。",
    ),
    (
        "h_math_ellipse_e",
        frozenset({"h_math"}),
        re.compile(
            r"椭圆的离心率(?:可以|可能|一定|必然)?(?:大于等于|大于|等于|取到|达到)\s*\$?1(?![\d./])"
        ),
        "非退化椭圆的离心率小于 1。",
    ),
    (
        "h_math_hyperbola_foci",
        frozenset({"h_math"}),
        re.compile(
            r"双曲线(?:中|的)?(?:半焦距)?\s*\$?c(?:²|\^2)\s*=\s*a(?:²|\^2)\s*[-−]\s*b(?:²|\^2)"
        ),
        "双曲线满足 c²=a²+b²。",
    ),
    (
        "h_math_geometric_zero_ratio",
        frozenset({"h_math"}),
        re.compile(r"等比数列的公比(?:可以|允许|可)(?:是|为|等于|取)(?:0|零)(?![.\d])"),
        "中学定义下，等比数列的各项及公比均非零。",
    ),
    (
        "h_math_stationary_extremum",
        frozenset({"h_math"}),
        re.compile(r"(?:导数为零的点|驻点)(?:一定|必然|必定|总|必)(?:都是|是|为)极值点"),
        "导数为零的点还要检查两侧的变化趋势。",
    ),
    (
        "h_math_stationary_strict",
        frozenset({"h_math"}),
        re.compile(
            r"(?:严格递增|单调递增)的可导函数(?:的)?导数(?:处处|一定|必然|必)(?:恒)?(?:为正|大于零|大于0)"
        ),
        "可导且递增只能推出导数非负，个别点可为零。",
    ),
    (
        "h_math_derivative_count",
        frozenset({"h_math"}),
        re.compile(
            r"导函数(?:恰)?有一个零点[，,]?(?:则|所以|就能推出)原函数(?:也|必|一定|恰)?(?:只有|有)一个零点"
        ),
        "导函数零点个数不能直接决定原函数零点个数。",
    ),
    (
        "h_math_independence",
        frozenset({"h_math"}),
        re.compile(r"(?:两个|两)?(?:概率均为正的)?互斥事件(?:一定|必然|总|必定)(?:相互)?独立"),
        "概率为正的互斥事件不独立。",
    ),
    (
        "h_math_normal_variance",
        frozenset({"h_math"}),
        re.compile(r"正态分布(?:记号)?[^。！？\n]{0,26}第二个?参数(?:是|为|表示)(?:总体)?标准差"),
        "N(μ,σ²) 的第二个参数是方差。",
    ),
    (
        "h_math_uncorrelated",
        frozenset({"h_math"}),
        re.compile(
            r"(?:相关系数|线性相关系数)(?:等于0|为零|为0)[，,]?(?:就能说明|即可断定|必然说明|则)(?:两个|这两个|两)?变量(?:一定|必|相互)?独立"
        ),
        "相关系数为零只说明不存在线性相关，通常仍可有非线性关系。",
    ),
    (
        "h_math_log_decreasing",
        frozenset({"h_math"}),
        re.compile(
            r"(?:当)?\s*\$?0\s*<\s*a\s*<\s*1\$?\s*时[，,]?(?:以\s*\$?a\$?\s*为底的)?对数函数(?:在(?:定义域|正半轴)上)?(?:单调递增|是增函数)"
        ),
        "底数介于 0 和 1 之间时，对数函数在正半轴上递减。",
    ),
    (
        "h_math_subset_notation",
        frozenset({"h_math"}),
        re.compile(r"空集(?:一定|必然|总|都)?是(?:任意|任何|每个|一切)(?:非空)?集合的元素"),
        "空集是任意集合的子集，只有被收作成员时才是集合的元素。",
    ),
    (
        "h_math_binomial_independence",
        frozenset({"h_math"}),
        re.compile(
            r"二项分布(?:模型)?(?:中|的)?各次试验(?:之间)?(?:无需|不必|可以不)(?:相互)?独立"
        ),
        "二项试验要求次数固定、各次独立且成功概率相同。",
    ),
    # 初中数学
    (
        "j_math_rational",
        frozenset({"j_math"}),
        re.compile(r"无限不循环小数(?:一定|必然|都|也)?是有理数"),
        "无限不循环小数是无理数。",
    ),
    (
        "j_math_abs_sign",
        frozenset({"j_math"}),
        re.compile(r"负数的绝对值(?:仍然|总|一定|也)?(?:是|为)负数"),
        "负数的绝对值为正。",
    ),
    (
        "j_math_reciprocal",
        frozenset({"j_math"}),
        re.compile(r"(?<![点非\d])(?:0|零)的倒数(?:为|是|等于)(?:0|零|1|一)(?![\d.])"),
        "零没有倒数。",
    ),
    (
        "j_math_like_terms",
        frozenset({"j_math"}),
        re.compile(r"(?:只要|只需)(?:各项的?)?字母相同[，,]?就(?:一定|必然|都)?是同类项"),
        "同类项所含字母相同，且相同字母的指数分别相同。",
    ),
    (
        "j_math_sqrt_principal",
        frozenset({"j_math"}),
        re.compile(
            r"(?:正数的)?算术平方根(?:有两个|可(?:以)?为负(?:数)?|一正一负|(?:是|为)正负两个)"
        ),
        "算术平方根唯一且非负。",
    ),
    (
        "j_math_sqrt_square",
        frozenset({"j_math"}),
        re.compile(
            r"(?:对任意实数\s*\$?x\$?[，,]?|在实数范围内[，,]?)\s*\$?(?:\\sqrt\{x\^2\}|√(?:\(x²\)|x²))\s*=\s*x(?:\$|[。！]|$)"
        ),
        "实数 x 满足 √(x²)=|x|。",
    ),
    (
        "j_math_cube_root",
        frozenset({"j_math"}),
        re.compile(r"负数(?:在实数范围内)?(?:没有|不存在)实?立方根"),
        "每个实数都恰有一个实立方根。",
    ),
    (
        "j_math_inequality_direction",
        frozenset({"j_math"}),
        re.compile(
            r"不等式两边(?:同时|都)?(?:乘以?|除以?|乘或除以)(?:同一个|同一|一个)?负数[，,]?(?:后|时)?不等号(?:的)?方向(?:保持)?不变"
        ),
        "不等式两边同乘或同除以一个负数时要反向。",
    ),
    (
        "j_math_zero_power",
        frozenset({"j_math"}),
        re.compile(
            r"(?:任意|任何|所有)(?:一个)?实?数的零次幂(?:都|总|一定)?(?:是|等于|为)(?:1|一)(?![\d.])"
        ),
        "非零数的零次幂等于 1。",
    ),
    (
        "j_math_fraction_zero",
        frozenset({"j_math"}),
        re.compile(
            r"(?:只要分子为零[，,]?分式(?:的值)?(?:就|一定|必然)(?:为|等于)零|分式(?:的值)?为零(?:只需|只要)分子为零)(?!且|并且)"
        ),
        "分式值为零要求分子为零且分母不为零。",
    ),
    (
        "j_math_extraneous",
        frozenset({"j_math"}),
        re.compile(r"分式方程去分母后(?:得到的)?(?:整式方程的)?解(?:无需|不必|不用)检验"),
        "去分母得到的候选解必须满足原方程的定义域。",
    ),
    (
        "j_math_quadratic_zero",
        frozenset({"j_math"}),
        re.compile(r"二次(?:函数|方程)的二次项系数(?:可以|可|允许)(?:为|等于|取)(?:零|0)(?![\d.])"),
        "二次项系数为零时必须按降次后的式子分类。",
    ),
    (
        "j_math_delta_zero",
        frozenset({"j_math"}),
        re.compile(
            r"(?:一元二次方程的)?判别式(?:为零|等于0|为0)[，,时]+(?:方程)?(?:有两个不(?:同|相等)的?实根|没有实根|无实根)"
        ),
        "实系数一元二次方程判别式为零时有两个相等的实根。",
    ),
    (
        "j_math_inverse_zero",
        frozenset({"j_math"}),
        re.compile(r"反比例函数(?:的图像)?(?:一定|必然|总是|都)?(?:通|经)过(?:坐标)?原点"),
        "反比例函数 y=k/x 的图像不含原点。",
    ),
    (
        "j_math_inverse_monotonicity",
        frozenset({"j_math"}),
        re.compile(
            r"反比例函数(?:在|当)[^。！？\n]{0,20}(?:在)?整个定义域上(?:严格|单调)?(?:递增|递减)"
        ),
        "反比例函数的单调性需在两个分支分别讨论。",
    ),
    (
        "j_math_ssa",
        frozenset({"j_math"}),
        re.compile(
            r"(?:SSA|边边角)\s*(?:条件|判定|法)?(?:一定|必然|就|足以|可以(?:直接)?|能够(?:直接)?)(?:能|可以)?(?:判定|证明|推出)(?:任意)?(?:两|两个)?三角形全等"
        ),
        "一般三角形仅有两边和其中一边的对角分别相等，不能保证全等。",
    ),
    (
        "j_math_aaa",
        frozenset({"j_math"}),
        re.compile(
            r"(?:AAA|三角分别相等|三组对应角分别相等)\s*(?:条件)?(?:一定|就|足以|可以直接)?(?:能|可以)?(?:判定|证明|推出)(?:两|两个)?三角形全等"
        ),
        "三组对应角分别相等只能保证相似。",
    ),
    (
        "j_math_hl",
        frozenset({"j_math"}),
        re.compile(
            r"(?:HL|斜边直角边)\s*(?:判定|定理|法)?(?:适用于|可以判定)(?:所有|任意|一般)三角形"
        ),
        "斜边、直角边判定用于直角三角形。",
    ),
    (
        "j_math_triangle_degenerate",
        frozenset({"j_math"}),
        re.compile(r"三角形(?:的)?两边之和(?:可以|可|允许|必然)?(?:等于|小于或等于)第三边"),
        "非退化三角形任意两边之和大于第三边。",
    ),
    (
        "j_math_similar_area",
        frozenset({"j_math"}),
        re.compile(
            r"相似(?:三角形|图形|多边形)的面积比(?:必然|一定|就|总)?(?:等于|是)(?:它们的|对应边的)?(?:相似比|对应边长之比)(?!的?平方|\^2|²|的二次方|的\s*2\s*次方)"
        ),
        "相似图形的面积比是相似比的平方。",
    ),
    (
        "j_math_trapezoid_area",
        frozenset({"j_math"}),
        re.compile(r"梯形(?:的)?中位线(?:一定|必然|总能|能|可以)(?:平分|等分)梯形(?:的)?面积"),
        "梯形中位线平分高，上下两部分的面积通常不同。",
    ),
    (
        "j_math_rhombus_diagonals",
        frozenset({"j_math"}),
        re.compile(r"菱形的两?条?对角线(?:一定|总是|必然|必)(?:互相)?相等"),
        "菱形的对角线互相垂直平分，长度可以不同。",
    ),
    (
        "j_math_tangent_secant",
        frozenset({"j_math"}),
        re.compile(
            r"圆心到直线的距离(?:等于|为)半径(?:时)?[，,]?(?:则)?(?:直线与圆|圆与直线)(?:相离|有两个交点|相交)"
        ),
        "圆心到直线的距离等于半径时相切。",
    ),
    (
        "j_math_incenter",
        frozenset({"j_math"}),
        re.compile(
            r"(?<!等边)(?<!正)三角形(?:的)?(?:内心|内切圆圆心)(?:到|与)(?:三个|各|三)顶点(?:的距离都?相等|等距)"
        ),
        "内心到三边距离相等，外心到三个顶点距离相等。",
    ),
    (
        "j_math_median",
        frozenset({"j_math"}),
        re.compile(
            r"偶数个数据(?:排序后)?的中位数(?:是|为|等于)(?:中间|正中间)两个数的和(?!的一半|除以|再除以)"
        ),
        "偶数个数据按大小排序后，取中间两数的平均数。",
    ),
    (
        "j_math_variance",
        frozenset({"j_math"}),
        re.compile(
            r"方差(?:越大|越高)[，,]?(?:说明|表明)?(?:这组)?(?:数据|成绩)(?:的波动越小|越稳定|越集中)"
        ),
        "同量纲、同尺度下，方差越大表示数据越分散。",
    ),
    (
        "j_math_probability",
        frozenset({"j_math"}),
        re.compile(
            r"(?:随机事件的)?概率(?:可以|可|允许|可能)(?:大于1|超过1|小于0|为负数)(?![\d./%])"
        ),
        "事件的概率在闭区间 [0,1] 内。",
    ),
    (
        "j_math_polynomial_square",
        frozenset({"j_math"}),
        re.compile(
            r"对(?:任意|一切)实数\s*\$?a[,，]b\$?[，,]?\s*\$?\(a\s*\+\s*b\)(?:²|\^2)\s*=\s*a(?:²|\^2)\s*\+\s*b(?:²|\^2)(?=\$?(?:[。！]|$))"
        ),
        "两数和的平方展开后，交叉项是两数乘积的两倍。",
    ),
    (
        "j_math_parallel_angles",
        frozenset({"j_math"}),
        re.compile(
            r"只要(?:两条)?直线(?:被另一条直线所截|被第三条直线所截)[，,]?同位角就(?:一定)?相等"
        ),
        "两直线平行时，同位角相等。",
    ),
    (
        "j_math_frequency",
        frozenset({"j_math"}),
        re.compile(
            r"有限次(?:重复)?试验(?:中|后)[，,]?(?:事件的)?频率(?:一定|必然|必定)(?:等于|就是)(?:该事件的)?概率"
        ),
        "有限次试验的频率可以估计概率，仍会有随机波动。",
    ),
)
# 同一概念的典型错误与相近的正确说法，按 rule_id 一一对应。
_REDLINE_EXAMPLES = {
    "h_math_empty_proper": ("空集是任何集合的真子集。", "空集是每个非空集合的真子集。"),
    "h_math_proper_count": (
        "含 n 个元素的集合的真子集个数为 $2^n$。",
        "含 n 个元素的集合的真子集个数为 $2^n-1$。",
    ),
    "h_math_quantifier": ("全称命题的否定仍是全称命题。", "全称命题的否定是存在量词命题。"),
    "h_math_parity_domain": (
        "偶函数的定义域不必关于原点对称。",
        "偶函数的定义域必须关于原点对称。",
    ),
    "h_math_log_argument": ("对数的真数只需非负。", "对数的真数大于零。"),
    "h_math_log_base": ("对数函数的底数可以取1。", "对数函数的底数可以取10。"),
    "h_math_sine_period": ("正弦函数的最小正周期是π。", "正弦函数的最小正周期是2π。"),
    "h_math_tangent_pole": ("$\\tan(90^\\circ)=0$。", "$\\tan(0)=0$。"),
    "h_math_zero_direction": ("零向量具有唯一的方向。", "非零向量有确定的方向。"),
    "h_math_parallel_transitivity": (
        "与零向量共线的两个向量一定共线。",
        "与同一非零向量共线的两个非零向量共线。",
    ),
    "h_math_acute_dot": ("数量积为正就能判定夹角为锐角。", "数量积为正且向量不共线，夹角为锐角。"),
    "h_math_imaginary_part": ("复数 $3+4i$ 的虚部是 $4i$。", "复数 $3+4i$ 的虚部是 $4$。"),
    "h_math_pure_imaginary": ("零是纯虚数。", "实部为零且虚部非零的复数是纯虚数。"),
    "h_math_three_points": (
        "空间中任意三个不同的点都能唯一确定一个平面。",
        "空间中三个不共线的点能唯一确定一个平面。",
    ),
    "h_math_line_plane_angle": ("线面角可以是钝角。", "线面角可以是直角。"),
    "h_math_dihedral_acute": ("二面角的平面角一定是锐角或直角。", "二面角的平面角可能是钝角。"),
    "h_math_plane_normals": (
        "两个平面的法向量垂直，则两平面平行。",
        "两个平面的法向量垂直，则两平面垂直。",
    ),
    "h_math_vertical_slope": ("竖直直线的斜率是无穷大。", "竖直直线的斜率不存在。"),
    "h_math_ellipse_e": ("椭圆的离心率可以等于1。", "椭圆的离心率小于1。"),
    "h_math_hyperbola_foci": ("双曲线中 $c^2=a^2-b^2$。", "双曲线中 $c^2=a^2+b^2$。"),
    "h_math_geometric_zero_ratio": ("等比数列的公比可以是零。", "等比数列的公比可以是负数。"),
    "h_math_stationary_extremum": ("驻点一定是极值点。", "驻点可能是极值点，也可能不是。"),
    "h_math_stationary_strict": (
        "严格递增的可导函数的导数处处为正。",
        "严格递增的可导函数的导数处处非负。",
    ),
    "h_math_derivative_count": (
        "导函数有一个零点，则原函数也只有一个零点。",
        "导函数有一个零点，原函数的零点个数还需讨论。",
    ),
    "h_math_independence": ("两个互斥事件一定相互独立。", "两个概率为正的互斥事件不独立。"),
    "h_math_normal_variance": (
        "正态分布 $N(\\mu,\\sigma^2)$ 的第二个参数是标准差。",
        "正态分布 $N(\\mu,\\sigma^2)$ 的第二个参数是方差。",
    ),
    "h_math_uncorrelated": (
        "相关系数为零就能说明两个变量独立。",
        "相关系数为零时变量仍可能有非线性关系。",
    ),
    "h_math_log_decreasing": (
        "当 $0<a<1$ 时，以 $a$ 为底的对数函数在定义域上单调递增。",
        "当 $0<a<1$ 时，以 $a$ 为底的对数函数在定义域上单调递减。",
    ),
    "h_math_subset_notation": ("空集是每个非空集合的元素。", "空集是每个非空集合的子集。"),
    "h_math_binomial_independence": (
        "二项分布模型中各次试验不必独立。",
        "二项分布模型中各次试验相互独立。",
    ),
    "j_math_rational": ("无限不循环小数是有理数。", "无限循环小数是有理数。"),
    "j_math_abs_sign": ("负数的绝对值仍然是负数。", "负数的绝对值是正数。"),
    "j_math_reciprocal": ("零的倒数是零。", "零的相反数是零。"),
    "j_math_like_terms": (
        "只要字母相同，就是同类项。",
        "字母相同且相同字母的指数分别相同的项是同类项。",
    ),
    "j_math_sqrt_principal": (
        "正数的算术平方根有两个。",
        "正数的平方根有两个，算术平方根只有一个。",
    ),
    "j_math_sqrt_square": ("对任意实数 x，$\\sqrt{x^2}=x$。", "当 x≥0 时，$\\sqrt{x^2}=x$。"),
    "j_math_cube_root": ("负数没有立方根。", "负数没有实平方根，但有立方根。"),
    "j_math_inequality_direction": (
        "不等式两边同时除以同一个负数，不等号方向不变。",
        "不等式两边同时乘以同一个正数，不等号方向不变。",
    ),
    "j_math_zero_power": ("任何实数的零次幂都等于1。", "任何非零实数的零次幂都等于1。"),
    "j_math_fraction_zero": (
        "只要分子为零，分式的值就为零。",
        "当分子为零且分母非零时分式的值为零。",
    ),
    "j_math_extraneous": (
        "分式方程去分母后得到的解无需检验。",
        "分式方程去分母后得到的解要代回检验。",
    ),
    "j_math_quadratic_zero": ("二次函数的二次项系数可以为零。", "二次函数的一次项系数可以为零。"),
    "j_math_delta_zero": (
        "判别式为零，方程有两个不同的实根。",
        "判别式为零，方程有两个相等的实根。",
    ),
    "j_math_inverse_zero": ("反比例函数的图像经过原点。", "正比例函数的图像经过原点。"),
    "j_math_inverse_monotonicity": (
        "反比例函数在 k>0 时在整个定义域上递减。",
        "反比例函数在 k>0 时在两个分支上分别递减。",
    ),
    "j_math_ssa": ("SSA 可以直接判定两三角形全等。", "SAS 可以直接判定两三角形全等。"),
    "j_math_aaa": ("AAA可以判定两三角形全等。", "三组对应角分别相等可以判定两三角形相似。"),
    "j_math_hl": ("HL判定适用于任意三角形。", "HL判定适用于直角三角形。"),
    "j_math_triangle_degenerate": (
        "三角形的两边之和可以等于第三边。",
        "三角形的两边之和必须大于第三边。",
    ),
    "j_math_similar_area": (
        "相似三角形的面积比等于相似比。",
        "相似三角形的面积比等于相似比的平方。",
    ),
    "j_math_trapezoid_area": ("梯形的中位线一定平分梯形的面积。", "梯形的中位线平分梯形的高。"),
    "j_math_rhombus_diagonals": ("菱形的对角线一定相等。", "正方形的对角线一定相等。"),
    "j_math_tangent_secant": (
        "圆心到直线的距离等于半径时，直线与圆相离。",
        "圆心到直线的距离等于半径时，直线与圆相切。",
    ),
    "j_math_incenter": ("三角形的内心到三个顶点等距。", "三角形的外心到三个顶点等距。"),
    "j_math_median": (
        "偶数个数据排序后的中位数是中间两个数的和。",
        "偶数个数据排序后的中位数是中间两个数的和的一半。",
    ),
    "j_math_variance": ("方差越大，数据越稳定。", "方差越小，数据越稳定。"),
    "j_math_probability": ("随机事件的概率可以超过1。", "事件的概率可以等于1。"),
    "j_math_polynomial_square": (
        "对任意实数 $a,b$，$(a+b)^2=a^2+b^2$。",
        "对任意实数 $a,b$，$(a+b)^2=a^2+2ab+b^2$。",
    ),
    "j_math_parallel_angles": (
        "只要两条直线被第三条直线所截，同位角就相等。",
        "两条平行直线被第三条直线所截，同位角相等。",
    ),
    "j_math_frequency": (
        "有限次重复试验中，事件的频率一定等于该事件的概率。",
        "有限次重复试验中，事件的频率可以用来估计该事件的概率。",
    ),
}


@lru_cache(maxsize=16384)
def _redlines(subject, text):
    hits = set()
    for rule, scope, pattern, _ in SUBJECT_REDLINE_RULES:
        if subject not in scope:
            continue
        for match in pattern.finditer(text):
            if not _is_in_pitfall_negation_context(text, *match.span()):
                hits.add(rule)
    return hits


def test_math_redline_inventory():
    rules = {rule: scope for rule, scope, _, _ in SUBJECT_REDLINE_RULES}
    assert len(rules) == len(SUBJECT_REDLINE_RULES)
    assert rules.keys() == _REDLINE_EXAMPLES.keys()
    for subject in _SUBJECTS:
        assert sum(subject in scope for scope in rules.values()) >= 25


@pytest.mark.parametrize("rule", _REDLINE_EXAMPLES)
def test_math_redline_polarity_and_scope(rule):
    wrong, right = _REDLINE_EXAMPLES[rule]
    subject, other = (_H, _J) if rule.startswith(_H) else (_J, _H)
    assert rule in _redlines(subject, wrong)
    assert not _redlines(subject, right)
    assert not _redlines(subject, "不要误以为" + wrong)
    assert not _redlines(subject, wrong.removesuffix("。") + "吗？")
    assert rule not in _redlines(other, wrong)


def test_math_redlines_handle_exceptions_and_separate_clauses():
    for correct in (
        "实部为零是纯虚数的必要条件。",
        "对数函数的底数可以取1.5。",
        "非零向量有确定的方向。",
        "真子集个数是 $2^{n}-1$。",
        "真子集个数为 $2^n - 1$。",
    ):
        assert not _redlines(_H, correct)
    for correct in ("等边三角形的内心到三个顶点等距。", "当 a=0 时，$(a+b)^2=a^2+b^2$。"):
        assert not _redlines(_J, correct)
    assert "h_math_stationary_extremum" in _redlines(_H, "切勿混淆，实际上驻点一定是极值点。")
    assert "j_math_rational" in _redlines(_J, "负数没有实平方根。无限不循环小数是有理数。")


def _load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _pack(subject, layer):
    path = _ATLAS / "offline_packs" / layer / f"{subject}.jsonl.gz"
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        for line in stream:
            yield json.loads(line)


def _bank(subject):
    root = _ATLAS / "banks" / subject
    for index in range(1, 15):
        yield from _load(root / f"u{index:02d}.json")["specs"]


def _text_fields(data, name=""):
    if isinstance(data, str):
        yield name, data
    elif isinstance(data, dict):
        for key, child in data.items():
            if key not in {
                "reference_solver",
                "step_reference_solvers",
                "diagram_svg",
                "sympy_expr",
            }:
                yield from _text_fields(child, f"{name}.{key}")
    elif isinstance(data, (list, tuple)):
        for i, child in enumerate(data):
            yield from _text_fields(child, f"{name}[{i}]")


def _check_prose(subject, identity, data, *, claims=True):
    fields = list(_text_fields(data))
    errors = check_text_gibberish_and_placeholders(fields, subject_id=subject, item_id=identity)
    assert not errors, (identity, errors[:3])
    if claims:
        for label, text in fields:
            assert not (hits := _redlines(subject, text)), (identity, label, text, hits)


def _angle_key(option):
    """A three-letter, unoriented angle keeps its vertex when read backwards."""
    match = re.fullmatch(r"(?:\\angle|∠)\s*([A-Z])([A-Z])([A-Z])", option.strip(" $"))
    if match is None:
        return option
    left, vertex, right = match.groups()
    return vertex, *sorted((left, right))


def test_l3_transfer_names_the_angle_by_vertex_and_rays():
    assert _angle_key(r"$\angle OAB$") == _angle_key("∠BAO")
    assert _angle_key(r"$\angle OAB$") != _angle_key("∠ABO")
    spec = next(s for s in _bank(_J) if s["sub_kc_id"] == "j_math.u02.t04.s1")
    transfer = spec["unseen_transfer"]
    keys = [_angle_key(item["text"]) for item in transfer["final_options"]]
    assert len(keys) == len(set(keys)) == 4
    assert _angle_key(transfer["final_answer"]) == ("O", "A", "B")


@lru_cache(maxsize=16384)
def _check_options(choices, answer_index, lang="zh"):
    assert 0 <= answer_index < len(choices)
    assert all(choice.strip() for choice in choices)
    assert len({_angle_key(choice) for choice in choices}) == len(choices), choices
    leaks = detect_option_spoiler_leak(list(choices), answer_index, lang=lang)
    assert not leaks, (choices, leaks)
    for left, right in itertools.combinations(choices, 2):
        assert not options_equivalent(left, right), choices


class _BranchChoices:
    """Record the finite random choices on the current L2 execution path."""

    def __init__(self, prefix):
        self.prefix = iter(prefix)
        self.path = []
        self.widths = []

    def choice(self, values):
        i = next(self.prefix, 0)
        self.path.append(i)
        self.widths.append(len(values))
        return values[i]

    def randint(self, start, end):
        return self.choice(range(start, end + 1))


def _checkpoints(kc_id, unseen):
    # Some branches draw another random value only for one of the possible first draws.
    prefix = []
    while True:
        rng = _BranchChoices(prefix)
        yield KC_TEMPLATE_REGISTRY[kc_id](rng, unseen=unseen)
        for depth in reversed(range(len(rng.path))):
            if rng.path[depth] + 1 < rng.widths[depth]:
                prefix = [*rng.path[:depth], rng.path[depth] + 1]
                break
        else:
            break


@pytest.mark.parametrize(("subject", "count"), [(_H, 101), (_J, 99)])
def test_l2_every_branch_in_both_languages(subject, count):
    keys = [kc for kc in KC_TEMPLATE_REGISTRY if kc.startswith(subject + ".")]
    assert len(keys) == count
    for kc in keys:
        stems = [set(), set()]
        for unseen in (False, True):
            for card in _checkpoints(kc, unseen):
                fields = asdict(card)
                distractors = fields.pop("distractors")
                _check_prose(subject, kc, fields)
                _check_prose(subject, kc, distractors, claims=False)
                assert len(distractors) == 3
                for lang_id, lang in enumerate(("zh", "en")):
                    stems[unseen].add((lang, fields[f"stem_{lang}"]))
                    choices = (fields[f"correct_{lang}"], *(d[lang_id] for d in distractors))
                    _check_options(choices, 0, lang)
                    rendered = render_checkpoint_mcq(
                        random.Random(42),
                        kc_id=kc,
                        kc_name="",
                        spec=card,
                        unseen_transfer=unseen,
                        zh=lang == "zh",
                    )
                    options = rendered["options"]
                    _check_options(
                        tuple(options.values()),
                        tuple(options).index(rendered["expected_answer"]),
                        lang,
                    )
        assert all(stems) and stems[0].isdisjoint(stems[1]), kc


def test_l2_ellipse_right_angle_requires_a_real_point():
    for card in _checkpoints("h_math.u11.t02.s2", True):
        a2, b2 = map(int, re.findall(r"\\frac\{[xy]\^2\}\{(\d+)\}", card.stem_zh))
        c2 = a2 - b2
        # The circle with the focal segment as diameter must reach the ellipse.
        assert 0 < b2 <= c2 < a2
        # The sum of the legs is 2a, and the sum of their squares is 4c².
        assert int(card.correct_zh.strip("$")) == (4 * a2 - 4 * c2) // 4


def test_l2_derivative_threshold_includes_both_endpoints():
    x, a = sp.symbols("x a", real=True)
    for card in _checkpoints("h_math.u13.t05.s3", True):
        coeff = int(re.search(r"ax\^2 \+ (\d+)x", card.stem_zh)[1])
        derivative = sp.diff(x**3 + a * x**2 + coeff * x + 1, x)
        minimum = derivative.subs(x, sp.solve(sp.diff(derivative, x), x)[0])
        lo, hi = map(int, re.findall(r"(-?\d+)\\sqrt\{3\}", card.correct_zh))
        assert card.correct_zh.startswith("$[") and card.correct_zh.endswith("]$")
        assert (lo * sp.sqrt(3), hi * sp.sqrt(3)) == tuple(sp.solve(minimum, a))
        assert minimum.subs(a, 0) > 0 and minimum.subs(a, hi * sp.sqrt(3) + 1) < 0

    for card in _checkpoints("h_math.u13.t09.s3", False):
        assert "必要" in card.correct_zh and "不能保证" in card.correct_zh
        for example, formula in ((-(x**2), "-x^2"), (x - x**2, "x-x^2")):
            assert formula in card.explanation_zh
            assert sp.diff(example, x).subs(x, 0) >= 0 and example.subs(x, 2) < 0


def test_l2_cube_parallel_diagonals_and_skew_angle():
    ad1, bc1, dc1 = (
        sp.Matrix(q) - sp.Matrix(p)
        for p, q in (((0, 0, 0), (0, 1, 1)), ((1, 0, 0), (1, 1, 1)), ((0, 1, 0), (1, 1, 1)))
    )
    assert ad1.cross(bc1).is_zero_matrix
    assert ad1.dot(dc1) / (ad1.norm() * dc1.norm()) == sp.cos(sp.pi / 3)
    for card in _checkpoints("h_math.m7.k2", True):
        assert all(d in card.stem_zh for d in ("AD_1", "BC_1", "DC_1"))
        assert "平行" in card.correct_zh and r"60^\circ" in card.correct_zh


def test_l2_tangent_proof_cases_and_lengths():
    kc = "j_math.u12.t07.s2"
    cases = {card.correct_zh: card.stem_zh for card in _checkpoints(kc, False)}
    assert "又在圆" in cases[r"$OP\perp l$"]
    assert "未指定公共点" in cases["$OH=r$"]
    for card in _checkpoints(kc, True):
        radius, distance = map(int, re.findall(r"= (\d+)\\text", card.stem_zh))
        length = int(re.search(r"PA = (\d+)\\text", card.correct_zh)[1])
        assert distance > radius > 0 and distance**2 == radius**2 + length**2
        assert r"90^\circ" in card.correct_zh


def _instances(spec):
    """Enumerate lists and scenarios. Only the four large numeric Cartesian
    grids use the production 20 seeds in CI. The release audit visits every cell.
    """
    pool = spec["variant_pool"]
    kc = spec["sub_kc_id"]
    if (
        not _EXHAUSTIVE
        and kc
        in {"j_math.u01.t07.s1", "j_math.u01.t07.s2", "j_math.u05.t02.s2", "j_math.u09.t02.s3"}
        and spec["variant_family"] == "pre"
        and "boss_id" not in spec
    ):
        assert pool["mode"] == "cartesian" and spec["variants_count"] > 10000
        for seed in range(20):
            yield AtlasRegistry._instantiate_variant_pool(kc, pool, seed=seed)
        return
    instances, _, count, errors = _enumerate_full_variant_envs(pool)
    assert not errors and count == spec["variants_count"] > 0, (kc, errors[:2])
    for params, env, ok, detail in instances:
        assert ok, (kc, detail)
        yield params, env


def _render_problem(spec, params, env):
    fields = {
        key: spec[key]
        for key in (
            "problem_id",
            "atlas_kc_id",
            "sub_kc_id",
            "subject_id",
            "steps",
            "final_options",
            "concept_rubric",
            "symbolic_proof_mode",
            "reference_solver",
            "eedi_choices",
        )
        if key in spec
    }
    fields.update(stem_zh=spec["stem_zh_template"], final_answer=spec["final_answer_template"])
    return AtlasRegistry._format_bank_nested(fields, params, env)


def _raw_inputs(spec, env):
    # Supply only the primitive coordinates of the instance, never a calculated
    # answer, an option, a root, or any intermediate produced by derived.
    labels = {"n", "m"}
    if spec["sub_kc_id"] == "j_math.u11.t12.s2":
        labels.update("abcde")
    return {key: value for key, value in env.items() if key.startswith("val_") or key in labels}


def _check_step_choices(subject, identity, step):
    correct = step.expected_answer
    if step.step_id == "s_matrix_blank":
        check_matrix(step)
    elif step.options:
        index = tuple(step.options).index(correct)
        options = (
            tuple(step.options.values()) if isinstance(step.options, dict) else tuple(step.options)
        )
        _check_options(options, index)
        correct = options[index]
    texts = [step.why_zh, step.action_zh, correct]
    for hint in step.hints:
        texts.append(hint.prompt_zh)
        if hint.sub_options:
            _check_options(tuple(hint.sub_options), hint.sub_options.index(hint.sub_expected))
            texts.append(hint.sub_expected)
            _check_prose(subject, identity, hint.sub_options, claims=False)
    for text in texts:
        if text:
            assert not (hits := _redlines(subject, text)), (identity, text, hits)
    _check_prose(subject, identity, [step.options, step.action_zh], claims=False)


def _check_rendered(spec, rendered, env, *, proof):
    problem = StepScaffoldProblemSpec.model_validate(rendered)
    identity, subject = problem.problem_id, problem.subject_id
    errors = check_inv5_spec(problem)
    assert not errors, (identity, errors[:2])
    last = conclusion(problem.steps)
    answer = problem.final_answer
    assert answer.strip() and not re.fullmatch(r"\s*[A-Da-d]\s*", answer)
    assert last.hints[-1].kind == "worked_step" and answer in last.hints[-1].prompt_zh
    assert not _redlines(subject, answer)
    if "expected_answer" in rendered:
        assert rendered["expected_answer"] == answer
    for step, raw in zip(problem.steps, rendered["steps"], strict=True):
        _check_step_choices(subject, identity, step)
        for hint in raw["hints"]:
            assert hint["text_zh"] == hint["prompt_zh"], (identity, hint)
    if problem.final_options:
        assert {o["key"]: o["text"] for o in problem.final_options} == last.options
        assert last.options[last.expected_answer] == answer
        assert [
            o["text"] for o in problem.final_options if str(o.get("is_correct")).lower() == "true"
        ] == [answer]
    else:
        assert not last.options and last.expected_answer == answer
    if "eedi_choices" in rendered:
        eedi = rendered["eedi_choices"]
        assert [e["text_zh"] for e in eedi if e["is_correct"]] == [answer]
        options = tuple(e["text_zh"] for e in eedi)
        _check_options(options, options.index(answer))
        _check_prose(subject, identity, options, claims=False)
    _check_prose(subject, identity, rendered.get("concept_rubric"))
    inputs = _raw_inputs(spec, env)
    if problem.reference_solver:
        assert problem.reference_solver.startswith("sympy:")
        assert not re.search(
            r"\b(?:ok|sc|w[123]|ans|answer|reason|result|part_\d+)\b", problem.reference_solver
        )
        if proof:
            errors = check_inv1_independent_solver(
                problem, params=inputs, require_independent_solver=True
            )
            assert not errors, (identity, inputs, errors[:2])
    else:
        assert problem.symbolic_proof_mode == "rubric_and_audit" and last.answer_type == "choice"
    if "boss_id" in spec:
        refs = spec["step_reference_solvers"]
        assert (
            len(problem.steps) == len(refs) == 3 and refs[last.step_id] == problem.reference_solver
        )
        for step in problem.steps:
            actual = step.options[step.expected_answer]
            assert len(step.options) == 4 and actual in step.hints[-1].prompt_zh
            if step != last:
                assert evaluate_reference_solver(refs[step.step_id], inputs) == actual, (
                    identity,
                    step.step_id,
                    inputs,
                )
    return problem.stem_zh


def _check_template(spec, stems, problem_ids, *, boss=False):
    ut = spec["unseen_transfer"]
    assert ut["sub_kc_id"] == spec["sub_kc_id"] and ut["variant_family"] == "unseen_transfer"
    for item in (spec, ut):
        identity = item["problem_id"]
        assert identity not in problem_ids, identity
        problem_ids.add(identity)
    new_stems = set()
    for i, (params, env) in enumerate(_instances(spec)):
        rendered = _render_problem(spec, params, env)
        stem = _check_rendered(spec, rendered, env, proof=_EXHAUSTIVE or boss or i == 0)
        assert stem not in stems, stem
        new_stems.add(stem)
    if _EXHAUSTIVE or spec["variants_count"] <= 1000:
        assert len(new_stems) == spec["variants_count"], spec["problem_id"]
    stems.update(new_stems)
    transfer = _check_rendered(ut, ut, {}, proof=True)
    assert transfer not in stems, (ut["problem_id"], transfer)
    stems.add(transfer)


@pytest.mark.parametrize("subject", _SUBJECTS)
def test_l3_l4_all_templates_transfers_and_choice_groups(subject):
    bank = _kc_index(_bank(subject), subject)
    stems, problem_ids = set(), set()
    for spec in bank.values():
        assert spec["subject_id"] == subject
        _check_template(spec, stems, problem_ids)
    if subject == _H:
        unique = set()
        for row in _pack("h_math_part01", "variants"):
            key = (row["sub_kc_id"], row["variant_family"])
            assert key not in unique and key[0] in bank
            unique.add(key)
            spec = row["spec"]
            assert key == (spec["sub_kc_id"], spec["variant_family"])
            assert spec["name_zh"] == bank[key[0]]["name_zh"]
            assert spec["variants_count"] == 30
            _check_template(spec, stems, problem_ids)
        assert len(unique) == 892


@pytest.mark.parametrize(("subject", "count"), [(_H, 120), (_J, 110)])
def test_l5_every_scenario_four_choices_balanced_keys_and_three_solvers(subject, count):
    bank = _kc_index(_bank(subject), subject)
    stems, problem_ids = set(), set()
    keys = (Counter(), Counter())
    for row in _pack(subject, "boss"):
        spec = row["spec"]
        assert row["boss_id"] == spec["boss_id"] and row["subject_id"] == subject
        _check_prose(subject, row["boss_id"], row["title_zh"])
        fused = row["fused_sub_kc_ids"]
        assert len(set(fused)) == len(fused) >= 3 and set(fused) <= bank.keys()
        assert fused == spec["fused_sub_kc_ids"]
        _check_template(spec, stems, problem_ids, boss=True)
        for tally, item in zip(keys, (spec, spec["unseen_transfer"]), strict=True):
            tally[item["steps"][-1]["expected_answer"]] += 1
    for tally in keys:
        assert set(tally) == set("ABCD") and tally.total() == count
        assert max(tally.values()) - min(tally.values()) <= 1


def _h_questions(*kcs):
    """Read the same skills in the bank, both variant families and their transfers."""
    specs = itertools.chain(_bank(_H), (row["spec"] for row in _pack("h_math_part01", "variants")))
    for spec in specs:
        if spec["sub_kc_id"] in kcs:
            for params, env in _instances(spec):
                yield _render_problem(spec, params, env)
            yield spec["unseen_transfer"]


def test_l3_l4_ssa_boundary_and_two_triangles():
    import math

    counts = Counter()
    for question in _h_questions("h_math.u05.t08.s1", "h_math.u05.t08.s3"):
        stem = question["stem_zh"]
        sides = re.search(r"a=(\d+),\s*b=(\d+)(?:\\sqrt([23]))?\$", stem)
        assert sides and r"A=30^\circ" in stem, stem
        a = int(sides[1])
        b = int(sides[2]) * sp.sqrt(int(sides[3] or 1))
        # A repeated root gives one point. The starting point and the
        # extension behind it cannot be vertices of a nondegenerate triangle.
        half = b * sp.cos(sp.pi / 6)
        radicand = a**2 - (b * sp.sin(sp.pi / 6)) ** 2
        roots = {half + sign * sp.sqrt(radicand) for sign in (-1, 1)}
        valid = {c for c in roots if c.is_real and abs(a - b) < c < a + b}
        counts[bool(sides[3]), len(valid)] += 1
        if not sides[3]:
            assert question["final_answer"] == str(len(valid)), stem
            continue

        # Recover B from the actual third sides independently of arcsin.
        angles = set()
        for c in valid:
            cosine = float((a**2 + c**2 - b**2) / (2 * a * c))
            angle = math.degrees(math.acos(cosine))
            assert angle == pytest.approx(round(angle))
            third = 150 - round(angle)
            assert third > 0
            if ("钝角" in stem and third <= 90) or ("锐角" in stem and third >= 90):
                continue
            angles.add(round(angle))
        assert sorted(angles) == list(map(int, re.findall(r"\d+", question["final_answer"]))), stem
    assert counts == {(False, 0): 21, (False, 1): 66, (False, 2): 23, (True, 2): 48}


def test_l3_l4_distinct_real_roots_include_repeated_roots_once():
    x = sp.Symbol("x", real=True)
    counts = Counter()
    for question in _h_questions("h_math.u13.t10.s3"):
        stem = question["stem_zh"]
        if match := re.search(r"=x\^3-(\d+)x\$", stem):
            poly = x**3 - int(match[1]) * x
        elif match := re.search(r"=\(x-(\d+)\)\^2\(x\+(\d+)\)", stem):
            poly = (x - int(match[1])) ** 2 * (x + int(match[2]))
        else:
            match = re.search(r"=x\^3\+(\d+)x\+(\d+)", stem)
            assert match, stem
            poly = x**3 + int(match[1]) * x + int(match[2])
        number = sp.Poly(poly, x).sqf_part().count_roots(-sp.oo, sp.oo)
        counts[number] += 1
        assert question["final_answer"] == {1: "一个", 2: "两个", 3: "三个"}[number]
    assert counts == {1: 31, 2: 31, 3: 17}


def test_l3_l4_zero_correlation_and_perfect_negative_correlation():
    counts = Counter()
    for question in _h_questions("h_math.u14.t11.s1"):
        stem = question["stem_zh"]
        pairs = [(int(a), int(b)) for a, b in re.findall(r"\((-?\d+),(-?\d+)\)", stem)]
        assert len(pairs) == 3
        x, y = map(sp.Matrix, zip(*pairs, strict=True))
        center = sp.eye(3) - sp.ones(3) / 3
        x, y = center * x, center * y
        correlation = x.dot(y) / (x.norm() * y.norm())
        counts[correlation] += 1
        assert (
            question["final_answer"]
            == {
                1: "1",
                -1: "呈完全负线性相关",
                0: "相关系数为零，仍有二次关系",
            }[correlation]
        ), stem
    assert counts == {1: 17, -1: 31, 0: 31}


def test_l3_parabola_line_strict_inequality_for_both_openings():
    spec = next(item for item in _bank(_J) if item["sub_kc_id"] == "j_math.u11.t12.s2")
    x = sp.Symbol("x", real=True)
    signs = set()
    for params, env in _instances(spec):
        a, b, c, d, e = (env[key] for key in "abcde")
        signs.add(sp.sign(a))
        difference = a * x * x + b * x + c - (d * x + e)
        lo, hi = sorted(sp.solve(difference, x))
        positive = sp.solve_univariate_inequality(difference > 0, x, relational=False)
        assert lo not in positive and hi not in positive
        if positive == sp.Interval.open(lo, hi):
            correct = f"{lo} < x < {hi}"
        else:
            assert positive == sp.Union(sp.Interval.open(-sp.oo, lo), sp.Interval.open(hi, sp.oo))
            correct = f"x < {lo} 或 x > {hi}"
        assert _render_problem(spec, params, env)["final_answer"] == correct
    assert signs == {-1, 1}


def test_l3_same_radical_requires_simplification():
    spec = next(s for s in _bank(_J) if s["sub_kc_id"] == "j_math.u08.t04.s1")
    question = spec["unseen_transfer"]
    # For positive integer radicands the simplified radicals agree exactly
    # when their quotient is rational. Check the distractors as well.
    radicand = int(re.search(r"\\sqrt\{(\d+)\}", question["stem_zh"])[1])
    matches = []
    for option in question["final_options"]:
        value = int(re.search(r"\\sqrt\{?(\d+)", option["text"])[1])
        assert value != radicand
        if sp.sqrt(sp.Rational(radicand, value)).is_rational:
            matches.append(option["text"])
    assert matches == [question["final_answer"]]


def test_l3_l4_selecting_a_basis_and_a_counterexample():
    bank = _kc_index(_bank(_H), _H)
    kc_vector = "h_math.u05.t03.s1"
    kc_function = "h_math.u02.t04.s1"
    checked = Counter()
    variants = [
        r["spec"]
        for r in _pack("h_math_part01", "variants")
        if r["sub_kc_id"] in (kc_vector, kc_function)
    ]
    for spec in (bank[kc_vector], bank[kc_function], *variants):
        questions = [_render_problem(spec, params, env) for params, env in _instances(spec)]
        for question in [*questions, spec["unseen_transfer"]]:
            stem = question["stem_zh"]
            matches = []
            if "哪一个向量" in stem:
                a = [int(v) for v in re.findall(r"-?\d+", stem)]
                for option in question["final_options"]:
                    b = [int(v) for v in re.findall(r"-?\d+", option["text"])]
                    if sp.Matrix([a, b]).det() != 0:
                        matches.append(option["text"])
                checked["basis"] += 1
            elif "哪两个点可以反驳" in stem:
                pole = int(re.search(r"1/\(x-(\d+)\)", stem)[1])
                for option in question["final_options"]:
                    x, y = map(int, re.findall(r"-?\d+", option["text"]))
                    assert x < y and pole not in (x, y)
                    if sp.Rational(1, x - pole) <= sp.Rational(1, y - pole):
                        matches.append(option["text"])
                checked["monotonicity"] += 1
            else:
                continue
            assert matches == [question["final_answer"]]
    assert checked["basis"] > 1 and checked["monotonicity"] > 1


def test_l3_clearing_denominators_gives_distinct_equations():
    """Even two wrong options can be the same equation after simplification."""
    spec = next(s for s in _bank(_J) if s["sub_kc_id"] == "j_math.u07.t11.s1")
    transfer = spec["unseen_transfer"]
    p, q, factor = map(
        int, re.search(r"\\frac\{x\+(\d+)\}\{x-(\d+)\}=(\d+)", transfer["stem_zh"]).groups()
    )
    x = sp.Symbol("x", real=True)
    solutions = {}
    for choice in transfer["final_options"]:
        # Read only the simple linear forms used by this question.
        offset, coefficient, tail = re.fullmatch(
            r"\$x\+(\d+)=(\d+)(\(?x(?:[+-]\d+)?\)?)?\$", choice["text"]
        ).groups()
        rhs = int(coefficient)
        if tail:
            shift = int(tail.strip("()").removeprefix("x") or "0")
            rhs = rhs * (x + shift) if tail.startswith("(") else rhs * x + shift
        (root,) = sp.solve(x + int(offset) - rhs, x)
        assert root not in solutions, (solutions, choice)
        solutions[root] = choice["text"]
    assert len(solutions) == 4
    valid = [
        text for root, text in solutions.items() if root != q and (root + p) / (root - q) == factor
    ]
    assert valid == [transfer["final_answer"]]


def _assert_student_choices(engine, problem, key_maps):
    """Grade what the learner receives, after shuffling and text cleanup."""
    from deeptutor.services.practice.step_scaffold_runtime import _grade_step_answer

    kc = engine.registry.get_kc_or_none(problem.atlas_kc_id)
    binding = kc.verifier_binding or {}
    last = conclusion(problem.steps)
    if problem.final_options:
        original = {item["key"]: item["text"] for item in problem.final_options}
        assert {k: original[v] for k, v in key_maps[last.step_id].items()} == last.options
        assert last.options[last.expected_answer] == problem.final_answer
    else:
        assert last.expected_answer == problem.final_answer
    assert problem.final_answer in last.hints[-1].prompt_zh

    for step in problem.steps:
        grade = partial(
            _grade_step_answer,
            expected_answer=step.expected_answer,
            answer_type=step.answer_type,
            options=step.options,
            distractor_misconceptions=step.distractor_misconceptions,
            step_checker=step.checker,
            kc_default_checker=binding.get("checker", ""),
            kc_default_plugin=binding.get("plugin", ""),
            subject_id=problem.subject_id,
            prompt_zh=step.prompt_zh,
            language="zh",
        )
        assert grade(user_answer=step.expected_answer).is_correct, problem.problem_id
        if step.step_id == "s_matrix_blank":
            for wrong in check_matrix(step):
                assert not grade(user_answer=wrong).is_correct
        elif isinstance(step.options, dict) and step.options:
            assert len(set(step.options.values())) == len(step.options)
            for key, text in step.options.items():
                correct = key == step.expected_answer
                result = grade(user_answer=key)
                assert result.is_correct == grade(user_answer=text).is_correct == correct
                if not correct:
                    assert result.misconception_code == step.distractor_misconceptions[key]
        elif step.options:
            for text in step.options:
                assert grade(user_answer=text).is_correct == (text == step.expected_answer)
        for hint in step.hints:
            if not hint.sub_options:
                continue
            assert hint.sub_expected in hint.sub_options
            for text in hint.sub_options:
                result = grade(
                    user_answer=text,
                    expected_answer=hint.sub_expected,
                    options=hint.sub_options,
                    answer_type=hint.sub_answer_type,
                    distractor_misconceptions={},
                    step_checker=hint.sub_checker,
                    prompt_zh=hint.prompt_zh,
                )
                assert result.is_correct == (text == hint.sub_expected), problem.problem_id


@pytest.mark.parametrize("subject", _SUBJECTS)
def test_l3_l4_runtime_resolves_and_grades_each_family_and_transfer(subject):
    from deeptutor.learning.atlas.offline_tutor_store import get_variant_specs
    from deeptutor.services.practice.step_scaffold_runtime import (
        StepScaffoldRuntime,
        _normalize_raw_transfer_entry,
    )

    engine = StepScaffoldRuntime(registry=get_atlas_registry())
    seen = set()
    for base in _bank(subject):
        kc = base["sub_kc_id"]
        families = [base, *(row["spec"] for row in get_variant_specs(kc))]
        # Seed 0 selects the bank. Positive seeds cycle through the offline variants.
        for seed, spec in enumerate(families):
            problem, maps = engine._resolve_problem_spec(kc, mode="L1", seed=seed)
            assert problem.problem_id == spec["problem_id"] and problem.problem_id not in seen
            seen.add(problem.problem_id)
            _assert_student_choices(engine, problem, maps)
            transfer = _normalize_raw_transfer_entry(
                spec["unseen_transfer"], atlas_kc_id=kc, subject_id=subject
            )
            assert transfer is not None and transfer.stem_zh != problem.stem_zh
            live, maps = engine._resolve_problem_spec(
                kc, mode="L2", seed=seed, explicit_spec=transfer
            )
            assert live.problem_id == spec["unseen_transfer"]["problem_id"]
            _assert_student_choices(engine, live, maps)
    assert len(seen) == _KC_COUNT[subject] + (892 if subject == _H else 0)


def _kc_index(rows, subject):
    result = {}
    for row in rows:
        key = row["sub_kc_id"]
        assert key.startswith(subject + ".") and row["subject_id"] == subject
        assert key not in result
        result[key] = row
    assert len(result) == _KC_COUNT[subject]
    return result


@pytest.mark.parametrize("subject", _SUBJECTS)
def test_l1_l6_l7_l8_graph_text_and_indexes(subject):
    root = _ATLAS / "subjects" / subject
    plan = _load(root / "curriculum_plan.json")
    assert len(plan["units"]) == 14
    _check_prose(subject, "curriculum", plan)
    rows = []
    for i, unit in enumerate(plan["units"], 1):
        raw = _load(root / "units" / f"u{i:02d}.json")
        assert raw["unit_id"] == unit["unit_id"] == f"{subject}.u{i:02d}"
        _check_prose(subject, unit["unit_id"], raw)
        assert {kc for t in unit["topics"] for kc in t["sub_kc_ids"]} == {
            row["sub_kc_id"] for row in raw["sub_kcs"]
        }
        rows.extend(raw["sub_kcs"])
    names = _kc_index(rows, subject)
    bank = _kc_index(_bank(subject), subject)
    cards = _kc_index(_pack(subject, "feynman"), subject)
    trees = _kc_index(_pack(subject, "trees"), subject)
    assert names.keys() == bank.keys() == cards.keys() == trees.keys()

    for kc, card in cards.items():
        tree = trees[kc]
        _check_prose(subject, kc, [card, tree])
        assert names[kc]["name_zh"] == bank[kc]["name_zh"] == card["name_zh"]
        for key in ("intuition_30s_zh", "why_invent_zh", "boundary_counterexample_zh"):
            assert card[key].strip(), (kc, key)
        tips = card["top3_pitfalls_zh"]
        assert len(tips) == len({t["code"] for t in tips}) == 3
        for tip in tips:
            text = tip["tip_zh"].strip()
            assert text and not re.search(
                "教师|老师|学生|评语|得分点|扣分|错误选项|干扰项", text
            ), (kc, text)
        steps = tree["step_branches"]
        misconceptions = tree["misconception_socratic_branches"]
        index = tree["step_branch_index"]
        assert len(steps) == len(index)
        assert index == {b["step_id"]: b for b in steps}
        expected_ids = [step["step_id"] for step in bank[kc]["steps"]]
        assert expected_ids == [b["step_id"] for b in steps] == list(index), kc
        assert all(
            b["why_this_step_zh"].strip() and b["everyday_analogy_zh"].strip() for b in steps
        )
        assert tree["misconception_index"] == {b["code"]: b for b in misconceptions}
        assert tree["misconception_index"].keys() == {t["code"] for t in tips}
        assert len(misconceptions) == 3 and all(
            b["socratic_zh"].endswith("？") for b in misconceptions
        )
    assert not check_inv7_source_slices(subjects=(subject,))
    slices = list(_pack(subject, "source_slices"))
    assert slices and all(row["sub_kc_id"] in names and row["chunk_id"] for row in slices)
    _check_prose(subject, "source_slices", slices)


@pytest.mark.parametrize("subject", _SUBJECTS)
def test_l9_every_topic_compiles_without_rewriting_or_leaking_the_check(subject):
    plan = _load(_ATLAS / "subjects" / subject / "curriculum_plan.json")
    topics = {t["topic_id"]: t for unit in plan["units"] for t in unit["topics"]}
    assert len(topics) == _TOPIC_COUNT[subject]
    seen = set()
    for raw in _pack(subject, "whiteboard_frames"):
        topic = raw["topic_id"]
        assert topic not in seen and raw["subject_id"] == subject
        seen.add(topic)
        assert raw["sub_kc_ids"] == topics[topic]["sub_kc_ids"]
        assert raw["topic_name_zh"] == topics[topic]["title_zh"]
        formula = raw["formula_anatomy_card"]
        trap = formula["top_trap"]
        assert trap["trap_zh"].strip() and trap["counterexample_zh"].strip()
        assert trap["trap_zh"] != trap["counterexample_zh"]
        # The trap itself intentionally states a misconception.
        _check_prose(subject, topic, raw, claims=False)
        _check_prose(
            subject,
            topic,
            [
                trap["counterexample_zh"],
                raw["frames"],
                raw["declarative_micro_chart"],
                {k: v for k, v in formula.items() if k != "top_trap"},
            ],
        )
        deck = compile_whiteboard_deck(topic, subject_id=subject)
        assert deck.topic_id == topic and deck.source_mode == "offline_s2d_a3"
        assert deck.total_frames == len(raw["frames"]) == 1 + len(raw["sub_kc_ids"])
        checks, charts = set(), []
        for i, (frame, live) in enumerate(zip(raw["frames"], deck.frames, strict=True), 1):
            # Equality alone would allow True or 1.0 as a frame number.
            assert (
                type(frame["frame_index"]) is int and frame["frame_index"] == i == live.frame_index
            )
            voice = frame["spoken_narration_zh"]
            assert voice.strip() and "\\" not in voice and "$" not in voice
            assert voice == live.narration.spoken_narration_zh
            board = frame["board_markdown_zh"]
            from deeptutor.utils.latex.compact_commands import expand_compact_commands

            norm_board = expand_compact_commands(board)
            assert board.strip() and [
                b.markdown for b in live.blocks if b.kind == "board_markdown"
            ] == [norm_board]
            for block in live.blocks:
                if block.kind != "micro_chart":
                    continue
                norm = block.normalized_spec
                assert norm.kind == block.chart_type
                charts.append(norm.kind)
                if norm.kind == "formula_anatomy_card":
                    assert norm.hero_formula_latex == formula["hero_formula_latex"]
                    assert norm.top_trap.counterexample_zh == expand_compact_commands(
                        trap["counterexample_zh"]
                    )
            qc = live.quick_check
            if "quick_check" not in frame:
                assert qc is None
                continue
            check = frame["quick_check"]
            assert qc and qc.check_id not in checks
            checks.add(qc.check_id)
            assert (
                qc.question_zh == expand_compact_commands(check["question_zh"])
                and qc.question_zh not in norm_board
            )
            assert qc.expected_answer_canonical == check["expected_answer_canonical"]
            assert qc.expected_answer_canonical in qc.accepted_variants
            assert qc.anchor_frame_id == live.frame_id and qc.anchor_block_id in {
                b.id for b in live.blocks
            }
        assert len(checks) == 2
        assert charts == ["formula_anatomy_card", raw["declarative_micro_chart"]["chart_type"]]
    assert seen == topics.keys()


@pytest.mark.parametrize(("subject", "count"), [(_H, 114), (_J, 90)])
def test_every_interactive_scene_and_visualizer(subject, count):
    scene_ids = set()
    for scene in _pack(subject, "scenes_v1"):
        sid = scene["scene_id"]
        assert sid.startswith(subject + ".") and sid not in scene_ids
        scene_ids.add(sid)
        assert not validate_geom_scene(scene), sid
        _check_prose(subject, sid, scene)
        evidence = verify_scene_invariants(scene)
        assert evidence.ok and evidence.checked_grid_count > 0, (sid, evidence.errors[:2])
    assert len(scene_ids) == count

    prefix = "hmath_" if subject == _H else "math_"
    templates = [key for key in TEMPLATE_BUILDERS if key.startswith(prefix)]
    assert len(templates) == 8
    for key in templates:
        html = render_visualizer_template(key)
        assert html and "<script>" in html
        # Static text, aria labels and string literals from the embedded runtime.
        texts = re.findall(
            r"""(?:>[^<>\n]*[\u4e00-\u9fff][^<>\n]*<|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*')""",
            html,
        )
        chinese = [v[1:-1] for v in texts if re.search(r"[\u4e00-\u9fff]", v)]
        assert chinese, key
        _check_prose(subject, key, chinese)


def test_scene_singularities_and_ssa_solution_count():
    scenes = {row["scene_id"]: row for subject in _SUBJECTS for row in _pack(subject, "scenes_v1")}
    cases = (
        ("h_math.u02.t01.vertical_line_test", {"x0": 2.5}, ("P_up", "P_dn"), "r_gap"),
        ("h_math.u11.t10.point_diff_midpoint", {"th": 55}, (), "r_prod"),
        ("j_math.u07.t07.rational_zero_domain", {"a": 1, "b": 1}, ("P",), "r_zero"),
        ("j_math.u07.t11.extraneous_root", {"m": 2}, ("P",), "solution"),
        ("j_math.u11.t05.vieta_roots", {"s": 0, "p_prod": 0.5}, ("P", "Q"), "r_d"),
    )
    for key, params, invalid, readout in cases:
        result = solve_scene(scenes[key], params)
        assert all(result.nodes[node].state == "undefined" for node in invalid), key
        value = next(r for r in result.readouts if r["id"] == readout)
        assert value["state"] == "undefined" and re.search("[一-龥]", value["text"]), (key, value)
    # The default view must show a real crossing before the student
    # tries the m=2 branch, whose undefined point is checked above.
    root = solve_scene(scenes["j_math.u07.t11.extraneous_root"])
    assert root.nodes["P"].state == "ok"
    assert next(r for r in root.readouts if r["id"] == "solution")["state"] == "ok"
    circle = scenes["h_math.u10.t05.circle_general_cond"]
    for f, valid in [(1, True), (2, False), (3, False)]:
        assert (solve_scene(circle, {"F": f}).nodes["C0"].state == "ok") == valid
    ssa = scenes["h_math.u05.t08.ambiguous_ssa_circle"]
    for length, count in [(1.5, 0), (2, 1), (2.5, 2), (4, 1), (4.5, 1)]:
        result = solve_scene(ssa, {"a": length})
        assert next(r["value"] for r in result.readouts if r["id"] == "valid") == count


def test_zhao_shuang_area_threshold_and_byrne_refs():
    scene = next(
        x for x in _pack(_J, "scenes_v1") if x["scene_id"] == "j_math.u08.t09.s1.zhaoshuang"
    )
    topic = next(x for x in _pack(_J, "whiteboard_frames") if x["topic_id"] == "j_math.u08.t09")
    assert {"leg_a", "leg_b", "hyp_c"} <= {n.get("byrne_ref") for n in scene["nodes"]}
    assert {"a", "b", "c"} <= {
        s["symbol_latex"] for s in topic["formula_anatomy_card"]["symbol_breakdowns"]
    }
    challenge = scene["challenge"]
    assert challenge["op"] == "eq"
    for a, b in [(3, 4), (3.5, 3.5), (3.5, 3.6), (4, 3)]:
        result = solve_scene(scene, {"a": a, "b": b})
        values = {v["id"]: v["value"] for v in result.readouts}
        assert values["r_out"] == pytest.approx(a**2 + b**2)
        assert values["r_tri"] == pytest.approx(2 * a * b)
        assert values["r_mid"] == pytest.approx((b - a) ** 2)
        delta = eval_geom_expr(challenge["lhs_expr"], result.env) - eval_geom_expr(
            challenge["rhs_expr"], result.env
        )
        assert (abs(delta) <= challenge["tol"]) == (a == b)


def test_six_vertices_do_not_imply_a_regular_hexagon():
    scene = next(
        x for x in _pack(_H, "scenes_v1") if x["scene_id"] == "h_math.u07.cube_3pt_section"
    )
    preset = next(p["values"] for p in scene["presets"] if p["id"] == "hex")
    for t, regular in [(0.5, True), (0.35, False)]:
        result = solve_scene(scene, {**preset, "t_A": t})
        points = result.nodes["sec"].extra["pts3d"]
        assert len(points) == 6
        lengths = [math.dist(p, points[i - 1]) for i, p in enumerate(points)]
        assert (max(lengths) - min(lengths) < 1e-8) == regular
    assert "正六边形" not in scene["challenge"]["success_zh"]


def test_dihedral_angle_tracks_the_actual_folded_faces():
    for row in _pack(_H, "scenes_v1"):
        if not row["scene_id"].endswith((".fold_invariant", ".fold_coord_strategy")):
            continue
        for fold in (0, 0.25, 0.5, 0.75, 1):
            result = solve_scene(row, {"fold": fold})
            # The common hinge AB is the x-axis. The reference face lies at z=0,
            # y>=0, so the y,z projection of the third vertex gives the angle.
            faces = result.nodes["net"].extra["unfold"]["faces3d"]
            _, y, z = faces[2 if len(faces) == 5 else 1][2]
            angle = math.degrees(math.atan2(abs(z), y))
            values = {v["id"]: v["value"] for v in result.readouts}
            assert values["r_open"] == pytest.approx(angle)
            if "r_normal" in values:
                assert angle + values["r_normal"] == pytest.approx(180)


def _canonical_shape(points):
    """Identify a net up to translation, reflection and rotations by 90 degrees."""
    shapes = []
    for sx, sy, swap in itertools.product((-1, 1), (-1, 1), (False, True)):
        transformed = [(sx * y, sy * x) if swap else (sx * x, sy * y) for x, y in points]
        x0, y0 = map(min, zip(*transformed, strict=True))
        shapes.append(tuple(sorted((x - x0, y - y0) for x, y in transformed)))
    return min(shapes)


def test_l11_all_eleven_cube_nets_fold_to_six_correctly_labelled_faces():
    html = render_visualizer_template("math_solid_net_view_v1")
    nets, _ = json.JSONDecoder().raw_decode(html.split("var nets=", 1)[1])
    shapes = set()
    for rows in itertools.chain.from_iterable(nets.values()):
        cells = {(x, y): ch for y, row in enumerate(rows) for x, ch in enumerate(row) if ch.strip()}
        assert len(cells) == 6 and set(cells.values()) == set("前后左右上下")
        shape = _canonical_shape(cells)
        assert shape not in shapes
        shapes.add(shape)
        # Transport (right, down, normal) across each folded edge. Signed axis
        # numbers suffice for a cube and avoid roundoff in successive rotations.
        stack = [(next(iter(cells)), (1, 2, 3))]
        orientations = {}
        while stack:
            cell, axes = stack.pop()
            if cell not in cells:
                continue
            if cell in orientations:
                assert axes == orientations[cell]
                continue
            orientations[cell] = axes
            x, y = cell
            r, d, n = axes
            stack.extend(
                [
                    ((x + 1, y), (-n, d, r)),
                    ((x - 1, y), (n, d, -r)),
                    ((x, y + 1), (r, -n, d)),
                    ((x, y - 1), (r, n, -d)),
                ]
            )
        normals = {cells[cell]: axes[2] for cell, axes in orientations.items()}
        assert set(normals.values()) == {-3, -2, -1, 1, 2, 3}
        for a, b in ("前后", "左右", "上下"):
            assert normals[a] == -normals[b]
    assert len(shapes) == 11


@pytest.mark.parametrize("subject", _SUBJECTS)
def test_math_first_step_repetition_across_units_for_every_seed(subject):
    # INV-5 deduplicates by KC. Check the full subject for each seed separately
    # so later seed-specific prompts receive the same cross-unit checks as seed 0.
    registry = get_atlas_registry()
    keys = [spec["sub_kc_id"] for spec in _bank(subject)]
    assert len(set(keys)) == len(keys) == _KC_COUNT[subject]
    for seed in range(20):
        items = [registry.get_sub_kc_bank_spec(kc, seed=seed) for kc in keys]
        assert all(item is not None for item in items)
        assert not check_inv5_step1_repetition(items, max_repeats=2), (subject, seed)


@pytest.mark.parametrize("subject", _SUBJECTS)
@pytest.mark.parametrize("unit", range(1, 15))
def test_math_quality_gate_full_symbolic_without_exemptions(subject, unit):
    registry = get_atlas_registry()
    bank = _kc_index(_bank(subject), subject)
    trees = _kc_index(_pack(subject, "trees"), subject)
    assert len(bank) == _KC_COUNT[subject] and bank.keys() == trees.keys()
    assert {entry["unit_id"] for entry in bank.values()} == {
        f"{subject}.u{n:02d}" for n in range(1, 15)
    }
    unit_id = f"{subject}.u{unit:02d}"
    specs = [entry for entry in bank.values() if entry["unit_id"] == unit_id]
    assert specs

    def materialize(kc_id, seed):
        problem = registry.get_sub_kc_bank_spec(kc_id, seed=seed)
        assert problem is not None and problem.subject_id == subject, (kc_id, seed)
        assert problem.atlas_kc_id == kc_id and kc_id.startswith(unit_id + "."), (kc_id, seed)
        runtime = [step.step_id for step in problem.steps]
        expected = [step["step_id"] for step in bank[kc_id]["steps"]]
        branches = [step["step_id"] for step in trees[kc_id]["step_branches"]]
        assert runtime == expected == branches == list(trees[kc_id]["step_branch_index"]), (
            kc_id,
            seed,
        )
        return problem

    result = run_quality_gate(
        items=[partial(materialize, entry["sub_kc_id"]) for entry in specs],
        registry=registry,
        raw_bank_specs=specs,
        seed_count=20,
        full_symbolic=True,
        require_independent_solver=True,
        respect_baseline_exemptions=False,
    )
    assert result.seed_count == 20 and result.mode == "full_symbolic"
    assert {"QG-1", "QG-2", "QG-3", "QG-3b", "QG-4", "QG-5", "QG-6", "QG-7"} <= result.stages.keys()
    assert result.stages["QG-1"].checked == 20 * len(specs)
    assert result.stages["QG-3b"].checked >= 21 * len(specs)
    for name, stage in result.stages.items():
        assert stage.checked and not stage.errors and not stage.warnings, (
            unit_id,
            name,
            stage.errors[:4],
            stage.warnings[:4],
        )
    assert result.passed


def _assert_choice_diagnoses(item, by_text):
    step = item["steps"][-1]
    by_key = {key: by_text[text] for key, text in step["options"].items() if text in by_text}
    assert len(by_key) == len(by_text) == len(step["options"]) - 1
    assert step["expected_answer"] not in by_key
    assert step["distractor_misconceptions"] == by_key
    assert {
        opt["key"]: opt["misconception_code"]
        for opt in item["final_options"]
        if opt.get("misconception_code")
    } == by_key
    if "eedi_choices" in item:
        assert {
            opt["answer_value"]: opt["misconception_code"]
            for opt in item["eedi_choices"]
            if not opt["is_correct"]
        } == by_key


def test_signed_mass_and_zero_boundary_diagnoses():
    spec = next(_bank(_J))
    for params, env in _instances(spec):
        item = _render_problem(spec, params, env)
        lighter = [int(n) for n in re.findall(r"\$(\d+)\$", item["stem_zh"]) if int(n) < 100]
        assert len(lighter) == 2 and "低于" in item["stem_zh"]
        delta = max(lighter) - 100
        assert item["final_answer"] == str(delta)
        _assert_choice_diagnoses(
            item,
            {
                str(-delta): "sign_inversion",
                "0": "domain_boundary_omitted",
                str(min(lighter) - 100): "jm_neg_num_order",
            },
        )
    transfer = spec["unseen_transfer"]
    numbers = [int(n) for n in re.findall(r"-?\d+", transfer["stem_zh"])]
    nonpositive = sorted(n for n in numbers if n <= 0)
    assert nonpositive == [-5, -2, 0] and "非正整数" in transfer["stem_zh"]
    assert transfer["final_answer"] == "$-5,-2,0$"
    _assert_choice_diagnoses(
        transfer,
        {
            "$-2,-5,0$": "jm_neg_num_order",
            "$-5,-2$": "domain_boundary_omitted",
            "$0,2,5$": "sign_inversion",
        },
    )


def test_u01_subset_and_fraction_scaffolds_leave_reasons_to_the_solution():
    cases = {
        "h_math.u01.t02.s2": ("未受限制", {"一种", "两种", "三种"}, "两种", "取或不取"),
        "h_math.u01.t09.s3": (
            "Q(x)=0",
            {"一律排除", "一律保留", "同为零时保留"},
            "一律排除",
            "分母",
        ),
    }
    covered = set()
    for question in _h_questions(*cases):
        kc = question["atlas_kc_id"]
        cue, choices, correct, explanation = cases[kc]
        for step in question["steps"]:
            if cue in step["prompt_zh"]:
                assert set(step["options"].values()) == choices
                assert step["options"][step["expected_answer"]] == correct
                assert explanation in step["hints"][-1]["prompt_zh"]
            for hint in step["hints"]:
                if cue in hint["prompt_zh"] and hint.get("sub_options"):
                    assert set(hint["sub_options"]) == choices, question["problem_id"]
                    assert hint["sub_expected"] == correct
                    assert (
                        explanation in step["why_zh"] or explanation in step["hints"][-1]["text_zh"]
                    )
                    covered.add(question["problem_id"])
    assert len(covered) == 12


def _edition_positions(subject, edition):
    from deeptutor.learning.atlas import project_curriculum_outline

    view = project_curriculum_outline(subject, edition)
    positions = {}
    for volume in view["volumes"]:
        for chapter in volume["chapters"]:
            for section in chapter["sections"]:
                title = section["title_zh"]
                # A section's content and any advance reading must fit the 183 px rail.
                assert 0 < len(title) <= 13 and not re.search(r"[$\\…]", title), title
                for kc in section["sub_kc_ids"]:
                    assert kc not in positions and kc.rsplit(".", 1)[0] in section["topic_ids"]
                    positions[kc] = (volume["volume_id"], chapter["chapter_id"], title)
    assert len(positions) == view["total_sub_kcs"] == _KC_COUNT[subject]
    return positions


def _later_prerequisites(subject, positions):
    order = {kc: i for i, kc in enumerate(positions)}
    return {
        (kc, parent)
        for kc in order
        for parent in get_atlas_registry().get_kc(kc).prerequisite_ids
        if parent in order and order[kc] < order[parent]
    }


def test_pep_2024_junior_math_revised_chapter_boundaries():
    from deeptutor.learning.atlas import load_edition_view

    view = load_edition_view(_J, "pep_2024")
    assert [len(v["chapters"]) for v in view["volumes"]] == [6, 6, 6, 6, 6, 4]
    positions = _edition_positions(_J, "pep_2024")
    for kc, chapter in {
        "u01.t01.s1": 1,
        "u01.t03.s1": 2,
        "u01.t06.s1": 3,
        "u01.t06.s2": 4,
        "u01.t10.s1": 5,
        "u02.t01.s1": 6,
        "u07.t03.s1": 16,
        "u07.t05.s1": 17,
        "u07.t02.s2": 18,
        "u10.t01.s1": 22,
        "u10.t02.s1": 23,
        "u13.t01.s1": 27,
        "u12.t10.s1": 29,
        "u12.t07.s1": 30,
        "u13.t07.s1": 31,
        "u14.t07.s1": 33,
        "u12.t11.s1": 34,
    }.items():
        assert positions[f"j_math.{kc}"][1] == f"ch{chapter:02}", kc
    order = list(positions)
    assert (
        order.index("j_math.u12.t11.s2")
        < order.index("j_math.u12.t12.s1")
        < order.index("j_math.u12.t11.s3")
    )
    assert positions["j_math.u12.t11.s1"][0] == "grade9_b"
    assert _later_prerequisites(_J, positions) == {("j_math.u13.t02.s1", "j_math.u12.t02.s2")}
    assert "先学原点对称" in positions["j_math.u13.t02.s1"][2]


def _option_width(text):
    # Compare visible symbols, discounting TeX command names, grouping and delimiters.
    text = re.sub(r"[\s$\{\}]|\\(?:left|right|[dt]?frac|mathrm|text)", "", text)
    text = re.sub(r"\\[a-zA-Z]+", "x", text)
    return sum(1 if ch.isascii() else 2 for ch in text)


def _assert_no_length_cue(item):
    def check(options, correct):
        width = _option_width(correct)
        other = max(_option_width(option) for option in options if option != correct)
        assert width - other < 4 or width < 1.35 * other, (item["problem_id"], correct, options)

    for step in item["steps"]:
        options = step.get("options")
        if isinstance(options, dict) and options and step["step_id"] != "s_matrix_blank":
            check(options.values(), options[step["expected_answer"]])
        for hint in step["hints"]:
            if hint.get("sub_options"):
                check(hint["sub_options"], hint["sub_expected"])
    if item.get("eedi_choices"):
        check([o["text_zh"] for o in item["eedi_choices"]], item["final_answer"])


def _assert_numeric_diagnoses(item, by_value):
    step = item["steps"][-1]
    expected = {str(value): code for value, code in by_value.items()}
    assert len(expected) == len(set(expected.values())) == 3
    assert item["final_answer"] not in expected
    assert step["distractor_misconceptions"] == expected
    if "eedi_choices" in item:
        assert {
            opt["text_zh"]: opt["misconception_code"]
            for opt in item["eedi_choices"]
            if not opt["is_correct"]
        } == expected


@pytest.mark.parametrize("topic", ["t02.s2", "t12.s1", "t15.s2"])
def test_junior_u01_short_options_and_reproducible_mistakes(topic):
    spec = next(s for s in _bank(_J) if s["sub_kc_id"] == f"j_math.u01.{topic}")
    transfer = spec["unseen_transfer"]
    _assert_no_length_cue(transfer)
    for params, env in _instances(spec):
        item = _render_problem(spec, params, env)
        _assert_no_length_cue(item)
        v, w = env["val_v"], env["val_w"]
        if topic == "t02.s2":
            assert v < w and int(item["final_answer"]) == abs(v - w) - abs(-v)
            _assert_numeric_diagnoses(
                item,
                {
                    v - w - v: "jm_abs_neg_sign_drop",
                    w - v: "formula_misapplied",
                    w - v + v: "sign_inversion",
                },
            )
        elif topic == "t12.s1":
            assert w != 0 and int(item["final_answer"]) == v
            _assert_choice_diagnoses(
                item,
                {
                    str(-v): "jm_transposition_no_flip",
                    str(w): "formula_misapplied",
                    "0": "domain_boundary_omitted",
                },
            )
        else:
            cost = 2 * v + 4 * w
            assert cost > 2 * v and int(item["final_answer"]) == v + (cost - 2 * v) / 4
            _assert_numeric_diagnoses(
                item,
                {
                    (cost - 2 * v) // 4: "domain_boundary_omitted",
                    cost // 2: "formula_misapplied",
                    w - v: "sign_inversion",
                },
            )
    if topic == "t02.s2":
        _assert_numeric_diagnoses(
            transfer,
            {
                -1: "jm_abs_neg_sign_drop",
                3: "formula_misapplied",
                5: "sign_inversion",
            },
        )
    elif topic == "t12.s1":
        assert transfer["final_answer"] == "全体实数" and "0x=0" in transfer["action_zh"]
        _assert_choice_diagnoses(
            transfer,
            {
                "无实数解": "domain_boundary_omitted",
                "仅 $x=1$": "jm_eq_param_coeff_zero",
                "仅 $x=0$": "formula_misapplied",
            },
        )
    else:
        _assert_numeric_diagnoses(
            transfer,
            {
                3: "domain_boundary_omitted",
                "10/3": "formula_misapplied",
                5: "jm_word_rate_work_unit",
            },
        )


def test_senior_u01_attainable_bounds():
    from fractions import Fraction

    kinds = Counter()
    for item in _h_questions("h_math.u01.t07.s3"):
        _assert_no_length_cue(item)
        stem = item["stem_zh"]
        denominator = re.search(r"(?:frac\{(\d+)\}\{x\}|(\d+)/x)", stem)
        square = int(denominator[1] or denominator[2])
        v = math.isqrt(square)
        assert square == v * v
        worked = item["steps"][-1]["hints"][-1]["prompt_zh"]
        if "x<0" in stem:
            kinds["negative"] += 1
            assert item["final_answer"] == str(-2 * v) and f"x=-{v}" in worked
            _assert_choice_diagnoses(
                item,
                {
                    str(2 * v): "hm_am_gm_sign_neg_miss",
                    str(-1 - square): "hm_am_gm_eq_unverified",
                    str(-square): "formula_misapplied",
                },
            )
        else:
            x = int(re.search(r"x\\(?:ge|le)\s*(-?\d+)", stem)[1])
            kinds["left" if x > 0 else "right"] += 1
            assert abs(x) > v and f"x={x}" in worked
            assert "等号" in worked and "第二个因子" in worked
            value = Fraction(item["final_answer"])
            assert value == x + Fraction(square, x)
            _assert_choice_diagnoses(
                item,
                {
                    str(2 * v if x > 0 else -2 * v): "hm_am_gm_eq_unverified",
                    str(x - Fraction(square, x)): "sign_inversion",
                    str(x + Fraction(v, x)): "formula_misapplied",
                },
            )
            options = list(map(Fraction, item["steps"][-1]["options"].values()))
            assert min(abs(value - other) for other in options if other != value) > Fraction(1, 100)
    assert kinds == {"left": 17, "right": 31, "negative": 31}


@lru_cache(maxsize=8192)
def _rational_option(text):
    from fractions import Fraction

    value = text.strip("$ ").replace("−", "-").replace(r"\,", "")
    value = re.sub(r"\\[dt]?frac\{(-?\d+)\}\{(\d+)\}", r"\1/\2", value)
    value = re.sub(r"\\[dt]?frac(\d)(\d)", r"\1/\2", value)
    if re.fullmatch(r"[+-]?\d+(?:\.\d+|/\d+)?", value):
        return Fraction(value)
    return None


def _assert_margin(subject, item):
    """Check the diagnostic pool too, even for entries without final_options."""
    correct = _rational_option(item["final_answer"])
    if correct is None:
        return
    last = next(step for step in reversed(item["steps"]) if step["step_id"] != "s_matrix_blank")
    values = {o["text_zh"] for o in item.get("eedi_choices", []) if not o["is_correct"]}
    if last["options"]:
        values.update(v for k, v in last["options"].items() if k != last["expected_answer"])
    else:
        values.update(last["distractor_misconceptions"])
    # Reserve ten times the school verifier's rounding allowance, even for
    # exact choice tables that could later be served as typed exercises.
    if subject == _J:
        margin = max(1, abs(correct)) / 100
    else:
        margin = 0.01 if re.search("卡方|chi|χ|独立性检验", item["stem_zh"]) else 0.001
    for text in values:
        wrong = _rational_option(text)
        if wrong is not None:
            assert abs(wrong - correct) > margin, (item["problem_id"], correct, wrong, margin)


def _unit_questions(subject, unit, *topics):
    unit_id = f"{subject}.u{unit:02}"
    specs = list(_load(_ATLAS / "banks" / subject / f"u{unit:02}.json")["specs"])
    packs = [(subject, "boss")]
    if subject == _H:
        packs.append(("h_math_part01", "variants"))
    for name, layer in packs:
        specs.extend(row["spec"] for row in _pack(name, layer) if row["spec"]["unit_id"] == unit_id)
    for spec in specs:
        if topics and not any(spec["sub_kc_id"] == f"{unit_id}.{t}" for t in topics):
            continue
        for params, env in _instances(spec):
            yield _render_problem(spec, params, env)
        yield spec["unseen_transfer"]


def test_junior_u01_reciprocals_and_order_of_operations():
    seen = Counter()
    for item in _unit_questions(_J, 1, "t04.s1"):
        _assert_margin(_J, item)
        if item["problem_id"] == "bank_j_math_u01_t04_s1":
            a, b, c = (int(n) for n in re.findall(r"\((-?\d+)\)", item["stem_zh"]))
            product = a * b * c
            assert product < 0 and _rational_option(item["final_answer"]) * product == 1
            _assert_choice_diagnoses(
                item,
                {
                    str(product): "jm_frac_div_no_flip",
                    f"1/{-product}": "sign_inversion",
                    str(-product): "formula_misapplied",
                },
            )
            seen["product"] += 1
        elif item["problem_id"] == "j_math.u01.boss03":
            a, b, c = map(int, re.findall(r"=(-?\d+)", item["stem_zh"]))
            left = a // b * c
            assert a == b * c and int(item["final_answer"]) == left - 1
            _assert_choice_diagnoses(
                item,
                {
                    "0": "jm_frac_div_no_flip",
                    str(1 - left): "sign_inversion",
                    str(left - a // b): "formula_misapplied",
                },
            )
            seen["parentheses"] += 1
        elif item["problem_id"].startswith("j_math.u01.boss03"):
            _assert_choice_diagnoses(
                item,
                {"10": "sign_inversion", "11": "formula_misapplied", "1": "jm_frac_div_no_flip"},
            )
            assert {o["text_zh"] for o in item["eedi_choices"]} == set(
                item["steps"][-1]["options"].values()
            )
    assert seen == {"product": 60, "parentheses": 40}


@pytest.mark.parametrize(
    ("subject", "unit"),
    [
        (_J, 1),
        (_H, 1),
        (_H, 2),
        (_J, 2),
        (_H, 3),
        (_J, 3),
        (_J, 4),
        (_H, 4),
        (_J, 5),
        (_H, 5),
        (_H, 6),
        (_J, 6),
    ],
)
def test_diagnostic_pool_minimum_numeric_distance(subject, unit):
    for item in _unit_questions(subject, unit):
        _assert_margin(subject, item)


def _assert_all_diagnoses(item, expected):
    if item["steps"][-1].get("options"):
        _assert_choice_diagnoses(item, expected)
    else:
        _assert_numeric_diagnoses(item, expected)


def test_senior_u01_strict_bounds_and_forbidden_poles():
    for item in _h_questions("h_math.u01.t09.s3"):
        stem = item["stem_zh"]
        fraction = re.search(r"frac\{x([+-]\d+)\}\{x([+-]\d+)\}", stem)
        numerator, pole = -int(fraction[1]), -int(fraction[2])
        closed = r"\le" in stem

        def interval(include_zero, include_pole):
            brackets = {numerator: include_zero, pole: include_pole}
            a, b = sorted(brackets)
            return (
                "$"
                + ("[" if brackets[a] else "(")
                + f"{a},{b}"
                + ("]" if brackets[b] else ")")
                + "$"
            )

        assert item["final_answer"] == interval(closed, False)
        _assert_all_diagnoses(
            item,
            {
                interval(not closed, False): "hm_ineq_endpt_eq_err",
                interval(closed, True): "domain_boundary_omitted",
                r"$(-\infty,"
                + str(numerator)
                + ("]$" if closed else ")$"): "hm_frac_ineq_cross_mul",
            },
        )

    for item in _h_questions("h_math.u01.t09.s2"):
        stem = item["stem_zh"]
        if "-(x-" in stem:
            v = int(re.search(r"\(x-(\d+)\)", stem)[1])
            assert item["final_answer"] == r"$(-\infty,0]$"
            _assert_all_diagnoses(
                item,
                {
                    r"$(-\infty,0)$": "hm_ineq_endpt_eq_err",
                    r"$[0,+\infty)$": "sign_inversion",
                    r"$(-\infty," + str(v * v) + "]$": "converse_confusion",
                },
            )
        else:
            coefficient = int(re.search(r"x\^2[+-](\d+)x", stem)[1])
            v = coefficient // 2
            strict = int(">0" in stem)
            assert 2 * v == coefficient and int(item["final_answer"]) == v * v + strict
            _assert_all_diagnoses(
                item,
                {
                    str(-v * v + strict): "sign_inversion",
                    str(v * v + 1 - strict): "hm_ineq_endpt_eq_err",
                    str(coefficient**2 + strict): "formula_misapplied",
                },
            )

    for item in _h_questions("h_math.u01.t09.s1"):
        stem = item["stem_zh"]
        if "不同实根" in stem:
            assert item["final_answer"] == "一个"
            _assert_all_diagnoses(
                item,
                {
                    "两个": "formula_misapplied",
                    "没有": "hm_ineq_endpt_eq_err",
                    "无穷多个": "domain_boundary_omitted",
                },
            )
        else:
            a, b = map(int, re.findall(r"\(x-(\d+)\)", stem))
            closed = "非负" in stem
            assert item["final_answer"] == (f"$[{a},{b}]$" if closed else f"$({a},{b})$")
            wrong = {
                text
                for text in item["steps"][-1]["options"].values()
                if text != item["final_answer"]
            }
            _assert_all_diagnoses(
                item,
                {
                    text: (
                        "sign_inversion"
                        if r"\cup" in text
                        else "domain_boundary_omitted"
                        if r"\infty" in text
                        else "hm_ineq_endpt_eq_err"
                    )
                    for text in wrong
                },
            )


def test_senior_u01_root_positions_and_endpoints():
    for item in _h_questions("h_math.u01.t10.s4"):
        _assert_no_length_cue(item)
        if "与 $0$ 的位置关系" in item["stem_zh"]:
            assert item["final_answer"] == "一负一正"
            assert "f(0)" in item["steps"][-1]["hints"][-1]["prompt_zh"]
        elif "开区间" in item["stem_zh"]:
            assert item["final_answer"] == "零个"
        else:
            assert "分别落在" in item["stem_zh"] and "全部" in item["stem_zh"]
            assert re.fullmatch(r"\$\d+<t<\d+\$", item["final_answer"])
            _assert_choice_diagnoses(
                item,
                {
                    text: (
                        "hm_ineq_endpt_eq_err"
                        if r"\le" in text
                        else "sign_inversion"
                        if "或" in text
                        else "domain_boundary_omitted"
                    )
                    for text in item["steps"][-1]["options"].values()
                    if text != item["final_answer"]
                },
            )


@pytest.mark.parametrize("subject", _SUBJECTS)
def test_school_math_kit_size_and_explicit_svg_text_paint(subject):
    folder = _ATLAS / "kit_v2" / "subjects"
    files = sorted(folder.glob(f"{subject}*.py"))
    assert files
    for path in files:
        lines = path.read_text(encoding="utf-8").splitlines()
        assert len(lines) < 950, (path.name, len(lines))

    def check_text(markup, key):
        for tag in re.findall(r"<text(?=[\s>])[^>]*>", markup, flags=re.I):
            assert re.search(r"""\s(?:class|fill)\s*=\s*["'][^"']+["']""", tag), (key, tag)

    prefix = "hmath_" if subject == _H else "math_"
    for key in TEMPLATE_BUILDERS:
        if key.startswith(prefix):
            for language in ("zh", "en"):
                check_text(render_visualizer_template(key, lang=language), key)
    for diagram in _pack(subject, "diagrams_v2"):
        check_text(diagram["diagram_svg"], diagram["target_id"])


def _check_kit_copy(subject, template, english_html):
    book = json.loads((_ATLAS / "subjects" / subject / "kit_en.json").read_text(encoding="utf-8"))
    view = book["templates"][template]
    assert "document.documentElement.lang === 'en'" in english_html
    for value in _walk_kit_copy(view):
        assert value.strip() and not re.search(r"[\u4e00-\u9fff]", value)
        assert value.replace("<", r"\u003c") in english_html, (template, value)
    assert len(view["texts"][".ve-cap li"]) == len(re.findall(r"<li\b", english_html))
    assert len(view["labels"]) == len(re.findall(r"<label\b", english_html))
    return view


def _walk_kit_copy(obj):
    if isinstance(obj, dict):
        for field in obj.values():
            yield from _walk_kit_copy(field)
    elif isinstance(obj, list):
        for value in obj:
            yield from _walk_kit_copy(value)
    else:
        yield obj


def _kit_attrs(markup, element_id):
    tag = re.search(rf'<[^<>]+\bid="{re.escape(element_id)}"[^<>]*>', markup)
    assert tag, element_id
    return dict(re.findall(r'([\w:-]+)="([^"]*)"', tag.group()))


@pytest.mark.parametrize(
    ("a", "b", "raw", "x"), [(3, 3, 1.24, 1.2), (4, -3, -4.67, -4.7), (-3, 5, 7.76, 7.8)]
)
def test_junior_number_line_uses_one_grid_for_distance_and_reset(a, b, raw, x):
    template = "math_numline_abs_v1"
    params = {"x": raw, "a": a, "b": b, "mode": "ineq"}
    html = render_visualizer_template(template, params=params)
    slider = _kit_attrs(html, "nl-x")
    assert float(slider["value"]) == x and slider["step"] == "0.1"
    total = abs(x - a) + abs(x - b)
    assert f"|x-a|+|x-b| = {total:.1f}</span>" in html
    assert float(_kit_attrs(html, "mna-vpt")["cx"]) == pytest.approx(320 + x * 30)
    assert float(_kit_attrs(html, "mna-vpt")["cy"]) == pytest.approx(350 - 4.5 * total)
    assert "sl.value=sl.defaultValue" in html
    assert "a>=b" in html and "target>a&&target<=b" in html
    assert "当两定点重合" in html
    en = render_visualizer_template(template, params=params, lang="en")
    view = _check_kit_copy(_J, template, en)
    assert "a < x ≤ b" in view["terms"]["inside"]
    assert "empty" in view["terms"]["empty"]


def test_number_line_narrow_plot_and_english_zoom_labels():
    html = render_visualizer_template("math_numline_abs_v1", params={"a": -5, "b": -5}, lang="en")
    assert ".frame:not(.lk-expanded)" in html and "font-size:22px" in html
    left = _kit_attrs(html, "nl-a-lbl")
    right = _kit_attrs(html, "nl-b-lbl")
    assert left["text-anchor"] == "end" and right["text-anchor"] == "start"
    assert float(left["x"]) < float(right["x"])
    assert _kit_attrs(html, "mna-formula")["y"] == _kit_attrs(html, "nl-head")["y"]
    for label in ("Enlarge diagram", "Fit to width", "Scroll horizontally"):
        assert label in html


def test_number_line_inequalities_show_both_rays_even_if_the_intersection_is_empty():
    for a, b in [(2, -3), (-6, -6), (-2, 4)]:
        html = render_visualizer_template(
            "math_numline_abs_v1", params={"mode": "ineq", "a": a, "b": b}
        )
        rows = [_kit_attrs(html, f"nl-seg{i}-lbl") for i in [1, 2]]
        assert int(rows[0]["y"]) - int(rows[1]["y"]) >= 32
        for num, x, paint in ((1, a, "var(--surface)"), (2, b, "var(--info)")):
            dot = _kit_attrs(html, f"nl-end{num}")
            assert int(dot["cx"]) == 320 + x * 30 and dot["fill"] == paint
            assert dot["cy"] == _kit_attrs(html, f"nl-seg{num}")["y1"]
        assert "x > " in html and "x ≤ " in html


def test_junior_u02_prism_edges_and_cube_nets_match_the_folding_lab():
    lab = render_visualizer_template("math_solid_net_view_v1")
    nets, _ = json.JSONDecoder().raw_decode(lab.split("var nets=", 1)[1])
    shapes = {
        _canonical_shape(
            {(x, y) for y, row in enumerate(grid) for x, c in enumerate(row) if c.strip()}
        )
        for grid in itertools.chain.from_iterable(nets.values())
    }
    assert len(shapes) == 11
    assert _canonical_shape(set(itertools.product(range(3), range(2)))) not in shapes
    seen = set()
    for spec in _bank(_J):
        if not spec["sub_kc_id"].startswith("j_math.u02.t01."):
            continue
        topic = spec["sub_kc_id"][-2:]
        ut = spec["unseen_transfer"]
        _assert_no_length_cue(ut)
        for params, env in _instances(spec):
            item = _render_problem(spec, params, env)
            n = env["val_v"]
            if topic == "s1":
                assert int(item["final_answer"]) == 3 * n
                _assert_choice_diagnoses(
                    item,
                    {
                        str(n + 2): "jm_solid_face_edge_mix",
                        str(2 * n): "domain_boundary_omitted",
                        str(n): "formula_misapplied",
                    },
                )
            elif topic == "s2":
                stem = item["stem_zh"]
                i, j = map(int, re.findall(r"第 \$(\d)\$ 格", stem))
                seen.add((i, j))
                points = {(k, 0) for k in range(4)} | {(i - 1, 1), (j - 1, -1)}
                assert _canonical_shape(points) in shapes
                invalid_first = stem.index("两行三列") < stem.index("横排四格")
                assert item["final_answer"] == ("甲不能，乙能" if invalid_first else "甲能，乙不能")
                assert {o["text"] for o in item["final_options"]} == {
                    f"甲{a}，乙{b}" for a, b in itertools.product(("能", "不能"), repeat=2)
                }
                assert "三个面" in item["steps"][-1]["action_zh"]
            else:
                assert topic == "s3"
                assert int(item["final_answer"]) == n + 2
                _assert_numeric_diagnoses(
                    item,
                    {
                        n + 4: "jm_solid_face_edge_mix",
                        n + 1: "jm_net_opposite_face_err",
                        n + 3: "domain_boundary_omitted",
                    },
                )
        if topic == "s2":
            assert ut["final_answer"] == "第 $4$ 格和第 $6$ 格"
            assert all("格和第" in opt["text"] for opt in ut["final_options"])
        if topic == "s3":
            assert "4,5,6,7" in ut["stem_zh"] and "最下" in ut["stem_zh"]
            assert ut["final_answer"] == "3"
    assert seen == set(itertools.product(range(1, 5), repeat=2))


def test_junior_u02_cube_boss_uses_adjacent_and_opposite_faces():
    boss = next(
        row["spec"] for row in _pack(_J, "boss") if row["spec"]["problem_id"] == "j_math.u02.boss01"
    )
    for item in (boss, boss["unseen_transfer"]):
        for step in item["steps"]:
            assert "jm_seg_point_order_omit" not in step["distractor_misconceptions"].values()
            assert not re.search("圆锥|圆柱|球有", str(step["hints"]))
    for params, env in _instances(boss):
        item = _render_problem(boss, params, env)
        a, b = env["val_v"], env["val_w"]
        assert int(item["final_answer"]) == sum((a, b, a + b, 2 * b))
        _assert_choice_diagnoses(
            item,
            {
                str(a + 3 * b): "formula_misapplied",
                str(2 * a + 3 * b): "domain_boundary_omitted",
                str(3 * a + 4 * b): "jm_net_opposite_face_err",
            },
        )
    ut = boss["unseen_transfer"]
    assert "桌面" in ut["stem_zh"]
    assert "32-26=6" in ut["steps"][-1]["action_zh"] and "抵消" not in str(ut["concept_rubric"])
    _assert_choice_diagnoses(
        ut, {"-6": "sign_inversion", "58": "formula_misapplied", "10": "jm_net_opposite_face_err"}
    )


def test_senior_u02_square_roots_and_zero_powers():
    kinds = Counter()
    for item in _h_questions("h_math.u02.t02.s1", "h_math.u02.t02.s2"):
        _assert_no_length_cue(item)
        stem = item["stem_zh"]
        first, last = item["steps"]
        assert last["hints"][1]["prompt_zh"] == first["prompt_zh"]
        assert set(last["hints"][1]["sub_options"]) == set(first["options"].values())
        if "^0" not in stem:
            assert "零次幂" not in str(first["hints"]) + first["prompt_zh"]
        if stem.count(r"\sqrt") == 2:
            assert "分母" in first["prompt_zh"]
        assert "因为" not in str(last["hints"][1]["sub_options"])
        a, b = sorted(map(int, re.findall(r"(?<!\d)[1-9]\d*", stem)))
        assert a < b
        if "^0" in stem:
            kinds["power"] += 1
            assert item["final_answer"] == rf"$[{a},{b})\cup({b},+\infty)$"
            _assert_all_diagnoses(
                item,
                {
                    rf"$[{a},+\infty)$": "domain_boundary_omitted",
                    rf"$({a},{b})\cup({b},+\infty)$": "hm_ineq_endpt_eq_err",
                    rf"$({b},+\infty)$": "formula_misapplied",
                },
            )
        elif r"\sqrt{\frac" in stem or r"\sqrt{\dfrac" in stem:
            kinds["quotient"] += 1
            assert item["final_answer"] == f"$[{a},{b})$"
            _assert_all_diagnoses(
                item,
                {
                    f"$({a},{b})$": "hm_ineq_endpt_eq_err",
                    f"$[{a},{b}]$": "domain_boundary_omitted",
                    rf"$[{a},{b})\cup({b},+\infty)$": "hm_frac_ineq_cross_mul",
                },
            )
        elif stem.count(r"\sqrt") == 2:
            kinds["separate"] += 1
            assert item["final_answer"] == f"$({a},{b}]$"
            _assert_all_diagnoses(
                item,
                {
                    f"$({a},{b})$": "hm_ineq_endpt_eq_err",
                    f"$[{a},{b}]$": "domain_boundary_omitted",
                    f"$[{a},{b})$": "formula_misapplied",
                },
            )
        else:
            kinds["denominator"] += 1
            assert item["final_answer"] == rf"$(-\infty,{b})$"
            _assert_all_diagnoses(
                item,
                {
                    rf"$(-\infty,{b}]$": "domain_boundary_omitted",
                    f"$[{a},{b})$": "formula_misapplied",
                    rf"$({b},+\infty)$": "sign_inversion",
                },
            )
    assert kinds == {"power": 26, "quotient": 48, "separate": 31, "denominator": 62}


def test_senior_u02_removable_factor_still_excludes_its_zero():
    spec = next(
        r["spec"] for r in _pack(_H, "boss") if r["spec"]["problem_id"] == "h_math.u02.boss01"
    )
    for params, env in _instances(spec):
        item = _render_problem(spec, params, env)
        a, b, c = item["steps"]
        n, m = env["val_v"], env["val_w"]
        assert 0 < n < m
        assert "整数" in a["prompt_zh"] and int(a["options"][a["expected_answer"]]) == len(
            range(m + 1)
        )
        assert int(b["options"][b["expected_answer"]]) == n
        assert int(item["final_answer"]) == sum(i != n for i in range(m + 1))
        _assert_choice_diagnoses(
            item,
            {
                str(m + 1): "hm_func_same_dom_only_rule",
                str(m - 1): "hm_ineq_endpt_eq_err",
                str(sum(range(m + 1))): "formula_misapplied",
            },
        )
        assert "原分母" in c["hints"][0]["prompt_zh"]
    tr = spec["unseen_transfer"]
    assert tr["final_answer"] == str(sum(set(range(11)) - {5}))
    assert "零次幂" not in str(tr["steps"])
    _assert_choice_diagnoses(
        tr,
        {
            "5": "domain_boundary_omitted",
            "55": "hm_func_same_dom_only_rule",
            "10": "formula_misapplied",
        },
    )


def test_senior_u02_principal_square_root_not_both_real_roots():
    for item in _h_questions("h_math.u02.t02.s1", "h_math.u02.t02.s2"):
        words = str(item["steps"])
        assert not re.search(r"(?<!算术)平方根(?:一定|总是|是|为|必须)?(?:非负|大于零|为正)", words)


def test_junior_solid_net_data_survives_english_and_reset():
    template = "math_solid_net_view_v1"

    def grids(doc):
        return json.JSONDecoder().raw_decode(doc.split("var nets=", 1)[1])[0]

    zh = render_visualizer_template(template)
    en = render_visualizer_template(template, lang="en")
    # An empty English grid used to pass SVG audits: the labels were also the face IDs.
    assert grids(en) == grids(zh)
    assert {name: len(grids(en)[name]) for name in grids(en)} == {
        "141": 6,
        "231": 3,
        "222": 1,
        "33": 1,
    }
    view = _check_kit_copy(_J, template, en)
    assert view["terms"]["faces"] == ["Top", "Base", "Front", "Back", "Left", "Right"]
    for doc in (zh, en):
        assert _kit_attrs(doc, "snv-show")["type"] == "checkbox"
        assert "show.checked=show.defaultChecked" in doc
        assert "tx.setAttribute('class','th')" in doc
        assert "#snv-cells text" in doc
        front, left, top = [
            dict(
                re.findall(
                    r'([\w:-]+)="([^"]*)"',
                    doc.split(f'id="snv-v-{face}"', 1)[1].split("<rect", 1)[1].split(">", 1)[0],
                )
            )
            for face in ("front", "left", "top")
        ]
        assert front["x"] == top["x"] and front["width"] == top["width"]
        assert front["y"] == left["y"] and front["height"] == left["height"]
        assert left["width"] == top["height"]


def test_junior_u02_endpoints_segment_counts_and_midpoints():
    from fractions import Fraction

    topics = {"t02.s1", "t02.s2", "t02.s3", "t03.s1", "t03.s2", "t03.s3", "t06.s1"}
    order = "jm_seg_point_order_omit"
    form = "formula_misapplied"
    cond = "domain_boundary_omitted"
    sign = "sign_inversion"
    direction = "jm_numline_dist_one_side"
    cases = Counter()
    for spec in _bank(_J):
        key = spec["sub_kc_id"]
        if not key.startswith("j_math.u02.") or key[-6:] not in topics:
            continue
        topic = key[-6:]
        for params, env in _instances(spec):
            item = _render_problem(spec, params, env)
            last = item["steps"][-1]
            _assert_no_length_cue(item)
            n = env["val_v"]
            m = env.get("val_w")
            cases[topic] += 1
            if topic == "t02.s1":
                endpoint, other = re.search(
                    r"以 \$([A-Z])\$ 为端点、经过 \$([A-Z])\$", item["stem_zh"]
                ).groups()
                assert endpoint != other
                assert item["final_answer"] == "射线 $" + endpoint + other + "$"
                assert len({opt["text"] for opt in item["final_options"]}) == 4
                assert all(
                    "solid" not in code for code in last["distractor_misconceptions"].values()
                )
                continue
            elif topic == "t02.s2":
                assert 0 < n < m
                result = m - n
                expected = {m + n: order, n - m: sign, m: cond}
            elif topic == "t02.s3":
                result = sum(range(n))
                expected = {n * (n - 1): form, n - 1: order, n * n: cond}
            elif topic == "t03.s1":
                result = 2 * n
                expected = {n: order, 3 * n: cond, Fraction(3 * n, 2): form}
                assert "不同" in item["steps"][0]["prompt_zh"]
            elif topic == "t03.s2":
                assert 0 < n < m
                result = env["part_1"] * m // (n + m)
                expected = {3 * n: order, 3 * (n + m): cond, 3: form}
            elif topic == "t03.s3":
                lengths = {abs(n - m), n + m}
                assert 0 < n < m and len(lengths) == 2
                result = sum(lengths)
                expected = {m + n: order, 2 * n: sign, m - n: direction}
            else:
                assert "MP,PN" in str(item["steps"][0]["options"])
                assert "一半" not in str(last["hints"][1]["sub_options"])
                assert 0 < n < env["part_1"]
                result = Fraction(n, 2) + Fraction(env["part_1"] - n, 2)
                expected = {Fraction(n, 2): cond, 2 * m: form, Fraction(n, 2) + m: order}
            assert _rational_option(item["final_answer"]) == result
            options = last["options"]
            marked = {
                _rational_option(options[k] if options else k): code
                for k, code in last["distractor_misconceptions"].items()
            }
            assert marked == expected, (key, marked, expected)
            assert {
                _rational_option(opt["text_zh"]): opt["misconception_code"]
                for opt in item["eedi_choices"]
                if not opt["is_correct"]
            } == expected
        transfer = spec["unseen_transfer"]
        _assert_no_length_cue(transfer)
        if topic == "t02.s1":
            assert transfer["final_answer"] == "仅射线改变"
        if topic == "t03.s3":
            assert "-2" in transfer["action_zh"] and "5" in transfer["action_zh"]
        if topic == "t06.s1":
            assert "两倍" in transfer["action_zh"]
    assert cases.keys() == topics and min(cases.values()) >= 20


def test_junior_u02_line_boss_counts_and_relaxes_point_order():
    specs = {r["spec"]["problem_id"]: r["spec"] for r in _pack(_J, "boss")}
    for n in (2, 3):
        spec = specs[f"j_math.u02.boss{n:02}"]
        for params, env in _instances(spec):
            item = _render_problem(spec, params, env)
            a, b, c = item["steps"]
            x, y = env["val_v"], env["val_w"]
            targets = [int(t["options"][t["expected_answer"]]) for t in (a, b, c)]
            assert "jm_solid_face_edge_mix" not in str(item)
            if n == 2:
                count = x + 2
                assert targets == [1, (count - 1) * y, sum(range(count))]
                _assert_choice_diagnoses(
                    item,
                    {
                        str(count - 1): "jm_seg_point_order_omit",
                        str(count**2): "domain_boundary_omitted",
                        str(count * (count - 1)): "formula_misapplied",
                    },
                )
            else:
                assert targets == [2 * x, y, x + y]
                assert "中点" in b["hints"][1]["prompt_zh"]
        tr = spec["unseen_transfer"]
        if n == 2:
            assert tr["final_answer"] == str(1 + 2 + 2 + 1)
        else:
            assert "不再要求" in tr["stem_zh"] and tr["final_answer"] == "6"
            assert "24-18=6" in tr["action_zh"] and "24+18=42" in tr["action_zh"]


def _unit_specs_for_review(subject, unit, prefixes):
    unit_id = f"{subject}.u{unit:02}"
    specs = _load(_ATLAS / "banks" / subject / f"u{unit:02}.json")["specs"]
    if subject == _H:
        specs = itertools.chain(specs, (z["spec"] for z in _pack("h_math_part01", "variants")))
    for spec in specs:
        if spec["unit_id"] == unit_id and spec["sub_kc_id"].removeprefix(unit_id + ".").startswith(
            prefixes
        ):
            yield spec


def test_senior_u02_piecewise_endpoint_and_cross_interval_order():
    checked = Counter()
    for spec in _unit_specs_for_review(_H, 2, ("t03.",)):
        for params, env in _instances(spec):
            item = _render_problem(spec, params, env)
            stem = item["stem_zh"]
            topic = spec["sub_kc_id"][-2:]
            n, m = env["val_v"], env["val_w"]
            assert 0 < n < m
            first, last = item["steps"][:2]
            _assert_no_length_cue(item)
            if topic == "s3":
                decreasing = "严格递减" in stem
                slope = 2 if "2x+t" in stem else 1
                cut = m - (slope - 1) * n
                if slope == 1:
                    assert int(item["final_answer"]) == cut
                    _assert_all_diagnoses(
                        item,
                        {
                            str(n): "hm_piecewise_branch_err",
                            str(m + 1): "hm_ineq_endpt_eq_err",
                            str(m + n): "formula_misapplied",
                        },
                    )
                else:
                    assert item["final_answer"] == rf"$[{cut},+\infty)$"
                assert "等号" in last["action_zh"] and "左段" in last["action_zh"]
                assert "x_1" in first["prompt_zh"] and "x_2" in first["prompt_zh"]
                assert (">" if decreasing else "<") in first["options"][first["expected_answer"]]
                # Weak inequalities on every cross-pair can also imply strict order
                # when a branch is open and strictly monotone. Use disjoint relations.
                for choice in first["options"].values():
                    assert re.fullmatch(r"\$[fg]\(x_1\)[<=>][fg]\(x_2\)\$", choice)
                # At equality the unoccupied limit on the left is attained on the right only.
                for delta in (-1, 0, 1):
                    t = cut + delta
                    left = t - n + 0.5 if decreasing else n - 0.5 + m
                    right = -n + m if decreasing else slope * n + t
                    assert (left > right if decreasing else left < right) == (delta >= 0)
                checked[("order", decreasing, slope)] += 1
            elif topic == "s2":
                assert "外层总沿用" not in str(item["steps"])
                if "仪表" in stem:
                    assert item["final_answer"] == "$-" + str(m) + "$ 和 $" + str(n) + "$"
                else:
                    assert int(item["final_answer"]) == (3 * m if "3x" in stem else m)
                    if "3x" in stem:
                        _assert_all_diagnoses(
                            item,
                            {
                                str(m): "formula_misapplied",
                                str(2 * m): "hm_piecewise_branch_err",
                                str(-3 * m): "sign_inversion",
                            },
                        )
                    assert "内层" in first["prompt_zh"] or "外层" in first["prompt_zh"]
            elif "最大值" in stem:
                _assert_all_diagnoses(
                    item,
                    {
                        str(n): "hm_ineq_endpt_eq_err",
                        str(n + m): "formula_misapplied",
                        "不存在": "hm_piecewise_branch_err",
                    },
                )
        _assert_no_length_cue(spec["unseen_transfer"])
    assert checked == {("order", False, 1): 53, ("order", True, 1): 30, ("order", False, 2): 30}


def test_senior_u02_composition_boss_chooses_the_outer_branch_again():
    boss = next(
        row["spec"] for row in _pack(_H, "boss") if row["spec"]["problem_id"] == "h_math.u02.boss03"
    )
    for params, env in _instances(boss):
        item = _render_problem(boss, params, env)
        a, b, c = item["steps"]
        n, m = env["val_v"], env["val_w"]
        assert 0 < n < m
        assert int(a["options"][a["expected_answer"]]) == n
        assert int(b["options"][b["expected_answer"]]) == m
        assert int(item["final_answer"]) == 2 * m - n
        _assert_choice_diagnoses(
            item,
            {
                str(2 * m): "hm_piecewise_branch_err",
                str(m - n): "formula_misapplied",
                str(m): "domain_boundary_omitted",
            },
        )
        assert "内层" in c["hints"][1]["prompt_zh"]
    transfer = boss["unseen_transfer"]
    assert int(transfer["final_answer"]) == 13
    assert "严格递增" not in str(transfer["steps"])
    assert "右端" in transfer["steps"][-1]["action_zh"]


def test_junior_u02_clock_units_and_angle_constructions():
    from fractions import Fraction

    group = {"t04.s1", "t04.s2", "t04.s3", "t04.s4", "t05.s1", "t05.s2", "t05.s3"}
    specs = {spec["sub_kc_id"][-6:]: spec for spec in _bank(_J) if spec["unit_id"] == "j_math.u02"}
    for topic in group:
        spec = specs[topic]
        _assert_no_length_cue(spec["unseen_transfer"])
        for params, env in _instances(spec):
            item = _render_problem(spec, params, env)
            _assert_no_length_cue(item)
            x = env["val_v"]
            if topic == "t04.s1":
                assert int(item["final_answer"]) == 360 * x // 60
                options = {
                    _rational_option(o["text"]): o["misconception_code"]
                    for o in item["final_options"]
                    if o.get("misconception_code")
                }
                assert options == {
                    x: "jm_word_rate_work_unit",
                    Fraction(x, 2): "formula_misapplied",
                    Fraction(360 * x, 100): "jm_angle_dms_base100",
                }
            elif topic == "t04.s2":
                m = env["val_w"]
                assert int(item["final_answer"]) == (60 * x + m) * 60 + 30
                _assert_numeric_diagnoses(
                    item,
                    {
                        10000 * x + 100 * m + 30: "jm_angle_dms_base100",
                        3600 * x + m + 30: "formula_misapplied",
                        3600 * x + 60 * (m + 30): "jm_word_rate_work_unit",
                    },
                )
            elif topic == "t04.s4":
                assert "指定" in item["stem_zh"] and "同样半径" in item["stem_zh"]
                assert "弦" in item["final_answer"] and "弧" not in item["final_answer"]
            elif topic == "t05.s1":
                assert 0 < x < 90 and int(item["final_answer"]) == 270 - 2 * x
                _assert_choice_diagnoses(
                    item,
                    {
                        "90": "sign_inversion",
                        str(180 - x): "formula_misapplied",
                        str(180 - 2 * x): "jm_comp_supp_swap",
                    },
                )

    _assert_numeric_diagnoses(
        specs["t04.s2"]["unseen_transfer"],
        {70: "jm_angle_dms_base100", 90: "sign_inversion", 60: "formula_misapplied"},
    )
    naming = specs["t04.s1"]["unseen_transfer"]
    assert "顶点" in naming["steps"][0]["prompt_zh"]
    assert "时针" not in str(naming["concept_rubric"])
    assert "时针" not in str(naming["steps"][-1]["hints"])
    rays = specs["t04.s3"]["unseen_transfer"]
    assert "同侧" in rays["action_zh"] and "异侧" in rays["action_zh"]
    assert int(rays["final_answer"]) == abs(2 - 3) + 2 + 3
    cards = {card["sub_kc_id"]: card for card in _pack(_J, "feynman")}
    trees = {tree["sub_kc_id"]: tree for tree in _pack(_J, "trees")}
    for topic, word in {
        "t04.s1": "分针",
        "t04.s2": "秒",
        "t04.s3": "同侧",
        "t04.s4": "弦",
        "t05.s1": "补角",
        "t05.s2": "方程",
        "t05.s3": "正北",
    }.items():
        kc = specs[topic]["sub_kc_id"]
        assert word in cards[kc]["boundary_counterexample_zh"]
        assert any(word in b["why_this_step_zh"] for b in trees[kc]["step_branches"])


def test_junior_u02_boss_directed_clock_turns_and_interior_bisectors():
    from fractions import Fraction

    bosses = {r["spec"]["problem_id"]: r["spec"] for r in _pack(_J, "boss")}
    directed = bosses["j_math.u02.boss04"]
    turns = []
    for params, env in _instances(directed):
        item = _render_problem(directed, params, env)
        h, m = env["val_v"], env["val_w"]
        turn = 30 * h + Fraction(m, 2) - 6 * m
        turns.append(turn)
        assert 0 < turn < 360
        assert "顺时针" in item["steps"][0]["prompt_zh"]
        assert "借一度" not in str(item["steps"])
        assert "jm_solid_face_edge_mix" not in str(item)
        assert _rational_option(item["final_answer"]) == turn / Fraction(11, 2)
        _assert_choice_diagnoses(
            item,
            {
                str(Fraction(60 * h, 11)): "domain_boundary_omitted",
                str(turn / Fraction(13, 2)): "sign_inversion",
                str(turn / 6): "formula_misapplied",
            },
        )
    assert min(turns) < 180 < max(turns)
    tr = directed["unseen_transfer"]
    assert _rational_option(tr["final_answer"]) == Fraction(337, 22)
    assert "一半" in tr["steps"][-1]["action_zh"]
    right = bosses["j_math.u02.boss05"]
    for params, env in _instances(right):
        item = _render_problem(right, params, env)
        a, b, c = item["steps"]
        small = 45 - env["val_v"]
        assert 0 < small < 45
        assert b["options"][b["expected_answer"]] == str(small)
        assert item["final_answer"] == "45"
        assert "内角平分线" in item["stem_zh"]
        assert "两倍" not in str(b["hints"][1]["sub_options"])
        assert "jm_angle_dms_base100" not in str(item["steps"])
    assert _rational_option(right["unseen_transfer"]["final_answer"]) == 43 + Fraction(47, 2)


def test_junior_u02_supplement_transfer_diagnostic_keys():
    spec = next(s for s in _bank(_J) if s["sub_kc_id"] == "j_math.u02.t05.s1")
    transfer = spec["unseen_transfer"]
    assert transfer["final_answer"] == "178"
    _assert_choice_diagnoses(
        transfer, {"182": "sign_inversion", "2": "formula_misapplied", "88": "jm_comp_supp_swap"}
    )


def test_senior_u02_parity_checks_domain_before_formula():
    choices = {"仅为奇函数", "仅为偶函数", "既奇又偶", "非奇非偶"}
    cases = set()
    for item in _unit_questions(_H, 2, "t06.s1"):
        _assert_no_length_cue(item)
        stem = item["stem_zh"]
        last = item["steps"][-1]
        if ".boss05" in item["problem_id"]:
            limit = int(re.search(r"\[-(\d+),", stem).group(1))
            n = int(re.search(r"f\(-(\d+)\)", stem).group(1))
            assert 0 < n < limit
            middle = item["steps"][1]
            assert middle["options"][middle["expected_answer"]] == str(n * n + n)
            assert set(map(int, middle["options"].values())) == {
                n * n,
                n * n - n,
                n * n + n,
                -n * n - n,
            }
            outside = r"\ge" in stem
            candidates = range(-limit, limit + 1)
            assert int(item["final_answer"]) == sum(
                (k * k + n >= n * n + n) == outside for k in candidates
            )
            _assert_choice_diagnoses(
                item,
                {
                    str(2 * (limit - n) if outside else 2 * n + 1): "hm_ineq_endpt_eq_err",
                    str(limit - n + 1 if outside else n): "hm_abs_neg_branch_drop",
                    str(2 * limit + 1 if outside else 2 * n): "domain_boundary_omitted",
                },
            )
            continue
        assert set(last["options"].values()) == choices
        if "/x" in stem:
            coefficient, lower, upper = map(int, re.findall(r"(?<!\d)[1-9]\d*", stem))
            assert coefficient and lower == upper and r"0)\cup(0" in stem
            assert item["final_answer"] == "仅为奇函数"
            assert "0" in last["action_zh"] and "-g(x)" in last["action_zh"]
        else:
            left, right = map(int, re.search(r"\[-(\d+),(\d+)\]", stem).groups())
            assert left < right
            assert item["final_answer"] == "非奇非偶"
            assert f"-{right}" in last["action_zh"]
        cases.add(item["final_answer"])
    assert cases == {"仅为奇函数", "非奇非偶"}


def test_senior_u02_parity_values_and_graph_witnesses():
    from fractions import Fraction

    for item in _unit_questions(_H, 2, "t06.s2", "t06.s3", "t08.s3"):
        _assert_no_length_cue(item)
        stem = item["stem_zh"]
        answer = item["final_answer"]
        step = item["steps"][-1]
        if item["sub_kc_id"].endswith("t06.s2"):
            if "x>0" in stem:
                a, b, x = map(int, re.search(r"=(\d+)x\+(\d+).*?\(-(\d+)\)", stem).groups())
                assert int(answer) == -(a * x + b)
                _assert_choice_diagnoses(
                    item,
                    {
                        str(a * x + b): "sign_inversion",
                        str(-a * x + b): "hm_piecewise_branch_err",
                        str(-a * x): "formula_misapplied",
                    },
                )
            elif r"x\le0" in stem:
                a, b, x = map(int, re.search(r"=(\d+)-(\d+)x.*?\((\d+)\)", stem).groups())
                assert int(answer) == a + b * x
                _assert_choice_diagnoses(
                    item,
                    {
                        str(a - b * x): "hm_piecewise_branch_err",
                        str(-a - b * x): "sign_inversion",
                        str(b * x): "formula_misapplied",
                    },
                )
            else:
                assert int(answer) == int(re.search(r"\+(\d+)\$", stem).group(1))
        elif item["sub_kc_id"].endswith("t06.s3"):
            if "比较" in stem:
                negative, positive = map(int, re.findall(r"g\(-?([1-9]\d*)\)", stem))
                assert negative > positive
                assert answer == f"$g(-{negative})<g({positive})<g(0)$"
            else:
                endpoint = int(re.search(r"f\(-?(\d+)\)", stem).group(1))
                assert answer == f"$(-{endpoint},{endpoint})$"
                assert "等号" in step["action_zh"]
        elif r"\frac" in stem:
            assert answer == "原点"
        else:
            if "g(x)" in stem:
                p, q = map(int, re.search(r"=(\d+)/\(x\^2\+(\d+)\)", stem).groups())
                assert answer == f"关于纵轴对称且经过 $(0,{Fraction(p, q)})$"
            else:
                p = int(re.search(r"=(\d+)x/", stem).group(1))
                assert answer == f"关于原点对称且经过 $(1,{Fraction(p, 2)})$"
            assert all("对称且经过" in opt for opt in step["options"].values())


def test_junior_u02_minor_clock_angle_and_rotating_rays():
    from fractions import Fraction

    observed = {}
    for spec in _bank(_J):
        if not spec["sub_kc_id"].startswith("j_math.u02.t06.s") or spec["sub_kc_id"].endswith(
            ".s1"
        ):
            continue
        topic = spec["sub_kc_id"][-2:]
        for params, env in _instances(spec):
            item = _render_problem(spec, params, env)
            n = env["val_v"]
            if topic == "s3":
                minute, hour = 6 * n, Fraction(n, 2)
                gap = abs(minute - hour)
                assert 0 < gap < 360
                observed[n] = min(gap, 360 - gap)
                assert _rational_option(item["final_answer"]) == observed[n]
                if gap > 180:
                    assert "360" in item["steps"][1]["action_zh"]
                other = (minute + hour) % 360
                expected = {
                    min(minute, 360 - minute): "formula_misapplied",
                    hour: "domain_boundary_omitted",
                    min(other, 360 - other): "sign_inversion",
                }
                assert {
                    _rational_option(o["text"]): o["misconception_code"]
                    for o in item["final_options"]
                    if o.get("misconception_code")
                } == expected
            elif topic == "s2":
                m = env["val_w"]
                assert 0 < n + m < 90
                assert "内角平分线" in item["stem_zh"]
                assert _rational_option(item["final_answer"]) == n + m
            else:
                assert topic == "s4"
                m = env["val_w"]
                assert _rational_option(item["final_answer"]) == Fraction(m, n)
                first = item["steps"][0]
                assert all("，" not in opt for opt in first["options"].values())
                assert "半圈" in first["why_zh"]
            _assert_no_length_cue(item)
        ut = spec["unseen_transfer"]
        if topic == "s3":
            assert "固定" in ut["stem_zh"] and "同向" in ut["stem_zh"]
            assert _rational_option(ut["final_answer"]) == Fraction(2, 5 - 2)
    assert len(observed) == 24
    assert observed[32] == 176 and observed[33] == Fraction(357, 2)
    assert observed[59] == Fraction(71, 2)


def test_senior_u02_guaranteed_period_and_which_axis():
    from fractions import Fraction

    seen = Counter()
    for item in _unit_questions(_H, 2, "t07.s1", "t07.s2", "t07.s3", "t07.s4"):
        stem = item["stem_zh"]
        key = item["sub_kc_id"][-6:]
        answer = item["final_answer"]
        _assert_no_length_cue(item)
        seen[key] += 1
        if key == "t07.s1":
            if m := re.search(r"f\((\d+)\+x\)=f\((\d+)-x\)", stem):
                a, b = map(int, m.groups())
                assert ("任意实数" in stem or "在实数集上满足" in stem) and _rational_option(
                    answer
                ) == Fraction(a + b, 2)
            elif m := re.search(r"f\(x\)\+f\((\d+)-x\)=(\d+)", stem):
                a, b = map(int, m.groups())
                assert (
                    ("任意实数" in stem or "在实数集上满足" in stem)
                    and answer == f"$({a // 2},{b // 2})$"
                    and a % 2 == b % 2 == 0
                )
            else:
                _, b = map(int, re.search(r"\((\d+),(\d+)\)", stem).groups())
                assert int(answer) == 2 * b - 1
        elif key == "t07.s2":
            assert "任意实数" in stem
            step = item["steps"][-1]
            if "1/g(x)" in stem:
                assert r"g(x)\ne0" in stem
                h, v, t = map(
                    int, re.search(r"g\(x\+(\d+)\).*?g\(0\)=(\d+).*?g\((\d+)\)", stem).groups()
                )
                assert t == 3 * h and _rational_option(answer) == Fraction(1, v)
            elif "f(0)=" in stem:
                assert int(answer) == -3
            else:
                h = int(re.search(r"f\(x\+(\d+)\)", stem).group(1))
                if ".boss06" in item["problem_id"]:
                    step = item["steps"][0]
                    v = int(re.search(r"f\(1\)=(\d+)", stem).group(1))
                    t = int(re.search(r"求 \$f\((\d+)\)", stem).group(1))
                    count, rem = divmod(t + 1, h)
                    assert h > 2 and rem == 0 and int(answer) == (-1) ** (count + 1) * v
                    assert "倍平移量" not in step["prompt_zh"]
                else:
                    assert "不恒为零" in stem
                options = {_rational_option(value) for value in step["options"].values()}
                assert options == {Fraction(h, 2), h, 2 * h, 3 * h}
                assert _rational_option(step["options"][step["expected_answer"]]) == 2 * h
                assert "最小" in step["action_zh"]
        elif key == "t07.s3":
            period, start, value, target = map(int, re.findall(r"-?\d+", stem))
            assert "一个周期" in stem
            assert (target + start) % period == 0
            assert int(answer) == (-value if "奇函数" in stem else value)
        else:
            assert "任意实数" in stem and "$x,y$" in stem
            a, b, c = re.search(r"[fg]\((\d+)\)=(\d+).*?[fg]\((-[\d/]+)\)", stem).groups()
            if "g(x)g(y)" in stem:
                assert Fraction(c) == -int(a)
                assert _rational_option(answer) == Fraction(1, int(b))
                assert r"\ne0" in item["steps"][-1]["action_zh"]
            else:
                assert _rational_option(answer) == Fraction(c) * int(b) / int(a)
    assert len(seen) == 4 and min(seen.values()) > 45


@pytest.mark.parametrize("subject", [_J, _H])
def test_l2_bilingual_choices_do_not_single_out_the_solution(subject):
    flagged = set()
    for key in KC_TEMPLATE_REGISTRY:
        if not key.startswith(subject + "."):
            continue
        for unseen in (False, True):
            for card in _checkpoints(key, unseen):
                for lang_index, lang in enumerate(("zh", "en")):
                    answer = getattr(card, "correct_" + lang)
                    others = [o[lang_index] for o in card.distractors]
                    width = _option_width(answer)
                    longest = max(map(_option_width, others))
                    if width - longest >= 4 and width >= 1.35 * longest:
                        flagged.add((key, unseen, lang))
                if key == "h_math.u12.t06.s3" and not unseen:
                    a, n = map(
                        int, re.search(r"a_1\s*=\s*(\d+).*?S_\{(\d+)\}", card.stem_zh).groups()
                    )
                    assert card.correct_zh == card.correct_en == f"${a * n}$"
                if key == "h_math.u14.t01.s1" and unseen:
                    assert "times" not in card.correct_en
                if key == "j_math.u11.t09.s1" and not unseen:
                    assert all("vertex" in en and "顶点" in zh for zh, en, _ in card.distractors)
                if key == "j_math.u11.t11.s2" and not unseen:
                    for text in [card.correct_en, *(o[1] for o in card.distractors)]:
                        match = re.fullmatch(r"max (-?\d+), min (-?\d+), diff (\d+)", text)
                        assert match, text
                        high, low, gap = map(int, match.groups())
                        assert high - low == gap
    assert not flagged, sorted(flagged)


def test_senior_u02_function_inputs_and_output_witnesses():
    for item in _unit_questions(_H, 2, "t01.s1", "t01.s2", "t01.s3", "t02.s3"):
        _assert_no_length_cue(item)
        stem = item["stem_zh"]
        last = item["steps"][-1]
        opts = last["options"]
        answer = item["final_answer"]
        key = item["sub_kc_id"][-6:]
        if key == "t01.s1":
            if "y^2" in stem:
                n = int(re.search(r"y\^2=x-(\d+)", stem).group(1))
                assert f"$x={n + 1}$" in stem
                assert answer == "$1,2$"
                assert "两个" in last["action_zh"]
                assert set(opts.values()) == {"$1,2$", "$1,1$", "$0,2$", "$2,2$"}
            else:
                inputs = set(map(int, re.findall(r"\d+", stem)))
                assert len(inputs) == 2
                for k, opt in opts.items():
                    pairs = list(map(int, re.findall(r"\d+", opt)))
                    assert len(pairs) % 2 == 0
                    assert (Counter(pairs[::2]) == Counter(inputs)) == (
                        k == last["expected_answer"]
                    )
        elif key == "t01.s2":
            if "自然定义域" in stem:
                assert answer == "定义域不同，公共部分同值"
                assert "无定义" in last["action_zh"]
            elif "仪器" in stem:
                assert r"\le u<" in answer
            else:
                v = int(re.search(r"x\^2-\d+\}\{x-(\d+)", stem).group(1))
                assert rf"x+{v}" in answer and rf"\ne {v}" in answer
        elif key == "t01.s3":
            if r"\dfrac" in stem:
                assert int(answer) == int(re.search(r"y=(\d+)\+", stem).group(1))
                assert r"\ne" in last["action_zh"]
            elif "x<" in stem:
                assert answer.startswith("$(") and "不能" in last["action_zh"]
            else:
                p, q = map(int, re.search(r"x\^2-(\d+)x\+(\d+)", stem).groups())
                assert answer == rf"$[{q - (p // 2) ** 2},+\infty)$"
        elif ".boss02" in item["problem_id"]:
            a, b, c = map(int, re.search(r"f\(x\+(\d+)\)=x\^2-(\d+)x\+(\d+)", stem).groups())
            target = a + b // 2
            assert int(answer) == (a * a + a * b + c if "求 $f(0)" in stem else target)
            assert "hm_ineq_endpt_eq_err" not in str(item["steps"])
        elif "2t-" in stem:
            d, b, y = map(int, re.search(r"2t-(\d+)\)=t\+(\d+).*?f\((\d+)\)", stem).groups())
            assert (y + d) % 2 == 0 and y != d
            assert int(answer) == (y + d) // 2 + b
            _assert_all_diagnoses(
                item,
                {
                    str(y + b): "hm_set_rep_var_confused",
                    str((y - d) // 2 + b): "sign_inversion",
                    str(y + d + b): "formula_misapplied",
                },
            )
        else:
            d, b, y = map(int, re.search(r"x\+(\d+)\)=x\^2\+(\d+).*?f\((\d+)\)", stem).groups())
            assert int(answer) == (y - d) ** 2 + b


@pytest.mark.parametrize(("angle", "mode"), [(20, "fz_u"), (73, "bend"), (160, "bisector")])
def test_junior_parallel_line_does_not_force_equal_angles(angle, mode):
    template = "math_angle_parallel_v1"
    params = {"angle": angle, "mode": mode}
    zh = render_visualizer_template(template, params=params)
    en = render_visualizer_template(template, params=params, lang="en")
    assert "平行线把折角分成两个相等的角" not in zh
    assert "不一定" in zh and "平分" in zh
    view = _check_kit_copy(_J, template, en)
    assert set(view["terms"]["pairs"]) == {"f", "z", "u"}
    for html in (zh, en):
        assert _kit_attrs(html, "ap-ang")["value"] == str(angle)
        offset = _kit_attrs(html, "ap-offset")
        assert int(offset["min"]) < 0 < int(offset["value"]) < int(offset["max"]) < 10
        assert "slider.value=slider.defaultValue" in html
        assert "tilt.value=tilt.defaultValue" in html
        assert "pair='f'" in html
        assert "ap-right" in html and "ap-split-up" in html
        assert all("class=" in t or "fill=" in t for t in re.findall(r"<text\b[^>]*>", html))


def test_senior_u02_monotonicity_requires_one_interval_and_ordered_inputs():

    for item in _unit_questions(_H, 2, "t04.s1", "t04.s2", "t04.s3"):
        _assert_no_length_cue(item)
        stem = item["stem_zh"]
        k = item["sub_kc_id"][-6:]
        ans = item["final_answer"]
        st = item["steps"][-1]
        if k == "t04.s1":
            if "反驳" in stem:
                n = int(re.search(r"x-(\d+)", stem).group(1))
                for key, opt in st["options"].items():
                    x, y = map(int, re.findall(r"-?\d+", opt))
                    assert x < y and n not in (x, y)
                    valid = 1 / (x - n) < 1 / (y - n)
                    assert valid == (key == st["expected_answer"])
            elif "-1/(x+" in stem:
                n, x, y = map(int, re.search(r"x\+(\d+)\).*?x=(-?\d+).*?x=(-?\d+)", stem).groups())
                assert x < -n < y and ans == f"$g({x})>0>g({y})$"
            else:
                assert "递减" in ans and "整体无单调性" in ans
                assert sum("整体" in opt for opt in st["options"].values()) >= 3
                assert "跨" in st["action_zh"]
        elif ".boss04" in item["problem_id"]:
            assert "移项得" not in str(item["steps"])
            assert "hm_monotone_interval_union" not in str(item["steps"])
            if "改为" in stem:
                assert ans == "85/2" and "递增" in st["action_zh"]
            else:
                n = int(re.search(r"x\+(\d+)/x", stem).group(1))
                root = math.isqrt(n)
                assert root**2 == n and int(ans) == 2 * root
                assert "st" in st["action_zh"]
        elif k == "t04.s2":
            if "a<b" in stem:
                n, m = map(int, re.search(r"\(x-(\d+)\)\^2.*?(\d+)\\le a", stem).groups())
                assert m > n and f"(b-a)(a+b-{2 * n})>0" in ans
                assert all("(b-a)" in opt or "(a-b)" in opt for opt in st["options"].values())
            elif "x<y" in stem:
                assert ans == "$g(x)>g(y)$"
            else:
                m, n = map(int, re.search(r"f\((\d+)\)-f\((\d+)\)", stem).groups())
                assert int(ans) == m - n
        else:
            limit, x = map(int, re.search(r"0,(\d+)\].*?[fg]\((\d+)\)", stem).groups())
            assert x < limit
            decreasing = "递减" in stem
            closed = r"\le" in stem
            expected = (
                f"$[0,{x})$"
                if not decreasing
                else (f"$[{x},{limit}]$" if closed else f"$({x},{limit}]$")
            )
            assert ans == expected
            codes = st["distractor_misconceptions"]
            assert set(codes.values()) == {
                "hm_ineq_endpt_eq_err",
                "domain_boundary_omitted",
                "sign_inversion",
            }


def test_senior_u02_extrema_require_an_attainable_point():
    from fractions import Fraction

    for item in _unit_questions(_H, 2, "t05.s1", "t05.s2", "t05.s3"):
        _assert_no_length_cue(item)
        stem = item["stem_zh"]
        k = item["sub_kc_id"][-6:]
        ans = item["final_answer"]
        st = item["steps"][-1]
        if k == "t05.s1":
            assert all("最大值" in opt and "最小值" in opt for opt in st["options"].values())
            if "温度" in stem:
                lo, hi = map(int, re.search(r"\[(\d+),(\d+)\)", stem).groups())
                assert "无最小值" in ans and [int(v) for v in re.findall(r"\d+", ans)] == [hi - lo]
            else:
                shift, right = map(int, re.search(r"x\+(\d+).*?0,(\d+)", stem).groups())
                closed = "[0," in stem
                assert ("无最大值" if closed else "无最小值") in ans.replace("没有", "无")
                assert [int(v) for v in re.findall(r"\d+", ans)] == [
                    shift if closed else right + shift
                ]
        elif k == "t05.s2":
            if r"0<x\le" in stem:
                limit, p = map(int, re.search(r"0<x\\le (\d+).*?x\+(\d+)/x", stem).groups())
                root = math.isqrt(p)
                assert p == root**2 and 0 < limit < root
                assert _rational_option(ans) == limit + Fraction(p, limit)
                assert "st" in st["action_zh"] and "递减" in st["action_zh"]
                assert (
                    st["distractor_misconceptions"][
                        next(
                            code for code, value in st["options"].items() if value == str(2 * root)
                        )
                    ]
                    == "hm_am_gm_eq_unverified"
                )
            elif "负半轴" in stem:
                p = int(re.search(r"t\+(\d+)/t", stem).group(1))
                assert int(ans) < 0 and int(ans) ** 2 == p
                assert "s=-t" in st["action_zh"]
            else:
                a, b = map(int, re.search(r"y=(\d+)x\+\\dfrac\{(\d+)", stem).groups())
                assert _rational_option(ans) > 0 and _rational_option(ans) ** 2 == Fraction(b, a)
        elif "求 $t$ 的最大值" in stem:
            lo, hi = map(int, re.search(r"\[(\d+),(\d+)\]", stem).groups())
            assert int(ans) == hi
            errors = {
                _rational_option(o["text_zh"])
                for o in item.get("eedi_choices", [])
                if not o["is_correct"]
            }
            if errors:
                assert errors == {lo, hi + lo, Fraction(hi + lo, 2)}
        elif "求 $t$ 的最小值" in stem:
            vertex, width = map(int, re.search(r"x-(\d+).*?t\+(\d+)", stem).groups())
            assert int(ans) == vertex - width
        else:
            vertex, lo, hi = map(int, re.search(r"x-(\d+).*?\[(\d+),(\d+)\]", stem).groups())
            assert int(ans) == max((lo - vertex) ** 2, (hi - vertex) ** 2)


def test_senior_u02_input_and_output_reflections_preserve_matrix():

    kc = "h_math.u02.t08.s1"
    template = next(x for x in _bank(_H) if x["sub_kc_id"] == kc)
    tree = next(x for x in _pack(_H, "trees") if x["sub_kc_id"] == kc)
    matrix = template["steps"][-1]
    assert matrix["step_id"] == "s_matrix_blank"
    assert matrix["expected_answer"] == r"\begin{bmatrix}-1 & 0 \\ 0 & -1\end{bmatrix}"
    assert (
        [st["step_id"] for st in template["steps"]]
        == [br["step_id"] for br in tree["step_branches"]]
        == list(tree["step_branch_index"])
    )
    assert tree["step_branches"][-1] == tree["step_branch_index"]["s_matrix_blank"]
    for item in _unit_questions(_H, 2, "t08.s1", "t08.s2"):
        _assert_no_length_cue(item)
        stem = item["stem_zh"]
        ans = item["final_answer"]
        if ".boss07" in item["problem_id"]:
            right, down, target = map(int, re.findall(r"\d+", stem)[1:])
            assert 0 < right and 0 < down
            assert "hm_composite_inner_dom" not in str(item)
            if target == 0:
                assert int(ans) == 2 * right
            else:
                assert target == down and int(ans) == 3
                assert "重根" in item["steps"][-1]["action_zh"]
                _assert_choice_diagnoses(
                    item,
                    {
                        "1": "hm_func_shift_reflect_err",
                        "2": "hm_abs_neg_branch_drop",
                        "4": "formula_misapplied",
                    },
                )
        elif "纵轴" in stem:
            a, b = map(int, re.search(r"y=(\d+)x\+(\d+)", stem).groups())
            assert ans == f"$y=-{a}x+{b}$"
            assert "纵坐标" in item["steps"][1]["action_zh"]
        elif "向右" in stem:
            a, b = map(int, re.findall(r"\d+", stem)[-2:])
            assert ans == f"$y=(x-{a})^2+{b}$"
        elif "向左" in stem:
            a, b = map(int, re.search(r"x-(\d+)\).*?平移 \$(\d+)", stem).groups())
            assert int(ans) == a - b
        elif "交点" in stem:
            assert ans == "三个" and "重根" in item["steps"][1]["action_zh"]
        elif "f(x)=" in stem:
            a, b, n = map(int, re.search(r"f\(x\)=(\d+)x-(\d+).*?f\(-(\d+)\)", stem).groups())
            assert int(ans) == abs(-a * n - b) - (a * n - b)
            _assert_all_diagnoses(
                item,
                {
                    str(-2 * a * n): "hm_abs_neg_branch_drop",
                    "0": "hm_func_shift_reflect_err",
                    str(2 * (a * n + b)): "sign_inversion",
                },
            )
        else:
            p, q = map(int, re.search(r"g\(x\)=x-(\d+).*?lvert-(\d+)", stem).groups())
            assert _rational_option(ans) == q - p + abs(-q - p)
            _assert_all_diagnoses(
                item,
                {
                    str(-2 * p): "hm_abs_neg_branch_drop",
                    "0": "sign_inversion",
                    str(2 * (q - p)): "hm_func_shift_reflect_err",
                },
            )


def test_senior_u02_composite_domains_and_intermediate_values():
    from fractions import Fraction

    def endpoint(text):
        return tuple(map(Fraction, re.findall(r"-?\d+(?:/\d+)?", text)))

    for item in _unit_questions(_H, 2, "t09.s1", "t09.s2", "t09.s3", "t09.s4"):
        stem = item["stem_zh"]
        ans = item["final_answer"]
        key = item["sub_kc_id"][-6:]
        last = item["steps"][-1]
        _assert_no_length_cue(item)
        if ".boss08" in item["problem_id"]:
            w, v = map(int, re.search(r"sqrt\{(\d+)-t\}.*?x-(\d+)", stem).groups())
            assert "hm_func_same_dom_only_rule" not in str(item)
            assert 0 < v < w
            assert int(ans) == (4 * w if "长度" in stem else v)
            if "长度" not in stem:
                assert "右半段" in last["action_zh"] and "递减" in last["action_zh"]
            for step in item["steps"][:2]:
                assert int(step["options"][step["expected_answer"]]) == w
        elif "f(2x+1)" in stem:
            a, b = map(int, re.search(r"\[(\d+),(\d+)\]", stem).groups())
            left, right = Fraction(a - 1, 2), Fraction(b - 1, 2)
            assert ans == f"$[{left},{right}]$"
            _assert_choice_diagnoses(
                item,
                {
                    f"$[{left + 1},{right + 1}]$": "sign_inversion",
                    f"$[{left},{right})$": "hm_ineq_endpt_eq_err",
                    f"$[{a - 1},{b - 1}]$": "formula_misapplied",
                },
            )
        elif key in ("t09.s1", "t09.s2"):
            if "定义域" in stem:
                a, b = map(int, re.search(r"\[(\d+),(\d+)\]", stem).groups())
                if "恰为" in stem:
                    h = int(re.search(r"x\+(\d+)", stem).group(1))
                    assert endpoint(ans) == (a + h, b + h)
                elif "f(2x)" in stem:
                    assert endpoint(ans) == (Fraction(a, 2), Fraction(b, 2))
                else:
                    assert endpoint(ans) == (0, b - a)
            elif "f(2x)=" in stem:
                w, t = map(int, re.search(r"x\+(\d+).*?f\((\d+)\)", stem).groups())
                assert 2 * (int(ans) - w) == t
            else:
                assert "任意实数" in stem
                v, w, t = map(int, re.search(r"2x\+(\d+)\)=x-(\d+).*?f\((\d+)\)", stem).groups())
                assert 2 * (int(ans) + w) + v == t
        elif key == "t09.s3":
            up = "sqrt{x-" in stem
            cut = int(re.search(r"sqrt\{(?:x-)?(\d+)", stem).group(1))
            assert (rf"$[{cut},+\infty)$" if up else rf"$(-\infty,{cut}]$") in ans
            assert "零" in last["action_zh"]
        elif r"\lvert" in stem:
            n, m = map(int, re.search(r"rvert-(\d+).*?\)\)=(\d+)", stem).groups())
            assert ans == rf"$x=\pm{2 * n + m}$"
            assert "值域" in last["action_zh"]
        elif "解集" in stem:
            n, k = map(int, re.search(r"x\^2-(\d+).*?\)\)=(\d+)", stem).groups())
            m = math.isqrt(k + n)
            assert m * m == k + n and m > n
            assert list(map(int, re.findall(r"sqrt\{(\d+)\}", ans))) == [n + m, n + m]
            assert "值域" in last["action_zh"]
        else:
            k = int(re.search(r"\)\)=(\d+)", stem).group(1))
            assert int(ans) == -math.isqrt(k)


def test_senior_u02_power_coefficients_domains_and_parity():
    for item in _unit_questions(_H, 2, "t10.s1", "t10.s2"):
        stem, answer = item["stem_zh"], item["final_answer"]
        _assert_no_length_cue(item)
        first = item["steps"][0]
        if "严格递增" in first["prompt_zh"]:
            choices = set(first["options"].values())
            assert {"$x^3$", "$1/x$"} <= choices <= {"$x^3$", "$x^2$", "$1/x$"}
            assert first["options"][first["expected_answer"]] == "$x^3$"
            assert r"\sqrt" not in first["prompt_zh"]
        if "系数" in stem or re.search(r"\([at]-\d+\)x", stem):
            a = int(re.search(r"\([at]-(\d+)\)x", stem).group(1))
            assert int(answer) == a + 1
            _assert_all_diagnoses(
                item,
                {
                    str(a - 1): "hm_func_shift_reflect_err",
                    str(a): "formula_misapplied",
                    str(1 - a): "sign_inversion",
                },
            )
            assert "1" in item["steps"][1]["action_zh"]
        elif "指数为" in stem:
            m = int(re.search(r"指数为 \$(\d+)", stem).group(1))
            assert answer == "$y=x^{" + str(m) + "}$"
        elif "x=1/" in stem:
            assert answer == "$x^3<x^2<x$"
            assert int(re.search(r"x=1/(\d+)", stem).group(1)) > 1
        elif "x^{-" in stem:
            exponent = int(re.search(r"x\^\{-(\d+)\}", stem).group(1))
            assert exponent % 2 == 1
            assert answer == "定义域排除零，是奇函数"
            assert all(
                "定义域" in opt and "函数" in opt for opt in item["steps"][1]["options"].values()
            )
        else:
            power = int(re.search(r"x\^\{(\d+)\}", stem).group(1))
            assert power > 0 and power % 2 == 0
            assert answer == "偶函数，在负半轴递减"


def test_senior_u02_whole_number_price_and_fee_boundaries():
    from fractions import Fraction

    checked = Counter()
    for item in _unit_questions(_H, 2, "t10.s3"):
        stem, answer = item["stem_zh"], item["final_answer"]
        _assert_no_length_cue(item)
        nums = list(map(int, re.findall(r"\d+", stem)))
        if ".boss09" in item["problem_id"]:
            capacity, low, high = nums[:3]
            assert low == 1 and high < capacity / 2
            assert "限价" not in str(item["steps"])
            values = [x * (capacity - x) for x in range(1, high + 1)]
            assert int(answer) == (
                (capacity // 2) ** 2 - max(values) if "放宽" in stem else max(values)
            )
            _, axis, _ = item["steps"]
            assert axis["options"][axis["expected_answer"]] == str(capacity // 2)
            assert len(set(axis["distractor_misconceptions"].values())) == 3
            if "放宽" not in stem:
                _assert_all_diagnoses(
                    item,
                    {
                        str((capacity // 2) ** 2): "domain_boundary_omitted",
                        str(high * (capacity + high)): "sign_inversion",
                        str(high**2): "hm_am_gm_eq_unverified",
                    },
                )
        elif "销量" in stem:
            assert "整数" in item["steps"][0]["prompt_zh"]
            cost, capacity = nums
            scores = [(x - cost) * (capacity - x) for x in range(cost, capacity + 1)]
            assert int(answer) == max(scores)
            if (cost + capacity) % 2:
                assert scores.count(max(scores)) == 2
                assert Fraction((capacity - cost) ** 2, 4) in {
                    _rational_option(o["text"]) for o in item["final_options"]
                }
                checked["integer"] += 1
        else:
            cap, base, rate, duration = nums
            assert "费" in item["steps"][0]["prompt_zh"]
            assert "共收" in stem
            assert int(answer) == base + max(0, duration - cap) * rate
            checked["equal" if cap == duration else "above" if duration > cap else "below"] += 1
    assert set(checked) == {"integer", "equal", "above", "below"}


@pytest.mark.parametrize("subject", [_J, _H])
def test_math_distractor_diagnoses_identify_individual_errors(subject):
    specs = itertools.chain(
        _bank(subject),
        (row["spec"] for row in _pack(subject, "boss")),
        (row["spec"] for row in _pack("h_math_part01", "variants")) if subject == _H else (),
    )
    for spec in specs:
        for item in spec, spec["unseen_transfer"]:
            for step in item["steps"]:
                codes = step.get("distractor_misconceptions", {})
                assert len(codes) == len(set(codes.values())), (
                    item["problem_id"],
                    step["step_id"],
                    codes,
                )


def test_senior_u01_am_gm_product_is_not_the_equality_condition():
    reviewed = set()
    for spec in _unit_specs_for_review(_H, 1, ("t07.s3",)):
        for item in spec, spec["unseen_transfer"]:
            first = item["steps"][0]
            if r"a+b=2\sqrt{ab}" not in first["prompt_zh"]:
                continue
            assert "正数" in first["prompt_zh"] and "充要条件" in first["prompt_zh"]
            assert first["options"][first["expected_answer"]] == "$a=b$"
            assert {
                first["options"][k]: v for k, v in first["distractor_misconceptions"].items()
            } == {
                r"$a\ne b$": "hm_am_gm_eq_unverified",
                "$ab=1$": "formula_misapplied",
            }
            assert r"\frac12" in first["why_zh"] and "乘积" in first["why_zh"]
            assert set(first["hints"][1]["sub_options"]) == {"底数为正", "底数为负", "底数为零"}
            reviewed.add(item["problem_id"])
    assert reviewed == {"bank_h_math_u01_t07_s3", "h_math.u01.t07.s3__ctx_c_transfer"}


def _check_prerequisite_labels(subject, positions):
    later = _later_prerequisites(subject, positions)
    needed = {positions[kc] for kc, _ in later}
    labelled = {where for where in positions.values() if where[2].startswith("先学")}
    assert needed == labelled, (needed - labelled, labelled - needed)
    assert all("·" in title and not title.endswith("·") for _, _, title in labelled)


def test_bnu_junior_revised_variables_and_geometry():
    from deeptutor.learning.atlas import load_edition_view

    view = load_edition_view(_J, "bnu_2024")
    assert [len(v["chapters"]) for v in view["volumes"]] == [6, 6, 7, 6, 6, 3]
    assert view["volumes"][1]["chapters"][5]["title_zh"].endswith("变量之间的关系")
    assert view["volumes"][2]["chapters"][6]["title_zh"].endswith("命题与证明")
    positions = _edition_positions(_J, "bnu_2024")
    for name, loc in {
        "u02.t01.s1": ("grade7_a", "ch01"),
        "u12.t11.s1": ("grade7_b", "ch03"),
        "u06.t08.s1": ("grade7_b", "ch05"),
        "u10.t01.s3": ("grade7_b", "ch06"),
        "u08.t05.s1": ("grade8_a", "ch01"),
        "u08.t07.s1": ("grade8_a", "ch02"),
        "u08.t08.s1": ("grade8_a", "ch03"),
        "u10.t01.s1": ("grade8_a", "ch04"),
        "u10.t05.s1": ("grade8_a", "ch05"),
        "u03.t07.s2": ("grade8_a", "ch07"),
        "u10.t05.s2": ("grade8_b", "ch02"),
        "u03.t08.s1": ("grade8_b", "ch03"),
        "u06.t03.s1": ("grade8_b", "ch06"),
        "u12.t11.s3": ("grade9_a", "ch03"),
        "u13.t01.s1": ("grade9_a", "ch06"),
        "u11.t07.s1": ("grade9_b", "ch02"),
    }.items():
        assert positions[f"j_math.{name}"][:2] == loc, name
    assert "先学根式化简" in positions["j_math.u08.t05.s1"][2]
    _check_prerequisite_labels(_J, positions)


@pytest.mark.parametrize(("base", "limit"), [(0.2, 4), (0.9, 20), (1, 6), (1.1, 12), (4, 20)])
def test_senior_inverse_lab_respects_base_one_and_reflects_on_one_scale(base, limit):
    tid = "hmath_exp_log_inv_v1"
    params = {"a": base, "x_max": limit, "show_pow": True, "show_diag": False}
    zh = render_visualizer_template(tid, params=params)
    assert float(_kit_attrs(zh, "el-a")["value"]) == base
    assert "常函数" in zh and "没有反函数" in zh
    en = render_visualizer_template(tid, params=params, lang="en")
    view = _check_kit_copy(_H, tid, en)
    assert "no inverse" in view["terms"]["invalid"]
    assert "log" in view["terms"]["noLog"].lower() and "undefined" not in view["terms"]["noLog"]
    for html in (zh, en):
        assert float(_kit_attrs(html, "el-a")["step"]) == 0.1
        assert _kit_attrs(html, "el-xm")["value"] == str(limit)
        assert _kit_attrs(html, "el-t")["value"] == "0.5"
        assert "control.value=control.defaultValue" in html
        assert "control.checked=control.defaultChecked" in html
        assert "lastA" not in html and "a!==1" in html
        assert "point(u,v)" in html and "point(v,u)" in html
        for name, hue in (("exp", "accent"), ("log", "info"), ("pow", "ok")):
            assert _kit_attrs(html, f"el-{name}-key")["fill"] == f"var(--{hue})"
        assert "show('pow-key',checks[1].checked)" in html
        assert all("class=" in t or "fill=" in t for t in re.findall(r"<text\b[^>]*>", html))
    if base == 1:
        assert "a=1" in zh and "无定义" in zh
        assert "常函数" in re.search(r'id="el-k-m">([^<]+)', zh)[1]


@pytest.mark.parametrize("subject", [_J, _H])
def test_boss_preview_and_prompts_follow_the_actual_scenarios(subject):
    for row in _pack(subject, "boss"):
        spec = row["spec"]
        pool = spec["variant_pool"]
        scenarios = pool if isinstance(pool, list) else pool["scenarios"]
        assert spec["stem_zh"] == scenarios[0]["sc"], spec["problem_id"]
        for scenario in scenarios:
            assert scenario["sc"].endswith(scenario["question"]), spec["problem_id"]
            for step, key in zip(
                spec["steps"], ("a_question", "b_question", "question"), strict=True
            ):
                assert step["prompt_zh"] in ("{" + key + "}", scenario[key]), (
                    spec["problem_id"],
                    key,
                )


def test_junior_u03_vertical_angles_need_opposite_rays():
    from fractions import Fraction

    targets = set()
    for item in _unit_questions(_J, 3, "t01.s1", "t01.s2", "t01.s3"):
        _assert_no_length_cue(item)
        st, ans = item["stem_zh"], item["final_answer"]
        numbers = list(map(int, re.findall(r"\d+", st)))
        if "交于" in st and "条不同直线" not in st:
            assert "内部" in st and "不共线的线段" in st
            if ".boss01" in item["problem_id"]:
                small = Fraction(180 - numbers[0], 2)
                a, b, c = item["steps"]
                assert "内角平分线" in st
                assert a["options"][a["expected_answer"]] == "180"
                assert _rational_option(b["options"][b["expected_answer"]]) == small
                if "transfer" in item["problem_id"]:
                    assert _rational_option(ans) == 180 - small / 2
                else:
                    assert {_rational_option(t) for t in c["options"].values()} == {
                        small / 2,
                        small,
                        (180 - small) / 2,
                        90 - small,
                    }
                    assert _rational_option(ans) == small / 2
            elif "对顶角" in st:
                left, vertex, right = re.search(r"\\angle ([AB])([A-Z])([CD])", st).groups()
                target = (left + vertex + right).translate(str.maketrans("ABCD", "BADC"))
                assert ans == r"$\angle " + target + "$"
                targets.add((left, right))
            else:
                assert _rational_option(ans) == Fraction(180 - numbers[0], 2)
        elif "条不同直线" in st:
            n = numbers[0]
            assert int(ans) == n * (n - 1)
            pool = {_rational_option(o["text_zh"]) for o in item["eedi_choices"]}
            assert pool == {n * (n - 1), n * (n - 1) // 2, 2 * n * (n - 1), n * (2 * n - 1)}
            _assert_margin(_J, item)
        elif "公共边" in st:
            assert ans == "两角有公共边"
        elif "平分线" in st:
            assert int(ans) == 90
        else:
            assert "对顶角之和" in st
            assert int(ans) == 180 - numbers[0] // 2
    assert len(targets) == 4


def test_senior_u03_distinguishes_radical_signs_and_negative_powers():
    from fractions import Fraction

    signs = set()
    for item in _unit_questions(_H, 3, "t01.s1", "t01.s2", "t01.s3"):
        st = item["stem_zh"]
        ans = _rational_option(item["final_answer"])
        _assert_no_length_cue(item)
        if ".boss01" in item["problem_id"]:
            total, base = map(int, re.search(r"\^\{-x\}=(\d+).*?\(-(\d+)\)", st).groups())
            a, b, c = item["steps"]
            assert int(a["options"][a["expected_answer"]]) == base
            assert int(b["options"][b["expected_answer"]]) == 1
            assert ans == base * (total**2 - (4 if "a^x-a" in st else 2))
            assert r"a>0" in st
            delta = 4 if "a^x-a" in st else 2
            _assert_all_diagnoses(
                item,
                {
                    str(-ans): "hm_even_root_abs_drop",
                    str(base * (total**2 + delta)): "sign_inversion",
                    str(base * total**2): "formula_misapplied",
                },
            )
        elif "sqrt[" in st:
            n, neg, k = map(int, re.search(r"sqrt\[(\d+)\]\{\((-\d+)\)\^\{(\d+)\}", st).groups())
            assert k == n and n >= 2
            assert ans == (neg if n % 2 else abs(neg))
            assert {_rational_option(o["text"]) for o in item["final_options"]} == {
                neg,
                -neg,
                neg**2,
                -(neg**2),
            }
        elif r"\sqrt{x^2}" in st:
            value = int(re.search(r"x=(-\d+)", st)[1])
            assert ans == abs(value) - value
        elif "cdot" in st:

            def exact_power(base, exp):
                exponent = Fraction(exp)
                n = int(base)
                root = round(n ** (1 / exponent.denominator))
                assert root**exponent.denominator == n
                return Fraction(root) ** exponent.numerator

            terms = re.findall(r"(\d+)\^\{(-?\d+/\d+)\}", st)
            assert len(terms) == 2 and ans == exact_power(*terms[0]) * exact_power(*terms[1])
        elif r"\left(" in st:
            cube = int(re.search(r"\((\d+)", st)[1])
            assert ans > 0 and ans**3 == Fraction(1, cube**2)
        else:
            total = int(re.search(r"=(\d+)", st)[1])
            assert total >= 2
            if "t/2" in st:
                assert ")^2" not in st
                assert ans**2 == total - 2 and (ans > 0) == ("t>0" in st)
                signs.add(ans > 0)
            elif "2^x-2" in st:
                assert ans == total**2 - 4
            else:
                assert ans == total**2 - 2
        for step in item["steps"]:
            for hint in step["hints"]:
                assert all("成立" not in s and "结果" not in s for s in hint.get("sub_options", []))
    assert signs == {True, False}


def test_junior_u03_perpendicular_segment_and_distance():
    from fractions import Fraction

    seen = Counter()
    for item in _unit_questions(_J, 3, "t02.s1", "t02.s2", "t02.s3"):
        if ".boss06" in item["problem_id"]:
            continue  # Area problem covered with the translation models.
        _assert_no_length_cue(item)
        _assert_margin(_J, item)
        st, ans = item["stem_zh"], item["final_answer"]
        numbers = list(map(int, re.findall(r"\d+", st)))
        if ".boss03" in item["problem_id"]:
            assert "任意" in st and "垂足" in st
            h, q, fixed, *rates = numbers
            assert 0 < h < q
            a, b, c = item["steps"]
            assert _rational_option(a["options"][a["expected_answer"]]) == h
            assert _rational_option(b["options"][b["expected_answer"]]) == q - h
            assert {_rational_option(v) for v in a["options"].values()} == {
                h,
                q,
                h + q,
                Fraction(h + q, 2),
            }
            assert int(ans) == (rates[0] * (q - h) if rates else fixed + h)
            seen["pipeline"] += 1
        elif "跳远" in st:
            h, q = numbers
            assert q - h >= 3 and int(ans) == h
            assert {int(v["text_zh"]) for v in item["eedi_choices"]} == {h, q, q - h, h + q}
            seen["jump"] += 1
        elif "斜管" in st:
            assert int(ans) == numbers[1] - numbers[0]
        elif "不是垂足" in st:
            assert ans == "大于 $2$"
        elif "作弧" in st:
            assert "两个不同" in st and "异于" in st
            assert ans == r"$PQ$ 垂直平分 $AB$"
        elif "直角" in st:
            assert "$$" not in st and st.count("$") % 2 == 0
            assert "内部" in st and int(ans) == 90 - numbers[0]
        else:
            h, q = numbers
            assert 0 < h < q and int(ans) == h
            assert {_rational_option(o["text"]) for o in item["final_options"]} == {
                h,
                q,
                Fraction(h + q, 2),
                h + q,
            }
    assert seen == {"pipeline": 41, "jump": 60}


def test_senior_u03_exponential_direction_and_attainable_endpoints():
    signs = set()
    for item in _unit_questions(_H, 3, "t02.s1", "t02.s2", "t02.s3"):
        st, ans = item["stem_zh"], item["final_answer"]
        _assert_no_length_cue(item)
        if ".boss02" in item["problem_id"]:
            n, m = map(int, re.search(r"x-(\d+).*?x\\le (\d+)", st).groups())
            a, b, c = item["steps"]
            assert 0 < n < m and int(a["options"][a["expected_answer"]]) == n
            assert int(b["options"][b["expected_answer"]]) == sum(x <= n for x in range(m + 1))
            if "之比" in st:
                assert int(ans) == 2**m
                _assert_all_diagnoses(
                    item,
                    {
                        str(2**n): "domain_boundary_omitted",
                        str(2 ** (m + 1)): "formula_misapplied",
                        "1/" + str(2**m): "hm_exp_base_mono_swap",
                    },
                )
            else:
                assert int(ans) == 2 ** (m - n)
        elif "向上" in st:
            base, shift = map(int, re.findall(r"\d+", st))
            assert ans == f"$(0,{shift + 1})$"
            for o in item["final_options"]:
                x, y = map(int, re.findall(r"-?\d+", o["text"]))
                assert (base**x + shift == y) == (o["text"] == ans)
        elif "渐近线" in st:
            n = int(re.search(r"x-(\d+)", st)[1])
            assert ans == f"$y=-{n}$"
        elif "严格递减" in st:
            n = int(re.search(r"t-(\d+)", st)[1])
            assert ans == f"$({n},{n + 1})$"
        elif "值域" in st:
            assert ans == "$(0,1]$"
            _assert_all_diagnoses(
                item,
                {
                    "$[0,1]$": "domain_boundary_omitted",
                    "$(0,1)$": "hm_ineq_endpt_eq_err",
                    r"$[1,+\infty)$": "hm_exp_base_mono_swap",
                },
            )
        elif "不等式" in st:
            n = int(re.search(r"\^\{(?:x-)?(\d+)", st)[1])
            reverse = "-x" in st
            signs.add(reverse)
            assert st.endswith(("<1$。" if reverse else r"\le1$。"))
            assert ans == (rf"$(-\infty,{n})$" if reverse else rf"$[{n},+\infty)$")
        elif "右端点" in st:
            assert ans == "$(0,1)$"
        elif "令 $t=" in st:
            n = int(re.search(r"t\^2-(\d+)t", st)[1])
            assert n > 2 and int(ans) == 1 - n
            assert "t=1" in item["steps"][-1]["action_zh"]
        else:
            n = int(re.search(r"\}-(\d+)\\cdot", st)[1])
            assert n % 2 == 0 and n > 0 and int(ans) == -((n // 2) ** 2)
            assert "可以取到" in item["steps"][-1]["action_zh"]
    assert signs == {True, False}


def test_junior_u03_find_the_transversal_before_naming_angle_pairs():
    kinds = Counter()
    cuts = set()
    for item in _unit_questions(_J, 3, "t03.s1", "t03.s2", "t03.s3"):
        if ".boss04" in item["problem_id"]:
            continue
        _assert_no_length_cue(item)
        st, ans = item["stem_zh"], item["final_answer"]
        if item["sub_kc_id"].endswith("t03.s2"):
            assert set(item["steps"][-1]["options"].values()) == {
                "同位角",
                "内错角",
                "同旁内角",
                "对顶角",
            }
        if "下交点" in st:
            upper, lower = re.findall(r"交点的([左右][上下])角", st)
            if upper == lower:
                relation = "同位角"
            else:
                assert upper[1] == "下" and lower[1] == "上"
                relation = "同旁内角" if upper[0] == lower[0] else "内错角"
            assert ans == relation
            kinds[ans] += 1
        elif "凸梯形" in st:
            pair = tuple(re.findall(r"\\angle ([A-Z]{3})", st))
            assert (
                ans
                == {
                    ("EAB", "ADC"): "同位角",
                    ("EBA", "BCD"): "同位角",
                    ("BAC", "ACD"): "内错角",
                    ("ABD", "BDC"): "内错角",
                    ("DAB", "ADC"): "同旁内角",
                    ("CBA", "BCD"): "同旁内角",
                }[pair]
            )
            kinds[ans] += 1
        elif "截线是哪一条" in st:
            a, b = re.findall(r"\\angle ([A-Z]{3})", st)
            assert "任意三点不共线" in st
            edge = a[1] + b[1]
            assert edge == a[1:] == b[:2] and len(set(a + b)) == 4
            assert ans == "直线 $" + edge + "$"
            cuts.add(edge)
        elif "被截线" in st:
            assert ans == "$AE,BF$"
        elif "右上方" in st:
            assert ans == "同位角"
        else:
            n = int(re.search(r"\d+", st)[0])
            assert int(ans) == (180 - n if "同旁内角" in st else n // 2)
    assert kinds == {"同位角": 8, "内错角": 8, "同旁内角": 8}
    assert len(cuts) >= 8


def test_senior_u03_logarithms_keep_each_original_argument_positive():
    from fractions import Fraction

    orders = set()
    for item in _unit_questions(_H, 3, "t03.s1", "t03.s2", "t03.s3"):
        st = item["stem_zh"]
        if ".boss09" in item["problem_id"]:
            continue
        _assert_no_length_cue(item)
        answer = item["final_answer"]
        if ".boss03" in item["problem_id"]:
            center, radius = map(int, re.search(r"x-(\d+).*?=2\\log_\{2\}(\d+)", st).groups())
            a, b, c = item["steps"]
            assert int(a["options"][a["expected_answer"]]) == center
            assert int(b["options"][b["expected_answer"]]) == radius**2
            assert center < radius
            assert int(answer) == (center - radius if "较小" in st else center**2 - radius**2)
            assert "两解" in c["action_zh"] and "真数" in c["action_zh"]
        elif "N=" in st:
            base, exponent = map(int, re.search(r"\{(\d+)\}N=(-?\d+)", st).groups())
            assert _rational_option(answer) == Fraction(base) ** exponent
        elif r"\ln y" in st:
            a, b = map(int, re.findall(r"\d+", st))
            assert a > 0 and b > 0 and int(answer) == a * b
        elif "e^" in st:
            assert int(answer) == sum(map(int, re.findall(r"\d+", st)))
        elif "x<0" in st:
            n = int(re.search(r"x\^\{(\d+)\}", st)[1])
            assert n % 2 == 0 and answer == rf"${n}\ln(-x)$"
            _assert_all_diagnoses(
                item,
                {
                    rf"${n}\ln x$": "hm_log_arg_domain_drop",
                    rf"$\ln(-{n}x)$": "hm_log_sum_as_prod_err",
                    rf"$-{n}\ln(-x)$": "sign_inversion",
                },
            )
        elif "x=-" in st:
            assert int(answer) == (0 if r"\ln" in st else 2)
        else:
            base, left, other, right = map(int, re.findall(r"\d+", st))
            assert base == other > 1 and left > 0 and right > 0
            assert Fraction(left, right) == Fraction(base) ** int(answer)
            orders.add(left < right)
        for step in item["steps"]:
            for h in step["hints"]:
                assert all("对所有" not in v for v in h.get("sub_options", []))
    assert orders == {False, True}


def test_junior_u03_parallel_tests_precede_parallel_properties():
    from fractions import Fraction

    for spec in _unit_specs_for_review(_J, 3, ("t04.s2",)):
        for _, env in _instances(spec):
            kind = re.search("同位角|同旁内角|内错角", env["sc"])[0]
            assert env["val_w"] == {"同位角": 1, "同旁内角": 2, "内错角": 3}[kind]

    tests, proofs, bridge = set(), set(), set()
    for item in _unit_questions(_J, 3, "t04.s1", "t04.s2", "t04.s3", "t06.s1", "t06.s2", "t03.s1"):
        st, answer = item["stem_zh"], item["final_answer"]
        ident = item["problem_id"]
        if ".boss02" in ident or (".boss04" not in ident and item["sub_kc_id"].endswith("t03.s1")):
            continue
        _assert_no_length_cue(item)
        _assert_margin(_J, item)
        values = list(map(int, re.findall(r"\d+", st)))
        if ".boss04" in ident:
            assert "在 $b$ 上" in st
            _, offset, angle = values[:3]
            a, b, c = item["steps"]
            assert "平行" not in b["prompt_zh"]
            assert _rational_option(a["options"][a["expected_answer"]]) == angle
            assert _rational_option(b["options"][b["expected_answer"]]) == Fraction(
                angle - offset, 2
            )
            assert _rational_option(answer) == (Fraction(angle, 2) if "平分" in st else 180 - angle)
            for step in item["steps"]:
                assert len({_rational_option(o) for o in step["options"].values()}) == 4
        elif "共有多少个不同的交点" in st:
            assert int(answer) == 2 * values[0]
        elif "距离两两不同" in st:
            assert int(answer) == values[0]
        elif "作图" in st or "判定两直线平行" in st and "另一角" in st:
            kind = re.search("同旁内角|同位角|内错角", st)[0]
            tests.add(kind)
            assert int(answer) == (180 - values[0] if kind == "同旁内角" else values[0])
        elif "平分" in st:
            assert answer == "平行"
        elif r"\angle 3" in st:
            bridge.add(answer)
            if "对顶" in st:
                assert answer == r"$\angle 1=\angle 3$"
            else:
                assert "邻补" in st and answer == r"$\angle 1+\angle 3=180^\circ$"
            assert all("由" not in v for v in item["steps"][-1]["options"].values())
        elif "推理" in st:
            from_parallel = "已知平行" in st
            assert ("性质" in answer) == from_parallel
            assert ("判定" in answer) != from_parallel
            proofs.add(answer)
        elif "另一条截线" in st:
            if "之和" in st:
                assert values[0] + values[1] == 180 and int(answer) * 2 == values[-1]
            else:
                assert int(answer) == 180 - values[1]
                assert abs(values[0] - values[1]) >= 10
        else:
            raise AssertionError(st)
    assert tests == {"同旁内角", "内错角", "同位角"}
    assert len(proofs) == 6 and len(bridge) == 2


def test_junior_u03_parallel_tests_in_both_checkpoint_languages():
    for unseen in (False, True):
        for name in ("t04.s2", "t06.s2"):
            cards = list(_checkpoints("j_math.u03." + name, unseen))
            assert len(cards) >= 3
            for card in cards:
                choices = (card.correct_zh, *(zh for zh, _, _ in card.distractors))
                assert all(re.fullmatch(r"\$\d+\^\\circ\$", v) for v in choices)
                assert choices == (card.correct_en, *(en for _, en, _ in card.distractors))
                values = [int(re.search(r"\d+", v)[0]) for v in choices]
                assert len(set(values)) == 4 and all(0 < v < 180 for v in values)
                assert len({code for _, _, code in card.distractors}) == 3
                zh = [int(n) for n in re.findall(r"(\d+)\^\\circ", card.stem_zh)]
                assert zh == [int(n) for n in re.findall(r"(\d+)\^\\circ", card.stem_en)]
                if name == "t04.s2":
                    assert len(zh) == 1 and values[0] == 180 - zh[0]
                    assert ("性质" if unseen else "判定") in card.explanation_zh
                else:
                    assert "截线 $d$" in card.stem_zh
                    assert "判定" in card.explanation_zh and "性质" in card.explanation_zh
                    assert zh[-1] != zh[0]
                    assert values[0] == (zh[-1] if unseen else 180 - zh[-1])


def test_senior_u03_change_of_base_nonunit_and_reciprocal():
    from fractions import Fraction

    signs = set()
    magnitudes = set()
    for item in _unit_questions(_H, 3, "t04.s1", "t04.s2", "t04.s3"):
        st, ans = item["stem_zh"], item["final_answer"]
        _assert_no_length_cue(item)
        first = item["steps"][0]
        if ".boss04" in item["problem_id"]:
            value = int(re.search(r"8\^z=(\d+)", st)[1])
            m = value.bit_length() - 1
            assert 2**m == value and m > 0
            assert int(first["options"][first["expected_answer"]]) == 3
            assert "L(" in st and "L(" in item["steps"][2]["prompt_zh"]
            expected = Fraction(11 * m, 2) if "x+y+z" in st else Fraction(18, m)
            assert _rational_option(ans) == expected
        elif "比较" in st:
            a, b, p = map(int, re.search(r"(\d+)\^x=(\d+)\^y=(\d+)\^z", st).groups())
            assert 1 < a < b and p == a * b and (">1" in st or "0<" in st and "<1" in st)
            assert ans == "$1/z=1/x+1/y$"
            assert r"\ln" in item["steps"][-1]["action_zh"]
        elif "x+y" in st:
            n = int(re.search(r"=2\^\{(-?\d+)\}", st)[1])
            assert _rational_option(ans) == Fraction(3 * n, 2)
        elif "1/x+1/y" in st:
            n = int(re.search(r"=6\^\{(\d+)\}", st)[1])
            assert _rational_option(ans) == Fraction(1, n)
        elif r"\ln" in st:
            a, b, c = map(int, re.findall(r"\d+", st))
            assert a == c and a > 1 and b > 1 and ans == rf"$\ln {b}$"
        elif "cdot" in st:
            factors = re.search(r"log_\{(\d+)\}(\d+)\\cdot\\log_\{(1/\d+|\d+)\}", st)
            assert factors, st
            a, b, mid = factors.groups()
            arg = st[factors.end() :].split("$")[0]
            if arg.isdigit():
                base = a
                power = 0
                while int(a) ** power < int(arg):
                    power += 1
                assert int(a) ** power == int(arg)
            else:
                factor = re.fullmatch(r"\((\d+)\^\{(\d+)\}\)", arg)
                assert factor, st
                base, power = factor.groups()
            magnitudes.add(int(power))
            assert a == base and int(a) > 1 and int(b) > 1
            assert mid in (b, "1/" + b)
            expected = (-1 if "/" in mid else 1) * int(power)
            assert int(ans) == expected
            signs.add(expected > 0)
            _assert_all_diagnoses(
                item,
                {
                    str(-expected): "sign_inversion",
                    str(Fraction(1, expected)): "hm_log_change_base_err",
                    "1": "formula_misapplied",
                },
            )
        elif "log_2 a=" in st:
            p, q = map(int, re.findall(r"=(\d+)", st))
            assert _rational_option(ans) == (p * q if r"\log_a b=" in st else Fraction(q, p))
        else:
            base, a, b = map(int, re.findall(r"\d+", st))
            assert base == a * a and _rational_option(ans) == Fraction(b, 2)
        for step in item["steps"]:
            for h in step["hints"]:
                assert all("恒成立" not in opt for opt in h.get("sub_options", []))
    assert signs == {False, True}
    assert len(magnitudes) >= 4


def test_senior_u03_base_change_checkpoints_require_the_exponent_and_its_sign():
    from fractions import Fraction

    for key in ("h_math.u03.t04.s2", "h_math.m3.k3"):
        for unseen in (False, True):
            stems = set()
            signs = set()
            for card in _checkpoints(key, unseen):
                st = card.stem_zh
                assert st not in stems and r"\log_{a^m}" not in st
                stems.add(st)
                assert card.correct_zh == card.correct_en
                assert all(zh == en for zh, en, _ in card.distractors)
                if "x-1" in st:
                    n = int(re.search(r"\{(\d+)\}", st)[1])
                    assert card.correct_zh == rf"$x=\sqrt{{{n * n + 1}}}$"
                    assert "x>1" in card.explanation_zh
                    ((_, _, arg), (add, _, product), (_, _, sign)) = card.distractors
                    assert (arg, product, sign) == (
                        "hm_log_arg_domain_drop",
                        "hm_log_sum_as_prod_err",
                        "sign_inversion",
                    )
                    assert _rational_option(add.strip("$").removeprefix("x=")) == Fraction(n * n, 2)
                    continue
                assert {code for _, _, code in card.distractors} == {
                    "hm_log_change_base_err",
                    "formula_misapplied",
                    "sign_inversion",
                }
                result = _rational_option(card.correct_zh)
                signs.add(result > 0)
                wrong = {code: _rational_option(zh) for zh, _, code in card.distractors}
                assert len({result, *wrong.values()}) == 4 and wrong["sign_inversion"] == -result
                if unseen:
                    v = _rational_option(re.search(r"\\left\((.*)\\right\)", st)[1])
                    assert v == Fraction(2) ** int(result) and wrong["formula_misapplied"] == v
                    assert result * wrong["hm_log_change_base_err"] == 1
                else:
                    p, q = map(int, re.findall(r"\^\{(-?\d+)\}", st))
                    factor = 2 if "9" in st else 1
                    assert result == Fraction(factor * q, p)
                    assert wrong["hm_log_change_base_err"] == Fraction(factor * p, q)
            if not unseen or key.endswith("t04.s2"):
                assert signs == {True, False}


def test_junior_u03_parallel_angles_fold_and_reverse_direction():
    angles = Counter()
    for item in _unit_questions(_J, 3, "t05.s3"):
        if ".boss" in item["problem_id"]:
            continue
        choices = {int(o) for o in item["steps"][-1]["options"].values()}
        assert len(choices) == 4 and all(0 < angle < 90 for angle in choices), choices
        n = int(re.search(r"(\d+)\^\\circ", item["stem_zh"])[1])
        assert choices == {n, 90 - n, n // 2, (180 - n) // 2} and n % 2 == 0
    for item in _unit_questions(_J, 3, "t05.s1", "t05.s2", "t05.s3", "t06.s3"):
        _assert_margin(_J, item)
        _assert_no_length_cue(item)
        st, answer = item["stem_zh"], item["final_answer"]
        if ".boss05" in item["problem_id"]:
            n = int(re.search(r"\$(\d+)\^\\circ", st)[1])
            assert "内角平分线" in st and 0 < n < 90
            a, b, c = item["steps"]
            assert int(a["options"][a["expected_answer"]]) == n
            assert int(b["options"][b["expected_answer"]]) * 2 == n
            if "邻补角" in st:
                assert int(answer) == 180 - 2 * n and int(answer) != n
            else:
                assert int(answer) == 90 - n // 2
                assert all(0 < int(opt) < 90 for opt in c["options"].values())
        elif item["sub_kc_id"].endswith("t05.s1"):
            kind = re.search(r"同旁内角|同位角|内错角", st)
            if "同旁的另一个内角" in st:
                pair = "同旁内角"
            else:
                assert kind, st
                pair = kind[0]
            n = int(re.search(r"(\d+)\^", st)[1])
            other = 180 - n if pair == "同旁内角" else n
            assert 0 < n < 180
            assert (
                sum((n == other, n + other == 180, n + other == 90, abs(n - other) == 90)) == 1
            ), (st, other)
            assert answer == ("互补" if pair == "同旁内角" else "相等")
            assert all(len(o) <= 5 for o in item["steps"][1]["options"].values())
            angles[pair] += 1
        else:
            a = int(re.search(r"(\d+)\^\\circ", st)[1])
            if "折痕" in st:
                assert "交点" in st and "端点" in st
                assert 0 < a < 90 and int(answer) == 2 * a
            elif "同旁内角" in st:
                assert int(answer) == 180 - a
            elif "两边分别平行" in st:
                assert "平面" in st
                assert 0 < a < 90
                if "均反向" in st:
                    assert "和" in st and int(answer) == 2 * a
                else:
                    assert "一组对应射线同向，另一组反向" in st and int(answer) == 180 - 2 * a
                assert "反向" in item["steps"][1]["why_zh"]
            else:
                assert "所在直线" in st or "垂线" in st
                assert 0 < a < 90 and int(answer) == 90 - a
    assert angles == {"同旁内角": 8, "内错角": 8, "同位角": 9}


def test_junior_u03_parallel_angles_fold_diagnoses_focus_on_the_geometry():
    # The feedback displayed for each error must be available at the KC, too.
    book = _load(_ATLAS / "subjects" / _J / "units" / "u03.json")
    declared = {r["sub_kc_id"]: set(r["misconception_codes"]) for r in book["sub_kcs"]}
    for item in _unit_questions(_J, 3, "t05.s1", "t05.s2", "t05.s3", "t06.s3"):
        if ".boss" in item["problem_id"]:
            continue
        kc = item["sub_kc_id"]
        if kc.endswith("t05.s1"):
            st = item["stem_zh"]
            n = int(re.search(r"(\d+)\^", st)[1])
            other = 180 - n if "同旁内角" in st else n
            assert max(n, other) != 2 * min(n, other) and n != 90
            assert {"成二倍关系", "都是直角"} <= set(item["steps"][-1]["options"].values())
        for step in item["steps"]:
            assert set(step["distractor_misconceptions"].values()) <= declared[kc]
        if kc.endswith("t06.s3"):
            n = int(re.search(r"(\d+)\^", item["stem_zh"])[1])
            if "均反向" in item["stem_zh"]:
                assert {str(2 * n), "180", str(n), "0"} == set(item["steps"][1]["options"].values())
            else:
                assert {str(180 - 2 * n), "0", str(180 - n), "180"} == set(
                    item["steps"][1]["options"].values()
                )


def test_senior_u03_logarithm_base_exclusions_and_original_domain():
    for item in _unit_questions(_H, 3, "t05.s1", "t05.s2", "t05.s3", "t05.s4"):
        st = item["stem_zh"]
        ans = item["final_answer"]
        _assert_no_length_cue(item)
        work = item["steps"][-1]["action_zh"]
        if ".boss05" in item["problem_id"]:
            base, doubled = map(int, re.search(r"log_\{(\d+)\}\(x\^2-(\d+)x", st).groups())
            center = doubled // 2
            a, b, c = item["steps"]
            assert base > 1 and doubled == 2 * center
            assert int(a["options"][a["expected_answer"]]) == center
            assert int(b["options"][b["expected_answer"]]) == center**2 + 1
            assert "hm_monotone_interval_union" not in str(c)
            if "整数 $x$" in st:
                assert int(ans) == sum(
                    (x - center) ** 2 + 1 <= base**2
                    for x in range(center - base, center + base + 1)
                )
                assert "偏移" in work and "整数" in work
            else:
                assert int(ans) == 2 * center
        elif "底数参数" in st:
            a = int(re.search(r"x-(\d+)", st)[1])
            assert ans == rf"$({a},{a + 1})\cup({a + 1},+\infty)$"
            assert sum(r"\cup" in v["text"] for v in item["final_options"]) >= 2
            assert r"\ne" in work
        elif "横轴" in st:
            n = int(re.search(r"x-(\d+)", st)[1])
            assert ans == rf"$({n},+\infty)$，${n + 1}$"
            assert "真数" in work
        elif "方程" in st:
            if r"\log_{1/" in st:
                a, b = map(int, re.search(r"1/(\d+)\}\(x\+(\d+)", st).groups())
                assert int(ans) + b == a > 0
            else:
                m = int(re.search(r"\(x-(\d+)", st)[1])
                assert int(ans) == m + 1 and f"x>{m}" in work
                if r"\log_2" in st:
                    b, n = map(int, re.search(r"\(x\+(\d+)\).*?log_2 (\d+)", st).groups())
                    assert (int(ans) - m) * (int(ans) + b) == n
                    _assert_all_diagnoses(
                        item,
                        {
                            str(-b - 1): "hm_log_arg_domain_drop",
                            str(m): "hm_ineq_endpt_eq_err",
                            str(b + 1): "sign_inversion",
                        },
                    )
        elif r"\sqrt" in st:
            k = int(re.search(r"sqrt\{(\d+)", st)[1])
            a = math.isqrt(k)
            assert ans == rf"$2\ln {a}$" and a * a == k and "均为正" in work
        elif "frac" in st:
            n = int(re.search(r"frac\{(\d+)", st)[1])
            assert rf"$(-{n},{n})$" in ans
            assert "分母" in work and "同号" in work
            if "性质" in st:
                assert "奇函数" in ans and "对称" in work
        elif "值域" in st:
            n = int(re.search(r"x-(\d+)", st)[1])
            if "^2+" in st:
                lower = int(re.search(r"\^2\+(\d+)", st)[1])
                assert ans == rf"定义域 $\mathbb R$，值域 $[\ln {lower},+\infty)$"
            else:
                assert ans == r"定义域 $\mathbb R\setminus\{" + str(n) + r"\}$，值域 $\mathbb R$"
                assert "取遍" in work
        elif "最小值" in st:
            assert ans == "0"
        else:
            n = int(re.search(r"\((\d+)-x", st)[1])
            assert ans == rf"$(-\infty,{n})$"


def test_senior_u03_log_checkpoints_keep_base_and_argument_separate():
    offsets = set()
    for key in ("h_math.u03.t05.s1", "h_math.m3.k4"):
        for unseen in (False, True):
            for card in _checkpoints(key, unseen):
                answer = card.correct_zh
                assert answer == card.correct_en
                assert all(a == b for a, b, _ in card.distractors)
                assert len({c for _, _, c in card.distractors}) == 3
                assert "hm_log_arg_domain_drop" in {c for _, _, c in card.distractors}
                st = card.stem_zh
                m = re.search(r"\\log_\{a-(\d+)\}\(x-(\d+)\)", st)
                if m:
                    c, k = map(int, m.groups())
                    offsets.add(c)
                    assert answer == rf"$a>{c},\ a\ne{c + 1},\ P=({k + 1},0)$"
                    assert f"x>{k}" in card.explanation_zh
                elif "-x)" in st:
                    k = int(re.search(r"\((\d+)-x\)", st)[1])
                    assert answer == rf"$D=(-\infty,{k}),\ P=({k - 1},2)$"
                else:
                    k = int(re.search(r"\(x-(\d+)\)", st)[1])
                    assert answer == rf"$D=({k},+\infty),\ P=({k + 1},{2 if unseen else 0})$"
    assert offsets == {1, 2, 3}


def test_junior_u03_propositions_reverse_conditions_and_test_boundaries():
    tasks = Counter()
    for item in _unit_questions(_J, 3, "t07.s1", "t07.s2", "t07.s3"):
        st, ans = item["stem_zh"], item["final_answer"]
        _assert_no_length_cue(item)
        if "反例" in st and "锐角" in st:
            assert "大于" in st and "小于" in st, st
            n, bound = map(int, re.findall(r"\d+", st))
            choices = {int(re.search(r"\d+", o["text"])[0]) for o in item["final_options"]}
            assert 0 < n < bound < 90
            eligible = {v for v in choices if n < v < 90}
            assert len(eligible) >= 2
            assert {v for v in eligible if v >= bound} == {bound}
            assert int(re.search(r"\d+", ans)[0]) == bound
            tasks["boundary"] += 1
        elif "正整数" in st:
            assert ans == "$2.5$"
            assert "$1.5$" in item["steps"][-1]["options"].values()
        elif "逆命题中" in st:
            n, power = map(int, re.search(r"x=(\d+).*?x\^2=(\d+)", st).groups())
            assert power == n**2
            if "题设" in st:
                assert ans == f"$x^2={power}$"
                tasks["converse hypothesis"] += 1
            else:
                assert ans == f"$x={n}$"
                tasks["converse conclusion"] += 1
        elif "否定" in st:
            assert int(ans) == -2
        elif "结论" in st and "锐角" in st:
            assert ans == "这个角是锐角"
        else:
            n = int(re.search(r"\d+", st)[0])
            if "题设" in st:
                assert ans == rf"两个角各为 ${n}^\circ$"
                tasks["hypothesis"] += 1
            else:
                assert ans == "这两个角相等"
                tasks["conclusion"] += 1
    assert sorted(tasks.values()) == [8, 8, 8, 8, 16]


def test_senior_u03_inverse_points_require_positive_arguments_and_unique_roots():
    from fractions import Fraction

    for item in _unit_questions(_H, 3, "t06.s1", "t06.s2", "t06.s3"):
        st, ans = item["stem_zh"], item["final_answer"]
        work = item["steps"][-1]["action_zh"]
        _assert_no_length_cue(item)
        if ".boss06" in item["problem_id"]:
            total, base = map(int, re.search(r"C=(\d+).*?(\d+)\^x", st).groups())
            a, b, c = item["steps"]
            n = int(b["options"][b["expected_answer"]])
            assert base > 1 and base**n + n == total
            assert "中点" in a["prompt_zh"]
            assert _rational_option(a["options"][a["expected_answer"]]) == Fraction(total, 2)
            assert int(ans) == base**n * (n if "积" in st else 1)
            assert "唯一" in a["action_zh"] and "正" in c["action_zh"]
        elif "逆变换" in st:
            assert "正数" in st and "1/" in st and int(ans) < 0
            base, cube = map(int, re.search(r"(\d+)\^t.*?1/(\d+)", st).groups())
            assert Fraction(base) ** int(ans) == Fraction(1, cube)
        elif "对应点" in st:
            base = int(re.search(r"y=(\d+)", st)[1])
            assert ans == f"$(2,{base**2})$ 对应 $({base**2},2)$"
        elif "对称点" in st:
            base = int(re.search(r"y=(\d+)", st)[1])
            assert "横坐标为 $-2$" in st and _rational_option(ans) == Fraction(1, base**2)
        elif "方程" in st:
            assert "严格递增" in work and "唯一" in work and ">0" in work
            if "表示" in st:
                assert ans == "$3-t$"
            else:
                base, n = map(int, re.search(r"(\d+)\^x\+x=(\d+)", st).groups())
                assert base > 1 and n > 1 and "连续" in work
                assert "2uv" in st and int(ans) == n * (n - 1)
        elif "如何变化" in st:
            assert ans == "严格递增" and "递减" in work and "正" in work
        else:
            negative = "1/" in st
            n = int(re.search(r"\((?:t-)?(\d+)", st)[1])
            assert ans == (rf"$({n},+\infty)$" if negative else rf"$(-\infty,{n})$")
            assert "真数" in work and "递减" in work


def test_junior_u03_translation_direction_and_overlap_area():
    seen = Counter()
    opposites = {"东北": "西南", "西南": "东北", "东南": "西北", "西北": "东南"}
    for item in _unit_questions(_J, 3, "t08.s1", "t08.s2", "t02.s1"):
        if item["sub_kc_id"].endswith("t02.s1") and ".boss06" not in item["problem_id"]:
            continue
        st, answer = item["stem_zh"], item["final_answer"]
        _assert_margin(_J, item)
        _assert_no_length_cue(item)
        vals = list(map(int, re.findall(r"\d+", st)))
        if "草坪" in st:
            length, width, along, *other = vals
            across = other[0] if other else along
            assert length > width > along > 0 and 0 < across < length
            assert "垂直" in st
            roads = length * along + width * across - along * across
            remain = length * width - roads
            assert remain == (length - across) * (width - along)
            if ".boss06" in item["problem_id"]:
                a, b, _ = item["steps"]
                assert int(a["options"][a["expected_answer"]]) == along * across
                assert int(b["options"][b["expected_answer"]]) == length - across
                if "合计占地" in st:
                    assert along != across and int(answer) == roads
                    seen["unequal"] += 1
                else:
                    assert int(answer) == remain
                    seen["boss"] += 1
            else:
                assert int(answer) == remain
                pool = {int(o["text_zh"]) for o in item["eedi_choices"]}
                assert pool == {remain, remain - along**2, length * width, length * (width - along)}
                seen["road"] += 1
        elif "三角形" in st:
            base, height = vals[:2]
            assert int(answer) * 2 == base * height
        elif "阶梯" in st:
            assert int(answer) == sum(vals)
            assert "向右" in st and "向上" in st
        else:
            direction = re.search("东北|东南|西北|西南", st)[0]
            reverse = "从 $B'$ 到 $B$" in st
            assert reverse or "从 $B$ 到 $B'$" in st
            expected = opposites[direction] if reverse else direction
            assert answer == f"向{expected} ${vals[0]}$ 厘米"
            seen["reverse" if reverse else "forward"] += 1
    assert seen == {"road": 72, "boss": 40, "unequal": 1, "forward": 8, "reverse": 8}


def test_senior_u03_zero_existence_and_bisection_stopping_conditions():
    from fractions import Fraction

    counts = set()
    for item in _unit_questions(_H, 3, "t09.s1", "t09.s2", "t09.s3", "t07.s1"):
        st = item["stem_zh"]
        if "t07.s1" in item["sub_kc_id"] and ".boss07" not in item["problem_id"]:
            continue
        ans = item["final_answer"]
        work = item["steps"][-1]["action_zh"]
        _assert_no_length_cue(item)
        if ".boss07" in item["problem_id"]:
            c, left, r, d = map(
                int, re.search(r"x\+x-(\d+).*?\[(\d+),(\d+)\].*?1/(\d+)", st).groups()
            )
            a, b, z = item["steps"]
            assert int(a["options"][a["expected_answer"]]) == 2**left + left - c < 0
            assert int(b["options"][b["expected_answer"]]) == 2**r + r - c > 0
            assert "连续" in b["action_zh"] and "严格递增" in b["action_zh"]
            assert "未提前" in st
            n = int(ans)
            assert r - left == 1 and 2 ** (n - int("严格" in st)) == d
            equal = n - 1 if "严格" in st else n + 1
            assert (
                z["distractor_misconceptions"][
                    next(key for key, value in z["options"].items() if int(value) == equal)
                ]
                == "hm_ineq_endpt_eq_err"
            )
        elif "连续且" in st:
            assert "至少" in ans and "唯一" in work and "连续" in work
        elif "两端同号" in st:
            center = int(re.search(r"x-(\d+)", st)[1])
            assert int(ans) == center**2 - 1
            assert "两根" in work
        elif "零点情况" in st:
            n = int(re.search(r"x-(\d+)", st)[1])
            assert ans == f"有唯一零点 ${n}$，两端同号"
            assert "两个" in str(item["final_options"])
        elif "初始区间" in st:
            if "长为" in st:
                length, target = map(int, re.findall(r"\d+", st))
                n = int(ans)
                assert target * 2 ** (n - 1) < length <= target * 2**n
                assert "上一次" in work
            else:
                a, b = map(int, re.search(r"\[(\d+),(\d+)\]", st).groups())
                n = 3 if "三次" in st else int(re.search(r"缩短 \$(\d+)", st)[1])
                assert _rational_option(ans) == Fraction(b - a, 2**n)
                assert "未" in st
        elif "e^x=" in st:
            target = _rational_option(re.search(r"e\^x=([^$]+)", st)[1])
            assert ans == ("一个" if target > 0 else "零个")
            counts.add((target > 0) - (target < 0))
        elif "公共点" in st:
            h = int(re.search(r"\^2\+(\d+)", st)[1])
            assert int(ans) == h and "相切" in work
        else:
            h = int(re.search(r"\^2\+(\d+)", st)[1])
            assert ans == rf"$({h},+\infty)$" and "一个" in work
    assert counts == {-1, 0, 1}


def test_senior_u03_open_interval_zero_checkpoints_exclude_endpoints_and_negative_roots():
    for unseen in (False, True):
        for card in _checkpoints("h_math.m2.k7", unseen):
            assert "开区间" in card.stem_zh and "open interval" in card.stem_en
            c = int(re.search(r"x-(\d+)", card.stem_zh)[1])

            def f(x):
                return x * x + x - c if unseen else 2**x + x - c

            def ends(z):
                return tuple(map(int, re.fullmatch(r"\$\((-?\d+),(-?\d+)\)\$", z).groups()))

            a, b = ends(card.correct_zh)
            assert card.correct_zh == card.correct_en and f(a) < 0 < f(b)
            choices = {code: ends(zh) for zh, en, code in card.distractors if zh == en}
            assert len(choices) == 3 and choices["sign_inversion"] == (-b, -a)
            lo, hi = choices["hm_zero_thm_endpt_miss"]
            assert f(lo) * f(hi) > 0
            if unseen:
                lo, hi = choices["domain_boundary_omitted"]
                assert b == a + 1 and lo < hi < 0 and f(lo) * f(hi) < 0
            else:
                lo, hi = choices["hm_ineq_endpt_eq_err"]
                assert a < hi < b and f(hi) == 0 and "不含端点" in card.explanation_zh


def test_junior_u03_bends_and_signed_turns():
    sides = set()
    for item in _unit_questions(_J, 3, "t08.s3", "t08.s4", "t04.s1"):
        st, ans = item["stem_zh"], int(item["final_answer"])
        if item["sub_kc_id"].endswith("t04.s1") and ".boss02" not in item["problem_id"]:
            continue
        _assert_no_length_cue(item)
        _assert_margin(_J, item)
        angles = list(map(int, re.findall(r"(\d+)\^\\circ", st)))
        a, b = angles[:2]
        assert 0 < a < b < 90
        if ".boss02" in item["problem_id"]:
            assert "从 $P$ 向左" in st
            first, second, last = item["steps"]
            assert first["options"][first["expected_answer"]] == "1"
            assert int(second["options"][second["expected_answer"]]) == a
            if len(angles) == 2:
                assert ans == a + b and int(last["options"][last["expected_answer"]]) == ans
                assert {int(z) for z in last["options"].values()} == {a + b, b - a, 180 - a - b, b}
            else:
                assert 0 < angles[2] < b and ans == a + b - angles[2]
        elif "右下" in st:
            assert ans == a + b
            assert {int(z["text"]) for z in item["final_options"]} == {a + b, b - a, 180 - a - b, b}
            sides.add(ans < 90)
        elif "左下" in st:
            assert ans == 180 - abs(b - a)
        elif len(angles) == 2:
            assert "小于平角" in st and ans == b - a
        else:
            assert ans == a + b - angles[2] and 0 < ans < 90
    assert sides == {False, True}


def test_senior_u03_comparisons_use_thresholds_and_eventual_growth():
    signs = set()
    for item in _unit_questions(_H, 3, "t07.s1", "t07.s2", "t07.s3", "t08.s1", "t08.s2"):
        st = item["stem_zh"]
        if ".boss07" in item["problem_id"]:
            continue
        ans = item["final_answer"]
        _assert_no_length_cue(item)
        work = item["steps"][-1]["action_zh"]
        if "a=(1/" in st:
            assert ans == "$b<a<c$"
        elif "r=" in st and "从小到大" in st:
            p, q = map(int, re.findall(r"\^\{-(\d+)\}", st))
            assert q > p > 0 and ans == "$q<p<r$"
        elif "零、一" in st:
            assert ans == "$b<0<a<1$"
        elif "L=" in st:
            assert int(ans) == 1
        elif "之比" in st:
            assert "前者" in st and "后者" in st
            assert int(ans) == -1 and "倒数" in work
        elif r"b=\log" in st:
            limited = "1/" in st
            signs.add(limited)
            assert ans == ("$a<b<-1$" if limited else "$a>b>1$")
        elif "B=2" in st and r"\sqrt" not in st:
            base, m, n = map(
                int, re.search(r"log_\{(\d+)\}\((\d+)\).*?log_\{\d+\}\((\d+)\)", st).groups()
            )
            assert 0 < m < base**2 < n and ans == "$A<B<C$"
        elif "sqrt" in st:
            r, b, k = map(int, re.search(r"sqrt\{(\d+)\}.*?B=(\d+).*?2\^\{(\d+)\}", st).groups())
            assert r > b**2 and b == k and ans == "仅 $A,C$"
        elif "1+x" in st or "哪个不等式" in st:
            assert "已知" in st and "t>0" in st
            assert ans == r"$\ln(1+x)<x<e^x-1$"
            assert all("1+x" in v["text"] and "e^x" in v["text"] for v in item["final_options"])
        elif "充分大" in st:
            assert ans == "$r<p<q$" and "固定" in work
        elif "随" in st:
            assert "从某一项起" in ans and "A>B" in ans
            base, power = map(int, re.search(r"A=(\d+)\^n.*?B=n\^\{(\d+)\}", st).groups())
            assert base > 1 and base**2 < 2**power and "n=2" in work
        elif "正无穷" in st:
            assert ans == "趋向正无穷" and "固定" in work
        elif "f(" in st and "g(" in st:
            m, n = map(int, re.search(r"x-(\d+)\}.*?f\((\d+)\)", st).groups())
            assert int(ans) == 2 ** (n - m) - (n - m)
        elif "交点" in st:
            k, n = map(int, re.search(r"y=(\d+).*?x-(\d+)", st).groups())
            assert int(ans) == n + 2**k and "真数" in work
        else:
            assert "已知" in st and "两处" in ans and ">" in ans
    assert signs == {True, False}


def test_senior_u03_growth_checkpoints_distinguish_decay_and_ratio_from_difference():
    from fractions import Fraction

    for unseen in (False, True):
        directions = set()
        for card in _checkpoints("h_math.m3.k6", unseen):
            assert card.correct_zh == card.correct_en
            inc = r"\frac{1}{2}" not in card.stem_zh
            directions.add(inc)
            assert inc == (r"\frac{1}{2}" not in card.stem_en)
            options = {m: zh for zh, en, m in card.distractors if zh == en}
            assert set(options) == {"hm_exp_base_mono_swap", "sign_inversion", "formula_misapplied"}
            if unseen:
                n = int(re.search(r"\$x=(\d+)", card.stem_zh)[1])
                a = Fraction(2 if inc else 1, 1 if inc else 2)
                b = Fraction((n + 1) ** 2, n * n)
                assert _rational_option(card.correct_zh) == a - b
                assert _rational_option(options["sign_inversion"]) == b - a
                assert _rational_option(options["hm_exp_base_mono_swap"]) == 1 / a - b
                assert _rational_option(options["formula_misapplied"]) == a - (2 * n + 1)
            else:
                assert "充分大" in card.stem_zh and "sufficiently large" in card.stem_en
                assert card.correct_zh == ("$A>B>C$" if inc else "$B>C>A$")
                assert options["hm_exp_base_mono_swap"] == ("$B>C>A$" if inc else "$A>B>C$")
        assert directions == {True, False}


def test_senior_u03_proportions_start_at_time_zero_and_check_previous_period():
    from fractions import Fraction

    for item in _unit_questions(_H, 3, "t08.s3", "t10.s1", "t10.s4"):
        st = item["stem_zh"]
        ans = item["final_answer"]
        _assert_no_length_cue(item)
        assert not re.search(r"\^\d{2}", str(item["steps"]))
        work = item["steps"][-1]["action_zh"]
        if ".boss08" in item["problem_id"]:
            initial, first, threshold = map(int, re.findall(r"\d+", st))
            n = int(ans)
            a, b, c = item["steps"]
            assert initial == 2 * first > 0
            assert _rational_option(a["options"][a["expected_answer"]]) == Fraction(1, 2)
            assert int(b["options"][b["expected_answer"]]) == initial // 4
            last, current = Fraction(initial, 2 ** (n - 1)), Fraction(initial, 2**n)
            if "不大于" in st:
                assert current <= threshold < last
                earlier = n + 1
            else:
                assert current < threshold <= last
                earlier = n - 1
            assert "上一期" in work
            assert (
                c["distractor_misconceptions"][
                    next(k for k, v in c["options"].items() if int(v) == earlier)
                ]
                == "hm_ineq_endpt_eq_err"
            )
        elif "依次为" in st:
            values = list(map(int, re.findall(r"\d+", st)[-4:]))
            v = values[0]
            if "面积" in st:
                ratio = values[1] // v
                assert [v * ratio**i for i in range(4)] == values
                assert ans == rf"$A(t)={v}\cdot {ratio}^t$"
            else:
                d = values[1] - v
                assert [v + d * i for i in range(4)] == values
                assert ans == f"$y={d}t+{v}$"
            assert "等时间" in work
        elif "第五个" in st:
            values = list(map(int, re.findall(r"\d+", st)))
            assert [values[0] * 2**j for j in range(5)] == values + [int(ans)]
        elif "摄氏度" in st:
            room, diff, cycle, elapsed = map(int, re.findall(r"\d+", st))
            assert int(ans) == room + Fraction(diff, 2 ** (elapsed // cycle))
            assert "温差" in work and "室温" in work
        elif "两年" in st:
            initial, percent = map(int, re.findall(r"\d+", st))
            expected = initial * (1 + Fraction(percent, 100)) ** 2
            assert int(ans) == expected
            _assert_all_diagnoses(
                item,
                {
                    str(initial * (1 + Fraction(2 * percent, 100))): "formula_misapplied",
                    str(initial * (1 + Fraction(percent, 100))): "domain_boundary_omitted",
                    str(expected - initial): "hm_set_rep_var_confused",
                },
            )
        elif "电量" in st:
            percent, initial = map(int, re.findall(r"\d+", st))
            assert int(ans) == initial * (1 - Fraction(percent, 100)) ** 2
        elif "保温箱" in st:
            assert int(ans) * 4 == int(re.search(r"\d+", st)[0])
        else:
            cycle = int(re.search(r"\d+", st)[0])
            assert int(ans) == 3 * cycle
            assert "连续三个" not in item["steps"][0]["prompt_zh"]


def test_senior_u03_exponential_substitutions_recover_all_legal_roots():
    from fractions import Fraction

    for item in _unit_questions(_H, 3, "t10.s2", "t10.s3", "t03.s1"):
        if "t03.s1" in item["sub_kc_id"] and ".boss09" not in item["problem_id"]:
            continue
        st = item["stem_zh"]
        ans = _rational_option(item["final_answer"])
        _assert_no_length_cue(item)
        work = item["steps"][-1]["action_zh"]
        if ".boss09" in item["problem_id"]:
            p, q = map(int, re.search(r"4\^x-(\d+)\\cdot2\^x\+(\d+)", st).groups())
            a, b, c = item["steps"]
            m = int(a["options"][a["expected_answer"]])
            n = p - m
            assert 0 < m < n and m * n == q and int(b["options"][b["expected_answer"]]) == 2
            u, v = m.bit_length() - 1, n.bit_length() - 1
            assert 2**u == m and 2**v == n
            assert ans == (u + v if "之和" in st else v - u)
            assert "正" in b["action_zh"] and "唯一" in b["action_zh"]
            assert "hm_zero_thm_endpt_miss" not in str(c)
        elif "cases" in st:
            k = int(re.search(r"\^\{-(\d+)\}", st)[1])
            assert k > 0 and ans == -k * k
            assert r"x\le0" in work and "x>0" in work
        elif "lvert" in st:
            center, radius = map(int, re.search(r"x-(\d+).*?2\^\{-(\d+)\}", st).groups())
            assert radius > 0 and ans == (center - radius) + (center + radius)
            assert "两" in work
        elif "x_1" in st:
            p, q = map(int, re.search(r"\^.*?-(\d+)e\^x\+(\d+)", st).groups())
            assert p * p > 4 * q and p > 0 and q > 0 and ans == q
            assert "正" in work and "不同" in work
        else:
            assert "唯一" in work and "严格递增" in work
            if "2x" in st:
                n = int(re.search(r"=e\^\{(\d+)\}", st)[1])
                assert ans == Fraction(n, 2)
            elif "t+1" in st:
                n = int(re.search(r"=\\ln\((\d+)\)", st)[1])
                assert ans == n - 1 and "t>-1" in work
            else:
                assert r"e^{\ln x}" in st and "x>0" in st
                n = int(re.search(r"x\}.*?=(\d+)", st)[1])
                assert ans == n * n


def test_senior_u03_exponent_checkpoints_identify_reciprocals_signs_and_both_bases():
    from fractions import Fraction

    for unseen in (False, True):
        for card in _checkpoints("h_math.m3.k1", unseen):
            assert {m for _, _, m in card.distractors} == {
                "hm_even_root_abs_drop",
                "sign_inversion",
                "formula_misapplied",
            }
            term = re.search(r"\\sqrt\{\(-(\d+)\)\^2\}", card.stem_zh)
            assert term, card.stem_zh
            n = int(term[1])
            correct = _rational_option(card.correct_zh)
            assert card.correct_zh == card.correct_en
            wrong = {m: _rational_option(z) for z, e, m in card.distractors if z == e}
            assert correct == (n - Fraction(1, n * n) if unseen else n * n + n - 1)
            assert wrong["hm_even_root_abs_drop"] == correct - 2 * n
            assert wrong["sign_inversion"] == correct + (Fraction(2, n * n) if unseen else 2)
            assert wrong["formula_misapplied"] == (n - n * n if unseen else n * n + n)
            assert min(abs(q - correct) for q in wrong.values()) > 0.01
        for card in _checkpoints("h_math.m3.k2", unseen):
            assert card.correct_zh == card.correct_en and "a>0" in card.stem_zh
            wrong = {m: z for z, e, m in card.distractors if z == e}
            assert set(wrong) == {
                "hm_exp_base_mono_swap",
                "formula_misapplied",
                "domain_boundary_omitted",
            }
            if unseen:
                v = _rational_option(card.correct_zh)
                assert 0 < v < 1 and v**2 == _rational_option(wrong["formula_misapplied"])
                assert v * _rational_option(wrong["hm_exp_base_mono_swap"]) == 1
                assert _rational_option(wrong["domain_boundary_omitted"]) == -v
            else:
                assert "所有可能值" in card.stem_zh and "all possible" in card.stem_en

                def bases(expr):
                    return sorted(
                        map(
                            _rational_option,
                            expr.removeprefix(r"$\{").removesuffix(r"\}$").split(","),
                        )
                    )

                lo, hi = bases(card.correct_zh)
                assert 0 < lo < 1 < hi and lo * hi == 1
                assert lo + hi == _rational_option(card.stem_zh.split("之和为 ")[1].split("。")[0])
                assert bases(wrong["hm_exp_base_mono_swap"]) == [hi]
                assert bases(wrong["domain_boundary_omitted"]) == [-hi, -lo]
                assert bases(wrong["formula_misapplied"]) == [(hi + lo) / 2]


def test_junior_u04_nonnegative_square_roots_and_distinct_roots():
    from fractions import Fraction
    from math import isqrt

    counts = Counter()
    for item in _unit_questions(_J, 4, "t01.s1", "t01.s2", "t01.s3", "t02.s1", "t02.s2", "t02.s3"):
        st, ans = item["stem_zh"], item["final_answer"]
        _assert_no_length_cue(item)
        _assert_margin(_J, item)
        nums = list(map(int, re.findall(r"\d+", st)))
        if item["problem_id"] == "bank_j_math_u04_t01_s1":
            assert r"\sqrt{(-" in st and "非负" in item["steps"][-1]["action_zh"]
        if ".boss01" in item["problem_id"]:
            n, m, _, bound = nums[:4]
            assert bound == n * n
            a, b, _ = item["steps"]
            assert int(a["options"][a["expected_answer"]]) == bound
            assert int(b["options"][b["expected_answer"]]) == m - n
            assert int(ans) == (bound - n if "z^2" in st else 2 * n + m)
        elif ".boss02" in item["problem_id"]:
            n, m = nums[:2]
            assert int(ans) == (2 * n if "绝对值" in st else m - n)
            if "绝对值" not in st:
                _assert_choice_diagnoses(
                    item,
                    {
                        str(m + n): "jm_sqrt_vs_arith_sqrt_sign",
                        str(n - m): "sign_inversion",
                        str(m): "formula_misapplied",
                    },
                )
        elif r"\sqrt{-2}" in st:
            assert ans == "无实数值"
            assert "平方" in item["steps"][-1]["action_zh"]
            counts["negative"] += 1
        elif r"\sqrt{(-" in st:
            if "+" in st:
                assert ans == "5"
            else:
                assert int(ans) == nums[0]
                counts["abs"] += 1
        elif r"\sqrt{\sqrt" in st:
            assert int(ans) ** 4 == nums[0]
        elif "x+y+z" in st:
            n, m, _, bound, zero = nums
            assert zero == 0
            assert int(ans) == m - n + bound
            assert r"z-2\ge0" in item["steps"][-1]["action_zh"]
        elif "求 $ab$" in st:
            assert ans == "-6"
        elif "不同平方根" in st:
            n, m = nums
            assert _rational_option(ans) == Fraction((m + n) ** 2, 4)
            _assert_numeric_diagnoses(
                item,
                {
                    str(Fraction(m + n, 2)): "jm_sqrt_vs_arith_sqrt_sign",
                    str(m + n): "domain_boundary_omitted",
                    str((m + n) ** 2): "formula_misapplied",
                },
            )
            counts["distinct"] += 1
        elif "同一个平方根" in st:
            assert ans == "5" and "代回" in item["steps"][-1]["action_zh"]
        elif "较小" in st:
            assert int(ans) == -isqrt(nums[0])
        elif "平方根之积" in st:
            assert int(ans) == -(nums[0] ** 2)
        elif "较大" in st:
            assert _rational_option(ans) == Fraction(nums[1] + isqrt(nums[-1]), 2)
        else:
            assert "两根之和" in st and int(ans) == -2 * nums[0]
    assert counts == {"negative": 1, "abs": 24, "distinct": 72}


def test_junior_u04_root_checkpoints_separate_the_two_operations_without_giving_signs():
    from math import isqrt

    for unseen in (False, True):
        stems = set()
        for card in _checkpoints("j_math.m1.k5", unseen):
            assert card.stem_zh not in stems
            stems.add(card.stem_zh)
            assert card.correct_zh == card.correct_en
            options = {m: z for z, e, m in card.distractors if z == e}
            compact = card.stem_zh.replace(" ", "")
            shifted = re.search(r"\\sqrt\{\(x-(\d+)\)\^2\}", compact)
            assert shifted, card.stem_zh
            k = int(shifted[1])
            if unseen:
                assert r"x\le -1" in card.stem_zh and card.correct_zh == f"${k}$"
                assert options == {
                    "jm_sqrt_drop_abs": f"$2x-{k}$",
                    "sign_inversion": f"$-{k}$",
                    "formula_misapplied": f"${k}-2x$",
                }
            else:
                x = int(re.search(r"x=(-?\d+)", compact)[1])
                assert int(card.correct_zh.strip("$")) == abs(x - k)
                assert options["jm_sqrt_vs_arith_sqrt_sign"] == rf"$\pm {abs(x - k)}$"
                assert options["jm_sqrt_drop_abs"] == f"${x - k}$"
        for card in _checkpoints("j_math.u04.t01.s2", unseen):
            assert "注意" not in card.stem_zh and "positive" not in card.stem_en
            value = int(re.search(r"\{(\d+)\}", card.stem_zh)[1])
            n = isqrt(isqrt(value))
            assert n**4 == value and card.stem_zh.count(r"\sqrt") == 2 - int(unseen)
            assert card.correct_zh == card.correct_en == (rf"$\pm {n}$" if unseen else f"${n}$")
            options = {m: z for z, e, m in card.distractors if z == e}
            assert options["jm_sqrt_vs_arith_sqrt_sign"] == (f"${n}$" if unseen else rf"$\pm {n}$")
            assert options["sign_inversion"] == f"$-{n}$"
            assert options["formula_misapplied"] == (rf"$\pm {n * n}$" if unseen else f"${n * n}$")


def test_senior_u04_sector_units_and_feasible_extrema():
    from fractions import Fraction
    from math import pi

    checked = Counter()
    for item in _unit_questions(_H, 4, "t01.s2", "t01.s3"):
        st = item["stem_zh"]
        answer = _rational_option(item["final_answer"])
        ns = list(map(int, re.findall(r"\d+", st)))
        _assert_no_length_cue(item)
        _assert_margin(_H, item)
        if ".boss01" in item["problem_id"]:
            p = ns[0]
            a, b, c = item["steps"]
            assert "八分之一" in a["prompt_zh"]
            assert int(a["options"][a["expected_answer"]]) == p * 3 // 4
            assert int(b["options"][b["expected_answer"]]) == p // 4
            assert 0 < 6 < 2 * pi
            assert "sin" not in str(c["hints"][1])
            assert answer == (Fraction(2, 3) if "最优半径" in st else (p // 4) ** 2)
            checked["boss"] += 1
        elif "旋转" in st:
            assert ns[1] == 60 and answer == Fraction(ns[0], 3)
            checked["clockwise"] += 1
        elif "周长" in st:
            assert r"(0,2\pi)" in st
            p = ns[2]
            r = Fraction(p, 4)
            arc = p - 2 * r
            assert 0 < arc / r < 2 * pi
            if "弧度数。" in st:
                assert answer == arc / r
            elif "弧长。" in st:
                assert answer == arc
            elif "半径。" in st:
                assert answer == r
            else:
                assert answer == arc * r / 2
            assert "弧度" in item["steps"][-1]["action_zh"]
            checked["optimum"] += 1
        else:
            radius, n = ns
            arc = n if "厘米" in st else radius * n
            assert answer == Fraction(radius * arc, 2)
            assert answer != arc and abs(answer - radius * arc * pi / 360) > 0.01
            _assert_choice_diagnoses(
                item,
                {
                    str(radius * arc): "formula_misapplied",
                    str(arc): "domain_boundary_omitted",
                    rf"$\frac{{{radius * arc}\pi}}{{360}}$": "hm_radian_deg_mix_formula",
                },
            )
            checked["area"] += 1
    assert checked == {"optimum": 71, "area": 48, "clockwise": 31, "boss": 41}


def test_senior_u04_sector_checkpoints_vary_angle_and_preserve_the_chosen_arc():
    from fractions import Fraction
    from math import pi

    for unseen in (False, True):
        angles = set()
        for card in _checkpoints("h_math.m4.k1", unseen):
            assert card.correct_zh == card.correct_en
            wrong = {m: v for v, en, m in card.distractors if v == en}
            assert set(wrong) == {
                "formula_misapplied",
                "hm_radian_deg_mix_formula",
                "domain_boundary_omitted",
            }
            first, second = map(int, re.findall(r"\d+", card.stem_zh))
            if unseen:
                area, arc = first, second
                radius = Fraction(2 * area, arc)
                theta = Fraction(arc, radius)
                assert _rational_option(card.correct_zh) == theta
                assert _rational_option(wrong["formula_misapplied"]) == theta / 2
                assert wrong["hm_radian_deg_mix_formula"] == rf"$\frac{{{180 * theta}}}{{\pi}}$"
                assert wrong["domain_boundary_omitted"] == rf"$2\pi-{theta}$"
            else:
                theta, radius = first, second
                area = _rational_option(card.correct_zh)
                assert 2 * area == theta * radius**2
                assert _rational_option(wrong["formula_misapplied"]) == 2 * area
                assert (
                    _rational_option(wrong["hm_radian_deg_mix_formula"].replace(r"\pi", ""))
                    == area / 180
                )
                assert wrong["domain_boundary_omitted"] == rf"${radius**2}\pi-{area}$"
            assert 0 < theta < 2 * pi and 0 < area < pi * radius**2
            assert (
                ("优弧" in card.explanation_zh) == ("major" in card.explanation_en) == (theta > pi)
            )
            angles.add(theta)
        assert min(angles) < pi < max(angles) and len(angles) >= 4


def test_junior_u04_real_cube_root_signs_and_scaling():
    from fractions import Fraction
    from math import isqrt

    seen = Counter()
    for item in _unit_questions(_J, 4, "t03.s1", "t03.s2", "t03.s3"):
        st = item["stem_zh"]
        answer = _rational_option(item["final_answer"])
        ns = list(map(int, re.findall(r"\d+", st)))
        _assert_no_length_cue(item)
        _assert_margin(_J, item)
        if ".boss03" in item["problem_id"]:
            a, b, _ = item["steps"]
            root = int(a["options"][a["expected_answer"]])
            assert root < 0 and root**3 == -ns[0]
            small = _rational_option(b["options"][b["expected_answer"]])
            assert small < 0 and small * 10 == root
            assert answer == (root - small if "新解" in st else small - ns[2])
            assert "v/2" in b["hints"][1]["sub_expected"]
            seen["boss"] += 1
        elif "8/1000" in st:
            assert answer**3 == Fraction(8, 1000)
        elif "已知" in st:
            n = isqrt(ns[0])
            assert ns == [n * n, n, 100 * n * n] and answer == 10 * n
            _assert_numeric_diagnoses(
                item,
                {
                    100 * n: "jm_sci_notation_mantissa",
                    n: "formula_misapplied",
                    -10 * n: "jm_sqrt_vs_arith_sqrt_sign",
                },
            )
            seen["scaled"] += 1
        elif "解方程" in st:
            assert (answer + ns[0]) ** 3 == -ns[-1]
        elif "2x-2" in st:
            assert (2 * answer - 2) ** 3 == ns[-1]
        elif "立方根是" in st:
            assert answer == (-ns[0]) ** 3
        else:
            assert answer < 0 and answer**3 == -ns[-1]
            assert str(-ns[-1]) in item["steps"][-1]["options"].values()
            seen["negative"] += 1
    assert seen == {"negative": 25, "scaled": 24, "boss": 41}


def test_senior_u04_axes_rays_and_quadrant_signs():
    from fractions import Fraction
    from math import isqrt

    axes, quadrants = set(), set()
    for item in _unit_questions(_H, 4, "t02.s1", "t02.s2", "t02.s3"):
        st, answer = item["stem_zh"], item["final_answer"]
        _assert_no_length_cue(item)
        _assert_margin(_H, item)
        n = list(map(int, re.findall(r"-?\d+", st)))
        work = item["steps"][-1]["action_zh"]
        if ".boss02" in item["problem_id"]:
            x, y = n
            a, b, c = item["steps"]
            assert int(a["options"][a["expected_answer"]]) == x * x + y * y
            assert x and _rational_option(b["options"][b["expected_answer"]]) == Fraction(y, x)
            if "/" in st:
                assert x + y != 0 and r"\ne0" in work
                assert _rational_option(answer) == Fraction(y - x, y + x)
            else:
                assert _rational_option(answer) == Fraction(x * y, x * x + y * y)
            assert "x+y" in str(c["hints"][1]) if "/" in st else "ab/r^2" in str(c["hints"][1])
        elif r"\theta=" in st:
            assert "有序数对" in st
            assert n[0] % 90 == 0
            x, y = ((1, 0), (0, 1), (-1, 0), (0, -1))[n[0] // 90 % 4]
            assert answer == f"$({x},{y})$"
            assert ("正切无定义" in work) == (x == 0)
            axes.add(answer)
        elif "哪条射线" in st:
            assert answer == rf"$\tan\theta={n[0]}$"
            assert "同时反号" in work and "可正可负" not in answer
        elif "象限，正切" in st:
            assert n[0] < 0 and answer == f"第二象限，正切值为 ${n[0]}$"
        elif "求 $t$" in st:
            assert int(answer) < 0 and r"t\ne0" in work
            assert Fraction(n[0], int(answer)) == Fraction(n[1], n[2])
        elif "直线" in st:
            assert int(answer) == n[0] < 0
        else:
            x, y = n
            if r"\tan" in st:
                assert x and _rational_option(answer) == Fraction(y, x)
            else:
                r = isqrt(x * x + y * y)
                assert r > 0 and r * r == x * x + y * y
                if r"\cos" in st:
                    quadrants.add((x > 0, y > 0))
                    assert _rational_option(answer) == Fraction(x + y, r)
                else:
                    assert _rational_option(answer) == Fraction(y, r)
    assert len(axes) == len(quadrants) == 4


def test_junior_u04_radical_order_and_fractional_parts():
    from math import isqrt

    placements, signs, gaps, comparisons = set(), set(), set(), set()
    for item in _unit_questions(_J, 4, "t04.s1", "t04.s2", "t04.s3", "t05.s1", "t05.s2", "t05.s3"):
        st, ans = item["stem_zh"], item["final_answer"]
        _assert_no_length_cue(item)
        _assert_margin(_J, item)
        nums = list(map(int, re.findall(r"\d+", st)))
        if ".boss04" in item["problem_id"]:
            n = nums[0]
            m = isqrt(n)
            assert m * m < n < (m + 1) ** 2
            a, b, c = item["steps"]
            assert int(a["options"][a["expected_answer"]]) == m
            gap = (m + 1) ** 2 - n
            assert int(b["options"][b["expected_answer"]]) == gap
            assert "1-s" in st or r"\lvert" in st
            assert int(ans) == gap + m + int(r"\lvert" in st)
            assert "平方差" in c["why_zh"] or "(m+1)^2-t^2" in c["action_zh"]
        elif "无理数" in st:
            if r"\pi" in st:
                assert ans == r"$\pi+2$"
                continue
            choices = st.split("$")[1].split(",")
            roots = list(map(int, re.findall(r"\\sqrt\{(\d+)\}", st)))
            assert len(roots) == 2
            nonsquares = [n for n in roots if isqrt(n) ** 2 != n]
            assert len(nonsquares) == 1 and ans == rf"$\sqrt{{{nonsquares[0]}}}$"
            placements.add(choices.index(ans.strip("$")))
        elif "对称点" in st:
            key = st.split("$")[1]
            signs.add(key.startswith("-"))
            assert ans == "$" + (key[1:] if key.startswith("-") else "-" + key) + "$"
        elif "距离是多少" in st:
            assert ans == r"$2+\pi$"
        elif "计算" in st:
            a, lower, b, r = nums
            assert a == b and lower * lower < a < r * r
            assert int(ans) == r - lower
            gaps.add(r - lower)
        elif "化简" in st:
            assert ans == "2"
        elif "比较" in st:
            options = re.findall(r"\$([^$]+)\$", st)
            assert len(options) == 2

            def signed_square(value):
                n = int(re.search(r"\d+", value)[0])
                return (-1 if value.startswith("-") else 1) * (n if "sqrt" in value else n * n)

            choose = min if "较小" in st else max
            assert ans.strip("$") == choose(options, key=signed_square)
            choices = {v.strip("$") for v in item["steps"][-1]["options"].values()}
            assert set(options) <= choices
            comparisons.add(("较小" in st, ans.strip("$").startswith("-"), "sqrt" in ans))
        elif "整数部分" in st:
            assert int(ans) == 2 * isqrt(nums[0])
        elif "小数部分" in st:
            assert int(ans) == isqrt(nums[0]) ** 2
        elif "相邻整数" in st:
            assert int(ans) == isqrt(nums[0])
        else:
            assert "n-1" in st and int(ans) == 2
    assert placements == set(range(4))
    assert signs == {True, False} and gaps == set(range(1, 6))
    assert len(comparisons) == 4


def test_senior_u04_same_angle_sign_and_nonzero_divisors():
    from fractions import Fraction

    quadrants = set()
    products = 0
    for item in _unit_questions(_H, 4, "t03.s1", "t03.s2", "t03.s3"):
        st = item["stem_zh"]
        answer = _rational_option(item["final_answer"])
        _assert_no_length_cue(item)
        _assert_margin(_H, item)
        ns = list(map(int, re.findall(r"-?\d+", st)))
        work = item["steps"][-1]["action_zh"]
        if ".boss07" in item["problem_id"]:
            a, b, _ = item["steps"]
            assert int(a["options"][a["expected_answer"]]) == 2
            assert int(b["options"][b["expected_answer"]]) == 0
            assert r"\pi/4" in a["action_zh"]
            coeff, linear = map(int, re.search(r"=(\d+)\\sin x\\cos x-(\d+)t", st).groups())
            assert linear == 2 * coeff
            assert answer == (-coeff // 2 if "当" in st else coeff)
            assert "均能取到" in work or "可实现" in work
        elif "象限" in st:
            given = Fraction(*map(int, re.search(r"=(-?\d+)/(\d+)", st).groups()))
            x, y = (answer, given) if r"求 $\cos" in st else (given, answer)
            assert x * x + y * y == 1 and x * y != 0
            quadrant = {(1, 1): "一", (-1, 1): "二", (-1, -1): "三", (1, -1): "四"}[
                1 if x > 0 else -1, 1 if y > 0 else -1
            ]
            assert "第" + quadrant + "象限" in st
            quadrants.add(quadrant)
        elif r"\tan" in st:
            n = ns[0]
            assert r"\ne0" in work or "余弦非零" in work
            if r"\alpha" in st:
                assert n != -1 and work.count(r"\ne0") >= 2
                assert answer == Fraction(n - 1, n + 1)
            elif "dfrac" in st:
                assert answer == sum(ns)
            else:
                assert answer == Fraction(n, 1 + n * n)
                _assert_all_diagnoses(
                    item,
                    {
                        str(-answer): "hm_trig_quadrant_sign",
                        str(2 * answer): "hm_trig_double_angle_err",
                        str(Fraction(n, n + 1)): "formula_misapplied",
                    },
                )
                products += 1
        elif r"\sin t" in st:
            assert answer == 1 + Fraction(2, ns[1])
        elif r"\sin x-\cos x" in st:
            assert r"2\sin x\cos x" in st
            assert answer == 1 - Fraction(1, ns[1] ** 2)
        else:
            assert r"\sin x+\cos x" in st
            assert answer == (Fraction(1, ns[1] ** 2) - 1) / 2
    assert products == 31 and len(quadrants) == 4


def test_senior_u04_identity_checkpoints_check_denominators_and_recover_signed_pairs():
    from fractions import Fraction
    from math import isqrt

    def pair(text):
        return tuple(
            map(
                _rational_option, text.removeprefix(r"$\left(").removesuffix(r"\right)$").split(",")
            )
        )

    totals = set()
    for key in ("h_math.m4.k2", "h_math.u04.t03.s2"):
        for unseen in (False, True):
            for card in _checkpoints(key, unseen):
                assert card.correct_zh == card.correct_en
                wrong = {m: z for z, e, m in card.distractors if z == e}
                st = card.stem_zh
                if unseen and key.endswith("k2"):
                    x, y = map(int, re.findall(r"-?\d+", st))
                    r = isqrt(x * x + y * y)
                    assert r * r == x * x + y * y and r > 0
                    total = _rational_option(card.correct_zh)
                    assert total == Fraction(x + y, r)
                    assert _rational_option(wrong["hm_trig_quadrant_sign"]) == Fraction(y - x, r)
                    assert _rational_option(wrong["sign_inversion"]) == -total
                    totals.add(total)
                    continue
                given = _rational_option(st.split("=")[1].split("$")[0])
                if unseen:
                    assert "补" not in st and "dividing" not in card.stem_en
                    assert r"\cos\alpha\ne 0" in card.explanation_zh
                    assert _rational_option(card.correct_zh) == (given**2 - 1) / (given**2 + 1)
                    assert _rational_option(wrong["hm_trig_double_angle_err"]) == 2 * given / (
                        given**2 + 1
                    )
                    continue
                first, second = pair(card.correct_zh)
                assert first < 0 and first * first + given * given == 1
                assert pair(wrong["sign_inversion"]) == (first, -second)
                if key.endswith("k2"):
                    assert ("第二" in st) == (given > 0) and first * second == given
                    assert pair(wrong["hm_trig_quadrant_sign"]) == (-first, -second)
                    assert pair(wrong["formula_misapplied"]) == (first, 1 / second)
                else:
                    assert (
                        given > 0
                        and first - given < 0
                        and r"\sin\alpha-\cos\alpha<0" in card.explanation_zh
                    )
                    assert second * (first - given) == 2 * first + given
    assert min(totals) < 0 < max(totals) and len(totals) >= 4


def test_junior_u04_axes_and_quadrant_bisectors_recheck_signs():
    from fractions import Fraction

    located = Counter()
    rays = set()
    for item in _unit_questions(_J, 4, "t06.s1", "t06.s2", "t06.s3"):
        _assert_margin(_J, item)
        _assert_no_length_cue(item)
        st, ans = item["stem_zh"], item["final_answer"]
        ns = list(map(int, re.findall(r"-?\d+", st)))
        if ".boss05" in item["problem_id"]:
            x, y, right, down = ns
            a, b, _ = item["steps"]
            assert int(a["options"][a["expected_answer"]]) == abs(x)
            assert int(b["options"][b["expected_answer"]]) == y - down
            if "原点" in st:
                assert int(ans) == -right
            else:
                assert int(ans) == abs(x + right) + abs(y - down)
                assert int(ans) not in ns
        elif "位置" in st or "哪里" in st:
            ans = ans.removeprefix("在").removesuffix("上").removesuffix("内").strip()
            x, y = ns
            if x * y:
                index = {
                    (True, True): "一",
                    (False, True): "二",
                    (False, False): "三",
                    (True, False): "四",
                }[x > 0, y > 0]
                assert ans == f"第{index}象限"
            elif x or y:
                axis = "x" if x else "y"
                sign = "正" if x + y > 0 else "负"
                assert ans == f"${axis}$ 轴{sign}半轴"
            else:
                assert ans == "原点"
            located[ans] += 1
            if "transfer" not in item["problem_id"]:
                assert item["steps"][-1]["step_id"] == "s_matrix_blank"
        elif "角平分线" in st:
            if "第二象限" in st:
                assert int(ans) == 5
                continue
            m, n = map(abs, ns)
            x = _rational_option(ans)
            assert x == Fraction(m + n, 2) and x - m == n - x != 0
            assert (x - m > 0) == ("第一象限" in st)
            assert (x - m < 0) == ("第三象限" in st)
            assert "代回" in item["steps"][-1]["action_zh"]
            rays.add(x > m)
        elif "到 $x$ 轴的距离" in st:
            assert int(ans) == abs(ns[1])
        else:
            assert "第二象限" in st
            assert int(ans) == -ns[1]
    assert len(located) == 9 and len(rays) == 2
    assert {n for k, n in located.items() if "象限" in k} == {16}


def test_junior_u04_coordinate_checkpoints_preserve_axis_order_and_quadrant_signs():
    def point(text):
        return tuple(map(int, re.search(r"\((-?\d+),\s*(-?\d+)\)", text).groups()))

    for unseen in (False, True):
        shifts, quadrants = set(), set()
        for card in _checkpoints("j_math.m8.k1", unseen):
            assert card.correct_zh == card.correct_en
            (x, y) = point(card.stem_zh)
            assert (x, y) == point(card.stem_en)
            wrong = {code: point(z) for z, e, code in card.distractors if z == e}
            if unseen:
                d = 3 if "向右" in card.stem_zh else -3
                assert ("right" in card.stem_en) == (d > 0)
                shifts.add(d)
                assert point(card.correct_zh) == (-x + d, -y)
                assert wrong["jm_coord_translate_sign_flip"] == (-x - d, -y)
                assert wrong["jm_coord_sym_stat_err"] == (x + d, -y)
                assert wrong["sign_inversion"] == (-x + d, y)
            else:
                assert point(card.correct_zh) == (-x, y)
                assert wrong["jm_coord_sym_stat_err"] == (x, -y)
                assert wrong["formula_misapplied"] == (y, x)
        stems = set()
        for card in _checkpoints("j_math.u04.t06.s2", unseen):
            assert card.stem_zh not in stems and card.correct_zh == card.correct_en
            stems.add(card.stem_zh)
            wrong = {code: z for z, e, code in card.distractors if z == e}
            if unseen:
                dx, dy = map(int, re.findall(r"\d+", card.stem_zh))
                x, y = point(card.correct_zh)
                assert (abs(y), abs(x)) == (dx, dy)
                zh, en = {
                    (True, True): ("一", "I"),
                    (False, True): ("二", "II"),
                    (False, False): ("三", "III"),
                    (True, False): ("四", "IV"),
                }[x > 0, y > 0]
                assert "第" + zh + "象限" in card.stem_zh and f"Quadrant {en}," in card.stem_en
                quadrants.add(zh)
                assert point(wrong["jm_coord_sym_stat_err"]) == (-x, -y)
                assert point(wrong["sign_inversion"]) == (x, -y)
            else:
                x, y = point(card.stem_zh)
                dx, dy = abs(y), abs(x)
                assert (
                    "2d_x+d_y" in card.stem_zh and _rational_option(card.correct_zh) == 2 * dx + dy
                )
                assert _rational_option(wrong["jm_coord_axis_dist_swap"]) == 2 * dy + dx
                assert _rational_option(wrong["sign_inversion"]) == 2 * dx - dy
        if unseen:
            assert shifts == {-3, 3} and len(quadrants) == 4


@pytest.mark.parametrize(
    ("mode", "k", "b"),
    [
        ("coord", -3.87, 2),
        ("linear", 0, 6),
        ("quad", 0, -1.5),
        ("inv", 0, 1),
        ("linear", -4, -6),
        ("inv", 0.01, 1),
        ("quad", 4.5, 8),
    ],
)
def test_junior_coordinate_lab_keeps_binding_precision_and_the_hole(mode, k, b):
    tid = "math_func_linear_quad_inv_v1"
    args = {"fn_type": mode, "k": k, "b": b}
    for lang in ("zh", "en"):
        markup = render_visualizer_template(tid, params=args, lang=lang)
        assert re.findall(r'data-val="(\w+)" aria-pressed="true"', markup) == [mode]
        for key, v, limit in (("k", k, 4), ("b", b, 6)):
            attrs = _kit_attrs(markup, "fn-" + key)
            assert attrs["step"] == "0.01"
            value = round(100 * min(limit, max(-limit, v))) / 100
            assert float(attrs["value"]) == value
            assert float(re.search(rf'id="fn-{key}v">([^<]+)', markup)[1]) == value
        assert float(_kit_attrs(markup, "fn-u")["min"]) > 0
        assert "control.value=control.defaultValue" in markup and "selected=start" in markup
        assert "branch(k,-1)" in markup and "branch(k,1)" in markup
        assert "x ≠ 0" in markup and "inv && k===0" in markup
        assert "Math.min(b,b+k)" in markup and "Math.max(b,b+k)" in markup
        assert all("class=" in t or "fill=" in t for t in re.findall(r"<text\b[^>]*>", markup))
        if lang == "en":
            view = _check_kit_copy(_J, tid, markup)
            names = view["texts"][".lk-seg button"]
            assert len(names) == len(set(names)) == 4
            assert "origin" in view["terms"]["noInv"]


def test_junior_coordinate_lab_starts_with_the_bound_height_in_each_unit():
    modes = set()
    for i in (4, 8, 10, 11, 13):
        path = _ATLAS / "subjects" / _J / "units" / f"u{i:02}.json"
        for kc in _load(path)["sub_kcs"]:
            binding = kc["visualizer_binding"]
            if binding.get("template_id") != "math_func_linear_quad_inv_v1":
                continue
            params = binding["default_params"]
            mode = params["fn_type"]
            modes.add(mode)
            if mode in ("coord", "quad"):
                assert params.get("b") == {"coord": 2, "quad": -1.5}[mode]
            markup = render_visualizer_template(binding["template_id"], params=params)
            assert float(_kit_attrs(markup, "fn-k")["value"]) == params["k"]
            if mode != "inv":
                assert float(_kit_attrs(markup, "fn-b")["value"]) == params["b"]
    assert modes == {"coord", "linear", "quad", "inv"}


def test_senior_u04_coterminal_angles_and_induction():
    from fractions import Fraction
    from math import cos, isclose, radians, sin

    axes = set()
    residues = set()
    counted = Counter()
    for item in _unit_questions(_H, 4, "t01.s1", "t04.s1", "t04.s2", "t04.s3"):
        st = item["stem_zh"]
        ans = item["final_answer"]
        _assert_no_length_cue(item)
        _assert_margin(_H, item)
        ns = list(map(int, re.findall(r"\d+", st)))
        if ".boss03" in item["problem_id"]:
            a, b, _ = item["steps"]
            x, y = ns[:2]
            m = x % 360
            residues.add(m)
            assert m == int(a["options"][a["expected_answer"]]) and y % 360 == 60
            assert isclose(float(Fraction(b["options"][b["expected_answer"]])), sin(radians(-m)))
            if "cos(" in st:
                value = cos(radians(m + y)) + ns[-1] * sin(radians(-m))
            else:
                assert r"\sin(-\alpha)" in st
                value = ns[2] * sin(radians(-x)) + ns[3] * cos(radians(y))
            assert isclose(float(Fraction(ans)), value, abs_tol=1e-9)
            counted["sum"] += 1
        elif "半轴" in st:
            axes.add(ans)
            assert (
                ans
                == ["$x$ 轴正半轴", "$y$ 轴正半轴", "$x$ 轴负半轴", "$y$ 轴负半轴"][
                    (-ns[0] // 90) % 4
                ]
            )
            counted["turn"] += 1
        elif r"\alpha/2" in st:
            correct = []
            for o in item["final_options"]:
                x, period = map(int, re.findall(r"-?\d+", o["text"]))
                if 2 * x % 720 == ns[0] % 720 and period == 360:
                    correct.append(o["text"])
            assert correct == [ans]
            counted["turn"] += 1
        elif "终边" in st:
            assert int(ans) == (-ns[0]) % 360
            counted["turn"] += 1
        elif "=1/" in st:
            a = Fraction(1, int(re.search(r"=1/(\d+)", st)[1]))
            positive = r"\pi-x)" in st or r"\pi/3-" in st
            assert Fraction(ans) == (a if positive else -a)
            assert {Fraction(o["text"]) for o in item["final_options"]} == {a, -a, a * a, 1 - a * a}
            counted["reduction"] += 1
        else:
            assert st.startswith("求") and Fraction(ans) == Fraction(ns[0], 2)
            counted["reduction"] += 1
    assert counted == {"sum": 41, "turn": 79, "reduction": 237}
    assert len(axes) == 4 and residues == {30, 330}


@pytest.mark.parametrize("subject", _SUBJECTS)
def test_math_step1_repetition_across_units_contexts_and_transfers(subject):
    specs = list(_bank(subject))
    # Count each KC once per distinct prompt, including its other contexts.
    by_prompt = {}

    def record(kc, prompt):
        prompt = " ".join(prompt.split())
        assert prompt, kc
        by_prompt.setdefault(prompt, set()).add(kc)

    specs.extend(z["spec"] for z in _pack(subject, "boss"))
    if subject == _H:
        specs.extend(z["spec"] for z in _pack("h_math_part01", "variants"))
    for spec in specs:
        kc = spec["sub_kc_id"]
        t = spec["unseen_transfer"]["steps"][0]
        record(kc, t["prompt_zh"])

        text = spec["steps"][0]["prompt_zh"]
        if "{" not in text:
            record(kc, text)
            continue
        for params, env in _instances(spec):
            record(kc, AtlasRegistry._format_bank_nested(text, params, env))
    assert not {p: sorted(kcs) for p, kcs in by_prompt.items() if len(kcs) > 2}


def test_senior_u04_terminal_ray_scaffolds_track_the_given_sign():
    spec = next(
        x for x in _unit_specs_for_review(_H, 4, ("t02.s3",)) if x["problem_id"].endswith("__ctx_b")
    )
    for item, condition, result in [
        (spec, r"\sin\alpha>0", "$y>0$"),
        (spec["unseen_transfer"], r"\cos\theta<0", "负"),
    ]:
        step = item["steps"][0]
        assert condition in step["prompt_zh"]
        assert step["options"][step["expected_answer"]] == result
        assert "OP>0" in step["why_zh"]


def test_junior_u04_base_line_distance_and_two_heights():
    from fractions import Fraction

    feet = set()
    for item in _unit_questions(_J, 4, "t07.s1", "t07.s2", "t07.s3"):
        st, answer = item["stem_zh"], _rational_option(item["final_answer"])
        ns = list(map(int, re.findall(r"-?\d+", st)))
        _assert_margin(_J, item)
        _assert_no_length_cue(item)
        if ".boss06" in item["problem_id"]:
            x, y, u, v, area = ns
            assert v == y and x < 0 < u and area > 0
            height = Fraction(2 * area, u - x)
            a, b, c = item["steps"]
            assert all(Fraction(v) > 0 for step in (a, b) for v in step["options"].values())
            assert int(a["options"][a["expected_answer"]]) == u - x
            assert int(b["options"][b["expected_answer"]]) == height
            if "平移" in st:
                assert answer == (u - x) * abs(y)
            else:
                assert y - height < 0 < y + height
                assert answer == (y - height) + (y + height)
                assert {str(y + height), str(2 * height)} <= set(c["options"].values())
        elif "C(" in st:
            assert "面积" in st, st
            x, y, u, v, p, q = ns
            assert answer == abs((u - x) * (q - y) - (v - y) * (p - x)) / 2 > 0
            if v == y:
                feet.add("end" if p == u else "inside" if x < p < u else "outside")
                feet.add(q > y)
            else:
                assert x == u and q > max(y, v)
                assert "延长线" in item["steps"][-1]["action_zh"]
        elif "平行于" in st:
            if "平行于 $y$" in st:
                assert answer == ns[1] != 0
            else:
                assert answer == ns[1] != 0 and ns[0] != ns[-1]
        elif "正值" in st:
            assert answer * ns[1] == 2 * ns[-1] and answer > 0
        else:
            assert "较小值" in st and answer == -1
    assert feet == {True, False, "inside", "outside", "end"}


def test_senior_u04_periods_poles_and_phase_boundaries():
    from fractions import Fraction
    from math import cos, isclose, pi, sin

    behavior = set()
    tangent = set()
    seen = Counter()
    for item in _unit_questions(_H, 4, "t05.s1", "t05.s2", "t05.s3"):
        st = item["stem_zh"]
        ans = item["final_answer"]
        _assert_no_length_cue(item)
        _assert_margin(_H, item)
        ns = list(map(int, re.findall(r"\d+", st)))
        n = ns[0]
        if ".boss04" in item["problem_id"]:
            amp, n = ns[:2]
            a, b, _ = item["steps"]
            assert int(a["options"][a["expected_answer"]]) == abs(amp)
            assert Fraction(b["options"][b["expected_answer"]]) == Fraction(2, n)
            assert int(ans) == 2 * n + int("改为" in st)
            seen["zeros"] += 1
        elif "五点法" in st:
            v, w = map(int, re.search(r"y=(-?\d+)\\sin x\+(\d+)", st).groups())
            assert int(ans) == w - v
            seen["points"] += 1
        elif "渐近线" in st:
            period, pole = map(int, re.findall(r"\d+", ans))
            assert period == n and pole == 2 * n
            assert isclose(cos(n * pi / pole), 0, abs_tol=1e-12)
            seen["period"] += 1
        elif r"\tan x" in st:
            x = n * pi
            if len(ns) > 1:
                x += (-1 if "-" in st else 1) * pi / ns[1]
            if abs(cos(x)) < 1e-10:
                assert ans == "无定义"
            else:
                assert isclose(
                    float(ans.removeprefix("值为 $").removesuffix("$")),
                    sin(x) / cos(x),
                    abs_tol=1e-10,
                )
            tangent.add(ans)
            seen["tan"] += 1
        elif "对称轴" in st:
            assert ans == rf"对称轴横坐标为 $\pi/{2 * n}$，零点 $\pi/{n}$"
            seen["positive"] += 1
        elif "递减区间" in st:
            assert ans == rf"$[0,\pi/{n}]$"
            seen["positive"] += 1
        elif "最大值" in st:
            assert Fraction(ans) == Fraction(1, 2 * ns[1])
            seen["positive"] += 1
        elif "怎样变化" in st:
            if "times" in st:
                start, stop = -0.5, 0.5
            elif r"3\pi" in st:
                start, stop = 0.5, 1.5
            elif "[-" in st:
                start, stop = -1, 0
            else:
                start, stop = 0, 1
            values = [sin(-x * pi) for x in (start, (start + stop) / 2, stop)]
            direction = (values[1] > values[0], values[2] > values[1])
            assert (
                ans
                == {
                    (False, False): "严格递减",
                    (True, True): "严格递增",
                    (True, False): "先增后减",
                    (False, True): "先减后增",
                }[direction]
            )
            behavior.add(ans)
            seen["negative"] += 1
        else:
            n = ns[-2]
            if ">0" in st:
                assert ans == rf"$(\pi/{n},2\pi/{n})$"
            else:
                assert r"\ge0" in st and ans == rf"$[0,\pi/{2 * n}]$"
            seen["negative"] += 1
    assert seen == {
        "points": 17,
        "tan": 31,
        "period": 31,
        "positive": 79,
        "negative": 79,
        "zeros": 41,
    }
    assert len(behavior) == len(tangent) == 4


def test_junior_u04_translation_units_and_perpendicular_sweep():
    scales = set()
    strips = 0
    for item in _unit_questions(_J, 4, "t08.s1", "t08.s2", "t08.s3", "t08.s4"):
        st, ans = item["stem_zh"], int(item["final_answer"])
        nums = list(map(int, re.findall(r"-?\d+", st)))
        _assert_no_length_cue(item)
        _assert_margin(_J, item)
        if "图书馆" in st:
            assert "每格为一个单位" in st
            scale, x, y = nums
            assert x % scale == y % scale == 0
            assert ans * scale == -x
            scales.add(scale)
        elif "跳棋" in st:
            right, _, left, rounds = nums
            assert ans == (right - left) * rounds
        elif "端点" in st:
            assert r"A^\prime" in st and "沿直线" in st
            x1, y1, x2, y2, x3, y3 = nums
            length = x2 - x1
            assert y1 == y2 and x1 != x3 and y3 < 0
            assert ans == abs(length * (y3 - y1))
            _assert_choice_diagnoses(
                item,
                {
                    str(length + abs(y3)): "jm_word_rate_work_unit",
                    str(y3 * y3): "formula_misapplied",
                    str(-ans): "sign_inversion",
                },
            )
            strips += 1
        elif "竖直线段" in st:
            assert ans == nums[0] * nums[1]
        elif "到达原点" in st:
            assert ans == nums[3] - nums[1]
        elif "平移使" in st:
            assert ans == nums[4] + nums[2] - nums[0]
        elif "向左" in st:
            x, y, d, h = nums
            assert x - d != y + h and ans == y + h
        else:
            x, y, d, h = nums
            assert "坐标之和" in st and ans == x + d + y - h
    assert len(scales) >= 4 and strips == 72


def test_ecnu_junior_keeps_solid_views_separate_from_sampling_and_trends():
    from deeptutor.learning.atlas import load_edition_view

    view = load_edition_view(_J, "ecnu_2024")
    assert [len(v["chapters"]) for v in view["volumes"]] == [4, 5, 5, 5, 5, 3]
    chapters = [ch for v in view["volumes"] for ch in v["chapters"]]
    assert [ch["chapter_id"] for ch in chapters] == [f"ch{n:02}" for n in range(1, 28)]
    assert chapters[-1]["title_zh"].endswith("基于数据解决问题")
    positions = _edition_positions(_J, "ecnu_2024")
    for name, number in {
        "u01.t08.s2": 2,
        "u14.t07.s1": 3,
        "u14.t08.s1": 3,
        "u03.t08.s1": 9,
        "u03.t08.s3": 4,
        "u03.t07.s1": 12,
        "u08.t05.s1": 13,
        "u05.t11.s2": 14,
        "u07.t02.s3": 15,
        "u04.t06.s1": 16,
        "u13.t01.s1": 16,
        "u10.t09.s2": 19,
        "u06.t11.s2": 23,
        "u12.t11.s3": 24,
        "u11.t07.s1": 25,
        "u12.t10.s3": 26,
        "u05.t10.s2": 27,
        "u05.t10.s4": 27,
        "u05.t11.s3": 27,
    }.items():
        assert positions[f"j_math.{name}"][1] == f"ch{number:02}", name
    assert positions["j_math.u14.t06.s1"][2].startswith("先学平行与相似")
    assert positions["j_math.u05.t11.s1"][2].startswith("先学抽样")
    _check_prerequisite_labels(_J, positions)


def test_senior_u04_sum_and_difference_defined_before_division():
    from fractions import Fraction

    pairs = set()
    counts = Counter()
    for item in _unit_questions(_H, 4, "t06.s1", "t06.s2", "t06.s3"):
        st = item["stem_zh"]
        ns = list(map(int, re.findall(r"\d+", st)))
        answer = Fraction(item["final_answer"])
        _assert_no_length_cue(item)
        _assert_margin(_H, item)
        why = item["steps"][-1]["action_zh"]
        if ".boss05" in item["problem_id"]:
            a, b, _ = item["steps"]
            d = st.split("$D=")[1].split("$")[0]
            u, v = {
                r"\alpha-\beta": (1, -1),
                r"\beta-\alpha": (-1, 1),
                r"\alpha+\beta": (1, 1),
                r"-(\alpha+\beta)": (-1, -1),
            }[d]
            cd = Fraction(48 - u * v * 15, 65)
            sd = Fraction(u * 36 + v * 20, 65)
            pairs.add((cd, sd))
            assert cd**2 + sd**2 == 1
            assert cd == Fraction(a["options"][a["expected_answer"]])
            assert sd == Fraction(b["options"][b["expected_answer"]])
            mult = int(re.search(r"f\(t\)=(\d+)", st)[1])
            assert answer == mult * ((cd**2 - sd**2) if "2D+" in st else 2 * cd * sd)
            counts["boss"] += 1
        elif r"\tan\alpha=" in st:
            a, b = ns
            if r"\alpha-\beta" in st:
                b = -b
            assert 1 - a * b != 0 and answer * (1 - a * b) == a + b
            assert "分母" in why and (r"\ne0" in why or "非零" in why)
            counts["tan"] += 1
        elif r"\tan(" in st:
            k = ns[-1]
            assert answer != 1 and (answer + 1) / (1 - answer) == k
            assert r"\cos\alpha=0" in why and r"\ne1" in why
            counts["inverse"] += 1
        elif "锐角" in st or "0<x" in st:
            assert 2 * answer == ns[-1] and "<" in why and r"\pi/2" in why
            counts["range"] += 1
        elif "向量" in st:
            assert ns[1] - ns[2] == 60 and 2 * answer == ns[0] ** 2
            counts["formula"] += 1
        else:
            assert 2 * answer == ns[-1]
            counts["formula"] += 1
    assert counts == {"boss": 41, "tan": 123, "inverse": 31, "range": 48, "formula": 79}
    assert len(pairs) == 4


def test_zhejiao_junior_separates_rational_operations_and_maps_views_by_volume():
    from deeptutor.learning.atlas import load_edition_view

    view = load_edition_view(_J, "zhejiao_2024")
    assert [len(v["chapters"]) for v in view["volumes"]] == [6, 6, 5, 6, 4, 3]
    for v in view["volumes"]:
        chapters = v["chapters"]
        assert [ch["chapter_id"] for ch in chapters] == [
            f"ch{n:02}" for n in range(1, len(chapters) + 1)
        ]
    assert view["volumes"][0]["chapters"][1]["title_zh"].endswith("有理数的运算")
    positions = _edition_positions(_J, "zhejiao_2024")
    for name, loc in {
        "u01.t02.s1": ("grade7_a", "ch01"),
        "u01.t03.s1": ("grade7_a", "ch02"),
        "u01.t05.s3": ("grade7_a", "ch02"),
        "u04.t02.s2": ("grade7_a", "ch03"),
        "u03.t08.s1": ("grade7_b", "ch01"),
        "u07.t05.s2": ("grade7_b", "ch04"),
        "u03.t07.s1": ("grade8_a", "ch01"),
        "u06.t09.s1": ("grade8_a", "ch04"),
        "u06.t03.s1": ("grade8_b", "ch04"),
        "u13.t01.s1": ("grade8_b", "ch06"),
        "u12.t10.s1": ("grade9_a", "ch03"),
        "u12.t07.s1": ("grade9_b", "ch02"),
        "u12.t10.s3": ("grade9_b", "ch03"),
        "u14.t07.s1": ("grade9_b", "ch03"),
    }.items():
        assert positions[f"j_math.{name}"][:2] == loc, name
    assert positions["j_math.u04.t02.s2"][2].startswith("先学移项")
    _check_prerequisite_labels(_J, positions)


def test_senior_u04_double_angles_and_reduced_powers():
    from fractions import Fraction

    seen = Counter()
    signs = set()
    for item in _unit_questions(_H, 4, "t07.s1", "t07.s2"):
        if ".boss06" in item["problem_id"]:
            continue
        st = item["stem_zh"]
        value = Fraction(re.search(r"=(-?\d+(?:/\d+)?)", st)[1])
        answer = Fraction(item["final_answer"])
        choices = {Fraction(o["text"]) for o in item["final_options"]}
        assert len(choices) == 4 and max(map(abs, choices)) <= 1
        _assert_no_length_cue(item)
        _assert_margin(_H, item)
        if r"\tan" in st:
            assert "不为零" in item["steps"][-1]["action_zh"]
            assert answer * (1 + value**2) == (2 * value if r"\sin 2" in st else 1 - value**2)
            seen["double"] += 1
        elif r"\cos\alpha" in st:
            assert answer == 2 * value**2 - 1
            seen["double"] += 1
        else:
            assert min(choices) >= 0
            u = answer if r"\cos^2" in st else 1 - answer
            assert 2 * u - 1 == value
            signs.add((r"\cos^2" in st, value > 0))
            seen["power"] += 1
    assert seen == {"double": 79, "power": 79}
    assert len(signs) == 3


def test_senior_u04_double_angle_checkpoints_keep_bounded_outputs_and_absolute_values():
    from fractions import Fraction

    for unseen in (False, True):
        signs = set()
        for card in _checkpoints("h_math.m4.k4", unseen):
            given = _rational_option(card.stem_zh.split("=")[1].split("$")[0])
            signs.add(given > 0)
            right = _rational_option(card.correct_zh)
            wrong = {m: _rational_option(z) for z, e, m in card.distractors if z == e}
            assert right == _rational_option(card.correct_en)
            assert max(map(abs, (right, *wrong.values()))) <= 1
            assert wrong["sign_inversion"] == -right
            if unseen:
                assert r"\cos\alpha\ne 0" in card.explanation_zh
                assert right == 2 * given / (1 + given**2)
                assert wrong["hm_trig_double_angle_err"] == right / 2
                assert wrong["formula_misapplied"] == (1 - given**2) / (1 + given**2)
            else:
                assert right == 1 - 2 * given**2
                assert wrong["hm_trig_double_angle_err"] == 1 - given**2
                assert wrong["formula_misapplied"] == given**2
        assert len(signs) == 2
        functions = set()
        stems = set()
        for card in _checkpoints("h_math.u04.t07.s2", unseen):
            st = card.stem_zh
            assert card.correct_zh == card.correct_en and st not in stems
            stems.add(st)
            assert "公式" not in st
            if unseen:
                assert "所有实数" in st and "every real" in card.stem_en
                n = int(re.search(r"\{(\d+)\(", st)[1])
                fn = r"\cos" if r"1+\cos" in st else r"\sin"
                functions.add(fn)
                k = round(n**0.5)
                assert k * k == n and card.correct_zh == rf"${k}|{fn}\alpha|$"
                assert "变号" in card.explanation_zh
            else:
                n = int(re.search(r"(\d+)\\cos", st)[1])
                assert _rational_option(card.correct_zh.split(r"\cos")[0].strip("$")) == Fraction(
                    n, 2
                )
                assert card.correct_zh.endswith(r"\cos 2x$")
        if unseen:
            assert functions == {r"\cos", r"\sin"}


def test_senior_u04_auxiliary_angle_and_attainable_extrema():
    from fractions import Fraction
    from math import isqrt

    seen = Counter()
    quadrants = set()
    for item in _unit_questions(_H, 4, "t07.s2", "t07.s3", "t08.s1", "t08.s2", "t08.s3"):
        st = item["stem_zh"]
        ans = item["final_answer"]
        ns = list(map(int, re.findall(r"\d+", st)))
        _assert_no_length_cue(item)
        _assert_margin(_H, item)
        if ".boss06" in item["problem_id"]:
            u, v = ns[:2]
            mid = v // 2
            amp = isqrt(u**2 + v**2) // 2
            a, b, _ = item["steps"]
            assert int(a["options"][a["expected_answer"]]) == mid
            assert int(b["options"][b["expected_answer"]]) == amp
            assert int(ans) == (mid + amp if "最大" in st else mid - amp)
            seen["boss"] += 1
        elif item["sub_kc_id"].endswith("t07.s2"):
            continue
        elif "象限" in st:
            a, b = map(int, re.search(r"(-?\d+)\\sin x([+-]\d+)\\cos x", st).groups())
            quadrant, tan = re.search(r"第(.)象限，正切值为 \$(.*?)\$", ans).groups()
            assert (
                quadrant
                == {
                    (True, True): "一",
                    (False, True): "二",
                    (False, False): "三",
                    (True, False): "四",
                }[a > 0, b > 0]
            )
            assert Fraction(tan) == Fraction(b, a)
            quadrants.add(quadrant)
            seen["amplitude"] += 1
        elif "值域" in st:
            ends = list(map(int, re.findall(r"-?\d+", ans)))
            assert "[" in ans and "]" in ans
            if "f(x)=" in st:
                a, b = ns[:2]
                amp = isqrt(a * a + b * b)
                assert amp**2 == a * a + b * b and ends == [-amp, amp]
                assert int(item["steps"][0]["expected_answer"]) == amp
                seen["full"] += 1
            elif r"\cos t" in st:
                a, b = ns[:2]
                assert ends == [-a - b, -b]
                seen["restricted"] += 1
            else:
                assert r"\sin(2x)" in st and ends == [23, 36]
                seen["restricted"] += 1
        elif r"0\le x" in st:
            _, end, scale, freq = ns
            assert end == 6 * freq and 2 * Fraction(ans) == scale
            seen["restricted"] += 1
        elif "任取" in st:
            assert ns[0] >= 2
            assert ans == rf"$({ns[0]}-\sqrt2)^2$"
            seen["square"] += 1
        elif "实数集" in st:
            if r"\sin x+" in st:
                assert int(ans) == ns[-1] + 2
            else:
                assert int(ans) == ns[0] - 2 * ns[1]
            seen["square"] += 1
        elif r"\varphi" in st or "函数" in st:
            a, b = ns[:2]
            move = ns[2] if "函数" in st else 0
            assert int(ans) > move and (int(ans) - move) ** 2 == a * a + b * b
            seen["amplitude"] += 1
        else:
            if "实轴" in st:
                assert int(ans) == min(ns[0], ns[2])
            elif "实数范围" in st:
                assert int(ans) == -ns[0] - ns[-1]
            else:
                assert 2 * int(ans) == ns[0] + 2 * ns[1]
            assert r"\pi" in item["steps"][-1]["action_zh"]
            seen["double"] += 1
    assert len(quadrants) == 4
    assert seen == {
        "boss": 41,
        "full": 40,
        "restricted": 63,
        "amplitude": 79,
        "square": 79,
        "double": 135,
    }


def test_senior_u04_checkpoint_extrema_require_attainment_on_the_given_interval():
    from math import isqrt

    pairs = {}
    for unseen in (False, True):
        for card in _checkpoints("h_math.m4.k6", unseen):
            assert card.correct_zh == card.correct_en
            st = card.stem_zh
            wrong = {m: z for z, e, m in card.distractors if z == e}
            m = re.search(r"(\d+)\\sin x[+-](\d+)\\cos x", st)
            if not m:
                assert r"\sin x+\cos x" in st and card.correct_zh == r"$\sqrt{2}$"
                continue
            a, b = map(int, m.groups())
            radius = isqrt(a * a + b * b)
            assert radius**2 == a * a + b * b
            v = _rational_option(card.correct_zh)
            if not unseen:
                assert r"[0,\pi/2]" in st and v == radius
                assert _rational_option(wrong["domain_boundary_omitted"]) == max(a, b) < radius
                assert r"(\sin x,\cos x)" in card.explanation_zh
                continue
            limited = r"[0,\pi/2]" in st
            assert limited == (r"[0,\pi/2]" in card.stem_en)
            assert v == 2 - (b if limited else radius)
            assert _rational_option(wrong["formula_misapplied"]) == v - 2
            assert _rational_option(wrong["sign_inversion"]) == v - 4
            if limited:
                assert _rational_option(wrong["hm_trig_aux_angle_err"]) == 2 - radius < v
                assert "x=0" in card.explanation_zh
            else:
                assert "(-3/5,4/5)" in card.explanation_zh
            pairs.setdefault((a, b), set()).add(v)
    assert len(pairs) >= 5 and all(len(v) == 2 for v in pairs.values())


def test_senior_u04_phase_orders_and_parity_signs():
    from collections import defaultdict
    from fractions import Fraction
    from math import cos, pi

    seen = Counter()
    phases = defaultdict(set)
    for item in _unit_questions(_H, 4, "t09.s1", "t09.s2", "t09.s3"):
        st = item["stem_zh"]
        ans = item["final_answer"]
        ns = list(map(int, re.findall(r"\d+", st)))
        _assert_no_length_cue(item)
        _assert_margin(_H, item)
        if ".boss08" in item["problem_id"]:
            height, n = ns[0], ns[3]
            a, b, _ = item["steps"]
            assert int(a["options"][a["expected_answer"]]) == height
            assert int(b["options"][b["expected_answer"]]) == n
            if "对称轴" in st:
                assert "正半轴" in st and Fraction(ans) == Fraction(1, n)
            else:
                assert int(ans) == n
            seen["boss"] += 1
        elif "先向左" in st:
            w, n = ns[1], ns[-1]
            assert ans == rf"$y=\sin({n}x+1/{w})$"
            seen["shift"] += 1
        elif "先横向" in st:
            n, w = ns[1], ns[-1]
            assert ans == rf"$y=\sin({n}x-{n}/{w})$"
            seen["shift"] += 1
        elif "个单位" in st:
            n, d = ns
            assert ans == rf"$\sin({n}x+{n * d})$"
            seen["shift"] += 1
        elif "最短" in st or "直接提取" in st:
            n = ns[0]
            if "向右" in st:
                assert ans == rf"$\pi/{2 * n}$"
            elif "向左" in st:
                assert Fraction(ans) == Fraction(1, n * ns[-1])
            else:
                assert Fraction(ans) == Fraction(ns[1], n)
            seen["distance"] += 1
        elif r"2\varphi/\pi" in st:
            k = int(ans)
            phi = k * pi / 2
            assert 0 <= k < 4 and (k % 2 == 1) == ("奇函数" in st)
            assert (cos(pi / 4 + phi) > 0) == (">0" in st)
            phases["sign"].add(k)
        elif r"4\varphi/\pi" in st:
            k = int(ans)
            p = int(re.search(r"x(?:=|\+)(\d*)\\pi/", st)[1] or "1")
            if "奇函数" in st:
                assert 0 <= k < 4 and (k + p) % 4 == 0
                phases["center"].add(k)
            else:
                assert 0 < k <= 8 and (k + p) % 8 == 2
                phases["peak"].add(k)
        else:
            seen["transfer"] += 1
            assert ans == (r"$\pi$" if "奇函数" in st else "0" if "偶函数" in st else r"$\pi/4$")
    assert phases == {"sign": set(range(4)), "center": set(range(4)), "peak": {1, 3, 5, 7}}
    assert seen == {"boss": 41, "shift": 79, "distance": 79, "transfer": 3}


def test_senior_u04_shift_checkpoints_require_signed_non_equivalent_phases():
    from fractions import Fraction

    for unseen in (False, True):
        directions = set()
        for card in _checkpoints("h_math.m4.k5", unseen):
            assert card.correct_zh == card.correct_en
            st = card.stem_zh
            vals = list(map(int, re.findall(r"\d+", st)))
            left = "向左" in st
            directions.add(left)
            assert left == ("left" in card.stem_en)
            result = _rational_option(card.correct_zh)
            if unseen:
                amplitude, w, d, last = vals
                assert last == d == 2 * w
                assert result == (-amplitude if left else amplitude)
                assert r"\pi/2" in card.explanation_zh
            else:
                w, d = vals[:2]
                assert r"-1<c\le 1" in st and result == Fraction(w if left else -w, d)
                shifts = [result, *(_rational_option(z) for z, _, _ in card.distractors)]
                assert all(-1 < c <= 1 for c in shifts) and len({c % 2 for c in shifts}) == 4
        assert directions == {True, False}
        for card in _checkpoints("h_math.u04.t09.s2", unseen):
            st = card.stem_zh
            assert "|s|" in st and "smallest" in card.stem_en
            assert card.correct_zh == card.correct_en and "整数倍" in card.explanation_zh
            vals = list(map(int, re.findall(r"\d+", st)))
            w = vals[0]
            target = Fraction(1, 2 * w) if unseen else Fraction(-1, w * vals[1])
            assert _rational_option(card.correct_zh) == target
            assert abs(target) < Fraction(1, w)
            phases = [w * target, *(_rational_option(z) * w for z, _, _ in card.distractors)]
            assert len({phase % 2 for phase in phases}) == 4


@pytest.mark.parametrize(
    ("amp", "omega", "phi", "mode"),
    [
        (0.5, 4, 3.14, "shift_first"),
        (3, 0.5, -3.14, "scale_first"),
        (1, 1, 0, "shift_first"),
        (2.35, 1.25, -1.575, "scale_first"),
        (5, 0.2, 6, "shift_first"),
    ],
)
def test_senior_u04_sine_lab_phase_origin_and_bound_reset(amp, omega, phi, mode):
    tid = "hmath_trig_wave_v1"
    params = {"A": amp, "omega": omega, "phi": phi, "path": mode}
    for lang in ("zh", "en"):
        markup = render_visualizer_template(tid, params=params, lang=lang)
        assert re.findall(r'data-val="(\w+)" aria-pressed="true"', markup) == [mode]
        for key, raw, lo, hi, scale in (
            ("a", amp, 0.5, 3, 100),
            ("w", omega, 0.5, 4, 10),
            ("p", phi, -3.14, 3.14, 100),
        ):
            attrs = _kit_attrs(markup, f"tw-{key}")
            assert (float(attrs["min"]), float(attrs["max"]), float(attrs["step"])) == (
                lo,
                hi,
                1 / scale,
            )
            expected = round(scale * max(lo, min(hi, raw))) / scale
            assert float(attrs["value"]) == expected
            assert float(re.search(rf'id="tw-{key}v">([^<]+)', markup)[1]) == expected
        assert "control.value=control.defaultValue" in markup and "choice=start" in markup
        assert "first?Math.sin(x+p):Math.sin(w*x)" in markup
        assert "A*Math.sin(w*x+p)" in markup
        assert "h=-p/w" in markup and "A*Math.sin(p)" in markup
        assert all("class=" in t or "fill=" in t for t in re.findall(r"<text\b[^>]*>", markup))
        if lang == "en":
            view = _check_kit_copy(_H, tid, markup)
            assert view["terms"]["left"] != view["terms"]["right"]
            assert "−φ/ω" in view["texts"][".ve-cap li"][1]


def test_senior_u04_sine_lab_bindings_preserve_rate_phase_and_order():
    tid = "hmath_trig_wave_v1"
    modes = set()
    for kc in _load(_ATLAS / "subjects" / _H / "units" / "u04.json")["sub_kcs"]:
        binding = kc["visualizer_binding"]
        if binding.get("template_id") != tid:
            continue
        params = binding["default_params"]
        markup = render_visualizer_template(tid, params=params)
        mode = params.get("path", "shift_first")
        modes.add(mode)
        assert re.findall(r'data-val="(\w+)" aria-pressed="true"', markup) == [mode]
        for k, name in (("a", "A"), ("w", "omega"), ("p", "phi")):
            if name in params:
                assert float(_kit_attrs(markup, f"tw-{k}")["value"]) == params[name]
    assert modes == {"shift_first", "scale_first"}


def test_senior_u04_frequency_intervals_and_first_positive_peak():
    from fractions import Fraction
    from math import ceil

    seen = Counter()
    signs = set()
    for item in _unit_questions(_H, 4, "t10.s1", "t10.s2", "t10.s3", "t10.s4"):
        if ".boss09" in item["problem_id"]:
            continue
        st = item["stem_zh"]
        ans = item["final_answer"]
        ns = list(map(int, re.findall(r"\d+", st)))
        _assert_no_length_cue(item)
        _assert_margin(_H, item)
        if "恰有" in st:
            n = int(re.search(r"\$(\d+)\$ 个零点", st)[1])
            closed = r"\pi]" in st
            assert ans == (f"$[{n},{n + 1})$" if closed else f"$({n},{n + 1}]$")
            for w in [n, Fraction(2 * n + 1, 2), n + 1]:
                count = int(w) if closed else ceil(w) - 1
                assert (count == n) == (n <= w < n + 1 if closed else n < w <= n + 1)
            seen["bounds"] += 1
        elif "开区间" in st:
            assert int(ans) == ns[-1] - 1
            seen["zero"] += 1
        elif "波峰之后" in st:
            a, b = ns[-2:]
            assert Fraction(ans) * (b - a) == 1
            seen["frequency"] += 1
        elif "附近" in st:
            rising = "递增" in st
            signs.add(rising)
            assert 2 * ns[-1] * Fraction(ans) == (1 if rising else 3)
            seen["first"] += 1
        elif "波峰" in st:
            assert int(ans) == ns[1] - ns[0]
            seen["period"] += 1
        elif "振幅" in st:
            assert 2 * Fraction(ans) == sum(ns)
            seen["amplitude"] += 1
        elif "递增" in st or "递减" in st:
            stop = Fraction(int(ans), ns[-1])
            if r"-\pi/6" in st:
                stop -= Fraction(1, 6)
                seen["translated"] += 1
            assert stop == (Fraction(1, 2) if "递增" in st else 1)
            assert "严格" in item["steps"][-1]["action_zh"]
            seen["extreme"] += 1
        elif "最小正周期是" in st:
            assert Fraction(ans) * ns[1] == 2
            seen["scaled"] += 1
        elif "对称轴" in st:
            assert 2 * ns[0] * Fraction(ans) == 1
            seen["axis"] += 1
        elif "偶函数" in st:
            assert int(ans) == ns[1] and ns[3] == ns[4]
            assert r"|\omega|" in item["steps"][-1]["action_zh"]
            seen["cos"] += 1
        else:
            assert "零点间距" in st and 2 * ns[2] == ns[-1]
            assert int(ans) == (-ns[0] if r"f(3\pi" in st else ns[0])
            seen["sin"] += 1
    assert signs == {True, False}
    assert seen == {
        "bounds": 48,
        "zero": 31,
        "frequency": 30,
        "first": 30,
        "period": 17,
        "amplitude": 32,
        "translated": 30,
        "extreme": 78,
        "scaled": 1,
        "axis": 1,
        "cos": 31,
        "sin": 17,
    }


def test_pep_a_senior_keeps_statistical_decisions_after_contingency_tables():
    from deeptutor.learning.atlas import load_edition_view

    volumes = load_edition_view(_H, "pep_a_2019")["volumes"]
    assert [len(v["chapters"]) for v in volumes] == [5, 5, 3, 2, 3]
    positions = _edition_positions(_H, "pep_a_2019")
    for tail, loc in {
        "u01.t05.s1": ("compulsory_1", "ch01"),
        "u01.t07.s1": ("compulsory_1", "ch02"),
        "u02.t10.s1": ("compulsory_1", "ch03"),
        "u03.t09.s2": ("compulsory_1", "ch04"),
        "u04.t07.s2": ("compulsory_1", "ch05"),
        "u05.t07.s1": ("compulsory_2", "ch06"),
        "u06.t02.s2": ("compulsory_2", "ch07"),
        "u07.t07.s2": ("compulsory_2", "ch08"),
        "u08.t05.s1": ("compulsory_2", "ch09"),
        "u08.t06.s1": ("compulsory_2", "ch10"),
        "u09.t02.s1": ("selective_1", "ch01"),
        "u10.t03.s1": ("selective_1", "ch02"),
        "u11.t03.s1": ("selective_1", "ch03"),
        "u12.t05.s1": ("selective_2", "ch04"),
        "u13.t01.s1": ("selective_2", "ch05"),
        "u14.t04.s1": ("selective_3", "ch06"),
        "u14.t14.s2": ("selective_3", "ch07"),
        "u14.t14.s3": ("selective_3", "ch08"),
    }.items():
        assert positions[f"h_math.{tail}"][:2] == loc, tail
    assert "幂函数" in positions["h_math.u02.t10.s1"][2]
    assert "计费" in positions["h_math.u02.t10.s3"][2]
    assert not _later_prerequisites(_H, positions)
    _check_prerequisite_labels(_H, positions)


def test_senior_u04_triangle_and_wheel_models_keep_their_constraints():
    from fractions import Fraction
    from math import cos, isclose, pi

    seen = Counter()
    signs = set()
    tide_hours = set()
    heights = set()
    for item in _unit_questions(_H, 4, "t10.s1", "t11.s1", "t11.s2", "t11.s3"):
        st = item["stem_zh"]
        ns = list(map(int, re.findall(r"\d+", st)))
        answer = Fraction(item["final_answer"])
        _assert_no_length_cue(item)
        _assert_margin(_H, item)
        if ".boss09" in item["problem_id"]:
            lo, hi, hour, t = ns
            a, b, c = item["steps"]
            radius = Fraction(hi - lo, 2)
            assert radius > 0 and Fraction(a["options"][a["expected_answer"]]) == radius
            assert int(b["options"][b["expected_answer"]]) == hour * 2
            assert isclose(
                float(answer),
                float(lo + radius) - float(radius) * cos(pi * t / hour),
                abs_tol=1e-10,
            )
            assert lo <= answer <= hi
            heights.add((answer - lo) / radius)
            if "transfer" not in item["problem_id"]:
                assert radius != hour
            seen["wheel"] += 1
        elif item["sub_kc_id"].endswith("t10.s1"):
            continue
        elif r"\tan" in st:
            n = int(re.search(r"=(-?\d+)", st)[1])
            signs.add(n < 0)
            c = Fraction(1 - n * n, 1 + n * n)
            v = Fraction(2 * n, 1 + n * n)
            num, den = (
                (v, 1 + c)
                if r"1+\cos" in st
                else (1 - c, v)
                if r"\dfrac{1-\cos" in st
                else (v, 1 - c)
            )
            assert den != 0 and answer * den == num
            assert "分母" in item["steps"][-1]["action_zh"]
            seen["division"] += 1
        elif "三角形" in st:
            if "直径" in st:
                assert "不与两端点重合" in st and answer * 4 == ns[0] ** 2
            elif "限定" in st:
                assert r"\le30" in st and 4 * answer == ns[0] * ns[1]
            else:
                assert r"0<\theta<180" in st and 2 * answer == ns[0] * ns[1]
            seen["triangle"] += 1
        elif "潮位" in st:
            mid, amp, base, t = ns
            assert "分米" in st
            assert isclose(float(answer), mid + amp * cos(pi * t / base), abs_tol=1e-10)
            tide_hours.add(t)
            seen["tide"] += 1
        elif "首次" in st:
            lo, hi, period, goal = ns
            assert hi + lo == 2 * goal and answer * 4 == period
            seen["quarter"] += 1
        else:
            assert 2 * answer == sum(ns)
            seen["mid"] += 1
    assert signs == {True, False} and len(heights) == 5 and len(tide_hours) == 6
    assert seen == {
        "wheel": 41,
        "triangle": 79,
        "division": 79,
        "tide": 31,
        "quarter": 30,
        "mid": 18,
    }


def test_junior_u05_systems_preserve_both_equations_and_all_scaled_constants():
    from fractions import Fraction

    multipliers = set()
    for item in _unit_questions(_J, 5, "t01.s1", "t01.s2", "t01.s3", "t02.s1", "t02.s2", "t02.s3"):
        _assert_no_length_cue(item)
        _assert_margin(_J, item)
        st = item["stem_zh"]
        k = item["sub_kc_id"][-6:]
        result = item["final_answer"]
        if ".boss" in item["problem_id"]:
            a, b, c = item["steps"]
            first = int(a["options"][a["expected_answer"]])
            second = int(b["options"][b["expected_answer"]])
            work = c["action_zh"]
            if ".boss04" in item["problem_id"]:
                s, d = map(int, re.findall(r"=(\d+)", st)[:2])
                assert d == first > 0 and 2 * second + d == s
                if "只保留" in st:
                    assert int(result) == s - 1 and "交换" in work
                    assert "前两步" in a["why_zh"]
                else:
                    assert int(result) == s * d and r"(y-x)(y+x)" in work
            else:
                p, q = map(int, re.findall(r"=(\d+)", st))
                assert first == 6 and 5 * second == 3 * p - 2 * q
                assert int(result) == ((p + q) // 5 if "求 $x+y$" in st else p - q)
                assert "同一顺序" in c["why_zh"] or "相加" in c["why_zh"]
            continue
        if k == "t01.s1":
            if "改写" in st:
                assert result == "$y=2x-3$"
            else:
                a, c = map(int, re.search(r"(\d+)x\+y=(\d+)", st).groups())
                assert -a + int(result) == c
                _assert_all_diagnoses(
                    item,
                    {
                        str(c - a): "jm_transposition_no_flip",
                        str(a - c): "sign_inversion",
                        str(c): "formula_misapplied",
                    },
                )
        elif k == "t01.s2":
            x = int(result)
            if "y=x+" in st:
                n, rhs = map(int, re.findall(r"(?:x\+|y=)(\d+)", st))
                y = x + n
                assert 2 * x + y == rhs
                assert (
                    item["steps"][1]["distractor_misconceptions"][str(y)]
                    == "domain_boundary_omitted"
                )
            else:
                assert x == 2 * (7 - x) - 2
        elif k == "t01.s3":
            if "有序数对" in st:
                total = int(st.split("x+y=")[1].split("$")[0])
                assert int(result) == sum(1 for v in range(total + 1) if v > 0 and total - v > 0)
                assert "不包含零" in item["steps"][1]["why_zh"]
            else:
                assert 2 * int(result) + 2 * 3 == 10
        elif k == "t02.s1":
            if "最小公倍数" in st:
                assert int(result) == math.lcm(4, 6)
            else:
                a, c, target = map(int, re.search(r"(\d+)x\+2y=(\d+).*?为 \$(-?\d+)", st).groups())
                factor = target // a
                assert target == a * factor != 0 and c * factor == int(result)
                multipliers.add(factor)
                _assert_all_diagnoses(
                    item,
                    {
                        str(c): "jm_eq_clear_denom_omit_int",
                        str(c + factor): "formula_misapplied",
                        str(-c * factor): "sign_inversion",
                    },
                )
        elif k == "t02.s2":
            if "cases" in st:
                a, b, c, d, e, f = map(int, re.findall(r"\d+", st))
                assert a * e + b * d > 0
                assert Fraction(result) == Fraction(c * e + b * f, a * e + b * d)
                _assert_all_diagnoses(
                    item,
                    {
                        str(Fraction(c * e - b * f, a * e + b * d)): "jm_linear_sys_elim_err",
                        str(Fraction(c * e, a * e + b * d)): "jm_eq_clear_denom_omit_int",
                        str(-Fraction(result)): "sign_inversion",
                    },
                )
            else:
                assert (3 + 1) * int(result) == 13 - 1
        elif "不单独" in st:
            a, b, p, c, d, q = map(int, re.findall(r"\d+", st))
            assert a + c == b + d > 0 and (a + c) * int(result) == p + q
            assert str(p + q) in item["steps"][1]["options"].values()
        else:
            assert 3 * int(result) == 12 - 3
    assert min(multipliers) < 0 < max(multipliers) and len(multipliers) >= 6


def test_junior_u05_elimination_checkpoints_verify_both_equations_in_both_languages():
    for key in ("j_math.m3.k3", "j_math.u05.t02.s2"):
        substitution = key.endswith("k3")
        for unseen in (False, True):
            for card in _checkpoints(key, unseen):
                assert card.correct_zh == card.correct_en
                assert all(z == e for z, e, _ in card.distractors)
                codes = {m for z, e, m in card.distractors}
                assert len(codes) == 3 and "jm_ineq_neg_no_flip" not in codes
                p, q = map(int, re.findall(r"=(-?\d+)", card.stem_zh))
                if unseen:
                    answer = int(card.correct_zh.strip("$"))
                    if substitution:
                        assert 3 * answer == p + q
                    else:
                        x, y = map(int, re.search(r"=\((-?\d+),(-?\d+)\)", card.stem_zh).groups())
                        assert x * y != 0 and "不为零" in card.explanation_zh
                        assert (p - y) % x == (x - q) % y == 0
                        assert (p - y) // x + (x - q) // y == answer
                    continue
                for index, option in enumerate(
                    (card.correct_zh, *(z for z, e, m in card.distractors))
                ):
                    x, y = map(int, re.fullmatch(r"\$\((-?\d+),(-?\d+)\)\$", option).groups())
                    if substitution:
                        assert x + y == p
                        valid = 2 * x - y == q
                    else:
                        valid = 2 * x + 3 * y == p and 3 * x - 2 * y == q
                    assert valid == (index == 0)


def test_senior_u05_vector_bases_orientation_and_closed_segment_endpoints():
    from fractions import Fraction

    endpoints = set()
    directions = set()
    for item in _unit_questions(_H, 5, "t01.s1", "t01.s2", "t01.s3", "t03.s1", "t03.s2", "t03.s3"):
        pid = item["problem_id"]
        if ".boss" in pid and ".boss03" not in pid:
            continue
        _assert_no_length_cue(item)
        _assert_margin(_H, item)
        st = item["stem_zh"]
        result = item["final_answer"]
        nums = [int(n) for n in re.findall(r"-?\d+", st)]
        work = item["steps"][-1]["action_zh"]
        k = item["sub_kc_id"][-6:]
        if ".boss03" in pid:
            a, b, c = item["steps"]
            x, _, _, y = nums
            assert int(a["options"][a["expected_answer"]]) == x * y > 0
            assert 2 * Fraction(b["options"][b["expected_answer"]]) == x
            if "交" in st:
                assert Fraction(result) / y + Fraction(1, 3) == 1 and "内部" in work
            else:
                assert int(result) * 9 == x * x + y * y and r"\frac23" in work
        elif k == "t01.s1":
            if "单位向量" in st:
                a, b = nums
                u, v = map(int, result.strip("$()").split(","))
                assert u * u + v * v == 1 and a * u + b * v > 0 and a * v == b * u
                directions.add((u, v))
            else:
                a, b, c, d = nums
                assert a * c + b * d == 0 and a * d != b * c
                assert result == "垂直且不共线" and "不能" in work
        elif k == "t01.s2":
            x, y = map(int, result.strip("$()").split(","))
            if "位移" in st:
                a, b, c, d = nums
                assert (x, y) == (a - c, b - d)
            else:
                a, b, c, d, e, f = nums
                assert (x, y) == ((a - c, b - d) if "CA" in st else (e - a, f - b))
        elif k == "t01.s3":
            t = int(result)
            if "三点" in st:
                _, _, a, b, c = nums
                assert a != 0 and a * t == b * c
            elif r"\vec a=" in st:
                a, b, c = nums
                assert b != 0 and t * b == a * c and t < 0
            else:
                n, m, q = nums
                assert q * t == n * m
        elif k == "t03.s1":
            if "哪一个" in st:
                a, b = nums
                for letter, choice in item["steps"][-1]["options"].items():
                    c, d = map(int, choice.strip("$()").split(","))
                    assert (a * d != b * c) == (letter == item["steps"][-1]["expected_answer"])
            elif "系数对" in st:
                assert result == f"$({nums[1]},{nums[0]})$" and "不共线" in work
            else:
                assert int(result) == 2 * nums[2]
        elif k == "t03.s2":
            if "之和" in st:
                assert 3 * Fraction(result) == sum(nums)
            else:
                x, y = map(Fraction, result.strip("$()").split(","))
                assert x * len(nums) == 2 * sum(nums[::2])
                assert y * len(nums) == 2 * sum(nums[1::2])
        else:
            t = Fraction(result)
            assert "不共线" in st
            if "含两个端点" in st:
                assert t == int("OA" not in st)
                endpoints.add(t)
            elif "线段" in st:
                assert 0 < t < 1 and t + Fraction(*nums) == 1
            else:
                assert t < 0 and t + nums[0] == 1 and "延长线" in work
    assert endpoints == {0, 1} and len(directions) == 4


def test_senior_u05_collinearity_checkpoints_compare_signed_coefficients():
    signs = set()
    for key in ("h_math.m5.k1", "h_math.m5.k2"):
        for unseen in (False, True):
            for card in _checkpoints(key, unseen):
                assert card.correct_zh == card.correct_en
                assert all(z == e for z, e, _ in card.distractors)
                codes = {m for z, e, m in card.distractors}
                assert len(codes) == 3 and "sign_inversion" in codes
                st = card.stem_zh
                if key.endswith("k1"):
                    assert r"\ne0" in card.explanation_zh
                    answer = int(card.correct_zh.strip("$"))
                    if unseen:
                        c = int(re.search(r"C\((-?\d+),t\)", st)[1])
                        assert 2 * (answer - 2) == 3 * (c - 1)
                        signs.add(c > 1)
                    else:
                        x, y, b = map(int, re.findall(r"-?\d+", st))
                        assert y != 0 and x * b == answer * y
                        assert {int(z.strip("$")): m for z, e, m in card.distractors}[
                            -answer
                        ] == "sign_inversion"
                else:
                    assert "唯一" in card.explanation_zh and "unique" in card.explanation_en
                    for j, opt in enumerate(
                        (card.correct_zh, *(z for z, e, m in card.distractors))
                    ):
                        a, b = map(int, opt.strip("$()").split(","))
                        if unseen:
                            total = int(re.search(r"\((\d+),1\)=a", st)[1])
                            valid = a + b == total and a - b == 1
                        else:
                            x, y = map(int, re.findall(r"[=+](\d+)\\vec", st))
                            valid = a - 1 == x and b == y
                        assert valid == (j == 0)
    assert signs == {True, False}


def test_junior_u05_three_equations_avoid_revealed_totals_and_check_elimination():
    from fractions import Fraction

    eliminated = set()
    denominators = set()
    for item in _unit_questions(_J, 5, "t03.s1", "t03.s2", "t03.s3"):
        _assert_no_length_cue(item)
        _assert_margin(_J, item)
        st = item["stem_zh"]
        result = item["final_answer"]
        vals = [int(n) for n in re.findall(r"=(\d+)", st)]
        if ".boss08" in item["problem_id"]:
            p, q, h = vals
            a, b, _ = item["steps"]
            total = int(b["options"][b["expected_answer"]])
            assert total * 2 == p + q + h
            x, y, z = total - q, total - h, total - p
            assert min(x, y, z) > 0 and y - x == int(a["options"][a["expected_answer"]])
            if "八折" in st:
                assert 5 * Fraction(result) == 5 * (x + y) + 4 * z
            else:
                assert int(result) == 2 * x + z and int(result) not in vals
                _assert_all_diagnoses(
                    item,
                    {
                        str(h): "domain_boundary_omitted",
                        str(total): "jm_linear_sys_elim_err",
                        str(2 * h): "formula_misapplied",
                    },
                )
        elif "分别" in st and "减" in st:
            eqs = re.findall(r"([2xyz+\-]+)=\d+", st)
            assert len(eqs) == 3

            def coefficient(eq, v):
                term = re.search(r"([+-]?)(2?)" + v, eq)
                return (-1 if term[1] == "-" else 1) * int(term[2] or 1)

            shared = [v for v in "xyz" if len({coefficient(eq, v) for eq in eqs}) == 1]
            assert shared == [result.strip("$")]
            eliminated.update(shared)
        elif "求 $x+y+z$" in st:
            assert int(result) not in vals and 2 * int(result) == sum(vals)
            assert all(int(result) > v for v in vals)
            _assert_all_diagnoses(
                item,
                {
                    str(sum(vals)): "formula_misapplied",
                    str(vals[-1]): "domain_boundary_omitted",
                    str(Fraction(sum(vals), 3)): "jm_linear_sys_elim_err",
                },
            )
        elif "求 $y$" in st:
            y = int(result)
            assert y + 2 * (5 - y) == 8
        elif "求 $x-z$" in st:
            assert int(result) == vals[0] - vals[1]
        elif "x+y+z=" in st:
            assert int(result) == vals[1] + vals[2] - vals[0]
        else:
            p, q, h = vals
            z = Fraction(result)
            denominators.add(z.denominator)
            assert q - z + h - z == p and z not in vals
            _assert_all_diagnoses(
                item,
                {
                    str(2 * z): "formula_misapplied",
                    str(-z): "sign_inversion",
                    str(z + p): "jm_linear_sys_elim_err",
                },
            )
    assert eliminated == set("xyz") and denominators == {1, 2}


def test_senior_u05_projections_and_strict_angle_boundaries():
    from fractions import Fraction

    counted = 0
    for item in _unit_questions(_H, 5, "t01.s3", "t02.s1", "t02.s3", "t04.s1", "t04.s3"):
        k = item["sub_kc_id"][-6:]
        pid = item["problem_id"]
        if k == "t01.s3" and ".boss01" not in pid:
            continue
        st = item["stem_zh"]
        result = item["final_answer"]
        nums = list(map(int, re.findall(r"-?\d+", st)))
        work = item["steps"][-1]["action_zh"]
        _assert_no_length_cue(item)
        _assert_margin(_H, item)
        if ".boss01" in pid:
            a, b, _ = item["steps"]
            x, y, u, p, q = nums
            assert x == y == u and 1 < y < q and p == -q
            assert int(a["options"][a["expected_answer"]]) == y
            positive = [m for m in range(p, q + 1) if x * u + y * m > 0]
            acute = [m for m in positive if x * m != u * y]
            assert -y not in positive and 0 in acute
            assert int(b["options"][b["expected_answer"]]) == len(positive)
            assert int(result) == (sum(acute) if "的和" in st else len(acute))
            assert "垂直" in work and "零度" in work
            counted += 1
        elif ".boss02" in pid:
            a, b, _ = item["steps"]
            x, y, d, e = nums[:4]
            product = x * d + y * e
            factor = Fraction(product, d * d + e * e)
            assert int(a["options"][a["expected_answer"]]) == product
            assert Fraction(b["options"][b["expected_answer"]]) == factor
            projection = (factor * d) ** 2 + (factor * e) ** 2
            residual = (x - factor * d) ** 2 + (y - factor * e) ** 2
            assert projection + residual == x * x + y * y
            assert Fraction(result) == (residual if "-" in st else projection)
        elif k == "t02.s1":
            a, b = nums[:2]
            if "有序数对" in st:
                _, _, c, d, e, f = nums
                assert a * (c - e) + b * (d - f) == 0 and d != f
                assert result == f"$(0,{abs(d - f)})$"
                assert (
                    "hm_vec_dot_cancel_law"
                    in item["steps"][-1]["distractor_misconceptions"].values()
                )
            elif "投影" in st:
                assert result == f"$({a},0)$"
            else:
                assert result == f"$(0,{b})$" and "消去律" in work
        elif k == "t02.s3":
            if "垂直" in st:
                y, d, e = nums
                assert d * int(result) + y * e == 0 and "非零" in work
            else:
                x, y, d, e = nums
                assert Fraction(result) == Fraction((x * d + y * e) * d, d * d + e * e)
                assert "非零" in work
        elif k == "t04.s1":
            if "垂直" in st:
                x, y = nums
                for option in item["steps"][-1]["options"].values():
                    u, v = map(int, option.strip("$()").split(","))
                    assert u * u + v * v > 0 and (x * u + y * v == 0) == (option == result)
            else:
                a, b, c, d = nums
                assert result == (str(d - b) if "第二坐标" in st else f"$({c - a},{d - b})$")
        else:
            x, y, p = nums[:3]
            excluded = -nums[3] if len(nums) == 4 else 0
            assert x == 1 and y == 0 and p != 0
            assert result.replace(" ", "") == rf"$t\ne{excluded}$"
            assert ("锐角" in st) == (p > 0)
            assert ("同向" if p > 0 else "反向") in work
            assert "非零" in work and "排除" in work
    assert counted == 41


def test_senior_u05_dot_checkpoints_distinguish_perpendicular_and_parallel():
    from fractions import Fraction

    for unseen in (False, True):
        for card in _checkpoints("h_math.m5.k3", unseen):
            assert card.correct_en == card.correct_zh
            answer = int(card.correct_zh.strip("$"))
            errors = {k: _rational_option(z) for z, e, k in card.distractors if z == e}
            if unseen:
                n = int(re.search(r"\(2,-(\d+)\)", card.stem_zh)[1])
                assert 2 * answer == 4 * n and "nonzero" in card.explanation_en
                assert errors["sign_inversion"] == -answer
                assert errors["formula_misapplied"] == 4 * n
                assert errors["hm_vec_collinear_coord_err"] == Fraction(-8, n)
            else:
                n = int(re.search(r"\$(\d+)\$", card.stem_zh)[1])
                assert 2 * answer == -n * n
                assert errors == {
                    "hm_vector_angle_origin": -answer,
                    "hm_vec_collinear_coord_err": -n * n,
                    "formula_misapplied": -n // 2,
                }
                assert r"120^\circ" in card.explanation_en and "反向" in card.explanation_zh


def test_junior_u05_transport_unit_prices_and_whole_groups():
    times = set()
    for item in _unit_questions(_J, 5, "t04.s1", "t04.s2", "t04.s3"):
        _assert_no_length_cue(item)
        _assert_margin(_J, item)
        st = item["stem_zh"]
        n = int(item["final_answer"])
        vals = [int(x) for x in re.findall(r"\d+", st)]
        if ".boss01" in item["problem_id"]:
            a, b, _ = item["steps"]
            total, load = vals[:2]
            assert int(a["options"][a["expected_answer"]]) == total * 2
            large = int(b["options"][b["expected_answer"]])
            small = total - large
            assert 2 * small + 5 * large == load and min(small, large) >= 0
            if "尽可能" in st:
                assert small % 2 == 1 and n == small // 2
            else:
                assert n == 80 * small + 150 * large
        elif "同笼" in st:
            heads, feet = vals
            assert 0 <= n <= heads and 2 * (heads - n) + 4 * n == feet
        elif "甲件" in st:
            a, b = vals
            assert a % 2 == 1 and b % 3 and n == min(a // 2, b // 3)
        elif "货运" in st:
            p, q = vals
            assert q > n > 0 and 2 * (q - n) + n == p
            _assert_all_diagnoses(
                item,
                {
                    str(p - q): "jm_word_rate_work_unit",
                    str(q): "domain_boundary_omitted",
                    str(-n): "sign_inversion",
                },
            )
        elif "长方形" in st:
            length, total, diff = vals
            assert 2 * n == length * (total - diff) > 0
        elif "上坡" in st:
            slow, fast, up, down = vals
            assert "返程用时－去程" in st
            assert n * slow * fast == (down - up) * (fast - slow)
            times.add(n > 0)
            assert ("返程较快" if n < 0 else "返程较慢") in item["steps"][-1]["action_zh"]
        else:
            price, paid = vals
            assert 8 * (price - n) + 9 * n == 10 * paid and 0 < n < price
    assert times == {False, True}


def test_senior_u05_norm_expansions_and_attainable_vector_extrema():
    from fractions import Fraction

    signs = set()
    for item in _unit_questions(
        _H, 5, "t01.s2", "t02.s2", "t04.s2", "t05.s1", "t05.s2", "t05.s3", "t05.s4"
    ):
        k = item["sub_kc_id"][-6:]
        if k == "t01.s2" and ".boss04" not in item["problem_id"]:
            continue
        _assert_no_length_cue(item)
        _assert_margin(_H, item)
        st = item["stem_zh"]
        work = item["steps"][-1]["action_zh"]
        result = item["final_answer"]
        nums = list(map(int, re.findall(r"-?\d+", st)))
        a, b = nums[:2]
        if k == "t01.s2":
            first, second, _ = item["steps"]
            assert 2 * Fraction(first["options"][first["expected_answer"]]) == a * b
            ac = a * a + b * b + a * b
            bd = a * a + b * b - a * b
            assert int(second["options"][second["expected_answer"]]) == ac
            assert int(result) == (ac + bd if "+" in st else ac - bd)
        elif k == "t02.s2":
            theta = nums[2]
            if "BAC" in st:
                assert theta == 120 and 2 * Fraction(result) == a * b and r"60^\circ" in work
            else:
                assert int(result) == a * a + b * b + a * b
                assert (theta == 120) == ("-" in st)
        elif k == "t04.s2":
            c, d = nums[2:4]
            u, v = a + c, b + d
            assert int(result) == (a * u + b * v if "cdot" in st else u * u + v * v)
        elif k == "t05.s1":
            c, d = nums[2:]
            assert int(result) == a * c + b * d and "恒力" in st
            signs.add(int(result) > 0)
            assert ("反向" if int(result) < 0 else "同向") in work
        elif k == "t05.s2":
            if "移动" in st:
                h = nums[-1]
                assert int(result) == h * h - a * a and "x=0" in work and "直线" in work
            elif "直径" in st:
                assert 4 * int(result) == 4 * b * b - a * a and "中点" in work
            else:
                assert 4 * Fraction(result) == a * a - b * b
        elif k == "t05.s3":
            assert "等号成立" in work and b > a > 0
            if "最大" in st:
                assert int(result) == a + b and f"P(-{a},0)" in work
            else:
                assert int(result) == b - a and "反向" in work
        else:
            x, y = nums[2], nums[5]
            assert x * y > 0 and "G(" not in st
            if "横坐标" in st:
                assert Fraction(result) == Fraction(x, 2)
            else:
                m, n = nums[-2:]
                assert (m * m + n * n == (m - x) ** 2 + n * n == m * m + (n - y) ** 2) == (
                    result == "外心"
                )
                assert (3 * m == x and 3 * n == y) == (result == "重心")
    assert signs == {False, True}


def test_senior_u05_norm_checkpoints_keep_lengths_and_squares_distinct():
    branches = set()
    for unseen in (False, True):
        for card in _checkpoints("h_math.u05.t02.s2", unseen):
            assert card.correct_en == card.correct_zh and all(
                z == e for z, e, _ in card.distractors
            )
            if "等边三角形" in card.stem_zh:
                side = int(re.search(r"\$(\d+)\$", card.stem_zh)[1])
                assert not unseen and 2 * int(card.correct_zh.strip("$")) == -(side**2)
                errors = {code: int(z.strip("$")) for z, _, code in card.distractors}
                assert errors == {
                    "hm_vector_angle_origin": side**2 // 2,
                    "hm_vec_collinear_coord_err": -(side**2),
                    "formula_misapplied": 0,
                }
                branches.add("triangle")
                continue
            branches.add("norm" if unseen else "square")
            for stem in (card.stem_zh, card.stem_en):
                assert (r"|\vec u+\vec v|" if unseen else r"|\vec u-\vec v|^2") in stem
            a, b = map(int, re.findall(r"=\s*(\d+)", card.stem_zh))
            q = a * a + b * b
            p = a * b

            def square(text, unseen=unseen):
                value = text.strip("$")
                root = re.fullmatch(r"\\sqrt\{(\d+)\}", value)
                if root:
                    assert unseen
                    return int(root[1])
                return int(value) ** 2 if unseen else int(value)

            assert square(card.correct_zh) == (q + p if unseen else q - p)
            errors = {k: square(z) for z, e, k in card.distractors}
            assert errors["sign_inversion"] == (q - p if unseen else q + p)
            assert errors["hm_vec_collinear_coord_err"] == (
                (a + b) ** 2 if unseen else (a - b) ** 2
            )
            assert errors["formula_misapplied"] == q
            if unseen:
                assert "非负" in card.explanation_zh and "nonnegative" in card.explanation_en
    assert branches == {"triangle", "norm", "square"}


def test_junior_u05_negative_divisors_preserve_fractional_real_endpoints():
    from fractions import Fraction

    fractional = set()
    checked = []
    for unseen in (False, True):
        for card in _checkpoints("j_math.u05.t05.s2", unseen):
            st = card.stem_zh.replace(" ", "")
            k, rhs = map(int, re.search(r"-(\d+)x(?:>|\\ge)(-?\d+)", st).groups())
            exact = Fraction((3 if unseen else 0) - rhs, k)
            relation = r"\le" if unseen else "<"
            for answer in (card.correct_zh, card.correct_en):
                text = answer.replace(" ", "").strip("$")
                assert text.startswith("x" + relation)
                endpoint = _rational_option(text.removeprefix("x" + relation))
                assert endpoint == exact, (st, answer, exact)
                if exact.denominator != 1:
                    fractional.add(exact)
                    probe = (exact + math.floor(exact)) / 2
                    assert -k * probe > rhs and probe < endpoint
            checked.append((st, unseen, card))
    assert {Fraction(8, 3), Fraction(-3, 2)} <= fractional
    for st, unseen, card in checked:
        errors = {code: z.replace(" ", "") for z, e, code in card.distractors if z == e}
        assert "jm_ineq_neg_no_flip" in errors
        assert ("<" if unseen else r"\le") in errors["jm_ineq_endpt_open_closed"]
        assert "实数" in st and "real numbers" in card.stem_en


def test_junior_u05_inequality_signs_endpoints_and_integer_neighbors():
    combinations = set()
    relations = set()
    for item in _unit_questions(_J, 5, "t05.s1", "t05.s2", "t05.s3", "t06.s1", "t06.s2", "t06.s3"):
        _assert_no_length_cue(item)
        _assert_margin(_J, item)
        st = item["stem_zh"]
        result = item["final_answer"]
        vals = list(map(int, re.findall(r"\d+", st)))
        k = item["sub_kc_id"][-6:]
        action = item["steps"][-1]["action_zh"]
        if ".boss02" in item["problem_id"]:
            a, b, _ = item["steps"]
            lo, hi = vals[1], vals[3]
            assert int(a["options"][a["expected_answer"]]) == 2 * lo
            assert "原来" in b["prompt_zh"] and int(b["options"][b["expected_answer"]]) == lo + 1
            assert int(result) == (hi + 1 - lo if "改为" in st else sum(range(lo + 1, hi + 1)))
        elif k == "t05.s1":
            if "人数" in st:
                assert "整数" in st
                low, high = vals
                left = "不少于" in st
                right = "不超过" in st
                combinations.add((left, right))
                lo = r"\le" if left else "<"
                hi = r"\le" if right else "<"
                assert result == f"${low}{lo} x{hi} {high}$" and low + 1 < high
            else:
                assert result == r"$2x\le 2$"
        elif k == "t05.s2":
            a, rhs = vals
            n = int(result)
            if "最小" in st:
                assert -a * n < -rhs <= -a * (n - 1)
                _assert_all_diagnoses(
                    item,
                    {
                        str(n - 1): "jm_ineq_endpt_open_closed",
                        str(n - 2): "jm_ineq_neg_no_flip",
                        str(2 - n): "sign_inversion",
                    },
                )
            else:
                assert -a * n >= rhs > -a * (n + 1)
        elif k == "t05.s3":
            if "解集" in st:
                assert result == "$a<2$" and "无解" in action
            else:
                assert "A=" in st and "B=" in st
                p, q, r, s = vals
                assert (p, q) == (r, s)
                sign = "<" if p > q else ">" if p < q else "="
                relations.add(sign)
                assert result == f"$A{sign}B$"
        elif k == "t06.s1":
            if "最小" in st:
                assert int(result) == -vals[0] and "实心" in action
            else:
                assert "空心圈并向左" in result
        elif k == "t06.s2":
            n = int(result)
            if "frac" in st:
                a, _, b, _ = vals
                assert 3 * (n - a) < 2 * (n + b) and 3 * (n + 1 - a) >= 2 * (n + 1 + b)
            else:
                assert 2 - 2 * (n - 3) <= 2 < 2 - 2 * (n - 4)
        elif "ax" in st:
            rhs, endpoint = vals
            assert int(result) * endpoint == -rhs and int(result) < 0
            assert "a=0" in action and "恒成立" in action
        else:
            assert (int(result) - 2) * 3 == 3 and "b=2" in action
    assert len(combinations) == 4 and relations == {"<", "=", ">"}


def test_junior_u05_multiplier_checkpoints_exclude_zero_before_division():
    for unseen in (False, True):
        for card in _checkpoints("j_math.m3.k5", unseen):
            assert card.correct_zh == card.correct_en
            errors = {m: z for z, e, m in card.distractors if z == e}
            if unseen:
                k = int(re.search(r"a-(\d+)", card.stem_zh)[1])
                assert card.correct_zh == f"$a<{k}$"
                assert errors["jm_eq_param_coeff_zero"] == rf"$a\le {k}$"
                assert "$0>0$" in card.explanation_zh and "no solutions" in card.explanation_en
            else:
                assert "实数" in card.stem_zh and "real numbers" in card.stem_en
                k, rhs = map(
                    int, re.search(r"-(\d+)x\+1>(\d+)", card.stem_zh.replace(" ", "")).groups()
                )
                end = int(re.search(r"x<(-\d+)", card.correct_zh)[1])
                assert -k * end + 1 == rhs and -k * (end - 1) + 1 > rhs
                assert errors["jm_ineq_endpt_open_closed"] == rf"$x\le {end}$"


def test_senior_u05_cosine_rule_requires_nondegeneracy_and_signed_projections():
    from fractions import Fraction

    invalid = set()
    types = set()
    maxima = set()
    hypotenuse = set()
    for item in _unit_questions(_H, 5, "t06.s1", "t06.s2", "t06.s3", "t07.s3"):
        _assert_no_length_cue(item)
        _assert_margin(_H, item)
        st = item["stem_zh"]
        result = item["final_answer"]
        work = item["steps"][-1]["action_zh"]
        nums = list(map(int, re.findall(r"-?\d+", st)))
        a, b = nums[:2]
        if ".boss06" in item["problem_id"]:
            one, two, _ = item["steps"]
            assert int(one["options"][one["expected_answer"]]) == -a * b
            sq = int(two["options"][two["expected_answer"]])
            assert sq == a * a + b * b + a * b
            if "面积" in st:
                assert 16 * int(result) == 3 * a * a * b * b
            else:
                assert 3 * Fraction(result) == sq and "正弦" in work
        elif "三条线段" in st:
            c = nums[2]
            types.add(result)
            assert 0 < a <= b <= c
            if a + b <= c:
                invalid.add(c > a + b)
                assert result == "无法围成" and ("共线" if c == a + b else "短于") in work
            else:
                d = a * a + b * b - c * c
                assert result == (
                    "钝角三角形" if d < 0 else "直角三角形" if d == 0 else "锐角三角形"
                )
        elif "最大角" in st or "内角" in st:
            if "三边" in st:
                assert a <= b <= nums[2]
                sq = nums[2] ** 2
                maxima.add(int(result))
            else:
                sq = nums[-1]
            assert (b - a) ** 2 < sq < (a + b) ** 2
            assert a * a + b * b - sq == {60: a * b, 90: 0, 120: -a * b}[int(result)]
        elif "最大值" in st:
            assert "a=b" in work or "等边三角形" in work or "等腰直角三角形" in work
            assert int(result) * (1 if a == 60 else 2) == b * b
        elif "最小值" in st:
            assert int(result) ** 2 == a and ("a=b" in work or "等边" in work)
        elif "几个" in st:
            assert "全等" in st and int(result) == int(a > b)
            hypotenuse.add((a > b) - (a < b))
        elif "射影" in st:
            if a < 0:
                assert int(result) == a + b > 0 and "钝角" in work and "外" in work
            else:
                assert b == 60 and 2 * int(result) == a + 2 * nums[2]
        elif "求边" in st:
            assert a > b > 0 and int(result) ** 2 == a * a - b * b
        else:
            angle = nums[2]
            assert int(result) == a * a + b * b + (a * b if angle == 120 else -a * b)
            if angle == 120:
                _assert_all_diagnoses(
                    item,
                    {
                        str(a * a + b * b - a * b): "hm_trig_quadrant_sign",
                        str(a * a + b * b): "hm_law_cos_sign_or_2ab_err",
                        str((a + b) ** 2): "domain_boundary_omitted",
                    },
                )
    assert invalid == {True, False}
    assert maxima == {60, 90, 120} and len(types) == 4 and hypotenuse == {-1, 0, 1}


def test_senior_u05_cosine_checkpoints_span_sign_zero_and_positive():
    kinds = set()
    for unseen in (False, True):
        for card in _checkpoints("h_math.m5.k5", unseen):
            assert card.correct_zh == card.correct_en and all(
                z == e for z, e, _ in card.distractors
            )
            x, y, t = map(int, re.findall(r"=(\d+)", card.stem_zh))
            answer = int(card.correct_zh.strip("$").removesuffix(r"^\circ"))
            if unseen:
                assert t in (60, 120)
                sign = 1 if t == 60 else -1
                assert answer == x * x + y * y - sign * x * y
                opts = {k: int(z.strip("$")) for z, e, k in card.distractors}
                assert opts["hm_trig_quadrant_sign"] == x * x + y * y + sign * x * y
                assert opts["domain_boundary_omitted"] == (x + y) ** 2
            else:
                assert 0 < x <= y <= t < x + y
                assert x * x + y * y - t * t == {60: x * y, 90: 0, 120: -x * y}[answer]
                assert "非退化" in card.explanation_zh and "nondegenerate" in card.explanation_en
                kinds.add(answer)
    assert kinds == {60, 90, 120}


def test_junior_u05_intersections_and_exact_integer_counts():
    touching = set()
    equality = set()
    for item in _unit_questions(_J, 5, "t07.s1", "t07.s2", "t07.s3", "t08.s1", "t08.s2", "t08.s3"):
        _assert_no_length_cue(item)
        _assert_margin(_J, item)
        st = item["stem_zh"]
        result = item["final_answer"]
        k = item["sub_kc_id"][-6:]
        ns = list(map(int, re.findall(r"-?\d+", st)))
        work = item["steps"][-1]["action_zh"]
        if ".boss03" in item["problem_id"]:
            a, b, _ = item["steps"]
            start, count = ns[:2]
            assert int(a["options"][a["expected_answer"]]) == start + 1
            m = int(b["options"][b["expected_answer"]])
            assert len(range(start + 1, m + 1)) == count
            assert len(range(start + 1, m + 2)) == count + 1
            if "方程" in st:
                assert m - 2 * int(result) == 7 and "唯一" in work
            else:
                assert int(result) == 2 * m + 1 and "不属于" in work
        elif k == "t07.s1":
            if "最小" in st:
                assert "3x" in st
                factor, p, q = ns
                assert (
                    p % factor
                    and factor * (int(result) - 1) < p <= factor * int(result) < factor * q
                )
            else:
                assert int(result) == min(ns[0] - 1, ns[1])
        elif k == "t07.s2":
            r = int(result)
            if "最大" in st:
                assert ns[0] < 2 * r + 1 <= ns[-1] < 2 * (r + 1) + 1
            else:
                assert -9 <= -3 * r < -6 <= -3 * (r - 1)
        elif k == "t07.s3":
            a, b = ns
            if "和" in st:
                assert int(result) == sum(range(a + 1, b + 1))
                if a + 1 == b:
                    assert "一个整数" in work
            else:
                assert int(result) == len(range(a, b))
        elif k == "t08.s1":
            if "公共" in st:
                assert int(result) == ns[0] and "无解" in work
            else:
                closed = r"\ge" in st
                touching.add(closed)
                assert result == rf"$(-\infty,{ns[0]}" + ("]$" if closed else ")$")
                assert ("唯一解" if closed else "无解") in work
        elif k == "t08.s2":
            a, count = ns
            r = int(result)
            if "最小" in st:
                assert len(range(a + 1, r + 1)) == count and len(range(a + 1, r)) < count
                assert rf"{r}\le a<{r + 1}" in work
            else:
                assert len(range(a, r)) == count and len(range(a, r + 1)) > count
        elif "最小" in st:
            d = ns[1]
            a = int(result)
            closed = r"\ge" in st
            equality.add(closed)
            assert a - d // 2 == int(not closed)
            assert "代回" in work
        else:
            assert int(result) + ns[0] == 2 * ns[1]
    assert touching == equality == {True, False}


def test_junior_u05_compound_checkpoint_endpoints_match_the_original_conditions():
    from fractions import Fraction

    signs = set()
    for key in ("j_math.m3.k6", "j_math.u05.t07.s2"):
        for unseen in (False, True):
            for card in _checkpoints(key, unseen):
                assert card.correct_zh == card.correct_en and all(
                    z == e for z, e, _ in card.distractors
                )
                ns = list(map(int, re.findall(r"[+-]?\d+", card.stem_zh)))
                text = card.correct_zh
                if key.endswith("k6"):
                    if unseen:
                        assert text == rf"$m\le {ns[0]}$"
                        assert "x=m" in card.explanation_zh
                    else:
                        a, b = ns
                        assert int(text.strip("$")) == len(range(a + 1, b + 1))
                elif unseen:
                    a, n = ns
                    last = a + n
                    assert text == rf"${last}\le a<{last + 1}$"
                    assert len(range(a + 1, last + 1)) == n
                    assert len(range(a + 1, last + 2)) == n + 1
                else:
                    lo, k, b, hi = ns
                    signs.add(k)
                    p, q = map(int, re.findall(r"-?\d+", text))
                    left_closed = r"\le" in text.split("x")[0]
                    assert left_closed == (k < 0) and r"\le" in text
                    for x in (p - 1, p, Fraction(p + q, 2), q, q + 1):
                        valid = p <= x < q if left_closed else p < x <= q
                        assert valid == (lo < k * x + b <= hi)
                    assert ("反向" in card.explanation_zh) == (k < 0)
    assert signs == {-2, 2}


def test_senior_u05_sine_law_filters_the_ray_and_checks_the_third_angle():
    from fractions import Fraction

    regimes = set()
    radii = set()
    constraints = set()
    for item in _unit_questions(_H, 5, "t07.s1", "t07.s2", "t08.s1", "t08.s2", "t08.s3"):
        _assert_no_length_cue(item)
        _assert_margin(_H, item)
        st = item["stem_zh"]
        result = item["final_answer"]
        work = item["steps"][-1]["action_zh"]
        nums = list(map(int, re.findall(r"-?\d+", st)))
        if ".boss07" in item["problem_id"]:
            theta, a, b = nums
            one, two, _ = item["steps"]
            assert theta == 30 and b < 2 * a < 2 * b
            assert 2 * int(one["options"][one["expected_answer"]]) == b
            assert two["options"][two["expected_answer"]] == "2"
            assert int(result) == (4 * a * a - b * b if "差的平方" in st else b * b - a * a)
        elif "每格" in st:
            d, theta, right, scale = nums
            assert (theta, right) == (30, 90) and d == 2 * scale * Fraction(result)
        elif "外接圆" in st:
            assert "半径的平方" in st
            a, theta = nums
            radii.add(theta)
            assert a * a == Fraction(result) * (2 if theta in (45, 135) else 3)
        elif "sin A/" in st:
            a, b = nums
            assert Fraction(result) == Fraction(a, b)
        elif "sin A:" in st:
            p, q, total = nums
            assert int(result) * (p + q if "a+b" in st else p) == total * (p if "a+b" in st else q)
        elif "面积" in st:
            if "一条长" in st:
                area, theta, a = nums
                assert 4 * area == a * int(result)
            else:
                a, b, theta = nums
                assert a * b == 4 * Fraction(result)
            assert theta in (30, 150)
        elif "sqrt" in st:
            theta, a, b, rad = nums
            assert theta == 30 and a == b
            p = {2: 45, 3: 60}[rad]
            values = [p, 180 - p]
            if "钝角" in st or "锐角" in st:
                acute = "锐角" in st
                constraints.add(acute)
                values = [v for v in values if (180 - theta - v < 90) == acute]
            assert list(map(int, re.findall(r"\d+", result))) == values
            assert all(0 < 180 - theta - v < 180 for v in values)
        else:
            theta, a, b = nums
            assert theta == 30 and 0 < min(a, b)
            regimes.add(Fraction(a, b))
            count = int(2 * a >= b) + int(b < 2 * a < 2 * b)
            assert int(result) == count and "圆" in work
            if a == b:
                assert "重合" in work and "c=0" in work
            elif 2 * a == b:
                assert "相切" in work
    assert radii == {45, 60, 120, 135} and constraints == {True, False}
    assert {Fraction(k, 4) for k in range(1, 6)} <= regimes


def test_senior_u05_sine_checkpoints_keep_only_positive_distinct_intersections():
    from fractions import Fraction

    ratios = set()
    angles = set()
    for unseen in (False, True):
        for card in _checkpoints("h_math.m5.k4", unseen):
            assert card.correct_zh == card.correct_en and all(
                z == e for z, e, _ in card.distractors
            )
            nums = list(map(int, re.findall(r"=(\d+)", card.stem_zh)))
            assert nums == list(map(int, re.findall(r"=(\d+)", card.stem_en)))
            if unseen:
                assert "非退化" in card.stem_zh and "nondegenerate" in card.stem_en
                theta, a, b = nums
                ratios.add(Fraction(a, b))
                assert theta == 30
                assert "补角" in card.stem_zh and "supplement" in card.stem_en
                acute, obtuse = map(int, card.correct_zh.strip("$()").split(","))
                assert acute == int(2 * a >= b) + int(b < 2 * a < 2 * b)
                assert obtuse == int(a > b)
                options = {card.correct_zh, *(z for z, _, _ in card.distractors)}
                assert options == {"$(0,0)$", "$(1,0)$", "$(2,0)$", "$(1,1)$"}
                if a == b:
                    assert "零" in card.explanation_zh and "zero" in card.explanation_en
            else:
                answer = int(card.correct_zh.strip("$"))
                assert "R^2" in card.stem_zh and "R^2" in card.stem_en
                a, theta = nums
                angles.add(theta)
                assert a * a == answer * {45: 2, 60: 3, 120: 3, 135: 2}[theta]
                opts = {m: int(z.strip("$")) for z, _, m in card.distractors}
                assert opts["formula_misapplied"] == 4 * answer
                assert 4 * opts["domain_boundary_omitted"] == a * a
                assert 16 * opts["converse_confusion"] * answer == a**4
    assert angles == {45, 60, 120, 135}
    assert ratios == {Fraction(k, 4) for k in range(1, 6)}


def test_senior_u05_side_angle_conversions_justify_positive_cancellation():
    from fractions import Fraction

    orientations = set()
    cosines = set()
    angles = set()
    for unseen in (False, True):
        for card in _checkpoints("h_math.u05.t07.s2", unseen):
            assert card.correct_zh == card.correct_en and all(
                z == e for z, e, _ in card.distractors
            )
            assert ">0" in card.explanation_zh and ">0" in card.explanation_en
            assert "齐次" not in card.stem_zh and "正弦定理" not in card.stem_zh
            if not unseen:
                a, y, b, x, c = re.search(
                    r"([abc])\\cos ([ABC])-([abc])\\cos ([ABC])=([abc])", card.stem_zh
                ).groups()
                assert a == x.lower() and b == y.lower() and len({a, b, c}) == 3
                assert card.correct_zh == rf"${x}=90^\circ$"
                assert rf"\sin {y}>0" in card.explanation_en
                orientations.add((x, y))
            elif "sin^2" in card.stem_zh:
                theta = int(card.correct_zh.strip("$"))
                assert theta == (120 if r"=-\sin" in card.stem_zh else 60)
                angles.add(theta)
            else:
                k = int(re.search(r"=(\d+)a", card.stem_zh)[1])
                cosines.add(_rational_option(card.correct_zh))
                assert _rational_option(card.correct_zh) * k == 1
    assert len(orientations) == 6 and angles == {60, 120}
    assert cosines == {Fraction(1, k) for k in (2, 3, 4, 5)}


@pytest.mark.parametrize("subject", _SUBJECTS)
def test_math_transfer_summary_explains_the_same_step_as_the_worked_solution(subject):
    from itertools import chain

    bosses = (row["spec"] for row in _pack(subject, "boss"))
    variants = (row["spec"] for row in _pack("h_math_part01", "variants")) if subject == _H else ()
    stale = []
    for template in chain(_bank(subject), bosses, variants):
        problem = template["unseen_transfer"]
        answer_step = next(
            step for step in reversed(problem["steps"]) if step["step_id"] != "s_matrix_blank"
        )
        for key in ("why_zh", "action_zh"):
            if not problem[key] or problem[key] != answer_step[key]:
                stale.append((problem["problem_id"], key))
    assert not stale


def test_junior_u05_purchase_capacity_and_integer_plans_match_enumeration():
    full_prices = set()
    optima = set()
    room_limits = set()
    for item in _unit_questions(_J, 5, "t09.s1", "t09.s2", "t09.s3", "t09.s4"):
        _assert_no_length_cue(item)
        _assert_margin(_J, item)
        st = item["stem_zh"]
        result = int(item["final_answer"])
        nums = list(map(int, re.findall(r"\d+", st)))
        if ".boss06" in item["problem_id"]:
            both, one, budget = nums
            pen = both - one
            book = one - pen
            a, b, _ = item["steps"]
            assert int(a["options"][a["expected_answer"]]) == pen
            costs = {
                n: (10 - n) * pen + n * book
                for n in range(2, 11)
                if (10 - n) * pen + n * book <= budget
            }
            assert int(b["options"][b["expected_answer"]]) == max(costs)
            assert result == (
                (max(costs, key=costs.get) + 3) // 4 if "几包" in st else min(costs.values())
            )
        elif "练习册" in st:
            budget, price = nums
            assert price * result <= budget < price * (result + 1)
            full_prices.add(price * result == budget)
        elif "几趟" in st:
            capacity, boxes = nums
            assert (result - 1) * capacity < boxes <= result * capacity
        elif "一支笔" in st:
            one, both, total, budget = nums
            pen = both - one
            book = one - pen
            allowed = [n for n in range(1, total) if (total - n) * pen + n * book <= budget]
            assert result == len(allowed) and pen < book
            assert (total - result - 1) * pen + (result + 1) * book == budget + 1
        elif "两种都要买" in st:
            one, both, total, cap, budget = nums
            second = both - one
            first = one - second
            feasible = [n for n in range(1, total) if (total - n) * first + n * second <= budget]
            assert result == sum(n <= cap for n in feasible) < len(feasible)
        elif "最低总费用" in st or "最高总利润" in st:
            a, b, total, m, n = nums
            vals = {y: (total - y) * a + y * b for y in range(n, total - m + 1)}
            assert result == (min if "最低" in st else max)(vals.values())
            if "最低" in st:
                optima.add(min(vals, key=vals.get))
        else:
            count, cap = nums if "宿舍" in st else nums[::-1]
            totals = [(count - 1) * cap + n for n in range(1, cap)]
            assert result == (max if "最少" not in st else min)(totals)
            assert (count - 1) * cap < result < count * cap
            room_limits.add(("最少" not in st, len(totals) == 1))
    assert full_prices == {True, False} and optima == {3, 8}
    assert len(room_limits) == 4


def test_junior_u05_purchase_checkpoints_verify_neighbors_and_exact_divisibility():
    outcomes = set()
    for unseen in (False, True):
        for card in _checkpoints("j_math.m3.k7", unseen):
            assert card.correct_zh == card.correct_en and all(
                z == e for z, e, _ in card.distractors
            )
            nums = list(map(int, re.findall(r"\d+", card.stem_zh)))
            assert nums == list(map(int, re.findall(r"\d+", card.stem_en)))
            price, fee, bound = nums
            count = int(card.correct_zh.strip("$"))
            wrong = {m: int(z.strip("$")) for z, e, m in card.distractors}
            if unseen:
                assert price * (count - 1) - fee < bound <= price * count - fee
                assert wrong["jm_word_rate_work_unit"] == (bound + price - 1) // price
            else:
                assert price * count + fee <= bound < price * (count + 1) + fee
                assert wrong["jm_word_rate_work_unit"] == bound // price
            exact = bound % price == 0
            outcomes.add((unseen, exact))
            assert ("jm_ineq_endpt_open_closed" in wrong) == exact
            assert not re.search(r"\d\.\d", card.explanation_en)
    assert len(outcomes) == 4


def test_senior_u05_acute_triangle_bounds_and_cyclic_quadrilaterals():
    from fractions import Fraction

    interior = set()
    third = 0
    cyclic = 0
    for item in _unit_questions(_H, 5, "t10.s1", "t10.s2", "t10.s3"):
        _assert_no_length_cue(item)
        _assert_margin(_H, item)
        st = item["stem_zh"]
        answer = item["final_answer"]
        work = item["steps"][-1]["action_zh"]
        nums = list(map(int, re.findall(r"\d+", st)))
        if ".boss05" in item["problem_id"]:
            n = nums[0]
            a, b, _ = item["steps"]
            assert int(a["options"][a["expected_answer"]]) == 4 * n * n
            assert 4 * Fraction(b["options"][b["expected_answer"]]) == 3 * n * n
            if "最小值" in st:
                median_sq = int(answer)
                assert 2 * (median_sq - 1) <= n * n < 2 * median_sq
                base_sq = 4 * (n * n - median_sq)
            else:
                base_sq = int(answer)
                assert base_sq + 1 == 2 * n * n and "可取" in work
            assert 0 < base_sq < 2 * n * n
        elif "平分线" in st:
            a, b, c = nums
            assert "面积比" in work
            assert int(answer) * (a + b) == a * c and c > a + b
        elif "斜边" in st:
            a, b = nums
            assert a * a + b * b == 4 * Fraction(answer) ** 2
        elif "中线" in st:
            a, b = nums
            assert a * a == Fraction(answer) ** 2 + Fraction(b * b, 4)
        elif "两边都为" in st:
            n = nums[0]
            assert answer == rf"$0<t<{n}\sqrt2$"
            assert "左端" in work and "右端" in work
        elif "锐角三角形中" in st:
            n = nums[0]
            assert 0 < n < 90 and answer == rf"${90 - n}^\circ<B<90^\circ$"
            assert "直角" in work
        elif "锐角" in st:
            a, b = nums[:2]
            assert 0 < a < b and "第三边" in st
            left, right = b * b - a * a, b * b + a * a
            assert answer == rf"${left}<t^2<{right}$"
            assert (b - a) ** 2 < left < right < (b + a) ** 2
            assert "直角" in work
            third += 1
        elif "angle ABC" in st:
            assert "依次" in st and nums[0] + int(answer) == 180
            interior.add(int(answer) > 90)
        elif "距离" in st:
            d, p, q = nums
            assert "凸" in st and "两侧" in work and 2 * int(answer) == d * (p + q)
        elif "矩形" in st:
            a, b = nums
            assert int(answer) == a * a + b * b
        else:
            p, q = nums
            assert "依次" in st and "托勒密" in work and p < q < 3 * p
            assert int(answer) == p * p + p * q
            cyclic += 1
    assert interior == {True, False} and third and cyclic


def test_junior_u05_sample_size_frequencies_and_group_boundaries():
    from fractions import Fraction

    trends = set()
    edges = set()
    for item in _unit_questions(
        _J, 5, "t10.s1", "t10.s2", "t10.s3", "t10.s4", "t11.s1", "t11.s2", "t11.s3"
    ):
        _assert_no_length_cue(item)
        _assert_margin(_J, item)
        st = item["stem_zh"]
        answer = item["final_answer"]
        work = item["steps"][-1]["action_zh"]
        nums = list(map(int, re.findall(r"-?\d+", st)))
        if ".boss07" in item["problem_id"]:
            pop, size, count = nums
            a, b, _ = item["steps"]
            assert int(a["options"][a["expected_answer"]]) == size
            ratio = Fraction(count, size)
            assert Fraction(b["options"][b["expected_answer"]]) == ratio
            assert Fraction(answer) == ratio * (360 if "圆心角" in st else pop)
        elif ".boss09" in item["problem_id"]:
            a, b, _ = item["steps"]
            size, _, _, p, _, _, q, _, _ = nums[:9]
            r = size - p - q
            assert int(b["options"][b["expected_answer"]]) == r
            if "随机抽样" in st:
                assert Fraction(answer) == Fraction(nums[-1] * r, size)
            else:
                probe = int(re.search(r"\d+", a["prompt_zh"])[0])
                assert int(a["options"][a["expected_answer"]]) == (p if probe < 10 else q)
                edges.add(probe)
                assert int(answer) == 2 * r
        elif "名册" in st:
            assert len(nums) == 3, st
            pop, size, absent = nums
            assert 0 < absent < size < pop and int(answer) == size - absent
            assert "不带单位" in work
        elif "灯泡" in st:
            assert "全批随机" in answer
        elif "骑车" in st:
            pop, size, count = nums
            assert int(answer) * size == pop * count and "估计" in work
        elif "不同的学生参加" in st:
            assert "不放回" in answer and "每一对" in work
        elif "圆心角" in st:
            size, count = nums
            assert size * Fraction(answer) == 360 * count
        elif "甲乙丙" in st:
            assert int(answer) == 2 * sum(nums)
        elif "借书量" in st:
            a, b, c = nums
            assert a != b and b != c
            trends.add(answer)
            assert (
                answer
                == {
                    (True, True): "连续上升",
                    (True, False): "先升后降",
                    (False, True): "先降后升",
                    (False, False): "连续下降",
                }[a < b, b < c]
            )
        elif "三个月" in st:
            a, b, c = nums
            assert b - a < c - b and answer == "第二月至第三月"
        elif "极差" in st:
            lo, hi = nums
            assert lo < 0 and int(answer) == hi - lo
        elif "身高" in st:
            assert answer == "只计入后一组"
        elif "第三组" in st:
            size, p, q = nums
            assert int(answer) + p + q == size and int(answer) != p + q
        elif "纵轴" in st:
            p, size = nums
            assert Fraction(answer) == Fraction(p, size)
        elif "明细" in st:
            assert answer == "各户的常住人数"
        else:
            pop, size, count = nums
            assert int(answer) * size == 2 * pop * count and "估计" in work
    assert edges == {9, 10} and len(trends) == 4


def test_junior_u05_sample_checkpoints_use_observed_rates_as_estimates():
    for unseen in (False, True):
        for card in _checkpoints("j_math.m8.k5", unseen):
            assert card.correct_zh == card.correct_en and all(
                z == e for z, e, _ in card.distractors
            )
            nums = list(map(int, re.findall(r"\d+", card.stem_zh)))
            assert nums == list(map(int, re.findall(r"\d+", card.stem_en)))
            total, size, count = nums
            assert 0 < count < size
            value = int(card.correct_zh.strip("$"))
            wrong = {m: int(z.strip("$")) for z, e, m in card.distractors}
            if unseen:
                assert "机会相同" in card.stem_zh and "equal chances" in card.stem_en
                assert "标记未脱落" in card.stem_zh and "no tag loss" in card.stem_en
                assert r"\approx" in card.explanation_zh and r"\approx" in card.explanation_en
                assert count * value == total * size
                assert wrong["jm_stat_sample_bias_size"] == total + size - count
                assert wrong["formula_misapplied"] == value + total
            else:
                assert "估计" in card.stem_zh and "estimate" in card.stem_en.lower()
                assert size * value == total * count
                assert wrong["jm_hist_freq_vs_ratio"] == total - value
                assert wrong["jm_stat_sample_bias_size"] == count
            assert min(abs(w - value) for w in wrong.values()) > value / 100


def test_senior_u05_surveying_preserves_horizontal_reference_and_point_order():
    from fractions import Fraction
    from math import isqrt

    directions = set()
    angles = set()
    for item in _unit_questions(_H, 5, "t09.s1", "t09.s2", "t09.s3"):
        _assert_no_length_cue(item)
        _assert_margin(_H, item)
        st = item["stem_zh"]
        result = Fraction(item["final_answer"])
        nums = list(map(int, re.findall(r"\d+", st)))
        if ".boss08" in item["problem_id"]:
            d = nums[-1]
            a, b, _ = item["steps"]
            assert Fraction(a["options"][a["expected_answer"]]) == Fraction(4, 3)
            h = int(b["options"][b["expected_answer"]])
            assert h == 3 * d and "同侧" in st
            assert result == (2 * h * h if "平方" in st else 5 * d)
        elif "塔脚" in st and "两点" in st:
            assert "同一水平直线" in st and "忽略仪器高度" in st
            dist, _, p, _, q = nums
            same = "同侧" in st
            directions.add(same)
            assert 1 < p < q and result * (q - p if same else q + p) == dist
        elif "仪器" in st:
            assert "等高" in st and "仪器中心" in st
            distance, p, q, m, n = nums
            assert (result - Fraction(m, n)) * q == distance * p
        elif "俯角" in st:
            h1, *more, p, q = nums
            h2 = more[0] if more else 0
            assert 0 <= h2 < h1 and result * p == (h1 - h2) * q
        elif "射线" in st:
            theta, a, b = nums
            angles.add(theta)
            assert result**2 == a * a + b * b + {60: -1, 120: 1}[theta] * a * b
            assert abs(a - b) < result < a + b
        elif "两船" in st:
            p, q, t = nums
            assert "同时" in st and "匀速" in st
            assert result**2 == (p * p + q * q) * t * t
        else:
            east, north = nums
            assert result == east + north - isqrt(east * east + north * north)
    assert directions == {True, False} and angles == {60, 120}


@pytest.mark.parametrize(("n", "replace"), itertools.product(range(3, 7), (False, True)))
def test_junior_statistics_lab_separates_population_and_ordered_draws(n, replace):
    from fractions import Fraction

    tid = "math_stat_prob_tree_v1"
    params = {"n": n, "with_replacement": replace}
    for lang in ("zh", "en"):
        markup = render_visualizer_template(tid, params=params, lang=lang)
        size = _kit_attrs(markup, "sp-n")
        assert [int(size[k]) for k in ("min", "max", "value")] == [3, 6, n]
        assert int(size.get("step", "1")) == 1
        target = _kit_attrs(markup, "sp-t")
        assert [int(target[k]) for k in ("min", "max", "step", "value")] == [2, 2 * n, 1, n + 1]
        flag = re.search(r'<input id="sp-rep"[^>]+>', markup)[0]
        assert (" checked" in flag) is replace
        summaries, _ = json.JSONDecoder().raw_decode(markup.split("var summaries=", 1)[1])
        assert set(summaries) == {"3", "4", "5", "6"}
        # For 1 through n the midpoint of each integer half is its median.
        q1 = Fraction(n // 2 + 1, 2)
        q2 = Fraction(n + 1, 2)
        assert summaries[str(n)]["five"] == [1, q1, q2, n + 1 - q1, n]
        assert Fraction(summaries[str(n)]["variance"]) == Fraction(n * n - 1, 12)
        assert "blocked=!replace&&r===c,hit=!blocked&&r+c===t" in markup
        assert "if(!blocked)total++" in markup and "if(hit)hits++" in markup
        assert (
            "nBar.value=nBar.defaultValue" in markup and "rep.checked=rep.defaultChecked" in markup
        )
        assert (
            "target.max=String(2*nBar.value)" in markup
            and "target.value=String(+nBar.value+1)" in markup
        )
        assert all(
            "class=" in tag or "fill=" in tag for tag in re.findall(r"<text\b[^>]*>", markup)
        )
        if lang == "en":
            copy = _check_kit_copy(_J, tid, markup)
            assert "Population" in copy["terms"]["variance"] and "diagonal" in copy["terms"]["same"]
            assert "central value" in copy["texts"][".ve-cap li"][2]


def test_pep_b_senior_separates_zeros_powers_and_vector_products():
    from deeptutor.learning.atlas import load_edition_view

    volumes = load_edition_view(_H, "pep_b_2019")["volumes"]
    assert [len(v["chapters"]) for v in volumes] == [3, 3, 2, 3, 2, 2, 2]
    positions = _edition_positions(_H, "pep_b_2019")
    for tail, loc in {
        "u01.t05.s1": ("compulsory_1", "ch01"),
        "u01.t09.s1": ("compulsory_1", "ch02"),
        "u03.t09.s2": ("compulsory_1", "ch03"),
        "u02.t10.s3": ("compulsory_1", "ch03"),
        "u02.t10.s1": ("compulsory_2", "ch04"),
        "u08.t09.s1": ("compulsory_2", "ch05"),
        "u05.t04.s1": ("compulsory_2", "ch06"),
        "u04.t11.s3": ("compulsory_3", "ch07"),
        "u04.t11.s1": ("compulsory_3", "ch08"),
        "u05.t04.s2": ("compulsory_3", "ch08"),
        "u05.t07.s1": ("compulsory_4", "ch09"),
        "u06.t04.s1": ("compulsory_4", "ch10"),
        "u07.t08.s1": ("compulsory_4", "ch11"),
        "u09.t08.s1": ("selective_1", "ch01"),
        "u10.t04.s1": ("selective_1", "ch02"),
        "u11.t07.s1": ("selective_1", "ch02"),
        "u14.t03.s1": ("selective_2", "ch03"),
        "u14.t09.s4": ("selective_2", "ch04"),
        "u12.t03.s2": ("selective_3", "ch05"),
        "u13.t07.s2": ("selective_3", "ch06"),
    }.items():
        assert positions[f"h_math.{tail}"][:2] == loc, tail
    sequence = list(positions)
    for first, last in (
        ("u01.t05.s1", "u01.t04.s1"),
        ("u05.t07.s1", "u05.t06.s1"),
        ("u11.t07.s1", "u11.t01.s1"),
    ):
        assert sequence.index(f"h_math.{first}") < sequence.index(f"h_math.{last}")
    for tail, title in {
        "u03.t09.s1": "对数定义域",
        "u05.t04.s1": "数量积",
        "u05.t07.s1": "余弦定理",
        "u14.t09.s3": "数列",
        "u14.t09.s4": "导数",
        "u14.t14.s1": "数列递推",
    }.items():
        assert positions[f"h_math.{tail}"][2].startswith("先学" + title)
    _check_prerequisite_labels(_H, positions)


def test_junior_u06_strict_third_side_bounds_and_doubled_median():
    from fractions import Fraction

    cases = Counter()
    for item in _unit_questions(_J, 6, "t01.s1", "t01.s2", "t01.s3"):
        _assert_margin(_J, item)
        _assert_no_length_cue(item)
        st = item["stem_zh"]
        values = list(map(int, re.findall(r"\d+", st)))
        answer = _rational_option(item["final_answer"])
        work = item["steps"][-1]["action_zh"]
        if ".boss01" in item["problem_id"]:
            a, b = values
            first, second, _ = item["steps"]
            assert int(first["options"][first["expected_answer"]]) == a + b - 1
            assert Fraction(second["options"][second["expected_answer"]]) == Fraction(1, 2)
            if "上界" in st:
                assert "不再要求" in st and "最小上界" in st
                assert "趋近" in work and "不能取到" in work
                assert 2 * answer == a + b
                cases["bound"] += 1
            else:
                assert answer == b - a and "BD=CD" in work
                _assert_all_diagnoses(
                    item,
                    {
                        str(a + b): "formula_misapplied",
                        str(a - b): "sign_inversion",
                        str(Fraction(b - a, 2)): "jm_tri_midline_parallel_half",
                    },
                )
            continue
        if "第三边" in st and "整数" in st:
            a, b = values
            possible = range(abs(a - b) + 1, a + b)
            assert answer == (max(possible) if "最大" in st else min(possible))
            assert 0 < a < b
            assert f"{b}-{a}<c<{a}+{b}" in work.replace(
                " ", ""
            ) or f"{b - a}<c<{a + b}" in work.replace(" ", "")
            if "最大" in st:
                _assert_all_diagnoses(
                    item,
                    {
                        str(a + b): "jm_tri_side_ineq_eq_ok",
                        str(b - a): "jm_ineq_endpt_open_closed",
                        str(b - a + 1): "converse_confusion",
                    },
                )
        elif "绝对值" in st or "lvert" in st:
            a, b, lo, hi = values
            assert lo == abs(b - a) and hi == a + b
            assert "中线" not in item["steps"][0]["prompt_zh"]
            for t in [lo + Fraction(1, 4), b, hi - Fraction(1, 4)]:
                assert lo < t < hi and abs(t - lo) + abs(t - hi) == answer
            cases["abs"] += 1
        elif "周长" in st:
            assert answer == values[1] - values[0]
            assert "中线" in item["steps"][0]["prompt_zh"]
        elif "延长线" in st:
            assert 2 * answer == values[0] * values[1] and "垂足" in work
        else:
            assert 2 * answer == values[0]
            _assert_all_diagnoses(
                item,
                {
                    str(2 * answer): "coefficient_dropped",
                    str(4 * answer): "formula_misapplied",
                    f"{float(answer / 2):g}": "jm_tri_midline_parallel_half",
                },
            )
    assert cases == {"abs": 25, "bound": 1}


def test_senior_u06_real_parts_pure_imaginary_boundary_and_real_order():
    statuses = set()
    solutions = set()
    signs = set()
    for item in _unit_questions(_H, 6, "t01.s1", "t01.s2", "t01.s3"):
        st = item["stem_zh"]
        ans = item["final_answer"]
        _assert_margin(_H, item)
        _assert_no_length_cue(item)
        numbers = list(map(int, re.findall(r"(?<!_)\d+", st)))
        if ".boss01" in item["problem_id"]:
            v, w = numbers[:2]
            first, second, third = item["steps"]
            assert int(first["options"][first["expected_answer"]]) == w
            assert int(second["options"][second["expected_answer"]]) == v
            assert v != w
            if "纯虚数" in st:
                signs.add(v > w)
                assert int(ans) == abs(complex(v - v, v - w))
                assert all(int(x) > 0 for x in third["options"].values())
                _assert_all_diagnoses(
                    item,
                    {
                        str(v): "coefficient_dropped",
                        str(v + w): "sign_inversion",
                        str((v - w) ** 2): "hm_complex_mod_vs_square",
                    },
                )
            else:
                assert int(ans) == w - v > 0
        elif "z_1" in st:
            values = re.findall(r"z_\d=([^$，,]+)", st)
            x, y = [complex(t.replace("i", "j")) for t in values]
            order = not (x.imag or y.imag)
            equal = abs(x) == abs(y)
            statuses.add((order, equal))
            assert ans == ("可比较" if order else "不可比较") + (
                "，模相等" if equal else "，模不等"
            )
            assert all("因" not in o["text"] for o in item["final_options"])
        elif "纯虚数" in st:
            a, b = map(int, re.findall(r"\([mt]([+-]\d+)\)", st))
            z = complex(0, b - a)
            if "取值集合" in st:
                solutions.add(bool(z.imag))
                assert ans == (rf"$\{{{-a}\}}$" if z.imag else r"$\varnothing$")
                assert all("实部" not in o["text"] for o in item["final_options"])
            else:
                assert int(ans) == -a and z.imag != 0
        elif "s+t" in st:
            a, b, c = numbers
            assert int(ans) == c + b - a
            _assert_all_diagnoses(
                item,
                {
                    str(b - a): "coefficient_dropped",
                    str(c): "formula_misapplied",
                    str(c + b + a): "sign_inversion",
                },
            )
        elif "与零" in st:
            v = int(re.search(r"\(t-(\d+)\)", st)[1])
            assert int(ans) == v
        elif "分别写出" in st:
            a, b = numbers
            assert ans == f"实部 ${a}$，虚部 $-{b}$"
        elif ")i" in st:
            a, b = numbers
            assert int(ans) == (complex(a, -b) * 1j).real
        else:
            a, b = numbers
            assert "之和" in st and int(ans) == a - b
    assert statuses == set(itertools.product((True, False), repeat=2))
    assert solutions == signs == {True, False}


def test_junior_u06_interior_exterior_and_bisector_angles():
    from fractions import Fraction

    ranges = {code: set() for code in ("interior", "exterior", "bisected")}

    def classify(name, angle):
        assert 0 < angle < 180
        ranges[name].add((angle > 90) - (angle < 90))

    for item in _unit_questions(_J, 6, "t02.s1", "t02.s2", "t02.s3"):
        st = item["stem_zh"]
        first, second, *rest = item["steps"]
        ans = _rational_option(item["final_answer"])
        values = list(map(int, re.findall(r"\d+", st)))
        _assert_margin(_J, item)
        _assert_no_length_cue(item)
        if ".boss02" in item["problem_id"]:
            b, c = values
            assert b + c < 180
            assert int(first["options"][first["expected_answer"]]) == 180 - b - c
            assert int(second["options"][second["expected_answer"]]) == b + c
            assert 2 * ans == (b + c if "EIC" in st else 360 - b - c)
            for step in item["steps"]:
                assert all(0 < Fraction(v) < 180 for v in step["options"].values())
            continue
        assert not rest
        if "直角三角形" in st:
            assert 2 * ans == 90 + values[0]
        elif "第三个外角" in st:
            assert ans + sum(values) == 360
        elif "对顶" in st or "COD" in st:
            assert ans == sum(values) and "对顶角" in first["options"][first["expected_answer"]]
        elif "BIC" in st:
            classify("bisected", values[0])
            assert "角平分线" in first["prompt_zh"] and ans == 90 + Fraction(values[0], 2)
        elif "ACD" in st:
            a, b = values
            classify("exterior", ans)
            assert "过 $C$" in st and ans == a + b
            _assert_all_diagnoses(
                item,
                {
                    str(b - a): "sign_inversion",
                    str(b): "coefficient_dropped",
                    str(180 - b): "jm_cong_vertex_order_swap",
                },
            )
        else:
            a, b = values
            classify("interior", ans)
            assert a + b + ans == 180
            _assert_all_diagnoses(
                item,
                {
                    str(180 - b): "coefficient_dropped",
                    str((180 - b) // 2): "jm_geom_angle_cong_err",
                    str(b - a): "sign_inversion",
                },
            )
    assert all(kinds == {-1, 0, 1} for kinds in ranges.values()), ranges


def test_junior_u06_exterior_checkpoint_covers_the_right_angle():
    branches = set()
    for unseen in (False, True):
        for card in _checkpoints("j_math.u06.t02.s2", unseen):
            assert card.correct_zh == card.correct_en
            assert all(z == e for z, e, _ in card.distractors)
            assert "过 $C$" in card.stem_zh and "beyond $C$" in card.stem_en
            a, t = map(int, re.findall(r"\d+", card.stem_zh))
            ext = t if unseen else a + t
            b = ext - a
            assert 0 < a < b < ext < 180
            branches.add((unseen, (ext > 90) - (ext < 90)))
            actual = [
                tuple(map(int, re.findall(r"\d+", choice)))
                for choice in [card.correct_zh, *[z for z, _, _ in card.distractors]]
            ]
            assert all(0 < n < 180 for pair in actual for n in pair)
            if unseen:
                assert actual == [(b, 180 - ext), (180 - ext, b), (ext, 180 - ext), (b, 180 - a)]
            else:
                assert actual == [(ext,), (b - a,), (b,), (180 - b,)]
    assert branches == set(itertools.product((False, True), (-1, 0, 1)))


def test_junior_u06_exterior_angle_difference_is_signed():
    signs = set()
    for unseen in (False, True):
        for card in _checkpoints("j_math.m5.k1", unseen):
            a, given = map(int, re.findall(r"-?\d+", card.stem_zh))
            if unseen:
                b = a + given
                signs.add(given > 0)
                result = b + a
            else:
                b = given - a
                result = b
            assert 0 < a < a + b < 180 and b > 0
            assert card.correct_zh == card.correct_en == rf"${result}^\circ$"
            for zh, en, code in card.distractors:
                assert zh == en and 0 < int(re.search(r"-?\d+", zh)[0]) < 180
                assert "similarity" not in code and "pythagoras" not in code
    assert signs == {True, False}


def test_senior_u06_conjugate_coordinates_and_circle_extrema():
    ranges = set()
    seen = Counter()
    for item in _unit_questions(_H, 6, "t02.s1", "t02.s2", "t02.s3"):
        _assert_margin(_H, item)
        _assert_no_length_cue(item)
        st = item["stem_zh"]
        ans = item["final_answer"]
        first = item["steps"][0]
        work = item["steps"][-1]["action_zh"]
        if ".boss03" in item["problem_id"]:
            a, b, r = map(int, re.findall(r"\d+", st.split("。")[0]))
            d = math.isqrt(a * a + b * b)
            assert d * d == a * a + b * b
            assert int(first["options"][first["expected_answer"]]) == b
            second = item["steps"][1]
            assert int(second["options"][second["expected_answer"]]) == d
            if "最小" in st:
                ranges.add((d > r) - (d < r))
                assert int(ans) == abs(d - r)
                assert "取到" in work and ("原点" in work or "共线" in work)
            else:
                assert int(ans) == d + r
            continue
        a, b = map(int, re.findall(r"-?\d+", st)[:2])
        z = complex(a, b)
        if r"\bar{z}" in first["prompt_zh"]:
            conj = rf"\bar{{z}}={a}-{b}i"
            assert first["options"][first["expected_answer"]] == f"${conj}$"
            norm = int((z * z.conjugate()).real)
            if item.get("final_options"):
                assert ans == rf"${conj},\ \lvert z\rvert=\sqrt{{{norm}}}$"
                assert len(first["options"]) == len(item["final_options"]) == 3
                wrong = {
                    first["options"][key]: code
                    for key, code in first["distractor_misconceptions"].items()
                }
                assert wrong == {
                    rf"$\bar{{z}}={a}+{b}i$": "hm_complex_div_conj_sign",
                    rf"$\bar{{z}}=-{a}+{b}i$": "sign_inversion",
                }
                _assert_choice_diagnoses(
                    item,
                    {
                        rf"${conj},\ \lvert z\rvert={norm}$": "hm_complex_mod_vs_square",
                        rf"$\bar{{z}}=-{a}-{b}i,\ \lvert z\rvert=\sqrt{{{norm}}}$": "sign_inversion",
                    },
                )
                seen["joint"] += 1
            else:
                assert int(ans) == norm and str(norm) in work
                seen["product"] += 1
        elif "象限" in st:
            assert a < 0 < b and ans == f"$({a},{b})$，第二象限"
        elif "OZ" in st or "PO" in st:
            if "PO" in st:
                z = -z
            assert complex(ans.strip("$").replace("i", "j")) == z
        elif "最大值" in st:
            assert r"\le" in st and int(ans) == abs(a) + b and "取到" in work
        elif "operatorname" in st:
            assert int(ans) == (z * z.conjugate() - z * z).real
        else:
            assert int(ans) == (z * z.conjugate()).real
    assert seen == {"joint": 85, "product": 3}
    assert ranges == {-1, 0, 1}


def test_senior_u06_conjugate_checkpoint_identifies_the_single_error():
    for unseen in (False, True):
        quadrants = set()
        for card in _checkpoints("h_math.u06.t02.s2", unseen):
            assert card.correct_zh == card.correct_en
            a, b = map(int, re.findall(r"[+-]?\d+", card.stem_zh))
            quadrants.add((a > 0, b > 0))
            c = math.isqrt(a * a + b * b)
            assert c * c == a * a + b * b
            options = {code: z for z, e, code in card.distractors if z == e}
            assert len(options) == 3
            if unseen:
                assert card.correct_zh == f"$({-b},{c})$"
                assert options["hm_complex_imag_part_with_i"] == f"$({-b}i,{c})$"
                assert options["hm_complex_mod_vs_square"] == f"$({-b},{c * c})$"
                assert options["hm_complex_div_conj_sign"] == f"$({b},{c})$"
            else:
                assert card.correct_zh == rf"$({a},{-b}),\ {c}$"
                assert options["hm_complex_mod_vs_square"] == rf"$({a},{-b}),\ {c * c}$"
                assert options["sign_inversion"] == rf"$({-a},{-b}),\ {c}$"
                assert options["hm_complex_div_conj_sign"] == rf"$({a},{b}),\ {c}$"
        assert quadrants == set(itertools.product((True, False), repeat=2))


def test_junior_u06_polygon_counts_turns_and_cut_endpoints():
    from fractions import Fraction
    from math import comb

    polygon_sizes = set()
    for item in _unit_questions(_J, 6, "t03.s1", "t03.s2", "t03.s3"):
        _assert_margin(_J, item)
        _assert_no_length_cue(item)
        st = item["stem_zh"]
        answer = _rational_option(item["final_answer"])
        numbers = list(map(int, re.findall(r"\d+", st)))
        n = numbers[0]
        if ".boss03" in item["problem_id"]:
            a, b, c = item["steps"]
            assert "内部" in st and "相邻" in st
            assert int(a["options"][a["expected_answer"]]) == comb(n, 2) - n
            assert Fraction(b["options"][b["expected_answer"]]) * n == 360
            if "对角线" in st:
                assert answer == comb(n + 1, 2) - (n + 1) - (comb(n, 2) - n)
            else:
                assert {int(v) for v in c["options"].values()} == {
                    180 * k for k in range(n - 3, n + 1)
                }
                assert answer == 180 * (n - 1)
        elif "对角线共有" in st:
            assert answer == comb(n, 2) - n
            _assert_all_diagnoses(
                item,
                {
                    str(2 * answer): "coefficient_dropped",
                    str(n - 3): "formula_misapplied",
                    str(n - 1): "jm_poly_int_angle_n_err",
                },
            )
        elif "一个外角" in st:
            polygon_sizes.add(n)
            assert answer * n == 360
            errs = item["steps"][-1]["distractor_misconceptions"]
            assert all(0 < Fraction(v) < 180 for v in errs)
            assert {Fraction(v) for v in errs} == {
                Fraction(180, n),
                Fraction(360, n + 1),
                Fraction(360, n + 2),
            }
        elif "切去" in st:
            assert "内部" in st and n == 180 * (answer - 3)
        elif "漏掉" in st:
            assert sum(numbers) == 180 * (answer - 2)
        elif "每个内角" in st:
            assert answer * n == 180 * (n - 2)
        else:
            assert "凸" in st and answer == 180 * (n - 2)
    assert polygon_sizes == set(range(3, 23))


def test_senior_u06_complex_displacements_midpoints_and_nearest_points():
    regimes = set()
    coord_types = set()
    for item in _unit_questions(_H, 6, "t03.s1", "t03.s2", "t03.s3"):
        _assert_margin(_H, item)
        _assert_no_length_cue(item)
        st, ans = item["stem_zh"], item["final_answer"]
        action = item["steps"][-1]["action_zh"]
        v = list(map(int, re.findall(r"-?\d+", st)))
        if "平行四边形" in st:
            assert "依次" in st
            raw = re.search(r"复数 \$([^$]+),z\$", st)[1]
            a, b, c = [complex(z.replace("i", "j")) for z in raw.split(",")]
            d = a + c - b
            assert ((b - a).conjugate() * (c - a)).imag != 0 and "z_D" in action
            if "实部" in st:
                coord_types.add("real")
                assert int(ans) == d.real and d.real not in (a.real, b.real, c.real)
            elif "虚部" in st:
                coord_types.add("imag")
                assert int(ans) == d.imag and d.imag not in (a.imag, b.imag, c.imag)
            else:
                coord_types.add("complex")
                assert complex(ans.strip("$").replace("i", "j")) == d and d.real * d.imag != 0
        elif "最" in st:
            dist, r = map(abs, v)
            regimes.add(("最大" in st, (dist > r) - (dist < r)))
            expected = dist + r if "最大" in st else abs(dist - r)
            assert int(ans) == expected
            assert "取 $z=" in action and "圆" in st
            assert all(int(o) >= 0 for o in item["steps"][-1]["options"].values())
            if dist == r and "最小" in st:
                assert "取 $z=0$" in action
        else:
            z1, z2 = [
                complex(z.replace("i", "j")) for z in re.findall(r"z_[12]=(-?\d+(?:[+-]\d+i)?)", st)
            ]
            if ans.startswith("$"):
                assert complex(ans.strip("$").replace("i", "j")) == z1 - z2
                assert not re.search(r"(?<!\d)1i", ans)
            else:
                assert int(ans) == abs(z1 - z2)
    assert coord_types == {"real", "imag", "complex"}
    assert regimes == set(itertools.product((False, True), (-1, 0, 1)))


def test_junior_u06_congruent_vertices_order_ambiguity_and_reflection():
    sides = set()
    ranks = set()
    for item in _unit_questions(_J, 6, "t04.s1", "t04.s2", "t04.s3"):
        _assert_margin(_J, item)
        _assert_no_length_cue(item)
        st = item["stem_zh"]
        ans = item["final_answer"]
        vals = list(map(int, re.findall(r"\d+", st)))
        if ".boss04" in item["problem_id"]:
            a, b, c = vals[:3]
            assert 0 < a < b < c < a + b
            x, y, _ = item["steps"]
            assert int(x["options"][x["expected_answer"]]) == c
            assert int(y["options"][y["expected_answer"]]) == a + b + c
            for step in (x, y):
                ok = int(step["options"][step["expected_answer"]])
                assert all(
                    abs(int(v) - ok) > ok / 100
                    for k, v in step["options"].items()
                    if k != step["expected_answer"]
                )
            if "位置" in st:
                assert int(ans) == 2 and "交点" in item["steps"][-1]["action_zh"]
            else:
                assert (
                    vals[3] == a and int(ans) == b + c and "互换" in item["steps"][-1]["action_zh"]
                )
        elif "对应边" in st:
            sides.add(ans)
            if "未指定" in st:
                assert ans == "不定"
            else:
                order = re.search(r"cong\\triangle ([DEF]{3})", st)[1]
                assert ans == "$" + "".join(sorted(order[1:])) + "$"
        elif "x+" in st:
            origin, target = re.search(
                r"triangle ([ABC]{3})\\cong\\triangle ([DEF]{3})", st
            ).groups()
            corr = dict(zip(origin, target, strict=True))
            assert corr == {"A": "D", "B": "E", "C": "F"}
            seg, pair = re.search(r"([ABC]{2})=\d+,([DEF]{2})=x", st).groups()
            assert pair == "".join(corr[ch] for ch in seg)
            first = item["steps"][0]
            assert first["options"][first["expected_answer"]] == r"$\angle F$"
            a, v, b = vals
            x = int(ans)
            assert x + v == a and x != b
            _assert_numeric_diagnoses(
                item,
                {
                    a: "coefficient_dropped",
                    a + v: "jm_transposition_no_flip",
                    b - v: "jm_cong_vertex_order_swap",
                },
            )
        elif "所对顶点" in ans:
            assert vals[0] + vals[1] > vals[2] and len(set(vals)) == 3
            rank = next(k for k in ("最大", "第二大", "最小") if k in st)
            ranks.add(rank)
            assert ans == {"最大": "最长", "第二大": "次长", "最小": "最短"}[rank] + "边所对顶点"
        elif "内错角" in st:
            assert "凸四边形" in st and ans == r"$\angle DCA$"
        elif "对应角" in st:
            assert ans == r"$\angle P$"
        else:
            assert "angle F" in st and int(ans) + sum(vals) == 180
    assert sides == {"$DE$", "$DF$", "$EF$", "不定"} and len(ranks) == 3


def test_senior_u06_products_conjugate_division_and_four_power_residues():
    from fractions import Fraction

    signs = set()
    periods = set()
    powers = set()
    for item in _unit_questions(_H, 6, *[f"t04.s{j}" for j in range(1, 5)]):
        st = item["stem_zh"]
        ans = Fraction(item["final_answer"])
        v = list(map(int, re.findall(r"\d+", st)))
        _assert_margin(_H, item)
        _assert_no_length_cue(item)
        if ".boss04" in item["problem_id"]:
            e, n, m = v[:3]
            u = (1, 1j, -1, -1j)[e % 4]
            z = (n + m * 1j) * u
            a, b, _ = item["steps"]
            assert int(a["options"][a["expected_answer"]]) == u.imag
            assert int(b["options"][b["expected_answer"]]) == z.real
            if "lvert" in st:
                assert ans == Fraction(n * n + m * m, 2)
            else:
                powers.add(e % 4)
                assert ans == (z / (1 + 1j)).imag
        elif "overline" in st:
            if "$2z+" in st:
                _, x, y, _ = v
                assert x % 3 == 0 and ans == (x // 3) ** 2 + y * y
            elif "$3z-" in st:
                _, x, y = v
                assert x % 2 == y % 4 == 0 and ans == y // 4
            else:
                x, y, _ = v
                assert x % 2 == y % 2 == 0 and ans == ((x // 2) ** 2 + (y // 2) ** 2)
        elif "i^" in st:
            a, e, *extra = v
            w = a * (1, 1j, -1, -1j)[e % 4]
            if "frac" in st:
                assert ans == (w / (1 + 1j)).real
            elif "虚部" in st:
                periods.add(e % 4)
                assert ans == w.imag
            else:
                assert ans == w.real - extra[0]
        elif "z_2" in st:
            _, a, _, b, *_ = v
            assert b > 0 and ans == Fraction(a, b)
            assert "非零" in item["steps"][-1]["action_zh"]
        elif "frac" in st:
            if len(v) == 4:
                _, a, _, b = v
                assert a == b and ans == Fraction(2 * a, 1 + a * a)
            else:
                a, b, _ = v
                if "实部" in st:
                    assert ans == Fraction(a + b, 2)
                else:
                    signs.add((ans > 0) - (ans < 0))
                    assert ans == Fraction(b - a, 2)
            assert "共轭" in item["steps"][-1]["action_zh"]
        elif len(v) == 2:
            a, b = v
            assert ans == a * b + 1
            _assert_choice_diagnoses(
                item,
                {
                    str(1 - a * b): "sign_inversion",
                    str(b - a): "hm_complex_imag_part_with_i",
                    str(a + b + 1): "formula_misapplied",
                },
            )
        else:
            _, a, _, b = v
            assert ans == 1 - a * b
    assert powers == periods == set(range(4)) and signs == {-1, 0, 1}


def test_senior_u06_checkpoint_division_is_reversible_for_either_sign():
    from fractions import Fraction

    from deeptutor.learning.atlas.kc_templates import fmt_frac

    for unseen in (False, True):
        signs = set()
        for card in _checkpoints("h_math.u06.t04.s2", unseen):
            assert all(z == e for z, e, _ in card.distractors)
            assert "共轭" not in card.stem_zh and "conjugate" not in card.stem_en
            assert "非零" in card.explanation_zh and "nonzero" in card.explanation_en
            expr = re.search(r"\$([^$]+)\$", card.stem_zh)[1]
            assert expr in card.stem_en
            match = re.fullmatch(r"\\frac\{(\d+)([+-])(\d+)i\}\{1([+-])(\d*)i\}", expr)
            a = int(match[1])
            b = int(match[2] + match[3])
            d = int(match[4] + (match[5] or "1"))
            signs.add(d)
            x = Fraction(a + b * d, 1 + d * d)
            y = Fraction(b - a * d, 1 + d * d)
            assert x - y * d == a and x * d + y == b
            if unseen:
                assert x * y != 0
                value = fmt_frac(x) + ("+" if y > 0 else "") + fmt_frac(y) + "i"
            else:
                assert (x == 0) != (y == 0)
                value = str(x) if y == 0 else f"{y}i"
            assert card.correct_zh == card.correct_en == f"${value}$"
        assert signs == ({-2, 2} if unseen else {-1, 1})


def test_junior_u06_direct_congruence_criteria_and_measurable_baselines():
    criteria = set()
    common = set()
    for item in _unit_questions(_J, 6, *[f"t05.s{i}" for i in range(1, 5)]):
        _assert_margin(_J, item)
        _assert_no_length_cue(item)
        st = item["stem_zh"]
        ans = item["final_answer"]
        v = list(map(int, re.findall(r"\d+", st)))
        kind = item["sub_kc_id"][-6:]
        transfer = item["problem_id"].endswith("transfer")
        if ".boss06" in item["problem_id"]:
            assert "依次" in st and "垂直" in st and "依次共线" in st
            a, b, _ = item["steps"]
            assert int(a["options"][a["expected_answer"]]) == 2 * v[0]
            assert int(b["options"][b["expected_answer"]]) == 90
            assert int(ans) == (v[0] * v[1] if "面积" in st else v[1])
        elif kind == "t05.s1" and not transfer:
            assert set(item["steps"][-1]["options"].values()) == {
                "边边边",
                "边角边",
                "角边角",
                "角角边",
            }
            criteria.add(ans)
            a, b, c = v
            if "三边" in st:
                assert 0 < a < b < c < a + b and ans == "边边边"
            elif "两边" in st:
                assert 0 < a < b and 0 < c < 180 and "夹角" in st and ans == "边角边"
            else:
                assert min(a, b, c) > 0 and a + b < 180
                assert ans == ("角边角" if "夹边" in st else "角角边")
        elif kind == "t05.s1":
            assert ans == "对应角" and "放大" in item["steps"][-1]["action_zh"]
        elif kind == "t05.s2" and not transfer:
            assert "两侧" in st and "公共" in st
            edge = re.search(r"直线 \$([ABC]{2})\$", st)[1]
            common.add(edge)
            assert ans == f"${edge}={edge}$"
        elif kind in ("t05.s2", "t05.s4") and transfer:
            assert "交于" in st
            assert "内部" in st and "不同直线" in st
            assert ans == ("对顶角相等" if "夹角" in st else str(v[-1]))
        elif kind == "t05.s3" and not transfer:
            assert "AM=NB" in st
            assert int(ans) == sum(v)
            a, b = v
            _assert_choice_diagnoses(
                item,
                {
                    str(b - a): "jm_seg_point_order_omit",
                    str(b): "coefficient_dropped",
                    str(2 * a + b): "formula_misapplied",
                },
            )
        elif kind == "t05.s3":
            assert "BOC" in st
            assert "两侧" in st and 0 < v[1] < v[0] < 180 and int(ans) == v[0] - v[1]
        else:
            assert "依次" in st and "隔水" in st and "DM=" in st and int(ans) == sum(v)
            a, b = v
            _assert_choice_diagnoses(
                item,
                {
                    str(a - b): "jm_seg_point_order_omit",
                    str(a): "coefficient_dropped",
                    str(2 * a): "jm_perp_bisector_vs_midline",
                },
            )
    assert criteria == {"边边边", "边角边", "角边角", "角角边"}
    assert common == {"AB", "BC", "AC"}


def test_junior_u06_checkpoints_distinguish_ssa_and_shared_sides():
    for unseen in (False, True):
        numbers = set()
        for card in _checkpoints("j_math.m5.k2", unseen):
            assert card.correct_en == card.correct_zh
            assert all(zh == en and "AS" not in en for zh, en, _ in card.distractors)
            options = re.findall(r"\((\d)\)\\;([^$]+)", card.stem_zh)
            assert len(options) == 4
            index = int(card.correct_zh[2])
            numbers.add(index)
            assert options[index - 1][1] == (
                r"\angle C=\angle F" if unseen else r"\angle B=\angle E"
            )
            assert options == re.findall(r"\((\d)\)\\;([^$]+)", card.stem_en)
            if not unseen:
                assert "5<7<10" in card.explanation_zh and "HL" in card.explanation_en
        assert numbers == {1, 2, 3, 4}
        criteria = set()
        for card in _checkpoints("j_math.u06.t05.s2", unseen):
            assert card.correct_zh == card.correct_en
            assert all(z == e for z, e, _ in card.distractors)
            if unseen:
                assert "内部" in card.stem_zh and "interior" in card.stem_en
                assert card.correct_zh == r"$\triangle DOC,\ \mathrm{SAS}$"
                assert r"\angle AOB=\angle DOC" in card.explanation_en
            else:
                key = re.search(r"mathrm\{(\w+)\}", card.correct_zh)[1]
                criteria.add(key)
                assert "BC=CB" in card.explanation_zh
                assert {"SSS": "AC=DB", "SAS": "AB=DC", "ASA": r"\angle ABC", "AAS": r"\angle A="}[
                    key
                ] in card.stem_zh
                assert (
                    card.stem_zh.count(r"\angle") == {"SSS": 0, "SAS": 2, "ASA": 4, "AAS": 4}[key]
                )
        if not unseen:
            assert criteria == {"SSS", "SAS", "ASA", "AAS"}


def test_senior_u06_conjugate_pairs_loci_and_nonreal_cube_roots():
    from fractions import Fraction

    signs = set()
    for item in _unit_questions(_H, 6, *[f"t05.s{j}" for j in range(1, 5)]):
        st = item["stem_zh"]
        ans = item["final_answer"]
        v = list(map(int, re.findall(r"\d+", st)))
        action = item["steps"][-1]["action_zh"]
        _assert_margin(_H, item)
        _assert_no_length_cue(item)
        if ".boss05" in item["problem_id"]:
            _, _, a, b, *_ = v
            x, y, _ = item["steps"]
            assert int(x["options"][x["expected_answer"]]) == -b
            assert int(y["options"][y["expected_answer"]]) == -2 * a
            assert int(ans) == (a * a + b * b if "常数项" in st else 2 * (a * a - b * b))
        elif "omega" in st:
            assert "非实" in st or r"\omega\ne1" in st
            assert "立方差" in action or "三次" in action
            if "非实" in st:
                a, _, p, q, b, power = v
                assert power == 2 and int(ans) == b**power
            elif "^{" in st:
                a, p, q = re.findall(r"\$(\d+)\\omega\^\{(\d+)\}.*\^\{(\d+)\}", st)[0]
                assert int(ans) == -int(a)
            else:
                _, _, _, a, _, b = v
                assert int(ans) == b - a
                continue
            assert {int(p) % 3, int(q) % 3} == {1, 2}
        elif "lvert" in st:
            if "最远" in st:
                c, r, m = v
                assert int(ans) == c + m + r and f"取 $z={c + r}i$" in action
            elif "最小" in st:
                a, b = v
                assert a != b and Fraction(ans) == (a + b) / 2 and "取 $z=" in action
            else:
                a, b = v
                assert Fraction(ans) == (a - b) / 2
        elif "两个复根" in st:
            a, _, s, _ = v
            b = int(s**0.5)
            assert b * b == s and ans == rf"${a}\pm {b}i$"
        elif "另一个根" in st:
            assert "实系数" in st
            a, b = v
            assert ans == f"$-{a}-{b}i$"
        elif "虚部为正" in st:
            _, a, b, _ = v
            assert 4 * int(ans) ** 2 == 4 * b - a * a and int(ans) > 0
        else:
            assert "实系数" in st
            z = complex(
                re.search(r"根(?:为)? \$([^$]+)\$", st)[1].replace(" ", "").replace("i", "j")
            )
            a, b = int(z.real), int(z.imag)
            assert b
            p, q = -2 * a, a * a + b * b
            assert z * z + p * z + q == 0
            if "先求" in st:
                signs.add((p > 0) - (p < 0))
                s1, s2 = item["steps"]
                assert int(s1["expected_answer"]) == p and int(ans) == q
                assert "积" in s2["hints"][1]["prompt_zh"]
                _assert_numeric_diagnoses(
                    item,
                    {
                        a * a - b * b: "hm_complex_i_power_cycle",
                        p: "formula_misapplied",
                        2 * q: "hm_complex_mod_vs_square",
                    },
                )
            else:
                assert int(ans) == (q if "求 $q$" in st else p)
    assert signs == {-1, 0, 1}


def test_junior_u06_right_triangles_and_ray_intersections():
    positions = set()
    gaps = set()
    criteria = set()
    matches = set()
    for item in _unit_questions(_J, 6, "t06.s1", "t06.s2", "t06.s3"):
        _assert_margin(_J, item)
        _assert_no_length_cue(item)
        st, ans = item["stem_zh"], item["final_answer"]
        v = list(map(int, re.findall(r"\d+", st)))
        if ".boss07" in item["problem_id"]:
            length, theta, r = v
            assert theta == 30 and length % 2 == 0
            h = length // 2
            a, b, _ = item["steps"]
            assert int(a["options"][a["expected_answer"]]) == h
            assert int(b["options"][b["expected_answer"]]) == r - h
            if "改为" in st:
                assert "AP=AH" in st and int(ans) == 1
            else:
                assert "不含" in st and "端点" in st
                gaps.add(((r > h) - (r < h), (r > length) - (r < length)))
                # Compare both roots OH ± HP with the open end of the ray.
                delta = r * r - h * h
                expected = 0 if delta < 0 else 1 + int(0 < delta < length * length - h * h)
                assert int(ans) == expected
                if r == length:
                    assert "舍去" in item["steps"][-1]["action_zh"]
        elif "直接" in st:
            criteria.add(ans)
            if "斜边" in st:
                assert v[0] > v[1] > 0 and ans == "HL"
            elif "两条直角边" in st:
                assert min(v) > 0 and ans == "SAS"
            else:
                assert 0 < v[0] < 90 and ans == ("ASA" if "夹边" in st else "AAS")
        elif "对应边" in st:
            assert "依次" in st and "两侧" in st and v[0] < v[1]
            target = re.search(r"\$([ABO]{2})\$ 的对应边", st)[1]
            assert ans == {"AB": "$CD$", "AO": "$CO$", "BO": "$DO$"}[target]
            matches.add(target)
        elif "底边" in st:
            x, y, z = v
            n = 0 if x + y <= z else 1 if "上方" in st else 2
            assert ans == str(n)
            positions.add(n)
            if x + y == z:
                assert "共线" in item["steps"][-1]["action_zh"]
        elif "AOB" in st:
            assert "同侧" in st and "两侧" in st and v == [90, 2, 3] and ans == "2"
        elif "斜边来比较" in st:
            assert ans == "$AB$"
        else:
            assert "圆" in st and ans == "$B,3$"
    assert criteria == {"SAS", "HL", "ASA", "AAS"}
    assert matches == {"AB", "AO", "BO"} and positions == {0, 1, 2}
    assert gaps == {(-1, -1), (0, -1), (1, -1), (1, 0), (1, 1)}


def test_senior_u06_argument_axes_rotation_scale_and_chord_distance():
    from fractions import Fraction

    turns = set()
    scales = set()
    zero_checked = False
    args = [r"0", r"\pi/4", r"\pi/2", r"3\pi/4", r"\pi", r"5\pi/4", r"3\pi/2", r"7\pi/4"]
    directions = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1)]
    for item in _unit_questions(_H, 6, "t06.s1", "t06.s2", "t06.s3"):
        _assert_margin(_H, item)
        _assert_no_length_cue(item)
        st, ans = item["stem_zh"], item["final_answer"]
        a = item["steps"][0]
        why = item["steps"][-1]["action_zh"]
        if "零复数" in a["prompt_zh"] and "非零复数" not in a["prompt_zh"]:
            assert "辐角" in a["prompt_zh"] and a["options"][a["expected_answer"]] == "任意实数"
            zero_checked = True
        v = list(map(int, re.findall(r"\d+", st)))
        if ".boss02" in item["problem_id"]:
            a, b, _ = item["steps"]
            if "距离" in st:
                n, k = v[:2]
                scales.add(k)
                assert int(ans) == n * n * (1 + k * k + k**4)
            else:
                n, k = v[0], 1
                assert Fraction(ans) == -n / 2
            assert int(a["options"][a["expected_answer"]]) == k
            assert Fraction(b["options"][b["expected_answer"]]) == n * k / 2
        elif "theta" in st:
            assert r"0\le\theta<2\pi" in st
            z = complex(re.search(r"z=([^$]+)\$", st)[1].replace("i", "j"))
            direction = tuple(int((x > 0) - (x < 0)) for x in (z.real, z.imag))
            j = directions.index(direction)
            turns.add(j)
            size = str(int(max(abs(z.real), abs(z.imag)))) + (r"\sqrt2" if j % 2 else "")
            assert ans == rf"${size},\ {args[j]}$"
            assert len({text.split(",")[-1] for text in item["steps"][-1]["options"].values()}) >= 3
        elif "旋转" in st:
            n, m, theta = v
            assert theta == 90 and "原点" in st
            if "纵坐标" in st:
                assert int(ans) == -n
            else:
                z = (n - m * 1j) * (-2j) if "两倍" in st else (n + m * 1j) * 1j
                assert complex(ans.strip("$").replace("i", "j")) == z
        elif "两复数" in st:
            n, m = v[:2]
            assert "非零" in why and Fraction(ans) == Fraction(n, m)
        elif "z_2" in st:
            _, x, y, _, d, *_ = v
            assert "非零" in why and Fraction(ans) ** 2 * d * d == x * x + y * y
        elif "z^3" in st:
            assert int(ans) == -(v[0] ** 3)
        else:
            assert "实部" in st and int(ans) == -v[0]
    assert zero_checked and turns == set(range(8)) and scales == {1, 2, 3, 4}


def test_junior_u06_angle_bisectors_perpendicular_bisectors_and_loci():
    from fractions import Fraction

    axes = set()
    intersections = set()
    heights = set()
    for item in _unit_questions(_J, 6, *[f"t{t:02}.s{i}" for t in (7, 8) for i in (1, 2, 3)]):
        _assert_margin(_J, item)
        _assert_no_length_cue(item)
        st, ans = item["stem_zh"], item["final_answer"]
        v = list(map(int, re.findall(r"\d+", st)))
        if ".boss09" in item["problem_id"]:
            a, b, c = v
            assert a * a + b * b == c * c
            r = Fraction(a + b - c, 2)
            p, q, _ = item["steps"]
            assert int(p["options"][p["expected_answer"]]) == 3
            assert int(q["options"][q["expected_answer"]]) == a * b // 2
            assert Fraction(ans) == (r if "求内心" in st else c * r / 2)
        elif "PD" in st:
            assert "PD+PE" in st and "垂足" in st and int(ans) * 2 == v[-1]
        elif "AOP" in st:
            assert "内部" in st and 0 < 2 * int(ans) == v[-1] < 90
        elif "三角形面积" in st:
            a, b, h = v
            heights.add(h)
            # D lies on BC, so the sum of subareas must be possible for the given sides.
            assert "内部" in st and 0 < (a + b) * h <= a * b
            assert int(ans) * 2 == (a + b) * h
            _assert_numeric_diagnoses(
                item,
                {
                    (a + b) * h: "formula_misapplied",
                    a * h // 2: "coefficient_dropped",
                    a * b // 2: "jm_tri_alt_outside_miss",
                },
            )
        elif "尺规作角" in st:
            assert 2 * int(ans) == v[-1]
        elif "外部" in st:
            assert "所在直线" in st and ans == "旁心"
        elif "内心" in st:
            assert int(ans) == 3 * v[0]
        elif "对称轴" in st:
            axes.add(ans)
            x, y, t = v
            assert ans == str(4 if x == y and t == 90 else 2 if x == y or t == 90 else 0)
        elif "半径" in st:
            length, r = v
            num = 2 if 2 * r > length else int(2 * r == length)
            intersections.add(num)
            assert ans == f"{num}个，" + ("能" if num == 2 else "不能")
        elif "PQ" in st:
            assert "不同" in st and r"A\ne B" in st and ans == "垂直平分线"
        elif "外心" in st:
            assert int(ans) == 2 * v[0]
        else:
            assert "中垂线" in st and int(ans) == sum(v)
    assert heights == {1, 2} and axes == {"0", "2", "4"} and intersections == {0, 1, 2}


def test_junior_u06_reflection_fixed_points_and_reachable_shortest_paths():
    from fractions import Fraction

    lines = set()
    fixed = set()
    signs = set()
    sides = set()
    heights = set()
    for item in _unit_questions(_J, 6, "t09.s1", "t09.s2", "t09.s3", "t12.s3", "t12.s4"):
        _assert_margin(_J, item)
        _assert_no_length_cue(item)
        st, ans = item["stem_zh"], item["final_answer"]
        why = item["steps"][-1]["action_zh"]
        v = list(map(int, re.findall(r"-?\d+", st)))
        if ".boss10" in item["problem_id"]:
            _, h, x, b, *_ = v
            a, t, _ = item["steps"]
            assert min(h, b, x) > 0
            assert int(a["options"][a["expected_answer"]]) == -h
            assert Fraction(t["options"][t["expected_answer"]]) == Fraction(x * h, h + b)
            heights.add((h > b) - (h < b))
            if "最小" in st:
                assert "之间" in why and int(ans) ** 2 == x * x + (h + b) ** 2
            else:
                assert x == 2 * v[-1] and int(ans) == h + b
        elif "P(" in st and ans.startswith("$("):
            x, y = v
            axis = re.search(r"关于\s*(?:直线 )?\$([^$]+)\$", st)[1]
            lines.add(axis)
            p, q = {"x": (x, -y), "y": (-x, y), "y=x": (y, x), "y=-x": (-y, -x)}[axis]
            if (p, q) == (x, y):
                fixed.add(axis)
            assert ans == f"$({p},{q})$"
        elif "求 $a$" in st:
            x, _, y, _ = v
            assert int(ans) + x == -y and "代" in why
            signs.add(int(ans) > 0)
        elif "求 $b$" in st:
            assert 2 * Fraction(ans) - 3 == 2
        elif "y=-x" in st:
            assert ans == "$(-3,-2)$"
        elif "直线 $x=" in st:
            x, _, m = v
            assert x + int(ans) == 2 * m
        elif "关于 $y$ 轴" in st:
            assert int(ans) == -v[0]
        elif "PA+PB" in st:
            _, a, x, b = v
            assert a * b != 0 and int(ans) ** 2 == x * x + (abs(a) + abs(b)) ** 2
            sides.add(a * b > 0)
            assert ("异侧" if a * b < 0 else "同侧") in why and "线段" in why and "交点" in why
        elif "镜像" in st:
            assert int(ans) == 2 * v[0]
        elif "坐标" in st:
            _, width, _, y, x, b = v
            assert y < 0 < width < b and "允许" in st and "交点" in why
            assert (int(ans) - width) ** 2 == x * x + (b - y - width) ** 2
        else:
            assert "垂直" in st and ans == "沿过桥方向平移 $2$ 米"
    assert lines == fixed == {"x", "y", "y=x", "y=-x"}
    assert signs == sides == {True, False} and heights == {-1, 0, 1}


def test_bnu_senior_projects_all_three_modelling_chapters_and_advance_reading():
    from deeptutor.learning.atlas import load_edition_view

    volumes = load_edition_view(_H, "bnu_2019")["volumes"]
    assert [len(v["chapters"]) for v in volumes] == [8, 6, 7, 2]
    for volume in volumes:
        chapters = volume["chapters"]
        assert [c["chapter_id"] for c in chapters] == [
            f"ch{n:02}" for n in range(1, len(chapters) + 1)
        ]
    for volume, n, label in zip(volumes[:3], (8, 3, 4), "一二三", strict=True):
        assert volume["chapters"][n - 1]["title_zh"].endswith(f"数学建模活动（{label}）")
    positions = _edition_positions(_H, "bnu_2019")
    for tail, loc in {
        "u02.t10.s1": ("compulsory_1", "ch02"),
        "u03.t08.s2": ("compulsory_1", "ch05"),
        "u03.t10.s4": ("compulsory_1", "ch08"),
        "u08.t02.s1": ("compulsory_1", "ch06"),
        "u08.t07.s1": ("compulsory_1", "ch07"),
        "u04.t11.s3": ("compulsory_2", "ch01"),
        "u05.t07.s2": ("compulsory_2", "ch02"),
        "u05.t09.s3": ("compulsory_2", "ch03"),
        "u04.t11.s1": ("compulsory_2", "ch04"),
        "u10.t09.s1": ("selective_1", "ch01"),
        "u11.t01.s1": ("selective_1", "ch02"),
        "u09.t03.s1": ("selective_1", "ch03"),
        "u10.t09.s3": ("selective_1", "ch04"),
        "u14.t14.s3": ("selective_1", "ch07"),
        "u12.t01.s1": ("selective_2", "ch01"),
        "u13.t02.s2": ("selective_2", "ch02"),
    }.items():
        assert positions[f"h_math.{tail}"][:2] == loc, tail
    assert positions["h_math.u05.t07.s2"][2].startswith("先学和差公式")
    assert positions["h_math.u05.t10.s2"][2].startswith("先学辅助角")
    _check_prerequisite_labels(_H, positions)


def test_junior_u06_isosceles_constructions_filter_impossible_bases():
    from fractions import Fraction

    short_sides = set()
    apex = set()
    counts = set()
    for item in _unit_questions(_J, 6, *[f"t10.s{j}" for j in range(1, 5)]):
        _assert_margin(_J, item)
        _assert_no_length_cue(item)
        st = item["stem_zh"]
        ans = item["final_answer"]
        v = list(map(int, re.findall(r"\d+", st)))
        why = item["steps"][-1]["action_zh"]
        if ".boss05" in item["problem_id"]:
            a, b = v[:2]
            assert 0 < a < b < 2 * a
            r, t, _ = item["steps"]
            assert int(r["options"][r["expected_answer"]]) == b
            assert Fraction(t["options"][t["expected_answer"]]) == b / 2
            if "周长" in st:
                assert int(ans) == 3 * (a + b)
                assert str(2 * a + b) in why and str(a + 2 * b) in why
            else:
                assert "另给" not in st and "两侧" in st and "腰长" in st
                assert b * b > (a / 2) ** 2 and int(ans) == 2
        elif "顶角" in st and "底角的度数" in st:
            a = v[0]
            apex.add((a > 90) - (a < 90))
            assert 0 < a < 180 and a + 2 * int(ans) == 180
            assert all(0 < int(o) < 180 for o in item["steps"][-1]["options"].values())
        elif "求 $AC$" in st:
            assert 0 < v[0] < 90 and int(ans) == v[1]
        elif "BD=" in st:
            assert int(ans) == 2 * v[0] and "中线" in why
        elif "DE" in st:
            assert "内部" in st and int(ans) == v[0]
        elif "周长" in st:
            a, b = v
            short_sides.add((b > 2 * a) - (b < 2 * a))
            legal = {x * 2 + y for x, y in ((a, b), (b, a)) if 2 * x > y}
            assert int(ans) == sum(legal)
            if 2 * a == b:
                assert "共线" in why
        elif "若是底角" in st:
            assert int(ans) + 2 * v[0] == 180
        else:
            assert "中垂线" in why or "垂直平分线" in why
            assert v[0] > 0 and v[1] >= 0
            key = 0 if v[1] == 0 else 1 if "上方" in st else 2
            assert int(ans) == key
            counts.add(key)
    assert counts == {0, 1, 2} and short_sides == apex == {-1, 0, 1}


def test_junior_u06_checkpoint_collapsed_and_excluded_angle_cases():
    given = set()
    for unseen in (False, True):
        for card in _checkpoints("j_math.m5.k3", unseen):
            assert card.correct_zh == card.correct_en
            a = int(re.search(r"\d+", card.stem_zh)[0])
            given.add(a)
            base = {(180 - a) // 2}
            if a < 90:
                base.add(a)
            assert card.correct_zh.startswith(r"$\{")
            values = [
                frozenset(map(int, re.findall(r"\d+", value)))
                for value in [card.correct_zh, *[z for z, e, _ in card.distractors if z == e]]
            ]
            assert len(set(values)) == 4 and values[0] == base
            assert all(0 < n < 180 for option in values for n in option)
        for card in _checkpoints("j_math.u06.t10.s2", unseen):
            assert card.correct_zh == card.correct_en
            vals = list(map(int, re.findall(r"\d+", card.stem_zh)))
            choices = [
                tuple(map(int, re.findall(r"\d+", o)))
                for o in [card.correct_zh, *[z for z, e, _ in card.distractors if z == e]]
            ]
            assert len(set(choices)) == 4
            if unseen:
                assert choices[0] == (90 - vals[0], 90)
                assert "中点" in card.stem_zh and "midpoint" in card.stem_en
            else:
                assert choices[0] == (vals[0] // 2, 90)
                assert "平分" in card.stem_zh and "bisect" in card.stem_en
    assert {50, 60, 90, 110} <= given


def test_junior_u06_equilateral_half_sides_and_directed_rotations():
    types = set()
    for item in _unit_questions(_J, 6, "t11.s1", "t11.s2", "t11.s3"):
        _assert_margin(_J, item)
        _assert_no_length_cue(item)
        st = item["stem_zh"]
        ans = int(item["final_answer"])
        v = list(map(int, re.findall(r"\d+", st)))
        why = item["steps"][-1]["action_zh"]
        if ".boss08" in item["problem_id"]:
            a, t, _ = item["steps"]
            n, angle, m = v
            assert "同一次" in st and r"P\ne A" in st
            assert angle == int(a["options"][a["expected_answer"]]) == 60
            assert 2 * int(t["options"][t["expected_answer"]]) == n
            assert ans == (n * 3 if "周长" in st else n // 2) + m and "旋转" in why
        elif "腰长" in st:
            types.add("底角" if "底角" in st else "顶角")
            assert v[0] == 60 and ans == 3 * v[1]
            assert "等边" in why or "三边全等长" in why
        elif "中线" in st:
            assert ans == 30
        elif "斜坡" in st:
            assert "笔直" in st and v[0] == 30 and ans == 2 * v[1]
        elif "直角三角形" in st:
            assert v[:2] == [90, 30] and ans * 2 == v[2]
        elif "锐夹角" in st:
            assert "同一方向" in st and "不共线" in st and ans == 60
        else:
            angle, ab, c = v
            assert "同一次" in st and angle == 60 and "不共线" in st
            assert ans + c == ab
            _assert_choice_diagnoses(
                item,
                {
                    str(ab): "coefficient_dropped",
                    str(ab + c): "jm_transposition_no_flip",
                    str(c): "formula_misapplied",
                },
            )
    assert types == {"顶角", "底角"}


def test_junior_u06_segment_substitution_and_realizable_integer_medians():
    ends = set()
    for item in _unit_questions(_J, 6, "t12.s1", "t12.s2"):
        _assert_margin(_J, item)
        _assert_no_length_cue(item)
        st, why = item["stem_zh"], item["steps"][-1]["action_zh"]
        v = list(map(int, re.findall(r"\d+", st)))
        ans = int(item["final_answer"])
        if "截取" in st:
            assert len(v) == 3 and "内部" in st
            a, b, c = v
            assert 0 < b < a and a - b < c < a + b and "内部" in st and "平分" in st
            assert "DE=CE" in why and ans == a - b + c
            _assert_choice_diagnoses(
                item,
                {
                    str(a + b + c): "jm_seg_point_order_omit",
                    str(c): "coefficient_dropped",
                    str(a - b): "formula_misapplied",
                },
            )
        elif "中线" in st:
            a, b = v[:2]
            assert 0 < a < b and b - a < 2 * ans < a + b
            assert "反过来" in why and "中点" in why
            if "最大" in st:
                ends.add((a + b) % 2)
                assert 2 * (ans + 1) >= a + b
            else:
                assert "最小" in st and 2 * (ans - 1) <= b - a
        else:
            assert "延长" in st and "之间" in why and ans == sum(v)
    assert ends == {0, 1}


@pytest.mark.parametrize(
    ("mode", "t"),
    [("ssa_counter", t) for t in (0, 8, 9, 79, 80, 90)] + [("general_path", 45), ("rotation", 60)],
)
def test_junior_congruence_lab_excludes_the_ray_endpoint_and_resets_both_inputs(mode, t):
    tid = "math_cong_transform_v1"
    for lang in ("zh", "en"):
        markup = render_visualizer_template(tid, params={"mode": mode, "rot": t}, lang=lang)
        slider = _kit_attrs(markup, "cg-rot")
        assert [int(slider[k]) for k in ("min", "max", "value")] == [0, 90, t]
        assert int(slider.get("step", "1")) == 1
        assert f'data-val="{mode}" aria-pressed="true"' in markup
        assert f'var start={{"mode":"{mode}","t":{t}}}' in markup
        assert "mode=start.mode;slider.value=String(start.t);draw()" in markup
        for model, group in zip(
            ("ssa_counter", "general_path", "rotation"), ("ssa", "path", "rot"), strict=True
        ):
            display = "inline" if model == mode else "none"
            assert _kit_attrs(markup, "cg-g-" + group)["style"] == f"display:{display}"
        # A=(286,143), B=(142,251). The base ray contains x>142 only.
        hits, _ = json.JSONDecoder().raw_decode(markup.split(",hits=", 1)[1])
        assert len(hits) == 91
        for radius, xs in enumerate(hits, 100):
            count = 0 if radius < 108 else 2 if 108 < radius < 180 else 1
            assert len(set(xs)) == len(xs) == count
            assert all(x > 142 and math.isclose(math.hypot(x - 286, 108), radius) for x in xs)
            if count == 2:
                assert xs[0] > 286 > xs[1] and math.isclose(sum(xs), 572)
        assert "px=304+4*(t-45)" in markup and "PA + PB = A′B" in markup
        assert 'transform="rotate(' + str(t) + ' 320 200)"' in markup
        assert all(
            "class=" in tag or "fill=" in tag for tag in re.findall(r"<text\b[^>]*>", markup)
        )
        if lang == "en":
            copy = _check_kit_copy(_J, tid, markup)
            assert len(copy["terms"]["ssa"]) == 5
            assert "degenerate" in copy["terms"]["ssa"][3]
            assert "A′B" in copy["terms"]["best"]


def test_sujiao_senior_separates_models_lines_circles_and_conics():
    from deeptutor.learning.atlas import load_edition_view

    volumes = load_edition_view(_H, "sujiao_2019")["volumes"]
    assert [len(v["chapters"]) for v in volumes] == [8, 7, 5, 4]
    for pair, total in ((volumes[:2], 15), (volumes[2:], 9)):
        assert [c["chapter_id"] for v in pair for c in v["chapters"]] == [
            f"ch{n:02}" for n in range(1, total + 1)
        ]
    positions = _edition_positions(_H, "sujiao_2019")
    for tail, loc in {
        "u03.t03.s1": ("compulsory_1", "ch04"),
        "u02.t03.s1": ("compulsory_1", "ch05"),
        "u02.t10.s1": ("compulsory_1", "ch06"),
        "u04.t11.s3": ("compulsory_1", "ch07"),
        "u02.t10.s3": ("compulsory_1", "ch08"),
        "u03.t09.s2": ("compulsory_1", "ch08"),
        "u04.t11.s1": ("compulsory_2", "ch10"),
        "u05.t09.s1": ("compulsory_2", "ch11"),
        "u06.t03.s1": ("compulsory_2", "ch12"),
        "u08.t06.s2": ("compulsory_2", "ch15"),
        "u10.t04.s2": ("selective_1", "ch01"),
        "u10.t05.s1": ("selective_1", "ch02"),
        "u11.t01.s1": ("selective_1", "ch03"),
        "u12.t02.s1": ("selective_1", "ch04"),
        "u13.t02.s1": ("selective_1", "ch05"),
        "u09.t02.s1": ("selective_2", "ch06"),
        "u14.t14.s2": ("selective_2", "ch08"),
        "u14.t14.s3": ("selective_2", "ch09"),
    }.items():
        assert positions[f"h_math.{tail}"][:2] == loc, tail
    assert positions["h_math.u03.t03.s1"][2].startswith("先学指数函数")
    assert positions["h_math.u06.t04.s1"][2].startswith("先学共轭与模")
    _check_prerequisite_labels(_H, positions)


def test_junior_u07_product_quotient_and_power_exponents():
    seen = Counter()
    squares = set()
    for item in _unit_questions(_J, 7, "t01.s1", "t01.s2", "t01.s3"):
        st = item["stem_zh"]
        ans = int(item["final_answer"])
        nums = list(map(int, re.findall(r"\d+", st)))
        _assert_no_length_cue(item)
        _assert_margin(_J, item)
        if ".boss01" in item["problem_id"]:
            m, k, p, n, outer, q = nums[1:7]
            assert m == n and p % 2 == 0 and q == p + m and outer == 3
            a, b, c = item["steps"]
            assert int(a["options"][a["expected_answer"]]) == p + 3 * m
            assert int(b["options"][b["expected_answer"]]) == p + 3 * m - q == 2 * m
            if r"M\cdot" in st:
                assert ans == k**3 + k**2
            else:
                assert ans == k**2
                squares.add(ans)
                _assert_all_diagnoses(
                    item,
                    {
                        str(k**3): "formula_misapplied",
                        str(2 * k): "jm_pow_add_vs_mul",
                        str(-(k**2)): "jm_pow_neg_base_paren",
                    },
                )
            seen["composition"] += 1
        elif r"\cdot x" in st:
            m, n, p = nums
            assert ans == m * n + p
            _assert_all_diagnoses(
                item,
                {
                    str(m * n * p): "jm_pow_add_vs_mul",
                    str(m * n): "formula_misapplied",
                    str(m * n - p): "sign_inversion",
                },
            )
            seen["product"] += 1
        elif "(-x)" in st:
            m, n, p = nums[1:]
            assert m % 2 and ans == m + n - p and r"x\ne0" in st
            _assert_all_diagnoses(
                item,
                {
                    m * n - p: "jm_pow_add_vs_mul",
                    m + n: "formula_misapplied",
                    m + n + p: "sign_inversion",
                },
            )
            seen["quotient"] += 1
        elif "正整数" in st:
            m, n = nums[:2]
            assert "(-a^m)^2" in st and ans == m * m * n
            _assert_all_diagnoses(
                item,
                {
                    m * n: "jm_pow_add_vs_mul",
                    m * n * n: "formula_misapplied",
                    -m * m * n: "jm_pow_neg_base_paren",
                },
            )
            seen["substitution"] += 1
        else:
            if "(ab)" in st:
                assert ans == 3 - 2 and r"a\ne0" in st
            elif "(b-a)" in st:
                assert ans == (-2) ** 4 // 2**3
            else:
                assert ans == 2**5 // 4**2
            seen["transfer"] += 1
    assert len(squares) >= 8
    assert seen == {
        "composition": 41,
        "product": 72,
        "quotient": 54,
        "substitution": 72,
        "transfer": 3,
    }


def test_junior_u07_zero_exponent_and_order_of_magnitude_without_tiny_choices():
    from fractions import Fraction

    seen = Counter()
    positions = set()
    for item in _unit_questions(_J, 7, "t02.s1", "t02.s2", "t02.s3"):
        _assert_margin(_J, item)
        _assert_no_length_cue(item)
        stem = item["stem_zh"]
        q = _rational_option(item["final_answer"])
        nums = list(map(int, re.findall(r"\d+", stem)))
        if ".boss02" in item["problem_id"]:
            a, _, n, b, _, m = nums[:6]
            assert a < b and n == m and "微米" in stem
            target = [a * 10 ** (6 - n), (b - a if "相差" in stem else a + b) * 10 ** (6 - n)]
            for step, val in zip(item["steps"][:2], target, strict=True):
                assert "微米" in step["prompt_zh"]
                assert _rational_option(step["options"][step["expected_answer"]]) == val
                other = [
                    _rational_option(v)
                    for k, v in step["options"].items()
                    if k != step["expected_answer"]
                ]
                assert len(set(other)) == 3 and all(abs(v - val) > max(val, 1) / 100 for v in other)
            assert q == (Fraction(b - a, 10 ** (n - 3)) if "相差" in stem else Fraction(a + b, 10))
            seen["wire"] += 1
        elif "应排除" in stem:
            v = nums[0]
            assert q == v
            _assert_all_diagnoses(
                item,
                {
                    str(-v): "sign_inversion",
                    "0": "jm_zero_neg_exp_base_zero",
                    "1": "formula_misapplied",
                },
            )
            seen["excluded"] += 1
        elif r"\lvert-" in stem:
            a, b, exp, one, c, last = nums
            assert exp == 0 and a == b > 0 and c > 0 and last == 1
            assert q == a + 1 - c
            _assert_all_diagnoses(
                item,
                {
                    a - c: "jm_zero_neg_exp_base_zero",
                    a + c + 1: "sign_inversion",
                    1 - a - c: "jm_abs_neg_sign_drop",
                },
            )
            seen["mixed"] += 1
        elif "小数" in stem:
            raw = re.search(r"0\.\d+", stem)[0]
            shift = next(i for i, d in enumerate(raw[2:], 1) if d != "0")
            coef = Fraction(raw) * 10**shift
            assert 1 <= coef < 10 and q == coef + shift
            _assert_numeric_diagnoses(
                item,
                {
                    coef + shift + 1: "jm_sci_notation_mantissa",
                    coef: "formula_misapplied",
                    coef - shift: "sign_inversion",
                },
            )
            positions.add(shift)
            seen["notation"] += 1
        else:
            if "a=2" in stem:
                assert q == Fraction(1, 4)
            elif r"\lvert" in stem:
                assert q == 3
            else:
                assert q == 1
            seen["transfer"] += 1
    assert len(positions) >= 4
    assert seen == {"wire": 41, "excluded": 24, "mixed": 72, "notation": 16, "transfer": 3}


def test_senior_u07_axial_sections_and_positive_slant_heights():
    from math import isqrt

    seen = Counter()
    for item in _unit_questions(_H, 7, "t01.s1", "t02.s1"):
        if ".boss" in item["problem_id"]:
            continue
        st = item["stem_zh"]
        ans = item["final_answer"]
        ns = list(map(int, re.findall(r"\d+", st)))
        _assert_no_length_cue(item)
        _assert_margin(_H, item)
        if "绕" in st:
            r, h, axis = ns
            assert h == axis and r != h and min(r, h) > 0
            assert ans == f"半径为 ${r}$、高为 ${h}$ 的圆柱"
            seen["turn"] += 1
        elif "轴截面" in st:
            if "圆柱" in st:
                r, h = ns
                assert r > 0 and h > 0
                assert ans == f"相邻边长为 ${2 * r}$ 与 ${h}$ 的矩形"
                assert all(
                    len(re.findall(r"\d+", o)) == 2 for o in item["steps"][1]["options"].values()
                )
                seen["cylinder"] += 1
            else:
                d, slant = ns
                assert slant > d // 2 and 4 * int(ans) ** 2 == 4 * slant * slant - d * d
                seen["cone"] += 1
        elif "圆台" in st:
            r, b, z = ns
            assert b > r > 0
            if "侧面积" in st:
                assert z > b - r and int(ans) == (r + b) * z
                assert "半径差" in item["steps"][-1]["action_zh"]
                seen["lateral"] += 1
            else:
                assert z > 0 and int(ans) ** 2 == (b - r) ** 2 + z**2
                seen["slant"] += 1
        else:
            assert "全面积" in st
            r, h = ns
            slant = isqrt(r * r + h * h)
            assert slant * slant == r * r + h * h and slant > h > 0 and int(ans) == r * (r + slant)
            seen["total"] += 1
    assert seen == {"turn": 31, "cylinder": 16, "cone": 1, "lateral": 31, "slant": 17, "total": 31}


def test_senior_u07_frustum_volume_sector_arc_and_tetrahedron_altitudes():
    from fractions import Fraction
    from math import isqrt

    counts = Counter()
    angles = set()
    scales = set()
    for item in _unit_questions(_H, 7, "t02.s2", "t02.s3"):
        _assert_no_length_cue(item)
        _assert_margin(_H, item)
        st = item["stem_zh"]
        nums = list(map(int, re.findall(r"\d+", st)))
        v = Fraction(item["final_answer"])
        act = item["steps"][-1]["action_zh"]
        if "圆锥" in st:
            r, slant = nums
            assert 0 < r < slant and 0 < v < 360
            assert v * slant == 360 * r and "弧长" in act
            angles.add(v)
            counts["sector"] += 1
        elif "棱台" in st:
            if "边长比" in st:
                one, k, a, h = nums
                assert one == 1 and k > one and "对应" in st
                b = k**2 * a
                scales.add(k)
                counts["similar"] += 1
            else:
                a, b, h = nums
                counts["areas"] += 1
            x = isqrt(a * b)
            assert b > a > 0 and x * x == a * b
            assert 3 * v == h * (a + b + x)
            assert a * h < v < b * h
            wrong = item["steps"][-1]
            val = str(Fraction(h * (a + b), 3))
            if wrong["options"]:
                val = next(k for k, t in wrong["options"].items() if t == val)
            assert wrong["distractor_misconceptions"][val] == "hm_solid_cone_frustum_slant"
        elif "长方体" in st:
            x, y, h = map(int, re.search(r"长为 \$(\d+),(\d+),(\d+)\$", st).groups())
            assert min(x, y, h) > 0 and 6 * v == x * y * h
            counts["orthogonal"] += 1
        elif "正方体" in st:
            side = nums[0]
            assert 6 * (side**3 - v) == side**3
            counts["cut"] += 1
        else:
            area, h, new_area = nums
            assert "距离" in st and min(area, new_area, h) > 0
            assert area * h == v * new_area and v != h
            assert "垂直" in act
            counts["base"] += 1
    assert len(angles) >= 5 and len(scales) >= 3
    assert counts == {
        "areas": 73,
        "similar": 31,
        "sector": 31,
        "orthogonal": 17,
        "cut": 31,
        "base": 31,
    }


def test_senior_u07_solids_checkpoints_use_the_right_height_and_radius():
    from math import isqrt

    seen = Counter()
    for unseen in (False, True):
        for card in _checkpoints("h_math.m7.k1", unseen):
            st = card.stem_zh
            assert card.correct_zh == card.correct_en
            wrong = {code: txt for txt, en, code in card.distractors if txt == en}
            values = list(map(int, re.findall(r"\d+", card.correct_zh)))
            ns = list(map(int, re.findall(r"\d+", st)))
            if "棱台" in st:
                a, b, h = ns
                mean = isqrt(a * b)
                assert unseen and mean**2 == a * b and 0 < a < b
                assert 3 * values[0] == h * (a + b + mean)
                assert _rational_option(wrong["hm_solid_cone_frustum_slant"]) * 3 == h * (a + b)
                assert a * h < values[0] < b * h
                seen["frustum"] += 1
            elif "长方体" in st:
                x, y, z = ns
                d2 = x * x + y * y + z * z
                assert values == [d2] and "直径" in card.explanation_zh
                assert wrong["hm_circum_sphere_center_err"] == rf"${4 * d2}\pi$"
                seen["diagonal"] += 1
            elif "圆锥" in st:
                r, h = ns
                slant = isqrt(r * r + h * h)
                assert slant > h and slant * slant == r * r + h * h
                assert values == [r * slant, r * r * h // 3]
                assert list(map(int, re.findall(r"\d+", wrong["hm_solid_cone_frustum_slant"]))) == [
                    r * h,
                    values[1],
                ]
                seen["cone"] += 1
            else:
                (r,) = ns
                assert "球" in st and values == [4 * r * r, 4 * r**3 // 3]
                assert "hm_solid_cone_frustum_slant" not in wrong
                seen["sphere"] += 1
    assert set(seen) == {"frustum", "diagonal", "cone", "sphere"} and min(seen.values()) >= 3


def test_senior_u07_sector_and_frustum_checkpoints_derive_the_missing_factor():
    from math import isqrt

    angles = set()
    ratios = set()
    for unseen in (False, True):
        for card in _checkpoints("h_math.u07.t02.s2", unseen):
            assert card.correct_zh == card.correct_en
            wrong = {m: txt for txt, english, m in card.distractors if txt == english}
            if unseen:
                a, b, h = map(int, re.findall(r"\d+", card.stem_zh))
                assert 0 < a < b and h > 0 and r"\sqrt" not in card.stem_zh + card.stem_en
                g = isqrt(a * b)
                assert g * g == a * b and _rational_option(card.correct_zh) * 3 == h * (a + b + g)
                assert _rational_option(wrong["hm_solid_cone_frustum_slant"]) * 3 == h * (a + b)
                ratios.add(b / a)
            else:
                r, h = map(int, re.findall(r"\d+", card.stem_zh))
                radical = r"\sqrt" in card.stem_zh
                h2 = h if radical else h * h
                slant = isqrt(r * r + h2)
                assert r > 0 and h > 0 and slant * slant == r * r + h2
                area, angle = map(int, re.findall(r"\d+", card.correct_zh))
                assert area == r * slant and slant * angle == 360 * r and 0 < angle < 360
                assert "弧长" in card.explanation_zh and "arc" in card.explanation_en
                assert list(map(int, re.findall(r"\d+", wrong["hm_solid_cone_frustum_slant"]))) == (
                    [r, h, angle] if radical else [r * h, angle]
                )
                angles.add(angle)
    assert len(angles) >= 3 and len(ratios) >= 2


def test_senior_u07_oblique_projection_separates_lengths_from_area_and_perimeter():
    from fractions import Fraction

    angles = set()
    counts = Counter()
    for item in _unit_questions(_H, 7, "t01.s2", "t01.s3"):
        st = item["stem_zh"]
        q = Fraction(item["final_answer"])
        ns = list(map(int, re.findall(r"\d+", st)))
        _assert_margin(_H, item)
        _assert_no_length_cue(item)
        a, b, *tail = item["steps"]
        if ".boss01" in item["problem_id"]:
            x, y, deg, h = ns
            assert 0 < deg < 180 and deg in {45, 135}
            assert int(a["options"][a["expected_answer"]]) == 2 * y
            if "棱长之和" in st:
                assert "周长" in b["prompt_zh"]
                assert int(b["options"][b["expected_answer"]]) == 2 * (x + 2 * y)
                assert q == 4 * (x + 2 * y + h)
            else:
                assert int(b["options"][b["expected_answer"]]) == 2 * x * y
                assert q == 2 * x * y * h
            counts["box"] += 1
        elif "原图面积" in st or "原矩形面积" in st:
            assert "斜二测" in st and "水平" in st
            x, y, deg = ns
            assert deg in {45, 135}
            angles.add(deg)
            assert q == 2 * x * y
            _assert_choice_diagnoses(
                item,
                {
                    str(x * y): "hm_oblique_draw_area_ratio",
                    str(Fraction(x * y, 2)): "converse_confusion",
                    str(4 * x * y): "formula_misapplied",
                },
            )
            counts["rectangle"] += 1
        elif r"\sqrt2" in st:
            assert q == 4 * ns[0] and int(q) > 0
            assert r"\sin" in b["action_zh"]
            counts["projection"] += 1
        elif "正方形" in st:
            assert q == Fraction(3 * ns[0], 2)
            counts["neighbors"] += 1
        elif "还原后" in st:
            assert "斜轴" in st and q == 2 * ns[0]
            counts["inverse"] += 1
        else:
            assert "纵轴" in st and 2 * q == ns[1]
            counts["drawing"] += 1
        if isinstance(a["options"], list):
            sub = a["hints"][1]
            assert "夹角" in sub["prompt_zh"] and "直角" in sub["prompt_zh"]
            assert "2√2" not in "".join(sub["sub_options"])
            assert sub["sub_expected"] == "更大，S = 2·S'"
            assert a["expected_answer"] == "S = 2√2 · S'"
            counts["scaffold"] += 1
    assert angles == {45, 135}
    assert counts == {
        "box": 41,
        "rectangle": 48,
        "projection": 31,
        "drawing": 17,
        "neighbors": 31,
        "inverse": 31,
        "scaffold": 16,
    }
