"""Canonical 177-edge cross-subject bridge resolver & Super-DAG topology verifier.

Encodes all 177 cross-subject edges from `ten_subject_integration_registry.md` §2.1–§2.10
and provides three-state bridge resolution (`resolved_v2` / `legacy_v1_fallback` / `pending_bridge`)
plus Kahn topological cycle detection, `hs_term` / `global_semester_order` monotonicity checks,
and Tier-C folding deadlock prevention.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
from typing import TYPE_CHECKING, Any, Literal

from deeptutor.learning.models import CrossSubjectBridgeRef

if TYPE_CHECKING:
    from .loader import AtlasRegistry

CANONICAL_TEN_SUBJECTS: tuple[str, ...] = (
    "j_math",
    "j_phys",
    "j_chem",
    "h_math",
    "h_phys",
    "h_chem",
    "h_bio",
    "u_calc",
    "u_linalg",
    "u_prob",
)

HIGH_SCHOOL_SUBJECTS: frozenset[str] = frozenset({"h_math", "h_phys", "h_chem", "h_bio"})
UNIVERSITY_SUBJECTS: frozenset[str] = frozenset({"u_calc", "u_linalg", "u_prob", "u_discrete"})

_H_PHYS_SEMESTER_TO_HS_TERM: dict[int, int] = {
    1: 1,
    2: 2,
    3: 3,
    4: 4,
    5: 4,
    6: 5,
}


@dataclass(frozen=True, slots=True)
class CrossSubjectBridgeSpec:
    bridge_id: str
    source_kc_id: str
    source_subject: str
    target_subject: str
    relation: Literal["hard_prereq", "soft_reference"]
    legacy_v1_hint: str
    target_v2_ids: tuple[str, ...]
    concept_zh: str


def _spec(
    bridge_id: str,
    source_kc_id: str,
    target_subject: str,
    relation: Literal["hard_prereq", "soft_reference"],
    legacy_v1_hint: str,
    target_v2_ids: tuple[str, ...],
    concept_zh: str,
) -> CrossSubjectBridgeSpec:
    source_subject = source_kc_id.split(".", 1)[0]
    return CrossSubjectBridgeSpec(
        bridge_id=bridge_id,
        source_kc_id=source_kc_id,
        source_subject=source_subject,
        target_subject=target_subject,
        relation=relation,
        legacy_v1_hint=legacy_v1_hint,
        target_v2_ids=target_v2_ids,
        concept_zh=concept_zh,
    )


# ---------------------------------------------------------------------------
# All 177 Canonical Cross-Subject Edges (ten_subject_integration_registry.md §2)
# ---------------------------------------------------------------------------
CROSS_SUBJECT_BRIDGE_SPECS: tuple[CrossSubjectBridgeSpec, ...] = (
    # §2.1 u_prob (15 edges: UP-01..UP-15)
    _spec("UP-01", "u_prob.u01.t02.s1", "h_math", "hard_prereq", "h_math.m10.k4", ("h_math.u08.t07.s2", "h_math.u08.t08.s2"), "古典概型与互斥/对立事件概率加法"),
    _spec("UP-02", "u_prob.u01.t04.s2", "h_math", "hard_prereq", "h_math.m10.k1, h_math.m10.k2", ("h_math.u14.t01.s1", "h_math.u14.t02.s2"), "计数原理与排列组合基本模型"),
    _spec("UP-03", "u_prob.u01.t07.s1", "h_math", "hard_prereq", "h_math.m10.k6", ("h_math.u14.t05.s2", "h_math.u14.t06.s2"), "条件概率与全概率初步"),
    _spec("UP-04", "u_prob.u01.t10.s1", "h_math", "hard_prereq", "h_math.m10.k5", ("h_math.u08.t09.s1",), "相互独立事件乘法公式"),
    _spec("UP-05", "u_prob.u02.t04.s2", "h_math", "hard_prereq", "h_math.m10.k3", ("h_math.u14.t04.s2",), "二项式定理与通项系数求解"),
    _spec("UP-06", "u_prob.u02.t05.s1", "u_calc", "soft_reference", "u_calc.m4.k5", ("u_calc.u12.t09.s1", "u_calc.u03.t08.s1"), "指数函数 e^λ 麦克劳林展开直觉"),
    _spec("UP-07", "u_prob.u02.t07.s2", "u_calc", "hard_prereq", "u_calc.m6.k2, u_calc.m6.k3", ("u_calc.u05.t06.s2", "u_calc.u05.t04.s2"), "定积分换元计算与变限积分求导"),
    _spec("UP-08", "u_prob.u02.t08.s2", "u_calc", "hard_prereq", "u_calc.m6.k5", ("u_calc.u05.t10.s2",), "无穷区间反常积分收敛与计算"),
    _spec("UP-09", "u_prob.u03.t02.s2", "u_calc", "hard_prereq", "u_calc.m8.k2", ("u_calc.u09.t03.s2",), "多元函数偏导数与二阶混合偏导"),
    _spec("UP-10", "u_prob.u03.t04.s2", "u_calc", "hard_prereq", "u_calc.m9.k1", ("u_calc.u10.t02.s2", "u_calc.u10.t03.s2"), "二重积分直角坐标累次积分与换序"),
    _spec("UP-11", "u_prob.u04.t04.s2", "u_calc", "hard_prereq", "u_calc.m9.k1", ("u_calc.u10.t02.s2",), "二重积分直角坐标累次积分与定限"),
    _spec("UP-12", "u_prob.u04.t07.s3", "u_calc", "soft_reference", "u_calc.m9.k2", ("u_calc.u10.t05.s2",), "二重积分极坐标雅可比变换"),
    _spec("UP-13", "u_prob.u05.t01.s3", "u_calc", "hard_prereq", "u_calc.m6.k5", ("u_calc.u05.t10.s2",), "无穷区间反常积分绝对收敛与条件收敛"),
    _spec("UP-14", "u_prob.u08.t04.s2", "u_calc", "hard_prereq", "u_calc.m3.k3, u_calc.m4.k6", ("u_calc.u02.t04.s2", "u_calc.u03.t11.s2"), "复合链式求导与一元驻点二阶极值判定"),
    _spec("UP-15", "u_prob.u08.t05.s1", "u_calc", "hard_prereq", "u_calc.m8.k6", ("u_calc.u09.t11.s2",), "多元偏导驻点与二元无条件极值判定"),

    # §2.2 h_bio (24 edges: HB-01..HB-24)
    _spec("HB-01", "h_bio.u01.t03.s1", "j_chem", "hard_prereq", "", ("j_chem.u03.t07.s1", "j_chem.u03.t05.s2"), "常见化学元素符号、分子/离子微粒构成与化合物分类"),
    _spec("HB-02", "h_bio.u01.t06.s2", "j_chem", "hard_prereq", "", ("j_chem.u04.t08.s1",), "化学式原子个数统计与相对分子质量守恒计算"),
    _spec("HB-03", "h_bio.u01.t06.s2", "h_chem", "soft_reference", "h_chem.m1.k1, h_chem.m8.k3", ("h_chem.u02.t06.s1", "h_chem.u12.t04.s2"), "物质的量及有机氨基/羧基缩合形成酰胺键"),
    _spec("HB-04", "h_bio.u02.t05.s1", "j_chem", "hard_prereq", "", ("j_chem.u08.t05.s3",), "溶液组成与溶质质量分数/浓度高低直觉比较"),
    _spec("HB-05", "h_bio.u02.t09.s1", "j_chem", "hard_prereq", "", ("j_chem.u09.t02.s1",), "溶液酸碱性与 pH 标尺直觉"),
    _spec("HB-06", "h_bio.u02.t09.s1", "h_chem", "soft_reference", "h_chem.m6.k2", ("h_chem.u07.t02.s1", "h_chem.u07.t03.s2"), "水的离子积 Kw、缓冲溶液与酸碱混合 pH 定量计算"),
    _spec("HB-07", "h_bio.u03.t04.s2", "j_chem", "hard_prereq", "", ("j_chem.u05.t04.s2", "j_chem.u05.t07.s2"), "化学方程式系数计量比与质量/粒子数比例换算"),
    _spec("HB-08", "h_bio.u03.t04.s2", "h_chem", "soft_reference", "h_chem.m3.k1, h_chem.m3.k2", ("h_chem.u01.t08.s1", "h_chem.u01.t08.s2"), "氧化还原电子转移与化合价升降观念"),
    _spec("HB-09", "h_bio.u03.t07.s1", "h_chem", "soft_reference", "h_chem.m3.k3", ("h_chem.u01.t08.s3",), "氧化还原电子传递链与氧化剂/还原剂"),
    _spec("HB-10", "h_bio.u06.t02.s2", "j_math", "hard_prereq", "j_math.m8.k4", ("j_math.u12.t12.s2",), "树状图与列表法求等可能事件概率"),
    _spec("HB-11", "h_bio.u06.t03.s1", "h_math", "soft_reference", "h_math.m10.k4", ("h_math.u08.t07.s2", "h_math.u08.t08.s2"), "古典概型互斥事件加法公式与随机事件运算"),
    _spec("HB-12", "h_bio.u06.t04.s2", "h_math", "soft_reference", "h_math.m10.k5", ("h_math.u08.t09.s1",), "相互独立事件乘法公式 P(AB)=P(A)P(B)"),
    _spec("HB-13", "h_bio.u06.t06.s2", "j_math", "hard_prereq", "j_math.m2.k5", ("j_math.u07.t09.s2",), "异分母分式通分、约分与分数加减归一化运算"),
    _spec("HB-14", "h_bio.u06.t10.s2", "j_math", "hard_prereq", "j_math.m8.k4", ("j_math.u12.t12.s2",), "分数比例与样本空间缩减基础"),
    _spec("HB-15", "h_bio.u06.t11.s2", "h_math", "soft_reference", "h_math.m10.k6", ("h_math.u14.t05.s2", "h_math.u14.t06.s2"), "条件概率与全概率公式"),
    _spec("HB-16", "h_bio.u06.t12.s2", "j_math", "hard_prereq", "j_math.m2.k1", ("j_math.u07.t05.s2",), "提公因式与分式约分"),
    _spec("HB-17", "h_bio.u07.t06.s1", "j_math", "hard_prereq", "j_math.m1.k4", ("j_math.u01.t05.s1",), "乘方运算直觉"),
    _spec("HB-18", "h_bio.u07.t06.s1", "h_math", "soft_reference", "h_math.m10.k1", ("h_math.u14.t01.s1",), "分类加法与分步乘法计数原理"),
    _spec("HB-19", "h_bio.u10.t02.s2", "j_math", "hard_prereq", "j_math.m4.k5", ("j_math.u11.t11.s2",), "二次函数配方求顶点与最值"),
    _spec("HB-20", "h_bio.u10.t02.s2", "h_math", "soft_reference", "h_math.m9.k1, h_math.m9.k3", ("h_math.u13.t01.s1", "h_math.u13.t06.s1"), "瞬时变化率（导数）与驻点极值判定"),
    _spec("HB-21", "h_bio.u10.t08.s1", "j_math", "hard_prereq", "j_math.m1.k4", ("j_math.u07.t01.s2",), "百分比连乘、乘方与不等式极值区间比较"),
    _spec("HB-22", "h_bio.u11.t03.s2", "j_math", "hard_prereq", "j_math.m1.k4", ("j_math.u01.t05.s3",), "科学计数法与小数/幂次换算"),
    _spec("HB-23", "h_bio.u12.t06.s3", "j_math", "hard_prereq", "j_math.m1.k4", ("j_math.u07.t01.s2",), "同底数幂运算与等比指数规律"),
    _spec("HB-24", "h_bio.u12.t06.s3", "h_math", "soft_reference", "h_math.m6.k4", ("h_math.u12.t06.s3",), "等比数列前 n 项求和"),

    # §2.3 h_phys (33 edges: HP-01..HP-33)
    _spec("HP-01", "h_phys.u01.t01.s2", "j_phys", "hard_prereq", "j_phys.m1.k2", ("j_phys.u01.t03.s2",), "速度定义与 km/h 和 m/s 换算"),
    _spec("HP-02", "h_phys.u01.t02.s1", "j_phys", "hard_prereq", "j_phys.m1.k3", ("j_phys.u01.t05.s2",), "变速运动平均速度总路程除以总时间"),
    _spec("HP-03", "h_phys.u01.t01.s3", "h_math", "soft_reference", "h_math.m5.k2", ("h_math.u05.t03.s2", "h_math.u05.t04.s2"), "平面向量基本定理与正交分解"),
    _spec("HP-04", "h_phys.u01.t05.s2", "j_math", "hard_prereq", "j_math.m4.k3", ("j_math.u11.t03.s2", "j_math.u11.t05.s2"), "根的判别式与韦达定理"),
    _spec("HP-05", "h_phys.u01.t10.s2", "j_math", "hard_prereq", "j_math.m4.k5", ("j_math.u11.t11.s2",), "二次函数配方顶点与闭区间最值"),
    _spec("HP-06", "h_phys.u01.t09.s1", "j_math", "hard_prereq", "j_math.m3.k4", ("j_math.u10.t03.s1",), "一次函数图像与斜率截距意义"),
    _spec("HP-07", "h_phys.u01.t09.s1", "h_math", "soft_reference", "h_math.m9.k1", ("h_math.u13.t01.s1",), "平均变化率与瞬时导数几何意义"),
    _spec("HP-08", "h_phys.u02.t01.s1", "j_phys", "hard_prereq", "j_phys.m3.k4", ("j_phys.u06.t04.s1",), "重力 G=mg 与方向竖直向下"),
    _spec("HP-09", "h_phys.u02.t04.s1", "j_phys", "hard_prereq", "j_phys.m3.k6", ("j_phys.u06.t09.s2",), "摩擦力的方向与影响因素"),
    _spec("HP-10", "h_phys.u02.t08.s3", "j_math", "hard_prereq", "j_math.m7.k1", ("j_math.u14.t01.s2",), "锐角正弦余弦正切比值定义"),
    _spec("HP-11", "h_phys.u02.t08.s3", "h_math", "soft_reference", "h_math.m5.k2", ("h_math.u05.t03.s2", "h_math.u05.t04.s2"), "平面向量基本定理与正交分解"),
    _spec("HP-12", "h_phys.u02.t08.s3", "h_math", "soft_reference", "h_math.m4.k2", ("h_math.u04.t03.s2",), "同角三角关系与象限正负判定"),
    _spec("HP-13", "h_phys.u02.t10.s3", "j_math", "hard_prereq", "j_math.m5.k5", ("j_math.u13.t07.s1",), "相似三角形 AA/SAS/SSS 判定"),
    _spec("HP-14", "h_phys.u03.t01.s1", "j_phys", "hard_prereq", "j_phys.m3.k7", ("j_phys.u06.t07.s2",), "牛顿第一定律惯性与二力平衡"),
    _spec("HP-15", "h_phys.u03.t05.s3", "h_math", "soft_reference", "h_math.m4.k6", ("h_math.u04.t08.s2",), "辅助角公式化一与三角最值"),
    _spec("HP-16", "h_phys.u04.t03.s2", "j_math", "hard_prereq", "j_math.m4.k4", ("j_math.u11.t09.s1",), "二次函数解析式与开口对称轴"),
    _spec("HP-17", "h_phys.u05.t01.s2", "j_phys", "hard_prereq", "j_phys.m5.k4", ("j_phys.u08.t01.s2",), "做功两要素与 W=Fs 计算"),
    _spec("HP-18", "h_phys.u05.t01.s2", "h_math", "hard_prereq", "h_math.m5.k3", ("h_math.u05.t02.s2",), "向量数量积与共起点夹角余弦"),
    _spec("HP-19", "h_phys.u05.t02.s1", "j_phys", "hard_prereq", "j_phys.m5.k5", ("j_phys.u08.t02.s2",), "功率 P=W/t=Fv 物理意义"),
    _spec("HP-20", "h_phys.u07.t01.s2", "j_phys", "hard_prereq", "j_phys.m6.k3", ("j_phys.u10.t04.s1", "j_phys.u10.t06.s1"), "串并联电流电压规律"),
    _spec("HP-21", "h_phys.u07.t01.s2", "j_phys", "hard_prereq", "j_phys.m6.k4", ("j_phys.u10.t10.s1",), "欧姆定律 I=U/R 同一性对应"),
    _spec("HP-22", "h_phys.u07.t01.s2", "j_phys", "hard_prereq", "j_phys.m6.k5", ("j_phys.u10.t10.s2",), "串并联等效电阻计算与并联倒数和"),
    _spec("HP-23", "h_phys.u07.t07.s1", "j_phys", "hard_prereq", "j_phys.m7.k2", ("j_phys.u11.t02.s2",), "电功率 P=UI 与串并联公式选择"),
    _spec("HP-24", "h_phys.u07.t07.s1", "j_phys", "hard_prereq", "j_phys.m7.k5", ("j_phys.u11.t08.s2", "j_phys.u11.t09.s1"), "焦耳定律 Q=I^2Rt 与纯电阻判别"),
    _spec("HP-25", "h_phys.u07.t09.s1", "h_math", "hard_prereq", "h_math.m1.k5", ("h_math.u01.t07.s2",), "基本不等式一正二定三相等验证"),
    _spec("HP-26", "h_phys.u09.t01.s2", "h_math", "hard_prereq", "h_math.m4.k5", ("h_math.u04.t09.s2",), "正弦型函数相位平移提 ω"),
    _spec("HP-27", "h_phys.u09.t07.s1", "j_phys", "hard_prereq", "j_phys.m1.k6", ("j_phys.u04.t05.s1", "j_phys.u04.t08.s2"), "光的折射规律与凸透镜成像"),
    _spec("HP-28", "h_phys.u10.t01.s1", "j_phys", "hard_prereq", "j_phys.m8.k4", ("j_phys.u12.t04.s1",), "磁场对通电导体作用与电动机"),
    _spec("HP-29", "h_phys.u10.t08.s2", "j_phys", "hard_prereq", "j_phys.m8.k5", ("j_phys.u12.t05.s1",), "法拉第电磁感应现象与发电机"),
    _spec("HP-30", "h_phys.u12.t03.s2", "j_phys", "hard_prereq", "j_phys.m4.k2", ("j_phys.u07.t05.s1", "j_phys.u07.t06.s2"), "连通器原理与大气压强托里拆利"),
    _spec("HP-31", "h_phys.u12.t03.s2", "j_phys", "hard_prereq", "j_phys.m4.k3", ("j_phys.u07.t03.s2",), "液体压强 p=ρgh 与自由液面深度"),
    _spec("HP-32", "h_phys.u12.t08.s1", "j_phys", "hard_prereq", "j_phys.m2.k4", ("j_phys.u09.t02.s2",), "分子动理论与内能改变方式"),
    _spec("HP-33", "h_phys.u12.t08.s1", "j_phys", "hard_prereq", "j_phys.m2.k5", ("j_phys.u09.t04.s1",), "比热容概念与 Q=cmΔt 计算"),

    # §2.5 j_phys (19 edges: JP-01..JP-19; j_math has 0 outgoing edges)
    _spec("JP-01", "j_phys.u01.t01.s1", "j_math", "hard_prereq", "", ("j_math.u01.t05.s3",), "科学记数法"),
    _spec("JP-02", "j_phys.u01.t03.s2", "j_math", "hard_prereq", "j_math.m3.k2", ("j_math.u01.t11.s2",), "一元一次方程比例求解"),
    _spec("JP-03", "j_phys.u01.t04.s2", "j_math", "hard_prereq", "j_math.m8.k1", ("j_math.u04.t06.s2",), "平面直角坐标系读图"),
    _spec("JP-04", "j_phys.u01.t05.s2", "j_math", "hard_prereq", "j_math.m1.k7", ("j_math.u01.t07.s2",), "有理数混合运算与比值"),
    _spec("JP-05", "j_phys.u03.t01.s2", "j_math", "hard_prereq", "j_math.m1.k1", ("j_math.u01.t01.s2",), "有理数正负号与数轴"),
    _spec("JP-06", "j_phys.u04.t02.s1", "j_math", "hard_prereq", "", ("j_math.u02.t05.s2",), "互余角与垂线"),
    _spec("JP-07", "j_phys.u04.t04.s1", "j_math", "hard_prereq", "", ("j_math.u06.t08.s1",), "轴对称性质"),
    _spec("JP-08", "j_phys.u04.t04.s3", "j_math", "soft_reference", "j_math.m5.k5", ("j_math.u13.t07.s1",), "相似三角形比例参考"),
    _spec("JP-09", "j_phys.u04.t09.s2", "j_math", "hard_prereq", "j_math.m3.k6", ("j_math.u05.t07.s2",), "不等式区间表示"),
    _spec("JP-10", "j_phys.u05.t03.s2", "j_math", "hard_prereq", "", ("j_math.u01.t05.s3",), "科学记数法与幂次换算"),
    _spec("JP-11", "j_phys.u06.t07.s3", "j_math", "hard_prereq", "j_math.m3.k2", ("j_math.u01.t11.s2",), "一元一次方程平衡求解"),
    _spec("JP-12", "j_phys.u06.t11.s3", "j_math", "hard_prereq", "j_math.m3.k3", ("j_math.u05.t02.s2",), "二元一次方程组消元"),
    _spec("JP-13", "j_phys.u07.t01.s2", "j_math", "hard_prereq", "j_math.m2.k3", ("j_math.u07.t07.s2",), "分式比值变形与非零条件"),
    _spec("JP-14", "j_phys.u07.t03.s2", "j_math", "soft_reference", "j_math.m5.k6", ("j_math.u13.t08.s2",), "相似比与面积体积比参考"),
    _spec("JP-15", "j_phys.u08.t05.s2", "j_math", "soft_reference", "j_math.m7.k1", ("j_math.u14.t01.s2",), "锐角三角比参考"),
    _spec("JP-16", "j_phys.u08.t07.s2", "j_math", "hard_prereq", "j_math.m3.k2", ("j_math.u01.t11.s2",), "机械效率一次方程求解"),
    _spec("JP-17", "j_phys.u10.t10.s2", "j_math", "hard_prereq", "j_math.m2.k5", ("j_math.u07.t09.s2",), "并联倒数通分计算"),
    _spec("JP-18", "j_phys.u11.t04.s2", "j_math", "hard_prereq", "j_math.m1.k4", ("j_math.u07.t01.s2",), "同底数幂乘方运算"),
    _spec("JP-19", "j_phys.u11.t06.s2", "j_math", "hard_prereq", "j_math.m4.k5", ("j_math.u11.t11.s2",), "二次函数电功率极值"),

    # §2.6 u_calc (16 edges: UC-01..UC-16)
    _spec("UC-01", "u_calc.u01.t01.s1", "h_math", "hard_prereq", "h_math.m2.k1, h_math.m2.k3, h_math.m2.k4", ("h_math.u02.t02.s2", "h_math.u02.t04.s2", "h_math.u02.t06.s1"), "函数定义域与单调/奇偶/周期四性"),
    _spec("UC-02", "u_calc.u01.t01.s2", "h_math", "hard_prereq", "h_math.m2.k6", ("h_math.u02.t09.s2",), "复合函数结构拆解与内层定义域约束"),
    _spec("UC-03", "u_calc.u01.t02.s1", "h_math", "hard_prereq", "h_math.m6.k1, h_math.m6.k4", ("h_math.u12.t01.s2", "h_math.u12.t06.s3"), "数列通项递推与等差/等比数列求和"),
    _spec("UC-04", "u_calc.u01.t06.s4", "h_math", "hard_prereq", "h_math.m6.k6, h_math.m1.k5", ("h_math.u12.t10.s1", "h_math.u01.t07.s2"), "数学归纳法与基本不等式"),
    _spec("UC-05", "u_calc.u01.t07.s1", "h_math", "hard_prereq", "h_math.m4.k1, h_math.m4.k4", ("h_math.u04.t01.s2", "h_math.u04.t06.s2", "h_math.u04.t07.s2"), "弧度制、单位圆三角函数与两角和差二倍角"),
    _spec("UC-06", "u_calc.u01.t07.s2", "h_math", "hard_prereq", "h_math.m3.k2, h_math.m3.k3", ("h_math.u03.t02.s2", "h_math.u03.t03.s2", "h_math.u03.t04.s2"), "指数函数与对数运算性质及换底公式"),
    _spec("UC-07", "u_calc.u01.t14.s2", "h_math", "hard_prereq", "h_math.m2.k7", ("h_math.u03.t09.s1", "h_math.u03.t09.s2"), "函数零点存在定理与二分法初步"),
    _spec("UC-08", "u_calc.u02.t01.s1", "h_math", "hard_prereq", "h_math.m9.k1", ("h_math.u13.t01.s1", "h_math.u13.t04.s1"), "平均变化率与瞬时导数切线几何意义"),
    _spec("UC-09", "u_calc.u02.t03.s1", "h_math", "hard_prereq", "h_math.m9.k2, h_math.m4.k2", ("h_math.u13.t02.s1", "h_math.u04.t03.s2"), "高中基本初等函数导数表与同角三角关系"),
    _spec("UC-10", "u_calc.u03.t01.s1", "h_math", "hard_prereq", "h_math.m9.k3", ("h_math.u13.t06.s1",), "导数符号与驻点左右变号极值判定"),
    _spec("UC-11", "u_calc.u04.t05.s1", "h_math", "hard_prereq", "h_math.m4.k2, h_math.m4.k4", ("h_math.u04.t03.s2", "h_math.u04.t07.s2"), "同角三角平方关系与象限正负判定"),
    _spec("UC-12", "u_calc.u05.t01.s2", "h_math", "hard_prereq", "h_math.m6.k5", ("h_math.u12.t08.s2",), "数列裂项相消与常见幂和公式"),
    _spec("UC-13", "u_calc.u08.t01.s1", "h_math", "hard_prereq", "h_math.m5.k3, h_math.m7.k5", ("h_math.u05.t02.s2", "h_math.u09.t04.s2"), "空间直角坐标系、平面/空间向量与数量积"),
    _spec("UC-14", "u_calc.u08.t09.s1", "h_math", "hard_prereq", "h_math.m8.k3, h_math.m8.k4, h_math.m8.k5, h_math.m8.k6", ("h_math.u10.t05.s2", "h_math.u11.t01.s2", "h_math.u11.t03.s2", "h_math.u11.t05.s2"), "圆、椭圆、双曲线与抛物线标准方程"),
    _spec("UC-15", "u_calc.u10.t05.s1", "h_math", "hard_prereq", "h_math.m8.k3", ("h_math.u10.t05.s2",), "圆的标准与一般方程"),
    _spec("UC-16", "u_calc.u12.t01.s1", "h_math", "hard_prereq", "h_math.m6.k4", ("h_math.u12.t06.s3",), "等比数列前 n 项和公式"),

    # §2.7 j_chem (14 edges: JC-01..JC-14)
    _spec("JC-01", "j_chem.u01.t01.s1", "j_phys", "hard_prereq", "j_phys.m2.k2", ("j_phys.u03.t02.s1",), "物态变化与熔沸点"),
    _spec("JC-02", "j_chem.u01.t06.s1", "j_phys", "hard_prereq", "j_phys.m3.k1", ("j_phys.u05.t02.s2",), "质量与天平称量规范"),
    _spec("JC-03", "j_chem.u02.t02.s1", "j_phys", "hard_prereq", "j_phys.m4.k2", ("j_phys.u07.t06.s1",), "大气压强与气体气压差"),
    _spec("JC-04", "j_chem.u03.t01.s2", "j_phys", "soft_reference", "j_phys.m2.k4", ("j_phys.u09.t01.s1",), "分子热运动与扩散现象"),
    _spec("JC-05", "j_chem.u04.t03.s2", "j_phys", "soft_reference", "j_phys.m6.k1", ("j_phys.u10.t01.s2",), "原子核与正负电荷吸引"),
    _spec("JC-06", "j_chem.u04.t08.s2", "j_math", "hard_prereq", "j_math.m2.k4", ("j_math.u07.t08.s2",), "分式约分与元素质量比"),
    _spec("JC-07", "j_chem.u05.t01.s3", "j_phys", "hard_prereq", "j_phys.m4.k5", ("j_phys.u07.t09.s2",), "密闭容器浮力与气压平衡"),
    _spec("JC-08", "j_chem.u05.t07.s2", "j_math", "hard_prereq", "j_math.m3.k2", ("j_math.u01.t11.s2",), "化学方程式比例列一元一次方程"),
    _spec("JC-09", "j_chem.u05.t08.s1", "j_math", "hard_prereq", "j_math.m3.k7", ("j_math.u05.t09.s2",), "差量法与方程组消元"),
    _spec("JC-10", "j_chem.u06.t05.s2", "j_phys", "hard_prereq", "j_phys.m3.k2", ("j_phys.u05.t03.s2",), "密度公式与气体/液体体积质量换算"),
    _spec("JC-11", "j_chem.u08.t05.s2", "j_math", "hard_prereq", "j_math.m2.k7", ("j_math.u07.t11.s2",), "溶质质量分数分式方程"),
    _spec("JC-12", "j_chem.u08.t05.s4", "j_phys", "hard_prereq", "j_phys.m3.k2", ("j_phys.u05.t03.s2",), "溶液体积与密度换算"),
    _spec("JC-13", "j_chem.u08.t02.s3", "j_phys", "soft_reference", "j_phys.m2.k4, j_phys.m4.k2", ("j_phys.u09.t01.s1", "j_phys.u07.t05.s1"), "溶解热效应与气压变化"),
    _spec("JC-14", "j_chem.u09.t05.s4", "j_phys", "soft_reference", "j_phys.m6.k1", ("j_phys.u10.t01.s2",), "离子导电与电荷定向移动"),

    # §2.8 u_linalg (9 edges: UL-01..UL-09)
    _spec("UL-01", "u_linalg.u01.t01.s1", "h_math", "hard_prereq", "h_math.m5.k1, h_math.m5.k5", ("h_math.u05.t01.s2", "h_math.u05.t08.s2"), "平面向量线性运算、共线定理与面积公式"),
    _spec("UL-02", "u_linalg.u03.t04.s1", "h_math", "hard_prereq", "h_math.m7.k5", ("h_math.u09.t04.s2",), "多元线性方程组加减消元法"),
    _spec("UL-03", "u_linalg.u04.t01.s1", "h_math", "hard_prereq", "h_math.m5.k2", ("h_math.u05.t03.s2", "h_math.u05.t04.s2"), "平面向量基本定理与正交分解"),
    _spec("UL-04", "u_linalg.u04.t10.s1", "h_math", "hard_prereq", "h_math.m7.k5", ("h_math.u09.t03.s2", "h_math.u09.t04.s2"), "空间直角坐标系与空间向量基底法向量"),
    _spec("UL-05", "u_linalg.u05.t01.s1", "h_math", "hard_prereq", "h_math.m1.k3", ("h_math.u01.t04.s1",), "充分条件、必要条件与充要命题逻辑方向"),
    _spec("UL-06", "u_linalg.u06.t01.s1", "h_math", "hard_prereq", "h_math.m5.k3", ("h_math.u05.t02.s2",), "平面与空间向量数量积与夹角余弦"),
    _spec("UL-07", "u_linalg.u06.t08.s1", "h_math", "hard_prereq", "h_math.m7.k6", ("h_math.u09.t06.s2",), "空间向量求点面距离与正交投影直觉"),
    _spec("UL-08", "u_linalg.u08.t11.s2", "h_math", "soft_reference", "h_math.m8.k4, h_math.m8.k5", ("h_math.u11.t02.s2", "h_math.u11.t04.s2"), "椭圆与双曲线标准方程主轴几何性质"),
    _spec("UL-09", "u_linalg.u08.t12.s1", "u_calc", "soft_reference", "u_calc.m8.k6", ("u_calc.u09.t11.s2",), "多元函数无条件极值与 Hessian 二阶判定"),

    # §2.9 h_chem (21 edges: HC-01..HC-21)
    _spec("HC-01", "h_chem.u01.t01.s1", "j_chem", "hard_prereq", "", ("j_chem.u04.t04.s1",), "物质分类与溶液概念"),
    _spec("HC-02", "h_chem.u01.t04.s2", "j_chem", "hard_prereq", "", ("j_chem.u09.t07.s2",), "初中常见酸碱盐溶解性表与复分解反应三条件"),
    _spec("HC-03", "h_chem.u01.t08.s1", "j_chem", "hard_prereq", "", ("j_chem.u04.t06.s2",), "常见元素与原子团化合价代数和为零规则"),
    _spec("HC-04", "h_chem.u01.t09.s1", "j_chem", "hard_prereq", "", ("j_chem.u07.t04.s1", "j_chem.u07.t04.s2"), "金属活动性顺序表与金属置换反应规律"),
    _spec("HC-05", "h_chem.u02.t06.s1", "j_chem", "hard_prereq", "", ("j_chem.u04.t08.s1",), "原子分子离子微粒观、相对原子质量与化学式组成比例"),
    _spec("HC-06", "h_chem.u02.t08.s1", "j_chem", "hard_prereq", "", ("j_chem.u08.t05.s1",), "溶质质量分数 w 与溶液稀释前后溶质质量守恒"),
    _spec("HC-07", "h_chem.u02.t08.s1", "j_math", "hard_prereq", "j_math.m2.k5", ("j_math.u07.t09.s2",), "异分母分式通分、比例运算与代数式变形"),
    _spec("HC-08", "h_chem.u02.t09.s1", "j_chem", "hard_prereq", "", ("j_chem.u05.t04.s1",), "质量守恒定律与初中化学方程式规范书写配平"),
    _spec("HC-09", "h_chem.u02.t09.s1", "j_math", "hard_prereq", "j_math.m3.k2", ("j_math.u01.t11.s2",), "一元一次方程标准求解与最简整数比约分"),
    _spec("HC-10", "h_chem.u02.t09.s2", "j_math", "hard_prereq", "j_math.m3.k3", ("j_math.u05.t02.s2",), "二元一次方程组消元法与不等式大小比较"),
    _spec("HC-11", "h_chem.u03.t05.s1", "j_chem", "hard_prereq", "", ("j_chem.u03.t04.s2",), "原子核与核外电子排布示意图及元素周期表读表"),
    _spec("HC-12", "h_chem.u05.t01.s1", "h_phys", "soft_reference", "h_phys.m5.k4", ("h_phys.u05.t08.s1",), "能量转化与守恒定律"),
    _spec("HC-13", "h_chem.u06.t02.s2", "j_math", "hard_prereq", "j_math.m3.k3", ("j_math.u05.t02.s2",), "多元一次方程组线性加减消元法"),
    _spec("HC-14", "h_chem.u06.t07.s4", "j_math", "hard_prereq", "j_math.m4.k1, j_math.m4.k2", ("j_math.u11.t03.s2", "j_math.u11.t04.s2"), "一元二次方程求根与含参二次方程增根取舍"),
    _spec("HC-15", "h_chem.u06.t07.s4", "h_math", "hard_prereq", "h_math.m1.k6", ("h_math.u01.t09.s2",), "含绝对值与一元二次不等式分段解"),
    _spec("HC-16", "h_chem.u07.t01.s2", "h_math", "hard_prereq", "h_math.m3.k1", ("h_math.u03.t01.s2",), "分数指数幂与根式互化"),
    _spec("HC-17", "h_chem.u07.t03.s1", "h_math", "hard_prereq", "h_math.m3.k4", ("h_math.u03.t05.s1",), "常用对数 lg x 定义、运算法则与真数 >0 约束"),
    _spec("HC-18", "h_chem.u08.t01.s1", "h_phys", "soft_reference", "h_phys.m7.k2", ("h_phys.u06.t05.s1", "h_phys.u07.t01.s1"), "静电场电势差、电动势与外电路电流/电子流向直觉"),
    _spec("HC-19", "h_chem.u08.t04.s1", "h_phys", "soft_reference", "h_phys.m7.k5", ("h_phys.u07.t08.s2",), "直流电源正负极与闭合电路电功电能量转化直觉"),
    _spec("HC-20", "h_chem.u10.t06.s3", "j_math", "hard_prereq", "j_math.m5.k4", ("j_math.u08.t05.s2",), "勾股定理、特殊直角三角形与立体体积公式"),
    _spec("HC-21", "h_chem.u13.t03.s1", "j_chem", "hard_prereq", "", ("j_chem.u08.t04.s2", "j_chem.u08.t07.s1"), "粗盐过滤、蒸发结晶操作规范与常见固体溶解度曲线判读"),

    # §2.10 h_math (26 edges: HM-01..HM-26)
    _spec("HM-01", "h_math.u01.t01.s3", "j_math", "hard_prereq", "j_math.m4.k1", ("j_math.u11.t04.s2",), "一元二次方程因式分解与配方法求解"),
    _spec("HM-02", "h_math.u01.t06.s1", "j_math", "hard_prereq", "j_math.m3.k5", ("j_math.u05.t05.s2",), "不等式基本性质与同乘负数不等号变号"),
    _spec("HM-03", "h_math.u01.t09.s1", "j_math", "hard_prereq", "j_math.m4.k4", ("j_math.u11.t09.s1",), "二次函数解析式、开口方向与对称轴"),
    _spec("HM-04", "h_math.u01.t09.s3", "j_math", "hard_prereq", "j_math.m2.k3, j_math.m2.k5", ("j_math.u07.t07.s2", "j_math.u07.t09.s2"), "分式有意义条件与异分母通分"),
    _spec("HM-05", "h_math.u01.t10.s1", "j_math", "hard_prereq", "j_math.m1.k2", ("j_math.u01.t02.s2",), "绝对值几何意义与按正负分类去绝对值"),
    _spec("HM-06", "h_math.u01.t10.s2", "j_math", "hard_prereq", "j_math.m4.k2, j_math.m4.k3", ("j_math.u11.t03.s4", "j_math.u11.t03.s2"), "含参一元二次方程 a=0 退化讨论与根的判别式"),
    _spec("HM-07", "h_math.u02.t02.s1", "j_math", "hard_prereq", "j_math.m2.k3, j_math.m2.k4, j_math.m1.k5", ("j_math.u07.t07.s2", "j_math.u07.t08.s2", "j_math.u04.t01.s1"), "分式分母非零约分与算术平方根被开方数非负"),
    _spec("HM-08", "h_math.u02.t04.s2", "j_math", "hard_prereq", "j_math.m2.k2, j_math.m2.k4", ("j_math.u07.t06.s2", "j_math.u07.t08.s2"), "公式法与十字相乘彻底因式分解及分式约分"),
    _spec("HM-09", "h_math.u02.t05.s3", "j_math", "hard_prereq", "j_math.m4.k5", ("j_math.u11.t11.s2",), "二次函数配方顶点与闭区间最值"),
    _spec("HM-10", "h_math.u03.t01.s1", "j_math", "hard_prereq", "j_math.m1.k4, j_math.m1.k5", ("j_math.u07.t01.s2", "j_math.u08.t02.s1"), "同底数幂运算与 $\\sqrt{x^2}=|x|$ 化简"),
    _spec("HM-11", "h_math.u04.t01.s2", "j_math", "hard_prereq", "j_math.m6.k6", ("j_math.u12.t10.s1",), "弧长公式与扇形面积角度制计算"),
    _spec("HM-12", "h_math.u04.t02.s1", "j_math", "hard_prereq", "j_math.m7.k1, j_math.m7.k2", ("j_math.u14.t01.s2", "j_math.u14.t02.s1"), "锐角三角比定义与特殊角值"),
    _spec("HM-13", "h_math.u04.t03.s1", "j_math", "hard_prereq", "j_math.m7.k3", ("j_math.u14.t03.s1",), "锐角同角平方与商数恒等关系"),
    _spec("HM-14", "h_math.u05.t04.s1", "j_math", "hard_prereq", "j_math.m8.k1, j_math.m8.k2", ("j_math.u04.t06.s2", "j_math.u08.t08.s2"), "平面直角坐标系对称点、两点距离与中点公式"),
    _spec("HM-15", "h_math.u06.t05.s1", "j_math", "hard_prereq", "j_math.m4.k2, j_math.m4.k3", ("j_math.u11.t03.s1", "j_math.u11.t03.s2"), "一元二次方程判别式 Δ<0 与求根公式"),
    _spec("HM-16", "h_math.u07.t05.s2", "j_math", "hard_prereq", "j_math.m6.k1, j_math.m6.k2, j_math.m5.k5", ("j_math.u09.t02.s2", "j_math.u09.t03.s1", "j_math.u13.t07.s1"), "平行四边形判定、中位线定理与相似三角形比例"),
    _spec("HM-17", "h_math.u07.t07.s2", "j_math", "hard_prereq", "j_math.m5.k3, j_math.m5.k4", ("j_math.u06.t10.s2", "j_math.u08.t05.s2"), "等腰三角形三线合一与勾股定理及逆定理"),
    _spec("HM-18", "h_math.u08.t04.s1", "j_math", "hard_prereq", "j_math.m8.k3, j_math.m8.k5", ("j_math.u10.t07.s2", "j_math.u10.t08.s1", "j_math.u05.t10.s2"), "平均数/中位数/众数/方差与样本估计总体"),
    _spec("HM-19", "h_math.u08.t07.s2", "j_math", "hard_prereq", "j_math.m8.k4", ("j_math.u12.t12.s2",), "树状图与列表法求等可能事件概率"),
    _spec("HM-20", "h_math.u10.t01.s1", "j_math", "hard_prereq", "j_math.m3.k4", ("j_math.u10.t03.s1",), "一次函数图像与斜率截距几何意义"),
    _spec("HM-21", "h_math.u10.t05.s1", "j_math", "hard_prereq", "j_math.m6.k3, j_math.m6.k4", ("j_math.u12.t04.s2", "j_math.u12.t07.s2"), "垂径定理、圆周角关系与直线和圆相切判定"),
    _spec("HM-22", "h_math.u11.t08.s2", "j_math", "hard_prereq", "j_math.m4.k3", ("j_math.u11.t03.s2", "j_math.u11.t05.s1"), "一元二次方程判别式 Δ 与韦达定理"),
    _spec("HM-23", "h_math.u01.t09.s2", "j_math", "hard_prereq", "j_math.m2.k2", ("j_math.u07.t06.s2",), "公式法与十字相乘彻底因式分解"),
    _spec("HM-24", "h_math.u02.t04.s1", "j_math", "hard_prereq", "j_math.m4.k4", ("j_math.u11.t09.s1",), "二次函数解析式、开口方向与对称轴"),
    _spec("HM-25", "h_math.u12.t02.s2", "j_math", "hard_prereq", "j_math.m4.k1", ("j_math.u11.t04.s2",), "一元二次方程因式分解与配方法求解"),
    _spec("HM-26", "h_math.u13.t06.s2", "j_math", "hard_prereq", "j_math.m4.k5", ("j_math.u11.t11.s2",), "二次函数配方顶点与闭区间最值"),
)

# ---------------------------------------------------------------------------
# Stage 2 Clean-Room Cross-Subject Bridges (Apache-2.0, Lucern Original)
# Reinforces j_math <-> j_phys / j_chem (proportion, functions, geometry,
# mass conservation equations) and u_calc <-> h_phys / h_chem modeling links.
# Keeps CROSS_SUBJECT_BRIDGE_SPECS immutable at the canonical 177 edges.
# ---------------------------------------------------------------------------
STAGE2_CROSS_SUBJECT_BRIDGE_SPECS: tuple[CrossSubjectBridgeSpec, ...] = (
    # j_phys <- j_math (proportion, linear/inverse functions, geometry)
    _spec(
        "S2-JM-01",
        "j_phys.u05.t04.s1",
        "j_math",
        "hard_prereq",
        "j_math.m3.k4",
        ("j_math.u10.t02.s1",),
        "正比例函数过原点直线斜率与密度 m-V 图像",
    ),
    _spec(
        "S2-JM-02",
        "j_phys.u05.t04.s2",
        "j_math",
        "hard_prereq",
        "j_math.m3.k4",
        ("j_math.u10.t03.s1",),
        "一次函数斜率与纵截距对应容器自重与液体密度",
    ),
    _spec(
        "S2-JM-03",
        "j_phys.u10.t10.s1",
        "j_math",
        "soft_reference",
        "j_math.m4.k6",
        ("j_math.u13.t01.s1",),
        "反比例函数 y=k/x 刻画定压电路电流与电阻反比规律",
    ),
    _spec(
        "S2-JM-04",
        "j_phys.u08.t05.s2",
        "j_math",
        "soft_reference",
        "j_math.m5.k4",
        ("j_math.u08.t05.s1",),
        "直角三角形垂线与勾股几何确定杠杆力臂",
    ),
    _spec(
        "S2-JM-05",
        "j_phys.u04.t02.s2",
        "j_math",
        "soft_reference",
        "j_math.m5.k5",
        ("j_math.u13.t09.s3",),
        "平面镜反射对称与相似三角形光路测高测距",
    ),
    # j_chem <- j_math (mass conservation equations & stoichiometric ratio)
    _spec(
        "S2-JM-06",
        "j_chem.u05.t01.s1",
        "j_math",
        "hard_prereq",
        "j_math.m1.k3",
        ("j_math.u01.t03.s1",),
        "有理数加减等量守恒与反应前后总质量守恒",
    ),
    _spec(
        "S2-JM-07",
        "j_chem.u05.t04.s1",
        "j_math",
        "hard_prereq",
        "j_math.m1.k4",
        ("j_math.u01.t04.s2",),
        "整数倍公倍数配比与化学方程式系数最小公倍数配平",
    ),
    _spec(
        "S2-JM-08",
        "j_chem.u05.t07.s1",
        "j_math",
        "hard_prereq",
        "j_math.m3.k4",
        ("j_math.u10.t02.s2",),
        "正比例系数与化学方程式质量守恒六步比例方程计算",
    ),
    # u_calc <- h_phys / h_chem (rate of change, work integral, logarithmic scale)
    _spec(
        "S2-UC-01",
        "u_calc.u02.t11.s1",
        "h_phys",
        "soft_reference",
        "h_phys.m1.k2",
        ("h_phys.u01.t02.s1",),
        "瞬时速度极限观与相关变化率物理几何建模",
    ),
    _spec(
        "S2-UC-02",
        "u_calc.u05.t01.s2",
        "h_phys",
        "soft_reference",
        "h_phys.m5.k1",
        ("h_phys.u05.t01.s4",),
        "变力做功 F-x 图像面积微元法与定积分和式极限",
    ),
    _spec(
        "S2-UC-03",
        "u_calc.u02.t11.s2",
        "h_chem",
        "soft_reference",
        "h_chem.m5.k1",
        ("h_chem.u05.t03.s1",),
        "化学反应平均速率 Δc/Δt 与瞬时变化率求导建模",
    ),
    _spec(
        "S2-UC-04",
        "u_calc.u02.t08.s2",
        "h_chem",
        "soft_reference",
        "h_chem.m6.k2",
        ("h_chem.u07.t03.s1",),
        "常用对数 pH 标尺与指数/幂指函数取对数求导",
    ),
)

ALL_CROSS_SUBJECT_BRIDGE_SPECS: tuple[CrossSubjectBridgeSpec, ...] = (
    *CROSS_SUBJECT_BRIDGE_SPECS,
    *STAGE2_CROSS_SUBJECT_BRIDGE_SPECS,
)

_SKELETON_PATH = Path(__file__).resolve().parent / "cross_subject_skeleton.json"
_SKELETON_CACHE: dict[str, Any] | None = None


def clear_cross_subject_skeleton_cache() -> None:
    global _SKELETON_CACHE
    _SKELETON_CACHE = None


def _normalize_skeleton(raw: dict[str, Any]) -> dict[str, Any]:
    subjects: dict[str, dict[str, Any]] = {}
    for sid, meta in (raw.get("subjects") or {}).items():
        if not isinstance(meta, dict):
            continue
        subjects[str(sid)] = {
            "subject_id": str(sid),
            "name_zh": str(meta.get("name_zh") or meta.get("zh") or sid),
            "name_en": str(meta.get("name_en") or meta.get("en") or sid),
            "grade_band": str(meta.get("grade_band") or meta.get("band") or "high_school"),
            "discipline_family": str(meta.get("discipline_family") or meta.get("fam") or "math"),
            "unit_count": int(meta.get("unit_count") or meta.get("units") or 0),
            "kc_count": int(meta.get("kc_count") or meta.get("kcs") or 0),
            "edition_count": int(meta.get("edition_count") or meta.get("editions") or 0),
        }

    concepts: dict[str, dict[str, Any]] = {}
    for kid, meta in (raw.get("concepts") or {}).items():
        if not isinstance(meta, dict):
            continue
        kstr = str(kid)
        sid = str(meta.get("subject_id") or (kstr.split(".", 1)[0] if "." in kstr else ""))
        unit_id = str(meta.get("unit_id") or (".".join(kstr.split(".")[:2]) if "." in kstr else ""))
        concepts[kstr] = {
            "kc_id": kstr,
            "subject_id": sid,
            "unit_id": unit_id,
            "name_zh": str(meta.get("name_zh") or meta.get("zh") or kstr),
            "name_en": str(meta.get("name_en") or meta.get("en") or kstr),
            "tier": str(meta.get("tier") or meta.get("t") or "A"),
        }

    edges: list[dict[str, Any]] = []
    for item in raw.get("edges") or ():
        if not isinstance(item, dict):
            continue
        src = str(item.get("source_kc_id") or item.get("src") or "").strip()
        tgts = [str(t).strip() for t in (item.get("target_kc_ids") or item.get("tgt") or ()) if str(t).strip()]
        raw_rel = str(item.get("relation") or item.get("rel") or "hard_prereq").strip()
        relation = "hard_prereq" if raw_rel in {"h", "hard_prereq"} else "soft_reference"
        src_subj = str(item.get("source_subject") or (src.split(".", 1)[0] if "." in src else ""))
        tgt_subj = str(
            item.get("target_subject")
            or (tgts[0].split(".", 1)[0] if tgts and "." in tgts[0] else "")
        )
        edges.append(
            {
                "bridge_id": str(item.get("bridge_id") or item.get("id") or ""),
                "source_kc_id": src,
                "source_subject": src_subj,
                "target_subject": tgt_subj,
                "target_kc_ids": tgts,
                "relation": relation,
                "concept_zh": str(item.get("concept_zh") or item.get("zh") or ""),
                "legacy_v1_hint": str(item.get("legacy_v1_hint") or ""),
            }
        )

    return {
        "schema_version": str(raw.get("schema_version") or "lucern.cross_subject_skeleton.v1"),
        "license_spdx": str(raw.get("license_spdx") or "Apache-2.0"),
        "subjects": subjects,
        "concepts": concepts,
        "edges": edges,
    }


def get_cross_subject_skeleton(skeleton_path: Path | None = None) -> dict[str, Any]:
    """Load the built-in lightweight (< 80 KB) cross-subject skeleton JSON.

    Always returns a normalized dict even when 0 subject packs are installed on disk.
    """
    global _SKELETON_CACHE
    if skeleton_path is None and _SKELETON_CACHE is not None:
        return _SKELETON_CACHE
    target = Path(skeleton_path) if skeleton_path is not None else _SKELETON_PATH
    if target.is_file():
        try:
            data = json.loads(target.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("edges"), list):
                normalized = _normalize_skeleton(data)
                if skeleton_path is None:
                    _SKELETON_CACHE = normalized
                return normalized
        except (OSError, json.JSONDecodeError):
            pass

    # Fallback synthesis from in-code bridge specs when skeleton JSON is absent
    edges = [
        {
            "bridge_id": spec.bridge_id,
            "source_kc_id": spec.source_kc_id,
            "source_subject": spec.source_subject,
            "target_subject": spec.target_subject,
            "target_kc_ids": list(spec.target_v2_ids),
            "relation": spec.relation,
            "legacy_v1_hint": spec.legacy_v1_hint,
            "concept_zh": spec.concept_zh,
        }
        for spec in ALL_CROSS_SUBJECT_BRIDGE_SPECS
    ]
    synthesized = _normalize_skeleton(
        {
            "schema_version": "lucern.cross_subject_skeleton.v1",
            "subjects": {},
            "concepts": {},
            "edges": edges,
        }
    )
    if skeleton_path is None:
        _SKELETON_CACHE = synthesized
    return synthesized


def list_bridges_for_subject(
    subject_id: str,
    *,
    include_stage2: bool = True,
) -> dict[str, list[CrossSubjectBridgeSpec]]:
    """Return both ``prerequisites`` (outgoing prereqs) and ``applications`` (downstream uses)."""
    sid = str(subject_id or "").strip()
    pool = ALL_CROSS_SUBJECT_BRIDGE_SPECS if include_stage2 else CROSS_SUBJECT_BRIDGE_SPECS
    prereqs = [s for s in pool if s.source_subject == sid]
    apps = [s for s in pool if s.target_subject == sid]
    return {"prerequisites": prereqs, "applications": apps}


def list_bridges_for_kc(
    kc_id: str,
    *,
    include_stage2: bool = True,
) -> dict[str, list[CrossSubjectBridgeSpec]]:
    """Return cross-subject bridge specs where ``kc_id`` is either dependent or prerequisite."""
    kid = str(kc_id or "").strip()
    pool = ALL_CROSS_SUBJECT_BRIDGE_SPECS if include_stage2 else CROSS_SUBJECT_BRIDGE_SPECS
    prereqs = [s for s in pool if s.source_kc_id == kid]
    apps = [s for s in pool if kid in s.target_v2_ids]
    return {"prerequisites": prereqs, "applications": apps}


@dataclass(frozen=True, slots=True)
class BridgeResolutionReport:
    refs: tuple[CrossSubjectBridgeRef, ...]
    resolved_v2_count: int
    legacy_v1_fallback_count: int
    pending_bridge_count: int
    by_source_subject: dict[str, dict[str, int]] = field(default_factory=dict)

    @property
    def total(self) -> int:
        return len(self.refs)

    @property
    def by_status(self) -> dict[str, int]:
        return {
            "resolved_v2": self.resolved_v2_count,
            "legacy_v1_fallback": self.legacy_v1_fallback_count,
            "pending_bridge": self.pending_bridge_count,
        }


def _parse_legacy_hints(hint: str) -> list[str]:
    if not hint:
        return []
    return [tok.strip() for tok in re.split(r"[,;/\s]+", hint) if tok.strip()]


def _has_v2_kc(registry: AtlasRegistry | None, kc_id: str) -> str | None:
    if registry is None or not kc_id:
        return None
    kc = registry.get_kc_or_none(kc_id)
    if kc is not None and (kc.unit_id or registry.is_v2()):
        return kc.atlas_kc_id
    for mapped in registry.resolve_v2_kc_ids(kc_id):
        if registry.get_kc_or_none(mapped) is not None:
            return mapped
    return None


def _has_v1_kc(registry: AtlasRegistry | None, hint_id: str) -> str | None:
    if registry is None or not hint_id:
        return None
    kc = registry.get_kc_or_none(hint_id)
    if kc is not None:
        return kc.atlas_kc_id
    return None


def resolve_bridge_edge(
    spec_or_ref: CrossSubjectBridgeSpec | CrossSubjectBridgeRef | dict[str, Any],
    *,
    v2_registry: AtlasRegistry | None = None,
    v1_registry: AtlasRegistry | None = None,
) -> CrossSubjectBridgeRef:
    """Resolve one cross-subject bridge edge into `resolved_v2` / `legacy_v1_fallback` / `pending_bridge`."""
    if isinstance(spec_or_ref, CrossSubjectBridgeSpec):
        source_kc_id = spec_or_ref.source_kc_id
        target_subject = spec_or_ref.target_subject
        relation = spec_or_ref.relation
        legacy_hint = spec_or_ref.legacy_v1_hint
        concept_zh = spec_or_ref.concept_zh
        v2_candidates = list(spec_or_ref.target_v2_ids)
    elif isinstance(spec_or_ref, CrossSubjectBridgeRef):
        source_kc_id = spec_or_ref.source_kc_id
        target_subject = spec_or_ref.target_subject
        relation = spec_or_ref.relation
        legacy_hint = spec_or_ref.legacy_v1_hint
        concept_zh = spec_or_ref.concept_zh
        v2_candidates = [spec_or_ref.target_kc_id] if spec_or_ref.target_kc_id else []
    else:
        ref = CrossSubjectBridgeRef.model_validate(spec_or_ref)
        source_kc_id = ref.source_kc_id
        target_subject = ref.target_subject
        relation = ref.relation
        legacy_hint = ref.legacy_v1_hint
        concept_zh = ref.concept_zh
        v2_candidates = [ref.target_kc_id] if ref.target_kc_id else []

    # 1. Try v2 target resolution
    for cand in v2_candidates:
        matched_v2 = _has_v2_kc(v2_registry, cand)
        if matched_v2 is not None:
            return CrossSubjectBridgeRef(
                source_kc_id=source_kc_id,
                target_subject=target_subject,
                target_kc_id=matched_v2,
                legacy_v1_hint=legacy_hint,
                relation=relation,
                status="resolved_v2",
                concept_zh=concept_zh,
            )

    # 2. Try legacy v1 fallback (check v1_registry, or hybrid v2_registry holding v1 subjects)
    for hint_id in _parse_legacy_hints(legacy_hint):
        matched_v1 = _has_v1_kc(v1_registry, hint_id) or _has_v1_kc(v2_registry, hint_id)
        if matched_v1 is not None:
            return CrossSubjectBridgeRef(
                source_kc_id=source_kc_id,
                target_subject=target_subject,
                target_kc_id=matched_v1,
                legacy_v1_hint=legacy_hint,
                relation=relation,
                status="legacy_v1_fallback",
                concept_zh=concept_zh,
            )

    # 3. Pending bridge (target not loaded in either v2 or v1)
    default_target = v2_candidates[0] if v2_candidates else ""
    return CrossSubjectBridgeRef(
        source_kc_id=source_kc_id,
        target_subject=target_subject,
        target_kc_id=default_target,
        legacy_v1_hint=legacy_hint,
        relation=relation,
        status="pending_bridge",
        concept_zh=concept_zh,
    )


def resolve_all_bridges(
    *,
    v2_registry: AtlasRegistry | None = None,
    v1_registry: AtlasRegistry | None = None,
    specs: tuple[CrossSubjectBridgeSpec, ...] | list[CrossSubjectBridgeSpec] | None = None,
) -> BridgeResolutionReport:
    """Resolve all 177 canonical cross-subject bridge specs across 3 states."""
    items = specs if specs is not None else CROSS_SUBJECT_BRIDGE_SPECS
    refs: list[CrossSubjectBridgeRef] = []
    counts = {"resolved_v2": 0, "legacy_v1_fallback": 0, "pending_bridge": 0}
    by_subj: dict[str, dict[str, int]] = {}

    for item in items:
        ref = resolve_bridge_edge(item, v2_registry=v2_registry, v1_registry=v1_registry)
        refs.append(ref)
        counts[ref.status] += 1
        src_subj = item.source_subject
        bucket = by_subj.setdefault(
            src_subj,
            {"resolved_v2": 0, "legacy_v1_fallback": 0, "pending_bridge": 0},
        )
        bucket[ref.status] += 1

    return BridgeResolutionReport(
        refs=tuple(refs),
        resolved_v2_count=counts["resolved_v2"],
        legacy_v1_fallback_count=counts["legacy_v1_fallback"],
        pending_bridge_count=counts["pending_bridge"],
        by_source_subject=by_subj,
    )


def _kahn_topo(nodes: set[str], edges: list[tuple[str, str]]) -> tuple[list[str], list[str]]:
    """Run Kahn's topological sort on directed edges ``(prereq, dependent)``."""
    indeg: dict[str, int] = {n: 0 for n in nodes}
    adj: dict[str, list[str]] = {n: [] for n in nodes}
    seen_edges: set[tuple[str, str]] = set()
    for src, dst in edges:
        if src not in nodes or dst not in nodes or src == dst:
            continue
        if (src, dst) in seen_edges:
            continue
        seen_edges.add((src, dst))
        adj[src].append(dst)
        indeg[dst] += 1

    q: deque[str] = deque(sorted(n for n, d in indeg.items() if d == 0))
    order: list[str] = []
    while q:
        cur = q.popleft()
        order.append(cur)
        for nxt in sorted(adj[cur]):
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                q.append(nxt)

    cycle_nodes = sorted(n for n in nodes if n not in set(order))
    return order, cycle_nodes


def _effective_hs_term(kc: Any) -> int | None:
    if kc is None:
        return None
    if getattr(kc, "hs_term", None) is not None:
        return int(kc.hs_term)
    subj = str(getattr(kc, "subject_id", "") or "")
    if subj not in HIGH_SCHOOL_SUBJECTS:
        return None
    sem = getattr(kc, "semester_order", None)
    if sem is None:
        return None
    sem_i = int(sem)
    if subj == "h_phys":
        return _H_PHYS_SEMESTER_TO_HS_TERM.get(sem_i, sem_i)
    return sem_i


def check_bridge_topology(
    edges: list[CrossSubjectBridgeSpec | CrossSubjectBridgeRef | dict[str, Any]] | tuple[CrossSubjectBridgeSpec, ...] | None = None,
    *,
    registry: AtlasRegistry | None = None,
    include_soft: bool = False,
    subject_universe: Sequence[str] | set[str] | None = None,
) -> dict[str, Any]:
    """Verify Super-DAG & Sub-KC acyclicity (Kahn), term monotonicity, and 0 Tier-C hard targets."""
    raw_items = list(edges) if edges is not None else list(CROSS_SUBJECT_BRIDGE_SPECS)

    if subject_universe is not None:
        subject_nodes: set[str] = {str(s).strip() for s in subject_universe if str(s).strip()}
    elif edges is None:
        subject_nodes = set(CANONICAL_TEN_SUBJECTS)
    elif registry is not None:
        subject_nodes = {s.subject_id for s in registry.iter_subjects()}
    else:
        subject_nodes = set(CANONICAL_TEN_SUBJECTS)
    subj_edges_hard: list[tuple[str, str]] = []
    subj_edges_all: list[tuple[str, str]] = []

    sub_kc_nodes: set[str] = set()
    sub_kc_edges: list[tuple[str, str]] = []

    tier_c_violations: list[str] = []
    hs_term_violations: list[str] = []
    global_sem_violations: list[str] = []

    if registry is not None:
        for kc in registry.iter_all_kcs():
            sub_kc_nodes.add(kc.atlas_kc_id)
            for prereq_id in kc.prerequisite_ids:
                sub_kc_nodes.add(prereq_id)
                sub_kc_edges.append((prereq_id, kc.atlas_kc_id))

    for item in raw_items:
        if isinstance(item, CrossSubjectBridgeSpec):
            src_kc = item.source_kc_id
            src_subj = item.source_subject
            tgt_subj = item.target_subject
            rel = item.relation
            targets = list(item.target_v2_ids)
        elif isinstance(item, CrossSubjectBridgeRef):
            src_kc = item.source_kc_id
            src_subj = src_kc.split(".", 1)[0] if "." in src_kc else ""
            tgt_subj = item.target_subject
            rel = item.relation
            targets = [item.target_kc_id] if item.target_kc_id else []
        else:
            ref = CrossSubjectBridgeRef.model_validate(item)
            src_kc = ref.source_kc_id
            src_subj = src_kc.split(".", 1)[0] if "." in src_kc else ""
            tgt_subj = ref.target_subject
            rel = ref.relation
            targets = [ref.target_kc_id] if ref.target_kc_id else []

        if src_subj:
            subject_nodes.add(src_subj)
        if tgt_subj:
            subject_nodes.add(tgt_subj)

        # Edge direction in DAG: prerequisite (target) -> dependent (source)
        if src_subj and tgt_subj:
            subj_edges_all.append((tgt_subj, src_subj))
            if rel == "hard_prereq":
                subj_edges_hard.append((tgt_subj, src_subj))

        sub_kc_nodes.add(src_kc)
        for tgt_kc in targets:
            if not tgt_kc:
                continue
            sub_kc_nodes.add(tgt_kc)
            if rel == "hard_prereq" or include_soft:
                sub_kc_edges.append((tgt_kc, src_kc))

            if registry is not None and rel == "hard_prereq":
                src_node = registry.get_kc_or_none(src_kc)
                tgt_node = registry.get_kc_or_none(tgt_kc)
                if tgt_node is not None and tgt_node.tier == "C":
                    tier_c_violations.append(f"{src_kc} -> {tgt_kc} (target tier=C)")
                if src_node is not None and tgt_node is not None:
                    src_hs = _effective_hs_term(src_node)
                    tgt_hs = _effective_hs_term(tgt_node)
                    if src_hs is not None and tgt_hs is not None and tgt_hs > src_hs:
                        hs_term_violations.append(
                            f"{tgt_kc} (hs_term={tgt_hs}) > {src_kc} (hs_term={src_hs})"
                        )
                    if (
                        src_node.global_semester_order is not None
                        and tgt_node.global_semester_order is not None
                        and tgt_node.global_semester_order > src_node.global_semester_order
                    ):
                        global_sem_violations.append(
                            f"{tgt_kc} (global_sem={tgt_node.global_semester_order}) > "
                            f"{src_kc} (global_sem={src_node.global_semester_order})"
                        )

    order_hard, cycles_hard = _kahn_topo(subject_nodes, subj_edges_hard)
    order_all, cycles_all = _kahn_topo(subject_nodes, subj_edges_all)
    sub_order, sub_cycles = _kahn_topo(sub_kc_nodes, sub_kc_edges)

    active_subject_cycles = cycles_all if include_soft else cycles_hard
    ok = (
        not active_subject_cycles
        and not sub_cycles
        and not tier_c_violations
        and not hs_term_violations
        and not global_sem_violations
    )
    return {
        "ok": ok,
        "total_edges": len(raw_items),
        "subject_order": order_all if include_soft else order_hard,
        "subject_order_hard": order_hard,
        "subject_order_all": order_all,
        "subject_cycles_hard": cycles_hard,
        "subject_cycles_all": cycles_all,
        "sub_kc_order_count": len(sub_order),
        "sub_kc_cycles": sub_cycles,
        "tier_c_violations": tier_c_violations,
        "hs_term_violations": hs_term_violations,
        "global_semester_violations": global_sem_violations,
    }


def load_pack_bridges(pack_dir: Path | str) -> tuple[CrossSubjectBridgeRef, ...]:
    """Load declarative bridge edges for ``pack_dir`` without assuming ``CANONICAL_TEN_SUBJECTS``."""
    from .pack_manifest import load_pack_manifest, validate_safe_relative_path

    pdir = Path(pack_dir)
    manifest = load_pack_manifest(pdir)
    allow_atlas = manifest.pack_id in {"cn-stem-10-v2", "intl-open-core-v1"}

    if manifest.bridges.edges_path:
        edges_file = validate_safe_relative_path(
            manifest.bridges.edges_path,
            pack_dir=pdir,
            allow_atlas_escape=allow_atlas,
        )
        if not edges_file.is_file():
            raise FileNotFoundError(f"Pack bridges edges_path not found: {edges_file}")
        raw = json.loads(edges_file.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            entries = raw.get("edges") or raw.get("bridges") or raw.get("items") or []
        elif isinstance(raw, list):
            entries = raw
        else:
            entries = []
        return tuple(CrossSubjectBridgeRef.model_validate(item) for item in entries)

    if manifest.pack_id == "cn-stem-10-v2" and manifest.bridges.edge_count > 0:
        return tuple(
            CrossSubjectBridgeRef(
                source_kc_id=spec.source_kc_id,
                target_subject=spec.target_subject,
                target_kc_id=spec.target_v2_ids[0] if spec.target_v2_ids else "",
                legacy_v1_hint=spec.legacy_v1_hint,
                relation=spec.relation,
                status="resolved_v2",
                concept_zh=spec.concept_zh,
            )
            for spec in CROSS_SUBJECT_BRIDGE_SPECS
        )

    return ()


__all__ = [
    "ALL_CROSS_SUBJECT_BRIDGE_SPECS",
    "BridgeResolutionReport",
    "CANONICAL_TEN_SUBJECTS",
    "CROSS_SUBJECT_BRIDGE_SPECS",
    "CrossSubjectBridgeSpec",
    "HIGH_SCHOOL_SUBJECTS",
    "STAGE2_CROSS_SUBJECT_BRIDGE_SPECS",
    "UNIVERSITY_SUBJECTS",
    "check_bridge_topology",
    "clear_cross_subject_skeleton_cache",
    "get_cross_subject_skeleton",
    "list_bridges_for_kc",
    "list_bridges_for_subject",
    "load_pack_bridges",
    "resolve_all_bridges",
    "resolve_bridge_edge",
]
